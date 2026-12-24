"""Build the database from the Parquet export (data/export) so that primary key indexes work.

DuckDB 1.5.5's `IMPORT DATABASE` produced a database whose PRIMARY KEY index did not
know the imported rows: the next ingest added thousands of duplicate rows despite the
`ON CONFLICT` clause (2026-10-14). This script creates the tables first and adds the rows
with a plain INSERT, so the index is built correctly row by row.

    python scripts/rebuild_db.py                       # -> data/mgterminal.duckdb (does not replace an existing one)
    python scripts/rebuild_db.py --out data/new.duckdb
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
EXPORT = ROOT / "data" / "export"


def statements(sql: str, prefix: str) -> list[str]:
    return [s.strip() for s in sql.split(";") if s.strip().upper().startswith(prefix)]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "mgterminal.duckdb")
    args = parser.parse_args()
    if args.out.exists():
        print(f"{args.out} already exists - move it aside first (not replaced).")
        return 1
    schema = (EXPORT / "schema.sql").read_text(encoding="utf-8")
    con = duckdb.connect(str(args.out))
    for stmt in statements(schema, "CREATE TABLE"):
        con.execute(stmt)
    tables = [row[0] for row in con.execute("SELECT table_name FROM duckdb_tables()").fetchall()]
    for table in tables:
        files = sorted(EXPORT.glob(f"{table}.parquet")) or sorted(EXPORT.glob(f"{table}*.parquet"))
        if not files:
            print(f"warning: {table}: Parquet file not found")
            continue
        con.execute(f"INSERT INTO {table} SELECT DISTINCT * FROM read_parquet(?)", [[str(f) for f in files]])
        print(f"{table:<15} {con.execute(f'SELECT count(*) FROM {table}').fetchone()[0]:>8,} rows")
    for stmt in statements(schema, "CREATE INDEX"):
        con.execute(stmt)
    con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
