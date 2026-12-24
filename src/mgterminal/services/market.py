"""Market views: heatmap, screener, calendar, signals.

Prices come from the disk cache (fetch/prices.recent_closes, 12 h) and share
counts from the prebuilt data (profiles.shares_yahoo). Missing share counts
are NOT fetched live in bulk: a Yahoo fetch for ~950 companies triggers rate
limiting (HTTP 429). Those companies have no market cap, and the response says
how many there are.
"""

from __future__ import annotations

import math
import time
from datetime import date, timedelta
from typing import Any

import pandas as pd

from mgterminal.analyze.catalysts import (
    calendar_for,
    chain_catalysts,
    company_catalysts,
    load_earnings,
    market_events,
)
from mgterminal.analyze.chain_events import chain_members
from mgterminal.analyze.screen import SCREEN_FIELDS, apply_screen, build_universe
from mgterminal.fetch.derived import load_table, table_path
from mgterminal.fetch.prices import RECENT_CLOSES, recent_closes
from mgterminal.services.cache import ttl_cache

HOUR = 3600
CHAIN_LIMIT = 15          # max chain members per company
FORCE_MIN_INTERVAL = 300  # "refresh prices" at most once per 5 minutes (Yahoo 429)


def _num(value: Any) -> float | None:
    """NaN/None -> None, otherwise float (JSON does not know NaN)."""
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _str(value: Any) -> str | None:
    if value is None or (isinstance(value, float) and value != value):
        return None
    return str(value)


# --- Universe -------------------------------------------------------------------

def _yahoo_shares(profiles: pd.DataFrame) -> dict[str, float]:
    if "shares_yahoo" not in profiles:
        return {}
    return {t: float(v) for t, v in zip(profiles["ticker"], profiles["shares_yahoo"])
            if isinstance(t, str) and v == v and v}


@ttl_cache(900)
def load_universe() -> dict[str, Any]:
    """All companies: sector, market cap, daily change, valuation. 15 min cache.

    Returns {"frame", "stamp" (price save time, epoch s), "missing_shares"}.
    """
    profiles, annual, ttm = load_table("profiles"), load_table("annual"), load_table("ttm")
    if profiles.empty:
        return {"frame": pd.DataFrame(), "stamp": None, "missing_shares": 0}
    tickers = list(profiles["ticker"].dropna())
    close, stamp = recent_closes(tickers)
    yahoo = _yahoo_shares(profiles)
    frame = build_universe(profiles, annual, ttm, close, extra_shares=yahoo or None)
    missing = int((frame["shares"].isna() & frame["price"].notna()).sum()) if not frame.empty else 0
    return {"frame": frame, "stamp": stamp or None, "missing_shares": missing}


def prices_stamp() -> float | None:
    path = table_path(RECENT_CLOSES)
    return path.stat().st_mtime if path.exists() else None


def refresh_prices() -> bool:
    """Fetch fresh prices in one batch request. Returns True if fetched.

    A fresh price file (under 5 min) is not fetched again: pressing the button
    repeatedly must not trigger Yahoo's rate limit.
    """
    stamp = prices_stamp()
    if stamp and time.time() - stamp < FORCE_MIN_INTERVAL:
        return False
    profiles = load_table("profiles")
    if profiles.empty:
        return False
    recent_closes(list(profiles["ticker"].dropna()), force=True)
    load_universe.clear()
    return True


def _prices_age(stamp: float | None) -> dict[str, Any]:
    if not stamp:
        return {"stamp": None, "text": None}
    t = time.localtime(stamp)
    return {"stamp": stamp,
            "text": f"Prices fetched {time.strftime('%Y-%m-%d %H:%M', t)} "
                    "(Yahoo, closing prices). Refreshed automatically every 12 hours."}


# --- Market map ---------------------------------------------------------------------

def _company_row(row: Any) -> dict[str, Any]:
    return {"ticker": row["ticker"], "name": _str(row.get("name")), "sector": _str(row.get("sector")),
            "market_cap": _num(row.get("market_cap")), "day_change": _num(row.get("day_change")),
            "price": _num(row.get("price"))}


