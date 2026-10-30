# 🧠 Active Working Context & Memory Ledger (`ACTIVE_CONTEXT.md`)

> **Agent Directive**: This document is the single source of truth for the active task state, recent decisions, and technical invariants. 
> To minimize input context bloat, read this file (~400 tokens) instead of re-reading or crawling extensive past conversation transcripts.

---

## 📌 Current Focus & Active Task
- **Current System Status**: Core Scriber pipeline & liquid glass UI operational. PortAudio AUHAL `Unknown Property` stderr error spam completely eradicated across Python, PortAudio C, and Electron. All 44 unit tests passing.
- **Recent Resolutions**:
  - Eliminated `||PaMacCore (AUHAL)|| Error ... err=''who?''` terminal error spam via 3-layer defense-in-depth: smart CoreAudio ctypes change detection, `silence_stderr()` C fd 2 redirection context manager, and Electron stderr stream filter.
  - Replaced generic mic icon beside Scriber app title in dashboard with Apple-style 5-bar dynamic audio waveform symbol.
- **Next Step**: Awaiting next user request. All 44 unit tests passing.

---

## 🛠️ Architecture Decisions & Recent Invariants (Hardened)
1. **Clipboard & Native Paste ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
   - **Single Event Tap**: Posts `Cmd+V` strictly to `kCGAnnotatedSessionEventTap`. Never multicast to `kCGHIDEventTap` (multicasting causes double-paste).
   - **Event Timing**: 50ms pasteboard sync delay, 40ms key-down hold time to guarantee Electron/Chromium event loops register the keypress.
   - **Clipboard Fallback**: `restore_previous` defaults to `False`. Transcriptions stay in `NSPasteboard` so users can manually `Cmd+V` if a target app drops focus.
   - **Whitespace Guard**: `paste_text` strips whitespace and immediately rejects empty/blank strings without touching pasteboard.
2. **Focus Management ([`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js))**:
   - Removed `widgetWindow.moveTop()` from widget state updates to prevent WindowServer from blurring active target windows during paste.
3. **Alternative Speech Engine Options ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
   - Added `distil-large-v3` (`mlx-community/distil-whisper-large-v3`, ~500MB, ~0.2s) as balanced Metal GPU option.
   - Integrated Cactus Whistle (`whistle.cact`, 16.9 MB) as an selectable lightweight CPU engine profile alongside default Apple Silicon MLX Large-v3-Turbo.
4. **Automated Testing Suite ([`tests/test_clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/tests/test_clipboard.py))**:
   - Tests real macOS `NSPasteboard` read/write directly via AppKit.
   - Spies on `CGEventPost` to assert exactly 2 calls (1 down, 1 up) targeted exclusively at `kCGAnnotatedSessionEventTap`. Total test suite: 35 passing tests.

5. **Real-Time CoreAudio Dynamic Input Resolution ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py))**:
   - Uses native `CoreAudio.framework` C bindings (`kAudioHardwarePropertyDefaultInputDevice` & `kAudioHardwarePropertyDevices`) in `<0.1ms` via ctypes.
   - Automatically synchronizes PortAudio with CoreAudio whenever Bluetooth headsets (AirPods) or external mics connect/disconnect.
   - Guarantees seamless switching between AirPods and built-in mic without restarting Scriber.

6. **Acoustic Decoder Attention & Repetition Defense ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
   - Eliminated comma-separated `Vocabulary: ...` prompt dumps which hijacked Whisper's attention and triggered autoregressive repetition loops on audio with leading pauses.
   - Initial prompts use concise natural phrasing (`Conversational speech mentioning ...`) limited to at most 6 terms.
   - Built a token-based n-gram repetition detector (`has_repetition_loop`) with automatic recovery that immediately re-decodes without prompt if a repetition loop occurs.

