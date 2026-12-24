/**
 * Scriber — Electron Main Process
 *
 * Responsibilities:
 *  - Spawn the Python backend as a child process
 *  - Connect to the backend via WebSocket
 *  - Register global hotkey (Option+Space)
 *  - Manage the tray icon, floating widget, and main window
 *  - Relay state/level updates to renderers via IPC
 */

const {
  app,
  BrowserWindow,
  Tray,
  Menu,
  globalShortcut,
  nativeImage,
  ipcMain,
  screen,
  shell,
} = require('electron');
const { spawn, execFileSync } = require('child_process');
const path = require('path');
const zlib = require('zlib');
const WebSocket = require('ws');
const http = require('http');

// ─── Globals ─────────────────────────────────────────────────────────
let tray = null;
let mainWindow = null;
let widgetWindow = null;
let pythonProcess = null;
let ws = null;
let currentState = 'idle';
let reconnectTimer = null;
let hideWidgetTimer = null;

const BACKEND_PORT = 58932;
const BACKEND_URL = `http://127.0.0.1:${BACKEND_PORT}`;
const WS_URL = `ws://127.0.0.1:${BACKEND_PORT}/ws`;

// Ensure audio plays reliably in frameless background HUD windows without user gesture blocking
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required');
app.commandLine.appendSwitch('log-level', '3');

// ─── Single Instance Guard ───────────────────────────────────────────
const gotTheLock = app.requestSingleInstanceLock();
if (!gotTheLock) {
  console.log('[Scriber] Another instance is already running. Exiting.');
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });
}

// ─── PNG Icon Generator ──────────────────────────────────────────────
// Creates simple tray icons programmatically (no external files needed)

function createPNGBuffer(width, height, drawFn) {
  const pixels = Buffer.alloc(width * height * 4, 0);
  drawFn(pixels, width, height);

  // Build raw scanlines with filter byte
  const rawBuf = Buffer.alloc(height * (1 + width * 4));
  for (let y = 0; y < height; y++) {
    rawBuf[y * (1 + width * 4)] = 0; // filter: None
    for (let x = 0; x < width; x++) {
      const src = (y * width + x) * 4;
      const dst = y * (1 + width * 4) + 1 + x * 4;
      rawBuf[dst] = pixels[src];
      rawBuf[dst + 1] = pixels[src + 1];
      rawBuf[dst + 2] = pixels[src + 2];
      rawBuf[dst + 3] = pixels[src + 3];
    }
  }

  const compressed = zlib.deflateSync(rawBuf);

  function chunk(type, data) {
    const typeBuf = Buffer.from(type);
    const len = Buffer.alloc(4);
    len.writeUInt32BE(data.length);
    const crcInput = Buffer.concat([typeBuf, data]);
    const crcVal = crc32(crcInput);
    const crcBuf = Buffer.alloc(4);
    crcBuf.writeUInt32BE(crcVal >>> 0);
    return Buffer.concat([len, typeBuf, data, crcBuf]);
  }

  const sig = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 6; // 8-bit RGBA
  return Buffer.concat([sig, chunk('IHDR', ihdr), chunk('IDAT', compressed), chunk('IEND', Buffer.alloc(0))]);
}

function crc32(buf) {
  let crc = 0xFFFFFFFF;
  for (let i = 0; i < buf.length; i++) {
    crc ^= buf[i];
    for (let j = 0; j < 8; j++) {
      crc = (crc >>> 1) ^ (crc & 1 ? 0xEDB88320 : 0);
    }
  }
  return (crc ^ 0xFFFFFFFF) >>> 0;
}

function setPixel(buf, w, x, y, r, g, b, a = 255) {
  if (x < 0 || x >= w || y < 0 || y >= w) return;
  const off = (y * w + x) * 4;
  buf[off] = r; buf[off + 1] = g; buf[off + 2] = b; buf[off + 3] = a;
}

