"""PR03 pinned SDK parity: source fixtures and an explicitly guarded SDK read."""
from __future__ import annotations

import ast
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import io
import json
from pathlib import Path
import tarfile
from types import MappingProxyType, SimpleNamespace
from typing import Optional

SDK_VERSION = "0.27.3"
SDIST_SHA256 = "28890f7244afed4444f98fe05822924d00483b0d1a91591953334305bbaefdf0"
SDIST_SOURCE = f"simmer_sdk-{SDK_VERSION}/simmer_sdk/client.py"
ORIGIN = "https://api.simmer.markets"
MAX_ARCHIVE_BYTES = 2 * 1024 * 1024
MAX_SOURCE_BYTES = 1024 * 1024
_FIXTURE_KEY = "local-parity-fixture-only"
_ALLOWED_PARAMS = frozenset({"since"})


class SDKGuardError(ValueError):
    """Unverified capability, source drift, or write/mode/egress denial."""


@dataclass(frozen=True)
class SDKSource:
    module: ast.Module
    digest: str
    client_digest: str


def load_pinned_sdk_source(sdist: Path) -> SDKSource:
    """Verify the release bytes, then read one exact archive member, never extract."""
    with Path(sdist).open("rb") as f:
        blob = f.read(MAX_ARCHIVE_BYTES + 1)
    digest = hashlib.sha256(blob).hexdigest()
    if len(blob) > MAX_ARCHIVE_BYTES or digest != SDIST_SHA256:
        raise SDKGuardError("SDK release archive does not match the pinned SHA-256.")
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as archive:
        members = [x for x in archive if x.name == SDIST_SOURCE]
        if len(members) != 1 or not members[0].isfile() or members[0].size > MAX_SOURCE_BYTES:
            raise SDKGuardError("Expected one regular pinned SDK source member.")
        member = archive.extractfile(members[0])
        if member is None:
            raise SDKGuardError("Pinned SDK source member is unreadable.")
        source = member.read(MAX_SOURCE_BYTES + 1)
    if len(source) > MAX_SOURCE_BYTES:
        raise SDKGuardError("Pinned SDK source exceeds size budget.")
    return SDKSource(ast.parse(source, filename=SDIST_SOURCE), digest, hashlib.sha256(source).hexdigest())


def _members(source: SDKSource) -> dict[str, ast.FunctionDef]:
    classes = [n for n in source.module.body if isinstance(n, ast.ClassDef) and n.name == "SimmerClient"]
    if len(classes) != 1:
        raise SDKGuardError("Expected one pinned SDK client class.")
    return {n.name: n for n in classes[0].body if isinstance(n, ast.FunctionDef)}


def verify_pinned_contract(sdist: Path) -> dict[str, object]:
    """Fail closed on unexpected upstream constructor or briefing wiring."""
    source = load_pinned_sdk_source(sdist)
    methods = _members(source)
    if not {"__init__", "readonly", "get_briefing", "import_market"} <= set(methods):
        raise SDKGuardError("Pinned SDK capability members are unavailable.")
    snippets = {name: ast.unparse(methods[name]) for name in (
        "__init__", "readonly", "get_briefing", "import_market"
    )}
    required = {
        "__init__": (
            "not self._readonly and process_risk_alerts and self.live",
            "if venue != 'sim':",
        ),
        "readonly": ("kwargs['_readonly'] = True", "kwargs.setdefault('live', True)"),
        "get_briefing": (
            "self._request('GET', '/api/sdk/briefing', params=params)",
            "if process_risk_alerts and triggered:",
        ),
        "import_market": ("self._request('POST', '/api/sdk/markets/import'",),
    }
    for method, strings in required.items():
        if not all(s in snippets[method] for s in strings):
            raise SDKGuardError("SDK wiring differs from documented PR03 assumptions.")
    return {
        "sdk_version": SDK_VERSION, "sdist_sha256": source.digest,
        "constructor_full_sdk": "NOT_RUN",
        "credentialed_provider_sdk": "BLOCKED_AUTHORIZATION",
        "standalone_sdk_readonly_is_mutation_fence": False,
        "upstream_sdk_method": "SimmerClient.get_briefing",
        "rest_path": "GET /api/sdk/briefing", "new_mcp_tools": 0,
    }


