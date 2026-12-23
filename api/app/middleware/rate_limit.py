from __future__ import annotations

import logging
import math
import threading
import time
from collections import defaultdict
from typing import Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException, Request, status

from app.core.config import settings

logger = logging.getLogger("certverify")


def _extract_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        first_ip = forwarded.split(",")[0].strip()
        if first_ip:
            return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class IPRateLimiter:
    """Sliding-window rate limiter with in-memory storage and optional Redis backend."""

    def __init__(self, requests_limit: int = 10, window_seconds: int = 60, bucket: str = "default"):
        self.requests_limit = requests_limit
        self.window_seconds = window_seconds
        self.bucket = bucket
        self._lock = threading.Lock()
        self.history: Dict[str, List[float]] = defaultdict(list)
        self._redis_client = None
        self._redis_failed = False

    def reset(self) -> None:
        with self._lock:
            self.history.clear()

    def _get_redis_client(self):
        if self._redis_failed or settings.RATE_LIMIT_BACKEND.lower() != "redis" or not settings.REDIS_URL:
            return None
        if self._redis_client is not None:
            return self._redis_client
        try:
            import redis.asyncio as aioredis  # type: ignore[import-not-found]

            self._redis_client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
            return self._redis_client
        except Exception as exc:
            logger.warning(f"Redis rate limiter unavailable ({exc}); falling back to in-memory store.")
            self._redis_failed = True
            return None

    def _check_memory(self, key: str, limit: int, window: int) -> Tuple[bool, int, int]:
        now = time.time()
        with self._lock:
            timestamps = [t for t in self.history[key] if now - t < window]
            if len(timestamps) >= limit:
                oldest = min(timestamps) if timestamps else now
                retry_after = max(1, int(math.ceil(window - (now - oldest))))
                self.history[key] = timestamps
                return False, 0, retry_after
            timestamps.append(now)
            self.history[key] = timestamps
            remaining = max(0, limit - len(timestamps))
            return True, remaining, 0

    async def _check_redis(self, key: str, limit: int, window: int) -> Optional[Tuple[bool, int, int]]:
        client = self._get_redis_client()
        if client is None:
            return None
        now = time.time()
        window_start = now - window
        redis_key = f"certverify:rl:{self.bucket}:{key}"
        try:
            pipe = client.pipeline()
            pipe.zremrangebyscore(redis_key, 0, window_start)
            pipe.zcard(redis_key)
            _, current_count = await pipe.execute()
            if int(current_count) >= limit:
                oldest_entries = await client.zrange(redis_key, 0, 0, withscores=True)
                oldest_ts = float(oldest_entries[0][1]) if oldest_entries else now
                retry_after = max(1, int(math.ceil(window - (now - oldest_ts))))
                return False, 0, retry_after
            member = f"{now}:{time.monotonic_ns()}"
            pipe = client.pipeline()
            pipe.zadd(redis_key, {member: now})
            pipe.expire(redis_key, window + 1)
            await pipe.execute()
            remaining = max(0, limit - (int(current_count) + 1))
            return True, remaining, 0
        except Exception as exc:
            logger.warning(f"Redis rate limit check failed ({exc}); falling back to in-memory.")
            self._redis_failed = True
            return None

    async def enforce(
        self,
        ip: str,
        *,
        limit: Optional[int] = None,
        window: Optional[int] = None,
        detail: str = "Too many requests. Please try again shortly.",
    ) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        eff_limit = max(1, int(limit if limit is not None else self.requests_limit))
        eff_window = max(1, int(window if window is not None else self.window_seconds))
        key = f"{self.bucket}:{ip}"

        outcome = await self._check_redis(key, eff_limit, eff_window)
        if outcome is None:
            outcome = self._check_memory(key, eff_limit, eff_window)

        allowed, _, retry_after = outcome
        if not allowed:
            logger.warning(
                f"Rate limit exceeded for bucket={self.bucket} ip={ip} "
                f"(limit={eff_limit}/{eff_window}s, retry_after={retry_after}s)"
            )
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=detail,
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(eff_limit),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(time.time()) + retry_after),
                },
            )

    def check_rate_limit(self, ip: str) -> None:
        allowed, _, retry_after = self._check_memory(
            f"{self.bucket}:{ip}", self.requests_limit, self.window_seconds
        )
        if not allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many verification requests. Please try again in a minute.",
                headers={"Retry-After": str(retry_after)},
            )


auth_limiter = IPRateLimiter(bucket="auth")
verify_limiter = IPRateLimiter(bucket="verify")
upload_limiter = IPRateLimiter(bucket="upload")
limiter = upload_limiter


def reset_rate_limiters() -> None:
    auth_limiter.reset()
    verify_limiter.reset()
    upload_limiter.reset()


def _make_rate_limit_dep(
    rl: IPRateLimiter,
    limit_getter: Callable[[], int],
    window_getter: Callable[[], int],
    detail: str,
):
    async def _dep(request: Request) -> None:
        client_ip = _extract_client_ip(request)
        if client_ip != "unknown":
            await rl.enforce(
                client_ip,
                limit=limit_getter(),
                window=window_getter(),
                detail=detail,
            )

    return _dep


auth_rate_limit_dependency = _make_rate_limit_dep(
    auth_limiter,
    lambda: settings.RATE_LIMIT_AUTH_REQUESTS,
    lambda: settings.RATE_LIMIT_AUTH_WINDOW_SECONDS,
    "Too many login attempts. Please try again later.",
)

verify_rate_limit_dependency = _make_rate_limit_dep(
    verify_limiter,
    lambda: settings.RATE_LIMIT_VERIFY_REQUESTS,
    lambda: settings.RATE_LIMIT_VERIFY_WINDOW_SECONDS,
    "Too many verification lookups. Please try again shortly.",
)

upload_rate_limit_dependency = _make_rate_limit_dep(
    upload_limiter,
    lambda: settings.RATE_LIMIT_UPLOAD_REQUESTS,
    lambda: settings.RATE_LIMIT_UPLOAD_WINDOW_SECONDS,
    "Too many document upload requests. Please try again shortly.",
)

# Backwards compatibility alias used by Phase 2 router
rate_limit_dependency = upload_rate_limit_dependency
