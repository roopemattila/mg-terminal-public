"""Chain earnings season and 8-K feed (analyze/chain_events.py)."""

from __future__ import annotations

import pandas as pd
import pytest

from mgterminal.analyze.chain_events import chain_events, chain_members, earnings_season


# --- chain_members ---------------------------------------------------------

def rel(source, target, kind, filing="f1", confidence=0.95, section="item1_business#1"):
    return {"source_id": source, "target_id": target, "type": kind, "filing_id": filing,
            "confidence": confidence, "section": section}


LISTED = {
    c: {"id": c, "name": c.upper() + " Inc", "ticker": c.upper(), "cik": i + 1, "sector": None}
    for i, c in enumerate(("nvda", "tsmc", "msft", "amd", "intc", "avgo"))
}


def test_chain_members_relations_and_priority():
    rows = [
        rel("nvda", "tsmc", "supplier"),
        rel("nvda", "tsmc", "competitor"),             # supplier wins
        rel("msft", "nvda", "supplier"),               # MSFT is NVDA's customer
        rel("nvda", "msft", "competitor"),             # customer beats competitor
        rel("nvda", "intc", "competitor"),
        rel("nvda", "amd", "competitor", confidence=0.5),                       # uncertain
        rel("nvda", "avgo", "competitor", section="item8_financial_statements"),  # notes
        rel("nvda", "private", "supplier"),            # unlisted
    ]
    members = chain_members(rows, "nvda", LISTED)
    assert [(m["ticker"], m["relation"]) for m in members] == [
        ("TSMC", "supplier"), ("MSFT", "customer"), ("INTC", "competitor"),
    ]
    first = members[0]
    assert set(first) >= {"id", "ticker", "cik", "name", "relation"}
    assert first["cik"] == 2 and first["name"] == "TSMC Inc" and first["id"] == "tsmc"


def test_chain_members_no_duplicates_when_both_supplier_and_customer():
    rows = [
        rel("nvda", "tsmc", "supplier"),
        rel("nvda", "tsmc", "customer", filing="f2"),
        rel("tsmc", "nvda", "supplier", filing="f3"),  # according to TSMC, NVDA supplies it
    ]
    members = chain_members(rows, "nvda", LISTED)
    assert [(m["ticker"], m["relation"]) for m in members] == [("TSMC", "supplier")]


def test_chain_members_accepts_generator_and_empty():
    rows = (r for r in [rel("nvda", "intc", "competitor")])
    assert [m["ticker"] for m in chain_members(rows, "nvda", LISTED)] == ["INTC"]
    assert chain_members([], "nvda", LISTED) == []


# --- earnings_season -------------------------------------------------------

DAYS = pd.bdate_range("2026-08-24", "2026-09-04")  # 10 trading days


def series(base, changes):
    """Price series: base, and from a day on a new level (changes = {day: level})."""
    out, level = [], base
    for d in DAYS:
        level = changes.get(d.strftime("%Y-%m-%d"), level)
        out.append(level)
    return out


CLOSE = pd.DataFrame({
    "SPY": series(500.0, {"2026-08-28": 505.0}),               # market +1% on 8/28
    "AAA": series(100.0, {"2026-08-28": 105.0}),               # +5 % 28.8.
    "BBB": series(20.0, {"2026-08-26": 19.0}),                 # -5 % 26.8.
    "EEE": series(50.0, {"2026-09-04": 51.0}),                 # +2% on the last day
}, index=DAYS)

TODAY = "2026-09-04"

FOCAL = [
    {"when": "2026-05-28T16:20:00-04:00", "eps_estimate": 1.0, "eps_actual": 1.1, "surprise_pct": 10.0},
    {"when": "2026-08-26T16:20:00-04:00", "eps_estimate": 1.2, "eps_actual": 1.3, "surprise_pct": 8.3},
    {"when": "2026-11-19T16:20:00-05:00", "eps_estimate": 1.4, "eps_actual": None, "surprise_pct": None},
]

MEMBERS = {
    # Reports after the focal, after the close -> reaction on 8/28 and 8/31
    "AAA": [{"when": "2026-08-27T16:05:00-04:00", "eps_actual": 2.0, "surprise_pct": 5.0}],
    # Same day as the focal but before the open -> not since-focal; reaction the same day
    "BBB": [
        {"when": "2026-05-20T08:00:00-04:00", "eps_actual": 0.5, "surprise_pct": 1.0},
        {"when": "2026-08-26T08:00:00-04:00", "eps_actual": 0.4, "surprise_pct": -2.0},
    ],
    # Latest realized before the focal; upcoming release known. EPS marked
    # in the future (bad data) must not count as a release.
    "CCC": [
        {"when": "2026-07-30T16:00:00-04:00", "eps_actual": 3.0, "surprise_pct": 4.0},
        {"when": "2026-09-10T16:00:00-04:00", "eps_actual": 3.1, "surprise_pct": 9.0},
        {"when": "2026-10-29T16:00:00-04:00", "eps_actual": None, "surprise_pct": None},
    ],
    "DDD": [],
    # Reported last night: only the reaction day so far (1 day)
    "EEE": [{"when": "2026-09-03T16:10:00-04:00", "eps_actual": 1.0, "surprise_pct": 3.0}],
    # No prices
    "FFF": [{"when": "2026-08-31T07:00:00-04:00", "eps_actual": 1.0, "surprise_pct": -1.0}],
}


@pytest.fixture
def season():
    return earnings_season(FOCAL, MEMBERS, CLOSE, today=TODAY)


def by_ticker(result):
    return {m["ticker"]: m for m in result["members"]}


