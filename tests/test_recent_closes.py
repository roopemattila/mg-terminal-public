"""Disk cache for market view prices."""

import pandas as pd

from mgterminal.fetch import derived, prices


def _frame(tickers):
    idx = pd.date_range("2026-10-06", periods=5, freq="B")
    return pd.DataFrame({t: range(1, 6) for t in tickers}, index=idx, dtype=float)


def test_recent_closes_fetches_once_then_reads_disk(tmp_path, monkeypatch):
    monkeypatch.setattr(derived, "DERIVED_DIR", tmp_path)
    calls = []

    def fake_batch(tickers, period="5d"):
        calls.append(list(tickers))
        return _frame([t for t in tickers if t != "GONE"])

    monkeypatch.setattr(prices, "history_batch", fake_batch)
    first, _ = prices.recent_closes(["AAA", "BBB", "GONE"])
    second, _ = prices.recent_closes(["AAA", "BBB", "GONE"])
    assert len(calls) == 1                      # second time from disk
    assert list(second.columns) == ["AAA", "BBB"]
    prices.recent_closes(["AAA", "BBB", "GONE"], force=True)
    assert len(calls) == 2


def test_recent_closes_keeps_old_data_when_yahoo_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(derived, "DERIVED_DIR", tmp_path)
    monkeypatch.setattr(prices, "history_batch", lambda t, period="5d": _frame(t))
    prices.recent_closes(["AAA"])
    monkeypatch.setattr(prices, "history_batch", lambda t, period="5d": pd.DataFrame())
    close, stamp = prices.recent_closes(["AAA"], force=True)
    assert list(close.columns) == ["AAA"] and stamp > 0
