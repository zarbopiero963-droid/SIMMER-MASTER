"""Explicit, isolated local SX V3 MCP binding. No runtime registration or network."""

from simmer_master.mcp import sdk_compat
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal
from functools import partial
import hashlib
import re

from ..mcp.registry import Registry
from .core import Profile
from .ledger import Account
from .sx_realtime import TorontoBook
from .sx_discovery import CONTEXT_CURSOR, CONTEXT_DOMAINS, MARKET_CURSOR, TorontoContextPager, TorontoMarketPager
from .sx_market_observation import BOOK_STATES, MARKET_STATES, observe_toronto_market
from .sx_v3_contract import ROUTES
from .sx_v3_order_fixture import SingleBinding, reconcile_fixture
from .sx_v3_read import ReadError, SCOPES, SXV3Read, TORONTO

_HASH = r"^0x[0-9a-fA-F]{64}$"
_PRIVATE = re.compile(
    r"^(?:accesstoken|refreshtoken|authtoken|token|apikey|xsxapikey|authorization|cookie|setcookie|"
    r"password|secret|clientsecret|privatekey|mnemonic|seedphrase|signature|typeddata)$"
)
BOOK = "sm_sx_toronto_book_view"
SINGLE = "sm_sx_toronto_single_fixture"
CATALOG = "sm_sx_toronto_catalog_scan"
CAPABILITIES = "sm_sx_toronto_discovery_capabilities"
CONTEXT = "sm_sx_toronto_catalog_context"
OBSERVE = "sm_sx_toronto_observe_market"
SCHEMA_SCOPES = {"PUBLIC": "sx_public", "MARKET_DATA_READ": "sx_market_data",
                 "ACCOUNT_READ": "sx_account"}
# Snapshot the pre-existing allowlist at import; no dynamically registered endpoint.
_READS = deepcopy(ROUTES)


def _wire(value):
    """Preserve decimal precision; disallow credentials in projected responses."""
    if type(value) is Decimal:
        if not value.is_finite():
            raise ValueError("SX_INVALID_RESPONSE")
        return str(value)
    if type(value) is dict:
        if any(type(k) is not str or _PRIVATE.fullmatch(re.sub(r"[^a-z0-9]", "", k.lower()))
               for k in value):
            raise ValueError("SX_INVALID_RESPONSE")
        return {k: _wire(v) for k, v in value.items()}
    if type(value) in (tuple, list):
        return [_wire(v) for v in value]
    if value is None or type(value) in (str, bool, int):
        return value
    raise ValueError("SX_INVALID_RESPONSE")


def _object(props, required=None):
    return {"type": "object", "properties": props,
            "required": list(props) if required is None else required, "additionalProperties": False}


def _query_schema(kind, rules):
    if kind.startswith("array:"):
        return {"type": "array", "items": _query_schema(kind[6:], {}), "minItems": 1, "maxItems": 1000}
    out = {"type": kind}
    if kind == "string":
        out.update(minLength=rules.get("minLength", 1), maxLength=rules.get("maxLength", 8192),
                   pattern=r"^[^\x00-\x1f\x7f]+$")
        if rules.get("date"):
            out["format"] = "date-time"
        if "choices" in rules:
            out["enum"] = list(rules["choices"])
    if kind == "integer":
        out.update(minimum=rules.get("minimum", -2**53), maximum=rules.get("maximum", 2**53))
    return out


def _tool_name(operation):
    return "sm_sx_" + re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", operation).lower()


def _contract(name, description, input_schema, output_schema):
    return dict(name=name, description=description, inputSchema=input_schema, outputSchema=output_schema)


def _read_contract(operation, entry, source):
    _, _, spec, shape, _ = entry
    properties = {k: _query_schema(kind, rules) for k, (kind, _, rules) in spec.items()}
    for key in ("marketHash",):
        if key in properties:
            properties[key]["pattern"] = _HASH
    return _contract(_tool_name(operation),
                     f"Validate the pinned SX V3 {operation} read through the isolated Toronto binding.",
                     _object(properties, [k for k, (_, required, _) in spec.items() if required]),
                     _object({"source": {"const": source},
                              "reference_environment": {"const": "TORONTO"},
                              "operation": {"const": operation}, "data": {"type": shape}}))


