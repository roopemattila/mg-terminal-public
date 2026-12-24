"""Fundamental signals for backtesting: P/E vs own history, and insiders.

Each function returns an event table that `analyze.backtest`
measures: date (the day the information was public), ticker, value, direction.

No look-ahead:
- The P/E z-score uses only PREVIOUS months' P/E (the current month
  is not in its own comparison window), and earnings are used only
  `report_lag_days` days after the quarter ends.
- The insider signal's date is the Form 4 FILING DATE (not the trade date), and
  the 30-day window only looks back.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

import numpy as np
import pandas as pd

from mgterminal.ui.finance import pe_history

# --- P/E relative to own history ----------------------------------------


def monthly_pe(close: pd.Series, quarters: list[dict[str, Any]], shares: float,
               *, report_lag_days: int = 45) -> pd.Series:
    """P/E on the last trading day of each month (index = that day)."""
    daily = pe_history(close.dropna(), quarters, shares, report_lag_days=report_lag_days)
    if daily.empty:
        return daily
    daily = daily.replace([np.inf, -np.inf], np.nan).dropna()
    return daily.groupby(daily.index.to_period("M")).tail(1)


def pe_zscore(pe: pd.Series, *, window: int = 36, min_periods: int = 12) -> pd.Series:
    """z = (P/E - mean of previous `window` months) / std of previous months.

    `pe`: one value per month (date index). Missing months
    (loss periods) count as empty in the window, so the window is
    36 calendar months. The comparison window ends at the PREVIOUS month.
    """
    if pe.empty:
        return pe.astype(float)
    months = pe.index.to_period("M")
    by_month = pd.Series(pe.to_numpy(dtype=float), index=months)
    by_month = by_month[~by_month.index.duplicated(keep="last")]
    full = by_month.reindex(pd.period_range(by_month.index.min(), by_month.index.max(), freq="M"))
    prior = full.shift(1)
    mean = prior.rolling(window, min_periods=min_periods).mean()
    std = prior.rolling(window, min_periods=min_periods).std(ddof=1)
    z = (full - mean) / std.where(std > 0)
    out = z.reindex(months)
    out.index = pe.index
    return out


def pe_zscore_events(close: pd.DataFrame, quarterly: pd.DataFrame,
                     shares: dict[str, float], *, window: int = 36, min_periods: int = 12,
                     report_lag_days: int = 45) -> pd.DataFrame:
    """Events: month end x company, value = z, direction = -1.

    `quarterly`: long table (ticker, period_end, net_income). `shares`:
    share count per ticker; z does not depend on a constant factor, so a missing
    share count is replaced with 1.
    """
    rows = []
    for ticker, frame in quarterly.groupby("ticker"):
        if ticker not in close:
            continue
        quarters = frame[["period_end", "net_income"]].to_dict("records")
        quarters = [q for q in quarters if q["net_income"] is not None and not pd.isna(q["net_income"])]
        for q in quarters:
            q["period_end"] = str(pd.Timestamp(q["period_end"]).date())
        share_count = shares.get(ticker)
        if share_count is None or pd.isna(share_count) or share_count <= 0:
            share_count = 1.0
        pe = monthly_pe(close[ticker], quarters, float(share_count), report_lag_days=report_lag_days)
        if pe.empty:
            continue
        z = pe_zscore(pe, window=window, min_periods=min_periods)
        part = pd.DataFrame({"date": pe.index, "ticker": ticker, "pe": pe.to_numpy(),
                             "value": z.to_numpy()})
        rows.append(part.dropna(subset=["value"]))
    if not rows:
        return pd.DataFrame(columns=["date", "ticker", "pe", "value", "direction", "month"])
    events = pd.concat(rows, ignore_index=True)
    events["direction"] = -1
    events["month"] = pd.to_datetime(events["date"]).dt.to_period("M").astype(str)
    return events


def monthly_quintiles(events: pd.DataFrame, column: str = "value", q: int = 5) -> pd.Series:
    """Quintile within each month (1 = lowest value, i.e. cheapest z)."""
    def rank(frame: pd.DataFrame) -> pd.Series:
        if len(frame) < q:
            return pd.Series(np.nan, index=frame.index)
        r = frame[column].rank(method="first")
        return pd.qcut(r, q, labels=False) + 1

    return events.groupby("month", group_keys=False)[[column]].apply(rank).reindex(events.index)


def spread_series(events: pd.DataFrame, horizon: int, *, low: int = 1, high: int = 5,
                  bucket: str = "quintile") -> pd.Series:
    """Monthly spread: mean excess return of the lowest group minus the highest."""
    col = f"ar_{horizon}"
    means = events.dropna(subset=[col]).groupby(["month", bucket])[col].mean().unstack()
    if low not in means or high not in means:
        return pd.Series(dtype=float)
    return (means[low] - means[high]).dropna()


# --- Insider trades (SEC Insider Transactions Data Sets) ------------------

PLAN_RE = re.compile(r"10b5\s*-?\s*1", re.IGNORECASE)
_TRUE = {"1", "true", "True", "TRUE"}


def _date(series: pd.Series) -> pd.Series:
    return pd.to_datetime(series, format="%d-%b-%Y", errors="coerce")


def form345_trades(submission: pd.DataFrame, owners: pd.DataFrame, trans: pd.DataFrame,
                   *, issuer_ciks: dict[int, str], footnotes: pd.DataFrame | None = None,
                   codes: Iterable[str] = ("P", "S")) -> pd.DataFrame:
    """Combines a quarter's TSV tables into open-market trades.

    Form 4 only (no 4/A amendments, so the same trade does not appear twice) and only
    `issuer_ciks` companies (cik -> ticker). In a joint filing (several
    owners) the owner id is the CIKs combined, so the sum is not doubled.
    10b5-1: the AFF10B5ONE field OR a footnote of the filing mentions 10b5-1.
    """
    sub = submission[submission["DOCUMENT_TYPE"] == "4"].copy()
    sub["issuer_cik"] = pd.to_numeric(sub["ISSUERCIK"], errors="coerce")
    sub = sub[sub["issuer_cik"].isin(set(issuer_ciks))]
    sub["ticker"] = sub["issuer_cik"].astype(int).map(issuer_ciks)
    sub["filing_date"] = _date(sub["FILING_DATE"])
    plan = sub["AFF10B5ONE"].astype(str).isin(_TRUE)
    if footnotes is not None and not footnotes.empty:
        mentions = footnotes[footnotes["FOOTNOTE_TXT"].fillna("").str.contains(PLAN_RE)]
        plan |= sub["ACCESSION_NUMBER"].isin(set(mentions["ACCESSION_NUMBER"]))
    sub["plan_10b5_1"] = plan

    own = owners[owners["ACCESSION_NUMBER"].isin(set(sub["ACCESSION_NUMBER"]))].copy()
    own["cik"] = pd.to_numeric(own["RPTOWNERCIK"], errors="coerce").astype("Int64").astype(str)
    grouped = own.groupby("ACCESSION_NUMBER").agg(
        owner=("cik", lambda s: "+".join(sorted(set(s)))),
        owner_name=("RPTOWNERNAME", "first"),
        relationship=("RPTOWNER_RELATIONSHIP", "first"),
        title=("RPTOWNER_TITLE", "first"),
    ).reset_index()

    tx = trans[trans["ACCESSION_NUMBER"].isin(set(sub["ACCESSION_NUMBER"]))
               & trans["TRANS_CODE"].isin(set(codes))].copy()
    tx["shares"] = pd.to_numeric(tx["TRANS_SHARES"], errors="coerce")
    tx["price"] = pd.to_numeric(tx["TRANS_PRICEPERSHARE"], errors="coerce")
    tx["value"] = (tx["shares"] * tx["price"]).where(tx["price"] > 0)
    tx["trans_date"] = _date(tx["TRANS_DATE"])
    tx = tx.rename(columns={"ACCESSION_NUMBER": "accession", "TRANS_CODE": "code"})

    out = tx[["accession", "code", "trans_date", "shares", "price", "value"]].merge(
        sub.rename(columns={"ACCESSION_NUMBER": "accession"})[
            ["accession", "filing_date", "issuer_cik", "ticker", "plan_10b5_1"]],
        on="accession").merge(grouped.rename(columns={"ACCESSION_NUMBER": "accession"}),
                              on="accession", how="left")
    out["issuer_cik"] = out["issuer_cik"].astype(int)
    return out.reset_index(drop=True)


def _cluster_events(trades: pd.DataFrame, *, window_days: int, fire) -> list[dict[str, Any]]:
    """Walk through the company's filing dates; `fire(window, day_trades)` decides.

    Window = filings in days [d - window_days, d]. When the signal fires,
    the next signal for the same company is allowed only more than `window_days` days
    later, so one cluster does not produce many overlapping events.
    """
    events = []
    for ticker, frame in trades.groupby("ticker"):
        frame = frame.sort_values("filing_date")
        last_fire: pd.Timestamp | None = None
        for day in frame["filing_date"].dropna().unique():
            day = pd.Timestamp(day)
            if last_fire is not None and (day - last_fire).days <= window_days:
                continue
            window = frame[(frame["filing_date"] >= day - pd.Timedelta(days=window_days))
                           & (frame["filing_date"] <= day)]
            today = frame[frame["filing_date"] == day]
            result = fire(window, today)
            if result is None:
                continue
            events.append({"date": day, "ticker": ticker, **result})
            last_fire = day
    return events


def insider_buy_events(trades: pd.DataFrame, *, min_value: float = 100_000,
                       min_buyers: int = 2, window_days: int = 30) -> pd.DataFrame:
    """Buy signal: a single discretionary purchase on the day >= min_value
    OR at least `min_buyers` different buyers in the window. value = window purchase total."""
    buys = trades[(trades["code"] == "P") & ~trades["plan_10b5_1"].astype(bool)]

    def fire(window: pd.DataFrame, today: pd.DataFrame) -> dict[str, Any] | None:
        big = (today["value"].fillna(0) >= min_value).any()
        buyers = window["owner"].nunique()
        if not big and buyers < min_buyers:
            return None
        return {"signal": "insider_buy", "value": float(window["value"].fillna(0).sum()),
                "n_insiders": int(buyers), "trigger": "big_buy" if big else "cluster",
                "direction": 1}

    return pd.DataFrame(_cluster_events(buys, window_days=window_days, fire=fire),
                        columns=["date", "ticker", "signal", "value", "n_insiders", "trigger", "direction"])


def insider_sell_events(trades: pd.DataFrame, *, min_sellers: int = 3,
                        window_days: int = 30) -> pd.DataFrame:
    """Sell cluster: at least `min_sellers` different people sell at their discretion
    (not 10b5-1) in the window. value = window sale total."""
    sells = trades[(trades["code"] == "S") & ~trades["plan_10b5_1"].astype(bool)]

    def fire(window: pd.DataFrame, today: pd.DataFrame) -> dict[str, Any] | None:
        sellers = window["owner"].nunique()
        if sellers < min_sellers or today.empty:
            return None
        return {"signal": "insider_sell_cluster", "value": float(window["value"].fillna(0).sum()),
                "n_insiders": int(sellers), "trigger": "cluster", "direction": -1}

    return pd.DataFrame(_cluster_events(sells, window_days=window_days, fire=fire),
                        columns=["date", "ticker", "signal", "value", "n_insiders", "trigger", "direction"])


def insider_events(trades: pd.DataFrame, *, min_value: float = 100_000, min_buyers: int = 2,
                   min_sellers: int = 3, window_days: int = 30) -> pd.DataFrame:
    """Buy and sell cluster signals in one event table."""
    parts = [insider_buy_events(trades, min_value=min_value, min_buyers=min_buyers,
                                window_days=window_days),
             insider_sell_events(trades, min_sellers=min_sellers, window_days=window_days)]
    parts = [p for p in parts if not p.empty]
    if not parts:
        return pd.DataFrame(columns=["date", "ticker", "signal", "value", "n_insiders",
                                     "trigger", "direction"])
    return pd.concat(parts, ignore_index=True).sort_values(["date", "ticker"]).reset_index(drop=True)
