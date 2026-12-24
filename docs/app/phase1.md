# Phase 1: Streamlit views as desktop app panels

(Historical: the work brief for the three parallel agent groups of phase 1.
The Streamlit sources it refers to have since been removed.)

Three groups are done in parallel. Each group touches ONLY its own files.
Read first: CLAUDE.md, docs/app/plan.md.

## Groups and files

| Group | Streamlit source (read, do not change) | Backend | UI |
|---|---|---|---|
| A fin | ui/views/fa.py, rv.py, comp.py, earn.py, insd.py, hds.py, cmp.py, dcf.py | `src/mgterminal/api/routes_fin.py`, `src/mgterminal/services/fin.py`, `tests/test_api_fin.py` | `app/src/panels/fin/*`, `app/src/api/fin.ts` |
| B chain | ui/views/splc.py, shock.py, themes.py, crit.py, conc.py, ui/network.py | `routes_chain.py`, `services/chain.py`, `tests/test_api_chain.py` | `app/src/panels/chain/*`, `app/src/api/chain.ts` |
| C market | ui/views/market.py, calendar.py, signals.py (+ screen) | `routes_market.py`, `services/market.py`, `tests/test_api_market.py` | `app/src/panels/market/*`, `app/src/api/market.ts` |

Shared files are READ ONLY: `api/app.py`, `api/context.py`,
`services/data.py`, `services/store.py`, `services/cache.py`,
`app/src/panels/common.tsx`, `app/src/components/*`, `app/src/lib/*`,
`app/src/api/client.ts|hooks.ts|types.ts`, `app/src/workspace/*`, `ui/*`.
If a shared file needs a change, record it in the report - do not make it.

## Backend

- `build(ctx: ApiContext) -> APIRouter` (api/context.py): `ctx.store()`,
  `ctx.company_for(ticker)` (404), `ctx.cik_of(company)`. `Errors().fetch(...)`
  collects external source errors into the response (`"errors": [...]`),
  `parallel(...)` runs slow fetches in parallel (SEC fetches in one job: rate
  limit 10/s).
- Paths: company panels `/api/company/{ticker}/<name>`, market panels `/api/market/<name>`.
- The API process must NOT import Streamlit: do not import `mgterminal.ui.views`,
  `ui.loaders`, `ui.components` or `ui.app` (they import streamlit). The pure
  `ui/finance.py`, `ui/network.py`, `ui/theme.py`, `ui/tradingview.py` may be
  imported. Logic needed from the Streamlit views is moved into the group's
  `services/<group>.py` (cache: `services.cache.ttl_cache`) - the Streamlit view
  does not need to change.
- Responses: raw values as numbers (tables sort by them), formatting in the UI
  with `lib/format.ts`. Ready texts (e.g. "raise 0.01 -> 0.25 $") may be returned
  as is.
- Tests: fastapi TestClient + the real snapshot (see tests/test_api.py: fixtures,
  skip if there is no database), external fetches (Yahoo, SEC) replaced with
  canned responses. A test must not make network requests.
- Try it on a real backend on your own port: A 8771, B 8772, C 8773
  (`python -m mgterminal api --port 87xx`), curl, and SHUT IT DOWN at the end.

## UI

- Panel = a React component `IDockviewPanelProps<PanelParams>`; register it in the
  `panels/<group>/index.ts` list as a `PanelDef` object (panels/types.ts): id, code
  (command line code, unique, terminal style), title, description, group, scope
  ("company" / "market"), component.
- Company: `usePanelTicker(params)`. A click that switches the company (map, table
  row): `setPanelTicker(params, api, ticker)` - in a linked panel the whole group
  follows.
- The panel's own settings (e.g. horizon, radius) go in the panel parameters:
  `api.updateParameters({ ...params, x })` - they are saved with the workspace.
- Data: TanStack Query in the group's own `api/<group>.ts` file (`apiGet` from client.ts).
- Components: `components/EChart.tsx` (all charts, theme ready),
  `components/DataTable.tsx` (all tables: columns with FormatKind formatting),
  `panels/common.tsx` (PanelBody, Loading, ErrorNote, SectionLabel, SourceErrors).
  Tailwind colours: bg, surface, surface-2, border, border-strong, ink, muted, faint,
  accent, link, up, down; the class `num` = tabular numbers.
- A panel must also work small (e.g. 400 x 300 px): charts fill the space, tables
  scroll, no fixed widths.
- (At the time: UI text in Finnish without non-ASCII letters. The app has since
  been translated to English.)

## Definition of done

1. `python -m pytest -q` passes (the whole project).
2. `cd app && npx tsc -p tsconfig.json --noEmit && npx vitest run && npx vite build` passes.
3. Every panel of the group returns data for NVDA (or the market) on a real backend.
4. Report: panels (id, code), paths, deviations, known gaps.
   NO commits (the main agent merges and commits).
