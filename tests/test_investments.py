"""Tests for the investment row rule layer (analyze/investments.py).

The examples are from real data (relationships table, 2026-10-13).
"""

from __future__ import annotations

import pytest

from mgterminal.analyze.investments import (
    OK,
    OTHER,
    PORTFOLIO,
    REVERSED,
    classify_investment,
    review_relationships,
)
from mgterminal.extract.schema import Relationship
from mgterminal.resolve.names import Company
from mgterminal.store.db import Store


def _row(source: str, target: str, evidence: str, **extra) -> dict:
    row = {
        "rel_id": f"{source}-{target}",
        "source_id": source.lower(),
        "source_name": source,
        "target_id": target.lower(),
        "target_name": target,
        "type": "investment",
        "evidence": evidence,
        "section": "item8_financial_statements#1",
    }
    row.update(extra)
    return row


# --- Investment portfolio ------------------------------------------------------------

CINF_LARGEST = (
    "The five largest holdings in our common stock portfolio were Apple, Microsoft "
    "(Nasdaq:MSFT), Broadcom Inc. (Nasdaq:AVGO), JPMorgan Chase & Co (NYSE:JPM) and "
    "Lam Research Corporation (Nasdaq:LRCX), which had a combined fair value of"
)


@pytest.mark.parametrize("target", ["Microsoft Corporation", "Lam Research Corporation"])
def test_insurer_stock_portfolio_is_portfolio(target: str) -> None:
    row = _row("Cincinnati Financial Corp", target, CINF_LARGEST)
    assert classify_investment(row) == PORTFOLIO


def test_largest_single_common_stock_investment_is_portfolio() -> None:
    row = _row(
        "Cincinnati Financial Corp", "Apple Inc.",
        "At year-end 2025, Apple Inc. (Nasdaq:AAPL) was our largest single common stock "
        "investment, comprising 7.7% of our publicly traded common stock portfolio and "
        "3.1% of the entire investment portfolio.",
    )
    assert classify_investment(row) == PORTFOLIO


def test_private_equity_fund_holding_is_portfolio() -> None:
    row = _row(
        "KKR & Co. Inc.", "Seiyu Group",
        "realized proceeds from the sale of our investments in Seiyu Group "
        "(consumer products sector) held by Asian Fund IV",
    )
    assert classify_investment(row) == PORTFOLIO


def test_corporate_bond_exposure_is_portfolio() -> None:
    row = _row(
        "Chubb Limited", "Citigroup Inc.",
        "The following table presents our 10 largest global exposures to corporate bonds "
        "by fair value at December 31, 2025:",
    )
    assert classify_investment(row) == PORTFOLIO


def test_weak_portfolio_cue_far_from_target_stays_ok() -> None:
    """Oracle's Ampere sale mentions "investment portfolio" about something else."""
    row = _row(
        "Oracle Corporation", "Ampere Computing Holdings LLC",
        "Our non-operating income, net increased by $3.5 billion in reported currency in "
        "fiscal 2026 relative to fiscal 2025 primarily due to a $2.7 billion gain from the "
        "sale of our investment in Ampere Computing Holdings LLC (Ampere), a $380 million "
        "gain from other investments, net, a $205 million increase in gains from our "
        "investment portfolio related to our deferred compensation plan",
    )
    assert classify_investment(row) == OK


def test_held_by_third_party_investors_is_not_a_fund() -> None:
    row = _row(
        "Arch Capital Group Ltd.", "Greysbridge Holdings Ltd.",
        "As of December 31, 2025, the Company owns 30% of Greysbridge, compared to 40% at "
        "December 31, 2024, with the remaining interests held by third party investors.",
    )
    assert classify_investment(row) == OK


# --- Wrong direction --------------------------------------------------------------

COHR = (
    "On March 2, 2026, NVIDIA made a $2 billion investment in the Company through the "
    "purchase of shares of the Company's Common Stock."
)
SNPS = (
    "In December 2025, we entered into a securities purchase agreement for a private "
    "placement with NVIDIA Corporation, pursuant to which we sold an aggregate of "
    "approximately 4.8 million shares of our common stock at a price of $414.79 per "
    "share for net proceeds of $2.0 billion."
)
LITE = (
    "On March 2, 2026, we completed the issuance and sale of approximately 2.9 million "
    "shares of our Series A Convertible Preferred Stock, par value $0.001 per share "
    "(the “Preferred Stock”) to NVIDIA Corporation (“NVIDIA”), in a "
    "private placement pursuant to a Securities Purchase Agreement."
)


