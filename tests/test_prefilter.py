"""Tests for the risk factor pre-filter: no network and no language model."""

from __future__ import annotations

import pytest

from mgterminal.config import Config
from mgterminal.extract.prefilter import (
    GAP_MARKER,
    PREFILTER_SECTIONS,
    company_candidates,
    prefilter_section,
    prefilter_text,
    split_paragraphs,
)
from mgterminal.fetch.edgar import Filing
from mgterminal.parse.sections import Section, split_10k
from mgterminal.pipeline import Pipeline
from mgterminal.store.db import Store

MACRO = (
    "Changes in interest rates, inflation and general economic conditions in the "
    "United States and globally could adversely affect demand for our products, "
    "increase our costs and reduce our profitability."
)
MACRO_2 = (
    "We are subject to complex and evolving laws and regulations regarding privacy "
    "and data protection, and any failure to comply could result in fines and harm "
    "to our reputation."
)
TSMC_LONG = (
    "We depend on Taiwan Semiconductor Manufacturing Company Limited to manufacture "
    "substantially all of our wafers."
)
TSMC_SHORT = "Substantially all of our wafers are manufactured by TSMC in Taiwan."
UNNAMED_CUSTOMER = "In fiscal 2025, one customer accounted for 24% of revenue."
COMPETITORS = (
    "Our competitors include Intel, Advanced Micro Devices and Broadcom, which have "
    "greater resources than we do."
)


def _risk(*paragraphs: str) -> Section:
    return Section(name="item1a_risk_factors", text="\n".join(paragraphs))


# ----------------------------------------------------------- individual rules


def test_macro_paragraph_has_no_candidates() -> None:
    assert company_candidates(MACRO) == []
    assert company_candidates(MACRO_2) == []


@pytest.mark.parametrize(
    "paragraph",
    [TSMC_LONG, TSMC_SHORT, UNNAMED_CUSTOMER, COMPETITORS,
     "We acquired 3SBio's license in 2025.",
     "In 2023, we entered into an agreement with T-Mobile to sell spectrum.",
     "BioNTech upfront fee (Note 3)",
     "At year end, J. Hyatt Brown owned 13% of our stock."],
)
def test_company_paragraphs_have_candidates(paragraph: str) -> None:
    assert company_candidates(paragraph, vocabulary=frozenset()) != []


def test_own_name_alone_is_not_a_candidate_but_subsidiary_is() -> None:
    own = frozenset({"entergy"})
    assert company_candidates("We expect Entergy to remain profitable.", own=own) == []
    assert company_candidates(
        "The plant is owned by Entergy Louisiana and operated by us.", own=own
    ) != []


def test_sentence_start_word_uses_vocabulary() -> None:
    vocabulary = frozenset({"changes", "upfront", "fee"})
    # "Changes" appears in lower case elsewhere -> an ordinary word.
    assert company_candidates("Changes could hurt us.", vocabulary=vocabulary) == []
    # "Evotec" never appears in lower case -> a proper noun candidate.
    assert company_candidates("Evotec upfront fee", vocabulary=vocabulary) != []


# ------------------------------------------------------------- whole section


def test_macro_paragraph_is_dropped_and_company_paragraphs_kept() -> None:
    text = "\n".join([MACRO, TSMC_LONG, MACRO_2, TSMC_SHORT])
    kept, stats = prefilter_text(text)
    assert MACRO not in kept
    assert MACRO_2 not in kept
    assert TSMC_LONG in kept
    assert TSMC_SHORT in kept
    assert stats.kept_paragraphs == 2
    assert stats.paragraphs == 4
    assert 0 < stats.dropped_share < 1


def test_order_is_preserved_and_gap_is_marked() -> None:
    text = "\n".join([TSMC_LONG, MACRO, COMPETITORS])
    kept, _ = prefilter_text(text)
    assert kept.index(TSMC_LONG) < kept.index(COMPETITORS)
    # A marker where text was cut, so a quote does not cross it.
    assert kept == "\n".join([TSMC_LONG, GAP_MARKER, COMPETITORS])


def test_unnamed_customer_share_survives() -> None:
    kept, _ = prefilter_text("\n".join([MACRO, UNNAMED_CUSTOMER, MACRO_2]))
    assert UNNAMED_CUSTOMER in kept


def test_wrapped_lines_form_one_paragraph() -> None:
    # Fixed line wrapping: the sentence continues on the next line.
    wrapped = (
        "DS Smith previously identified material weaknesses in its internal controls\n"
        "over financial reporting, that, if not properly remediated, could\n"
        "increase our costs."
    )
    assert len(split_paragraphs(wrapped)) == 1
    kept, _ = prefilter_text("\n".join([MACRO, wrapped]))
    assert wrapped in kept


def test_table_row_split_across_lines_is_kept_whole() -> None:
    table = "DaVinci Reinsurance Limited\n| | A+ / A\n| | | | 53 | | | 31 | |"
    kept, _ = prefilter_text("\n".join([MACRO, table, MACRO_2]))
    assert table in kept


