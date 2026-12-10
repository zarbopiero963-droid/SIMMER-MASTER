"""Offline local-grant fixtures, including an isolated loopback MCP probe."""
import asyncio
from hashlib import sha256

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from hard.test_pr16_http import running, init
from simmer_master.mcp.http import STRATEGY_FIXTURE_TOOL, application
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import patch

from simmer_master.mcp.oauth import LocalGrant
from simmer_master.mcp.strategy_grant import StrategyGrantBinding, StrategyGrantReports
from simmer_master.risk.policy import ReserveBook, RiskRefusal
from simmer_master.strategy_jobs import StrategyJobs
from simmer_master.wallet.profiles import ManagedSIMProfile
from simmer_master.wallet.registry import ManagedWalletRegistry


A = "agent_" + "a"*32
B = "agent_" + "b"*32
TENANT = "tenant_" + "1"*32
A1, A2, B1, UNUSED = [b"offline-fixture-" + v*32 for v in (b"a", b"b", b"c", b"d")]


class StrategyGrantSmoke(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        profile = ManagedSIMProfile(TENANT, "ledger_"+"2"*32, frozenset({A, B}))
        registry = ManagedWalletRegistry(root, profile, create=True)
        for i, agent in enumerate((A, B), 1):
            registry.bind(agent, request_ref="req_" + str(i)*32)
        book = ReserveBook(root/"fixture.sqlite", 800)
        self.jobs = StrategyJobs(book, wallet_rpm=24, agent_rpm=12, strategy_rpm=6,
                                 managed_registry=registry)
        for agent in (A, B):
            book.set_budget(agent, 400)
            for strategy in ("s1", "s2"):
                book.set_budget(agent, 200, strategy=strategy)
            self.jobs.enable_actor(agent, True)
        book.halt(False)
        for agent, strategy, amount in ((A, "s1", 27), (A, "s2", 53), (B, "s1", 91)):
            self.jobs.schedule(principal=agent, strategy=strategy, request="same-ref",
                               venue="sim", amount=amount, body_digest="d"*64, epoch=1000)
        self.expires = int(time()) + 120
        self.bindings = (self.binding(A1, A, "s1"), self.binding(A2, A, "s2"),
                         self.binding(B1, B, "s1"))
        self.reporter = StrategyGrantReports(jobs=self.jobs, bindings=self.bindings)

    def binding(self, token, principal, strategy, tenant=TENANT):
        return StrategyGrantBinding(LocalGrant(sha256(token).hexdigest(), self.expires),
                                    tenant, principal, frozenset({strategy}))

    async def test_real_local_verifier_resolves_fixed_server_scope(self):
        for token, strategy, amount in ((A1, "s1", 27), (A2, "s2", 53), (B1, "s1", 91)):
            with self.subTest(strategy=strategy, reserved=amount):
                self.assertEqual(await self.reporter.report(authorization_values=(b"Bearer "+token,)),
                                 {"provenance": "local_fixture", "entitlement": "UNVERIFIED",
                                  "separate_wallet": False,
                                  "scopes": [dict(strategy_ref=strategy, budget_cents=200,
                                                  reserved_cents=amount, open_cost_basis_cents=0,
                                                  realized_pnl_cents=0)]})
        for extra in ({"principal": B}, {"tenant_ref": TENANT},
                      {"allowed_strategies": frozenset({"s2"})}):
            with self.assertRaises(TypeError):
                await self.reporter.report(authorization_values=(b"Bearer "+A1,), **extra)

    async def test_unadmitted_or_expired_credentials_never_call_ledger(self):
        values_cases = ((), (b"Bearer "+UNUSED,), (b"Basic "+A1,),
                        (b"Bearer "+A1, b"Bearer "+B1))
        with patch.object(StrategyJobs, "strategy_report", autospec=True) as projection:
            for values in values_cases:
                with self.assertRaisesRegex(RiskRefusal, "^Strategy report not authorized$"):
                    await self.reporter.report(authorization_values=values)
            with patch("simmer_master.mcp.oauth.time", return_value=self.expires):
                with self.assertRaisesRegex(RiskRefusal, "^Strategy report not authorized$"):
                    await self.reporter.report(authorization_values=(b"Bearer "+A1,))
            projection.assert_not_called()

    async def test_binding_errors_fail_closed(self):
        with self.assertRaises(ValueError):
            StrategyGrantReports(jobs=self.jobs, bindings=(self.bindings[0],
                                                           self.binding(A1, B, "s1")))
        with self.assertRaises(ValueError):
            StrategyGrantReports(jobs=self.jobs, bindings=(self.bindings[0],
                                                           self.binding(B1, B, "s1", "tenant_"+"9"*32)))
        missing = StrategyGrantReports(jobs=self.jobs, bindings=(self.binding(A1, A, "missing"),))
        with self.assertRaisesRegex(RiskRefusal, "^Strategy report not authorized$"):
            await missing.report(authorization_values=(b"Bearer "+A1,))

    async def test_native_mcp_sessions_resolve_distinct_local_grants(self):
        def factory(port):
            return application(port=port, grant=None, strategy_reports=self.reporter)

        async def read_scope(base, token):
            async with httpx.AsyncClient(headers={"Authorization": "Bearer " + token.decode()},
                                         trust_env=False) as http:
                async with streamable_http_client(base + "/mcp", http_client=http) as (read, write, get_id):
                    async with ClientSession(read, write) as mcp:
                        protocol = await mcp.initialize()
                        self.assertEqual(protocol.protocolVersion, "2025-11-25")
                        self.assertIsNone(get_id())
                        tools = (await mcp.list_tools()).tools
                        self.assertEqual([tool.name for tool in tools], [STRATEGY_FIXTURE_TOOL])
                        result = await mcp.call_tool(STRATEGY_FIXTURE_TOOL, {})
                        self.assertFalse(result.isError)
                        return result.structuredContent

        async with running(factory) as base:
            results = await asyncio.gather(*(read_scope(base, token) for token in (A1, A2, B1)))
            for result, (strategy, amount) in zip(results, (("s1", 27), ("s2", 53), ("s1", 91))):
                self.assertEqual(result, {"provenance": "local_fixture", "entitlement": "UNVERIFIED",
                    "separate_wallet": False,
                    "scopes": [dict(strategy_ref=strategy, budget_cents=200,
                                    reserved_cents=amount, open_cost_basis_cents=0,
                                    realized_pnl_cents=0)]})
            async with httpx.AsyncClient(trust_env=False) as http:
                opts = {"Accept": "application/json, text/event-stream"}
                for headers in (opts, {**opts, "Authorization": "Bearer " + UNUSED.decode()}):
                    response = await http.post(base + "/mcp", headers=headers, json=init())
                    self.assertEqual(response.status_code, 401)
                with patch("simmer_master.mcp.oauth.time", return_value=self.expires):
                    response = await http.post(base + "/mcp",
                        headers={**opts, "Authorization": "Bearer " + A1.decode()}, json=init())
                    self.assertEqual(response.status_code, 401)

    async def test_authorized_operation_expires_before_ledger_access(self):
        operation = await self.reporter.authorize(authorization_values=(b"Bearer "+A1,))
        with patch("simmer_master.mcp.oauth.time", return_value=self.expires):
            with patch.object(StrategyJobs, "strategy_report", autospec=True) as projection:
                with self.assertRaises(RiskRefusal):
                    await operation()
                projection.assert_not_called()

    def test_strategy_fixture_profile_is_exclusive(self):
        for kwargs in ({"grant": self.bindings[0].grant}, {"reads": object()},
                       {"evidence": object()}, {"direct_loopback_tls": True},
                       {"canonical_https_resource": "https://example.test/mcp"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaisesRegex(ValueError, "dedicated loopback-only dispatcher"):
                    application(**({"port": 8765, "grant": None, "strategy_reports": self.reporter}
                                   | kwargs))
