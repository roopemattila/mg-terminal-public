"""Extraction data models and validation.

The language model returns only JSON matching these models. evidence_text is
required so every link can be traced back to the original filing.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

RelationType = Literal[
    "supplier", "customer", "competitor", "subsidiary", "investment", "owner"
]

VALID_RELATION_TYPES: frozenset[str] = frozenset(
    ("supplier", "customer", "competitor", "subsidiary", "investment", "owner")
)

MIN_EVIDENCE_CHARS = 20


class ExtractedRelation(BaseModel):
    """One relationship as the language model returns it."""

    source: str = Field(description="The company that published the filing")
    target: str = Field(description="The counterparty as it is named in the text")
    relation_type: RelationType
    share_pct: float | None = Field(
        default=None,
        description="Share of revenue in percent, if stated",
    )
    evidence_text: str = Field(description="A direct quote from the filing")
    confidence: float = Field(default=0.7, ge=0.0, le=1.0)

    @field_validator("source", "target")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("company name cannot be empty")
        return cleaned

    @field_validator("evidence_text")
    @classmethod
    def _evidence_long_enough(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if len(cleaned) < MIN_EVIDENCE_CHARS:
            raise ValueError(
                f"evidence_text is too short to verify ({len(cleaned)} characters)"
            )
        return cleaned

    @field_validator("share_pct")
    @classmethod
    def _sane_share(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not 0.0 <= value <= 100.0:
            raise ValueError(f"share_pct is not between 0 and 100: {value}")
        return value


class ExtractionResult(BaseModel):
    """Result of extracting one section."""

    relationships: list[ExtractedRelation] = Field(default_factory=list)


class Relationship(BaseModel):
    """A relationship completed with filing metadata, ready to store."""

    source: str
    target: str
    relation_type: RelationType
    share_pct: float | None = None
    evidence_text: str
    confidence: float = 0.7
    filing_id: str
    fiscal_year: int | None = None
    section: str | None = None

    @classmethod
    def from_extracted(
        cls,
        relation: ExtractedRelation,
        *,
        filing_id: str,
        fiscal_year: int | None = None,
        section: str | None = None,
    ) -> Relationship:
        return cls(
            **relation.model_dump(),
            filing_id=filing_id,
            fiscal_year=fiscal_year,
            section=section,
        )


def validate_payload(payload: object) -> ExtractionResult:
    """Validate the language model's response.

    Accepts both {"relationships": [...]} and a bare list. Individual
    invalid rows are dropped so one bad row does not break the whole section.
    """
    if isinstance(payload, list):
        rows: list[object] = payload
    elif isinstance(payload, dict):
        rows = payload.get("relationships", [])  # type: ignore[assignment]
        if not isinstance(rows, list):
            raise ValueError("the field 'relationships' must be a list")
    else:
        raise ValueError(f"unexpected response type: {type(payload).__name__}")

    valid: list[ExtractedRelation] = []
    for row in rows:
        try:
            valid.append(ExtractedRelation.model_validate(row))
        except Exception:  # noqa: BLE001 - an invalid row is skipped on purpose
            continue
    return ExtractionResult(relationships=valid)
