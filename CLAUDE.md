# mgterminal — status and working notes

A network of relationships between companies, built from SEC EDGAR 10-K filings.
A lightweight take on the supply chain views of professional market terminals.
For personal use.

**Reply to the user in Finnish.** Code, comments, commits and documentation are
written in English, without non-ASCII letters (the Windows console does not
render them reliably).

---

## Autonomous work — binding rules

In the morning the day's runs are brainstormed and planned together
(`/paiva <ideas>`), then the user approves the runs and is not present.
The routine is in [.claude/skills/paiva/SKILL.md](.claude/skills/paiva/SKILL.md),
the day's state in `docs/daily/<date>.md`. These rules always apply, also when
the user is present:

1. **Work is done on a `dev/<date>` branch.** No commits or pushes to `main`.
   The user merges.
2. **Data is never deleted.** No deleting rows from the database, no deleting
   `data/cache/` or `data/backup/` files, no `git reset --hard`.
   `dedupe`, `prune` and `ingest --force` delete rows, so they need the user's
   approval as an open question.
3. **Before every run that writes to the database**, back up:
   `python scripts/export_data.py` (keeps all copies).
4. **The database is read** with `python scripts/query.py "<SQL>"`, which uses
   a snapshot copy. Two writers at the same time crash the run.
5. **No claim of an extraction improvement without the evaluator's measurement.**
6. **Tests pass before every commit.**
7. **The program is not run without asking.** Data fetches, installs, `ingest`,
   restarting the app and agent runs only with the user's permission or from the
   day's `Approved runs` list. Tests may always be run.
8. **When unsure, record a question and move on to something else** —
   no guessing on irreversible things.

Agents: [financial-reviewer](.claude/agents/financial-reviewer.md) (is a
relationship economically correct) and [evaluator](.claude/agents/evaluator.md)
(precision and recall against the reference set in `data/gold/`).
Quality assurance: [tester](.claude/agents/tester.md) (bugs and
inconsistencies with the test client) and
[visual-inspector](.claude/agents/visual-inspector.md) (graphics in Chrome,
needs the app running). Reports in `docs/qa/`. No agent
changes production code.

---

## Where things stand

The whole S&P 500 has been fetched and stored.

```
550 filings        (524 companies, incl. previous-year comparison filings)
73 068 entities    (about 1 000 with a ticker, the rest subsidiaries and private companies)
68 355 relationships
```
(counts on 2026-12-24)

Extraction was first done with a **local qwen3:14b model** via Ollama; all
filings were later re-read with Claude Haiku (see below). The Anthropic API
backend is implemented and tested, but it has never been run with a real API key.

Five tickers were left out: GOOG, FOX and NWS are dual listings (the same 10-K
as GOOGL, FOXA, NWSA), HONA is a new spin-off company without its own filing,
and XOM was missing because SEC's ticker list points to a holding company
founded in 2026 with no filings (fixed: `PREDECESSOR_CIKS` in
[fetch/edgar.py](src/mgterminal/fetch/edgar.py); XOM read with Haiku and stored
2026-10-13).

---

## Getting started

```bash
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt && pip install -e .
copy .env.example .env          # fill in SEC_USER_AGENT (required)

# Data comes from Parquet, no need to rerun the 45-hour extraction:
python scripts/rebuild_db.py      # NOT "IMPORT DATABASE": it breaks the primary key index (see below)

python -m mgterminal ui          # desktop app (Electron; needs cd app && npm install)
python -m pytest -q              # 586 tests (+ cd app && npx vitest run)
```

The local model is needed only for extraction (`ingest`, `run_sp500.py`).
The app and the analysis read only the database.

```powershell
$env:OLLAMA_MODELS = 'F:\Claude\ollama-models'   # models are not on drive C
Start-Process "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" serve -WindowStyle Hidden
```

Ollama **does not start by itself** with the right model path. Without this,
`ingest` fails with "Ollama did not respond" — nothing is destroyed, the run
always continues from where it stopped.

---

## Reading filings and automatic updates

