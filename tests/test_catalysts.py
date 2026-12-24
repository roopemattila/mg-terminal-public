"""Catalyst calendar (analyze/catalysts.py): parsers and calculations without fetches."""

from __future__ import annotations

from datetime import date

import pandas as pd

from mgterminal.analyze import catalysts as cat
from mgterminal.analyze.catalysts import (
    calendar_for,
    chain_catalysts,
    company_catalysts,
    filing_deadlines,
    lockup_events,
    market_events,
    parse_lockup_days,
    parse_lockup_schedule,
    parse_meeting_date,
    parse_prospectus_date,
)

TODAY = "2026-10-12"


# --- lock-up -------------------------------------------------------------------

def test_lockup_days_numeric_phrase():
    text = ("Lock-up Agreements. We have agreed with the underwriters that during the period of "
            "180 days after the date of this prospectus, without the prior written consent ...")
    assert parse_lockup_days(text) == 180


def test_lockup_days_words_with_parenthesis():
    text = ("Each of our officers has entered into a lock-up agreement pursuant to which, for a "
            "period of one hundred eighty (180) days after the date of this prospectus, ...")
    assert parse_lockup_days(text) == 180


def test_lockup_days_hyphenated_form_and_line_break():
    text = "shares subject to the 90-day lock-\nup period will become eligible for sale"
    assert parse_lockup_days(text) == 90


def test_lockup_days_ignores_option_and_stage_mentions():
    text = ("The underwriters have an option, exercisable for 30 days after the date of this "
            "prospectus, to purchase additional shares. Lock-up: during the period of 180 days "
            "after the date of this prospectus, subject to exceptions. On or after March 18, 2027 "
            "(the date that is 280 days after the date of this prospectus) 10% may be "
            "Transferred. The 180-day lock-up period ends.")
    assert parse_lockup_days(text) == 180


def test_lockup_days_without_lockup_context():
    assert parse_lockup_days("The warrants expire 180 days after the date of this prospectus.") \
        is None
    assert parse_lockup_days("") is None


def test_lockup_days_majority_wins():
    text = ("The 180-day lock-up applies to holders. The 180-day lock-up period. "
            "Our CEO is subject to a 365-day lock-up.")
    assert parse_lockup_days(text) == 180


def test_prospectus_date():
    assert parse_prospectus_date("... Prospectus Dated June 11, 2026. Table of Contents") \
        == "2026-06-11"
    assert parse_prospectus_date("The date of this prospectus is Sept. 3, 2025.") == "2025-09-03"
    assert parse_prospectus_date("no date here") is None


SCHEDULE = (
    "Lock-up. During the period of 180 days after the date of this prospectus, subject to "
    "certain exceptions ... | August 20, 2026 (70th day after the date of this prospectus) | "
    "| Up to 319.0 million shares of Class A common stock, representing 7% of the shares "
    "subject to the 180-day lock-up period. | October 24, 2026 (135th day after the date of "
    "this prospectus) | | Up to 328.4 million shares, representing 7% of the shares. | "
    "on or after the second full trading day immediately following the public release of our "
    "quarterly financial results for the quarter ended September 30, 2026, up to an "
    "additional 28% of the shares may be Transferred; on or after December 8, 2026 (the date "
    "that is 180 days after the date of this prospectus), all of the shares may be Transferred."
    " Prospectus Dated June 11, 2026."
)


def test_lockup_schedule_dated_and_earnings_linked():
    stages = parse_lockup_schedule(SCHEDULE)
    dated = [s for s in stages if "date" in s]
    assert [s["date"] for s in dated] == ["2026-08-20", "2026-10-24", "2026-12-08"]
    assert dated[0]["day"] == 70 and "319.0 million" in dated[0]["detail"]
    linked = [s for s in stages if "after_period" in s]
    assert linked == [{"after_period": "2026-09-30", "detail": "28% of locked shares"}]


def test_lockup_events_spacex_like():
    events = lockup_events(SCHEDULE, ticker="SPCX", filing_date="2026-06-12",
                           today=date(2026, 10, 12), horizon_days=120,
                           earnings_events=[{"date": "2026-11-05"}])
    by_type = {}
    for e in events:
        by_type.setdefault(e["type"], []).append(e)
    main = by_type["lockup"][0]
    # The prospectus date (6/11), not the filing date (6/12): 6/11 + 180 days = 12/8.
    assert main["date"] == "2026-12-08" and main["certainty"] == "estimate"
    stages = sorted(e["date"] for e in by_type["lockup_stage"])
    # 8/20 has passed; 10/24 is a Saturday; earnings Thu 11/5 -> 2nd trading day Mon 11/9.
    assert stages == ["2026-10-24", "2026-11-09"]
    sat = next(e for e in by_type["lockup_stage"] if e["date"] == "2026-10-24")
    assert "2026-10-26" in sat["detail"]


