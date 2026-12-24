"""Theme map calculations on synthetic data and the structure of the real themes.csv."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from mgterminal.analyze import themes as th

CSV = """theme,description,member,role
Test,"Description, with comma",AAA,chips
Test,,bbb corp,manufacturing
Test,,aaa,chips again
Test,,ZZZ,unknown
Other,Other description,CCC,cloud
,,,
"""

COMPANIES = [
    {"id": "aaa inc", "name": "AAA Inc", "ticker": "AAA", "cik": 1},
    {"id": "bbb corp", "name": "BBB Corp", "ticker": None, "cik": None},
    {"id": "ccc", "name": "CCC", "ticker": "CCC", "cik": 3},
    {"id": "ccc dup", "name": "CCC duplicate", "ticker": "CCC", "cik": None},
]


@pytest.fixture
def csv_path(tmp_path):
    path = tmp_path / "themes.csv"
    path.write_text(CSV, encoding="utf-8")
    return path


def test_load_themes(csv_path):
    themes = th.load_themes(csv_path)
    assert list(themes) == ["Test", "Other"]
    assert themes["Test"]["description"] == "Description, with comma"
    members = [m["member"] for m in themes["Test"]["members"]]
    # "aaa" is the same as "AAA" regardless of case
    assert members == ["AAA", "bbb corp", "ZZZ"]
    assert themes["Test"]["members"][0]["role"] == "chips"


def test_load_themes_missing_column(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("theme,member\nX,AAA\n", encoding="utf-8")
    with pytest.raises(ValueError):
        th.load_themes(path)


def test_resolve_members_ticker_and_id(csv_path):
    members = th.load_themes(csv_path)["Test"]["members"]
    resolved = th.resolve_members(members, COMPANIES)
    assert [r["id"] for r in resolved] == ["aaa inc", "bbb corp"]
    assert resolved[0] == {"id": "aaa inc", "ticker": "AAA", "cik": 1,
                           "name": "AAA Inc", "role": "chips"}
    assert resolved[1]["ticker"] is None
    assert th.missing_members(members, COMPANIES) == ["ZZZ"]


def test_resolve_members_dedupes_and_prefers_cik():
    members = [{"member": "CCC", "role": "a"}, {"member": "ccc", "role": "b"}]
    resolved = th.resolve_members(members, COMPANIES)
    assert [r["id"] for r in resolved] == ["ccc"]


def _rel(src, dst, typ, conf=0.9):
    return {"source_id": src, "target_id": dst, "type": typ, "confidence": conf}


def test_theme_edges_only_between_members():
    rows = [
        _rel("a", "b", "supplier"),
        _rel("a", "b", "supplier", 0.5),
        _rel("a", "x", "customer"),        # x is not a member
        _rel("b", "c", "subsidiary"),      # subsidiary dropped
        _rel("c", "c", "competitor"),      # self-loop
        _rel("c", "a", "competitor", 0.4),
    ]
    edges = th.theme_edges(rows, {"a", "b", "c"})
    keys = {(e["source_id"], e["target_id"], e["type"]) for e in edges}
    assert keys == {("a", "b", "supplier"), ("c", "a", "competitor")}
    ab = next(e for e in edges if e["type"] == "supplier")
    assert ab["count"] == 2 and ab["confidence"] == 0.9

    raw = th.theme_edges(rows, {"a", "b", "c"}, dedupe=False)
    assert len(raw) == 3


def test_central_members():
    edges = [_rel("a", "b", "supplier"), _rel("b", "a", "customer"), _rel("b", "c", "competitor")]
    ranked = th.central_members(edges, ["a", "b", "c", "d"])
    assert ranked[0] == {"id": "b", "degree": 2}
    assert {"id": "d", "degree": 0} in ranked
    assert [r["id"] for r in ranked] == ["b", "a", "c", "d"]


def _close():
    idx = pd.date_range("2025-01-01", periods=4, freq="D")
    return pd.DataFrame({
        "A": [10.0, 11.0, 12.1, 12.1],      # +10 %, +10 %, 0
        "B": [20.0, 20.0, 18.0, 18.0],      # 0, -10 %, 0
    }, index=idx)


def test_theme_index_equal_weight():
    out = th.theme_index(_close())
    assert list(out.columns) == [th.CAP_WEIGHTED, th.EQUAL_WEIGHTED]
    eq = out[th.EQUAL_WEIGHTED]
    assert eq.iloc[0] == pytest.approx(100.0)
    assert eq.iloc[1] == pytest.approx(105.0)
    assert eq.iloc[2] == pytest.approx(105.0)
    assert out[th.CAP_WEIGHTED].isna().all()


def test_theme_index_cap_weight_buy_and_hold():
    close = _close()
    caps = {"A": 121.0, "B": 180.0}   # equals 10 and 10 shares
    out = th.theme_index(close, caps)
    # Buy-and-hold: portfolio value 10*A + 10*B relative to the start
    value = close["A"] * 10 + close["B"] * 10
    expected = 100 * value / value.iloc[0]
    np.testing.assert_allclose(out[th.CAP_WEIGHTED].values, expected.values)


def test_theme_index_late_start_and_gaps():
    idx = pd.date_range("2025-01-01", periods=4, freq="D")
    close = pd.DataFrame({
        "A": [10.0, 11.0, np.nan, 11.0],   # gap in the middle
        "C": [np.nan, np.nan, 5.0, 10.0],  # starts later
        "E": [np.nan] * 4,                 # empty column is skipped
    }, index=idx)
    out = th.theme_index(close, {"A": 1.0, "C": 1.0, "E": 1.0})
    eq = out[th.EQUAL_WEIGHTED]
    assert not eq.isna().any()
    assert eq.iloc[1] == pytest.approx(110.0)      # A only
    assert eq.iloc[2] == pytest.approx(110.0)      # A gap -> 0, C no return yet
    assert eq.iloc[3] == pytest.approx(110.0 * 1.5)  # A 0%, C +100% -> mean 50%
    cap = out[th.CAP_WEIGHTED]
    assert not cap.isna().any()
    assert cap.iloc[1] == pytest.approx(110.0)


def test_theme_index_empty():
    out = th.theme_index(pd.DataFrame())
    assert out.empty and list(out.columns) == [th.CAP_WEIGHTED, th.EQUAL_WEIGHTED]


def test_theme_returns():
    close = _close()
    close["C"] = [np.nan, 5.0, np.nan, 6.0]
    close["D"] = [np.nan, np.nan, np.nan, 1.0]
    out = th.theme_returns(close)
    assert out["A"] == pytest.approx(0.21)
    assert out["B"] == pytest.approx(-0.10)
    assert out["C"] == pytest.approx(0.20)
    assert "D" not in out


def test_real_themes_csv_structure():
    themes = th.load_themes(th.DEFAULT_PATH)
    assert len(themes) >= 6
    for name, theme in themes.items():
        assert theme["description"], name
        assert 5 <= len(theme["members"]) <= 25, name
        for member in theme["members"]:
            assert member["member"] and member["role"], (name, member)
