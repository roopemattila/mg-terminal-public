"""Afternoon features: quarters/TTM, dependencies, event study,
insider trades, customer shares, segments, screening and dividends."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from mgterminal.analyze.concentration import find_disclosures, summarize
from mgterminal.analyze.exposure import dollar_exposure, simulate_shock
from mgterminal.analyze.market_stats import event_study, lead_lag, reaction_day, spillover
from mgterminal.analyze.screen import apply_screen, build_universe
from mgterminal.fetch.financials import parse_quarterly, parse_ttm, shares_outstanding
from mgterminal.fetch.insiders import insider_summary, parse_form4
from mgterminal.fetch.prices import dividend_summary
from mgterminal.fetch.segments import member_label, parse_segments


# --- quarters and TTM ------------------------------------------------------

def _row(start, end, val, form="10-Q", filed="2026-01-01", fy=2026, fp="Q1"):
    return {"start": start, "end": end, "val": val, "form": form, "filed": filed, "fy": fy, "fp": fp}


def _facts(rows, concept="NetIncomeLoss", shares=None):
    out = {"facts": {"us-gaap": {concept: {"units": {"USD": rows}}}}}
    if shares:
        out["facts"]["dei"] = {"EntityCommonStockSharesOutstanding": {"units": {"shares": shares}}}
    return out


YEAR = [  # fiscal year 2025: cumulative figures, Q4 only in the annual report
    _row("2025-01-01", "2025-03-31", 10),
    _row("2025-01-01", "2025-06-30", 25),
    _row("2025-01-01", "2025-09-30", 45),
    _row("2025-01-01", "2025-12-31", 70, form="10-K", fp="FY"),
    _row("2026-01-01", "2026-03-31", 30),
]


def test_quarters_from_cumulative_including_q4():
    q = parse_quarterly(_facts(YEAR))
    assert [(r["period_end"], r["net_income"]) for r in q] == [
        ("2025-03-31", 10), ("2025-06-30", 15), ("2025-09-30", 20),
        ("2025-12-31", 25), ("2026-03-31", 30)]


def test_ttm_is_last_four_quarters():
    ttm = parse_ttm(_facts(YEAR))
    assert ttm["basis"] == "TTM" and ttm["net_income"] == 15 + 20 + 25 + 30
    assert ttm["period_end"] == "2026-03-31"


def test_shares_outstanding_latest():
    rows = [{"end": "2026-01-01", "val": 100, "filed": "2026-01-05"},
            {"end": "2026-04-01", "val": 90, "filed": "2026-04-05"}]
    assert shares_outstanding(_facts(YEAR, shares=rows)) == 90


# --- dependencies in dollars and disruption ----------------------------------------

def rel(source, target, kind, share=None, year=2025):
    return {"source_id": source, "target_id": target, "type": kind, "share_pct": share,
            "fiscal_year": year, "evidence": f"{source}-{target}"}


REVENUES = {"supplier": {2025: 1000.0}, "big": {2025: 10_000.0}, "tier2": {2025: 500.0}}


def test_dollar_exposure_both_sides():
    out = dollar_exposure(rel("supplier", "big", "customer", 20), REVENUES)
    assert out["dollars"] == 200 and out["share_of_counterparty"] == 0.02
    assert dollar_exposure(rel("supplier", "big", "customer"), REVENUES)["dollars"] is None


def test_shock_upstream_two_steps():
    rows = [rel("supplier", "big", "customer", 20),   # supplier loses 20% if big stops
            rel("tier2", "supplier", "customer", 50)]  # tier2 is 50% dependent on supplier
    impacts = {i["company_id"]: i for i in simulate_shock(rows, "big", REVENUES)}
    assert impacts["supplier"]["loss"] == pytest.approx(0.20)
    assert impacts["tier2"]["loss"] == pytest.approx(0.10) and impacts["tier2"]["step"] == 2


def test_shock_downstream_unknown_share():
    impacts = simulate_shock([rel("big", "nvda", "supplier")], "nvda", REVENUES)
    assert impacts[0]["direction"] == "downstream" and impacts[0]["loss"] is None


# --- event study --------------------------------------------------------

def test_reaction_day_after_close_is_next_day():
    days = pd.DatetimeIndex(["2026-08-26", "2026-08-27", "2026-08-28"])
    assert reaction_day("2026-08-26T16:00:00-04:00", days) == pd.Timestamp("2026-08-27")
    assert reaction_day("2026-08-26T06:00:00-04:00", days) == pd.Timestamp("2026-08-26")


def test_event_study_and_spillover():
    days = pd.bdate_range("2026-01-01", periods=60)
    rng = np.random.default_rng(1)
    market = 100 * np.cumprod(1 + rng.normal(0, 0.001, 60))
    focal_r = rng.normal(0, 0.01, 60)
    follower_r = 0.5 * focal_r
    close = pd.DataFrame({
        "SPY": market,
        "F": market * np.cumprod(1 + focal_r),
        "X": market * np.cumprod(1 + follower_r),
    }, index=days)
    events = [d.strftime("%Y-%m-%dT06:00:00") for d in days[5:55:7]]
    cars = event_study(close, "F", events, window=1)
    stats = spillover(cars, "F", ["X"])
    assert len(cars) == len(events)
    assert stats[0]["beta"] == pytest.approx(0.5, abs=0.05)
    assert lead_lag(close, "F")[0]["same_day"] > 0.9


# --- insider trades ----------------------------------------------------------

FORM4 = """<?xml version="1.0"?><ownershipDocument>
<reportingOwner><reportingOwnerId><rptOwnerName>Doe Jane</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>1</isDirector><isOfficer>0</isOfficer></reportingOwnerRelationship>
</reportingOwner><aff10b5One>0</aff10b5One>
<nonDerivativeTable><nonDerivativeTransaction>
<transactionDate><value>2026-09-01</value></transactionDate>
<transactionCoding><transactionCode>P</transactionCode></transactionCoding>
<transactionAmounts><transactionShares><value>100</value></transactionShares>
<transactionPricePerShare><value>50</value></transactionPricePerShare>
<transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode></transactionAmounts>
<postTransactionAmounts><sharesOwnedFollowingTransaction><value>1100</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
</nonDerivativeTransaction></nonDerivativeTable></ownershipDocument>"""


def test_parse_form4_and_summary():
    (trade,) = parse_form4(FORM4)
    assert trade["code"] == "P" and trade["value"] == 5000 and trade["role"] == "Director"
    summary = insider_summary([trade], today="2026-10-01")
    assert summary["bought"] == 5000 and summary["net"] == 5000 and summary["buyers"] == 1


# --- customer shares -----------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("One customer accounted for 24% of our net revenue.", [("One customer", 24.0, True, False)]),
    ("Customer A accounted for 12% and Customer B accounted for 11% of total revenue.",
     [("Customer A", 12.0, True, False), ("Customer B", 11.0, True, False)]),
    ("sales to one direct customer represented 22% of total revenue",
     [("one direct customer", 22.0, True, False)]),
    ("Our three largest customers accounted for approximately 45% of net sales.",
     [("Our three largest customers", 45.0, False, False)]),
    ("No bottlers or customers represented 10% or more of our net operating revenues.",
     [("no single customer", 10.0, False, True)]),
    ("One customer accounted for 15% of accounts receivable.", []),
    ("Revenue from customers headquartered outside of the United States accounted for 31% of revenue.", []),
])
def test_concentration_regex(text, expected):
    assert [(d["who"], d["pct"], d["single"], d["none"]) for d in find_disclosures(text)] == expected


def test_concentration_summary():
    found = find_disclosures("One customer accounted for 24% of revenue. "
                             "Our two largest customers accounted for 40% of revenue.")
    assert summarize(found) == {"max_single_pct": 24.0, "max_group_pct": 40.0,
                                "none_above_pct": None, "count": 2}


# --- segmentit ----------------------------------------------------------------

SEGMENT_XML = """<?xml version="1.0"?>
<xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance" xmlns:xbrldi="http://xbrl.org/2006/xbrldi"
 xmlns:us-gaap="http://fasb.org/us-gaap/2025" xmlns:srt="http://fasb.org/srt/2025" xmlns:x="http://x">
 {contexts}
 <us-gaap:Revenues contextRef="tot" unitRef="usd">100</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="dc" unitRef="usd">80</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="compute" unitRef="usd">60</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="net" unitRef="usd">20</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="gaming" unitRef="usd">20</us-gaap:Revenues>
 <us-gaap:Revenues contextRef="seg" unitRef="usd">90</us-gaap:Revenues>
