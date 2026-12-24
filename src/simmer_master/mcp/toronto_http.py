"""Dedicated Toronto read-only MCP resource for explicitly configured private ingress."""

from simmer_master.mcp import sdk_compat
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
import re
import threading
from time import time
from urllib.parse import unquote_plus, urlsplit

import anyio
from mcp import types
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response

from ..multiprovider.sx_mcp import (_read_contract, _tool_name, _wire, build_isolated_registry,
                                     CAPABILITIES, CATALOG as D1_CATALOG, CONTEXT, OBSERVE)
from ..multiprovider.ledger import Account
from ..multiprovider.sx_toronto_runtime import (
    _curl_get, _reject_secret_echo, _transport, load_read_env,
)
from ..multiprovider.sx_safe import TORONTO_CHAIN_ID
from ..multiprovider.sx_v3_contract import ROUTES
from ..multiprovider.sx_v3_read import ReadError, SXV3Read, TORONTO
from .oauth import HTTPSIntrospection, _numeric, bearer
from .registry import Registry
from .request_context import RateBucket
from .http_protocol import VERSIONS, validate_routing

HOST = "127.0.0.1"
PATH = "/mcp"
WELL_KNOWN = "/.well-known/oauth-protected-resource/mcp"
CATALOG = "toronto:catalog:read"
MARKET = "toronto:market:read"
MAX_BODY = 65_536

CATALOG_OPS = (
    "getSports", "getLeagues", "getActiveLeagues", "getActiveFixtures", "getFixtureStatus",
    "searchEvents", "getLiveScores", "getActiveMarkets", "findMarkets", "getPopularMarkets",
    "getPublicTradesV3", "getMetadataObv3",
)
MARKET_OPS = (
    "getMarketOrderbookSnapshotV3", "getEventOrderbookSnapshotV3", "getBestOddsV3", "getPublicOrdersV3",
)
# This is a fixed surface, not a filter over whatever a later runtime registers.
ACCOUNT_SLOT = "toronto-remote-market-read"
_HOSTNAME = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\Z")


def _https(url):
    if (type(url) is not str or len(url) > 1024
            or not re.fullmatch(r"https://[a-z0-9.:-]+(?:/[A-Za-z0-9._~/-]*)?", url)):
        raise ValueError("An exact HTTPS identity is required")
    parsed = urlsplit(url)
    if (not parsed.hostname or not _HOSTNAME.fullmatch(parsed.hostname)
            or parsed.netloc not in {parsed.hostname, f"{parsed.hostname}:{parsed.port}"}
            or parsed.port == 0 or any(part in (".", "..") for part in parsed.path.split("/"))):
        raise ValueError("An exact HTTPS identity is required")
    return parsed


@dataclass(frozen=True)
class TorontoOAuth:
    issuer: str
    resource: str
    subject: str = field(repr=False)
    introspect: object = field(repr=False)
    clock: object = field(default=time, repr=False)

    def __post_init__(self):
        _https(self.issuer)
        if (_https(self.resource).path != PATH or type(self.subject) is not str
                or not self.subject.strip() or not callable(self.introspect) or not callable(self.clock)):
            raise ValueError("An exact Toronto OAuth binding is required")

    async def verify(self, token):
        return await self._verify(token, CATALOG, MARKET)

    async def _claims(self, token):
        if token is None:
            return None
        try:
            with anyio.fail_after(2):
                info = await self.introspect(token)
            now = self.clock()
        except Exception:
            return None
        if type(info) is not dict:
            return None
        audience = info.get("aud")
        exp, nbf = info.get("exp"), info.get("nbf", now)
        if (info.get("active") is not True or info.get("iss") != self.issuer
                or not (audience == self.resource or type(audience) is list and audience == [self.resource])
                or info.get("sub") != self.subject
                or not (_numeric(now) and _numeric(exp) and _numeric(nbf) and nbf <= now < exp)):
            return None
        return info

    async def _verify(self, token, required, extra):
        info = await self._claims(token)
        if info is None:
            return 401, False
        scopes = info.get("scope")
        if type(scopes) is not str or required not in scopes.split(" "):
            return 403, False
        return 200, extra in scopes.split(" ")


