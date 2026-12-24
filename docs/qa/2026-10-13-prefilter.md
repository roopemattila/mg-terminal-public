# Risk factor prefilter - measurement without the language model (2026-10-13)

Branch `dev/2026-10-13`. No language model, no database writes, no network fetches.
Reproduce: `python scripts/measure_prefilter.py --window 0` (about 1 min, 6 processes).

## What was done

- `src/mgterminal/extract/prefilter.py` - a pure filter. A paragraph is kept if it
  has at least one company candidate: a legal entity suffix (Inc, Corp, Ltd, plc, N.V.,
  AG, S.A., LLC, Holdings ...), a capitalised word mid-sentence (not on the common
  word list), an abbreviation of 2-6 characters (not on the common abbreviation list:
  US, SEC, GAAP, AI, EU ...), an internal capital (BioNTech, AbbVie), a leading digit
  (3M, 3SBio), a person's initial (J. Hyatt Brown), plus a safety rule
  counterparty word (customer/supplier/vendor/partner/licensor ...) + a percentage.
  A sentence-initial word counts if it never appears in lower case in the section
  ("Evotec upfront fee"). The issuer's own name alone does not save a paragraph,
  but the own name + a capitalised word ("Entergy Louisiana", "Southern Company Gas") does.
- Paragraph = lines joined up to the end of the sentence (at most 3 000 characters),
  because some filings are hard-wrapped and a table row breaks into cells.
  A removed span is replaced with `[...]`, so the model does not build a quote across it.
- Flag: `MGT_PREFILTER=1` (default off), `MGT_PREFILTER_WINDOW=0` (neighbouring paragraphs).
- Wiring: `pipeline.py`, `Pipeline.process_filing()` right after `split_10k()`.
  `prefilter_section()` touches only the `item1a_risk_factors` section;
  `customer_concentration`, Exhibit 21 and other sections are returned as the same object.

## Results (the whole cache: 498 filings, 468 with a risk factor section)

| | window 0 (default) | window 1 |
|---|---|---|
| Characters removed (total) | **55.7 %** (47.4 M -> 21.0 M) | 37.6 % |
| Removed per filing, median | **65.7 %** | 45.0 % |
| p10 / p25 / p75 / p90 | 28.6 / 47.9 / 76.1 / 82.9 % | 9.6 / 24.0 / 59.4 / 68.9 % |
| Paragraphs removed | 74.6 % | 51.8 % |
| Lost risk factor relationships | **56 / 2 126 = 2.6 %** | 25 / 2 126 = 1.2 % |
| of which a named target (rough estimate) | 17 (0.8 % of all) | 2 |

Distribution, window 0 (share removed per filing):

```
  0-10 %    9    50-60 %   62
 10-20 %   13    60-70 %   85
 20-30 %   27    70-80 %  123
 30-40 %   41    80-90 %   59
 40-50 %   38    90-100%   11
```

Loss = database `relationships` rows whose `section` is the risk factor section and
whose evidence (normalised like the extraction's verbatim check) is found in the
original section but not in the filtered one. The evidence of all 2 126 rows was
found in the original section, so the measurement covers all of them.

Loss by type (window 0): competitor 23/415, investment 11/465,
customer 11/353, subsidiary 7/655, supplier 3/179, owner 1/59.

**Most of the losses are junk** that the filter correctly removes: the target is a group,
not a company ("OTC markets", "banks", "joint ventures", "large vehicle dismantlers",
"two Japanese partners", "data center end market"). 39/56 of the rows are like this.

## 10 lost examples (named targets, window 0)

1. EXPE -subsidiary-> trivago N.V. (3 rows): "We also generate advertising revenue from trivago, a leading hotel metasearch website." - a lower-case brand, not recognisable from case.
2. PEP -subsidiary-> poppi: "we acquired all of the outstanding equity interest in poppi, a prebiotic soda business" - same reason.
3. P (Everpure) -subsidiary-> 1touch: "...definitive agreement for the purchase of 1touch..." - same reason.
4. FDXF -owner-> FedEx: "FedEx retained 19.9% of the outstanding shares of our common stock following the Spin-Off." - the parent's name is the issuer's ("FedEx Freight") own word, so it is read as a self-reference.
5. FDXF -investment-> FedEx: "...own equity interests in both us and FedEx." - same.
6. CBOE -supplier-> FINRA / OCC: "FINRA and OCC provide certain regulatory services..." - regulator abbreviations are on the common abbreviation list on purpose.
7. NTRS -investment-> VISA: a table heading in CAPITALS ("SWAPS RELATED TO SALE OF CERTAIN VISA CLASS B COMMON SHARES") - all-caps lines are skipped by the abbreviation rule.
8. COO -customer-> Biofinity: a page footer garbles the line ("24 THE COOPER COMPANIES, INC. AND SUBSIDIARIES Biofinity,").
9. ETR -subsidiary-> System Energy: "The System Energy nuclear fuel company VIE..." - both words are common words.
10. APO -investment-> Fund IX: "The performance allocation losses from Fund IX..." - "Fund" and "IX" are common words.

Others: TFC -> TRUIST BANK (the evidence does not name the bank), PLD -> Prologis China
Logistics Venture (the evidence does not name the target), ERIE -> Erie Insurance Exchange.

## Effect on total time - a correction to the estimate in CLAUDE.md

The risk factor section is only **24.8 %** of the text sent to the language model
(the whole cache: item8 70 M, item1a 47 M, item7 41 M, item1 30 M characters).
Removing 55.7 % of it reduces the total input by about **14 %** (window 1: about 9 %).
"Would halve the time" applies only to the risk factor section's own share, not the
whole run. The largest section is item8 (37 %), but it holds the customer concentration
notes, so the same filter must not be run there as is.

## Caveats

- **This is not the evaluator's measurement.** The loss estimate only says how many
  current relationships fall in the removed text. It does not say whether a shorter input
  changes the model's output in the kept paragraphs (chunks are composed differently,
  a 3 000-character chunk fits more company paragraphs). The effect can go either way.
- The common word and abbreviation lists were tuned on the same data that was measured
  (an in-sample result). On new filings the loss is probably slightly larger.
- "Named target" is a rough heuristic (capital initial, not "the/other/large ...").
- 30 filings have no risk factor section at all; the filter does not affect them.
- Section parsing sometimes puts financial statement tables into the risk factor section
  (Allstate, Chevron), so some "risk factor relationships" are really item8 data.

## Recommendation

1. Keep the flag off until the evaluator has measured recall on the `data/gold/`
   set on at least a few filings with the flag on and off.
2. If enabled: `MGT_PREFILTER=1`, `MGT_PREFILTER_WINDOW=0`.
   Loss 2.6 %, of which genuine named targets about 0.8 % (17 rows of 2 126),
   and even those are lower-case brands, the parent's name or regulators.
   Window 1 halves the loss (1.2 %), but the saving drops from 55.7 % to 37.6 %.
3. The expected overall speedup is about 14 %, not 50 %. If the goal is to halve the
   time, the next target is item8 - but only so that the customer concentration notes
   are protected the same way as `customer_concentration`.
