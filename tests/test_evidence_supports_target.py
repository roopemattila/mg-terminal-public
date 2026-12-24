"""Tests for matching evidence to the target.

All cases are from a real qwen3:8b run on NVIDIA's FY2026 10-K.
The model attached a genuine quote to a target the quote does not mention.
"""

from __future__ import annotations

import pytest

from mgterminal.extract.llm import _drop_unverifiable, _evidence_mentions_target
from mgterminal.extract.schema import ExtractedRelation, ExtractionResult

MEMORY_QUOTE = "We purchase memory from SK Hynix Inc., Micron Technology, Inc., and Samsung."
FOUNDRY_QUOTE = (
    "We utilize foundries, such as Taiwan Semiconductor Manufacturing Company Limited, "
    "or TSMC, and Samsung Electronics Co., Ltd., or Samsung, to produce our semiconductor wafers."
)
BULLET_QUOTE = (
    "Our current competitors include: suppliers and licensors of hardware and software "
    "for discrete and integrated GPUs, custom chips and other accelerated computing solutions."
)
UNRELATED_QUOTE = (
    "Our business is dependent upon the proper functioning of our business processes "
    "and information systems."
)


@pytest.mark.parametrize(
    ("target", "quote"),
    [
        ("SK Hynix Inc.", MEMORY_QUOTE),
        ("Micron Technology, Inc.", MEMORY_QUOTE),
        ("Taiwan Semiconductor Manufacturing Company Limited", FOUNDRY_QUOTE),
        ("Samsung Electronics Co., Ltd.", FOUNDRY_QUOTE),
        ("TSMC", FOUNDRY_QUOTE),
    ],
)
def test_quote_naming_the_target_is_accepted(target: str, quote: str) -> None:
    assert _evidence_mentions_target(quote, target) is True


@pytest.mark.parametrize(
    ("target", "quote"),
    [
        # The model attached a list's lead-in sentence to companies it does not name.
        ("Broadcom", BULLET_QUOTE),
        ("Advanced Micro Devices, Inc.", BULLET_QUOTE),
        ("Intel Corporation", BULLET_QUOTE),
        ("Huawei Technologies Co. Ltd.", BULLET_QUOTE),
        # The model marked the filer as its own target with a completely unrelated quote.
        ("NVIDIA CORP", UNRELATED_QUOTE),
        ("Micron Technology, Inc.", FOUNDRY_QUOTE),
    ],
)
def test_quote_not_naming_the_target_is_rejected(target: str, quote: str) -> None:
    assert _evidence_mentions_target(quote, target) is False


def test_legal_suffix_alone_does_not_count_as_a_match() -> None:
    # "Inc." appears in the quote, but it proves nothing about Acme Inc.
    assert _evidence_mentions_target(MEMORY_QUOTE, "Acme Inc.") is False


def test_target_without_distinctive_token_is_rejected() -> None:
    assert _evidence_mentions_target("SK and others supply us.", "SK") is False


def test_both_checks_must_pass() -> None:
    source_text = f"Preamble. {MEMORY_QUOTE} {BULLET_QUOTE} Trailer."
    rows = ExtractionResult(
        relationships=[
            # Valid: the quote is in the text and mentions the target.
            ExtractedRelation(
                source="NVIDIA CORP", target="SK Hynix Inc.",
                relation_type="supplier", evidence_text=MEMORY_QUOTE, confidence=0.9,
            ),
            # Rejected: the quote is in the text but does not mention Broadcom.
            ExtractedRelation(
                source="NVIDIA CORP", target="Broadcom",
                relation_type="competitor", evidence_text=BULLET_QUOTE, confidence=0.9,
            ),
            # Rejected: the quote mentions the target but is made up.
            ExtractedRelation(
                source="NVIDIA CORP", target="Micron Technology, Inc.",
                relation_type="supplier",
                evidence_text="We have agreed to acquire Micron Technology, Inc. outright.",
                confidence=0.9,
            ),
        ]
    )
    kept = _drop_unverifiable(rows, source_text).relationships
    assert [r.target for r in kept] == ["SK Hynix Inc."]


def test_short_name_counts_only_as_exact_word() -> None:
    """A name without a 3+ letter word (AT&T) qualifies only as such; two-letter ones do not."""
    quote = "We compete with AT&T, Verizon and BT in enterprise connectivity."
    assert _evidence_mentions_target(quote, "AT&T") is True
    assert _evidence_mentions_target(quote, "BT") is False
    assert _evidence_mentions_target("We look at the market as a whole.", "AT&T") is False
    assert _evidence_mentions_target("Debt markets remain volatile.", "BT") is False


def test_accented_name_matches_accented_quote() -> None:
    quote = "Telefónica accounted for approximately 10% of our total revenue."
    assert _evidence_mentions_target(quote, "Telefónica") is True
    assert _evidence_mentions_target(quote, "Telefonica") is True