</xbrli:xbrl>"""


def _ctx(cid, axis=None, member=None, extra=""):
    seg = (f'<xbrli:segment><xbrldi:explicitMember dimension="{axis}">{member}</xbrldi:explicitMember>'
           f"{extra}</xbrli:segment>") if axis else ""
    return (f'<xbrli:context id="{cid}"><xbrli:entity>{seg}</xbrli:entity><xbrli:period>'
            "<xbrli:startDate>2025-01-01</xbrli:startDate><xbrli:endDate>2025-12-31</xbrli:endDate>"
            "</xbrli:period></xbrli:context>")


def test_segments_drop_rollups_and_allow_operating_segment_dim():
    product = "srt:ProductOrServiceAxis"
    neutral = ('<xbrldi:explicitMember dimension="srt:ConsolidationItemsAxis">'
               "us-gaap:OperatingSegmentsMember</xbrldi:explicitMember>")
    contexts = "".join([
        _ctx("tot"), _ctx("dc", product, "x:DataCenterMember"),
        _ctx("compute", product, "x:ComputeMember"), _ctx("net", product, "x:NetworkingMember"),
        _ctx("gaming", product, "x:GamingMember"),
        _ctx("seg", "us-gaap:StatementBusinessSegmentsAxis", "x:ComputeAndNetworkingSegmentMember", neutral),
    ])
    data = parse_segments(SEGMENT_XML.format(contexts=contexts))
    assert data["total_revenue"] == 100
    # Data Center (= Compute + Networking) is dropped; ties in alphabetical order.
    assert [r["label"] for r in data["product"]] == ["Compute", "Gaming", "Networking"]
    assert data["segment"][0]["label"] == "Compute & Networking"


def test_member_labels():
    assert member_label("aapl:IPhoneMember") == "iPhone"
    assert member_label("aapl:WearablesHomeandAccessoriesMember") == "Wearables Home & Accessories"
    assert member_label("country:TW") == "Taiwan"


# --- screening -----------------------------------------------------------------

def test_universe_and_screen():
    profiles = pd.DataFrame([
        {"cik": 1, "ticker": "AAA", "name": "A", "gics_sector": "Tech", "gics_sub_industry": "",
         "in_sp500": True, "sic": "3674", "sic_description": "", "owner_org": "06 Technology"},
        {"cik": 2, "ticker": "BBB", "name": "B", "gics_sector": None, "gics_sub_industry": None,
         "in_sp500": False, "sic": "6021", "sic_description": "", "owner_org": "02 Finance"},
    ])
    annual = pd.DataFrame([{"cik": 1, "fiscal_year": 2025, "revenue": 100.0, "revenue_growth": 0.3,
                            "gross_margin": 0.6, "operating_margin": 0.4, "net_margin": 0.3},
                           {"cik": 2, "fiscal_year": 2025, "revenue": 50.0, "revenue_growth": 0.05,
                            "gross_margin": None, "operating_margin": None, "net_margin": 0.2}])
    ttm = pd.DataFrame([{"cik": 1, "basis": "TTM", "revenue": 120.0, "net_income": 40.0,
                         "free_cash_flow": 30.0, "cash": 10.0, "long_term_debt": 0.0, "shares": 10.0},
                        {"cik": 2, "basis": "TTM", "revenue": 50.0, "net_income": 10.0,
                         "free_cash_flow": 5.0, "cash": 0.0, "long_term_debt": 0.0, "shares": None}])
    close = pd.DataFrame({"AAA": [100.0, 110.0], "BBB": [20.0, 19.0]})
    u = build_universe(profiles, annual, ttm, close, extra_shares={"BBB": 5.0})
    a = u.set_index("ticker").loc["AAA"]
    assert a["market_cap"] == 1100 and a["pe"] == pytest.approx(27.5)
    assert a["day_change"] == pytest.approx(0.1)
    assert u.set_index("ticker").loc["BBB", "sector"] == "Finance"
    hits = apply_screen(u, {"revenue_growth": 0.2, "pe": None}, sp500_only=False)
    assert list(hits["ticker"]) == ["AAA"]
    assert list(apply_screen(u, {"pe": 10.0})["ticker"]) == ["BBB"]  # P/E 9,5


def test_dividend_summary():
    history = [{"date": "2025-03-01", "amount": 1.0}, {"date": "2025-12-01", "amount": 1.0},
               {"date": "2026-03-01", "amount": 1.2}, {"date": "2026-09-01", "amount": 1.2}]
    out = dividend_summary(history, 100.0, today="2026-10-01")
    assert out["ttm"] == pytest.approx(3.4) and out["yield"] == pytest.approx(0.034)
    assert out["growth"] == pytest.approx(3.4 / 1.0 - 1)


def test_no_control_characters_in_sources():
    """A \b written through the command line has twice turned into a backspace character."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src"
    bad = [str(f) for f in root.rglob("*.py") if chr(8) in f.read_text(encoding="utf-8")]
    assert bad == []


