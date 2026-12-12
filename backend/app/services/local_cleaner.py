"""Local Cleaner engine — performs cost-effective pre-cleaning of metadata junk locally."""

import re

# Comprehensive list of generic promotional junk patterns (Global)
# Static patterns removed - System is now strictly data-driven via cleanup_rules in DB
JUNK_PATTERNS = []

# Placeholder patterns removed - System is now strictly data-driven via cleanup_rules in DB
PLACEHOLDER_PATTERNS = []

# Compile for speed - Default to a 'Never Match' pattern to avoid flagging everything if list is empty
_junk_regex = re.compile(r"$^", re.IGNORECASE)
_placeholder_regex = re.compile(r"$^", re.IGNORECASE)
_url_regex = re.compile(r"https?://\S+|www\.\S+|\.[a-z]{2,10}/|(?:\.com|\.net|\.org|\.io|\.info|\.online|\.site|\.top|\.club|\.audio|\.music|\.gold|\.download|\.link)\b", re.I)

# Global for dynamic patterns
_dynamic_junk_patterns = []
_dynamic_soundtrack_patterns = []
_dynamic_junk_regex = None

def _compile_dynamic_patterns(rows):
    """Compile categorized cleanup patterns from database rows with short-word boundary safety."""
    global _dynamic_junk_patterns, _dynamic_soundtrack_patterns, _dynamic_junk_regex
    _dynamic_junk_patterns = []
    _dynamic_soundtrack_patterns = []

    for row in rows:
        raw_p = (row["pattern"] or "").strip()
        if not raw_p:
            continue
        is_reg = bool(row["is_regex"])
        if not is_reg:
            escaped = re.escape(raw_p)
            # Short alphanumeric plain-text rules (e.g. HQ, OST, BGM) need word boundaries
            # so they don't match substrings inside longer words.
            if len(raw_p) <= 5 and raw_p.isalnum():
                p = fr"\b{escaped}\b"
            else:
                p = escaped
        else:
            p = raw_p

        # Validate regex before including it so a bad DB rule cannot break compilation
        try:
            re.compile(p, re.IGNORECASE)
        except re.error:
            p = re.escape(raw_p)

        if row["category"] == "soundtrack":
            _dynamic_soundtrack_patterns.append(p)
        else:
            _dynamic_junk_patterns.append(p)

    # 1. CONSTRUCTION OF JUNK REGEX (The 'Alert' list)
    # ONLY includes 'junk' category. 'soundtrack' category is for cleaning, not flagging.
    junk_only_patterns = JUNK_PATTERNS + _dynamic_junk_patterns
    unique_junk_patterns = sorted(list(set(junk_only_patterns)), key=len, reverse=True)

    if unique_junk_patterns:
        _dynamic_junk_regex = re.compile("|".join(unique_junk_patterns), re.IGNORECASE)
    else:
        # Fallback to a pattern that NEVER matches anything
        _dynamic_junk_regex = re.compile(r"$^")


async def load_dynamic_patterns():
    """Load cleanup patterns from the database, categorized and escaped."""
    global _dynamic_junk_regex
    from backend.app.database import get_db
    try:
        db = await get_db()
        cursor = await db.execute("SELECT pattern, category, is_regex FROM cleanup_patterns")
        rows = await cursor.fetchall()
        _compile_dynamic_patterns(rows)
    except Exception as e:
        import logging
        logging.error(f"[local_cleaner] Failed to load dynamic patterns: {e}")
        _dynamic_junk_regex = re.compile(r"$^")

def load_dynamic_patterns_sync():
    """Synchronous fallback to load cleanup patterns from SQLite if not loaded asynchronously."""
    global _dynamic_junk_regex
    try:
        import sqlite3
        from backend.app.config import settings
        con = sqlite3.connect(settings.db_path)
        con.row_factory = sqlite3.Row
        cur = con.cursor()
        cur.execute("SELECT pattern, category, is_regex FROM cleanup_patterns")
        rows = cur.fetchall()
        con.close()
        _compile_dynamic_patterns(rows)
    except Exception as e:
        import logging
        logging.error(f"[local_cleaner] Failed to synchronously load patterns: {e}")
        _dynamic_junk_regex = re.compile(r"$^")

def get_junk_regex():
    """Returns the cached combined junk regex, auto-loading from SQLite if uninitialized."""
    global _dynamic_junk_regex
    if _dynamic_junk_regex is None:
        load_dynamic_patterns_sync()
    return _dynamic_junk_regex

