import React, { useState } from 'react';

/**
 * CustomFixModal — selective, granular track fixing modal.
 * Lets users pick exactly which stages run with AI, which run locally, and which are ignored.
 */
export default function CustomFixModal({
  selectedCount = 0,
  isOpen = false,
  onClose,
  onConfirm,
  isFixing = false,
}) {
  // Configurable options state with sensible hybrid default:
  // AI metadata, local lyrics (anti-corruption), junk purge, language sync
  const [metadataMode, setMetadataMode] = useState('ai'); // 'ai' | 'local' | 'skip'
  const [purgeJunk, setPurgeJunk] = useState(true);
  const [lyricsMode, setLyricsMode] = useState('local');  // 'local' | 'fetch' | 'skip'
  const [syncLanguage, setSyncLanguage] = useState(true);
  const [renameFiles, setRenameFiles] = useState(false);

  if (!isOpen) return null;

  const isAiActive = metadataMode === 'ai' || lyricsMode === 'fetch';

  const handleApplyPreset = (preset) => {
    if (preset === 'hybrid') {
      setMetadataMode('ai');
      setPurgeJunk(true);
      setLyricsMode('local');
      setSyncLanguage(true);
      setRenameFiles(false);
    } else if (preset === 'full_ai') {
      setMetadataMode('ai');
      setPurgeJunk(true);
      setLyricsMode('fetch');
      setSyncLanguage(true);
      setRenameFiles(false);
    } else if (preset === 'all_local') {
      setMetadataMode('local');
      setPurgeJunk(true);
      setLyricsMode('local');
      setSyncLanguage(true);
      setRenameFiles(false);
    }
  };

  const handleRun = () => {
    const customOptions = {
      metadata_mode: metadataMode,
      purge_junk: purgeJunk,
      lyrics_mode: lyricsMode,
      sync_language: syncLanguage,
      rename_files: renameFiles,
    };
    onConfirm(customOptions);
  };

  return (
    <div className="fixed inset-0 z-[100] flex items-center justify-center p-3 sm:p-4 animate-fade-in">
      {/* Backdrop */}
      <div 
        className="absolute inset-0 bg-surface-0/75 backdrop-blur-sm"
        onClick={onClose}
      />

      {/* Modal Card */}
      <div className="relative w-full max-w-xl max-h-[92vh] flex flex-col bg-surface-1 border border-surface-4 rounded-2xl shadow-elevated animate-slide-up overflow-hidden">
        {/* Header */}
        <div className="px-5 py-4 border-b border-surface-4 bg-surface-2/40 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-lg bg-indigo-500/15 border border-indigo-500/30 flex items-center justify-center text-indigo-400 shrink-0">
              <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                <line x1="4" y1="21" x2="4" y2="14" />
                <line x1="4" y1="10" x2="4" y2="3" />
                <line x1="12" y1="21" x2="12" y2="12" />
                <line x1="12" y1="8" x2="12" y2="3" />
                <line x1="20" y1="21" x2="20" y2="16" />
                <line x1="20" y1="12" x2="20" y2="3" />
                <line x1="1" y1="14" x2="7" y2="14" />
                <line x1="9" y1="8" x2="15" y2="8" />
                <line x1="17" y1="16" x2="23" y2="16" />
              </svg>
            </div>
            <div>
              <h2 className="text-sm sm:text-base font-bold text-ink-rich flex items-center gap-2 font-display">
                <span>Selective Custom Fix</span>
                <span className="text-[10px] font-mono font-semibold px-2 py-0.5 rounded-full bg-surface-3 text-ink-muted border border-surface-4">
                  {selectedCount} track{selectedCount !== 1 ? 's' : ''}
                </span>
              </h2>
              <p className="text-[11px] text-ink-muted">
                Mix and match AI vs. local rule engines, or ignore specific items.
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            className="text-ink-muted hover:text-ink-rich p-1.5 rounded-lg hover:bg-surface-3 transition-colors"
          >
            <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5">
              <line x1="18" y1="6" x2="6" y2="18" />
              <line x1="6" y1="6" x2="18" y2="18" />
            </svg>
          </button>
        </div>

        {/* Quick Presets Toolbar */}
        <div className="px-5 py-2.5 bg-surface-2/60 border-b border-surface-4 flex flex-wrap items-center gap-1.5 shrink-0 text-[11px]">
          <span className="text-ink-muted font-bold uppercase text-[9px] tracking-wider mr-1">Presets:</span>
          <button
            type="button"
            onClick={() => handleApplyPreset('hybrid')}
            className="px-2.5 py-1 rounded-md bg-indigo-500/15 text-indigo-300 border border-indigo-500/30 hover:bg-indigo-500/25 font-medium transition-colors"
          >
            🛡️ Safe Hybrid (AI Tags + Keep Lyrics)
          </button>
          <button
            type="button"
            onClick={() => handleApplyPreset('all_local')}
            className="px-2.5 py-1 rounded-md bg-blue-500/15 text-blue-300 border border-blue-500/30 hover:bg-blue-500/25 font-medium transition-colors"
          >
            ⚡ 100% Free Local Fix
          </button>
          <button
            type="button"
            onClick={() => handleApplyPreset('full_ai')}
            className="px-2.5 py-1 rounded-md bg-amber-500/15 text-amber-300 border border-amber-500/30 hover:bg-amber-500/25 font-medium transition-colors"
          >
            ✨ Full AI Re-fetch
          </button>
        </div>

        {/* Modal Scrollable Body */}
        <div className="p-5 space-y-4 overflow-y-auto flex-1 custom-scrollbar text-xs">
          
          {/* Section 1: Metadata & Core Tags */}
          <div className="bg-surface-2/50 border border-surface-4 rounded-xl p-3.5 space-y-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="text-sm">🏷️</span>
                <span className="font-bold text-ink-rich">Metadata & Tags</span>
              </div>
              <span className="text-[10px] text-ink-muted">Title, Artist, Album, Year, Genre</span>
            </div>
            <p className="text-[11px] text-ink-muted leading-relaxed">
              Determines how track names and core tags are identified and cleaned.
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
              <label 
                className={`flex flex-col p-2.5 rounded-lg border cursor-pointer transition-all ${
                  metadataMode === 'ai' 
                    ? 'bg-amber-400/10 border-amber-400/40 text-ink-rich' 
                    : 'bg-surface-1 border-surface-4 text-ink-muted hover:border-surface-5'
                }`}
              >
                <div className="flex items-center gap-2 font-bold mb-0.5">
                  <input
                    type="radio"
                    name="metadataMode"
                    value="ai"
                    checked={metadataMode === 'ai'}
                    onChange={() => setMetadataMode('ai')}
                    className="accent-amber-400"
                  />
                  <span>AI Correction</span>
                </div>
                <span className="text-[10px] opacity-75">Google-grounded AI search to fix mistagged tracks.</span>
              </label>

              <label 
                className={`flex flex-col p-2.5 rounded-lg border cursor-pointer transition-all ${
                  metadataMode === 'local' 
                    ? 'bg-blue-400/10 border-blue-400/40 text-ink-rich' 
                    : 'bg-surface-1 border-surface-4 text-ink-muted hover:border-surface-5'
                }`}
              >
                <div className="flex items-center gap-2 font-bold mb-0.5">
                  <input
                    type="radio"
                    name="metadataMode"
                    value="local"
                    checked={metadataMode === 'local'}
                    onChange={() => setMetadataMode('local')}
                    className="accent-blue-400"
                  />
                  <span>Local Heuristic</span>
                </div>
                <span className="text-[10px] opacity-75">Strip OST/casing noise using local rules (Zero AI).</span>
              </label>

              <label 
                className={`flex flex-col p-2.5 rounded-lg border cursor-pointer transition-all ${
                  metadataMode === 'skip' 
                    ? 'bg-surface-4/40 border-surface-5 text-ink-rich' 
                    : 'bg-surface-1 border-surface-4 text-ink-muted hover:border-surface-5'
                }`}
              >
                <div className="flex items-center gap-2 font-bold mb-0.5">
                  <input
                    type="radio"
                    name="metadataMode"
                    value="skip"
                    checked={metadataMode === 'skip'}
                    onChange={() => setMetadataMode('skip')}
                    className="accent-zinc-400"
                  />
                  <span>Ignore / Keep</span>
                </div>
                <span className="text-[10px] opacity-75">Do not touch existing metadata fields.</span>
              </label>
            </div>
          </div>

          {/* Section 2: Lyrics */}
          <div className="bg-surface-2/50 border border-surface-4 rounded-xl p-3.5 space-y-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="text-sm">🎵</span>
                <span className="font-bold text-ink-rich">Lyrics Handling</span>
              </div>
              <span className="text-[10px] text-ink-muted">Embedded & Sidecar .lrc</span>
            </div>
            <p className="text-[11px] text-ink-muted leading-relaxed">
              Select whether to re-fetch lyrics or protect current lyrics from being overwritten.
            </p>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
              <label 
                className={`flex flex-col p-2.5 rounded-lg border cursor-pointer transition-all ${
                  lyricsMode === 'local' 
                    ? 'bg-emerald-400/10 border-emerald-400/40 text-ink-rich' 
                    : 'bg-surface-1 border-surface-4 text-ink-muted hover:border-surface-5'
                }`}
              >
                <div className="flex items-center gap-2 font-bold mb-0.5">
                  <input
                    type="radio"
                    name="lyricsMode"
                    value="local"
                    checked={lyricsMode === 'local'}
                    onChange={() => setLyricsMode('local')}
                    className="accent-emerald-400"
                  />
                  <span>Clean & Standardize</span>
                </div>
                <span className="text-[10px] opacity-75">Keep existing lyrics, strip non-standard [x-...] tags & fix spacing.</span>
              </label>

              <label 
                className={`flex flex-col p-2.5 rounded-lg border cursor-pointer transition-all ${
                  lyricsMode === 'fetch' 
                    ? 'bg-amber-400/10 border-amber-400/40 text-ink-rich' 
                    : 'bg-surface-1 border-surface-4 text-ink-muted hover:border-surface-5'
                }`}
              >
                <div className="flex items-center gap-2 font-bold mb-0.5">
                  <input
                    type="radio"
                    name="lyricsMode"
                    value="fetch"
                    checked={lyricsMode === 'fetch'}
                    onChange={() => setLyricsMode('fetch')}
                    className="accent-amber-400"
                  />
                  <span>Search & Fetch</span>
                </div>
                <span className="text-[10px] opacity-75">Pull from LRCLIB / AI search if lyrics are missing.</span>
              </label>

              <label 
                className={`flex flex-col p-2.5 rounded-lg border cursor-pointer transition-all ${
                  lyricsMode === 'skip' 
                    ? 'bg-surface-4/40 border-surface-5 text-ink-rich' 
                    : 'bg-surface-1 border-surface-4 text-ink-muted hover:border-surface-5'
                }`}
              >
                <div className="flex items-center gap-2 font-bold mb-0.5">
                  <input
                    type="radio"
                    name="lyricsMode"
                    value="skip"
                    checked={lyricsMode === 'skip'}
                    onChange={() => setLyricsMode('skip')}
                    className="accent-zinc-400"
                  />
                  <span>Ignore / Keep</span>
                </div>
                <span className="text-[10px] opacity-75">Do not touch lyrics at all.</span>
              </label>
            </div>
          </div>

          {/* Section 3: Checkboxes (Junk Purge, Language Sync, File Rename) */}
          <div className="space-y-2">
            {/* Junk Purge */}
            <label className="flex items-start gap-3 p-3 rounded-xl bg-surface-2/40 border border-surface-4 hover:bg-surface-2/70 cursor-pointer transition-colors">
              <input
                type="checkbox"
                checked={purgeJunk}
                onChange={(e) => setPurgeJunk(e.target.checked)}
                className="mt-0.5 w-4 h-4 rounded accent-red-400 shrink-0"
              />
              <div className="space-y-0.5">
                <div className="font-bold text-ink-rich flex items-center gap-1.5">
                  <span>🧹 Purge Promotional Junk & URLs</span>
                  <span className="text-[9px] uppercase tracking-wider font-bold px-1.5 py-0.2 bg-red-400/15 text-red-400 rounded">Local Rule</span>
                </div>
                <p className="text-[11px] text-ink-muted">
                  Scans comments, lyrics, and raw custom tags for website URLs, download watermarks, and rip tags and purges them completely.
                </p>
              </div>
            </label>

            {/* Language Sync */}
            <label className="flex items-start gap-3 p-3 rounded-xl bg-surface-2/40 border border-surface-4 hover:bg-surface-2/70 cursor-pointer transition-colors">
              <input
                type="checkbox"
                checked={syncLanguage}
                onChange={(e) => setSyncLanguage(e.target.checked)}
                className="mt-0.5 w-4 h-4 rounded accent-emerald-400 shrink-0"
              />
              <div className="space-y-0.5">
                <div className="font-bold text-ink-rich flex items-center gap-1.5">
                  <span>🌐 Detect & Sync Language</span>
                  <span className="text-[9px] uppercase tracking-wider font-bold px-1.5 py-0.2 bg-emerald-400/15 text-emerald-400 rounded">Language Tag</span>
                </div>
                <p className="text-[11px] text-ink-muted">
                  Identifies language (Tamil, Hindi, English, etc.) from metadata script or AI, sets ISO language tag, and appends secondary genre.
                </p>
              </div>
            </label>

            {/* File Renaming */}
            <label className="flex items-start gap-3 p-3 rounded-xl bg-surface-2/40 border border-surface-4 hover:bg-surface-2/70 cursor-pointer transition-colors">
              <input
                type="checkbox"
                checked={renameFiles}
                onChange={(e) => setRenameFiles(e.target.checked)}
                className="mt-0.5 w-4 h-4 rounded accent-orange-400 shrink-0"
              />
              <div className="space-y-0.5">
                <div className="font-bold text-ink-rich flex items-center gap-1.5">
                  <span>📁 Rename Files on Disk</span>
                  <span className="text-[9px] uppercase tracking-wider font-bold px-1.5 py-0.2 bg-orange-400/15 text-orange-400 rounded">Filesystem</span>
                </div>
                <p className="text-[11px] text-ink-muted">
                  Organizes audio filenames (and companion .lrc sidecars) into standardized "Title - Artist.ext" format based on finalized tags.
                </p>
              </div>
            </label>
          </div>
        </div>

        {/* Footer */}
        <div className="px-5 py-3.5 bg-surface-2/70 border-t border-surface-4 flex flex-col sm:flex-row items-center justify-between gap-3 shrink-0">
          <div className="flex items-center gap-2 text-xs">
            {isAiActive ? (
              <span className="flex items-center gap-1.5 font-bold text-amber-400 bg-amber-400/15 px-2.5 py-1 rounded-full border border-amber-400/30 text-[11px]">
                <span>⚡ AI Grounded Search Active</span>
              </span>
            ) : (
              <span className="flex items-center gap-1.5 font-bold text-emerald-400 bg-emerald-400/15 px-2.5 py-1 rounded-full border border-emerald-400/30 text-[11px]">
                <span>🛡️ 100% Free Local Rules (Zero AI)</span>
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 w-full sm:w-auto">
            <button
              type="button"
              onClick={onClose}
              disabled={isFixing}
              className="btn-secondary flex-1 sm:flex-initial justify-center !text-xs !py-1.5 !px-3"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleRun}
              disabled={isFixing || selectedCount === 0}
              className="btn-primary flex-1 sm:flex-initial justify-center !text-xs !py-1.5 !px-4 !bg-indigo-600 hover:!bg-indigo-500 font-bold"
            >
              Run Selective Fix ({selectedCount})
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
