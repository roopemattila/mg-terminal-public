"""Price analysis for the chain: earnings release spillover and correlations.

All returns are **excess returns**: the market (SPY) return on the same day
is subtracted from the stock's daily return. Without this every stock
would seem to "react" to every other, because they move with the market.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

MARKET = "SPY"


def reaction_day(when: str, trading_days: pd.DatetimeIndex) -> pd.Timestamp | None:
    """The first trading day on which the release could affect the price.

    A release after the market close (after 16:00 New York time) shows
    only in the next day's price; one before the open or during the day
    already on the same day.
    """
    ts = pd.Timestamp(when)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("America/New_York").tz_localize(None)
    day = ts.normalize()
    if len(trading_days) == 0 or day < trading_days[0].normalize():
        # Before the start of price history: otherwise all old releases would get
        # the excess return of the first day of history (the same made-up one).
        return None
    after_close = ts.hour >= 16
    candidates = trading_days[trading_days > day] if after_close else trading_days[trading_days >= day]
    return candidates[0] if len(candidates) else None


def abnormal_returns(close: pd.DataFrame) -> pd.DataFrame:
    """Daily excess returns over the market. Requires a SPY column."""
    returns = close.sort_index().pct_change(fill_method=None)
    return returns.drop(columns=[MARKET]).sub(returns[MARKET], axis=0)


def event_study(close: pd.DataFrame, focal: str, events: list[str], *,
                window: int = 2) -> pd.DataFrame:
    """Cumulative excess return (CAR) for each stock at each release.

    Window = the reaction day and the next day (window=2): part of the reaction
    comes only after analysts have had time to comment.
    Row = release, column = ticker.
    """
    ar = abnormal_returns(close)
    days = ar.index
    rows = []
    for when in events:
        start = reaction_day(when, days)
        if start is None:
            continue
        pos = days.get_loc(start)
        if pos + window > len(days):
            continue
        car = ar.iloc[pos:pos + window].sum(min_count=1)
        rows.append({"event": when[:10], "day0": start, **car.to_dict()})
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    return frame.set_index("event")


def spillover(cars: pd.DataFrame, focal: str, others: list[str]) -> list[dict[str, Any]]:
    """How strongly each counterparty's price follows the selected company's releases.

    - beta: when the selected company's excess return at a release is +1%, the counterparty's averages beta %
    - same_sign: how often the move was in the same direction
    - mean_abs: the counterparty's average move (absolute value) on release days
    """
    out = []
    if cars.empty or focal not in cars:
        return out
    x_all = cars[focal]
    for other in others:
        if other not in cars:
            continue
        pair = pd.concat([x_all, cars[other]], axis=1, keys=["x", "y"]).dropna()
        n = len(pair)
        if n < 4:
            continue
        x, y = pair["x"].to_numpy(), pair["y"].to_numpy()
        var = float(np.var(x))
        beta = float(np.cov(x, y, bias=True)[0, 1] / var) if var > 0 else None
        corr = float(np.corrcoef(x, y)[0, 1]) if np.std(y) > 0 and np.std(x) > 0 else None
        out.append({
            "ticker": other,
            "n": n,
            "beta": beta,
            "corr": corr,
            "same_sign": float(np.mean(np.sign(x) == np.sign(y))),
            "mean_abs": float(np.mean(np.abs(y))),
        })
    out.sort(key=lambda r: -(abs(r["beta"]) if r["beta"] is not None else 0))
    return out


def correlation_matrix(close: pd.DataFrame) -> pd.DataFrame:
    """Correlations of excess returns (without SPY, if included)."""
    if MARKET in close:
        return abnormal_returns(close).corr(min_periods=20)
    return close.sort_index().pct_change(fill_method=None).corr(min_periods=20)


def lead_lag(close: pd.DataFrame, focal: str) -> list[dict[str, Any]]:
    """Does either one lead: correlation with a one-day lag in both directions.

    leads = corr(selected yesterday, other today): the selected company's move predicts the other's.
    lags  = corr(other yesterday, selected today): the other's move predicts the selected company's.
    In efficient markets both are near zero; a clear difference shows
    that information travels slowly through the chain.
    """
    returns = abnormal_returns(close) if MARKET in close else close.pct_change(fill_method=None)
    if focal not in returns:
        return []
    out = []
    for other in returns.columns:
        if other == focal:
            continue
        pair = pd.concat([returns[focal], returns[other]], axis=1, keys=["f", "o"]).dropna()
        if len(pair) < 30:
            continue
        out.append({
            "ticker": other,
            "same_day": pair["f"].corr(pair["o"]),
            "leads": pair["f"].shift(1).corr(pair["o"]),
            "lags": pair["o"].shift(1).corr(pair["f"]),
            "n": len(pair),
        })
    return out