# Protected standard metadata & lyrics frames that must never be blindly deleted via raw_tags_to_purge
_PROTECTED_STANDARD_KEYS = {
    "title", "artist", "album", "genre", "year", "date", "composer", "comment",
    "language", "language_full", "lyrics", "unsyncedlyrics", "unsynced lyrics", "lyric",
    "tit2", "tpe1", "talb", "tcon", "tdrc", "tyer", "tcom", "tlan", "uslt", "sylt", "comm",
    "\xa9nam", "\xa9art", "\xa9alb", "\xa9gen", "\xa9day", "\xa9wrt", "\xa9cmt", "\xa9lyr", "\xa9lan",
    "txxx:language", "----:com.apple.itunes:language",
}


def is_protected_standard_key(key: str) -> bool:
    """Return True if key represents a standard metadata or lyrics frame handled natively by tagger."""
    if not key:
        return False
    kl = str(key).strip().lower()
    return kl in _PROTECTED_STANDARD_KEYS or kl.startswith(("uslt", "sylt", "comm"))


# Frames that are ALMOST CERTAINLY junk if they contain a URL or Promo junk
JUNK_PRONE_FRAMES = {
    # Non-standard or comment-like frames
    "WOAF", "WOAR", "WOAS", "WORS", "WPAY", "WPUB", "WXXX",
    "TCOP", "TENC", "TEXT", "TLIB", "TMED", "TOWN", "TRSN", "TSTR", "TXXX",
    "TPUB", "TOPE", "TCOM", "COMM", "USLT", "TIT3", "comment", "lyrics", "composer", "encodedby",
}

# LRC and lyrics patterns
_LRC_TS_PATTERN = re.compile(r'\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]')
_LRC_HEADER_TAG = re.compile(r'^\s*\[([a-zA-Z_][a-zA-Z0-9_\-\s]*)\s*:\s*(.*?)\s*\]\s*$')
_LRC_X_TAG = re.compile(r'^\s*\[x-[^\]]+\]\s*$', re.IGNORECASE)
_LRC_CREDIT_LINE = re.compile(r'^(?:lyrics?|sync|timed?|subtitles?|created|encoded|uploaded|ripped)\s*(?:by|from)?\s*:?\s*\S+', re.IGNORECASE)

# Musical structure tags that belong in lyrics and should be preserved
LYRIC_SECTION_KEYWORDS = {
    "chorus", "verse", "bridge", "intro", "outro", "hook", "interlude",
    "pre-chorus", "post-chorus", "refrain", "stanza", "solo", "guitar solo"
}


def check_lyrics_junk(lyrics_text: str) -> dict:
    """Dynamically detect whether lyrics contain tool/metadata headers, watermarks, or promotional junk.
    
    Returns:
        dict: {
            "has_junk": bool,
            "reasons": list[str],
            "junk_lines": list[str]
        }
    """
    if not lyrics_text or not isinstance(lyrics_text, str) or not lyrics_text.strip():
        return {"has_junk": False, "reasons": [], "junk_lines": []}

    reasons = []
    junk_lines = []
    
    junk_rx = get_junk_regex()
    lines = lyrics_text.splitlines()

    for line in lines:
        raw_line = line.strip()
        if not raw_line:
            continue

        # 1. Non-standard x- tags
        if _LRC_X_TAG.match(raw_line):
            reasons.append(f"Tool/Romaji tag: {raw_line[:40]}")
            junk_lines.append(raw_line)
            continue

        # 2. Metadata / Tool header tags ([ti:...], [ar:...], [by:...], [length:...], etc.)
        m = _LRC_HEADER_TAG.match(raw_line)
        if m:
            tag = m.group(1).strip().lower()
            if not any(k in tag for k in LYRIC_SECTION_KEYWORDS):
                reasons.append(f"Header tag [{tag}:...]")
                junk_lines.append(raw_line)
                continue

        # 3. Line content (after stripping timestamps) containing promo URLs, DB junk patterns, or scraper credits
        content = _LRC_TS_PATTERN.sub('', raw_line).strip()
        if content:
            if _url_regex.search(content):
                reasons.append(f"Web URL in lyrics: {content[:40]}")
                junk_lines.append(raw_line)
                continue
            if junk_rx.search(content) and (junk_rx.fullmatch(content) or len(content.split()) <= 6):
                reasons.append(f"Promotional watermark in lyrics: {content[:40]}")
                junk_lines.append(raw_line)
                continue
            if _LRC_CREDIT_LINE.match(content):
                reasons.append(f"Tool/Creator credit in lyrics: {content[:40]}")
                junk_lines.append(raw_line)
                continue

    return {
        "has_junk": len(junk_lines) > 0,
        "reasons": list(set(reasons)),
        "junk_lines": junk_lines
    }


def has_lyrics_junk(lyrics_text: str) -> bool:
    """Quick boolean check if lyrics contain junk or header tags."""
    return check_lyrics_junk(lyrics_text)["has_junk"]


