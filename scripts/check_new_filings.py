"""Find new 10-K/20-F filings and prepare them for reading (does not write to the database).

Walks through the database's companies (tickers in the filings table), fetches a fresh
filing list from SEC and compares the latest filing with the database. New filings
are prepared like review_prepare.py and added to the queue
data/reviewed/work/queue.json, from which automatic reading (scripts/auto_update.ps1)
picks them up.

    python scripts/check_new_filings.py              # all companies in the database
    python scripts/check_new_filings.py --dry-run    # listing only, no preparation
    python scripts/check_new_filings.py --tickers NVDA XOM
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402

from mgterminal.config import get_config  # noqa: E402
from mgterminal.fetch.edgar import EdgarClient  # noqa: E402
from mgterminal.review import WORK_DIR, find_filing, prepare  # noqa: E402
from mgterminal.store.db import snapshot_database  # noqa: E402

QUEUE = WORK_DIR / "queue.json"


def known_filings() -> tuple[set[str], dict[str, int]]:
    """The database's filing ids and each ticker's latest fiscal year."""
    path, _ = snapshot_database(get_config().db_path, Path(tempfile.gettempdir()) / "mgterminal-query")
    conn = duckdb.connect(str(path), read_only=True)
    try:
        rows = conn.execute("SELECT filing_id, ticker, fiscal_year FROM filings WHERE ticker IS NOT NULL").fetchall()
    finally:
        conn.close()
    latest: dict[str, int] = {}
    for _, ticker, year in rows:
        latest[ticker] = max(latest.get(ticker, 0), year or 0)
    return {r[0] for r in rows}, latest


def load_queue() -> list[dict]:
    if QUEUE.exists():
        return json.loads(QUEUE.read_text(encoding="utf-8"))
    return []


def save_queue(queue: list[dict]) -> None:
    QUEUE.parent.mkdir(parents=True, exist_ok=True)
    QUEUE.write_text(json.dumps(queue, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tickers", nargs="*")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    known, latest = known_filings()
    tickers = [t.upper() for t in args.tickers] if args.tickers else sorted(latest)
    queue = load_queue()
    queued = {q["filing_id"] for q in queue}
    found = 0
    with EdgarClient() as edgar:
        for ticker in tickers:
            try:
                filing = find_filing(edgar, ticker, fresh=True)
            except Exception as exc:  # noqa: BLE001 - one ticker does not crash the others
                print(f"{ticker}: ERROR {exc}")
                continue
            if filing.filing_id in known or filing.filing_id in queued:
                continue
            if (filing.fiscal_year or 0) < latest.get(ticker, 0):
                continue  # older than in the database (e.g. an amended 10-K/A)
            found += 1
            print(f"{ticker}: new {filing.form} FY{filing.fiscal_year} {filing.filing_id} ({filing.filing_date})")
            if args.dry_run:
                continue
            try:
                prepare(ticker, filing_id=filing.filing_id)
            except Exception as exc:  # noqa: BLE001
                print(f"  preparation failed: {exc}")
                continue
            queue.append({"ticker": ticker, "filing_id": filing.filing_id, "form": filing.form,
                          "fiscal_year": filing.fiscal_year, "detected": datetime.now().isoformat(timespec="seconds"),
                          "status": "luettava"})
            save_queue(queue)
    print(f"{len(tickers)} companies checked, {found} new, in the queue to read "
          f"{sum(q['status'] == 'luettava' for q in queue)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