@pytest.mark.parametrize(
    "source, evidence",
    [
        ("Coherent Corp.", COHR),
        ("Synopsys Inc", SNPS),
        ("Lumentum Holdings Inc.", LITE),
        ("Coherent Corp.", "the $2 billion in proceeds from the issuance of Common Stock "
                           "to NVIDIA, net of fees"),
    ],
)
def test_nvidia_investing_in_reporter_is_reversed(source: str, evidence: str) -> None:
    assert classify_investment(_row(source, "NVIDIA CORP", evidence)) == REVERSED


def test_holder_of_our_shares_is_reversed() -> None:
    row = _row("KeyCorp", "Scotia Bank",
               "Scotiabank holds approximately 14.9% of our issued and outstanding common shares.")
    assert classify_investment(row) == REVERSED


def test_shares_held_by_target_passive_is_reversed() -> None:
    row = _row(
        "Kraft Heinz Co", "Berkshire Hathaway Inc.",
        "requiring us to register for resale under the Securities Act all registrable "
        "shares held by Berkshire Hathaway, which represents all shares of our common "
        "stock held by Berkshire Hathaway",
    )
    assert classify_investment(row) == REVERSED


def test_selling_our_holding_of_target_shares_is_not_reversed() -> None:
    """"our ABI ordinary shares to ABI" - selling the target's own shares."""
    row = _row("Altria Group, Inc.", "ABI",
               "We sold $200 million of our ABI ordinary shares (approximately 3.3 million "
               "ordinary shares) to ABI in a private transaction.")
    assert classify_investment(row) == OK


def test_our_shares_of_target_stock_is_not_reversed() -> None:
    row = _row("Biogen Inc.", "Sage",
               "In July 2025 Sage was acquired by Supernus. Prior to this acquisition, we "
               "disposed of all of our shares of Sage common stock in a block trade.")
    assert classify_investment(row) != REVERSED


def test_reporter_investing_through_private_placement_is_not_reversed() -> None:
    row = _row(
        "Sandisk Corp", "Nanya Technology Corporation",
        "On March 25, 2026, the Company entered into a Private Placement Subscription "
        "Agreement (the “Equity Investment Agreement”) with Nanya, pursuant to which "
        "the Company agreed to make a strategic equity investment in Nanya through a "
        "private placement of Nanya common stock (the “Transaction”).",
    )
    assert classify_investment(row) == OK


def test_subsidiary_issuing_to_parent_is_not_reversed() -> None:
    """Dominion's filing: a subsidiary issues shares to the parent - the target is the issuer."""
    row = _row("Dominion Energy, Inc", "Virginia Power",
               "In 2025, Virginia Power issued 49,636 shares of its common stock to "
               "Dominion Energy for $3.5 billion.")
    assert classify_investment(row) == OK


# --- A genuine stake stays ----------------------------------------------------------

@pytest.mark.parametrize(
    "source, target, evidence",
    [
        ("Phillips 66", "WRB", "Equity in earnings of affiliates reflects our equity method "
                               "investment in WRB and equity earnings from CPChem."),
        ("Advanced Micro Devices", "THATIC JV",
         "We hold a 15% equity interest in the THATIC JV, a joint venture."),
        ("Newmont Corp", "NGM", "Newmont USA's primary investments are comprised of its "
                                "38.5% interest in NGM."),
        ("Travelers Companies", "Fidelis", "The Company also has a minority investment in Fidelis."),
        ("Microsoft Corp", "OPENAI", "Other income (expense), net included $6.5 billion of net "
                                    "gains from investments in OpenAI."),
    ],
)
def test_genuine_stake_stays_ok(source: str, target: str, evidence: str) -> None:
    assert classify_investment(_row(source, target, evidence)) == OK


def test_other_types_pass_through() -> None:
    row = _row("Cincinnati Financial Corp", "Apple Inc.", CINF_LARGEST, type="supplier")
    assert classify_investment(row) == OK
    assert review_relationships([row]) == [row]


# --- No ownership ("other") ----------------------------------------------------

