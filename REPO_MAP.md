# 🗺️ Scriber Codebase Architecture Map
> Auto-generated AST & structural symbol map for token-efficient agent navigation.
> Keep this map updated to provide instant whole-repo awareness in ~1,000 tokens.

## 🐍 Python Backend (`backend/`)

### `backend/audio_ducker.py`
  > Scriber — Audio Ducking Manager
  - **class `AudioDucker`**
    - `def __init__(self)`
    - `def duck(self, target_volume)`
    - `def unduck(self)`

### `backend/audio_recorder.py`
  > Scriber — Microphone Audio Recorder
  - `def silence_c_output(stdout, stderr)`
  - `def silence_stderr()`
  - **class `AudioObjectPropertyAddress`**
  - `def get_coreaudio_default_input_name()`
  - `def get_coreaudio_device_count()`
  - **class `AudioRecorder`**
    - `def __init__(self, sample_rate, channels, device)`
    - `def set_device(self, device)`
    - `def _teardown_stream_async(stream_obj)`
    - `def close(self)`
    - `def refresh_devices(cls)`
    - `def get_cached_input_devices(cls)`
    - `def get_input_devices(cls, force_refresh)`
    - `def check_for_device_changes(cls)`
    - `def start(self)`
    - `def stop(self)`
    - `def get_duration(self)`
    - `def _audio_callback(self, indata, frames, time_info, status)`
    - `def _process_audio(self)`

### `backend/clipboard.py`
  > Scriber — High-Performance Native macOS Clipboard & Paste
  - `def _capture_clipboard_snapshot()`
  - `def _restore_clipboard_snapshot(snapshot, expected_change_count)`
  - `def _restore_clipboard_string(prev_text)`
  - `def _get_target_running_app(target_pid, target_bid)`
  - `def _get_frontmost_running_app()`
  - `def _ensure_target_focus(target_app)`
  - `def _get_ax_bindings()`
  - `def _resolve_target_pid(target_app)`
  - `def _paste_via_accessibility(pid)`
  - `def _paste_via_quartz_hid()`
  - `def paste_text(text, restore_previous, restore_delay, target_app)`

### `backend/config.py`
  > Scriber — Configuration Management
  - `def load_config()`
  - `def save_config(config)`

### `backend/context_detector.py`
  > Scriber — Active Application Context Detector
  - `def _get_workspace_frontmost_app()`
  - `def _get_running_app(pid)`
  - `def get_frontmost_app()`

### `backend/database.py`
  > Scriber — High-Performance SQLite Database for Transcription History
  - `def _resolve_db_path(db_path)`
  - `def _connect(db_path)`
  - `def init_db(db_path)`
  - `def save_transcription(raw_text, cleaned_text, duration, model, db_path)`
  - `def get_history(limit, offset, db_path)`
  - `def delete_transcription(row_id, db_path)`
  - `def clear_history(db_path)`
  - `def get_stats(db_path)`

### `backend/fn_listener.py`
  > Scriber — macOS Fn / Globe Key Global Listener
  - **class `FnKeyListener`**
    - `def __init__(self, toggle_callback)`
    - `def start(self)`
    - `def _run(self)`
    - `def stop(self)`

### `backend/llm_cleaner.py`
  > Scriber — LLM Text Cleanup via Ollama
  - **class `LLMCleaner`**
    - `def __init__(self, model, host)`
    - `def _get_client(self)`
    - `async def aclose(self)`
    - `def remove_filler_words(self, text)`
    - `def normalize_text(self, text, custom_vocabulary, word_replacements, app_name)`
    - `def _apply_phonetic_fixes(self, text, app_name)`
    - `def _apply_custom_vocab(self, text, custom_vocabulary)`
    - `async def cleanup(self, raw_text, mode, custom_vocabulary, word_replacements, app_name)`
    - `def _sanitize_llm_output(self, cleaned, raw_text)`
    - `def _apply_replacements(self, text, replacements)`
    - `async def check_connection(self)`

### `backend/main.py`
  > Scriber — FastAPI Backend Server
  - **class `AppState`**
    - `def __init__(self)`
  - `async def broadcast(message)`
  - `def broadcast_from_thread(message)`
  - `def schedule_delayed_idle(delay)`
  - `async def start_recording()`
  - `async def stop_recording()`
  - `async def handle_toggle()`
  - `async def handle_fn_action(action)`
  - `def _wait_for_modifiers_release(timeout)`
  - `async def handle_paste_last()`
  - `async def _process_pipeline()`
  - `async def lifespan(app)`
  - `async def ws_endpoint(websocket)` [@app.websocket]
  - `async def health()` [@app.get]
  - `async def api_stats()` [@app.get]
  - `async def api_audio_devices()` [@app.get]
  - `async def api_history(limit, offset)` [@app.get]
  - `async def api_delete(row_id)` [@app.delete]
  - `async def api_clear()` [@app.delete]
  - `async def api_get_config()` [@app.get]
  - `async def api_update_config(body)` [@app.post]
  - `async def api_paste_last()` [@app.post]

### `backend/streaming_transcriber.py`
  > Scriber — Dictation Pipeline Orchestrator
  - **class `StreamingTranscriber`**
    - `def __init__(self, transcriber, cleaner, custom_vocabulary, word_replacements, app_name, mode, llm_enabled, target_app, restore_clipboard, restore_delay)`
    - `def _is_silence_or_hallucination(self, text)`
    - `async def finalize(self, full_audio_np, auto_paste)`

