"""P2 acceptance gaps: no fallback on failure, MCP provenance, real process start."""
import asyncio
import json
import os
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import MagicMock, patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_wire_clients import create_connected_server_and_client_session
from simmer_master.multiprovider import kalshi_public as kalshi
from simmer_master.multiprovider import polymarket_public as poly
from simmer_master.multiprovider import production_public as p2
from simmer_master.multiprovider import production_public_stdio as stdio
from simmer_master.multiprovider.production_public_stdio import build_server
from simmer_master.multiprovider.sx_production_projection import NAMES
from test_kalshi_public_r104 import EVENT, MARKET, SERIES
from test_p2_production_public import NOW, Scripted, meta, sx_envelope
from test_polymarket_public import CONDITION, book, market_row

MODULE = "simmer_master.multiprovider.production_public_stdio"
HASH = "0x" + "ab" * 32
TICKER = MARKET["ticker"]
INSTRUMENT = {"version": "v2", "condition": CONDITION, "asset_id": "56"}
# One valid call for each of the 27 tools, with the URL of the requested read.
SX, KALSHI = p2.SX_ORIGIN, kalshi.ROOTS[kalshi.PRODUCTION_PUBLIC]
CALLS = {
    "sx_bet": {"get_sports": ({}, SX + "/sports"), "get_leagues": ({}, SX + "/leagues"),
               "get_active_leagues": ({}, SX + "/leagues/active"),
               "get_active_fixtures": ({"leagueId": 2}, SX + "/fixture/active"),
               "get_fixture_status": ({"sportXEventIds": ["e"]}, SX + "/fixture/status"),
               "get_live_scores": ({"sportXEventIds": ["e"]}, SX + "/live-scores"),
               "search_events": ({"query": "term"}, SX + "/search"),
               "get_active_markets": ({}, SX + "/markets/active"),
               "find_markets": ({"marketHashes": [HASH]}, SX + "/markets/find"),
               "get_popular_markets": ({}, SX + "/markets/popular"),
               "get_public_trades_v3": ({}, SX + "/trades-v3/public"),
               "get_metadata_obv3": ({}, SX + "/metadata/obv3")},
    "kalshi": {"get_series_list": ({}, KALSHI + "/series"),
               "get_series": ({"series_ticker": "S"}, KALSHI + "/series/S"),
               "get_events": ({}, KALSHI + "/events"), "get_event": ({"event_ticker": "E"}, KALSHI + "/events/E"),
               "get_markets": ({}, KALSHI + "/markets"),
               "get_market": ({"ticker": TICKER}, KALSHI + "/markets/" + TICKER),
               "get_market_orderbook": ({"ticker": TICKER}, KALSHI + "/markets/" + TICKER + "/orderbook"),
               "get_trades": ({}, KALSHI + "/markets/trades")},
    "polymarket": {"events": ({}, poly.GAMMA + "/events/keyset"), "markets": ({}, poly.GAMMA + "/markets/keyset"),
                   "book": (INSTRUMENT, poly.CLOB + "/book"),
                   "price": ({**INSTRUMENT, "side": "BUY"}, poly.CLOB + "/price"),
                   "trades": ({"condition": CONDITION}, poly.DATA + "/v2/trades"),
                   "resolution": ({"condition": CONDITION}, poly.ROUTES["resolution"])},
    "simmer": {"health": ({}, p2.SIMMER_HEALTH)},
}
READ_ERRORS = {"kalshi": kalshi.ReadError, "polymarket": poly.ReadError}


def preliminary(provider, op):
    """The read a tool needs before the requested one, with a valid answer."""
    if provider == "sx_bet" and op != "get_metadata_obv3":
        return SX + "/metadata/obv3", meta()
    if provider == "polymarket" and op in {"book", "price"}:
        return poly.GAMMA + "/markets/keyset", (200, {"markets": [market_row()]})
    return None


def reader(provider, transport):
    if provider == "kalshi":
        return p2.KalshiProductionPublicRead(kalshi.PRODUCTION_PUBLIC, transport, lambda: NOW)
    return {"sx_bet": p2.SXMainnetPublicRead, "simmer": p2.SimmerProductionPublicRead,
            "polymarket": poly.PolymarketProductionPublicRead}[provider](transport, lambda: NOW)


def tool(provider, op):
    return f"sm_prod_public_{provider}_{op}"


def no_network():
    """Fail, and record, any request outside the injected transport."""
    return (patch.object(httpx, "Client", side_effect=AssertionError("network")),
            patch("socket.getaddrinfo", side_effect=AssertionError("network")))


