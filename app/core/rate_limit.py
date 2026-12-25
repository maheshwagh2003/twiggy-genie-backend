import time
from collections import defaultdict, deque

from fastapi import Request

from app.config import get_settings
from app.core.exceptions import RateLimitError


class RateLimiter:
    def __init__(self, limit_per_minute: int):
        self.limit = limit_per_minute
        self.hits: dict[str, deque] = defaultdict(deque)

    def __call__(self, request: Request) -> None:
        fwd = request.headers.get("x-forwarded-for")
        key = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= self.limit:
            raise RateLimitError("Too many requests, slow down.")
        q.append(now)


eval_rate_limiter = RateLimiter(get_settings().eval_rate_limit_per_minute)