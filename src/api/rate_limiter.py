import time
from collections import defaultdict, deque
from fastapi import Request, HTTPException, status
from src.config import settings

class SlidingWindowRateLimiter:
    """
    Sliding window in-memory rate limiter per IP address or client identifier.
    """
    def __init__(self, limit_per_minute: int = 120):
        self.limit = limit_per_minute
        self.window_s = 60.0
        self.requests = defaultdict(deque)

    def check(self, client_id: str):
        now = time.time()
        q = self.requests[client_id]

        # Purge timestamps outside sliding window
        while q and q[0] <= now - self.window_s:
            q.popleft()

        if len(q) >= self.limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Rate limit exceeded ({self.limit} req/min). Please try again shortly."
            )

        q.append(now)

rate_limiter = SlidingWindowRateLimiter(limit_per_minute=settings.rate_limit_per_minute)

async def rate_limit_middleware(request: Request):
    client_ip = request.client.host if request.client else "127.0.0.1"
    rate_limiter.check(client_ip)
