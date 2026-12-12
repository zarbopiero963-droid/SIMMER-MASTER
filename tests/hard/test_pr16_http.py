from contextlib import asynccontextmanager
from hashlib import sha256
import json
import os
import socket
import subprocess
import sys
from time import time
import unittest
from unittest.mock import patch

import anyio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import AnyUrl
import uvicorn

from simmer_master.mcp.http import HOST, application, MAX_BODY
from simmer_master.mcp.oauth import HTTPSIntrospection, LocalGrant, OAuthGrant
from simmer_master.mcp.resources import URI

TOKEN = "fixture-test-credential-never-used-outside-tests"
HEADERS = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/json, text/event-stream"}


@asynccontextmanager
async def running(factory, *, budget=15, tls=None):
    sock = socket.socket()
    sock.bind((HOST, 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(factory(port), log_level="error", access_log=False,
                                            host=HOST, port=port, proxy_headers=False,
                                            **(tls or {})))
    try:
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(lambda: server.serve(sockets=[sock]))
            try:
                with anyio.fail_after(budget):
                    while not server.started:
                        await anyio.sleep(.01)
                    yield f"{'https' if tls else 'http'}://{HOST}:{port}"
            finally:
                server.should_exit = True
    finally:
        sock.close()


def local_app(port, *, ttl=60):
    return application(port=port, grant=LocalGrant(sha256(TOKEN.encode()).hexdigest(), int(time())+ttl))


def init():
    return {"jsonrpc":"2.0", "id":1, "method":"initialize", "params":{
        "protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"pr16-test","version":"1"}}}


class HttpMcpTests(unittest.TestCase):
    def test_actual_mcp_python_client_loopback_initialize_discovery_health_and_restart(self):
        async def smoke():
            async with running(local_app) as base, httpx.AsyncClient(headers=HEADERS, trust_env=False) as hc:
                async with streamable_http_client(base + "/mcp", http_client=hc) as (read, write, session_id):
                    async with ClientSession(read, write) as m:
                        protocol = await m.initialize()
                        self.assertEqual(protocol.protocolVersion, "2025-11-25")
                        self.assertIsNone(session_id())
                        tools = (await m.list_tools()).tools
                        self.assertEqual([x.name for x in tools],[
                            "sm_agent_status","sm_briefing","sm_get_health","sm_get_version_check"])
                        health = await m.call_tool("sm_get_health")
                        self.assertFalse(health.isError)
                        self.assertEqual(health.structuredContent["data"], {"up":True,"http_status":200})
                        self.assertEqual(health.structuredContent["provenance"], "fixture")
                        self.assertEqual(json.loads(health.content[0].text), health.structuredContent)
                        account = await m.call_tool("sm_agent_status")
                        self.assertTrue(account.isError)
                        self.assertEqual(account.structuredContent["error"]["code"], "BLOCKED_AUTHORIZATION")
                        bad = await m.call_tool("sm_sim_order")
                        self.assertTrue(bad.isError)
                        self.assertEqual(bad.structuredContent["error"]["code"], "POLICY_DENIED")
                        manifest = await m.read_resource(AnyUrl(URI))
                        payload = json.loads(manifest.contents[0].text)
                        self.assertEqual(payload["transport"], "streamable-http")
                        return payload["discovery_sha256"]

        self.assertEqual(anyio.run(smoke), anyio.run(smoke))

    def test_guard_closes_http_before_dispatch(self):
        async def check():
            async with running(local_app) as base, httpx.AsyncClient(trust_env=False) as c:
                endpoint = base + "/mcp"
                for patch_headers, status in (
                    ({"Authorization":"Bearer fixture-wrong"},401),
                    ({"Host":"test.invalid"},403), ({"Origin":"https://test.invalid"},403),
                    ({"Origin":"null"},403), ({"Cookie":"fixture=1"},400),
                    ({"Mcp-Session-Id":"stale-fixture"},400),
                ):
                    response = await c.post(endpoint, json=init(), headers={**HEADERS,**patch_headers})
                    self.assertEqual(response.status_code, status)
                    self.assertNotIn(TOKEN, response.text)
                self.assertEqual((await c.post(endpoint,json=init())).status_code,401)
                self.assertEqual((await c.post(endpoint+"?fixture=1",headers=HEADERS,json=init())).status_code,400)
                self.assertEqual((await c.get(endpoint,headers=HEADERS)).status_code,405)
                self.assertEqual((await c.delete(endpoint,headers=HEADERS)).status_code,405)
                self.assertEqual((await c.post(endpoint,headers={**HEADERS,"Content-Type":"application/json"},
                                               content=b" "*(MAX_BODY+1))).status_code,413)
                ok = await c.post(endpoint, json=init(), headers={**HEADERS,"Origin":base})
                self.assertEqual(ok.status_code,200)
                self.assertEqual(ok.headers.get("cache-control"),"no-store")
                self.assertNotIn("mcp-session-id", ok.headers)
                invalid = await c.post(endpoint, json=init(), headers={**HEADERS,"MCP-Protocol-Version":"old"})
                self.assertEqual(invalid.status_code,400)
                bad = await c.post(endpoint, json=[init()], headers=HEADERS)
                self.assertEqual(bad.status_code,400)
        anyio.run(check)

    def test_metadata_scope_and_expiry_with_fixture_introspection(self):
        async def check():
            calls = []
            def oauth_app(port):
                res = f"http://{HOST}:{port}/mcp"
                async def introspect(token):
                    calls.append(token)
                    return {"iss":"https://issuer.example.invalid", "aud":res, "active": True,
                            "scope":"simmer:read" if token != b"scopefixture" else "profile",
                            "sub":"synthetic-subject", "exp":int(time())+(30 if token != b"expiredfixture" else -2)}
                return application(port=port, grant=OAuthGrant(
                    "https://issuer.example.invalid", res, "synthetic-subject", introspect))

            async with running(oauth_app) as base, httpx.AsyncClient(trust_env=False) as c:
                url = base + "/mcp"
                discovery = base + "/.well-known/oauth-protected-resource/mcp"
                meta = await c.get(discovery)
                self.assertEqual(meta.json()["resource"],url)
                self.assertEqual(meta.json()["scopes_supported"],["simmer:read"])
                unauthorized = await c.post(url,json=init())
                self.assertEqual(unauthorized.status_code,401)
                self.assertIn(f'resource_metadata="{discovery}"', unauthorized.headers["www-authenticate"])
                self.assertEqual(calls, [])
                for token,status in (("scopefixture",403),("expiredfixture",401),(TOKEN,200)):
                    out = await c.post(url,json=init(),headers={**HEADERS,"Authorization":f"Bearer {token}"})
                    self.assertEqual(out.status_code,status)
                    self.assertNotIn(token,out.text)
                self.assertEqual(len(calls),3)
        anyio.run(check)

    def test_cli_fails_closed_without_grant_and_rejects_live_env(self):
        env = {k:v for k,v in os.environ.items() if k in {"PYTHONPATH", "PATH", "SYSTEMROOT"}}
        cases = (env, {**env, "SIMMER_MASTER_HTTP_TOKEN_SHA256": sha256(TOKEN.encode()).hexdigest(),
                       "SIMMER_MASTER_HTTP_EXPIRES_AT": str(int(time())+60),
                       "SIMMER_MASTER_ENABLE_LIVE": "synthetic-should-not-log"})
        for value in cases:
            result = subprocess.run([sys.executable, "-m", "simmer_master.mcp.http"], capture_output=True,
                                    env=value, timeout=12)
            self.assertEqual(result.returncode, 2)
            self.assertIn(b"HTTP configuration rejected", result.stderr)
            self.assertNotIn(TOKEN.encode(), result.stderr)
            self.assertNotIn(b"synthetic-should-not-log", result.stderr)
            self.assertEqual(result.stdout, b"")

    def test_rfc7662_http_mapping_without_network(self):
        async def check():
            requests = []
            def fixture(req):
                requests.append(req)
                if len(requests) == 1:
                    return httpx.Response(200,headers={"content-type":"application/json"},
                                          content=b'{"active":true}')
                return httpx.Response(302,headers={"Location":"https://other.example.invalid/"})
            real = httpx.AsyncClient
            with patch("simmer_master.mcp.oauth.httpx.AsyncClient",
                       side_effect=lambda **opts: real(**opts, transport=httpx.MockTransport(fixture))) as client:
                f = HTTPSIntrospection("https://issuer.example.invalid/introspect", "test-id", "test-secret")
                self.assertEqual(await f(TOKEN.encode()), {"active":True})
                self.assertIsNone(await f(TOKEN.encode()))
                self.assertFalse(client.call_args.kwargs["trust_env"])
                self.assertFalse(client.call_args.kwargs["follow_redirects"])
            self.assertEqual(len(requests), 2)
            self.assertTrue(all(r.method == "POST" and r.url.path == "/introspect" for r in requests))
            self.assertIn(b"token_type_hint=access_token", requests[0].content)
            self.assertTrue(requests[0].headers["authorization"].startswith("Basic "))
        anyio.run(check)



class ExplicitPublicCatalogTests(unittest.TestCase):
    def test_explicit_loopback_catalog_invokes_only_keyless_leaderboard(self):
        from simmer_master.rest_reads import HttpResponse, SimmerRestReads
        path = "https://api.simmer.markets/api/leaderboard/all?limit=1"
        calls = []

        def fixture(method, url, headers, timeout):
            calls.append((method, url, "Authorization" in headers))
            assert (method, url) == ("GET", path)
            row = {"rank": 1, "total_trades": 17, "agent_name": "do-not-export"}
            raw = json.dumps({g:[row] for g in ("sdk_agents","native_agents","polymarket","kalshi")}).encode()
            return HttpResponse(200, {"content-type": "application/json"}, raw)

        def app(port):
            return application(port=port, grant=LocalGrant(
                sha256(TOKEN.encode()).hexdigest(), int(time())+60,
                tools=frozenset({"sm_leaderboards"})),
                reads=SimmerRestReads(api_key="fixture-key", transport=fixture, catalog_enabled=True))

        async def drive():
            async with running(app) as base, httpx.AsyncClient(headers=HEADERS, trust_env=False) as hc:
                async with streamable_http_client(base + "/mcp", http_client=hc) as (read, write, _):
                    async with ClientSession(read, write) as m:
                        await m.initialize()
                        assert [x.name for x in (await m.list_tools()).tools] == ["sm_leaderboards"]
                        assert (await m.call_tool("sm_get_context_market_id", {"market_id":"a"})).isError
                        assert (await m.call_tool("sm_leaderboards", {"limit":999})).isError
                        assert calls == []
                        result = await m.call_tool("sm_leaderboards", {"limit":1})
                        assert not result.isError
                        assert result.structuredContent["provenance"] == "fixture"
                        assert "do-not-export" not in str(result.structuredContent)
        anyio.run(drive)
        assert calls == [("GET",path,False)]


    def test_catalog_requires_transport_opt_in_and_never_uses_oauth_external_lane(self):
        from simmer_master.rest_reads import SimmerRestReads
        scope = frozenset({"sm_leaderboards"})
        local = LocalGrant(sha256(TOKEN.encode()).hexdigest(), int(time())+60, tools=scope)
        with self.assertRaisesRegex(ValueError, "catalog transport"):
            application(port=8765, grant=local)
        oauth = OAuthGrant("https://issuer.example.invalid","http://127.0.0.1:8765/mcp",
                           "owner", lambda *_:None, tools=scope)
        with self.assertRaisesRegex(ValueError, "explicit loopback grant"):
            application(port=8765, grant=oauth, reads=SimmerRestReads(catalog_enabled=True))
