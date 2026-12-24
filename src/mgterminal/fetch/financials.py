"""Financial figures from SEC's XBRL API (companyfacts).

The figures are already structured, so no language model is needed. Parsing
has two pitfalls that only show up in real data:

1. A concept's name changes over the years. NVIDIA's revenue is
   `RevenueFromContractWithCustomer...` until 2022 and `Revenues` after that.
   Each metric therefore has a list of alternatives, merged per period in
   order of priority.
2. Every 10-K repeats the comparison figures of earlier years. A period is
   therefore identified by its end date, not by the filing year, and for a
   restated figure the most recently filed value is used.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date
from typing import Any

from mgterminal.fetch.edgar import EdgarClient

COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"

# Figures update quarterly; a week is fresh enough.
MAX_CACHE_AGE_S = 7 * 24 * 3600

ANNUAL_FORMS = {"10-K", "10-K/A", "10-KT"}
# Fiscal year length in days. 52/53-week years fall within 364-371.
MIN_YEAR_DAYS, MAX_YEAR_DAYS = 330, 400


@dataclass(frozen=True)
class Metric:
    label: str
    kind: str  # "flow" = total for the period, "instant" = position at period end
    concepts: tuple[str, ...]
    unit: str = "USD"


METRICS: dict[str, Metric] = {
    "revenue": Metric("Revenue", "flow", (
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "RevenuesNetOfInterestExpense",  # banks
        "RegulatedAndUnregulatedOperatingRevenue",  # utilities (XEL)
        "OperatingLeaseLeaseIncome",  # REITs: rental income (CPT)
        "OperatingLeasesIncomeStatementLeaseRevenue",
        "RealEstateRevenueNet",
    )),
    "gross_profit": Metric("Gross profit", "flow", ("GrossProfit",)),
    "operating_income": Metric("Operating income", "flow", ("OperatingIncomeLoss",)),
    "net_income": Metric("Net income", "flow", (
        "NetIncomeLoss",
        "ProfitLoss",
    )),
    "rnd": Metric("R&D expense", "flow", ("ResearchAndDevelopmentExpense",)),
    "operating_cash_flow": Metric("Operating cash flow", "flow", (
        "NetCashProvidedByUsedInOperatingActivities",
    )),
    "capex": Metric("Capital expenditure", "flow", (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquireOtherPropertyPlantAndEquipment",  # LLY
    )),
    # EPS is left out on purpose: stock splits make it incomparable.
    # In SEC data older years are partly split-adjusted and partly not
    # (NVIDIA FY2022 3.85, FY2023 0.17).
    "cash": Metric("Cash", "instant", (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    )),
    "total_assets": Metric("Total assets", "instant", ("Assets",)),
    "long_term_debt": Metric("Long-term debt", "instant", (
        "LongTermDebt",
        "LongTermDebtNoncurrent",
    )),
    "equity": Metric("Shareholders' equity", "instant", (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    )),
    # Leverage and shareholder returns.
    "interest_expense": Metric("Interest expense", "flow", (
        "InterestExpense",
        "InterestExpenseNonoperating",
        "InterestExpenseDebt",
    )),
    "d_and_a": Metric("Depreciation and amortization", "flow", (
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "Depreciation",
    )),
    "dividends_paid": Metric("Dividends paid", "flow", (
        "PaymentsOfDividends",
        "PaymentsOfDividendsCommonStock",
    )),
    "buybacks": Metric("Share buybacks", "flow", (
        "PaymentsForRepurchaseOfCommonStock",
        "PaymentsForRepurchaseOfEquity",
    )),
    "stock_issuance": Metric("Share issuance", "flow", ("ProceedsFromIssuanceOfCommonStock",)),
    # LongTermDebt includes the current portion; if it is missing, sum the parts.
    "debt_noncurrent": Metric("Long-term debt (excluding current portion)", "instant",
                              ("LongTermDebtNoncurrent",)),
    "debt_current": Metric("Current portion of long-term debt", "instant", ("LongTermDebtCurrent", "DebtCurrent")),
    "short_borrowings": Metric("Short-term borrowings", "instant",
                               ("ShortTermBorrowings", "CommercialPaper")),
    # Net debt also includes short-term investments (NVIDIA, Apple: tens of $B).
    "short_investments": Metric("Short-term investments", "instant", (
        "ShortTermInvestments",
        "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
        "MarketableSecurities",  # NVIDIA: no Current suffix
    )),
}

# Period skeleton: these metrics' end dates define the fiscal years.
_ANCHORS = ("net_income", "revenue", "operating_cash_flow")


def _days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def _annual_rows(facts: dict[str, Any], concept: str, metric: Metric) -> list[dict[str, Any]]:
    """Annual values of a concept, from 10-K filings only."""
    node = facts.get("us-gaap", {}).get(concept)
    if not node:
        return []
    rows = node.get("units", {}).get(metric.unit, [])
    out = []
    for row in rows:
        if row.get("form") not in ANNUAL_FORMS or row.get("fp") != "FY":
            continue
        if metric.kind == "flow":
            start = row.get("start")
            # An annual report also has quarterly values; only the full year counts.
            if not start or not MIN_YEAR_DAYS <= _days(start, row["end"]) <= MAX_YEAR_DAYS:
                continue
        out.append(row)
    return out


def _by_period(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """End date -> most recently filed row (restatements win)."""
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        current = best.get(row["end"])
        if current is None or row.get("filed", "") > current.get("filed", ""):
            best[row["end"]] = row
    return best


def parse_companyfacts(facts_json: dict[str, Any], *, years: int = 5) -> list[dict[str, Any]]:
    """Annual metrics from oldest to newest.

    Returns at most `years` fiscal years. A missing value is None: not every
    company reports every concept (banks have no gross profit).
    """
    facts = facts_json.get("facts", {})

    # Fiscal years: end date and the first filing in which the period appeared.
    # A period first appears in its own 10-K, so the smallest fy is the right year.
    periods: dict[str, int] = {}
    for key in _ANCHORS:
        metric = METRICS[key]
        for concept in metric.concepts:
            for row in _annual_rows(facts, concept, metric):
                fy = row.get("fy") or int(row["end"][:4])
                periods[row["end"]] = min(fy, periods.get(row["end"], fy))
    if not periods:
        return []

    # The same fiscal year can get two end dates (e.g. a 52/53-week calendar
    # shift). Keep the latest one per year.
    by_year: dict[int, str] = {}
    for end, fy in periods.items():
        if fy not in by_year or end > by_year[fy]:
            by_year[fy] = end
    selected = sorted(by_year.items())[-years:]

    table = []
    for fy, end in selected:
        record: dict[str, Any] = {"fiscal_year": fy, "period_end": end}
        for key, metric in METRICS.items():
            record[key] = None
            candidates = []
            for concept in metric.concepts:
                row = _by_period(_annual_rows(facts, concept, metric)).get(end)
                if row is not None:
                    candidates.append(row["val"])
                    if key not in MAX_OF_CONCEPTS:
                        break
            if candidates:
                # Some revenue concepts are only part of revenue (CPT's
                # RevenueFromContract... $0.01B vs rental income ~$1.5B):
                # the total is the largest candidate.
                record[key] = max(candidates) if key in MAX_OF_CONCEPTS else candidates[0]
        bank = _bank_revenue(facts, end)
        if bank and (record["revenue"] is None or bank_revenue_wins(record["revenue"], bank)):
            record["revenue"] = bank
        table.append(record)

    _fill_from_quarters(facts_json, table)

    _add_derived(table)
    return table


MAX_OF_CONCEPTS = {"revenue"}


def _instant_or_flow(facts: dict[str, Any], concept: str, end: str) -> float | None:
    metric = Metric("", "flow", (concept,))
    row = _by_period(_annual_rows(facts, concept, metric)).get(end)
    return row["val"] if row else None


def _bank_revenue(facts: dict[str, Any], end: str) -> float | None:
    """Bank revenue = net interest income + noninterest income, if both are reported.

    MTB's and HBAN's RevenueFromContract... contains only fee income
    (~$1.6B), which understates revenue several times over.
    """
    nii = _instant_or_flow(facts, "InterestIncomeExpenseNet", end)
    nonint = _instant_or_flow(facts, "NoninterestIncome", end)
    if nii is None or nonint is None:
        return None
    return nii + nonint


def bank_revenue_wins(reported: float, bank: float) -> bool:
    """The bank calculation wins only if the reported figure is clearly smaller."""
    return bank > reported * 1.5


def _fill_from_quarters(facts_json: dict[str, Any], table: list[dict[str, Any]]) -> None:
    """A missing annual value as the sum of four quarters.

    LHX's FY2025 10-K lacks the full-year revenue row, although the quarters
    are in the data.
    """
    if not table:
        return
    quarters = {r["period_end"]: r for r in parse_quarterly(facts_json, quarters=40)}
    ends = sorted(quarters)
    for record in table:
        end = record["period_end"]
        if end not in quarters:
            continue
        idx = ends.index(end)
        window = ends[max(0, idx - 3):idx + 1]
        if len(window) != 4 or not 330 <= _days(window[0], end) + 91 <= 400:
            continue
        for key in FLOW_KEYS:
            if record.get(key) is None:
                values = [quarters[e].get(key) for e in window]
                if all(v is not None for v in values):
                    record[key] = sum(values)


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or not denominator:
        return None
    return numerator / denominator


def _add_derived(table: list[dict[str, Any]]) -> None:
    previous = None
    for record in table:
        revenue = record["revenue"]
        record["gross_margin"] = _ratio(record["gross_profit"], revenue)
        record["operating_margin"] = _ratio(record["operating_income"], revenue)
        record["net_margin"] = _ratio(record["net_income"], revenue)
        ocf, capex = record["operating_cash_flow"], record["capex"]
        record["free_cash_flow"] = ocf - capex if ocf is not None and capex is not None else None
        prev_revenue = previous["revenue"] if previous else None
        record["revenue_growth"] = (
            revenue / prev_revenue - 1 if revenue is not None and prev_revenue else None
        )
        _add_leverage(record)
        if previous is not None and previous.get("short_investments") is not None \
                and record.get("short_investments") is None:
            # Investments were found for the previous year but not now (NVDA FY2026:
            # a company-specific concept) -> net debt would be overstated. Better empty.
            record["net_debt"] = record["net_debt_ebitda"] = None
        previous = record


def _add_leverage(record: dict[str, Any]) -> None:
    """Total debt, net debt, EBITDA and their ratios.

    Total debt = long-term debt including the current portion + short-term borrowings.
    An estimate: companies tag their debt differently, so the figure can differ
    from the financial statements' own net debt by a few percent.
    """
    get = record.get
    if get("debt_noncurrent") is not None and get("debt_current") is not None:
        long_term = get("debt_noncurrent") + get("debt_current")
    else:
        long_term = get("long_term_debt")
    parts = [v for v in (long_term, get("short_borrowings")) if v is not None]
    total = sum(parts) if parts else None
    record["total_debt"] = total
    ebitda = (get("operating_income") + get("d_and_a")
              if get("operating_income") is not None and get("d_and_a") is not None else None)
    record["ebitda"] = ebitda
    net_debt = (total - (get("cash") or 0) - (get("short_investments") or 0)
                if total is not None else None)
    record["net_debt"] = net_debt
    record["net_debt_ebitda"] = net_debt / ebitda if net_debt is not None and ebitda and ebitda > 0 else None
    interest = get("interest_expense")
    record["interest_coverage"] = (get("operating_income") / interest
                                   if get("operating_income") is not None and interest and interest > 0 else None)
    equity = get("equity")
    record["debt_to_equity"] = total / equity if total is not None and equity and equity > 0 else None
    paid = [get(k) for k in ("dividends_paid", "buybacks")]
    record["shareholder_cash"] = (sum(v or 0 for v in paid) - (get("stock_issuance") or 0)
                                  if any(v is not None for v in paid) else None)


def fetch_companyfacts(client: EdgarClient, cik: int, *, store: bool = True) -> dict[str, Any]:
    """Fetch companyfacts; the cache is good for a week."""
    url = COMPANYFACTS_URL.format(cik=cik)
    cached = client._cache_path(url)
    fresh = cached.exists() and time.time() - cached.stat().st_mtime < MAX_CACHE_AGE_S
    return client.get_json(url, use_cache=fresh, store=store)


def annual_financials(cik: int, *, years: int = 5,
                      client: EdgarClient | None = None) -> list[dict[str, Any]]:
    """The company's metrics for the latest fiscal years."""
    if client is not None:
        return parse_companyfacts(fetch_companyfacts(client, cik), years=years)
    with EdgarClient() as own:
        return parse_companyfacts(fetch_companyfacts(own, cik), years=years)


