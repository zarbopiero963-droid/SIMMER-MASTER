"""Private-ingress rehearsal: local ASGI only, no HTTPS or external clients."""
import json
from time import time
import unittest

import anyio
import httpx
from mcp import ClientSession
from mcp_wire_clients import streamable_http_client

from simmer_master.mcp.http import application
from simmer_master.mcp.oauth import LocalGrant, OAuthGrant

from test_pr16_http import HEADERS, TOKEN, init, running

RESOURCE = "https://health.example.invalid/mcp"
ISSUER = "https://issuer.example.invalid"
META = "https://health.example.invalid/.well-known/oauth-protected-resource/mcp"


class PrivateProfileTests(unittest.TestCase):
    def test_exact_external_resource_and_revocation_while_local_client_stays_available(self):
        async def scenario():
            actives = {TOKEN.encode(), b"x" * 40}
            evidence = []

            async def introspect(token):
                return {"iss": ISSUER, "aud": RESOURCE, "sub": "fixture",
                        "exp": int(time()) + 60, "active": token in actives, "scope":"simmer:read"}

            def factory(port):
                grant = OAuthGrant(ISSUER, RESOURCE, "fixture", introspect)
                return application(port=port, grant=grant, canonical_https_resource=RESOURCE)

            async with running(factory) as addr, httpx.AsyncClient(trust_env=False) as raw:
                unauth = await raw.post(addr + "/mcp", headers={"Accept": HEADERS["Accept"],
                                        "X-Forwarded-Host": "ignored.invalid",
                                        "X-Forwarded-Proto": "https"}, json=init())
                self.assertEqual(unauth.status_code, 401)
                self.assertIn(META, unauth.headers["WWW-Authenticate"])
                meta = await raw.get(addr + "/.well-known/oauth-protected-resource/mcp")
                self.assertEqual(meta.json()["resource"], RESOURCE)
                self.assertEqual(meta.json()["authorization_servers"], [ISSUER])
                spoof = await raw.post(addr + "/mcp", headers={**HEADERS, "Host":"health.example.invalid"},
                                       json=init())
                self.assertEqual(spoof.status_code, 403)
                async def call(client, label):
                    async with streamable_http_client(addr + "/mcp", http_client=client) as (read, write, _):
                        async with ClientSession(read, write) as m:
                            await m.initialize()
                            tool, = (await m.list_tools()).tools
                            self.assertEqual(tool.name, "sm_capabilities")
                            self.assertTrue(tool.annotations.read_only_hint)
                            self.assertEqual(tool.input_schema["type"], "object")
                            self.assertEqual(tool.output_schema["type"], "object")
                            invalid = await m.call_tool(tool.name, {"venue":"live"})
                            self.assertEqual(invalid.structured_content["error"]["code"], "VALIDATION_ERROR")
                            denied = await m.call_tool("sm_sim_order")
                            self.assertEqual(denied.structured_content["error"]["code"], "POLICY_DENIED")
                            ok = await m.call_tool(tool.name)
                            self.assertFalse(ok.is_error)
                            self.assertEqual(ok.structured_content, json.loads(ok.content[0].text))
                            evidence.append((label, ok.structured_content["request_id"]))

                async with httpx.AsyncClient(headers=HEADERS, trust_env=False) as a, httpx.AsyncClient(
                    headers={**HEADERS, "Authorization":"Bearer " + "x" * 40}, trust_env=False
                ) as b:
                    async with anyio.create_task_group() as group:
                        group.start_soon(call, a, "a")
                        group.start_soon(call, b, "b")
                    actives.remove(TOKEN.encode())
                    self.assertEqual((await a.post(addr + "/mcp", json=init())).status_code, 401)
                    await call(b, "b-after-revoke")
                self.assertEqual(len({request_id for _, request_id in evidence}), 3)
        anyio.run(scenario)

    def test_profile_cannot_widen_scope_or_select_arbitrary_authority(self):
        local = LocalGrant("a" * 64, int(time()) + 30)
        with self.assertRaisesRegex(ValueError, "OAuth health-only"):
            application(port=8765, grant=local, canonical_https_resource=RESOURCE)
        async def introspect(_):
            return None
        for bad in ("http://health.example.invalid/mcp", RESOURCE + "?x=1", RESOURCE + "/",
                    "https://health.example.invalid:999/mcp", "https://x@health.example.invalid/mcp"):
            with self.subTest(candidate=bad), self.assertRaises(ValueError):
                application(port=8765, grant=OAuthGrant(ISSUER, bad, "fixture", introspect),
                            canonical_https_resource=bad)
        with self.assertRaisesRegex(ValueError, "OAuth health-only"):
            application(port=8765, grant=OAuthGrant(ISSUER, RESOURCE, "fixture", introspect,
                tools=frozenset({"sm_capabilities", "sm_replay_tape"})), canonical_https_resource=RESOURCE)
