# mgterminal

A desktop research terminal that maps relationships between companies:
suppliers, customers, competitors, subsidiaries and strategic stakes, extracted
from SEC annual reports (10-K, 20-F, 40-F) with a language model. Every link
stores the verbatim sentence it came from, so any connection can be checked
against the source.

The supply chain views are inspired by those of professional market terminals;
around them sit company financials, valuation, price comparison, insider trades,
13F holders, screening and a market heat map, all from free public data
(SEC EDGAR, XBRL, Yahoo).

```
550 filings · 524 companies (S&P 500 + counterparties) · 73 068 entities · 68 355 relationships
```

## What it does

- **Extraction pipeline.** Fetch filing → split into sections → language model
  extracts typed relationships as structured JSON → five filters reject bad links
  → names are resolved to one entity → DuckDB.
- **Supply chain views.** A board view (suppliers | company | customers,
  competitors by segment), a network graph, a disruption simulation ("who
  suffers if this company stops"), the chain's earnings season, changes between
  years, themes and a theme index, critical suppliers and customer concentration.
- **Company and market panels.** Financials (annual, quarterly, segments, debt,
  P/E history, dividends), relative valuation, DCF with a sensitivity table,
  earnings impact on the chain, insider trades (Form 4), institutional holders
  (13F), an S&P 500 heat map, screening, an earnings calendar and signal backtests.
- **Workspace.** A dockable panel layout with linked panel groups (panels of the
  same colour follow the same company), a command bar (`nvda splc`), templates,
  watchlists and alerts.
- **Automatic updates.** A scheduled script checks SEC for new annual reports,
  has Claude Haiku read them, validates the result and stores only what passes.

## Architecture

```
SEC EDGAR ──► fetch/ ──► parse/ ──► extract/ (LLM) ──► resolve/ ──► store/ (DuckDB)
                           │                                           │
                Exhibit 21 table parser                        analyze/ + services/
                (no language model)                                    │
                                                         FastAPI (api/) ◄──► Electron + React (app/)
```

| Layer | Where | Notes |
|---|---|---|
| Fetch | [src/mgterminal/fetch/](src/mgterminal/fetch/) | Rate limiter (SEC allows 10 req/s), disk cache, retries; XBRL financials, Form 4, 8-K, prices |
| Parse | [parse/sections.py](src/mgterminal/parse/sections.py), [parse/exhibit21.py](src/mgterminal/parse/exhibit21.py) | Item sections; the subsidiary list is parsed as a table, not by the model |
| Extract | [extract/](src/mgterminal/extract/) | Pluggable backends (Anthropic API, local Ollama), one schema, JSON salvage for truncated output |
| Resolve | [resolve/names.py](src/mgterminal/resolve/names.py) | Normalisation, aliases, CIK and ticker, fuzzy matching as a fallback |
| Store | [store/db.py](src/mgterminal/store/db.py) | DuckDB; the app reads a timestamped snapshot so ingestion can run at the same time |
| Analyze | [analyze/](src/mgterminal/analyze/) | NetworkX graph metrics, valuation, exposure, screening, market statistics |
| API | [api/](src/mgterminal/api/), [services/](src/mgterminal/services/) | FastAPI, token-protected, one route module per panel group |
| App | [app/](app/) | Electron + React + TypeScript, dockview, AG Grid, ECharts, vis-network |

## Keeping bad links out

Each filter was added after a specific error appeared in a real run. Together
they make even a small local model usable: noise is removed before it reaches
the database.

| Filter | Rejects | Seen in practice |
|---|---|---|
| Evidence required (≥ 20 characters) | empty justifications | |
| Quote found verbatim in the section | invented evidence | the model made up quotes that were not in the filing |
| Quote mentions the target | a real quote attached to the wrong company | *"Our current competitors include: suppliers of hardware..."* linked to Broadcom, which the sentence does not name |
| Target is a named company | groups as nodes | "one direct customer", "CSPs", "certain manufacturing vendors" |
| No self-loops | a company as its own counterparty | 22 rows where NVIDIA was its own competitor |

Plus per-row validation (one bad row does not sink a section), a confidence
score and salvage of truncated JSON.

Measured on a 100-row sample, rows read by Claude Haiku were 100/100 correct
against 47/100 for the original local qwen3:14b extraction
([report](docs/qa/2026-10-14-error-rate.md)). Recall has not yet been measured
against a hand-labelled reference set.

## Lessons learned

- **Chunk size matters more than model size for recall.** With the same text and
  model, a 10 000-character chunk missed Apple's Google relationship; a
  3 000-character chunk found it.
- **Tables do not belong to the language model.** Parsing Exhibit 21 directly
  took Comcast from 37 minutes and 995 rows (unfinished) to 5 ms and 1 487 rows.
- **DuckDB allows one writer, and a reader in another process blocks it.** The
  app reads a timestamped snapshot copy; a fixed file name failed silently on
  Windows whenever the app had the old copy open.
- **`IMPORT DATABASE` broke the primary key index** (DuckDB 1.5.5): the next
  ingest duplicated thousands of rows despite `ON CONFLICT`. The database is
  rebuilt with explicit `CREATE TABLE` + `INSERT` instead.
- **Scale reveals what samples hide.** Quadratic name loading and SEC's state
  suffixes on names ("QUALCOMM INC/DE") only showed up at 14 000 companies.

## Getting started

Requirements: Python 3.11+, Node 22+.

```bash
python -m venv .venv
.venv\Scripts\activate                # Windows; source .venv/bin/activate elsewhere
pip install -r requirements.txt
pip install -e .
copy .env.example .env                # set SEC_USER_AGENT (required by SEC)

python scripts/rebuild_db.py          # build the database from data/export/*.parquet
cd app && npm install && cd ..
python -m mgterminal ui               # start the desktop app
```

The extracted relationships ship as Parquet in [data/export/](data/export/), so
the ~45 hours of extraction do not need to be repeated. Market data panels
(heat map, screening, customer concentration, holders) read derived files built
once with:

```bash
python scripts/build_market_data.py   # XBRL figures and profiles (~4 min)
python scripts/build_concentration.py # customer shares from cached 10-Ks (~6 min)
python scripts/build_holders.py       # 13F holders (~100 MB download)
```

### Extracting new filings

```bash
python -m mgterminal ingest AAPL NVDA            # fetch and extract
python -m mgterminal ingest AAPL --years 3       # three annual reports
python -m mgterminal show AAPL --evidence        # relationships with quotes
python -m mgterminal path AAPL NVDA --evidence   # shortest path
python -m mgterminal central --top 20            # most central companies
python -m mgterminal dedupe                      # merge name variants after alias changes
python -m mgterminal prune                       # drop unnamed targets after filter changes
```

Extraction needs a backend in `.env`: `MGT_BACKEND=anthropic` with an API key,
or `MGT_BACKEND=ollama` with a local model. Downloaded filings are cached and
processed filings are skipped, so a run can be stopped and resumed.

| Variable | Meaning |
|---|---|
| `SEC_USER_AGENT` | **Required.** SEC requires an identifying header: `"First Last email@example.com"` |
| `MGT_BACKEND` | `anthropic` (default) or `ollama` |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | for the Anthropic backend |
| `OLLAMA_HOST`, `OLLAMA_MODEL`, `OLLAMA_NUM_CTX`, `OLLAMA_NUM_PREDICT`, `OLLAMA_REPEAT_PENALTY` | for the local backend |
| `MGT_CHUNK_CHARS` | chunk size in characters; 3000 recommended (0 = backend default) |
| `MGT_DB_PATH`, `MGT_CACHE_DIR` | database file and filing cache |
| `SEC_RATE_LIMIT` | requests per second, default 8 |

## Data model

```sql
companies(id, name, ticker, cik, sector)
relationships(rel_id, source_id, target_id, type, share_pct, evidence,
              filing_id, fiscal_year, confidence, section, created_at)
filings(filing_id, cik, ticker, form, filing_date, report_date,
        fiscal_year, url, processed_at)
```

Relationship types: `supplier`, `customer`, `competitor`, `subsidiary`,
`investment`, `owner`. `rel_id` is a hash of source, target, type, filing and
evidence, so reruns do not duplicate links.

## Tests

```bash
python -m pytest -q          # 586 tests: parsing, extraction validation, name resolution, store, API, analysis
cd app && npx vitest run     # frontend formatting, graph layout, DCF, link groups
```

Tests use fakes; no network or API calls. CI runs both suites on every push
([.github/workflows/tests.yml](.github/workflows/tests.yml)).

## Limitations

- **Subsidiaries dominate** (96 % of relationships); the commercial network is
  much smaller and is where extraction quality matters.
- **Unnamed customer concentration** ("one customer accounted for 24% of revenue")
  cannot become a graph edge; it is kept separately for the customer dependence view.
- **A subsidiary's customer share is applied to the parent's revenue** when the
  filing does not say whose revenue it is.
- **investment is overused** by the extraction (portfolio holdings read as
  stakes); a read-time rule layer hides the clear cases
  ([analyze/investments.py](src/mgterminal/analyze/investments.py)).
- Sectioning fails in about 2 % of filings, which then fall back to the start of
  the document.

## How it was built

Built as a personal project with Claude Code as a pair programmer. Working
notes, daily logs and QA reports are in [docs/](docs/) and [CLAUDE.md](CLAUDE.md).

## License

MIT, see [LICENSE](LICENSE). Data fetched from SEC EDGAR and Yahoo is subject to their own terms.
