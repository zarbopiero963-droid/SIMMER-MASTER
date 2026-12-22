"""Private, opt-in HRM-05 bootstrap preparation/diagnostics.

No network, files, service registration, auth decisions, or route changes.
The operator must validate actual client registrations and native metadata
before using the scope-only projection on a dedicated issuer.
"""
from __future__ import annotations

from copy import deepcopy
import json
import math
from http import HTTPStatus
from threading import Lock
from urllib.parse import urlsplit


class BootstrapError(ValueError):
    """Fixed diagnostic codes only; never interpolate external values."""


# Scope names are the existing Toronto resource contracts, not new grants.
_CATALOG = "toronto:catalog:read"
_MARKET = "toronto:market:read"
_ACCOUNT = "toronto:account:read"
_ORDERS = "toronto:orders:read"
_PRIMARY = {_CATALOG: _MARKET, _ACCOUNT: _ORDERS}
_STANDARD = frozenset({"openid", "offline_access"})
_ALLOWED = _STANDARD | frozenset(_PRIMARY) | frozenset(_PRIMARY.values())
_REQUIRED_ENDPOINTS = frozenset({"authorization_endpoint", "token_endpoint"})
_PUBLIC_URLS = frozenset({
    *_REQUIRED_ENDPOINTS, "jwks_uri", "userinfo_endpoint",
    "introspection_endpoint", "revocation_endpoint",
    "device_authorization_endpoint", "pushed_authorization_request_endpoint",
})


def _unique_pairs(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise BootstrapError("METADATA_DUPLICATE_KEY")
    return result


def _invalid_constant(_):
    raise BootstrapError("METADATA_PARSE")


def _validate_json_document(document):
    """Bound and validate the JSON tree even for already-decoded callers.

    Only builtin JSON values are accepted, without executing arbitrary
    copy/serialization hooks. Traversal counts repeated aliases as separate
    JSON occurrences and rejects recursive containers.
    """
    if type(document) is not dict:
        raise BootstrapError("METADATA_DOCUMENT")
    nodes = characters = 0
    active = set()

    def visit(value, depth):
        nonlocal nodes, characters
        nodes += 1
        if nodes > 16384 or depth > 64:
            raise BootstrapError("METADATA_JSON_LIMIT")
        kind = type(value)
        if kind is str:
            characters += len(value)
            if characters > 65536:
                raise BootstrapError("METADATA_JSON_LIMIT")
            if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
                raise BootstrapError("METADATA_JSON_VALUE")
        elif kind is float:
            if not math.isfinite(value):
                raise BootstrapError("METADATA_JSON_VALUE")
        elif kind is int:
            if value.bit_length() > 4096:
                raise BootstrapError("METADATA_JSON_LIMIT")
        elif kind is bool or value is None:
            return
        elif kind in (dict, list):
            identity = id(value)
            if identity in active:
                raise BootstrapError("METADATA_JSON_CYCLE")
            if len(value) > 16384 - nodes:
                raise BootstrapError("METADATA_JSON_LIMIT")
            active.add(identity)
            try:
                if kind is dict:
                    for key, child in value.items():
                        if type(key) is not str:
                            raise BootstrapError("METADATA_JSON_VALUE")
                        visit(key, depth + 1)
                        visit(child, depth + 1)
                else:
                    for child in value:
                        visit(child, depth + 1)
            finally:
                active.remove(identity)
        else:
            raise BootstrapError("METADATA_JSON_VALUE")

    visit(document, 0)


def decode_public_metadata(data):
    """Strictly decode a bounded native JSON document, not a signed JWT."""
    if type(data) is not bytes or not 1 <= len(data) <= 65536:
        raise BootstrapError("METADATA_SIZE")
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_pairs,
                              parse_constant=_invalid_constant)
    except BootstrapError:
        raise
    except (ValueError, RecursionError):
        raise BootstrapError("METADATA_PARSE") from None
    _validate_json_document(document)
    return document


def _https_origin(value):
    # Dedicated issuer only; require canonical, literal HTTPS URLs, without
    # credentials, queries, fragments, encoded or dot-path traversal.
    if (type(value) is not str or len(value) > 1024
            or not value.startswith("https://")
            or any(not 33 <= ord(c) <= 126 for c in value)
            or any(char in value for char in "\\%?#")):
        raise BootstrapError("METADATA_HTTPS")
    try:
        split = urlsplit(value)
        port = split.port
        hostname = split.hostname
    except ValueError:
        raise BootstrapError("METADATA_HTTPS") from None
    if (not hostname or split.username is not None or split.password is not None
            or port == 0 or any(not p or p in {".", ".."} for p in split.path.split("/")[1:-1])
            or split.path.endswith(("/.", "/.."))):
        raise BootstrapError("METADATA_HTTPS")
    expected = hostname if port is None else f"{hostname}:{port}"
    # Canonical DNS names only; TLS for the actual host remains an external gate.
    if (split.netloc != expected or len(hostname) > 253
            or any(not label or len(label) > 63 or label[0] == "-" or label[-1] == "-"
                   or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in label)
                   for label in hostname.split("."))):
        raise BootstrapError("METADATA_HTTPS")
    return "https://" + expected


