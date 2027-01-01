"""Login throttling.

Counts failed sign-in attempts (password and 2FA code alike) per account, in memory.
Once an account has `limit` failures inside `window` seconds, further attempts are
refused until the oldest failure ages out. This is what makes guessing a password
or a six-digit 2FA code impractical on a server that faces the internet.

In-memory keeps it simple and adds no dependency. It is per server process, so
running several API processes each keeps its own count (the effective limit is then
limit x processes)."""

import threading
import time
from collections import defaultdict, deque

MAX_FAILURES = 10
WINDOW_SECONDS = 900  # 15 minutes

_failures: dict[str, deque] = defaultdict(deque)
_lock = threading.Lock()


def _recent(key: str, now: float) -> deque:
    """Failures for this key inside the window, pruned of anything older."""
    seen = _failures[key]
    while seen and now - seen[0] >= WINDOW_SECONDS:
        seen.popleft()
    return seen


def blocked(key: str) -> bool:
    """True once this account has too many recent failures."""
    key = key.lower()
    with _lock:
        return len(_recent(key, time.monotonic())) >= MAX_FAILURES


def record_failure(key: str) -> None:
    key = key.lower()
    with _lock:
        _recent(key, time.monotonic()).append(time.monotonic())


def clear(key: str) -> None:
    """A successful sign-in forgives earlier failures."""
    key = key.lower()
    with _lock:
        _failures.pop(key, None)


def reset() -> None:
    """Forget every count. Used by tests."""
    with _lock:
        _failures.clear()
