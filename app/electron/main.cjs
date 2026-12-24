// Electron main process: starts the Python backend, opens the window and
// saves workspaces. The renderer gets no Node access; communication goes
// through the window.mgt interface in preload.cjs.
"use strict";

const { app, BrowserWindow, ipcMain, shell } = require("electron");
const { spawn } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const net = require("node:net");
const path = require("node:path");

// Project folder (data/ and .venv): the MGT_HOME environment variable, in an installed
// app the package's mgt-config.json (written at build time), otherwise
// in development the parent folder of app/.
function resolveRepo() {
  if (process.env.MGT_HOME) return process.env.MGT_HOME;
  if (app.isPackaged) {
    try {
      const cfg = JSON.parse(fs.readFileSync(path.join(process.resourcesPath, "mgt-config.json"), "utf8"));
      if (cfg.repo) return cfg.repo;
    } catch {
      // config file missing: the default below is used
    }
  }
  return path.resolve(__dirname, "..", "..");
}
const REPO = resolveRepo();
const PYTHON = process.env.MGT_PYTHON || path.join(REPO, ".venv", "Scripts", "python.exe");
const DEV_URL = process.env.MGT_DEV_URL;           // e.g. http://localhost:5173
const EXTERNAL_API = process.env.MGT_API_BASE;      // an already running backend (development)

const backend = { base: EXTERNAL_API || null, token: EXTERNAL_API ? "" : crypto.randomBytes(24).toString("hex"), proc: null };

function freePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const { port } = srv.address();
      srv.close(() => resolve(port));
    });
  });
}

async function waitHealthy(base, timeoutMs) {
  const until = Date.now() + timeoutMs;
  while (Date.now() < until) {
    try {
      const res = await fetch(`${base}/api/health`);
      if (res.ok) return true;
    } catch {
      // the backend is not listening yet
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  return false;
}

async function startBackend() {
  if (EXTERNAL_API) return waitHealthy(EXTERNAL_API, 5000);
  const port = await freePort();
  backend.base = `http://127.0.0.1:${port}`;
  backend.proc = spawn(PYTHON, ["-m", "mgterminal", "api", "--port", String(port), "--token", backend.token], {
    cwd: REPO,
    windowsHide: true,
    stdio: ["ignore", "pipe", "pipe"],
  });
  const log = fs.createWriteStream(path.join(app.getPath("userData"), "backend.log"), { flags: "a" });
  backend.proc.stdout.pipe(log);
  backend.proc.stderr.pipe(log);
  backend.proc.on("exit", (code) => {
    backend.proc = null;
    if (code) console.error(`backend exited with code ${code}`);
  });
  return waitHealthy(backend.base, 60000);
}

function stopBackend() {
  if (backend.proc) {
    backend.proc.kill();
    backend.proc = null;
  }
}

// --- Workspaces ------------------------------------------------------------------
const workspaceFile = () => path.join(app.getPath("userData"), "workspace.json");

ipcMain.on("mgt:config", (event) => {
  event.returnValue = { apiBase: backend.base, token: backend.token };
});
ipcMain.handle("mgt:workspace:load", () => {
  try {
    return JSON.parse(fs.readFileSync(workspaceFile(), "utf8"));
  } catch {
    return null;
  }
});
ipcMain.handle("mgt:workspace:save", (_event, data) => {
  const tmp = workspaceFile() + ".tmp";
  fs.writeFileSync(tmp, JSON.stringify(data));
  fs.renameSync(tmp, workspaceFile());
  return true;
});

// --- Window --------------------------------------------------------------------
function createWindow(ready) {
  const win = new BrowserWindow({
    width: 1600,
    height: 980,
    minWidth: 1000,
    minHeight: 640,
    backgroundColor: "#0a0d12",
    title: "MG Terminal",
    titleBarStyle: "hidden",
    titleBarOverlay: { color: "#0a0d12", symbolColor: "#8a94a6", height: 38 },
    show: false,
    webPreferences: {
      preload: path.join(__dirname, "preload.cjs"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });
  win.once("ready-to-show", () => win.show());

  // External links (news, SEC filings) to the default browser.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:\/\//.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (event, url) => {
    const own = DEV_URL ? url.startsWith(DEV_URL) : url.startsWith("file://");
    if (!own) {
      event.preventDefault();
      if (/^https?:\/\//.test(url)) shell.openExternal(url);
    }
  });

  if (!ready) {
    win.loadURL(
      "data:text/html;charset=utf-8," +
        encodeURIComponent(
          `<body style="background:#0a0d12;color:#e7eaf0;font:14px sans-serif;padding:48px">
           <h2>The backend did not start</h2><p>Log: ${app.getPath("userData")}\\backend.log</p></body>`,
        ),
    );
    return;
  }
  if (DEV_URL) win.loadURL(DEV_URL);
  else win.loadFile(uiIndex());
  mainWindow = win;
  watchForUpdates();
}

// --- Updates ----------------------------------------------------------------
// The installed app is tied to the project folder (backend from .venv, data
// from data/), so it also uses the project's latest UI build
// (app/dist). Changes in the project (UI, Python, database) are detected,
// and the top bar offers an update: the window reloads and the backend
// restarts. A new installation is needed only if the Electron part changes.
let mainWindow = null;
let updatePending = false;
let updateTimer;

function uiIndex() {
  const project = path.join(REPO, "app", "dist", "index.html");
  if (app.isPackaged && fs.existsSync(project)) return project;
  return path.join(__dirname, "..", "dist", "index.html");
}

function watchForUpdates() {
  if (DEV_URL || watchForUpdates.started) return;
  watchForUpdates.started = true;
  const targets = [
    { dir: path.join(REPO, "app", "dist"), recursive: true, accept: () => true },
    { dir: path.join(REPO, "src", "mgterminal"), recursive: true, accept: (f) => /\.py$/.test(f) },
    { dir: path.join(REPO, "data"), recursive: false, accept: (f) => /\.duckdb$/.test(f) },
    { dir: path.join(REPO, "data", "derived"), recursive: false, accept: (f) => /\.parquet$/.test(f) },
  ];
  for (const t of targets) {
    try {
      fs.watch(t.dir, { recursive: t.recursive }, (_event, file) => {
        if (!file || !t.accept(String(file)) || updatePending) return;
        // The build writes several files: notify only once the changes have stopped.
        clearTimeout(updateTimer);
        updateTimer = setTimeout(() => {
          updatePending = true;
          mainWindow?.webContents.send("mgt:update-available");
        }, 4000);
      });
    } catch {
      // the folder does not exist (e.g. data/derived): it is not watched
    }
  }
}

ipcMain.handle("mgt:apply-update", async () => {
  updatePending = false;
  if (!EXTERNAL_API) {
    stopBackend();
    await startBackend();
  }
  if (mainWindow && !DEV_URL) mainWindow.loadFile(uiIndex());
  else mainWindow?.reload();
  return true;
});

// One window at a time: a second launch brings the existing window
// to the front and does not start a second backend.
if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => {
    const [win] = BrowserWindow.getAllWindows();
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });
}

app.whenReady().then(async () => {
  const ready = await startBackend();
  createWindow(ready);
  app.on("activate", () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow(ready);
  });
});

app.on("window-all-closed", () => {
  stopBackend();
  if (process.platform !== "darwin") app.quit();
});
app.on("before-quit", stopBackend);
