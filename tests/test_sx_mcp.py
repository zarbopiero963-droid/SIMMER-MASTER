import asyncio
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.stdio import stdio_server

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_mcp import (
    BOOK, SINGLE, BookBinding, SingleScenario, book_owner_key, build_isolated_registry, build_isolated_server,
)
from simmer_master.multiprovider.sx_realtime import Lease, TorontoBook
from simmer_master.multiprovider.sx_v3_read import ORIGIN, TORONTO
from test_sx_v3_order_fixture import BINDING, order

HASH = "0x" + "0a" * 32
BOOK_ROW = {"marketHash": HASH, "outcomeOne": [], "outcomeTwo": [], "version": "1"}
POS = {"marketHash": HASH, "market": {}, "totalStake": "1", "maxWin": "2",
       "maxLoss": "1", "isOutcomeOneMaxWin": True}
BALANCE = {"userAddress": "u", "wallet": "w", "tokenAddress": "t", "escrowAddress": "e",
           "availableAmount": "10000000000000000001", "pendingAvailableAmount": "0",
           "escrowedAmount": "0", "pendingEscrowAmount": "0"}
# Pinned examples independent of the runtime registry.
PUBLIC = {
    "get_sports": ("/sports", {}, [{"sportId": 1}]),
    "get_leagues": ("/leagues", {}, []),
    "get_active_leagues": ("/leagues/active", {}, []),
    "get_active_fixtures": ("/fixture/active", {"leagueId": 2}, [{"sportXEventId": "e"}]),
    "get_fixture_status": ("/fixture/status", {"sportXEventIds": ["e"]}, {}),
    "search_events": ("/search", {"query": "test"}, []),
    "get_live_scores": ("/live-scores", {"sportXEventIds": ["e"]}, []),
    "get_active_markets": ("/markets/active", {}, {"markets": []}),
    "find_markets": ("/markets/find", {"marketHashes": [HASH]}, [{"marketHash": HASH}]),
    "get_popular_markets": ("/markets/popular", {}, []),
    "get_metadata_obv3": ("/metadata/obv3", {}, {}),
    "get_public_trades_v3": ("/trades-v3/public", {}, {"trades": []}),
}
MARKET = {
    "get_market_orderbook_snapshot_v3": ("/orderbook-v3/snapshot/market", {"marketHash": HASH}, BOOK_ROW),
    "get_event_orderbook_snapshot_v3": ("/orderbook-v3/snapshot/event", {"eventId": "e"}, {"eventId": "e", "markets": [BOOK_ROW]}),
    "get_best_odds_v3": ("/orders-v3/odds/best", {"marketHashes": HASH}, {"bestOdds": []}),
    "get_public_orders_v3": ("/orders-v3/public", {"marketHash": HASH}, {"orders": []}),
    "get_public_user_orders_v3": ("/orders-v3/public/user", {"userAddress": "u"}, {"orders": []}),
    "get_public_positions_v3": ("/positions-v3/public", {"userAddress": "u", "status": "MATCHED,LOCKED"}, {"positions": [POS]}),
}
ACCOUNT = {
    "get_trades_v3": ("/trades-v3", {}, {"trades": []}),
    "get_fills_v3": ("/fills-v3", {}, {"fills": []}),
    "get_positions_v3": ("/positions-v3", {"status": "SETTLED", "sortBy": "pnl"},
                        {"positions": [dict(POS, netMaxWin="2", pnl="-1")]}),
    "get_ledger_v3": ("/ledger-v3", {}, {"entries": []}),
    "get_user_balance_v3": ("/user/balance-v3", {}, {"balances": [BALANCE]}),
    "get_user_fees_v3": ("/user/fees-v3", {},
                        {"refundFee": None, "makerPayoutFee": "0", "takerPayoutFee": "0.01",
                         "makerParlayPayoutFee": "0.05", "takerParlayPayoutFee": "0.05"}),
}


def transport(cases, log=None):
    data = {x[0]: x[2] for x in cases.values()}

    def read(url, query):
        if log is not None:
            log.append((url, query))
        assert url.startswith(ORIGIN)
        return 200, json.dumps({"status": "success", "data": data[url[len(ORIGIN):]]}).encode()
    return read


def config(mode="all", public=None, scoped=None):
    args = {"profile": TORONTO, "public_transport": public or transport(PUBLIC)}
    if mode != "public":
        args.update(account=BINDING.account,
                    scoped_transport=scoped or transport(MARKET | ACCOUNT),
                    scopes=frozenset({"MARKET_DATA_READ", "ACCOUNT_READ"} if mode == "all" else {"MARKET_DATA_READ"}))
    return args


