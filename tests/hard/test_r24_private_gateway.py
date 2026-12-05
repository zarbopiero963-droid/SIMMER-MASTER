"""Private canonical fixture; no real token, provider, or external network."""
import re
import unittest

import anyio
import httpx

from hard.test_pr16_http import HEADERS, init, running
from simmer_master.mcp.http import application
from simmer_master.mcp.oauth import OAuthGrant
from simmer_master.mcp.request_context import RateBucket

RESOURCE = "https://gateway.test.invalid/mcp"
ISSUER = "https://issuer.test.invalid"


def body(method, *, req=2, params=None):
    return {"jsonrpc": "2.0", "id": req, "method": method, "params": params or {}}


def app(port, introspect, **extra):
    return application(port=port, grant=OAuthGrant(ISSUER, RESOURCE, "fixture", introspect, clock=lambda: 10),
                       canonical_https_resource=RESOURCE, **extra)


def info(active=True):
    return {"iss": ISSUER, "aud": RESOURCE, "sub": "fixture",
            "active": active, "exp": 30, "scope": "simmer:read"}


class PrivateGatewayTests(unittest.TestCase):
    def test_server_correlation_matches_tool_and_never_uses_client_id(self):
        async def run():
            async def introspect(_):
                return info()

            async with running(lambda p: app(p, introspect)) as base, httpx.AsyncClient(
                headers={**HEADERS, "X-Request-ID": "client-chosen"}, trust_env=False
            ) as client:
                self.assertEqual((await client.post(base + "/mcp", json=init())).status_code, 200)
                tools = await client.post(base + "/mcp", json=body("tools/list"))
                self.assertEqual([x["name"] for x in tools.json()["result"]["tools"]], ["sm_get_health"])
                found = set()

                async def health(i):
                    reply = await client.post(base + "/mcp", json=body(
                        "tools/call", req=i, params={"name": "sm_get_health", "arguments": {}}
                    ))
                    result = reply.json()["result"]["structuredContent"]
                    value = reply.headers["x-request-id"]
                    self.assertRegex(value, re.compile("^[0-9a-f]{32}$"))
                    self.assertEqual(result["request_id"], value)
                    self.assertEqual(reply.json()["id"], i)
                    self.assertEqual(reply.headers["cache-control"], "no-store")
                    found.add(value)

                async with anyio.create_task_group() as tasks:
                    for i in range(10, 14):
                        tasks.start_soon(health, i)
                self.assertEqual(len(found), 4)

        anyio.run(run)

    def test_revocation_is_observed_without_cached_success_and_pre_auth_rate_limits(self):
        async def run():
            active, seen = True, 0

            async def introspect(_):
                nonlocal seen
                seen += 1
                return info(active)

            async with running(lambda p: app(p, introspect, private_limits=(2, 1, 2, 1))) as base:
                async with httpx.AsyncClient(headers=HEADERS, trust_env=False) as client:
                    url = base + "/mcp"
                    self.assertEqual((await client.post(url, json=init())).status_code, 200)
                    active = False
                    rejected = await client.post(url, json=body("tools/list"))
                    self.assertEqual(rejected.status_code, 401)
                    self.assertNotIn("fixture", rejected.text)
                    throttled = await client.post(url, json=body("tools/list"))
                    self.assertEqual(throttled.status_code, 429)
                    self.assertGreater(int(throttled.headers["retry-after"]), 0)
                    self.assertEqual(seen, 2)

        anyio.run(run)

    def test_grant_bucket_independent_of_ingress_bucket(self):
        async def run():
            async def introspect(_):
                return info()

            async with running(lambda p: app(p, introspect, private_limits=(4, 1, 1, 1))) as base:
                async with httpx.AsyncClient(headers=HEADERS, trust_env=False) as client:
                    self.assertEqual((await client.post(base + "/mcp", json=init())).status_code, 200)
                    response = await client.post(base + "/mcp", json=body("tools/list"))
                    self.assertEqual(response.status_code, 429)
                    self.assertIn("retry-after", response.headers)

        anyio.run(run)

    def test_capacity_refill_and_backward_clock(self):
        now = [10.0]
        bucket = RateBucket(1, 60, clock=lambda: now[0])
        self.assertIsNone(bucket.retry_after())
        self.assertEqual(bucket.retry_after(), 1)
        now[0] = 2.0
        self.assertEqual(bucket.retry_after(), 1)
        now[0] = 11.0
        self.assertIsNone(bucket.retry_after())
        for burst in (0, -1, True, 3601):
            with self.assertRaises(ValueError):
                RateBucket(burst, 60)