class NoFallbackTests(IsolatedAsyncioTestCase):
    async def test_failed_read_is_never_repeated_or_replaced(self):
        failures = ((503, "PROVIDER_UNAVAILABLE"), (403, "PROVIDER_DENIED"), (500, "PROVIDER_HTTP_ERROR"),
                    (404, "PROVIDER_NOT_FOUND"), ("malformed", "INVALID_RESPONSE"),
                    ("os", "TRANSPORT_FAILED"), ("timeout", "TRANSPORT_TIMEOUT"))
        requested = 0
        for provider, calls in CALLS.items():
            script, seen = [], []

            def transport(method, url, pairs):
                seen.append((method, url))
                # Past the scripted failure every answer is HTTP 200; a repeated
                # or replacement read is caught by the exact list of URLs.
                step = script.pop(0) if script else (200, {})
                if step == "os":
                    raise OSError
                if step == "malformed":
                    return 200, b"not json"
                if step == "timeout":
                    raise READ_ERRORS.get(provider, p2.ReadError)("TRANSPORT_TIMEOUT")
                return (step, b"") if type(step) is int else (step[0], json.dumps(step[1]).encode())

            server = build_server(reader(provider, transport))
            client_guard, dns_guard = no_network()
            with client_guard as http, dns_guard as dns:
                async with create_connected_server_and_client_session(server) as client:
                    self.assertEqual({t.name for t in (await client.list_tools()).tools},
                                     {tool(provider, op) for op in calls})
                    for op, (args, url) in calls.items():
                        first = preliminary(provider, op)
                        stages = [([], [url])] if first is None else [([], [first[0]]), ([first[1]], [first[0], url])]
                        for answers, expected in stages:
                            for failure, code in failures:
                                with self.subTest(provider=provider, op=op, code=code, reads=len(expected)):
                                    script[:] = [*answers, failure]
                                    seen.clear()
                                    result = await client.call_tool(tool(provider, op), args)
                                    self.assertTrue(result.is_error)
                                    self.assertEqual(result.content[0].text, code)
                                    self.assertIsNone(result.structured_content)
                                    self.assertEqual(seen, [("GET", u) for u in expected])
                        requested += seen[-1] == ("GET", url)
            http.assert_not_called()
            dns.assert_not_called()
        self.assertEqual(requested, 27)


class ProvenanceTests(IsolatedAsyncioTestCase):
    CASES = (("sx_bet", "get_sports", "getSports", "SX_MAINNET_PUBLIC_INJECTED",
              (meta(), (200, sx_envelope([{"sportId": 1}])))),
             ("kalshi", "get_market", "GetMarket", "KALSHI_PUBLIC_REST_INJECTED", ((200, {"market": MARKET}),)),
             ("polymarket", "book", "book", "POLYMARKET_PUBLIC_REST_INJECTED",
              ((200, {"markets": [market_row()]}), (200, book()))),
             ("simmer", "health", "health", "SIMMER_PUBLIC_INJECTED", ((200, {}),)))

    async def test_result_names_provider_source_operation_and_receipt_time(self):
        for provider, op, operation, source, responses in self.CASES:
            with self.subTest(provider=provider):
                server = build_server(reader(provider, Scripted(*responses)))
                async with create_connected_server_and_client_session(server) as client:
                    result = await client.call_tool(tool(provider, op), CALLS[provider][op][0])
                self.assertFalse(result.is_error, result.content)
                self.assertEqual({k: v for k, v in result.structured_content.items() if k != "data"},
                                 {"provider": provider, "environment": "LIVE", "operation": operation,
                                  "source": source, "received_at": NOW.isoformat(), "execution": "DISABLED",
                                  "certification": "NOT_RUN", "next_cursor": None,
                                  "coverage": "NON_ATOMIC_PROVIDER_PAGE; NOT_COMPLETE_SNAPSHOT",
                                  "filter_evidence": {}})

    async def test_failure_after_a_success_never_returns_the_earlier_data(self):
        for provider, op, _, _, responses in self.CASES:
            with self.subTest(provider=provider):
                # The failing answer is the requested read, after its preliminary.
                transport = Scripted(*responses, *responses[:-1], (503, {}))
                async with create_connected_server_and_client_session(build_server(reader(provider, transport))) as client:
                    args = CALLS[provider][op][0]
                    self.assertFalse((await client.call_tool(tool(provider, op), args)).is_error)
                    result = await client.call_tool(tool(provider, op), args)
                self.assertTrue(result.is_error)
                self.assertEqual(result.content[0].text, "PROVIDER_UNAVAILABLE")
                self.assertIsNone(result.structured_content)
                self.assertFalse(transport.responses)


