"""Fundamental signals: P/E z-score without future data, and the 30-day insider cluster."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from mgterminal.analyze.signals_fundamental import (
    form345_trades, insider_buy_events, insider_events, insider_sell_events, monthly_pe,
    monthly_quintiles, pe_zscore, pe_zscore_events, spread_series)

# --- P/E -----------------------------------------------------------------------


def monthly(values, start="2020-01-31"):
    idx = pd.date_range(start, periods=len(values), freq="ME")
    return pd.Series(values, index=idx, dtype=float)


def test_zscore_uses_only_prior_months():
    rng = np.random.default_rng(1)
    pe = monthly(rng.normal(20, 3, 60))
    z = pe_zscore(pe)
    # Month 30: comparison = months 0..29, not month 30 itself.
    prior = pe.iloc[0:30]
    expected = (pe.iloc[30] - prior.mean()) / prior.std(ddof=1)
    assert z.iloc[30] == pytest.approx(expected)
    # The window is limited to 36 months.
    prior = pe.iloc[50 - 36:50]
    assert z.iloc[50] == pytest.approx((pe.iloc[50] - prior.mean()) / prior.std(ddof=1))


def test_zscore_unchanged_when_future_changes():
    rng = np.random.default_rng(2)
    pe = monthly(rng.normal(20, 3, 48))
    z_before = pe_zscore(pe)
    changed = pe.copy()
    changed.iloc[30:] = 500.0  # the future changes radically
    z_after = pe_zscore(changed)
    pd.testing.assert_series_equal(z_before.iloc[:30], z_after.iloc[:30])


def test_zscore_needs_twelve_months_and_counts_gaps_as_calendar():
    pe = monthly(np.arange(1, 25, dtype=float))
    z = pe_zscore(pe)
    assert z.iloc[:12].isna().all()
    assert not np.isnan(z.iloc[12])
    # Loss months are missing: 11 observations before the gap -> no z yet.
    gappy = pd.concat([pe.iloc[:11], pe.iloc[15:16]])
    assert np.isnan(pe_zscore(gappy).iloc[-1])


def test_zscore_scale_invariant():
    rng = np.random.default_rng(3)
    pe = monthly(rng.normal(20, 3, 40))
    pd.testing.assert_series_equal(pe_zscore(pe), pe_zscore(pe * 7.5))


def test_monthly_pe_waits_for_report_lag():
    days = pd.bdate_range("2023-01-02", "2023-12-29")
    close = pd.Series(100.0, index=days)
    quarters = [{"period_end": "2022-03-31", "net_income": 10.0},
                {"period_end": "2022-06-30", "net_income": 10.0},
                {"period_end": "2022-09-30", "net_income": 10.0},
                {"period_end": "2022-12-31", "net_income": 10.0},
                {"period_end": "2023-03-31", "net_income": 20.0}]
    pe = monthly_pe(close, quarters, 1.0, report_lag_days=45)
    # Q4/2022 public only on 2/14 -> no P/E for January, then one per month.
    assert len(pe) == 11 and pe.index[0] == pd.Timestamp("2023-02-28")
    # The 2023-03-31 result public only on 5/15 -> at the end of April the old TTM 40.
    assert pe.loc["2023-04"].iloc[0] == pytest.approx(100 / 40)
    assert pe.loc["2023-05"].iloc[0] == pytest.approx(100 / 50)


def test_pe_zscore_events_and_quintiles():
    days = pd.bdate_range("2021-01-04", "2024-12-31")
    rng = np.random.default_rng(4)
    close = pd.DataFrame({t: 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(days))))
                          for t in ["A", "B", "C", "D", "E"]}, index=days)
    ends = pd.date_range("2019-03-31", "2024-09-30", freq="QE")
    quarterly = pd.DataFrame([{"ticker": t, "period_end": e, "net_income": 5.0}
                              for t in close for e in ends])
    events = pe_zscore_events(close, quarterly, {"A": 1e9})
    assert set(events["direction"]) == {-1}
    assert events["value"].notna().all()
    assert set(events["ticker"]) == set(close)
    events["quintile"] = monthly_quintiles(events)
    month = events[events["month"] == events["month"].iloc[-1]]
    assert sorted(month["quintile"]) == [1, 2, 3, 4, 5]
    lowest = month.loc[month["value"].idxmin(), "quintile"]
    assert lowest == 1


def test_spread_series():
    events = pd.DataFrame({"month": ["m1"] * 2 + ["m2"] * 2, "quintile": [1, 5, 1, 5],
                           "ar_21": [0.05, 0.01, 0.02, 0.03]})
    spread = spread_series(events, 21)
    assert list(spread.round(4)) == [0.04, -0.01]


# --- Insiders ----------------------------------------------------------------


def trades(rows):
    frame = pd.DataFrame(rows, columns=["ticker", "filing_date", "owner", "code", "value", "plan_10b5_1"])
    frame["filing_date"] = pd.to_datetime(frame["filing_date"])
    return frame


def test_single_big_buy_fires_small_does_not():
    t = trades([("AAA", "2024-01-10", "1", "P", 150_000, False),
                ("BBB", "2024-01-10", "2", "P", 50_000, False)])
    events = insider_buy_events(t)
    assert list(events["ticker"]) == ["AAA"]
    assert events["trigger"].iloc[0] == "big_buy"
    assert events["direction"].iloc[0] == 1


def test_two_buyers_within_30_days_cluster():
    t = trades([("AAA", "2024-01-01", "1", "P", 20_000, False),
                ("AAA", "2024-01-31", "2", "P", 30_000, False),   # 30 days -> same window
                ("BBB", "2024-01-01", "1", "P", 20_000, False),
                ("BBB", "2024-02-01", "2", "P", 30_000, False)])  # 31 days -> no
    events = insider_buy_events(t)
    assert list(events["ticker"]) == ["AAA"]
    row = events.iloc[0]
    assert row["date"] == pd.Timestamp("2024-01-31")  # signal only when the second filing is public
    assert row["value"] == 50_000 and row["n_insiders"] == 2
    assert row["trigger"] == "cluster"


def test_same_buyer_twice_is_not_cluster():
    t = trades([("AAA", "2024-01-01", "1", "P", 20_000, False),
                ("AAA", "2024-01-05", "1", "P", 20_000, False)])
    assert insider_buy_events(t).empty


def test_cluster_looks_only_backwards_and_has_cooldown():
    t = trades([("AAA", "2024-01-01", "1", "S", 1e6, False),
                ("AAA", "2024-01-02", "2", "S", 1e6, False),
                ("AAA", "2024-01-03", "3", "S", 1e6, False),
                ("AAA", "2024-01-04", "4", "S", 1e6, False),   # same cluster -> no new one
                ("AAA", "2024-03-01", "5", "S", 1e6, False),
                ("AAA", "2024-03-02", "6", "S", 1e6, False),
                ("AAA", "2024-03-03", "7", "S", 1e6, False)])
    events = insider_sell_events(t)
    assert list(events["date"]) == [pd.Timestamp("2024-01-03"), pd.Timestamp("2024-03-03")]
    assert (events["direction"] == -1).all()
    assert events["n_insiders"].iloc[0] == 3


def test_plan_sales_are_excluded():
    t = trades([("AAA", "2024-01-01", "1", "S", 1e6, True),
                ("AAA", "2024-01-02", "2", "S", 1e6, False),
                ("AAA", "2024-01-03", "3", "S", 1e6, False)])
    assert insider_sell_events(t).empty
    both = insider_events(t)
    assert both.empty and "signal" in both


def test_form345_trades_joins_and_flags_plans():
    submission = pd.DataFrame({
        "ACCESSION_NUMBER": ["a1", "a2", "a3", "a4"],
        "FILING_DATE": ["05-FEB-2024", "06-FEB-2024", "07-FEB-2024", "08-FEB-2024"],
        "DOCUMENT_TYPE": ["4", "4", "4/A", "4"],
        "ISSUERCIK": ["0000000123", "0000000123", "0000000123", "0000000999"],
        "AFF10B5ONE": ["0", "false", "0", "1"],
    })
    owners = pd.DataFrame({
        "ACCESSION_NUMBER": ["a1", "a1", "a2", "a3", "a4"],
        "RPTOWNERCIK": ["0000000002", "0000000001", "0000000003", "0000000004", "0000000005"],
        "RPTOWNERNAME": ["Fund", "Person", "Exec", "X", "Y"],
        "RPTOWNER_RELATIONSHIP": ["TenPercentOwner", "Director", "Officer", "Officer", "Officer"],
        "RPTOWNER_TITLE": [None, None, "CEO", None, None],
    })
    trans = pd.DataFrame({
        "ACCESSION_NUMBER": ["a1", "a1", "a2", "a3", "a4"],
        "TRANS_CODE": ["P", "M", "S", "P", "S"],
        "TRANS_DATE": ["01-FEB-2024"] * 5,
        "TRANS_SHARES": ["1000", "5", "200", "1", "1"],
        "TRANS_PRICEPERSHARE": ["50.5", "0", "10", "1", "1"],
    })
    footnotes = pd.DataFrame({"ACCESSION_NUMBER": ["a2"],
                              "FOOTNOTE_TXT": ["Sold pursuant to a Rule 10b5-1 trading plan."]})
    out = form345_trades(submission, owners, trans, issuer_ciks={123: "AAA"}, footnotes=footnotes)
    assert len(out) == 2  # M code, 4/A and another company dropped
    buy = out[out["code"] == "P"].iloc[0]
    assert buy["owner"] == "1+2" and buy["value"] == pytest.approx(50_500)
    assert buy["filing_date"] == pd.Timestamp("2024-02-05") and buy["ticker"] == "AAA"
    assert not buy["plan_10b5_1"]
    assert out[out["code"] == "S"].iloc[0]["plan_10b5_1"]
