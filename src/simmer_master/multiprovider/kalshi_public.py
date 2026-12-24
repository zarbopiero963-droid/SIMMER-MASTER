"""Contract-bound credentialless Kalshi Predictions REST; no installed transport."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Context, Decimal, localcontext
from calendar import timegm
import json
import re
from types import MappingProxyType

from .availability import Availability, Observation
from .core import Capability, Environment, MarketKey, Profile
from .kalshi_contract import OPENAPI_SHA256, ROUTES

PRODUCTION_PUBLIC = Profile("kalshi", Environment.LIVE)
DEMO_PUBLIC = Profile("kalshi", Environment.DEMO)
ROOTS = MappingProxyType({
    PRODUCTION_PUBLIC: "https://external-api.kalshi.com/trade-api/v2",
    DEMO_PUBLIC: "https://external-api.demo.kalshi.co/trade-api/v2",
})
MAX_RESPONSE = 16 * 1024 * 1024
# Exact fixed peers of the dynamic parameter paths in the same Predictions pin.
# A dynamic lookup cannot be allowed to resolve to a different operation.
_FIXED_PEERS = frozenset({"/markets/trades", "/markets/orderbooks", "/markets/candlesticks",
                          "/events/multivariate", "/events/fee_changes", "/series/fee_changes"})
_TICKER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,255}")
_PRICE = re.compile(r"[0-9]+(?:\.[0-9]{1,6})?")
_COUNT = re.compile(r"[0-9]{1,24}\.[0-9]{2}")
_DATE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,9})?(?:Z|[+-]\d\d:\d\d)", re.ASCII)


class ReadError(ValueError):
    def __init__(self, code, http_status=None, retry_after=60.0, *, detail=None):
        self.code, self.http_status, self.retry_after = code, http_status, retry_after
        self.detail = detail  # local diagnostics only: the public code is unchanged
        super().__init__(code)


@dataclass(frozen=True, slots=True)
class Cursor:
    """Opaque pagination bound to exact environment, operation and original filters."""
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
    data: dict
    cursor: Cursor | None = None

    def observation(self):
        # A success at the injection boundary is not proof of provider access.
        return Observation(self.profile, Capability.MARKET_DATA, Availability.UNKNOWN,
                           self.received_at, self.source, version=OPENAPI_SHA256)

    def market_key(self, ticker):
        if not any(row["ticker"] == ticker for row in _market_rows(self.operation, self.data)):
            raise ReadError("MARKET_NOT_IN_RESULT")
        return MarketKey(self.profile, ticker)


def _text(x, max_len=8192):
    if (type(x) is not str or len(x) > max_len
            or any(ord(c) < 32 or ord(c) == 127 for c in x)):
        raise ValueError
    return x


# Human-readable fields: the contract does not exclude line breaks or tabs.
# Identifiers, enumerations, categories and tags still go through _text.
_PROSE = frozenset({"title", "subtitle", "sub_title", "yes_sub_title", "no_sub_title",
                    "rules_primary", "rules_secondary"})
_BREAKS = str.maketrans("", "", "\t\n\r")


def _field(name, x, max_len=8192):
    if name not in _PROSE:
        return _text(x, max_len)
    if type(x) is not str or len(x) > max_len:
        raise ValueError
    _text(x.translate(_BREAKS), max_len)
    return x  # retained exactly as published


def _ticker(x):
    if not _TICKER.fullmatch(_text(x, 256)):
        raise ValueError
    return x


_MARKET_TIME_STATUSES = {
    "created": frozenset({"", "unopened", "open", "paused"}),
    "close": frozenset({"", "closed"}),
    "settled": frozenset({"", "settled"}),
    "updated": frozenset({""}),
}


def _market_filters(params):
    # The reference prose specifies cross-field constraints not present in the
    # individual OpenAPI parameter schemas. Both bounds of one family are valid.
    families = {family for family in _MARKET_TIME_STATUSES
                if params.keys() & {"min_" + family + "_ts", "max_" + family + "_ts"}}
    if len(families) > 1:
        raise ValueError
    if not families:
        return
    family = next(iter(families))
    if params.get("status", "") not in _MARKET_TIME_STATUSES[family]:
        raise ValueError
    if family == "updated" and (
            params.keys() - {"limit", "cursor", "status", "min_updated_ts", "max_updated_ts",
                             "series_ticker", "mve_filter"}
            or params.get("mve_filter") not in {None, "exclude"}
            or ("series_ticker" in params and params.get("mve_filter") != "exclude")):
        raise ValueError


def _query(profile, operation, spec, params):
    unknown = params.keys() - spec.keys()
    if unknown:
        raise ReadError("UNKNOWN_PARAMETER")
    path, pairs = {}, {}
    cursor = params.get("cursor")
    try:
        for name, value in params.items():
            loc, kind, constraints = spec[name]
            if name == "cursor":
                continue
            if loc == "path" or name in {"ticker", "series_ticker", "event_ticker"}:
                value = _ticker(value)
            elif name == "tickers":
                items = tuple(_ticker(x) for x in _text(value).split(","))
                if len(set(items)) != len(items):
                    raise ValueError
                value = ",".join(items)
            elif kind == "string":
                value = _text(value)
                empty_market_status = operation == "GetMarkets" and name == "status" and value == ""
                if value not in constraints.get("enum", [value]) and not empty_market_status:
                    raise ValueError
            elif kind == "boolean":
                if type(value) is not bool:
                    raise ValueError
                value = "true" if value else "false"
            elif kind == "integer":
                # Get Trades prose requires a positive limit; the shared pin
                # says 0. Use the confirmed intersection, not zero semantics.
                if operation == "GetTrades" and name == "limit" and value == 0:
                    raise ValueError
                if not (type(value) is int and constraints.get("minimum", 0) <= value
                        <= constraints.get("maximum", 2**63 - 1)):
                    raise ValueError
                value = str(value)
            (path if loc == "path" else pairs)[name] = value
        for name, (loc, _, _) in spec.items():
            if loc == "path" and name not in path:
                raise ValueError
        for name in params:
            if name.startswith("min_") and "max_" + name[4:] in params:
                if params[name] > params["max_" + name[4:]]:
                    raise ValueError
        if operation == "GetMarkets":
            _market_filters(params)
        if operation == "GetEvent" and params.get("exclude_markets") is True and params.get("with_nested_markets") is True:
            raise ValueError
        filters = tuple(sorted(pairs.items()))
        if "cursor" in params:
            if (type(cursor) is not Cursor
                    or (cursor.profile, cursor.operation, cursor.filters) != (profile, operation, filters)
                    or not _text(cursor.token)):
                raise ReadError("CURSOR_SCOPE_DENIED")
            pairs["cursor"] = cursor.token
        return path, tuple(sorted(pairs.items())), filters
    except (ValueError, TypeError) as err:
        if isinstance(err, ReadError):
            raise
        raise ReadError("INVALID_PARAMETERS") from None


def _object(x):
    if type(x) is not dict:
        raise ValueError
    return x


def _array(x):
    if type(x) is not list:
        raise ValueError
    return x


def _number(x, *, price=False, positive=False):
    if not (type(x) is str and len(x) <= 32 and (_PRICE if price else _COUNT).fullmatch(x)):
        raise ValueError
    value = Decimal(x)
    if (price and value > 1) or (positive and value <= 0):
        raise ValueError
    return value


def _timestamp(value):
    value = _text(value, 40)
    if not _DATE.fullmatch(value):
        raise ValueError
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value[-1] != "Z" and (int(value[-5:-3]) > 23 or int(value[-2:]) > 59):
        raise ValueError
    return value  # retain full provider precision, including nanoseconds


def _copy(row, names):
    return {name: row[name] for name in names if name in row}


_STATUS = frozenset({"initialized", "inactive", "active", "closed", "determined",
                     "disputed", "amended", "finalized"})
_TIMES = ("created_time", "updated_time", "open_time", "close_time", "expected_expiration_time",
          "latest_expiration_time", "settlement_ts", "occurrence_datetime")
_PRICES = ("yes_bid_dollars", "yes_ask_dollars", "no_bid_dollars", "no_ask_dollars", "last_price_dollars",
           "previous_yes_bid_dollars", "previous_yes_ask_dollars", "previous_price_dollars",
           "settlement_value_dollars", "settlement_floor_dollars")
_COUNTS = ("yes_bid_size_fp", "yes_ask_size_fp", "volume_fp", "volume_24h_fp", "open_interest_fp")


def _market(row, expected_event=None):
    row = _object(row)
    result = {"ticker": _ticker(row["ticker"]), "event_ticker": _ticker(row["event_ticker"]),
              "market_type": row["market_type"], "status": row["status"]}
    if (result["market_type"] not in ("binary", "scalar") or result["status"] not in _STATUS
            or expected_event is not None and result["event_ticker"] != expected_event):
        raise ValueError
    for name in ("title", "subtitle", "yes_sub_title", "no_sub_title", "rules_primary",
                 "rules_secondary", "price_level_structure", "settlement_bounds_type"):
        if name in row:
            result[name] = _field(name, row[name], 65536)
    for name in (*_TIMES, *_PRICES, *_COUNTS):
        if name in row:
            value = row[name]
            if value is not None:
                _timestamp(value) if name in _TIMES else _number(value, price=name in _PRICES)
            result[name] = value
    if "result" in row:
        if row["result"] not in ("yes", "no", "scalar", ""):
            raise ValueError
        result["result"] = row["result"]
    if "price_ranges" in row:
        ranges = []
        for raw in _array(row["price_ranges"]):
            line = _object(raw)
            lo, hi, step = (_number(line[k], price=True, positive=(k == "step"))
                            for k in ("start", "end", "step"))
            if lo >= hi:
                raise ValueError
            ranges.append({k: line[k] for k in ("start", "end", "step")})
        result["price_ranges"] = ranges
    return result


def _distinct(rows, key):
    if len({item[key] for item in rows}) != len(rows):
        raise ValueError
    return rows


def _series(row):
    row = _object(row)
    out = {"ticker": _ticker(row["ticker"])}
    for k in ("title", "frequency", "category"):
        if k in row:
            out[k] = _field(k, row[k])
    for k in ("categories", "tags"):
        if k in row:
            # Only tags is nullable in the official Series schema; null stays null.
            out[k] = None if k == "tags" and row[k] is None else [_text(x) for x in _array(row[k])]
    if "volume_fp" in row:
        if row["volume_fp"] is not None:
            _number(row["volume_fp"])
        out["volume_fp"] = row["volume_fp"]
    if "last_updated_ts" in row:
        out["last_updated_ts"] = _timestamp(row["last_updated_ts"]) if row["last_updated_ts"] is not None else None
    return out


def _event(row):
    row = _object(row)
    result = {"event_ticker": _ticker(row["event_ticker"]), "series_ticker": _ticker(row["series_ticker"])}
    for k in ("title", "sub_title", "category", "collateral_return_type"):
        if k in row:
            result[k] = _field(k, row[k])
    if "mutually_exclusive" in row:
        if type(row["mutually_exclusive"]) is not bool:
            raise ValueError
        result["mutually_exclusive"] = row["mutually_exclusive"]
    for k in ("strike_date", "last_updated_ts"):
        if k in row:
            result[k] = _timestamp(row[k]) if row[k] is not None else None
    if "markets" in row:
        result["markets"] = _distinct([_market(m, result["event_ticker"]) for m in _array(row["markets"])], "ticker")
    return result


def _level_side(raw, depth):
    levels = []
    previous = None
    for entry in _array(raw):
        if type(entry) is not list or len(entry) != 2:
            raise ValueError
        price = _number(entry[0], price=True, positive=True)
        _number(entry[1], positive=True)
        if previous is not None and price <= previous:
            raise ValueError
        levels.append(list(entry))
        previous = price
    if depth and len(levels) > depth:
        raise ValueError
    return levels


def _complement(raw_price):
    # Provider prices have up to six fractional digits; isolate arithmetic
    # from application Decimal precision or rounding traps.
    with localcontext(Context(prec=16)):
        return str(1 - Decimal(raw_price))


def _book(raw, ticker, depth):
    book = _object(raw["orderbook_fp"])
    if "ticker" in raw and raw["ticker"] != ticker:
        raise ValueError
    yes, no = (_level_side(book[k], depth) for k in ("yes_dollars", "no_dollars"))
    # Source provides only bids. The offsets below are derived, not additional liquidity.
    # A missing side has no inferred price, and empty may also mean unknown ticker.
    return {"ticker": ticker, "orderbook_fp": {"yes_dollars": yes, "no_dollars": no},
            "empty_or_unknown": not (yes or no),
            "implied_best_yes_ask_dollars": _complement(no[-1][0]) if no else None,
            "implied_best_no_ask_dollars": _complement(yes[-1][0]) if yes else None,
            "provider_timestamp": None}


def _trade(row, params):
    row = _object(row)
    if (type(row.get("is_block_trade")) is not bool
            or (row["taker_outcome_side"], row["taker_book_side"]) not in (("yes", "bid"), ("no", "ask"))):
        raise ValueError
    ticker = _ticker(row["ticker"])
    if ("ticker" in params and params["ticker"] != ticker
            or "is_block_trade" in params and params["is_block_trade"] is not row["is_block_trade"]):
        raise ValueError
    if not _text(row["trade_id"], 256):
        raise ValueError
    _number(row["count_fp"], positive=True)
    with localcontext(Context(prec=16)):
        if sum(_number(row[k], price=True) for k in ("yes_price_dollars", "no_price_dollars")) != 1:
            raise ValueError
    stamp = _timestamp(row["created_time"])
    tail = stamp[19:]
    fraction, offset = (tail[1:-1], "+00:00") if tail.endswith("Z") else (tail[1:-6], tail[-6:])
    seconds = timegm(datetime.fromisoformat(stamp[:19] + offset).utctimetuple())
    instant = (seconds, int(fraction.ljust(9, "0")))
    if ("min_ts" in params and instant < (params["min_ts"], 0)) or (
            "max_ts" in params and instant > (params["max_ts"], 0)):
        raise ValueError
    return _copy(row, ("trade_id", "ticker", "count_fp", "yes_price_dollars", "no_price_dollars",
                       "taker_outcome_side", "taker_book_side", "created_time", "is_block_trade"))


def _market_rows(operation, data):
    if operation == "GetMarket":
        return [data["market"]]
    if operation == "GetMarkets":
        return data["markets"]
    if operation == "GetEvent":
        return data["markets"] + data["event"].get("markets", [])
    if operation == "GetEvents":
        return [m for event in data["events"] for m in event.get("markets", ())]
    return []


def _unpaged_markets(op, params):
    # The sole ticker/event filter returns all matches regardless of limit.
    scope = params.keys() - {"limit"} - ({"status"} if params.get("status") == "" else set())
    return op == "GetMarkets" and scope in ({"event_ticker"}, {"tickers"})


def _milestone(row):
    row = _object(row)
    result = {"id": _text(row["id"], 256)}
    if not result["id"]:
        raise ValueError
    for name in ("category", "type", "title"):
        if name in row:
            result[name] = _field(name, row[name])
    for name in ("start_date", "end_date", "last_updated_ts"):
        if name in row:
            result[name] = _timestamp(row[name]) if row[name] is not None else None
    for name in ("related_event_tickers", "primary_event_tickers"):
        if name in row:
            result[name] = [_ticker(x) for x in _array(row[name])]
    return result


def _project(op, raw, p):
    if op == "GetMarketOrderbook":
        return _book(raw, p["ticker"], p.get("depth", 0))
    if op == "GetMarket":
        row = _market(raw["market"])
        if row["ticker"] != p["ticker"]:
            raise ValueError
        return {"market": row}
    if op == "GetSeries":
        row = _series(raw["series"])
        if row["ticker"] != p["series_ticker"]:
            raise ValueError
        return {"series": row}
    if op == "GetEvent":
        row = _event(raw["event"])
        markets = _distinct([_market(m, row["event_ticker"]) for m in _array(raw["markets"])], "ticker")
        if row["event_ticker"] != p["event_ticker"]:
            raise ValueError
        return {"event": row, "markets": markets}
    key, parser, identity = {
        "GetSeriesList": ("series", _series, "ticker"),
        "GetEvents": ("events", _event, "event_ticker"),
        "GetMarkets": ("markets", lambda x: _market(x, p.get("event_ticker")), "ticker"),
        "GetTrades": ("trades", lambda x: _trade(x, p), "trade_id"),
    }[op]
    values = _distinct([parser(x) for x in _array(raw[key])], identity)
    if "limit" in p and p["limit"] and len(values) > p["limit"] and not _unpaged_markets(op, p):
        raise ValueError
    if "tickers" in p and any(item[identity] not in p["tickers"].split(",") for item in values):
        raise ValueError
    if op == "GetEvents" and "series_ticker" in p and any(r["series_ticker"] != p["series_ticker"] for r in values):
        raise ValueError
    result = {key: values}
    if op == "GetEvents" and "milestones" in raw:
        result["milestones"] = _distinct([_milestone(m) for m in _array(raw["milestones"])], "id")
    return result


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError
    return result


def _constant(_):
    raise ValueError


@dataclass(frozen=True, slots=True)
class KalshiPublicRead:
    """Trusted callback receives exactly (GET, pinned URL, query tuple); no credentials.

    Host controls transport; callback must not redirect or inject credentials.
    No data causes provider access certification, fallback, or order eligibility.
    """
    profile: Profile
    transport: object
    clock: object

    def __post_init__(self):
        if type(self.profile) is not Profile or self.profile not in ROOTS:
            raise ReadError("PROFILE_NOT_ENABLED")
        if not callable(self.transport) or not callable(self.clock):
            raise ReadError("TRANSPORT_OR_CLOCK_MISSING")

    def read(self, operation, **params):
        if type(operation) is not str or operation not in ROUTES:
            raise ReadError("OPERATION_NOT_AVAILABLE")
        template, spec, _ = ROUTES[operation]
        path, query, filters = _query(self.profile, operation, spec, params)
        endpoint = template.format(**path)
        if path and endpoint in _FIXED_PEERS:
            raise ReadError("PATH_OPERATION_MISMATCH")
        try:
            status, body = self.transport("GET", ROOTS[self.profile] + endpoint, query)
        except ReadError:
            raise
        except (OSError, ValueError, TypeError):
            raise ReadError("TRANSPORT_FAILED") from None
        if type(status) is not int:
            raise ReadError("INVALID_RESPONSE")
        if status != 200:
            code = {400:"PROVIDER_BAD_REQUEST", 401:"PROVIDER_UNAUTHENTICATED",
                    403:"PROVIDER_DENIED", 404:"PROVIDER_NOT_FOUND", 429:"PROVIDER_RATE_LIMIT",
                    503:"PROVIDER_UNAVAILABLE"}.get(status, "PROVIDER_HTTP_ERROR")
            raise ReadError(code, status)
        if type(body) is not bytes:
            raise ReadError("INVALID_RESPONSE")
        if len(body) > MAX_RESPONSE:
            raise ReadError("INVALID_RESPONSE", detail="RESPONSE_TOO_LARGE")
        try:
            raw = _object(json.loads(body, parse_float=Decimal, parse_constant=_constant, object_pairs_hook=_unique))
            result = _project(operation, raw, params)
            token = _text(raw["cursor"]) if "cursor" in spec else ""
            if token and (_unpaged_markets(operation, params) or (params.get("cursor") is not None
                            and params["cursor"].token == token)):
                raise ValueError  # a non-advancing page cannot be traversed safely
            instant = self.clock()
            if type(instant) is not datetime or instant.utcoffset() is None:
                raise ValueError
            cursor = Cursor(self.profile, operation, filters, token) if token else None
            return Snapshot(self.profile, operation, instant.astimezone(timezone.utc),
                            "KALSHI_PUBLIC_REST_INJECTED", result, cursor)
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError, ArithmeticError):
            raise ReadError("INVALID_RESPONSE") from None
