"""Read-only database snapshot for the API.

The views read a copy (store/db.py snapshot_database), not the original
database, so that `ingest` can run at the same time.

DuckDB's Python connection is not thread-safe. `LockedStore` serializes
all calls with one lock. In practice the lock costs nothing: Store keeps the
whole relationship table in memory, so repeated calls return a copy of the
list without touching the database, and other queries take milliseconds.
(The alternative, conn.cursor() per request, would require changing Store,
because all its methods use self.conn directly.)
"""

from __future__ import annotations

import tempfile
import threading
from pathlib import Path
from typing import Any

from mgterminal.config import get_config
from mgterminal.store.db import Store, snapshot_database

# The API has its own folder: snapshot_database cleans old copies from the
# folder, and it must not compete with other readers' snapshots.
API_SNAPSHOT_DIR = Path(tempfile.gettempdir()) / "mgterminal-api"


def open_snapshot_store(snapshot_dir: Path, source: Path | None = None) -> tuple[Store, bool]:
    """Open a fresh snapshot in read_only mode. Returns (Store, fresh)."""
    source = source or get_config().db_path
    try:
        path, fresh = snapshot_database(source, snapshot_dir)
    except FileNotFoundError:
        raise
    except OSError:
        # Source is locked and there is no earlier copy: give a clear message.
        raise FileNotFoundError(
            f"Database {source} is locked and there is no snapshot yet. "
            "Wait until the running job finishes its batch."
        ) from None
    return Store(path, read_only=True), fresh


class LockedStore:
    """Thread-safe wrapper for the Store read methods."""

    def __init__(self, store: Store, fresh: bool = True) -> None:
        self._store = store
        self.fresh = fresh
        self._lock = threading.RLock()
        self._listed: list[dict[str, Any]] | None = None

    @property
    def path(self) -> Path:
        return self._store.path

    def companies(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._store.companies()

    def find_company(self, needle: str) -> dict[str, Any] | None:
        with self._lock:
            return self._store.find_company(needle)

    def relationships(self, **kwargs: Any) -> list[dict[str, Any]]:
        with self._lock:
            return self._store.relationships(**kwargs)

    def stats(self) -> dict[str, int]:
        with self._lock:
            return self._store.stats()

    def listed(self) -> list[dict[str, Any]]:
        """Listed companies (ticker set). The snapshot does not change, so this is cached."""
        with self._lock:
            if self._listed is None:
                self._listed = [c for c in self._store.companies() if c["ticker"]]
            return self._listed

    def close(self) -> None:
        with self._lock:
            self._store.close()


_holder_lock = threading.Lock()
_holder: LockedStore | None = None


def get_api_store() -> LockedStore:
    """Process-wide shared snapshot (opened on first call)."""
    global _holder
    with _holder_lock:
        if _holder is None:
            store, fresh = open_snapshot_store(API_SNAPSHOT_DIR)
            _holder = LockedStore(store, fresh)
        return _holder
