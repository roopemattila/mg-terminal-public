"""Parsing and formatting financial figures.

The synthetic data imitates pitfalls found in real SEC data:
a concept changing name, comparatives, restatements and quarterly figures
in the annual report.
"""

from __future__ import annotations

import pandas as pd

from mgterminal.fetch.financials import parse_companyfacts
from mgterminal.fetch.prices import yahoo_symbol
from mgterminal.ui.finance import (
    candlestick_figure,
    financials_table,
    format_money,
    format_pct,
    key_metrics,
)


def flow(start, end, val, fy, filed, form="10-K", fp="FY"):
    return {"start": start, "end": end, "val": val, "fy": fy, "fp": fp,
            "form": form, "filed": filed}


def instant(end, val, fy, filed):
    return {"end": end, "val": val, "fy": fy, "fp": "FY", "form": "10-K", "filed": filed}


def facts(**concepts):
    gaap = {}
    for name, rows in concepts.items():
        unit = "USD"
        gaap[name] = {"units": {unit: rows}}
    return {"facts": {"us-gaap": gaap}}


def test_concept_switch_is_merged_by_period():
    # Revenue changes concept in 2023.
    data = facts(
        RevenueFromContractWithCustomerExcludingAssessedTax=[
            flow("2021-01-01", "2021-12-31", 100, 2021, "2022-02-01"),
            flow("2022-01-01", "2022-12-31", 110, 2022, "2023-02-01"),
        ],
        Revenues=[
            flow("2023-01-01", "2023-12-31", 121, 2023, "2024-02-01"),
        ],
        NetIncomeLoss=[
            flow("2021-01-01", "2021-12-31", 10, 2021, "2022-02-01"),
            flow("2022-01-01", "2022-12-31", 11, 2022, "2023-02-01"),
            flow("2023-01-01", "2023-12-31", 12, 2023, "2024-02-01"),
        ],
    )
    rows = parse_companyfacts(data)
    assert [r["revenue"] for r in rows] == [100, 110, 121]
    assert abs(rows[2]["revenue_growth"] - 0.10) < 1e-9


def test_comparatives_do_not_duplicate_and_restatement_wins():
    # The 2023 report repeats the 2022 figure restated.
    data = facts(NetIncomeLoss=[
        flow("2022-01-01", "2022-12-31", 50, 2022, "2023-02-01"),
        flow("2022-01-01", "2022-12-31", 48, 2023, "2024-02-01"),
        flow("2023-01-01", "2023-12-31", 60, 2023, "2024-02-01"),
    ])
    rows = parse_companyfacts(data)
    assert [r["fiscal_year"] for r in rows] == [2022, 2023]
    assert rows[0]["net_income"] == 48


def test_quarters_inside_annual_report_are_ignored():
    data = facts(NetIncomeLoss=[
        flow("2023-10-01", "2023-12-31", 15, 2023, "2024-02-01"),  # Q4 10-K:ssa
        flow("2023-01-01", "2023-12-31", 60, 2023, "2024-02-01"),
        flow("2023-01-01", "2023-03-31", 14, 2023, "2023-05-01", form="10-Q", fp="Q1"),
    ])
    rows = parse_companyfacts(data)
    assert len(rows) == 1 and rows[0]["net_income"] == 60


def test_fiscal_year_follows_company_label_not_calendar():
    # As at NVIDIA the fiscal year ends in January: FY2025 = Feb 2024 - Jan 2025.
    data = facts(NetIncomeLoss=[
        flow("2024-01-29", "2025-01-26", 72, 2025, "2025-02-26"),
        flow("2024-01-29", "2025-01-26", 72, 2026, "2026-02-25"),
    ])
    rows = parse_companyfacts(data)
    assert rows[0]["fiscal_year"] == 2025