# --- Quarterly figures and trailing 12 months (TTM) -------------------------
#
# A 10-Q income statement has both the quarter and the year-to-date total,
# but the cash flow statement only the year-to-date. Q4 is not reported
# separately at all. Discrete quarters are therefore always derived from
# cumulative values: Q_n = YTD_n - YTD_(n-1). The same formula works for all flows.

QUARTER_FORMS = {"10-Q", "10-Q/A", "10-K", "10-K/A", "10-KT"}
FLOW_KEYS = tuple(k for k, m in METRICS.items() if m.kind == "flow")
INSTANT_KEYS = tuple(k for k, m in METRICS.items() if m.kind == "instant")


def _cumulative_by_start(facts: dict[str, Any], metric: Metric,
                         prefer_max: bool = False) -> dict[str, dict[str, Any]]:
    """Concept -> {fiscal year start -> {end -> row}} for cumulative values.

    The first concept with data wins, per period start date.
    """
    merged: dict[str, dict[str, dict[str, Any]]] = {}
    for concept in metric.concepts:
        node = facts.get("us-gaap", {}).get(concept)
        if not node:
            continue
        found: dict[str, dict[str, dict[str, Any]]] = {}
        for row in node.get("units", {}).get(metric.unit, []):
            start = row.get("start")
            if row.get("form") not in QUARTER_FORMS or not start:
                continue
            days = _days(start, row["end"])
            if not 75 <= days <= MAX_YEAR_DAYS:
                continue
            if row.get("form", "").startswith("10-Q") and days > 290:
                # Mislabeled row: FIX had a 10-Q covering all of 2025, value
                # $1.83B -> it overrode the 10-K's $9.10B and made Q4 negative.
                continue
            bucket = found.setdefault(start, {})
            current = bucket.get(row["end"])
            if current is None or row.get("filed", "") > current.get("filed", ""):
                bucket[row["end"]] = row
        for start, ends in found.items():
            current = merged.get(start)
            if current is None:
                merged[start] = ends
            elif prefer_max and max(r["val"] for r in ends.values()) > max(r["val"] for r in current.values()):
                # For revenue the larger concept is the total (CPT: rental income).
                merged[start] = ends
    return merged


