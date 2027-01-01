# src/ratelimit.py
"""
Tiny in-memory sliding-window rate limiter for login attempts.

Process-local by design: good enough for the single-process deployment Anita
targets. A restart clears the counters.
"""

import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict

MAX_FAILURES = 10
WINDOW_SECONDS = 15 * 60  # 15 minutes

_lock = threading.Lock()
_failures: Dict[str, Deque[float]] = defaultdict(deque)


def _prune(bucket: Deque[float], now: float) -> None:
    while bucket and bucket[0] <= now - WINDOW_SECONDS:
        bucket.popleft()


def is_limited(key: str) -> bool:
    """True when `key` has reached MAX_FAILURES within the window."""
    now = time.monotonic()
    with _lock:
        bucket = _failures.get(key)
        if not bucket:
            return False
        _prune(bucket, now)
        return len(bucket) >= MAX_FAILURES


def retry_after(key: str) -> int:
    """Seconds until the oldest failure ages out (0 when not limited)."""
    now = time.monotonic()
    with _lock:
        bucket = _failures.get(key)
        if not bucket:
            return 0
        _prune(bucket, now)
        if len(bucket) < MAX_FAILURES:
            return 0
        return max(1, int(WINDOW_SECONDS - (now - bucket[0])))


def record_failure(key: str) -> None:
    now = time.monotonic()
    with _lock:
        bucket = _failures[key]
        _prune(bucket, now)
        bucket.append(now)


def reset(key: str) -> None:
    with _lock:
        _failures.pop(key, None)
