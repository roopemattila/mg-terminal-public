"""New parts of the company page: 8-K feed, profile, valuation and peer group."""

from __future__ import annotations

import pandas as pd

from mgterminal.analyze.valuation import (
    counterparties,
    peer_median,
    peer_rows,
    valuation,
)
from mgterminal.fetch.events import parse_events
from mgterminal.fetch.profile import parse_profile, same_industry
from mgterminal.ui.finance import (
    comparison_figure,
    format_multiple,
    format_price,
    normalize,
    period_return,
)


# --- 8-K -------------------------------------------------------------------

def submissions(*filings):
    keys = ("form", "items", "filingDate", "accessionNumber", "primaryDocument")
    return {"filings": {"recent": {k: [f[i] for f in filings] for i, k in enumerate(keys)}}}


def test_events_are_labelled_and_exhibits_ignored():
    data = submissions(
        ("8-K", "2.02,9.01", "2026-08-26", "0001045810-26-000073", "nvda.htm"),
        ("10-Q", "", "2026-08-26", "0001045810-26-000072", "q.htm"),
        ("8-K", "5.07", "2026-06-30", "0001045810-26-000056", "agm.htm"),
    )
    events = parse_events(data, 1045810)
    assert [e["labels"] for e in events] == [["Earnings release"], ["Shareholder vote results"]]
    assert events[0]["important"] and not events[1]["important"]
    assert events[0]["url"].endswith("/1045810/000104581026000073/nvda.htm")


def test_event_with_only_exhibits_or_unknown_item():
    data = submissions(
        ("8-K", "9.01", "2026-01-01", "1-1", "a.htm"),
        ("8-K/A", "6.03", "2026-01-02", "1-2", "b.htm"),
    )
    events = parse_events(data, 1)
    assert events[0]["labels"] == ["Filing"]
    assert events[1]["labels"] == ["Item 6.03"] and events[1]["form"] == "8-K/A"


def test_events_limit():
    data = submissions(*[("8-K", "8.01", f"2026-01-{d:02d}", f"1-{d}", "x.htm") for d in range(1, 30)])
    assert len(parse_events(data, 1, limit=5)) == 5


# --- profile -----------------------------------------------------------

def test_profile_dedupes_exchanges():
    profile = parse_profile({"sic": 6021, "sicDescription": "National Commercial Banks",
                             "exchanges": ["NYSE", "NYSE", "", "NYSE"]})
    assert profile["sic"] == "6021"
    assert profile["exchanges"] == ["NYSE"]


def test_same_industry():
    assert same_industry("3674", "3672")
    assert not same_industry("3674", "3571")
    assert not same_industry("", "3674")


# --- valuation --------------------------------------------------------------

FIN = [{"fiscal_year": 2025, "revenue": 200.0, "net_income": 50.0, "long_term_debt": 30.0,
        "cash": 10.0, "free_cash_flow": 40.0, "revenue_growth": 0.1, "gross_margin": 0.6,
        "operating_margin": 0.3, "net_margin": 0.25}]


def test_valuation_multiples():
    val = valuation(FIN, {"price": 11.0, "previous_close": 10.0, "market_cap": 1000.0})
    assert val["pe"] == 20.0
    assert val["enterprise_value"] == 1020.0
    assert abs(val["ev_sales"] - 5.1) < 1e-9
    assert abs(val["day_change"] - 0.1) < 1e-9
    assert val["fcf_yield"] == 0.04


def test_valuation_loss_making_has_no_pe_and_missing_quote():
    loss = [{**FIN[0], "net_income": -5.0}]
    assert valuation(loss, {"market_cap": 1000.0})["pe"] is None
    empty = valuation([], None)
    assert empty["market_cap"] is None and empty["pe"] is None


def rel(source, target, kind, filing="f1", confidence=0.9, section="item1_business#1"):
    return {"source_id": source, "target_id": target, "type": kind, "filing_id": filing,
            "confidence": confidence, "section": section}


LISTED = {c: {"id": c, "name": c.upper(), "ticker": c.upper()} for c in ("nvda", "amd", "tsmc", "msft", "intc")}


def test_counterparties_directions():
    rows = [
        rel("nvda", "tsmc", "supplier"),     # NVDA names TSMC as its supplier
        rel("msft", "nvda", "supplier"),     # MSFT names NVDA as its supplier -> customer
        rel("intc", "nvda", "customer"),     # INTC names NVDA as its customer -> supplier
        rel("amd", "nvda", "competitor"),
        rel("nvda", "amd", "competitor", filing="f2"),
        rel("nvda", "private", "competitor"),  # unlisted
    ]
    suppliers = {p["id"] for p in counterparties(rows, "nvda", "supplier", listed=LISTED)}
    customers = {p["id"] for p in counterparties(rows, "nvda", "customer", listed=LISTED)}
    competitors = counterparties(rows, "nvda", "competitor", listed=LISTED)
    assert suppliers == {"tsmc", "intc"}
    assert customers == {"msft"}
    assert [(p["id"], p["mentions"]) for p in competitors] == [("amd", 2)]


def test_peer_rows_drop_uncertain_and_footnote_competitors():
    rows = [
        rel("nvda", "amd", "competitor", confidence=0.9),
        rel("nvda", "msft", "competitor", confidence=0.5),
        rel("nvda", "intc", "competitor", section="item8_financial_statements#4"),
        rel("nvda", "tsmc", "supplier", confidence=0.5),  # other types unchanged
    ]
    kept = {(r["target_id"], r["type"]) for r in peer_rows(rows)}
    assert kept == {("amd", "competitor"), ("tsmc", "supplier")}


def test_peer_median_skips_missing():
    rows = [{"pe": 10.0, "market_cap": 1.0}, {"pe": None, "market_cap": 3.0}, {"pe": 30.0, "market_cap": 2.0}]
    med = peer_median(rows)
    assert med["pe"] == 20.0 and med["market_cap"] == 2.0 and med["ev_sales"] is None


# --- charts and formatting ---------------------------------------------------

def test_normalize_and_return():
    close = pd.Series([50.0, 55.0, 75.0])
    assert [round(v, 9) for v in normalize(close)] == [100.0, 110.0, 150.0]
    assert period_return(close) == 0.5
    assert period_return(pd.Series([1.0])) is None


def test_comparison_highlight_drawn_last():
    idx = pd.date_range("2026-01-01", periods=3)
    series = {"NVDA": pd.Series([1.0, 2.0, 3.0], index=idx), "AMD": pd.Series([2.0, 2.0, 2.0], index=idx)}
    fig = comparison_figure(series, "NVDA")
    assert [t.name for t in fig.data] == ["AMD", "NVDA"]


def test_multiple_and_price_format():
    assert format_multiple(38.24) == "38.2x"
    assert format_multiple(None) == "–"
    assert format_price(1234.5) == "$1,234.50"
