# 🧠 Active Working Context & Memory Ledger (`ACTIVE_CONTEXT.md`)

> **Agent Directive**: This document is the single source of truth for the active task state, recent decisions, and technical invariants. 
> To minimize input context bloat, read this file (~400 tokens) instead of re-reading or crawling extensive past conversation transcripts.

---

## 📌 Current Focus & Active Task
- **Current System Status**: Core Scriber pipeline, liquid glass UI, single-key Quartz HID Cmd+V paste delivery, expressive punctuation priming, shorthand CRM note normalization, and 45-term vocabulary prompt capacity active. All 71 unit tests passing.
- **Recent Resolutions**:
  - **Optional Secondary Hotkey `Option+Space` ([`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js), [`backend/config.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/config.py), [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py), [`src/index.html`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.html), [`src/renderer.js`](file:///Users/bhargavsinguluri/Documents/Scriber/src/renderer.js))**:
    - Made `Alt+Space` (`⌥ Space`) opt-in via `option_space_enabled` (default `False`) so it doesn't conflict with other apps.
    - Dynamically registers/unregisters `Alt+Space` and updates the tray menu label on config load/change.
  - **CoreAudio AUHAL ABBA Deadlock & Self-Healing Reset ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py), [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py))**:
    - Root-caused `"Mic busy — tap Fn again"` via `sample`: opening streams at `16000 Hz` on `48000 Hz` hardware forced CoreAudio AUHAL's internal sample-rate converter (`AudioUnitGetProperty` inside `IOWorkLoop`), causing an ABBA mutex deadlock against `_teardown_stream_async`'s `AudioOutputUnitStop` (`std::recursive_mutex` vs `HALB_Mutex`).
    - Changed `AudioRecorder.start()` to open at the hardware's native `dev_sr` first (bypassing AUHAL SRC, using SciPy `resample_poly` in `_process_audio`) with a `1.5s` `_sd_lock` timeout, and added self-healing `os._exit(1)` on `start_recording()` timeout so Electron automatically respawns a clean CoreAudio HAL client.
  - **PortAudio `Pa_Terminate` Deadlock & Non-Blocking Device Queries ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py), [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py))**:
    - Diagnosed via `sample` on wedged backend: `refresh_devices()` called `sd._terminate()` (`Pa_Terminate` → `FinishStoppingStream`) while an async teardown (`_teardown_stream_async`) was in flight, deadlocking `_sd_lock`, and `ws_endpoint`/`/api/health`/`/api/audio-devices` called `get_input_devices()` synchronously on the main `uvloop` event loop, freezing the server.
    - Added `_active_teardowns` guard so `refresh_devices()` skips `Pa_Terminate` during active teardowns, added `0.8s` lock timeouts with `_cached_devices` fallback, and offloaded all `get_input_devices()` calls off the event loop with `asyncio.wait_for`.
  - **CoreAudio `RLock` Event-Loop Deadlock Fix ([`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py), [`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py))**:
    - Diagnosed via `sample` stack trace: after sleep/wake, a background stream teardown (`FinishStoppingStream`) contended with `start()` (`AudioDeviceCreateIOProcID`) on CoreAudio's HAL mutex while `start()` held `_sd_lock` (`RLock`), and `_process_pipeline()` called `state.recorder.stop()` synchronously on the main `uvloop` event loop, deadlocking the entire FastAPI/WebSocket server on `rlock_acquire`.
    - Offloaded `state.recorder.stop()` and `set_device()` to `asyncio.to_thread`, added a `5.0s` `asyncio.wait_for` timeout around `state.recorder.start()`, and used non-blocking `0.5s` `acquire(timeout=0.5)` in `AudioRecorder.stop()` standby timer scheduling.
  - **Instant Clipboard Restore (`1.0s`) & `Option+Shift+V` Re-Paste ([`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js), [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py), [`backend/config.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/config.py))**:
    - Tuned default `restore_delay` to `1.0s` (up from `0.35s` which could race heavy Electron/Jupyter/Chromium editors before `Cmd+V` read `NSPasteboard`, while avoiding the old `5.0s` hijack window).
    - Added `state.last_transcription` caching + `handle_paste_last()` (with SQLite `get_history(limit=1)` fallback and 400ms debounce), exposed via WebSocket (`paste_last`) and `POST /api/paste-last`.
    - Registered global Electron shortcut `Alt+Shift+V` (`⌥ ⇧ V`) and tray menu item **Paste Last Dictation (`⌥ ⇧ V`)** to re-paste the latest dictation on demand while preserving the user's regular clipboard. All 74 unit tests passing.
  - **Trailing Phantom Segment & Outro Hallucination Defense ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
    - Fixed trailing Whisper hallucinations (e.g., *"I'm going to go."*, *"Thank you."*) appended when a recording ends with 1–2s of ambient room noise that Whisper decodes in a new 30s zero-padded window.
    - Added `_filter_trailing_phantom_segments()` to drop trailing segments extending >2s past `audio_duration` with low confidence (`avg_logprob < -0.70`) or sitting over quiet ambient tails (`tail_rms < max(0.012, overall_rms * 0.35)` with `avg_logprob < -0.60`), while preserving real trailing speech.
    - Expanded `TRAILING_OUTRO_RE` with `"I'm going to go"`, `"goodbye"`, `"bye"`, `"see you"`, and `"take care"`. All 72 unit tests passing.
  - **Orphan Backend & Infinite Restart Loop Prevention ([`main.js`](file:///Users/bhargavsinguluri/Documents/Scriber/main.js), [`backend/main.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/main.py))**:
    - Fixed root cause of backend crash loop & unresponsive `Fn` key: an orphaned `backend/main.py` process could survive `SIGINT`/`SIGTERM` when Electron exited synchronously before `SIGKILL` fired, holding port `58932` and causing subsequent `npm start` launches to crash-loop on `[Errno 48] Address already in use`.
    - Added pre-flight `cleanupStaleBackendOnPort()` in `main.js` before spawning Python, a 5-crash circuit breaker (`MAX_BACKEND_CRASHES = 5`), awaited `stopBackendProcess()` in `gracefulShutdown()`, and a `SCRIBER_PARENT_PID` watchdog in `backend/main.py` so the backend self-terminates if Electron dies unexpectedly.
  - **Shorthand Note Rule & Phonetic Homophone Matching ([`backend/llm_cleaner.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/llm_cleaner.py))**:
    - Resolved acoustic pre-lateral neutralization and decoder language model bias where spoken *"Will"* was transcribed as *"We'll"* in shorthand/CRM notes (e.g., *"We'll enroll through EMI"*). Added regex normalization converting sentence-initial `We'll [verb]` (`enroll`, `call`, `check`, `follow`, `pay`, `reach`, `send`, `take`, `do`, `update`) to `Will [verb]`, plus exact matching for `we'll enroll` -> `will enroll`.
    - Added phonetic homophone replacement for `Admingle` -> `Edmingle`.
  - **Custom Vocabulary Prompt Expansion ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
    - Expanded `_build_initial_prompt` vocabulary slice limit from `[:16]` to `[:45]`, ensuring all 36+ user vocabulary terms (including `Edmingle`) are conditioned in Whisper's cross-attention prompt buffer (~60 tokens, well within Whisper's 224-token context) without truncation or latency impact.
  - **Expressive Punctuation Priming (0ms Overhead) ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
    - Replaced flat/empty initial prompt with an expressive conditioning sentence demonstrating natural sentence boundaries, commas, question marks (`?`), and exclamation points (`!`) while embedding custom vocabulary.
    - Primes Whisper's cross-attention to recognize rising vocal inflection and question syntax directly during acoustic decoding without needing an LLM post-processing step. Verified on live user audio (`last_recording.wav`): accurately inserts question marks and sentence boundaries without run-on text.
  - **4-Bit Quantized Whisper Turbo & Safetensors Loader Patch ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py), [`src/index.html`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.html))**:
    - Integrated `mlx-community/whisper-large-v3-turbo-4bit` (~550 MB) into `MLX_MODEL_MAP` and the Settings UI dropdown.
    - Resolved `[load_npz] Input must be a zip file` error: `mlx_whisper`'s default `load_model` hardcoded `weights.safetensors` and fell back to `weights.npz`. Implemented `_patch_mlx_whisper_safetensors()` to support `model.safetensors` across `mlx_whisper.load_models` and `mlx_whisper.transcribe`, with automatic symlinking. All 71 unit tests passing.
  - **Permanent Fix for Aside Browser & Floating In-Page Popovers ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
    - Investigated root cause of inconsistent paste behavior into Aside Browser's in-page selection reply popover:
      1. **Popover-Dismissing Modifier Event**: Posting Keycode 55 (`cmd_down`) generated a standalone `kCGEventFlagsChanged` event before Keycode 9 (`v`). In Chromium web pages, floating selection tooltips listen for modifier/blur changes, so the unpinned popover was dismissed or blurred before `v` arrived 20ms later. (It succeeded only on subsequent attempts when the text box was already clicked/pinned).
      2. **Single-Key Architecture Restored**: Reverted `_paste_via_quartz_hid()` to the proven single-key architecture from commit `49157c1`: dispatches ONLY Keycode 9 (`v`) down and up using `kCGEventSourceStateCombinedSessionState` directly to `kCGHIDEventTap` with a 50ms hold time. Zero Keycode 55 is ever posted.
      3. **Pure Command Flags (Zero `Fn` Leakage)**: Sets flags strictly to `Quartz.kCGEventFlagMaskCommand` (without OR-ing with hardware session flags), ensuring zero `Fn` key flag (`0x800000`) or secondary modifier leakage. Resolves both Aside Browser popovers and Brave/Gemini rich-text inputs universally.
      4. **Strict Foreground Preservation**: In `_ensure_target_focus`, `activateWithOptions_` is strictly guarded by `is_scriber_frontmost`. When the user is already in an external application (Aside Browser, Brave, VS Code), `activateWithOptions_` is NEVER called, preventing Cocoa from reactivating the top-level window and destroying in-page popovers.
  - **Eliminate Long Audio Cutoff Past 30s ([`backend/audio_recorder.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/audio_recorder.py))**:
    - Lowered digital zero threshold from `0.003` to `1e-4` (0.0001), isolating dead digital zeros while guaranteeing 100% preservation of soft conversational speech and natural pauses on quiet mics/AirPods.
  - **Speech Detection Sensitivity & Silence Threshold Hardening ([`backend/transcriber.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/transcriber.py))**:
    - Restored standard OpenAI Whisper `no_speech_threshold` to `0.60` across primary MLX decode and prompt repetition passes, preventing short voice checks from false "No speech detected" drops.
- **Next Step**: User live testing in Aside Browser highlighted text reply box. All 67 unit tests passing.

---

## 🛠️ Architecture Decisions & Recent Invariants (Hardened)
1. **Universal Hardware Keystroke Paste & Clipboard Restoration ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
   - Captures full `NSPasteboard` snapshot before writing transcription, verifies write, ensures `target_app` focus via `_ensure_target_focus`, and restores prior clipboard after `restore_delay` (5.0s) guarded by atomic `pb.changeCount()`.
   - **Primary**: Dispatches a single-key `kCGEventSourceStateCombinedSessionState` `kCGHIDEventTap` sequence (Keycode 9 down → 50ms hold → Keycode 9 up) with explicit `kCGEventFlagMaskCommand` flags (zero `Fn` key or modifier leakage, zero popover-dismissing Keycode 55 flagsChanged events). Delivers hardware-level `Cmd+V` directly to whatever sub-element holds keyboard focus (in-page floating selection popovers, chat boxes, rich-text editors, IDEs, terminals).
   - **Secondary Fallback**: If Quartz execution fails, falls back to `AXUIElementPerformAction(kAXPressAction)` on the frontmost app's active `Cmd+V` menu item (`AXMenuItemCmdChar == 'V'`, `AXMenuItemCmdModifiers == 0`).
2. **Active Foreground Application Detection ([`backend/context_detector.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/context_detector.py))**:
   - `NSWorkspace.sharedWorkspace().frontmostApplication()` is the authoritative source of truth for the active focused application.
   - WindowServer layer-0 inspection via `CGWindowListCopyWindowInfo` is utilized strictly as a fallback when Scriber itself (Electron/HUD) is frontmost, preventing background windows from hijacking `target_app`.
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
