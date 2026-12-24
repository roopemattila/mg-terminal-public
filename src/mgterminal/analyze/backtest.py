"""Common backtesting engine for signals.

Each signal produces an event table: one row = one signal, which has
**the day the information was public** (`date`), a ticker (`ticker`) and
optionally a strength (`value`) and a direction (`direction`, +1 buy / -1 sell).

The engine measures each event's excess return over the market (SPY)
at the given horizons. **No look-ahead:** the entry is
the close of the trading day AFTER the signal day, so the signal day's
own move never ends up in the return.

Known biases, always reported with the results:
- *survivorship bias*: the universe is the current S&P 500, so weak companies
  that dropped out of the index are missing
- *sample*: 5 years, which is one market cycle.
"""

from __future__ import annotations

import math
from typing import Any, Iterable

import numpy as np
import pandas as pd

MARKET = "SPY"
HORIZONS = (5, 21, 63)  # trading days: week, month, quarter


def _clean_index(close: pd.DataFrame) -> pd.DataFrame:
    close = close.sort_index()
    idx = pd.to_datetime(close.index)
    if getattr(idx, "tz", None) is not None:
        idx = idx.tz_localize(None)
    close.index = idx.normalize()
    return close


def forward_returns(close: pd.DataFrame, events: pd.DataFrame,
                    horizons: Iterable[int] = HORIZONS) -> pd.DataFrame:
    """Add columns `ar_<h>` (excess return over h days) and `entry` to the events.

    `events`: at least the columns date, ticker. An event without prices or
    too close to the end of the data gets NaN for that horizon.
    """
    close = _clean_index(close)
    days = close.index
    out = events.copy()
    dates = pd.to_datetime(out["date"])
    if dates.dt.tz is not None:
        dates = dates.dt.tz_localize(None)
    out["date"] = dates.dt.normalize()
    positions = days.searchsorted(out["date"].to_numpy(), side="right")  # next trading day
    out["entry"] = [days[p] if p < len(days) else pd.NaT for p in positions]
    market = close[MARKET] if MARKET in close else None
    for h in horizons:
        values = []
        for ticker, pos in zip(out["ticker"], positions):
            end = pos + h
            if ticker not in close or market is None or end >= len(days):
                values.append(np.nan)
                continue
            p0, p1 = close[ticker].iloc[pos], close[ticker].iloc[end]
            m0, m1 = market.iloc[pos], market.iloc[end]
            if any(pd.isna(x) or x == 0 for x in (p0, p1, m0, m1)):
                values.append(np.nan)
                continue
            values.append((p1 / p0 - 1) - (m1 / m0 - 1))
        out[f"ar_{h}"] = values
    return out


def _stats(series: pd.Series) -> dict[str, Any]:
    s = series.dropna()
    n = len(s)
    if n == 0:
        return {"n": 0, "mean": None, "median": None, "hit_rate": None, "t_stat": None}
    mean = float(s.mean())
    std = float(s.std(ddof=1)) if n > 1 else 0.0
    return {
        "n": n,
        "mean": mean,
        "median": float(s.median()),
        "hit_rate": float((s > 0).mean()),
        "t_stat": mean / (std / math.sqrt(n)) if std > 0 else None,
    }


def summarize(events: pd.DataFrame, *, by: str | None = None,
              horizons: Iterable[int] = HORIZONS, signed: bool = True) -> pd.DataFrame:
    """Statistics by horizon (and by group, if `by`).

    signed=True multiplies the excess return by the signal direction (`direction`), so
    a successful sell signal shows as a positive number.
    """
    rows = []
    groups = [(None, events)] if by is None else list(events.groupby(by, observed=True))
    for key, frame in groups:
        for h in horizons:
            col = frame[f"ar_{h}"]
            if signed and "direction" in frame:
                col = col * frame["direction"].fillna(1)
            rows.append({"group": key, "horizon": h, **_stats(col)})
    return pd.DataFrame(rows)


def quantiles(events: pd.DataFrame, column: str = "value", q: int = 5) -> pd.Series:
    """Quintiles by signal strength (1 = lowest). Ties are allowed."""
    ranks = events[column].rank(method="first")
    return pd.qcut(ranks, q, labels=list(range(1, q + 1)))


def verdict(summary: pd.DataFrame, horizon: int = 21) -> str:
    """Short interpretation: does the signal have statistically significant predictive power."""
    row = summary[(summary["horizon"] == horizon) & summary["group"].isna()] \
        if summary["group"].isna().any() else summary[summary["horizon"] == horizon]
    if row.empty or row.iloc[0]["n"] < 30:
        return "too few observations"
    t, mean = row.iloc[0]["t_stat"], row.iloc[0]["mean"]
    if t is None:
        return "not assessable"
    if abs(t) >= 2:
        return f"significant ({'+' if mean > 0 else ''}{mean * 100:.1f}% / {horizon} d, t={t:.1f})"
    return f"not significant (t={t:.1f})"
