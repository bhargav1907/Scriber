# 🎤 Scriber

[![macOS](https://img.shields.io/badge/macOS-13%2B%20Apple%20Silicon-000000?logo=apple&logoColor=white)](#prerequisites)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](#prerequisites)
[![Electron](https://img.shields.io/badge/Electron-33-47848F?logo=electron&logoColor=white)](#tech-stack)
[![MLX](https://img.shields.io/badge/Apple%20MLX-Metal%20GPU-orange)](#architecture)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](#license)

**Next-generation, 100% local voice-to-text for macOS.** Press `Fn`, speak naturally, and your polished text is pasted directly into your active app in under a second — powered by Apple Silicon Metal GPU (`mlx-whisper`) and optional local LLM cleanup via Ollama.

No cloud APIs, no subscriptions, no telemetry: your audio and text never leave your Mac.

---

## Table of Contents

- [Why Scriber?](#why-scriber)
- [What It Does](#what-it-does)
- [Architecture](#architecture)
- [How a Dictation Flows](#how-a-dictation-flows)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Quick Start](#quick-start)
- [macOS Permissions Setup](#macos-permissions-setup)
- [Shortcuts & Dictation Modes](#shortcuts--dictation-modes)
- [Configuration](#configuration)
- [Testing & Development](#testing--development)
- [Troubleshooting](#troubleshooting)
- [Security & Privacy](#security--privacy)
- [Tech Stack](#tech-stack)
- [License](#license)

---

## Why Scriber?

Built-in OS dictation is often slow, misses technical vocabulary, and lacks awareness of what app you are typing into. Cloud voice-to-text tools solve accuracy, but they require subscriptions and stream every word you say to external servers.

Scriber keeps everything on your Mac by combining four local building blocks:

| Building Block | What It Means Here | Why It Matters |
|---|---|---|
| **Apple MLX Whisper** (`mlx-whisper`) | Runs `whisper-large-v3-turbo` / `large-v3-turbo-4bit` directly on Apple Silicon Metal GPU using unified memory | Sub-second transcription (`~0.3s–0.6s`) with zero disk round-trips |
| **Quartz HID & AppKit** (`CGEventTap`, `NSPasteboard`) | Intercepts the hardware `Fn` key globally and injects `Cmd+V` at the HID level in `<0.5ms` | Works in every app (IDEs, terminals, browsers, floating popovers) and restores your prior clipboard |
| **Context-Aware Polishing** (`NSWorkspace` + Ollama) | Detects the frontmost app's bundle ID in `<1ms` and applies deterministic phonetic fixes or local LLM formatting | Formats code for VS Code/Antigravity, prose for Mail, and casual text for Slack |
| **Electron Liquid Glass HUD** | Lightweight macOS menu-bar app with a Dynamic Island waveform pill and history dashboard | Real-time audio visualizer, latency breakdown, and searchable local SQLite history |

---

## What It Does

### Speech & AI Engine
- **Sub-Second Metal GPU Transcription**: Transcribes in-memory `float32` audio buffers directly on Apple Silicon (`large-v3-turbo` or 4-bit quantized `large-v3-turbo-4bit` at ~550 MB RAM).
- **Expressive Acoustic Punctuation (0ms Overhead)**: Primes Whisper's cross-attention with natural conversational cadence so `?`, `!`, commas, and sentence boundaries are captured directly from vocal inflection without needing an LLM pass.
- **Anti-Hallucination & Energy Guards**: Multi-frame VAD, RMS silence gating, and n-gram repetition-loop detection with automatic promptless re-decode recovery.
- **Custom Vocabulary & Phonetic Repair**: Seeds up to 45 custom terms into Whisper's prompt buffer and applies deterministic regex homophone fixes (e.g., `Claude` vs `cloud`, `GitHub`, `macOS`, `VS Code`, `Edmingle`) plus shorthand expansions (`btw` → `by the way`, `lgtm` → `Looks good to me!`).

### Native macOS Experience
- **Physical `Fn` Key Integration**: Swallows hardware keycode `63` via Quartz `kCGHIDEventTap` (preventing the macOS Emoji picker) with automatic sleep/wake recovery.
- **Instant Paste & Clipboard Restoration**: Saves your existing `NSPasteboard` snapshot, pastes your transcription via single-key Quartz `Cmd+V` (with Accessibility API fallback), and restores your original clipboard right after (`0.35s`).
- **On-Demand Re-Paste (`⌥ ⇧ V`)**: Missed the active cursor? Press `Option+Shift+V` anytime to re-paste your latest transcription without disturbing your regular clipboard.
- **Warm-Stream CoreAudio Sync**: Keeps the microphone stream warm in standby for 25s for 0ms start latency, and automatically switches input when Bluetooth headphones (AirPods, etc.) connect or disconnect.
- **Optional Audio Ducking**: Temporarily lowers system media volume while you speak to prevent speaker bleed.
- **Live Latency Benchmarking**: Displays exact millisecond breakdowns (`Whisper` vs `LLM` vs `Total`) on the floating pill and dashboard.

---

## Architecture

```mermaid
flowchart LR
    MIC[Microphone / CoreAudio<br/>16kHz PCM Warm Stream] -->|in-memory float32| AR[AudioRecorder<br/>backend/audio_recorder.py]
    FN[Hardware Fn Key / ⌥ Space<br/>Quartz kCGHIDEventTap] -->|toggle event| BE[FastAPI Backend<br/>127.0.0.1:58932]
    AR -->|audio array| TR[Transcriber<br/>mlx-whisper Metal GPU]
    TR -->|raw transcript| LC[LLMCleaner<br/>Phonetic Fixes + Ollama :11434]
    CTX[ContextDetector<br/>NSWorkspace Bundle ID] -->|app mode| LC
    LC -->|polished text| CB[Clipboard<br/>NSPasteboard + Quartz Cmd+V]
    BE -->|SQLite WAL| DB[(~/.scriber/scriber.db)]
    BE <-->|WebSocket /ws & REST| EL[Electron Main<br/>main.js]
    EL -->|IPC| HUD[Floating Pill HUD & Dashboard<br/>src/widget.js · src/renderer.js]
```

| Component | File / Folder | Port / Channel | Role |
|---|---|---|---|
| **Electron Main** | [`main.js`](main.js), [`preload.js`](preload.js) | IPC + WS client | Manages tray icon, HUD/dashboard windows, `⌥ Space` shortcut, and Python backend lifecycle |
| **FastAPI Server** | [`backend/main.py`](backend/main.py) | `127.0.0.1:58932` | Orchestrates recording state, WebSocket broadcasts, REST config/history APIs, and audio device watcher |
| **Audio Recorder** | [`backend/audio_recorder.py`](backend/audio_recorder.py) | CoreAudio / PortAudio | Captures 16kHz mono audio in memory with warm-stream standby and Bluetooth device auto-sync |
| **Fn Key Listener** | [`backend/fn_listener.py`](backend/fn_listener.py) | Quartz `kCGHIDEventTap` | Intercepts and swallows physical `Fn` (keycode 63) globally with sleep/wake tap recovery |
| **Transcriber** | [`backend/transcriber.py`](backend/transcriber.py) | Apple MLX / CPU | Runs `mlx-whisper` on Metal GPU (with `faster-whisper` CPU fallback) + hallucination & loop guards |
| **Cleaner & Modes** | [`backend/llm_cleaner.py`](backend/llm_cleaner.py) | `127.0.0.1:11434` | Strips filler words (`uh`, `um`), applies phonetic/vocab/shorthand rules, and optionally polishes via Ollama |
| **Context & Paste** | [`backend/context_detector.py`](backend/context_detector.py), [`backend/clipboard.py`](backend/clipboard.py) | AppKit / Quartz / AX | Reads active app bundle ID (`<1ms`), snapshots clipboard, pastes via `Cmd+V`, and restores prior clipboard |
| **Storage** | [`backend/database.py`](backend/database.py), [`backend/config.py`](backend/config.py) | `~/.scriber/` | Persists transcription history in SQLite (WAL mode) and user preferences in `config.json` |
| **Frontend UI** | [`src/`](src/) | Electron Renderer | Liquid Glass floating waveform pill (`widget.html`) and main history/settings dashboard (`index.html`) |

---

## How a Dictation Flows

```mermaid
sequenceDiagram
    participant U as User (Any App)
    participant FN as FnKeyListener (Quartz)
    participant AR as AudioRecorder (CoreAudio)
    participant TR as Transcriber (MLX Metal)
    participant LC as LLMCleaner (Regex / Ollama)
    participant CB as Clipboard (AppKit + Quartz)
    participant HUD as Electron HUD

    U->>FN: Tap Fn key (start)
    FN->>AR: Start / resume warm 16kHz stream
    AR-->>HUD: Real-time audio levels (WebSocket)
    U->>FN: Tap Fn key (stop)
    FN->>AR: Stop & normalize float32 buffer
    AR->>TR: Pass in-memory numpy array
    TR->>TR: Whisper Metal GPU decode + anti-hallucination check
    TR->>LC: Raw transcript + active app context
    LC->>LC: Strip fillers + phonetic/vocab/shorthand fixes (+ optional Ollama)
    LC->>CB: Polished text
    CB->>CB: Snapshot NSPasteboard → write text → Quartz Cmd+V
    CB-->>U: Text pasted at active cursor (<0.5ms)
    CB-->>CB: Restore original clipboard after 5s
    LC-->>HUD: Save to SQLite + broadcast latency metrics
```

Step by step:

1. **Trigger**: Tap `Fn` (or `⌥ Space`). `FnKeyListener` swallows the hardware `Fn` event at `kCGHIDEventTap` so macOS never opens the Emoji picker.
2. **Capture**: `AudioRecorder` immediately captures 16kHz PCM audio into an in-memory `float32` buffer (reusing the warm stream if used recently) while streaming RMS levels to the floating waveform HUD.
3. **Transcribe**: On the second tap, the buffer goes straight to `Transcriber` (`mlx-whisper` on Apple Silicon Metal GPU) seeded with your custom vocabulary and expressive punctuation prompt.
4. **Normalize & Polish**: `LLMCleaner` deterministically strips hesitation fillers (`uh`, `um`, `er`), repairs phonetic homophones, applies custom vocabulary casing and shorthand expansions, and — if LLM cleanup is enabled — formats the text via local Ollama for the detected foreground app.
5. **Paste & Restore**: `clipboard.py` snapshots your current `NSPasteboard`, copies the result, dispatches a single-key `Cmd+V` hardware event to your active app, saves the entry to `~/.scriber/scriber.db`, and restores your previous clipboard 5 seconds later.

---

## Project Structure

```
Scriber/
├── main.js                         # Electron main process, tray, windows, backend lifecycle & crash-loop guard
├── preload.js                      # Secure contextBridge IPC API for renderers
├── package.json                    # Node scripts (start, dev, map) and Electron dependencies
├── backend/
│   ├── main.py                     # FastAPI server (:58932), WebSocket hub, REST API, parent-PID watchdog
│   ├── audio_recorder.py           # CoreAudio/sounddevice 16kHz warm-stream recorder & device watcher
│   ├── audio_ducker.py             # Optional system volume ducking while recording
│   ├── transcriber.py              # MLX Metal GPU Whisper engine, 4-bit loader patch, hallucination guards
│   ├── streaming_transcriber.py    # End-to-end dictation pipeline orchestrator & latency tracker
│   ├── llm_cleaner.py              # Filler removal, phonetic homophones, custom vocab, Ollama client
│   ├── context_detector.py         # NSWorkspace active app & bundle ID detector
│   ├── clipboard.py                # NSPasteboard snapshot/restore & Quartz HID / AXUIElement paste
│   ├── fn_listener.py              # Quartz kCGHIDEventTap listener for physical Fn key (keycode 63)
│   ├── database.py                 # SQLite WAL persistence for transcription history & stats
│   ├── config.py                   # ~/.scriber/config.json loader & atomic saver
│   └── requirements.txt            # Python dependencies
├── src/
│   ├── index.html / index.css / renderer.js   # Native macOS Liquid Glass dashboard & preferences UI
│   └── widget.html / widget.css / widget.js   # Floating Dynamic Island waveform pill HUD
├── scripts/
│   ├── setup.sh                    # One-click venv, pip, npm, Ollama & model setup
│   ├── start.sh                    # Launch helper
│   └── generate_repo_map.py        # AST generator for REPO_MAP.md (`npm run map`)
└── tests/                          # Unit test suite (71 tests covering pipeline, API, clipboard, cleaner)
```

---

## Prerequisites

| Requirement | Notes |
|---|---|
| **macOS 13+** | Apple Silicon (`M1` / `M2` / `M3` / `M4`) recommended for MLX Metal GPU acceleration |
| **Python 3.10+** | Virtual environment created automatically at `backend/venv/` by `setup.sh` |
| **Node.js 18+** | Required to run the Electron desktop shell |
| **[Ollama](https://ollama.com/download)** *(Optional)* | Required only if you enable **LLM Cleanup** mode (default model: `llama3.2:3b`). Pure Whisper + phonetic mode works without Ollama. |

---

## Quick Start

### 1. Clone and Run One-Time Setup

```bash
git clone https://github.com/bhargav1907/Scriber.git
cd Scriber

# Creates backend/venv, installs Python & Node dependencies, and pulls default models
./scripts/setup.sh
```

### 2. Launch Scriber

```bash
npm start
# or: ./scripts/start.sh
```

Scriber runs in your macOS menu bar. Look for the waveform icon in the top-right status bar, or open the dashboard from the tray menu.

### 3. Stop Scriber

Press `Ctrl+C` in the terminal (or choose **Quit** from the menu bar tray icon). Electron awaits clean shutdown of the Python backend and frees port `58932`.

---

## macOS Permissions Setup

On first launch, macOS requires two system permissions so Scriber can listen globally and paste into any app:

1. **Microphone**: Allow access when prompted to enable audio capture.
2. **Accessibility & Input Monitoring**: Required to intercept the physical `Fn` key and dispatch `Cmd+V` into your active cursor:
   - **System Settings** → **Privacy & Security** → **Accessibility** → enable **Terminal** (or **Electron** / **Scriber**).
   - **System Settings** → **Privacy & Security** → **Input Monitoring** → enable **Terminal** (or **Electron** / **Scriber**).

---

## Shortcuts & Dictation Modes

### Keyboard Shortcuts

| Shortcut | Scope | Action |
|---|---|---|
| <kbd>Fn</kbd> *(Tap)* | Global (Any App) | Start recording → Tap again to polish & paste |
| <kbd>⌥</kbd> <kbd>Space</kbd> | Global (Any App) | Secondary global dictation toggle |
| <kbd>⌥</kbd> <kbd>⇧</kbd> <kbd>V</kbd> | Global (Any App) | Re-paste the last dictation at cursor (preserves clipboard) |
| <kbd>⌘</kbd> <kbd>1</kbd> | Dashboard | Switch to **History** view |
| <kbd>⌘</kbd> <kbd>,</kbd> or <kbd>⌘</kbd> <kbd>2</kbd> | Dashboard | Open **Preferences** |
| <kbd>⌘</kbd> <kbd>R</kbd> | Dashboard | Refresh transcription history & stats |
| <kbd>Esc</kbd> | Dashboard | Clear search filter or exit preferences |

### Context-Aware Dictation Modes

| Mode | Target Applications | Formatting Behavior |
|---|---|---|
| **Auto** | Any | Automatically selects the optimal mode from the active window's bundle ID |
| **Code** | VS Code, Cursor, Xcode, Terminal, Warp, Ghostty, Antigravity | Formats identifiers (`camelCase`/`snake_case`/backticks) and concise technical prose |
| **Email** | Mail, Outlook, Superhuman, Spark | Polished business paragraphs, salutations, and sign-offs |
| **Notes** | Notion, Obsidian, Bear, Apple Notes, Pages | Structured bullet points and clean markdown outlines |
| **Chat** | Slack, Discord, Messages, WhatsApp, Teams | Punchy, casual conversational style |
| **Browser** | Safari, Chrome, Brave, Arc, Firefox, Edge, Aside Browser | Direct search queries, natural form inputs, and preserved URLs |
| **Raw** | Any | Pure Whisper acoustic decoding + deterministic phonetic fixes (bypasses Ollama) |

---

## Configuration

All settings can be edited in **Preferences** (`⌘ ,`) or directly in `~/.scriber/config.json`:

| Setting | Default | Description |
|---|---|---|
| `whisper_model` | `large-v3-turbo` / `large-v3-turbo-4bit` | Speech recognition model (`4-bit` uses ~550 MB unified memory) |
| `llm_cleanup_enabled` | `false` / `true` | Toggle local Ollama post-processing vs zero-latency phonetic mode |
| `llm_model` | `llama3.2:3b` | Local Ollama model used when LLM cleanup is enabled |
| `ollama_host` | `http://127.0.0.1:11434` | Local Ollama endpoint |
| `dictation_mode` | `auto` | Formatting mode (`auto`, `code`, `email`, `notes`, `chat`, `browser`, `raw`) |
| `custom_vocabulary` | `[]` | Up to 45 domain terms/names seeded into Whisper's prompt buffer & casing normalizer |
| `word_replacements` | `{}` | Instant shorthand expansions (e.g., `{"btw": "by the way"}`) |
| `audio_ducking` | `true` | Lower system volume while dictating |
| `restore_clipboard` | `true` | Restore previous clipboard contents 5 seconds after pasting |

---

## Testing & Development

Run the full unit test suite (71 tests):

```bash
backend/venv/bin/python3 -m unittest discover -s tests -p "test_*.py" -q
```

Verify backend health while running:

```bash
curl -s http://127.0.0.1:58932/api/health
```

Regenerate [`REPO_MAP.md`](REPO_MAP.md) after modifying functions, routes, or IPC events:

```bash
npm run map
```

---

## Troubleshooting

| Problem | Cause / Fix |
|---|---|
| `Fn` key does nothing or opens the macOS Emoji picker | Grant **Accessibility** and **Input Monitoring** permissions to your terminal/Electron in System Settings, then restart Scriber. You can also use `⌥ Space` as a fallback. |
| Terminal shows `[Errno 48] Address already in use` on port `58932` | An old backend process was holding port `58932`. Electron automatically cleans up stale Scriber processes on startup, or run `lsof -ti :58932 \| xargs kill -9` and restart. |
| Ollama shows disconnected | Ollama isn't running (`ollama serve`) or you haven't pulled the model (`ollama pull llama3.2:3b`). If you prefer zero-latency transcription without Ollama, disable **LLM Cleanup** in Preferences. |
| Transcription is slow or uses too much RAM on 16GB Macs | Switch `whisper_model` to `large-v3-turbo-4bit` in Preferences (~550 MB unified memory instead of ~3 GB). |
| Wrong microphone selected after connecting AirPods | Scriber polls CoreAudio every 5s when idle and auto-switches to the system default input. Check **Audio Input** in Preferences if a virtual device (e.g., ZoomAudioDevice) is set as default. |
| Text copies but doesn't paste into a specific app | Ensure Accessibility permission is enabled. Scriber uses Quartz `kCGHIDEventTap` `Cmd+V` with an automatic `AXUIElement` menu-press fallback. |

---

## Security & Privacy

- **100% On-Device Processing**: Whisper runs in unified memory via MLX; optional LLM cleanup runs locally on `127.0.0.1:11434`. Zero external network calls are made during dictation.
- **Localhost CORS Isolation**: FastAPI restricts origins strictly to `127.0.0.1`, `localhost`, and Electron's `file://` renderer.
- **POSIX Permission Hardening**: `~/.scriber/` is locked to mode `0700` and `scriber.db` / `config.json` to `0600` (owner-only read/write).
- **SQLite WAL & Single-Instance Lock**: Concurrent non-blocking database writes with Electron single-instance enforcement to prevent duplicate listeners.

---

## Tech Stack

[Electron](https://www.electronjs.org) · [FastAPI](https://fastapi.tiangolo.com) · [Apple MLX Whisper](https://github.com/ml-explore/mlx-examples/tree/main/whisper) · [faster-whisper](https://github.com/SYSTRAN/faster-whisper) · [Ollama](https://ollama.com) · [PyObjC (AppKit & Quartz)](https://pyobjc.readthedocs.io) · [sounddevice](https://python-sounddevice.readthedocs.io) · [SQLite](https://www.sqlite.org)

---

## License

MIT © Bhargav Singuluri