def book_owner_key(account):
    """Opaque U19-compatible identifier for the full, canonical account scope."""
    if type(account) is not Account or account.profile != TORONTO:
        raise ValueError("SX_INVALID_BOOK_BINDING")
    return "sx-toronto:" + hashlib.sha256(account.key().encode("ascii")).hexdigest()


@dataclass(frozen=True, slots=True)
class BookBinding:
    account: Account
    book: TorontoBook
    clock_ms: object

    def __post_init__(self):
        if (type(self.account) is not Account or self.account.profile != TORONTO
                or type(self.book) is not TorontoBook or self.book.account != book_owner_key(self.account)
                or not re.fullmatch(_HASH, self.book.market) or not callable(self.clock_ms)):
            raise ValueError("SX_INVALID_BOOK_BINDING")


@dataclass(frozen=True, slots=True)
class SingleScenario:
    binding: SingleBinding
    order: dict
    fills: tuple
    observed: int
    fresh_since: int

    def inspect(self):
        result = reconcile_fixture(self.binding, account=self.binding.account, intent_id=self.binding.intent_id,
                                   chain_id=self.binding.chain_id, observed=self.observed,
                                   fresh_since=self.fresh_since, complete=True, order=self.order, fills=self.fills)
        return {"source": "FIXTURE", "authentic": "NOT_RUN", "state": result.state,
                "locked_or_settled_delta": str(result.locked_or_settled_delta),
                "historical_settled_pnl_delta": str(result.historical_settled_pnl_delta),
                "pnl_complete": result.pnl_complete,
                "discarded_dust": None if result.discarded_dust is None else str(result.discarded_dust)}


def _book_contract():
    # Keep one descriptor for both the legacy isolated binding and the local
    # runtime view. No new tool name or expansion of the public contract.
    return _contract(BOOK, "Read the already-bound Toronto book; never subscribe, refresh or fall back.",
                     _object({"market_hash": {"type": "string", "pattern": _HASH}}),
                     _object({"source": {"const": "ISOLATED_BOOK"}, "state": {"type": "string"},
                              "data": {"type": ["object", "null"]}}))


def _book_response(status, state):
    data = None
    if state is not None:
        sides = [[{"percentageOdds": price, "size": size, "newestOrderCreatedAtMs": stamp}
                  for price, size, stamp in side] for side in state.sides]
        data = {"version": state.version, "outcomeOne": sides[0], "outcomeTwo": sides[1]}
    return {"source": "ISOLATED_BOOK", "state": status, "data": data}