def _unavailable(_: str) -> str:
    raise SDKGuardError("Ambient SDK environment reads are denied.")


def _no_logs(*args, **kwargs) -> None:
    pass


def _imports_exact(name: str, *args, **kwargs):
    if name != "json":
        raise SDKGuardError("SDK fixture module import is not allowlisted.")
    return json


def _compile_fixture_methods(sdist: Path):
    # Reopen by hash on every construction: never execute caller-supplied AST.
    source = load_pinned_sdk_source(sdist)
    nodes = _members(source)
    extracted = []
    for name in ("readonly", "get_briefing"):
        if name not in nodes:
            raise SDKGuardError("Pinned SDK method not found.")
        method = deepcopy(nodes[name])
        method.decorator_list = []
        extracted.append(method)
    namespace = {
        "__builtins__": {
            "__import__": _imports_exact, "str": str, "dict": dict,
            "RuntimeError": RuntimeError, "print": _no_logs,
        },
        "Optional": Optional,
        "os": SimpleNamespace(environ=SimpleNamespace(get=_unavailable)),
        "logger": SimpleNamespace(info=_no_logs),
    }
    exec(compile(ast.Module(extracted, type_ignores=[]), SDIST_SOURCE, "exec"), namespace)
    return namespace["readonly"], namespace["get_briefing"]


class OfflineSdkReadGuard:
    """Exercise exact pinned wrapper/read methods with a fixed, in-memory fixture."""

    def __init__(self, sdist: Path, fixture: dict):
        if type(fixture) is not dict:
            raise SDKGuardError("Briefing fixture must be an object.")
        self._fixture = deepcopy(fixture)
        self._calls: list[tuple[str, str, dict]] = []
        readonly, self._get_briefing = _compile_fixture_methods(sdist)

        def shim_constructor(**kwargs):
            expected = {
                "api_key": _FIXTURE_KEY, "base_url": ORIGIN, "venue": "sim",
                "_ignore_env_wallets": True, "_readonly": True, "live": True,
                "process_risk_alerts": False,
            }
            if kwargs != expected:
                raise SDKGuardError("Read-only SDK constructor guard was not preserved.")
            return SimpleNamespace(
                _request=self._dispatch, _readonly=True, live=True,
                _live_explicit=False, _private_key=None, _ows_wallet=None,
                _skill_slug=None, _skill_version=None,
                _process_risk_alerts=self._deny_risk,
            )

        self._client = readonly(
            shim_constructor, api_key=_FIXTURE_KEY, base_url=ORIGIN, venue="sim",
            _ignore_env_wallets=True, process_risk_alerts=False,
        )

    @staticmethod
    def _deny_risk(*args, **kwargs):
        raise SDKGuardError("Processing risk exits is denied.")

    def _dispatch(self, method: str, path: str, *, params: dict | None = None, **kwargs) -> dict:
        if (
            method != "GET" or path != "/api/sdk/briefing" or kwargs
            or (params is not None and type(params) is not dict)
            or not set(params or ()) <= _ALLOWED_PARAMS
        ):
            raise SDKGuardError("SDK parity lane denied method, route or query before transport.")
        from simmer_master.provider_http import _timestamp
        query = deepcopy(params or {})
        if "since" in query:
            try:
                _timestamp(query["since"])
            except ValueError:
                raise SDKGuardError("Invalid briefing timestamp.") from None
        self._calls.append((method, path, query))
        return deepcopy(self._fixture)

    @property
    def calls(self) -> tuple:
        return tuple((method, path, MappingProxyType(dict(query))) for method, path, query in self._calls)

    def briefing(self, *, since: str | None = None) -> dict:
        if since is not None:
            from simmer_master.provider_http import _timestamp
            try:
                _timestamp(since)
            except ValueError:
                raise SDKGuardError("Invalid briefing timestamp.") from None
        return self._get_briefing(
            self._client, since=since, process_risk_alerts=False, skill_versions={},
        )


