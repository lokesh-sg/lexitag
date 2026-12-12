"""Music library scanner — reads audio files and extracts tags via mutagen."""

import os
import re
import time
from pathlib import Path
from mutagen import File as MutagenFile
from mutagen.id3 import ID3
from mutagen.flac import FLAC
from mutagen.mp4 import MP4

SUPPORTED_EXTENSIONS = {".mp3", ".flac", ".m4a", ".mp4", ".ogg", ".opus", ".wma", ".aac", ".wav"}

# Legacy static patterns removed - System is now 100% data-driven via clean_rules in DB
JUNK_PATTERNS = []

_LYRICS_FRAME_KEYS = {"lyrics", "unsyncedlyrics", "unsynced lyrics", "lyric", "\xa9lyr"}
_GENRE_FRAME_KEYS = {"genre", "tcon", "\xa9gen"}
_GENRE_WHITELIST_TERMS = {"soundtrack", "musical", "score", "background score", "classical", "pop", "jazz", "rock"}


def _check_junk(text: str) -> bool:
    """Return True if text matches any junk pattern or web URL watermark."""
    if not text:
        return False
    
    from backend.app.services.local_cleaner import get_junk_regex, _url_regex
    
    # 1. Check against primary junk regex (Promos, URLs from DB)
    if get_junk_regex().search(text):
        return True

    # 2. Check against generic web URL pattern (e.g. download links or promo URLs in comments)
    if _url_regex.search(text):
        return True
    
    return False


def _check_genre_junk(text: str) -> bool:
    """Return True if genre contains a URL or a non-whitelisted junk signature."""
    if not text:
        return False
    from backend.app.services.local_cleaner import get_junk_regex, _url_regex
    if _url_regex.search(text):
        return True
    for m in get_junk_regex().finditer(text):
        matched = m.group(0).strip().lower()
        if matched and matched not in _GENRE_WHITELIST_TERMS:
            return True
    return False


def find_sidecar_lrc_path(filepath: str) -> Path | None:
    """Find the Path to a sidecar .lrc file next to the audio file, if it exists."""
    try:
        p = Path(filepath)
        # 1. Exact stem match: SongName.lrc
        exact_lrc = p.with_suffix(".lrc")
        if exact_lrc.is_file():
            return exact_lrc

        # 2. Case-insensitive stem match in parent folder
        stem_lower = p.stem.lower()
        if p.parent.is_dir():
            for sibling in p.parent.iterdir():
                if sibling.is_file() and sibling.suffix.lower() == ".lrc":
                    if sibling.stem.lower() == stem_lower:
                        return sibling
    except Exception as e:
        print(f"[scanner] Error checking sidecar LRC path for {filepath}: {e}")
    return None


def find_sidecar_lrc(filepath: str) -> str:
    """Check if a sidecar .lrc file exists next to the audio file and return its content."""
    lrc_path = find_sidecar_lrc_path(filepath)
    if lrc_path:
        for enc in ("utf-8", "utf-8-sig", "latin-1", "utf-16"):
            try:
                content = lrc_path.read_text(encoding=enc).strip()
                if content:
                    return content
            except (UnicodeDecodeError, UnicodeError):
                continue
    return ""


