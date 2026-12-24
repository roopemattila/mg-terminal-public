"""Tests for merging entities.

The situation is from a real run: NVIDIA's 10-K writes both "AMD" and
"Advanced Micro Devices, Inc.", and they ended up in the database separately.
"""

from __future__ import annotations

import time

import pytest

from mgterminal.extract.schema import Relationship
from mgterminal.resolve.names import Company, canonical_key
from mgterminal.store.db import Store, snapshot_database

AMD_SHORT = "In the data center, we compete with AMD and other accelerator vendors."
AMD_LONG = "Our current competitors include Advanced Micro Devices, Inc. in gaming GPUs."


@pytest.fixture()
def store(tmp_path) -> Store:
    db = Store(tmp_path / "merge.duckdb")
    yield db
    db.close()


def _rel(target: str, evidence: str, **kw) -> Relationship:
    base = {
        "source": "NVIDIA CORP",
        "target": target,
        "relation_type": "competitor",
        "evidence_text": evidence,
        "confidence": 0.9,
        "filing_id": "0001045810-26-000021",
        "fiscal_year": 2026,
        "section": "item1_business",
    }
    base.update(kw)
    return Relationship(**base)


def _seed_split_amd(store: Store) -> None:
    store.upsert_company(Company(id="nvidia", name="NVIDIA CORP", ticker="NVDA", cik=1045810))
    store.upsert_company(Company(id="amd", name="AMD"))
    store.upsert_company(
        Company(id="advanced micro devices", name="Advanced Micro Devices, Inc.", ticker="AMD")
    )
    store.insert_relationship(_rel("AMD", AMD_SHORT), source_id="nvidia", target_id="amd")
    store.insert_relationship(
        _rel("Advanced Micro Devices, Inc.", AMD_LONG),
        source_id="nvidia",
        target_id="advanced micro devices",
    )


def test_merge_moves_relationships(store: Store) -> None:
    _seed_split_amd(store)
    assert store.stats()["companies"] == 3

    moved = store.merge_company("amd", "advanced micro devices")
    assert moved == 1
    assert store.stats()["companies"] == 2
    assert store.stats()["relationships"] == 2

    targets = {r["target_id"] for r in store.relationships()}
    assert targets == {"advanced micro devices"}


def test_merge_keeps_both_evidence_rows(store: Store) -> None:
    _seed_split_amd(store)
    store.merge_company("amd", "advanced micro devices")
    evidence = {r["evidence"] for r in store.relationships()}
    assert evidence == {AMD_SHORT, AMD_LONG}


def test_merge_carries_over_missing_identifiers(store: Store) -> None:
    store.upsert_company(Company(id="nvidia", name="NVIDIA CORP"))
    store.upsert_company(Company(id="amd", name="AMD", cik=2488, sector="Semiconductors"))
    store.upsert_company(
        Company(id="advanced micro devices", name="Advanced Micro Devices, Inc.", ticker="AMD")
    )
    store.merge_company("amd", "advanced micro devices")

    kept = store.find_company("AMD")
    assert kept["id"] == "advanced micro devices"
    assert kept["cik"] == 2488
    assert kept["sector"] == "Semiconductors"


def test_merge_drops_self_loops(store: Store) -> None:
    """If merging turns a relationship into a self-loop, it is no longer a link."""
    store.upsert_company(Company(id="nvidia", name="NVIDIA CORP"))
    store.upsert_company(Company(id="nvidia corporation", name="NVIDIA Corporation"))
    store.insert_relationship(
        _rel("NVIDIA Corporation", AMD_SHORT, relation_type="subsidiary"),
        source_id="nvidia",
        target_id="nvidia corporation",
    )
    assert store.stats()["relationships"] == 1

    store.merge_company("nvidia corporation", "nvidia")
    assert store.stats()["relationships"] == 0


def test_merge_is_a_noop_for_same_id(store: Store) -> None:
    _seed_split_amd(store)
    assert store.merge_company("amd", "amd") == 0
    assert store.stats()["companies"] == 3


