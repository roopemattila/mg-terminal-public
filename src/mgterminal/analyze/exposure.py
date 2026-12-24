"""Dependencies in dollars and disruption spreading through the chain.

A filing always states the share from the REPORTER's point of view: the row
(source=X, target=Y, type=customer, share_pct=22) means that Y brings
22% of X's revenue. The dollar amount comes from X's revenue. The same
amount gives Y's side: Y buys roughly that much from X, which
is scaled by Y's own revenue.
"""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any, Iterable

from mgterminal.resolve.names import canonical_key

# --- Share validation ------------------------------------------------------
#
# The LLM's share_pct is often wrong: it splits a combined share across several
# customers (TTWO: Apple 91% and Google 91%), picks a receivables share
# (MCK: CVS 21% of receivables) or another percentage in a table (AES: a wind farm
# ownership stake of 75%). A share is accepted for dollar calculations only if
#   1) the percentage appears in a revenue sentence of the filing (rule-based extraction,
#      data/derived/concentration) OR in the model's verbatim evidence
#      as a share of revenue, and
#   2) the same percentage was not given to several customers in the same filing,
#      unless the sentence says "each".
# Measured 2026-10-06: of 269 shares, about 130 are accepted.

_REVENUE = re.compile(r"\b(?:revenues?|sales|net\s+sales|turnover)\b", re.IGNORECASE)
_NOT_REVENUE = re.compile(r"receivable|purchases|inventory|backlog|payable", re.IGNORECASE)


def _pct_is_revenue_share(evidence: str, pct: float) -> bool:
    match = re.search(rf"(?<![\d.]){re.escape(f'{pct:g}')}\s*(?:%|percent)", evidence or "")
    if not match:
        return False
    tail = evidence[match.end():match.end() + 200]
    rev, other = _REVENUE.search(tail), _NOT_REVENUE.search(tail)
    if rev or other:
        return rev is not None and (other is None or rev.start() < other.start())
    # "Vitol (11%)": the revenue word comes before the percentage.
    return bool(_REVENUE.search(evidence)) and not _NOT_REVENUE.search(evidence)


def trusted_shares(rows: Iterable[dict[str, Any]],
                   disclosures: dict[str, set[float]] | None = None) -> set[str]:
    """Customer rows (rel_id) whose disclosed share is usable in calculations.

    `disclosures`: filing (filing_id) -> revenue shares extracted from the text.
    """
    disclosures = disclosures or {}
    candidates = [r for r in rows if r.get("type") == "customer" and r.get("share_pct") is not None]
    # The same customer may be in the database under two names (WALMART / Walmart Inc.).
    holders: dict[tuple[str, float], set[str]] = defaultdict(set)
    for r in candidates:
        holders[(r.get("filing_id"), r["share_pct"])].add(
            canonical_key(r.get("target_name") or r["target_id"]))
    out = set()
    for r in candidates:
        pct, evidence = r["share_pct"], r.get("evidence") or ""
        found = pct in disclosures.get(r.get("filing_id"), set()) or _pct_is_revenue_share(evidence, pct)
        shared = len(holders[(r.get("filing_id"), pct)]) > 1
        if found and (not shared or re.search(r"\beach\b", evidence, re.IGNORECASE)):
            out.add(r["rel_id"])
    return out


def _revenue(revenues: dict[str, dict[int, float]], company_id: str, year: int | None) -> float | None:
    by_year = revenues.get(company_id) or {}
    if not by_year:
        return None
    if year in by_year:
        return by_year[year]
    return by_year[max(by_year)]


