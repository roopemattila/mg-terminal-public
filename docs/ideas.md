# Ideas and work queue

On 2026-10-06 the user chose tables 1 (supply chain + financials/prices) and
2 (terminal functions) to continue with. The order is a proposal; the final
choice is made in the morning planning.

Markers: **W** = writes to the database (backup first, user's permission),
**O** = needs Ollama.

## Queue

| # | Feature | Terminal analogue | Data | Work | Note |
|---|---|---|---|---|---|
| 1 | Dependence in dollars + box size by revenue | – | XBRL | small | XBRL fetch for all ~500 companies |
| 2 | Dividends and earnings calendar | DVD / EVTS | Yahoo | small | |
| 3 | Analyst recommendations and target prices | ANR | Yahoo | small | unofficial API |
| 4 | Quarterly figures + trailing 12 months (TTM) | FA | SEC 10-Q | small | P/E on TTM is more accurate than on the fiscal year |
| 5 | Spread of an earnings release through the chain (event study) | – | 8-K 2.02 + Yahoo | medium | genuinely new information |
| 6 | Disruption simulator ("if TSMC stops") | – | network + XBRL | medium | uses the dollar amounts from item 1 |
| 7 | Chain correlations and whether one leads | – | Yahoo | medium | |
| 8 | Insider trades | INSD | SEC Form 4 | medium | |
| 9 | Equity screening | EQS | XBRL | medium | needs figures for all companies (item 1) |
| 10 | S&P 500 heat map by sector | IMAP / MOST | Yahoo + SIC | medium | SIC for all; storing in the database = **W** |
| 11 | Most dependent companies (unnamed customer shares with regex) | – | 10-K cache | medium | new table = **W** |
| 12 | Segment and geographic revenue | FA | XBRL dimensions | large | |
| 13 | Institutional holders | HDS | SEC 13F | large | 13F is per fund, an inverted index is needed |

## Proposed split into days

- **Day A (quick wins + foundation):** 1, 2, 3, 4. Item 1's XBRL fetch for all
  companies is the basis for items 6 and 9.
- **Day B (new information about the chain):** 5 and 6.
- **Day C:** 8 and 9, or 7 and 10.
- **Later:** 11, 12, 13.

## Other ideas (not chosen yet)

- AI: risk factor changes from year to year, an earnings release summary,
  "ask the company", news sentiment.
- Personal: own portfolio and its exposure, phone alerts, watchlist and notes.
- Data quality: name recognition errors, SIC in the database, `investment`
  overuse, reference set.