def test_dedupe_uses_current_alias_table(store: Store) -> None:
    """The alias table entry 'amd' -> 'advanced micro devices' merges them automatically."""
    _seed_split_amd(store)
    merges = store.dedupe_companies(canonical_key)

    assert ("amd", "advanced micro devices", 1) in merges
    assert store.stats()["companies"] == 2
    assert store.find_company("AMD")["name"] == "Advanced Micro Devices, Inc."


def test_dedupe_leaves_distinct_companies_alone(store: Store) -> None:
    store.upsert_company(Company(id="apple", name="Apple Inc.", ticker="AAPL"))
    store.upsert_company(Company(id="applied materials", name="Applied Materials, Inc."))
    assert store.dedupe_companies(canonical_key) == []
    assert store.stats()["companies"] == 2


def test_dedupe_is_idempotent(store: Store) -> None:
    _seed_split_amd(store)
    store.dedupe_companies(canonical_key)
    assert store.dedupe_companies(canonical_key) == []


def test_snapshot_lets_writer_keep_working(tmp_path) -> None:
    """The view reads a copy, so ingest can run at the same time.

    Measured: DuckDB blocks a writer even when the reader is
    in read_only mode in another process, so read_only alone is not enough.
    """
    source = tmp_path / "live.duckdb"
    writer = Store(source)
    writer.upsert_company(Company(id="nvidia", name="NVIDIA CORP", ticker="NVDA"))
    writer.close()

    copy, fresh = snapshot_database(source, tmp_path / "snapshot")
    assert copy != source
    assert fresh is True

    reader = Store(copy, read_only=True)
    try:
        # The original database is not locked: the writer gets in.
        writer2 = Store(source)
        writer2.upsert_company(Company(id="amd", name="AMD"))
        writer2.close()

        # The copy sees the old state until it is fetched again.
        assert reader.stats()["companies"] == 1
    finally:
        reader.close()

    newer, _ = snapshot_database(source, tmp_path / "snapshot")
    updated = Store(newer, read_only=True)
    assert updated.stats()["companies"] == 2
    updated.close()


def test_snapshot_falls_back_to_previous_copy_when_db_is_busy(tmp_path) -> None:
    """On Windows the writer blocks even copying; the old copy is used."""
    source = tmp_path / "busy.duckdb"
    snap_dir = tmp_path / "snap"
    writer = Store(source)
    writer.upsert_company(Company(id="nvidia", name="NVIDIA CORP"))
    writer.close()

    first, fresh = snapshot_database(source, snap_dir)
    assert fresh is True

    # Writer open: copying fails, but the previous copy is returned.
    busy = Store(source)
    try:
        again, fresh_again = snapshot_database(source, snap_dir)
        assert again == first
        assert fresh_again is False
    finally:
        busy.close()


def test_snapshot_raises_when_busy_and_no_previous_copy(tmp_path) -> None:
    source = tmp_path / "busy2.duckdb"
    writer = Store(source)
    writer.upsert_company(Company(id="nvidia", name="NVIDIA CORP"))
    try:
        with pytest.raises(OSError):
            snapshot_database(source, tmp_path / "nosnap")
    finally:
        writer.close()


def test_snapshot_missing_source_raises(tmp_path) -> None:
    with pytest.raises(FileNotFoundError):
        snapshot_database(tmp_path / "missing.duckdb", tmp_path / "snap")


def test_read_only_store_fails_clearly_when_db_missing(tmp_path) -> None:
    with pytest.raises(FileNotFoundError, match="ingest"):
        Store(tmp_path / "missing.duckdb", read_only=True)


