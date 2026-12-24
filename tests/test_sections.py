"""Tests for sectioning."""

from __future__ import annotations

from mgterminal.parse.sections import (
    Section,
    chunk_section,
    extract_concentration_snippets,
    html_to_text,
    split_10k,
)

FILLER = " ".join(["The Company operates in a competitive environment."] * 40)

SAMPLE_10K = f"""
<html><body>
<p>TABLE OF CONTENTS</p>
<p>Item 1. Business ...... 4</p>
<p>Item 1A. Risk Factors ...... 12</p>
<p>Item 1. Business</p>
<p>The Company designs and manufactures smartphones. {FILLER}
Foxconn assembles a substantial majority of the Company's products in Asia. {FILLER}</p>
<p>Item 1A. Risk Factors</p>
<p>The Company competes with Samsung Electronics and Alphabet in several markets. {FILLER}</p>
<p>Item 2. Properties</p>
<p>The Company leases office space.</p>
</body></html>
"""


def test_html_to_text_strips_markup() -> None:
    text = html_to_text("<html><body><p>Hello <b>world</b></p><script>x=1</script></body></html>")
    assert "Hello world" in text
    assert "x=1" not in text


def test_split_10k_finds_items() -> None:
    names = {s.name for s in split_10k(SAMPLE_10K)}
    assert "item1_business" in names
    assert "item1a_risk_factors" in names


def test_split_10k_skips_table_of_contents_hit() -> None:
    business = next(s for s in split_10k(SAMPLE_10K) if s.name == "item1_business")
    # The table-of-contents line is short; the real section contains the actual text.
    assert "Foxconn" in business.text
    assert len(business.text) > 500


def test_split_10k_stops_at_next_item() -> None:
    business = next(s for s in split_10k(SAMPLE_10K) if s.name == "item1_business")
    assert "leases office space" not in business.text


def test_concentration_snippets_found() -> None:
    text = (
        "Nothing relevant here. " * 20
        + "One customer accounted for approximately 24% of our net revenue in fiscal 2024. "
        + "Nothing relevant here. " * 20
    )
    snippet = extract_concentration_snippets(text)
    assert snippet is not None
    assert "24%" in snippet


def test_concentration_returns_none_when_absent() -> None:
    assert extract_concentration_snippets("The Company leases office space." * 30) is None


def test_fallback_section_when_no_items_recognized() -> None:
    sections = split_10k("<html><body><p>" + "Plain annual report text. " * 200 + "</p></body></html>")
    assert [s.name for s in sections] == ["full_text_head"]


def test_chunk_section_splits_long_text() -> None:
    section = Section(name="item1_business", text="x" * 150_000)
    chunks = chunk_section(section, max_chars=60_000, overlap=1_000)
    assert len(chunks) == 3
    assert all(c.char_count <= 60_000 for c in chunks)
    assert chunks[0].name == "item1_business#1"


def test_chunk_section_leaves_short_text_alone() -> None:
    section = Section(name="item1_business", text="short")
    assert chunk_section(section) == [section]
