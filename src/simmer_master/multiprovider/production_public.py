"""P2 production-labelled public observations, opt-in and credentialless.

This module has no account, signer, order, execution, listener, or automatic
fallback. A successful public GET does not attest production availability for
execution. Callbacks are trusted fixture boundaries, not MCP request arguments.
"""
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
import json
from time import monotonic
from types import MappingProxyType
from urllib.parse import urlencode

import httpx

from .core import Environment, Profile
from .public_read_limits import RateLimitedGET, is_direct, retry_delay
from . import kalshi_public as kalshi
from . import polymarket_public as poly
from . import sx_v3_read as sx
from .sx_v3_contract import ROUTES as SX_ROUTES

SX_MAINNET = Profile("sx_bet", Environment.LIVE)
SIMMER_PRODUCTION = Profile("simmer", Environment.LIVE)
SX_ORIGIN = "https://api.sx.bet"
SX_CHAIN_ID = 4162
SIMMER_HEALTH = "https://api.simmer.markets/api/sdk/health"
SX_PUBLIC = MappingProxyType({name: spec for name, spec in SX_ROUTES.items() if spec[1] == "PUBLIC"})
MAX_URL = 16384
DEADLINE = 10.0


class ReadError(ValueError):
    def __init__(self, code, http_status=None, retry_after=60.0):
        self.code, self.http_status, self.retry_after = code, http_status, retry_after
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class Cursor:
    profile: Profile
    operation: str
    filters: tuple
    token: str


@dataclass(frozen=True, slots=True)
class Snapshot:
    profile: Profile
    operation: str
    received_at: datetime
    source: str
    data: dict | list
    cursor: Cursor | None = None


def _now():
    return datetime.now(timezone.utc)


def _instant(clock):
    instant = clock()
    if type(instant) is not datetime or instant.utcoffset() is None:
        raise ReadError("INVALID_CLOCK")
    return instant.astimezone(timezone.utc)


def _bounded_get(url, pairs, max_bytes):
    # Private primitive; all call sites first enforce an operation-specific
    # fixed HTTPS allowlist. No ambient proxies, cookies, headers or keys.
    if len(url) + len(urlencode(pairs)) + 1 > MAX_URL:
        raise ReadError("QUERY_TOO_LARGE")
    deadline = monotonic() + DEADLINE
    try:
        with httpx.Client(verify=True, trust_env=False, follow_redirects=False,
                          timeout=httpx.Timeout(5.0, connect=3.0),
                          headers={"Accept": "application/json", "Accept-Encoding": "identity"}) as client:
            with client.stream("GET", url, params=pairs) as response:
                if monotonic() > deadline:
                    raise ReadError("TRANSPORT_TIMEOUT")
                if response.status_code == 429:
                    raise ReadError("PROVIDER_RATE_LIMIT",429,retry_delay(response.headers.get("Retry-After")))
                if response.status_code != 200:
                    return response.status_code, b""
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise ReadError("INVALID_RESPONSE")
                body = bytearray()
                for chunk in response.iter_raw():
                    if monotonic() > deadline:
                        raise ReadError("TRANSPORT_TIMEOUT")
                    if len(chunk) + len(body) > max_bytes:
                        raise ReadError("INVALID_RESPONSE")
                    body.extend(chunk)
                return 200, bytes(body)
    except httpx.TimeoutException:
        raise ReadError("TRANSPORT_TIMEOUT") from None
    except httpx.HTTPError:
        raise ReadError("TRANSPORT_FAILED") from None


def _sx_get(method, url, pairs):
    if method != "GET" or url not in {SX_ORIGIN + spec[0] for spec in SX_PUBLIC.values()}:
        raise ReadError("TRANSPORT_DENIED")
    return _bounded_get(url, pairs, sx.MAX_RESPONSE_BYTES)