def _server(public, market, *, source):
    include_market = market is not None
    reader = SXV3Read(TORONTO, public_transport=public, scoped_transport=market,
                      account=ACCOUNT_SLOT if include_market else None,
                      scopes={"MARKET_DATA_READ"} if include_market else ())
    tools, handlers = [], {}
    for operation in (*CATALOG_OPS, *(MARKET_OPS if include_market else ())):
        entry = ROUTES[operation]
        scoped = operation in MARKET_OPS
        if entry[1] != ("MARKET_DATA_READ" if scoped else "PUBLIC") or "userAddress" in entry[2]:
            raise ValueError("Unexpected Toronto remote read contract")
        tool = _read_contract(operation, entry, source)
        tools.append(tool)
        handlers[_tool_name(operation)] = operation, ACCOUNT_SLOT if scoped else None

    registry = Registry(tools, {name: reader.read for name in handlers})
    server = sdk_compat.new_server("simmer-master-sx-toronto-remote-read")

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        return registry.tools()

    @sdk_compat.register_call_tool(server, validate_input=False, read_only=True)
    async def call_tool(name, arguments):
        if not registry.accepts(name, "inputSchema", arguments):
            raise ValueError("SX_REMOTE_UNAVAILABLE_OR_INVALID_INPUT")
        operation, account = handlers[name]

        def execute():
            result = reader.read(operation, account=account, **arguments)
            return {"source": source, "reference_environment": "TORONTO",
                    "operation": operation, "data": _wire(result["data"])}

        try:
            data = await anyio.to_thread.run_sync(execute)
        except ReadError as exc:
            code = exc.code
            if code in {"PROVIDER_BAD_REQUEST", "PROVIDER_UNAUTHENTICATED", "PROVIDER_DENIED",
                        "PROVIDER_NOT_FOUND", "PROVIDER_RATE_LIMIT", "PROVIDER_UNAVAILABLE",
                        "PROVIDER_HTTP_ERROR", "INVALID_RESPONSE"}:
                raise ValueError("SX_" + code) from None
            raise ValueError("SX_REMOTE_READ_UNAVAILABLE") from None
        except Exception:
            raise ValueError("SX_REMOTE_READ_UNAVAILABLE") from None
        if not registry.accepts(name, "outputSchema", data):
            raise ValueError("SX_REMOTE_INVALID_OUTPUT")
        return data

    delegate = sdk_compat.call_tool_delegate(server)

    async def dispatch(ctx, params):
        # The stock SDK logs unknown tool names. Do not send untrusted names
        # through that branch; the denial is fixed and is scoped to this server.
        if params.name not in handlers:
            return types.CallToolResult(isError=True, content=[
                types.TextContent(type="text", text="SX_REMOTE_UNAVAILABLE_OR_INVALID_INPUT"),
            ])
        return await delegate(ctx, params)

    sdk_compat.set_call_tool_delegate(server, dispatch)
    return server


def _discovery_server(public, market, *, source):
    """Opt-in reuse of reviewed D1 GET helpers on exactly the #144 surface."""
    ops=frozenset((*CATALOG_OPS, *(MARKET_OPS if market is not None else ())))
    for operation in ops:
        entry=ROUTES[operation]
        if entry[1] != ("MARKET_DATA_READ" if operation in MARKET_OPS else "PUBLIC") or "userAddress" in entry[2]:
            raise ValueError("Unexpected Toronto remote read contract")
    # This slot is not a real account identifier. No ACCOUNT_READ or wallet
    # binding, user-address query, simulated execution, or order tool is present.
    account=None if market is None else Account(TORONTO,ACCOUNT_SLOT,ACCOUNT_SLOT,"USDC")
    registry=build_isolated_registry(
        profile=TORONTO,public_transport=public,account=account,scoped_transport=market,
        scopes=frozenset() if market is None else frozenset({"MARKET_DATA_READ"}),
        read_source="TORONTO_HTTPS_GET" if source=="TORONTO_HTTPS_GET" else "ISOLATED_BACKEND",
        discovery=True,allowed_reads=ops)
    expected={_tool_name(op) for op in ops}|{CAPABILITIES,D1_CATALOG,CONTEXT,OBSERVE}
    if set(registry.dispatch)!=expected: raise ValueError("Unexpected remote discovery surface")
    server=sdk_compat.new_server("simmer-master-sx-toronto-remote-discovery-read")

    @sdk_compat.register_list_tools(server)
    async def tools(): return registry.tools()

    @sdk_compat.register_call_tool(server, validate_input=False, read_only=True)
    async def call(name,args):
        if not registry.accepts(name,"inputSchema",args):
            raise ValueError("SX_REMOTE_UNAVAILABLE_OR_INVALID_INPUT")
        try:
            result=await anyio.to_thread.run_sync(lambda:registry.dispatch[name](**args))
        except ValueError as exc:
            code=str(exc)
            if code in {"SX_PROVIDER_BAD_REQUEST","SX_PROVIDER_UNAUTHENTICATED","SX_PROVIDER_DENIED",
                       "SX_PROVIDER_NOT_FOUND","SX_PROVIDER_RATE_LIMIT","SX_PROVIDER_UNAVAILABLE",
                       "SX_PROVIDER_HTTP_ERROR","SX_INVALID_RESPONSE","SX_CONTEXT_CURSOR_UNAVAILABLE",
                       "SX_MARKET_CURSOR_UNAVAILABLE"}:
                raise ValueError(code) from None
            raise ValueError("SX_REMOTE_READ_UNAVAILABLE") from None
        except Exception:
            raise ValueError("SX_REMOTE_READ_UNAVAILABLE") from None
        if not registry.accepts(name,"outputSchema",result):
            raise ValueError("SX_REMOTE_INVALID_OUTPUT")
        return result

    delegate=sdk_compat.call_tool_delegate(server)
    async def dispatch(ctx, params):
        if params.name not in registry.dispatch:
            return types.CallToolResult(isError=True,content=[
                types.TextContent(type="text",text="SX_REMOTE_UNAVAILABLE_OR_INVALID_INPUT")])
        return await delegate(ctx, params)
    sdk_compat.set_call_tool_delegate(server, dispatch)
    return server


