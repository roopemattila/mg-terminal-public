# Relationship error rate: Haiku-read vs Ollama-extracted (2026-10-14)

Financial reviewer, night run 2026-10-14 (approved by the user). No code or data changes.

## Method

**A. Haiku-read** (`data/reviewed/*.json`, reviewer contains "Haiku"):
127 files, 792 rows (competitor 372, customer 148, investment 144,
subsidiary 68, supplier 53, owner 7). Sample `random.seed(14)`,
`random.sample(rows, 100)`; rows ordered by file name and row index.
The sample was saved to the scratchpad (`a.json`) before evaluation.

**B. Ollama-extracted** (database, `scripts/query.py`, snapshot):
`type <> 'subsidiary' AND section NOT LIKE 'exhibit21%'` and `filing_id` not in
any `data/reviewed/*.json` file (144 filing_ids excluded).
Population 6 933 rows (investment 2 732, competitor 1 897, customer 1 388,
supplier 698, owner 218). Sample `ORDER BY hash(r.rel_id) LIMIT 100`.
Note: the section field has a suffix (`item1_business#11`), hence LIKE rather than `<>`.
The rows are raw data (`reviewed=False`); `analyze/investments.py` hides some of
the investment errors in the view, but that was not measured here.

Judged only from the quote and own knowledge (no web searches). Classes:
1. **correct** - the relationship exists, type and direction right, economically meaningful
2. **wrong type/direction** - the relationship exists, but type, direction or target company is wrong
3. **no relationship** - portfolio/fund, JV partner, sold, buyer, own unit,
   group, a passing mention with no relationship

## Results

95 % confidence interval with the Wilson method, n = 100.

| Source | Correct | Wrong type/direction | No relationship | Total error |
|---|---|---|---|---|
| A Haiku-read | 100 (96-100 %) | 0 (0-4 %) | 0 (0-4 %) | 0 % (0-4 %) |
| B Ollama-extracted | 47 (38-57 %) | 14 (9-22 %) | 39 (30-49 %) | 53 % (43-63 %) |

Of A's hundred correct rows 7 are economically weak (see uncertain): six customers
from Akamai's logo list and one 9 M$ cost-method investment (STM -> DNP Photomask).
If they are counted as errors, A = 93 % (86-97 %).

B by type (correct / wrong / no relationship):

| Type | n | Correct | Wrong | No relationship |
|---|---|---|---|---|
| investment | 46 | 15 | 6 | 25 |
| competitor | 26 | 18 | 2 | 6 |
| customer | 20 | 9 | 4 | 7 |
| supplier | 7 | 5 | 1 | 1 |
| owner | 1 | 0 | 1 | 0 |

**investment is B's weakest type: 67 % wrong.** competitor is the best (69 % correct).

A's sample had no errors at all, but note: the A filings are large, well-known
companies (competitor lists are 47 % of rows), so the sample is easier than B.
The difference (100 % vs 47 %) is still so large that selection bias does not explain it.

## Most common error types (B)

Row number = sample order (`ORDER BY hash(rel_id)`), in brackets the start of rel_id.

### 1. A group or generic target (14/100)
Filter 4 (the target is a named company) has not stopped these.
- #1 (a95f4ed5) WEC -> "other utilities", competitor
- #9 (52ae99f2) Aptiv -> "major global OEMs", customer
- #34 (196699b6) Zoetis -> "U.S. veterinary distributor", customer 16 %
- #94 (028399c8) Hubbell -> "electric utilities"; #88 Fifth Third -> "mortgage bankers"
- #18, #24, #35, #36, #69, #74, #95: "unconsolidated joint ventures", "AI Fund JVs",
  "Institutional JV", "the Fund", "Corporate and Other", "joint ventures within our ... segment"

### 2. A JV partner read as an investment (7/100)
- #23 (da1c843f) EQT -> ConEd: "MVP C's members consisted of the Company and affiliates of NextEra, AltaGas, ConEd and RGC."
- #82 (3009de0c) Royal Caribbean -> TUI AG: "TUIC is a joint venture owned 50% by us and 50% by TUI AG" (the right target would be TUI Cruises)
- #100 (df352777) PACCAR -> Cummins: partners in a battery JV
- #2, #62 SLB -> Aker Carbon Capture; #57 Bloom -> Brookfield; #59 Digital Realty -> Blackstone

### 3. Own unit, facility or subsidiary with the wrong type (8/100)
- #66 (f328e2f4) D.R. Horton -> Forestar, investment: DHI owns a majority and consolidates -> subsidiary
- #65 Diamondback -> Viper, #49 EQT -> Eureka Holdings (noncontrolling interest = consolidated), #98 Viatris -> Mylan: subsidiary, not investment
- #30 (49948697) Willis Towers Watson -> Willis Limited, owner: its own subsidiary, type and direction wrong
- #25 Raymond James -> "PCG" (own segment), #26 Phillips 66 -> Rodeo Renewable Energy Complex (own refinery)

### 4. Sold, buyer, seller or a one-off deal (6/100)
- #47 (7fd799e1) Solventum -> Thermo Fisher, customer: "sold its Purification and Filtration business to Thermo Fischer"
- #15 Simon -> ABG: "gain on sale of our remaining interest in ABG during 2024"
- #75, #96 FIS -> Worldpay: stake sold in January 2026
- #85 Vertex -> Concert (bought assets in 2017), #93 Dominion -> Align RNG (bought tax credits)