### `backend/transcriber.py`
  > Scriber — Whisper Transcription Engine
  - `def _filter_trailing_phantom_segments(segments, audio_np, sample_rate)`
  - `def has_repetition_loop(text)`
  - `def is_hallucination(text, custom_vocabulary)`
  - **class `Transcriber`**
    - `def __init__(self, model_size)`
    - `def is_ready(self)`
    - `def load_model(self, model_size)`
    - `def _build_initial_prompt(self, custom_vocabulary)`
    - `def transcribe(self, audio_source, custom_vocabulary)`

## ⚡ Electron & Frontend (`main.js`, `preload.js`, `src/`)

### `main.js`
  > Scriber — Electron Main Process
  - *IPC Receive:* `ipcMain.on('clear-history')`
  - *IPC Receive:* `ipcMain.on('delete-entry')`
  - *IPC Receive:* `ipcMain.on('fetch-audio-devices')`
  - *IPC Receive:* `ipcMain.on('fetch-history')`
  - *IPC Receive:* `ipcMain.on('fetch-stats')`
  - *IPC Receive:* `ipcMain.on('request-duration')`
  - *IPC Receive:* `ipcMain.on('request-health')`
  - *IPC Receive:* `ipcMain.on('show-main-window')`
  - *IPC Receive:* `ipcMain.on('toggle-recording')`
  - *IPC Receive:* `ipcMain.on('update-config')`
  - `function createPNGBuffer(width, height, drawFn)`
  - `function chunk(type, data)`
  - `function crc32(buf)`
  - `function setPixel(buf, w, x, y, r, g, b, a = 255)`
  - `function makeTrayIcon(state)`
  - `function updateTrayIcon(state)`
  - `function secureWebContents(win)`
  - `function createWidgetWindow()`
  - `function showWidget()`
  - `function hideWidget()`
  - `function createMainWindow()`
  - `function buildTrayContextMenu()`
  - `function setOptionSpaceShortcut(enabled)`
  - `function createTray()`
  - `function cleanupStaleBackendOnPort()`
  - `function spawnPythonBackend()`
  - `function handlePyStream(stream, data)`
  - `function connectWebSocket()`
  - `function scheduleReconnect()`
  - `function sendWS(data)`
  - `function sendToggle()`
  - `function sendPasteLast()`
  - `function handleBackendMessage(msg)`
  - `function sendToAllRenderers(channel, data)`
  - `function setupIPC()`
  - `function stopBackendProcess()`
  - `function gracefulShutdown()`

### `preload.js`
  > Scriber — Electron Preload Script
  - *Bridge:* `scriber.clearHistory()` ↔ `clear-history`
  - *Bridge:* `scriber.deleteEntry()` ↔ `delete-entry`
  - *Bridge:* `scriber.fetchAudioDevices()` ↔ `fetch-audio-devices`
  - *Bridge:* `scriber.fetchHistory()` ↔ `fetch-history`
  - *Bridge:* `scriber.fetchStats()` ↔ `fetch-stats`
  - *Bridge:* `scriber.onAudioDevicesUpdate()` ↔ `audio-devices-update`
  - *Bridge:* `scriber.onAudioLevel()` ↔ `audio-level`
  - *Bridge:* `scriber.onConfigChange()` ↔ `config-change`
  - *Bridge:* `scriber.onDuration()` ↔ `duration`
  - *Bridge:* `scriber.onHealthUpdate()` ↔ `health-update`
  - *Bridge:* `scriber.onHistoryUpdate()` ↔ `history-update`
  - *Bridge:* `scriber.onStateChange()` ↔ `state-change`
  - *Bridge:* `scriber.onStatsUpdate()` ↔ `stats-update`
  - *Bridge:* `scriber.requestDuration()` ↔ `request-duration`
  - *Bridge:* `scriber.requestHealth()` ↔ `request-health`
  - *Bridge:* `scriber.showMainWindow()` ↔ `show-main-window`
  - *Bridge:* `scriber.toggleRecording()` ↔ `toggle-recording`
  - *Bridge:* `scriber.updateConfig()` ↔ `update-config`

### `src/renderer.js`
  > Scriber — Main Dashboard Renderer
  - `function switchView(viewName)`
  - `function updateStats(stats)`
  - `function renderFilteredHistory()`
  - `function updateStatusBadge(state, extra = {})`
  - `function renderHistory(items)`
  - `function getDateLabel(date)`
  - `function formatTime(date)`
  - `function escapeHtml(str)`
  - `function showToast(message)`
  - `function renderVocabularyTags(vocabList)`
  - `function addVocabularyTerm()`
  - `function removeVocabularyTerm(index)`
  - `function renderReplacements(replacements)`
  - `function addReplacement()`
  - `function renderAudioDevices(data, selectedId = null)`
  - `function applyConfig(config)`
  - `function sendConfigUpdate(key, value)`

### `src/widget.js`
  > Scriber — Floating Widget Renderer
  - `function getAudioContext()`
  - `function playTone(freq, duration = 0.12, vol = 0.05)`
  - `function playStartSound()`
  - `function playDoneSound()`
  - `function playErrorSound()`
  - `function startTimer()`
  - `function stopTimer()`
  - `function updateAppBadge(appInfo, mode)`
  - `function setState(state, extra = {})`
  - `function updateAudioBars(level)`