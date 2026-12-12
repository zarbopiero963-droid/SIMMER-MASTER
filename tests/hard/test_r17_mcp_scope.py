from hashlib import sha256
import json
from time import time
import unittest

import anyio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import AnyUrl

from simmer_master.mcp.http import HOST, application
from simmer_master.mcp.oauth import LocalGrant, OAuthGrant
from simmer_master.mcp.resources import URI
from simmer_master.rest_reads import HttpResponse, SimmerRestReads

from test_pr16_http import HEADERS, TOKEN, init, running


class GrantToolScope(unittest.TestCase):
    def test_scoped_discovery_dispatch_manifest_and_revocation(self):
        async def test():
            active = True
            introspections = []
            upstream = []

            def transport(method, url, headers, timeout):
                upstream.append((method, url, headers))
                return HttpResponse(200, {"content-type": "application/json"}, b'{"ok":true}')

            def factory(port):
                res = f"http://{HOST}:{port}/mcp"

                async def introspect(token):
                    introspections.append(token)
                    return {"iss": "https://issuer.example.invalid", "aud": res, "active": active,
                            "scope": "simmer:read", "sub": "fixture-user", "exp": int(time()) + 30,
                            "tools": ["sm_agent_status", "sm_sim_order"]}

                return application(port=port, grant=OAuthGrant(
                    "https://issuer.example.invalid", res, "fixture-user", introspect),
                    reads=SimmerRestReads(transport=transport))

            async with running(factory) as base, httpx.AsyncClient(headers=HEADERS, trust_env=False) as hc:
                async with streamable_http_client(base + "/mcp", http_client=hc) as (read, write, _):
                    async with ClientSession(read, write) as m:
                        await m.initialize()
                        self.assertEqual([x.name for x in (await m.list_tools()).tools], ["sm_get_health"])
                        resource = await m.read_resource(AnyUrl(URI))
                        self.assertEqual(json.loads(resource.contents[0].text)["tool_count"], 1)
                        for name in ("sm_agent_status", "sm_briefing", "sm_sim_order"):
                            denial = await m.call_tool(name)
                            self.assertTrue(denial.isError)
                            self.assertEqual(denial.structuredContent["error"]["code"], "POLICY_DENIED")
                        self.assertEqual(upstream, [])
                        health = await m.call_tool("sm_get_health")
                        self.assertFalse(health.isError)
                        self.assertEqual(health.structuredContent["provenance"], "fixture")
                        self.assertEqual(len(upstream), 1)
                        self.assertNotIn(TOKEN, repr(upstream))
                        active = False
                        rpc = {"jsonrpc":"2.0", "id":99, "method":"tools/call",
                               "params":{"name":"sm_get_health","arguments":{}}}
                        denial = await hc.post(base + "/mcp", json=rpc)
                        self.assertEqual(denial.status_code, 401)
                        self.assertEqual(len(upstream), 1)
                        self.assertNotIn(TOKEN, denial.text)
                        self.assertGreaterEqual(len(introspections), 7)
        anyio.run(test)

    def test_invalid_grants_and_no_forwarded_identity(self):
        digest = sha256(TOKEN.encode()).hexdigest()
        for scope in ({"sm_get_health"}, frozenset(), frozenset({"sm_sim_order"}), frozenset({"*"})):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                LocalGrant(digest, int(time()) + 60, tools=scope)

        async def test():
            def factory(port):
                return application(port=port, grant=LocalGrant(
                    digest, int(time()) + 60, tools=frozenset({"sm_get_health"})))

            async with running(factory) as base, httpx.AsyncClient(trust_env=False) as c:
                status = await c.post(base + "/mcp", json=init(), headers={
                    "Accept": HEADERS["Accept"], "X-Forwarded-User":"fixture",
                    "X-Forwarded-Proto":"https", "X-Forwarded-For":"127.0.0.1",
                })
                self.assertEqual(status.status_code, 401)
        anyio.run(test)