def _discrete_quarters(cumulative: dict[str, dict[str, dict[str, Any]]]) -> dict[str, float]:
    """End date -> discrete quarter value."""
    out: dict[str, float] = {}
    for start, ends in cumulative.items():
        previous_val = 0.0
        previous_days = 0
        for end in sorted(ends):
            days = _days(start, end)
            # Cumulative values must grow in roughly quarter-long steps; otherwise
            # (e.g. a half-year report without Q1) the difference is not a quarter.
            if not 75 <= days - previous_days <= 105:
                previous_val, previous_days = ends[end]["val"], days
                continue
            out[end] = ends[end]["val"] - previous_val
            previous_val, previous_days = ends[end]["val"], days
    return out


def _clean_quarters(key: str, quarters: dict[str, float]) -> dict[str, float]:
    """Reject obvious data errors in quarterly revenue.

    - negative revenue (FIX: wrong cumulative value)
    - more than 2.5 times the median of other quarters (LHX: a full-year value
      tagged as a quarter). Better missing than wrong.
    """
    if key != "revenue" or not quarters:
        return quarters
    out: dict[str, float] = {}
    raw: list[float] = []
    for end in sorted(quarters):
        value = quarters[end]
        if value < 0:
            continue
        # Compare with the largest of the three previous RAW quarters: a median or
        # accepted values rejected fast-growing NVIDIA's quarters in a chain
        # reaction. NVDA's largest step is ~1.9x, LHX's bad row ~3.9x.
        previous = raw[-3:]
        raw.append(value)
        if len(previous) == 3 and max(previous) > 0 and value > 3 * max(previous):
            continue
        out[end] = value
    return out


