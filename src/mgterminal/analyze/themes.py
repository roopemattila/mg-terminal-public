"""Theme maps: hand-defined company groups (e.g. the AI supply chain).

Themes are read from `data/themes.csv` (columns theme, description,
member, role). A member is either a ticker or a database company id
for unlisted companies (e.g. samsung). The description is enough on the theme's
first row; on other rows it can be left empty.

The functions are pure: they take database rows and prices as parameters
and fetch nothing themselves.
"""

from __future__ import annotations

import csv
import logging
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).resolve().parents[3] / "data" / "themes.csv"

# Relationship types allowed in the theme network. Subsidiaries are left out: they
# belong inside a group and say nothing about links between companies.
THEME_TYPES = frozenset({"supplier", "customer", "competitor", "investment", "owner"})

CAP_WEIGHTED = "cap-weighted"
EQUAL_WEIGHTED = "equal-weighted"

_COLUMNS = ("theme", "description", "member", "role")


def load_themes(path: Path | str = DEFAULT_PATH) -> dict[str, dict[str, Any]]:
    """Read themes from CSV.

    Returns: {theme: {"description": str, "members": [{"member", "role"}, ...]}}
    in file order. The same member twice in the same theme
    is kept once (the first role wins).
    """
    themes: dict[str, dict[str, Any]] = {}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        missing = [c for c in _COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"theme file is missing columns: {', '.join(missing)}")
        for row in reader:
            theme = (row.get("theme") or "").strip()
            member = (row.get("member") or "").strip()
            if not theme or not member:
                continue
            entry = themes.setdefault(theme, {"description": "", "members": []})
            description = (row.get("description") or "").strip()
            if description and not entry["description"]:
                entry["description"] = description
            seen = {m["member"].lower() for m in entry["members"]}
            if member.lower() in seen:
                continue
            entry["members"].append({"member": member, "role": (row.get("role") or "").strip()})
    return themes


def _company_index(companies: Iterable[dict[str, Any]]
                   ) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Indexes by ticker (upper case) and by id.

    If the same ticker is on several rows, prefer the row with a CIK
    (an official SEC company rather than a name extracted from text).
    """
    by_ticker: dict[str, dict[str, Any]] = {}
    by_id: dict[str, dict[str, Any]] = {}
    for company in companies:
        cid = company.get("id")
        if cid:
            by_id[str(cid).lower()] = company
        ticker = (company.get("ticker") or "").strip().upper()
        if ticker:
            current = by_ticker.get(ticker)
            if current is None or (not current.get("cik") and company.get("cik")):
                by_ticker[ticker] = company
    return by_ticker, by_id


def _lookup(member: str, by_ticker: dict, by_id: dict) -> dict[str, Any] | None:
    return by_ticker.get(member.strip().upper()) or by_id.get(member.strip().lower())


def resolve_members(theme_members: list[dict[str, str]],
                    companies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map theme members to database companies.

    A member is looked up first as a ticker, then as a company id. Unknown
    members are left out and logged (see also `missing_members`).
    The same company twice (e.g. ticker and id) is kept once.

    Returns: [{"id", "ticker", "cik", "name", "role"}, ...] in theme order.
    """
    by_ticker, by_id = _company_index(companies)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in theme_members:
        company = _lookup(item["member"], by_ticker, by_id)
        if company is None:
            log.warning("theme member not found in database: %s", item["member"])
            continue
        if company["id"] in seen:
            continue
        seen.add(company["id"])
        out.append({
            "id": company["id"],
            "ticker": company.get("ticker") or None,
            "cik": company.get("cik"),
            "name": company.get("name") or company["id"],
            "role": item.get("role", ""),
        })
    return out


def missing_members(theme_members: list[dict[str, str]],
                    companies: list[dict[str, Any]]) -> list[str]:
    """Members not found in the database as a ticker or an id."""
    by_ticker, by_id = _company_index(companies)
    return [m["member"] for m in theme_members if _lookup(m["member"], by_ticker, by_id) is None]


