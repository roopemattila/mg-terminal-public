"""Tests for the FastAPI backend (docs/app/plan.md, phase 0).

The database is read from the real snapshot as in the view; if there is no database,
the tests that need it are skipped. External sources (Yahoo, SEC) are
replaced with canned responses, so the tests make no network requests.
"""

from __future__ import annotations

import threading
from datetime import date, timedelta
import time

import pytest
from fastapi.testclient import TestClient

from mgterminal.api.app import create_app
from mgterminal.config import get_config
from mgterminal.services import data as svc
from mgterminal.services.cache import ttl_cache

CACHED = [svc.load_financials, svc.load_ttm, svc.load_quarterly, svc.load_profile, svc.load_events,
          svc.load_quote, svc.load_news, svc.load_dividends, svc.load_calendar, svc.load_analysts,
          svc.load_earnings_history, svc.revenue_map, svc.load_trusted]

QUOTE = {"price": 180.0, "previous_close": 175.0, "market_cap": 4.4e12, "shares": 2.44e10,
         "currency": "USD"}
NEWS = [{"title": "NVIDIA headline", "publisher": "Reuters", "url": "https://example.com/a",
         "published": 1760000000, "tickers": ["NVDA"]}]
EVENTS = [{"date": "2026-08-27", "form": "8-K", "items": ["2.02"], "labels": ["Earnings release"],
           "important": True, "url": "https://www.sec.gov/Archives/x.htm"}]
# Relative to today so the next earnings date is always in the future.
EARNINGS_DATE = (date.today() + timedelta(days=30)).isoformat()
CALENDAR = {"earnings_date": EARNINGS_DATE, "ex_dividend_date": None, "dividend_date": None,
            "eps_estimate": 1.25, "revenue_estimate": None}
DIVIDENDS = [{"date": "2025-12-04", "amount": 0.01}, {"date": "2026-03-11", "amount": 0.01},
             {"date": "2026-06-11", "amount": 0.01}, {"date": "2026-09-11", "amount": 0.01}]
ANALYSTS = {"target_mean": 220.0, "recommendations": {"strongBuy": 10, "buy": 40, "hold": 5,
                                                      "sell": 1, "strongSell": 0}}
PROFILE = {"sic_description": "Semiconductors & Related Devices", "exchanges": ["Nasdaq"]}


@pytest.fixture(autouse=True)
def fake_sources(monkeypatch):
    """All network fetches are replaced; caches are emptied before and after."""
    def fail(*_a, **_k):
        raise AssertionError("the test attempted a network request")

    monkeypatch.setattr(svc, "fetch_quote", lambda t: dict(QUOTE))
    monkeypatch.setattr(svc, "company_news", lambda t, count=10: list(NEWS))
    monkeypatch.setattr(svc, "recent_events", lambda cik, limit=12: list(EVENTS))
    monkeypatch.setattr(svc, "calendar", lambda t: dict(CALENDAR))
    monkeypatch.setattr(svc, "dividends", lambda t: list(DIVIDENDS))
    monkeypatch.setattr(svc, "analyst_view", lambda t: dict(ANALYSTS))
    monkeypatch.setattr(svc, "company_profile", lambda cik: dict(PROFILE))
    monkeypatch.setattr(svc, "earnings_history", fail)
    # Prebuilt data (data/derived) is local; live SEC only if it is missing.
    monkeypatch.setattr(svc, "annual_financials", lambda cik: [])
    monkeypatch.setattr(svc, "ttm_financials", lambda cik: {})
    monkeypatch.setattr(svc, "quarterly_financials", lambda cik: [])
    for f in CACHED:
        f.clear()
    yield
    for f in CACHED:
        f.clear()


@pytest.fixture(scope="module")
def real_store():
    if not get_config().db_path.exists():
        pytest.skip("no real database (data/mgterminal.duckdb)")
    from mgterminal.services.store import get_api_store

    return get_api_store()


@pytest.fixture
def client(real_store):
    return TestClient(create_app(token="", store_factory=lambda: real_store))


# --- Without the database ---------------------------------------------------------------

def _no_store():
    raise AssertionError("the database should not have been opened")


def test_health_needs_no_token():
    with TestClient(create_app(token="secret", store_factory=_no_store)) as c:
        assert c.get("/api/health").json() == {"ok": True}


def test_token_is_required_when_set():
    with TestClient(create_app(token="secret", store_factory=_no_store)) as c:
        assert c.get("/api/companies").status_code == 401
        assert c.get("/api/companies", headers={"X-MGT-Token": "wrong"}).status_code == 401


