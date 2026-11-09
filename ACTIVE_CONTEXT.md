# 🧠 Active Working Context & Memory Ledger (`ACTIVE_CONTEXT.md`)

> **Agent Directive**: This document is the single source of truth for the active task state, recent decisions, and technical invariants. 
> To minimize input context bloat, read this file (~400 tokens) instead of re-reading or crawling extensive past conversation transcripts.

---

## 📌 Current Focus & Active Task
- **Current System Status**: Core Scriber pipeline, liquid glass UI, active foreground app resolution & Chromium/Brave webview paste delivery operational. All 62 unit tests passing.
- **Recent Resolutions**:
  - Investigated and resolved why transcriptions failed to paste in Brave on the Gemini web page (IDs 855–858):
    1. **Active App Hijacking by Background Windows ([`backend/context_detector.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/context_detector.py))**: `get_frontmost_app()` previously prioritized raw `CGWindowListCopyWindowInfo` (Priority 1) ahead of Cocoa `NSWorkspace`. Under macOS Stage Manager or with background app windows (e.g. Aside, Notes), `CGWindowListCopyWindowInfo` returned background layer-0 windows ahead of the true active foreground application, incorrectly setting `target_app` to Aside instead of Brave. Re-architected `get_frontmost_app()` to prioritize `NSWorkspace.sharedWorkspace().frontmostApplication()` first for all external applications, falling back to WindowServer z-order strictly when Scriber itself is the frontmost app.
    2. **Event Source Modifier Unification ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**: `paste_text` was creating keyboard events with `kCGEventSourceStateHIDSystemState`, which ties synthetic modifier states to physical hardware switches where Command is unpressed; Chromium's event dispatcher in webviews dropped or ignored the synthetic Command flag. Switched to `kCGEventSourceStateCombinedSessionState` and preserved event device flags via bitwise OR (`flags | kCGEventFlagMaskCommand`), ensuring Chromium and web components (Gemini rich-text editor) accept `Cmd+V`.
    3. **Robust Target Focus Re-activation ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**: `_ensure_target_focus` only reactivated `target_app` if `is_scriber_frontmost` matched specific PIDs. Updated to activate `target_app` whenever `target_app` is not currently the active key application (`not app_obj.isActive()`), while preserving focus undisturbed when already active.
    4. Added unit test coverage in [`tests/test_context_detector.py`](file:///Users/bhargavsinguluri/Documents/Scriber/tests/test_context_detector.py) and [`tests/test_clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/tests/test_clipboard.py) (all 62 tests passing).
- **Next Step**: Awaiting user feedback. All 62 unit tests passing.

---

## 🛠️ Architecture Decisions & Recent Invariants (Hardened)
1. **Active Foreground Application Detection ([`backend/context_detector.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/context_detector.py))**:
   - `NSWorkspace.sharedWorkspace().frontmostApplication()` is the authoritative source of truth for the active focused application.
   - WindowServer layer-0 inspection via `CGWindowListCopyWindowInfo` is utilized strictly as a fallback when Scriber itself (Electron/HUD) is frontmost, preventing background windows (Stage Manager, Aside, Notes) from hijacking `target_app`.
2. **Clipboard Restoration & Combined Session Paste ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
   - Dispatches `Cmd+V` using `kCGEventSourceStateCombinedSessionState` to ensure WindowServer and Chromium event loops accept the synthetic Command modifier flag.
   - Preserves system and device-dependent event flags via bitwise OR (`Quartz.CGEventGetFlags(ev) | kCGEventFlagMaskCommand`).
   - Ensures `target_app` is active before posting keystrokes (`_ensure_target_focus`), seamlessly restoring focus if blurred while preserving focus undisturbed when already active.
3. **Bluetooth Audio & Stream Invalidation Defense ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py), [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py))**:
   - `stream.active` checks are always guarded with `try...except` to catch `paBadStreamPtr` (-9988) when CoreAudio resets audio graphs on Bluetooth headset connection/disconnection.
   - CoreAudio watcher triggers `state.recorder.close()` immediately on device route changes to prevent stale warm streams from persisting across hardware devices.
1. **Clipboard Restoration & Hardware Native Paste ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py), [`backend/streaming_transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/streaming_transcriber.py))**:
   - Captures full NSPasteboard snapshot before writing transcription.
   - Dispatches `Cmd+V` strictly to `kCGHIDEventTap` using `kCGEventSourceStateHIDSystemState`, guaranteeing hardware-level input delivery across all macOS apps (Chromium, Aside, Apple Mail, Terminal, TextEdit, Electron).
   - Preserves user focus via `_ensure_target_focus`: never calls `activateWithOptions_` if an external app is already frontmost, preventing window blur and dropped keystrokes.
   - Restores prior clipboard in background daemon timer after 5.0s (`restore_delay`), guarded by atomic `pb.changeCount()`.
2. **Alternative Speech Engine Options ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
   - Supports MLX Large-v3-Turbo (default Metal GPU), `distil-large-v3`, and lightweight CPU Cactus Whistle.
3. **CoreAudio Real-Time Input Resolution ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py))**:
   - Native `CoreAudio.framework` C bindings auto-sync default input on Bluetooth connect/disconnect.