def test_lockup_without_partial_releases_is_confirmed():
    text = "Lock-up. For a period of 90 days after the date of this prospectus, without consent."
    events = lockup_events(text, ticker="X", filing_date="2026-09-01", today=date(2026, 10, 12),
                           horizon_days=120)
    assert len(events) == 1 and events[0]["date"] == "2026-11-30"
    assert events[0]["certainty"] == "confirmed"


def test_lockup_leap_year():
    text = "Lock-up. During the period of 180 days after the date of this prospectus."
    # 2028 is a leap year: 2028-01-01 + 180 days = 2028-06-29 (not 6/30).
    events = lockup_events(text, ticker="X", filing_date="2028-01-01", today=date(2028, 1, 2),
                           horizon_days=365)
    assert events[0]["date"] == "2028-06-29"


def test_lockup_past_expiry_dropped():
    text = "Lock-up. During the period of 90 days after the date of this prospectus."
    assert lockup_events(text, ticker="X", filing_date="2026-01-02", today=date(2026, 10, 12),
                         horizon_days=120) == []


# --- annual meeting ---------------------------------------------------------------

def test_meeting_date_held_on():
    text = ("NOTICE OF 2026 ANNUAL MEETING. The Annual Meeting of Shareholders will be held "
            "virtually on Tuesday, December 15, 2026, at 9:00 a.m. Pacific Time.")
    assert parse_meeting_date(text, today=TODAY) == "2026-12-15"


def test_meeting_date_on_form_and_abbreviation():
    text = "the annual meeting of stockholders of Acme Inc. on Thursday, Nov. 5, 2026 at 10 a.m."
    assert parse_meeting_date(text, today=TODAY) == "2026-11-05"


def test_meeting_date_table_form():
    text = "MEETING INFORMATION Date: Friday, January 8, 2027 Time: 8:00 a.m."
    assert parse_meeting_date(text, today=TODAY) == "2027-01-08"


def test_meeting_in_past_returns_none():
    text = "The annual meeting will be held on May 19, 2026."
    assert parse_meeting_date(text, today=TODAY) is None


def test_meeting_today_counts():
    assert parse_meeting_date("will be held on October 12, 2026", today=TODAY) == "2026-10-12"


# --- deadlines -----------------------------------------------------------------

def test_deadlines_calendar_year_large_accelerated():
    filings = [{"form": "10-Q", "report_date": "2026-06-30"},
               {"form": "10-K", "report_date": "2025-12-31"}]
    out = filing_deadlines("1231", "Large accelerated filer", today=TODAY, last_filings=filings,
                           horizon_days=200, ticker="JPM")
    # Q3 30.9. + 40 = 9.11. (ma). 10-K 31.12. + 60 = 1.3.2027 (ma).
    assert [(e["label"], e["date"]) for e in out] == [("10-Q deadline", "2026-11-09"),
                                                    ("10-K deadline", "2027-03-01")]
    assert all(e["certainty"] == "estimate" and e["ticker"] == "JPM" for e in out)


def test_deadlines_weekend_rolls_to_monday():
    # Non-accelerated: 30.9. + 45 = la 14.11. -> ma 16.11.
    out = filing_deadlines("1231", "Non-accelerated filer", today=TODAY,
                           last_filings=[{"form": "10-Q", "reportDate": "2026-06-30"}],
                           horizon_days=120)
    assert out[0]["date"] == "2026-11-16" and out[0]["label"] == "10-Q deadline"


def test_deadlines_federal_holiday_rolls_forward():
    # Accelerated 10-K: 2026-09-30 + 75 = 12/14 (Mon) -> no shift;
    # 52-week year: period 2026-09-26 + 40 = 11/5. The shift is checked separately.
    assert cat.next_business_day(date(2026, 11, 26)) == date(2026, 11, 27)  # Thanksgiving
    assert cat.next_business_day(date(2026, 7, 4)) == date(2026, 7, 6)  # Sat, Friday off


def test_deadlines_52_week_year_is_10k():
    filings = [{"form": "10-Q", "report_date": "2026-06-27"}]
    out = filing_deadlines("0926", "Large accelerated filer", today=TODAY, last_filings=filings,
                           horizon_days=120)
    # 6/27 + 13 weeks = 9/26 = fiscal year end -> 10-K, 60 days -> 11/25.
    assert out[0]["label"] == "10-K deadline" and out[0]["date"] == "2026-11-25"
    assert out[0]["period"] == "2026-09-26"


def test_deadlines_already_filed_and_past_skipped():
    # 10-Q for 9/30 already filed -> the next is the 10-K.
    filings = [{"form": "10-Q", "report_date": "2026-09-30"}]
    out = filing_deadlines("1231", "Accelerated filer", today="2026-11-20", last_filings=filings,
                           horizon_days=120)
    assert [e["label"] for e in out] == ["10-K deadline"]
    assert out[0]["date"] == "2027-03-16"  # 31.12. + 75 = 16.3.


