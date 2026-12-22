"""Bounded protocol routing for authenticated, sessionless MCP HTTP surfaces."""
import json
import math

LEGACY_VERSIONS = frozenset({b"2025-03-26", b"2025-06-18", b"2025-11-25"})
MODERN_VERSION = b"2026-07-28"
VERSIONS = LEGACY_VERSIONS | {MODERN_VERSION}
VERSION_META = "io.modelcontextprotocol/protocolVersion"
CAPABILITIES_META = "io.modelcontextprotocol/clientCapabilities"
NAME_FIELDS = {"tools/call": "name", "prompts/get": "name", "resources/read": "uri"}
ROUTING_HEADERS = {b"mcp-method", b"mcp-name"}


class _AmbiguousJSON(ValueError):
    pass


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _AmbiguousJSON("Duplicate JSON field")
        result[key] = value
    return result


def _invalid_constant(_):
    raise _AmbiguousJSON("Invalid JSON constant")


def _finite_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise _AmbiguousJSON("Nonfinite JSON number")
    return parsed


def validate_routing(pairs, body):
    """Return whether this is a genuine modern envelope; reject ambiguity.

    The SDK performs native method and result validation after this transport
    boundary. Current registries declare no x-mcp-header argument mappings.
    No untrusted routing metadata can bypass the application's tool fences.
    """
    get = lambda key: [v for k, v in pairs if k == key]
    versions = get(b"mcp-protocol-version")
    methods, names = get(b"mcp-method"), get(b"mcp-name")
    if len(versions) > 1 or len(methods) > 1 or len(names) > 1:
        raise ValueError("Ambiguous protocol headers")
    if any(k.startswith(b"mcp-param-") for k, _ in pairs):
        raise ValueError("Unsupported parameter header")
    modern = versions == [MODERN_VERSION]
    try:
        value = json.loads(bytes(body).decode("utf-8"), object_pairs_hook=_unique,
                           parse_constant=_invalid_constant, parse_float=_finite_float)
    except _AmbiguousJSON:
        # Never route a duplicate/non-finite envelope into either era.
        raise ValueError("Ambiguous protocol envelope") from None
    except (ValueError, RecursionError, UnicodeError):
        if modern or methods or names:
            raise ValueError("Invalid protocol envelope") from None
        # The legacy native SDK retains ownership of malformed JSON errors.
        return False
    params = value.get("params") if type(value) is dict else None
    meta = params.get("_meta") if type(params) is dict else None
    if not modern:
        if methods or names or (type(meta) is dict and VERSION_META in meta):
            raise ValueError("Modern routing requires explicit supported version")
        return False
    if (type(value) is not dict or value.get("jsonrpc") != "2.0"
            or type(value.get("method")) is not str or type(meta) is not dict
            or meta.get(VERSION_META) != MODERN_VERSION.decode("ascii")
            or type(meta.get(CAPABILITIES_META)) is not dict):
        raise ValueError("Invalid modern envelope")
    method = value["method"]
    if not method.startswith("notifications/") and type(value.get("id")) not in (int, str):
        raise ValueError("Invalid request id")
    if not 1 <= len(method) <= 128 or any(not 33 <= ord(ch) <= 126 for ch in method) or methods != [method.encode("ascii")]:
        raise ValueError("Method/header mismatch")
    if method in {"initialize", "notifications/initialized"}:
        raise ValueError("Handshake is legacy only")
    field = NAME_FIELDS.get(method)
    if field is not None:
        named = params.get(field)
        if (type(named) is not str or not 1 <= len(named) <= 1024
                or any(not 32 <= ord(ch) <= 126 for ch in named)
                or names != [named.encode("ascii")]):
            raise ValueError("Name/header mismatch")
    elif names:
        raise ValueError("Unexpected name header")
    return True
