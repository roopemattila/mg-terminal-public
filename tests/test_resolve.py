"""Tests for name resolution."""

from __future__ import annotations

import pytest

from mgterminal.resolve.names import (
    CompanyResolver,
    canonical_key,
    normalize_name,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Apple Inc.", "apple"),
        ("APPLE INC", "apple"),
        ("Apple, Inc.", "apple"),
        ("The Coca-Cola Company", "coca cola"),
        ("NVIDIA Corporation", "nvidia"),
        ("Taiwan Semiconductor Manufacturing Company Limited", "taiwan semiconductor manufacturing"),
        ("Nokia Oyj", "nokia"),
        ("Societe Generale S.A.", "societe generale"),
        ("Hon Hai Precision Industry Co., Ltd.", "hon hai precision industry"),
    ],
)
def test_normalize_name(raw: str, expected: str) -> None:
    assert normalize_name(raw) == expected


def test_normalize_keeps_single_word_suffix_names() -> None:
    # The name must not become empty even if it consists only of a suffix.
    assert normalize_name("Group") == "group"
    assert normalize_name("Inc.") == "inc"


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Google LLC", "Alphabet Inc."),
        ("Google", "Alphabet"),
        ("Facebook, Inc.", "Meta Platforms Inc"),
        ("TSMC", "Taiwan Semiconductor Manufacturing Co."),
        ("Amazon Web Services", "Amazon.com, Inc."),
    ],
)
def test_aliases_map_to_same_key(a: str, b: str) -> None:
    assert canonical_key(a) == canonical_key(b)


def test_resolver_merges_name_variants() -> None:
    resolver = CompanyResolver()
    apple = resolver.register("Apple Inc.", ticker="AAPL", cik=320193)

    assert resolver.resolve("Apple, Inc.").id == apple.id
    assert resolver.resolve("APPLE INC.").id == apple.id
    assert resolver.resolve("Apple").id == apple.id
    assert len(resolver.companies) == 1


def test_resolver_prefers_cik_over_name() -> None:
    resolver = CompanyResolver()
    alphabet = resolver.register("Alphabet Inc.", ticker="GOOGL", cik=1652044)

    # A completely different spelling, but the same CIK -> the same entity.
    same = resolver.resolve("Google Holdings", cik=1652044)
    assert same.id == alphabet.id
    assert len(resolver.companies) == 1


def test_resolver_uses_ticker() -> None:
    resolver = CompanyResolver()
    nvidia = resolver.register("NVIDIA Corporation", ticker="NVDA", cik=1045810)
    assert resolver.resolve("Nvidia Corp", ticker="NVDA").id == nvidia.id


def test_resolver_keeps_distinct_companies_apart() -> None:
    resolver = CompanyResolver()
    resolver.register("Apple Inc.", ticker="AAPL", cik=320193)
    resolver.register("Applied Materials, Inc.", ticker="AMAT", cik=6951)

    assert resolver.resolve("Apple").id != resolver.resolve("Applied Materials").id
    assert len(resolver.companies) == 2


def test_resolver_fuzzy_match_tolerates_typos() -> None:
    resolver = CompanyResolver()
    tsmc = resolver.register("Taiwan Semiconductor Manufacturing", ticker="TSM", cik=1046179)
    assert resolver.resolve("Taiwan Semiconducter Manufacturing").id == tsmc.id


def test_resolver_creates_unknown_company() -> None:
    resolver = CompanyResolver()
    created = resolver.resolve("Some Private Supplier GmbH")
    assert created is not None
    assert created.cik is None
    assert resolver.resolve("Some Private Supplier", create=False) is not None


def test_resolve_without_create_returns_none_for_unknown() -> None:
    resolver = CompanyResolver()
    assert resolver.resolve("Completely Unknown Company", create=False) is None


def test_seed_from_ticker_map() -> None:
    resolver = CompanyResolver()
    resolver.seed_from_ticker_map(
        {
            "AAPL": {"ticker": "AAPL", "cik": 320193, "title": "Apple Inc."},
            "MSFT": {"ticker": "MSFT", "cik": 789019, "title": "MICROSOFT CORP"},
        }
    )
    assert resolver.resolve("Microsoft Corporation").cik == 789019


