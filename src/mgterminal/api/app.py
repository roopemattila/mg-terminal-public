"""FastAPI backend for the desktop app (docs/app/plan.md, phase 0).

The same Python core as the old Streamlit view: data fetches from the services layer,
valuation from analyze/valuation.py, formatting from ui/finance.py and the network graph
from ui/network.py. Listens on 127.0.0.1 only (see cli.py).

Routes are plain def functions, so FastAPI runs them in a thread pool;
the data fetch cache (services/cache.py) and the database (services/store.py) are
therefore thread-safe.
"""

from __future__ import annotations

import json

import os
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.cors import CORSMiddleware

from mgterminal.analyze.graph import RELATION_COLORS, build_graph, ego_network
from mgterminal.analyze.valuation import valuation
from mgterminal.api import routes_chain, routes_fin, routes_market
from mgterminal.api.context import ApiContext, Errors
from mgterminal.api.context import parallel as _parallel
from mgterminal.services import data as svc
from mgterminal.services.overview import events_row, quote_row
from mgterminal.services.store import LockedStore, get_api_store
from mgterminal.ui.finance import key_metrics
from mgterminal.ui.network import render_network
from mgterminal.ui.tradingview import tv_symbol

DEV_ORIGINS = ["http://localhost:5173"]
TOKEN_HEADER = "X-MGT-Token"
# By default all relationship types except subsidiaries (they drown the commercial network).
DEFAULT_TYPES = tuple(t for t in RELATION_COLORS if t != "subsidiary")


def warm_up(store_factory: Callable[[], LockedStore]) -> None:
    """Warm up the database and relationships in the background: the first network graph took ~5 s
    (reading the whole relationship table, investment rules and confirmed shares)."""
    try:
        db = store_factory()
        db.listed()
        db.relationships(min_confidence=0.3)
        svc.load_trusted(db)
        svc.revenue_map()
    except Exception:  # noqa: BLE001 - the request retries and shows the error
        pass