def market_overview(universe: dict[str, Any], movers: int = 10) -> dict[str, Any]:
    """S&P 500: index change, gainers/losers, heatmap and sectors."""
    frame = universe["frame"]
    base = {"prices": _prices_age(universe.get("stamp")),
            "missing_shares": universe.get("missing_shares", 0)}
    if frame.empty:
        return {**base, "available": False, "summary": None, "sectors": [], "treemap": [],
                "gainers": [], "losers": []}
    sp = frame[frame["in_sp500"].fillna(False).astype(bool)]
    caps = sp["market_cap"].fillna(0)
    index_change = float((sp["day_change"].fillna(0) * caps).sum() / caps.sum()) if caps.sum() else None
    summary = {
        "index_change": index_change,
        "advancers": int((sp["day_change"] > 0).sum()),
        "decliners": int((sp["day_change"] < 0).sum()),
        "total_market_cap": float(caps.sum()),
        "companies": int(len(sp)),
    }

    # Heatmap: same filtering as ui/finance.market_treemap.
    data = sp.dropna(subset=["market_cap", "day_change"])
    data = data[data["market_cap"] > 0]
    treemap, sectors = [], []
    for sector, group in data.groupby("sector"):
        cap = float(group["market_cap"].sum())
        change = float((group["day_change"] * group["market_cap"] / cap).sum())
        children = [{"ticker": r["ticker"], "name": _str(r.get("name")), "value": float(r["market_cap"]),
                     "change": float(r["day_change"])}
                    for _, r in group.sort_values("market_cap", ascending=False).iterrows()]
        treemap.append({"name": sector, "value": cap, "change": change, "children": children})
        best = group.loc[group["day_change"].idxmax()]
        worst = group.loc[group["day_change"].idxmin()]
        sectors.append({
            "sector": sector, "market_cap": cap, "day_change": change,
            "weight": cap / float(data["market_cap"].sum()),
            "companies": int(len(group)),
            "advancers": int((group["day_change"] > 0).sum()),
            "decliners": int((group["day_change"] < 0).sum()),
            "best": best["ticker"], "best_change": float(best["day_change"]),
            "worst": worst["ticker"], "worst_change": float(worst["day_change"]),
        })
    treemap.sort(key=lambda s: -s["value"])
    sectors.sort(key=lambda s: -s["market_cap"])

    moving = sp.dropna(subset=["day_change"])
    return {
        **base,
        "available": True,
        "summary": summary,
        "treemap": treemap,
        "sectors": sectors,
        "gainers": [_company_row(r) for _, r in moving.nlargest(movers, "day_change").iterrows()],
        "losers": [_company_row(r) for _, r in moving.nsmallest(movers, "day_change").iterrows()],
    }


# --- Screener -----------------------------------------------------------------------

# User units -> universe units.
_SCALE = {"market_cap": 1e9, "revenue_growth": 0.01, "operating_margin": 0.01, "fcf_yield": 0.01}
_UNIT = {"market_cap": "mrd $", "revenue_growth": "%", "operating_margin": "%", "fcf_yield": "%",
         "pe": "x", "ev_sales": "x"}

SCREEN_COLUMNS = ("market_cap", "pe", "ev_sales", "fcf_yield", "revenue_growth",
                  "operating_margin", "day_change", "price")


def screen_fields() -> list[dict[str, str]]:
    return [{"key": k, "label": label, "direction": direction, "unit": _UNIT.get(k, "")}
            for k, (label, direction) in SCREEN_FIELDS.items()]


def screen(universe: dict[str, Any], filters: dict[str, float | None], *,
           sectors: list[str] | None = None, sp500_only: bool = True) -> dict[str, Any]:
    """Filter the universe. filters in user units ($B, %), None = no condition."""
    frame = universe["frame"]
    base = {"prices": _prices_age(universe.get("stamp")), "fields": screen_fields(),
            "missing_shares": universe.get("missing_shares", 0)}
    if frame.empty:
        return {**base, "available": False, "total": 0, "count": 0, "sectors": [], "rows": []}
    scaled = {k: (None if v is None else v * _SCALE.get(k, 1.0)) for k, v in filters.items()
              if k in SCREEN_FIELDS}
    result = apply_screen(frame, scaled, sectors=sectors or None, sp500_only=sp500_only)
    result = result.sort_values("market_cap", ascending=False)
    rows = [{"ticker": r["ticker"], "name": _str(r.get("name")), "sector": _str(r.get("sector")),
             **{c: _num(r.get(c)) for c in SCREEN_COLUMNS}}
            for _, r in result.iterrows()]
    return {**base, "available": True, "total": int(len(frame)), "count": len(rows),
            "sectors": sorted(str(s) for s in frame["sector"].dropna().unique()), "rows": rows}