def test_cors_allows_vite_dev_server():
    with TestClient(create_app(token="secret", store_factory=_no_store)) as c:
        r = c.options("/api/companies", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-MGT-Token"})
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


# --- Real snapshot -----------------------------------------------------------

def test_correct_token_passes(real_store):
    with TestClient(create_app(token="secret", store_factory=lambda: real_store)) as c:
        assert c.get("/api/companies", headers={"X-MGT-Token": "secret"}).status_code == 200


def test_token_not_required_when_unset(client):
    assert client.get("/api/companies").status_code == 200


def test_companies_lists_listed_by_ticker(client):
    rows = client.get("/api/companies").json()
    tickers = [r["ticker"] for r in rows]
    assert "NVDA" in tickers
    assert tickers == sorted(tickers, key=str.upper)
    nvda = next(r for r in rows if r["ticker"] == "NVDA")
    assert set(nvda) == {"ticker", "name", "cik", "id"}


def test_unknown_ticker_is_404(client):
    for path in ("header", "metrics", "news", "filings", "network"):
        r = client.get(f"/api/company/NOSUCH123/{path}")
        assert r.status_code == 404, path
        assert "detail" in r.json()


def test_header_for_nvda(client):
    data = client.get("/api/company/nvda/header").json()
    assert data["ticker"] == "NVDA"
    assert data["tv_symbol"] == "NASDAQ:NVDA"
    assert data["exchange"] == "Nasdaq"
    assert data["sic_description"] == PROFILE["sic_description"]
    assert data["errors"] == []
    quote = {q["key"]: q for q in data["quote"]}
    assert list(quote) == ["price", "day_change", "market_cap", "pe", "ev_sales", "fcf_yield"]
    assert quote["price"]["value"] == 180.0 and quote["price"]["text"] == "$180.00"
    assert quote["day_change"]["text"].startswith("+")
    assert quote["market_cap"]["text"] == "4.40T"
    assert quote["pe"]["label"] in ("P/E (TTM)", "P/E (FY)")


def test_header_survives_quote_failure(client, monkeypatch):
    def boom(_t):
        raise RuntimeError("Yahoo down")

    monkeypatch.setattr(svc, "fetch_quote", boom)
    data = client.get("/api/company/NVDA/header").json()
    price = next(q for q in data["quote"] if q["key"] == "price")
    assert price["value"] is None and price["text"] == "–"
    assert data["errors"] and data["errors"][0].startswith("Quote:")


def test_metrics_for_nvda(client):
    data = client.get("/api/company/NVDA/metrics").json()
    assert data["errors"] == []
    assert data["metrics"] and data["metrics"][0]["label"] == "Revenue"
    assert all(set(m) == {"label", "text", "delta"} for m in data["metrics"] + data["events"])
    events = {e["label"]: e for e in data["events"]}
    assert list(events) == ["Next earnings", "Dividend yield", "Price target (mean)",
                            "Analysts"]
    assert events["Next earnings"]["text"] == EARNINGS_DATE
    assert events["Next earnings"]["delta"] == "EPS estimate 1.25"
    assert events["Price target (mean)"]["text"] == "$220.00"
    assert events["Analysts"]["text"] == "50 buy · 5 hold · 1 sell"


def test_news_and_filings(client):
    news = client.get("/api/company/NVDA/news").json()
    assert news == [{"title": "NVIDIA headline", "url": "https://example.com/a",
                     "publisher": "Reuters", "published": 1760000000}]
    filings = client.get("/api/company/NVDA/filings").json()
    assert filings == [{"date": "2026-08-27", "form": "8-K", "labels": ["Earnings release"],
                        "important": True, "url": "https://www.sec.gov/Archives/x.htm"}]


def test_news_failure_is_empty_list_not_500(client, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("429")

    monkeypatch.setattr(svc, "company_news", boom)
    r = client.get("/api/company/NVDA/news")
    assert r.status_code == 200 and r.json() == []
    assert r.headers["X-MGT-Errors"].startswith("News:")


def test_network_for_nvda(client):
    data = client.get("/api/company/NVDA/network").json()
    assert data["html"] and "<html" in data["html"].lower()
    assert data["nodes"] > 1 and data["direct"] >= 1
    # Subsidiaries included only on request: the network grows.
    with_subs = client.get("/api/company/NVDA/network",
                           params={"types": "supplier,customer,competitor,subsidiary"}).json()
    assert with_subs["direct"] >= 1
    only_unknown = client.get("/api/company/NVDA/network", params={"types": "nosuch"}).json()
    assert only_unknown == {"html": None, "nodes": 0, "direct": 0}


# --- TTL cache -------------------------------------------------------------

def test_ttl_cache_expires_and_does_not_store_errors(monkeypatch):
    import types

    from mgterminal.services import cache as cache_mod

    clock = [1000.0]  # own clock: the Windows timer resolution made the test flaky
    monkeypatch.setattr(cache_mod, "time", types.SimpleNamespace(monotonic=lambda: clock[0]))
    calls = []

    @ttl_cache(10)
    def f(x):
        calls.append(x)
        if x < 0:
            raise ValueError
        return x * 2

    assert f(2) == 4 and f(2) == 4 and calls == [2]
    clock[0] += 11
    assert f(2) == 4 and calls == [2, 2]
    for _ in range(2):
        with pytest.raises(ValueError):
            f(-1)
    assert calls.count(-1) == 2
    assert f.uncached(3) == 6


def test_ttl_cache_single_flight():
    calls = []
    gate = threading.Event()

    @ttl_cache(60)
    def slow(x):
        calls.append(x)
        gate.wait(1)
        return x

    threads = [threading.Thread(target=slow, args=(1,)) for _ in range(5)]
    for t in threads:
        t.start()
    time.sleep(0.05)
    gate.set()
    for t in threads:
        t.join()
    assert calls == [1]


def test_quotes_watchlist(client, monkeypatch):
    """Watchlist: prices and day change for several tickers, unknown ones flagged."""
    from mgterminal.services import data as svc

    monkeypatch.setattr(svc, "load_quote", lambda t: {"price": 110.0, "previous_close": 100.0,
                                                       "market_cap": 1e12})
    res = client.get("/api/quotes", params={"tickers": "nvda, XXXX"})
    assert res.status_code == 200
    rows = {r["ticker"]: r for r in res.json()["rows"]}
    assert rows["NVDA"]["known"] and abs(rows["NVDA"]["change"] - 0.1) < 1e-9
    assert rows["XXXX"]["known"] is False
