"""Rate-limit primitive tests.

The end-to-end app wiring disables throttling for test isolation (see
`conftest.py`); these tests exercise the limiter itself.
"""

from app.core import rate_limit as limiter


def test_memory_window_blocks_requests_over_limit() -> None:
    limiter._memory_windows.clear()
    key = "test:memory"
    assert limiter._memory_check(key, limit=2, window_seconds=60) is True
    assert limiter._memory_check(key, limit=2, window_seconds=60) is True
    assert limiter._memory_check(key, limit=2, window_seconds=60) is False


def test_memory_window_expires_old_entries() -> None:
    limiter._memory_windows.clear()
    key = "test:expiry"
    # A zero-length window drops every previous timestamp before counting.
    assert limiter._memory_check(key, limit=1, window_seconds=0) is True
    assert limiter._memory_check(key, limit=1, window_seconds=0) is True
