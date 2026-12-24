"""Tests for validating the language model's JSON responses."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mgterminal.extract.llm import _drop_unverifiable
from mgterminal.extract.schema import (
    ExtractedRelation,
    ExtractionResult,
    Relationship,
    validate_payload,
)

EVIDENCE = (
    "Foxconn assembles a substantial majority of the Company's iPhone products "
    "at facilities located in China."
)


def _row(**overrides: object) -> dict:
    base = {
        "source": "Apple Inc.",
        "target": "Hon Hai Precision Industry Co., Ltd.",
        "relation_type": "supplier",
        "share_pct": None,
        "evidence_text": EVIDENCE,
        "confidence": 0.9,
    }
    base.update(overrides)
    return base


def test_accepts_valid_row() -> None:
    result = validate_payload({"relationships": [_row()]})
    assert len(result.relationships) == 1
    assert result.relationships[0].relation_type == "supplier"


def test_accepts_bare_list() -> None:
    result = validate_payload([_row(), _row(relation_type="competitor")])
    assert len(result.relationships) == 2


def test_empty_list_is_valid() -> None:
    assert validate_payload({"relationships": []}).relationships == []


def test_rejects_unknown_relation_type() -> None:
    result = validate_payload([_row(relation_type="partner")])
    assert result.relationships == []


def test_rejects_short_evidence() -> None:
    result = validate_payload([_row(evidence_text="supplier")])
    assert result.relationships == []


def test_rejects_missing_evidence() -> None:
    row = _row()
    del row["evidence_text"]
    assert validate_payload([row]).relationships == []


def test_rejects_out_of_range_share() -> None:
    assert validate_payload([_row(share_pct=140.0)]).relationships == []
    assert validate_payload([_row(share_pct=-5.0)]).relationships == []


def test_keeps_good_rows_and_drops_bad_ones() -> None:
    result = validate_payload([_row(), _row(relation_type="not-a-type"), _row(target="Corning")])
    assert len(result.relationships) == 2


def test_rejects_empty_company_name() -> None:
    assert validate_payload([_row(target="   ")]).relationships == []


def test_share_pct_defaults_to_none() -> None:
    row = _row()
    del row["share_pct"]
    assert validate_payload([row]).relationships[0].share_pct is None


def test_evidence_whitespace_is_normalized() -> None:
    noisy = EVIDENCE.replace(" ", "   \n ")
    assert validate_payload([_row(evidence_text=noisy)]).relationships[0].evidence_text == EVIDENCE


def test_unexpected_payload_type_raises() -> None:
    with pytest.raises(ValueError):
        validate_payload("relationships: none")


def test_relationships_key_must_be_a_list() -> None:
    with pytest.raises(ValueError):
        validate_payload({"relationships": {"source": "Apple"}})


def test_confidence_bounds_enforced() -> None:
    with pytest.raises(ValidationError):
        ExtractedRelation.model_validate(_row(confidence=1.5))


def test_from_extracted_adds_filing_metadata() -> None:
    relation = ExtractedRelation.model_validate(_row())
    stored = Relationship.from_extracted(
        relation, filing_id="0000320193-24-000123", fiscal_year=2024, section="item1_business"
    )
    assert stored.filing_id == "0000320193-24-000123"
    assert stored.fiscal_year == 2024
    assert stored.section == "item1_business"
    assert stored.evidence_text == EVIDENCE


def test_drop_unverifiable_removes_invented_quotes() -> None:
    real = ExtractedRelation.model_validate(_row())
    invented = ExtractedRelation.model_validate(
        _row(evidence_text="Apple has agreed to acquire Intel's foundry business in full.")
    )
    result = _drop_unverifiable(
        ExtractionResult(relationships=[real, invented]),
        source_text=f"Some preamble. {EVIDENCE} More text follows.",
    )
    assert [r.evidence_text for r in result.relationships] == [EVIDENCE]


def test_drop_unverifiable_ignores_whitespace_differences() -> None:
    relation = ExtractedRelation.model_validate(_row())
    source = "Intro.\n\n" + EVIDENCE.replace(" ", "\n  ") + "\n\nOutro."
    result = _drop_unverifiable(ExtractionResult(relationships=[relation]), source_text=source)
    assert len(result.relationships) == 1
