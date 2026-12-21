"""Contract-bound SX Bet Toronto read adapter. No transport is installed implicitly."""

from datetime import datetime
from decimal import Decimal
import json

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


def _query(params, spec):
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
            pairs.extend((name, _scalar(item, kind[6:], {})) for item in value)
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
        query = _query(params, spec)
        try:
            status, body = transport(ORIGIN + path, query)
        except (OSError, ValueError, TypeError):
            raise ReadError("TRANSPORT_FAILED") from None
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
        return result
