"""Loopback Streamable HTTP MCP checks with a network-free provider fixture."""
from contextlib import asynccontextmanager
from hashlib import sha256
from time import time
import unittest

import anyio
import httpx
from mcp import ClientSession
from mcp_wire_clients import streamable_http_client

from hard.test_pr16_http import running
from simmer_master.mcp.http import LOCAL_QUOTA_SCOPE, application
from simmer_master.mcp.oauth import HEALTH_ONLY, LocalGrant
from simmer_master.mcp.request_context import RateBucket, admit
from simmer_master.rest_reads import HttpResponse, SimmerRestReads

A = "local-development-fixture-credential-aaaa"
B = "local-development-fixture-credential-bbbb"
AGENT = "fixture-agent"
CALL = {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
        "params": {"name": "sm_agent_status", "arguments": {}}}


def local(token, scope=LOCAL_QUOTA_SCOPE):
    return LocalGrant(sha256(token.encode()).hexdigest(), int(time()) + 60, tools=scope)


def headers(token):
    return {"Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream"}


@asynccontextmanager
async def session(url, token, *, modern=False):
    async with httpx.AsyncClient(headers=headers(token), trust_env=False) as hc:
        async with streamable_http_client(url, http_client=hc) as (read, write, _):
            async with ClientSession(read, write) as mcp:
                if modern: await mcp.discover()
                else: await mcp.initialize()
                yield mcp


class LocalGrantQuotaTests(unittest.TestCase):
    def test_native_concurrency_reconnect_and_aggregate(self):
        calls = []

        def upstream(method, url, headers, timeout):
            calls.append((method, url, headers["Authorization"]))
            return HttpResponse(200, {"content-type": "application/json"}, b'{"agent_id":"fixture-agent"}')

        def factory(port):
            reads = SimmerRestReads(transport=upstream, api_key="upstream-only-fixture-key",
                                    authorised_sim_agent_id=AGENT)
            return application(port=port, grant=(local(A), local(B)), reads=reads)

        async def test(modern):
            calls.clear()
            async with running(factory) as origin:
                url = origin + "/mcp"
                results = []

                async def consume(token):
                    async with session(url, token, modern=modern) as mcp:
                        self.assertEqual([x.name for x in (await mcp.list_tools()).tools], ["sm_agent_status"])
                        results.append(await mcp.call_tool("sm_agent_status"))

                async with anyio.create_task_group() as tasks:
                    tasks.start_soon(consume, A)
                    tasks.start_soon(consume, A)
                self.assertEqual(len(results), 2)
                self.assertTrue(all(not result.is_error for result in results))
                self.assertEqual(len(calls), 2)
                # Reinitialize from a new connection without spending a tool slot.
                async with session(url, A, modern=modern) as reconnect:
                    self.assertEqual(len((await reconnect.list_tools()).tools), 1)
                async with httpx.AsyncClient(trust_env=False) as raw:
                    anonymous = await raw.post(url, json=CALL, headers={"Accept": headers(A)["Accept"]})
                    self.assertEqual(anonymous.status_code, 401)
                    denied = await raw.post(url, json=CALL, headers=headers(A))
                    self.assertEqual(denied.status_code, 429)
                    self.assertGreater(int(denied.headers["Retry-After"]), 0)
                    self.assertEqual(len(calls), 2)
                    unknown = {**CALL, "params": {"name": "sm_sim_order", "arguments": {}}}
                    self.assertEqual((await raw.post(url, json=unknown, headers=headers(B))).status_code, 403)
                    self.assertEqual((await raw.post(url, json=[CALL], headers=headers(B))).status_code, 400)
                    ambiguous = b'{"jsonrpc":"2.0","method":"ping","method":"tools/call"}'
                    self.assertEqual((await raw.post(url, content=ambiguous,
                                                     headers={**headers(B), "Content-Type": "application/json"}))
                                     .status_code, 400)
                    self.assertEqual(len(calls), 2)
                    await consume(B)
                    self.assertFalse(results[-1].is_error)
                    self.assertEqual(len(calls), 3)
                    # B would still have one own admission; A+A+B exhausted aggregate.
                    global_denied = await raw.post(url, json=CALL, headers=headers(B))
                    self.assertEqual(global_denied.status_code, 429)
                    self.assertEqual(global_denied.headers["Cache-Control"], "no-store")
            self.assertEqual(calls, [
                ("GET", "https://api.simmer.markets/api/sdk/agents/me", "Bearer upstream-only-fixture-key")
            ] * 3)

        for modern in (False,True):
            with self.subTest(modern=modern): anyio.run(test,modern)

    def test_profile_requires_exact_pair_scope_and_loopback(self):
        for invalid in ((local(A),), (local(A), local(A)), (local(A), local(B, HEALTH_ONLY)),
                        [local(A), local(B)], (local(A), local(B), local(A))):
            with self.assertRaises(ValueError):
                application(port=8765, grant=invalid)
        with self.assertRaises(ValueError):
            application(port=8765, grant=(local(A), local(B)),
                        canonical_https_resource="https://example.invalid/mcp")

    def test_atomic_limiter_does_not_spend_grant_on_global_rejection(self):
        now = [0]
        clock = lambda: now[0]
        a, b, all_grants = (RateBucket(2, 1, clock=clock), RateBucket(2, 1, clock=clock),
                            RateBucket(3, 1, clock=clock))
        self.assertIsNone(admit(a, all_grants))
        self.assertIsNone(admit(a, all_grants))
        self.assertEqual(admit(a, all_grants), 60)
        self.assertIsNone(admit(b, all_grants))
        self.assertEqual(admit(b, all_grants), 60)
        self.assertEqual(b.tokens, 1)
        now[0] += 60
        self.assertIsNone(admit(b, all_grants))
        self.assertEqual(admit(a, all_grants), 60)
