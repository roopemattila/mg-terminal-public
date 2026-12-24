"""Tests for salvaging a truncated JSON response.

These cases were taken from a real qwen3:8b run on NVIDIA's 10-K:
the model got stuck in a repetition loop and the response was cut off mid-object.
"""

from __future__ import annotations

from mgterminal.extract.salvage import salvage_relationships
from mgterminal.extract.schema import validate_payload

EVIDENCE = "Our current competitors include internal teams of large cloud services companies."


def _row(target: str) -> str:
    return (
        '{"source": "NVIDIA CORP", "target": "%s", "relation_type": "competitor", '
        '"evidence_text": "%s", "confidence": 0.9}' % (target, EVIDENCE)
    )


def test_intact_response_parses_normally() -> None:
    text = '{"relationships": [%s]}' % _row("Broadcom")
    rows = salvage_relationships(text)
    assert len(rows) == 1
    assert rows[0]["target"] == "Broadcom"


def test_empty_list_returns_empty() -> None:
    assert salvage_relationships('{"relationships": []}') == []


def test_truncated_response_keeps_complete_rows() -> None:
    # Two intact rows, the third is cut off midway.
    text = '{"relationships": [%s, %s, {"source": "NVIDIA CORP", "target": "Intel' % (
        _row("Broadcom"),
        _row("Advanced Micro Devices"),
    )
    rows = salvage_relationships(text)
    assert [r["target"] for r in rows] == ["Broadcom", "Advanced Micro Devices"]


def test_truncated_immediately_returns_empty() -> None:
    assert salvage_relationships('{"relationships": [{"source": "NVIDIA') == []


def test_bare_list_is_accepted() -> None:
    rows = salvage_relationships("[%s]" % _row("Broadcom"))
    assert len(rows) == 1


def test_truncated_bare_list_is_salvaged() -> None:
    text = "[%s, {\"source\": \"NVIDIA CORP\", \"target\": \"Int" % _row("Broadcom")
    assert [r["target"] for r in salvage_relationships(text)] == ["Broadcom"]


def test_braces_inside_strings_do_not_confuse_parser() -> None:
    text = (
        '{"relationships": [{"source": "A Corp", "target": "B {not a brace} Corp", '
        '"relation_type": "supplier", "evidence_text": "%s", "confidence": 0.9}, '
        '{"source": "A Corp", "target": "trunc' % EVIDENCE
    )
    rows = salvage_relationships(text)
    assert len(rows) == 1
    assert rows[0]["target"] == "B {not a brace} Corp"


def test_escaped_quotes_are_handled() -> None:
    text = (
        '{"relationships": [{"source": "A Corp", "target": "B Corp", '
        '"relation_type": "supplier", '
        '"evidence_text": "The filing says \\"substantially all\\" of the units.", '
        '"confidence": 0.9}, {"source": "A Corp"'
    )
    rows = salvage_relationships(text)
    assert len(rows) == 1
    assert '"substantially all"' in rows[0]["evidence_text"]


def test_garbage_returns_empty() -> None:
    assert salvage_relationships("cannot answer") == []
    assert salvage_relationships("") == []


def test_salvaged_rows_still_go_through_validation() -> None:
    """A salvaged row does not bypass normal validation."""
    text = (
        '{"relationships": [{"source": "NVIDIA CORP", "target": "Broadcom", '
        '"relation_type": "competitor", "evidence_text": "too short", '
        '"confidence": 0.9}, {"source": "NVIDIA'
    )
    rows = salvage_relationships(text)
    assert len(rows) == 1
    # Short evidence is rejected in validation.
    assert validate_payload(rows).relationships == []
