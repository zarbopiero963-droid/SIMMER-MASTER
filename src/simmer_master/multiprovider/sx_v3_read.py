"""Contract-bound SX Bet Toronto read adapter. No transport is installed implicitly."""

from datetime import datetime
from decimal import Decimal
import json
import re

from .core import Environment, Profile
from .sx_v3_contract import ROUTES

TORONTO = Profile("sx_bet", Environment.TORONTO)
ORIGIN = "https://api.toronto.sx.bet"
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
SCOPES = frozenset({"MARKET_DATA_READ", "ACCOUNT_READ"})


class ReadError(ValueError):
    def __init__(self, code, http_status=None):
        self.code = code
        self.http_status = http_status
        super().__init__(code)


def _scalar(value, kind, constraints):
    if kind == "boolean":
        if type(value) is not bool:
            raise ReadError("INVALID_QUERY")
        return "true" if value else "false"
    if kind == "integer":
        if type(value) is not int or not constraints.get("minimum", -2**53) <= value <= constraints.get("maximum", 2**53):
            raise ReadError("INVALID_QUERY")
        return str(value)
    if type(value) is not str or not constraints.get("minLength", 1) <= len(value) <= constraints.get("maxLength", 8192):
        raise ReadError("INVALID_QUERY")
    if any(ord(c) < 32 or ord(c) == 127 for c in value) or value not in constraints.get("choices", (value,)):
        raise ReadError("INVALID_QUERY")
    if constraints.get("date"):
        try:
            if "T" not in value or datetime.fromisoformat(value.replace("Z", "+00:00")).utcoffset() is None:
                raise ValueError
        except ValueError:
            raise ReadError("INVALID_QUERY") from None
    return value


def _query(operation, params, spec):
    if set(params) - spec.keys():
        raise ReadError("UNKNOWN_PARAMETER")
    pairs = []
    for name, (kind, needed, limits) in spec.items():
        if name not in params:
            if needed:
                raise ReadError("MISSING_PARAMETER")
            continue
        value = params[name]
        if kind.startswith("array:"):
            if not isinstance(value, (tuple, list)) or not 1 <= len(value) <= 1000:
                raise ReadError("INVALID_QUERY")
            values = tuple(_scalar(item, kind[6:], {}) for item in value)
            if (operation, name) in _COMMA_FIELDS:
                if any("," in item for item in values):
                    raise ReadError("INVALID_QUERY")
                pairs.append((name, ",".join(values)))
            else:
                pairs.extend((name, item) for item in values)
        else:
            pairs.append((name, _scalar(value, kind, limits)))
    return tuple(pairs)


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate response field")
    return result


def _finite(value):
    raise ValueError("Non-finite response number")


_COMMA_FIELDS = {("getActiveMarkets", "sportIds"), ("getActiveMarkets", "type"),
                 ("findMarkets", "marketHashes"), ("getFixtureStatus", "sportXEventIds")}
_HASH = re.compile(r"0x[0-9a-fA-F]{64}")


_FEE_FIELDS = ("refundFee", "makerPayoutFee", "takerPayoutFee",
               "makerParlayPayoutFee", "takerParlayPayoutFee")
_WIRE_DECIMAL = re.compile(r"-?[0-9]+(?:\.[0-9]+)?")
_POS_STATES = frozenset({"MATCHED", "LOCKED", "SETTLED", "FAILED"})


