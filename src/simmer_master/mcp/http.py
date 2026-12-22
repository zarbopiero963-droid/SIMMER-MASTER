"""Loopback-only MCP Streamable HTTP, JSON response mode, no server-side sessions."""

from simmer_master.mcp import sdk_compat
import argparse
from contextlib import asynccontextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import anyio
from mcp import types
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
import uvicorn

from .request_context import RateBucket, admit, http_request_id
from .http_protocol import VERSIONS, validate_routing
from .strategy_grant import StrategyGrantReports
from .oauth import (HEALTH_ONLY, HTTP_EXPLICIT_READ_TOOLS, HTTP_PUBLIC_CATALOG_TOOLS, HTTP_PUBLIC_SKILL_TOOLS,
                    HTTP_READ_TOOLS, LocalGrant, OAuthGrant, SCOPE, bearer)
from ..catalog import CatalogReads
from ..replay.tools import ReplayTools
from ..financial_policy import require_sim_process
from ..mcp_stdio import EvidenceStore, build_server
from ..risk.policy import RiskRefusal
from ..rest_reads import HttpResponse, ProviderError, SimmerRestReads

HOST = "127.0.0.1"
PATH = "/mcp"
WELL_KNOWN = "/.well-known/oauth-protected-resource/mcp"
MAX_BODY = 65_536
LOCAL_QUOTA_TOOL = "sm_agent_status"
LOCAL_QUOTA_SCOPE = frozenset({LOCAL_QUOTA_TOOL})
LOCAL_QUOTA_PROTOCOL = frozenset({"initialize", "notifications/initialized", "ping", "tools/list"})


def _fixture(method, url, headers, timeout):
    if method == "GET" and url == "https://api.simmer.markets/api/sdk/health":
        return HttpResponse(200, {"content-type": "application/json"}, b'{"ok":true}')
    raise ProviderError("BLOCKED_AUTHORIZATION", "Only the isolated local health fixture is available")


def external_origin(resource):
    """Deployment configuration only. Never derive an audience from request headers."""
    if type(resource) is not str or len(resource) > 512 or not resource.isascii():
        raise ValueError("Invalid canonical HTTPS MCP resource")
    url = urlsplit(resource)
    if (url.scheme != "https" or not url.hostname or url.username or url.password or
            url.netloc != url.hostname or "." not in url.hostname or
            not all(part and part[0] != "-" and part[-1] != "-" and
                    all(ch.isalnum() or ch == "-" for ch in part)
                    for part in url.hostname.split(".")) or resource != f"https://{url.hostname}{PATH}"):
        raise ValueError("Invalid canonical HTTPS MCP resource")
    return "https://" + url.hostname


def _unique_json_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def _quota_operation(body, *, modern=False):
    """Reject ambiguous/batch envelopes before exposing them to the MCP layer."""
    value = json.loads(body.decode("utf-8"), object_pairs_hook=_unique_json_fields)
    if type(value) is not dict or value.get("jsonrpc") != "2.0" or type(value.get("method")) is not str:
        raise ValueError("Expected one MCP message")
    method = value["method"]
    if method in LOCAL_QUOTA_PROTOCOL or (modern and method == "server/discover"):
        return False
    if method != "tools/call":
        raise PermissionError("MCP method outside this profile")
    params = value.get("params")
    if type(params) is not dict or params.get("name") != LOCAL_QUOTA_TOOL:
        raise PermissionError("MCP tool outside this profile")
    return True


STRATEGY_FIXTURE_TOOL = "sm_local_fixture_strategy_report"


def _strategy_fixture_server(scope):
    server = sdk_compat.new_server("simmer-private-strategy-fixture", version="0.1.0")

    @sdk_compat.register_list_tools(server)
    async def list_tools():
        if scope.get() is None:
            return []
        return [types.Tool(name=STRATEGY_FIXTURE_TOOL,
                           description="Read the local fixture strategies assigned to this authorization.",
                           inputSchema={"type": "object", "properties": {}, "additionalProperties": False},
                           annotations=types.ToolAnnotations(readOnlyHint=True, openWorldHint=False))]

    @sdk_compat.register_call_tool(server, validate_input=False)
    async def call_tool(name, arguments):
        operation = scope.get()
        result = None
        if name == STRATEGY_FIXTURE_TOOL and arguments == {} and operation is not None:
            try:
                result = await operation()
            except Exception:
                # The tool must not relay internal database, grant or identity data on failure.
                pass
        denied = result is None
        if denied:
            result = {"error": {"code": "BLOCKED_AUTHORIZATION",
                                "message": "Strategy fixture report not authorized"}}
        return types.CallToolResult(isError=denied, structuredContent=result,
            content=[types.TextContent(type="text", text=json.dumps(result, sort_keys=True))])

    return server


