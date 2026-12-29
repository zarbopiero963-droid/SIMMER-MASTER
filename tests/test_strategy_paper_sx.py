"""SX Bet in PAPER, over the real reader, engine and program; the answers of the provider are made here."""
import asyncio
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from fractions import Fraction as F
import io
import itertools
import json
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from simmer_master import strategy_paper_leagues as leagues
from simmer_master import strategy_paper_service as service
from simmer_master.multiprovider import production_public as public
from simmer_master.multiprovider import sx_paper_read as sx
from simmer_master.multiprovider.production_public import ReadError
from simmer_master.strategy_paper_service import ServiceError, SXBetSource, SXTorontoSource, operate
from test_strategy_paper import CHEAP, branch, cond, recipe
from test_strategy_paper_service import FAST, ServiceCase, now

A, B = "0x" + "a" * 64, "0x" + "b" * 64
ONE, TWO = "sx.one." + A, "sx.two." + A
KEY = "read-key-0123456789"
CHAINS = {"SX_BET": 4162, "SX_BET_TORONTO": 79479957}


def level(percent, usdc):
    return {"percentageOdds": str(int(F(percent) * 10**18)), "size": str(int(F(usdc) * 10**6)), "newestOrderCreatedAtMs": 5}


def row(market=A, **changes):
    return {"status": "ACTIVE", "marketHash": market, "outcomeOneName": "Over 2.5", "outcomeTwoName": "Under 2.5", "outcomeVoidName": "NO_GAME_OR_EVEN",
            "type": 2, "gameTime": 2000, "line": 2.5, "sportXeventId": "L1", "sportId": 5, "leagueId": 30, "liveEnabled": True, "mainLine": True,
            "isQuarterLineMarket": False} | changes


class SXWorld:
    """The provider behind the real reader. Tests change the fields."""

    def __init__(self, provider="SX_BET"):
        self.provider, self.origin = provider, sx.ENVIRONMENTS[provider][0]
        self.http, self.asked, self.pages, self.rows = Counter(), [], None, {A: row()}
        # 48% is asked for "one" (resting on two at 52), 45% is bid for it.
        self.one, self.two, self.versions, self.later = [level(45, 9)], [level(52, 13)], ["001"], None
        self.meta = {"chainId": CHAINS[provider], "domain": {"chainId": CHAINS[provider]}, "activeAsset": {"decimals": 6}}

    def __call__(self, method, url, pairs):
        assert method == "GET" and url.startswith(self.origin)
        path, values = url.removeprefix(self.origin), dict(pairs)
        self.asked.append((path, values))
        if self.http[path]:
            return self.http[path], b""
        if path == "/metadata/obv3":
            data = self.meta
        elif path == "/markets/find":
            data = [self.rows[values["marketHashes"]]] if self.rows.get(values["marketHashes"]) else []
        elif path == "/markets/active":
            data = self.pages[values.get("paginationKey", "")]
        else:
            assert path == "/orderbook-v3/snapshot/market"
            version = self.versions.pop(0) if len(self.versions) > 1 else self.versions[0]
            odd = self.later and sum(name == path for name, _ in self.asked) % 2 == 0
            data = {"marketHash": values["marketHash"], "version": version, "outcomeOne": self.one, "outcomeTwo": self.later if odd else self.two}
        return 200, json.dumps({"status": "success", "data": data}).encode()

    def reader(self, priced=True):
        return sx.SXPaperRead(self.provider, self, self, priced)

    def paths(self):
        return [path for path, _ in self.asked]


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.world = SXWorld()

    def test_the_official_example_of_the_book(self):
        """docs.sx.bet, "The order book": what a taker of each outcome can bet, in USDC."""
        self.world.one = [level(52, 2), level("51.5", 1), level(50, 3)]
        self.world.two = [level("46.75", 1), level(46, 3), level(42, 1)]
        version, one, two = self.world.reader().book(A)
        self.assertEqual(version, "001")
        self.assertEqual([price for price, _ in one[0]], ["0.52", "0.515", "0.5"])
        self.assertEqual([price for price, _ in one[1]], ["0.5325", "0.54", "0.58"])  # to bet one: against who rests on two
        self.assertEqual([price for price, _ in two[1]], ["0.48", "0.485", "0.5"])
        self.assertEqual(two[0], tuple(zip(("0.4675", "0.46", "0.42"), [quantity for _, quantity in one[1]])))
        for asks, usdc in ((one[1], ("1.139037", "3.521739", "1.380952")), (two[1], ("1.846153", "0.941747", "3"))):
            for (price, quantity), expected in zip(asks, usdc, strict=True):
                self.assertAlmostEqual(float(F(price) * F(quantity)), float(expected), places=5)
        self.assertEqual(one[0][0][1], "3.846153")  # 2 USDC at 0.52 win 3.846153 shares, never rounded up

    def test_an_empty_side_and_dust(self):
        self.world.one, self.world.two = [], [{"percentageOdds": "90000000000000000000", "size": "0"}, level(10, 1)]
        _, one, two = self.world.reader().book(A)
        self.assertEqual((one[0], two[1], one[1], two[0]), ((), (), (("0.9", "10.000000"),), (("0.1", "10.000000"),)))

    def test_a_level_that_is_not_one_is_refused(self):
        for change in ({"percentageOdds": "0"}, {"percentageOdds": str(10**20)}, {"percentageOdds": "-5"}, {"percentageOdds": "5.5"},
                       {"percentageOdds": "50000000000000000001"}, {"size": "-1"}, {"size": "1.5"}, {"size": "9" * 25}, {"size": None}):
            with self.subTest(change), self.assertRaisesRegex(ReadError, "^INVALID_RESPONSE$"):
                self.world.one = [level(50, 1) | change]
                self.world.reader().book(A)
        self.world.one = [{"percentageOdds": "50000000000000000000", "size": "1000000"}]  # the time of the order is optional
        self.assertEqual(self.world.reader().book(A)[1][0], (("0.5", "2.000000"),))

    def test_the_network_is_proven_once_and_before_anything_else(self):
        reader = self.world.reader()
        reader.book(A), reader.market(A)
        self.assertEqual(self.world.paths(), ["/metadata/obv3", "/orderbook-v3/snapshot/market", "/markets/find"])
        for change, code in (({"chainId": 79479957}, "CHAIN_MISMATCH"), ({"domain": {"chainId": 1}}, "CHAIN_MISMATCH"), ({"domain": None}, "CHAIN_MISMATCH"),
                             ({"chainId": True}, "CHAIN_MISMATCH"), ({"activeAsset": {"decimals": 18}}, "ASSET_UNSUPPORTED"), ({"activeAsset": None}, "ASSET_UNSUPPORTED")):
            with self.subTest(change):
                world = SXWorld()
                world.meta |= change
                for call in (lambda r: r.book(A), lambda r: r.market(A)):
                    with self.assertRaisesRegex(ReadError, f"^{code}$"):
                        call(world.reader())
                self.assertEqual(set(world.paths()), {"/metadata/obv3"})

    def test_another_market_or_operation_is_refused(self):
        with patch.object(self.world, "rows", {A: row(B)}), self.assertRaisesRegex(ReadError, "^MARKET_OUTSIDE_PARENT$"):
            self.world.reader().market(A)
        self.assertIsNone(self.world.reader().market(B))
        answer = json.dumps({"status": "success", "data": {"marketHash": B, "version": "1", "outcomeOne": [], "outcomeTwo": []}}).encode()
        reader = sx.SXPaperRead("SX_BET", lambda *_: (200, answer), self.world, True)
        with self.assertRaisesRegex(ReadError, "^MARKET_OUTSIDE_PARENT$"):
            reader.book(A)
        for call in (lambda: reader.read("getOrdersV3"), lambda: reader.read(sx.BOOK, marketHash=A), lambda: reader.read("getUserBalanceV3"),
                     lambda: self.world.reader(False).book(A)):
            with self.assertRaisesRegex(ReadError, "^OPERATION_NOT_AVAILABLE$"):
                call()


