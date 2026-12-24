"""Run an SQL query against a snapshot of the database.

A copy, so the query does not lock the database: DuckDB allows one
writer, and even a reader blocks the writer in another process.
The query therefore cannot change the real data, even if it is an UPDATE.

    python scripts/query.py "SELECT type, count(*) FROM relationships GROUP BY 1"
    python scripts/query.py --csv "SELECT ..." > result.csv
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import duckdb  # noqa: E402

from mgterminal.config import get_config  # noqa: E402
from mgterminal.store.db import snapshot_database  # noqa: E402

SNAPSHOT_DIR = Path(tempfile.gettempdir()) / "mgterminal-query"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sql", help="SQL query")
    parser.add_argument("--csv", action="store_true", help="print as CSV")
    parser.add_argument("--limit", type=int, default=200,
                        help="maximum rows in the output (0 = all)")
    args = parser.parse_args()

    path, _ = snapshot_database(get_config().db_path, SNAPSHOT_DIR)
    conn = duckdb.connect(str(path), read_only=True)
    try:
        rel = conn.sql(args.sql)
        if rel is None:
            return 0
        if args.csv:
            rel.df().to_csv(sys.stdout, index=False)
        else:
            rows = rel.fetchall()
            print("\t".join(rel.columns))
            shown = rows if args.limit <= 0 else rows[: args.limit]
            for row in shown:
                print("\t".join("" if v is None else str(v) for v in row))
            if len(shown) < len(rows):
                print(f"... {len(rows) - len(shown)} more rows (--limit 0 shows all)")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
