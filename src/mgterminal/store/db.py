"""Storage in a DuckDB database.

Three tables: companies (entities), relationships (links with evidence) and
filings (processed filings, so the same one is not run twice).
"""

from __future__ import annotations

import hashlib
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

import duckdb

from ..config import Config, get_config
from ..extract.schema import Relationship
from ..resolve.names import Company

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies (
    id        VARCHAR PRIMARY KEY,
    name      VARCHAR NOT NULL,
    ticker    VARCHAR,
    cik       BIGINT,
    sector    VARCHAR
);

CREATE TABLE IF NOT EXISTS filings (
    filing_id    VARCHAR PRIMARY KEY,
    cik          BIGINT,
    ticker       VARCHAR,
    form         VARCHAR,
    filing_date  DATE,
    report_date  DATE,
    fiscal_year  INTEGER,
    url          VARCHAR,
    processed_at TIMESTAMP DEFAULT current_timestamp
);

CREATE TABLE IF NOT EXISTS relationships (
    rel_id       VARCHAR PRIMARY KEY,
    source_id    VARCHAR NOT NULL,
    target_id    VARCHAR NOT NULL,
    type         VARCHAR NOT NULL,
    share_pct    DOUBLE,
    evidence     VARCHAR NOT NULL,
    filing_id    VARCHAR NOT NULL,
    fiscal_year  INTEGER,
    confidence   DOUBLE,
    section      VARCHAR,
    created_at   TIMESTAMP DEFAULT current_timestamp
);

