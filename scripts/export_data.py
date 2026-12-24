"""Export the database in a shareable form and take a backup.

Two separate things with different purposes:

1. **Parquet export** (`data/export/`) goes into version control. It is
   small, compressed, readable without DuckDB and diffs better than
   a binary. This is the form worth sharing and keeping long term.

2. **Backup** (`data/backup/`) is the `.duckdb` file as such.
   It does not go into version control, but restores with a single copy and
   keeps everything exactly - including indexes and DuckDB's own state.

The export is verified by reading it back: a backup that has never
been restored is not a backup.

Usage:
    python scripts/export_data.py [--keep 5]
"""

from __future__ import annotations

import argparse
import shutil
import sys
import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from mgterminal.config import get_config  # noqa: E402

TABLES = ("companies", "relationships", "filings")


def human(size: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:,.1f} {unit}"
        size /= 1024
    return f"{size:,.1f} GB"


def directory_size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def export_parquet(source: Path, dest: Path) -> dict[str, int]:
    """Export the tables to Parquet. Returns row counts."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)

    # read_only: the export must not change the source in any way.
    conn = duckdb.connect(str(source), read_only=True)
    try:
        counts = {
            table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in TABLES
        }
        conn.execute(
            f"EXPORT DATABASE '{dest.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)"
        )
    finally:
        conn.close()
    return counts


def verify_export(dest: Path, expected: dict[str, int]) -> None:
    """Read the export back and compare row counts.

    An unverified export is not a backup.
    """
    conn = duckdb.connect(":memory:")
    try:
        conn.execute(f"IMPORT DATABASE '{dest.as_posix()}'")
        for table, rows in expected.items():
            got = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            if got != rows:
                raise RuntimeError(
                    f"export does not match: {table} {got} rows, expected {rows}"
                )
    finally:
        conn.close()


def backup_database(source: Path, dest_dir: Path, keep: int) -> Path:
    """Copy the database as such under a timestamped name."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{source.stem}-{time.strftime('%Y%m%d-%H%M%S')}.duckdb"
    shutil.copy2(source, dest)

    wal = source.with_name(source.name + ".wal")
    if wal.exists():
        shutil.copy2(wal, dest.with_name(dest.name + ".wal"))

    # keep <= 0 keeps everything. The default, because rebuilding the database
    # costs about 45 hours and a copy takes only ~50 MB.
    if keep <= 0:
        return dest
    existing = sorted(dest_dir.glob(f"{source.stem}-*.duckdb"), reverse=True)
    for stale in existing[keep:]:
        stale.with_name(stale.name + ".wal").unlink(missing_ok=True)
        stale.unlink(missing_ok=True)
    return dest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keep", type=int, default=0,
                        help="backups to keep (0 = all)")
    args = parser.parse_args()

    source = get_config().db_path
    if not source.exists():
        print(f"No database: {source}", file=sys.stderr)
        return 1

    export_dir = ROOT / "data" / "export"
    backup_dir = ROOT / "data" / "backup"

    print(f"source         {source.name}  {human(source.stat().st_size)}")
    print()

    print("exporting to Parquet...")
    counts = export_parquet(source, export_dir)
    for table, rows in counts.items():
        print(f"   {table:<16}{rows:>9,} rows")

    print("verifying by reading back...")
    verify_export(export_dir, counts)
    print("   row counts match")

    print()
    print("backup...")
    backup = backup_database(source, backup_dir, args.keep)

    export_size = directory_size(export_dir)
    print()
    print(f"{'export':<16}{export_dir.relative_to(ROOT).as_posix():<24}{human(export_size):>12}")
    print(f"{'backup':<16}{backup.relative_to(ROOT).as_posix():<24}"
          f"{human(backup.stat().st_size):>12}")
    print()
    print(f"compressed to {export_size / source.stat().st_size:.1%} of the original")
    print()
    print("The export goes into version control, the backup does not (.gitignore).")
    print("Restore:  python scripts/rebuild_db.py --out data/new.duckdb   (not IMPORT DATABASE)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