All filings in the database (~525 + 25 previous-year comparison filings) were
read with Claude/Haiku without Ollama on 2026-10-14; the Ollama rows were
replaced. Error rate on a sample: Haiku 100/100 correct, Ollama 47/100
([docs/qa/2026-10-14-error-rate.md](docs/qa/2026-10-14-error-rate.md))
(`data/reviewed/*.json`, instructions [docs/app/reading_filings.md](docs/app/reading_filings.md)).
New filings: [scripts/auto_update.ps1](scripts/auto_update.ps1) fetches new
10-K/20-F/40-F filings from SEC (`check_new_filings.py`), lets Haiku read them
(`claude -p`, instructions [docs/app/auto_read.md](docs/app/auto_read.md)) and
stores only those the checker accepts (`auto_ingest.py`, backup first). Queue:
`data/reviewed/work/queue.json`, log `data/reviewed/work/auto_<date>.log`,
status in the app's top bar. A run takes ~12 min, of which building customer
shares is ~7 min.

## What to do next

In order of importance. The first two are known errors.

### 1. `investment` is overused (~3 000 rows to check)

The type was added because the schema had no way to express a minority stake.
Now the model uses it too much: financial companies' **investment portfolios**
are interpreted as ownership relationships.

> *"The five largest holdings in our common stock portfolio were Apple,
> Microsoft, Broadcom…"* — Cincinnati Financial

Some rows are correct (NVIDIA's 2 bn investment in Coherent, AMD's 15 % joint
ventures), but most are portfolio positions. A strategic stake says something
about the relationship between companies, a portfolio position does not.

Fix: a rule in the prompt that excludes investment portfolios and asset
managers. Then `ingest <ticker> --force` for those filings.

### 2. The fourth Exhibit 21 format

The parser ([`parse/exhibit21.py`](src/mgterminal/parse/exhibit21.py)) supports
three formats and covers about 84 % of exhibits. The rest fall back to the
language model, and **those are the slow ones**: Marsh & McLennan 46 min,
HCA 64 min, Veralto 30 min. About two and a half hours for three filings.

Look at Marsh's exhibit format and add a strategy if it is regular.
The quality gate (`_jurisdictions_look_sane`) stops bad data from being stored
if the column split goes wrong.

### 3. Risk factor prefilter (behind a flag, unmeasured)

[extract/prefilter.py](src/mgterminal/extract/prefilter.py), `MGT_PREFILTER=1`,
**off by default**. Measured from the cache without the model
([report](docs/qa/2026-10-13-prefilter.md)): it removes 56 % of the risk factor
section, but risk factors are only 25 % of the text sent to the model, so the
overall speedup is ~14 %, not half. 2.6 % of current risk factor relationships
would fall in the removed text (genuinely named ones ~0.8 %). Before enabling,
the evaluator's recall measurement with the flag on and off. A bigger speedup
would need filtering item 8 (37 % of the text) while protecting the customer
concentration notes.

The filter does not touch the `customer_concentration` section or Exhibit 21:
*"one customer accounted for 24% of revenue"* contains no proper name.

### 4. Unnamed customer shares (exists)

`scripts/build_concentration.py` also extracts unnamed shares ("one customer
accounted for 24%") into `data/derived/concentration.parquet` (Customer
dependence panel). No database table is needed.

### 5. Recall is still unmeasured

All extraction improvements were judged by eye. One hand-labelled filing would
turn "looks better" into a number. The model is not deterministic even at
`temperature 0` — a rerun of Microsoft found 9 relationships instead of the
earlier 7 from the same text.

---

## Things that cost time — do not repeat them

**Chunk size is the most important recall control, not model size.** Same text,
same model: from a 10 000-character chunk the model did not find Apple's Google
relationship, from a 3 000-character chunk it did. `MGT_CHUNK_CHARS=3000` is the
current default.

**Exhibit 21 does not belong to the language model.** It is a table. Comcast:
37 min and 995 rows unfinished → 5 ms and 1 487 rows complete. Tesla had
168 subsidiaries missing.

