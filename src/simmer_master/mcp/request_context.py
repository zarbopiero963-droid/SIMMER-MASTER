"""Private HTTP request correlation and bounded per-listener admission."""
from contextvars import ContextVar
from math import ceil
from time import monotonic
from uuid import uuid4

http_request_id: ContextVar[str | None] = ContextVar("http_request_id", default=None)


def correlation_id():
    return http_request_id.get() or uuid4().hex


class RateBucket:
    """Fixed-capacity token bucket; no storage or keys from the request.

    Construct and use within one ASGI event loop. There is no await between
    reading and updating the balance. Intended for one configured grant, not
    a distributed rate limit or a tenant registry.
    """

    def __init__(self, burst, per_minute, *, clock=monotonic):
        if any(type(n) is not int or not 1 <= n <= 3600 for n in (burst, per_minute)):
            raise ValueError("Invalid bounded request allowance")
        self.burst = burst
        self.rate = per_minute / 60
        self.tokens = float(burst)
        self.clock = clock
        self.when = clock()

    def retry_after(self):
        now = max(self.when, self.clock())
        self.tokens = min(self.burst, self.tokens + (now - self.when) * self.rate)
        self.when = now
        if self.tokens < 1:
            return max(1, ceil((1 - self.tokens) / self.rate))
        self.tokens -= 1
        return None