def _installed_client(sdist: Path):
    """Ensure the installed SDK client is the exact hash-verified source."""
    from importlib.metadata import PackageNotFoundError, distribution

    source = load_pinned_sdk_source(sdist)
    try:
        dist = distribution("simmer-sdk")
    except PackageNotFoundError:
        raise SDKGuardError("Pinned SDK package is not installed.") from None
    if dist.version != SDK_VERSION:
        raise SDKGuardError("Installed SDK version differs from the pin.")
    expected = Path(dist.locate_file("simmer_sdk/client.py")).resolve()
    # Read a bounded number of bytes and compare to the pinned release.
    try:
        with expected.open("rb") as f:
            installed = f.read(MAX_SOURCE_BYTES + 1)
    except OSError:
        raise SDKGuardError("Pinned SDK client is unreadable.") from None
    if len(installed) > MAX_SOURCE_BYTES or hashlib.sha256(installed).hexdigest() != source.client_digest:
        raise SDKGuardError("Installed SDK client differs from the pin.")
    from importlib.util import find_spec
    spec = find_spec("simmer_sdk")
    if not spec or not spec.origin or Path(spec.origin).resolve().parent != expected.parent:
        raise SDKGuardError("Pinned SDK package is shadowed.")
    from simmer_sdk import client
    if Path(client.__file__).resolve() != expected:
        raise SDKGuardError("Loaded SDK client differs from the pinned path.")
    return client.SimmerClient


class GuardedSdkBriefing:
    """One explicit SDK read with PR02 identity, egress and output policy.

    Only the internal briefing capability is exposed, not the SDK client or
    the provider response. The SDK never receives actual provider credentials.
    """

    def __init__(self, sdist: Path, reads):
        from simmer_master.rest_reads import SimmerRestReads
        if not isinstance(reads, SimmerRestReads):
            raise SDKGuardError("The PR02 read transport is required.")
        upstream = _installed_client(sdist)
        self._reads = reads
        dispatch = self._dispatch

        class Guarded(upstream):
            def _request(self, method, path, *, params=None, **kwargs):
                return dispatch(method, path, params, kwargs)

            def _process_risk_alerts(self, *args, **kwargs):
                raise SDKGuardError("SDK risk execution is forbidden.")

            def _verify_skill_integrity(self, *args, **kwargs):
                # No caller-skill lookup or provider check in this lane.
                return None

        client = Guarded.readonly(
            api_key=_FIXTURE_KEY, base_url=ORIGIN, venue="sim",
            _ignore_env_wallets=True, process_risk_alerts=False, live=True,
        )
        client._session.close()
        client._session = None  # SDK transport is never used; fail closed.
        client._skill_slug = client._skill_version = None
        if not client._readonly or client.venue != "sim" or client._private_key or client._ows_wallet:
            raise SDKGuardError("SDK constructor violated the read-only boundary.")
        self.__client = client

    def _dispatch(self, method, path, params, overrides):
        from simmer_master.provider_http import _json_object, _timestamp
        if method != "GET" or path != "/api/sdk/briefing" or overrides or type(params) is not dict:
            raise SDKGuardError("SDK read outside the configured method or route.")
        if not params.keys() <= _ALLOWED_PARAMS:
            raise SDKGuardError("SDK read outside the configured query.")
        query = dict(params)
        if "since" in query:
            _timestamp(query["since"])
        payload = _json_object(self._reads._get(path, query))
        # Upstream skill-update messages can print externally supplied strings.
        # They are not projected in the PR02 contract and cannot reach STDIO.
        return {key: value for key, value in payload.items() if key != "skill_updates"}

    def briefing(self, *, since: str | None = None) -> dict:
        from simmer_master.rest_reads import ProviderError, _briefing_projection, _timestamp
        if since is not None:
            try:
                _timestamp(since)
            except ValueError:
                raise ProviderError("VALIDATION_ERROR", "Invalid briefing timestamp.") from None
        self._reads._require_briefing_scope()
        return _briefing_projection(self.__client.get_briefing(
            since=since, process_risk_alerts=False, skill_versions={},
        ))