def _app(*, port, oauth, public, market, source, discovery=False):
    if type(oauth) is not TorontoOAuth or type(port) is not int or not 1 <= port <= 65535 or type(discovery) is not bool:
        raise ValueError("Explicit loopback listener and Toronto OAuth required")
    factory=_discovery_server if discovery else _server
    return _protected_app(port=port, oauth=oauth, path=PATH, well_known=WELL_KNOWN,
                          required_scope=CATALOG, extra_scope=MARKET,
                          basic=factory(public, None, source=source),
                          extended=None if market is None else factory(public, market, source=source),
                          private_serial=True)


def _protected_app(*, port, oauth, path, well_known, required_scope, extra_scope, basic, extended, private_serial=False,
                   scope_servers=None, supported_scopes=None):
    """Shared stateless boundary; route, scopes and servers come from trusted assembly."""
    if type(port) is not int or not 1 <= port <= 65535 or urlsplit(oauth.resource).path != path:
        raise ValueError("Explicit loopback listener and resource required")
    host = f"{HOST}:{port}"
    origin = "https://" + urlsplit(oauth.resource).netloc
    metadata = origin + well_known
    limiter = anyio.CapacityLimiter(8)
    # Private account requests serialize before token verification, not after.
    serial = anyio.Lock() if private_serial else None
    preauth, authorized = RateBucket(48, 120), RateBucket(24, 60)

    def manager(server):
        return StreamableHTTPSessionManager(
            server, json_response=True, stateless=True,
            max_request_body_size=MAX_BODY, security_settings=TransportSecuritySettings(
                allowed_hosts=[host], allowed_origins=[origin]),
        )

    if scope_servers is None:
        catalog_manager = manager(basic)
        market_manager = manager(extended) if extended is not None else catalog_manager
        managers = {False: catalog_manager, True: market_manager}
        scopes = [required_scope] + ([extra_scope] if extended is not None else [])
    else:
        if basic is not None or extended is not None or not scope_servers or not supported_scopes:
            raise ValueError("Invalid unified assembly")
        managers = {key: manager(server) for key, server in scope_servers.items()}
        scopes = list(supported_scopes)

    @asynccontextmanager
    async def lifespan(app):
        async with AsyncExitStack() as stack:
            for m in dict.fromkeys(managers.values()):
                await stack.enter_async_context(m.run())
            yield

    lifecycle = Starlette(lifespan=lifespan)

    async def app(scope, receive, send):
        if scope["type"] == "lifespan":
            await lifecycle(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        pairs = scope.get("headers", ())
        get = lambda key: [v for k, v in pairs if k == key]

        async def no_store(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", ()) if k != b"cache-control"]
                message = dict(message, headers=[*headers, (b"cache-control", b"no-store")])
            await send(message)

        async def respond(status, headers=None):
            await Response(status_code=status, headers=headers)(scope, receive, no_store)

        peer = scope.get("client")
        if (not peer or peer[0] != HOST or scope.get("scheme") != "http"
                or get(b"host") != [host.encode()]
                or get(b"origin") not in ([], [origin.encode()])):
            await respond(403)
            return
        method, request_path = scope["method"], scope["path"]
        if scope.get("query_string") or get(b"cookie"):
            await respond(400)
            return
        if scope.get("raw_path") != request_path.encode():
            await respond(404)
            return
        if request_path == well_known and method == "GET":
            await JSONResponse({
                "resource": oauth.resource, "authorization_servers": [oauth.issuer],
                "scopes_supported": scopes,
                "bearer_methods_supported": ["header"],
            })(scope, receive, no_store)
            return
        if request_path != path:
            await respond(404)
            return
        if (retry := preauth.retry_after()) is not None:
            await respond(429, {"Retry-After": str(retry)})
            return
        try:
            limiter.acquire_nowait()
        except anyio.WouldBlock:
            await respond(429, {"Retry-After": "1"})
            return
        locked = False
        try:
            auth = get(b"authorization")
            token = bearer(auth[0]) if len(auth) == 1 else None
            versions = get(b"mcp-protocol-version")
            if get(b"mcp-session-id") or (versions and (len(versions) != 1 or versions[0] not in VERSIONS)):
                await respond(400)
                return
            # Bound and read a POST before introspecting, so slow uploads cannot
            # spend the lifetime of a successfully verified grant.
            body = bytearray()
            if token is not None and method == "POST":
                with anyio.move_on_after(5) as deadline:
                    while True:
                        frame = await receive()
                        if frame["type"] != "http.request":
                            return
                        body.extend(frame.get("body", b""))
                        if len(body) > MAX_BODY:
                            await respond(413)
                            return
                        if not frame.get("more_body", False):
                            break
                if deadline.cancel_called:
                    await respond(408)
                    return
            if serial is not None:
                await serial.acquire()
                locked = True
            status, market_scope = await oauth.verify(token)
            if status != 200:
                challenge = f'Bearer resource_metadata="{metadata}", scope="{required_scope}"'
                if status == 403:
                    challenge += ', error="insufficient_scope"'
                await respond(status, {"WWW-Authenticate": challenge})
                return
            if private_serial and token is not None and method == "POST":
                # Header stripping alone does not stop a caller accidentally
                # copying its bearer into an accepted query/cursor string.
                try:
                    _reject_secret_echo(bytes(body), token.decode("ascii"))
                except (ValueError, UnicodeError, RecursionError):
                    await respond(400)
                    return
            if method != "POST":
                await respond(405, {"Allow": "POST"})
                return
            try:
                validate_routing(pairs, body)
            except ValueError:
                await respond(400)
                return
            if (retry := authorized.retry_after()) is not None:
                await respond(429, {"Retry-After": str(retry)})
                return
            delivered = False

            async def replay():
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            # Only SDK protocol headers pass inward; OAuth, cookies and forwarded
            # headers are never passed to a tool or to the provider.
            allowed = {b"accept", b"content-type", b"host", b"origin", b"mcp-protocol-version", b"mcp-method", b"mcp-name"}
            clean = dict(scope, headers=[(k, v) for k, v in pairs if k in allowed])
            selected = managers.get(market_scope)
            if selected is None:
                await respond(403)
                return
            await selected.handle_request(clean, replay, no_store)
        finally:
            if locked:
                serial.release()
            limiter.release()

    return app


def application(*, port, issuer, resource, subject, introspection_url,
                introspection_client_id, introspection_client_secret, read_env=None, discovery=False):
    """Trusted assembly only. Does not listen, deploy ingress, or enrol OAuth clients."""
    oauth = TorontoOAuth(issuer, resource, subject, HTTPSIntrospection(
        introspection_url, introspection_client_id, introspection_client_secret))
    _https(introspection_url)
    key = None if read_env is None else load_read_env(read_env).key
    gate = [threading.Lock(), 0.0, 0.0]

    def guarded_request(url, credential):
        # The SX credential is never a URL parameter, even if a caller happened
        # to supply that literal as part of a search or pagination value.
        if key is not None and key in unquote_plus(url):
            raise ReadError("TORONTO_QUERY_DENIED")
        result = _curl_get(url, credential)
        if key is not None and result[0] == 200:
            _reject_secret_echo(result[1], key)
        return result

    public = _transport(frozenset(ROUTES[op][0] for op in CATALOG_OPS), gate, guarded_request)
    market = None if key is None else _transport(
        frozenset(ROUTES[op][0] for op in MARKET_OPS), gate, guarded_request, key)

    # Check Toronto chain on the first authorized read, not during startup or
    # discovery. Hold a lock so simultaneous first reads cannot skip validation.
    pin_lock = threading.Lock()
    pinned = False

    def checked(transport):
        def read(url, pairs):
            nonlocal pinned
            with pin_lock:
                if not pinned:
                    metadata = SXV3Read(TORONTO, public_transport=public).read("getMetadataObv3")["data"]
                    domain = metadata.get("domain")
                    if (type(metadata.get("chainId")) is not int or metadata["chainId"] != TORONTO_CHAIN_ID
                            or type(domain) is not dict or type(domain.get("chainId")) is not int
                            or domain["chainId"] != TORONTO_CHAIN_ID):
                        raise ReadError("TORONTO_CHAIN_MISMATCH")
                    pinned = True
            return transport(url, pairs)
        return read

    return _app(port=port, oauth=oauth, public=checked(public),
                market=None if market is None else checked(market), source="TORONTO_HTTPS_GET", discovery=discovery)