def test_instants_align_to_fiscal_year_end_and_fcf():
    data = facts(
        NetIncomeLoss=[flow("2023-01-01", "2023-12-31", 60, 2023, "2024-02-01")],
        NetCashProvidedByUsedInOperatingActivities=[
            flow("2023-01-01", "2023-12-31", 90, 2023, "2024-02-01")],
        PaymentsToAcquirePropertyPlantAndEquipment=[
            flow("2023-01-01", "2023-12-31", 25, 2023, "2024-02-01")],
        CashAndCashEquivalentsAtCarryingValue=[
            instant("2022-12-31", 300, 2023, "2024-02-01"),  # comparative
            instant("2023-12-31", 400, 2023, "2024-02-01"),
        ],
    )
    (row,) = parse_companyfacts(data)
    assert row["cash"] == 400
    assert row["free_cash_flow"] == 65


def test_missing_metrics_are_none_and_years_limit():
    data = facts(NetIncomeLoss=[
        flow(f"{y}-01-01", f"{y}-12-31", y, y, f"{y + 1}-02-01") for y in range(2015, 2025)
    ])
    rows = parse_companyfacts(data, years=5)
    assert [r["fiscal_year"] for r in rows] == [2020, 2021, 2022, 2023, 2024]
    assert rows[-1]["gross_profit"] is None and rows[-1]["gross_margin"] is None


def test_empty_facts():
    assert parse_companyfacts({"facts": {}}) == []


def test_formatting_is_english():
    assert format_money(130_497_000_000) == "130.5B"
    assert format_money(1_234_500_000_000) == "1.23T"
    assert format_money(-850_000_000) == "-850M"
    assert format_money(None) == "–"
    assert format_pct(0.6243) == "62.4%"


def test_table_drops_rows_company_never_reports():
    rows = [{"fiscal_year": 2024, "revenue": 100, "revenue_growth": None,
             "gross_margin": None, "net_income": 10}]
    table = financials_table(rows)
    assert list(table.columns) == ["FY2024"]
    assert "Revenue" in table.index
    assert "Bruttokate-%" not in table.index


def test_key_metrics_skip_missing():
    rows = [{"fiscal_year": 2025, "revenue": 1e9, "revenue_growth": 0.1,
             "operating_margin": None, "net_income": 1e8, "free_cash_flow": None,
             "cash": 5e8, "long_term_debt": None}]
    labels = [m[0] for m in key_metrics(rows)]
    assert labels == ["Revenue", "Net income", "Cash"]


def test_candlestick_has_price_and_volume():
    idx = pd.date_range("2026-01-05", periods=3, freq="D")
    prices = pd.DataFrame({"Open": [1, 2, 3], "High": [2, 3, 4], "Low": [0.5, 1, 2],
                           "Close": [2, 1.5, 3.5], "Volume": [10, 20, 30]}, index=idx)
    fig = candlestick_figure(prices)
    assert [t.type for t in fig.data] == ["candlestick", "bar"]


def test_yahoo_symbol():
    assert yahoo_symbol("BRK.B") == "BRK-B"
    assert yahoo_symbol("nvda") == "NVDA"


def test_bank_quarterly_revenue_uses_interest_plus_noninterest() -> None:
    """FITB's RevenueFromContract... was only fees ($20M/quarter); fixed as in the annual figures."""
    from mgterminal.fetch.financials import parse_quarterly

    def flow(val, start, end, form="10-Q"):
        return {"val": val, "start": start, "end": end, "form": form, "filed": "2026-08-01", "fy": 2026, "fp": "Q2"}

    facts = {"facts": {"us-gaap": {
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [flow(20e6, "2026-04-01", "2026-06-30")]}},
        "InterestIncomeExpenseNet": {"units": {"USD": [flow(1.5e9, "2026-04-01", "2026-06-30")]}},
        "NoninterestIncome": {"units": {"USD": [flow(0.8e9, "2026-04-01", "2026-06-30")]}},
        "NetIncomeLoss": {"units": {"USD": [flow(0.6e9, "2026-04-01", "2026-06-30")]}},
    }}}
    [q] = parse_quarterly(facts, quarters=1)
    assert q["revenue"] == 2.3e9