def test_dedupe_handles_a_taken_group_key(store: Store) -> None:
    """Renaming the kept entity must not collide with another member of the group.

    A real case from a ten-company run: the filer was in the database under its official
    SEC name "QUALCOMM INC/DE" (key "qualcomm inc de") and
    other filings mentioned "Qualcomm Incorporated" under the key
    "qualcomm". When the state suffix started being stripped, both reduced
    to the same key - and dedupe crashed on a primary key violation.
    """
    store.upsert_company(Company(id="nvidia", name="NVIDIA CORP", ticker="NVDA"))
    store.upsert_company(
        Company(id="qualcomm inc de", name="QUALCOMM INC/DE", ticker="QCOM", cik=804328)
    )
    store.upsert_company(Company(id="qualcomm", name="Qualcomm Incorporated"))

    store.insert_relationship(
        _rel("Qualcomm Incorporated", "Our current competitors include Qualcomm Incorporated."),
        source_id="nvidia",
        target_id="qualcomm",
    )
    store.insert_relationship(
        _rel("NVIDIA", "We compete with NVIDIA in mobile graphics processors."),
        source_id="qualcomm inc de",
        target_id="nvidia",
    )

    merges = store.dedupe_companies(canonical_key)

    assert merges, "no merge happened"
    assert store.stats()["companies"] == 2
    assert store.stats()["relationships"] == 2

    kept = store.find_company("QCOM")
    assert kept["cik"] == 804328
    assert kept["id"] == canonical_key("QUALCOMM INC/DE")
    # Both relationships now point to the same node.
    ids = {r["source_id"] for r in store.relationships()} | {
        r["target_id"] for r in store.relationships()
    }
    assert ids == {"nvidia", kept["id"]}


def test_dedupe_renames_when_the_group_key_is_free(store: Store) -> None:
    store.upsert_company(
        Company(id="qualcomm inc de", name="QUALCOMM INC/DE", ticker="QCOM", cik=804328)
    )
    store.upsert_company(Company(id="nvidia", name="NVIDIA CORP", ticker="NVDA"))
    store.insert_relationship(
        _rel("NVIDIA", "We compete with NVIDIA in mobile graphics processors."),
        source_id="qualcomm inc de",
        target_id="nvidia",
    )

    store.dedupe_companies(canonical_key)

    assert store.find_company("QCOM")["id"] == "qualcomm"
    assert {r["source_id"] for r in store.relationships()} == {"qualcomm"}


def test_snapshots_are_versioned_not_overwritten(tmp_path) -> None:
    """A fixed name does not work: Windows does not allow replacing an open file.

    The view kept the copy open, so every refresh attempt failed
    silently - and the view showed month-old data although the run had
    stored hundreds of filings.
    """
    source = tmp_path / "live.duckdb"
    snaps = tmp_path / "snap"
    writer = Store(source)
    writer.upsert_company(Company(id="nvidia", name="NVIDIA CORP", ticker="NVDA"))
    writer.close()

    first, fresh = snapshot_database(source, snaps)
    assert fresh is True
    assert first.name != source.name, "the copy must not use the source name"

    # A reader keeps the first copy open - the refresh must still succeed.
    reader = Store(first, read_only=True)
    try:
        writer = Store(source)
        writer.upsert_company(Company(id="amd", name="AMD"))
        writer.close()

        second, fresh_again = snapshot_database(source, snaps)
        assert fresh_again is True
        assert second != first
        assert Store(second, read_only=True).stats()["companies"] == 2
    finally:
        reader.close()


def test_old_snapshots_are_cleaned_up(tmp_path) -> None:
    from mgterminal.store.db import SNAPSHOT_KEEP

    source = tmp_path / "live.duckdb"
    snaps = tmp_path / "snap"
    Store(source).close()

    for _ in range(SNAPSHOT_KEEP + 3):
        snapshot_database(source, snaps)

    kept = list(snaps.glob("live-*.duckdb"))
    assert len(kept) <= SNAPSHOT_KEEP


def test_busy_source_returns_the_previous_snapshot(tmp_path) -> None:
    source = tmp_path / "busy.duckdb"
    snaps = tmp_path / "snap"
    Store(source).close()
    first, _ = snapshot_database(source, snaps)

    busy = Store(source)
    try:
        again, fresh = snapshot_database(source, snaps)
        assert fresh is False
        assert again == first
    finally:
        busy.close()
