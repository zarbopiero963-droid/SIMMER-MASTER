"""Private public-read transport gate. No retries; honor upstream rate limits."""
from email.utils import parsedate_to_datetime
import socket
import ssl
from threading import Lock, Timer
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


class Deadline:
    """Total time of one HTTP exchange, response headers included.

    The client timeouts restart at every received byte, so a provider that
    drips its headers could hold a synchronous read far longer. At expiry the
    connected socket is shut down, which wakes the blocked read; it is never
    closed here, because its descriptor could be reused while still being read.
    Connecting is not covered: name resolution, each address tried and the TLS
    handshake keep only their own limits, and expiry then acts once connected.
    """
    def __init__(self, seconds):
        self.expired = False
        self._lock = Lock()
        self._socket = None
        self._timer = Timer(seconds, self._expire)
        self._timer.daemon = True

    def __enter__(self):
        self._timer.start()
        return self

    def __exit__(self, *_):
        self._timer.cancel()

    def trace(self, name, info):
        """httpx "trace" request extension: learns the socket when it is connected."""
        if name in ("connection.connect_tcp.complete", "connection.start_tls.complete"):
            with self._lock:
                self._socket = info["return_value"].get_extra_info("socket")
                self._cut()

    def _expire(self):
        with self._lock:
            self.expired = True
            self._cut()

    def _cut(self):
        if self.expired and self._socket is not None:
            try:
                # The plain call: SSLSocket.shutdown would drop the TLS state in use.
                socket.socket.shutdown(self._socket, socket.SHUT_RDWR)
            except OSError:
                pass  # already closed, or replaced by its TLS wrapper


class RateLimitedGET:
    """One trusted provider transport; hold on 429, or on 503 with Retry-After.

    Constructed only at explicit local bootstrap. A new process must not be used
    to circumvent provider rate limits; this is not a distributed limiter.
    """
    def __init__(self, request, *, beside=None):
        """``beside``: another channel to the same provider. They do not wait for each other, but one pause holds both."""
        self.request = request
        self._lock = Lock()
        self._hold = {"until": 0.0} if beside is None else beside._hold

    def __call__(self, method, url, pairs):
        with self._lock:
            if monotonic() < self._hold["until"]:
                return 429, b""
            try:
                status, body = self.request(method, url, pairs)
            except ValueError as exc:
                # A transport raises a 503 only when it carries Retry-After.
                if getattr(exc, "http_status", None) in (429, 503):
                    delay = getattr(exc, "retry_after", DEFAULT_DELAY)
                    self._pause(max(DEFAULT_DELAY, delay))
                raise
            if type(status) is int and status == 429:
                self._pause(DEFAULT_DELAY)
            return status, body

    def _pause(self, delay):
        self._hold["until"] = max(self._hold["until"], monotonic() + delay)


def tls_detail(exc):
    """TLS_UNVERIFIED when the server's certificate was refused: an identity problem, not an outage."""
    while exc is not None:
        if isinstance(exc, ssl.SSLCertVerificationError):
            return "TLS_UNVERIFIED"
        exc = exc.__cause__ or exc.__context__
    return None


def is_direct(transport, request):
    return type(transport) is RateLimitedGET and transport.request is request
