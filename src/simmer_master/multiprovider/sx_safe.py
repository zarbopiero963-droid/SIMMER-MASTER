"""Contract-bound Toronto wallet observations. No network or signing implementation."""
from dataclasses import dataclass
from decimal import Decimal
import json
import re

from .core import Profile
from .ledger import Account
from .sx_v3_read import MAX_RESPONSE_BYTES, ORIGIN, TORONTO, ReadError, _finite, _unique

TORONTO_CHAIN_ID = 79479957
WALLET_READ = "WALLET_READ"
_DOCUMENTED_SCOPES = frozenset({
    "MARKET_DATA_READ", "ORDERS_READ", "ORDERS_CREATE", "ORDERS_CANCEL",
    "ACCOUNT_READ", "ACCOUNT_WRITE", WALLET_READ, "WALLET_DEPOSIT", "WALLET_WITHDRAW",
    "WALLET_TRANSFER", "WALLET_ADMIN", "PARTNER_READ", "PARTNER_CREATE",
})

# SX Bet OpenAPI pin used by U18, plus developer API key scope table.
_ROUTES = {
    "getUserProxy": ("/user/proxy", None),
    "getPendingDeployProxy": ("/user/pending-deploy-proxy", None),
    "getPendingTransferToProxy": ("/user/transfer-to-proxy/pending", None),
    "getTransferToProxyStatus": ("/user/transfer-to-proxy/status", "sessionId"),
    "getUserMultisigProxy": ("/user/multisig/proxy/{}", "proxyAddress"),
    "getUserMultisigInfo": ("/user/multisig/{}/info", "safeAddress"),
}
_ERRORS = {
    400: "PROVIDER_BAD_REQUEST", 401: "PROVIDER_UNAUTHENTICATED",
    403: "PROVIDER_DENIED", 404: "PROVIDER_NOT_FOUND", 409: "PROVIDER_CONFLICT",
    429: "PROVIDER_RATE_LIMIT", 503: "PROVIDER_UNAVAILABLE",
}
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_HASH = re.compile(r"0x[0-9a-fA-F]{64}")


def _token(value):
    return (type(value) is str and 0 < len(value) <= 8192
            and not any(ord(c) < 33 or ord(c) == 127 for c in value))


def _address(value):
    return type(value) is str and _ADDRESS.fullmatch(value) is not None


def _matches(address, expected):
    return _address(address) and expected is not None and address.lower() == expected.lower()


@dataclass(frozen=True, slots=True)
class WalletReadBinding:
    """Trusted host configuration, never built from request parameters.

    The host binds a single read-only callback to this exact account and Toronto
    chain. Owned addresses and historical deposit sessions are independently
    established by the host. A recipient registry lookup does not prove ownership;
    no API observation teaches this adapter a new authorized identifier.
    """

    profile: Profile
    account: Account
    chain_id: int
    scopes: frozenset[str]
    proxy_address: str | None = None
    safe_address: str | None = None
    transfer_sessions: frozenset[str] = frozenset()

    def __post_init__(self):
        if (type(self.profile) is not Profile or self.profile != TORONTO
                or type(self.account) is not Account or self.account.profile != self.profile
                or type(self.chain_id) is not int or self.chain_id != TORONTO_CHAIN_ID):
            raise ReadError("INVALID_WALLET_CONTEXT")
        if (type(self.scopes) is not frozenset or any(type(scope) is not str for scope in self.scopes)
                or not self.scopes <= _DOCUMENTED_SCOPES):
            raise ReadError("INVALID_WALLET_SCOPE")
        if any(a is not None and not _address(a) for a in (self.proxy_address, self.safe_address)):
            raise ReadError("INVALID_WALLET_CONTEXT")
        if type(self.transfer_sessions) is not frozenset or not all(map(_token, self.transfer_sessions)):
            raise ReadError("INVALID_WALLET_CONTEXT")


def _field(data, name, valid, *, nullable=False, required=False):
    if name not in data:
        if required:
            raise ReadError("INVALID_RESPONSE")
        return None
    value = data[name]
    if value is None and nullable:
        return None
    if not valid(value):
        raise ReadError("INVALID_RESPONSE")
    return value


def _bool(value):
    return type(value) is bool


def _nonnegative(value):
    return type(value) is int and value >= 0


def _unique_list(value, validate, key=lambda x: x):
    return (type(value) is list and all(map(validate, value))
            and len({key(x) for x in value}) == len(value))


def _check_bound(value, expected):
    if value is not None and expected is not None and not _matches(value, expected):
        raise ReadError("WALLET_RESPONSE_IDENTITY_MISMATCH")


def _pending_metadata(data):
    """Report observed state without exposing typedData, calldata or signatures."""
    if type(data) is not dict:
        raise ReadError("INVALID_RESPONSE")
    hash_value = _field(data, "safeTxHash", lambda x: type(x) is str and bool(_HASH.fullmatch(x)))
    nonce = _field(data, "nonce", _nonnegative)
    kind = _field(data, "kind", lambda x: type(x) is str and x in (
        "withdraw", "transfer", "approveAsset", "add-signer", "remove-signer", "set-threshold", "unknown",
    ))
    confirmed = _field(data, "confirmedBy", lambda x: _unique_list(x, _address, str.lower))
    required = _field(data, "confirmationsRequired", _nonnegative)
    executable = _field(data, "isExecutable", _bool)
    # Validate presence/type of documented non-projected payload fields too.
    _field(data, "to", _address)
    _field(data, "value", lambda x: type(x) is str and x.isascii() and x.isdecimal())
    _field(data, "data", lambda x: type(x) is str)
    _field(data, "operation", _nonnegative)
    _field(data, "typedData", lambda x: type(x) is dict)
    return {"safeTxHash": hash_value, "nonce": nonce, "kind": kind, "confirmedBy": confirmed,
            "confirmationsRequired": required, "isExecutable": executable}