def test_focal_last_and_next(season):
    assert season["focal"]["last"]["date"] == "2026-08-26"
    assert season["focal"]["last"]["surprise_pct"] == 8.3
    assert season["focal"]["next"]["date"] == "2026-11-19"


def test_since_focal_logic(season):
    m = by_ticker(season)
    assert m["AAA"]["reported_since_focal"]
    assert m["EEE"]["reported_since_focal"] and m["FFF"]["reported_since_focal"]
    # same day but before the focal's release (morning vs evening)
    assert not m["BBB"]["reported_since_focal"]
    assert not m["CCC"]["reported_since_focal"]
    assert not m["DDD"]["reported_since_focal"]


def test_future_dated_report_is_ignored_and_next_report(season):
    m = by_ticker(season)
    assert m["CCC"]["last_report"] == "2026-07-30"
    assert m["CCC"]["eps_surprise_pct"] == 4.0
    assert m["CCC"]["next_report"] == "2026-10-29"
    assert m["DDD"]["last_report"] is None and m["DDD"]["next_report"] is None
    assert m["DDD"]["reaction"] is None


def test_reaction_after_close_uses_next_day_and_subtracts_market(season):
    m = by_ticker(season)
    # AAA released on 8/27 at 16:05 -> reaction day 8/28: 5% - 1% market
    assert m["AAA"]["reaction"] == pytest.approx(0.05 - 0.01)
    assert m["AAA"]["reaction_days"] == 2


def test_reaction_before_open_uses_same_day(season):
    m = by_ticker(season)
    assert m["BBB"]["reaction"] == pytest.approx(-0.05)
    assert m["BBB"]["eps_surprise_pct"] == -2.0


def test_reaction_partial_window_and_missing_prices(season):
    m = by_ticker(season)
    assert m["EEE"]["reaction"] == pytest.approx(0.02)
    assert m["EEE"]["reaction_days"] == 1
    assert m["FFF"]["reaction"] is None and m["FFF"]["reaction_days"] == 0


def test_summary(season):
    s = season["summary"]
    assert s["reported_count"] == 3
    assert s["member_count"] == 6
    assert s["mean_surprise"] == pytest.approx((5.0 + 3.0 - 1.0) / 3)
    assert s["mean_reaction"] == pytest.approx((0.04 + 0.02) / 2)
    assert s["positive_share"] == pytest.approx(2 / 3)
    assert s["median_surprise"] == pytest.approx(3.0)


def test_member_order_since_focal_newest_first(season):
    order = [m["ticker"] for m in season["members"]]
    assert order[:3] == ["EEE", "FFF", "AAA"]
    assert order[3:] == ["BBB", "CCC", "DDD"]


def test_no_market_column_means_no_reactions():
    result = earnings_season(FOCAL, MEMBERS, CLOSE.drop(columns=["SPY"]), today=TODAY)
    assert all(m["reaction"] is None for m in result["members"])
    assert result["summary"]["mean_reaction"] is None
    assert result["summary"]["reported_count"] == 3


def test_empty_inputs():
    result = earnings_season([], {"AAA": MEMBERS["AAA"]}, pd.DataFrame(), today=TODAY)
    assert result["focal"] == {"last": None, "next": None}
    assert result["summary"]["reported_count"] == 0
    assert result["summary"]["mean_surprise"] is None
    assert result["summary"]["positive_share"] is None
    # prices missing entirely
    assert result["members"][0]["reaction"] is None
    none = earnings_season(FOCAL, {}, None, today=TODAY)
    assert none["members"] == [] and none["summary"]["member_count"] == 0


def test_today_before_focal_report_uses_previous():
    result = earnings_season(FOCAL, MEMBERS, CLOSE, today="2026-08-25")
    assert result["focal"]["last"]["date"] == "2026-05-28"
    # The 8/26 result is already in the data, so "next" is the first without a result
    assert result["focal"]["next"]["date"] == "2026-11-19"
    # AAA reports on 8/27, i.e. in the future -> not included yet
    assert by_ticker(result)["AAA"]["last_report"] is None


# --- chain_events ----------------------------------------------------------

def event(date, important=True, labels=("Earnings release",), url="u"):
    return {"date": date, "form": "8-K", "items": ["2.02"], "labels": list(labels),
            "important": important, "url": url}


EVENTS = {
    "TSMC": [event("2026-10-13"), event("2026-10-01", url="t1"), event("2026-07-13")],
    "MSFT": [event("2026-10-01", url="m1"), event("2026-09-15", important=False,
                                                    labels=("Other filing",))],
    "INTC": [event("2026-07-14", labels=("Management or board change",))],
    "AMD": [],
}
RELATIONS = {"TSMC": "supplier", "MSFT": "customer", "INTC": "competitor"}


def test_chain_events_window_and_order():
    out = chain_events(EVENTS, RELATIONS, today="2026-10-12")
    assert [(e["ticker"], e["date"]) for e in out] == [
        ("MSFT", "2026-10-01"), ("TSMC", "2026-10-01"), ("INTC", "2026-07-14"),
    ]
    assert out[0]["relation"] == "customer" and out[0]["url"] == "m1"
    assert set(out[0]) >= {"ticker", "relation", "date", "labels", "url", "important"}


def test_chain_events_important_filter():
    out = chain_events(EVENTS, RELATIONS, today="2026-10-12", important_only=False)
    assert ("MSFT", "2026-09-15") in [(e["ticker"], e["date"]) for e in out]
    assert len(out) == 4


def test_chain_events_days_and_unknown_relation():
    out = chain_events({"XYZ": [event("2026-10-05"), event("2026-10-01")]}, {},
                       today="2026-10-12", days=7)
    assert [e["date"] for e in out] == ["2026-10-05"]
    assert out[0]["relation"] == ""
    assert chain_events({}, {}, today="2026-10-12") == []
