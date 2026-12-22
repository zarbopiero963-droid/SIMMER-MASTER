from datetime import datetime, timezone
import json
import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.catalog import CATALOG_DISPATCH, CatalogReads
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads

MARKET = dict(id="m1", question="Fixture outcome", status="active",
              current_probability=.27, event_id="e1", outcome_name="1-0",
              intentionally_private_field="do-not-forward")
POINT = {"timestamp": "2026-12-03T00:00:00Z", "price_yes": .27, "price_no": .62}
LEADER = {"entries": [{"rank": 1, "total_pnl": .25, "do_not_project": "private-fixture"}]}
PAYLOADS = {
    "/api/sdk/agents/me": {"agent_id": "sim-fixture", "real_trading_enabled": False},
    "/api/sdk/markets": {"markets": [MARKET], "total": 1},
    "/api/sdk/markets/m1": {"market": MARKET, "agent_id": "sim-fixture"},
    "/api/sdk/markets/m1/history": {"market_id": "m1", "interval_minutes": 15, "points": [POINT]},
    "/api/sdk/markets/m1/executable-price": lambda q: {
        "success": True, "price": .71, "quote_ts": datetime.now(timezone.utc).isoformat(), "quote_age_seconds": 0},
    "/api/sdk/markets/check": {"exists": True, "market_id": "m1"},
    "/api/sdk/markets/importable": {"markets": [{"question": "Fixture", "ticker": "T1"}]},
    "/api/sdk/fast-markets": {"markets": [MARKET]},
    "/api/sdk/markets/opportunities": {"opportunities": [
        {"id": "m1", "question": "Fixture", "recommended_side": "yes"}]},
    "/api/leaderboard/all": {group: LEADER for group in ("sdk_agents", "native_agents", "polymarket", "kalshi")},
}


class FixtureReads:
    def __init__(self):
        self.payloads = PAYLOADS.copy()
        self.calls = []
        self.failure = None
        self.client = SimmerRestReads("fixture-catalog", authorised_sim_agent_id="sim-fixture",
                                      transport=self.get, catalog_enabled=True)
        self.catalog = CatalogReads(self.client)

    def get(self, method, url, headers, timeout):
        parts = urlsplit(url)
        assert method == "GET" and parts.netloc == "api.simmer.markets"
        query = parse_qs(parts.query, strict_parsing=True)
        self.calls.append((parts.path, query, "Authorization" in headers))
        if self.failure:
            status = self.failure(parts.path)
            if status:
                return HttpResponse(status, {"Retry-After": "9"}, b"")
        body = self.payloads[parts.path]
        if callable(body):
            body = body(query)
        return HttpResponse(200, {"Content-Type": "application/json"}, json.dumps(body).encode())


class CatalogRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.r = FixtureReads()
        self.c = self.r.catalog

    def test_scoped_reads_and_typed_outputs(self):
        self.assertEqual(self.c.markets(tags="sports")["markets"][0]["outcome_name"], "1-0")
        self.assertNotIn("intentionally_private_field", self.c.detail(market_id="m1")["market"])
        self.assertEqual(self.c.history(market_id="m1")["points"][0], POINT)
        self.assertEqual(self.c.price(market_id="m1", side="no", action="buy")["records"][0]["fields"][0]["value"], "0.71")
        self.assertTrue(self.c.check(ticker="T1")["records"][0]["fields"][0]["value"])
        self.assertEqual(self.c.importable()["status"], "available")
        self.assertEqual(self.c.fast()["status"], "available")
        self.assertNotIn("recommended_side", str(self.c.opportunities()))
        self.assertTrue(all(call[2] for call in self.r.calls))

    def test_fast_flags_distinguish_missing_null_false_and_true(self):
        self.r.payloads["/api/sdk/fast-markets"] = {"markets": [
            dict(MARKET, id="absent"),
            dict(MARKET, id="null", has_fresh_venue_price=None, sim_tradeable=None),
            dict(MARKET, id="flags", has_fresh_venue_price=False, sim_tradeable=True),
        ]}
        payload = self.c.fast(asset="BTC", window="5m", venue="polymarket",
                              market_status="upcoming", sort="recent", limit=3)
        rows = [{field["field_id"]: (field["kind"], field["value"]) for field in r["fields"]}
                for r in payload["records"]]
        for field in ("has_fresh_venue_price", "sim_tradeable"):
            self.assertNotIn(field, rows[0])
            self.assertEqual(rows[1][field], ("null", None))
        self.assertEqual(rows[2]["has_fresh_venue_price"], ("boolean", False))
        self.assertEqual(rows[2]["sim_tradeable"], ("boolean", True))
        self.assertEqual(self.r.calls[-1][:2], ("/api/sdk/fast-markets", {
            "asset": ["BTC"], "window": ["5m"], "venue": ["polymarket"],
            "market_status": ["upcoming"], "sort": ["recent"], "limit": ["3"],
        }))

    def test_typed_market_flags_and_pagination_fail_closed(self):
        self.r.payloads["/api/sdk/fast-markets"] = {"markets": [dict(MARKET, sim_tradeable="false")]}
        self.r.payloads["/api/sdk/markets/opportunities"] = {
            "opportunities": [dict(MARKET, has_fresh_venue_price=0)],
        }
        self.r.payloads["/api/sdk/markets"] = {"markets": [MARKET], "total": 3}
        for read in (self.c.fast, self.c.opportunities, lambda: self.c.markets(offset=3, limit=1)):
            with self.subTest(read=read):
                with self.assertRaises(ProviderError) as err:
                    read()
                self.assertEqual(err.exception.code, "SCHEMA_MISMATCH")

    def test_public_leaderboards_dont_forward_key_or_identity(self):
        boards = self.c.leaderboards()
        self.assertEqual(len(boards["records"]), 4)
        self.assertNotIn("private-fixture", str(boards))
        self.assertEqual(self.r.calls, [("/api/leaderboard/all", {"limit": ["20"]}, False)])

    def test_denials_produce_no_provider_request(self):
        for callback, args, expected in (
            (self.c.context, {"market_id": "m1"}, "BLOCKED_PROVIDER_CONTRACT"),
            (self.c.holders, {"market_id": "m1"}, "BLOCKED_PROVIDER_CONTRACT"),
            (self.c.detail, {"market_id": "market/another"}, "VALIDATION_ERROR"),
            (self.c.markets, {"include_analytics_only": True}, "SCOPE_DENIED"),
            (self.c.check, {"url": "https://not-provider.invalid/event/test"}, "VALIDATION_ERROR"),
            (self.c.price, {"market_id": "m1", "side": "yes", "action": "place"}, "VALIDATION_ERROR"),
        ):
            with self.subTest(callback=callback), self.assertRaises(ProviderError) as err:
                callback(**args)
            self.assertEqual(err.exception.code, expected)
        self.assertEqual(self.r.calls, [])

    def test_identity_mismatch_prevents_catalog_access(self):
        self.r.payloads["/api/sdk/agents/me"] = {"agent_id": "sim-fixture", "real_trading_enabled": True}
        with self.assertRaises(ProviderError) as err:
            self.c.markets()
        self.assertEqual(err.exception.code, "SCOPE_DENIED")
        self.assertEqual([x[0] for x in self.r.calls], ["/api/sdk/agents/me"])

    def test_malformed_market_and_duplicate_history_fail_closed(self):
        self.r.payloads["/api/sdk/markets"] = {"markets": [dict(MARKET, current_probability=1.1)]}
        with self.assertRaises(ProviderError) as err:
            self.c.markets()
        self.assertEqual(err.exception.code, "SCHEMA_MISMATCH")
        self.r.payloads["/api/sdk/markets/m1/history"] = dict(PAYLOADS["/api/sdk/markets/m1/history"], points=[POINT, POINT])
        with self.assertRaises(ProviderError) as err:
            self.c.history(market_id="m1")
        self.assertEqual(err.exception.code, "SCHEMA_MISMATCH")

    def test_rate_limit_not_retried_and_fresh_call_recovers(self):
        self.r.failure = lambda p: 429 if p.endswith("/markets") else None
        with self.assertRaises(ProviderError) as err:
            self.c.markets()
        self.assertEqual((err.exception.code, err.exception.retry_after_ms), ("RATE_LIMITED", 9000))
        self.assertEqual(len(self.r.calls), 2)
        resumed = FixtureReads()
        self.assertEqual(len(resumed.catalog.markets()["markets"]), 1)

    def test_complete_scoped_window_and_capped_results(self):
        self.r.payloads["/api/sdk/markets"] = lambda q: {
            "markets": [dict(MARKET, id="m" + q["offset"][0])], "total": 2}
        result = self.c.scan_market_window(page_size=1, max_pages=2, tags="sports")
        self.assertTrue(result["window_complete"])
        self.assertEqual([m["id"] for m in result["markets"]], ["m0", "m1"])
        self.r.payloads["/api/sdk/markets"] = {"markets": [MARKET], "total": 1000, "truncated": True}
        self.assertFalse(self.c.scan_market_window(page_size=1, max_pages=1)["window_complete"])

    def test_repeat_and_drift_do_not_claim_coverage(self):
        self.r.payloads["/api/sdk/markets"] = {"markets": [MARKET], "total": 2}
        with self.assertRaises(ProviderError) as err:
            self.c.scan_market_window(page_size=1, max_pages=2)
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_mcp_sdk_discovers_catalog_and_calls_offline_stdio(self):
        code = ("import anyio\nfrom pr04_catalog_runtime_test import FixtureReads\n"
                "from simmer_master.mcp_stdio import build_server,serve\n"
                "fixture=FixtureReads()\n"
                "fixture.payloads['/api/sdk/fast-markets']['markets'] = "
                "[{'id':'m1', 'current_probability':0, 'has_fresh_venue_price':False, 'sim_tradeable':None}]\n"
                "anyio.run(serve,build_server(fixture.client,catalog=fixture.catalog))")
        root = Path(__file__).resolve().parents[1]
        spec = StdioServerParameters(command=sys.executable,args=["-c",code],
                                     env={"PYTHONPATH": f"{root/'src'}:{root/'tests'}"})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read, write):
                    async with ClientSession(read, write) as client:
                        await client.initialize()
                        tools = {t.name for t in (await client.list_tools()).tools}
                        self.assertTrue(set(CATALOG_DISPATCH) <= tools)
                        self.assertFalse(any(t.startswith(("sm_post_", "sm_import_")) for t in tools))
                        for name,args in [
                            ("sm_market_catalog", {}),
                            ("sm_get_markets_market_id", {"market_id": "m1"}),
                            ("sm_get_markets_market_id_history", {"market_id": "m1"}),
                            ("sm_get_markets_market_id_executable_price",
                             {"market_id": "m1", "side": "no", "action": "buy"}),
                            ("sm_get_markets_check", {"ticker": "T1"}),
                            ("sm_get_markets_importable", {}),
                            ("sm_get_fast_markets", {}),
                            ("sm_get_markets_opportunities", {}),
                            ("sm_leaderboards", {}),
                        ]:
                            result = await client.call_tool(name,args)
                            self.assertFalse(result.is_error, (name,result.structured_content))
                            self.assertEqual(result.structured_content["provenance"], "fixture")
                            self.assertEqual(result.structured_content["status"], "partial")
                            if name == "sm_get_fast_markets":
                                fields = {f["field_id"]: (f["kind"], f["value"])
                                          for f in result.structured_content["data"]["records"][0]["fields"]}
                                self.assertEqual(fields["current_probability"], ("integer", 0))
                                self.assertEqual(fields["has_fresh_venue_price"], ("boolean", False))
                                self.assertEqual(fields["sim_tradeable"], ("null", None))
                                self.assertNotIn("is_orderbook_open", fields)
                        for name,expected in [("sm_get_context_market_id", "BLOCKED_PROVIDER_CONTRACT"),
                            ("sm_post_markets_import", "POLICY_DENIED")]:
                            result = await client.call_tool(name, {"market_id": "m1"})
                            self.assertTrue(result.is_error)
                            self.assertEqual(result.structured_content["error"]["code"], expected)
        anyio.run(verify)

    def test_explicit_individual_public_leaderboards(self):
        for suffix in ("sdk-agents", "polymarket", "kalshi"):
            self.r.payloads["/api/leaderboard/" + suffix] = LEADER
            out = self.c.leaderboard(suffix, limit=5)
            self.assertEqual(len(out["records"]), 1)
        self.assertEqual([x[0] for x in self.r.calls],
                         ["/api/leaderboard/sdk-agents", "/api/leaderboard/polymarket", "/api/leaderboard/kalshi"])
        self.assertTrue(all(not call[2] for call in self.r.calls))

    @unittest.skipUnless(__import__("os").environ.get("SIMMER_SDK_RUNTIME_TEST") == "1", "SDK runtime verification explicitly enabled")
    def test_pinned_sdk_and_rest_share_market_and_history_parity(self):
        from os import environ
        from unittest.mock import patch
        from socket import socket
        from simmer_master.adapters.sdk_read import _installed_client
        upstream = _installed_client(Path(environ["SIMMER_SDK_SDIST"]))
        calls = []
        def request(client, method, uri, **opts):
            self.assertEqual(method, "GET")
            self.assertIn(uri, ("/api/sdk/markets/m1", "/api/sdk/markets/m1/history"))
            calls.append(uri)
            return PAYLOADS[uri]
        with patch.object(socket, "connect", side_effect=AssertionError("egress")), \
                patch.object(upstream, "_request", request), \
                patch.object(upstream, "_verify_skill_integrity", return_value=None):
            sdk = upstream.readonly(api_key="fixture-pr04", venue="sim",
                                   _ignore_env_wallets=True, process_risk_alerts=False)
            try:
                self.assertEqual(sdk.get_market_by_id("m1").id, self.c.detail(market_id="m1")["market"]["id"])
                self.assertEqual(sdk.get_price_history("m1"), self.c.history(market_id="m1")["points"])
            finally:
                sdk._session.close()
        self.assertEqual(calls, ["/api/sdk/markets/m1", "/api/sdk/markets/m1/history"])

    def test_public_leaderboards_accept_observed_array_shape_without_identity(self):
        actual_shape = [{"trades_count": 1, "total_pnl": .25, "owner_wallet_address": "fixture"}]
        self.r.payloads["/api/leaderboard/all"] = {group: actual_shape for group in (
            "sdk_agents", "native_agents", "polymarket", "kalshi")}
        result = self.c.leaderboards(limit=1)
        self.assertEqual(len(result["records"]), 4)
        self.assertIn("trades_count", str(result))
        self.assertNotIn("owner_wallet_address", str(result))
        self.assertFalse(self.r.calls[0][2])