def _bank_quarters(facts: dict[str, Any], revenue: dict[str, float]) -> dict[str, float]:
    """Bank correction for quarters (like _bank_revenue for years): net interest income +
    noninterest income replaces reported revenue if clearly larger (FITB, MTB, HBAN)."""
    parts = [_discrete_quarters(_cumulative_by_start(facts, Metric(name, "flow", (concept,))))
             for name, concept in (("Net interest income", "InterestIncomeExpenseNet"), ("Noninterest income", "NoninterestIncome"))]
    out = dict(revenue)
    for end in set(parts[0]) & set(parts[1]):
        bank = parts[0][end] + parts[1][end]
        if bank > 0 and (out.get(end) is None or bank_revenue_wins(out[end], bank)):
            out[end] = bank
    return out


def _flow_quarters(facts: dict[str, Any]) -> dict[str, dict[str, float]]:
    by_metric = {key: _clean_quarters(key, _discrete_quarters(
        _cumulative_by_start(facts, METRICS[key], prefer_max=key in MAX_OF_CONCEPTS)))
                 for key in FLOW_KEYS}
    by_metric["revenue"] = _bank_quarters(facts, by_metric.get("revenue", {}))
    return by_metric


def parse_quarterly(facts_json: dict[str, Any], *, quarters: int = 8) -> list[dict[str, Any]]:
    """Discrete quarters from oldest to newest."""
    facts = facts_json.get("facts", {})
    by_metric = _flow_quarters(facts)
    anchor = by_metric.get("net_income") or by_metric.get("revenue") or {}
    ends = sorted(set(anchor) | set(by_metric.get("revenue", {})))[-quarters:]
    table = []
    for end in ends:
        record: dict[str, Any] = {"period_end": end}
        for key in FLOW_KEYS:
            record[key] = by_metric[key].get(end)
        table.append(record)
    _add_derived(table)
    for record in table:
        record["revenue_growth"] = None  # quarter-over-quarter growth is not comparable
    return table