def test_royalty_partner_is_other() -> None:
    row = _row("Biogen Inc.", "IONIS",
               "We make royalty payments to Ionis on annual worldwide net sales of QALSODY "
               "using a tiered royalty rate between 11.0% and 15.0%.")
    assert classify_investment(row) == OTHER


def test_generic_target_is_other() -> None:
    row = _row("BXP, Inc.", "joint ventures",
               "a joint venture in which the Company has a 50% ownership interest, "
               "completed the sale of Beach Cities Media Campus")
    assert classify_investment(row) == OTHER


def test_bought_out_remaining_interest_is_other() -> None:
    row = _row("Charles River Laboratories", "Vital River",
               "Payment of $19.1 million for the remaining 8% equity interest in Vital River")
    assert classify_investment(row) == OTHER


def test_future_buyout_stays_ok() -> None:
    row = _row("Bio-Techne Corp", "Wilson Wolf Corporation",
               "Bio-Techne also obtained a 19.9% ownership stake in Wilson Wolf and will "
               "acquire the remaining ownership no later than the end of calendar year 2027.")
    assert classify_investment(row) == OK


def test_exhibit21_with_percentage_stays_ok() -> None:
    row = _row("Ameren Corp", "STARS Alliance, LLC",
               "STARS Alliance, LLC (25% interest) | | Delaware",
               section="exhibit21_subsidiaries")
    assert classify_investment(row) == OK


def test_named_fund_is_not_generic() -> None:
    row = _row("Ventas, Inc.", "The Ventas Fund",
               "the Ventas Fund acquired three senior housing communities.")
    assert classify_investment(row) == OK


# --- review_relationships -------------------------------------------------------

def test_review_drops_portfolio_and_reverses_direction() -> None:
    portfolio = _row("Cincinnati Financial Corp", "Microsoft Corporation", CINF_LARGEST)
    reversed_row = _row("Coherent Corp.", "NVIDIA CORP", COHR)
    genuine = _row("Phillips 66", "WRB", "our equity method investment in WRB")
    out = review_relationships([portfolio, reversed_row, genuine])

    assert [r["rel_id"] for r in out] == [reversed_row["rel_id"], genuine["rel_id"]]
    fixed = out[0]
    # owner = "target owns a stake in source"; source stays the reporter.
    assert fixed["type"] == "owner"
    assert fixed["source_name"] == "Coherent Corp."
    assert fixed["target_name"] == "NVIDIA CORP"
    assert fixed["reviewed"] == "reversed"
    # The original row does not change.
    assert reversed_row["type"] == "investment"
    assert "reviewed" not in out[1]


# --- Store-integraatio ---------------------------------------------------------

@pytest.fixture()
def store(tmp_path) -> Store:
    db = Store(tmp_path / "inv.duckdb")
    yield db
    db.close()


def _insert(store: Store, source_id: str, target_id: str, evidence: str) -> None:
    store.insert_relationship(
        Relationship(
            source="x", target="y", relation_type="investment", evidence_text=evidence,
            confidence=0.9, filing_id=f"f-{source_id}", fiscal_year=2025,
            section="item8_financial_statements",
        ),
        source_id=source_id, target_id=target_id,
    )


def test_store_reviewed_flag(store: Store) -> None:
    for cid, name in [("cinf", "Cincinnati Financial Corp"), ("msft", "Microsoft Corporation"),
                      ("cohr", "Coherent Corp."), ("nvda", "NVIDIA CORP"),
                      ("psx", "Phillips 66"), ("wrb", "WRB")]:
        store.upsert_company(Company(id=cid, name=name))
    _insert(store, "cinf", "msft", CINF_LARGEST)
    _insert(store, "cohr", "nvda", COHR)
    _insert(store, "psx", "wrb", "Equity earnings reflect our equity method investment in WRB.")

    raw = store.relationships(reviewed=False)
    assert len(raw) == 3
    assert {r["type"] for r in raw} == {"investment"}

    reviewed = store.relationships()
    assert len(reviewed) == 2
    by_source = {r["source_id"]: r for r in reviewed}
    assert "cinf" not in by_source
    assert by_source["cohr"]["type"] == "owner"
    assert by_source["cohr"]["target_id"] == "nvda"
    assert by_source["psx"]["type"] == "investment"
    # The database did not change.
    assert store.stats()["relationships"] == 3
