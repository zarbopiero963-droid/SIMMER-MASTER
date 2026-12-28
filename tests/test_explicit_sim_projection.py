"""Native MCP read-scope regressions with a deny-by-default provider fixture."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

import anyio
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from pr07_portfolio_runtime_test import Fixture, PIN, POSITION
from simmer_master.rest_reads import HttpResponse, ProviderError


class ExplicitSimProjectionTests(unittest.TestCase):
    def owner(self):
        f = Fixture()
        f.payloads["/api/sdk/agents/me"]["real_trading_enabled"] = True
        return f

    def test_authentication_and_narrow_route_still_fail_closed(self):
        for identity in ({"agent_id": PIN}, {"agent_id": PIN, "real_trading_enabled": "true"},
                         {"agent_id": "different-agent", "real_trading_enabled": True}):
            f = self.owner()
            f.payloads["/api/sdk/agents/me"] = identity
            for call in (lambda: f.portfolio.portfolio(venue="sim"), lambda: f.portfolio.positions(venue="sim"), f.portfolio.expiring):
                with self.subTest(identity=identity), self.assertRaises(ProviderError) as err:
                    call()
                self.assertEqual(err.exception.code, "SCOPE_DENIED")
            self.assertEqual(f.calls, [("/api/sdk/agents/me", {})] * 3)
        f = self.owner()
        with self.assertRaises(ProviderError) as err:
            f.reads._read_explicit_sim_projection("/api/sdk/trades", venue="sim")
        self.assertEqual(err.exception.code, "POLICY_DENIED")
        self.assertEqual(f.calls, [])

    def test_account_guard_unchanged_for_internal_and_other_readers(self):
        f = self.owner()
        for call in (f.reads._verify_sim_identity,
                     lambda: f.portfolio._positions(require_owner=True)):
            with self.assertRaises(ProviderError) as err:
                call()
            self.assertEqual(err.exception.code, "SCOPE_DENIED")
        self.assertEqual(f.calls, [("/api/sdk/agents/me", {})] * 2)

    def test_expiring_reads_exactly_what_positions_reads(self):
        """D13: same account, same SIM filter; it was refused only because of the account-wide flag."""
        f = self.owner()
        self.assertEqual(len(f.portfolio.expiring(hours=4)["records"]), 1)
        f.portfolio.positions(venue="sim")
        self.assertEqual(f.calls[:2], f.calls[2:])
        self.assertEqual(f.calls[1], ("/api/sdk/positions", {"venue": ["sim"], "status": ["active"]}))

    def test_no_fallback_on_upstream_error_timeout_or_wrong_shape(self):
        def timeout(_query):
            raise TimeoutError

        for value, code in (
            (HttpResponse(403, {}, b""), "BLOCKED_AUTHORIZATION"),
            (HttpResponse(429, {}, b""), "RATE_LIMITED"),
            (timeout, "TIMEOUT"),
            ({"positions": None}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"positions": [dict(POSITION, venue="polymarket")]}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"positions": [dict(POSITION, agent_id="other-agent")]}, "BLOCKED_PROVIDER_CONTRACT"),
            ({"venue": "all", "positions": []}, "BLOCKED_PROVIDER_CONTRACT"),
        ):
            f = self.owner()
            f.payloads["/api/sdk/positions"] = value
            with self.subTest(value=value), self.assertRaises(ProviderError) as err:
                f.portfolio.positions(venue="sim")
            self.assertEqual(err.exception.code, code)
            self.assertEqual(f.calls, [("/api/sdk/agents/me", {}),
                                       ("/api/sdk/positions", {"venue": ["sim"], "status": ["active"]})])

    def test_portfolio_rejects_populated_cross_venue_and_returned_scope_mismatch(self):
        for extra in (
            {"venue": "polymarket"}, {"currency": "USD"},
            {"polymarket": {"positions_count": 1}}, {"kalshi": {"pnl": 1}},
            {"hyperliquid": {"balance": 5}}, {"polymarket": {"wallet_id": "omit"}},
        ):
            f = self.owner()
            f.payloads["/api/sdk/portfolio"] = {"sim": {"balance": 12}, **extra}
            with self.subTest(extra=extra), self.assertRaises(ProviderError) as err:
                f.portfolio.portfolio(venue="sim")
            self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
            self.assertEqual(f.calls, [("/api/sdk/agents/me", {}),
                                       ("/api/sdk/portfolio", {"venue": ["sim"]})])

    def test_stdio_explicit_sim_only_exact_egress_and_typed_projection(self):
        run = """import anyio, json, sys
from pathlib import Path
from unittest.mock import patch
from pr07_portfolio_runtime_test import Fixture
from simmer_master.mcp_stdio import build_server, serve
from simmer_master.rest_reads import _provider_https
f=Fixture()
f.payloads["/api/sdk/agents/me"]["real_trading_enabled"]=True
def trace(method, url, headers, timeout):
    return _provider_https(method, url, headers, timeout, portfolio=True)
async def wire(method, url, headers, timeout, proxy, public):
    assert proxy is None and not public
    result=f.get(method, url, headers, timeout)
    Path(sys.argv[1]).write_text(json.dumps(f.calls), encoding="utf-8")
    return result
f.reads._transport=trace
with patch("simmer_master.rest_reads._read_with_deadline", wire):
    anyio.run(serve,build_server(f.reads,portfolio=f.portfolio))
"""
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as work:
            trace = Path(work)/"egress.json"
            spec = StdioServerParameters(command=sys.executable, args=["-c", run, str(trace)],
                    env={"PYTHONPATH": f"{root/'src'}:{root/'tests'}"})

            async def verify():
                with anyio.fail_after(15):
                    async with stdio_client(spec) as (read, write):
                        async with ClientSession(read, write) as client:
                            await client.initialize()
                            tools = {t.name: t for t in (await client.list_tools()).tools}
                            for name in ("sm_portfolio", "sm_positions"):
                                for args in ({}, {"venue":"LIVE"}, {"venue":"LIVE", "mode":"SIM"},
                                             {"venue":"polymarket"}, {"venue":"kalshi"}, {"venue":"SIM"},
                                             {"venue":"sim", "mode":"SIM"}, {"venue":"simmer"}):
                                    with self.subTest(name=name, args=args):
                                        self.assertTrue((await client.call_tool(name,args)).is_error)
                            self.assertFalse(trace.exists())
                            for name in ("sm_portfolio","sm_positions"):
                                result = await client.call_tool(name, {"venue":"sim"})
                                self.assertFalse(result.is_error, result.structured_content)
                                body = result.structured_content
                                Draft202012Validator(tools[name].output_schema).validate(body)
                                self.assertEqual(body["provenance"], "fixture")
                                self.assertEqual(body["data"]["currency"], "SIM")
                                self.assertNotIn("not-for-client", str(body))
                                self.assertNotIn("999999", str(body))
            anyio.run(verify)
            self.assertEqual(json.loads(trace.read_text()), [
                ["/api/sdk/agents/me", {}], ["/api/sdk/portfolio", {"venue": ["sim"]}],
                ["/api/sdk/agents/me", {}], ["/api/sdk/positions", {"venue": ["sim"], "status": ["active"]}],
            ])