**DuckDB allows one writer, and a reader also blocks the writer, even in another
process.** The app therefore reads a snapshot copy. The copy must be versioned
with a timestamp, because Windows does not allow replacing an open file — with a
fixed name the update failed silently whenever the app was open.

**pyvis overwrites settings.** `Network(font_color=...)` resets per-node fonts,
and `add_node` sets `shape="dot"`, overriding the global setting. The shape must
be given for each node separately.

**vis.js's y axis grows downwards.** The layout is calculated in mathematical
coordinates and y is flipped only when drawing.

**(History, Streamlit removed) In Streamlit a script reaches the page only as a
v2 component** (`st.components.v2`). `st.html(..., unsafe_allow_javascript=True)`
did not run the script, and a hidden `st.iframe` froze the browser for tens of
seconds. CSS `:has(iframe[srcdoc*=...])` is also poison: the browser searches
text in every iframe on every DOM change.

**Measure the app's slowness before blaming the framework.** "Every tab is slow"
came from one place: reading relationships + the investment rule layer (4.7 s)
ran on every page load. The store now remembers the snapshot's relationships;
a tab switches in 0.2-0.7 s.

**`IMPORT DATABASE` breaks the primary key index (DuckDB 1.5.5).** The PRIMARY
KEY of a database imported from an export did not know the imported rows: the
next ingest added, despite `ON CONFLICT`, 1 867 duplicate companies and 11 836
duplicate relationships, and `export_data.py`'s read-back failed. In the old
database the same showed up as the error "Failed to delete all rows from index".
The database is always built with `scripts/rebuild_db.py` (CREATE TABLE + INSERT).

**Scale reveals things a sample does not.** Quadratic name loading (21 min per
batch with 14 000 companies) and SEC's state suffix on names
("QUALCOMM INC/DE" ≠ "Qualcomm Incorporated") do not show in a ten-company set.

---

## Structure

| Stage | Module |
|---|---|
| Fetch | [fetch/edgar.py](src/mgterminal/fetch/edgar.py) — rate limiter, disk cache, Exhibit 21 from the SGML header |
| Sectioning | [parse/sections.py](src/mgterminal/parse/sections.py) |
| Exhibit 21 | [parse/exhibit21.py](src/mgterminal/parse/exhibit21.py) — **no language model** |
| Extraction | [extract/llm.py](src/mgterminal/extract/llm.py), [backends.py](src/mgterminal/extract/backends.py), [salvage.py](src/mgterminal/extract/salvage.py) |
| Names | [resolve/names.py](src/mgterminal/resolve/names.py) |
| Storage | [store/db.py](src/mgterminal/store/db.py) |
| Analysis | [analyze/graph.py](src/mgterminal/analyze/graph.py) |
| App | Electron + React: [app/](app/) (panels `app/src/panels/`, workspace `app/src/workspace/`), FastAPI backend [api/](src/mgterminal/api/) and [services/](src/mgterminal/services/). Plan [docs/app/plan.md](docs/app/plan.md). Pure helper modules: [ui/network.py](src/mgterminal/ui/network.py) (network picture), [ui/theme.py](src/mgterminal/ui/theme.py) (palette), [ui/finance.py](src/mgterminal/ui/finance.py) (formatting, calculations) |
| Financials | [fetch/financials.py](src/mgterminal/fetch/financials.py) (XBRL: annual, quarterly, TTM), [fetch/prices.py](src/mgterminal/fetch/prices.py) (Yahoo) |
| Other SEC | [fetch/events.py](src/mgterminal/fetch/events.py) (8-K), [fetch/insiders.py](src/mgterminal/fetch/insiders.py) (Form 4), [fetch/segments.py](src/mgterminal/fetch/segments.py) (XBRL instance), [fetch/profile.py](src/mgterminal/fetch/profile.py) (SIC) |
| Market analysis | [analyze/valuation.py](src/mgterminal/analyze/valuation.py) (RV), [analyze/market_stats.py](src/mgterminal/analyze/market_stats.py) (earnings impact, correlations), [analyze/exposure.py](src/mgterminal/analyze/exposure.py) (dollars, disruption), [analyze/screen.py](src/mgterminal/analyze/screen.py), [analyze/concentration.py](src/mgterminal/analyze/concentration.py) |