CREATE INDEX IF NOT EXISTS idx_rel_source ON relationships (source_id);
CREATE INDEX IF NOT EXISTS idx_rel_target ON relationships (target_id);
"""


def relationship_id(source_id: str, target_id: str, rel_type: str, filing_id: str, evidence: str) -> str:
    """Stable id, so the same link from the same filing is not duplicated."""
    digest = hashlib.sha256(
        "|".join((source_id, target_id, rel_type, filing_id, evidence)).encode("utf-8")
    )
    return digest.hexdigest()[:32]


def latest_filing_rows(rows: list[dict[str, Any]], newest: dict[str, int]) -> list[dict[str, Any]]:
    """Keep each reporter's (source_id) rows from its latest fiscal year.

    newest comes from the whole table (Store._newest_years): when querying one
    company the rows are incomplete, and the latest year cannot be inferred from them.
    """
    return [r for r in rows
            if r.get("fiscal_year") is None or r["fiscal_year"] == newest.get(r["source_id"], r["fiscal_year"])]


class Store:
    """Thin layer over DuckDB."""

    def __init__(
        self,
        db_path: Path | str | None = None,
        config: Config | None = None,
        *,
        read_only: bool = False,
    ) -> None:
        """DuckDB allows only one writer at a time.

        The views open the connection read_only, so `ingest` and `dedupe`
        work even while the app is open.
        """
        cfg = config or get_config()
        self.path = Path(db_path) if db_path else cfg.db_path
        self.read_only = read_only
        self._relationship_cache: dict[tuple, list[dict[str, Any]]] = {}
        self._newest_cache: dict[str, int] | None = None

        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)

        if read_only:
            if not self.path.exists():
                raise FileNotFoundError(
                    f"No database yet: {self.path}. "
                    "Run first: python -m mgterminal ingest NVDA AAPL"
                )
            self.conn = duckdb.connect(str(self.path), read_only=True)
        else:
            self.conn = duckdb.connect(str(self.path))
            self.conn.execute(SCHEMA)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ----------------------------------------------------------------- write

    def upsert_company(self, company: Company) -> None:
        self.conn.execute(
            """
            INSERT INTO companies (id, name, ticker, cik, sector)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT (id) DO UPDATE SET
                name   = coalesce(excluded.name, companies.name),
                ticker = coalesce(excluded.ticker, companies.ticker),
                cik    = coalesce(excluded.cik, companies.cik),
                sector = coalesce(excluded.sector, companies.sector)
            """,
            [company.id, company.name, company.ticker, company.cik, company.sector],
        )

    def upsert_companies(self, companies: Iterable[Company]) -> int:
        count = 0
        for company in companies:
            self.upsert_company(company)
            count += 1
        return count

    def record_filing(
        self,
        *,
        filing_id: str,
        cik: int | None,
        ticker: str | None,
        form: str,
        filing_date: str | None,
        report_date: str | None,
        fiscal_year: int | None,
        url: str | None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO filings (filing_id, cik, ticker, form, filing_date, report_date, fiscal_year, url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (filing_id) DO UPDATE SET processed_at = now()
            """,
            [filing_id, cik, ticker, form, filing_date, report_date, fiscal_year, url],
        )

    def delete_filing_relationships(self, filing_id: str) -> int:
        """Delete one filing's relationships before re-extraction.

        Without this `--force` would add new rows next to the old ones: if the
        extraction rules have changed, the same relationship would stay in the
        database with both the old and the new type.
        """
        count = self.conn.execute(
            "SELECT count(*) FROM relationships WHERE filing_id = ?", [filing_id]
        ).fetchone()[0]
        self.conn.execute("DELETE FROM relationships WHERE filing_id = ?", [filing_id])
        return count

    def is_filing_processed(self, filing_id: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM filings WHERE filing_id = ?", [filing_id]
        ).fetchone()
        return row is not None

    def insert_relationship(
        self, relationship: Relationship, *, source_id: str, target_id: str
    ) -> str:
        rel_id = relationship_id(
            source_id,
            target_id,
            relationship.relation_type,
            relationship.filing_id,
            relationship.evidence_text,
        )
        self.conn.execute(
            """
            INSERT INTO relationships
                (rel_id, source_id, target_id, type, share_pct, evidence,
                 filing_id, fiscal_year, confidence, section)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (rel_id) DO UPDATE SET
                share_pct  = coalesce(excluded.share_pct, relationships.share_pct),
                confidence = greatest(excluded.confidence, relationships.confidence)
            """,
            [
                rel_id,
                source_id,
                target_id,
                relationship.relation_type,
                relationship.share_pct,
                relationship.evidence_text,
                relationship.filing_id,
                relationship.fiscal_year,
                relationship.confidence,
                relationship.section,
            ],
        )
        return rel_id

    # ----------------------------------------------------------------- merge

    def merge_company(self, old_id: str, new_id: str) -> int:
        """Move the old entity's relationships to the new one and delete the old.

        Needed when the alias table grows: "AMD" and "Advanced Micro Devices"
        are already separate in the database, and adding an alias does not merge
        them. rel_id is recomputed because it depends on the parties' ids.
        """
        if old_id == new_id:
            return 0

        rows = self._rows(
            """
            SELECT source_id, target_id, type, share_pct, evidence, filing_id,
                   fiscal_year, confidence, section
            FROM relationships
            WHERE source_id = ? OR target_id = ?
            """,
            [old_id, old_id],
        )

        # Keep the old row's details if the new one lacks a ticker or CIK.
        old = self._rows("SELECT * FROM companies WHERE id = ?", [old_id])
        if old:
            self.conn.execute(
                """
                UPDATE companies SET
                    ticker = coalesce(ticker, ?),
                    cik    = coalesce(cik, ?),
                    sector = coalesce(sector, ?)
                WHERE id = ?
                """,
                [old[0]["ticker"], old[0]["cik"], old[0]["sector"], new_id],
            )

        self.conn.execute(
            "DELETE FROM relationships WHERE source_id = ? OR target_id = ?",
            [old_id, old_id],
        )

        moved = 0
        for row in rows:
            source = new_id if row["source_id"] == old_id else row["source_id"]
            target = new_id if row["target_id"] == old_id else row["target_id"]
            if source == target:
                # The merge turned the relationship into a self-loop; that is not a link.
                continue
            rel_id = relationship_id(
                source, target, row["type"], row["filing_id"], row["evidence"]
            )
            self.conn.execute(
                """
                INSERT INTO relationships
                    (rel_id, source_id, target_id, type, share_pct, evidence,
                     filing_id, fiscal_year, confidence, section)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (rel_id) DO UPDATE SET
                    share_pct  = coalesce(excluded.share_pct, relationships.share_pct),
                    confidence = greatest(excluded.confidence, relationships.confidence)
                """,
                [
                    rel_id, source, target, row["type"], row["share_pct"],
                    row["evidence"], row["filing_id"], row["fiscal_year"],
                    row["confidence"], row["section"],
                ],
            )
            moved += 1

        self.conn.execute("DELETE FROM companies WHERE id = ?", [old_id])
        return moved

    def prune_generic(self, is_generic_fn) -> list[tuple[str, int]]:
        """Delete relationships whose target is an unnamed group.

        Sibling of dedupe_companies: run when is_generic has improved, so old
        data is cleaned up without re-extraction.
        Returns a list of (company id, relationships deleted).
        """
        removed: list[tuple[str, int]] = []
        for row in self.companies():
            if not is_generic_fn(row["name"]):
                continue
            count = self.conn.execute(
                "SELECT count(*) FROM relationships WHERE source_id = ? OR target_id = ?",
                [row["id"], row["id"]],
            ).fetchone()[0]
            self.conn.execute(
                "DELETE FROM relationships WHERE source_id = ? OR target_id = ?",
                [row["id"], row["id"]],
            )
            self.conn.execute("DELETE FROM companies WHERE id = ?", [row["id"]])
            removed.append((row["name"], count))
        return removed

    def prune_orphan_companies(self) -> int:
        """Delete companies with no relationships and no filing of their own."""
        rows = self.conn.execute(
            """
            SELECT c.id FROM companies c
            WHERE NOT EXISTS (SELECT 1 FROM relationships r
                              WHERE r.source_id = c.id OR r.target_id = c.id)
              AND NOT EXISTS (SELECT 1 FROM filings f WHERE f.cik = c.cik)
            """
        ).fetchall()
        for (company_id,) in rows:
            self.conn.execute("DELETE FROM companies WHERE id = ?", [company_id])
        return len(rows)

    def dedupe_companies(self, resolve_key) -> list[tuple[str, str, int]]:
        """Merge entities that the current alias table reduces to the same key.

        resolve_key is a function name -> id (in practice canonical_key).
        Returns a list of (old, new, relationships moved).
        """
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in self.companies():
            groups.setdefault(resolve_key(row["name"]) or row["id"], []).append(row)

        merges: list[tuple[str, str, int]] = []
        for key, members in groups.items():
            if not members or (len(members) == 1 and members[0]["id"] == key):
                continue

            # Keep the one with a CIK; otherwise the longest name (probably the official one).
            members.sort(key=lambda r: (r["cik"] is None, -len(r["name"])))
            keeper = members[0]

            # The others are merged into the keeper FIRST. If the keeper were renamed
            # to the group key first, it would collide with the group member that
            # already has that key: "QUALCOMM INC/DE" -> "qualcomm", which
            # already had its own row.
            for member in members[1:]:
                if member["id"] == keeper["id"]:
                    continue
                moved = self.merge_company(member["id"], keeper["id"])
                merges.append((member["id"], keeper["id"], moved))

            if keeper["id"] == key:
                continue

            taken = self.conn.execute(
                "SELECT 1 FROM companies WHERE id = ?", [key]
            ).fetchone()
            if taken:
                # The key is used by someone outside the group; merge into it.
                moved = self.merge_company(keeper["id"], key)
                merges.append((keeper["id"], key, moved))
            else:
                # The group key changed with the alias table; rename.
                self.conn.execute(
                    "UPDATE companies SET id = ? WHERE id = ?", [key, keeper["id"]]
                )
                self.conn.execute(
                    "UPDATE relationships SET source_id = ? WHERE source_id = ?",
                    [key, keeper["id"]],
                )
                self.conn.execute(
                    "UPDATE relationships SET target_id = ? WHERE target_id = ?",
                    [key, keeper["id"]],
                )
                merges.append((keeper["id"], key, 0))
        return merges

    # ------------------------------------------------------------------ read

    def companies(self) -> list[dict[str, Any]]:
        return self._rows("SELECT id, name, ticker, cik, sector FROM companies ORDER BY name")

    def find_company(self, needle: str) -> dict[str, Any] | None:
        rows = self._rows(
            """
            SELECT id, name, ticker, cik, sector FROM companies
            WHERE upper(ticker) = upper(?) OR lower(name) = lower(?) OR id = lower(?)
            LIMIT 1
            """,
            [needle, needle, needle],
        )
        return rows[0] if rows else None

    def relationships(
        self,
        *,
        company_id: str | None = None,
        min_confidence: float = 0.0,
        reviewed: bool = True,
        latest_only: bool | None = None,
    ) -> list[dict[str, Any]]:
        """Relationships for reading.

        latest_only (default = reviewed): only rows from each reporter's latest
        fiscal year. Otherwise relationships from the old and new 10-K would be
        mixed; earlier years are for the changes view (latest_only=False).

        reviewed=True runs the rule layer for investment rows
        (analyze/investments.py): portfolio positions and non-ownership rows are
        dropped, a reversed direction is shown as an owner row. The database does
        not change. reviewed=False returns raw data - use it for anything that
        writes to the database.
        """
        sql = """
            SELECT r.rel_id, r.source_id, s.name AS source_name, s.ticker AS source_ticker,
                   r.target_id, t.name AS target_name, t.ticker AS target_ticker,
                   r.type, r.share_pct, r.evidence, r.filing_id, r.fiscal_year,
                   r.confidence, r.section
            FROM relationships r
            JOIN companies s ON s.id = r.source_id
            JOIN companies t ON t.id = r.target_id
            WHERE r.confidence >= ?
        """
        params: list[Any] = [min_confidence]
        if company_id:
            sql += " AND (r.source_id = ? OR r.target_id = ?)"
            params += [company_id, company_id]
        sql += " ORDER BY r.confidence DESC"
        if latest_only is None:
            latest_only = reviewed
        cache_key = (min_confidence, reviewed, latest_only)
        if self.read_only and company_id is None and cache_key in self._relationship_cache:
            # The snapshot does not change: reading the whole table (~0.5 s + rule layer)
            # used to happen on every page load. The list is copied, the rows are
            # shared - callers do not modify rows in place.
            return list(self._relationship_cache[cache_key])
        rows = self._rows(sql, params)
        if latest_only:
            rows = latest_filing_rows(rows, self._newest_years())
        if reviewed:
            from ..analyze.investments import review_relationships

            rows = review_relationships(rows)
        if self.read_only and company_id is None:
            self._relationship_cache[cache_key] = rows
            return list(rows)
        return rows

    def _newest_years(self) -> dict[str, int]:
        """Reporter -> latest fiscal year with relationships."""
        if self.read_only and self._newest_cache is not None:
            return self._newest_cache
        newest = {row[0]: row[1] for row in self.conn.execute(
            "SELECT source_id, max(fiscal_year) FROM relationships WHERE fiscal_year IS NOT NULL GROUP BY 1"
        ).fetchall()}
        if self.read_only:
            self._newest_cache = newest
        return newest

    def stats(self) -> dict[str, int]:
        companies = self.conn.execute("SELECT count(*) FROM companies").fetchone()[0]
        relationships = self.conn.execute("SELECT count(*) FROM relationships").fetchone()[0]
        filings = self.conn.execute("SELECT count(*) FROM filings").fetchone()[0]
        return {"companies": companies, "relationships": relationships, "filings": filings}

    def _rows(self, sql: str, params: list[Any] | None = None) -> list[dict[str, Any]]:
        cursor = self.conn.execute(sql, params or [])
        columns = [d[0] for d in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


SNAPSHOT_KEEP = 2  # how many previous copies to keep


def _existing_snapshots(dest_dir: Path, stem: str) -> list[Path]:
    """Earlier copies, newest first."""
    if not dest_dir.exists():
        return []
    found = [p for p in dest_dir.glob(f"{stem}-*.duckdb") if p.is_file()]
    return sorted(found, key=lambda p: p.name, reverse=True)


def snapshot_database(source: Path, dest_dir: Path) -> tuple[Path, bool]:
    """Copy the database so a reader does not lock the original.

    DuckDB allows either one writer or many readers, and a reader blocks a
    writer even in another process. The views therefore read a copy, so
    `ingest` can run at the same time.

    Every copy is written under its OWN timestamped name. A fixed name does not
    work: Windows will not replace a file a reader holds open, so the refresh
    failed silently whenever the view was open.

    Returns (path, fresh). fresh=False means no new copy could be made and the
    previous snapshot is in use.
    """
    if not source.exists():
        raise FileNotFoundError(
            f"No database yet: {source}. "
            "Run first: python -m mgterminal ingest NVDA AAPL"
        )

    dest_dir.mkdir(parents=True, exist_ok=True)
    stem = source.stem
    previous = _existing_snapshots(dest_dir, stem)

    # Include milliseconds: second precision is not enough, because two
    # consecutive copies would get the same name - and hit exactly the
    # replacement problem that the versioned name exists to avoid.
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"{int(time.time() * 1000) % 1000:03d}"
    dest = dest_dir / f"{stem}-{stamp}.duckdb"
    while dest.exists():
        stamp += "x"
        dest = dest_dir / f"{stem}-{stamp}.duckdb"

    try:
        shutil.copy2(source, dest)
        # The WAL holds the latest writes; without it the copy is stale.
        source_wal = source.with_name(source.name + ".wal")
        if source_wal.exists():
            shutil.copy2(source_wal, dest.with_name(dest.name + ".wal"))
    except OSError:
        # A writer holds the source (ingest running).
        dest.unlink(missing_ok=True)
        if previous:
            return previous[0], False
        raise

    # Remove old copies. An open file cannot be deleted on Windows, which
    # does not matter: it is retried next time.
    for stale in _existing_snapshots(dest_dir, stem)[SNAPSHOT_KEEP:]:
        try:
            stale.with_name(stale.name + ".wal").unlink(missing_ok=True)
            stale.unlink()
        except OSError:
            pass

    return dest, True


@contextmanager
def open_store(db_path: Path | str | None = None) -> Iterator[Store]:
    store = Store(db_path)
    try:
        yield store
    finally:
        store.close()