def theme_edges(rows: Iterable[dict[str, Any]], member_ids: set[str], *,
                types: Iterable[str] = THEME_TYPES, dedupe: bool = True) -> list[dict[str, Any]]:
    """Relationship rows whose both ends are theme members.

    Types by default supplier/customer/competitor/investment/owner
    (not subsidiary). Self-loops are dropped. With dedupe=True, for each
    (source, target, type) triple the row with the highest confidence is kept
    and a field "count" = number of rows is added (e.g. several
    filings or sections). Rows are returned as copies.
    """
    allowed = set(types)
    picked: dict[tuple, dict[str, Any]] = {}
    plain: list[dict[str, Any]] = []
    for row in rows:
        src, dst = row.get("source_id"), row.get("target_id")
        if src == dst or src not in member_ids or dst not in member_ids:
            continue
        if row.get("type") not in allowed:
            continue
        if not dedupe:
            plain.append(dict(row))
            continue
        key = (src, dst, row["type"])
        current = picked.get(key)
        if current is None:
            picked[key] = {**row, "count": 1}
            continue
        count = current["count"] + 1
        if (row.get("confidence") or 0) > (current.get("confidence") or 0):
            current = {**row}
        current["count"] = count
        picked[key] = current
    return plain if not dedupe else list(picked.values())


def central_members(edges: Iterable[dict[str, Any]], member_ids: Iterable[str]
                    ) -> list[dict[str, Any]]:
    """Members by connectedness.

    degree = number of distinct members the company has at least one relationship with
    (regardless of direction and type). Members without relationships are
    included too (degree 0), so the view can show them separately.
    Returns: [{"id", "degree"}, ...] in descending order, ties by id.
    """
    ids = list(dict.fromkeys(member_ids))
    neighbours: dict[str, set[str]] = {i: set() for i in ids}
    for edge in edges:
        src, dst = edge.get("source_id"), edge.get("target_id")
        if src in neighbours and dst in neighbours and src != dst:
            neighbours[src].add(dst)
            neighbours[dst].add(src)
    ranked = [{"id": i, "degree": len(n)} for i, n in neighbours.items()]
    ranked.sort(key=lambda r: (-r["degree"], r["id"]))
    return ranked


def theme_index(close: pd.DataFrame, market_caps: dict[str, float] | None = None
                ) -> pd.DataFrame:
    """Theme index, 100 on the first day of the period.

    Columns:
    - "cap-weighted": the daily return is weighted by the previous day's
      estimated market cap. Historical market cap is estimated
      from the current one: cap_t = cap_now * price_t / last price (share count
      assumed constant). This matches a buy-and-hold portfolio. Tickers without
      a market cap are left out of this column; if none has one,
      the column is NaN.
    - "equal-weighted": equal weights, rebalanced daily, i.e.
      the daily return is the mean of the available members' returns.

    Missing prices: a member joins only when its prices start
    (e.g. listed later); until then the weights are shared by the others.
    Single gaps within a series are filled with the previous price (return 0
    on the gap day, the whole move on the next). Fully empty columns are skipped.
    """
    columns = [CAP_WEIGHTED, EQUAL_WEIGHTED]
    if close is None or close.empty:
        return pd.DataFrame(columns=columns, dtype=float)
    prices = close.sort_index().dropna(axis=1, how="all")
    if prices.empty:
        return pd.DataFrame(columns=columns, dtype=float)
    # ffill only fills gaps after the first price, not the start.
    filled = prices.ffill()
    returns = filled.pct_change(fill_method=None)

    equal = returns.mean(axis=1, skipna=True).fillna(0.0)

    caps = {t: float(v) for t, v in (market_caps or {}).items()
            if t in filled.columns and v is not None and np.isfinite(v) and v > 0}
    if caps:
        tickers = list(caps)
        last = filled[tickers].ffill().iloc[-1]
        est_cap = filled[tickers].div(last).mul(pd.Series(caps))
        weights = est_cap.shift(1)
        r = returns[tickers]
        weights = weights.where(r.notna())
        total = weights.sum(axis=1, min_count=1)
        cap_ret = (r * weights).sum(axis=1, min_count=1).div(total).fillna(0.0)
        cap_level = 100.0 * (1.0 + cap_ret).cumprod()
    else:
        cap_level = pd.Series(np.nan, index=filled.index)

    out = pd.DataFrame({
        CAP_WEIGHTED: cap_level,
        EQUAL_WEIGHTED: 100.0 * (1.0 + equal).cumprod(),
    }, index=filled.index)
    return out[columns]


def theme_returns(close: pd.DataFrame) -> dict[str, float]:
    """Per-member return over the period: last price / first - 1.

    Both are the first and last valid values of the series, so
    a series that starts later is measured from its own start. Series with
    fewer than two observations are skipped.
    """
    out: dict[str, float] = {}
    if close is None or close.empty:
        return out
    for ticker in close.columns:
        series = close[ticker].dropna()
        if len(series) < 2 or series.iloc[0] == 0:
            continue
        out[str(ticker)] = float(series.iloc[-1] / series.iloc[0] - 1.0)
    return out