def standardize_lrc(lrc_text: str) -> str:
    """Standardize and clean lyrics:
    - Dynamically strips tool/metadata header tags ([ti:...], [ar:...], [by:...], [length:...], etc.)
      leaving ONLY the actual sung lyrics.
    - Preserves musical section indicators (e.g. [Chorus], [Verse 1], [Bridge]).
    - Preserves voice prefixes (e.g. v1:, v2:) and word sync timestamps for multi-singer display.
    - Strips non-standard [x-...] tags and promotional watermarks/URLs.
    - Standardizes spacing and layout.
    """
    if not lrc_text or not isinstance(lrc_text, str):
        return lrc_text or ""

    junk_rx = get_junk_regex()
    lines = lrc_text.splitlines()
    cleaned_lines = []

    for line in lines:
        line_str = line.strip()
        if not line_str:
            # Preserve single empty lines between stanzas, avoid excessive blank lines
            if cleaned_lines and cleaned_lines[-1] != "":
                cleaned_lines.append("")
            continue

        # Drop non-standard x- tags
        if _LRC_X_TAG.match(line_str):
            continue

        # Drop header/metadata tags ([ti:...], [ar:...], [by:...], etc.)
        m = _LRC_HEADER_TAG.match(line_str)
        if m:
            tag = m.group(1).strip().lower()
            # Keep only musical section markers (e.g. [Chorus], [Verse: 1])
            if not any(k in tag for k in LYRIC_SECTION_KEYWORDS):
                continue

        # For lines with content (timed or untimed), drop promotional junk/URLs/scraper credits
        content = _LRC_TS_PATTERN.sub('', line_str).strip()
        if content:
            if _url_regex.search(content):
                continue
            # If the entire line content matches a promo watermark or scraper tag
            if junk_rx.search(content) and (junk_rx.fullmatch(content) or len(content.split()) <= 6):
                continue
            if _LRC_CREDIT_LINE.match(content):
                continue

        cleaned_lines.append(line_str)

    # Trim leading/trailing blank lines
    result = "\n".join(cleaned_lines).strip()
    return result


def clean_value(val: str, key: str = None) -> str:
    """Apply local heuristics to clean a metadata value."""
    if not val or not isinstance(val, str):
        return val
    
    val_strip = val.strip()
    if not val_strip:
        return ""

    # Lyrics standardization: for USLT/LYRICS frames, apply LRC standardization
    if key and any(k in key.upper() for k in ("USLT", "LYRICS", "SYLT")):
        return standardize_lrc(val_strip)

    # Rule 1: Pure URL Check
    if _url_regex.match(val_strip):
        # If it's pure URL and in a junk-prone frame, clear it
        if key and any(key.lower().startswith(p.lower()) for p in JUNK_PRONE_FRAMES):
            return ""
        # If it's a single word and matches URL pattern, clear it
        if val_strip.count(" ") == 0:
            return ""

    # Rule 2: Pattern Match
    current_junk_regex = get_junk_regex()
    
    # Check if the whole value IS a junk or placeholder pattern
    is_junk_frame = key and any(key.lower().startswith(p.lower()) for p in JUNK_PRONE_FRAMES)
    
    # Skip clearing if it looks like a valid genre
    if key and "genre" in key.lower():
         if any(g in val_strip.lower() for g in ["soundtrack", "musical", "score", "classical", "pop", "jazz", "rock"]):
             return val_strip

    # If the whole value is a known junk signature, clear it
    # We use fullmatch to ensure we don't clear "Song with HQ" but we DO clear "HQ"
    if current_junk_regex.fullmatch(val_strip):
        if not (key and "title" in key.lower()): # Be very careful with titles
            return ""
        
    # Rule 3: Substring reduction (Aggressive for junk-prone frames, conservative for titles)
    if current_junk_regex.search(val_strip) or _url_regex.search(val_strip):
        # For non-title frames, we can be more aggressive
        # For titles, we only strip at word boundaries or if it's a known promo phrase
        is_title = key and any(x in key.lower() for x in ["title", "tit2", "\xa9nam"])
        
        cleaned = val_strip
        if is_title:
            # For titles, strip URLs, trailing promo phrases, and bounded dynamic junk rules safely
            cleaned = _url_regex.sub("", cleaned).strip()
            for pattern in [r"\s+[\-\:].*$", r"\(?Official\s+Video\)?", r"\(?HQ\)?", r"\(?Lyrics\)?"]:
                candidate = re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()
                if candidate:
                    cleaned = candidate
            junk_list = sorted(list(set(JUNK_PATTERNS + _dynamic_junk_patterns)), key=len, reverse=True)
            if junk_list:
                junk_str = "|".join(junk_list)
                # Strip bracketed/parenthesized custom junk patterns first, then word-bounded matches
                candidate = re.sub(fr"[\(\[]\s*(?:{junk_str})\s*[\)\]]", "", cleaned, flags=re.IGNORECASE).strip()
                candidate = re.sub(fr"\b(?:{junk_str})\b", "", candidate, flags=re.IGNORECASE).strip()
                if candidate:
                    cleaned = candidate
        else:
            # For other frames, use the dynamic junk regex
            total_patterns = JUNK_PATTERNS + _dynamic_junk_patterns + _dynamic_soundtrack_patterns
            junk_patterns_str = "|".join(sorted(list(set(total_patterns)), key=len, reverse=True))
            if junk_patterns_str:
                cleaned = re.sub(fr"\b(?:{junk_patterns_str})\b", "", val_strip, flags=re.IGNORECASE).strip()
                # If word-boundaries failed to match due to special characters like dots, 
                # do a fallback un-bounded replacement of custom patterns and pure URLs
                for custom_p in _dynamic_junk_patterns:
                    cleaned = re.sub(custom_p, "", cleaned, flags=re.IGNORECASE).strip()
            cleaned = _url_regex.sub("", cleaned).strip()

        # Clean up punctuation artifacts
        cleaned = re.sub(r"[\s\-:._|]+$", "", cleaned).strip()
        cleaned = re.sub(r"^[\s\-:._|]+", "", cleaned).strip()
        cleaned = re.sub(r"\(\s*\)", "", cleaned).strip()
        cleaned = re.sub(r"\[\s*\]", "", cleaned).strip()
        cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
        
        # 214: Final safety check: if we stripped EVERYTHING but the original had content,
        # and it wasn't a junk-prone frame, keep the original (minus basic whitespace)
        if not cleaned and val_strip and not is_junk_frame:
            return val_strip
            
        # [NEW] If the frame is junk-prone (like a comment) AND it still matches junk patterns, wipe it!
        # This prevents 'Ghost Junk' when partial cleaning leaves other promo signatures intact.
        if cleaned and is_junk_frame:
            from backend.app.services.scanner import _check_junk
            if _check_junk(cleaned):
                return ""
                
        return cleaned

    return val_strip