# --- customer share validation -------------------------------------------------

from mgterminal.analyze.exposure import trusted_shares  # noqa: E402


def share_row(rel_id, target, pct, evidence, filing="f1"):
    return {"rel_id": rel_id, "type": "customer", "source_id": "rep", "target_id": target.lower(),
            "target_name": target, "share_pct": pct, "evidence": evidence, "filing_id": filing}


def test_trusted_shares_rules():
    rows = [
        # a combined share split across two customers -> rejected
        share_row("ttwo1", "Apple Inc.", 91.0, "Apple and Google accounted for 91% of net revenue."),
        share_row("ttwo2", "Alphabet Inc.", 91.0, "Apple and Google accounted for 91% of net revenue."),
        # a receivables share -> rejected
        share_row("mck", "CVS", 21.0, "CVS was approximately 21% of our total trade accounts receivable.", "f2"),
        # a real revenue share in the evidence -> accepted
        share_row("mas", "The Home Depot", 38.0, "Sales to The Home Depot accounted for 38% of net sales.", "f3"),
        # the same customer under two names is not a split
        share_row("pep1", "WALMART", 14.0, "sales to Walmart represented approximately 14% of our net revenue", "f4"),
        share_row("pep2", "Walmart Inc.", 14.0, "sales to Walmart represented approximately 14% of our net revenue", "f4"),
        # "each" allows the same share for several
        share_row("e1", "Sony", 11.0, "Sony and Microsoft each accounted for 11% of revenue.", "f5"),
        share_row("e2", "Microsoft", 11.0, "Sony and Microsoft each accounted for 11% of revenue.", "f5"),
        # revenue word before the percentage
        share_row("fang", "Vitol Inc.", 11.0, "four purchasers each accounted for more than 10% of our revenue: Vitol (11%).", "f6"),
        # no percentage in the evidence, but text extraction found the same share in the filing
        share_row("nv", "Customer 1", 22.0, "Customer 1 is a major direct customer.", "f7"),
    ]
    trusted = trusted_shares(rows, {"f7": {22.0}})
    assert trusted == {"mas", "pep1", "pep2", "e1", "e2", "fang", "nv"}