class ListTests(unittest.TestCase):
    def test_a_list_with_a_wrong_or_repeated_number_is_refused(self):
        def ask(operation, rows):
            world = SXWorld()
            def http(method, url, pairs):
                return world(method, url, pairs) if url.endswith("/metadata/obv3") else (200, json.dumps({"status": "success", "data": rows}).encode())
            return sx.SXPaperRead("SX_BET", http, http, True).read(operation).data
        for operation, key in (("getSports", "sportId"), ("getActiveLeagues", "leagueId")):
            good = {"label": "Name", "sportId": 5, "leagueId": 30}
            self.assertEqual([row[key] for row in ask(operation, [good, good | {key: 31}])], [30 if key == "leagueId" else 5, 31])
            for rows in ([good, good], [good | {key: -1}], [{name: value for name, value in good.items() if name != key}]):
                with self.subTest(operation, rows=rows), self.assertRaises(ReadError):
                    ask(operation, rows)


class TransportTests(unittest.TestCase):
    """The real transport, over a client that answers here."""

    def ask(self, provider, key, path, *, origin=None, method="GET", body=b"{}", status=200):
        self.seen, real = [], httpx.Client

        def answer(request):
            self.seen.append(request)
            return httpx.Response(status, headers={"location": "https://other.example/"} if status != 200 else {}, stream=httpx.ByteStream(body))
        with patch.object(public.httpx, "Client", lambda **kw: real(**{**kw, "transport": httpx.MockTransport(answer), "verify": True})):
            return sx._get(provider, key)(method, (origin or sx.ENVIRONMENTS[provider][0]) + path, ())

    def test_the_key_goes_with_the_book_and_with_nothing_else(self):
        for provider, host in (("SX_BET", "api.sx.bet"), ("SX_BET_TORONTO", "api.toronto.sx.bet")):
            self.ask(provider, KEY, "/orderbook-v3/snapshot/market")
            self.assertEqual((self.seen[0].headers["x-sx-api-key"], self.seen[0].url.host, self.seen[0].method), (KEY, host, "GET"))
            for name in sx.PUBLIC:
                self.ask(provider, KEY, sx.ROUTES[name][0])
                self.assertNotIn("x-sx-api-key", self.seen[0].headers)

    def test_everything_else_is_refused_before_the_network(self):
        toronto = sx.ENVIRONMENTS["SX_BET_TORONTO"][0]
        for kw in ({"path": "/orders-v3"}, {"path": "/user/balance-v3"}, {"path": "/orderbook-v3/snapshot/event"}, {"path": "/orders-v3", "method": "POST"},
                   {"path": "/markets/find", "method": "POST"}, {"path": "/orderbook-v3/snapshot/market", "method": "DELETE"},
                   {"path": "/orderbook-v3/snapshot/market", "origin": toronto}, {"path": "/orderbook-v3/snapshot/market", "key": None}):
            with self.subTest(kw), self.assertRaisesRegex(ReadError, "^TRANSPORT_DENIED$"):
                self.ask("SX_BET", **{"key": KEY, **kw})
            self.assertEqual(self.seen, [])

    def test_the_key_never_follows_a_redirect(self):
        for status in (301, 302, 303, 307, 308):
            with self.subTest(status):
                try:
                    self.assertNotEqual(self.ask("SX_BET", KEY, "/orderbook-v3/snapshot/market", status=status)[0], 200)
                except ReadError:
                    pass
                self.assertEqual([request.url.host for request in self.seen], ["api.sx.bet"])

    def test_a_key_that_comes_back_is_not_passed_on(self):
        with self.assertRaisesRegex(ReadError, "^SECRET_IN_RESPONSE$") as caught:
            self.ask("SX_BET", KEY, "/markets/find", body=f'"{KEY}"'.encode())
        self.assertNotIn(KEY, repr(caught.exception))

    def test_one_pause_holds_both_channels_and_no_key_is_shown(self):
        reader = sx.SXPaperRead.direct("SX_BET", KEY)
        self.assertNotIn(KEY, repr(reader))
        self.assertTrue(reader.priced)
        self.assertFalse(sx.SXPaperRead.direct("SX_BET").priced)
        reader.books._pause(60)
        with self.assertRaisesRegex(ReadError, "^PROVIDER_RATE_LIMIT$"):
            reader.market(A)


