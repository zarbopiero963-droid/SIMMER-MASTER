from hashlib import sha256
import json
from time import time
import unittest

import anyio
import httpx
from mcp import ClientSession
from mcp_wire_clients import streamable_http_client
from pydantic import AnyUrl

from simmer_master.mcp.http import HOST, application
from simmer_master.mcp.oauth import LocalGrant, OAuthGrant
from simmer_master.mcp.resources import URI

from test_pr16_http import HEADERS, TOKEN, init, running


class GrantToolScope(unittest.TestCase):
    def test_scoped_discovery_dispatch_manifest_and_revocation(self):
        async def test():
            active = True
            introspections = []

            def factory(port):
                res = f"http://{HOST}:{port}/mcp"

                async def introspect(token):
                    introspections.append(token)
                    return {"iss": "https://issuer.example.invalid", "aud": res, "active": active,
                            "scope": "simmer:read", "sub": "fixture-user", "exp": int(time()) + 30,
                            "tools": ["sm_agent_status", "sm_sim_order"]}

                return application(port=port, grant=OAuthGrant(
                    "https://issuer.example.invalid", res, "fixture-user", introspect))

            async with running(factory) as base, httpx.AsyncClient(headers=HEADERS, trust_env=False) as hc:
                async with streamable_http_client(base + "/mcp", http_client=hc) as (read, write, _):
                    async with ClientSession(read, write) as m:
                        await m.initialize()
                        self.assertEqual([x.name for x in (await m.list_tools()).tools], ["sm_capabilities"])
                        resource = await m.read_resource(URI)
                        self.assertEqual(json.loads(resource.contents[0].text)["tool_count"], 1)
                        for name in ("sm_agent_status", "sm_briefing", "sm_sim_order"):
                            denial = await m.call_tool(name)
                            self.assertTrue(denial.is_error)
                            self.assertEqual(denial.structured_content["error"]["code"], "POLICY_DENIED")
                        health = await m.call_tool("sm_capabilities")
                        self.assertFalse(health.is_error)
                        self.assertEqual(health.structured_content["provenance"], "fixture")
                        active = False
                        rpc = {"jsonrpc":"2.0", "id":99, "method":"tools/call",
                               "params":{"name":"sm_capabilities","arguments":{}}}
                        denial = await hc.post(base + "/mcp", json=rpc)
                        self.assertEqual(denial.status_code, 401)
                        self.assertNotIn(TOKEN, denial.text)
                        self.assertGreaterEqual(len(introspections), 7)
        anyio.run(test)

    def test_invalid_grants_and_no_forwarded_identity(self):
        digest = sha256(TOKEN.encode()).hexdigest()
        for scope in ({"sm_capabilities"}, frozenset(), frozenset({"sm_sim_order"}), frozenset({"*"})):
            with self.subTest(scope=scope), self.assertRaises(ValueError):
                LocalGrant(digest, int(time()) + 60, tools=scope)

        async def test():
            def factory(port):
                return application(port=port, grant=LocalGrant(
                    digest, int(time()) + 60, tools=frozenset({"sm_capabilities"})))

            async with running(factory) as base, httpx.AsyncClient(trust_env=False) as c:
                status = await c.post(base + "/mcp", json=init(), headers={
                    "Accept": HEADERS["Accept"], "X-Forwarded-User":"fixture",
                    "X-Forwarded-Proto":"https", "X-Forwarded-For":"127.0.0.1",
                })
                self.assertEqual(status.status_code, 401)
        anyio.run(test)
