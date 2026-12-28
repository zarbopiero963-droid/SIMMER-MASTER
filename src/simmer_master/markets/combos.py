"""Opt-in public RFQ catalog only; no quote request, identity, or financial access."""
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
import re
import threading
import time

import anyio
import httpx

from simmer_master.provider_http import HttpResponse, ProviderError, _json_object, _status_error

URL = "https://combos-rfq-api.polymarket.com/v1/rfq/combo-markets"
_TOKEN = re.compile(r"[1-9][0-9]{0,77}")
_CONDITION = re.compile(r"0x[0-9a-f]{64}")
_CURSOR = re.compile(r"[A-Za-z0-9_+/=.-]{1,256}")
_PROBABILITY = re.compile(r"(?:0(?:\.[0-9]{1,8})?|1(?:\.0{1,8})?)")


@dataclass(frozen=True)
class Leg:
    condition: str
    tokens: tuple[str, str]
    prices: tuple[Decimal, Decimal]


@dataclass(frozen=True)
class Catalog:
    legs: tuple[Leg, ...]
    next_cursor: str | None
    source: str


def _schema():
    return ProviderError("BLOCKED_PROVIDER_CONTRACT", "Unknown combo catalog response.")


def probability(raw):
    if type(raw) not in (str, Decimal, int):
        raise _schema()
    if type(raw) is str and len(raw) > 10:
        raise _schema()
    if not _PROBABILITY.fullmatch(str(raw)):
        raise _schema()
    return Decimal(raw)


def _project(body, limit, cursor, source):
    rows = body.get("markets")
    nxt = body.get("next_cursor")
    if (type(rows) is not list or len(rows) > limit or "next_cursor" not in body
            or (nxt is not None and (type(nxt) is not str or not _CURSOR.fullmatch(nxt) or nxt == cursor))):
        raise _schema()
    conditions, tokens, legs = set(), set(), []
    for row in rows:
        if type(row) is not dict:
            raise _schema()
        condition, pair, prices = (row.get(k) for k in ("condition_id", "position_ids", "outcome_prices"))
        if (type(condition) is not str or not _CONDITION.fullmatch(condition) or condition in conditions
                or row.get("outcomes") != ["Yes", "No"] or type(pair) is not list or len(pair) != 2
                or any(type(t) is not str or not _TOKEN.fullmatch(t) or int(t) >= 2**256 or t in tokens for t in pair)
                or pair[0] == pair[1] or type(prices) is not list or len(prices) != 2):
            raise _schema()
        conditions.add(condition)
        tokens.update(pair)
        legs.append(Leg(condition, tuple(pair), tuple(probability(p) for p in prices)))
    return Catalog(tuple(legs), nxt, source)


class PublicComboCatalog:
    def __init__(self, *, enabled=False, transport=None):
        if type(enabled) is not bool:
            raise ValueError("Trusted combo setting must be boolean")
        self.enabled, self._transport = enabled, transport
        self._lock, self._attempts = threading.Lock(), deque()
        self._blocked_until = 0.0

    async def page(self, *, limit=100, cursor=None):
        if not self.enabled:
            raise ProviderError("POLICY_DENIED", "Public combo catalog is disabled.")
        if (type(limit) is not int or not 1 <= limit <= 100
                or (cursor is not None and (type(cursor) is not str or not _CURSOR.fullmatch(cursor)))):
            raise ProviderError("VALIDATION_ERROR", "Invalid public combo page selector.")
        with self._lock:
            now = time.monotonic()
            while self._attempts and now - self._attempts[0] >= 60:
                self._attempts.popleft()
            if now < self._blocked_until or len(self._attempts) >= 12:
                raise ProviderError("RATE_LIMITED", "Local combo catalog read budget reached.")
            self._attempts.append(now)
        params = {"limit": limit}
        if cursor is not None:
            params["cursor"] = cursor
        try:
            with anyio.fail_after(10):
                async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=5.0,
                                             transport=self._transport,
                                             headers={"Accept": "application/json", "Accept-Encoding": "identity"}) as client:
                    async with client.stream("GET", URL, params=params) as reply:
                        if reply.status_code != 200:
                            error = _status_error(HttpResponse(reply.status_code, dict(reply.headers), b""))
                            if reply.status_code == 429:
                                with self._lock:
                                    self._blocked_until = max(self._blocked_until, time.monotonic() +
                                                              max(60, (error.retry_after_ms or 0) / 1000))
                            raise error
                        if reply.headers.get("content-encoding", "identity").lower() != "identity":
                            raise _schema()
                        data = bytearray()
                        async for part in reply.aiter_bytes(chunk_size=4096):
                            if len(data) + len(part) > 262144:
                                raise _schema()
                            data.extend(part)
                        raw = HttpResponse(200, dict(reply.headers), bytes(data))
        except (TimeoutError, httpx.TimeoutException):
            raise ProviderError("TIMEOUT", "Public combo catalog timed out.") from None
        except httpx.RequestError:
            raise ProviderError("UPSTREAM_UNAVAILABLE", "Public combo catalog is unavailable.") from None
        return _project(_json_object(raw), limit, cursor,
                        "polymarket_rfq_public" if self._transport is None else "local_fixture")
