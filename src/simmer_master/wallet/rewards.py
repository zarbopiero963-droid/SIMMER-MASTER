"""Dormant public market rewards adapter; never an account reward/payout API.

No invocation is wired into MCP. Trusted operator configuration is opt-in. The
only possible request is a keyless Polymarket CLOB GET for a public condition.
"""
from collections import deque
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
import re
import threading
import time

import anyio
import httpx

from simmer_master.provider_http import HttpResponse, ProviderError, _json_object, _status_error

_ORIGIN = "https://clob.polymarket.com"
_CONDITION = re.compile(r"0x[0-9a-f]{64}")
_ASSET = re.compile(r"0x[0-9a-f]{40}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_MAX_BODY = 262_144
_LOCAL_RPM = 12


@dataclass(frozen=True)
class MarketRewardView:
    condition_id: str
    daily_rates_by_asset: tuple
    rate_unit: str
    observed_utc_date: str
    has_positive_active_rate: bool
    source: str


def _schema():
    return ProviderError("BLOCKED_PROVIDER_CONTRACT", "Unknown or incomplete market rewards response.")


def _digits(value):
    """Exact unsigned units scaled to hundred-millionths, never float."""
    if type(value) not in (int, Decimal):
        raise _schema()
    if type(value) is int:
        if not 0 <= value <= 10**9:
            raise _schema()
        return value * 10**8
    if not value.is_finite() or not 0 <= value <= 10**9 or value.as_tuple().exponent < -8:
        raise _schema()
    try:
        # Fixed decimal projection bounded above; trim no value before parsing.
        whole, _, fractional = format(value.copy_abs(), "f").partition(".")
        return int(whole) * 10**8 + int(fractional.ljust(8, "0"))
    except ValueError:
        raise _schema() from None


def _date(value):
    if type(value) is not str or not _DATE.fullmatch(value):
        raise _schema()
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise _schema() from None


def _display(units):
    whole, fraction = divmod(units, 10**8)
    return (f"{whole}.{fraction:08d}".rstrip("0").rstrip(".") if fraction else str(whole))


def _project(body, condition, today, source):
    rows = body.get("data")
    limit, count = body.get("limit"), body.get("count")
    if (type(rows) is not list or len(rows) > 1 or type(limit) is not int or not 1 <= limit <= 100
            or type(count) is not int or count != len(rows) or body.get("next_cursor") != "LTE="):
        # A partial page is not evidence that a market is ineligible.
        raise _schema()
    observed = {}
    seen = set()
    if rows:
        row = rows[0]
        if type(row) is not dict or row.get("condition_id") != condition:
            raise ProviderError("SCOPE_DENIED", "Market rewards condition mismatch.")
        configs = row.get("rewards_config")
        if type(configs) is not list or len(configs) > 100:
            raise _schema()
        for config in configs:
            if type(config) is not dict:
                raise _schema()
            entry_id, asset = config.get("id"), config.get("asset_address")
            if (type(entry_id) is not int or not 0 <= entry_id < 2**63 or entry_id in seen or
                    type(asset) is not str or not _ASSET.fullmatch(asset.lower())):
                raise _schema()
            seen.add(entry_id)
            first, last = _date(config.get("start_date")), _date(config.get("end_date"))
            rate = _digits(config.get("rate_per_day"))
            if last < first:
                raise _schema()
            if first <= today <= last:
                key = asset.lower()
                observed[key] = observed.get(key, 0) + rate
    return MarketRewardView(condition, tuple((k, _display(v)) for k, v in sorted(observed.items())),
                            "asset_units/day", today.isoformat(), any(observed.values()), source)


class PublicMarketRewards:
    def __init__(self, *, enabled=False, transport=None):
        if type(enabled) is not bool:
            raise ValueError("Trusted public rewards setting must be boolean")
        self._enabled = enabled
        self._transport = transport
        self._requests = deque()
        self._lock = threading.Lock()

    def status(self, condition_id, *, sponsored=False):
        if not self._enabled:
            raise ProviderError("POLICY_DENIED", "Public market rewards reader is not enabled.")
        if type(condition_id) is not str or not _CONDITION.fullmatch(condition_id) or type(sponsored) is not bool:
            raise ProviderError("VALIDATION_ERROR", "Invalid public market rewards selector.")
        with self._lock:
            now = time.monotonic()
            while self._requests and now - self._requests[0] >= 60:
                self._requests.popleft()
            if len(self._requests) >= _LOCAL_RPM:
                raise ProviderError("RATE_LIMITED", "Local market rewards read budget reached.")
            self._requests.append(now)
        return anyio.run(self._fetch, condition_id, sponsored)

    async def _fetch(self, condition, sponsored):
        url = f"{_ORIGIN}/rewards/markets/{condition}"
        try:
            with anyio.fail_after(10):
                async with httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                             timeout=5.0, transport=self._transport,
                                             headers={"Accept": "application/json",
                                                      "Accept-Encoding": "identity"}) as client:
                    async with client.stream("GET", url, params={"sponsored": "true"} if sponsored else None) as response:
                        if response.status_code != 200:
                            raise _status_error(HttpResponse(response.status_code, dict(response.headers), b""))
                        if response.headers.get("content-encoding", "identity").lower() != "identity":
                            raise _schema()
                        data = bytearray()
                        # A normal transport streams bytes; MockTransport may already have consumed them.
                        async for part in response.aiter_bytes(chunk_size=4096):
                            if len(data) + len(part) > _MAX_BODY:
                                raise _schema()
                            data.extend(part)
                        raw = HttpResponse(200, dict(response.headers), data)
        except (TimeoutError, httpx.TimeoutException):
            raise ProviderError("TIMEOUT", "Public market rewards read timed out.") from None
        except httpx.RequestError:
            raise ProviderError("UPSTREAM_UNAVAILABLE", "Public market rewards read failed.") from None
        return _project(_json_object(raw), condition, datetime.now(timezone.utc).date(),
                        "polymarket_clob_public" if self._transport is None else "local_fixture")
