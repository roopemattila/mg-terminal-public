"""Phase 1: Market: market map, screener, calendar, signals.

Routes are added to the router returned by build(). The /api prefix and the
token check come from api/app.py. The logic lives in services/market.py.

Market routes (/api/market/<name>):
  market    S&P 500 heatmap, sectors, gainers/losers (?force=1 = fresh prices)
  screen    screener (filters in user units: $B, %)
  calendar  upcoming earnings releases and market events (?days=7|14|30|60)
  signals   backtest results (?horizon=5|21|63)
Company routes (/api/company/{ticker}/<name>):
  events    catalysts, 120 days
  signals   recent signals, 90 days
"""

from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from mgterminal.api.context import ApiContext, Errors
from mgterminal.services import market as svc


def _universe(errors: Errors) -> dict:
    return errors.fetch(svc.load_universe, what="Market data",
                        default={"frame": pd.DataFrame(), "stamp": None, "missing_shares": 0})


def build(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/market/market")
    def market(force: bool = Query(False, description="fetch fresh prices (one batch request)"),
               movers: int = Query(10, ge=1, le=50)) -> dict:
        errors = Errors()
        refreshed = False
        if force:
            refreshed = bool(errors.fetch(svc.refresh_prices, what="Price refresh", default=False))
        out = svc.market_overview(_universe(errors), movers=movers)
        return {**out, "refreshed": refreshed, "errors": errors.items}

    @router.get("/market/screen")
    def screen(
        sp500_only: bool = Query(True),
        sectors: str | None = Query(None, description="comma-separated"),
        market_cap: float | None = Query(None, description="minimum, $B"),
        revenue_growth: float | None = Query(None, description="minimum, %"),
        operating_margin: float | None = Query(None, description="minimum, %"),
        pe: float | None = Query(None, description="maximum"),
        ev_sales: float | None = Query(None, description="maximum"),
        fcf_yield: float | None = Query(None, description="minimum, %"),
    ) -> dict:
        errors = Errors()
        filters = {"market_cap": market_cap, "revenue_growth": revenue_growth,
                   "operating_margin": operating_margin, "pe": pe, "ev_sales": ev_sales,
                   "fcf_yield": fcf_yield}
        wanted = [s.strip() for s in sectors.split(",") if s.strip()] if sectors else None
        out = svc.screen(_universe(errors), filters, sectors=wanted, sp500_only=sp500_only)
        return {**out, "errors": errors.items}

    @router.get("/market/calendar")
    def calendar(days: int = Query(30)) -> dict:
        if days not in svc.CALENDAR_DAYS:
            raise HTTPException(status_code=422, detail=f"days: {', '.join(map(str, svc.CALENDAR_DAYS))}")
        return svc.market_calendar(days)

    @router.get("/market/signals")
    def signals(horizon: int = Query(21)) -> dict:
        if horizon not in svc.SIGNAL_HORIZONS:
            raise HTTPException(status_code=422,
                                detail=f"horizon: {', '.join(map(str, svc.SIGNAL_HORIZONS))}")
        return svc.signals_summary(horizon)

    @router.get("/company/{ticker}/events")
    def company_events(ticker: str) -> dict:
        company = ctx.company_for(ticker)
        db, errors = ctx.store(), Errors()
        rows = db.relationships(min_confidence=0.3)
        listed = {c["id"]: c for c in db.listed()}
        out = svc.company_events(company, rows, listed, errors)
        return {**out, "errors": errors.items}

    @router.get("/company/{ticker}/signals")
    def company_signals(ticker: str, days: int = Query(90, ge=1, le=730)) -> dict:
        company = ctx.company_for(ticker)
        return {"ticker": company["ticker"], "days": days,
                "rows": svc.company_signals(company["ticker"], days=days)}

    return router