class SourceTests(ServiceCase):
    def setUp(self):
        super().setUp()
        self.sx = SXWorld()

    def add_sx(self, engine, name="s", token=ONE, *, rules=None, provider="SX_BET", start=True, **kw):
        market = "m-" + token[:6].replace(".", "")
        operate(engine, provider, {"action": "add_market", "market": market, "token": token, "reference": {"market": A}}, now=now())
        operate(engine, provider, {"action": "create", "strategy": name, "token": token, "budget": "10", "max_quantity": "20", "max_positions": 1,
                                   "recipe": recipe(*(rules or [branch(CHEAP)]), market=market), **kw}, now=now())
        if start:
            operate(engine, provider, {"action": "start", "strategy": name}, now=now())

    def program_of(self, engine, provider="SX_BET", reader="priced"):
        program = service.PaperService({"sx": (provider, 60000, engine)}, poll_ms=1000,
                                       readers={provider: self.sx.reader(reader == "priced")} if reader else {})
        program.poll, self.program = FAST, program
        return program

    async def result(self, engine, **settled):
        self.sx.rows[A] |= {"status": "INACTIVE", "reportedDate": 9, **settled}
        await self.until(lambda: self.strategy(engine)["state"] == "STOPPED")

    async def test_both_outcomes_trade_and_the_result_pays_the_right_one(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine)
        self.add_sx(engine, "two", TWO, rules=[branch(cond("LTE", 600000))])
        async with self.running(self.program_of(engine)):
            await self.until(lambda: self.strategy(engine)["quantity"] == self.strategy(engine, "two")["quantity"] == "2")
            self.assertEqual((F(self.strategy(engine)["basis"]), F(self.strategy(engine, "two")["basis"])), (F("0.96"), F("1.1")))
            await self.result(engine, outcome=1)
        self.assertEqual((F(self.strategy(engine)["realized_net"]), F(self.strategy(engine, "two")["realized_net"])), (F("1.04"), F("-1.1")))
        evidence = engine._ledger.receipt(1)["source_evidence"]
        self.assertEqual((evidence["kind"], evidence["source"], evidence["market"]), ("PUBLIC_POLL_V1", "SX_BET_REST", A))
        engine._ledger.audit()

    async def test_outcome_two_and_a_void(self):
        for outcome, change in ((2, "-0.96"), (0, "0")):
            with self.subTest(outcome):
                self.sx = SXWorld()
                engine = self.open("SX_BET", f"sx{outcome}")
                self.add_sx(engine)
                async with self.running(self.program_of(engine)):
                    await self.until(lambda: self.strategy(engine)["quantity"] == "2")
                    await self.result(engine, outcome=outcome)
                self.assertEqual(F(self.strategy(engine)["realized_net"]), F(change))
                self.assertEqual(self.strategy(engine)["quantity"], "0")

    async def test_a_market_closed_without_a_usable_result_holds_the_position(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine)
        with patch.object(service, "_RESULT_EVERY_S", 0):
            async with self.running(self.program_of(engine)):
                await self.until(lambda: self.strategy(engine)["quantity"] == "2")
                self.sx.http["/orderbook-v3/snapshot/market"] = 404  # the book of a market that is over
                self.sx.rows[A] |= {"status": "INACTIVE"}
                await self.until(lambda: self.program.status()["feeds"][0]["code"] == "MARKET_NOT_ACTIVE")
                for wrong in ({"outcome": 3, "reportedDate": 9}, {"outcome": 1}, {"outcome": 1, "reportedDate": 0}, {"reportedDate": 9}):
                    self.sx.rows[A] = row(status="INACTIVE", **wrong)
                    await self.until(lambda: self.program.status()["feeds"][0]["code"] == "RESULT_UNUSABLE")
                    self.assertEqual(self.strategy(engine)["quantity"], "2")
                    self.sx.rows[A] = row(status="INACTIVE")
                    await self.until(lambda: self.program.status()["feeds"][0]["code"] == "MARKET_NOT_ACTIVE")
                self.assertEqual(self.kinds(engine).count("RESULT_UNUSABLE"), 1)
                await self.result(engine, outcome=1)

    async def test_what_is_not_offered_twice_is_not_traded(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine)
        self.sx.later = [level(50, 13)]  # the second read asks 0.50 where the first asked 0.48
        async with self.running(self.program_of(engine)):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
        self.assertEqual(F(self.strategy(engine)["basis"]), 1)
        self.assertEqual(engine._ledger.receipt(1)["source_evidence"]["kind"], "PUBLIC_POLL_COMMON_V1")

    async def test_the_worse_of_the_two_reads_counts_also_when_it_is_the_first(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine)
        self.sx.two, self.sx.later = [level(50, 13)], [level(52, 13)]
        async with self.running(self.program_of(engine)):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
        self.assertEqual(F(self.strategy(engine)["basis"]), 1)

    async def test_two_accounts_on_a_moving_book_do_not_refuse_each_other(self):
        """#297 R2 B1, from the program: every read finds a newer book, and the reads of the two overlap."""
        engines, number, lock = {name: self.open("SX_BET", name) for name in ("one", "two")}, itertools.count(1), threading.Lock()
        for engine in engines.values():
            self.add_sx(engine)
        world, sent = self.sx, SXWorld.__call__

        def moving(this, method, url, pairs):
            if "/orderbook-v3/" not in url:
                return sent(this, method, url, pairs)
            with lock:
                version = next(number)
                this.versions = [f"{version:06}"]
                answer = sent(this, method, url, pairs)
            time.sleep(0.002 * (version % 3))
            return answer
        with patch.object(SXWorld, "__call__", moving):
            program = service.PaperService({name: ("SX_BET", 60000, engine) for name, engine in engines.items()}, poll_ms=1000,
                                           readers={"SX_BET": world.reader()}, open_socket=None)
            program.poll, self.program = FAST, program
            async with self.running(program):
                await self.until(lambda: len(program.status()["feeds"]) == 2 and min(feed["accepted"] for feed in program.status()["feeds"]) >= 12)
                self.assertEqual([feed["refused"] for feed in program.status()["feeds"]], [0, 0])

    async def test_a_status_that_says_neither_open_nor_over_does_nothing(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine)
        with patch.object(service, "_MAX_PAUSE_S", 0.02), patch.object(service, "_RESULT_EVERY_S", 0):
            for change in ({"outcome": 1, "reportedDate": 9}, {"reportedDate": 9}, {"status": "PAUSED"}, {"status": "PAUSED", "outcome": 1, "reportedDate": 9}, {"status": ..., "outcome": 1, "reportedDate": 9}):
                with self.subTest(change):
                    self.sx.rows[A] = {name: value for name, value in row(**change).items() if value is not ...}
                    async with self.running(self.program_of(engine)):
                        await self.until(lambda: self.program.sources and self.program.status()["feeds"][0]["code"] == "MARKET_STATUS_UNKNOWN")
                    self.assertEqual((self.strategy(engine)["quantity"], self.strategy(engine)["state"]), ("0", "RUNNING"))

    async def test_a_market_that_is_over_is_asked_for_less_often(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine)
        self.sx.rows[A]["status"] = "INACTIVE"
        async with self.running(self.program_of(engine)):
            await self.until(lambda: self.program.sources and self.program.status()["feeds"][0]["code"] == "MARKET_NOT_ACTIVE")
            asked = len(self.sx.asked)
            await asyncio.sleep(10 * FAST)
            self.assertEqual(len(self.sx.asked), asked)

    async def test_an_older_copy_of_the_book_is_refused(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine, rules=[branch(cond("LTE", 1))])
        source = SXBetSource(self.program_of(engine), engine, {"market": A}, 60000)
        source.tokens = {ONE: 0}
        book = self.sx.reader().book(A)[1:]
        for first, second, code in (("002", "003", None), ("003", "003", None), ("003", "0035", None), ("0032", "004", "BOOK_VERSION_BACK"), ("002", "004", "BOOK_VERSION_BACK"), ("005", "004", "BOOK_VERSION_BACK"), ("004", "010", None)):
            with self.subTest(first=first, second=second):
                before = source.view["accepted"]
                source._offer_both(now(), (first, *book), (second, *book))
                self.assertEqual((source.view["code"], source.view["accepted"] - before), (code or "NOT_ARMED", code is None))
        empty = ("011", ((), ()), ((), ()))
        source._offer_both(now(), empty, empty)
        self.assertEqual(source.view["code"], "BOOK_EMPTY")
        source._offer_both(now(), ("012", *book), ("013", ((), ()), ((), ())))
        self.assertEqual(source.view["code"], "BOOK_CHANGED_BETWEEN_READS")
        again = SXBetSource(self.program, engine, {"market": A}, 60000)  # opened again after a fault, or for one more outcome
        again.tokens = {ONE: 0}
        again._offer_both(now(), ("012", *book), ("013", *book))
        self.assertEqual((again.view["code"], again.view["accepted"]), ("BOOK_VERSION_BACK", 0))
        other = SXBetSource(self.program, engine, {"market": B}, 60000)
        other.tokens = {}
        other._offer_both(now(), ("001", *book), ("001", *book))
        self.assertNotEqual(other.view["code"], "BOOK_VERSION_BACK")  # each market has its own
        # #297 R2: two accounts read the same market each by itself, and one can start before the other and end after it.
        beside = SXBetSource(self.program, self.open("SX_BET", "beside"), {"market": A}, 60000)
        beside.tokens = {ONE: 0}
        for version, source in (("020", source), ("019", beside), ("021", source), ("020", beside)):
            source._offer_both(now(), (version, *book), (version, *book))
            self.assertNotEqual(source.view["code"], "BOOK_VERSION_BACK")

    async def test_without_a_key_there_are_no_prices_and_nothing_is_asked(self):
        for number, reader in enumerate((None, "public")):
            engine = self.open("SX_BET", f"sx{number}")
            self.add_sx(engine)
            async with self.running(self.program_of(engine, reader=reader)):
                await self.until(lambda: self.program.sources and self.program.status()["feeds"][0]["state"] == "DENIED")
                self.assertEqual(self.program.status()["feeds"][0]["code"], "SX_KEY_MISSING")
        self.assertEqual(self.sx.asked, [])
        async with self.running(self.program_of(engine)):  # the same account, now with the key: no new start is needed
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
        self.assertEqual([row["code"] for row in engine.incidents() if not row["closed_ms"]], [])

    async def test_a_key_refused_is_not_tried_again(self):
        for status, kind in ((401, "REVOKED"), (403, "REFUSED")):
            with self.subTest(status):
                self.sx = SXWorld()
                self.sx.http["/orderbook-v3/snapshot/market"] = status
                engine = self.open("SX_BET", f"sx{status}")
                self.add_sx(engine)
                async with self.running(self.program_of(engine)):
                    await self.until(lambda: self.program.sources and self.program.status()["feeds"][0]["state"] == "DENIED")
                    self.assertEqual(self.program.status()["feeds"][0]["incident"], kind)
                    asked = len(self.sx.asked)
                    await asyncio.sleep(10 * FAST)
                    self.assertEqual(len(self.sx.asked), asked)
                async with self.running(self.program_of(engine)):  # nor after a restart: this one is the provider's word
                    await self.until(lambda: self.program.sources and self.program.status()["feeds"][0]["state"] == "DENIED")
                    self.assertEqual(len(self.sx.asked), asked)

    async def test_an_outage_is_waited_out(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine, rules=[branch(cond("LTE", 1))])
        self.sx.rows[A], good = None, self.sx.rows[A]
        with patch.object(service, "_MAX_PAUSE_S", 0.05):
            async with self.running(self.program_of(engine)):
                await self.until(lambda: self.program.sources and self.program.status()["feeds"][0]["code"] == "MARKET_NOT_RETURNED")
                self.sx.rows[A] = good
                await self.until(lambda: self.program.status()["feeds"][0]["state"] == "UP")
                self.sx.http["/orderbook-v3/snapshot/market"] = 404
                await self.until(lambda: self.program.status()["feeds"][0]["code"] == "BOOK_NOT_RETURNED")
                self.sx.http["/orderbook-v3/snapshot/market"] = 503
                await self.until(lambda: self.program.status()["feeds"][0]["code"] == "PROVIDER_UNAVAILABLE")
                self.assertEqual(self.program.status()["feeds"][0]["incident"], "TEMPORARY")

    async def test_a_market_that_can_pay_half_is_refused(self):
        for changes in ({"isQuarterLineMarket": True}, {"line": 2.25}, {"line": -0.75}, {"legs": [row(B)]}):
            self.assertFalse(SXBetSource._whole(row(**changes)))
        for changes in ({}, {"line": None}, {"line": -2}, {"line": 0}, {"legs": []}):
            self.assertTrue(SXBetSource._whole(row(**changes)))
        without = row()
        del without["line"], without["isQuarterLineMarket"]
        self.assertTrue(SXBetSource._whole(without))
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine)
        self.sx.rows[A]["line"] = 2.25
        async with self.running(self.program_of(engine)):
            await self.until(lambda: self.program.sources and self.program.status()["feeds"][0]["state"] == "DENIED")
        self.assertEqual((self.strategy(engine)["quantity"], engine.incidents()[0]["code"]), ("0", "MARKET_TYPE_UNSUPPORTED"))

    async def test_the_start_is_used_and_the_live_game_is_not(self):
        engine = self.open("SX_BET", "sx")
        self.add_sx(engine)
        source = SXBetSource(self.program_of(engine), engine, {"market": A}, 60000)
        codes = set()
        self.assertIsNone(await source._game_or_start(True, True, codes))  # nothing read yet
        begun = now()
        source.row = begun, row(gameTime=2000)
        self.assertEqual(await source._game_or_start(True, True, codes), "GAME_NOT_SUPPORTED")
        self.assertEqual((source.start, codes), ((begun, 2000000), set()))
        self.assertIsNone(await source._game_or_start(False, True, codes))
        for when in (None, 0, -5, "2000"):
            codes.clear()
            source.row = begun, row(gameTime=when)
            await source._game_or_start(False, True, codes)
            self.assertEqual((source.start, codes), (None, {"START_UNKNOWN"}))
        codes.clear()
        source.row = begun - (service.START_MAX_AGE_S + 1) * 1000, row()
        await source._game_or_start(False, True, codes)
        self.assertEqual(codes, {"START_UNKNOWN"})

    async def test_a_rule_on_the_start_works_from_the_program(self):
        engine = self.open("SX_BET", "sx")
        self.sx.rows[A]["gameTime"] = now() // 1000 + 1800
        self.add_sx(engine, rules=[branch(cond("LTE", 59, "minutes_to_start"))])
        with patch.object(service, "_GAME_EVERY_S", FAST), patch.object(service, "_GAME_PAUSE_S", 0):
            async with self.running(self.program_of(engine)):
                await self.until(lambda: self.strategy(engine)["quantity"] == "2")

    async def test_a_search_that_is_not_whole_adds_nothing(self):
        """#297, 8189992753, from the program: refused when a page comes back, done again when the list moved."""
        soon = now() // 1000 + 1800
        def page(market, then=None, **changes):
            return {"markets": [row(market, gameTime=soon, **changes)], **({"nextKey": then} if then else {})}
        for number, (pages, state, code) in enumerate((
                ({"": page(A, "a"), "a": page(B, "a")}, "REFUSED", "SELECTION_PAGES_REPEATED"), ({"": page(A, "a"), "a": page(A, line=3.5)}, "TEMPORARY", "SELECTION_PAGES_MOVED"),
                ({"": page(A, "a"), "a": page(B)}, "OK", None))):
            with self.subTest(code):
                engine, rules = self.open("SX_BET", f"g{number}"), recipe(branch(CHEAP))
                rules.pop("market")
                operate(engine, "SX_BET", {"action": "create_group", "group": "g", "recipe": rules, "budget": "20", "market_budget": "5", "max_markets": 5, "max_quantity": "20", "max_positions": 1}, now=now())
                operate(engine, "SX_BET", {"action": "select_markets", "group": "g", "selection": {"series": ["30"], "side": "yes", "from_h": 0, "within_h": 1, "start": True}}, now=now())
                operate(engine, "SX_BET", {"action": "start_group", "group": "g"}, now=now())
                self.sx.pages = pages
                with patch.object(service, "_SELECT_EVERY_S", FAST), patch.object(service, "_PAGE_PAUSE_S", 0):
                    async with self.running(self.program_of(engine)):
                        await self.until(lambda: self.program.searches and self.program.status()["selections"][0]["state"] == state)
                        self.assertEqual((self.program.status()["selections"][0]["code"], len(engine.markets())), (code, 2 if state == "OK" else 0))
                        if state != "OK":
                            self.sx.pages = {"": page(B)}
                            await (self.until(lambda: engine.markets()) if state == "TEMPORARY" else asyncio.sleep(20 * FAST))
                            self.assertEqual(len(engine.markets()), state == "TEMPORARY")

    async def test_toronto_is_another_provider(self):
        self.sx = SXWorld("SX_BET_TORONTO")
        engine = self.open("SX_BET_TORONTO", "sx")
        token = "sx-toronto.one." + A
        with self.assertRaisesRegex(ServiceError, "INVALID_MARKET"):
            self.add_sx(engine, provider="SX_BET_TORONTO")
        self.add_sx(engine, token=token, provider="SX_BET_TORONTO")
        async with self.running(self.program_of(engine, "SX_BET_TORONTO")):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
            await self.result(engine, outcome=1)
        self.assertEqual(engine._ledger.receipt(1)["source_evidence"]["source"], "SX_BET_TORONTO_REST")

    def test_a_market_is_bound_by_its_own_hash(self):
        for source, one in ((SXBetSource, ONE), (SXTorontoSource, "sx-toronto.one." + A)):
            self.assertEqual(source.check(one, {"market": A}), {"market": A})
            for token, reference in ((one, {"market": B}), (one, {"market": A.upper()}), (one, {"market": A, "x": 1}), (one, A), (one, {"market": 1}), ("kalshi.yes.X", {"market": A})):
                with self.assertRaisesRegex(ServiceError, "INVALID_MARKET"):
                    source.check(token, reference)


