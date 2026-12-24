"""Storage tests (in-memory DuckDB)."""

from __future__ import annotations

import pytest

from mgterminal.analyze.graph import build_graph, customer_concentration, shortest_path
from mgterminal.extract.schema import Relationship
from mgterminal.resolve.names import Company
from mgterminal.store.db import Store


@pytest.fixture()
def store(tmp_path) -> Store:
    db = Store(tmp_path / "test.duckdb")
    yield db
    db.close()


def _relationship(**overrides) -> Relationship:
    base = {
        "source": "Apple Inc.",
        "target": "Foxconn",
        "relation_type": "supplier",
        "share_pct": None,
        "evidence_text": "Foxconn assembles a substantial majority of the Company's iPhone products.",
        "confidence": 0.9,
        "filing_id": "0000320193-24-000123",
        "fiscal_year": 2024,
        "section": "item1_business",
    }
    base.update(overrides)
    return Relationship(**base)


def test_upsert_company_is_idempotent(store: Store) -> None:
    store.upsert_company(Company(id="apple", name="Apple Inc.", ticker="AAPL", cik=320193))
    store.upsert_company(Company(id="apple", name="Apple Inc.", ticker="AAPL", cik=320193))
    assert store.stats()["companies"] == 1


def test_upsert_company_fills_missing_fields(store: Store) -> None:
    store.upsert_company(Company(id="apple", name="Apple"))
    store.upsert_company(Company(id="apple", name="Apple Inc.", ticker="AAPL", cik=320193))
    row = store.find_company("AAPL")
    assert row["cik"] == 320193
    assert row["ticker"] == "AAPL"


def test_same_relationship_is_not_duplicated(store: Store) -> None:
    store.upsert_company(Company(id="apple", name="Apple Inc.", ticker="AAPL"))
    store.upsert_company(Company(id="foxconn", name="Foxconn"))
    for _ in range(3):
        store.insert_relationship(_relationship(), source_id="apple", target_id="foxconn")
    assert store.stats()["relationships"] == 1


def test_different_evidence_creates_separate_rows(store: Store) -> None:
    store.upsert_company(Company(id="apple", name="Apple Inc."))
    store.upsert_company(Company(id="foxconn", name="Foxconn"))
    store.insert_relationship(_relationship(), source_id="apple", target_id="foxconn")
    store.insert_relationship(
        _relationship(evidence_text="Foxconn is a major manufacturing partner of the Company."),
        source_id="apple",
        target_id="foxconn",
    )
    assert store.stats()["relationships"] == 2


def test_filing_is_marked_processed(store: Store) -> None:
    assert not store.is_filing_processed("0000320193-24-000123")
    store.record_filing(
        filing_id="0000320193-24-000123",
        cik=320193,
        ticker="AAPL",
        form="10-K",
        filing_date="2024-11-01",
        report_date="2024-09-28",
        fiscal_year=2024,
        url="https://www.sec.gov/Archives/edgar/data/320193/x.htm",
    )
    assert store.is_filing_processed("0000320193-24-000123")


def test_relationships_round_trip_into_graph(store: Store) -> None:
    store.upsert_company(Company(id="apple", name="Apple Inc.", ticker="AAPL"))
    store.upsert_company(Company(id="foxconn", name="Foxconn"))
    store.upsert_company(Company(id="nvidia", name="NVIDIA Corporation", ticker="NVDA"))
    store.insert_relationship(_relationship(), source_id="apple", target_id="foxconn")
    store.insert_relationship(
        _relationship(
            source="NVIDIA",
            target="Foxconn",
            evidence_text="Foxconn manufactures a significant portion of our DGX systems.",
        ),
        source_id="nvidia",
        target_id="foxconn",
    )

    graph = build_graph(store.relationships())
    assert graph.number_of_nodes() == 3
    path = shortest_path(graph, "apple", "nvidia")
    assert [step["to"] for step in path] == ["foxconn", "nvidia"]


def test_min_confidence_filters_rows(store: Store) -> None:
    store.upsert_company(Company(id="apple", name="Apple Inc."))
    store.upsert_company(Company(id="foxconn", name="Foxconn"))
    store.insert_relationship(
        _relationship(confidence=0.4), source_id="apple", target_id="foxconn"
    )
    assert store.relationships(min_confidence=0.5) == []
    assert len(store.relationships(min_confidence=0.3)) == 1


def test_customer_concentration(store: Store) -> None:
    store.upsert_company(Company(id="supplier co", name="Supplier Co"))
    store.upsert_company(Company(id="big buyer", name="Big Buyer"))
    store.upsert_company(Company(id="small buyer", name="Small Buyer"))
    store.insert_relationship(
        _relationship(
            source="Supplier Co",
            target="Big Buyer",
            relation_type="customer",
            share_pct=40.0,
            evidence_text="Big Buyer accounted for approximately 40% of our net revenue in 2024.",
        ),
        source_id="supplier co",
        target_id="big buyer",
    )
    store.insert_relationship(
        _relationship(
            source="Supplier Co",
            target="Small Buyer",
            relation_type="customer",
            share_pct=12.0,
            evidence_text="Small Buyer accounted for approximately 12% of our net revenue in 2024.",
        ),
        source_id="supplier co",
        target_id="small buyer",
    )

    graph = build_graph(store.relationships())
    result = customer_concentration(graph, "supplier co")
    assert result["customer_count"] == 2
    assert result["disclosed_share_pct"] == 52.0
    assert result["largest_customer"]["name"] == "Big Buyer"
    assert result["hhi"] == pytest.approx(0.1744, abs=1e-4)