def _latest_instant(facts: dict[str, Any], metric: Metric) -> tuple[str, float] | None:
    best = None
    for concept in metric.concepts:
        node = facts.get("us-gaap", {}).get(concept)
        if not node:
            continue
        for row in node.get("units", {}).get(metric.unit, []):
            if row.get("form") not in QUARTER_FORMS:
                continue
            key = (row["end"], row.get("filed", ""))
            if best is None or key > best[0]:
                best = (key, row["val"])
        if best is not None:
            break
    return (best[0][0], best[1]) if best else None


def parse_ttm(facts_json: dict[str, Any]) -> dict[str, Any]:
    """Trailing 12 months: the sum of the four latest discrete quarters.

    Balance sheet items from the latest filing (10-Q or 10-K). Without quarterly
    data the latest fiscal year is used.
    """
    facts = facts_json.get("facts", {})
    record: dict[str, Any] = {"basis": "TTM", "period_end": None}
    any_value = False
    by_metric = _flow_quarters(facts)
    for key in FLOW_KEYS:
        quarters = by_metric[key]
        last = sorted(quarters)[-4:]
        # Four quarters must cover about a year; a gap would make the sum wrong.
        if len(last) == 4 and 330 <= _days(last[0], last[-1]) + 91 <= 400:
            record[key] = sum(quarters[e] for e in last)
            record["period_end"] = max(record["period_end"] or "", last[-1])
            any_value = True
        else:
            record[key] = None
    for key in INSTANT_KEYS:
        found = _latest_instant(facts, METRICS[key])
        record[key] = found[1] if found else None
    if not any_value:
        annual = parse_companyfacts(facts_json, years=1)
        if not annual:
            return {}
        record = {**annual[-1], "basis": "FY"}
        return record
    annual = parse_companyfacts(facts_json, years=1)
    yearly = annual[-1]["revenue"] if annual else None
    if record.get("revenue") and yearly and not 0.5 <= record["revenue"] / yearly <= 2.0:
        # Banks' quarterly data often holds only fee income (MTB $1.7B vs $9.7B):
        # valuation then uses the fiscal year figure.
        record["revenue"] = None
    record["revenue_growth"] = None
    _add_derived([record])
    record["revenue_growth"] = None
    return record


def shares_outstanding(facts_json: dict[str, Any]) -> float | None:
    """Cover page share count. Missing for multi-class companies (GOOGL)."""
    rows = (facts_json.get("facts", {}).get("dei", {})
            .get("EntityCommonStockSharesOutstanding", {}).get("units", {}).get("shares", []))
    if not rows:
        return None
    latest = max(rows, key=lambda r: (r.get("end", ""), r.get("filed", "")))
    same = [r["val"] for r in rows if r.get("end") == latest["end"] and r.get("filed") == latest.get("filed")]
    return float(sum(same)) if len(same) > 1 else float(latest["val"])


def ttm_financials(cik: int, *, client: EdgarClient | None = None) -> dict[str, Any]:
    """Trailing 12 months as a live fetch (when no prebuilt data exists)."""
    if client is not None:
        return parse_ttm(fetch_companyfacts(client, cik))
    with EdgarClient() as own:
        return parse_ttm(fetch_companyfacts(own, cik))


def quarterly_financials(cik: int, *, quarters: int = 8,
                         client: EdgarClient | None = None) -> list[dict[str, Any]]:
    if client is not None:
        return parse_quarterly(fetch_companyfacts(client, cik), quarters=quarters)
    with EdgarClient() as own:
        return parse_quarterly(fetch_companyfacts(own, cik), quarters=quarters)