# --- Calendar and catalysts ------------------------------------------------------

CATALYST_LABELS = {
    "earnings": "Earnings",
    "ex_dividend": "Dividend (ex-date)",
    "dividend_payment": "Dividend (payment)",
    "lockup": "Lock-up expires",
    "lockup_stage": "Lock-up release",
    "annual_meeting": "Shareholder meeting",
    "filing_deadline": "Filing deadline",
    "options": "Options expiration",
    "index": "Index rebalancing",
    "chain_earnings": "Chain earnings",
}
HOT_CATALYSTS = {"earnings", "lockup", "lockup_stage"}  # the ones that move the price most clearly
CALENDAR_DAYS = (7, 14, 30, 60)


@ttl_cache(HOUR)
def load_catalyst_earnings() -> pd.DataFrame | None:
    return load_earnings()


@ttl_cache(6 * HOUR)
def load_company_catalysts(ticker: str, cik: int | None, today: str) -> list[dict]:
    """The company's own catalysts (Yahoo 1 request, SEC at most 3). No market events."""
    return company_catalysts(ticker, cik, today=today, horizon_days=120, include_market=False,
                             earnings=load_catalyst_earnings())


def _event_row(e: dict[str, Any], names: dict[str, str] | None = None) -> dict[str, Any]:
    ticker = e.get("ticker") or None
    return {
        "date": e["date"],
        "ticker": ticker,
        "name": (names or {}).get(ticker) if ticker else None,
        "type": e["type"],
        "type_label": CATALYST_LABELS.get(e["type"], e["type"]),
        "label": e.get("label", ""),
        "detail": e.get("detail", ""),
        "certainty": e.get("certainty", ""),
        "source": e.get("source", ""),
        "url": e.get("url"),
        "hot": e["type"] in HOT_CATALYSTS,
    }


def _names() -> dict[str, str]:
    profiles = load_table("profiles")
    if profiles.empty:
        return {}
    return {t: n for t, n in zip(profiles["ticker"], profiles["name"]) if isinstance(t, str)}


def market_calendar(days: int, today: date | None = None) -> dict[str, Any]:
    """Upcoming earnings releases (earnings.parquet) and market events. No fetches."""
    today = today or date.today()
    earnings = load_catalyst_earnings()
    has_earnings = earnings is not None and not getattr(earnings, "empty", True)
    if has_earnings:
        events = calendar_for(None, earnings, today=today.isoformat(), days=days, include_market=True)
    else:
        events = market_events(today.isoformat(), (today + timedelta(days=days)).isoformat())
    names = _names()
    counts = pd.Series([e["type"] for e in events], dtype=object).value_counts()
    return {
        "days": days,
        "earnings_available": bool(has_earnings),
        "counts": {
            "earnings": int(counts.get("earnings", 0)),
            "market": int(counts.get("options", 0) + counts.get("index", 0)),
            "first": events[0]["date"] if events else None,
        },
        "events": [_event_row(e, names) for e in events],
    }


def company_events(company: dict, rows: list[dict], listed_by_id: dict[str, dict],
                   errors: Any, today: date | None = None) -> dict[str, Any]:
    """The company's catalysts for 120 days."""
    today = today or date.today()
    iso = today.isoformat()
    cik = int(company["cik"]) if company.get("cik") else None
    own = errors.fetch(load_company_catalysts, company["ticker"], cik, iso,
                       what="Catalysts", default=[]) or []
    members = [{"ticker": m["ticker"], "relation": m["relation"]}
               for m in chain_members(rows, company["id"], listed_by_id)[:CHAIN_LIMIT]]
    earnings = load_catalyst_earnings()
    chain = chain_catalysts(members, earnings, today=iso, horizon_days=45) \
        if earnings is not None and members else []
    market = market_events(iso, (today + timedelta(days=45)).isoformat())
    events = sorted(own + chain + market, key=lambda e: e["date"])
    return {"ticker": company["ticker"], "horizon_days": 120,
            "events": [_event_row(e) for e in events]}


# --- Signals --------------------------------------------------------------------------

