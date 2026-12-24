"""Phase 1: Supply chains: network (JSON), disruption simulation, themes, critical suppliers, customer concentration.

Routes are added to the router returned by build(). The /api prefix and the
token check come from api/app.py. The logic lives in services/chain.py.
"""

from __future__ import annotations

from fastapi import APIRouter, Query

from mgterminal.api.context import ApiContext, Errors
from mgterminal.services import chain as chain_svc


def build(ctx: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/company/{ticker}/graph")
    def graph(
        ticker: str,
        radius: int = Query(1, ge=1, le=3),
        min_confidence: float = Query(0.3, ge=0.0, le=1.0),
        types: str | None = Query(None, description="comma-separated; default all except subsidiary"),
        radial: bool = Query(True, description="only the selected company's own relationships"),
        group_by_type: bool = Query(True, description="group by relationship type"),
    ) -> dict:
        company = ctx.company_for(ticker)
        return chain_svc.graph_view(ctx.store(), company, radius=radius,
                                    min_confidence=min_confidence,
                                    types=chain_svc.parse_types(types), radial=radial,
                                    group_by_type=group_by_type)

    @router.get("/company/{ticker}/shock")
    def shock(
        ticker: str,
        origin: str | None = Query(None, description="id of the company that stops; default the selected company"),
        depth: int = Query(2, ge=1, le=2),
    ) -> dict:
        company = ctx.company_for(ticker)
        return chain_svc.shock_view(ctx.store(), company, origin=origin, depth=depth)

    @router.get("/company/{ticker}/season")
    def season(ticker: str) -> dict:
        company, errors = ctx.company_for(ticker), Errors()
        out = chain_svc.season_view(ctx.store(), company, errors)
        return {"ticker": company["ticker"], **out, "errors": errors.items}

    @router.get("/company/{ticker}/chainev")
    def chainev(ticker: str, days: int = Query(90, ge=7, le=365)) -> dict:
        company, errors = ctx.company_for(ticker), Errors()
        out = chain_svc.chain_events_view(ctx.store(), company, errors, days=days)
        return {**out, "errors": errors.items}

    @router.get("/company/{ticker}/changes")
    def changes(ticker: str) -> dict:
        """New and dropped counterparties compared with the previous 10-K."""
        return chain_svc.changes_view(ctx.store(), ctx.company_for(ticker))

    @router.get("/market/themes")
    def themes() -> dict:
        errors = Errors()
        return {"themes": chain_svc.theme_list(errors), "errors": errors.items}

    @router.get("/market/theme")
    def theme(
        name: str | None = Query(None, description="theme name; default the first"),
        competitors: bool | None = Query(None, description="show competitor links; default if fewer than 3 commercial"),
    ) -> dict:
        errors = Errors()
        out = chain_svc.theme_view(ctx.store(), name, errors, competitors=competitors)
        return {"theme": out, "errors": errors.items}

    @router.get("/market/crit")
    def crit(limit: int = Query(150, ge=1, le=1000)) -> dict:
        return chain_svc.critical_view(ctx.store(), limit=limit)

    @router.get("/market/conc")
    def conc() -> dict:
        out = chain_svc.concentration_view()
        if out is None:
            return {"rows": [], "summary": None,
                    "note": "Customer shares have not been extracted. Run: python scripts/build_concentration.py"}
        return out

    return router
