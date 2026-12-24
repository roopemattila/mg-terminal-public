"""API of the supply chain panels (phase 1, chain group).

The database is read from the real snapshot; without it the tests are skipped.
External fetches (Yahoo, SEC) are replaced with canned responses.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from mgterminal.analyze.graph import build_graph
from mgterminal.api.app import create_app
from mgterminal.config import get_config
from mgterminal.services import chain as chain_svc
from mgterminal.services import data as svc
from mgterminal.ui.network import network_data, render_network

CACHED = [svc.load_quote, svc.load_earnings_history, svc.revenue_map, svc.load_trusted,
          chain_svc.load_supplier_index, chain_svc.load_countries, chain_svc.load_history_batch,
          chain_svc.load_chain_event_feed, chain_svc.load_theme_defs]

TODAY = date.today()


def _iso(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def fake_history(ticker: str) -> list[dict]:
    """Two realized releases and one upcoming."""
    offset = sum(map(ord, ticker)) % 20
    return [
        {"when": f"{_iso(-120 - offset)}T21:00:00", "eps_estimate": 1.0, "eps_actual": 1.1,
         "surprise_pct": 10.0},
        {"when": f"{_iso(-30 - offset)}T21:00:00", "eps_estimate": 1.0, "eps_actual": 1.05,
         "surprise_pct": 5.0},
        {"when": f"{_iso(40 + offset)}T21:00:00", "eps_estimate": 1.2, "eps_actual": None,
         "surprise_pct": None},
    ]


def fake_batch(tickers: list[str], period: str = "1y") -> pd.DataFrame:
    days = pd.bdate_range(end=pd.Timestamp(TODAY), periods=200)
    rng = np.random.default_rng(1)
    return pd.DataFrame({t: 100 * np.cumprod(1 + rng.normal(0, 0.01, len(days))) for t in tickers},
                        index=days)


class FakeEdgar:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake_events(cik: int, limit: int = 25, client=None) -> list[dict]:
    return [{"date": _iso(-5), "form": "8-K", "items": ["2.02"], "labels": ["Earnings release"],
             "important": True, "url": f"https://www.sec.gov/{cik}.htm"},
            {"date": _iso(-200), "form": "8-K", "items": ["2.02"], "labels": ["Earnings release"],
             "important": True, "url": "https://www.sec.gov/old.htm"}]


@pytest.fixture(autouse=True)
def fake_sources(monkeypatch):
    monkeypatch.setattr(svc, "fetch_quote", lambda t: {"price": 100.0, "previous_close": 99.0,
                                                       "market_cap": 1e11 + len(t) * 1e10})
    monkeypatch.setattr(svc, "earnings_history", fake_history)
    monkeypatch.setattr(chain_svc, "history_batch", fake_batch)
    monkeypatch.setattr(chain_svc, "recent_events", fake_events)
    monkeypatch.setattr(chain_svc, "EdgarClient", FakeEdgar)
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


# --- network_data (without the database) ------------------------------------------------

ROWS = [
    {"rel_id": "1", "source_id": "nvidia", "source_name": "NVIDIA", "source_ticker": "NVDA",
     "target_id": "tsmc", "target_name": "Taiwan Semiconductor", "target_ticker": None,
     "type": "supplier", "confidence": 0.9, "evidence": "TSMC manufactures our wafers.",
     "share_pct": None, "filing_id": "f1", "fiscal_year": 2025, "section": "business"},
    {"rel_id": "2", "source_id": "nvidia", "source_name": "NVIDIA", "source_ticker": "NVDA",
     "target_id": "amd", "target_name": "AMD", "target_ticker": "AMD",
     "type": "competitor", "confidence": 0.8, "evidence": "We compete with AMD in GPUs.",
     "share_pct": None, "filing_id": "f1", "fiscal_year": 2025, "section": "business"},
    {"rel_id": "3", "source_id": "nvidia", "source_name": "NVIDIA", "source_ticker": "NVDA",
     "target_id": "dell", "target_name": "Dell", "target_ticker": "DELL",
     "type": "customer", "confidence": 0.7, "evidence": "Dell accounted for 12% of revenue.",
     "share_pct": 12.0, "filing_id": "f1", "fiscal_year": 2025, "section": "risk"},
]


def test_network_data_matches_render_network() -> None:
    graph = build_graph(ROWS)
    data = network_data(graph, "nvidia")
    ids = {n["id"] for n in data["nodes"]}
    assert ids == {"nvidia", "tsmc", "amd", "dell"}
    center = next(n for n in data["nodes"] if n["id"] == "nvidia")
    assert center["step"] == 0 and (center["x"], center["y"]) == (0.0, -0.0)
    # Supplier on the left, customer on the right, competitor at the top (vis: y down).
    pos = {n["id"]: (n["x"], n["y"]) for n in data["nodes"]}
    assert pos["tsmc"][0] < 0 < pos["dell"][0]
    assert pos["amd"][1] < 0
    # Arrow in the direction of the goods flow: TSMC -> NVIDIA -> Dell; no arrow for a competitor.
    arrows = {(e["from"], e["to"]): e["arrows"]["to"]["enabled"] for e in data["edges"]}
    assert arrows[("tsmc", "nvidia")] and arrows[("nvidia", "dell")]
    assert arrows[("nvidia", "amd")] is False
    dell = next(e for e in data["edges"] if e["to"] == "dell")
    assert dell["share_pct"] == 12.0 and dell["evidence"][0]["source"] == "f1 (2025)"
    assert {lab["category"] for lab in data["labels"]} == {"supplier", "competitor", "customer"}
    assert data["details"]["tsmc"]["relations"][0]["type"] == "supplier"
    # The same structure ends up on the pyvis page.
    html = render_network(graph, "nvidia")
    assert "SUPPLIER" in html and "tsmc" in html


# --- API on the real database -------------------------------------------------

def test_graph_for_nvda(client):
    data = client.get("/api/company/NVDA/graph").json()
    assert data["center"] == "nvidia"
    assert data["count"] > 5 and data["direct"] > 0
    assert data["nodes"][0]["id"] == "nvidia" and data["nodes"][0]["step"] == 0
    assert all("x" in n and "y" in n for n in data["nodes"])
    ids = {n["id"] for n in data["nodes"]}
    assert all(e["from"] in ids and e["to"] in ids for e in data["edges"])
    assert len({e["id"] for e in data["edges"]}) == len(data["edges"])
    assert "subsidiary" not in {e["type"] for e in data["edges"]}
    assert data["labels"] and data["options"]["physics"]["enabled"] is False
    assert set(data["details"]) >= ids


def test_graph_options(client):
    free = client.get("/api/company/NVDA/graph", params={"group_by_type": "false"}).json()
    assert free["labels"] == [] and free["options"]["physics"]["enabled"] is True
    assert "x" not in free["nodes"][1]
    wide = client.get("/api/company/NVDA/graph", params={"radius": 2}).json()
    narrow = client.get("/api/company/NVDA/graph", params={"radius": 1}).json()
    assert wide["count"] >= narrow["count"]
    only = client.get("/api/company/NVDA/graph", params={"types": "supplier"}).json()
    assert {e["type"] for e in only["edges"]} <= {"supplier"}
    none = client.get("/api/company/NVDA/graph", params={"types": "nosuch"}).json()
    assert none["nodes"] == [] and none["count"] == 0
    assert client.get("/api/company/NOSUCH/graph").status_code == 404
    assert client.get("/api/company/NVDA/graph", params={"radius": 9}).status_code == 422


def test_shock_for_nvda(client):
    data = client.get("/api/company/NVDA/shock").json()
    assert data["origin"] == "nvidia" and data["depth"] == 2
    assert data["options"][0]["id"] == "nvidia"
    assert data["impacts"] and data["summary"]["count"] == len(data["impacts"])
    row = data["impacts"][0]
    assert row["direction"] in ("upstream", "downstream") and row["step"] in (1, 2)
    other = data["options"][1]["id"]
    moved = client.get("/api/company/NVDA/shock", params={"origin": other, "depth": 1}).json()
    assert moved["origin"] == other and all(i["step"] == 1 for i in moved["impacts"])
    # Unknown origin -> the selected company.
    assert client.get("/api/company/NVDA/shock", params={"origin": "nosuch"}).json()["origin"] == "nvidia"


def test_season_for_nvda(client):
    data = client.get("/api/company/NVDA/season").json()
    assert data["errors"] == []
    assert data["members"] and data["summary"]["member_count"] == len(data["members"])
    assert data["focal"]["last"] and data["focal"]["next"]
    m = data["members"][0]
    assert set(m) >= {"ticker", "relation", "last_report", "eps_surprise_pct", "reaction", "next_report"}


def test_chain_events_for_nvda(client):
    data = client.get("/api/company/NVDA/chainev").json()
    assert data["errors"] == [] and data["members"] > 0
    # Only events from the last 90 days: the old one (200 days) is left out.
    assert data["events"] and all(e["url"] != "https://www.sec.gov/old.htm" for e in data["events"])
    assert {"ticker", "relation", "date", "labels", "url"} <= set(data["events"][0])


def test_themes(client):
    listing = client.get("/api/market/themes").json()["themes"]
    assert listing and listing[0]["name"]
    data = client.get("/api/market/theme", params={"name": listing[0]["name"]}).json()
    theme = data["theme"]
    assert theme["name"] == listing[0]["name"] and theme["nodes"]
    ids = {n["id"] for n in theme["nodes"]}
    assert all(e["from"] in ids and e["to"] in ids for e in theme["edges"])
    assert set(theme["index"]) >= {"cap-weighted", "equal-weighted", "S&P 500"}
    assert theme["summary"]["members"] == len(theme["members"])
    with_comp = client.get("/api/market/theme", params={"name": listing[0]["name"],
                                                        "competitors": "true"}).json()["theme"]
    without = client.get("/api/market/theme", params={"name": listing[0]["name"],
                                                      "competitors": "false"}).json()["theme"]
    assert "competitor" not in {e["type"] for e in without["edges"]}
    assert len(with_comp["edges"]) >= len(without["edges"])
    # Unknown name -> the first theme.
    assert client.get("/api/market/theme", params={"name": "nosuch"}).json()["theme"]["name"] == listing[0]["name"]


def test_critical_suppliers(client):
    data = client.get("/api/market/crit").json()
    assert data["rows"] and data["total"] >= len(data["rows"])
    assert all(r["self_reported"] >= 2 for r in data["rows"])
    assert data["rows"][0]["first_dependent"]


def test_concentration(client):
    data = client.get("/api/market/conc").json()
    if data["summary"] is None:
        pytest.skip("customer shares have not been built (data/derived)")
    assert data["rows"] and data["summary"]["single"] == len(data["rows"])
    pcts = [r["pct"] for r in data["rows"]]
    assert pcts == sorted(pcts, reverse=True)
    assert len({r["ticker"] for r in data["rows"]}) == len(data["rows"])


def test_competitor_segments():
    from mgterminal.services.chain import competitor_segment

    lookup = {"AMD": ("Semiconductors", None), "MSFT": ("Systems Software", None),
              "ANET": ("Communications Equipment", None), "AMBA": (None, "Semiconductors & Related Devices"),
              "BIDU": (None, "Services-Computer Programming, Data Processing, Etc."),
              "TSLA": ("Automobile Manufacturers", "Motor Vehicles")}
    assert competitor_segment("AMD", lookup) == "Semiconductors"
    assert competitor_segment("MSFT", lookup) == "Cloud & software"
    assert competitor_segment("ANET", lookup) == "Networking & servers"
    assert competitor_segment("AMBA", lookup) == "Semiconductors"
    assert competitor_segment("BIDU", lookup) == "Cloud & software"
    assert competitor_segment("TSLA", lookup) == "Other"
    assert competitor_segment(None, lookup) == "Private and foreign"
