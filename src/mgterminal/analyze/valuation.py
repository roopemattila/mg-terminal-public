"""Valuation multiples and the peer group (relative valuation).

Market cap comes from the price source, income and balance sheet data from SEC XBRL.
Multiples are computed from the latest fiscal year, so they are
"trailing", not forecasts.
"""

from __future__ import annotations

from statistics import median
from typing import Any, Iterable


def _div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


def valuation(financials: list[dict[str, Any]], quote: dict[str, Any] | None,
              ttm: dict[str, Any] | None = None) -> dict[str, Any]:
    """Valuation multiples for one company.

    If trailing twelve-month figures (TTM) are available, the multiples are computed from them:
    they are fresher than the latest fiscal year (NVIDIA's fiscal year ends
    in January, so in October TTM includes two newer quarters).
    Growth and margins always come from the fiscal year, so they are
    comparable across companies.

    P/E is left empty for a loss-making company: a negative multiple says
    nothing and would distort the median.
    """
    latest = financials[-1] if financials else {}
    quote = quote or {}
    ttm = ttm or {}
    use_ttm = ttm.get("basis") == "TTM" and ttm.get("net_income") is not None

    def pick(key: str) -> Any:
        if use_ttm and ttm.get(key) is not None:
            return ttm[key]
        return latest.get(key)

    price, prev = quote.get("price"), quote.get("previous_close")
    market_cap = quote.get("market_cap")
    # Balance sheet items always from the latest filing (the 10-Q balance sheet on the TTM row).
    debt = ttm.get("long_term_debt") if ttm.get("long_term_debt") is not None else latest.get("long_term_debt")
    cash = ttm.get("cash") if ttm.get("cash") is not None else latest.get("cash")
    enterprise_value = None
    if market_cap is not None:
        enterprise_value = market_cap + (debt or 0) - (cash or 0)

    net_income = pick("net_income")
    return {
        "price": price,
        "day_change": _div(price, prev) - 1 if _div(price, prev) is not None else None,
        "market_cap": market_cap,
        "enterprise_value": enterprise_value,
        "pe": _div(market_cap, net_income) if net_income and net_income > 0 else None,
        "ev_sales": _div(enterprise_value, pick("revenue")),
        "fcf_yield": _div(pick("free_cash_flow"), market_cap),
        "basis": "TTM" if use_ttm else "FY",
        "revenue_growth": latest.get("revenue_growth"),
        "gross_margin": latest.get("gross_margin"),
        "operating_margin": latest.get("operating_margin"),
        "net_margin": latest.get("net_margin"),
        "fiscal_year": latest.get("fiscal_year"),
    }


def counterparties(
    relationships: Iterable[dict[str, Any]],
    company_id: str,
    rel_type: str,
    *,
    listed: dict[str, dict[str, Any]],
    min_mentions: int = 1,
) -> list[dict[str, Any]]:
    """Listed counterparties of the selected company for one relationship type.

    The competitor relationship is symmetric, so it is counted in both directions.
    Suppliers and customers are directed: a supplier is the source of an edge
    or the target of the selected company's 'customer' edge, and vice versa.

    Returns companies by number of mentions, most mentioned first.
    `mentions` is the number of filings in which the relationship appears.
    """
    mirror = {"supplier": "customer", "customer": "supplier"}
    filings: dict[str, set[str]] = {}
    for row in relationships:
        source, target, kind = row["source_id"], row["target_id"], row["type"]
        other = None
        if kind == rel_type and source == company_id:
            other = target
        elif target == company_id and (
            kind == rel_type if rel_type == "competitor" else kind == mirror.get(rel_type)
        ):
            other = source
        if other is None or other == company_id or other not in listed:
            continue
        filings.setdefault(other, set()).add(row.get("filing_id") or "")

    peers = [
        {**listed[pid], "mentions": len(fids)}
        for pid, fids in filings.items()
        if len(fids) >= min_mentions
    ]
    peers.sort(key=lambda p: (-p["mentions"], p["name"]))
    return peers


# A competitor edge qualifies for the peer group only with this confidence. In the financial
# reviewer's sample (8 companies, 57 listed company pairs) about half of the competitors were
# not genuine peers: customers, partners and parties to
# litigation. A threshold of 0.9 removed 11 of them and lost 2 valid ones; 0.8 let
# collaboration partners through.
PEER_MIN_CONFIDENCE = 0.9
# In the notes to the financial statements (item 8) a "competitor" is usually
# a party to litigation, an agreement or a spin-off.
PEER_EXCLUDED_SECTION = "item8"
MIN_PEER_GROUP = 3  # no median is shown for a smaller group


def peer_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rows from which the peer group is formed: uncertain competitors dropped.

    Other relationship types are left unchanged.
    """
    return [
        r for r in rows
        if r["type"] != "competitor" or (
            (r.get("confidence") or 0) >= PEER_MIN_CONFIDENCE
            and not (r.get("section") or "").startswith(PEER_EXCLUDED_SECTION)
        )
    ]


VALUATION_KEYS = ("pe", "ev_sales", "fcf_yield", "revenue_growth",
                  "gross_margin", "operating_margin", "net_margin")


def peer_median(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    """Peer group median of each figure, skipping missing ones."""
    out: dict[str, float | None] = {}
    for key in VALUATION_KEYS + ("market_cap",):
        values = [r[key] for r in rows if r.get(key) is not None]
        out[key] = median(values) if values else None
    return out