def _get_id3_tags(audio) -> dict:
    """Extract tags from an ID3-based file (MP3/WAV with ID3)."""
    tags = {
        "title": "",
        "artist": "",
        "album": "",
        "genre": "",
        "year": "",
        "lyrics": "",
        "comment": "",
        "composer": "",
        "language": "",
    }
    
    from mutagen.id3 import ID3
    if isinstance(audio, ID3):
        id3 = audio
    elif hasattr(audio, 'tags') and audio.tags is not None:
        id3 = audio.tags
    else:
        return tags

    def _clean_frame(frame):
        if hasattr(frame, 'text'):
            return "; ".join([str(t) for t in frame.text]) if isinstance(frame.text, list) else str(frame.text)
        return str(frame).replace('\x00', '; ')

    # Title
    if "TIT2" in id3:
        tags["title"] = _clean_frame(id3["TIT2"])
    # Artist
    if "TPE1" in id3:
        tags["artist"] = _clean_frame(id3["TPE1"])
    # Album
    if "TALB" in id3:
        tags["album"] = _clean_frame(id3["TALB"])
    # Genre
    if "TCON" in id3:
        tags["genre"] = _clean_frame(id3["TCON"])
    # Year
    if "TDRC" in id3:
        tags["year"] = _clean_frame(id3["TDRC"])
    elif "TYER" in id3:
        tags["year"] = _clean_frame(id3["TYER"])
    # Composer
    if "TCOM" in id3:
        tags["composer"] = _clean_frame(id3["TCOM"])
    # Language: Check TLAN and TXXX:Language (case-insensitive and prefix matching)
    for key in id3:
        k_upper = key.upper()
        if k_upper.startswith("TLAN") or "TXXX:LANGUAGE" in k_upper or "TXXX:LANG" in k_upper:
            val = _clean_frame(id3[key])
            if val and val.strip():
                tags["language"] = val.strip()
                break
    # Lyrics (USLT frames)
    # Check all USLT frames; prioritize those with content
    for key in id3:
        if key.startswith("USLT"):
            frame = id3[key]
            val = getattr(frame, "text", "")
            if isinstance(val, list):
                val = "\n".join([str(t) for t in val])
            else:
                val = str(val)
            if val.strip():
                tags["lyrics"] = val.strip()
                break
    
    # If no USLT, check for SYLT (synchronized lyrics)
    if not tags["lyrics"]:
        for key in id3:
            if key.startswith("SYLT"):
                sylt = id3[key]
                # Convert SYLT structure back to roughly timestamped text or just text
                try:
                    lines = []
                    for text, ms in sylt.text:
                        if text.strip():
                            m = ms // 60000
                            s = (ms % 60000) / 1000
                            lines.append(f"[{m:02d}:{s:05.2f}] {text}")
                    if lines:
                        tags["lyrics"] = "\n".join(lines)
                        break
                except Exception:
                    pass

    # Comment (COMM frames)
    for key in id3:
        if key.startswith("COMM"):
            tags["comment"] = str(id3[key])
            break

    return tags


def _get_flac_tags(audio: FLAC) -> dict:
    """Extract tags from a FLAC file."""
    tags = {
        "title": "",
        "artist": "",
        "album": "",
        "genre": "",
        "year": "",
        "lyrics": "",
        "comment": "",
        "composer": "",
        "language": "",
    }
    if audio.tags is None:
        return tags

    vorbis = audio.tags
    
    def _safe_get(k):
        val = vorbis.get(k)
        return val[0] if val and isinstance(val, list) and len(val) > 0 else ""

    tags["title"] = _safe_get("title")
    tags["artist"] = _safe_get("artist")
    tags["album"] = _safe_get("album")
    tags["genre"] = _safe_get("genre")
    tags["year"] = _safe_get("date")
    
    # Lyrics: check common FLAC/Vorbis lyrics keys
    for k in ["lyrics", "unsyncedlyrics", "lyric", "unsynced lyrics"]:
        val = _safe_get(k)
        if val.strip():
            tags["lyrics"] = val
            break
            
    tags["comment"] = _safe_get("comment")
    tags["composer"] = _safe_get("composer")
    # Language: Check common FLAC/Vorbis keys
    for k in ["language", "language_full", "lang", "tlan"]:
        val = _safe_get(k)
        if val and val.strip():
            tags["language"] = val.strip()
            break

    return tags


def _get_mp4_tags(audio: MP4) -> dict:
    """Extract tags from an MP4/M4A file."""
    tags = {
        "title": "",
        "artist": "",
        "album": "",
        "genre": "",
        "year": "",
        "lyrics": "",
        "comment": "",
        "composer": "",
        "language": "",
    }
    if audio.tags is None:
        return tags

    atoms = audio.tags
    
    def _safe_get(k):
        val = atoms.get(k)
        return str(val[0]) if val and isinstance(val, list) and len(val) > 0 else ""

    tags["title"] = _safe_get("\xa9nam")
    tags["artist"] = _safe_get("\xa9ART")
    tags["album"] = _safe_get("\xa9alb")
    tags["genre"] = _safe_get("\xa9gen")
    tags["year"] = _safe_get("\xa9day")
    
    # Lyrics: check common MP4 lyrics keys
    for k in ["\xa9lyr", "lyrics", "desc"]:
        val = _safe_get(k)
        if val.strip():
            tags["lyrics"] = val
            break
            
    tags["comment"] = _safe_get("\xa9cmt")
    tags["composer"] = _safe_get("\xa9wrt")
    # Language: Prioritize full name in freeform atom if available, fallback to \xa9lan or any lang atom
    lang_val = _safe_get("\xa9lan")
    if not lang_val:
        for k in atoms.keys():
            k_str = str(k).lower()
            if "language" in k_str or "lang" in k_str:
                val_raw = atoms[k][0] if isinstance(atoms[k], list) and len(atoms[k]) > 0 else atoms[k]
                val_str = val_raw.decode('utf-8', errors='ignore') if isinstance(val_raw, bytes) else str(val_raw)
                if val_str and val_str.strip():
                    lang_val = val_str.strip()
                    break
    tags["language"] = lang_val

    return tags