def _unique_strings(value, *, response_types=False):
    if (type(value) is not list or not value or len(value) > 128
            or any(type(s) is not str or not 1 <= len(s) <= 256
                   or any(not (32 if response_types else 33) <= ord(c) <= 126 for c in s)
                   or (response_types and any(not part for part in s.split(" ")))
                   for s in value)
            or len(set(value)) != len(value)):
        raise BootstrapError("METADATA_VALUES")
    return frozenset(value)


def _registered_scopes(registrations):
    # Input comprises scope lists of ONLY the active, pre-registered static
    # public clients on this dedicated issuer. No client names/IDs or secrets.
    if type(registrations) is not list or not 1 <= len(registrations) <= 16:
        raise BootstrapError("REGISTRATION_SCOPE")
    lanes = {}
    common_standard = None
    for registration in registrations:
        scopes = _unique_strings(registration)
        primaries = scopes & _PRIMARY.keys()
        if (not scopes <= _ALLOWED or "openid" not in scopes
                or len(primaries) != 1):
            raise BootstrapError("REGISTRATION_SCOPE")
        primary = next(iter(primaries))
        standard = scopes & _STANDARD
        if not scopes <= standard | {primary, _PRIMARY[primary]}:
            raise BootstrapError("REGISTRATION_SCOPE")
        # No client may be granted automatic OIDC scopes not configured for it,
        # and clients within a lane need a consistent advertised capability set.
        if (common_standard is not None and standard != common_standard
                or primary in lanes and scopes != lanes[primary]):
            raise BootstrapError("REGISTRATION_SCOPE_MISMATCH")
        common_standard = standard
        lanes[primary] = scopes
    return frozenset().union(*lanes.values())


def _check_document(document, issuer, scopes):
    if type(document) is not dict:
        raise BootstrapError("METADATA_DOCUMENT")
    if ("signed_metadata" in document or "registration_endpoint" in document
            or document.get("client_id_metadata_document_supported", False) is not False
            or document.get("require_pushed_authorization_requests", False) is not False):
        raise BootstrapError("METADATA_UNEXPECTED_MODE")
    if document.get("issuer") != issuer or not _REQUIRED_ENDPOINTS <= document.keys():
        raise BootstrapError("METADATA_ISSUER_ENDPOINTS")
    origin = _https_origin(issuer)
    for field in _PUBLIC_URLS & document.keys():
        if _https_origin(document[field]) != origin:
            raise BootstrapError("METADATA_ISSUER_ENDPOINTS")
    if ("S256" not in _unique_strings(document.get("code_challenge_methods_supported"))
            or "none" not in _unique_strings(document.get("token_endpoint_auth_methods_supported"))
            or "code" not in _unique_strings(document.get("response_types_supported"), response_types=True)
            or "authorization_code" not in _unique_strings(document.get("grant_types_supported"))):
        raise BootstrapError("METADATA_STATIC_PUBLIC")
    if ("offline_access" in scopes
            and "refresh_token" not in _unique_strings(document["grant_types_supported"])):
        raise BootstrapError("METADATA_REFRESH")
    if document.get("authorization_response_iss_parameter_supported") is not True:
        raise BootstrapError("METADATA_ISSUER_IDENTIFICATION")
    # Standard published scope must support the configured OIDC subset.
    # Authelia can omit configured custom scopes in its native metadata;
    # only a trusted actual registration inventory supplies them.
    native = _unique_strings(document.get("scopes_supported"))
    if not (scopes & _STANDARD) <= native:
        raise BootstrapError("METADATA_STANDARD_SCOPE")


def project_discovery_scopes(oauth_document, oidc_document, *, issuer, registered_scopes):
    """Return two independent, scope-only projections of unsigned documents.

    Inputs are decoded public JSON from an operator-verified native issuer;
    registered_scopes is a list of the effective scope lists of its dedicated
    static public clients. Never pass full client configurations or secrets.
    Reject mismatched client capabilities, modes or identity. No credentials,
    grants, authentication, deployment or provider capability is verified here.
    """
    if issuer != _https_origin(issuer):
        raise BootstrapError("METADATA_ISSUER_ENDPOINTS")
    scopes = _registered_scopes(registered_scopes)
    for document in (oauth_document, oidc_document):
        _validate_json_document(document)
        _check_document(document, issuer, scopes)
    # Both discovery surfaces must agree on any common security endpoint,
    # including explicit issuer and stable callback issuer identification.
    for field in _PUBLIC_URLS & oauth_document.keys() & oidc_document.keys():
        if oauth_document[field] != oidc_document[field]:
            raise BootstrapError("METADATA_ENDPOINT_MISMATCH")
    projected = []
    for document in (oauth_document, oidc_document):
        copy = deepcopy(document)
        copy["scopes_supported"] = sorted(scopes)
        projected.append(copy)
    return tuple(projected)


