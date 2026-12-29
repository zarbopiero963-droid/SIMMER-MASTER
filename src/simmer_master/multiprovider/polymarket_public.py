"""Credentialless Polymarket public REST market data for PAPER."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
import re
from types import MappingProxyType

import httpx

from .core import Environment, Market, MarketKey, Outcome, Profile
from .public_read_limits import Deadline, RateLimitedGET, is_direct, retry_delay, tls_detail

PAPER_PUBLIC = Profile("polymarket", Environment.PAPER)
PRODUCTION_PUBLIC = Profile("polymarket", Environment.LIVE)
GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
DATA = "https://data-api.polymarket.com"
ROUTES = MappingProxyType(dict(events=GAMMA + "/events/keyset", markets=GAMMA + "/markets/keyset",
                               games=GAMMA + "/markets/keyset", game=GAMMA + "/markets/keyset",
                               book=CLOB + "/book", price=CLOB + "/price",
                               trades=DATA + "/v2/trades", resolution=DATA + "/v2/resolutions"))
MAX_BYTES = 8 * 1024 * 1024
MAX_PAGE = 100
MAX_EVENTS = 50  # a longer page of events is served compressed only, which this transport refuses
MAX_LEVELS = 1000
DEADLINE = 10.0
_BYTES32 = re.compile(r"0x[0-9a-fA-F]{64}")
_UINT = re.compile(r"[1-9][0-9]{0,77}")
_NUMBER = re.compile(r"[0-9]{1,24}(?:\.[0-9]{1,30})?")
_STAMP = re.compile(r"[0-9]{1,20}")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,9})?(?:Z|\+00:00)")
_GAME_START = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\+00")
_SCORE = re.compile(r"([0-9]{1,3})-([0-9]{1,3})")
_MINUTE = re.compile(r"[0-9]{1,2}|1[01][0-9]")
_PERIODS = "1H", "HT", "2H"  # seen in play; what is written in extra time and penalties is not known
_STATUS = frozenset({"initialized", "posed", "proposed", "challenged", "reproposed",
                     "disputed", "resolved", "active", "arbitration"})
_DIRECT_QUERIES = MappingProxyType({
    ROUTES["events"]: frozenset({"version", "closed", "limit", "after_cursor"}),
    ROUTES["markets"]: frozenset({"version", "closed", "limit", "after_cursor", "condition_ids",
                                  "tag_id", "sports_market_types", "include_tag"}),
    ROUTES["book"]: frozenset({"token_id"}),
    ROUTES["price"]: frozenset({"token_id", "side"}),
    ROUTES["trades"]: frozenset({"condition", "limit", "cursor", "taker_only"}),
    ROUTES["resolution"]: frozenset({"condition"}),
})


class ReadError(ValueError):
    """Fixed reason only, without provider body, identifiers or pagination token."""

    def __init__(self, code, http_status=None, retry_after=60.0, *, detail=None):
        self.code, self.http_status, self.retry_after = code, http_status, retry_after
        self.detail = detail  # local diagnostics only: the public code is unchanged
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
    endpoint: str
    received_at: datetime
    source: str
    data: dict
    cursor: Cursor | None = None


def _text(x, max_len=4096, *, allow_empty=False):
    if (type(x) is not str or len(x) > max_len or (not allow_empty and not x.strip())
            or any(ord(c) < 32 or ord(c) == 127 or 0xD800 <= ord(c) <= 0xDFFF for c in x)):
        raise ValueError
    return x


def _bytes32(x):
    if type(x) is not str or _BYTES32.fullmatch(x) is None:
        raise ValueError
    return x.lower()


def _asset(x):
    if type(x) is not str or _UINT.fullmatch(x) is None or int(x) >= 2**256:
        raise ValueError
    return x


def _integer(x, lo=0, hi=2**63 - 1):
    if type(x) is not int or not lo <= x <= hi:
        raise ValueError
    return x


def _bool(x):
    if type(x) is not bool:
        raise ValueError
    return x


def _decimal(x, *, encoded=False, probability=False, positive=False):
    if encoded:
        if type(x) is not str or _NUMBER.fullmatch(x) is None:
            raise ValueError
    elif type(x) not in (int, Decimal):
        raise ValueError
    d = Decimal(x)
    if (not d.is_finite() or len(d.as_tuple().digits) > 54 or d.adjusted() > 23
            or d.as_tuple().exponent < -30 or d < 0 or (positive and d <= 0)
            or (probability and d > 1)):
        raise ValueError
    return d


def _utc_string(x):
    if type(x) is not str or _UTC.fullmatch(x) is None:
        raise ValueError
    datetime.fromisoformat(x.replace("Z", "+00:00"))
    return x


def _condition_update_timestamp(x):
    # Data v2 condition rows are documented as RFC3339 but also return epoch seconds.
    if type(x) is str and re.fullmatch(r"[1-9][0-9]{9}", x):
        return x
    return _utc_string(x)


def _array(x, limit):
    if type(x) is not list or len(x) > limit:
        raise ValueError
    return x


def _object(x):
    if type(x) is not dict:
        raise ValueError
    return x


def _json_text_list(x):
    return _array(json.loads(_text(x)), 2)


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError
    return result


def _constant(_):
    raise ValueError


def _fields(row, spec):
    return {key: (None if row[key] is None else decoder(row[key]))
            for key, decoder in spec.items() if key in row}


def _version(row, expected):
    value = row.get("version")
    if value is not None and value != expected:
        raise ReadError("PROTOCOL_MISMATCH")
    return value


def _catalog(row, operation, version, condition, profile=PAPER_PUBLIC):
    row = _object(row)
    title = "title" if operation == "events" else "question"
    ident = _text(row["id"], 20)
    if _UINT.fullmatch(ident) is None:
        raise ValueError
    result = {"id": ident, title: _text(row[title]), "slug": _text(row["slug"])}
    result.update(_fields(row, {"closed": _bool, "active": _bool, "archived": _bool}))
    row_version = _version(row, version)
    if row_version is not None:
        result["version"] = row_version
    if operation == "events":
        return result
    result.update(_fields(row, {"conditionId": _bytes32, "enableOrderBook": _bool, "acceptingOrders": _bool}))
    if condition is not None and result.get("conditionId") != condition:
        raise ReadError("INSTRUMENT_MISMATCH")
    labels = None if row.get("outcomes") is None else _json_text_list(row["outcomes"])
    if labels is not None:
        labels = tuple(_text(x, 256) for x in labels)
        if len(labels) != 2 or len({x.strip().casefold() for x in labels}) != 2:
            raise ValueError
        result["outcomeLabels"] = labels
    # Only the response version selects the instrument namespace; both fields
    # may coexist. Partial catalog records never invent missing identities.
    field = {"v1": "clobTokenIds", "v2": "positionIds"}.get(row_version)
    if field is None or row.get(field) is None:
        return result
    assets = _json_text_list(row[field]) if row_version == "v1" else _array(row[field], 2)
    if not assets:
        return result
    assets = tuple(_asset(x) for x in assets)
    if len(assets) != 2 or len(set(assets)) != 2:
        raise ValueError
    result["outcomeAssetIds"] = assets
    if labels is not None and result.get("conditionId") is not None:
        result["market"] = Market(MarketKey(profile, result["conditionId"]), result["question"],
                                  outcomes=tuple(Outcome(a, label) for a, label in zip(assets, labels)))
    return result


def _start(value):
    """Milliseconds of one of the two published forms; anything else is no start."""
    try:
        if type(value) is str and _GAME_START.fullmatch(value):
            value = value.replace(" ", "T") + ":00"
        return int(datetime.fromisoformat(_utc_string(value).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def _volume(value):
    """A number that cannot be read is no volume: it does not refuse the page."""
    try:
        return _decimal(value)
    except ValueError:
        return None


def _game(row, context, profile):
    """A market of one league and type. A page that does not show the filters asked for is refused, not trusted."""
    result = _catalog(row, "markets", context["version"], None, profile)
    if (row.get("sportsMarketType") != context["type"]
            or context["tag"] not in {_object(tag)["id"] for tag in _array(row["tags"], 1000)}):
        raise ReadError("FILTER_MISMATCH")
    events = _array(row.get("events") or [], 1000)
<<<<<<< HEAD
    return result | _fields(row, {"groupItemTitle": lambda x: _text(x, 512, allow_empty=True)}) | {
=======
    return result | _fields(row, {"groupItemTitle": lambda x: _text(x, 512, allow_empty=True), "gameId": lambda x: _text(x, 64, allow_empty=True), "volume24hr": _volume}) | {
>>>>>>> 8c2d2f3 (Volume minimo delle ultime 24 ore nella selezione automatica (RB07))
        "starts_ms": _start(row.get("gameStartTime")), "event_starts_ms": tuple(_start(_object(x).get("startTime")) for x in events)}


def _book_trade_price(value):
    return None if value == "" else _decimal(value, encoded=True, probability=True)


def _book(row, condition, asset):
    if _bytes32(row["market"]) != condition or _asset(row["asset_id"]) != asset:
        raise ReadError("INSTRUMENT_MISMATCH")
    result = {"market": condition, "asset_id": asset}
    if "timestamp" in row:
        stamp = row["timestamp"]
        if stamp is not None and (type(stamp) is not str or _STAMP.fullmatch(stamp) is None):
            raise ValueError
        result["timestamp"] = stamp
    for side in ("bids", "asks"):
        levels = tuple({
            "price": _decimal(_object(x)["price"], encoded=True, probability=True),
            "size": _decimal(x["size"], encoded=True, positive=True),
        } for x in _array(row[side], MAX_LEVELS))
        if len({x["price"] for x in levels}) != len(levels):
            raise ValueError
        result[side] = levels
    result.update(_fields(row, {
        "hash": lambda x: _text(x, 128),
        "min_order_size": lambda x: _decimal(x, encoded=True, positive=True),
        "tick_size": lambda x: _decimal(x, encoded=True, positive=True, probability=True),
        "neg_risk": _bool, "last_trade_price": _book_trade_price,
    }))
    return result


def _side(side):
    if type(side) is not str or side not in ("BUY", "SELL"):
        raise ValueError
    return side


def _trade(row, condition):
    row = _object(row)
    if _bytes32(row["condition_id"]) != condition:
        raise ReadError("INSTRUMENT_MISMATCH")
    # Public fills can share transaction hashes and historic instrument versions.
    # Do not deduplicate or attribute participants. Keep native fields only.
    result = {"condition_id": condition, "token_id": _asset(row["token_id"]),
              "outcome_index": _integer(row["outcome_index"], hi=2**31 - 1),
              "timestamp": _integer(row["timestamp"]),
              "transaction_hash": _bytes32(row["transaction_hash"]), "side": _side(row["side"])}
    result.update(_fields(row, {"outcome": lambda x: _text(x, 256, allow_empty=True),
                               "price": lambda x: _decimal(x, probability=True),
                               "size": _decimal}))
    return result


def _log_index(value):
    if type(value) is str and (value == "" or _STAMP.fullmatch(value)):
        return value
    raise ValueError


def _resolution(raw, condition):
    if "pagination" in raw:
        raise ValueError
    rows = _array(raw["data"], 1)
    if not rows:
        return {"condition_id": condition, "state": "UNKNOWN", "record": None}
    row = _object(rows[0])
    if _bytes32(row["condition_id"]) != condition:
        raise ReadError("INSTRUMENT_MISMATCH")
    status = row["status"]
    if type(status) is not str or status not in _STATUS:
        raise ValueError
    record = {"condition_id": condition, "status": status,
              "last_update_timestamp": _condition_update_timestamp(row["last_update_timestamp"])}
    record.update(_fields(row, {
        "resolved_at": _utc_string, "resolved_block": _integer, "question_id": _bytes32,
        "transaction_hash": lambda x: "" if x == "" else _bytes32(x), "log_index": _log_index,
        "market_type": lambda x: _text(x, 64), "resolution_source": lambda x: _text(x, 32),
    }))
    terminal = status == "resolved"
    if not terminal and any(row.get(k) is not None for k in ("resolved_at", "resolved_block", "payouts")):
        raise ValueError
    if "payouts" in row:
        payouts = row["payouts"]
        if payouts is not None:
            payouts = tuple(_integer(x, hi=10**6) for x in _array(payouts, 2))
            if len(payouts) != 2:
                raise ValueError
        record["payouts"] = payouts
    return {"condition_id": condition, "state": "RESOLVED" if terminal else "UNRESOLVED", "record": record}


def _instrument(market, asset, profile=PAPER_PUBLIC):
    if (type(market) is not Market or market.key.profile != profile or len(market.outcomes) != 2
            or any(type(x) is not Outcome for x in market.outcomes)):
        raise ValueError
    condition, asset = _bytes32(market.key.native_id), _asset(asset)
    if asset not in {_asset(x.native_id) for x in market.outcomes}:
        raise ValueError
    return condition, asset


def _facts(row, condition):
    """The game of one market as the provider shows it now. What it does not state plainly is None, never a zero."""
    row = _object(row)
    if _bytes32(row["conditionId"]) != condition:
        raise ReadError("INSTRUMENT_MISMATCH")
    tags = frozenset(_text(_object(tag)["slug"], 256) for tag in _array(row["tags"], 1000))
    events = _array(row.get("events") or [], 1000)
    if len(events) != 1:  # which game would it be?
        return {"tags": tags, "live": None, "period": None, "score": None, "elapsed": None, "updated_ms": None,
                "starts_ms": None}
    event = _object(events[0])
    starts = _start(row.get("gameStartTime"))  # the market and its event must publish the same
    score, elapsed, live, ended = (event.get(name) for name in ("score", "elapsed", "live", "ended"))
    found = _SCORE.fullmatch(score) if type(score) is str else None
    return {"tags": tags, "live": live is True and ended is False and not event.get("finishedTimestamp"),
            "period": event["period"] if event.get("period") in _PERIODS else None,
            "score": tuple(map(int, found.groups())) if found else None,
            "elapsed": int(elapsed) if type(elapsed) is str and _MINUTE.fullmatch(elapsed) else None,
            "updated_ms": _start(event.get("updatedAt")), "starts_ms": starts if starts == _start(event.get("startTime")) else None}


def _query(op, params, profile=PAPER_PUBLIC):
    fields = {
        "events": {"version", "closed", "limit", "cursor"},
        "markets": {"version", "closed", "condition", "limit", "cursor"},
        "games": {"version", "tag", "type", "limit", "cursor"}, "game": {"version", "condition"},
        "book": {"market", "asset_id"}, "price": {"market", "asset_id", "side"},
        "trades": {"condition", "limit", "cursor"}, "resolution": {"condition"},
    }[op]
    if params.keys() - fields:
        raise ReadError("UNKNOWN_PARAMETER")
    query, context = {}, {}
    if op in {"events", "markets", "games", "trades"}:
        context["limit"] = _integer(params.get("limit", 20), lo=1, hi=MAX_EVENTS if op == "events" else MAX_PAGE)
        query["limit"] = str(context["limit"])
    if op in {"events", "markets", "games", "game"}:
        version = params.get("version", "v1")
        if type(version) is not str or version not in ("v1", "v2"):
            raise ValueError
        query["version"] = context["version"] = version
        closed = params.get("closed", False)
        if op == "game" or op == "markets" and closed == "any" and "condition" in params:
            query["closed"] = "any"
        else:
            query["closed"] = "true" if _bool(closed) else "false"
    if op == "games":
        if type(params["tag"]) is not str or _UINT.fullmatch(params["tag"]) is None:
            raise ValueError
        query["tag_id"] = context["tag"] = params["tag"]
        query["sports_market_types"] = context["type"] = _text(params["type"], 64)
        query["include_tag"] = "true"
    if op == "game":
        query |= {"include_tag": "true", "limit": "2"}
    if op in {"markets", "game", "trades", "resolution"} and ("condition" in params or op != "markets"):
        context["condition"] = _bytes32(params["condition"])
        query["condition_ids" if op in {"markets", "game"} else "condition"] = context["condition"]
    if op in {"book", "price"}:
        context["condition"], context["asset"] = _instrument(params["market"], params["asset_id"], profile)
        query["token_id"] = context["asset"]
    if op == "price":
        query["side"] = context["side"] = _side(params["side"])
    if op == "trades":
        query["taker_only"] = "true"
    filters = tuple(sorted(query.items()))
    if "cursor" in params:
        cursor = params["cursor"]
        if (type(cursor) is not Cursor
                or (cursor.profile, cursor.operation, cursor.filters) != (profile, op, filters)):
            raise ReadError("CURSOR_SCOPE_DENIED")
        query["after_cursor" if op in {"events", "markets", "games"} else "cursor"] = _text(cursor.token)
    return tuple(sorted(query.items())), filters, context


def _project(op, raw, context, profile=PAPER_PUBLIC):
    if op == "book":
        return _book(raw, context["condition"], context["asset"]), None
    if op == "price":
        # /price accepts a token only and echoes neither that token nor its
        # condition. A caller-supplied Market does not establish provenance.
        price = raw["price"]
        return {"requested_condition_id": context["condition"], "requested_asset_id": context["asset"],
                "requested_side": context["side"], "identity_evidence": "REQUEST_ONLY",
                "price": _decimal(price, encoded=type(price) is str, probability=True)}, None
    if op == "resolution":
        return _resolution(raw, context["condition"]), None
    if op == "trades":
        data = tuple(_trade(x, context["condition"]) for x in _array(raw["data"], context["limit"]))
        page = _object(raw["pagination"])
        # Both integers are required server metadata, never continuation inputs.
        _integer(page["limit"], hi=2**31 - 1)
        _integer(page["offset"], hi=2**31 - 1)
        token = page.get("next_cursor")
        if _bool(page["has_more"]) != (token is not None):
            raise ValueError
        return {"trades": data}, token
    if op == "game":
        rows = _array(raw["markets"], 2)
        if len(rows) != 1:
            raise ReadError("INSTRUMENT_MISMATCH")
        return _facts(rows[0], context["condition"]), None
    if op == "games":
        data = tuple(_game(_object(x), context, profile) for x in _array(raw["markets"], context["limit"]))
        return {op: data}, raw.get("next_cursor")
    data = tuple(_catalog(x, op, context["version"], context.get("condition"), profile)
                 for x in _array(raw[op], context["limit"]))
    if len({x["id"] for x in data}) != len(data):
        raise ValueError
    return {op: data}, raw.get("next_cursor")


def _direct_get(method, endpoint, query, *, honor_retry_after=False):
    """One bounded public HTTPS request; never forward client credentials."""
    if method != "GET" or endpoint not in _DIRECT_QUERIES:
        raise ReadError("TRANSPORT_DENIED")
    if (type(query) is not tuple or len(query) > len(_DIRECT_QUERIES[endpoint])
            or any(type(p) is not tuple or len(p) != 2 or p[0] not in _DIRECT_QUERIES[endpoint]
                   for p in query) or len(dict(query)) != len(query)):
        raise ReadError("TRANSPORT_DENIED")
    for _, value in query:
        _text(value)
    limit = Deadline(DEADLINE)
    try:
        # Fresh client: even a Set-Cookie cannot affect another request.
        with limit, httpx.Client(verify=True, trust_env=False, follow_redirects=False,
                          timeout=httpx.Timeout(5.0, connect=3.0),
                          headers={"Accept": "application/json", "Accept-Encoding": "identity"}) as client:
            with client.stream("GET", endpoint, params=query, extensions={"trace": limit.trace}) as response:
                if limit.expired:
                    raise ReadError("TRANSPORT_TIMEOUT")
                if honor_retry_after and response.status_code == 429:
                    raise ReadError("PROVIDER_RATE_LIMIT",429,retry_delay(response.headers.get("Retry-After")))
                if honor_retry_after and response.status_code == 503 and response.headers.get("Retry-After") is not None:
                    raise ReadError("PROVIDER_UNAVAILABLE",503,retry_delay(response.headers["Retry-After"]))
                if response.status_code != 200:
                    return response.status_code, b""
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise ReadError("INVALID_RESPONSE")
                body = bytearray()
                for chunk in response.iter_raw():
                    if limit.expired:
                        raise ReadError("TRANSPORT_TIMEOUT")
                    if len(body) + len(chunk) > MAX_BYTES:
                        raise ReadError("INVALID_RESPONSE")
                    body.extend(chunk)
                if limit.expired:  # a cut connection can look like the end of the body
                    raise ReadError("TRANSPORT_TIMEOUT")
                return 200, bytes(body)
    except httpx.TimeoutException:
        raise ReadError("TRANSPORT_TIMEOUT") from None
    except httpx.HTTPError as exc:
        raise ReadError("TRANSPORT_TIMEOUT" if limit.expired else "TRANSPORT_FAILED", detail=tls_detail(exc)) from None


def _production_get(method, endpoint, query):
    return _direct_get(method, endpoint, query, honor_retry_after=True)


@dataclass(frozen=True, slots=True)
class PolymarketPublicRead:
    """Trusted callback receives (GET, pinned URL, query tuple), no credentials.

    No network at construction. The host may explicitly choose the direct HTTPS
    transport instead of an injected fixture. No listener or automatic traversal.
    """

    transport: object
    clock: object

    def __post_init__(self):
        if not callable(self.transport) or not callable(self.clock):
            raise ReadError("TRANSPORT_OR_CLOCK_MISSING")

    @classmethod
    def direct(cls):
        """Explicit private opt-in. No write operation or ambient configuration."""
        return cls(_direct_get, lambda: datetime.now(timezone.utc))

    @property
    def profile(self):
        return PAPER_PUBLIC

    def read(self, operation, **params):
        if type(operation) is not str or operation not in ROUTES:
            raise ReadError("OPERATION_NOT_AVAILABLE")
        try:
            query, filters, ctx = _query(operation, params, self.profile)
        except ReadError:
            raise
        except (ValueError, KeyError, TypeError):
            raise ReadError("INVALID_PARAMETERS") from None
        endpoint = ROUTES[operation]
        try:
            status, body = self.transport("GET", endpoint, query)
        except ReadError:
            raise
        except (OSError, ValueError, TypeError):
            raise ReadError("TRANSPORT_FAILED") from None
        if type(status) is not int:
            raise ReadError("INVALID_RESPONSE")
        if status != 200:
            code = {400: "PROVIDER_BAD_REQUEST", 401: "PROVIDER_UNAUTHENTICATED",
                    403: "PROVIDER_DENIED", 404: "PROVIDER_NOT_FOUND", 405: "PROVIDER_METHOD_DENIED",
                    422: "PROVIDER_BAD_REQUEST", 429: "PROVIDER_RATE_LIMIT",
                    503: "PROVIDER_UNAVAILABLE"}.get(status, "PROVIDER_HTTP_ERROR")
            raise ReadError(code, status)
        if type(body) is not bytes or len(body) > MAX_BYTES:
            raise ReadError("INVALID_RESPONSE")
        try:
            raw = _object(json.loads(body, parse_float=Decimal, parse_constant=_constant, object_pairs_hook=_unique))
            data, token = _project(operation, raw, ctx, self.profile)
            cursor = None
            if token is not None:
                token = _text(token)
                if params.get("cursor") is not None and token == params["cursor"].token:
                    raise ValueError
                cursor = Cursor(self.profile, operation, filters, token)
            when = self.clock()
            if type(when) is not datetime or when.utcoffset() is None:
                raise ValueError
            source = ("POLYMARKET_PUBLIC_REST_HTTPS" if self.transport is _direct_get or
                      is_direct(self.transport, _production_get) else "POLYMARKET_PUBLIC_REST_INJECTED")
            return Snapshot(self.profile, operation, endpoint, when.astimezone(timezone.utc), source, data, cursor)
        except ReadError:
            raise
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError, ArithmeticError):
            raise ReadError("INVALID_RESPONSE") from None


class PolymarketProductionPublicRead(PolymarketPublicRead):
    """Explicit LIVE-labelled public observation only; never an execution adapter."""

    __slots__ = ()

    @classmethod
    def direct(cls):
        return cls(RateLimitedGET(_production_get), lambda: datetime.now(timezone.utc))

    @property
    def profile(self):
        return PRODUCTION_PUBLIC
