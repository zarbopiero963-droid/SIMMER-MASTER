"""P2 acceptance gaps: no fallback on failure, MCP provenance, real process start."""
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from urllib.parse import urlsplit

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_wire_clients import create_connected_server_and_client_session
from simmer_master.multiprovider import kalshi_public as kalshi
from simmer_master.multiprovider import polymarket_public as poly
from simmer_master.multiprovider import production_public as p2
from simmer_master.multiprovider.production_public_stdio import build_server
from test_kalshi_public_r104 import MARKET
from test_p2_production_public import NOW, Scripted, meta, sx_envelope
from test_polymarket_public import CONDITION, book, market_row

MODULE = "simmer_master.multiprovider.production_public_stdio"
HASH = "0x" + "ab" * 32
TICKER = MARKET["ticker"]
INSTRUMENT = {"version": "v2", "condition": CONDITION, "asset_id": "56"}
# One valid call for each of the 27 tools.
CALLS = {
    "sx_bet": {"get_sports": {}, "get_leagues": {}, "get_active_leagues": {},
               "get_active_fixtures": {"leagueId": 2}, "get_fixture_status": {"sportXEventIds": ["e"]},
               "get_live_scores": {"sportXEventIds": ["e"]}, "search_events": {"query": "term"},
               "get_active_markets": {}, "find_markets": {"marketHashes": [HASH]},
               "get_popular_markets": {}, "get_public_trades_v3": {}, "get_metadata_obv3": {}},
    "kalshi": {"get_series_list": {}, "get_series": {"series_ticker": "S"}, "get_events": {},
               "get_event": {"event_ticker": "E"}, "get_markets": {}, "get_market": {"ticker": TICKER},
               "get_market_orderbook": {"ticker": TICKER}, "get_trades": {}},
    "polymarket": {"events": {}, "markets": {}, "book": INSTRUMENT, "price": {**INSTRUMENT, "side": "BUY"},
                   "trades": {"condition": CONDITION}, "resolution": {"condition": CONDITION}},
    "simmer": {"health": {}},
}
HOSTS = {"sx_bet": {"api.sx.bet"}, "kalshi": {"external-api.kalshi.com"}, "simmer": {"api.simmer.markets"},
         "polymarket": {"gamma-api.polymarket.com", "clob.polymarket.com", "data-api.polymarket.com"}}


def reader(provider, transport):
    if provider == "kalshi":
        return p2.KalshiProductionPublicRead(kalshi.PRODUCTION_PUBLIC, transport, lambda: NOW)
    return {"sx_bet": p2.SXMainnetPublicRead, "simmer": p2.SimmerProductionPublicRead,
            "polymarket": poly.PolymarketProductionPublicRead}[provider](transport, lambda: NOW)


def tool(provider, op):
    return f"sm_prod_public_{provider}_{op}"


class NoFallbackTests(IsolatedAsyncioTestCase):
    async def test_failed_read_is_one_request_to_its_own_provider(self):
        failures = ((503, "PROVIDER_UNAVAILABLE"), (403, "PROVIDER_DENIED"), (OSError(), "TRANSPORT_FAILED"))
        for provider, calls in CALLS.items():
            for failure, code in failures:
                urls = []

                def transport(method, url, pairs):
                    urls.append((method, url))
                    if isinstance(failure, OSError):
                        raise failure
                    return failure, b""

                server = build_server(reader(provider, transport))
                # Any request outside the injected transport is a fallback.
                with patch.object(p2.httpx, "Client", side_effect=AssertionError("network")):
                    async with create_connected_server_and_client_session(server) as client:
                        self.assertEqual({t.name for t in (await client.list_tools()).tools},
                                         {tool(provider, op) for op in calls})
                        for op, args in calls.items():
                            with self.subTest(provider=provider, op=op, code=code):
                                urls.clear()
                                result = await client.call_tool(tool(provider, op), args)
                                self.assertTrue(result.is_error)
                                self.assertEqual(result.content[0].text, code)
                                self.assertIsNone(result.structured_content)
                                self.assertEqual(len(urls), 1)
                                self.assertEqual(urls[0][0], "GET")
                                self.assertIn(urlsplit(urls[0][1]).hostname, HOSTS[provider])