class SelectionTests(unittest.TestCase):
    NOW = 1000 * 1000

    def choose(self, rows, *, more=(), reader=None, source=SXBetSource, **changes):
        self.world = SXWorld()
        pages = [rows, *more]
        self.world.pages = {str(n) if n else "": {"markets": page, **({"nextKey": str(n + 1)} if n + 1 < len(pages) else {})} for n, page in enumerate(pages)}
        selection = source.check_selection({"series": ["30"], "side": "yes", "from_h": 0, "within_h": 1, "start": True} | changes)
        return source.select(reader or self.world.reader(), selection, now=self.NOW)

    def test_the_markets_of_a_league_in_order_of_start(self):
        found, left = self.choose([row(B, gameTime=3000)], more=[[row(A)]])
        self.assertEqual(found, [(ONE, {"market": A}, 2000000, ("30",)), ("sx.one." + B, {"market": B}, 3000000, ("30",))])
        self.assertEqual((left, self.world.asked[-1][1]), (Counter(), {"leagueId": "30", "pageSize": "100", "paginationKey": "1"}))
        self.assertEqual(self.choose([row()], side="no", outcomes=["Under 2.5"])[0], [(TWO, {"market": A}, 2000000, ("30",))])
        self.assertEqual(self.choose([row()], source=SXTorontoSource)[0][0][0], "sx-toronto.one." + A)

    def test_what_is_left_out_and_why(self):
        for changes, kw, why in (({"gameTime": None}, {}, "NO_SINGLE_START"), ({"gameTime": 0}, {}, "NO_SINGLE_START"), ({"gameTime": 1000}, {}, "TIME"),
                                 ({"gameTime": 4601}, {}, "TIME"), ({"line": 2.25}, {}, "TYPE"), ({"status": "INACTIVE"}, {}, "NOT_ACTIVE"), ({}, {"outcomes": ["Under 2.5"]}, "OUTCOME"),
                                 ({}, {"exclude": [A]}, "EXCLUDED"), ({}, {"exclude": ["l1"]}, "EXCLUDED"), ({}, {"exclude_outcomes": ["over  2.5"]}, "EXCLUDED"),
                                 ({}, {"side": "no", "exclude_outcomes": ["Under 2.5"]}, "EXCLUDED")):
            with self.subTest(changes=changes, kw=kw):
                changed = {name: value for name, value in row(**changes).items() if value is not None}
                self.assertEqual(self.choose([changed], **kw), ([], Counter({why: 1})))
        self.assertEqual(len(self.choose([row(gameTime=4600)])[0]), 1)
        self.assertEqual(len(self.choose([row()], exclude_outcomes=["Under 2.5"])[0]), 1)  # only the outcome to buy counts

    def scan(self, pages, **changes):
        world = SXWorld()
        world.pages = {key: {"markets": rows, **({"nextKey": then} if then else {})} for key, (rows, then) in pages.items()}
        selection = SXBetSource.check_selection({"series": ["30"], "side": "yes", "from_h": 0, "within_h": 1, "start": True} | changes)
        try:
            return SXBetSource.select(world.reader(), selection, now=self.NOW)
        finally:
            self.asked = len(world.asked) - 1

    def test_a_list_that_was_not_read_to_its_end_is_refused(self):
        """#297, 8189992753: a cursor that comes back is not the end."""
        first, second, third = ([row(market)] for market in (A, B, "0x" + "c" * 64))
        self.assertEqual(len(self.scan({"": (first, "a"), "a": (second, "b"), "b": (third, None)})[0]), 3)
        self.assertEqual(len(self.scan({"": (first, "a"), "a": ([], "b"), "b": (second, None)})[0]), 2)  # an empty page is not the end either
        for pages, asked in (({"": (first, "a"), "a": (second, "a")}, 2), ({"": ([], "a"), "a": (second, "b"), "b": (third, "a")}, 3), ({"": ([], "a"), "a": ([], "a")}, 2),
                             ({"": (first, "a"), "a": (first, "a")}, 2)):  # the last one: a provider that does not look at the cursor
            with self.subTest(pages=pages):
                with self.assertRaisesRegex(ServiceError, "^SELECTION_PAGES_REPEATED$"):
                    self.scan(pages)
                self.assertEqual(self.asked, asked)

    def test_two_leagues_can_have_the_same_cursors(self):
        rows = {("30", None): (A, "a"), ("30", "a"): (B, None), ("31", None): ("0x" + "c" * 64, "a"), ("31", "a"): ("0x" + "d" * 64, None)}

        class Rest:
            priced = True

            def read(self, operation, *, leagueId, paginationKey=None, **_):
                market, cursor = rows[str(leagueId), paginationKey]
                return SimpleNamespace(data={"markets": [row(market, leagueId=leagueId)]}, cursor=cursor)
        selection = SXBetSource.check_selection({"series": ["30", "31"], "side": "yes", "from_h": 0, "within_h": 1, "start": True})
        self.assertEqual(len(SXBetSource.select(Rest(), selection, now=self.NOW)[0]), 4)

    def test_the_same_market_twice_means_that_the_list_moved(self):
        for again in (row(), row(gameTime=3000), row(A.upper().replace("0X", "0x"))):
            for pages in ({"": ([row()], "a"), "a": ([again], None)}, {"": ([row(), again], None)}):
                with self.subTest(pages=pages), self.assertRaisesRegex(service.FeedError, "^SELECTION_PAGES_MOVED$"):
                    self.scan(pages)

    def test_with_an_exclusion_the_event_must_be_known(self):
        without = {name: value for name, value in row().items() if name != "sportXeventId"}
        for changed in (without, row(sportXEventId="L2"), row(sportXeventId=""), row(sportXeventId=" "), row(sportXEventId=""),
                        row(sportXeventId=":L9"), row(sportXeventId="L9:")):
            with self.subTest(changed=changed):
                self.assertEqual(self.choose([changed], exclude=["L9"]), ([], Counter({"EVENT_UNKNOWN": 1})))
                self.assertEqual(len(self.choose([changed])[0]), 1)
        self.assertEqual(len(self.choose([row(sportXEventId="L1")], exclude=["L9"])[0]), 1)
        self.assertEqual(self.choose([without | {"sportXEventId": "L9"}], exclude=["L9"])[1], Counter({"EXCLUDED": 1}))
        self.assertEqual(self.choose([row(outcome=1)])[1], Counter({"NOT_ACTIVE": 1}))

    def test_the_type_is_asked_for_and_checked(self):
        self.assertEqual(len(self.choose([row()], types=["2", "3"])[0]), 1)
        self.assertEqual(self.world.asked[-1][1]["type"], "2,3")
        for wrong, kw in ((row(type=52), {"types": ["2"]}), (row(leagueId=31), {})):
            with self.assertRaisesRegex(ServiceError, "^SELECTION_FILTER_IGNORED$"):
                self.choose([wrong], **kw)

    def test_limits_and_a_missing_key(self):
        with patch.object(service, "_SX_PAGES", 1), self.assertRaisesRegex(ServiceError, "^SELECTION_TOO_WIDE$"):
            self.choose([row()], more=[[row(B)]])
        for reader in (None, SXWorld().reader(False)):
            with self.assertRaisesRegex(ServiceError, "^SX_KEY_MISSING$"):
                SXBetSource.select(reader, {}, now=1)
        world = SXWorld()
        world.pages = {"": {"markets": [], "nextKey": "1"}}
        with self.assertRaisesRegex(ServiceError, "^SELECTION_STOPPED$"):
            SXBetSource.select(world.reader(), {"series": ["30"]}, now=1, leave=lambda: True)

    def test_filters_that_the_provider_does_not_have_are_refused(self):
        base = {"series": ["30"], "side": "yes", "from_h": 0, "within_h": 1, "start": True}
        for change in ({"series": ["SERIEA"]}, {"series": ["030"]}, {"series": []}, {"types": ["goal"]}, {"min_volume_24h": 5}, {"tags": ["1"]}, {"side": "one"}):
            with self.subTest(change), self.assertRaisesRegex(ServiceError, "INVALID_SELECTION"):
                SXBetSource.check_selection(base | change)


