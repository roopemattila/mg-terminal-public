"""Data fetches: prebuilt data, SEC and Yahoo.

Every fetch is cached with the `ttl_cache` decorator. Callers that need
their own caching can use the uncached versions (`.uncached`), so the
logic lives in one place and nothing is cached twice.
"""

from __future__ import annotations

from mgterminal.analyze.exposure import trusted_shares
from mgterminal.fetch.derived import load_table, one_for, rows_for
from mgterminal.fetch.events import recent_events
from mgterminal.fetch.financials import annual_financials, quarterly_financials, ttm_financials
from mgterminal.fetch.prices import analyst_view, calendar, company_news, dividends, earnings_history
from mgterminal.fetch.prices import quote as fetch_quote
from mgterminal.fetch.profile import company_profile
from mgterminal.services.cache import ttl_cache
from mgterminal.store.db import Store

HOUR = 3600


# --- SEC: financials, profile, 8-K ------------------------------------------

@ttl_cache(6 * HOUR)
def load_financials(cik: int) -> list[dict]:
    # Prebuilt data first (milliseconds), otherwise a live SEC fetch.
    return rows_for("annual", cik) or annual_financials(cik)


@ttl_cache(6 * HOUR)
def load_ttm(cik: int) -> dict:
    return one_for("ttm", cik) or ttm_financials(cik)


@ttl_cache(6 * HOUR)
def load_quarterly(cik: int) -> list[dict]:
    return rows_for("quarterly", cik) or quarterly_financials(cik)


@ttl_cache(24 * HOUR)
def load_profile(cik: int) -> dict:
    return company_profile(cik)


@ttl_cache(1800)
def load_events(cik: int) -> list[dict]:
    return recent_events(cik, limit=12)


# --- Yahoo: quote, news, dividends, calendar, analysts ------------------------

@ttl_cache(300)
def load_quote(ticker: str) -> dict:
    return fetch_quote(ticker)


@ttl_cache(1800)
def load_news(ticker: str) -> list[dict]:
    return company_news(ticker, count=10)


@ttl_cache(HOUR)
def load_dividends(ticker: str) -> list[dict]:
    return dividends(ticker)


@ttl_cache(HOUR)
def load_calendar(ticker: str) -> dict:
    return calendar(ticker)


@ttl_cache(HOUR)
def load_analysts(ticker: str) -> dict:
    return analyst_view(ticker)


@ttl_cache(6 * HOUR)
def load_earnings_history(ticker: str) -> list[dict]:
    return earnings_history(ticker)


# --- Prebuilt data and relationship checks ------------------------------------

@ttl_cache(600)
def revenue_map() -> dict[str, dict[int, float]]:
    """Company id -> {fiscal year -> revenue} from the prebuilt data."""
    annual, profiles = load_table("annual"), load_table("profiles")
    if annual.empty or profiles.empty:
        return {}
    ids = dict(zip(profiles["cik"], profiles["company_id"]))
    out: dict[str, dict[int, float]] = {}
    for cik, year, revenue in annual[["cik", "fiscal_year", "revenue"]].itertuples(index=False):
        if cik in ids and revenue == revenue and revenue is not None:
            out.setdefault(ids[cik], {})[int(year)] = float(revenue)
    return out


def latest_revenue(revenues: dict[str, dict[int, float]]) -> dict[str, float]:
    return {cid: by_year[max(by_year)] for cid, by_year in revenues.items() if by_year}


def compute_trusted(store: Store) -> frozenset[str]:
    """Customer rows whose share was confirmed from the filing text (see analyze/exposure.py)."""
    data = load_table("concentration")
    disclosures: dict[str, set[float]] = {}
    if not data.empty:
        for filing_id, pct, none in data[["filing_id", "pct", "none"]].itertuples(index=False):
            if not none:
                disclosures.setdefault(filing_id, set()).add(float(pct))
    return frozenset(trusted_shares(store.relationships(min_confidence=0.0), disclosures))


@ttl_cache(600)
def load_trusted(store: Store) -> frozenset[str]:
    """Cached `compute_trusted`; the key is the Store object (snapshot)."""
    return compute_trusted(store)


def checked_shares(rows: list[dict], trusted: frozenset[str]) -> list[dict]:
    """Blank out unconfirmed customer shares: the network and metrics do not use them."""
    return [r if r["type"] != "customer" or r.get("share_pct") is None or r["rel_id"] in trusted
            else {**r, "share_pct": None} for r in rows]
