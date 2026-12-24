"""Tests for rule-based Exhibit 21 parsing.

The exhibit is a table, not prose. With the language model Comcast's 1487 subsidiaries
took over half an hour and stopped at the token limit; the parser does the same
in milliseconds and completely.
"""

from __future__ import annotations

from mgterminal.parse.exhibit21 import parse_subsidiaries

# Apple's exhibit format: "Name | Jurisdiction |"
APPLE = """EX-21.1
Document
Exhibit 21.1
Subsidiaries of
Apple Inc.*
| | | | | |
| Jurisdiction
of Incorporation |
Apple Asia Limited | Hong Kong |
Apple Canada Inc. | Canada |
Apple Japan, Inc. | Japan |
"""

# Tesla's format: an extra empty cell between the name and the jurisdiction.
TESLA = """Exhibit 21.1
SUBSIDIARIES OF TESLA, INC.
Name of Subsidiary | | Jurisdiction of
Incorporation or Organization
|
Alabama Service LLC | | Delaware |
All EV Holdings, LLC | | Delaware |
Alset Transport GmbH | | Germany |
"""

# A wrapped cell seen at Apple: name and jurisdiction on different rows.
WRAPPED = """Exhibit 21.1
Apple Asia Limited | Hong Kong |
Apple Services Pte. Ltd.
| Singapore
Apple South Asia Pte. Ltd.
| Singapore
"""


def test_parses_a_simple_table() -> None:
    rows = parse_subsidiaries(APPLE, parent_name="Apple Inc.")
    assert [r.name for r in rows] == [
        "Apple Asia Limited",
        "Apple Canada Inc.",
        "Apple Japan, Inc.",
    ]
    assert rows[0].jurisdiction == "Hong Kong"


def test_parses_a_table_with_an_empty_middle_cell() -> None:
    rows = parse_subsidiaries(TESLA, parent_name="Tesla, Inc.")
    assert [r.name for r in rows] == [
        "Alabama Service LLC",
        "All EV Holdings, LLC",
        "Alset Transport GmbH",
    ]
    assert rows[2].jurisdiction == "Germany"


def test_joins_a_wrapped_cell() -> None:
    """The name and the jurisdiction can be on different rows.

    Without joining, two of Apple's subsidiaries were not found:
    neither row alone has both a name and a jurisdiction.
    """
    rows = parse_subsidiaries(WRAPPED, parent_name="Apple Inc.")
    names = [r.name for r in rows]
    assert "Apple Services Pte. Ltd." in names
    assert "Apple South Asia Pte. Ltd." in names
    assert len(rows) == 3


def test_header_rows_are_not_subsidiaries() -> None:
    rows = parse_subsidiaries(APPLE + TESLA, parent_name="Apple Inc.")
    names = [r.name.lower() for r in rows]
    assert not any("jurisdiction" in n for n in names)
    assert not any("name of subsidiar" in n for n in names)
    assert not any("exhibit" in n for n in names)


def test_parent_is_not_its_own_subsidiary() -> None:
    text = "Exhibit 21.1\nApple Inc. | California |\nApple Japan, Inc. | Japan |\n"
    rows = parse_subsidiaries(text, parent_name="Apple Inc.")
    assert [r.name for r in rows] == ["Apple Japan, Inc."]


def test_duplicate_lines_are_collapsed() -> None:
    text = "Apple Japan, Inc. | Japan |\nApple Japan, Inc. | Japan |\n"
    assert len(parse_subsidiaries(text)) == 1


def test_leading_html_junk_is_stripped() -> None:
    """In Comcast's exhibit the first name was '>NBBC, LLC'."""
    rows = parse_subsidiaries(">NBBC, LLC | DE |\n")
    assert rows[0].name == "NBBC, LLC"


def test_non_table_exhibit_yields_nothing() -> None:
    """Then the caller passes the exhibit to the language model."""
    prose = "The registrant has no significant subsidiaries as of the date hereof.\n"
    assert parse_subsidiaries(prose) == []


def test_evidence_is_the_verbatim_line() -> None:
    rows = parse_subsidiaries("Apple Japan, Inc. | Japan |\n")
    assert rows[0].evidence == "Apple Japan, Inc. | Japan |"


def test_absurdly_long_name_is_rejected() -> None:
    text = f"{'x' * 200} | Delaware |\n"
    assert parse_subsidiaries(text) == []


def test_numeric_noise_is_rejected() -> None:
    assert parse_subsidiaries("12 | 34 |\n| 5 |\n") == []


# Dominion Energy's format: every cell on its own row, separators in between.
CELL_STREAM = """|
Exhibit 21
|
Name
|
Jurisdiction of Incorporation
|
Name Under Which Business is Conducted
|
96WI 8ME LLC
|
Delaware
|
96WI 8ME LLC
|
Align RNG Arizona, LLC
|
Delaware
|
Align RNG Arizona, LLC
|
"""

# CVS's format: a list, jurisdiction in parentheses.
PAREN_LIST = """Exhibit 21.1
Subsidiaries of CVS Health Corporation
•CVS Foreign, Inc. (New York)
◦CVS Caremark Indemnity Ltd. (Bermuda)
◦CVS International, Inc. (Delaware)
•Aetna Inc. (Pennsylvania)
"""


def test_parses_a_cell_per_line_table() -> None:
    """The column count is read from the header row."""
    rows = parse_subsidiaries(CELL_STREAM, parent_name="Dominion Energy, Inc.")
    assert [r.name for r in rows] == ["96WI 8ME LLC", "Align RNG Arizona, LLC"]
    assert all(r.jurisdiction == "Delaware" for r in rows)


def test_parses_a_parenthesised_list() -> None:
    rows = parse_subsidiaries(PAREN_LIST, parent_name="CVS Health Corporation")
    assert [r.name for r in rows] == [
        "CVS Foreign, Inc.",
        "CVS Caremark Indemnity Ltd.",
        "CVS International, Inc.",
        "Aetna Inc.",
    ]
    assert rows[1].jurisdiction == "Bermuda"


def test_misaligned_columns_are_rejected() -> None:
    """Quality gate: if the split goes askew, the exhibit belongs to the language model.

    Split wrongly, company names end up in place of jurisdictions, and
    storing wrong data is worse than not extracting it.
    """
    skewed = """|
Name
|
Jurisdiction
|
Acme Holdings LLC
|
Beta Industries Inc.
|
Gamma Partners LLC
|
Delta Ventures Inc.
|
"""
    assert parse_subsidiaries(skewed) == []


def test_prose_exhibits_fall_through_to_the_model() -> None:
    """CSX and Darden are free text - and small, so the model is enough."""
    csx = (
        "Exhibit 21\nSubsidiaries of the Registrant\n"
        "As of December 31, 2025, the Registrant was the beneficial owner of 100%.\n"
        "CSX Transportation, Inc. (a Virginia corporation)\n"
    )
    # One hit is not enough: the strategy requires at least two rows.
    assert parse_subsidiaries(csx) == []


def test_strategies_are_tried_in_order() -> None:
    """The table form wins even if the text also has parentheses."""
    mixed = "Apple Japan, Inc. | Japan |\nApple Korea Limited | South Korea |\n"
    rows = parse_subsidiaries(mixed)
    assert [r.jurisdiction for r in rows] == ["Japan", "South Korea"]
