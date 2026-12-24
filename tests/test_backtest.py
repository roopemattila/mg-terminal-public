"""Backtesting engine: no look-ahead, excess return, statistics."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from mgterminal.analyze.backtest import forward_returns, quantiles, summarize, verdict


def prices():
    days = pd.bdate_range("2026-01-05", periods=10)
    return pd.DataFrame({
        "SPY": np.linspace(100, 109, 10),             # +1 / day
        "AAA": [100, 150, 150, 150, 150, 150, 150, 150, 150, 150],  # jump on day 2
        "BBB": np.linspace(100, 118, 10),
    }, index=days)


def test_entry_is_next_trading_day_so_signal_day_move_is_excluded():
    # Signal on 1/5 (day 1) -> entry at the 1/6 close (150): the jump is not in the return.
    events = pd.DataFrame({"date": ["2026-01-05"], "ticker": ["AAA"]})
    out = forward_returns(prices(), events, horizons=(2,))
    assert out["entry"].iloc[0] == pd.Timestamp("2026-01-06")
    spy = 103 / 101 - 1
    assert out["ar_2"].iloc[0] == pytest.approx(0 - spy)


def test_weekend_signal_and_missing_horizon():
    events = pd.DataFrame({"date": ["2026-01-10", "2026-01-15"], "ticker": ["BBB", "BBB"]})
    out = forward_returns(prices(), events, horizons=(3, 20))
    assert out["entry"].iloc[0] == pd.Timestamp("2026-01-12")  # Saturday -> Monday
    assert np.isnan(out["ar_20"]).all()                        # beyond the end of the data


def test_summarize_signed_and_verdict():
    rng = np.random.default_rng(0)
    events = pd.DataFrame({"ar_21": rng.normal(0.02, 0.05, 200), "direction": [-1] * 200})
    summary = summarize(events, horizons=(21,))
    assert summary.iloc[0]["mean"] < 0           # sell signal, prices rose -> failed
    assert summary.iloc[0]["n"] == 200
    assert "significant" in verdict(summary, 21)


def test_quantiles_handle_ties():
    events = pd.DataFrame({"value": [1, 1, 1, 2, 3, 4, 5, 6, 7, 8]})
    assert sorted(quantiles(events, q=5).unique()) == [1, 2, 3, 4, 5]


def test_signals_headline_prefers_comparison_and_skips_signed():
    from mgterminal.services.market import headline_row

    rows = pd.DataFrame([
        {"group": "all (signed)", "n": 21000, "t_stat": 6.0},
        {"group": "Q1", "n": 4000, "t_stat": -1.0},
        {"group": "Q1-Q5 (monthly spread)", "n": 47, "t_stat": 0.2},
    ])
    assert headline_row(rows)["group"] == "Q1-Q5 (monthly spread)"
    insider = pd.DataFrame([{"group": "size: small", "n": 900, "t_stat": 2.3},
                            {"group": "all", "n": 617, "t_stat": 1.8}])
    assert headline_row(insider)["group"] == "all"
