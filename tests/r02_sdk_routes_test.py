"""Parity of installed SDK and project projections, with offline data only."""
import json
import os
from pathlib import Path
import socket
import unittest
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

from pr04_catalog_runtime_test import PAYLOADS
from pr07_portfolio_runtime_test import BAL, POSITION, TRADE
from pr11_events_test import ALERT, STAMP, WEBHOOK
from simmer_master.catalog import CatalogReads
from simmer_master.events.alerts import AlertReads
from simmer_master.portfolio import PortfolioReads
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads
from simmer_master.risk.reads import RiskReads

PIN = "test-r02"
KEY = "test-r02-local"


@unittest.skipUnless(os.environ.get("SIMMER_SDK_RUNTIME_TEST") == "1", "Requires pinned SDK")
class ScopedSdkReads(unittest.TestCase):
    def setUp(self):
        self.sdist = Path(os.environ["SIMMER_SDK_SDIST"])
        self.payload = {
            **PAYLOADS,
            "/api/sdk/agents/me": {"agent_id": PIN, "real_trading_enabled": False},
            "/api/sdk/portfolio": BAL,
            "/api/sdk/positions": {"positions": [dict(POSITION, agent_id=PIN)]},
            "/api/sdk/user/settings": {"default_stop_loss_pct": 0.125},
            "/api/sdk/alerts": {"alerts": [ALERT], "count": 1},
            "/api/sdk/alerts/triggered": {"alerts": [dict(ALERT, triggered_at=STAMP)]},
            "/api/sdk/webhooks": {"webhooks": [WEBHOOK], "count": 1},
        }
        self.calls = []
        self.socket = patch.object(socket.socket, "connect", side_effect=AssertionError("network denied")).start()
        self.addCleanup(patch.stopall)

    def transfer(self, method, url, headers, timeout):
        parts = urlsplit(url)
        self.assertEqual((method, parts.scheme, parts.netloc), ("GET", "https", "api.simmer.markets"))
        self.calls.append((parts.path, dict(parse_qsl(parts.query))))
        value = self.payload[parts.path]
        return value if isinstance(value, HttpResponse) else HttpResponse(
            200, {"Content-Type": "application/json"}, json.dumps(value).encode())

    def adapter(self, sdk=True):
        return SimmerRestReads(KEY, authorised_sim_agent_id=PIN, transport=self.transfer,
            pinned_sdk_sdist=self.sdist if sdk else None,
            catalog_enabled=True, portfolio_enabled=True, risk_enabled=True, events_enabled=True)

    def test_exact_scoped_requests_keep_legacy_normalized_output(self):
        sdk, rest = self.adapter(), self.adapter(False)
        with patch.object(sdk._sdk_reads._upstream, "__init__", side_effect=AssertionError("SDK constructor")), \
                patch.dict(os.environ, {"WALLET_PRIVATE_KEY": "test-not-a-key", "OWS_WALLET": "fixture"}):
            for method, cls, args, route, query in (
                ("detail", CatalogReads, {"market_id": "m1"}, "/api/sdk/markets/m1", {}),
                ("check", CatalogReads, {"ticker": "T1"}, "/api/sdk/markets/check", {"ticker": "T1"}),
                ("fast", CatalogReads, {"asset": "BTC"}, "/api/sdk/fast-markets", {"asset":"BTC", "limit":"50"}),
                ("importable", CatalogReads, {"category":"sports", "min_volume":185.25},
                 "/api/sdk/markets/importable", {"category":"sports", "limit":"50", "min_volume":"185.25"}),
                ("portfolio", PortfolioReads, {"venue":"sim"}, "/api/sdk/portfolio", {"venue":"sim"}),
                ("user_settings", RiskReads, {}, "/api/sdk/user/settings", {}),
                ("alerts", AlertReads, {"include_triggered":True}, "/api/sdk/alerts", {"include_triggered":"true"}),
                ("triggered", AlertReads, {"hours":42}, "/api/sdk/alerts/triggered", {"hours":"42"}),
                ("webhooks", AlertReads, {}, "/api/sdk/webhooks", {}),
            ):
                with self.subTest(method=method):
                    mapped = {
                        "detail": "get_market_by_id", "check": "check_market_exists",
                        "fast": "get_fast_markets", "importable": "list_importable_markets",
                        "portfolio": "get_portfolio", "user_settings": "get_settings",
                        "alerts": "get_alerts", "triggered": "get_triggered_alerts",
                        "webhooks": "list_webhooks",
                    }[method]
                    with patch.object(sdk._sdk_reads._upstream, mapped,
                                      wraps=getattr(sdk._sdk_reads._upstream, mapped)) as invoked:
                        observed = getattr(cls(sdk), method)(**args)
                    invoked.assert_called_once()
                    expected_calls = [("/api/sdk/agents/me", {}), (route, query)]
                    self.assertEqual(self.calls, expected_calls)
                    self.calls.clear()
                    self.assertEqual(observed, getattr(cls(rest), method)(**args))
                    self.assertEqual(self.calls, expected_calls)
                    self.calls.clear()
                    self.assertNotIn("fixture-never-render", str(observed))
        self.socket.assert_not_called()

    def test_fast_venue_is_retained_and_flags_use_raw_fixture_tri_state(self):
        self.payload["/api/sdk/fast-markets"] = {"markets": [
            {"id": "m0", "has_fresh_venue_price": False, "sim_tradeable": None},
            {"id": "m1", "current_probability": 0, "private_field": "never-render"},
        ]}
        sdk, rest = self.adapter(), self.adapter(False)
        params = dict(asset="BTC", window="5m", venue="polymarket",
                      limit=2, sort="volume", market_status="upcoming")
        upstream = sdk._sdk_reads._upstream
        with patch.object(upstream, "get_fast_markets", wraps=upstream.get_fast_markets) as invoked, \
                patch.object(upstream, "_parse_market", side_effect=AssertionError("SDK hydration")):
            observed = CatalogReads(sdk).fast(**params)
        self.assertEqual(invoked.call_count, 1)
        self.assertNotIn("venue", invoked.call_args.kwargs)
        expected = [("/api/sdk/agents/me", {}), ("/api/sdk/fast-markets", {**params, "limit": "2"})]
        self.assertEqual(self.calls, expected)
        self.calls.clear()
        self.assertEqual(observed, CatalogReads(rest).fast(**params))
        self.assertEqual(self.calls, expected)
        self.assertNotIn("never-render", str(observed))
        record = {f["field_id"]: (f["kind"], f["value"]) for f in observed["records"][0]["fields"]}
        self.assertEqual(record["has_fresh_venue_price"], ("boolean", False))
        self.assertEqual(record["sim_tradeable"], ("null", None))
        self.assertNotIn("current_probability", record)
        self.socket.assert_not_called()

    def test_bad_fast_sdk_wire_omissions_do_not_trigger_fallback(self):
        sdk = self.adapter()
        with patch.object(sdk._sdk_reads._upstream, "get_fast_markets",
                lambda obj, **params: obj._request("GET", "/api/sdk/fast-markets", params={"limit": 1})):
            with self.assertRaises(ProviderError) as err:
                CatalogReads(sdk).fast(venue="polymarket")
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        self.assertEqual(self.calls, [("/api/sdk/agents/me", {})])
        self.socket.assert_not_called()

    def test_mismatch_refused_without_rest_retry_or_unscoped_dispatch(self):
        sdk = self.adapter()
        with patch.object(sdk._sdk_reads._upstream, "get_portfolio",
            lambda obj, venue: obj._request("GET", "/api/sdk/portfolio", params={"venue":"all"})):
            with self.assertRaises(ProviderError) as err:
                PortfolioReads(sdk).portfolio(venue="sim")
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        self.assertEqual(self.calls, [("/api/sdk/agents/me", {})])

    def test_auth_and_provider_errors_stay_distinct(self):
        for status, code in [(401, "BLOCKED_AUTHORIZATION"), (402, "BLOCKED_PROVIDER_CONTRACT"),
                             (429, "RATE_LIMITED"), (503, "UPSTREAM_UNAVAILABLE")]:
            with self.subTest(status=status):
                self.calls.clear()
                self.payload["/api/sdk/portfolio"] = HttpResponse(status, {"Retry-After":"9"}, b"not echoed")
                with self.assertRaises(ProviderError) as error:
                    PortfolioReads(self.adapter()).portfolio(venue="sim")
                self.assertEqual((error.exception.code, error.exception.status), (code, status))
                self.assertEqual(len(self.calls), 2)
        self.calls.clear()
        self.payload["/api/sdk/agents/me"]["agent_id"] = "other-agent"
        with self.assertRaises(ProviderError) as error:
            PortfolioReads(self.adapter()).portfolio(venue="sim")
        self.assertEqual(error.exception.code, "SCOPE_DENIED")
        self.assertEqual(self.calls, [("/api/sdk/agents/me", {})])

    def test_stdio_flag_runs_scoped_sdk_and_retains_fixture_provenance(self):
        import sys
        import tempfile
        import anyio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        code = """
import socket
from unittest.mock import patch
from pr04_catalog_runtime_test import FixtureReads
from simmer_master import mcp_stdio
from simmer_master.rest_reads import SimmerRestReads

source = FixtureReads()
real_init = SimmerRestReads.__init__
def inject(self, **kwargs):
    assert kwargs["pinned_sdk_sdist"] is not None
    real_init(self, **kwargs, transport=source.get)

with patch.object(socket.socket, "connect", side_effect=AssertionError("network denied")):
    with patch.object(SimmerRestReads, "__init__", inject):
        mcp_stdio.main()
"""
        async def go(work):
            root = Path(__file__).resolve().parents[1]
            env = {"PYTHONPATH": os.pathsep.join([str(root/"src"), str(root/"tests"), os.environ.get("PYTHONPATH", "")]),
                   "SIMMER_MASTER_READ_API_KEY": "test-key", "SIMMER_MASTER_READ_AGENT_ID": "sim-fixture",
                   "SIMMER_MASTER_ENABLE_CATALOG": "1"}
            spec = StdioServerParameters(command=sys.executable, args=["-c", code,
                   "--build-sha", "a"*40, "--evidence-dir", work, "--pinned-sdk-sdist", str(self.sdist)], env=env)
            with anyio.fail_after(20):
                async with stdio_client(spec) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        result = await session.call_tool("sm_get_markets_market_id", {"market_id":"m1"})
                        self.assertFalse(result.is_error, result.structured_content)
                        self.assertEqual(result.structured_content["provenance"], "fixture")
                        self.assertEqual(result.structured_content["data"]["market"]["id"], "m1")
        with tempfile.TemporaryDirectory() as work:
            anyio.run(go, work)

    def test_sim_trade_history_sdk_keeps_pinned_agent_on_wire_and_exact_pagination(self):
        market = "27375333-3e8b-43d2-b234-c55e11675040"
        since, until = "2025-12-31T23:59:00Z", "2026-01-01T00:01:00Z"
        row = dict(TRADE, market_id=market, agent_id=PIN, holder_address="fixture-private")
        scope = {"venue": "sim", "market_id": market, "since": since, "until": until, "page_size": 1}
        first_query = {"venue": "sim", "agent_id": PIN, "market_id": market, "since": since,
                       "until": until, "limit": "1", "offset": "0"}
        self.payload["/api/sdk/trades"] = {"agent_id": PIN, "trades": [row], "total_count": 2}
        sdk = self.adapter()
        with patch.object(sdk._sdk_reads._upstream, "get_trades",
                          wraps=sdk._sdk_reads._upstream.get_trades) as native:
            first = PortfolioReads(sdk).trades(**scope)
            second = PortfolioReads(sdk).trades(**scope, cursor=first["page"]["next_cursor"])
        self.assertEqual(native.call_count, 2)
        for offset, invocation in enumerate(native.call_args_list):
            self.assertEqual(invocation.kwargs, {"venue": "sim", "limit": 1, "offset": offset,
                             "market_id": market, "since": since, "until": until})
        expected_calls = [("/api/sdk/agents/me", {}), ("/api/sdk/trades", first_query),
                          ("/api/sdk/agents/me", {}), ("/api/sdk/trades", dict(first_query, offset="1"))]
        self.assertEqual(self.calls, expected_calls)
        self.calls.clear()
        rest = PortfolioReads(self.adapter(False))
        self.assertEqual(rest.trades(**scope), first)
        self.assertEqual(rest.trades(**scope, cursor=first["page"]["next_cursor"]), second)
        self.assertEqual(self.calls, expected_calls)
        self.assertNotIn("fixture-private", str(first))
        self.socket.assert_not_called()

    def test_sim_trade_history_mixed_or_malformed_provider_data_has_no_sdk_fallback(self):
        valid = dict(TRADE, agent_id=PIN)
        for rows, total, top, expected in (
            ([valid, dict(valid, trade_id="other", venue="kalshi")], 2, PIN, "BLOCKED_PROVIDER_CONTRACT"),
            ([dict(valid, agent_id="other")], 1, PIN, "BLOCKED_PROVIDER_CONTRACT"),
            ([valid, valid], 2, PIN, "BLOCKED_PROVIDER_CONTRACT"),
            (3, 1, PIN, "BLOCKED_PROVIDER_CONTRACT"),
            ([valid], None, PIN, "BLOCKED_PROVIDER_CONTRACT"),
            ([valid], 1, "other", "SCOPE_DENIED"),
        ):
            self.payload["/api/sdk/trades"] = {"agent_id": top, "trades": rows, "total_count": total}
            for enabled in (False, True):
                self.calls.clear()
                with self.subTest(rows=rows, enabled=enabled), self.assertRaises(ProviderError) as err:
                    PortfolioReads(self.adapter(enabled)).trades(venue="sim")
                self.assertEqual(err.exception.code, expected)
                self.assertEqual(self.calls, [("/api/sdk/agents/me", {}), ("/api/sdk/trades",
                                 {"venue": "sim", "agent_id": PIN, "limit": "50", "offset": "0"})])
        self.socket.assert_not_called()

    def test_sim_trade_history_rejects_sdk_instruction_to_widen_the_query(self):
        sdk = self.adapter()
        for drift in ({"venue": "all", "limit": 50, "offset": 0},
                      {"venue": "sim", "limit": 50, "offset": 0, "include_failed": "true"},
                      {"venue": "sim", "limit": 50, "offset": 0, "agent_id": "other"}):
            self.calls.clear()
            with (self.subTest(drift=drift),
                  patch.object(sdk._sdk_reads._upstream, "get_trades",
                               lambda obj, **kwargs: obj._request("GET", "/api/sdk/trades", params=drift)),
                  self.assertRaises(ProviderError) as err):
                PortfolioReads(sdk).trades(venue="sim")
            self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
            self.assertEqual(self.calls, [("/api/sdk/agents/me", {})])

    def test_active_sim_positions_delegate_with_unchanged_filters(self):
        sdk, rest = self.adapter(), self.adapter(False)
        with patch.object(sdk._sdk_reads._upstream, "get_positions",
                          wraps=sdk._sdk_reads._upstream.get_positions) as native:
            result = PortfolioReads(sdk).positions(venue="sim")
        native.assert_called_once()
        expected = [("/api/sdk/agents/me", {}), ("/api/sdk/positions",
                    {"venue": "sim", "status": "active"})]
        self.assertEqual(self.calls, expected)
        self.calls.clear()
        self.assertEqual(PortfolioReads(rest).positions(venue="sim"), result)
        self.assertEqual(self.calls, expected)
        self.assertNotIn("not-for-client", str(result))
        self.socket.assert_not_called()

    def test_active_sim_positions_do_not_hide_mixed_or_malformed_rows(self):
        valid = dict(POSITION, agent_id=PIN)
        for rows in ([valid, dict(valid, venue="polymarket")], None, [{"venue": "sim"}]):
            with self.subTest(rows=rows):
                self.payload["/api/sdk/positions"] = {"positions": rows}
                codes = []
                for use_sdk in (True, False):
                    with self.assertRaises(ProviderError) as error:
                        PortfolioReads(self.adapter(use_sdk)).positions(venue="sim")
                    codes.append(error.exception.code)
                self.assertEqual(codes[0], codes[1])
        self.socket.assert_not_called()

    def test_active_sim_positions_refuse_sdk_scope_drift(self):
        sdk = self.adapter()
        with patch.object(sdk._sdk_reads._upstream, "get_positions",
                          lambda obj, venue: obj._request("GET", "/api/sdk/positions", params={})):
            with self.assertRaises(ProviderError) as error:
                PortfolioReads(sdk).positions(venue="sim")
        self.assertEqual(error.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        self.assertEqual(self.calls, [("/api/sdk/agents/me", {})])
        self.socket.assert_not_called()

    def test_explicit_sim_catalog_delegates_with_exact_rest_offset(self):
        sdk, rest = self.adapter(), self.adapter(False)
        # One row at offset 2 is the final row of the provider's 3-row window.
        self.payload["/api/sdk/markets"] = {**self.payload["/api/sdk/markets"], "total": 3}
        params = dict(venue="sim", status="active", limit=3, offset=2, q="fixture",
                      tradeable_only=False)
        with patch.object(sdk._sdk_reads._upstream, "get_markets",
                          wraps=sdk._sdk_reads._upstream.get_markets) as native:
            result = CatalogReads(sdk).markets(**params)
        native.assert_called_once()
        self.assertEqual((result["page"]["offset"], result["page"]["total"]), (2, 3))
        expected = [("/api/sdk/agents/me", {}), ("/api/sdk/markets",
                    {"venue": "sim", "status": "active", "limit": "3", "offset": "2",
                     "q": "fixture", "tradeable_only": "false"})]
        self.assertEqual(self.calls, expected)
        self.calls.clear()
        self.assertEqual(CatalogReads(rest).markets(**params), result)
        self.assertEqual(self.calls, expected)
        self.socket.assert_not_called()

    def test_sim_catalog_keeps_existing_projection_for_optional_venue_metadata(self):
        params = dict(venue="sim", status="active", limit=3)
        market = self.payload["/api/sdk/markets"]["markets"][0]
        self.payload["/api/sdk/markets"] = {"markets": [
            dict(market, polymarket_protocol_version="v2")], "total": 1}
        sdk = self.adapter()
        with patch.object(sdk._sdk_reads._upstream, "_parse_market",
                          side_effect=AssertionError("real-venue hydration")):
            observed = CatalogReads(sdk).markets(**params)
        self.assertEqual(observed, CatalogReads(self.adapter(False)).markets(**params))
        self.assertNotIn("polymarket_protocol_version", observed["markets"][0])
        self.payload["/api/sdk/markets"] = {"markets": None}
        codes = []
        for use_sdk in (True, False):
            with self.assertRaises(ProviderError) as error:
                CatalogReads(self.adapter(use_sdk)).markets(**params)
            codes.append(error.exception.code)
        self.assertEqual(codes[0], codes[1])
        self.socket.assert_not_called()

    def test_sim_catalog_keeps_implicit_status_and_unmapped_filters_on_rest(self):
        sdk = self.adapter()
        with patch.object(sdk._sdk_reads._upstream, "get_markets",
                          side_effect=AssertionError("unexpected SDK call")):
            CatalogReads(sdk).markets(venue="sim", limit=3)
            CatalogReads(sdk).markets(venue="sim", limit=3, status="active", ids="m1")
        self.assertEqual(self.calls[1][1], {"venue": "sim", "limit": "3", "offset": "0"})
        self.assertEqual(self.calls[3][1]["ids"], "m1")
        self.socket.assert_not_called()

    def test_sim_catalog_denies_sdk_venue_drift_without_rest_fallback(self):
        sdk = self.adapter()
        with patch.object(sdk._sdk_reads._upstream, "get_markets",
                          lambda obj, **kwargs: obj._request("GET", "/api/sdk/markets",
                          params=dict(kwargs, venue="polymarket"))):
            with self.assertRaises(ProviderError) as error:
                CatalogReads(sdk).markets(venue="sim", limit=3, status="active")
        self.assertEqual(error.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        self.assertEqual(self.calls, [("/api/sdk/agents/me", {})])
        self.socket.assert_not_called()

    def test_history_delegates_to_pinned_sdk_with_exact_rest_filters(self):
        sdk, rest = self.adapter(), self.adapter(False)
        params = dict(market_id="m1", hours=48, interval=30)
        with patch.object(sdk._sdk_reads._upstream, "get_price_history",
                          wraps=sdk._sdk_reads._upstream.get_price_history) as native:
            result = CatalogReads(sdk).history(**params)
        native.assert_called_once()
        expected = [("/api/sdk/agents/me", {}), ("/api/sdk/markets/m1/history",
                    {"hours": "48", "interval": "30"})]
        self.assertEqual(self.calls, expected)
        self.calls.clear()
        self.assertEqual(CatalogReads(rest).history(**params), result)
        self.assertEqual(self.calls, expected)
        self.assertTrue(result["points"])
        self.socket.assert_not_called()

    def test_history_blocks_sdk_query_or_path_drift_without_fallback(self):
        for uri, query in (("/api/sdk/markets/m1/history", {"hours": 48}),
                           ("/api/sdk/markets/other/history", None)):
            with self.subTest(uri=uri, query=query):
                sdk = self.adapter()
                self.calls.clear()
                with patch.object(sdk._sdk_reads._upstream, "get_price_history",
                        lambda obj, market_id: obj._request("GET", uri, params=query)):
                    with self.assertRaises(ProviderError) as error:
                        CatalogReads(sdk).history(market_id="m1", hours=48, interval=30)
                self.assertEqual(error.exception.code, "BLOCKED_PROVIDER_CONTRACT")
                self.assertEqual(self.calls, [("/api/sdk/agents/me", {})])
        self.socket.assert_not_called()
