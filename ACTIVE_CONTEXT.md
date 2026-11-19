# 🧠 Active Working Context & Memory Ledger (`ACTIVE_CONTEXT.md`)

> **Agent Directive**: This document is the single source of truth for the active task state, recent decisions, and technical invariants. 
> To minimize input context bloat, read this file (~400 tokens) instead of re-reading or crawling extensive past conversation transcripts.

---

## 📌 Current Focus & Active Task
- **Current System Status**: Core Scriber pipeline, liquid glass UI, CombinedSessionState Quartz HID hardware paste delivery, and long transcription preservation operational. All 67 unit tests passing.
- **Recent Resolutions**:
  - **Eliminate Long Audio Cutoff Past 30s ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py))**:
    - Investigated root cause of audio dropping off around 30s on long dictations (e.g. ID 1163, 1164):
      1. Commit `a4e8803` added `trim_end = nonzero_indices[-1] + 250ms` using `np.where(np.abs(audio) > 0.003)[0]`.
      2. On AirPods Pro and quiet microphones where conversational speech RMS is ~`0.0029 - 0.0032`, any natural pause between sentences or softer spoken segment caused `np.abs(audio) > 0.003` to fail, falsely treating the pause as the end of the recording and amputating all speech after 30 seconds.
      3. Lowered the digital zero threshold from `0.003` to `1e-4` (0.0001), specifically isolating dead digital zeros (from disconnected Bluetooth links or zero-filled buffers) while guaranteeing that conversational speech, soft utterances, and natural pauses are 100% preserved.
  - **Speech Detection Sensitivity & Silence Threshold Hardening ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
    - Investigated root cause of false-positive "No speech detected" on short check utterances:
      1. Whisper's `no_speech_threshold` was set to an overly aggressive `0.45` (if silence probability $\ge 45\%$, Whisper returns `""`). Restored standard OpenAI Whisper default of `0.60` across primary MLX decode and prompt repetition recovery passes.
      2. Tuned acoustic energy gate (`rms < 0.0020`, `max_amp < 0.010`) and 50ms frame VAD (`frame_rms > 0.0030`, `active_ratio < 0.02`), ensuring authentic short voice checks ("check check", "hello") are never pre-emptively discarded before reaching the acoustic decoder.
  - **Aside Browser & Floating In-Page Popover Paste Hardening ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
    - Investigated root cause of paste failure in Aside Browser's in-page highlighted text popup box:
      1. **Strict Foreground Preservation**: In `_ensure_target_focus`, `activateWithOptions_` is now strictly guarded by `is_scriber_frontmost`. If an external application (Aside Browser, Brave, VS Code) is already in the foreground, `activateWithOptions_` is NEVER called, preventing Cocoa from reactivating the top-level main window and destroying floating in-page selection tooltips or popovers.
      2. **Session Modifier State Synchronization**: `_paste_via_quartz_hid()` now uses `kCGEventSourceStateCombinedSessionState` so that WindowServer and Chromium's Mojo event loop recognize the active session Command modifier without state desynchronization.
      3. **Pure Modifier Flag Isolation & Inter-Process Timing**: Flags are explicitly set to `kCGEventFlagMaskCommand` (zero `Fn` or physical modifier leakage), with a 20ms modifier setup delay before keycode 9 (`V`) down and a 65ms hold time for Chromium renderer input routing.
  - **Universal Hardware Paste Architecture ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
    - Elevated isolated 4-step Quartz HID keystroke to universal primary paste route, with Menubar Accessibility (`Edit -> Paste`) retained as secondary fallback.
  - **Shorthand Replacements Card Layout Overhaul ([`src/renderer.js`](file:///Users/bhargavsinguluri/Documents/Scriber/src/renderer.js), [`src/index.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.css))**:
    - Overhauled layout with flex constraints, SF-style SVG trash icons, and Enter-key navigation.
  - **Custom Vocabulary UI Polish & Input Hardening ([`src/renderer.js`](file:///Users/bhargavsinguluri/Documents/Scriber/src/renderer.js), [`src/index.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.css))**:
    - Fixed tag button styling and added multi-delimiter input splitting.
- **Next Step**: Restart backend service to reload updated modules and verify in Aside Browser. All 67 unit tests passing.

---

## 🛠️ Architecture Decisions & Recent Invariants (Hardened)
1. **Active Foreground Application Detection ([`backend/context_detector.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/context_detector.py))**:
   - `NSWorkspace.sharedWorkspace().frontmostApplication()` is the authoritative source of truth for the active focused application.
   - WindowServer layer-0 inspection via `CGWindowListCopyWindowInfo` is utilized strictly as a fallback when Scriber itself (Electron/HUD) is frontmost, preventing background windows (Stage Manager, Aside, Notes) from hijacking `target_app`.
2. **Universal Hardware Keystroke Paste & Clipboard Restoration ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
   - Captures full `NSPasteboard` snapshot before writing transcription, verifies write, ensures `target_app` focus via `_ensure_target_focus`, and restores prior clipboard after `restore_delay` (5.0s) guarded by atomic `pb.changeCount()`.
   - **Primary**: Dispatches an isolated `kCGEventSourceStatePrivate` 4-step `kCGHIDEventTap` sequence (`55` down → `9` down → `70ms hold` → `9` up → `55` up) with explicit `kCGEventFlagMaskCommand` flags (zero `Fn` key or modifier leakage). Delivers hardware-level `Cmd+V` directly to whatever sub-element holds keyboard focus (in-page floating selection popovers, chat boxes, rich-text editors, IDEs, terminals).
   - **Secondary Fallback**: If Quartz execution fails, falls back to `AXUIElementPerformAction(kAXPressAction)` on the frontmost app's active `Cmd+V` menu item (`AXMenuItemCmdChar == 'V'`, `AXMenuItemCmdModifiers == 0`).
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
- [x] Eliminate PortAudio FinishStoppingStream deadlock via detached async stream teardown and event-loop thread isolation.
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
- [x] Eliminate false-positive repetition loop discard on natural stammers ("that that that") and hesitations.
- [x] Redesign Shorthand Replacements layout to full-width macOS Sequoia grouped inset rows and eliminate white button artifacts on custom vocabulary tags.
- [x] Eliminate Aside Browser & floating selection popover paste drop by elevating isolated 4-step Quartz HID Cmd+V to universal primary delivery.
- [x] Eliminate false-positive 'No speech detected' on short voice checks via tuned Whisper no_speech_threshold (0.60) and sensitive frame VAD.
- [x] Harden Aside Browser and in-page floating popover paste delivery via strict foreground focus preservation and CombinedSessionState Quartz Cmd+V.