def clean_movie_references(tags: dict) -> dict:
    # Ensure dynamic soundtrack patterns are loaded from SQLite
    get_junk_regex()

    title_keys = ["title", "TIT2", "TITLE", "\xa9nam"]
    album_keys = ["album", "TALB", "ALBUM", "\xa9alb"]
    
    target_keys = title_keys + album_keys
    
    # Only strip very specific movie suffixes if they are separated
    movie_suffixes = [
        r"\(?Original\s+Motion\s+Pictures?\s+Soundtracks?\)?",
        r"\(?Original\s+Sound\s+Tracks?\)?",
        r"\(?Original\s+Soundtracks?\)?",
        r"\(?Original\s+Background\s+Scores?\)?",
        r"\(?Background\s+Scores?\)?",
        r"\(?BGM\)?",
        r"OST",
    ]
    combined_patterns = sorted(list(set(movie_suffixes + _dynamic_soundtrack_patterns)), key=len, reverse=True)
    
    for k in target_keys:
        if tags.get(k):
            val = str(tags[k]).strip()
            
            for pattern in combined_patterns:
                # 1. Strip parenthetical or bracketed soundtrack markers anywhere (e.g. "Album Name (Original Motion Picture Soundtrack) - EP")
                bracketed_p = fr"[\s\-\(]*[\(\[]\s*{pattern}\s*[\)\]]"
                new_val = re.sub(bracketed_p, "", val, flags=re.IGNORECASE).strip()
                if new_val:
                    val = new_val
                # 2. Strip trailing soundtrack markers
                suffix_p = fr"[\s\-\(]+{pattern}[\s\)]*$"
                new_val = re.sub(suffix_p, "", val, flags=re.IGNORECASE).strip()
                if new_val: # Only apply if it doesn't empty the string
                    val = new_val
            
            val = re.sub(r"[\s\-:._|]+$", "", val).strip()
            val = re.sub(r"^[\s\-:._|]+", "", val).strip()
            val = re.sub(r"\(\s*\)", "", val).strip()
            val = re.sub(r"\[\s*\]", "", val).strip()
            val = re.sub(r"\s{2,}", " ", val).strip()
            
            tags[k] = val

    return tags

def pre_clean_tags(tags: dict) -> dict:
    cleaned = {}
    for k, v in tags.items():
        if isinstance(v, list):
            cleaned_vals = [clean_value(str(item), k) for item in v]
            cleaned[k] = [cv for cv in cleaned_vals if cv]
            if not cleaned[k]: cleaned[k] = ""
        else:
            cleaned[k] = clean_value(str(v), k)
            
    cleaned = clean_movie_references(cleaned)
    return cleaned