def build_isolated_registry(*, profile, public_transport, account=None, scoped_transport=None,
                            scopes=frozenset(), book=None, singles=None, wallet=None,
                            read_source="ISOLATED_BACKEND", discovery=False, allowed_reads=None):
    """Private bootstrap. Only host code chooses the backend, identity and scopes."""
    if (type(profile) is not Profile or profile != TORONTO or type(scopes) is not frozenset
            or type(discovery) is not bool
            or allowed_reads is not None and (type(allowed_reads) is not frozenset
                or not allowed_reads or not allowed_reads <= _READS.keys()
                or discovery and not {"getSports","getActiveLeagues","getActiveFixtures","getActiveMarkets","findMarkets"} <= allowed_reads
                or discovery and "MARKET_DATA_READ" in scopes and "getMarketOrderbookSnapshotV3" not in allowed_reads)
            or any(type(s) is not str for s in scopes) or scopes - SCOPES
            or (account is None) != (scoped_transport is None)
            or read_source not in ("ISOLATED_BACKEND", "TORONTO_HTTPS_GET")
            or (account is None and scopes)
            or wallet is not None and (not callable(wallet) or account is None)
            or account is not None and (type(account) is not Account or account.profile != profile
                                        or not scopes)):
        raise ValueError("SX_INVALID_BINDING")
    reader = SXV3Read(profile, public_transport=public_transport,
                      account=None if account is None else account.account,
                      scoped_transport=scoped_transport, scopes=scopes)
    tools, dispatch, visible, discovery_operations = [], {}, {}, {}

    def add(tool, handler, scope):
        name = tool["name"]
        tools.append(tool)
        dispatch[name], visible[name] = handler, scope

    def read(op, scope, **params):
        try:
            result = reader.read(op, account=None if scope == "PUBLIC" else account.account, **params)
        except ReadError as exc:
            raise ValueError("SX_" + exc.code) from None
        except Exception:
            # Callback implementation errors or private upstream exception strings
            # must never cross the MCP boundary.
            raise ValueError("SX_TRANSPORT_FAILED") from None
        return {"source": read_source, "reference_environment": "TORONTO",
                "operation": op, "data": _wire(result["data"])}

    for op, entry in _READS.items():
        scope = entry[1]
        if (allowed_reads is None or op in allowed_reads) and (scope == "PUBLIC" or scope in scopes):
            contract = _read_contract(op, entry, read_source)
            add(contract, partial(read, op, scope), SCHEMA_SCOPES[scope])
            discovery_operations[contract["name"]] = op

    if discovery:
        # Discovery follows the same effective allowlist and schemas as dispatch.
        # It never returns URL/path, credentials, operator/account values or
        # assurances of provider availability, market liquidity or trading rights.
        def describe():
            exposed = registry.profile_scopes()
            operations = [
                {"operation": discovery_operations[t.name], "tool": t.name,
                 "scope": exposed[t.name], "arguments": sdk_compat.tool_input_schema(t)}
                for t in registry.tools() if t.name in discovery_operations
            ]
            return {"provider": profile.provider, "reference_environment": profile.environment.value,
                    "source": read_source, "view": "BOUND_V3_GET_ONLY",
                    "provider_availability": "NOT_PROBED", "operations": operations}

        add(_contract(CAPABILITIES,
                      "Describe GET operations bound to this runtime. Does not probe the provider.",
                      _object({}), _object({"provider": {"const": profile.provider},
                          "reference_environment": {"const": profile.environment.value},
                          "source": {"const": read_source}, "view": {"const": "BOUND_V3_GET_ONLY"},
                          "provider_availability": {"const": "NOT_PROBED"},
                          "operations": {"type": "array", "items": _object({
                              "operation": {"type": "string"}, "tool": {"type": "string"},
                              "scope": {"enum": list(SCHEMA_SCOPES.values())},
                              "arguments": {"type": "object"}})}})),
            describe, SCHEMA_SCOPES["PUBLIC"])

        market_pager = TorontoMarketPager(reader)

        def scan(filters=None, maxPages=4, cursor=None):
            data = market_pager.resume(cursor) if cursor is not None else market_pager.open(filters, maxPages)
            return {"source": read_source, "reference_environment": profile.environment.value,
                    **data, "markets": _wire(data["markets"])}

        source_filters = _READS["getActiveMarkets"][2]
        filter_schema = {key: _query_schema(kind, rules)
                         for key, (kind, _, rules) in source_filters.items() if key != "paginationKey"}
        filter_schema["pageSize"].update(minimum=1, maximum=100)
        fields = _object(filter_schema, [])
        fields["not"] = {"required": ["type", "betGroup"]}
        batch_size = {"type": "integer", "minimum": 1, "maximum": 4}
        market_cursor = {"type": "string", "pattern": MARKET_CURSOR}
        batch_schema = _object({"filters": fields, "maxPages": batch_size, "cursor": market_cursor}, [])
        batch_schema["oneOf"] = [_object({"filters": fields, "maxPages": batch_size}, ["filters"]),
                                 _object({"cursor": market_cursor})]
        add(_contract(CATALOG, "Read Toronto active-market pages; continue with nextCursor. "
                      "A completed traversal is not a single provider snapshot or trading permission.",
                      batch_schema,
                      _object({"source": {"const": read_source},
                               "reference_environment": {"const": profile.environment.value},
                               "markets": {"type": "array", "items": {"type": "object"}},
                               "complete": {"type": "boolean"}, "reason": {"type": ["string", "null"]},
                               "age_seconds": {"type": "number", "minimum": 0},
                               "dataMode": {"enum": ["PROVIDER_PAGE_BATCH", "LOCAL_REPLAY"]},
                               "coverage": {"const": "NON_ATOMIC_PROVIDER_TRAVERSAL"},
                               "freshness": {"enum": ["WITHIN_READ_WINDOW", "HISTORICAL_BATCH", "UNAVAILABLE"]},
                               "nextCursor": {"type": ["string", "null"], "pattern": MARKET_CURSOR}})),
            scan, SCHEMA_SCOPES["PUBLIC"])

        pager = TorontoContextPager(reader)

        def context(kind=None, filters=None, maxRows=100, cursor=None):
            data = pager.resume(cursor) if cursor is not None else pager.open(kind, filters, maxRows)
            return {"source": read_source, "reference_environment": profile.environment.value,
                    **data, "rows": _wire(data["rows"])}

        variants = []
        for kind, (_, _, keys, _, _, required) in CONTEXT_DOMAINS.items():
            variants.append(_object({"kind": {"const": kind},
                "filters": _object({key: {"type": "integer", "minimum": 0, "maximum": 2**53 - 1}
                                    for key in keys}, list(required)),
                "maxRows": {"type": "integer", "minimum": 1, "maximum": 1000}}, ["kind", "filters"]))
        cursor_schema = {"type": "string", "pattern": CONTEXT_CURSOR}
        variants.append(_object({"cursor": cursor_schema}))
        context_schema = _object({"kind": {"enum": list(CONTEXT_DOMAINS)},
                                  "filters": {"type": "object"},
                                  "maxRows": {"type": "integer", "minimum": 1, "maximum": 1000},
                                  "cursor": cursor_schema}, [])
        context_schema["oneOf"] = variants
        add(_contract(CONTEXT, "Read one public Toronto listing; use nextCursor to continue the same snapshot. "
                      "Complete means all captured rows were paged, not that they are still active.",
                      context_schema,
                      _object({"source": {"const": read_source},
                               "reference_environment": {"const": profile.environment.value},
                               "kind": {"enum": list(CONTEXT_DOMAINS)},
                               "rows": {"type": "array", "items": {"type": "object"}},
                               "complete": {"type": "boolean"}, "reason": {"type": ["string", "null"]},
                               "age_seconds": {"type": "number", "minimum": 0},
                               "totalRows": {"type": ["integer", "null"], "minimum": 0},
                               "dataMode": {"enum": ["PROVIDER_RESPONSE", "LOCAL_SNAPSHOT", "NO_DATA"]},
                               "freshness": {"enum": ["WITHIN_READ_WINDOW", "HISTORICAL_SNAPSHOT", "UNAVAILABLE"]},
                               "nextCursor": {"type": ["string", "null"], "pattern": CONTEXT_CURSOR}})),
            context, SCHEMA_SCOPES["PUBLIC"])

        def observe(marketHash):
            return {"source": read_source, "reference_environment": profile.environment.value,
                    **_market_observation(marketHash)}

        add(_contract(OBSERVE, "Observe a Toronto market and, if already in scope, book state. "
                      "Neither presence nor a recent response implies permission or executability.",
                      _object({"marketHash": {"type": "string", "pattern": _HASH}}),
                      _object({"source": {"const": read_source},
                               "reference_environment": {"const": profile.environment.value},
                               "marketHash": {"type": "string", "pattern": _HASH},
                               "marketState": {"enum": list(MARKET_STATES)},
                               "providerStatus": {"type": ["string", "null"]},
                               "bookState": {"enum": list(BOOK_STATES)},
                               "bookSource": {"enum": ["NONE", "BOUND_VIEW", "REST_RESPONSE"]},
                               "observedAt": {"type": "string", "format": "date-time"},
                               "orderability": {"const": "NOT_ASSESSED"}})),
            observe, SCHEMA_SCOPES["PUBLIC"])

    def _market_observation(market_hash):
        bound = None
        if book is not None:
            # When this instance was created for a particular bound book, use
            # that exact book only; never let a different ID trigger a REST fallback.
            if (market_hash.lower() == market.lower()
                    and (book.book.market, book.book.event, book.book.account) == (market, event, owner)):
                bound = lambda: book.book.view(now=book.clock_ms())
            else:
                return observe_toronto_market(reader, market_hash, book_permitted=False)
        return observe_toronto_market(reader, market_hash, book_permitted="MARKET_DATA_READ" in scopes,
                                      bound_book=bound)

    if wallet is not None:
        add(_contract("sm_sx_toronto_wallet_status",
                      "Read the locally bound proxy and Safe status without returning addresses or signing data.",
                      _object({}), _object({"proxyDeployed": {"type": ["boolean", "null"]},
                                            "safePresent": {"type": "boolean"},
                                            "threshold": {"type": ["integer", "null"]},
                                            "signerCount": {"type": ["integer", "null"]},
                                            "pendingState": {"enum": ["UNKNOWN", "NONE", "PRESENT"]}})),
            wallet, "sx_wallet")

    if book is not None:
        if type(book) is not BookBinding or book.account != account or "MARKET_DATA_READ" not in scopes:
            raise ValueError("SX_INVALID_BOOK_BINDING")
        # Freeze the native market identity at registration; mutation must not cross this scope.
        market, event, owner = book.book.market, book.book.event, book_owner_key(account)

        def view(market_hash):
            if (market_hash != market or (book.book.market, book.book.event, book.book.account)
                    != (market, event, owner)):
                raise ValueError("SX_BOOK_OUT_OF_SCOPE")
            try:
                status, state = book.book.view(now=book.clock_ms())
            except Exception:
                raise ValueError("SX_BOOK_UNAVAILABLE") from None
            return _book_response(status, state)

        add(_book_contract(), view, "sx_market_data")

    if singles is not None:
        if type(singles) is not SingleScenario or type(singles.binding) is not SingleBinding or (
                singles.binding.account != account or "ACCOUNT_READ" not in scopes):
            raise ValueError("SX_INVALID_FIXTURE_BINDING")
        # Copy host-provided evidence. No arbitrary order, receipt or operation from an RPC.
        scenario = deepcopy(singles)
        exact_integer = {"type": "string", "pattern": r"^-?[0-9]+$"}
        output = _object({"source": {"const": "FIXTURE"}, "authentic": {"const": "NOT_RUN"},
                          "state": {"type": "string"}, "locked_or_settled_delta": exact_integer,
                          "historical_settled_pnl_delta": exact_integer, "pnl_complete": {"type": "boolean"},
                          "discarded_dust": {"type": ["string", "null"], "pattern": r"^[0-9]+$"}})
        add(_contract(SINGLE, "Inspect a host-bound synthetic single-order scenario, never place or cancel.",
                      _object({}), output), scenario.inspect, "sx_single_fixture")

    registry = Registry(tools, dispatch, scopes=visible)
    return registry