_ROUTES = {
    "/mcp": "CATALOG_MCP",
    "/mcp/account": "ACCOUNT_MCP",
    "/.well-known/oauth-protected-resource": "RESOURCE_METADATA_ROOT",
    "/.well-known/oauth-protected-resource/mcp": "RESOURCE_METADATA_CATALOG",
    "/.well-known/oauth-protected-resource/mcp/account": "RESOURCE_METADATA_ACCOUNT",
    "/.well-known/oauth-authorization-server": "OAUTH_METADATA",
    "/.well-known/openid-configuration": "OIDC_METADATA",
    "/api/oidc/authorization": "AUTHORIZATION",
    "/api/oidc/token": "TOKEN",
}
_METHODS = frozenset({"GET", "POST", "HEAD", "OPTIONS", "DELETE"})
_PROTOCOL_VERSIONS = {
    b"2024-11-05": "LEGACY_2024_11_05",
    b"2025-03-26": "LEGACY_2025_03_26",
    b"2025-06-18": "LEGACY_2025_06_18",
    b"2025-11-25": "LEGACY_2025_11_25",
    b"2026-07-28": "MODERN_2026_07_28",
}
_MCP_METHODS = {
    b"server/discover": "SERVER_DISCOVER",
    b"initialize": "INITIALIZE",
    b"notifications/initialized": "INITIALIZED",
    b"tools/list": "TOOLS_LIST",
    b"tools/call": "TOOLS_CALL",
    b"ping": "PING",
}
_STATUSES = frozenset({200, 202, 204, 303, 400, 401, 403, 404, 405, 408, 413, 429, 500, 502, 503})
_COUNT_LIMIT = 2 ** 31 - 1
_MAX_BUCKETS = 512


def _request_categories(scope):
    method = scope.get("method")
    path = scope.get("path")
    method = method if type(method) is str and method in _METHODS else "OTHER"
    route = _ROUTES.get(path, "OTHER") if type(path) is str else "OTHER"
    auth = origin = False
    version = mcp_method = "ABSENT"
    # ASGI header names are lowercase by contract; accept mixed case only for
    # telemetry. Never copy or decode authorization or origin values.
    for name, value in scope.get("headers", ()):
        if type(name) is not bytes:
            continue
        name = name.lower()
        if name == b"authorization":
            auth = True
        elif name == b"origin":
            origin = True
        elif name == b"mcp-protocol-version":
            if version != "ABSENT":
                version = "MULTIPLE"
            elif type(value) is bytes:
                version = _PROTOCOL_VERSIONS.get(value, "OTHER")
            else:
                version = "OTHER"
        elif name == b"mcp-method":
            if mcp_method != "ABSENT":
                mcp_method = "MULTIPLE"
            elif type(value) is bytes:
                mcp_method = _MCP_METHODS.get(value, "OTHER")
            else:
                mcp_method = "OTHER"
    return method, route, version, mcp_method, auth, origin


def _status_category(status):
    if isinstance(status, HTTPStatus):
        status = int(status)
    if type(status) is int and status in _STATUSES:
        return str(status)
    if type(status) is int and 100 <= status <= 599:
        return str(status // 100) + "XX_OTHER"
    return "OTHER"


class BootstrapCounters:
    """Optional ASGI observer with only fixed finite categories in memory.

    No endpoint, logger, timestamps, request/response data or identity. Each
    process has its own counters; restart loses them. Invoke snapshot() only
    from the trusted local operator context. Counts saturate at _COUNT_LIMIT.
    After _MAX_BUCKETS distinct keys, new events increment an overflow counter.
    """

    def __init__(self, app):
        if not callable(app):
            raise BootstrapError("DIAGNOSTIC_APP")
        self._app = app
        self._counts = {}
        self._overflow = 0
        self._lock = Lock()

    def _record(self, categories, phase):
        key = (*categories, phase)
        with self._lock:
            if key not in self._counts and len(self._counts) >= _MAX_BUCKETS:
                self._overflow = min(self._overflow + 1, _COUNT_LIMIT)
                return
            self._counts[key] = min(self._counts.get(key, 0) + 1, _COUNT_LIMIT)

    def snapshot(self):
        """Return detached rows; no endpoint or automatic emission."""
        with self._lock:
            rows = [
                {"method": method, "route": route, "protocol": protocol,
                 "mcp_method_hint": mcp_method, "authorization_present": auth, "origin_present": origin,
                 "phase": phase, "count": count}
                for (method, route, protocol, mcp_method, auth, origin, phase), count
                in sorted(self._counts.items())
            ]
            if self._overflow:
                # The row counts dropped category events, not requests.
                rows.append({"method": "OTHER", "route": "OTHER", "protocol": "OTHER",
                             "mcp_method_hint": "OTHER", "authorization_present": None,
                             "origin_present": None, "phase": "OVERFLOW",
                             "count": self._overflow})
            return rows

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self._app(scope, receive, send)
        categories = _request_categories(scope)
        self._record(categories, "START")
        seen = False

        async def observed(message):
            nonlocal seen
            # Preserve the exact message and exception behavior of ASGI send.
            await send(message)
            if message.get("type") == "http.response.start" and not seen:
                seen = True
                self._record(categories, _status_category(message.get("status")))

        return await self._app(scope, receive, observed)
