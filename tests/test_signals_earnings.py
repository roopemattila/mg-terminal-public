"""Signals: chain earnings season and analysts. Above all, no look-ahead."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from mgterminal.analyze.signals_earnings import (
    actions_frame,
    add_reaction_days,
    analyst_events,
    chain_season_events,
    clean_surprise,
    earnings_frame,
    evaluate_chain_prediction,
    label_summary,
    month_clustered_t,
    quintile_summary,
    window_returns,
)
from mgterminal.analyze.backtest import summarize

DAYS = pd.bdate_range("2026-01-05", "2026-06-30")


def hist(*rows):
    return [{"when": w, "eps_estimate": 1.0, "eps_actual": None if s is None else 1.0,
             "surprise_pct": s} for w, s in rows]


def base_histories():
    return {
        "FOC": hist(("2026-01-20T16:00:00-05:00", 2.0), ("2026-04-21T16:00:00-04:00", 5.0),
                    ("2026-07-21T16:00:00-04:00", None)),
        "AAA": hist(("2026-04-07T08:00:00-04:00", 10.0)),
        "BBB": hist(("2026-04-14T16:00:00-04:00", 4.0)),
        "CCC": hist(("2026-04-15T08:00:00-04:00", -6.0)),
    }


def test_clean_surprise_drops_error_values():
    assert clean_surprise(12.5) == 12.5
    assert clean_surprise(-100.0) == -100.0
    assert clean_surprise(250.0) is None
    assert clean_surprise(None) is None
    assert clean_surprise(float("nan")) is None
    assert clean_surprise("x") is None


def test_earnings_frame_keeps_future_rows():
    frame = earnings_frame(base_histories())
    assert list(frame.columns) == ["ticker", "when", "eps_estimate", "eps_actual", "surprise_pct"]
    fut = frame[(frame["ticker"] == "FOC") & frame["eps_actual"].isna()]
    assert len(fut) == 1 and fut["when"].iloc[0].startswith("2026-07-21")


def test_chain_event_basic_median_and_date():
    frame = earnings_frame(base_histories())
    ev = chain_season_events(frame, {"FOC": ["AAA", "BBB", "CCC"]}, DAYS)
    assert len(ev) == 1  # the first release has no previous one, an upcoming one does not count
    row = ev.iloc[0]
    # 4/21 at 16:00 -> reaction 4/22, signal day 4/21
    assert row["reaction_day"] == pd.Timestamp("2026-04-22")
    assert row["date"] == pd.Timestamp("2026-04-21")
    assert row["value"] == pytest.approx(4.0)  # median(10, 4, -6)
    assert row["direction"] == 1
    assert row["n_members"] == 3
    assert row["focal_surprise"] == 5.0


def test_member_reporting_after_focal_is_ignored():
    h = base_histories()
    # DDD reports after the focal with a huge surprise: must not have an effect.
    h["DDD"] = hist(("2026-04-23T08:00:00-04:00", -90.0))
    ev = chain_season_events(earnings_frame(h), {"FOC": ["AAA", "BBB", "CCC", "DDD"]}, DAYS)
    assert ev.iloc[0]["n_members"] == 3
    assert "DDD" not in ev.iloc[0]["members"]
    assert ev.iloc[0]["value"] == pytest.approx(4.0)


def test_member_on_focal_reaction_day_morning_is_ignored():
    h = base_histories()
    # The focal reports on the evening of 4/21 -> reaction day 4/22. EEE reports on the morning of 4/22:
    # reaction day 4/22 > signal day 4/21 -> does not count.
    h["EEE"] = hist(("2026-04-22T07:00:00-04:00", -50.0))
    # FFF reports on the same day as the focal, in the morning -> reaction 4/21 = signal day, counts.
    h["FFF"] = hist(("2026-04-21T07:00:00-04:00", 8.0))
    ev = chain_season_events(earnings_frame(h), {"FOC": ["AAA", "BBB", "CCC", "EEE", "FFF"]}, DAYS)
    members = ev.iloc[0]["members"].split(",")
    assert "EEE" not in members and "FFF" in members


def test_member_before_previous_focal_report_is_ignored():
    h = base_histories()
    h["OLD"] = hist(("2026-01-15T08:00:00-05:00", 30.0))
    ev = chain_season_events(earnings_frame(h), {"FOC": ["AAA", "BBB", "OLD"]}, DAYS)
    assert "OLD" not in ev.iloc[0]["members"]
    assert ev.iloc[0]["n_members"] == 2


def test_min_members_and_error_surprises():
    h = base_histories()
    h["BBB"] = hist(("2026-04-14T16:00:00-04:00", 400.0))  # error value -> dropped
    h["CCC"] = hist(("2026-04-15T08:00:00-04:00", None))   # not realized
    ev = chain_season_events(earnings_frame(h), {"FOC": ["AAA", "BBB", "CCC"]}, DAYS)
    assert ev.empty


def test_member_uses_latest_report_in_window_and_ignores_self():
    h = base_histories()
    h["AAA"] = hist(("2026-02-10T08:00:00-05:00", -20.0), ("2026-04-07T08:00:00-04:00", 10.0))
    ev = chain_season_events(earnings_frame(h), {"FOC": ["AAA", "BBB", "FOC"]}, DAYS)
    assert ev.iloc[0]["n_members"] == 2
    assert ev.iloc[0]["value"] == pytest.approx(7.0)  # median(10, 4)


def test_chain_reaction_column_uses_member_reaction_ar():
    frame = add_reaction_days(earnings_frame(base_histories()), DAYS)
    frame["reaction_ar"] = np.where(frame["ticker"] == "AAA", 0.02, -0.01)
    ev = chain_season_events(frame, {"FOC": ["AAA", "BBB", "CCC"]}, DAYS)
    assert ev.iloc[0]["chain_reaction"] == pytest.approx((0.02 - 0.01 - 0.01) / 3)


def test_evaluate_chain_prediction_hit_rate_and_baseline():
    ev = pd.DataFrame({"value": [5, 3, -2, -4, 1, 2], "focal_surprise": [2, 1, -1, 3, 0, -5]})
    r = evaluate_chain_prediction(ev)
    assert r["n"] == 5  # zero dropped
    assert r["hit_rate"] == pytest.approx(3 / 5)
    assert r["base_rate_positive"] == pytest.approx(3 / 5)
    assert r["naive_hit"] == pytest.approx(3 / 5)
    assert r["n_pos"] == 3 and r["n_neg"] == 2
    assert evaluate_chain_prediction(ev.iloc[0:0])["n"] == 0


def test_window_returns_reaction_window():
    days = pd.bdate_range("2026-01-05", periods=5)
    close = pd.DataFrame({"SPY": [100, 101, 102, 103, 104], "X": [50, 50, 60, 66, 66]}, index=days)
    r = window_returns(close, ["X", "X", "Y"], [days[1], days[4], days[1]], days=2)
    assert r[0] == pytest.approx((66 / 50 - 1) - (103 / 101 - 1))
    assert np.isnan(r[1]) and np.isnan(r[2])


def raw_actions():
    idx = pd.to_datetime(["2026-03-02 13:00", "2026-03-02 15:00", "2026-03-03 09:00",
                          "2026-03-04 10:00", "2026-03-05 10:00", "2026-03-06 10:00",
                          "2020-01-02 10:00"])
    return pd.DataFrame({
        "Firm": ["A", "B", "C", "D", "E", "F", "G"],
        "ToGrade": ["Buy", "Buy", "Hold", "Buy", "Buy", "Buy", "Buy"],
        "FromGrade": ["Hold", "Buy", "Buy", "Buy", "", "Buy", "Hold"],
        "Action": ["up", "main", "down", "main", "init", "reit", "up"],
        "priceTargetAction": ["Raises", "Raises", "Lowers", "Lowers", "", "Maintains", "Raises"],
        "currentPriceTarget": [120.0, 110.0, 80.0, 90.0, 100.0, 100.0, 50.0],
        "priorPriceTarget": [100.0, 100.0, 100.0, 100.0, 0.0, 100.0, 40.0],
    }, index=pd.Index(idx, name="GradeDate"))


def test_analyst_events_types_and_aggregation():
    actions = actions_frame({"XYZ": raw_actions()})
    assert {"ticker", "grade_date", "firm", "action", "current_pt", "prior_pt"} <= set(actions.columns)
    ev = analyst_events(actions, start="2025-01-01")
    got = {(str(d.date()), t): v for d, t, v in zip(ev["date"], ev["type"], ev["value"])}
    assert got == {
        ("2026-03-02", "upgrade"): 1.0,
        ("2026-03-02", "pt_raise"): pytest.approx(10.0),  # only B: A's raise is an upgrade
        ("2026-03-03", "downgrade"): -1.0,
        ("2026-03-04", "pt_lower"): pytest.approx(-10.0),
    }  # init (no previous), Maintains (0%) and 2020 dropped
    assert set(ev["direction"]) == {1, -1}


def test_analyst_events_same_day_firms_merge():
    raw = raw_actions().iloc[[1, 3]].copy()
    raw.index = pd.to_datetime(["2026-03-02 10:00", "2026-03-02 12:00"]).rename("GradeDate")
    raw["Action"] = ["main", "main"]
    raw["currentPriceTarget"] = [110.0, 130.0]
    ev = analyst_events(actions_frame({"XYZ": raw}))
    assert len(ev) == 1
    assert ev.iloc[0]["n_firms"] == 2 and ev.iloc[0]["value"] == pytest.approx(20.0)


def test_analyst_events_drop_absurd_target_change():
    raw = raw_actions().iloc[[1]].copy()
    raw["currentPriceTarget"] = [1000.0]  # +900% = unit error
    assert analyst_events(actions_frame({"XYZ": raw})).empty


def test_month_clustered_t_and_labels():
    ev = pd.DataFrame({"date": pd.to_datetime(["2026-01-05", "2026-01-06", "2026-02-02", "2026-03-02"]),
                       "ar_21": [0.01, 0.03, 0.02, 0.04], "direction": [1, 1, -1, 1]})
    r = month_clustered_t(ev, "ar_21")
    assert r["months"] == 3
    assert r["mean"] == pytest.approx((0.02 - 0.02 + 0.04) / 3)
    s = label_summary("x", summarize(ev, horizons=(21,)))
    assert list(s.columns) == ["signal", "group", "horizon", "n", "mean", "median", "hit_rate", "t_stat"]
    assert s.iloc[0]["group"] == "all"


def test_quintile_summary_groups():
    rng = np.random.default_rng(1)
    ev = pd.DataFrame({"value": rng.normal(size=50), "ar_21": rng.normal(size=50)})
    s = quintile_summary(ev, "sig", horizons=(21,))
    assert list(s["group"]) == ["Q1", "Q2", "Q3", "Q4", "Q5"]
    assert s["n"].sum() == 50
