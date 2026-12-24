"""Relationships show only from the reporter's latest fiscal year (an old 10-K does not mix in)."""

from __future__ import annotations

from mgterminal.store.db import latest_filing_rows


def _row(source: str, target: str, year: int | None) -> dict:
    return {"source_id": source, "target_id": target, "fiscal_year": year}


def test_only_newest_year_per_source_is_kept() -> None:
    rows = [_row("mu", "samsung", 2025), _row("mu", "sk hynix", 2026), _row("nvda", "tsmc", 2025)]
    kept = latest_filing_rows(rows, {"mu": 2026, "nvda": 2025})
    assert [(r["source_id"], r["target_id"]) for r in kept] == [("mu", "sk hynix"), ("nvda", "tsmc")]


def test_newest_comes_from_whole_table_not_partial_rows() -> None:
    # Single-company lookup: MU's 2026 filing does not mention Samsung, so
    # inferred from incomplete rows the old 2025 row would show wrongly.
    rows = [_row("mu", "samsung", 2025)]
    assert latest_filing_rows(rows, {"mu": 2026}) == []


def test_rows_without_year_are_kept() -> None:
    rows = [_row("x", "y", None)]
    assert latest_filing_rows(rows, {}) == rows