function makeTrayIcon(state) {
  const s = 22;
  return createPNGBuffer(s, s, (px, w, h) => {
    // Draw 3-bar waveform icon
    const color = state === 'listening' ? [239, 68, 68] : [0, 0, 0]; // red when recording, black for template
    const alpha = 255;
    const cx = Math.floor(w / 2);

    // Center bar (tallest)
    for (let y = 4; y <= 17; y++) { setPixel(px, w, cx, y, ...color, alpha); setPixel(px, w, cx + 1, y, ...color, alpha); }
    // Left bar
    for (let y = 7; y <= 14; y++) { setPixel(px, w, cx - 4, y, ...color, alpha); setPixel(px, w, cx - 3, y, ...color, alpha); }
    // Right bar
    for (let y = 7; y <= 14; y++) { setPixel(px, w, cx + 4, y, ...color, alpha); setPixel(px, w, cx + 5, y, ...color, alpha); }
    // Far left bar
    for (let y = 9; y <= 12; y++) { setPixel(px, w, cx - 7, y, ...color, alpha); setPixel(px, w, cx - 6, y, ...color, alpha); }
    // Far right bar
    for (let y = 9; y <= 12; y++) { setPixel(px, w, cx + 7, y, ...color, alpha); setPixel(px, w, cx + 8, y, ...color, alpha); }
  });
}

function updateTrayIcon(state) {
  if (!tray) return;
  const buf = makeTrayIcon(state);
  const img = nativeImage.createFromBuffer(buf, { width: 22, height: 22 });
  if (state !== 'listening') img.setTemplateImage(true);
  tray.setImage(img);
}

// ─── Window Creation ─────────────────────────────────────────────────

function secureWebContents(win) {
  if (!win || !win.webContents) return;
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https:') || url.startsWith('http:')) {
      shell.openExternal(url);
    }
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (event, url) => {
    if (!url.startsWith('file://')) {
      event.preventDefault();
      if (url.startsWith('https:') || url.startsWith('http:')) {
        shell.openExternal(url);
      }
    }
  });
}

const WIDGET_WIDTH = 500;
const WIDGET_HEIGHT = 56;

