"""Whole-market table for screening (EQS) and the heat map (IMAP).

One row per company: sector, market cap, day change, valuation (TTM)
and growth/margins (latest fiscal year). Built from pre-fetched
data (`data/derived`) and prices from one batch fetch.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def _latest_annual(annual: pd.DataFrame) -> pd.DataFrame:
    if annual.empty:
        return annual
    return annual.sort_values("fiscal_year").groupby("cik", as_index=False).tail(1)


def build_universe(
    profiles: pd.DataFrame,
    annual: pd.DataFrame,
    ttm: pd.DataFrame,
    close: pd.DataFrame,
    *,
    extra_shares: dict[str, float] | None = None,
) -> pd.DataFrame:
    """Combine profiles, figures and prices.

    `close`: closing prices, columns = tickers (at least two rows).
    `extra_shares`: share counts for those missing the SEC cover page figure.
    """
    if profiles.empty:
        return pd.DataFrame()
    frame = profiles[["cik", "ticker", "name", "gics_sector", "gics_sub_industry", "in_sp500",
                      "sic", "sic_description", "owner_org"]].copy()
    # Sector: GICS for S&P 500 companies, the SEC industry office for others.
    office = frame["owner_org"].fillna("").str.replace(r"^\d+\s*", "", regex=True)
    frame["sector"] = frame["gics_sector"].fillna(office.where(office != "", "Muu"))

    latest = _latest_annual(annual)
    if not latest.empty:
        frame = frame.merge(
            latest[["cik", "fiscal_year", "revenue", "revenue_growth", "gross_margin",
                    "operating_margin", "net_margin"]], on="cik", how="left")
    if not ttm.empty:
        t = ttm[["cik", "basis", "revenue", "net_income", "free_cash_flow", "cash",
                 "long_term_debt", "shares"]].rename(columns={
                     "revenue": "ttm_revenue", "net_income": "ttm_net_income",
                     "free_cash_flow": "ttm_fcf", "basis": "ttm_basis"})
        frame = frame.merge(t, on="cik", how="left")
    else:
        for col in ("ttm_revenue", "ttm_net_income", "ttm_fcf", "cash", "long_term_debt", "shares"):
            frame[col] = np.nan

    if extra_shares:
        # Yahoo's share count first: the SEC cover page figure is wrong for some
        # companies (BRK-B $0.49B market cap, MA 72B vs 516B).
        frame["shares"] = frame["ticker"].map(extra_shares).fillna(frame["shares"])

    close = close.sort_index()
    last = close.ffill().iloc[-1] if len(close) else pd.Series(dtype=float)
    prev = close.ffill().iloc[-2] if len(close) >= 2 else pd.Series(dtype=float)
    frame["price"] = frame["ticker"].map(last)
    frame["day_change"] = frame["ticker"].map(last / prev - 1)

    frame["market_cap"] = frame["price"] * frame["shares"]
    ev = frame["market_cap"] + frame["long_term_debt"].fillna(0) - frame["cash"].fillna(0)
    frame["pe"] = np.where(frame["ttm_net_income"] > 0, frame["market_cap"] / frame["ttm_net_income"], np.nan)
    rev = frame["ttm_revenue"].fillna(frame.get("revenue"))
    frame["ev_sales"] = np.where(rev > 0, ev / rev, np.nan)
    frame["fcf_yield"] = np.where(frame["market_cap"] > 0, frame["ttm_fcf"] / frame["market_cap"], np.nan)
    return frame


SCREEN_FIELDS: dict[str, tuple[str, str]] = {
    # key -> (label, direction: "min" = at least, "max" = at most)
    "market_cap": ("Market cap at least ($B)", "min"),
    "revenue_growth": ("Revenue growth at least (%)", "min"),
    "operating_margin": ("Operating margin at least (%)", "min"),
    "pe": ("P/E at most", "max"),
    "ev_sales": ("EV/sales at most", "max"),
    "fcf_yield": ("FCF yield at least (%)", "min"),
}


def apply_screen(frame: pd.DataFrame, filters: dict[str, Any], *, sectors: list[str] | None = None,
                 sp500_only: bool = False) -> pd.DataFrame:
    """Filter. A condition whose value is None is skipped; a missing figure fails the condition."""
    out = frame
    if sp500_only:
        out = out[out["in_sp500"].fillna(False).astype(bool)]
    if sectors:
        out = out[out["sector"].isin(sectors)]
    for key, value in filters.items():
        if value is None:
            continue
        direction = SCREEN_FIELDS[key][1]
        out = out[out[key] >= value] if direction == "min" else out[(out[key] <= value) & (out[key] > 0)]
    return out