SIGNAL_FILES = {
    # file -> (title, explanation)
    "backtest_chain": ("Chain earnings season",
                       "Median EPS surprise of suppliers, customers and competitors before "
                       "the company's own release."),
    "backtest_analysts": ("Analysts",
                          "Recommendation upgrades and downgrades and price target changes."),
    "backtest_insider": ("Insider trades",
                         "Discretionary open-market purchases (at least $100,000 or 2 buyers in 30 days) "
                         "and sell clusters (at least 3 sellers in 30 days)."),
    "backtest_pe": ("P/E vs own history",
                    "P/E deviation from the company's own 3-year average (z-score), "
                    "by quintile."),
}

# Backtest conclusions (docs/qa/2026-10-12-signals-A.md and -B.md).
SIGNAL_CONCLUSIONS = {
    "backtest_chain": (
        "A weak warning sign, not a trading signal. The chain's surprise does not predict the "
        "company's own EPS surprise (hit rate 80% vs a naive 'always beats' 85%). When the chain "
        "missed expectations, the company's price reaction was ~1 pp weaker (t 2.8), but with only "
        "333 observations. The headline +0.35% mostly measures the average earnings-season return, "
        "because the chain surprise is positive in 91% of cases."),
    "backtest_analysts": (
        "No tradable predictive power. The whole reaction happens on the announcement day (~1.7%), "
        "which cannot be traded. From the next day on the hit rate is 47-51%, and "
        "significance disappears once same-month events are accounted for."),
    "backtest_insider": (
        "Not significant. Discretionary purchases: mean +0.6% / 21 days (t 1.8), but "
        "median ~0 and hit rate 50% - a few big winners lift the mean. "
        "Sell clusters have no predictive power."),
    "backtest_pe": (
        "Not significant. The cheapest quintile (relative to own history) beat the most expensive "
        "by only 0.5 pp over 63 days (t 0.8); the distribution is U-shaped."),
}

SIGNAL_LABELS = {
    "chain_surprise": "Chain EPS surprise",
    "chain_reaction": "Chain price reaction",
    "analysts": "Recommendation and price target changes",
    "pt_raise_size": "Size of price target raise",
    "pt_lower_size": "Size of price target cut",
    "insider_buy": "Insider purchases",
    "insider_sell_cluster": "Insider sell clusters",
    "pe_z": "P/E deviation from history",
}

# Values written by backtests before the code was translated to English.
# data/derived/ is not rebuilt automatically, so older files are mapped on read.
LEGACY_SIGNALS = {"osto": "insider_buy", "myyntiryvas": "insider_sell_cluster"}
LEGACY_GROUPS = (("kaikki", "all"), ("kk-ero", "monthly spread"), (" ero", " spread"),
                 ("ketju", "chain"), ("etumerkiton", "unsigned"), ("koko:", "size:"),
                 ("laukaisin:", "trigger:"), ("iso_osto", "big_buy"), ("ryvas", "cluster"),
                 ("pieni", "small"), ("keski", "medium"), ("suuri", "large"))


def _modernize(frame: pd.DataFrame) -> pd.DataFrame:
    """Map legacy signal ids and group labels in older backtest files to English."""
    if frame.empty:
        return frame
    frame = frame.copy()
    if "signal" in frame:
        frame["signal"] = frame["signal"].replace(LEGACY_SIGNALS)
    if "group" in frame:
        def fix(g: Any) -> Any:
            if not isinstance(g, str):
                return g
            for old, new in LEGACY_GROUPS:
                g = g.replace(old, new)
            return g
        frame["group"] = frame["group"].map(fix)
    return frame

# Event-level type (the "type" column of analyst events).
EVENT_KINDS = {
    "upgrade": "Upgrade",
    "downgrade": "Downgrade",
    "pt_raise": "Price target raised",
    "pt_lower": "Price target cut",
}

SIGNAL_INTRO = (
    "Did the signals predict returns historically? Every signal is measured the same way: "
    "excess return over the S&P 500 (SPY) 5, 21 and 63 trading days after the signal. "
    "Entry is on the day after the signal, so the signal day's own move is not "
    "included. For sell signals, success shows as a positive number.")

SIGNAL_NOTE = (
    "Reading: the t-statistic tells how likely the difference is due to chance (|t| >= 2 = "
    "significant, >= 3 = strong); event-level t overstates significance because events in the "
    "same period are correlated - hence the conclusions. Known biases: the universe is the "
    "current S&P 500 (companies that left the index are missing), the sample is 3-5 years (one "
    "market cycle), and trading costs are ignored. Even a significant historical result does "
    "not guarantee the future.")

SIGNAL_HORIZONS = (5, 21, 63)


