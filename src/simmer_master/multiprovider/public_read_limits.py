"""Private public-read transport gate. No retries; honor upstream rate limits."""
from email.utils import parsedate_to_datetime
from threading import Lock
from time import monotonic, time

DEFAULT_DELAY = 60.0


def retry_delay(header):
    try:
        if type(header) is not str:
            return DEFAULT_DELAY
        value = header.strip()
        if value.isascii() and value.isdecimal():
            return max(DEFAULT_DELAY, float(int(value))) if len(value) <= 18 else float("inf")
        deadline = parsedate_to_datetime(value)
        if deadline.tzinfo is not None:
            return max(DEFAULT_DELAY, deadline.timestamp() - time())
    except (ValueError, OverflowError, TypeError):
        pass
    return DEFAULT_DELAY


class RateLimitedGET:
    """One trusted provider transport; hold on 429 including Retry-After.

    Constructed only at explicit local bootstrap. A new process must not be used
    to circumvent provider rate limits; this is not a distributed limiter.
    """
    def __init__(self, request):
        self.request = request
        self._lock = Lock()
        self._until = 0.0

    def __call__(self, method, url, pairs):
        with self._lock:
            if monotonic() < self._until:
                return 429, b""
            try:
                status, body = self.request(method, url, pairs)
            except ValueError as exc:
                if getattr(exc, "http_status", None) == 429:
                    delay = getattr(exc, "retry_after", DEFAULT_DELAY)
                    self._until = monotonic() + max(DEFAULT_DELAY, delay)
                raise
            if type(status) is int and status == 429:
                self._until = monotonic() + DEFAULT_DELAY
            return status, body


def is_direct(transport, request):
    return type(transport) is RateLimitedGET and transport.request is request