class ProvenanceTests(IsolatedAsyncioTestCase):
    async def test_result_names_provider_source_operation_and_receipt_time(self):
        cases = (("sx_bet", "get_sports", "getSports", "SX_MAINNET_PUBLIC_INJECTED",
                  (meta(), (200, sx_envelope([{"sportId": 1}])))),
                 ("kalshi", "get_market", "GetMarket", "KALSHI_PUBLIC_REST_INJECTED", ((200, {"market": MARKET}),)),
                 ("polymarket", "book", "book", "POLYMARKET_PUBLIC_REST_INJECTED",
                  ((200, {"markets": [market_row()]}), (200, book()))),
                 ("simmer", "health", "health", "SIMMER_PUBLIC_INJECTED", ((200, {}),)))
        for provider, op, operation, source, responses in cases:
            with self.subTest(provider=provider):
                server = build_server(reader(provider, Scripted(*responses)))
                async with create_connected_server_and_client_session(server) as client:
                    result = await client.call_tool(tool(provider, op), CALLS[provider][op])
                self.assertFalse(result.is_error, result.content)
                self.assertEqual({k: v for k, v in result.structured_content.items() if k != "data"},
                                 {"provider": provider, "environment": "LIVE", "operation": operation,
                                  "source": source, "received_at": NOW.isoformat(), "execution": "DISABLED",
                                  "certification": "NOT_RUN", "next_cursor": None,
                                  "coverage": "NON_ATOMIC_PROVIDER_PAGE; NOT_COMPLETE_SNAPSHOT",
                                  "filter_evidence": {}})

    def test_direct_source_label_requires_the_pinned_transport(self):
        now = datetime(2026, 12, 24, tzinfo=timezone.utc)
        with patch.object(p2, "_bounded_get", return_value=(200, b"{}")):
            snap = p2.SimmerProductionPublicRead(p2.RateLimitedGET(p2._simmer_get), lambda: now).read("health")
        self.assertEqual((snap.source, snap.received_at), ("SIMMER_PUBLIC_HTTPS", now))
        other = p2.RateLimitedGET(lambda *_: (200, b"{}"))
        self.assertEqual(p2.SimmerProductionPublicRead(other, lambda: now).read("health").source,
                         "SIMMER_PUBLIC_INJECTED")


def child_env():
    root = Path(__file__).resolve().parents[1]
    # Synthetic values: the process must neither need nor report credentials.
    return {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(root / "src"),
            "SIMMER_API_KEY": "synthetic-not-a-key"}


class ProcessTests(IsolatedAsyncioTestCase):
    async def test_each_profile_starts_and_lists_only_its_tools(self):
        for provider, calls in CALLS.items():
            with self.subTest(provider=provider):
                params = StdioServerParameters(command=sys.executable, env=child_env(),
                                               args=["-m", MODULE, "--production-public-read", provider])
                async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
                    await client.initialize()
                    listed = await client.list_tools()
                    self.assertEqual({t.name for t in listed.tools}, {tool(provider, op) for op in calls})
                    self.assertNotIn("synthetic-not-a-key", str(listed))
                    denied = await client.call_tool("place_order", {})
                    self.assertTrue(denied.is_error)


class ProcessRefusalTests(TestCase):
    def test_start_requires_one_known_profile(self):
        for args in ([], ["--production-public-read"], ["--production-public-read", "sx_toronto"],
                     ["--production-public-read", "all"], ["--production-public-read", ""]):
            with self.subTest(args=args):
                done = subprocess.run([sys.executable, "-m", MODULE, *args], env=child_env(), timeout=60,
                                      stdin=subprocess.DEVNULL, capture_output=True)
                self.assertEqual(done.returncode, 2)
                self.assertEqual(done.stdout, b"")