def headline_row(rows: pd.DataFrame) -> pd.Series | None:
    """The signal's headline figure: the right comparison, not the largest n.

    The quintile spread comes first, then the whole signal ("all"). "signed" rows
    do not count: in them a negative baseline is multiplied by the direction -1.
    """
    rows = rows[~rows["group"].fillna("").astype(str).str.contains("signed")]
    if rows.empty:
        return None
    groups = rows["group"].fillna("").astype(str)
    for test in (groups.str.contains("spread"), groups == "all", rows["group"].isna()):
        hit = rows[test.values]
        if not hit.empty:
            return hit.iloc[0]
    return rows.loc[rows["n"].idxmax()]


def t_label(t: float | None, n: int | None) -> str:
    if t is None or t != t or not n:
        return "–"
    if n < 30:
        return "too little data"
    if abs(t) >= 3:
        return "strong"
    if abs(t) >= 2:
        return "significant"
    return "not significant"


def _signal_entry(part: pd.DataFrame, horizon: int, signal: str | None, title: str) -> dict | None:
    row = part[part["horizon"] == horizon]
    if row.empty:
        return None
    best = headline_row(row)
    if best is None:
        return None
    n = int(best["n"]) if _num(best["n"]) is not None else None
    t = _num(best["t_stat"])
    chart = part[~part["group"].fillna("").astype(str).str.contains("signed|spread")]
    chart = chart[chart["horizon"] == horizon]
    groups = []
    if chart["group"].notna().sum() > 1:
        groups = [{"group": str(g) if g is not None and g == g else "all",
                   "mean": _num(r["mean"]), "n": int(r["n"]) if _num(r["n"]) is not None else None,
                   "t_stat": _num(r["t_stat"]), "hit_rate": _num(r["hit_rate"])}
                  for g, (_, r) in zip(chart["group"], chart.iterrows())]
    return {
        "signal": signal,
        "label": SIGNAL_LABELS.get(signal, signal or title) if signal else title,
        "group": _str(best["group"]),
        "mean": _num(best["mean"]),
        "hit_rate": _num(best["hit_rate"]),
        "n": n,
        "t_stat": t,
        "verdict": t_label(t, n),
        "groups": groups,
    }


def signals_summary(horizon: int) -> dict[str, Any]:
    sections = []
    for name, (title, explanation) in SIGNAL_FILES.items():
        summary = _modernize(load_table(name))
        if summary.empty:
            continue
        overall = summary[summary["horizon"] == horizon]
        names = list(overall["signal"].unique()) if "signal" in overall else [None]
        entries = []
        for signal in names:
            part = summary if signal is None else summary[summary["signal"] == signal]
            entry = _signal_entry(part, horizon, signal, title)
            if entry:
                entries.append(entry)
        sections.append({"name": name, "title": title, "explanation": explanation,
                         "conclusion": SIGNAL_CONCLUSIONS.get(name), "signals": entries})
    return {"horizon": horizon, "horizons": list(SIGNAL_HORIZONS), "available": bool(sections),
            "intro": SIGNAL_INTRO, "note": SIGNAL_NOTE, "sections": sections}


def _event_kind(e: Any) -> str | None:
    kind = _str(e.get("signal")) or _str(e.get("type"))
    if kind is None:
        return None
    return SIGNAL_LABELS.get(kind) or EVENT_KINDS.get(kind) or kind


def company_signals(ticker: str, days: int = 90, today: date | None = None) -> list[dict[str, Any]]:
    """The company's recent signals from backtest events (newest first)."""
    cutoff = pd.Timestamp(today or date.today()) - pd.Timedelta(days=days)
    out = []
    for name, (title, _) in SIGNAL_FILES.items():
        events = _modernize(load_table(name + "_events"))
        if events.empty or "ticker" not in events or "date" not in events:
            continue
        dates = pd.to_datetime(events["date"])
        mine = events[(events["ticker"] == ticker) & (dates >= cutoff)]
        for _, e in mine.iterrows():
            direction = _num(e.get("direction"))
            out.append({
                "date": str(pd.to_datetime(e["date"]).date()),
                "signal": title,
                "source": name,
                "kind": _event_kind(e),
                "direction": "positive" if direction and direction > 0 else
                             "negative" if direction and direction < 0 else "",
                "value": _num(e.get("value")),
            })
    out.sort(key=lambda r: r["date"], reverse=True)
    return out