class KalshiSeriesTests(IsolatedAsyncioTestCase):
    async def call(self, body, op="get_series_list", args=None):
        server = build_server(reader("kalshi", lambda *_: (200, json.dumps(body).encode())))
        async with create_connected_server_and_client_session(server) as client:
            return await client.call_tool(tool("kalshi", op), args or {})

    async def test_null_tags_reach_the_client_as_null(self):
        rows = [SERIES, SERIES | {"ticker": "NOTAGS", "tags": None}]
        result = await self.call({"series": rows})
        self.assertFalse(result.is_error, result.content)
        self.assertEqual([r["tags"] for r in result.structured_content["data"]["series"]], [[], None])
        self.assertEqual([r["tags"] for r in json.loads(result.content[0].text)["data"]["series"]], [[], None])
        result = await self.call({"series": rows[1]}, "get_series", {"series_ticker": "NOTAGS"})
        self.assertIsNone(result.structured_content["data"]["series"]["tags"])

    async def test_line_breaks_reach_the_client_unchanged(self):
        text = "First\nsecond\tcolumn\r\nend"
        result = await self.call({"market": MARKET | {"rules_primary": text}}, "get_market", {"ticker": TICKER})
        self.assertFalse(result.is_error, result.content)
        for data in (result.structured_content, json.loads(result.content[0].text)):
            self.assertEqual(data["data"]["market"]["rules_primary"], text)

    async def test_one_sx_name_with_a_tab_does_not_hide_the_whole_list(self):
        # Shape read from the provider on 2026-12-25: one label in 1905 ends with a tab.
        rows = [{"leagueId": 1, "label": "NBA", "sportId": 1, "active": True},
                {"leagueId": 10008, "label": "Sail GP (Outright Winner)\t", "sportId": 29, "active": True}]

        async def ask(op, args, data):
            answers = Scripted(meta(), (200, sx_envelope(data)))
            async with create_connected_server_and_client_session(build_server(reader("sx_bet", answers))) as client:
                return await client.call_tool(tool("sx_bet", op), args)

        result = await ask("get_leagues", {}, rows)
        self.assertFalse(result.is_error, result.content)
        for answer in (result.structured_content, json.loads(result.content[0].text)):
            self.assertEqual(answer["data"], rows)
        market = {"marketHash": HASH, "leagueLabel": "a\tb", "teamOneName": "c\r\nd", "group1": "e\n"}
        fixture = {"eventId": "e", "leagueId": 2, "participants": ["f\tg"], "participantOneName": "f\tg"}
        for op, args, data in (("get_popular_markets", {}, [market]),
                               ("get_active_fixtures", {"leagueId": 2}, [fixture])):
            with self.subTest(op=op):
                result = await ask(op, args, data)
                self.assertFalse(result.is_error, result.content)
                self.assertEqual(result.structured_content["data"], data)
        # Other control characters, and any break inside an identifier, stay refused.
        for op, data in [("get_leagues", [rows[0] | {"label": f"a{c}b"}]) for c in "\0\x0b\x1b\x7f"] + [
                ("get_popular_markets", [market | {"sportXeventId": "e\t"}]),
                ("get_popular_markets", [market | {"status": "ACTIVE\n"}])]:
            with self.subTest(op=op, data=data):
                self.assertEqual([c.text for c in (await ask(op, {}, data)).content], ["INVALID_RESPONSE"])

    def test_only_display_names_may_contain_breaks(self):
        self.assertEqual(NAMES, {"label", "leagueLabel", "sportLabel", "outcomeLabel", "outcomeOneName",
                                 "outcomeTwoName", "outcomeVoidName", "teamOneName", "teamTwoName",
                                 "participantOneName", "participantTwoName", "group1", "group2"})

    async def test_oversized_answer_keeps_the_legacy_client_error(self):
        with patch.object(kalshi, "MAX_RESPONSE", 8):
            result = await self.call({"series": [SERIES]})
        self.assertTrue(result.is_error)
        self.assertEqual([c.text for c in result.content], ["INVALID_RESPONSE"])
        self.assertIsNone(result.structured_content)


