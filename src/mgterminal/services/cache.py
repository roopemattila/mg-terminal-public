"""Thread-safe TTL cache for data fetches (like Streamlit's st.cache_data, without Streamlit).

The API serves concurrent requests in threads. A key is fetched by only one
thread at a time (single flight): if two requests ask for the same company
at once, the second waits for the first one's result instead of making its
own request to Yahoo or SEC.

Exceptions are not cached: the next call tries again.

The returned object is shared between callers (not copied like st.cache_data),
so callers must not modify it in place.
"""

from __future__ import annotations

import functools
import threading
import time
from typing import Any, Callable, Hashable, TypeVar

F = TypeVar("F", bound=Callable[..., Any])

_MISSING = object()


def _make_key(args: tuple, kwargs: dict) -> Hashable:
    if not kwargs:
        return args
    return args + (_MISSING,) + tuple(sorted(kwargs.items()))


def ttl_cache(ttl: float, *, maxsize: int = 1024) -> Callable[[F], F]:
    """Decorator: the result is remembered for `ttl` seconds per arguments.

    The function gets these attributes:
      .uncached(...)  the original function without the cache
      .clear()        empty the cache
      .cache_size()   number of stored keys (for tests)
    Arguments must be hashable.
    """

    def decorator(func: F) -> F:
        entries: dict[Hashable, tuple[float, Any]] = {}
        key_locks: dict[Hashable, threading.Lock] = {}
        guard = threading.Lock()

        def _fresh(key: Hashable, now: float) -> Any:
            hit = entries.get(key)
            if hit is not None and hit[0] > now:
                return hit[1]
            return _MISSING

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            key = _make_key(args, kwargs)
            with guard:
                value = _fresh(key, time.monotonic())
                if value is not _MISSING:
                    return value
                lock = key_locks.setdefault(key, threading.Lock())
            with lock:
                # Another thread may have fetched the same key in the meantime.
                with guard:
                    value = _fresh(key, time.monotonic())
                if value is not _MISSING:
                    return value
                value = func(*args, **kwargs)
                with guard:
                    if len(entries) >= maxsize:
                        # Drop expired entries first; if that is not enough, drop the oldest.
                        now = time.monotonic()
                        for stale in [k for k, (exp, _) in entries.items() if exp <= now]:
                            entries.pop(stale, None)
                            key_locks.pop(stale, None)
                        while len(entries) >= maxsize:
                            oldest = next(iter(entries))
                            entries.pop(oldest, None)
                            key_locks.pop(oldest, None)
                    entries[key] = (time.monotonic() + ttl, value)
                return value

        def clear() -> None:
            with guard:
                entries.clear()
                key_locks.clear()

        def cache_size() -> int:
            with guard:
                return len(entries)

        wrapper.uncached = func  # type: ignore[attr-defined]
        wrapper.clear = clear  # type: ignore[attr-defined]
        wrapper.cache_size = cache_size  # type: ignore[attr-defined]
        return wrapper  # type: ignore[return-value]

    return decorator