A new view: a panel in `app/src/panels/<group>/`, registration in the panel list
and a data route `api/routes_*.py` + `services/`. The Streamlit version was
removed on 2026-10-13.

Runs: [scripts/run_sp500.py](scripts/run_sp500.py) (in batches, resumes after
interruption), [scripts/export_data.py](scripts/export_data.py)
(Parquet export + backup).

### Five filters against wrong links

Each was added because of an error seen in a real run. They are the reason a
weaker local model is usable at all.

1. Evidence at least 20 characters
2. Evidence is found verbatim in the section — rejects invented quotes
3. **Evidence mentions the target company** — the model attached real quotes to
   companies the quote did not name
4. The target is a named company, not a group ("one direct customer", "CSPs")
5. No self-loops

In addition, per-row validation and salvage of truncated JSON.

### Commands

```
ingest  stats  companies  dedupe  prune  show  path  central  ui
```

`dedupe` and `prune` are run whenever name or filter rules change — data that is
already stored does not fix itself. Both are idempotent.

---

## Data and backups

```
data/export/        Parquet, 5.1 MB — in version control
data/mgterminal.duckdb   51 MB — not in version control (derived)
data/backup/        timestamped copies — local
data/cache/         1.33 GB of downloaded filings — can be downloaded again
```

### Market data (`data/derived/`, not in version control)

The app's financials, screening, heat map, customer dependence and holders read
Parquet files built by scripts. They do not write to the database. On a new
machine run once (~10 min in total):

```
python scripts/build_market_data.py   # XBRL figures + profiles for 947 companies (~4 min)
python scripts/build_concentration.py # customer shares from cached 10-Ks (~6 min)
python scripts/build_holders.py       # 13F holders, downloads a ~100 MB dataset
```

Without them the company pages work with live fetches, but the Market,
Screening, Customer dependence and Holders views show instructions.

`python scripts/export_data.py` does both and **verifies the export by reading it
back**. Backups are not rotated: all are kept (`--keep N` limits them if the disk
runs out). Keep the cache: it is needed if filings are rerun with `--force`.

Recreating the database would cost about **45 hours of compute**, so keep a
backup off the machine as well.

---

## Limitations

- **Annual reports only.** Foreign filers (TSMC, ASML, Samsung) appear mainly as
  targets; 20-F/40-F filings are read only by the automatic update.
- **Sectioning fails in about 2 %** of filings; then the beginning of the text
  (`full_text_head`) is used. The log marks them.
- **Subsidiaries are 96 % of relationships.** In the app, turn `subsidiary` off,
  or the commercial network drowns.
- **A subsidiary's customer share is multiplied by the parent's revenue.**
  Berkshire's filing "McLane: Walmart 17.2 % of revenue" was computed from all of
  Berkshire's revenue (~64 bn $ vs the correct ~8-9 bn). A fix would need the
  extraction to know whose revenue the share refers to.
- **investment rows are corrected at read time**
  ([analyze/investments.py](src/mgterminal/analyze/investments.py),
  `Store.relationships(reviewed=True)` by default): portfolio positions and
  non-ownership rows (subsidiary, JV partner, acquirer, licensing) are hidden,
  a reversed direction ("NVIDIA made an investment in the Company") is shown as
  an owner row. The database does not change; `reviewed=False` gives the raw
  data. Measured against 150 hand-labelled rows
  (data/gold/investment_otos_2026-10-13.csv): 0/59 genuine rows hidden, but the
  rules were tuned on the same sample and catch only some of the errors
  (other 19/70). The new prompt rule takes effect only in the next extraction.
- **Yahoo rate-limits (HTTP 429)** when hit with a burst of hundreds of parallel
  requests. Bulk fetches only in scripts and with pauses.
- The Ollama server crashed once mid-run (500 error, three sections were not
  extracted). The log does not record which companies — a small gap in logging.