def _kalshi_get(method, url, pairs):
    root = kalshi.ROOTS[kalshi.PRODUCTION_PUBLIC]
    if method != "GET" or not url.startswith(root + "/"):
        raise ReadError("TRANSPORT_DENIED")
    path = url[len(root):]
    parts = path.split("/")
    fixed = {spec[0] for spec in kalshi.ROUTES.values() if "{" not in spec[0]}
    dynamic = (len(parts) == 3 and parts[1] in {"series", "events", "markets"}
               and kalshi._TICKER.fullmatch(parts[2]) and path not in kalshi._FIXED_PEERS)
    book = (len(parts) == 4 and parts[1] == "markets" and parts[3] == "orderbook"
            and kalshi._TICKER.fullmatch(parts[2]))
    if path not in fixed and not dynamic and not book:
        raise ReadError("TRANSPORT_DENIED")
    try:
        return _bounded_get(url, pairs, kalshi.MAX_RESPONSE)
    except ReadError as e:
        raise kalshi.ReadError(e.code, e.http_status, e.retry_after) from None


def _simmer_get(method, url, pairs):
    if method != "GET" or url != SIMMER_HEALTH or pairs != ():
        raise ReadError("TRANSPORT_DENIED")
    return _bounded_get(url, pairs, 65536)


def _invoke(transport, url, query):
    try:
        status, body = transport("GET", url, query)
    except ReadError:
        raise
    except (OSError, ValueError, TypeError):
        raise ReadError("TRANSPORT_FAILED") from None
    if type(status) is not int:
        raise ReadError("INVALID_RESPONSE")
    if status != 200:
        raise ReadError({400: "PROVIDER_BAD_REQUEST", 401: "PROVIDER_UNAUTHENTICATED",
                         403: "PROVIDER_DENIED", 404: "PROVIDER_NOT_FOUND", 405: "PROVIDER_METHOD_DENIED",
                         422: "PROVIDER_BAD_REQUEST", 429: "PROVIDER_RATE_LIMIT", 503: "PROVIDER_UNAVAILABLE"}.get(
                             status, "PROVIDER_HTTP_ERROR"), status)
    return status, body


def _sx_event_id(row, names):
    # Official pin uses sportXeventId; some recorded provider fixtures use
    # sportXEventId. Never silently choose between conflicting aliases.
    values = [row[name] for name in names if name in row]
    if not values or any(type(v) is not str or not v for v in values) or len(set(values)) != 1:
        raise ReadError("INVALID_EVENT_ID")
    return values[0]


def _sx_unique_rows(rows, identity):
    if type(rows) is not list:
        raise ReadError("INVALID_RESPONSE")
    seen=set()
    for row in rows:
        if type(row) is not dict:
            raise ReadError("INVALID_RESPONSE")
        key=identity(row)
        if key in seen:
            raise ReadError("DUPLICATE_ID")
        seen.add(key)


def _sx_id(row, name, kind):
    value=row.get(name)
    if type(value) is not kind or (kind is str and not value) or (kind is int and value<0):
        raise ReadError("INVALID_RESPONSE")
    return value


def _sx_validate_context(operation, data, params):
    if operation == "getSports":
        _sx_unique_rows(data,lambda row:_sx_id(row,"sportId",int))
    elif operation in {"getLeagues","getActiveLeagues"}:
        _sx_unique_rows(data,lambda row:_sx_id(row,"leagueId",int))
        if "sportId" in params and any(_sx_id(row,"sportId",int)!=params["sportId"] for row in data):
            raise ReadError("RESPONSE_OUTSIDE_PARENT")
    elif operation == "getActiveFixtures":
        _sx_unique_rows(data,lambda row:_sx_event_id(row,("sportXEventId","sportXeventId","eventId")))
        if any(_sx_id(row,"leagueId",int)!=params["leagueId"] for row in data):
            raise ReadError("RESPONSE_OUTSIDE_PARENT")
    elif operation == "getFixtureStatus":
        if not data.keys() <= set(params["sportXEventIds"]) or any(type(row) is not dict for row in data.values()):
            raise ReadError("RESPONSE_OUTSIDE_PARENT")
    elif operation == "getLiveScores":
        def ident(row):return _sx_event_id(row,("sportXEventId","sportXeventId"))
        _sx_unique_rows(data,ident)
        if any(ident(row) not in params["sportXEventIds"] for row in data):
            raise ReadError("RESPONSE_OUTSIDE_PARENT")
    elif operation == "getPublicTradesV3":
        rows=data.get("trades")
        _sx_unique_rows(rows,lambda row:_sx_id(row,"tradeId",str))
        if len(rows)>params["perPage"]:
            raise ReadError("INVALID_PAGE")
        for row in rows:
            h=_sx_id(row,"marketHash",str)
            if not sx._HASH.fullmatch(h):
                raise ReadError("INVALID_RESPONSE")
            if ("marketHash" in params and h.lower()!=params["marketHash"].lower()
                    or "eventId" in params and row.get("eventId")!=params["eventId"]):
                raise ReadError("RESPONSE_OUTSIDE_PARENT")


