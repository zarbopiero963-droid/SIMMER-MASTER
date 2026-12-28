"""Dormant keyless HIP-4 book reader: exactly one public /info discriminator."""
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
import re
import threading
import time

import anyio
import httpx

from simmer_master.provider_http import HttpResponse, ProviderError, _json_object, _status_error

URL = "https://api.hyperliquid.xyz/info"


@dataclass(frozen=True)
class Level:
    price: Decimal
    contracts: Decimal
    orders: int


@dataclass(frozen=True)
class Book:
    coin: str
    observed_utc_ms: int
    bids: tuple[Level, ...]
    asks: tuple[Level, ...]
    source: str


def _schema():
    return ProviderError("BLOCKED_PROVIDER_CONTRACT", "Unknown HIP-4 public book shape.")


def _decimal(v):
    if type(v) is not str or not re.fullmatch(r"[0-9]{1,14}(?:\.[0-9]{1,12})?", v):
        raise _schema()
    return Decimal(v)


def _project(body, coin, source):
    stamp, levels = body.get("time"), body.get("levels")
    if body.get("coin") != coin:
        raise ProviderError("SCOPE_DENIED", "Unexpected book instrument.")
    if type(stamp) is not int or not 1 <= stamp < 2**53 or type(levels) is not list or len(levels) != 2:
        raise _schema()
    result = []
    for side, entries in enumerate(levels):
        if type(entries) is not list or len(entries) > 20:
            raise _schema()
        book_side = []
        for raw in entries:
            if type(raw) is not dict:
                raise _schema()
            price, size, orders = _decimal(raw.get("px")), _decimal(raw.get("sz")), raw.get("n")
            if not (0 < price <= 1 and size > 0 and type(orders) is int and 1 <= orders <= 2**31 - 1):
                raise _schema()
            if book_side and (book_side[-1].price <= price if side == 0 else book_side[-1].price >= price):
                raise _schema()
            book_side.append(Level(price, size, orders))
        result.append(tuple(book_side))
    bids, asks = result
    if bids and asks and bids[0].price >= asks[0].price:
        raise _schema()
    return Book(coin, stamp, bids, asks, source)


class PublicHip4Book:
    def __init__(self, *, enabled=False, transport=None):
        if type(enabled) is not bool:
            raise ValueError("Trusted public book setting must be boolean.")
        self._enabled, self._transport = enabled, transport
        self._lock, self._attempts = threading.Lock(), deque()
        self._blocked_until = 0.0

    async def get(self, outcome, side):
        if not self._enabled:
            raise ProviderError("POLICY_DENIED", "Public HIP-4 book is disabled.")
        if type(outcome) is not int or not 0 <= outcome < 2**31 or side not in ("YES", "NO"):
            raise ProviderError("VALIDATION_ERROR", "Explicit HIP-4 outcome and side required.")
        coin = "#" + str(outcome * 10 + (side == "NO"))
        with self._lock:
            now = time.monotonic()
            while self._attempts and now - self._attempts[0] >= 60:
                self._attempts.popleft()
            if now < self._blocked_until or len(self._attempts) >= 12:
                raise ProviderError("RATE_LIMITED", "Public book local read budget reached.")
            self._attempts.append(now)
        try:
            with anyio.fail_after(10):
                async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=5.0,
                                             transport=self._transport,
                                             headers={"Accept": "application/json",
                                                      "Accept-Encoding": "identity"}) as client:
                    async with client.stream("POST", URL, json={"type": "l2Book", "coin": coin}) as response:
                        if response.status_code != 200:
                            error = _status_error(HttpResponse(response.status_code, dict(response.headers), b""))
                            if response.status_code == 429:
                                with self._lock:
                                    self._blocked_until = max(self._blocked_until, time.monotonic()
                                                              + max(60, (error.retry_after_ms or 0) / 1000))
                            raise error
                        if response.headers.get("content-encoding", "identity").lower() != "identity":
                            raise _schema()
                        data = bytearray()
                        async for part in response.aiter_bytes(chunk_size=4096):
                            if len(data) + len(part) > 65536:
                                raise _schema()
                            data.extend(part)
                        raw = HttpResponse(200, dict(response.headers), bytes(data))
        except (TimeoutError, httpx.TimeoutException):
            raise ProviderError("TIMEOUT", "Public HIP-4 book timed out.") from None
        except httpx.RequestError:
            raise ProviderError("UPSTREAM_UNAVAILABLE", "Public HIP-4 book unavailable.") from None
        return _project(_json_object(raw), coin, "hyperliquid_public" if self._transport is None else "local_fixture")