# Official SEC names end with the state of incorporation. Without removing
# it the filer "QUALCOMM INC/DE" did not merge with the Qualcomm
# that other filings mention - the database had two different nodes.
@pytest.mark.parametrize(
    ("official", "as_mentioned"),
    [
        ("QUALCOMM INC/DE", "Qualcomm Incorporated"),
        ("BERKSHIRE HATHAWAY INC /DE/", "Berkshire Hathaway Inc."),
        ("MICRON TECHNOLOGY INC /DE/", "Micron Technology, Inc."),
        ("HP INC /DE/", "HP Inc."),
    ],
)
def test_state_of_incorporation_suffix_is_stripped(official: str, as_mentioned: str) -> None:
    assert canonical_key(official) == canonical_key(as_mentioned)


def test_two_letter_word_at_the_end_is_not_mistaken_for_a_state() -> None:
    # Without a slash the suffix is part of the name.
    assert normalize_name("Banco BPI SA") == "banco bpi"
    assert normalize_name("Companhia Vale do Rio Doce") == "companhia vale do rio doce"


def test_resolver_merges_the_official_and_mentioned_forms() -> None:
    resolver = CompanyResolver()
    filer = resolver.register("QUALCOMM INC/DE", ticker="QCOM", cik=804328)
    assert resolver.resolve("Qualcomm Incorporated").id == filer.id
    assert len(resolver.companies) == 1


def test_amd_subsidiaries_stay_separate_from_the_parent() -> None:
    """These are genuinely different legal entities, not duplicates."""
    resolver = CompanyResolver()
    parent = resolver.register("Advanced Micro Devices, Inc.", ticker="AMD", cik=2488)
    for name in (
        "Advanced Micro Devices S.A.S.",
        "Advanced Micro Devices (Shanghai) Co., Ltd.",
        "Advanced Micro Devices Belgium N.V.",
    ):
        assert resolver.resolve(name).id != parent.id


# Loading the database was quadratic: register() ran a fuzzy lookup for every row
# against all previous ones. With 14,000 companies it took over 20 minutes,
# and it ran at the start of every batch. The S&P 500 run would never have finished.
def test_load_does_not_search_and_keeps_entities_separate() -> None:
    resolver = CompanyResolver()
    a = resolver.load("Acme Holdings 1 International LLC", company_id="acme-1")
    b = resolver.load("Acme Holdings 2 International LLC", company_id="acme-2")

    assert a.id != b.id
    assert len(resolver.companies) == 2


def test_load_is_fast_on_a_large_database() -> None:
    import time

    resolver = CompanyResolver()
    names = [f"Acme Holdings {i} International LLC" for i in range(4000)]
    started = time.time()
    for index, name in enumerate(names):
        resolver.load(name, company_id=f"acme-{index}")
    elapsed = time.time() - started

    assert len(resolver.companies) == 4000
    # register() took over 100 seconds for the same number.
    assert elapsed < 5, f"loading took {elapsed:.1f} s"


def test_load_fills_in_missing_identifiers() -> None:
    resolver = CompanyResolver()
    resolver.load("Apple Inc.", company_id="apple")
    resolver.load("Apple Inc.", ticker="AAPL", cik=320193, company_id="apple")

    apple = resolver.resolve("Apple Inc.")
    assert apple.ticker == "AAPL"
    assert apple.cik == 320193
    assert len(resolver.companies) == 1


def test_loaded_entities_are_findable_afterwards() -> None:
    """Loading must not weaken later lookups."""
    resolver = CompanyResolver()
    resolver.load("Taiwan Semiconductor Manufacturing Company Limited",
                  ticker="TSM", cik=1046179, company_id="taiwan semiconductor manufacturing")
    resolver.load("Fabrinet", company_id="fabrinet")

    assert resolver.resolve("TSMC").ticker == "TSM"
    assert resolver.resolve("Fabrinet", create=False) is not None
    # Fuzzy lookup still works after pre-filtering.
    assert resolver.resolve("Fabrinett").id == "fabrinet"


def test_fuzzy_prefilter_keeps_the_same_matches() -> None:
    """The length bound and quick_ratio are exact upper bounds, not heuristics."""
    resolver = CompanyResolver()
    target = resolver.register("Taiwan Semiconductor Manufacturing", ticker="TSM")
    for i in range(500):
        resolver.load(f"Unrelated Entity {i} Holdings", company_id=f"unrelated-{i}")

    assert resolver.resolve("Taiwan Semiconducter Manufacturing").id == target.id
    # A name of very different length does not match, as before.
    assert resolver.resolve("Taiwan", create=False) is None