def test_deadlines_without_history_uses_fiscal_year_end():
    out = filing_deadlines("1231", "Large accelerated filer", today=TODAY, last_filings=[],
                           horizon_days=60)
    assert out and out[0]["date"] == "2026-11-09"
    assert filing_deadlines(None, None, today=TODAY, last_filings=[]) == []


# --- market ------------------------------------------------------------------

def test_market_events_third_fridays():
    out = market_events("2026-10-01", "2026-12-31")
    opts = [e["date"] for e in out if e["type"] == "options"]
    assert opts == ["2026-10-16", "2026-11-20", "2026-12-18"]
    idx = [e["date"] for e in out if e["type"] == "index"]
    assert idx == ["2026-12-18"]
    dec = next(e for e in out if e["date"] == "2026-12-18" and e["type"] == "options")
    assert dec["label"] == "Triple witching"


def test_market_events_holiday_fridays_move_to_thursday():
    # 2026-06-19 is the third Friday and Juneteenth; 2025-04-18 Good Friday.
    june = [e["date"] for e in market_events("2026-06-01", "2026-06-30")]
    assert set(june) == {"2026-06-18"}
    april = [e["date"] for e in market_events("2025-04-01", "2025-04-30")]
    assert april == ["2025-04-17"]


def test_market_events_window_bounds():
    assert market_events("2026-10-17", "2026-11-19") == []
    assert [e["date"] for e in market_events("2026-10-16", "2026-10-16")] == ["2026-10-16"]


def test_easter_and_trading_days():
    assert cat._easter(2026) == date(2026, 4, 5)
    assert cat._easter(2025) == date(2025, 4, 20)
    # Thanksgiving 26.11.2026: to -> pe 27.11., ma 30.11.
    assert cat.add_trading_days(date(2026, 11, 25), 2) == date(2026, 11, 30)


# --- earnings and chain ---------------------------------------------------------

EARNINGS = pd.DataFrame([
    {"ticker": "NVDA", "when": "2026-08-26T16:20:00", "eps_estimate": 1.0, "eps_actual": 1.1,
     "surprise_pct": 10.0},
    {"ticker": "NVDA", "when": "2026-11-18T16:20:00", "eps_estimate": 1.25, "eps_actual": None,
     "surprise_pct": None},
    {"ticker": "TSM", "when": "2026-10-15T06:00:00", "eps_estimate": 2.5, "eps_actual": None,
     "surprise_pct": None},
    {"ticker": "MSFT", "when": "2026-10-28T00:00:00", "eps_estimate": 3.9, "eps_actual": None,
     "surprise_pct": None},
    {"ticker": "AAPL", "when": "2027-04-30T16:30:00", "eps_estimate": 1.6, "eps_actual": None,
     "surprise_pct": None},
])


def test_company_catalysts_offline_from_parquet_and_calendar():
    cal = {"earnings_date": "2026-11-19", "ex_dividend_date": "2026-12-04",
           "dividend_date": "2026-12-26", "eps_estimate": 1.2}
    out = company_catalysts("nvda", None, today=TODAY, earnings=EARNINGS, cal=cal,
                            fetch_yahoo=False)
    dates = [e["date"] for e in out]
    assert dates == sorted(dates)
    earn = [e for e in out if e["type"] == "earnings"]
    # Parquet beats the calendar's earnings date; a past result is dropped.
    assert len(earn) == 1 and earn[0]["date"] == "2026-11-18"
    assert "EPS estimate 1.25" in earn[0]["detail"] and "after close" in earn[0]["detail"]
    assert earn[0]["certainty"] == "confirmed"
    kinds = {e["type"] for e in out}
    assert {"ex_dividend", "dividend_payment", "options", "index"} <= kinds


def test_company_catalysts_calendar_only_and_horizon():
    cal = {"earnings_date": "2026-11-19", "ex_dividend_date": "2026-09-01",
           "dividend_date": "2027-06-01", "eps_estimate": None}
    out = company_catalysts("X", None, today=TODAY, earnings=pd.DataFrame(), cal=cal,
                            fetch_yahoo=False, include_market=False)
    assert [(e["type"], e["date"], e["certainty"]) for e in out] == [
        ("earnings", "2026-11-19", "estimate")]


def test_event_shape():
    out = company_catalysts("NVDA", None, today=TODAY, earnings=EARNINGS, cal={},
                            fetch_yahoo=False)
    for e in out:
        assert set(e) >= {"date", "ticker", "type", "label", "detail", "source", "certainty"}
        assert e["certainty"] in ("confirmed", "estimate")
        date.fromisoformat(e["date"])


