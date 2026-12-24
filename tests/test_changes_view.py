"""Changes view: new and removed counterparties between two read 10-Ks."""

from __future__ import annotations

from mgterminal.services.chain import changes_view

COMPANY = {"id": "nvidia", "ticker": "NVDA"}


def _row(target: str, rtype: str, year: int, filing: str) -> dict:
    return {"source_id": "nvidia", "target_id": target.lower(), "target_name": target, "target_ticker": None,
            "type": rtype, "fiscal_year": year, "filing_id": filing, "evidence": f"{target} quote",
            "share_pct": None}


class FakeStore:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows

    def relationships(self, **_: object) -> list[dict]:
        return self.rows


ROWS = [
    _row("TSMC", "supplier", 2026, "f26"), _row("Foxconn", "supplier", 2026, "f26"),
    _row("TSMC", "supplier", 2025, "f25"), _row("Samsung", "supplier", 2025, "f25"),
    _row("Mellanox", "subsidiary", 2025, "f25"),
]


def test_added_and_removed_between_reviewed_years() -> None:
    out = changes_view(FakeStore(ROWS), COMPANY, frozenset({"f25", "f26"}))
    assert (out["latest_year"], out["previous_year"]) == (2026, 2025)
    assert [a["target"] for a in out["added"]] == ["Foxconn"]
    assert [r["target"] for r in out["removed"]] == ["Samsung"]   # subsidiary not included
    assert out["kept"] == 1


def test_no_comparison_when_a_year_is_not_reviewed() -> None:
    out = changes_view(FakeStore(ROWS), COMPANY, frozenset({"f26"}))
    assert out["added"] == [] and "read" in out["note"]


def test_single_year() -> None:
    out = changes_view(FakeStore(ROWS[:2]), COMPANY, frozenset({"f26"}))
    assert out["years"] == [2026] and out["note"]


def test_non_sec_note_for_known_private_and_foreign() -> None:
    from mgterminal.services.chain import non_sec_note

    assert "Private" in non_sec_note("OpenAI")
    assert "KRX" in non_sec_note("SK hynix Inc.")
    assert non_sec_note("Lucid Group") is None
    assert non_sec_note("Blgx Corp") is None      # "lg " requires a word boundary
