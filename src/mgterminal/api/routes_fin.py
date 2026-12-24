"""Phase 1: Company figures: financials, valuation, price comparison, earnings impact, insiders, holders, compare, DCF.

Routes are added to the router returned by build(). The /api prefix and the
token check come from api/app.py. Calculations live in services/fin.py;
errors from external sources are collected in the response's "errors" field.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from mgterminal.api.context import ApiContext, Errors
from mgterminal.fetch.prices import PERIODS
from mgterminal.services import fin


def build(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    def answer(payload: dict, errors: Errors) -> dict:
        return {**payload, "errors": errors.items}

    @router.get("/company/{ticker}/fa")
    def fa(ticker: str) -> dict:
        """Annual and quarterly figures, debt and shareholder yield (FA)."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.fa(company, errors.fetch), errors)

    @router.get("/company/{ticker}/fa/segments")
    def fa_segments(ticker: str) -> dict:
        """Segments from the 10-K XBRL instance (slow the first time)."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.segments(company, ctx.store(), errors.fetch), errors)

    @router.get("/company/{ticker}/fa/pe")
    def fa_pe(ticker: str) -> dict:
        """P/E history 5 years: curve, mean and standard deviation."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.pe(company, errors.fetch), errors)

    @router.get("/company/{ticker}/fa/payouts")
    def fa_payouts(ticker: str) -> dict:
        """Dividends by year and past earnings releases."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.payouts(company, errors.fetch), errors)

    @router.get("/company/{ticker}/rv")
    def rv(ticker: str,
           min_mentions: int = Query(1, ge=1, description="minimum mentions for a competitor link"),
           same_sic: bool = Query(True, description="same industry only (2-digit SIC)")) -> dict:
        """Valuation comparison against network competitors (RV)."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.rv(company, ctx.store(), errors.fetch, min_mentions=min_mentions,
                             same_sic_only=same_sic), errors)

    @router.get("/company/{ticker}/comp")
    def comp(ticker: str,
             group: str = Query("competitor", pattern="^(competitor|supplier|customer)$"),
             period: str = Query("1Y", description=", ".join(PERIODS)),
             tickers: str | None = Query(None, description="comma-separated; default the 5 most mentioned")) -> dict:
        """Price performance side by side with counterparties and excess-return correlations (COMP)."""
        if period not in PERIODS:
            raise HTTPException(status_code=422, detail=f"Unknown period: {period}")
        company, errors = ctx.company_for(ticker), Errors()
        chosen = None if tickers is None else [t.strip().upper() for t in tickers.split(",") if t.strip()]
        return answer(fin.comp(company, ctx.store(), errors.fetch, group=group, period=period,
                               tickers=chosen), errors)

    @router.get("/company/{ticker}/earn")
    def earn(ticker: str) -> dict:
        """How the chain reacts to the company's earnings release (EARN)."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.earn(company, ctx.store(), errors.fetch), errors)

    @router.get("/company/{ticker}/insd")
    def insd(ticker: str) -> dict:
        """Form 4 insider trades (INSD)."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.insd(company, errors.fetch), errors)

    @router.get("/company/{ticker}/hds")
    def hds(ticker: str) -> dict:
        """13F institutional holders (HDS)."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.hds(company, errors.fetch), errors)

    @router.get("/company/{ticker}/cmp")
    def cmp(ticker: str, other: str | None = Query(None, description="company to compare")) -> dict:
        """Comparison of two companies (CMP). Without the other parameter, the most mentioned competitor."""
        company, errors = ctx.company_for(ticker), Errors()
        other_ticker = other or fin.default_other(company, ctx.store())
        if not other_ticker:
            raise HTTPException(status_code=404, detail="No company to compare")
        other_company = ctx.company_for(other_ticker)
        return answer(fin.cmp(company, other_company, ctx.store(), errors.fetch), errors)

    @router.get("/company/{ticker}/dcf")
    def dcf(ticker: str) -> dict:
        """DCF calculator inputs (FCF 12 months, net debt, share count, price)."""
        company, errors = ctx.company_for(ticker), Errors()
        return answer(fin.dcf_inputs(company, errors.fetch), errors)

    return router
