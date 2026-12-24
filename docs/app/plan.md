# MG Terminal desktop app: plan

Decided with the user on 2026-10-13. The Streamlit version (`src/mgterminal/ui/`)
stays alongside until the new one covers all 18 views. (It was removed on
2026-10-13 once it did.)

## Choices

| Topic | Choice |
|---|---|
| Window | Electron |
| UI | Vite + React + TypeScript, shadcn/ui-style components + Tailwind 4 |
| Workspace | Panels from the start: dockview (draggable, splittable, stackable, saved layout) |
| Link groups | From the start: a panel colour code; panels of the same group follow the same company |
| Price chart | TradingView widget only |
| Data | TanStack Query (cache, prefetch) |
| Command line | cmdk |
| Backend | FastAPI (`src/mgterminal/api/`), the same Python core |

## Architecture

```
Electron main  --starts-->  python -m mgterminal api --port P --token T
   |  (waits for /api/health)
   v
BrowserWindow (renderer: React)  --HTTP + X-MGT-Token-->  FastAPI 127.0.0.1:P
   preload: window.mgt = { apiBase, token, loadWorkspace, saveWorkspace }
```

- The backend listens only on 127.0.0.1 and requires the `X-MGT-Token` header
  if a token is given. In development (no token) CORS allows
  `http://localhost:5173`.
- Renderer: `contextIsolation: true`, `nodeIntegration: false`, `sandbox: true`.
- Workspaces are saved in Electron's `userData` folder as a JSON file.
- Data (`data/`) stays in the project folder; it is not packaged.

## Directories

```
app/                         Electron + React (own package.json)
  electron/main.cjs          window, backend startup, workspace saving
  electron/preload.cjs       window.mgt
  src/                       React
    api/                     fetch client and types (matches the contract below)
    workspace/               dockview, link groups, workspaces
    panels/                  one file per panel type
    components/ui/           shadcn-style base components
src/mgterminal/api/          FastAPI
src/mgterminal/services/     data fetches independent of Streamlit, TTL cache
```

## API contract (phase 0)

All paths start with `/api`. Amounts and metrics are returned both raw
(`value`) and preformatted (`text`, with the same functions as the Python side:
`ui/finance.py` format_*), so formatting is not duplicated in TypeScript.
Missing = `null` / `"–"`.

| Path | Response |
|---|---|
| `GET /api/health` | `{"ok": true}` |
| `GET /api/companies` | `[{"ticker","name","cik","id"}]` listed companies, by ticker |
| `GET /api/company/{ticker}/header` | `{"ticker","name","exchange","sic_description","fiscal_year","tv_symbol","quote":[{"key","label","value","text"}]}` - quote: price, day change, market cap, P/E (the label says TTM/FY), EV/revenue, FCF yield |
| `GET /api/company/{ticker}/metrics` | `{"metrics":[{"label","text","delta"}], "events":[{"label","text","delta"}]}` - the overview's metrics row and events row (next earnings, dividend, target price, analysts) |
| `GET /api/company/{ticker}/news` | `[{"title","url","publisher","published"}]` (published = epoch s) |
| `GET /api/company/{ticker}/filings` | `[{"date","form","labels":[...],"important":bool,"url"}]` 8-K |
| `GET /api/company/{ticker}/network?radius=1&min_confidence=0.3&types=supplier,customer,...` | `{"html": "<vis.js page>", "nodes": int, "direct": int}` - the same picture as the old supply chain view (ui/network.render_network). Default types: all except subsidiary |

Errors: 404 for an unknown ticker (`{"detail": "..."}`), an external source error
-> the field is `null` and `"errors": ["News: ..."]` in the response, not 500.

## Panel model

Panel = `{ id, type, link: "red"|"blue"|"green"|"amber"|null, ticker }`.
A linked panel reads the company from its group, an unlinked one from its own
`ticker` field. Command line: `nvda` switches the company of the active panel's
group; `nvda splc` opens a new panel. Phase 0 panels: Price (TradingView),
Key metrics, News, Filings, Supply chain.

## Phases

0. Foundation and trial (this): services, API, Electron, workspace, linking,
   command line, 5 panels. The user evaluates before phase 1.
1. The remaining views as panels in three parallel groups (agents).
2. Watchlist, settings, ready workspace templates, keyboard for everything.
3. Packaging: electron-builder + PyInstaller backend, desktop icon.

## Startup (phase 0)

```
cd app
npm install                      # once; Electron binary: node node_modules/electron/install.js
npm run build                    # React -> app/dist
npx electron .                   # starts the backend itself (random port + token)
```

Development (changes show immediately):

```
python -m mgterminal api --port 8765          # backend without a token
cd app && npm run dev                          # Vite localhost:5173 (also works in a browser)
set MGT_DEV_URL=http://localhost:5173 && set MGT_API_BASE=http://127.0.0.1:8765 && npx electron .
```

Note: the VS Code / Claude Code terminal sets `ELECTRON_RUN_AS_NODE=1`, which
makes Electron start as plain Node.js (`ipcMain` undefined). Unset the variable
before starting. The workspace is saved in `%APPDATA%\mg-terminal\workspace.json`,
the backend log in the same folder (`backend.log`).


## Status (2026-10-13 early morning)

| Phase | Status |
|---|---|
| 0 Foundation | done |
| 1 Views as panels | done: 27 panels (core 6, fin 8, chain 7, market 6). Missing: the extra sections of the old splc page (concentration gauges, country risk, margins, shared suppliers) - they fit as panels of their own |
| 2 Professional features | done: watchlist, templates Research/Earnings season/Market, named workspaces, Ctrl W / M / Tab / , / ?, settings |
| 3 Packaging | done: `app/release/0.2.0/MG Terminal Setup 0.2.0.exe` (108 MB), desktop and Start menu icon |

Deviation in phase 3: the Python backend is NOT packaged with PyInstaller. The
installed app runs the backend from the project's `.venv` and reads data from the
project's `data/` folder (the path is in `mgt-config.json`, written at build
time). Reason: packaging pandas/DuckDB/pyvis is fragile, and there is no benefit
on a single machine. If the project folder moves, rebuild the installer
(`npm run dist`).

## Usage

1. Install: `app/release/0.2.0/MG Terminal Setup 0.2.0.exe` (or start directly
   `app/release/0.2.0/win-unpacked/MG Terminal.exe`).
2. Start from the desktop icon. The first launch warms up the database (~5 s).
3. Type a ticker (e.g. `nvda`) anywhere -> Enter. `nvda fa` opens a panel.
4. Workspace menu: templates Research, Earnings season, Market; save your own by name.
5. The colour dot on a tab = link group. `?` = all shortcuts and panel codes.

A new installer: `cd app && npm run dist` (in the VS Code terminal, unset the
environment variable ELECTRON_RUN_AS_NODE first). Windows antivirus can lock a
freshly extracted Electron; that is why `electronDist` uses a local copy.


## Updates (from 0.3.0)

The installed app uses the project's latest UI build (`app/dist`) and watches for
changes: `app/dist`, `src/mgterminal/**/*.py`, `data/*.duckdb` and
`data/derived/*.parquet`. When something changes, an "Update available" button
appears in the top bar: the window reloads and the backend restarts (the
workspace is kept). A new install is needed only if the Electron part
(`app/electron/*`) changes. No electron-updater: it would need a release server,
and there is no benefit when the app is already tied to the project folder.

Test runs with Electron: always use a separate settings folder
(`electron . --user-data-dir=<temporary>`). Otherwise the test shares the user's
workspace (%APPDATA%\mg-terminal) and saves its own choices there, and the
single-instance lock closes the test if the user's app is open.