class UnencodableTextTests(IsolatedAsyncioTestCase):
    """JSON escapes can carry a lone surrogate, which UTF-8 cannot encode."""
    SCRIPT = """
import asyncio, json, sys
sys.path[:0] = %r
from test_p2_acceptance import build_server, reader, stdio
answers = json.loads(%r)
def transport(method, url, pairs):
    status, body = answers.pop(0)
    return status, json.dumps(body).encode()
stdio.build_server = lambda _: build_server(reader(%r, transport))
asyncio.run(stdio._serve(None))
"""

    async def test_process_refuses_the_answer_and_keeps_serving(self):
        series = [200, {"series": [SERIES]}]
        bad_title = [200, {"series": [SERIES | {"title": "a\ud800b"}]}]
        sports = [200, sx_envelope([{"sportId": 1, "label": "ok"}])]
        bad_label = [200, sx_envelope([{"sportId": 1, "label": "a\udfffb"}])]
        metadata = list(meta())
        for provider, op, answers, expected in (
                ("kalshi", "get_series_list", [bad_title, series], [True, False]),
                ("sx_bet", "get_sports", [metadata, bad_label, metadata, sports], [True, False])):
            with self.subTest(provider=provider):
                paths = [str(Path(__file__).parent), str(Path(stdio.__file__).parents[2])]
                script = self.SCRIPT % (paths, json.dumps(answers), provider)
                spec = StdioServerParameters(command=sys.executable, args=["-c", script])
                async with stdio_client(spec) as (read, write):
                    async with ClientSession(read, write) as client:
                        async with asyncio.timeout(20):
                            await client.initialize()
                        for refused in expected:
                            try:
                                async with asyncio.timeout(20):
                                    result = await client.call_tool(tool(provider, op), {})
                            except TimeoutError:
                                self.fail("the process no longer answers after the provider text")
                            self.assertEqual(result.is_error, refused, result.content)
                            if refused:
                                self.assertEqual([c.text for c in result.content], ["INVALID_RESPONSE"])
                                self.assertIsNone(result.structured_content)


    async def test_refused_page_never_displaces_a_valid_cursor(self):
        def page(ticker, title="ok", cursor="next"):
            return 200, {"events": [EVENT | {"event_ticker": ticker, "title": title, "markets": []}],
                         "milestones": [], "cursor": cursor}
        answers = Scripted(page("A1"), page("B1"), *[page("C1", "a\ud800b")] * 3, page("A2", cursor=""))
        server = build_server(reader("kalshi", answers))
        events = tool("kalshi", "get_events")
        with patch.object(stdio, "MAX_CURSORS", 2):
            async with create_connected_server_and_client_session(server) as client:
                held = [(await client.call_tool(events, {})).structured_content["next_cursor"] for _ in range(2)]
                for _ in range(3):
                    self.assertEqual([c.text for c in (await client.call_tool(events, {})).content],
                                     ["INVALID_RESPONSE"])
                # Two walks fill the store: a third entry would evict the oldest.
                result = await client.call_tool(events, {"cursor": held[0]})
                self.assertFalse(result.is_error, result.content)
                self.assertEqual(result.structured_content["data"]["events"][0]["event_ticker"], "A2")


