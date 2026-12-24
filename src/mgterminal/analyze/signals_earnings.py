"""Signals from earnings releases and analyst changes for backtesting.

Two signals:

1. **Chain earnings season.** When the focal company's suppliers, customers and
   competitors report before the focal, the median of their EPS surprises is
   public information before the focal's own report. Does it predict the focal's
   surprise or price reaction?
2. **Analysts.** Rating upgrades/downgrades and price target changes.

All functions are pure: data is fetched elsewhere (scripts/backtest_yahoo.py)
and passed as parameters. Event tables use the analyze.backtest engine's
format: date (the day the information was public), ticker, value, direction.

No look-ahead: a chain member's report counts only if its
reaction day is on or before the signal day (the trading day before the focal's
reaction day). A same-day morning report on the focal's reaction day does not count.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

import numpy as np
import pandas as pd

from mgterminal.analyze.backtest import MARKET, HORIZONS, quantiles, summarize
from mgterminal.analyze.market_stats import reaction_day

SURPRISE_LIMIT = 100.0   # Yahoo surprise_pct above this = currency or unit error
MIN_MEMBERS = 2
REACTION_WINDOW = 2      # reaction day + next, as in chain_events
PT_MAX_CHANGE = 300.0    # price target change % above this = data error

SUMMARY_COLUMNS = ["signal", "group", "horizon", "n", "mean", "median", "hit_rate", "t_stat"]


# --------------------------------------------------------------------------- common

def clean_surprise(value: Any, limit: float = SURPRISE_LIMIT) -> float | None:
    """EPS surprise in percent, or None if missing or an error value (|x| > limit)."""
    if value is None:
        return None
    try:
        x = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(x) or math.isinf(x) or abs(x) > limit:
        return None
    return x


def _naive_ny(when: Any) -> pd.Timestamp:
    ts = pd.Timestamp(when)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("America/New_York").tz_localize(None)
    return ts


def _trading_days(close_or_days: pd.DataFrame | pd.DatetimeIndex) -> pd.DatetimeIndex:
    idx = close_or_days.index if isinstance(close_or_days, pd.DataFrame) else close_or_days
    idx = pd.DatetimeIndex(pd.to_datetime(idx))
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    return idx.normalize().sort_values()


def earnings_frame(histories: dict[str, list[dict[str, Any]]]) -> pd.DataFrame:
    """ticker -> earnings_history list into one table (all rows, including upcoming)."""
    rows = []
    for ticker, history in histories.items():
        for h in history or []:
            rows.append({
                "ticker": ticker,
                "when": h.get("when"),
                "eps_estimate": h.get("eps_estimate"),
                "eps_actual": h.get("eps_actual"),
                "surprise_pct": h.get("surprise_pct"),
            })
    frame = pd.DataFrame(rows, columns=["ticker", "when", "eps_estimate", "eps_actual", "surprise_pct"])
    for col in ("eps_estimate", "eps_actual", "surprise_pct"):
        frame[col] = pd.to_numeric(frame[col], errors="coerce")
    return frame.drop_duplicates(["ticker", "when"]).reset_index(drop=True)


def add_reaction_days(earnings: pd.DataFrame, trading_days: pd.DatetimeIndex) -> pd.DataFrame:
    """Add columns `ts` (NY time) and `reaction_day` (first day of impact)."""
    days = _trading_days(trading_days)
    out = earnings.copy()
    out["ts"] = [_naive_ny(w) for w in out["when"]]
    out["reaction_day"] = [reaction_day(w, days) for w in out["when"]]
    out["reaction_day"] = pd.to_datetime(out["reaction_day"])
    return out


def window_returns(close: pd.DataFrame, tickers: Iterable[str], starts: Iterable[Any],
                   days: int = REACTION_WINDOW) -> list[float]:
    """Excess return (stock - SPY) from the close of day `start` over `days` trading days.

    With start = the day before the reaction day and days = 2, this is the reaction window
    (reaction day + next). Missing data -> NaN.
    """
    close = close.copy()
    close.index = _trading_days(close)
    idx = close.index
    market = close[MARKET] if MARKET in close else None
    out: list[float] = []
    for ticker, start in zip(tickers, starts):
        if start is None or pd.isna(start) or ticker not in close or market is None:
            out.append(np.nan)
            continue
        start = pd.Timestamp(start).normalize()
        pos = idx.searchsorted(start, side="left")
        if pos >= len(idx) or idx[pos] != start or pos + days >= len(idx):
            out.append(np.nan)
            continue
        p0, p1 = close[ticker].iloc[pos], close[ticker].iloc[pos + days]
        m0, m1 = market.iloc[pos], market.iloc[pos + days]
        if any(pd.isna(x) or x == 0 for x in (p0, p1, m0, m1)):
            out.append(np.nan)
            continue
        out.append(float((p1 / p0 - 1) - (m1 / m0 - 1)))
    return out


# --------------------------------------------------------------------------- signaali 1

def chain_season_events(
    earnings: pd.DataFrame,
    chains: dict[str, list[str]],
    trading_days: pd.DatetimeIndex,
    *,
    min_members: int = MIN_MEMBERS,
    limit: float = SURPRISE_LIMIT,
) -> pd.DataFrame:
    """Chain earnings season events.

    `earnings`: ticker, when, surprise_pct (+ optional reaction_ar, the member's
    own reaction-window excess return). `chains`: focal ticker -> member tickers.

    For each realized release E of the focal that has a previous
    realized release P: members that reported after P and whose
    reaction day is on or before the signal day (the trading day before E's
    reaction day). Of a member's several reports, the latest is used.

    Columns: ticker, when, prev_when, reaction_day, date, value
    (chain_surprise = median of member surprises), direction, n_members,
    members, chain_reaction (mean of member reactions, if available),
    focal_surprise.
    """
    days = _trading_days(trading_days)
    cols = ["ticker", "when", "prev_when", "reaction_day", "date", "value", "direction",
            "n_members", "members", "chain_reaction", "focal_surprise"]
    if earnings.empty or len(days) == 0:
        return pd.DataFrame(columns=cols)
    frame = earnings
    if "reaction_day" not in frame or "ts" not in frame:
        frame = add_reaction_days(frame, days)
    frame = frame[frame["surprise_pct"].notna()].copy()  # realized only
    frame["surprise_clean"] = [clean_surprise(x, limit) for x in frame["surprise_pct"]]
    by_ticker = {t: g.sort_values("ts") for t, g in frame.groupby("ticker")}

    rows = []
    for focal, members in chains.items():
        own = by_ticker.get(focal)
        if own is None or len(own) < 2:
            continue
        member_frames = [(m, by_ticker[m]) for m in dict.fromkeys(members)
                         if m != focal and m in by_ticker]
        own_rows = own.to_dict("records")
        for prev, cur in zip(own_rows, own_rows[1:]):
            react = cur["reaction_day"]
            if react is None or pd.isna(react):
                continue
            pos = days.searchsorted(pd.Timestamp(react), side="left")
            if pos == 0:
                continue
            date = days[pos - 1]
            picked: list[tuple[str, float, float]] = []
            for m, mf in member_frames:
                ok = mf[(mf["ts"] > prev["ts"]) & mf["reaction_day"].notna()
                        & (mf["reaction_day"] <= date) & mf["surprise_clean"].notna()]
                if ok.empty:
                    continue
                last = ok.iloc[-1]
                picked.append((m, float(last["surprise_clean"]),
                               float(last["reaction_ar"]) if "reaction_ar" in ok and pd.notna(last["reaction_ar"]) else np.nan))
            if len(picked) < min_members:
                continue
            surprise = float(np.median([p[1] for p in picked]))
            reactions = [p[2] for p in picked if not np.isnan(p[2])]
            rows.append({
                "ticker": focal,
                "when": cur["when"],
                "prev_when": prev["when"],
                "reaction_day": pd.Timestamp(react),
                "date": date,
                "value": surprise,
                "direction": int(np.sign(surprise)),
                "n_members": len(picked),
                "members": ",".join(sorted(p[0] for p in picked)),
                "chain_reaction": float(np.mean(reactions)) if reactions else np.nan,
                "focal_surprise": cur["surprise_clean"],
            })
    return pd.DataFrame(rows, columns=cols)


def evaluate_chain_prediction(events: pd.DataFrame, *, signal: str = "value",
                              target: str = "focal_surprise") -> dict[str, Any]:
    """Does the sign of the chain surprise predict the sign of the focal's own surprise?

    Zeros (signal or target) are left out. `naive_hit` is the hit rate
    if the more common outcome were always guessed (most companies beat
    expectations): the hit rate must be compared with that, not with 50%.
    """
    data = events[[signal, target]].dropna()
    data = data[(data[signal] != 0) & (data[target] != 0)]
    n = len(data)
    if n == 0:
        return {"n": 0, "hit_rate": None, "naive_hit": None, "base_rate_positive": None,
                "pearson": None, "spearman": None, "mean_target_when_pos": None,
                "mean_target_when_neg": None, "n_pos": 0, "n_neg": 0}
    s, t = np.sign(data[signal]), np.sign(data[target])
    base = float((t > 0).mean())
    pos, neg = data[data[signal] > 0][target], data[data[signal] < 0][target]

    def corr(method: str) -> float | None:
        if n < 3 or data[signal].nunique() < 2 or data[target].nunique() < 2:
            return None
        a, b = data[signal], data[target]
        if method == "spearman":  # without scipy: Pearson on ranks
            a, b = a.rank(), b.rank()
        return float(a.corr(b))

    return {
        "n": n,
        "hit_rate": float((s == t).mean()),
        "naive_hit": max(base, 1 - base),
        "base_rate_positive": base,
        "pearson": corr("pearson"),
        "spearman": corr("spearman"),
        "mean_target_when_pos": float(pos.mean()) if len(pos) else None,
        "mean_target_when_neg": float(neg.mean()) if len(neg) else None,
        "n_pos": int(len(pos)),
        "n_neg": int(len(neg)),
    }


# --------------------------------------------------------------------------- signaali 2

def actions_frame(raw: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """ticker -> yfinance upgrades_downgrades table into one table."""
    cols = ["ticker", "grade_date", "firm", "to_grade", "from_grade", "action",
            "pt_action", "current_pt", "prior_pt"]
    parts = []
    for ticker, frame in raw.items():
        if frame is None or len(frame) == 0:
            continue
        f = frame.reset_index()
        parts.append(pd.DataFrame({
            "ticker": ticker,
            "grade_date": pd.to_datetime(f.get("GradeDate")),
            "firm": f.get("Firm"),
            "to_grade": f.get("ToGrade"),
            "from_grade": f.get("FromGrade"),
            "action": f.get("Action"),
            "pt_action": f.get("priceTargetAction"),
            "current_pt": pd.to_numeric(f.get("currentPriceTarget"), errors="coerce"),
            "prior_pt": pd.to_numeric(f.get("priorPriceTarget"), errors="coerce"),
        }))
    if not parts:
        return pd.DataFrame(columns=cols)
    return pd.concat(parts, ignore_index=True)[cols]


def analyst_events(actions: pd.DataFrame, *, start: Any = None,
                   pt_max_change: float = PT_MAX_CHANGE) -> pd.DataFrame:
    """Analyst events: one row per (ticker, day, type).

    Types: upgrade (+1), downgrade (-1), pt_raise, pt_lower. The price target
    change is computed only for rows where the rating did NOT change (pure
    price target changes), so the types do not measure the same event
    twice. Several firms on the same day are combined (value = mean,
    n_firms), otherwise one piece of news would count as many observations.
    value: +-1 for a rating, change % for a price target.
    `start`: older rows are dropped (e.g. the start of price history).
    """
    cols = ["ticker", "date", "type", "value", "direction", "n_firms", "firms"]
    if actions.empty:
        return pd.DataFrame(columns=cols)
    a = actions.copy()
    a["date"] = pd.to_datetime(a["grade_date"]).dt.normalize()
    if start is not None:
        a = a[a["date"] >= pd.Timestamp(start).normalize()]
    action = a["action"].astype(str).str.lower()
    rating = a[action.isin(["up", "down"])].copy()
    rating["type"] = np.where(action[rating.index] == "up", "upgrade", "downgrade")
    rating["value"] = np.where(rating["type"] == "upgrade", 1.0, -1.0)

    pt = a[~action.isin(["up", "down"])].copy()
    pt = pt[(pt["prior_pt"] > 0) & (pt["current_pt"] > 0)]
    pt["value"] = (pt["current_pt"] / pt["prior_pt"] - 1) * 100
    pt = pt[(pt["value"] != 0) & (pt["value"].abs() <= pt_max_change)]
    pt["type"] = np.where(pt["value"] > 0, "pt_raise", "pt_lower")

    both = pd.concat([rating, pt], ignore_index=True)
    if both.empty:
        return pd.DataFrame(columns=cols)
    out = both.groupby(["ticker", "date", "type"], as_index=False).agg(
        value=("value", "mean"),
        n_firms=("firm", "nunique"),
        firms=("firm", lambda s: ",".join(sorted({str(x) for x in s}))),
    )
    out["direction"] = np.sign(out["value"]).astype(int)
    return out[cols].sort_values(["date", "ticker", "type"]).reset_index(drop=True)


# --------------------------------------------------------------------------- statistics

def month_clustered_t(events: pd.DataFrame, column: str, *, signed: bool = True) -> dict[str, Any]:
    """t-value from monthly means: protects against overlapping events.

    Events in the same earnings season are correlated (same market), so
    a per-event t-value overstates significance. A monthly
    averaged series is crude but more honest.
    """
    col = events[column]
    if signed and "direction" in events:
        col = col * events["direction"].fillna(1)
    frame = pd.DataFrame({"m": pd.to_datetime(events["date"]).dt.to_period("M"), "x": col}).dropna()
    monthly = frame.groupby("m")["x"].mean()
    n = len(monthly)
    if n < 2:
        return {"months": n, "mean": None, "t_stat": None}
    std = float(monthly.std(ddof=1))
    mean = float(monthly.mean())
    return {"months": n, "mean": mean, "t_stat": mean / (std / math.sqrt(n)) if std > 0 else None}


def label_summary(signal: str, summary: pd.DataFrame, *, group_prefix: str = "") -> pd.DataFrame:
    """summarize result into the stored format: signal, group (string), horizon, n, ..."""
    out = summary.copy()
    out["group"] = ["all" if (g is None or (isinstance(g, float) and math.isnan(g)))
                    else f"{group_prefix}{g}" for g in out["group"]]
    out.insert(0, "signal", signal)
    return out[SUMMARY_COLUMNS]


def quintile_summary(events: pd.DataFrame, signal: str, *, column: str = "value",
                     horizons: Iterable[int] = HORIZONS, q: int = 5) -> pd.DataFrame:
    """Quintiles by signal strength, excess return UNSIGNED (Q5 - Q1 shows directly)."""
    data = events.dropna(subset=[column]).copy()
    if len(data) < q:
        return pd.DataFrame(columns=SUMMARY_COLUMNS)
    data["quintile"] = quantiles(data, column, q)
    return label_summary(signal, summarize(data, by="quintile", horizons=horizons, signed=False),
                         group_prefix="Q")