### 5. Wrong direction (5/100)
- #50 (4d151dbe) Uber -> Lucid, customer: "we agreed to purchase ... 20,000 Lucid vehicles" - Lucid is the supplier
- #13 CMS -> T.E.S. Filer City, customer: a PPA where Consumers buys electricity - supplier
- #27 Sempra -> Tangguh PSC, customer: Tangguh supplies LNG
- #51 Pinnacle West -> Ameresco, customer: the owner of a solar project / the subject of a guarantee
- #6 Charter -> Cox Enterprises, investment: a pending deal in which Cox will own part of Charter (owner, not yet)

### 6. A passing mention with no relationship (the rest)
- #19 Dow -> Corteva, competitor: the quote is about separation agreements
- #97 Fox -> ESPN, competitor: the quote is a list of defendants in a lawsuit
- #33 Otis -> RTX, customer: a tax indemnity after the separation
- #81 Tyson -> "the sisters of Mr. Tyson", investment: a related-party lease
- #40 Biogen -> Royalty Pharma, investment: Royalty Pharma funds Biogen
- #91 Vertex -> Zai Lab, supplier: Zai paid Vertex a licence fee (a licensee, not a supplier)
- #71 Goldman -> Apple, supplier: the Apple Card partnership

## Recommendations

### For the reading instructions (`docs/app/reading_filings.md`)
Haiku reading already follows the current rules well. To add:

1. **Logo lists**: from a list like "Our customers include many of the leading
   corporations, such as...", at most the 5 best known or none; confidence 0.6.
   (Akamai: 31 customer rows from one sentence.)
2. **Cost-method investments under 10 M$ or under a 5 % stake** are skipped,
   unless the filing describes a commercial tie (cf. Align -> Heartland: under 5 %,
   but Heartland is also a customer - this qualifies).
3. **Direction in commercial agreements**: "we agreed to purchase X from Y" / "PPA with Y" /
   "LNG SPA with Y" -> Y is a supplier. Check who pays.
4. **Consolidated = subsidiary**: "noncontrolling interest in X", "we consolidate X",
   majority ownership -> subsidiary, not investment.
5. **Non-commercial mentions**: parties to a lawsuit, separation agreements (spin-off,
   TMA), related-party leases and purchases of tax credits are not relationships.
6. **A licensee** (pays us upfront/royalty) = customer only if the income is recurring
   and named in revenue; otherwise skip. Never a supplier.

### For the extraction prompt / prune filter (Ollama data)
- **Generic target**: reject a target whose name starts with a lower-case letter or
  is of the form "(the) fund", "joint ventures", "other ...", "major ...",
  "unconsolidated ...", "Corporate and Other". Would affect about **296 rows** of the
  B population (query below, B condition as in the method).
- **JV partner**: an investment row whose evidence has "joint venture between/with",
  "formed a joint venture", "partnered", "co-venturer", "members consisted",
  "owned N% by us and" -> for review (the target is often the partner). About **114 rows**.
- **Sale**: an investment/customer row whose evidence has sold / sale of / divest /
  exchange for -> for review. About **425 rows** (broad; not for automatic deletion,
  because "equity interest following the sale of ..." can be a genuine remaining stake).
- `dedupe`/`prune` delete rows -> they need the user's approval.

Queries (B condition = `r.type<>'subsidiary' AND r.section NOT LIKE 'exhibit21%' AND r.filing_id NOT IN (<reviewed filing_ids>)`):

    -- generic target (296)
    SELECT count(*) FROM relationships r JOIN companies t ON t.id=r.target_id
    WHERE <B condition> AND (regexp_matches(t.name, '^[a-z]') OR regexp_matches(lower(t.name),
      '^(the |our )?(fund|joint ventures?|other |major |unconsolidated|corporate and other)'));
    -- JV partner (114)
    ... AND r.type='investment' AND regexp_matches(lower(r.evidence),
      'joint venture (between|with)|formed a joint venture|partnered|co-venturer|members consisted|owned \d+% by us and');
    -- sale (425)
    ... AND r.type IN ('investment','customer') AND regexp_matches(lower(r.evidence),
      '\b(sold|sale of|divest|divested|exchange for)\b');

### Top-level conclusion
About half of the Ollama extraction's non-subsidiary rows are wrong, investment
two thirds. Haiku reading is error-free on this sample (upper bound 4 %).
In the commercial network (subsidiary off) it pays to favour reviewed rows or to
read the remaining filings with Haiku before the Ollama data is used for analysis.

## Uncertain cases (for the user to decide)

- A #13, #40, #45, #53, #78, #89 customers from Akamai's logo list: counted as correct
  (the filing says "customers include"), but no dependence. The reading instructions'
  marketing list rule could exclude them.
- A #1 Align -> Heartland Dental (under a 5 % stake): the instructions' under-5 % rule vs a strategic tie to a customer.
- A #100 HPE -> H3C: sale announced, stake still held at the reporting date.
- B #58 Incyte -> Lilly, customer: Olumiant royalties are recurring income - counted as correct.
- B #75 FIS -> Worldpay: a 45 % stake at the end of the fiscal year, sold before the filing was published - counted as an error.
- B #97 Fox -> ESPN: competitors in reality, but the quote does not prove it - counted as an error.
- B #68 Biogen -> City Therapeutics: the quote only describes a research agreement; as I recall
  Biogen also made an equity investment - counted as correct.
- B #37 Zebra -> "TSC Holdings, LLC": the competitor is TSC Auto ID, the name was matched to the wrong company - counted as wrong.

Sample files (scratchpad, not in version control): `a.json` (A, 100 rows), `b.txt` (B, 100 rows).