def book_config(clock):
    owner = book_owner_key(BINDING.account)
    b = TorontoBook(profile=TORONTO, account=owner, market=HASH, event="e", freshness_ms=5)
    gen = b.start(Lease(owner, 50), now=1)
    b.publication(dict(BOOK_ROW, eventId="e"), generation=gen, epoch="e", offset=1, now=2)
    return BookBinding(BINDING.account, b, clock)


def fixture_config(mode):
    if mode == "unencodable":
        # A lone surrogate, valid in JSON escapes and impossible in UTF-8.
        return config("public", transport(PUBLIC | {
            "get_sports": ("/sports", {}, [{"sportId": 1, "label": "a\ud800b"}])}))
    opts = config(mode)
    if mode == "all":
        opts.update(book=book_config(lambda: 3), singles=SingleScenario(BINDING, order(), (), 10, 5))
    return opts


class TestSXMCP(unittest.TestCase):
    def test_scopes_and_isolation(self):
        def fail(*_):
            raise AssertionError("Unexpected call")
        base = build_isolated_registry(**config("public", public=fail))
        self.assertEqual(set(base.dispatch), {"sm_sx_" + s for s in PUBLIC})
        partial = build_isolated_registry(**config("market", public=fail, scoped=lambda *_: fail()))
        self.assertEqual(set(partial.dispatch), {"sm_sx_" + s for s in PUBLIC | MARKET})
        self.assertFalse(partial.accepts("sm_sx_get_user_balance_v3", "inputSchema", {}))
        self.assertFalse(partial.accepts("sm_sx_get_public_orders_v3", "inputSchema", {"marketHash": "bad"}))
        for key, value in (("account", "other"), ("profile", "LIVE"), ("environment", "LIVE"), ("url", "/evil")):
            self.assertFalse(partial.accepts("sm_sx_get_sports", "inputSchema", {key: value}))
        for invalid in (
            {"profile": Profile("sx_bet", Environment.LIVE)}, {"profile": Profile("sim", Environment.SIM)},
            {"account": Account(Profile("sx_bet", Environment.LIVE), "other", "p", "USDC")},
            {"scopes": frozenset({"WALLET_READ"})}, {"scopes": frozenset()},
            {"book": book_config(lambda: 3), "account": replace(BINDING.account, portfolio="other")},
            {"singles": SingleScenario(replace(BINDING, account=replace(BINDING.account, portfolio="other")),
                                      order(), (), 10, 5)},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                build_isolated_registry(**(config() | invalid))
        for changed in (replace(BINDING.account, portfolio="other"), replace(BINDING.account, currency="USD")):
            with self.assertRaises(ValueError):
                replace(book_config(lambda: 3), account=changed)
        b = book_config(lambda: 3)
        table = build_isolated_registry(**(config() | {"book": b}))
        b.book.account = book_owner_key(replace(BINDING.account, portfolio="other"))
        with self.assertRaisesRegex(ValueError, "SX_BOOK_OUT_OF_SCOPE"):
            table.dispatch[BOOK](HASH)

    def test_actual_sdk_discovery_and_all_reads(self):
        async def run(mode):
            path = Path(__file__).resolve()
            opts = StdioServerParameters(command=sys.executable, args=[str(path), "--fixture-server", mode],
                                         env={"PYTHONPATH": str(path.parents[1] / "src"), "PATH": os.defpath})
            async with stdio_client(opts) as (rd, wr), ClientSession(rd, wr) as client:
                await client.initialize()
                found = (await client.list_tools()).tools
                table = PUBLIC if mode == "public" else PUBLIC | MARKET | ACCOUNT
                extra = set() if mode == "public" else {BOOK, SINGLE}
                self.assertEqual({x.name for x in found}, {"sm_sx_" + s for s in table} | extra)
                self.assertTrue(all(x.annotations.read_only_hint and not x.annotations.open_world_hint for x in found))
                for n, (_, args, data) in table.items():
                    result = await client.call_tool("sm_sx_" + n, args)
                    self.assertFalse(result.is_error, (n, result.content))
                    self.assertEqual(result.structured_content["data"], data)
                if extra:
                    book = await client.call_tool(BOOK, {"market_hash": HASH})
                    self.assertEqual(book.structured_content["state"], "STREAM")
                    self.assertEqual((await client.call_tool(SINGLE)).structured_content["authentic"], "NOT_RUN")
                for name, args in (
                    ("sm_sx_create_orders_v3", {}), ("sm_sx_rfq_qa_maker", {"market_hash": HASH}),
                    ("sm_sx_get_sports", {"account": "other"}), ("sm_sx_get_user_proxy", {}),
                    (BOOK, {"market_hash": HASH, "now": 3}), (SINGLE, {"complete": True}),
                ):
                    self.assertTrue((await client.call_tool(name, args)).is_error)
        for mode in ("public", "all"):
            asyncio.run(asyncio.wait_for(run(mode), timeout=30))

    def test_unencodable_provider_text_never_ends_the_process(self):
        async def run():
            path = Path(__file__).resolve()
            opts = StdioServerParameters(command=sys.executable, args=[str(path), "--fixture-server", "unencodable"],
                                         env={"PYTHONPATH": str(path.parents[1] / "src"), "PATH": os.defpath})
            async with stdio_client(opts) as (rd, wr), ClientSession(rd, wr) as client:
                async with asyncio.timeout(20):
                    await client.initialize()
                for name, refused in (("sm_sx_get_sports", True), ("sm_sx_get_leagues", False)):
                    try:
                        async with asyncio.timeout(20):
                            result = await client.call_tool(name, {})
                    except TimeoutError:
                        self.fail("the process no longer answers after the provider text")
                    self.assertEqual(result.is_error, refused, result.content)
                    if refused:
                        self.assertEqual([c.text for c in result.content], ["INVALID_RESPONSE"])
                        self.assertIsNone(result.structured_content)
        asyncio.run(run())

    def test_exact_input_and_query_mapping_then_semantic_rejection(self):
        log = []
        reg = build_isolated_registry(**config(public=transport(PUBLIC, log), scoped=transport(MARKET | ACCOUNT, log)))
        schema = "inputSchema"
        route = "sm_sx_get_active_markets"
        args = {"sportIds": [1, 2], "liveOnly": False, "pageSize": 5, "paginationKey": "a+/="}
        self.assertTrue(reg.accepts(route, schema, args))
        reg.dispatch[route](**args)
        self.assertEqual(log[-1], (ORIGIN + "/markets/active", (("sportIds", "1,2"), ("liveOnly", "false"),
                                                               ("paginationKey", "a+/="), ("pageSize", "5"))))
        with self.assertRaisesRegex(ValueError, "CONFLICTING_MARKET_FILTERS"):
            reg.dispatch["sm_sx_get_positions_v3"](status="SETTLED", marketHash=HASH, eventId="valid")
        self.assertEqual(len(log), 1)
        self.assertFalse(reg.accepts(route, schema, {"pageSize": True}))

    def test_book_freshness_and_fixture_nonmutation(self):
        times = iter((3, 7))
        reg = build_isolated_registry(**(fixture_config("all") | {"book": book_config(lambda: next(times))}))
        self.assertEqual(reg.dispatch[BOOK](HASH)["state"], "STREAM")
        self.assertEqual(reg.dispatch[BOOK](HASH), {"source": "ISOLATED_BOOK", "state": "STALE", "data": None})
        with self.assertRaisesRegex(ValueError, "SX_BOOK_OUT_OF_SCOPE"):
            reg.dispatch[BOOK]("0x" + "3" * 64)
        self.assertEqual(reg.dispatch[SINGLE](), reg.dispatch[SINGLE]())
        self.assertEqual(reg.dispatch[SINGLE]()["locked_or_settled_delta"], "0")

    def test_secrets_precision_and_provider_error_no_echo(self):
        response = (200, b'{"status":"success","data":{"n":0.1234567890123456789012}}')
        log = []
        def callback(*args):
            log.append(args)
            if response is None:
                raise RuntimeError("private callback exception")
            return response
        reg = build_isolated_registry(**config("public", public=callback))
        rd = reg.dispatch["sm_sx_get_metadata_obv3"]
        self.assertEqual(rd()["data"]["n"], "0.1234567890123456789012")
        response = (200, b'{"status":"success","data":{"nested":[{"X-SX-API-Key":"private value"}]}}')
        with self.assertRaisesRegex(ValueError, "^SX_INVALID_RESPONSE$"):
            rd()
        response = (403, b"private error text")
        with self.assertRaisesRegex(ValueError, "^SX_PROVIDER_DENIED$"):
            rd()
        response = None
        with self.assertRaisesRegex(ValueError, "^SX_TRANSPORT_FAILED$"):
            rd()
        self.assertEqual(len(log), 4)


async def server(mode):
    service = build_isolated_server(**fixture_config(mode))
    assert "simmer_master.multiprovider.sx_rfq_qa" not in sys.modules
    async with stdio_server() as (rd, wr):
        await service.run(rd, wr, service.create_initialization_options())


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture-server":
        asyncio.run(server(sys.argv[2]))
    else:
        unittest.main()