def _route_plan(path, query):
    """Map supported operations without surrendering the caller's wire query."""
    import re
    from decimal import Decimal
    if not query:
        name = {"/api/sdk/user/settings": "get_settings", "/api/sdk/webhooks": "list_webhooks"}.get(path)
        if name:
            return name, {}
        match = re.fullmatch(r"/api/sdk/markets/([A-Za-z0-9_-]{1,128})", path)
        if match and match[1] not in {"check", "opportunities", "importable", "import", "order", "orders", "trade"}:
            return "get_market_by_id", {"market_id": match[1]}
    if path == "/api/sdk/markets" and {"status", "limit", "venue", "offset"} <= query.keys() <= {
        "status", "limit", "venue", "offset", "q", "tags", "sort", "tradeable_only",
    } and query["venue"] == "sim" and query.get("tradeable_only") in (None, "false"):
        kwargs = {key: value for key, value in query.items() if key not in {"offset", "tradeable_only"}}
        kwargs["limit"] = int(kwargs["limit"])
        if "tradeable_only" in query:
            kwargs["tradeable_only"] = False
        return "get_markets", kwargs
    history = re.fullmatch(r"/api/sdk/markets/([A-Za-z0-9_-]{1,128})/history", path)
    if history and query.keys() <= {"hours", "interval"}:
        return "get_price_history", {"market_id": history[1]}
    if path == "/api/sdk/positions" and query == {"venue": "sim", "status": "active"}:
        return "get_positions", {"venue": "sim"}
    if path == "/api/sdk/trades" and {"venue", "agent_id", "limit", "offset"} <= query.keys() <= {
        "venue", "agent_id", "limit", "offset", "market_id", "since", "until",
    } and query["venue"] == "sim" and ("since" in query) == ("until" in query):
        # The SDK has no agent_id parameter. The already validated REST
        # transport retains the exact pinned agent filter on the actual wire.
        kwargs = {key: value for key, value in query.items() if key != "agent_id"}
        kwargs.update(limit=int(kwargs["limit"]), offset=int(kwargs["offset"]))
        return "get_trades", kwargs
    if path == "/api/sdk/portfolio" and query == {"venue": "sim"}:
        return "get_portfolio", {"venue": "sim"}
    if path == "/api/sdk/alerts" and query.keys() == {"include_triggered"} and query["include_triggered"] in ("true", "false"):
        return "get_alerts", {"include_triggered": query["include_triggered"] == "true"}
    if path == "/api/sdk/alerts/triggered" and query.keys() == {"hours"}:
        return "get_triggered_alerts", {"hours": int(query["hours"])}
    if path == "/api/sdk/markets/check" and len(query) == 1 and query.keys() <= {"url", "condition_id", "ticker"}:
        return "check_market_exists", dict(query)
    if path == "/api/sdk/fast-markets" and "limit" in query and query.keys() <= {
        "limit", "asset", "window", "sort", "market_status", "venue",
    }:
        # The pinned SDK method has no venue argument. Keep the existing,
        # validated REST selector in the one host-controlled sender.
        kwargs = {key: value for key, value in query.items() if key != "venue"}
        kwargs["limit"] = int(kwargs["limit"])
        return "get_fast_markets", kwargs
    if path == "/api/sdk/markets/importable" and {"min_volume", "limit"} <= query.keys() <= {
        "min_volume", "limit", "category", "venue", "q",
    }:
        return "list_importable_markets", {**query, "limit": int(query["limit"]),
                                           "min_volume": Decimal(query["min_volume"])}
    return None