class DirectTransportTests(TestCase):
    """The pinned transports with the HTTP client replaced: nothing is sent."""
    PROFILES = (
        (p2.SX_MAINNET, "getMetadataObv3", {}, "SX_MAINNET_PUBLIC", meta()[1], p2._sx_get, SX + "/metadata/obv3"),
        (kalshi.PRODUCTION_PUBLIC, "GetMarket", {"ticker": TICKER}, "KALSHI_PUBLIC_REST", {"market": MARKET},
         p2._kalshi_get, KALSHI + "/markets/" + TICKER),
        (poly.PRODUCTION_PUBLIC, "markets", {"version": "v2"}, "POLYMARKET_PUBLIC_REST",
         {"markets": [market_row()]}, poly._production_get, poly.GAMMA + "/markets/keyset"),
        (p2.SIMMER_PRODUCTION, "health", {}, "SIMMER_PUBLIC", {}, p2._simmer_get, p2.SIMMER_HEALTH))

    def http(self, status, body=b""):
        response = MagicMock(status_code=status, headers={})
        response.iter_raw.return_value = [body]
        client = MagicMock()
        client.return_value.__enter__.return_value.stream.return_value.__enter__.return_value = response
        return client

    def test_https_label_clock_and_exact_headers_for_every_profile(self):
        for profile, op, args, label, body, _, url in self.PROFILES:
            with self.subTest(provider=profile.provider):
                raw = json.dumps(body).encode()
                client = self.http(200, raw)
                direct = p2.direct_reader(profile)
                # A credential in the environment must not reach the request.
                with patch.object(httpx, "Client", client), \
                        patch.dict(os.environ, {"SIMMER_API_KEY": "synthetic-not-a-key"}):
                    before = datetime.now(timezone.utc)
                    snap = direct.read(op, **args)
                    after = datetime.now(timezone.utc)
                self.assertEqual(snap.source, label + "_HTTPS")
                self.assertTrue(before <= snap.received_at <= after)
                self.assertEqual(client.call_count, 1)
                options = client.call_args.kwargs
                self.assertEqual(options["headers"], {"Accept": "application/json", "Accept-Encoding": "identity"})
                self.assertEqual(options.keys(), {"verify", "trust_env", "follow_redirects", "timeout", "headers"})
                stream = client.return_value.__enter__.return_value.stream
                self.assertEqual(stream.call_args.args, ("GET", url))
                self.assertEqual(stream.call_args.kwargs.keys(), {"params", "extensions"})
                # Local hook of the total deadline: nothing more is sent.
                self.assertEqual(stream.call_args.kwargs["extensions"].keys(), {"trace"})
                self.assertNotIn("synthetic-not-a-key", str(client.mock_calls))
                other = reader(profile.provider, p2.RateLimitedGET(lambda *_: (200, raw)))
                self.assertEqual(other.read(op, **args).source, label + "_INJECTED")

    def test_receipt_time_is_read_after_the_answer(self):
        for profile, op, args, _, body, *_ in self.PROFILES:
            with self.subTest(provider=profile.provider):
                order = []

                def transport(method, url, pairs):
                    order.append("answer")
                    return 200, json.dumps(body).encode()

                def clock():
                    order.append("clock")
                    return NOW

                factory = {"kalshi": lambda: p2.KalshiProductionPublicRead(profile, transport, clock),
                           "polymarket": lambda: poly.PolymarketProductionPublicRead(transport, clock),
                           "sx_bet": lambda: p2.SXMainnetPublicRead(transport, clock),
                           "simmer": lambda: p2.SimmerProductionPublicRead(transport, clock)}[profile.provider]
                factory().read(op, **args)
                self.assertEqual(order, ["answer", "clock"])

    def test_pinned_transport_sends_a_failed_request_once(self):
        for profile, *_, get, url in self.PROFILES:
            for failure in (403, 404, 500, 503, httpx.ReadTimeout("t"), httpx.ConnectError("c")):
                with self.subTest(provider=profile.provider, failure=str(failure)):
                    client = self.http(failure)
                    if type(failure) is not int:
                        client.return_value.__enter__.return_value.stream.side_effect = failure
                    # Wrapped as in production, where the gate must not repeat either.
                    gated = p2.RateLimitedGET(get)
                    with patch.object(httpx, "Client", client):
                        if type(failure) is int:
                            self.assertEqual(gated("GET", url, ()), (failure, b""))
                        else:
                            with self.assertRaises(ValueError):
                                gated("GET", url, ())
                    self.assertEqual(client.call_count, 1)
                    self.assertEqual(client.return_value.__enter__.return_value.stream.call_count, 1)

    def test_size_limits_have_their_reviewed_values(self):
        # A change here is a security decision, not a refactoring.
        self.assertEqual((p2.sx.MAX_RESPONSE_BYTES, kalshi.MAX_RESPONSE, poly.MAX_BYTES, stdio.MAX_OUTPUT),
                         (8 << 20, 16 << 20, 8 << 20, 2 << 20))

    def test_streaming_stops_at_the_limit_with_the_same_public_code(self):
        limits = {"sx_bet": patch.object(p2.sx, "MAX_RESPONSE_BYTES", 8),
                  "kalshi": patch.object(kalshi, "MAX_RESPONSE", 8),
                  "polymarket": patch.object(poly, "MAX_BYTES", 8), "simmer": None}
        for profile, *_, get, url in self.PROFILES:
            limit, limiter = (65536, nullcontext()) if profile.provider == "simmer" else (8, limits[profile.provider])
            with self.subTest(provider=profile.provider), limiter:
                read = []

                def chunks():
                    for part in (b"x" * limit, b"x", b"never read"):
                        read.append(len(part))
                        yield part

                client = self.http(200)
                response = client.return_value.__enter__.return_value.stream.return_value.__enter__.return_value
                response.iter_raw.return_value = chunks()
                with patch.object(httpx, "Client", client), self.assertRaises(ValueError) as error:
                    get("GET", url, ())
                self.assertEqual(error.exception.code, "INVALID_RESPONSE")
                # Polymarket keeps its own reader unchanged, without the local cause.
                self.assertEqual(getattr(error.exception, "detail", None),
                                 None if profile.provider == "polymarket" else "RESPONSE_TOO_LARGE")
                self.assertEqual(read, [limit, 1])
                with patch.object(httpx, "Client", self.http(200, b"x" * limit)):
                    self.assertEqual(get("GET", url, ()), (200, b"x" * limit))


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
                async with asyncio.timeout(60), stdio_client(params) as (read, write), \
                        ClientSession(read, write) as client:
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