function createWidgetWindow() {
  const display = screen.getPrimaryDisplay();
  const { width: screenW } = display.workAreaSize;

  widgetWindow = new BrowserWindow({
    width: WIDGET_WIDTH,
    height: WIDGET_HEIGHT,
    x: Math.round(screenW / 2 - WIDGET_WIDTH / 2),
    y: 16,
    frame: false,
    transparent: true,
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    hasShadow: false,
    focusable: false,
    show: false,
    hiddenInMissionControl: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  widgetWindow.loadFile(path.join(__dirname, 'src', 'widget.html'));
  widgetWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
  widgetWindow.setAlwaysOnTop(true, 'screen-saver', 1);
  secureWebContents(widgetWindow);
}

function showWidget() {
  if (!widgetWindow || widgetWindow.isDestroyed()) return;
  try {
    const cursor = screen.getCursorScreenPoint();
    const activeDisplay = screen.getDisplayNearestPoint(cursor);
    const { x: dispX, y: dispY, width: dispW } = activeDisplay.bounds;
    const targetX = Math.round(dispX + (dispW - WIDGET_WIDTH) / 2);
    const targetY = dispY + 16;

    widgetWindow.setPosition(targetX, targetY, false);
    widgetWindow.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
    widgetWindow.setAlwaysOnTop(true, 'screen-saver', 1);
    if (!widgetWindow.isVisible()) {
      widgetWindow.showInactive();
    }
  } catch (err) {
    console.error('[Scriber] Failed to show widget:', err);
  }
}

function hideWidget() {
  if (!widgetWindow || widgetWindow.isDestroyed()) return;
  // Defense-in-depth: Never hide widget if actively listening or processing
  if (currentState === 'listening' || currentState === 'processing') return;
  try {
    widgetWindow.hide();
  } catch {}
}

function createMainWindow() {
  mainWindow = new BrowserWindow({
    width: 940,
    height: 700,
    minWidth: 720,
    minHeight: 520,
    show: false,
    titleBarStyle: 'hiddenInset',
    vibrancy: 'under-window',
    visualEffectState: 'active',
    trafficLightPosition: { x: 18, y: 18 },
    backgroundColor: '#00000000',
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  mainWindow.loadFile(path.join(__dirname, 'src', 'index.html'));
  secureWebContents(mainWindow);

  mainWindow.on('show', () => {
    app.dock?.show();
    ipcMain.emit('fetch-audio-devices');
    ipcMain.emit('fetch-history');
    ipcMain.emit('request-health');
  });

  mainWindow.on('hide', () => {
    app.dock?.hide();
  });

  mainWindow.on('focus', () => {
    ipcMain.emit('fetch-audio-devices');
  });

  mainWindow.on('close', (e) => {
    if (!app.isQuitting) {
      e.preventDefault();
      mainWindow.hide();
    }
  });
}

// ─── Tray ────────────────────────────────────────────────────────────

let optionSpaceEnabled = false;

function buildTrayContextMenu() {
  const toggleLabel = optionSpaceEnabled
    ? 'Toggle Recording  (Fn / ⌥ Space)'
    : 'Toggle Recording  (Fn)';
  return Menu.buildFromTemplate([
    { label: 'Scriber', enabled: false },
    { type: 'separator' },
    { label: toggleLabel, click: () => sendToggle() },
    { label: 'Paste Last Dictation  (⌥ ⇧ V)', click: () => sendPasteLast() },
    { label: 'Open Scriber', click: () => { mainWindow.show(); mainWindow.focus(); } },
    { type: 'separator' },
    { label: 'Quit Scriber', click: () => { app.isQuitting = true; app.quit(); } },
  ]);
}

function setOptionSpaceShortcut(enabled) {
  const want = Boolean(enabled);
  if (want === optionSpaceEnabled && globalShortcut.isRegistered('Alt+Space') === want) {
    return;
  }
  optionSpaceEnabled = want;
  try {
    if (want) {
      if (!globalShortcut.isRegistered('Alt+Space')) {
        const ok = globalShortcut.register('Alt+Space', () => {
          sendToggle();
        });
        console.log(`[Scriber] Global shortcut Alt+Space registered: ${ok}`);
      }
    } else {
      if (globalShortcut.isRegistered('Alt+Space')) {
        globalShortcut.unregister('Alt+Space');
        console.log('[Scriber] Global shortcut Alt+Space unregistered');
      }
    }
  } catch (err) {
    console.warn('[Scriber] Alt+Space shortcut toggle error:', err);
  }
  if (tray) {
    tray.setContextMenu(buildTrayContextMenu());
  }
}

function createTray() {
  const buf = makeTrayIcon('idle');
  const img = nativeImage.createFromBuffer(buf, { width: 22, height: 22 });
  img.setTemplateImage(true);
  tray = new Tray(img);

  tray.setToolTip('Scriber — Voice to Text');
  tray.setContextMenu(buildTrayContextMenu());
  tray.on('click', () => { mainWindow.show(); mainWindow.focus(); });
}

// ─── Python Backend ──────────────────────────────────────────────────

let backendCrashCount = 0;
const MAX_BACKEND_CRASHES = 5;

function cleanupStaleBackendOnPort() {
  if (process.platform !== 'darwin' && process.platform !== 'linux') return;
  try {
    const out = execFileSync('lsof', ['-ti', `:${BACKEND_PORT}`], { encoding: 'utf8', timeout: 1500 }).trim();
    if (!out) return;
    const pids = out.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    for (const pid of pids) {
      if (Number(pid) === process.pid) continue;
      let cmd = '';
      try {
        cmd = execFileSync('ps', ['-p', pid, '-o', 'command='], { encoding: 'utf8', timeout: 1000 }).trim();
      } catch {}
      if (cmd.includes('backend/main.py') || cmd.includes('Scriber')) {
        console.log(`[Scriber] 🧹 Cleaning up stale backend process PID ${pid} on port ${BACKEND_PORT}`);
        try { process.kill(Number(pid), 'SIGTERM'); } catch {}
        try { execFileSync('sleep', ['0.4']); } catch {}
        try { process.kill(Number(pid), 0); process.kill(Number(pid), 'SIGKILL'); } catch {}
      }
    }
  } catch {
    // lsof exits 1 when no process is listening on the port — expected in normal startup
  }
}

function spawnPythonBackend() {
  cleanupStaleBackendOnPort();

  const venvPython = path.join(__dirname, 'backend', 'venv', 'bin', 'python3');
  const mainPy = path.join(__dirname, 'backend', 'main.py');
  const spawnTime = Date.now();

  pythonProcess = spawn(venvPython, [mainPy], {
    cwd: path.join(__dirname, 'backend'),
    stdio: ['ignore', 'pipe', 'pipe'],
    env: { ...process.env, SCRIBER_PARENT_PID: String(process.pid) },
  });

  function handlePyStream(stream, data) {
    const text = data.toString();
    if (!text.includes('PaMacCore') && !text.includes('Audio Hardware: Unknown Property')) {
      stream.write(`[py] ${text}`);
      return;
    }
    // Defense-in-depth: Filter out benign PortAudio AUHAL C-level property probe warnings
    const lines = text.split(/\r?\n/);
    const valid = lines.filter(l => l.trim().length > 0 && !l.includes('PaMacCore') && !l.includes('Audio Hardware: Unknown Property'));
    if (valid.length > 0) {
      stream.write(`[py] ${valid.join('\n')}\n`);
    }
  }

  pythonProcess.stdout.on('data', (d) => handlePyStream(process.stdout, d));
  pythonProcess.stderr.on('data', (d) => handlePyStream(process.stderr, d));
  pythonProcess.on('exit', (code) => {
    console.log(`[Scriber] Python backend exited with code ${code}`);
    pythonProcess = null;
    if (app.isQuitting) return;

    const uptimeMs = Date.now() - spawnTime;
    if (uptimeMs < 5000) {
      backendCrashCount += 1;
    } else {
      backendCrashCount = 0;
    }

    if (backendCrashCount >= MAX_BACKEND_CRASHES) {
      console.error(`[Scriber] ❌ Python backend crashed ${backendCrashCount} times consecutively (<5s uptime). Halting auto-restart.`);
      return;
    }
    // Auto-restart after a brief delay
    setTimeout(spawnPythonBackend, 2000);
  });
}

// ─── WebSocket Connection ────────────────────────────────────────────

let hasEverConnected = false;

function connectWebSocket() {
  if (ws) {
    try { ws.close(); } catch {}
    ws = null;
  }

  ws = new WebSocket(WS_URL);

  ws.on('open', () => {
    hasEverConnected = true;
    console.log('[Scriber] WebSocket connected to backend');
    if (reconnectTimer) { clearInterval(reconnectTimer); reconnectTimer = null; }
  });

  ws.on('message', (raw) => {
    try {
      const msg = JSON.parse(raw.toString());
      handleBackendMessage(msg);
    } catch {}
  });

  ws.on('close', () => {
    if (hasEverConnected) {
      console.log('[Scriber] WebSocket disconnected, reconnecting in 2s…');
    }
    scheduleReconnect();
  });

  ws.on('error', () => {
    scheduleReconnect();
  });
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  const interval = hasEverConnected ? 2000 : 2500;
  reconnectTimer = setInterval(() => {
    if (!ws || ws.readyState === WebSocket.CLOSED) {
      connectWebSocket();
    }
  }, interval);
}

function sendWS(data) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(data));
  }
}

function sendToggle() {
  sendWS({ type: 'toggle_recording' });
}

function sendPasteLast() {
  console.log('[Scriber] ⌥⇧V triggered — requesting paste_last');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'paste_last' }));
  } else {
    fetch(`${BACKEND_URL}/api/paste-last`, { method: 'POST', signal: AbortSignal.timeout(3000) }).catch(() => {});
  }
}

