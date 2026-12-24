"""Shared helpers for the per-group route files.

create_app (api/app.py) builds an ApiContext and passes it to each group's
build(ctx) function. This lets the phase 1 groups (routes_fin, routes_chain,
routes_market) evolve in parallel without touching the same file.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Callable

from mgterminal.services.store import LockedStore


class Errors:
    """Errors from external sources are collected into a list; the response does not fail."""

    def __init__(self) -> None:
        self.items: list[str] = []

    def fetch(self, loader: Callable, *args: Any, what: str, default: Any = None) -> Any:
        try:
            return loader(*args)
        except Exception as exc:  # noqa: BLE001 - network, unofficial APIs
            self.items.append(f"{what}: data unavailable ({type(exc).__name__}: {exc})")
            return default


def parallel(*jobs: Callable[[], Any]) -> list[Any]:
    """Run slow fetches in parallel. The caller groups SEC fetches into one
    job: every EDGAR client has its own rate limiter."""
    with ThreadPoolExecutor(max_workers=max(1, len(jobs))) as pool:
        return list(pool.map(lambda job: job(), jobs))


@dataclass(frozen=True)
class ApiContext:
    store: Callable[[], LockedStore]          # 503 if there is no database
    company_for: Callable[[str], dict]        # 404 for an unknown ticker
    cik_of: Callable[[dict], int | None]