def _semantic_query(operation, params):
    if "marketHash" in params and not _HASH.fullmatch(params["marketHash"]):
        raise ReadError("INVALID_MARKET_HASH")
    if operation in {"findMarkets", "getBestOddsV3"}:
        hashes = params["marketHashes"]
        if operation == "getBestOddsV3":
            hashes = hashes.split(",")
        if len(hashes) > (30 if operation == "findMarkets" else 100) or not all(_HASH.fullmatch(x) for x in hashes):
            raise ReadError("INVALID_MARKET_HASHES")
    if operation == "getFixtureStatus" and len(params["sportXEventIds"]) > 30:
        raise ReadError("INVALID_QUERY")
    if operation in {"getPositionsV3", "getPublicPositionsV3"}:
        states = params["status"].split(",")
        if not set(states) <= _POS_STATES or len(states) != len(set(states)):
            raise ReadError("INVALID_POSITION_STATUS")
        if "eventId" in params and "marketHash" in params:
            raise ReadError("CONFLICTING_MARKET_FILTERS")
        if params.get("sortBy") == "pnl" and states != ["SETTLED"]:
            raise ReadError("PNL_REQUIRES_SETTLED")
    if operation == "getActiveMarkets":
        if "type" in params and "betGroup" in params:
            raise ReadError("CONFLICTING_MARKET_FILTERS")
        if "pageSize" in params and not 1 <= params["pageSize"] <= 100:
            raise ReadError("INVALID_QUERY")


def _field(row, name, kind, nullable=False):
    if type(row) is not dict or name not in row:
        raise ReadError("INVALID_RESPONSE")
    value = row[name]
    if value is None and nullable:
        return
    if kind == "decimal":
        if type(value) is str and len(value) <= 256 and _WIRE_DECIMAL.fullmatch(value):
            return
    elif type(value) is kind and (kind is not str or value):
        return
    raise ReadError("INVALID_RESPONSE")


def _data_rows(data, key):
    _field(data, key, list)
    return data[key]


def _snapshot(data):
    _field(data, "marketHash", str)
    _field(data, "version", str)
    for side in ("outcomeOne", "outcomeTwo"):
        for level in _data_rows(data, side):
            _field(level, "percentageOdds", "decimal")
            _field(level, "size", "decimal")
            if "newestOrderCreatedAtMs" in level:  # the provider documents it as optional
                _field(level, "newestOrderCreatedAtMs", int)


def _semantic_response(operation, data):
    if operation == "getUserFeesV3":
        if not any(key in data for key in _FEE_FIELDS):
            raise ReadError("INVALID_RESPONSE")
        for key in _FEE_FIELDS:
            if key in data:
                _field(data, key, "decimal", nullable=True)
    elif operation in {"getActiveMarkets", "findMarkets", "getPopularMarkets"}:
        rows = _data_rows(data, "markets") if operation == "getActiveMarkets" else data
        for row in rows:
            _field(row, "marketHash", str)
            if not _HASH.fullmatch(row["marketHash"]):
                raise ReadError("INVALID_RESPONSE")
            if "status" in row:
                _field(row, "status", str)
    elif operation == "getUserBalanceV3":
        for row in _data_rows(data, "balances"):
            for name in ("userAddress", "wallet", "tokenAddress", "escrowAddress"):
                _field(row, name, str)
            for name in ("availableAmount", "pendingAvailableAmount", "escrowedAmount", "pendingEscrowAmount"):
                _field(row, name, "decimal")
    elif operation in {"getPositionsV3", "getPublicPositionsV3"}:
        for row in _data_rows(data, "positions"):
            _field(row, "marketHash", str)
            _field(row, "market", dict)
            _field(row, "isOutcomeOneMaxWin", bool)
            for name in ("totalStake", "maxWin", "maxLoss"):
                _field(row, name, "decimal")
            if operation == "getPositionsV3":
                _field(row, "netMaxWin", "decimal")
                # The official endpoint documents P&L only for exclusively SETTLED.
                if "pnl" in row:
                    _field(row, "pnl", "decimal", nullable=True)
    elif operation == "getMarketOrderbookSnapshotV3":
        _snapshot(data)
    elif operation == "getEventOrderbookSnapshotV3":
        _field(data, "eventId", str)
        for row in _data_rows(data, "markets"):
            _snapshot(row)
    elif operation == "getBestOddsV3":
        for row in _data_rows(data, "bestOdds"):
            _field(row, "marketHash", str)
            for side in ("outcomeOne", "outcomeTwo"):
                _field(row, side, dict, nullable=True)
                level = row[side]
                if level is not None:
                    _field(level, "percentageOdds", "decimal")
                    _field(level, "size", "decimal")