def _observe(operation, data, binding, requested):
    if operation == "getUserProxy":
        proxy = _field(data, "obv3ProxyWalletAddress", _address)
        deployed = _field(data, "deployed", _bool)
        safe = _field(data, "multisigSafeAddress", _address, nullable=True)
        _check_bound(proxy, binding.proxy_address)
        _check_bound(safe, binding.safe_address)
        return {"obv3ProxyWalletAddress": proxy, "deployed": deployed, "multisigSafeAddress": safe}
    if operation == "getPendingDeployProxy":
        pending = _field(data, "pending", _bool)
        session = _field(data, "sessionId", _token, nullable=True)
        return {"pending": pending, "sessionId": session}
    if operation == "getPendingTransferToProxy":
        sessions = _field(data, "sessionIds", lambda x: _unique_list(x, _token))
        return {"sessionIds": sessions}
    if operation == "getTransferToProxyStatus":
        session = _field(data, "sessionId", _token, required=True)
        if session != requested:
            raise ReadError("WALLET_RESPONSE_IDENTITY_MISMATCH")
        status = _field(data, "status", lambda x: type(x) is str and x in ("PENDING", "SUCCESS", "FAILED"))
        return {"sessionId": session, "status": status}
    if operation == "getUserMultisigProxy":
        address = _field(data, "address", _address, required=True)
        _check_bound(address, requested)
        exists = _field(data, "exists", _bool)
        deployed = _field(data, "deployed", _bool)
        if exists is False and deployed is True:
            raise ReadError("INVALID_RESPONSE")
        return {"address": address, "exists": exists, "deployed": deployed}
    safe = _field(data, "safeAddress", _address, required=True)
    _check_bound(safe, requested)
    owners = _field(data, "owners", lambda x: _unique_list(x, _address, str.lower), nullable=True)
    threshold = _field(data, "threshold", lambda x: _nonnegative(x) and x >= 1, nullable=True)
    nonce = _field(data, "nonce", _nonnegative, nullable=True)
    pending = _field(data, "pendingTransaction", lambda x: type(x) is dict, nullable=True)
    if threshold is not None and owners is not None and threshold > len(owners):
        raise ReadError("INVALID_RESPONSE")
    state = "UNKNOWN" if "pendingTransaction" not in data else "NONE" if pending is None else "PRESENT"
    pending = None if pending is None else _pending_metadata(pending)
    if pending is not None and nonce is not None and pending["nonce"] is not None and pending["nonce"] != nonce:
        raise ReadError("INVALID_RESPONSE")
    return {"safeAddress": safe, "owners": owners, "threshold": threshold, "nonce": nonce,
            "pendingState": state, "pendingTransaction": pending}


@dataclass(frozen=True, slots=True)
class SXSafeRead:
    """A fixed GET-only boundary; returned observations confer no permissions."""

    binding: WalletReadBinding
    transport: object

    def __post_init__(self):
        if type(self.binding) is not WalletReadBinding or not callable(self.transport):
            raise ReadError("INVALID_WALLET_CONTEXT")

    def read(self, operation, *, profile, account, chain_id, **params):
        binding = self.binding
        if (type(profile) is not Profile or profile != binding.profile
                or type(account) is not Account or account != binding.account
                or type(chain_id) is not int or chain_id != binding.chain_id):
            raise ReadError("WALLET_CONTEXT_DENIED")
        if WALLET_READ not in binding.scopes:
            raise ReadError("WALLET_SCOPE_DENIED")
        if type(operation) is not str or operation not in _ROUTES:
            raise ReadError("OPERATION_NOT_AVAILABLE")
        path, field = _ROUTES[operation]
        if params.keys() != (set() if field is None else {field}):
            raise ReadError("INVALID_QUERY")
        requested = None
        query = ()
        if field == "sessionId":
            requested = params[field]
            if not _token(requested) or requested not in binding.transfer_sessions:
                raise ReadError("TRANSFER_SESSION_DENIED")
            query = ((field, requested),)
        elif field == "proxyAddress":
            requested = params[field]
            if not _address(requested):
                raise ReadError("WALLET_ADDRESS_DENIED")
            path = path.format(requested)
        elif field == "safeAddress":
            requested = params[field]
            if not _matches(requested, binding.safe_address):
                raise ReadError("WALLET_ADDRESS_DENIED")
            path = path.format(binding.safe_address)
        try:
            status, body = self.transport("GET", ORIGIN + path, query)
        except (OSError, ValueError, TypeError):
            raise ReadError("TRANSPORT_FAILED") from None
        if type(status) is not int:
            raise ReadError("INVALID_RESPONSE")
        if status != 200:
            raise ReadError(_ERRORS.get(status, "PROVIDER_HTTP_ERROR"), status)
        if type(body) is not bytes or len(body) > MAX_RESPONSE_BYTES:
            raise ReadError("INVALID_RESPONSE")
        try:
            result = json.loads(body, parse_float=Decimal, parse_constant=_finite, object_pairs_hook=_unique)
        except (ValueError, RecursionError, ArithmeticError):
            raise ReadError("INVALID_RESPONSE") from None
        if type(result) is not dict or result.get("status") != "success" or type(result.get("data")) is not dict:
            raise ReadError("INVALID_RESPONSE")
        return {"status": "success", "data": _observe(operation, result["data"], binding, requested)}