class CommandTests(ServiceCase):
    def private(self, name, text, folder="keys"):
        path = self.root / folder / name
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_text(text)
        path.chmod(0o600)
        return path

    def files(self):
        proxy = "0x" + "1" * 40
        return (self.private("mainnet-read.env", f"SX_MAINNET_READ_API_KEY={KEY}\nSX_MAINNET_EXPECTED_PROXY_ADDRESS={proxy}\n"),
                self.private("read.env", f"SX_TORONTO_READ_API_KEY=t{KEY}\n"))

    def run_with(self, *paths, command="run", **config):
        data = self.root / "data"
        data.mkdir(mode=0o700, exist_ok=True)
        file = self.root / "config.json"
        file.write_text(json.dumps({"version": 1, "mode": "PAPER", "root": str(data), "poll_ms": 1000, "accounts": [
            {"account": "sx", "provider": "SX_BET", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 60000}]}))
        out, err = io.StringIO(), io.StringIO()
        with patch.object(service, "PaperService") as made, redirect_stdout(out), redirect_stderr(err):
            made.return_value.run, made.return_value.stopped_for = AsyncMock(), None
            code = service.main([command, "--config", str(file), *(part for path in paths for part in ("--sx-read-env", str(path)))])
        self.assertNotIn(KEY, out.getvalue() + err.getvalue())
        return code, made.call_args and made.call_args.kwargs["readers"], err.getvalue()

    def test_the_network_follows_from_the_file(self):
        mainnet, toronto = self.files()
        self.assertEqual((sx.load_key(mainnet), sx.load_key(toronto)), (("SX_BET", KEY), ("SX_BET_TORONTO", "t" + KEY)))
        lying = self.private("read.env", f"SX_TORONTO_READ_API_KEY={KEY}\n", "mainnet-read.env")
        self.assertEqual(sx.load_key(lying)[0], "SX_BET_TORONTO")  # the name of the file, not of its folder
        for paths, priced in (((), {"SX_BET": False}), ((mainnet,), {"SX_BET": True}), ((toronto,), {"SX_BET": False, "SX_BET_TORONTO": True}),
                              ((toronto, mainnet), {"SX_BET": True, "SX_BET_TORONTO": True})):
            with self.subTest(paths=paths):
                code, readers, _ = self.run_with(*paths)
                self.assertEqual((code, {name: reader.priced for name, reader in readers.items() if name.startswith("SX")}), (0, priced))

    def test_a_file_that_is_not_private_or_not_right_stops_the_start(self):
        mainnet, toronto = self.files()
        crossed = self.private("read.env", f"SX_MAINNET_READ_API_KEY={KEY}\n", "crossed")  # a Mainnet key is no Toronto key
        open_file = self.private("read.env", f"SX_TORONTO_READ_API_KEY={KEY}\n", "open")
        open_file.chmod(0o644)
        for paths in ((crossed,), (open_file,), (self.root / "keys" / "other.env",), (mainnet, mainnet), (self.root / "missing" / "read.env",)):
            with self.subTest(paths=paths):
                code, readers, _ = self.run_with(*paths)
                self.assertEqual((code, readers), (service.EXIT_CONFIG, None))
        with self.assertRaises(SystemExit):
            self.run_with(toronto, command="status")

    def test_a_test_network_is_shown_only_where_it_is_used(self):
        self.assertEqual([view["provider"] for view in leagues.show(self.root)], ["KALSHI", "POLYMARKET", "SX_BET"])
        leagues.save(self.root, "SX_BET_TORONTO", now_ms=1, rows=[{"code": "30", "name": "Serie A", "sports": ["Soccer"]}])
        self.assertEqual([view["provider"] for view in leagues.show(self.root)], ["KALSHI", "POLYMARKET", "SX_BET", "SX_BET_TORONTO"])


if __name__ == "__main__":
    unittest.main()