class SXV3Read:
    """Transport callbacks accept (pinned HTTPS URL, query-pairs) and return (status, bytes).

    Only a trusted host supplies transports. Providers must not redirect or select
    account credentials by request data. Scoped transport belongs to one exact
    account; public transport must be credentialless.
    """

    def __init__(self, profile, *, public_transport, account=None, scoped_transport=None, scopes=()):
        if profile != TORONTO:
            raise ReadError("ENVIRONMENT_NOT_ENABLED")
        if not callable(public_transport):
            raise ReadError("NO_PUBLIC_TRANSPORT")
        grants = frozenset(scopes)
        if grants - SCOPES or bool(scoped_transport is not None) != bool(account is not None):
            raise ReadError("INVALID_SCOPED_CONFIGURATION")
        if scoped_transport is not None:
            _scalar(account, "string", {})
            if not callable(scoped_transport) or scoped_transport is public_transport:
                raise ReadError("INVALID_SCOPED_CONFIGURATION")
        elif grants:
            raise ReadError("INVALID_SCOPED_CONFIGURATION")
        self.profile, self.account = profile, account
        self._public, self._scoped, self._scopes = public_transport, scoped_transport, grants

    def read(self, operation, *, account=None, **params):
        if type(operation) is not str or operation not in ROUTES:
            raise ReadError("OPERATION_NOT_AVAILABLE")
        path, scope, spec, shape, arrays = ROUTES[operation]
        if scope == "PUBLIC":
            if account is not None:
                raise ReadError("PUBLIC_ACCOUNT_NOT_ALLOWED")
            transport = self._public
        else:
            if self._scoped is None or account is None or account != self.account or scope not in self._scopes:
                raise ReadError("SCOPED_READ_DENIED")
            transport = self._scoped
        query = _query(operation, params, spec)
        _semantic_query(operation, params)
        try:
            status, body = transport(ORIGIN + path, query)
        except (OSError, ValueError, TypeError):
            raise ReadError("TRANSPORT_FAILED") from None
        return _decode_response(operation, status, body, shape, arrays)


def _decode_response(operation, status, body, shape, arrays):
    if status != 200:
        code = {400:"PROVIDER_BAD_REQUEST", 401:"PROVIDER_UNAUTHENTICATED",
                403:"PROVIDER_DENIED", 404:"PROVIDER_NOT_FOUND", 429:"PROVIDER_RATE_LIMIT",
                503:"PROVIDER_UNAVAILABLE"}.get(status, "PROVIDER_HTTP_ERROR") if type(status) is int else "INVALID_RESPONSE"
        raise ReadError(code, status if type(status) is int else None)
    if type(body) is not bytes or len(body) > MAX_RESPONSE_BYTES:
        raise ReadError("INVALID_RESPONSE")
    try:
        result = json.loads(body, parse_float=Decimal, parse_constant=_finite, object_pairs_hook=_unique)
    except (ValueError, RecursionError, ArithmeticError):
        raise ReadError("INVALID_RESPONSE") from None
    if type(result) is not dict or result.get("status") != "success" or type(result.get("data")) is not (dict if shape == "object" else list):
        raise ReadError("INVALID_RESPONSE")
    data = result["data"]
    if arrays and (type(data) is not dict or any(type(data.get(k)) is not list for k in arrays)):
        raise ReadError("INVALID_RESPONSE")
    if type(data) is dict and data.get("nextKey") is not None and type(data["nextKey"]) is not str:
        raise ReadError("INVALID_RESPONSE")
    _semantic_response(operation, data)
    return result