def test_dollar_exposure_respects_trusted():
    row = {**rel("supplier", "big", "customer", 20), "rel_id": "x"}
    assert dollar_exposure(row, REVENUES, trusted=set())["dollars"] is None
    assert dollar_exposure(row, REVENUES, trusted={"x"})["dollars"] == 200


def test_concentration_counts_each_customer_once():
    from mgterminal.analyze.graph import build_graph, customer_concentration

    rows = [{"rel_id": f"r{i}", "source_id": "mck", "target_id": "cvs", "type": "customer",
             "share_pct": 24.0, "evidence": "", "filing_id": "f", "fiscal_year": 2026} for i in range(3)]
    result = customer_concentration(build_graph(rows), "mck")
    assert result["customer_count"] == 1 and result["disclosed_share_pct"] == 24.0


# --- evening: chain, indicators, P/E history, DCF, debt ----------------------

from mgterminal.analyze.chain import (  # noqa: E402
    common_suppliers,
    country_summary,
    critical_suppliers,
    normalize_country,
    supplier_countries,
    supplier_index,
)
from mgterminal.ui.finance import dcf_value, pe_history, rsi, sma  # noqa: E402


CHAIN = [
    {"source_id": "nvda", "target_id": "tsmc", "type": "supplier"},
    {"source_id": "sk", "target_id": "nvda", "type": "customer"},   # SK names NVDA as a customer
    {"source_id": "amd", "target_id": "tsmc", "type": "supplier"},
    {"source_id": "tsmc", "target_id": "asml", "type": "supplier"},
    {"source_id": "nvda", "target_id": "amd", "type": "competitor"},
]


def test_supplier_index_both_directions():
    index = supplier_index(CHAIN)
    assert set(index["nvda"]) == {"tsmc", "sk"} and set(index["tsmc"]) == {"asml"}


