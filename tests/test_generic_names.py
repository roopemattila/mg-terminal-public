"""Detecting unnamed counterparties and self-references.

Both backends produce these: the model readily writes
source = "The Company" and target = "one customer".
"""

from __future__ import annotations

import pytest

from mgterminal.resolve.names import basic_normalize, is_generic, is_self_reference


@pytest.mark.parametrize(
    "name",
    [
        "The Company",
        "the company",
        "Company",
        "We",
        "our",
        "the Registrant",
        "Registrant",
        "the Issuer",
        "The Group",
    ],
)
def test_self_references_detected(name: str) -> None:
    assert is_self_reference(name) is True
    assert is_generic(name) is True


@pytest.mark.parametrize(
    "name",
    [
        "Apple Inc.",
        "Foxconn",
        "Taiwan Semiconductor Manufacturing Company",
        "Samsung Electronics",
        "Berkshire Hathaway",
    ],
)
def test_real_companies_are_not_self_references(name: str) -> None:
    assert is_self_reference(name) is False


@pytest.mark.parametrize(
    "name",
    [
        "one customer",
        "One Customer",
        "a customer",
        "a significant customer",
        "two customers",
        "certain suppliers",
        "several distributors",
        "our largest customer",
        "the largest customer",
        "no single customer",
        "other companies",
        "various parties",
        "certain subsidiaries",
        "a major supplier",
        "key partners",
        "customers",
        "suppliers",
        "competitors",
        "unnamed",
        "",
        "   ",
        "X",
    ],
)
def test_generic_counterparties_detected(name: str) -> None:
    assert is_generic(name) is True


@pytest.mark.parametrize(
    "name",
    [
        "Apple Inc.",
        "Foxconn",
        "Hon Hai Precision Industry Co., Ltd.",
        "Alphabet",
        "NVIDIA Corporation",
        # A company whose name contains a generic word - must not be dropped.
        "Customer Experience Partners Inc.",
        "American Customer Company",
        "Partners Group Holding AG",
    ],
)
def test_named_companies_survive(name: str) -> None:
    assert is_generic(name) is False


def test_basic_normalize_keeps_words_that_canonical_key_strips() -> None:
    # canonical_key() would reduce this to "the", which is not enough
    # to detect a generic phrase.
    assert basic_normalize("The Company") == "the company"
    assert basic_normalize("Apple Inc.") == "apple inc"


# Junk targets extracted in a real qwen3:8b run on NVIDIA's FY2026 10-K.
@pytest.mark.parametrize(
    "name",
    [
        "CSPs",
        "AIBs",
        "ODMs",
        "OEMs",
        "AI model makers",
        "system integrators",
        "Neocloud builders",
        "public sector entities",
        "automotive ecosystem partners",
        "one direct customer",
        "another direct customer",
        "two direct customers",
        "one AI research and deployment company",
        "original equipment manufacturers",
        "original device manufacturers",
        "cloud service providers",
        "enterprises",
        "startups",
    ],
)
def test_category_targets_from_real_run_are_rejected(name: str) -> None:
    assert is_generic(name) is True


@pytest.mark.parametrize(
    "name",
    [
        "SK Hynix Inc.",
        "Micron Technology, Inc.",
        "Taiwan Semiconductor Manufacturing Company Limited",
        "Hon Hai Precision Industry Co., Ltd.",
        "Wistron Corporation",
        "Fabrinet",
        "Groq, Inc.",
        "Advanced Micro Devices, Inc.",
        # A generic word in a name must not drop a real company.
        "Bain Capital Partners",
        "Customer Experience Partners Inc.",
        "Cloud Software Group",
    ],
)
def test_real_targets_from_real_run_survive(name: str) -> None:
    assert is_generic(name) is False


# Junk targets that got through in Apple's FY2025 run (chunk size 3000).
@pytest.mark.parametrize(
    "name",
    [
        "third-party cellular network carriers",
        "certain manufacturing vendors",
        "outsourcing partners",
        "various component suppliers",
        "independent contract manufacturers",
        "certain third-party logistics providers",
    ],
)
def test_lowercase_category_phrases_are_rejected(name: str) -> None:
    """A word list cannot cover every qualifier, so capital letters decide."""
    assert is_generic(name) is True


@pytest.mark.parametrize(
    "name",
    [
        "Alphabet Inc.",
        "Google LLC",
        "Bain Capital Partners",
        "Arista Networks",
        # Capital letter + proper noun = company, even if the head word is generic.
        "Jabil Circuit Manufacturers",
        "Pegatron Contract Manufacturers",
    ],
)
def test_capitalised_names_survive_even_with_category_head(name: str) -> None:
    assert is_generic(name) is False


def test_first_letter_alone_does_not_make_it_a_company() -> None:
    # A phrase taken from the start of a sentence starts with a capital but is still a group.
    assert is_generic("Certain manufacturing vendors") is True
