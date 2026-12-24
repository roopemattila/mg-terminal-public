# Rule layer for investment rows — measurement 2026-10-13

Module: `src/mgterminal/analyze/investments.py`. Wired into the
`Store.relationships(reviewed=True)` default. The database does not change;
`reviewed=False` returns the raw data.

## Classes

| Class | Action at read time |
|---|---|
| `ok` | passed through as is |
| `portfolio` | dropped (portfolio, fund, pension plan or bond position) |
| `reversed` | type `investment` -> `owner`, source/target unchanged, `reviewed="reversed"` |
| `other` | dropped (no ownership: an Exhibit 21 subsidiary without a % stake, a generic target, the remaining stake acquired, royalty/licence/collaboration without a share word) |

A reversed row is presented as `owner` (schema: "target owns a stake in
source"). That keeps the invariant "source = the filing's issuer", matches the
prompt's existing rule and the database's earlier owner rows (SNDK -> WDC),
and the view (flow/INVERSE_ROLE) already draws it correctly.

## All data (3 697 investment rows, 328 filings)

| Class | Rows | Filings |
|---|---:|---:|
| ok | 3 408 | 320 |
| other | 167 | 48 |
| portfolio | 99 | 13 |
| reversed | 23 | 16 |

Note: the estimate "~3 000 portfolio rows" did not hold. There are about 100
genuine portfolio rows, and they are concentrated in a few financial companies.
Most of the "investment problem" is something other than portfolios (see the
financial reviewer's sample below: 47 % of rows are "other").

### portfolio — by reporter

| Reporter | Rows |
|---|---:|
| KKR | 42 |
| BX | 27 |
| CB | 9 |
| CINF | 6 |
| BRK-B | 4 |
| LII | 4 |
| ARE, ALL, MRSH, JPM, NEE, DUK, TROW | 1 each |

(Only 13 reporters; top 15 = all.)

### portfolio — 10 examples

| Reporter | Target | Evidence |
|---|---|---|
| CINF | Microsoft Corporation | The five largest holdings in our common stock portfolio were Apple, Microsoft ... |
| CINF | Apple Inc. | Apple Inc. was our largest single common stock investment, comprising 7.7% of our publicly traded common stock portfolio |
| BRK-B | Apple Inc. | The five largest holdings at each date were American Express Company, Apple Inc., ... |
| CB | Citigroup Inc. | The following table presents our 10 largest global exposures to corporate bonds by fair value |
| KKR | Acteon Group Ltd. | realized loss on our private equity investment, Acteon Group Ltd. (energy sector) |
| KKR | Seiyu Group | realized proceeds from the sale of our investments in Seiyu Group (consumer products sector) held by Asian Fund IV |
| KKR | BridgeBio Pharma, Inc. | mark-to-market losses primarily relating to our investment in BridgeBio Pharma, Inc. (NASDAQ: BBIO) ... (healthcare sector) |
| BX | BREIT | Inflows were driven by $9.2 billion from BREDS, $7.2 billion from BREIT ... |
| BX | BCP Asia I | BCP Asia II (Sep 2021 / Sep 2027) |
| LII | U.K. government index-linked securities | This category includes investments in U.K. government index-linked securities ... |

### reversed — 10 examples (all 23 checked by eye, none wrong)

| Reporter | Target (= owner) | Evidence |
|---|---|---|
| COHR | NVIDIA CORP | On March 2, 2026, NVIDIA made a $2 billion investment in the Company through the purchase of shares of the Company's Common Stock. |
| SNPS | NVIDIA CORP | ... a private placement with NVIDIA Corporation, pursuant to which we sold ... shares of our common stock |
| LITE | NVIDIA CORP | ... issuance and sale of ... shares of our Series A Convertible Preferred Stock ... to NVIDIA Corporation |
| SNDK | WDC | WDC owned 28,827,787, or 19.9%, of the outstanding shares of the Company's common stock. |
| BE | SK ecoplant Co., Ltd. | SK ecoplant ... currently owns approximately 2.5% of our Class A common stock. |
| KHC | Berkshire Hathaway Inc. | all shares of our common stock held by Berkshire Hathaway |
| OXY | Berkshire Hathaway Inc. | Occidental issued 100,000 shares of Occidental series A preferred stock ... to Berkshire Hathaway |
| CARR | Viessmann | we issued 58,608,959 shares of our common stock to Viessmann |
| KEY | Scotia Bank | Scotiabank holds approximately 14.9% of our issued and outstanding common shares. |
| WRB | Mitsui Sumitomo Insurance | MSI owned 13.4% of the Company's outstanding common stock |

Others: CHTR/Liberty Broadband, FANG/Endeavor, IVZ/MassMutual, KDP/JAB,
SLB/Aker (2), HSY/Hershey Trust, COHR (4 more rows).

### other — 10 examples

| Reporter | Target | Evidence |
|---|---|---|
| MRK | Daiichi Sankyo | Raludotatug deruxtecan is being developed as part of a collaboration with Daiichi Sankyo. |
| PFE | VALNEVA SE | VLA15 is being developed in collaboration with Valneva SE. |
| BIIB | MORPHOSYS | we paid a $35.0 million milestone payment to MorphoSys |
| BIIB | VANQUA BIO | we entered into a license agreement with Vanqua |
| CAT | M.O.P.E.S.A. Motores Power | (Exhibit 21 row without a stake) |
| GM | Automotive China JVs | (generic target) |
| AXON | strategic investee | (generic target) |
| BSX | BOLT MEDICAL | remeasurement of our previously held investment ... (remaining stake acquired) |
| CRL | Vital River | Payment of $19.1 million for the remaining 8% equity interest in Vital River |
| PSX | Cenovus Energy | we acquired the remaining 50% ownership interest in WRB from ... Cenovus (seller) |

other by reporter: CAT 27, MRK 15, PFE 12, BIIB 9, LLY 7, BXP 7, BE 6,
MPC 6, ABBV 5, REGN 5, DLR 4, GILD 4, GM 3, EXR 3, WMB 3.

## Measurement against the financial reviewer's hand sample

`data/gold/investment_otos_2026-10-13.csv`, 150 rows (ok 59, other 70,
portfolio 13, reversed 8).

| hand \ rule | ok | other | portfolio | reversed |
|---|---:|---:|---:|---:|
| ok (59) | **59** | 0 | 0 | 0 |
| other (70) | 50 | 19 | 1 | 0 |
| portfolio (13) | 3 | 0 | 10 | 0 |
| reversed (8) | 3 | 0 | 0 | 5 |

- **False positives on ok rows: 0 / 59.** No genuine stake is hidden.
- A drop/reversal always lands in the right class (other->portfolio = BX's AUM class,
  both are dropped).
- Recall: portfolio 10/13, reversed 5/8, other 19/70.
- Missed: reversed CHTR (a shareholder's buyback agreement), CPAY (Mastercard
  buys a stake in a subsidiary business), AES (GIP buys a stake in a subsidiary);
  portfolio NTRS Visa B, APO GBTG, IQV NQ Fund V.

**Caveat:** the sample was used to tune the rules (in-sample). The numbers are
therefore optimistic; the next independent sample will tell the real precision.

## Risks

- Of the 167 other rows in all data I checked all by eye: most are
  collaboration/licence partners (MRK, PFE, LLY, BIIB, GILD, REGN) and
  Exhibit 21 subsidiaries (CAT). Edge cases: GILD/Arcus (Gilead owns a stake in
  Arcus, but the evidence talks only about collaboration - dropped, because the
  evidence does not support ownership); UBER/"The Public Investment Fund" is not
  dropped (named).
- "acquired the remaining" also drops a row where the target is the seller or a
  JV partner (PSX/Cenovus) — the right outcome, but for a different reason.
- A reversed row can be a duplicate if an owner row for the same holding already
  exists; the network picture then shows the same edge twice.
- The rules are English regexes. New phrasings stay in the ok class
  (the cautious direction).
