import time
import logging
from collections import defaultdict
from fastapi import HTTPException, Request, status

logger = logging.getLogger("certverify")

class IPRateLimiter:
    def __init__(self, requests_limit: int = 10, window_seconds: int = 60):
        self.requests_limit = requests_limit
        self.window_seconds = window_seconds
        # Maps client IP to list of request timestamps
        self.history = defaultdict(list)

    def check_rate_limit(self, ip: str):
        now = time.time()
        # Filter out timestamps older than the sliding window
        self.history[ip] = [t for t in self.history[ip] if now - t < self.window_seconds]
        
        if len(self.history[ip]) >= self.requests_limit:
            logger.warning(f"Rate limit exceeded for IP: {ip}. Active requests in window: {len(self.history[ip])}")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many verification requests. Please try again in a minute."
            )
        
        self.history[ip].append(now)

# Default: 10 requests per minute
limiter = IPRateLimiter(requests_limit=10, window_seconds=60)

async def rate_limit_dependency(request: Request):
    """
    FastAPI dependency to rate limit public endpoints.
    """
    client_ip = request.client.host if request.client else "unknown"
    if client_ip != "unknown":
        limiter.check_rate_limit(client_ip)
