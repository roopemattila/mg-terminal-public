# Visual inspection 2026-10-12

Inspector: the visual inspector agent. Browser: Chrome, window 1600 px (content 1920x855 CSS px),
only `http://localhost:8501`. No code or data was changed. The tab was closed at the end.

(Historical: this inspection was of the old Streamlit version, before the Electron app.)

## Summary

| Severity | Count |
|---|---|
| Critical | 4 |
| Significant | 8 |
| Minor / cosmetic | 9 |

The supply chain network picture breaks two agreed rules:

1. **There are no arrows at all.** All edges have `arrows.to.enabled = false`
   (app.py:2620). According to the code comment the arrows were removed on purpose,
   but the checklist rule requires arrows supplier -> company -> customer.
2. **The block is chosen by relationship type alone, direction is ignored.** When a
   relationship was extracted from the counterparty's 10-K (edge counterparty ->
   centre), the role flips. Suppliers are then drawn in the customer block and
   customers in the supplier block. For AAPL this affects almost all commercial
   counterparties, because Apple's own 10-K does not name them.

The theme network (v=themes) has arrows, but supplier edges point from the company
to the supplier, i.e. the wrong way. Charts (P/E, segments, debt, price comparison,
heat map) draw correctly. They have a few data presentation issues (NVDA's
net debt FY2026, day change -0.0 %). TradingView filled the area and the symbols
were right, but no price data showed (TradingView's side, see below).

---

## Critical

### K1. The supply chain network picture has no arrows
- **View:** Supply chain, `http://localhost:8501/?t=NVDA&v=splc` (also AAPL, COST, JPM)
- **Shown:** All edges are plain lines. Read from the browser's vis.js state,
  all 40 NVDA edges have `arrows.to/from/middle.enabled = false`.
- **Expected:** an arrow from the supplier to the central company and from the central
  company to the customer, no arrow for competitors.
- **Cause in code:** `src/mgterminal/ui/app.py:2611-2620`: `arrows={"to": {"enabled": False}}`
  and the comment "No arrowheads: ... the arrow would then just be wrong". This is a
  deliberate choice, but it contradicts the agreed rule. The decision belongs to the user.
- **Screenshot:** NVDA in the middle in white, green lines to the left and blue to the
  right. No arrowheads at the line ends even when zoomed.

### K2. A relationship extracted from the counterparty's filing is drawn in the wrong block (the role flips)
- **View:** `?t=NVDA&v=splc`, `?t=AAPL&v=splc`, `?t=JPM&v=splc`
- **Mechanism:** `_node_category` (app.py around line 2260) returns the edge type as
  is. The edge direction is ignored. In the schema (extract/llm.py) `supplier` means the
  target supplies the source. The edge `HPE -supplier-> NVIDIA` therefore means NVIDIA
  supplies HPE, i.e. HPE is NVIDIA's **customer**.
- **NVDA, shown:**
  - LEFT block (SUPPLIER): "HPE · supplier" and "AKAM". Both are edges
    counterparty -> NVIDIA and in reality NVIDIA's customers. The tooltip shows
    HPE's own sentence, in which NVIDIA is mentioned as HPE's supplier.
  - RIGHT block (CUSTOMER): "COHR · customer". The edge Coherent -customer-> NVIDIA
    means NVIDIA buys from Coherent, so Coherent is NVIDIA's **supplier**.
  - Correct: TSM, MU, SK Hynix, Wistron, Hon Hai and FN (edge NVIDIA -> supplier)
    are on the left.
- **AAPL, shown:** all commercial counterparties are edges counterparty -> Apple
  (except GOOGL):
  - The CUSTOMER block (right) has QCOM, NXPI, TTWO, DIS, NWSA, AES, TGT,
    JPM and BBY. According to their own filings Apple is **their customer**,
    so they are Apple's suppliers (e.g. Qualcomm and NXP).
  - The SUPPLIER block (left) has CDW, GS, UBER, "JPM · supplier" and
    "BBY · supplier". According to their filings Apple is their supplier, so
    they are Apple's **customers** (e.g. Best Buy and CDW as resellers).
  - BRK-B and CINF are in the INVESTMENT block. The edge BRK -> Apple means
    Berkshire owns Apple. The block heading "investment" suggests Apple invests in them.
- **Expected:** placement from the selected company's point of view. The edge type is
  flipped when the centre is the target. Price comparison already does this: NVDA's
  Suppliers group has COHR, FN, HPQ, MU and SKHY. The views therefore contradict each other.
- **Consequence:** the Overview card's numbers ("9 suppliers · 2 customers") and
  the boxes split in two, "JPM · supplier / JPM · customer" and "BBY ·
  supplier / BBY · customer", are partly due to this.
- **Screenshot:** the AAPL network. On the left green JPM, BBY, UBER, GS and CDW,
  on the right blue QCOM, NXPI, DIS, TTWO, TGT, NWSA, AES, GOOGL and "JPM/BBY/QCOM ·
  customer".

### K3. Supplier arrows in the theme network point from the company to the supplier
- **View:** Themes, `?t=NVDA&v=themes` (AI supply chain) and GLP-1 drugs
- **Shown:** vis.js edges `NVDA -> TSM`, `NVDA -> MU`, `NVDA -> SKHY`,
  `NVDA -> Samsung`, `AVGO -> TSM`, `AMD -> TSM` and `AMD -> Samsung` (green,
  supplier). The arrowhead is at the supplier's end. GLP-1: `PODD -> DXCM` and `PODD -> ABT` (supplier).
- **Expected:** TSM -> NVDA (supplier -> company). Customer edges are already right
  (AMD -> MSFT, COHR -> NVDA: seller -> buyer), so supplier edges must be flipped.
- **Screenshot:** in the theme network a green edge curves from NVDA to TSM and the arrowhead is at TSM.

### K4. An edge passes through another box, creating a visible false chain
- **View:** `?t=JPM&v=splc`, `?t=NVDA&v=themes`
- **Shown:** JPM: the line JPM - "AAPL · supplier" passes straight through the CBOE box
  and the line JPM - "AAPL · customer" through the DLR box. The picture looks like a chain
  AAPL - CBOE - JPM, as if Apple were a second-degree counterparty. An investment line
  also passes through the FDIC box. In the theme network the NVDA -> SKHY edge passes
  through the META box. The picture looks like a META -> SKHY relationship, even though
  the view itself says "No relationships with other members in the database: META".
- **Expected:** boxes on the same line staggered or the edge curved so that it does not
  pass through a foreign node.

---

## Significant

### M1. The network picture uses only a small part of the frame, and the texts are too small
- **View:** `?t=NVDA&v=splc`
- **Shown:** the frame is 1338x718 px, but the network is about 550x480 px in the middle.
  Box texts are about 5-7 px ("Samsung Electronics · competitor",
  "Hon Hai Precision Industry", BIDU and BABA are unreadable without zooming).
  When zooming with the mouse (wheel over the iframe) the small names disappear entirely
  and empty boxes are left.
- **Expected:** the initial view fitted to the frame (fit) and a readable font.

### M2. The edge tooltip is cut off at the right edge, and the quote repeats
- **View:** `?t=NVDA&v=splc`, mouse over the HPE supplier edge
- **Shown:** the tooltip is as wide as the frame and does not wrap, so the sentence is cut
  off ("...Application-Specific Standard Produ"). Under "supplier (2 pieces of evidence)"
  the same sentence appears twice from the same filing 0001645590-25-000130.
  The tooltip does not say the direction (who supplies whom).
- **Expected:** wrapping and a source -> target style heading, e.g.
  "NVIDIA supplies HPE".

### M3. Node tooltip: the role is missing and the grammar is wrong
- **View:** `?t=NVDA&v=splc`, mouse over SK Hynix
- **Shown:** "SK Hynix Inc. / 1 steps from the centre" (in the Finnish original, a
  plural-form error). The role (supplier) is missing. Under the mouse the box turns
  white and its text disappears (white text on white).

### M4. NVDA's net debt FY2026 is misleading because short-term investments are missing
- **View:** Financials > Debt and shareholder yield, `?t=NVDA&v=fa`
- **Shown:** "Short-term investments FY2026: –". Net debt jumps from -34.7 bn
  to -2.1 bn, and net debt/EBITDA is "-0.0x". In the bar chart FY2026's
  net debt is almost zero.
- **Expected:** a missing value is not treated as zero. Net debt is marked missing or
  a warning is given.

### M5. The header's "Day change" contradicts the Market heat map
- **View:** `?t=NVDA&v=splc` header vs `?t=NVDA&v=market`
- **Shown:** in the header NVDA -0.0 %, AAPL +0.0 %, COST -0.0 % and SPCX +0.0 %.
  In the heat map at the same time NVDA -0.5 %, AAPL -1.1 % and COST -0.1 %. JPM's
  header -0.2 %. The check was done at about 08:13 New York time before the market
  opened. The header probably compares the pre-market price to yesterday's close,
  the heat map the last two closes. Both are still called "day change".
- **Expected:** the same definition or a clearer name (e.g. "previous trading day").

### M6. Country risk world map: Asia is pushed to the edge and Taiwan barely shows
- **View:** Supply chain > Country risk in the chain, `?t=NVDA&v=splc`
- **Shown:** the map is centred on the Pacific. The United States and Alaska are large
  in blue, South Korea a small patch at the left edge and Taiwan a dot of a few pixels,
  even though the table says Taiwan is 33.3 % (3 suppliers). Europe does not show at all.
  All countries have the same colour without a scale, so the share does not show on the map.
- **Expected:** the whole world or a crop to the data's countries, and colour intensity by share.

### M7. The theme network has no colour legend, and overlapping edges hide each other
- **View:** `?t=NVDA&v=themes`
- **Shown:** the meaning of the green, blue, pink and purple edges is not explained.
  The caption mentions only box size and the dashed line. AMD -> TSM is both a
  supplier and a customer edge, and so is ANET -> AVGO. Each pair is drawn as one line
  whose colour does not reveal the type.
- **Note on data:** "AMD -> TSM customer" and "ANET -> AVGO customer" are probably
  extraction errors (TSMC and Broadcom are suppliers).

### M8. The customer concentration table has duplicate rows and the wrong fiscal year
- **View:** `?t=NVDA&v=splc`, "Customer concentration per the filing"
- **Shown:** "one direct customer 22 %" and "Direct Customers 22 %" come from the same
  sentence, as does "another direct customer 14 %" twice. The rows "one direct
  customer 12 %" (sentence "For fiscal year 2025") and "13 %" (sentence "For fiscal year
  2024") say 2026 in the fiscal year column.
- **Expected:** one row per share and the fiscal year from the sentence.

---

## Minor / cosmetic

1. **The relationship table's "share %" column literally says "None"**,
   `?t=NVDA&v=splc` (Relationships and source texts). Should be empty or "–".
2. **Edges pass over boxes also near the centre.** In NVDA's competitor block the
   top row's (COHR, HPE, Samsung) lines pass between and over the lower boxes. In COST's
   subsidiary block the lower rows' lines pass through the top row's boxes.
3. **P/E history:** the guide line label "-1 std 25.9x" sits on top of the curve
   and is partly hidden, `?t=NVDA&v=fa` (P/E history). Axes and unit (x) are fine,
   and the curve has no drops to zero.
4. **Financials sub-tabs:** when clicking P/E history the underline stayed briefly
   under the Segments tab (transition animation, minor).
5. **Price comparison:** AMD's (blue) and HPE's (lavender) lines are almost the
   same colour and run on top of each other at about 250-300, `?t=NVDA&v=comp`.
   The axis (index 100) and legend are fine.
6. **Market:** the last column of the "Top gainers" table is cut off
   ("Market-", "105.3 bn"), `?t=NVDA&v=market`. The heat map has no colour legend,
   but the colours are right: red down, green up.
   The first load took about 40 s ("Fetching prices for ~950 companies").
7. **The theme index y axis has no unit.** Index 100 = start is clear only from the
   dashed line. Choosing a theme does not change the URL, so a theme cannot be linked.
8. **Suspicious numbers** (to check from the data): NVDA's Overview "Dividend yield
   0.2 % ↑ 1200.0 % vs prev. 12 months", even though dividends paid grew 834 -> 974 M.
   BRK-B's revenue growth exactly "↑ 0.0 %", and a green arrow on zero growth is misleading.
   In the theme table SKHY's annual return is 0.6 % and MU's 467.2 %.
9. **GLP-1 theme:** LLY and NVO are missing from the "No relationships with other members"
   list, even though neither has edges in the network (probably hidden competitor
   relationships, but the text is then imprecise).

---

## TradingView (Overview)

- `?t=NVDA&v=home`: iframe 772x570, inner chart 770x536. **The chart fills the area**,
  i.e. there is no strip. The symbol **NASDAQ:NVDA** is right.
- `?t=BRK-B&v=home`: the symbol **NYSE:BRK.B** is right, and the sizing is the same.
- `?t=SPCX&v=home`: symbol NASDAQ:SPCX.
- **Data was missing from all** (the header row "O∅ H∅ L∅ C∅", no price axis or
  candles) still about 15 s after loading. The time was 08:13 UTC-4, i.e. before the
  open. This is probably TradingView's own delivery, **not a sizing error**. Worth
  checking again during market hours.

## Checked and fine

- Network placement by type: supplier on the left, customer on the right,
  competitor at the top, subsidiary at the bottom and investment at the bottom right.
  Block headings are in the right places. Boxes do not overlap.
- The central company is a light box, and counterparties are dark with a border in the
  relationship type's colour.
- Dual roles show as two boxes with a marker ("HPE · supplier" / "HPE · competitor",
  "COHR · competitor/customer/investment").
- Competitor edges have no arrows (nor do others, see K1).
- COST: only competitors (top) and subsidiaries (bottom). Placement is right, and long
  names are shortened with an ellipsis.
- The annual chart, segments (horizontal bars, bn axis, the table sums to 100 %),
  debt and shareholder yield charts (negative net debt downwards) and price comparison
  indexing are fine.
- The dark theme is mostly readable. Tabs and sidebar links are visible.

## Not checked

- The views Relative valuation, Earnings impact, Disruption simulation, Insider trades,
  Holders, Compare and DCF
- The global views Screening, Customer dependence and Critical suppliers
- The Quarters tab and the Dividends and earnings releases tab (dividend chart)
- The themes Semiconductor equipment, Data center power, EVs and batteries, and Cloud and software
- The supply chain's "Chain margins" and "Shared suppliers" sections
- The network picture at distance 2 and with "Only the selected company's own relationships" off
- The click panel (the relationship list that opens by clicking a company)
- Row-by-row check of AAPL's relationship table (direction was verified from the vis.js data
  and NVDA's table)
- TradingView data during market hours
