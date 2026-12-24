"""API of the company figure panels (phase 1, group A): /api/company/{ticker}/fa ... /dcf.

The database is read from the real snapshot; if there is none, the tests that need it
are skipped. External sources (Yahoo, SEC) are replaced with canned
responses: the test makes no network requests.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from mgterminal.api.app import create_app
from mgterminal.config import get_config
from mgterminal.services import data as svc
from mgterminal.services import fin
from mgterminal.ui.finance import TABLE_ROWS, dcf_value

SVC_CACHED = [svc.load_financials, svc.load_ttm, svc.load_quarterly, svc.load_profile, svc.load_events,
              svc.load_quote, svc.load_news, svc.load_dividends, svc.load_calendar, svc.load_analysts,
              svc.load_earnings_history, svc.revenue_map, svc.load_trusted]
FIN_CACHED = [fin.load_prices, fin.load_daily, fin.load_history_batch, fin.load_quarterly_long,
              fin.load_segments, fin.load_insiders, fin.load_supplier_index]

QUOTE = {"price": 180.0, "previous_close": 175.0, "market_cap": 4.4e12, "shares": 2.44e10,
         "currency": "USD"}
DIVIDENDS = [{"date": "2024-03-05", "amount": 0.004}, {"date": "2025-03-05", "amount": 0.01},
             {"date": "2025-06-05", "amount": 0.01}, {"date": "2026-09-11", "amount": 0.25}]
# Eight releases: half after the close (reaction on the next day).
EARNINGS = [{"when": f"{d}T16:20:00-04:00" if i % 2 else f"{d}T08:00:00-04:00",
             "eps_estimate": 1.0, "eps_actual": 1.1, "surprise_pct": 10.0}
            for i, d in enumerate(["2024-11-20", "2025-02-26", "2025-05-28", "2025-08-27",
                                   "2025-11-19", "2026-02-25", "2026-05-20", "2026-08-26"])]
SEGMENTS = {"fiscal_end": "2026-01-25", "total_revenue": 200e9,
            "segment": [{"label": "Compute", "revenue": 180e9, "previous": 110e9, "share": 0.9,
                         "growth": 0.64, "operating_income": 120e9},
                        {"label": "Graphics", "revenue": 20e9, "previous": 14e9, "share": 0.1,
                         "growth": 0.43, "operating_income": None}],
            "product": [], "geography": []}
TRADES = [
    {"date": "2026-09-02", "owner": "HUANG JEN HSUN", "role": "CEO", "code": "S", "label": "Open-market sale",
     "shares": 1000.0, "price": 180.0, "value": 180000.0, "acquired": False, "shares_after": 5e8,
     "plan_10b5_1": True, "url": "https://www.sec.gov/x.xml"},
    {"date": "2026-08-15", "owner": "STEVENS MARK", "role": "Director", "code": "P",
     "label": "Open-market purchase", "shares": 100.0, "price": 170.0, "value": 17000.0, "acquired": True,
     "shares_after": 1e6, "plan_10b5_1": False, "url": "https://www.sec.gov/y.xml"},
    {"date": "2026-08-01", "owner": "KRESS COLETTE", "role": "CFO", "code": "M", "label": "Option exercise",
     "shares": 500.0, "price": None, "value": None, "acquired": True, "shares_after": 2e6,
     "plan_10b5_1": False, "url": "https://www.sec.gov/z.xml"},
]


def _days(n: int = 600) -> pd.DatetimeIndex:
    return pd.bdate_range(end="2026-10-09", periods=n)


def _close(tickers, n: int = 600) -> pd.DataFrame:
    """Random walk, seeded by ticker: deterministic."""
    days = _days(n)
    out = {}
    for t in tickers:
        rng = np.random.default_rng(sum(map(ord, t)))
        out[t] = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, len(days))))
    return pd.DataFrame(out, index=days)


def _ohlc(ticker: str, period: str = "1 v") -> pd.DataFrame:
    close = _close([ticker], 250)[ticker]
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close, "Volume": 1.0})


QUARTERS = [{"period_end": d.strftime("%Y-%m-%d"), "net_income": 20e9 + i * 1e9}
            for i, d in enumerate(pd.date_range(end="2026-07-31", periods=28, freq="QE"))]


@pytest.fixture(autouse=True)
def fake_sources(monkeypatch):
    def fail(*_a, **_k):
        raise AssertionError("the test attempted a network request")

    monkeypatch.setattr(svc, "fetch_quote", lambda t: dict(QUOTE))
    monkeypatch.setattr(svc, "company_news", fail)
    monkeypatch.setattr(svc, "recent_events", fail)
    monkeypatch.setattr(svc, "calendar", fail)
    monkeypatch.setattr(svc, "dividends", lambda t: list(DIVIDENDS))
    monkeypatch.setattr(svc, "analyst_view", fail)
    monkeypatch.setattr(svc, "company_profile", lambda cik: {"sic": "3674"})
    monkeypatch.setattr(svc, "earnings_history", lambda t: [dict(e) for e in EARNINGS])
    monkeypatch.setattr(svc, "annual_financials", lambda cik: [])
    monkeypatch.setattr(svc, "ttm_financials", lambda cik: {})
    monkeypatch.setattr(svc, "quarterly_financials", lambda cik: [])
    monkeypatch.setattr(fin, "price_history", lambda t, period: _ohlc(t, period))
    monkeypatch.setattr(fin, "daily_history",
                        lambda t, period="5y": pd.DataFrame({"Close": _close([t], 1250)[t]}))
    monkeypatch.setattr(fin, "history_batch", lambda tickers, period="5y": _close(tickers))
    monkeypatch.setattr(fin, "quarterly_financials", lambda cik, quarters=28: list(QUARTERS))
    monkeypatch.setattr(fin, "company_segments", lambda url: dict(SEGMENTS))
    monkeypatch.setattr(fin, "insider_trades", lambda cik, limit=60: [dict(t) for t in TRADES])
    for f in SVC_CACHED + FIN_CACHED:
        f.clear()
    yield
    for f in SVC_CACHED + FIN_CACHED:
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


PATHS = ("fa", "fa/segments", "fa/pe", "fa/payouts", "rv", "comp", "earn", "insd", "hds", "cmp", "dcf")


# --- Pure helpers -------------------------------------------------------------

def test_statement_drops_empty_rows_and_marks_subrows():
    rows = [{"fiscal_year": 2025, "revenue": 10.0, "revenue_growth": None, "gross_margin": float("nan")},
            {"fiscal_year": 2026, "revenue": 12.0, "revenue_growth": 0.2}]
    table = fin.statement(rows, TABLE_ROWS, ["FY2025", "FY2026"])
    assert table["columns"] == ["FY2025", "FY2026"]
    keys = [r["key"] for r in table["rows"]]
    assert keys == ["revenue", "revenue_growth"]  # gross margin all NaN -> dropped
    growth = table["rows"][1]
    assert growth == {"key": "revenue_growth", "label": "growth", "indent": True, "format": "pct",
                      "values": [None, 0.2]}
    assert fin.statement([], TABLE_ROWS, []) is None


def test_num_cleans_nan_and_inf():
    assert fin.num(float("nan")) is None and fin.num(float("inf")) is None
    assert fin.num(np.float64(1.5)) == 1.5 and fin.num(None) is None and fin.num("x") is None


# --- Real snapshot -----------------------------------------------------------------

def test_unknown_ticker_is_404(client):
    for path in PATHS:
        r = client.get(f"/api/company/NOSUCH123/{path}")
        assert r.status_code == 404, path


def test_every_panel_answers_for_nvda(client):
    for path in PATHS:
        r = client.get(f"/api/company/NVDA/{path}")
        assert r.status_code == 200, path
        assert r.json()["errors"] == [], path


def test_fa_tables(client):
    data = client.get("/api/company/NVDA/fa").json()
    if data["annual"] is None:
        pytest.skip("no annual figures in the prebuilt data")
    annual = data["annual"]
    assert all(c.startswith("FY") for c in annual["columns"])
    assert annual["rows"][0]["key"] == "revenue"
    assert all(len(r["values"]) == len(annual["columns"]) for r in annual["rows"])
    assert [y["label"] for y in data["years"]] == annual["columns"]
    if data["quarterly"]:
        assert all(len(r["values"]) == len(data["quarterly"]["columns"]) for r in data["quarterly"]["rows"])


def test_fa_segments(client):
    data = client.get("/api/company/NVDA/fa/segments").json()
    assert data["fiscal_end"] == "2026-01-25"
    [axis] = data["axes"]
    assert axis["axis"] == "segment" and axis["coverage"] == 1.0
    assert [i["label"] for i in axis["items"]] == ["Compute", "Graphics"]
    assert axis["items"][1]["operating_income"] is None


def test_fa_pe_history(client):
    data = client.get("/api/company/NVDA/fa/pe").json()
    assert data["message"] is None
    assert len(data["series"]) >= 60
    assert data["now"] == pytest.approx(data["series"][-1][1])
    assert data["z"] == pytest.approx((data["now"] - data["mean"]) / data["std"])


def test_fa_payouts(client):
    data = client.get("/api/company/NVDA/fa/payouts").json()
    assert data["dividends"] == [{"year": 2024, "amount": 0.004}, {"year": 2025, "amount": 0.02},
                                 {"year": 2026, "amount": 0.25}]
    assert data["last_dividend"] == {"amount": 0.25, "date": "2026-09-11"}
    assert data["earnings"][0]["date"] == "2026-08-26" and len(data["earnings"]) == 8


def test_rv_starts_with_company_and_follows_filters(client):
    data = client.get("/api/company/NVDA/rv").json()
    if data["message"]:
        pytest.skip(data["message"])
    assert data["rows"][0]["kind"] == "self" and data["rows"][0]["ticker"] == "NVDA"
    peers = [r for r in data["rows"] if r["kind"] == "peer"]
    assert len(peers) <= fin.PEER_LIMIT
    assert all(r["mentions"] >= 1 for r in peers)
    assert ("median" in [r["kind"] for r in data["rows"]]) == (len(peers) >= 3)
    strict = client.get("/api/company/NVDA/rv", params={"min_mentions": data["max_mentions"]}).json()
    assert all(r["mentions"] >= data["max_mentions"] for r in strict["rows"] if r["kind"] == "peer")


def test_comp_indexes_to_100(client):
    data = client.get("/api/company/NVDA/comp", params={"period": "6M"}).json()
    if data["message"] and not data["series"]:
        pytest.skip(data["message"])
    assert data["period"] == "6M"
    first = {s["ticker"]: s["points"][0][1] for s in data["series"]}
    assert first["NVDA"] == pytest.approx(100.0)
    assert data["chosen"] == [c["ticker"] for c in data["candidates"][:5]]
    if len(data["series"]) >= 2:
        corr = data["correlation"]
        assert corr["labels"] and len(corr["matrix"]) == len(corr["labels"])
    one = data["candidates"][0]["ticker"]
    picked = client.get("/api/company/NVDA/comp", params={"tickers": one}).json()
    assert picked["chosen"] == [one]
    assert client.get("/api/company/NVDA/comp", params={"period": "7 v"}).status_code == 422


def test_earn_spillover(client):
    data = client.get("/api/company/NVDA/earn").json()
    if data["message"]:
        pytest.skip(data["message"])
    assert data["n_events"] == 8 and len(data["events"]) == 8
    assert data["events"][0]["date"] > data["events"][-1]["date"]  # newest first
    assert {s["relation"] for s in data["stats"]} <= {"supplier", "customer", "competitor"}


def test_insd_summary_and_flags(client):
    data = client.get("/api/company/NVDA/insd").json()
    assert data["oldest"] == "2026-08-01"
    assert [t["open_market"] for t in data["trades"]] == [True, True, False]
    assert {m["month"] for m in data["monthly"]} == {"2026-08", "2026-09"}
    assert data["trades"][2]["value"] is None


def test_insd_source_error_is_reported(client, monkeypatch):
    def boom(cik, limit=60):
        raise RuntimeError("SEC down")

    monkeypatch.setattr(fin, "insider_trades", boom)
    data = client.get("/api/company/NVDA/insd").json()
    assert data["trades"] == [] and data["errors"][0].startswith("Insider trades:")


def test_hds(client):
    data = client.get("/api/company/NVDA/hds").json()
    if data["message"]:
        pytest.skip(data["message"])
    assert data["rows"][0]["rank"] == 1
    shares_out = QUOTE["market_cap"] / QUOTE["price"]
    assert data["rows"][0]["share_of_shares"] == pytest.approx(data["rows"][0]["shares"] / shares_out)


def test_cmp_pair(client):
    data = client.get("/api/company/NVDA/cmp", params={"other": "amd"}).json()
    assert data["tickers"] == ["NVDA", "AMD"]
    assert [m["key"] for m in data["metrics"]][:2] == ["market_cap", "pe"]
    assert all(m["values"][0] == QUOTE["market_cap"] for m in data["metrics"][:1])
    assert {p["ticker"] for p in data["prices"]} == {"NVDA", "AMD"}
    assert client.get("/api/company/NVDA/cmp", params={"other": "NOSUCH123"}).status_code == 404
    default = client.get("/api/company/NVDA/cmp").json()
    assert default["tickers"][0] == "NVDA" and default["tickers"][1] != "NVDA"


def test_dcf_inputs_match_streamlit(client):
    data = client.get("/api/company/NVDA/dcf").json()
    if data["message"]:
        pytest.skip(data["message"])
    assert data["shares"] == pytest.approx(QUOTE["market_cap"] / QUOTE["price"])
    result = dcf_value(data["fcf"], 0.10, 5, 0.025, 0.09, data["net_debt"], data["shares"])
    assert result["per_share"] > 0


def test_dcf_reference_values():
    """The same figures are written in app/src/panels/fin/dcf.test.ts (TS calculation = Python)."""
    r = dcf_value(127.006e9, 0.10, 5, 0.025, 0.09, -38.199e9, 24.147e9)
    assert r["per_share"] == pytest.approx(115.42971333948856, rel=1e-9)
    assert r["terminal_share"] == pytest.approx(0.7625668878448674, rel=1e-9)
    assert dcf_value(1.0, 0.1, 5, 0.09, 0.09, 0.0, 1.0) is None