// ─── Handle Messages from Backend ────────────────────────────────────

function handleBackendMessage(msg) {
  switch (msg.type) {
    case 'init':
    case 'state':
      currentState = msg.state;
      updateTrayIcon(msg.state);

      // Show/hide widget
      if (msg.state === 'listening' || msg.state === 'processing' || msg.state === 'done') {
        if (hideWidgetTimer) {
          clearTimeout(hideWidgetTimer);
          hideWidgetTimer = null;
        }
        showWidget();
      } else if (msg.state === 'idle') {
        if (hideWidgetTimer) clearTimeout(hideWidgetTimer);
        hideWidgetTimer = setTimeout(() => {
          hideWidgetTimer = null;
          if (currentState === 'idle') {
            hideWidget();
          }
        }, 400);
      } else if (msg.state === 'error') {
        if (hideWidgetTimer) clearTimeout(hideWidgetTimer);
        showWidget();
        hideWidgetTimer = setTimeout(() => {
          hideWidgetTimer = null;
          if (currentState === 'error' || currentState === 'idle') {
            hideWidget();
          }
        }, 3000);
      }

      // Relay to renderers
      sendToAllRenderers('state-change', msg);
      if (msg.audio_devices) {
        sendToAllRenderers('audio-devices-update', msg.audio_devices);
      }
      if (msg.stats) {
        sendToAllRenderers('stats-update', msg.stats);
      }
      if (msg.config && typeof msg.config.option_space_enabled === 'boolean') {
        setOptionSpaceShortcut(msg.config.option_space_enabled);
      }
      if (msg.state === 'done') {
        ipcMain.emit('fetch-stats');
      }
      break;

    case 'audio_level':
      sendToAllRenderers('audio-level', msg);
      break;

    case 'duration':
      sendToAllRenderers('duration', msg);
      break;

    case 'config':
      if (msg.config && typeof msg.config.option_space_enabled === 'boolean') {
        setOptionSpaceShortcut(msg.config.option_space_enabled);
      }
      sendToAllRenderers('config-change', msg);
      break;

    case 'audio_devices_update':
      if (msg.audio_devices) {
        sendToAllRenderers('audio-devices-update', msg.audio_devices);
      }
      break;

    default:
      break;
  }
}