def create_app(token: str | None = None,
               store_factory: Callable[[], LockedStore] = get_api_store,
               *, warm: bool = False) -> FastAPI:
    """Build the app. token=None reads the environment variable MGT_API_TOKEN.

    warm=True warms up the database in a background thread at startup (cli.py).
    """
    token = token if token is not None else (os.getenv("MGT_API_TOKEN") or None)

    def require_token(x_mgt_token: str | None = Header(default=None)) -> None:
        if token and not (x_mgt_token and secrets.compare_digest(x_mgt_token, token)):
            raise HTTPException(status_code=401, detail=f"{TOKEN_HEADER} header missing or wrong")

    app = FastAPI(title="MG Terminal API", version="0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=DEV_ORIGINS,
        allow_methods=["GET"],
        allow_headers=[TOKEN_HEADER, "Content-Type"],
        expose_headers=["X-MGT-Errors"],
    )

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True}

    api = APIRouter(prefix="/api", dependencies=[Depends(require_token)])

    def store() -> LockedStore:
        try:
            return store_factory()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None

    def company_for(ticker: str) -> dict:
        wanted = ticker.upper()
        for company in store().listed():
            if company["ticker"].upper() == wanted:
                return company
        raise HTTPException(status_code=404, detail=f"Unknown ticker: {ticker}")

    def cik_of(company: dict) -> int | None:
        return int(company["cik"]) if company.get("cik") else None

    @api.get("/companies")
    def companies() -> list[dict]:
        rows = sorted(store().listed(), key=lambda c: c["ticker"].upper())
        return [{"ticker": c["ticker"], "name": c["name"], "cik": c["cik"], "id": c["id"]}
                for c in rows]

    @api.get("/alerts")
    def alerts(tickers: str = Query("", description="comma-separated tickers, at most 40")) -> dict:
        """Recent 8-Ks, insider purchases and newly read filings for watched companies."""
        from mgterminal.api.context import Errors
        from mgterminal.services.alerts import alerts_view

        errors = Errors()
        out = alerts_view(store(), [t for t in tickers.split(",") if t.strip()], errors)
        return {**out, "errors": errors.items}

    @api.get("/review/queue")
    def review_queue() -> dict:
        """Automatic reading queue (scripts/check_new_filings.py): counts by status."""
        from mgterminal.review import WORK_DIR

        path = WORK_DIR / "queue.json"
        items = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        counts: dict[str, int] = {}
        for item in items:
            counts[item.get("status", "?")] = counts.get(item.get("status", "?"), 0) + 1
        # Queue statuses are Finnish values persisted in data/reviewed/work/queue.json:
        # tallennettu = stored, luettava = to read, tarkistettava = to review.
        recent = [i for i in items if i.get("status") == "tallennettu"][-5:]
        return {"counts": counts, "pending": [i["ticker"] for i in items if i.get("status") == "luettava"],
                "review": [i["ticker"] for i in items if i.get("status") == "tarkistettava"],
                "recent": [i["ticker"] for i in recent]}

    @api.get("/quotes")
    def quotes(tickers: str = Query(..., description="comma-separated tickers, at most 40")) -> dict:
        """Watchlist: price, day change and market cap for several companies.

        Yahoo fetches 4 at a time (no bulk fetch: Yahoo rate-limits); prices are
        cached for 5 min, so a list refreshing every minute adds no load.
        """
        wanted = [t.strip().upper() for t in tickers.split(",") if t.strip()][:40]
        listed = {c["ticker"].upper(): c for c in store().listed()}
        errors = Errors()

        def one(ticker: str) -> dict:
            q = errors.fetch(svc.load_quote, ticker, what=f"Quote {ticker}", default={}) or {}
            price, prev = q.get("price"), q.get("previous_close")
            return {
                "ticker": ticker,
                "name": (listed.get(ticker) or {}).get("name", ""),
                "known": ticker in listed,
                "price": price,
                "change": price / prev - 1 if price and prev else None,
                "market_cap": q.get("market_cap"),
            }

        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(one, wanted))
        return {"rows": rows, "errors": errors.items}

    @api.get("/company/{ticker}/header")
    def header(ticker: str) -> dict:
        company = company_for(ticker)
        cik, errors = cik_of(company), Errors()

        def sec() -> tuple[list, dict, dict]:
            if not cik:
                return [], {}, {}
            fin = errors.fetch(svc.load_financials, cik, what="Financials", default=[]) or []
            ttm = errors.fetch(svc.load_ttm, cik, what="TTM", default={}) or {}
            profile = errors.fetch(svc.load_profile, cik, what="Profile", default={}) or {}
            return fin, ttm, profile

        (fin, ttm, profile), quote = _parallel(
            sec, lambda: errors.fetch(svc.load_quote, company["ticker"], what="Quote", default=None))
        val = valuation(fin, quote, ttm)
        exchanges = profile.get("exchanges") or []
        return {
            "ticker": company["ticker"],
            "name": company["name"],
            "exchange": ", ".join(exchanges) or None,
            "sic_description": profile.get("sic_description") or None,
            "fiscal_year": val.get("fiscal_year"),
            "tv_symbol": tv_symbol(company["ticker"], exchanges),
            "quote": quote_row(val),
            "errors": errors.items,
        }

    @api.get("/company/{ticker}/metrics")
    def metrics(ticker: str) -> dict:
        company = company_for(ticker)
        cik, t, errors = cik_of(company), company["ticker"], Errors()
        fin, quote, cal, divs, analysts = _parallel(
            lambda: (errors.fetch(svc.load_financials, cik, what="Financials", default=[]) or [])
            if cik else [],
            lambda: errors.fetch(svc.load_quote, t, what="Quote", default=None),
            lambda: errors.fetch(svc.load_calendar, t, what="Earnings calendar", default={}) or {},
            lambda: errors.fetch(svc.load_dividends, t, what="Osingot", default=[]) or [],
            lambda: errors.fetch(svc.load_analysts, t, what="Analysts", default={}) or {},
        )
        # Price and price target from the same valuation calculation as the old Streamlit view.
        price = valuation(fin, quote).get("price")
        return {
            "metrics": [{"label": label, "text": text, "delta": delta}
                        for label, text, delta in key_metrics(fin)],
            "events": [{"label": e["label"], "text": e["text"], "delta": e["delta"]}
                       for e in events_row(cal, divs, analysts, price)],
            "errors": errors.items,
        }

    @api.get("/company/{ticker}/news")
    def news(ticker: str, response: Response) -> list[dict]:
        company, errors = company_for(ticker), Errors()
        items = errors.fetch(svc.load_news, company["ticker"], what="News", default=[]) or []
        if errors.items:
            response.headers["X-MGT-Errors"] = "; ".join(errors.items)[:500]
        return [{"title": n["title"], "url": n["url"], "publisher": n["publisher"],
                 "published": n["published"]} for n in items]

    @api.get("/company/{ticker}/filings")
    def filings(ticker: str, response: Response) -> list[dict]:
        company, errors = company_for(ticker), Errors()
        cik = cik_of(company)
        items = (errors.fetch(svc.load_events, cik, what="Filings", default=[]) or []) if cik else []
        if errors.items:
            response.headers["X-MGT-Errors"] = "; ".join(errors.items)[:500]
        return [{"date": e["date"], "form": e["form"], "labels": list(e["labels"]),
                 "important": bool(e["important"]), "url": e["url"]} for e in items]

    @api.get("/company/{ticker}/network")
    def network(
        ticker: str,
        radius: int = Query(1, ge=1, le=3),
        min_confidence: float = Query(0.3, ge=0.0, le=1.0),
        types: str | None = Query(None, description="comma-separated; default all except subsidiary"),
        radial: bool = Query(True, description="only the selected company's own relationships"),
        group_by_type: bool = Query(True, description="group by relationship type"),
    ) -> dict:
        company = company_for(ticker)
        wanted = DEFAULT_TYPES if types is None else tuple(
            t.strip() for t in types.split(",") if t.strip())
        db = store()
        # The same chain as the old ui/views/splc.py view_splc.
        raw_rows = [r for r in db.relationships(min_confidence=min_confidence) if r["type"] in wanted]
        rows = svc.checked_shares(raw_rows, svc.load_trusted(db))
        graph = build_graph(rows)
        company_id = company["id"]
        if company_id not in graph:
            return {"html": None, "nodes": 0, "direct": 0}
        subgraph = ego_network(graph, company_id, radius=radius, radial=radial)
        direct = len(list(graph.to_undirected(as_view=True).neighbors(company_id)))
        html = render_network(subgraph, company_id, group_by_type=group_by_type,
                              revenue=svc.latest_revenue(svc.revenue_map()), fill=True)
        return {"html": html, "nodes": subgraph.number_of_nodes(), "direct": direct}

    ctx = ApiContext(store=store, company_for=company_for, cik_of=cik_of)
    for group in (routes_fin, routes_chain, routes_market):
        api.include_router(group.build(ctx))
    app.include_router(api)
    if warm:
        threading.Thread(target=warm_up, args=(store_factory,), daemon=True,
                         name="mgt-warm-up").start()
    return app