def test_supplier_countries_two_steps_and_summary():
    countries = {"tsmc": "Taiwan", "sk": "South Korea"}
    rows = supplier_countries(supplier_index(CHAIN), "nvda", countries, depth=2)
    assert {(r["company_id"], r["step"]) for r in rows} == {("tsmc", 1), ("sk", 1), ("asml", 2)}
    summary = country_summary(rows)
    assert summary["by_step"][1] == {"Taiwan": 1, "South Korea": 1}
    assert summary["by_step"][2] == {"?": 1} and summary["coverage"] == 2 / 3


def test_common_and_critical_suppliers():
    index = supplier_index(CHAIN)
    shared = common_suppliers(index, "nvda", ["amd", "tsmc"])
    assert shared[0]["company_id"] == "amd" and shared[0]["shared"] == ["tsmc"]
    critical = critical_suppliers(index, {"nvda", "amd"})
    assert critical[0]["company_id"] == "tsmc" and critical[0]["count"] == 2
    assert critical[0]["self_reported"] == 2  # NVDA and AMD named it themselves


def test_normalize_country():
    assert normalize_country("Korea, Republic of") == "South Korea"
    assert normalize_country("TAIWAN") == "Taiwan"
    assert normalize_country(None) is None


def test_sma_and_rsi():
    close = pd.Series(range(1, 31), dtype=float)
    assert sma(close, 5).iloc[-1] == pytest.approx(28.0)
    assert rsi(close).iloc[-1] == pytest.approx(100.0)  # only gains
    falling = pd.Series(range(30, 0, -1), dtype=float)
    assert rsi(falling).iloc[-1] == pytest.approx(0.0)


def test_pe_history_uses_ttm_after_report_lag():
    quarters = [{"period_end": f"2025-{m:02d}-28", "net_income": 10.0} for m in (3, 6, 9, 12)]
    days = pd.bdate_range("2026-01-02", periods=60)
    close = pd.Series(100.0, index=days)
    pe = pe_history(close, quarters, shares=4.0, report_lag_days=45)
    # TTM = 40, market cap = 400 -> P/E 10, only 45 days after Q4 (2026-02-11)
    assert pe.index.min() >= pd.Timestamp("2026-02-11")
    assert pe.iloc[-1] == pytest.approx(10.0)


def test_dcf_value_and_guard():
    out = dcf_value(fcf=100.0, growth=0.0, years=5, terminal_growth=0.0, discount=0.10,
                    net_debt=0.0, shares=10.0)
    assert out["enterprise"] == pytest.approx(1000.0)  # flat 100 / 10% = 1000
    assert out["per_share"] == pytest.approx(100.0)
    assert dcf_value(100.0, 0.1, 5, 0.05, 0.05, 0.0, 10.0) is None


def test_leverage_derived():
    rows = [
        _row("2025-01-01", "2025-12-31", 70, form="10-K", fp="FY"),
    ]
    facts = _facts(rows, concept="OperatingIncomeLoss")
    g = facts["facts"]["us-gaap"]
    year = {"start": "2025-01-01", "end": "2025-12-31", "form": "10-K", "fp": "FY", "filed": "2026-02-01", "fy": 2025}
    point = {"end": "2025-12-31", "form": "10-K", "fp": "FY", "filed": "2026-02-01", "fy": 2025}
    g["NetIncomeLoss"] = {"units": {"USD": [{**year, "val": 50}]}}
    g["DepreciationDepletionAndAmortization"] = {"units": {"USD": [{**year, "val": 30}]}}
    g["InterestExpense"] = {"units": {"USD": [{**year, "val": 7}]}}
    g["LongTermDebt"] = {"units": {"USD": [{**point, "val": 200}]}}
    g["CashAndCashEquivalentsAtCarryingValue"] = {"units": {"USD": [{**point, "val": 20}]}}
    g["ShortTermInvestments"] = {"units": {"USD": [{**point, "val": 30}]}}
    from mgterminal.fetch.financials import parse_companyfacts
    (r,) = parse_companyfacts(facts)
    assert r["ebitda"] == 100 and r["net_debt"] == 150
    assert r["net_debt_ebitda"] == pytest.approx(1.5) and r["interest_coverage"] == pytest.approx(10.0)


# --- QA 2026-10-12: regression tests for fixed bugs ------------------------

def test_form4_other_issuer_is_ignored():
    other = FORM4.replace("<reportingOwner>", "<issuer><issuerCik>0000920760</issuerCik></issuer><reportingOwner>")
    assert parse_form4(other, issuer_cik=1067983) == []      # Berkshire's filing on Lennar shares
    own = FORM4.replace("<reportingOwner>", "<issuer><issuerCik>0001067983</issuerCik></issuer><reportingOwner>")
    assert len(parse_form4(own, issuer_cik=1067983)) == 1