def test_chain_catalysts_from_dataframe():
    members = [{"ticker": "TSM", "relation": "supplier"},
               {"ticker": "MSFT", "relation": "customer"},
               {"ticker": "AAPL", "relation": "competitor"},   # outside the horizon
               {"ticker": "ZZZ", "relation": "customer"}]
    out = chain_catalysts(members, EARNINGS, today=TODAY, horizon_days=120)
    assert [e["label"] for e in out] == ["supplier TSM reports", "customer MSFT reports"]
    assert out[0]["type"] == "chain_earnings" and out[0]["relation"] == "supplier"
    assert out[1]["certainty"] == "estimate"  # no time of day


def test_chain_catalysts_from_dict_and_calendar_form():
    members = [{"ticker": "tsm", "relation": "supplier"}, {"ticker": "AMD"}]
    data = {"TSM": [{"when": "2026-10-15", "eps_estimate": 2.5}],
            "AMD": {"earnings_date": "2026-11-03", "eps_estimate": 1.0}}
    out = chain_catalysts(members, data, today=TODAY, horizon_days=60)
    assert [(e["ticker"], e["date"]) for e in out] == [("TSM", "2026-10-15"),
                                                      ("AMD", "2026-11-03")]
    assert out[1]["label"] == "chain AMD reports"


def test_calendar_for_market_view():
    out = calendar_for(None, EARNINGS, today=TODAY, days=30, include_market=False)
    assert [(e["ticker"], e["date"]) for e in out] == [("TSM", "2026-10-15"),
                                                      ("MSFT", "2026-10-28")]
    only = calendar_for(["msft"], EARNINGS, today=TODAY, days=60)
    assert {e["ticker"] for e in only if e["type"] == "earnings"} == {"MSFT"}
    assert any(e["type"] == "options" for e in only)
    assert calendar_for(None, None, today=TODAY, days=10, include_market=False) == []


# --- SEC part with a fake client -----------------------------------------------------

class FakeClient:
    def __init__(self, subs, docs):
        self.subs, self.docs, self.calls = subs, docs, []

    def get_json(self, url, **kw):
        self.calls.append(url)
        return self.subs

    def get(self, url, **kw):
        self.calls.append(url)
        return self.docs[url.rsplit("/", 1)[-1]]

    def close(self):
        pass


def test_company_catalysts_sec_part_with_fake_client():
    subs = {
        "fiscalYearEnd": "1231", "category": "Non-accelerated filer",
        "filings": {"recent": {
            "form": ["10-Q", "DEF 14A", "424B4", "10-K"],
            "filingDate": ["2026-08-04", "2026-09-20", "2026-06-12", "2026-03-01"],
            "reportDate": ["2026-06-30", "", "", "2025-12-31"],
            "accessionNumber": ["0001-26-1", "0001-26-2", "0001-26-3", "0001-26-4"],
            "primaryDocument": ["q.htm", "proxy.htm", "ipo.htm", "k.htm"],
        }},
    }
    docs = {"proxy.htm": "<p>The annual meeting will be held on November 30, 2026.</p>",
            "ipo.htm": f"<p>{SCHEDULE}</p>"}
    client = FakeClient(subs, docs)
    out = company_catalysts("SPCX", 1181412, today=TODAY, client=client,
                            earnings=[{"ticker": "SPCX", "when": "2026-11-05"}], cal={},
                            fetch_yahoo=False, include_market=False)
    kinds = [(e["type"], e["date"]) for e in out]
    assert ("lockup", "2026-12-08") in kinds
    assert ("lockup_stage", "2026-11-09") in kinds
    assert ("annual_meeting", "2026-11-30") in kinds
    assert ("filing_deadline", "2026-11-16") in kinds
    assert len(client.calls) == 3  # submissions + prospectus + proxy


def test_company_catalysts_sec_failure_does_not_crash():
    class Broken(FakeClient):
        def get_json(self, url, **kw):
            raise RuntimeError("EDGAR 503")

    out = company_catalysts("X", 1, today=TODAY, client=Broken({}, {}), earnings=EARNINGS,
                            cal={}, fetch_yahoo=False, include_market=False)
    assert out == []


def test_earnings_session_survives_yahoo_dst_artifact():
    """Yahoo: summer time 16:00 for a winter time date as 15:00-05:00 (= 20:00 UTC)."""
    import pandas as pd

    from mgterminal.analyze.catalysts import _session

    assert _session(pd.Timestamp("2026-11-25T15:00:00-05:00")) == "after close"
    assert _session(pd.Timestamp("2026-08-26T16:00:00-04:00")) == "after close"
    assert _session(pd.Timestamp("2026-11-05T08:00:00-05:00")) == "before open"
    assert _session(pd.Timestamp("2026-07-30T06:30:00-04:00")) == "before open"
    assert _session(pd.Timestamp("2026-07-30T12:00:00-04:00")) == "at 12:00"