def dollar_exposure(row: dict[str, Any], revenues: dict[str, dict[int, float]],
                    trusted: set[str] | None = None) -> dict[str, Any]:
    """Dollar amount of a customer relationship and its share of each party's revenue.

    Returns empty values if no share was disclosed or the reporter's
    revenue is unknown.
    """
    empty = {"dollars": None, "share_of_reporter": None, "share_of_counterparty": None}
    if row.get("type") != "customer" or row.get("share_pct") is None:
        return empty
    if trusted is not None and row.get("rel_id") not in trusted:
        return empty
    reporter_revenue = _revenue(revenues, row["source_id"], row.get("fiscal_year"))
    if not reporter_revenue:
        return empty
    dollars = reporter_revenue * row["share_pct"] / 100
    counterparty_revenue = _revenue(revenues, row["target_id"], row.get("fiscal_year"))
    return {
        "dollars": dollars,
        "share_of_reporter": row["share_pct"] / 100,
        "share_of_counterparty": dollars / counterparty_revenue if counterparty_revenue else None,
    }


def simulate_shock(
    relationships: Iterable[dict[str, Any]],
    origin: str,
    revenues: dict[str, dict[int, float]],
    *,
    depth: int = 2,
    trusted: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Who suffers if `origin` stops.

    Two directions:
    - **Upstream** (suppliers lose a customer): supplier S has
      disclosed origin as a customer with share p -> S loses p of its revenue.
      This is a direct, reported figure.
    - **Downstream** (customers lose a supplier): customer C gets goods
      from origin; the impact is estimated as purchases as a share of C's revenue, if
      the amount can be derived. Otherwise the impact is "not quantifiable".

    The second degree is multiplied by the first-degree share, i.e. S2 suffers
    from S1's loss in proportion to its dependence on S1. The estimate is
    a rough lower bound: it only counts disclosed shares.
    """
    rows = list(relationships)
    # suppliers_of[x] = [(supplier, p = x's share of the supplier's revenue | None, row)]
    suppliers_of: dict[str, list[tuple[str, float | None, dict]]] = defaultdict(list)
    customers_of: dict[str, list[tuple[str, dict]]] = defaultdict(list)
    for r in rows:
        s, t, kind = r["source_id"], r["target_id"], r["type"]
        if kind == "customer":
            # s reports t as its customer -> s is t's supplier
            ok = r.get("share_pct") is not None and (trusted is None or r.get("rel_id") in trusted)
            share = r["share_pct"] / 100 if ok else None
            suppliers_of[t].append((s, share, r))
            customers_of[s].append((t, r))
        elif kind == "supplier":
            # s reports t as its supplier -> t is s's supplier
            suppliers_of[s].append((t, None, r))
            customers_of[t].append((s, r))

    impacts: dict[tuple[str, str], dict[str, Any]] = {}

    def record(company: str, direction: str, step: int, loss: float | None, via: str, evidence: str) -> None:
        """Keep the nearest step for each company; within a step the largest loss."""
        if company == origin:
            return
        current = impacts.get((company, direction))
        rank = lambda v: -1.0 if v is None else v  # noqa: E731 - unknown < any number
        if current is None or step < current["step"] or (
                step == current["step"] and rank(loss) > rank(current["loss"])):
            impacts[(company, direction)] = {"company_id": company, "direction": direction,
                                             "step": step, "loss": loss, "via": via,
                                             "evidence": evidence}

    # Upstream: suppliers lose sales.
    frontier = [(origin, 1.0)]
    for step in range(1, depth + 1):
        nxt = []
        for node, weight in frontier:
            for supplier, share, r in suppliers_of.get(node, []):
                loss = share * weight if share is not None and weight is not None else None
                record(supplier, "upstream", step, loss, node, r.get("evidence", ""))
                nxt.append((supplier, loss))
        frontier = nxt

    # Downstream: customers lose deliveries.
    frontier = [(origin, 1.0)]
    for step in range(1, depth + 1):
        nxt = []
        for node, weight in frontier:
            for customer, r in customers_of.get(node, []):
                exposure = dollar_exposure(r, revenues, trusted) if r["type"] == "customer" else {}
                share = exposure.get("share_of_counterparty")
                loss = share * weight if share is not None and weight is not None else None
                record(customer, "downstream", step, loss, node, r.get("evidence", ""))
                nxt.append((customer, loss))
        frontier = nxt

    out = list(impacts.values())
    out.sort(key=lambda x: (x["loss"] is None, -(x["loss"] or 0), x["step"]))
    return out
