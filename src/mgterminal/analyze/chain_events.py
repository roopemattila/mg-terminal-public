"""Recent chain events: earnings season and 8-K filings from counterparties.

Once the selected company has reported, its suppliers, customers and
competitors report over the following weeks. This module collects
who has already reported, how much earnings beat expectations and how the price
reacted (excess return over the market, as in market_stats.event_study).

All functions are pure: data is fetched elsewhere (fetch.prices,
fetch.events) and passed as parameters.
"""

from __future__ import annotations

from typing import Any, Iterable

import pandas as pd

from mgterminal.analyze.market_stats import MARKET, abnormal_returns, reaction_day
from mgterminal.analyze.valuation import counterparties, peer_rows

# Relationship type -> label in the view. Order is priority: the same company
# appears only once, under the first matching group.
RELATION_LABELS = {"supplier": "supplier", "customer": "customer", "competitor": "competitor"}

REACTION_WINDOW = 2  # reaction day and the next day, as in event_study


def chain_members(
    rows: Iterable[dict[str, Any]],
    company_id: str,
    listed: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Listed suppliers, customers and competitors of the selected company.

    Competitors are counted from peer_rows-filtered rows (uncertain ones dropped).
    The same company only once: supplier > customer > competitor.

    Returns a list: id, ticker, cik, name, relation, mentions.
    Order: group by group, most mentioned first within each.
    """
    rows = list(rows)
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for kind, label in RELATION_LABELS.items():
        source_rows = peer_rows(rows) if kind == "competitor" else rows
        for p in counterparties(source_rows, company_id, kind, listed=listed):
            if p["id"] in seen or not p.get("ticker"):
                continue
            seen.add(p["id"])
            out.append({
                "id": p["id"],
                "ticker": p["ticker"],
                "cik": p.get("cik"),
                "name": p.get("name"),
                "relation": label,
                "mentions": p.get("mentions", 0),
            })
    return out


def _ts(when: str) -> pd.Timestamp:
    """Timestamp in New York time without a time zone (for comparison)."""
    ts = pd.Timestamp(when)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("America/New_York").tz_localize(None)
    return ts


def _reported(history: list[dict[str, Any]], today: str) -> list[dict[str, Any]]:
    """Realized releases (EPS known, date no later than today) oldest to newest."""
    done = [h for h in history if h.get("eps_actual") is not None and h["when"][:10] <= today]
    return sorted(done, key=lambda h: _ts(h["when"]))


def _upcoming(history: list[dict[str, Any]], today: str) -> dict[str, Any] | None:
    """Next release: the earliest upcoming one whose result is not yet known."""
    future = [h for h in history if h.get("eps_actual") is None and h["when"][:10] >= today]
    return min(future, key=lambda h: _ts(h["when"])) if future else None


def _reaction(ar: pd.DataFrame | None, ticker: str, when: str) -> tuple[float | None, int]:
    """Excess return on the reaction day and the next (sum) and the number of days included.

    In a fresh release the second day may be missing; then the
    one-day figure and day count 1 are returned. Without prices (None, 0).
    """
    if ar is None or ticker not in ar:
        return None, 0
    start = reaction_day(when, ar.index)
    if start is None:
        return None, 0
    pos = ar.index.get_loc(start)
    window = ar[ticker].iloc[pos:pos + REACTION_WINDOW].dropna()
    if window.empty:
        return None, 0
    return float(window.sum()), len(window)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def earnings_season(
    focal_history: list[dict[str, Any]],
    member_histories: dict[str, list[dict[str, Any]]],
    close: pd.DataFrame | None,
    *,
    today: str,
) -> dict[str, Any]:
    """Chain earnings season relative to the selected company's latest release.

    Inputs: earnings_history-style lists (when, eps_actual,
    surprise_pct), closing prices (columns tickers + SPY) and today's date
    as YYYY-MM-DD.

    Returns:
    - focal: {"last": latest realized release + "date" or None,
              "next": next release + "date" or None}
    - members: per member ticker, last_report (date), last_when, eps_surprise_pct,
      reaction (excess return on the reaction day and the next, None without
      prices), reaction_days (1 or 2; 1 = only the reaction day so far), next_report,
      reported_since_focal. Order: since-focal reporters newest first,
      then the rest.
    - summary: reported_count (since-focal), member_count, mean_surprise and
      mean_reaction (since-focal reporters only), median_surprise (Yahoo's
      surprise percentage explodes when the estimate is near zero or the currency
      differs: SK Hynix +1760%), positive_share (share of
      since-focal reporters whose EPS beat expectations).

    reported_since_focal: the member's latest release is after the selected company's
    latest release (by timestamp) and no later than today.
    If the selected company has no realized release, nobody is "since-focal".
    """
    ar = None
    if close is not None and not close.empty and MARKET in close:
        ar = abnormal_returns(close)

    def entry(h: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if h is None else {**h, "date": h["when"][:10]}

    focal_done = _reported(focal_history, today)
    focal_last = focal_done[-1] if focal_done else None
    focal_ts = _ts(focal_last["when"]) if focal_last else None

    members = []
    for ticker, history in member_histories.items():
        done = _reported(history or [], today)
        last = done[-1] if done else None
        upcoming = _upcoming(history or [], today)
        reaction, reaction_days = _reaction(ar, ticker, last["when"]) if last else (None, 0)
        since = bool(last and focal_ts is not None and _ts(last["when"]) > focal_ts)
        members.append({
            "ticker": ticker,
            "last_report": last["when"][:10] if last else None,
            "last_when": last["when"] if last else None,
            "eps_surprise_pct": last.get("surprise_pct") if last else None,
            "reaction": reaction,
            "reaction_days": reaction_days,
            "next_report": upcoming["when"][:10] if upcoming else None,
            "reported_since_focal": since,
        })
    since_rows = sorted((m for m in members if m["reported_since_focal"]),
                        key=lambda m: _ts(m["last_when"]), reverse=True)
    # The rest: latest release newest first, those without a release last.
    others = sorted((m for m in members if not m["reported_since_focal"]),
                    key=lambda m: m["last_report"] or "", reverse=True)
    members = since_rows + others

    surprises = [m["eps_surprise_pct"] for m in since_rows if m["eps_surprise_pct"] is not None]
    reactions = [m["reaction"] for m in since_rows if m["reaction"] is not None]
    return {
        "focal": {"last": entry(focal_last), "next": entry(_upcoming(focal_history, today))},
        "members": members,
        "summary": {
            "reported_count": len(since_rows),
            "member_count": len(member_histories),
            "mean_surprise": _mean(surprises),
            "median_surprise": float(pd.Series(surprises).median()) if surprises else None,
            "mean_reaction": _mean(reactions),
            "positive_share": (sum(1 for s in surprises if s > 0) / len(surprises)) if surprises else None,
        },
    }


def chain_events(
    events_by_ticker: dict[str, list[dict[str, Any]]],
    relation_by_ticker: dict[str, str],
    *,
    today: str,
    days: int = 90,
    important_only: bool = True,
) -> list[dict[str, Any]]:
    """Chain 8-K events as one feed, newest first.

    Input: ticker -> recent_events list. Includes events
    from the last `days` days (today included); important_only
    drops filings without a material item (e.g. 7.01, 8.01).

    Returns a list: ticker, relation, date, form, labels, url, important.
    """
    end = pd.Timestamp(today).normalize()
    start = end - pd.Timedelta(days=days)
    out = []
    for ticker, events in events_by_ticker.items():
        for e in events or []:
            date = pd.Timestamp(e["date"]).normalize()
            if date < start or date > end:
                continue
            if important_only and not e.get("important"):
                continue
            out.append({
                "ticker": ticker,
                "relation": relation_by_ticker.get(ticker, ""),
                "date": e["date"],
                "form": e.get("form"),
                "labels": list(e.get("labels") or []),
                "url": e.get("url"),
                "important": bool(e.get("important")),
            })
    out.sort(key=lambda e: e["ticker"])
    out.sort(key=lambda e: e["date"], reverse=True)
    return out
