"""Simple request rate limiter.

SEC allows at most 10 requests per second. The default stays a little below that.
"""

from __future__ import annotations

import threading
import time


class RateLimiter:
    """Ensures a minimum interval between consecutive requests."""

    def __init__(self, requests_per_second: float) -> None:
        if requests_per_second <= 0:
            raise ValueError("requests_per_second must be positive")
        self._min_interval = 1.0 / requests_per_second
        self._lock = threading.Lock()
        self._last_call = 0.0

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            sleep_for = self._min_interval - (now - self._last_call)
            if sleep_for > 0:
                time.sleep(sleep_for)
                now = time.monotonic()
            self._last_call = now
