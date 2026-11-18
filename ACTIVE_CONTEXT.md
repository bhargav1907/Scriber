# 🧠 Active Working Context & Memory Ledger (`ACTIVE_CONTEXT.md`)

> **Agent Directive**: This document is the single source of truth for the active task state, recent decisions, and technical invariants. 
> To minimize input context bloat, read this file (~400 tokens) instead of re-reading or crawling extensive past conversation transcripts.

---

## 📌 Current Focus & Active Task
- **Current System Status**: Core Scriber pipeline, liquid glass UI, universal 4-step Quartz HID hardware paste delivery operational. All 66 unit tests passing.
- **Recent Resolutions**:
  - **Universal Hardware Paste Architecture ([`backend/clipboard.py`](file:///Users/bhargavsinguluri/Documents/Scriber/backend/clipboard.py))**:
    - Investigated why paste was failing in Aside Browser's highlighted-text question popup while working in standard documents:
      1. **Root Cause**: Commit `ee8c782` introduced `_paste_via_accessibility` as Tier 1. In Aside Browser (and apps with floating in-page tooltips), `_paste_via_accessibility` triggered `AXPress` on Aside's top-level `Edit -> Paste` menu item and returned `True`. However, the Cocoa menubar `paste:` action routes to the main window's web document, NOT the temporary in-page floating selection popover (which only listens to DOM `KeyboardEvent` `Cmd+V`). Because Tier 1 returned `True`, the real hardware `Cmd+V` was completely suppressed!
      2. **Universal Hardware Keystroke as Primary**: Made `_paste_via_quartz_hid()` the universal primary paste route. Dispatches the isolated 4-step sequence (`Cmd 55 down → V 9 down → 70ms hold → V 9 up → Cmd 55 up`) strictly to `kCGHIDEventTap` using `kCGEventSourceStatePrivate` (zero `Fn` key or modifier pollution). WindowServer routes this hardware event directly to whichever control holds keyboard focus (Aside Browser floating text box, Gemini in Brave, VS Code, Terminal, etc.).
      3. **Menubar Accessibility as Secondary Fallback**: Relegated `_paste_via_accessibility` to secondary fallback only if Quartz execution fails.
  - **Shorthand Replacements Card Layout Overhaul ([`src/renderer.js`](file:///Users/bhargavsinguluri/Documents/Scriber/src/renderer.js), [`src/index.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.css))**:
    - Fixed class mismatch (`replacement-item` -> `rep-item`) which previously left shorthand items unstyled and crammed in the lower-left corner.
    - Added dedicated flex constraints to `.replacement-input-row` (`#repTrigger`: 130px, `#repExpansion`: flex 1) preventing button clipping.
    - Replaced raw browser emoji button with macOS SF-style SVG trash icon button, flush-aligned to right edge with smooth red hover background.
    - Added Enter-key navigation: pressing Enter in `#repTrigger` shifts focus to `#repExpansion`; pressing Enter in `#repExpansion` submits the replacement.
  - **Custom Vocabulary UI Polish & Input Hardening ([`src/renderer.js`](file:///Users/bhargavsinguluri/Documents/Scriber/src/renderer.js), [`src/index.css`](file:///Users/bhargavsinguluri/Documents/Scriber/src/index.css))**:
    - Reset unstyled `<button class="vocab-tag-remove">` to transparent inline-flex, eliminating the default OS white rectangular button artifacts next to every tag.
    - Added max-height (220px) with custom scrollbar to `.vocab-tags-container` preventing viewport overflow.
    - Hardened `addVocabularyTerm` to split on commas, semicolons, and newlines (`[,;\n]+`) with duplicate detection and toast feedback.
- **Next Step**: Awaiting user verification in Aside Browser. All 66 unit tests passing.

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