@dataclass(frozen=True, slots=True)
class SXMainnetPublicRead:
    transport: object
    clock: object

    @classmethod
    def direct(cls):
        return cls(RateLimitedGET(_sx_get), _now)

    def __post_init__(self):
        if not callable(self.transport) or not callable(self.clock):
            raise ReadError("TRANSPORT_OR_CLOCK_MISSING")

    @property
    def profile(self):
        return SX_MAINNET

    def _read_wire(self, operation, query):
        path, _, _, shape, arrays = SX_PUBLIC[operation]
        status, body = _invoke(self.transport, SX_ORIGIN + path, query)
        try:
            return sx._decode_response(operation, status, body, shape, arrays)["data"]
        except sx.ReadError as e:
            raise ReadError(e.code, e.http_status) from None

    def read(self, operation, **params):
        if type(operation) is not str or operation not in SX_PUBLIC:
            raise ReadError("OPERATION_NOT_AVAILABLE")
        _, _, spec, _, _ = SX_PUBLIC[operation]
        if operation == "getActiveMarkets":
            params.setdefault("pageSize",25)
        elif operation == "getPublicTradesV3":
            params.setdefault("perPage",50)
        cursor_field = {"getActiveMarkets": "paginationKey", "getPublicTradesV3": "nextKey"}.get(operation)
        if cursor_field is not None and cursor_field in params:
            raise ReadError("CURSOR_SCOPE_DENIED")
        has_cursor = "cursor" in params
        cursor = params.pop("cursor", None)
        try:
            query = sx._query(operation, params, spec)
            sx._semantic_query(operation, params)
            if operation == "getPublicTradesV3" and {"marketHash", "eventId"} <= params.keys():
                raise ReadError("CONFLICTING_MARKET_FILTERS")
            filters = tuple(query)
            if has_cursor:
                if (cursor_field is None or type(cursor) is not Cursor
                        or (cursor.profile, cursor.operation, cursor.filters) != (self.profile, operation, filters)):
                    raise ReadError("CURSOR_SCOPE_DENIED")
                token = sx._scalar(cursor.token, "string", {})
                query = (*query, (cursor_field, token))
        except sx.ReadError as e:
            raise ReadError(e.code, e.http_status) from None
        # A mainnet profile is not inferred from a Toronto-shaped response.
        metadata = self._read_wire("getMetadataObv3", ())
        domain = metadata.get("domain")
        if (type(metadata.get("chainId")) is not int or metadata["chainId"] != SX_CHAIN_ID
                or type(domain) is not dict or type(domain.get("chainId")) is not int
                or domain["chainId"] != SX_CHAIN_ID):
            raise ReadError("PRODUCTION_CHAIN_MISMATCH")
        data = metadata if operation == "getMetadataObv3" else self._read_wire(operation, query)
        next_cursor = None
        _sx_validate_context(operation,data,params)
        if operation in {"getActiveMarkets", "findMarkets", "getPopularMarkets"}:
            rows = data["markets"] if operation == "getActiveMarkets" else data
            hashes = [row["marketHash"].lower() for row in rows]
            if len(set(hashes)) != len(hashes):
                raise ReadError("DUPLICATE_MARKET_ID")
            if operation == "getActiveMarkets":
                if len(rows) > params["pageSize"]:
                    raise ReadError("INVALID_PAGE")
                for row in rows:
                    if (("eventId" in params and _sx_event_id(row,("sportXEventId","sportXeventId")) != params["eventId"])
                        or ("leagueId" in params and (type(row.get("leagueId")) is not int
                            or row["leagueId"] != params["leagueId"]))
                        or ("sportIds" in params and (type(row.get("sportId")) is not int
                            or row["sportId"] not in params["sportIds"]))):
                        raise ReadError("MARKET_OUTSIDE_PARENT")
            elif operation == "findMarkets" and not set(hashes) <= {h.lower() for h in params["marketHashes"]}:
                raise ReadError("MARKET_OUTSIDE_PARENT")
        if type(data) is dict and data.get("nextKey") is not None:
            token = data["nextKey"]
            try:
                token = sx._scalar(token, "string", {"maxLength":4096})
            except sx.ReadError:
                raise ReadError("INVALID_RESPONSE") from None
            if cursor_field is None or (has_cursor and token == cursor.token):
                raise ReadError("INVALID_RESPONSE")
            next_cursor = Cursor(self.profile, operation, filters, token)
        return Snapshot(self.profile, operation, _instant(self.clock),
                        "SX_MAINNET_PUBLIC_HTTPS" if is_direct(self.transport, _sx_get) else "SX_MAINNET_PUBLIC_INJECTED",
                        data, next_cursor)