4. **Decoder Attention & Repetition Defense ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
   - Natural vocabulary prompts (<6 items) with token n-gram repetition detection and promptless re-decode recovery.
5. **Deterministic Hesitation & Filler Word Removal ([`backend/llm_cleaner.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/llm_cleaner.py))**:
   - High-speed regex filter (`remove_filler_words`, <0.05ms) systematically strips hesitation fillers (`uh`, `um`, `er`) across all modes.
6. **Apple macOS HIG Liquid Glass UI ([`src/widget.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/widget.css), [`src/index.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.css))**:
   - Specular glass pill HUD (500px viewport) with Siri-grade waveforms and System Settings grouped inset cards.
7. **PortAudio AUHAL Output Silencing ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py), [`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js))**:
   - `silence_c_output(stdout=True, stderr=True)` redirects both fd 1 and fd 2 during C library PortAudio calls while keeping Python application logging in the clear.
   - Electron's `handlePyStream` filters benign `PaMacCore` and `Audio Hardware: Unknown Property` warnings across both `stdout` and `stderr`.
8. **Warm-Stream Architecture & Acoustic Hardware Sync ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py), [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py))**:
   - `_first_audio_event.wait(timeout=0.85)` waits for real hardware acoustic frames before signaling `listening` and playing chime.
   - On dictation stop, audio stream remains in warm standby for 25s (`_idle_timer`). Subsequent Fn toggles reuse the stream with 0.0ms latency.
9. **Acoustic Anti-Hallucination Precision ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
   - Anchored subtitle/credit regex patterns to isolated lines and `(by|from|courtesy of)` phrases.
   - Multi-word authentic human speech (>7 words) guarded against false-positive silence discard.

---

## 📋 Task Checklist
- [x] Real-time CoreAudio AirPods/Bluetooth default input auto-sync.
- [x] Fix Whisper vocabulary attention loop & add n-gram repetition auto-recovery.
- [x] Fix 3-4s initial audio drop & rapid Fn pill vanishing race conditions.
- [x] Eliminate PortAudio/CoreAudio FinishStoppingStream deadlock via non-blocking stream teardown.
- [x] Fix Chromium/Brave focus drift & synthetic paste delivery via target re-activation.
- [x] Eliminate vocal hesitation filler words ("uh", "um") deterministically across all pipeline modes.
- [x] Prevent floating pill clipping on both ends via 500px window geometry and compact metric typography.
- [x] Overhaul floating pill & dashboard UI to native Apple macOS Sequoia liquid glass HIG standards.
- [x] Eliminate PortAudio AUHAL `err='who?'` terminal error spam across both stdout & stderr.
- [x] Eliminate external mic startup latency via warm stream standby and acoustic hardware synchronization.
- [x] Restore prior clipboard contents automatically with atomic changeCount guard and 5.0s buffer.
- [x] Eliminate false-positive hallucination discarding on authentic speech mentioning transcription terms.
- [x] Eliminate intermittent paste drops via hardware kCGHIDEventTap injection and non-disruptive focus preservation.
- [x] Eliminate Invalid stream pointer [PaErrorCode -9988] on Bluetooth connect/disconnect via resilient warm-stream recovery.
- [x] Eliminate initial speech syllable drop and aliasing noise via pre-stream recording activation and polyphase resampling.
- [x] Eliminate false-positive silence discard on domain names ("google.com") and short words via targeted scraper regex and tuned frame VAD.
- [x] Eliminate Chromium/Brave webview paste drops by prioritizing NSWorkspace foreground app detection and unifying event source state.