def build_isolated_server(**binding):
    """Low-level STDIO-compatible server, not installed or enabled by a normal entrypoint."""
    registry = build_isolated_registry(**binding)
    server = sdk_compat.new_server("simmer-master-sx-toronto-read" if binding.get("read_source") == "TORONTO_HTTPS_GET"
                    else "simmer-master-sx-isolated")

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return registry.tools()

    @sdk_compat.register_call_tool(server, read_only=True)
    async def call_tool(name, arguments):
        if not registry.accepts(name, "inputSchema", arguments):
            raise ValueError("SX_UNAVAILABLE_OR_INVALID_INPUT")
        try:
            result = registry.dispatch[name](**arguments)
        except ValueError as exc:
            # A fixed allowlist, not the exception string furnished by a provider or callback.
            code = str(exc)
            if (name, code) in {(CONTEXT, "SX_CONTEXT_CURSOR_UNAVAILABLE"),
                                (CATALOG, "SX_MARKET_CURSOR_UNAVAILABLE")}:
                raise ValueError(code) from None
            if binding.get("read_source") == "TORONTO_HTTPS_GET" and code in {
                "SX_TRANSPORT_FAILED", "SX_PROVIDER_BAD_REQUEST", "SX_PROVIDER_UNAUTHENTICATED",
                "SX_PROVIDER_DENIED", "SX_PROVIDER_NOT_FOUND", "SX_PROVIDER_RATE_LIMIT",
                "SX_PROVIDER_UNAVAILABLE", "SX_PROVIDER_HTTP_ERROR", "SX_INVALID_RESPONSE",
            }:
                raise ValueError(code) from None
            raise ValueError("SX_READ_UNAVAILABLE") from None
        except Exception:
            raise ValueError("SX_READ_UNAVAILABLE") from None
        if not registry.accepts(name, "outputSchema", result):
            raise ValueError("SX_INVALID_OUTPUT")
        return result

    return server
