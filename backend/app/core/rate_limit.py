"""Fixed-window rate limiting for auth and chat endpoints.

Redis is the shared store so limits hold across every API process. If Redis is
unavailable the limiter falls back to an in-process counter and logs a warning:
an attacker must never be able to disable brute-force protection by taking the
cache down. Keys are scoped by client address and a caller-supplied bucket.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import Depends, Request
from redis.asyncio import Redis

from app.core.config import Settings, get_settings
from app.core.exceptions import AppError

logger = logging.getLogger(__name__)

# Small cache of in-process counters used only when Redis is unreachable.
_memory_windows: dict[str, list[float]] = defaultdict(list)
_redis_unavailable_until = 0.0
_REDIS_RETRY_SECONDS = 30.0


def _client_address(request: Request, settings: Settings) -> str:
    if settings.trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            # The left-most entry is the original client when a trusted proxy
            # appends to the header. Only enable this behind a known proxy.
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _memory_check(key: str, limit: int, window_seconds: int) -> bool:
    now = time.monotonic()
    cutoff = now - window_seconds
    timestamps = _memory_windows[key]
    timestamps[:] = [stamp for stamp in timestamps if stamp > cutoff]
    if len(timestamps) >= limit:
        return False
    timestamps.append(now)
    return True


async def _redis_check(
    *,
    redis_url: str,
    key: str,
    limit: int,
    window_seconds: int,
) -> bool:
    client = Redis.from_url(
        redis_url,
        socket_connect_timeout=0.25,
        socket_timeout=0.25,
        decode_responses=True,
    )
    try:
        count = await client.incr(key)
        if count == 1:
            await client.expire(key, window_seconds)
        return int(count) <= limit
    finally:
        await client.aclose()


def rate_limit(
    bucket: str,
    *,
    limit: int,
    window_seconds: int = 60,
) -> Callable[..., Coroutine[Any, Any, None]]:
    """Build a FastAPI dependency that enforces one rate-limit bucket."""

    async def dependency(
        request: Request,
        settings: Settings = Depends(get_settings),
    ) -> None:
        if not settings.rate_limit_enabled:
            return

        global _redis_unavailable_until

        client = _client_address(request, settings)
        key = f"aegis:rl:{bucket}:{client}"
        allowed: bool | None = None

        if time.monotonic() >= _redis_unavailable_until:
            try:
                allowed = await _redis_check(
                    redis_url=settings.redis_url,
                    key=key,
                    limit=limit,
                    window_seconds=window_seconds,
                )
            except Exception as exc:  # noqa: BLE001 - degrade, never fail open silently
                _redis_unavailable_until = time.monotonic() + _REDIS_RETRY_SECONDS
                logger.warning(
                    "Rate limiter Redis unavailable; using in-process fallback: %s",
                    type(exc).__name__,
                )

        if allowed is None:
            allowed = _memory_check(key, limit, window_seconds)

        if not allowed:
            raise AppError(
                code="RATE_LIMITED",
                message="Too many requests. Please try again shortly.",
                status_code=429,
                details={"bucket": bucket, "retry_after_seconds": window_seconds},
            )

    return dependency
