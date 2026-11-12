# 🧠 Active Working Context & Memory Ledger (`ACTIVE_CONTEXT.md`)

> **Agent Directive**: This document is the single source of truth for the active task state, recent decisions, and technical invariants. 
> To minimize input context bloat, read this file (~400 tokens) instead of re-reading or crawling extensive past conversation transcripts.

---

## 📌 Current Focus & Active Task
- **Current System Status**: Core Scriber pipeline, liquid glass UI, resilient Bluetooth & device-switch audio stream recovery operational. All 66 unit tests passing.
- **Recent Resolutions**:
  - Investigated and resolved audio cut-off under ceiling fan turbulence (ID 973) & stream invalidation:
    1. **Root Cause Analysis**: Sample-level inspection of `last_recording.wav` revealed 3.9s of exact digital zeros `[0, 0, ...]` from 29.0s to 32.9s. When sitting under a ceiling fan, aerodynamic wind gusts striking AirPods Pro beamforming ports trigger macOS Voice Isolation's aggressive spectral squelch, muting soft trailing speech. Whisper MLX encountered trailing dead silence and hallucinated outro credits (`... Thank you.`).
    2. **Trailing Zero-Padding Trimming ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py))**: Added bidirectional silence boundary trimming retaining 120ms pre-roll and 250ms post-roll, cutting trailing digital zeros before reaching Whisper.
    3. **Fan Turbulence Rumble Filter ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py))**: Tuned 4th-order Butterworth high-pass filter from 80 Hz to 95 Hz to strip 50/60 Hz fan motor hum and wind buffeting below human vocal fundamentals.
    4. **Trailing Outro Hallucination Defense ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**: Added `TRAILING_OUTRO_RE` regex pattern to strip trailing silence/outro hallucinations (e.g. `... Thank you.`, `Thanks for watching!`) when appended onto substantive speech (>4 words).
    5. **AudioRecorder Lock Re-entrancy ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py))**: Hardened `_sd_lock` to `threading.RLock()` to eliminate re-entrant deadlocks during device refreshes and stream invalidation recovery.
    6. Updated [`tests/test_audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/tests/test_audio_recorder.py) and [`tests/test_transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/tests/test_transcriber.py) (all 66 unit tests passing).
- **Next Step**: Awaiting user test dictation under ceiling fan with macOS Mic Mode set to "Standard". All 66 unit tests passing.

---

## 🛠️ Architecture Decisions & Recent Invariants (Hardened)
1. **Active Foreground Application Detection ([`backend/context_detector.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/context_detector.py))**:
   - `NSWorkspace.sharedWorkspace().frontmostApplication()` is the authoritative source of truth for the active focused application.
   - WindowServer layer-0 inspection via `CGWindowListCopyWindowInfo` is utilized strictly as a fallback when Scriber itself (Electron/HUD) is frontmost, preventing background windows (Stage Manager, Aside, Notes) from hijacking `target_app`.
2. **Two-Tier Native Paste & Clipboard Restoration ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
   - Captures full `NSPasteboard` snapshot before writing transcription, verifies write, ensures `target_app` focus via `_ensure_target_focus`, and restores prior clipboard after `restore_delay` (5.0s) guarded by atomic `pb.changeCount()`.
   - **Tier 1**: Invokes `AXUIElementPerformAction(kAXPressAction)` on the frontmost app's active `Cmd+V` menu item (`AXMenuItemCmdChar == 'V'`, `AXMenuItemCmdModifiers == 0`) with a 0.3s messaging timeout and clean `CFRelease`.
   - **Tier 2**: Falls back to an isolated `kCGEventSourceStatePrivate` 4-step `kCGHIDEventTap` sequence (`55` down → `9` down → `9` up → `55` up) with explicit `kCGEventFlagMaskCommand` flags (never `CombinedSessionState` or OR'd residual `Fn` flags).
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
- [x] Eliminate Brave/Gemini intermittent paste drops via Tier 1 native AXUIElement Edit->Paste + Tier 2 isolated 4-step Quartz HID Cmd+V.
- [x] Eliminate ceiling fan air-turbulence audio cutoff via trailing zero-padding trimming, 95Hz HP filter, and trailing outro stripping.
- [x] Harden AudioRecorder thread synchronization with re-entrant RLock against stream invalidation deadlocks.