def scan_file(filepath: str) -> dict | None:
    """
    Scan a single audio file and return metadata dict, or None on failure.
    """
    try:
        from mutagen.mp3 import MP3
        from mutagen.flac import FLAC
        from mutagen.mp4 import MP4
        from mutagen.wave import WAVE
        
        ext = Path(filepath).suffix.lower()
        if ext == ".mp3":
            try:
                audio = MP3(filepath)
            except Exception as e:
                if "can't sync to MPEG frame" in str(e):
                    print(f"[scanner] Sync error in {filepath}, falling back to ID3-only read")
                    from mutagen.id3 import ID3
                    audio = ID3(filepath)
                else:
                    raise
            tags = _get_id3_tags(audio)
            fmt = "mp3"
        elif ext == ".flac":
            audio = FLAC(filepath)
            tags = _get_flac_tags(audio)
            language = tags.get("language", "")
            fmt = "flac"
        elif ext in (".m4a", ".mp4"):
            audio = MP4(filepath)
            tags = _get_mp4_tags(audio)
            language = tags.get("language", "")
            fmt = "m4a"
        elif ext == ".wav":
            try:
                from mutagen.wave import WAVE
                audio = WAVE(filepath)
                tags = _get_id3_tags(audio)
                fmt = "wav"
            except Exception as e:
                print(f"[scanner] WAVE loader failed for {filepath}: {e}")
                audio = None
                tags = {
                    "title": "", "artist": "", "album": "", "genre": "",
                    "year": "", "lyrics": "", "comment": "", "composer": "", "language": ""
                }
                fmt = "wav"

            # Check explicit ID3 container inside WAV if lyrics or main fields are missing
            if not tags or not tags.get("lyrics") or not tags.get("title"):
                try:
                    from mutagen.id3 import ID3
                    id3_audio = ID3(filepath)
                    id3_tags = _get_id3_tags(id3_audio)
                    if id3_tags:
                        for k, v in id3_tags.items():
                            if v and (not tags.get(k) or k == "lyrics"):
                                tags[k] = v
                except Exception:
                    pass

            # Fallback to RIFF INFO if standard fields are empty (if we have a usable object)
            if not tags.get("title") or not tags.get("artist"):
                try:
                    from mutagen.riff import INFO
                    riff = INFO(filepath)
                    if riff:
                        if not tags.get("title"): tags["title"] = str(riff.get("INAM", [""])[0])
                        if not tags.get("artist"): tags["artist"] = str(riff.get("IART", [""])[0])
                        if not tags.get("album"): tags["album"] = str(riff.get("IPRD", [""])[0])
                        if not tags.get("genre"): tags["genre"] = str(riff.get("IGNR", [""])[0])
                        if not tags.get("year"): tags["year"] = str(riff.get("ICRD", [""])[0])
                except Exception:
                    pass
        else:
            from mutagen import File
            audio = File(filepath)
            if audio is None: return None
            
            # Generic: try common keys
            tags = {
                "title": "", "artist": "", "album": "", "genre": "",
                "year": "", "lyrics": "", "comment": "", "composer": "",
            }
            # Safely get tags object
            tags_obj = getattr(audio, 'tags', audio)
            if tags_obj and hasattr(tags_obj, 'items'):
                try:
                    for key, val in tags_obj.items():
                        k = key.lower()
                        # Handle multi-value tags by joining with "; "
                        val_str = "; ".join(val) if isinstance(val, list) else str(val)
                        
                        if "title" in k:
                            tags["title"] = val_str
                        elif "artist" in k:
                            tags["artist"] = val_str
                        elif "album" in k:
                            tags["album"] = val_str
                        elif "genre" in k:
                            tags["genre"] = val_str
                        elif "date" in k or "year" in k:
                            tags["year"] = val_str
                        elif "composer" in k:
                            tags["composer"] = val_str
                        elif "lyrics" in k:
                            tags["lyrics"] = val_str
                        elif "comment" in k:
                            tags["comment"] = str(val[0]) if isinstance(val, list) else str(val)
                except Exception:
                    pass
            
            language = tags.get("language", "")
            fmt = "generic"

        # Duration
        info = getattr(audio, 'info', None)
        duration = info.length if info and hasattr(info, "length") else 0.0

        # Check for sidecar .lrc file if no embedded lyrics found
        lyrics_source = ""
        if tags.get("lyrics") and tags["lyrics"].strip():
            lyrics_source = "embedded"
        else:
            sidecar = find_sidecar_lrc(filepath)
            if sidecar:
                tags["lyrics"] = sidecar
                lyrics_source = "sidecar"

        # Check for junk - Deep Scan (check every available tag)
        has_junk = False
        tags_to_check = getattr(audio, 'tags', audio)
        if tags_to_check and hasattr(tags_to_check, 'items'):
            for key, val in tags_to_check.items():
                key_str = str(key)
                key_lower = key_str.lower()
                if key_str.startswith("APIC") or key_lower in ("covr", "metadata_block_picture"):
                    continue # Skip binary data
                # Lyrics frames are evaluated by has_lyrics_junk() below to avoid false positives on sung words
                if key_lower in _LYRICS_FRAME_KEYS or key_str.upper().startswith(("USLT", "SYLT")):
                    continue
                
                # Check both key (some keys are junk themselves) and ALL values in multi-value tags
                try:
                    if isinstance(val, list):
                        val_str = " ".join(str(x) for x in val)
                    elif hasattr(val, "text") and isinstance(getattr(val, "text"), list):
                        val_str = " ".join(str(x) for x in val.text)
                    else:
                        val_str = str(val)
                    
                    val_is_junk = _check_genre_junk(val_str) if key_lower in _GENRE_FRAME_KEYS else _check_junk(val_str)
                    if _check_junk(key_str) or val_is_junk:
                        print(f"[scanner] JUNK FOUND in frame {key}: {val_str}")
                        has_junk = True
                        break
                except Exception as e:
                    print(f"[scanner] Error checking frame {key}: {e}")
            
            # Additional check for RIFF INFO in WAV files
            if fmt == "wav" and not has_junk:
                try:
                    import mutagen.riff
                    info = mutagen.riff.INFO(filepath)
                    for rk, rv in info.items():
                        rv_str = " ".join(str(x) for x in rv) if isinstance(rv, list) else str(rv)
                        if _check_junk(rk) or _check_junk(rv_str):
                            print(f"[scanner] JUNK FOUND in RIFF INFO frame {rk}: {rv_str}")
                            has_junk = True
                            break
                except Exception: pass

        if not has_junk:
            # Final check on extracted standard tags (lyrics handled separately below, genre uses whitelist)
            has_junk = any(
                _check_junk(tags.get(f, ""))
                for f in ("title", "artist", "album", "comment", "composer")
            ) or _check_genre_junk(tags.get("genre", ""))

        # Check for tool/metadata header tags or promotional junk in lyrics
        from backend.app.services.local_cleaner import has_lyrics_junk
        lyrics_content = tags.get("lyrics", "")
        lyrics_has_junk = False
        if lyrics_content and lyrics_content.strip():
            lyrics_has_junk = has_lyrics_junk(lyrics_content)
            if lyrics_has_junk:
                has_junk = True

        # Info (Bitrate, etc.)
        info = getattr(audio, 'info', None)
        bitrate = getattr(info, "bitrate", 0) // 1000 if info else 0

        # Apply local cleaning immediately during scan
        from backend.app.services.local_cleaner import pre_clean_tags
        from backend.app.services.discovery_engine import discovery_engine
        
        raw_scanned = {
            "title": tags.get("title", ""),
            "artist": tags.get("artist", ""),
            "album": tags.get("album", ""),
            "genre": tags.get("genre", ""),
            "year": tags.get("year", ""),
            "composer": tags.get("composer", ""),
            "comment": tags.get("comment", ""),
            "filename": os.path.basename(filepath),
            "encodedby": tags.get("encodedby", "") if "encodedby" in tags else ""
        }
        # Analyze for automated junk discovery (candidates)
        discovery_engine.analyze_track_tags(raw_scanned)
        
        cleaned = pre_clean_tags(raw_scanned)

        raw_fetched = fetch_raw_tags(filepath)
        import json
        raw_tags_json = json.dumps(raw_fetched.get("tags", {}))

        # Check for cover art
        has_cover = False
        if tags_to_check and hasattr(tags_to_check, "keys"):
            for k in tags_to_check.keys():
                k_str = str(k)
                if k_str.startswith("APIC") or k_str == "covr" or k_str.lower() == "metadata_block_picture":
                    has_cover = True
                    break
        if not has_cover and hasattr(audio, "pictures") and audio.pictures:
            has_cover = True

        if not has_cover and ext in (".wav", ".flac"):
            try:
                from mutagen.id3 import ID3
                id3_obj = ID3(filepath)
                for k in id3_obj.keys():
                    if str(k).startswith("APIC"):
                        has_cover = True
                        break
            except Exception:
                pass

        # Check directory fallback for existing cover files (folder.jpg, cover.jpg, etc.)
        if not has_cover:
            try:
                parent_dir = Path(filepath).parent
                for cand in ("cover.jpg", "cover.png", "cover.jpeg", "folder.jpg", "folder.png", "albumart.jpg", "front.jpg", "front.png", "Folder.jpg", "Cover.jpg"):
                    if (parent_dir / cand).is_file():
                        has_cover = True
                        break
            except Exception:
                pass

        return {
            "path": filepath,
            "filename": os.path.basename(filepath),
            "title": raw_scanned["title"],
            "artist": raw_scanned["artist"],
            "album": raw_scanned["album"],
            "genre": raw_scanned["genre"],
            "year": raw_scanned["year"],
            "composer": raw_scanned["composer"],
            "duration": round(duration, 2),
            "bitrate": bitrate,
            "has_lyrics": bool(tags.get("lyrics", "").strip()),
            "lyrics_source": lyrics_source,
            "lyrics_has_junk": lyrics_has_junk,
            "has_cover": has_cover,
            "language": tags.get("language", ""),
            "has_junk": has_junk,
            "format": fmt,
            "lyrics": tags.get("lyrics", ""),
            "comment": raw_scanned["comment"],
            "raw_tags_json": raw_tags_json,
            "last_scanned": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
    except Exception as e:
        print(f"[scanner] Error scanning {filepath}: {e}")
        return None


def fetch_raw_tags(filepath: str) -> dict:
    """Read every raw tag mutagen found in the file, returning a standardized dict."""
    try:
        from mutagen import File as MutagenFile
        audio = MutagenFile(filepath)
        if audio is None:
            return {"tags": {}, "format": "unknown"}
            
        tags_obj = getattr(audio, "tags", audio)
        raw_tags = {}
        if tags_obj and hasattr(tags_obj, "items"):
            for key, val in tags_obj.items():
                if key.startswith("APIC") or key == "covr" or key == "metadata_block_picture":
                    raw_tags[str(key)] = "__ALBUM_ART__"
                    continue
                if hasattr(val, 'text'):
                    if isinstance(val.text, list):
                        raw_tags[str(key)] = [str(v) for v in val.text]
                    else:
                        raw_tags[str(key)] = str(val.text)
                elif isinstance(val, list):
                    raw_tags[str(key)] = [str(v) for v in val]
                else:
                    raw_tags[str(key)] = str(val)

        # Handle FLAC pictures
        if hasattr(audio, "pictures") and audio.pictures:
            raw_tags["PICTURE"] = "__ALBUM_ART__"
                    
        return {
            "tags": raw_tags,
            "format": Path(filepath).suffix.lower().lstrip(".")
        }
    except Exception as e:
        print(f"[scanner] fetch_raw_tags error: {e}")
        return {"tags": {}, "format": "error"}

def scan_directory(music_dirs_str: str):
    """
    Recursively scan one or more directories for audio files.
    Yields (current_index, total_files, track_data) for each file.
    """
    # Split the string by newlines and filter out empty paths
    # Normalize paths: absolute, stripped, no trailing slash
    raw_dirs = [os.path.abspath(d.strip()).rstrip(os.path.sep) 
                for d in music_dirs_str.split('\n') 
                if d.strip() and os.path.isdir(d.strip())]
    
    # Remove duplicates and overlapping paths (e.g., /A and /A/B)
    raw_dirs = sorted(list(set(raw_dirs)))
    directories = []
    for d in raw_dirs:
        if not any(d.startswith(parent + os.path.sep) for parent in directories):
            directories.append(d)
    
    # 1. First pass: count total supported files
    all_files = []
    for directory in directories:
        for root, _, files in os.walk(directory):
            for fname in files:
                if Path(fname).suffix.lower() in SUPPORTED_EXTENSIONS:
                    all_files.append(os.path.join(root, fname))
    
    # 2. De-duplicate files list as absolute paths (safeguard)
    all_files = sorted(list(set(all_files)))
    
    total = len(all_files)
    if total == 0:
        return

    # 2. Second pass: scan and yield
    for i, fpath in enumerate(all_files):
        data = scan_file(fpath)
        yield (i + 1, total, data)