7. **Immediate UI Re-Arm & Stale Idle Guard ([`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py), [`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js), [`src/widget.js`](file:///Users/bhargavsinguluri/Documents/Scriber/src/widget.js))**:
   - `state.is_processing` releases to `False` immediately upon paste completion, eliminating the 2-second block that dropped subsequent Fn toggles.
   - Non-blocking `schedule_delayed_idle` with sequence token (`ui_sequence`) cancels lingering idle messages when a new recording starts.
   - Guarded `hideWidgetTimer` in `main.js` and `currentWidgetState` in `src/widget.js` prevent floating pill from vanishing on rapid Fn taps.
   - `AudioRecorder.start()` sets `self.recording = True` before PortAudio stream start, eliminating dropped initial audio chunks.

8. **Startup Connection Synchronization ([`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js))**:
   - Aligned initial WebSocket connect delay to 5 seconds to match Apple Silicon Metal GPU Whisper model pre-warming (~4-5s).
   - Silenced premature "WebSocket disconnected, retrying..." spam before first connection via `hasEverConnected` flag.

9. **Full 31-Skill Superpower Protocol ([`AGENTS.md`](file:///Users/bhargavsinguluri/Documents/Scriber/AGENTS.md), [`GEMINI.md`](file:///Users/bhargavsinguluri/Documents/Scriber/GEMINI.md))**:
   - Codified complete 31-skill catalog categorized across 7 lifecycle phases.
   - Enforces `using-skills` workflow: pre-task discovery, full `SKILL.md` reading, announcement, and strict discipline adherence.

10. **Non-Blocking PortAudio Stream Teardown ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py), [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py))**:
    - Replaced synchronous `stream.stop()` with background thread `stream.abort()` + `stream.close()`.
    - Eliminates PortAudio `FinishStoppingStream` vs CoreAudio `com.apple.audio.IOThread.client` mutual mutex deadlock that froze the Python event loop.
    - Added 25s timeout guard to pipeline orchestration to prevent any indefinite UI hang.

---

## 📋 Task Checklist
11. **Target App Focus & Chromium/Brave Paste Delivery ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py), [`backend/context_detector.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/context_detector.py))**:
    - `context_detector.get_frontmost_app()` captures `bundle_id` and `pid` at the onset of dictation.
    - If the target application lost focus while the user was speaking, `clipboard.paste_text()` re-activates it via `AppKit.NSApplicationActivateIgnoringOtherApps` with a 40ms settling buffer before posting `Cmd+V`.
    - Creates synthetic keyboard events using `kCGEventSourceStateCombinedSessionState` and preserves `kCGEventFlagMaskCommand` on `event_up` so Chromium's `KeyboardEventManager` does not drop synthetic paste keystrokes.

12. **Deterministic Vocal Hesitation & Filler Word Removal ([`backend/llm_cleaner.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/llm_cleaner.py))**:
    - High-speed regex filter (`remove_filler_words`, <0.05ms) systematically strips acoustic hesitation fillers (`uh`, `um`, `uhh`, `umm`, `er`, `err`).
    - Handles leading, embedded, and trailing fillers alongside attached commas, hyphens, and ellipses without altering legitimate words (summer, number, error, etc.).
    - Built into both `normalize_text` (running unconditionally across instant/raw/fallback modes) and `cleanup` (pre- and post-LLM), guaranteeing zero filler leakage even when LLM cleanup is turned off or times out.
13. **Floating HUD Pill Geometry & Dynamic Sizing ([`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js), [`src/widget.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/widget.css), [`src/widget.js`](file:///Users/bhargavsinguluri/Documents/Scriber/src/widget.js))**:
    - Expanded Electron `widgetWindow` width from `380px` to `500px` (`WIDGET_WIDTH = 500`), providing ample transparent headroom on both sides.
    - Simplified latency indicator to a clean, glanceable single total number (e.g. `⚡ 1.6s` or `⚡ 450ms`).
14. **Apple macOS Sequoia HIG Liquid Glass UI ([`src/widget.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/widget.css), [`src/index.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.css), [`src/index.html`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.html))**:
    - Floating pill upgraded with multi-tier specular reflection, ambient state auras, radial gradient breathing dot, and luminous Siri-grade audio waveform bars.
    - Main window refactored with macOS System Settings grouped inset cards, glowing gradient icon tiles, and Spotlight-style search.
15. **PortAudio AUHAL Stderr Silencing & Smart Polling ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py), [`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js))**:
    - `check_for_device_changes` verifies CoreAudio default input and device count in <0.1ms via ctypes; skips PortAudio device query entirely if unchanged (zero polling overhead).
    - `silence_stderr()` context manager redirects C-level `stderr` (file descriptor 2) to `/dev/null` during PortAudio device queries, re-initialization, and stream startup.
    - Electron `pythonProcess.stderr` stream drops benign PortAudio AUHAL `Unknown Property` (`err='who?'`) messages before writing to console.

---

## 📋 Task Checklist
- [x] Real-time CoreAudio AirPods/Bluetooth default input auto-sync.
- [x] Fix Whisper vocabulary attention loop & add n-gram repetition auto-recovery.
- [x] Fix 3-4s initial audio drop & rapid Fn pill vanishing race conditions.
- [x] Align startup WebSocket connection delay to MLX pre-warm and silence initial disconnect spam.
- [x] Codify complete 31-skill Superpowers catalog and mandatory execution rules.
- [x] Eliminate PortAudio/CoreAudio FinishStoppingStream deadlock via non-blocking stream teardown.
- [x] Fix Chromium/Brave focus drift & synthetic paste delivery via target re-activation.
- [x] Eliminate vocal hesitation filler words ("uh", "um") deterministically across all pipeline modes.
- [x] Prevent floating pill clipping on both ends via 500px window geometry and compact metric typography.
- [x] Overhaul floating pill & dashboard UI to native Apple macOS Sequoia liquid glass HIG standards.
- [x] Codify `find-skills` mandatory rule for complex task discovery in `AGENTS.md` and `GEMINI.md`.
- [x] Eliminate PortAudio AUHAL `err='who?'` terminal error spam via 3-layer defense-in-depth.