def test_window_keeps_neighbours() -> None:
    text = "\n".join([MACRO, TSMC_LONG, MACRO_2])
    kept, _ = prefilter_text(text, window=1)
    assert kept == text


# ------------------------------------------------------- scope and flag


def test_flag_off_returns_section_unchanged() -> None:
    section = _risk(MACRO, TSMC_LONG, MACRO_2)
    assert prefilter_section(section, enabled=False) is section


def test_flag_on_filters_risk_factors() -> None:
    section = _risk(MACRO, TSMC_LONG, MACRO_2)
    filtered = prefilter_section(section, enabled=True)
    assert filtered.name == "item1a_risk_factors"
    assert filtered.text == TSMC_LONG


def test_only_risk_factors_are_ever_filtered() -> None:
    assert PREFILTER_SECTIONS == frozenset({"item1a_risk_factors"})


def test_customer_concentration_is_never_filtered() -> None:
    text = "\n".join([MACRO, UNNAMED_CUSTOMER, MACRO_2, "No customer exceeded 10% in 2024."])
    section = Section(name="customer_concentration", text=text)
    assert prefilter_section(section, enabled=True) is section


def test_exhibit21_is_never_filtered() -> None:
    text = "Subsidiaries of the Registrant\nName | Jurisdiction\nAcme Widgets | Delaware"
    section = Section(name="exhibit21_subsidiaries", text=text)
    assert prefilter_section(section, enabled=True) is section


@pytest.mark.parametrize("name", ["item1_business", "item7_mdna", "full_text_head"])
def test_other_sections_are_not_filtered(name: str) -> None:
    section = Section(name=name, text="\n".join([MACRO, MACRO_2]))
    assert prefilter_section(section, enabled=True) is section


def test_flag_reads_environment(monkeypatch) -> None:
    monkeypatch.delenv("MGT_PREFILTER", raising=False)
    assert Config.load().prefilter is False
    monkeypatch.setenv("MGT_PREFILTER", "1")
    assert Config.load().prefilter is True
    monkeypatch.setenv("MGT_PREFILTER", "0")
    assert Config.load().prefilter is False


# --------------------------------------------------------------- pipeline

FILING = Filing(
    cik=1045810,
    company_name="NVIDIA CORP",
    ticker="NVDA",
    form="10-K",
    accession="0001045810-26-000021",
    filing_date="2026-02-25",
    report_date="2026-01-25",
    primary_document="nvda-20260125.htm",
    fiscal_year=2026,
)

FILLER = " ".join([MACRO] * 4)


class _Edgar:
    def ticker_map(self):
        return {}

    def fetch_document(self, filing):
        return (
            "<html><body>"
            "<p>Item 1A. Risk Factors</p>"
            f"<p>{MACRO}</p><p>{TSMC_LONG}</p><p>{FILLER}</p><p>{MACRO_2}</p>"
            "<p>Item 2. Properties</p>"
            f"<p>{UNNAMED_CUSTOMER} {FILLER}</p>"
            "</body></html>"
        )

    def fetch_exhibit_21(self, filing):
        return None

    def close(self):
        pass


class _Extractor:
    def __init__(self) -> None:
        self.sections: list[Section] = []

    def extract_sections(self, sections, **kwargs):
        self.sections = list(sections)
        return []


def _run(tmp_path, *, prefilter: bool) -> dict[str, str]:
    config = Config(
        sec_user_agent="Test User test@example.com",
        anthropic_api_key="test",
        anthropic_model="claude-opus-5",
        db_path=tmp_path / "test.duckdb",
        cache_dir=tmp_path / "cache",
        sec_rate_limit=8.0,
        prefilter=prefilter,
    )
    extractor = _Extractor()
    pipe = Pipeline(
        config=config,
        edgar=_Edgar(),
        extractor=extractor,
        store=Store(tmp_path / "test.duckdb", config=config),
    )
    try:
        result = pipe.process_filing(FILING)
    finally:
        pipe.close()
    assert result.error is None
    return {s.name: s.text for s in extractor.sections}


def test_pipeline_without_flag_passes_sections_unchanged(tmp_path) -> None:
    sections = _run(tmp_path, prefilter=False)
    html = _Edgar().fetch_document(FILING)
    expected = {s.name: s.text for s in split_10k(html)}
    assert sections == expected
    assert MACRO in sections["item1a_risk_factors"]


def test_pipeline_with_flag_filters_only_risk_factors(tmp_path) -> None:
    sections = _run(tmp_path, prefilter=True)
    risk = sections["item1a_risk_factors"]
    assert TSMC_LONG in risk
    assert MACRO_2 not in risk
    assert FILLER not in risk
    # Customer concentration passes untouched.
    html = _Edgar().fetch_document(FILING)
    expected = {s.name: s.text for s in split_10k(html)}
    assert sections["customer_concentration"] == expected["customer_concentration"]
    assert UNNAMED_CUSTOMER in sections["customer_concentration"]