def test_reaction_day_before_history_is_none():
    days = pd.DatetimeIndex(["2026-01-05", "2026-01-06"])
    assert reaction_day("2020-11-18T16:00:00-05:00", days) is None


def test_concentration_negation_anywhere_in_sentence_and_year():
    from mgterminal.analyze.concentration import period_year

    text = ("No customer or single group of customers under common control accounted for "
            "10% or more of our revenues.")
    assert all(d["none"] for d in find_disclosures(text))
    assert period_year("In fiscal year 2024, one customer accounted for 17% of revenues.") == 2024
    assert period_year("One customer accounted for 17% of revenues.") is None


def test_net_debt_unknown_when_investments_disappear():
    year = lambda y: {"start": f"{y}-01-01", "end": f"{y}-12-31", "form": "10-K", "fp": "FY",  # noqa: E731
                      "filed": f"{y + 1}-02-01", "fy": y}
    point = lambda y: {"end": f"{y}-12-31", "form": "10-K", "fp": "FY", "filed": f"{y + 1}-02-01", "fy": y}  # noqa: E731
    facts = {"facts": {"us-gaap": {
        "NetIncomeLoss": {"units": {"USD": [{**year(y), "val": 10} for y in (2024, 2025)]}},
        "LongTermDebt": {"units": {"USD": [{**point(y), "val": 100} for y in (2024, 2025)]}},
        "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [{**point(y), "val": 10} for y in (2024, 2025)]}},
        "ShortTermInvestments": {"units": {"USD": [{**point(2024), "val": 50}]}},
    }}}
    from mgterminal.fetch.financials import parse_companyfacts
    first, second = parse_companyfacts(facts)
    assert first["net_debt"] == 40 and second["net_debt"] is None


def test_quarter_outliers_and_negative_revenue_dropped():
    from mgterminal.fetch.financials import _clean_quarters
    q = {"2025-03-31": 5.0, "2025-06-30": 5.2, "2025-09-30": 5.4, "2025-12-31": 21.0, "2026-03-31": -1.0}
    assert set(_clean_quarters("revenue", q)) == {"2025-03-31", "2025-06-30", "2025-09-30"}
    growth = {"a": 6.0, "b": 7.0, "c": 13.0, "d": 18.0, "e": 22.0}  # NVIDIA-like growth is kept
    assert _clean_quarters("revenue", growth) == growth


def test_universe_prefers_yahoo_shares():
    profiles = pd.DataFrame([{"cik": 1, "ticker": "BRK-B", "name": "B", "gics_sector": "Fin",
                              "gics_sub_industry": "", "in_sp500": True, "sic": "", "sic_description": "",
                              "owner_org": ""}])
    ttm = pd.DataFrame([{"cik": 1, "basis": "TTM", "revenue": 1.0, "net_income": 1.0, "free_cash_flow": 1.0,
                         "cash": 0.0, "long_term_debt": 0.0, "shares": 1_000.0}])  # wrong SEC figure
    close = pd.DataFrame({"BRK-B": [500.0, 500.0]})
    u = build_universe(profiles, pd.DataFrame(), ttm, close, extra_shares={"BRK-B": 2_000_000.0})
    assert u.iloc[0]["market_cap"] == 1_000_000_000.0


def test_dividend_summary_step_raise_uses_current_level():
    """NVDA 2026: quarterly dividend $0.01 -> $0.25. The current level sets the yield."""
    history = [{"date": d, "amount": a} for d, a in (
        ("2025-03-12", 0.01), ("2025-06-11", 0.01), ("2025-09-11", 0.01), ("2025-12-04", 0.01),
        ("2026-03-11", 0.01), ("2026-06-04", 0.25), ("2026-09-10", 0.25))]
    out = dividend_summary(history, 200.0, today="2026-10-13")
    assert out["forward"] == pytest.approx(1.0)
    assert out["forward_yield"] == pytest.approx(0.005)
    assert out["last_change"] == {"date": "2026-06-04", "from": 0.01, "to": 0.25,
                                  "change": pytest.approx(24.0)}


def test_dividend_summary_steady_has_no_change():
    history = [{"date": d, "amount": 1.0} for d in
               ("2025-12-01", "2026-03-01", "2026-06-01", "2026-09-01")]
    out = dividend_summary(history, 100.0, today="2026-10-13")
    assert out["last_change"] is None and out["forward_yield"] == pytest.approx(0.04)