class GuardedSdkRouteReads:
    """Optional SDK-backed dispatch, after the existing project read policy.

    Only allowlisted pinned methods run on a sessionless receiver. No SDK
    constructor, ambient wallet or account credentials. The normal project
    projection consumes the exact response, never the SDK's lossy defaults.
    """

    def __init__(self, sdist: Path):
        self._upstream = _installed_client(sdist)

    def read(self, path, query, send):
        from decimal import Decimal
        from simmer_master.provider_http import _json_object, _status_error
        try:
            plan = _route_plan(path, query)
        except (ValueError, ArithmeticError):
            raise SDKGuardError("Cannot map validated query to the pinned SDK.") from None
        if plan is None:
            # This route/parameter set remains an explicit REST-only shape,
            # not a fallback after SDK rejection or failure.
            return send()
        method_name, kwargs = plan
        # The pinned SDK owns the history method/path, but cannot express
        # hours/interval. The already-authorized sender keeps those exact REST
        # filters; the SDK itself must emit no query for this operation.
        if method_name == "get_price_history":
            sdk_query = {}
        elif method_name == "get_markets":
            # Pagination is REST-only in this SDK. Preserve the authorized
            # offset on the actual wire, not on the native SDK invocation.
            sdk_query = {key: value for key, value in query.items() if key != "offset"}
        elif method_name == "get_fast_markets":
            sdk_query = {key: value for key, value in query.items() if key != "venue"}
        elif method_name == "get_positions":
            # The SDK takes venue but has no status argument; preserve that
            # filter on the pre-authorized REST request.
            sdk_query = {"venue": "sim"}
        elif method_name == "get_trades":
            sdk_query = {key: value for key, value in query.items() if key != "agent_id"}
        else:
            sdk_query = query
        attempted = False
        observed = None

        def request(method, uri, *, params=None, **extra):
            nonlocal observed, attempted
            if (attempted or method != "GET" or uri != path or extra
                    or params is not None and type(params) is not dict):
                raise SDKGuardError("Pinned SDK did not preserve the exact single GET.")
            values = {}
            for key, value in (params or {}).items():
                if type(value) is bool:
                    values[key] = "true" if value else "false"
                elif type(value) is Decimal:
                    values[key] = format(value, "f")
                elif type(value) in {int, str}:
                    values[key] = str(value)
                else:
                    raise SDKGuardError("Pinned SDK emitted an unsupported parameter.")
            if values != sdk_query:
                raise SDKGuardError("Pinned SDK changed the authorized query.")
            attempted = True
            response = send()
            if response.status != 200:
                raise _status_error(response)
            decoded = _json_object(response)
            observed = response
            if method_name in {"get_markets", "get_fast_markets"} and type(decoded.get("markets")) is not list:
                # The original response still reaches catalogue validation, so
                # malformed lists retain the application's existing error code.
                return {**decoded, "markets": []}
            if method_name == "get_trades" and type(decoded.get("trades")) is not list:
                # The SDK iterates this value. Preserve malformed originals
                # for the existing portfolio projection to reject consistently.
                return {"trades": []}
            if method_name == "get_positions":
                # SDK position hydration also maintains a real-venue holder
                # cache. Provide only SIM identifiers to the sessionless
                # receiver, not provider fields related to signing or wallets.
                # The actual portfolio projection uses the unmodified response.
                rows = decoded.get("positions")
                return {"positions": [
                    {"market_id": row["market_id"], "venue": "sim"}
                    for row in rows
                    if type(row) is dict and row.get("venue") == "sim"
                    and type(row.get("market_id")) is str
                ] if type(rows) is list else []}
            return decoded

        receiver = SimpleNamespace(_request=request, _parse_market=self._upstream._parse_market)
        if method_name == "get_markets":
            # Hydrating real-venue SDK signing metadata is not part of this
            # SIM catalogue read. Keep raw rows for the existing projection.
            receiver._parse_market = lambda row: row
            receiver._list_response = self._upstream._list_response
        elif method_name == "get_fast_markets":
            # The facade consumes the original scoped response. Do not
            # hydrate SDK defaults, signing metadata or a native Market.
            receiver._parse_market = lambda row: row
        elif method_name == "get_positions":
            from types import MethodType
            # SDK live=True selects API reads rather than its in-memory
            # portfolio. There is no session, key, signer or write method here.
            receiver.live = True
            receiver._get_api_positions = MethodType(self._upstream._get_api_positions, receiver)
            receiver._list_response = self._upstream._list_response
        try:
            getattr(self._upstream, method_name)(receiver, **kwargs)
        except (KeyError, TypeError, ArithmeticError, AttributeError):
            raise SDKGuardError("Pinned SDK could not read the supported response.") from None
        if observed is None:
            raise SDKGuardError("Pinned SDK did not produce an exact scoped response.")
        return observed
