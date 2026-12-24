"""Tests for the market panel backend (phase 1, group C).

Market data (data/derived) and prices are replaced with a small made-up
dataset, so the tests do not depend on built data and make no
network requests. Company routes use the real snapshot (skipped if
there is no database).
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from mgterminal.api.app import create_app
from mgterminal.config import get_config
from mgterminal.services import market as mkt

TODAY = date.today()

PROFILES = pd.DataFrame([
    # cik, ticker, name, gics_sector, in_sp500, shares_yahoo
    {"cik": 1, "ticker": "AAA", "name": "Alpha", "gics_sector": "Information Technology",
     "in_sp500": True, "shares_yahoo": 1e9},
    {"cik": 2, "ticker": "BBB", "name": "Beta", "gics_sector": "Information Technology",
     "in_sp500": True, "shares_yahoo": 2e9},
    {"cik": 3, "ticker": "CCC", "name": "Gamma", "gics_sector": "Energy",
     "in_sp500": True, "shares_yahoo": 5e8},
    {"cik": 4, "ticker": "DDD", "name": "Delta", "gics_sector": None,
     "in_sp500": False, "shares_yahoo": None},   # share count missing: no live fetch
]).assign(gics_sub_industry=None, sic=None, sic_description=None, owner_org="08 Office")

ANNUAL = pd.DataFrame([
    {"cik": c, "fiscal_year": 2025, "revenue": r, "revenue_growth": g, "gross_margin": 0.5,
     "operating_margin": m, "net_margin": 0.1}
    for c, r, g, m in [(1, 50e9, 0.30, 0.40), (2, 80e9, 0.05, 0.15), (3, 20e9, -0.10, 0.08),
                       (4, 1e9, 0.0, 0.0)]
])
TTM = pd.DataFrame([
    {"cik": c, "basis": "ttm", "revenue": r, "net_income": ni, "free_cash_flow": f, "cash": 1e9,
     "long_term_debt": 2e9, "shares": None}
    for c, r, ni, f in [(1, 50e9, 10e9, 8e9), (2, 80e9, 4e9, 3e9), (3, 20e9, -1e9, 1e9),
                        (4, 1e9, 1e8, 1e8)]
])
CLOSE = pd.DataFrame({"AAA": [100.0, 110.0], "BBB": [50.0, 49.0], "CCC": [20.0, 20.4],
                      "DDD": [10.0, 10.0]},
                     index=pd.to_datetime([TODAY - timedelta(days=1), TODAY]))

SUMMARY_CHAIN = pd.DataFrame([
    {"signal": "chain_surprise", "group": g, "horizon": h, "n": 500, "mean": mean,
     "median": 0.0, "hit_rate": 0.52, "t_stat": t}
    for h in (5, 21, 63)
    for g, mean, t in [("all", 0.0035, 2.3), ("Q1", -0.001, -0.3), ("Q5", 0.004, 1.1),
                       ("Q5-Q1 spread", 0.005, 1.5), ("all signed", 0.02, 6.0)]
])
SUMMARY_PE = pd.DataFrame([
    {"signal": "pe_z", "group": g, "horizon": 21, "n": 4000, "mean": -0.003, "median": 0.0,
     "hit_rate": 0.46, "t_stat": -2.5} for g in ("Q1", "Q5")
])
CHAIN_EVENTS = pd.DataFrame([
    {"ticker": "NVDA", "date": (TODAY - timedelta(days=10)).isoformat(), "value": 7.6, "direction": 1},
    {"ticker": "NVDA", "date": (TODAY - timedelta(days=200)).isoformat(), "value": 1.0, "direction": -1},
    {"ticker": "AAPL", "date": TODAY.isoformat(), "value": 2.0, "direction": 1},
])
EARNINGS = pd.DataFrame([
    {"ticker": "AAA", "when": f"{(TODAY + timedelta(days=3)).isoformat()}T16:30:00-04:00",
     "eps_estimate": 1.2, "eps_actual": None},
    {"ticker": "BBB", "when": f"{(TODAY + timedelta(days=40)).isoformat()}T08:00:00-04:00",
     "eps_estimate": 0.5, "eps_actual": None},
    {"ticker": "CCC", "when": f"{(TODAY - timedelta(days=5)).isoformat()}T08:00:00-04:00",
     "eps_estimate": 0.5, "eps_actual": 0.6},   # realized: not an upcoming event
])

TABLES = {"profiles": PROFILES, "annual": ANNUAL, "ttm": TTM, "backtest_chain": SUMMARY_CHAIN,
          "backtest_pe": SUMMARY_PE, "backtest_chain_events": CHAIN_EVENTS}


@pytest.fixture(autouse=True)
def fake_market(monkeypatch):
    calls: list[bool] = []

    def closes(tickers, *, force=False, **_k):
        calls.append(force)
        return CLOSE, 1_760_000_000.0

    def no_network(*_a, **_k):
        raise AssertionError("the test attempted a network request")

    monkeypatch.setattr(mkt, "load_table", lambda name: TABLES.get(name, pd.DataFrame()))
    monkeypatch.setattr(mkt, "recent_closes", closes)
    monkeypatch.setattr(mkt, "prices_stamp", lambda: None)
    monkeypatch.setattr(mkt, "load_earnings", lambda: EARNINGS)
    monkeypatch.setattr(mkt, "company_catalysts", no_network)
    for f in (mkt.load_universe, mkt.load_catalyst_earnings, mkt.load_company_catalysts):
        f.clear()
    yield calls
    for f in (mkt.load_universe, mkt.load_catalyst_earnings, mkt.load_company_catalysts):
        f.clear()


@pytest.fixture
def market_client():
    """Market routes do not need the database."""
    def no_store():
        raise AssertionError("a market route must not open the database")

    return TestClient(create_app(token="", store_factory=no_store))


@pytest.fixture(scope="module")
def real_store():
    if not get_config().db_path.exists():
        pytest.skip("no real database (data/mgterminal.duckdb)")
    from mgterminal.services.store import get_api_store

    return get_api_store()


@pytest.fixture
def client(real_store):
    return TestClient(create_app(token="", store_factory=lambda: real_store))


# --- Market map -------------------------------------------------------------

def test_market_overview(market_client, fake_market):
    body = market_client.get("/api/market/market").json()
    assert body["available"] and body["errors"] == []
    assert fake_market == [False]               # disk cache, no forced fetch
    s = body["summary"]
    assert s["companies"] == 3 and s["advancers"] == 2 and s["decliners"] == 1
    # Cap-weighted: AAA 110B +10%, BBB 98B -2%, CCC 10.2B +2%
    expected = (0.10 * 110e9 - 0.02 * 98e9 + 0.02 * 10.2e9) / (110e9 + 98e9 + 10.2e9)
    assert s["index_change"] == pytest.approx(expected)
    tech = body["treemap"][0]
    assert tech["name"] == "Information Technology"
    assert [c["ticker"] for c in tech["children"]] == ["AAA", "BBB"]   # largest first
    assert tech["value"] == pytest.approx(208e9)
    assert body["gainers"][0]["ticker"] == "AAA" and body["losers"][0]["ticker"] == "BBB"
    assert body["sectors"][0]["best"] == "AAA" and body["sectors"][0]["worst"] == "BBB"
    assert body["prices"]["stamp"] == 1_760_000_000.0 and "Prices fetched" in body["prices"]["text"]
    assert body["missing_shares"] == 1          # DDD: no share count, not fetched live


def test_market_force_refresh_is_one_batch(market_client, fake_market):
    market_client.get("/api/market/market")
    body = market_client.get("/api/market/market", params={"force": 1}).json()
    assert body["refreshed"] is True
    assert fake_market.count(True) == 1         # one forced batch fetch


def test_market_force_skipped_when_fresh(market_client, fake_market, monkeypatch):
    import time

    monkeypatch.setattr(mkt, "prices_stamp", lambda: time.time() - 10)
    body = market_client.get("/api/market/market", params={"force": 1}).json()
    assert body["refreshed"] is False and True not in fake_market


def test_market_without_data(market_client, monkeypatch):
    monkeypatch.setattr(mkt, "load_table", lambda name: pd.DataFrame())
    body = market_client.get("/api/market/market").json()
    assert body["available"] is False and body["treemap"] == []


# --- Screening --------------------------------------------------------------------

def test_screen_defaults(market_client):
    body = market_client.get("/api/market/screen").json()
    assert body["total"] == 4 and body["count"] == 3            # S&P 500 only
    assert [r["ticker"] for r in body["rows"]] == ["AAA", "BBB", "CCC"]
    assert {f["key"] for f in body["fields"]} == set(mkt.SCREEN_FIELDS)
    assert "Energy" in body["sectors"]
    row = body["rows"][0]
    assert row["market_cap"] == pytest.approx(110e9)
    assert row["pe"] == pytest.approx(11.0)
    assert body["rows"][2]["pe"] is None                       # loss-making: no P/E


def test_screen_filters_in_user_units(market_client):
    # Market cap at least 100B, growth at least 10%
    body = market_client.get("/api/market/screen",
                             params={"market_cap": 100, "revenue_growth": 10}).json()
    assert [r["ticker"] for r in body["rows"]] == ["AAA"]
    body = market_client.get("/api/market/screen", params={"sectors": "Energy"}).json()
    assert [r["ticker"] for r in body["rows"]] == ["CCC"]
    body = market_client.get("/api/market/screen", params={"sp500_only": False}).json()
    assert body["count"] == 4


# --- Calendar -------------------------------------------------------------------

def test_calendar(market_client):
    body = market_client.get("/api/market/calendar", params={"days": 14}).json()
    assert body["earnings_available"]
    tickers = [e["ticker"] for e in body["events"] if e["type"] == "earnings"]
    assert tickers == ["AAA"]                                   # BBB outside the period
    # Not events[0]: options expiration can fall before earnings (depends on the day).
    first = next(e for e in body["events"] if e["type"] == "earnings")
    assert first["hot"] and first["name"] == "Alpha" and first["type_label"] == "Earnings"
    assert body["counts"]["earnings"] == 1
    long = market_client.get("/api/market/calendar", params={"days": 60}).json()
    assert {e["ticker"] for e in long["events"] if e["type"] == "earnings"} == {"AAA", "BBB"}
    assert long["counts"]["market"] >= 1                        # options expiration every month


def test_calendar_rejects_other_periods(market_client):
    assert market_client.get("/api/market/calendar", params={"days": 9}).status_code == 422


# --- Signaalit -------------------------------------------------------------------

def test_signals_summary(market_client):
    body = market_client.get("/api/market/signals", params={"horizon": 21}).json()
    assert body["available"] and body["note"] and body["intro"]
    names = [s["name"] for s in body["sections"]]
    assert names == ["backtest_chain", "backtest_pe"]          # missing files are skipped
    chain = body["sections"][0]
    assert chain["conclusion"].startswith("A weak warning sign")
    sig = chain["signals"][0]
    # Headline: the quintile spread before the "all" row, not the "signed" row.
    assert sig["label"] == "Chain EPS surprise" and sig["group"] == "Q5-Q1 spread"
    assert sig["verdict"] == "not significant"
    # Chart groups without signed/spread rows.
    assert [g["group"] for g in sig["groups"]] == ["all", "Q1", "Q5"]


def test_signals_rejects_other_horizon(market_client):
    assert market_client.get("/api/market/signals", params={"horizon": 10}).status_code == 422


def test_t_label():
    assert mkt.t_label(3.1, 100) == "strong"
    assert mkt.t_label(-2.1, 100) == "significant"
    assert mkt.t_label(1.0, 100) == "not significant"
    assert mkt.t_label(5.0, 10) == "too little data"
    assert mkt.t_label(None, 10) == "–"


# --- Company routes (real database) -----------------------------------------------------

def test_company_signals(client):
    body = client.get("/api/company/nvda/signals").json()
    assert body["ticker"] == "NVDA"
    assert [r["value"] for r in body["rows"]] == [7.6]         # 200 days old not included
    assert body["rows"][0]["direction"] == "positive"
    assert body["rows"][0]["signal"] == "Chain earnings season"


def test_company_events(client, monkeypatch):
    own = [{"date": (TODAY + timedelta(days=20)).isoformat(), "ticker": "NVDA", "type": "earnings",
            "label": "Earnings release", "detail": "EPS estimate 1.25", "source": "Yahoo",
            "certainty": "estimate"},
           {"date": (TODAY + timedelta(days=50)).isoformat(), "ticker": "NVDA",
            "type": "annual_meeting", "label": "Annual meeting", "detail": "", "source": "DEF 14A",
            "certainty": "confirmed"}]
    seen = []
    monkeypatch.setattr(mkt, "company_catalysts",
                        lambda t, cik, **k: seen.append((t, cik, k["horizon_days"])) or list(own))
    body = client.get("/api/company/NVDA/events").json()
    assert seen and seen[0][0] == "NVDA" and seen[0][2] == 120
    types = [e["type"] for e in body["events"]]
    assert "earnings" in types and "annual_meeting" in types and "options" in types
    dates = [e["date"] for e in body["events"]]
    assert dates == sorted(dates)
    hot = {e["type"]: e["hot"] for e in body["events"]}
    assert hot["earnings"] is True and hot["annual_meeting"] is False
    assert body["errors"] == []


def test_company_events_source_error(client, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("SEC did not respond")

    monkeypatch.setattr(mkt, "company_catalysts", boom)
    body = client.get("/api/company/NVDA/events").json()
    assert body["errors"] and "Catalysts" in body["errors"][0]
    assert all(e["type"] != "earnings" for e in body["events"])


def test_company_unknown(client):
    assert client.get("/api/company/NOPE/events").status_code == 404
    assert client.get("/api/company/NOPE/signals").status_code == 404
