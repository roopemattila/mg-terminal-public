"""Extract customer shares (including unnamed ones) from all 10-K filings in the database.

Reads the filings from the cache (`data/cache`), so the network is usually not needed.
Output to `data/derived/concentration.parquet` - not the database.

    python scripts/build_concentration.py
    python scripts/build_concentration.py --tickers NVDA AAPL   # trial
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402
import pandas as pd  # noqa: E402

from mgterminal.analyze.concentration import find_disclosures  # noqa: E402
from mgterminal.config import get_config  # noqa: E402
from mgterminal.fetch.derived import DERIVED_DIR, table_path  # noqa: E402
from mgterminal.fetch.edgar import EdgarClient  # noqa: E402
from mgterminal.parse.sections import html_to_text  # noqa: E402
from mgterminal.store.db import snapshot_database  # noqa: E402


def filings(tickers: list[str] | None) -> list[tuple]:
    path, _ = snapshot_database(get_config().db_path, Path(tempfile.gettempdir()) / "mgterminal-query")
    conn = duckdb.connect(str(path), read_only=True)
    try:
        sql = "SELECT filing_id, cik, ticker, fiscal_year, url FROM filings WHERE url IS NOT NULL"
        rows = conn.execute(sql).fetchall()
    finally:
        conn.close()
    if tickers:
        wanted = {t.upper() for t in tickers}
        rows = [r for r in rows if (r[2] or "").upper() in wanted]
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tickers", nargs="*")
    parser.add_argument("--out", type=Path, default=DERIVED_DIR)
    args = parser.parse_args()

    out_rows = []
    todo = filings(args.tickers)
    started = time.time()
    with EdgarClient() as client:
        for i, (filing_id, cik, ticker, fiscal_year, url) in enumerate(todo, 1):
            try:
                text = html_to_text(client.get(url))
            except Exception as exc:  # noqa: BLE001 - one filing does not crash the run
                print(f"  {ticker}: {exc}", flush=True)
                continue
            for d in find_disclosures(text):
                out_rows.append({"filing_id": filing_id, "cik": int(cik) if cik else None,
                                 "ticker": ticker, "fiscal_year": fiscal_year, **d})
            if i % 50 == 0 or i == len(todo):
                print(f"{i}/{len(todo)}  {time.time() - started:.0f} s  hits {len(out_rows)}", flush=True)

    args.out.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(out_rows)
    tmp = table_path("concentration", args.out).with_suffix(".tmp")
    frame.to_parquet(tmp, index=False)
    tmp.replace(table_path("concentration", args.out))
    print(f"done: {len(frame)} shares from {len(todo)} filings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