function sendToAllRenderers(channel, data) {
  [mainWindow, widgetWindow].forEach((win) => {
    if (win && !win.isDestroyed()) {
      try { win.webContents.send(channel, data); } catch {}
    }
  });
}

// ─── IPC Handlers (Renderer → Main) ─────────────────────────────────

function setupIPC() {
  ipcMain.on('toggle-recording', () => sendToggle());
  ipcMain.on('request-duration', () => sendWS({ type: 'get_duration' }));

  ipcMain.on('show-main-window', () => {
    if (mainWindow) { mainWindow.show(); mainWindow.focus(); }
  });

  // REST-backed actions (history, stats, config) with 3s timeout to protect UI thread
  ipcMain.on('fetch-history', async () => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/history`, { signal: AbortSignal.timeout(3000) });
      const data = await res.json();
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('history-update', data);
      }
    } catch {}
    ipcMain.emit('fetch-stats');
  });

  ipcMain.on('fetch-stats', async () => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/stats`, { signal: AbortSignal.timeout(3000) });
      const data = await res.json();
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('stats-update', data);
      }
    } catch {}
  });

  ipcMain.on('fetch-audio-devices', async () => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/audio-devices`, { signal: AbortSignal.timeout(3000) });
      const data = await res.json();
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('audio-devices-update', data);
      }
    } catch {}
  });

  ipcMain.on('delete-entry', async (_e, id) => {
    try {
      await fetch(`${BACKEND_URL}/api/history/${id}`, { method: 'DELETE', signal: AbortSignal.timeout(3000) });
      ipcMain.emit('fetch-history');
      ipcMain.emit('fetch-stats');
    } catch {}
  });

  ipcMain.on('clear-history', async () => {
    try {
      await fetch(`${BACKEND_URL}/api/history`, { method: 'DELETE', signal: AbortSignal.timeout(3000) });
      ipcMain.emit('fetch-history');
      ipcMain.emit('fetch-stats');
    } catch {}
  });

  ipcMain.on('update-config', async (_e, cfg) => {
    if (cfg && typeof cfg.option_space_enabled === 'boolean') {
      setOptionSpaceShortcut(cfg.option_space_enabled);
    }
    try {
      await fetch(`${BACKEND_URL}/api/config`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(cfg),
        signal: AbortSignal.timeout(3000),
      });
    } catch {}
  });

  ipcMain.on('request-health', async () => {
    try {
      const res = await fetch(`${BACKEND_URL}/api/health`, { signal: AbortSignal.timeout(3000) });
      const data = await res.json();
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.webContents.send('health-update', data);
      }
    } catch {}
  });
}

function stopBackendProcess() {
  return new Promise((resolve) => {
    if (!pythonProcess) {
      resolve();
      return;
    }
    const proc = pythonProcess;
    pythonProcess = null;
    let settled = false;
    const done = () => {
      if (!settled) {
        settled = true;
        resolve();
      }
    };
    proc.once('exit', done);
    try {
      proc.kill('SIGTERM');
    } catch {
      done();
      return;
    }
    setTimeout(() => {
      try {
        if (!proc.killed) proc.kill('SIGKILL');
      } catch {}
      setTimeout(done, 150);
    }, 800);
  });
}

// ─── App Lifecycle ───────────────────────────────────────────────────

app.whenReady().then(() => {
  // Hide dock icon — we're a menu-bar app
  app.dock?.hide();

  createTray();
  createWidgetWindow();
  createMainWindow();
  setupIPC();

  // Option+Space (⌥ Space) is now optional and synced from config (option_space_enabled)
  // so it never steals Option+Space from other apps when disabled.
  // Hardware Fn key is monitored directly by the Python backend via Quartz!

  // Register global hotkey: Option+Shift+V (⌥ ⇧ V — re-paste last dictation without touching clipboard)
  const pasteLastRegistered = globalShortcut.register('Alt+Shift+V', () => {
    sendPasteLast();
  });
  console.log(`[Scriber] Global shortcut Alt+Shift+V registered: ${pasteLastRegistered}`);

  // Spawn Python backend
  spawnPythonBackend();

  // Connect to backend WebSocket after giving Python & MLX GPU pre-warming ~5 seconds to initialize
  setTimeout(connectWebSocket, 5000);
});

app.on('will-quit', () => {
  globalShortcut.unregisterAll();
  stopBackendProcess();
  if (ws) {
    try { ws.close(); } catch {}
  }
});

app.on('before-quit', () => {
  app.isQuitting = true;
  stopBackendProcess();
});

async function gracefulShutdown() {
  if (app.isQuitting) return;
  app.isQuitting = true;
  globalShortcut.unregisterAll();
  if (ws) {
    try { ws.close(); } catch {}
  }
  await stopBackendProcess();
  process.exit(0);
}

process.on('SIGINT', () => { gracefulShutdown(); });
process.on('SIGTERM', () => { gracefulShutdown(); });

app.on('window-all-closed', (e) => {
  // Don't quit on window close — keep running in tray
  e.preventDefault?.();
});

app.on('activate', () => {
  if (mainWindow) {
    mainWindow.show();
    mainWindow.focus();
  }
});