class KalshiProductionPublicRead(kalshi.KalshiPublicRead):
    """Fixed production profile; the existing injected Demo remains unchanged."""

    __slots__ = ()

    @classmethod
    def direct(cls):
        return cls(kalshi.PRODUCTION_PUBLIC, RateLimitedGET(_kalshi_get), _now)

    def __post_init__(self):
        super().__post_init__()
        if self.profile != kalshi.PRODUCTION_PUBLIC:
            raise kalshi.ReadError("PROFILE_NOT_ENABLED")

    def read(self, operation, **params):
        snap = super().read(operation, **params)
        return replace(snap, source="KALSHI_PUBLIC_REST_HTTPS" if is_direct(self.transport, _kalshi_get)
                       else snap.source)


@dataclass(frozen=True, slots=True)
class SimmerProductionPublicRead:
    transport: object
    clock: object

    @classmethod
    def direct(cls):
        return cls(RateLimitedGET(_simmer_get), _now)

    def __post_init__(self):
        if not callable(self.transport) or not callable(self.clock):
            raise ReadError("TRANSPORT_OR_CLOCK_MISSING")

    @property
    def profile(self):
        return SIMMER_PRODUCTION

    def read(self, operation, **params):
        if type(operation) is not str or operation != "health" or params:
            raise ReadError("OPERATION_NOT_AVAILABLE")
        _, body = _invoke(self.transport, SIMMER_HEALTH, ())
        if type(body) is not bytes or len(body) > 65536:
            raise ReadError("INVALID_RESPONSE")
        try:
            json.loads(body, object_pairs_hook=sx._unique, parse_constant=sx._finite, parse_float=Decimal)
        except (ValueError, RecursionError, ArithmeticError):
            raise ReadError("INVALID_RESPONSE") from None
        # Official health schema is untyped; never interpret it as venue or
        # account availability, nor echo arbitrary provider content.
        return Snapshot(self.profile, "health", _instant(self.clock),
                        "SIMMER_PUBLIC_HTTPS" if is_direct(self.transport, _simmer_get) else "SIMMER_PUBLIC_INJECTED",
                        {"http_status": 200, "venue_availability": "UNKNOWN",
                         "authenticated_market_data": "NOT_RUN"})


def direct_reader(profile):
    """Owner/operator explicitly chooses exactly one profile, without fallback."""
    if type(profile) is not Profile:
        raise ReadError("PROFILE_NOT_ENABLED")
    factory = {SX_MAINNET: SXMainnetPublicRead, SIMMER_PRODUCTION: SimmerProductionPublicRead,
               kalshi.PRODUCTION_PUBLIC: KalshiProductionPublicRead, poly.PRODUCTION_PUBLIC:
               poly.PolymarketProductionPublicRead}.get(profile)
    if factory is None:
        raise ReadError("PROFILE_NOT_ENABLED")
    return factory.direct()
