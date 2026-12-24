# Reading filings (Claude, not language model extraction)

User's decision 2026-10-13: the 10-K/20-F filings of the most important companies
are read by Claude and the relationships are stored as reviewed. Example:
`data/reviewed/IREN_2026.json`.

## Workflow

```
python scripts/review_prepare.py NVDA           # sections -> data/reviewed/work/NVDA/*.txt + meta.json
# read the sections, build data/reviewed/NVDA_<fiscal_year>.json
python scripts/review_check.py data/reviewed/NVDA_2026.json   # 0 rejected before handing over
python scripts/ingest_reviewed.py data/reviewed/NVDA_2026.json --force   # MAIN AGENT, after a backup
```

Agents do steps 1-3. Only the main agent writes to the database (DuckDB allows
one writer; back up first).

## What to read

- `item1_business` in full (customers, suppliers, partners, competitors).
- `customer_concentration` in full (customer shares, also "Customer A" style;
  unnamed ones are skipped).
- `item7_mdna`, `item1a_risk_factors`, `item8_financial_statements`: search for
  named companies (grep capitalised words, Inc/Corp/Ltd, known names) and read the
  paragraphs of the hits. In the notes: "Concentration", "Segment", "Related party",
  "Equity method", "Acquisition", "Collaboration".
- 20-F: one section `document` (Item 4 Information on the Company, Item 5,
  Item 3D Risk Factors, Item 18). The same search approach.
- Exhibit 21 is parsed automatically - do not add subsidiaries from it.

## JSON format

```json
{
  "ticker": "NVDA",
  "filing_id": "<meta.json filing_id>",
  "reviewer": "Claude (read by hand)",
  "relationships": [
    {"target": "Taiwan Semiconductor Manufacturing Company Limited", "relation_type": "supplier",
     "section": "item1_business", "evidence_text": "<the whole sentence verbatim>",
     "confidence": 0.95, "share_pct": null}
  ]
}
```

## Relationship types (reporter = source)

| Type | Meaning |
|---|---|
| supplier | the target supplies goods/services to the reporter (manufacturer, components, cloud, electricity) |
| customer | the target buys from the reporter; share_pct = the target's share of the reporter's revenue, only if the filing says so |
| competitor | the filing names the target as a competitor |
| subsidiary | the reporter owns/consolidates the target (>50 %, fully acquired) - only if NOT in Exhibit 21 |
| investment | the reporter owns a stake in a NAMED target without control: equity method, N % interest, minority investment, a JV where the target IS the JV company |
| owner | the target owns a stake in the reporter ("X invested in us", "we sold shares to X", "X owns N% of our stock") |

Do not use investment for: investment portfolio or fund positions, pension
plans, a JV partner (not the JV company), a buyer or seller, a licensing /
collaboration / royalty partner, a sold or dissolved stake. A collaboration
partner that also supplies = supplier only if the text describes the supply.

## Checker conditions (review_check.py)

1. `evidence_text` is found verbatim in the section (whitespace and case are
   normalised). Copy the sentence from the file, do not rewrite it. A long
   sentence: the whole sentence is best; you may shorten it from the start or the
   end, but must not remove words from the middle.
2. The quote mentions the target: `target` is written the way the quote names it
   (e.g. "TSMC" if the quote says TSMC). The name is matched to the database
   automatically (aliases, SEC names).
3. At least 20 characters, the target is a named company (not "a customer",
   "hyperscalers").
4. No self-reference.

Quality before quantity: every row is an economically correct relationship. One
quote per relationship is enough; the most important (clearest) quote.

## Lessons learned (from reviewed batches 2026-10-13)

- **Over 50 % ownership = subsidiary, not investment** (TSMC: VisEra 67 %, JASM 73 %,
  ESMC 70 %). A 50/50 JV = investment.
- **A JV partner is not an investment**: "Stabroek with Hess and CNOOC" =
  collaboration, not ownership of the partner. Investment only in the JV company itself.
- **The financial statements' equity investee table** is acceptable as a quote
  ("Golden Pass LNG Terminal LLC | 30 |"), but a whole sentence is better if one exists.
- **A subsidiary's stake through the parent** (Syncrude through Imperial Oil): confidence 0.8.
- **share_pct only for customers**: an ownership percentage belongs in the quote,
  not the field.
- **An empty list is the right result** if the filing names no one (CSCO, AMAT).
  Do not invent relationships from generic sentences ("we compete with large
  technology companies").
- **An award, event or joint press release is not a relationship** without supply
  ("received the TSMC Supplier award" -> weak; use only if nothing else, confidence 0.6).
- **An acquired company**: subsidiary only if the deal has closed and the target is
  not in Exhibit 21. A pending deal (pending, agreement to acquire) is skipped.
- **Sold or dissolved**: skipped (an Altera-style remaining stake = investment).
- **A business unit is not a company**: "Connectivity and Cable Solutions business",
  "Rapid Solutions" -> skipped (subsidiary only for a real company).
- **A two-letter or ambiguous name** ("HP", "BT", "TBG", "Lotus"): use a name with
  a distinguishing word ("HP Inc." does not help - "Inc" does not distinguish);
  otherwise skip.
- **A "not material" / "immaterial" sentence** does not prove a significant
  relationship -> skip.
- **Marketing lists** ("notable merchants include...") are not customer relationships.
- **A compensation peer group** is not a competitor list.
- **A small cross-holding** (under 5 %) is not an owner/investment relationship.
- **A card or financing partner** (co-brand card, Citibank) is not a customer.
- **A licence fee or option** (Merck paid an option) is not a customer.