def application(*, port: int, grant, reads=None, evidence=None, canonical_https_resource=None,
                private_limits=(36, 120, 24, 60), direct_loopback_tls=False, strategy_reports=None):
    if type(private_limits) is not tuple or len(private_limits) != 4:
        raise ValueError("Expected bounded listener and grant allowances")
    preauth, authorised = RateBucket(*private_limits[:2]), RateBucket(*private_limits[2:])
    pooled_grants = type(grant) is tuple
    strategy_fixture = strategy_reports is not None
    strategy_scope = ContextVar("local_strategy_report_request", default=None) if strategy_fixture else None
    if strategy_fixture:
        if (type(strategy_reports) is not StrategyGrantReports or grant is not None
                or reads is not None or evidence is not None
                or canonical_https_resource is not None or direct_loopback_tls is not False):
            raise ValueError("Strategy fixtures require a dedicated loopback-only dispatcher")
        tool_scope = frozenset()
    elif pooled_grants:
        if (len(grant) != 2 or any(type(entry) is not LocalGrant or entry.tools != LOCAL_QUOTA_SCOPE
                                   for entry in grant) or grant[0].digest == grant[1].digest
                or canonical_https_resource is not None or direct_loopback_tls is not False):
            raise ValueError("Two distinct loopback grants with the exact status-only scope are required")
        local_grants = tuple((entry, RateBucket(2, 1)) for entry in grant)
        aggregate = RateBucket(3, 1)
        tool_scope = LOCAL_QUOTA_SCOPE
    elif type(grant) in (LocalGrant, OAuthGrant):
        tool_scope = grant.tools
    else:
        raise ValueError("An explicit resource verifier is required")
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("A valid loopback port is required")
    if type(direct_loopback_tls) is not bool or (direct_loopback_tls and canonical_https_resource is None):
        raise ValueError("Direct TLS is limited to the explicit private OAuth profile")
    scheme = "https" if direct_loopback_tls else "http"
    host = f"{HOST}:{port}"
    origin = f"{scheme}://" + host
    resource = origin + PATH
    metadata = origin + WELL_KNOWN if type(grant) is OAuthGrant else None
    if canonical_https_resource is not None:
        if type(grant) is not OAuthGrant or grant.tools != HEALTH_ONLY:
            raise ValueError("Private ingress requires the OAuth health-only profile")
        metadata = external_origin(canonical_https_resource) + WELL_KNOWN
        resource = canonical_https_resource
        # Both modes remain loopback only; trusted operator-supplied TLS
        # termination is optional, never inferred from forwarded headers.
    if metadata and grant.resource != resource:
        raise ValueError("Token audience must exactly match this MCP resource")
    if not strategy_fixture:
        reads = SimmerRestReads(transport=_fixture) if reads is None else reads
    if not strategy_fixture and type(reads) is not SimmerRestReads:
        raise ValueError("A scoped SIM read transport is required")
    catalog = None
    if tool_scope & HTTP_PUBLIC_CATALOG_TOOLS:
        if type(grant) is not LocalGrant or not reads.catalog_enabled:
            raise ValueError("Public catalog needs an explicit loopback grant and catalog transport")
        catalog = CatalogReads(reads)
    replay = None
    if tool_scope & HTTP_PUBLIC_SKILL_TOOLS:
        if type(grant) is not LocalGrant or not reads.skills_enabled:
            raise ValueError("Public skill metadata requires an explicit loopback grant and transport")
        replay = ReplayTools(reads)
    server = (_strategy_fixture_server(strategy_scope) if strategy_fixture else
        build_server(reads, evidence=evidence, catalog=catalog, replay=replay,
                     gateway_transport="streamable-http", tool_scope=tool_scope))
    manager = StreamableHTTPSessionManager(
        server,
        json_response=True, stateless=True,
        max_request_body_size=MAX_BODY, security_settings=TransportSecuritySettings(
            allowed_hosts=[host], allowed_origins=[origin]),
    )
    limiter = anyio.CapacityLimiter(8)

    @asynccontextmanager
    async def lifespan(app):
        async with manager.run():
            yield

    async def discovery(request):
        return JSONResponse({"resource": resource, "authorization_servers": [grant.issuer],
                             "scopes_supported": [SCOPE], "bearer_methods_supported": ["header"]},
                            headers={"Cache-Control": "no-store"})

    routes = [Route(WELL_KNOWN, discovery, methods=["GET"])] if metadata else []
    metadata_app = Starlette(routes=routes, lifespan=lifespan)

    async def dispatch(scope, receive, send):
        if scope["type"] != "http":
            await metadata_app(scope, receive, send)
            return
        path, method = scope.get("path"), scope["method"]
        pairs = scope.get("headers", [])
        get = lambda key: [v for k, v in pairs if k == key]
        peer = scope.get("client")
        checked = (peer and peer[0] == HOST and scope.get("scheme") == scheme
                   and get(b"host") == [host.encode()]
                   and get(b"origin") in ([], [origin.encode()]))
        if not checked:
            await Response(status_code=403)(scope, receive, send)
            return
        if scope.get("query_string") or get(b"cookie"):
            await Response(status_code=400)(scope, receive, send)
            return
        if metadata and path == WELL_KNOWN:
            await metadata_app(scope, receive, send)
            return
        if path != PATH or scope.get("raw_path", b"/mcp") != b"/mcp":
            await Response(status_code=404)(scope, receive, send)
            return
        if (canonical_https_resource is not None or strategy_fixture) and (retry := preauth.retry_after()) is not None:
            await Response(status_code=429, headers={"Retry-After": str(retry)})(scope, receive, send)
            return
        try:
            limiter.acquire_nowait()
        except anyio.WouldBlock:
            await Response(status_code=429, headers={"Retry-After": "1"})(scope, receive, send)
            return
        try:
            auth = get(b"authorization")
            token = bearer(auth[0]) if len(auth) == 1 else None
            matched = None
            operation = None
            if strategy_fixture:
                try:
                    operation = await strategy_reports.authorize(authorization_values=tuple(auth))
                except RiskRefusal:
                    status = 401
                else:
                    status = 200
            elif pooled_grants:
                if token is not None:
                    # Check both fixed grants, irrespective of configuration order.
                    for verifier, bucket in local_grants:
                        if await verifier.verify(token) == 200:
                            matched = bucket
                status = 200 if matched is not None else 401
            else:
                status = await grant.verify(token) if token is not None else 401
            shared = {"Cache-Control": "no-store"}
            if status != 200:
                challenge = 'Bearer realm="simmer-master"'
                if metadata:
                    challenge += f', resource_metadata="{metadata}"'
                if status == 403:
                    challenge += f', error="insufficient_scope", scope="{SCOPE}"'
                await Response(status_code=status, headers={**shared, "WWW-Authenticate": challenge})(scope, receive, send)
                return
            if (canonical_https_resource is not None or strategy_fixture) and (retry := authorised.retry_after()) is not None:
                await Response(status_code=429, headers={**shared, "Retry-After": str(retry)})(scope, receive, send)
                return
            versions = get(b"mcp-protocol-version")
            if get(b"mcp-session-id") or (versions and (len(versions) != 1 or versions[0] not in VERSIONS)):
                await Response(status_code=400, headers=shared)(scope, receive, send)
                return
            if method != "POST":
                await Response(status_code=405, headers={**shared, "Allow": "POST"})(scope, receive, send)
                return
            body = bytearray()
            with anyio.move_on_after(5) as deadline:
                while True:
                    frame = await receive()
                    if frame["type"] != "http.request":
                        return
                    part = frame.get("body", b"")
                    if len(body) + len(part) > MAX_BODY:
                        await Response(status_code=413, headers=shared)(scope, receive, send)
                        return
                    body.extend(part)
                    if not frame.get("more_body", False):
                        break
            if deadline.cancel_called:
                await Response(status_code=408, headers=shared)(scope, receive, send)
                return
            try:
                modern = validate_routing(pairs, body)
            except ValueError:
                await Response(status_code=400, headers=shared)(scope, receive, send)
                return
            if matched is not None:
                try:
                    charge = _quota_operation(body, modern=modern)
                except (ValueError, RecursionError):
                    await Response(status_code=400, headers=shared)(scope, receive, send)
                    return
                except PermissionError:
                    await Response(status_code=403, headers=shared)(scope, receive, send)
                    return
                if charge and (retry := admit(matched, aggregate)) is not None:
                    await Response(status_code=429, headers={**shared, "Retry-After": str(retry)})(scope, receive, send)
                    return
            delivered = False

            async def replay_body():
                nonlocal delivered
                if delivered:
                    return await receive()
                delivered = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            # The bearer authenticates this resource only. It never enters MCP,
            # tool calls or the server's independently provisioned SIM adapter.
            clean = dict(scope, headers=[(k, v) for k, v in pairs
                                         if k not in {b"authorization", b"proxy-authorization", b"x-request-id"}])

            async def no_store(msg):
                if msg["type"] == "http.response.start":
                    headers = [(k, v) for k, v in msg.get("headers", []) if k != b"cache-control"]
                    msg = dict(msg, headers=[*headers, (b"cache-control", b"no-store")])
                await send(msg)

            if strategy_fixture:
                marker = strategy_scope.set(operation)
                try:
                    await manager.handle_request(clean, replay_body, no_store)
                finally:
                    strategy_scope.reset(marker)
            else:
                await manager.handle_request(clean, replay_body, no_store)
        finally:
            limiter.release()

    async def app(scope, receive, send):
        if canonical_https_resource is None or scope["type"] != "http":
            await dispatch(scope, receive, send)
            return
        request_id = uuid4().hex
        marker = http_request_id.set(request_id)

        async def correlate(msg):
            if msg["type"] == "http.response.start":
                clean = [(k, v) for k, v in msg.get("headers", [])
                         if k not in {b"x-request-id", b"cache-control"}]
                msg = dict(msg, headers=[*clean, (b"x-request-id", request_id.encode("ascii")),
                                         (b"cache-control", b"no-store")])
            await send(msg)

        try:
            await dispatch(scope, receive, correlate)
        finally:
            http_request_id.reset(marker)

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--allow-tool", action="append", choices=sorted(HTTP_EXPLICIT_READ_TOOLS),
                        help="Restrict the local grant to the selected read tools (repeatable)")
    parser.add_argument("--build-sha")
    parser.add_argument("--evidence-dir", type=Path)
    parser.add_argument("--enable-simmer-reads", action="store_true",
                        help="Separately authorized read-only provider integration")
    args = parser.parse_args()
    try:
        require_sim_process(os.environ)
        grant = LocalGrant(os.environ.get("SIMMER_MASTER_HTTP_TOKEN_SHA256", ""),
                           int(os.environ.get("SIMMER_MASTER_HTTP_EXPIRES_AT", "0")),
                           tools=frozenset(args.allow_tool) if args.allow_tool else HTTP_READ_TOOLS)
        reads = evidence = None
        catalog_enabled = bool(grant.tools & HTTP_PUBLIC_CATALOG_TOOLS)
        skills_enabled = bool(grant.tools & HTTP_PUBLIC_SKILL_TOOLS)
        if (catalog_enabled or skills_enabled) and not args.enable_simmer_reads:
            raise ValueError("Explicit Simmer provider opt-in is required for public metadata")
        if args.enable_simmer_reads:
            if args.evidence_dir is None or args.build_sha is None:
                raise ValueError("Provider evidence directory and build SHA are required")
            evidence = EvidenceStore(args.evidence_dir, args.build_sha)
            reads = SimmerRestReads(api_key=os.environ.get("SIMMER_MASTER_READ_API_KEY") or None,
                                    authorised_sim_agent_id=os.environ.get("SIMMER_MASTER_READ_AGENT_ID") or None,
                                    catalog_enabled=catalog_enabled, skills_enabled=skills_enabled)
        app = application(port=args.port, grant=grant, reads=reads, evidence=evidence)
    except (ValueError, OSError):
        parser.error("HTTP configuration rejected; verify loopback port, grant and read-only evidence")
    uvicorn.run(app, host=HOST, port=args.port, proxy_headers=False, access_log=False,
                server_header=False, timeout_keep_alive=5, limit_concurrency=20)


if __name__ == "__main__":
    main()
