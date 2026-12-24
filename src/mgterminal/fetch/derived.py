"""Prefetched market data (`data/derived/*.parquet`).

Built with `scripts/build_market_data.py`. Views read from here first,
because reading one Parquet row takes milliseconds and a live SEC fetch
takes seconds. The screener and heatmap need figures for every company at
once, so they only work with this data.

The files are not under version control; the script rebuilds them.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd

from mgterminal.config import PROJECT_ROOT

DERIVED_DIR = PROJECT_ROOT / "data" / "derived"
TABLES = ("annual", "quarterly", "ttm", "profiles")


def table_path(name: str, base: Path | None = None) -> Path:
    return (base or DERIVED_DIR) / f"{name}.parquet"


@lru_cache(maxsize=8)
def _read(name: str, mtime: float) -> pd.DataFrame:  # mtime invalidates the cache
    return pd.read_parquet(table_path(name))


def load_table(name: str) -> pd.DataFrame:
    """Whole table; empty if the data has not been built."""
    path = table_path(name)
    if not path.exists():
        return pd.DataFrame()
    return _read(name, path.stat().st_mtime)


def _records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    out = []
    for row in frame.to_dict(orient="records"):
        out.append({k: (None if isinstance(v, float) and v != v else v) for k, v in row.items()})
    return out


def rows_for(name: str, cik: int) -> list[dict[str, Any]]:
    frame = load_table(name)
    if frame.empty or "cik" not in frame:
        return []
    sub = frame[frame["cik"] == int(cik)]
    if "fiscal_year" in sub:
        sub = sub.sort_values("fiscal_year")
    elif "period_end" in sub:
        sub = sub.sort_values("period_end")
    return _records(sub)


def one_for(name: str, cik: int) -> dict[str, Any] | None:
    rows = rows_for(name, cik)
    return rows[-1] if rows else None


def built_at() -> str | None:
    meta = DERIVED_DIR / "meta.json"
    if not meta.exists():
        return None
    return json.loads(meta.read_text(encoding="utf-8")).get("built_at")
