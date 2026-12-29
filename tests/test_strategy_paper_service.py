"""H24 PAPER program with injected transports: no provider is ever contacted."""
import asyncio
from contextlib import asynccontextmanager, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import fcntl
from fractions import Fraction as F
import io
import json
import os
from pathlib import Path
import random
import shutil
import signal
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from simmer_master import strategy_paper_service as service_module
from simmer_master.execution.paper import _DB as DATABASE, PaperLedger, PollEvidence, Snapshot
from simmer_master.multiprovider.kalshi_game import KalshiGameRead
from simmer_master.multiprovider.kalshi_public import PRODUCTION_PUBLIC, KalshiPublicRead, ReadError as KalshiReadError
from simmer_master.multiprovider.polymarket_market_stream import FeedDenied, FeedError, FeedRateLimited
from simmer_master.multiprovider.polymarket_public import ROUTES, PolymarketPublicRead
from simmer_master.strategy_paper import RULE_FIELDS, EngineError, PaperStrategyEngine
from simmer_master.strategy_rules import TemporalEvaluator, Truth, compile_rule
from simmer_master.strategy_paper_service import (
    AccountingStopped, PaperService, ServiceError, main, operate, read_status, single_instance)
from test_polymarket_public import CONDITION, market_row, resolution
from test_strategy_paper import CHEAP, branch, cond, recipe

LONG = "9" * 77  # real Polymarket outcome ids are longer than an R1 market name
OTHER = "8" * 77
TICKER = "KXTEST-26-A"
YES, NO = "kalshi.yes." + TICKER, "kalshi.no." + TICKER
POLY_REF = {"condition": CONDITION, "protocol_version": "v2"}
FAST = 0.005


def now():
    return time.time_ns() // 1_000_000


def level(price, size="100"):
    return {"price": price, "size": size}


MILESTONE = "00000000-1111-2222-3333-444444444444"


def kalshi_live(**changes):
    return {"status": "live", "widget_status": "live", "half": "2nd", "time": "60'", "home_same_game_score": 1, "away_same_game_score": 0,
            "show_penalties": False, "winner": ""} | changes


class World:
    """Both providers behind their real parsers. Tests change the fields."""

    def __init__(self):
        self.stamp, self.bids, self.asks = now(), [level("0.4")], [level("0.5")]
        self.resolved, self.http, self.gets, self.sockets = None, 200, 0, 0
        self.rest_asks = self.rest_only = self.rest_error = None  # what REST says instead, of which outcome; which it does not answer for
        self.queue, self.drop, self.closing, self.broken = [], False, None, None
        self.first_get = None
        self.kalshi = {"yes_dollars": [["0.4000", "100.00"]], "no_dollars": [["0.5000", "100.00"]]}
        self.market = {"ticker": TICKER, "event_ticker": "KXTEST-26", "market_type": "binary", "status": "active"}
        self.moving, self.game, self.game_http, self.game_gets, self.milestones_http = False, None, 200, 0, 200
        self.other_book, self.book_gets = None, 0  # what every second read of the Kalshi book says instead
        self.game_gate = threading.Event()  # closed: the provider does not answer about the game
        self.game_gate.set()
        self.live, self.milestones = kalshi_live(), [
            {"id": MILESTONE, "type": "soccer_tournament_multi_leg", "primary_event_tickers": ["KXTEST-26", "KXTESTTOTAL-26"]}]

    def wire(self, asset):
        return {"market": CONDITION, "asset_id": asset, "timestamp": str(self.stamp), "hash": f"h{self.stamp}",
                "bids": self.bids, "asks": self.asks, "tick_size": "0.01", "last_trade_price": "0.4"}

    def poly(self, method, url, pairs):
        assert method == "GET"
        self.gets += 1
        if self.http != 200:
            return self.http, b""
        if url == ROUTES["book"]:
            value = self.wire(dict(pairs)["token_id"])
            if dict(pairs)["token_id"] == self.rest_error:
                return 500, b""
            if self.rest_asks is not None and self.rest_only in (None, dict(pairs)["token_id"]):
                value["asks"] = self.rest_asks
        elif url == ROUTES["game"] and dict(pairs).get("include_tag") == "true":
            self.game_gets += 1
            self.game_gate.wait(20)
            if self.game_http != 200:
                return self.game_http, b""
            value = {"markets": [market_row(**self.game)]}
        elif url == ROUTES["markets"]:
            open_ = self.resolved is None
            value = {"markets": [market_row(closed=not open_, active=True, acceptingOrders=open_, enableOrderBook=True,
                                            positionIds=[LONG, OTHER])]}
        elif self.resolved is None:
            value = {"data": [resolution(status="posed", resolved_at=None, resolved_block=None, payouts=None)]}
        else:
            value = {"data": [resolution(payouts=self.resolved)]}
        return 200, json.dumps(value).encode()

    def kal(self, method, url, pairs):
        assert method == "GET"
        self.first_get = self.first_get or now()
        time.sleep(0.002)
        self.gets += 1
        if self.http != 200:
            return self.http, b""
        if not url.endswith("/orderbook"):
            return 200, json.dumps({"market": self.market}).encode()
        self.book_gets += 1
        book = self.kalshi
        if self.moving:  # nothing of one read is in the next
            book = {side: rows if turn == self.book_gets % 2 else [] for turn, (side, rows) in enumerate(book.items())}
        elif self.other_book and self.book_gets % 2 == 0:
            book = self.other_book
        return 200, json.dumps({"orderbook_fp": book}).encode()

    def kal_game(self, method, url, pairs):
        """The two public routes of the game, behind their real parser."""
        self.game_gets += 1
        self.game_gate.wait(20)
        if self.game_http != 200:
            return self.game_http, b""
        if url.endswith("/milestones") and self.milestones_http != 200:
            return self.milestones_http, b""
        if url.endswith("/milestones"):
            return 200, json.dumps({"milestones": self.milestones, "cursor": ""}).encode()
        return 200, json.dumps({"live_data": {"type": "soccer_tournament_multi_leg", "milestone_id": MILESTONE, "details": self.live}}).encode()

    def readers(self):
        return {"KALSHI_GAME": KalshiGameRead(self.kal_game),
                "POLYMARKET": PolymarketPublicRead(self.poly, lambda: datetime.now(timezone.utc)),
                "KALSHI": KalshiPublicRead(PRODUCTION_PUBLIC, self.kal, lambda: datetime.now(timezone.utc))}

    @asynccontextmanager
    async def socket(self):
        self.sockets += 1
        try:
            yield Socket(self)
        finally:
            if self.closing is not None:  # a server that is slow to answer the close
                self.closing.set()
                await asyncio.sleep(0.3)


class Socket:
    def __init__(self, world):
        self.world, self.sent = world, None

    async def send(self, _):
        pass

    async def recv(self):
        while self.world.stamp == self.sent and not self.world.drop:
            if self.world.broken:
                raise self.world.broken
            await asyncio.sleep(0.001)
        if self.world.drop:
            self.world.drop = False
            raise ConnectionResetError
        self.sent = self.world.stamp
        return json.dumps([{"event_type": "book", **self.world.wire(asset)} for asset in (LONG, OTHER)])


class ServiceCase(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.world = World()

    def open(self, provider, name=None):
        ledger = PaperLedger(self.root, name or provider.lower(), mode="PAPER", opening_cash="100", fee_rate="0",
                             freshness_ms=60000)
        return PaperStrategyEngine(ledger)

    def add(self, engine, provider, *, name="s", token=None, rules=None, start=True, **kw):
        market, token = "m-" + (token or "x").replace(".", "")[:12].lower(), token or (LONG if provider == "POLYMARKET" else YES)
        operate(engine, provider, {"action": "add_market", "market": market, "token": token,
                                   "reference": POLY_REF if provider == "POLYMARKET" else {"ticker": TICKER}}, now=now())
        operate(engine, provider, {"action": "create", "strategy": name, "token": token, "budget": "10", "max_quantity": "20",
                                   "max_positions": 5, "recipe": recipe(*(rules or [branch(CHEAP)]), market=market), **kw}, now=now())
        if start:
            operate(engine, provider, {"action": "start", "strategy": name}, now=now())

    def service(self, **engines):
        program = PaperService({name: (name.upper(), 60000, engine) for name, engine in engines.items()},
                               poll_ms=1000, readers=self.world.readers(), open_socket=self.world.socket)
        program.poll = FAST
        self.program = program
        return program

    @asynccontextmanager
    async def running(self, program):
        stop = asyncio.Event()
        task = asyncio.create_task(program.run(stop))
        try:
            yield task
        finally:
            stop.set()
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 5)

    async def until(self, check, *, tick=False):
        """``tick`` publishes a new book once the previous one was examined, or after half a second: on a
        busy machine a book that moves during its own REST check would only produce incidents."""
        limit = time.monotonic() + 30  # generous: CI machines are slow
        examined, moved = None, 0
        while time.monotonic() < limit:
            if check():
                return
            if tick:
                seen = [(feed["accepted"], feed["refused"]) for feed in self.program.status()["feeds"]]
                if seen != examined or time.monotonic() - moved > 0.5:
                    self.world.stamp, examined, moved = now(), seen, time.monotonic()
            await asyncio.sleep(0.004)
        self.fail("condition never reached")

    def strategy(self, engine, name="s"):
        return next(row for row in engine.report()["strategies"] if row["strategy"] == name)

    def kinds(self, engine):
        return [row["kind"] for row in engine.events()]


class PolymarketTests(ServiceCase):
    async def test_real_length_token_trades_from_feed_to_result_without_any_client(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2", tick=True)
            self.assertEqual(program.status()["feeds"][0]["state"], "UP")
            self.world.resolved = [10**6, 0]
            with patch.object(service_module, "_RESULT_EVERY_S", 0):
                await self.until(lambda: self.strategy(engine)["state"] == "STOPPED")
            await self.until(lambda: not program.sources)
        after = self.strategy(engine)
        self.assertEqual((after["quantity"], F(after["realized_net"]), F(engine.report()["cash"])), ("0", 1, 101))
        for kind in ("SERVICE_STARTED", "FEED_UP", "MARKET_SETTLED", "SETTLED", "SERVICE_STOPPED"):
            self.assertIn(kind, self.kinds(engine))
        self.assertNotIn("RESULT_UNUSABLE", self.kinds(engine))
        self.assertEqual(engine._ledger.audit()["receipt_count"], 2)
        with self.assertRaisesRegex(EngineError, "ENGINE_MARKET_SETTLED"):
            engine.change("s", "start", now_ms=now())

    async def test_the_two_channels_must_agree(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        self.world.rest_asks = [level("0.45")]
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: program.sources and program.status()["feeds"][0]["refused"] > 2, tick=True)
        self.assertIsNone(self.strategy(engine)["last_book_ms"])

    async def test_a_feed_that_opens_does_not_know_the_earlier_prices(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch(cond("GTE", 1000000))])
        engine.step = Mock(return_value={"status": "EVALUATED"})
        with patch.object(engine, "forget_prices", wraps=engine.forget_prices) as forget:
            async with self.running(self.service(polymarket=engine)):
                await self.until(lambda: engine.step.called, tick=True)
                self.assertEqual([call.args for call in forget.call_args_list].count(([LONG],)), 1)
                seen = engine.step.call_count
                await self.until(lambda: engine.step.call_count > seen + 3, tick=True)
                self.assertEqual([call.args for call in forget.call_args_list].count(([LONG],)), 1)  # only at the start

    async def test_a_quiet_book_is_known_and_a_silence_is_not(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch(cond("GTE", 1000000))])
        program = self.service(polymarket=engine)
        with patch.object(service_module, "_PRICE_GAP_S", 0.15), patch.object(engine, "forget_prices", wraps=engine.forget_prices) as forget:
            async with self.running(program):
                await self.until(lambda: self.strategy(engine)["last_book_ms"] is not None, tick=True)
                await asyncio.sleep(0.4)  # the same book all this time: nothing is asked, and nothing is unknown
                accepted = program.status()["feeds"][0]["accepted"]
                await self.until(lambda: program.status()["feeds"][0]["accepted"] > accepted, tick=True)
                self.assertEqual(forget.call_count, 1)
                with patch.object(service_module, "_DOWN_AFTER", 10**9):  # refused for longer than that, without an incident
                    self.world.rest_asks = [level("0.9")]
                    self.world.stamp = now()
                    await asyncio.sleep(0.4)
                    self.assertEqual(forget.call_count, 1)
                    self.world.rest_asks = None
                    accepted = program.status()["feeds"][0]["accepted"]
                    await self.until(lambda: program.status()["feeds"][0]["accepted"] > accepted)
                self.assertEqual((forget.call_count, engine.incidents()), (2, []))

    async def test_a_clock_that_jumps_is_a_silence_and_a_market_left_is_forgotten(self):
        """#279 R1 N1, N2."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch(cond("GTE", 1000000))])
        program = self.service(polymarket=engine)
        source, at = service_module.PolymarketSource(program, engine, POLY_REF, 300000), Mock(return_value=10**12)
        program.clock = at
        with patch.object(engine, "forget_prices") as forget, patch.object(service_module.time, "monotonic", return_value=5000.0) as steady:
            for poll, passed, local, forgotten in (
                    (1, 0, 0, True), (1, 30, 30, False), (1, 59, 59, False), (1, 60, 60, True), (1, 1, 6, False), (1, 1, 6.1, True),
                    (1, 1, 1, False), (1, 1, -4.1, True), (1, 58, 1, True), (1, 1, 4 * 3600, True), (60, 179, 179, False), (60, 180, 180, True)):
                with self.subTest(poll=poll, passed=passed, local=local):
                    program.poll, steady.return_value, at.return_value = poll, steady.return_value + passed, at.return_value + local * 1000
                    forget.reset_mock()
                    source.known[LONG] = source._after_silence(LONG)
                    self.assertEqual(forget.called, forgotten)
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: engine._prices, tick=True)
            engine.change("s", "stop", now_ms=now())
            await self.until(lambda: not program.sources)
            self.assertEqual(engine._prices, {})

    async def test_a_silent_socket_does_not_blind_what_is_held(self):
        """#277 R1 N1: the book does not move, so nothing else would ask REST whether it is still true."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", stop_loss="0.5", max_positions=1)
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2", tick=True)
            await self.until(lambda: self.strategy(engine)["last_book_ms"] == self.world.stamp)
            await asyncio.sleep(20 * FAST)
            asked = self.world.gets
            await asyncio.sleep(20 * FAST)
            self.assertEqual(self.world.gets, asked)  # confirmed less than a minute ago
            with patch.object(service_module, "_CONFIRM_EVERY_S", 0.02):
                accepted = program.status()["feeds"][0]["accepted"]
                await self.until(lambda: program.status()["feeds"][0]["accepted"] >= accepted + 3)
                self.assertEqual((program.status()["feeds"][0]["state"], engine.incidents()), ("UP", []))
                self.world.rest_asks = [level("0.9")]
                await self.until(lambda: program.status()["feeds"][0]["state"] == "DOWN")
            self.assertEqual([row["strategy"] for row in engine.exposed()], ["s"])

    def test_a_good_book_of_one_outcome_does_not_hide_the_other(self):
        engine, service = Mock(), Mock(clock=Mock(return_value=10**12), poll=FAST)
        service.guard = lambda call, *args, **kwargs: call(*args, **kwargs)
        engine.behind.return_value, engine.step.return_value = False, {"status": "EVALUATED"}
        source = service_module.PolymarketSource(service, engine, {"condition": "x"}, 60000)
        source.name, source.tokens = lambda: "m", {LONG: None, OTHER: None}
        good = {token: Mock(token=token, event_ms=1) for token in (LONG, OTHER)}
        source._offer(good[OTHER])
        for n in range(1, 13):
            source._refuse("X", LONG)
            source._offer(good[OTHER])
            self.assertEqual(source.view["state"], "UP" if n < 10 else "DOWN")
        self.assertEqual(engine.incident.call_count, 1)
        source._offer(good[LONG])
        self.assertEqual((source.view["state"], source.view["incident"]), ("UP", None))
        for _ in range(9):
            source._refuse("X")
        source._offer(good[OTHER])
        self.assertEqual(source.view["state"], "UP")
        source._refuse("X", LONG)  # nine of the whole market and one of its own are ten in a row
        self.assertEqual(source.view["state"], "DOWN")
        source._offer(good[LONG])
        self.assertEqual(source.view["state"], "UP")
        source._refuse("X", LONG)
        for n in range(9):
            self.assertEqual(source.view["state"], "UP")
            source._refuse("X")  # and the other way round
        self.assertEqual(source.view["state"], "DOWN")
        source._offer(good[OTHER]), source._offer(good[LONG])
        engine.step.return_value = {"status": "NO_QUALIFIED_BOOK"}
        for _ in range(9):
            source._offer(good[OTHER])
            source._refuse("X", LONG)
        self.assertEqual(source.view["state"], "UP")
        source._offer(good[OTHER])
        self.assertEqual(source.view["state"], "DOWN")

    def test_a_recovered_outcome_that_fails_again_is_recorded_again(self):
        """#278 R2 B1: the market is still down for the other outcome, but its own incident may be closed."""
        for trouble in ("refused", "missing", "reconnecting"):
            with self.subTest(trouble):
                engine, service = Mock(), Mock(clock=Mock(return_value=10**12), poll=FAST)
                service.guard = lambda call, *args, **kwargs: call(*args, **kwargs)
                engine.behind.return_value, engine.step.return_value = False, {"status": "EVALUATED"}
                source = service_module.PolymarketSource(service, engine, {"condition": "x"}, 60000)
                source.name, source.tokens = lambda: "m", {LONG: None, OTHER: None}
                for _ in range(10):
                    source._refuse("RECONNECTING", LONG)
                source._unavailable_observation(OTHER, "STALE")  # it never recovered: the same incident
                self.assertEqual(engine.incident.call_count, 1)
                source._offer(Mock(token=OTHER, event_ms=1))
                source._offer(Mock(token=OTHER, event_ms=1))
                source._unavailable_observation(LONG, "STALE")
                self.assertEqual(engine.incident.call_count, 1)
                if trouble == "refused":
                    for _ in range(9):
                        source._refuse("RECONNECTING", OTHER)
                    self.assertEqual(engine.incident.call_count, 1)
                    source._refuse("RECONNECTING", OTHER)
                elif trouble == "missing":
                    source._unavailable_observation(OTHER, "STALE")
                    source._unavailable_observation(OTHER, "STALE")
                else:
                    source._state("DOWN", "RECONNECTING")
                self.assertEqual((engine.incident.call_count, engine.incident.call_args.args[0]), (2, [OTHER, LONG]))
                self.assertEqual(source.view["state"], "DOWN")

    async def test_an_outcome_that_fails_after_the_other_is_unprotected_too(self):
        """#278 R2 B1, with the real ledger: LONG is down, OTHER recovers and then fails with the same code."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", max_positions=1, stop_loss="0.5")
        self.add(engine, "POLYMARKET", name="t", token=OTHER, max_positions=1, stop_loss="0.5")
        program = self.service(polymarket=engine)

        def blind():
            return {row["strategy"] for row in engine.exposed()}
        async with self.running(program):
            await self.until(lambda: {self.strategy(engine, name)["quantity"] for name in "st"} == {"2"}, tick=True)
            with patch.object(service_module, "_CONFIRM_EVERY_S", 0.001):
                self.world.rest_asks, self.world.rest_only = [level("0.9")], LONG
                await self.until(lambda: blind() == {"s", "t"}, tick=True)
                await self.until(lambda: blind() == {"s"}, tick=True)
                self.assertEqual(program.status()["feeds"][0]["state"], "DOWN")
                self.world.rest_only = None
                await self.until(lambda: blind() == {"s", "t"})

    async def test_a_finished_market_leaves_no_incident(self):
        """#278 R3 B1: LONG is down, OTHER works again, and the result arrives."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", max_positions=1)
        self.add(engine, "POLYMARKET", name="t", token=OTHER, max_positions=1)
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: {self.strategy(engine, name)["quantity"] for name in "st"} == {"2"}, tick=True)
            with patch.object(service_module, "_CONFIRM_EVERY_S", 0.001), patch.object(service_module, "_RESULT_EVERY_S", 0):
                self.world.rest_asks, self.world.rest_only = [level("0.9")], LONG
                await self.until(lambda: len(engine.exposed()) == 2, tick=True)
                await self.until(lambda: [row["strategy"] for row in engine.exposed()] == ["s"], tick=True)
                source, _ = next(iter(program.sources.values()))
                self.world.resolved = [10**6, 0]
                await self.until(lambda: {self.strategy(engine, name)["state"] for name in "st"} == {"STOPPED"})
                await self.until(lambda: not program.sources)
        self.assertEqual((source.trouble, source.recorded, source.view["incident"]), (None, None, None))
        self.assertEqual([row for row in engine.incidents() if row["closed_ms"] is None], [])
        self.assertEqual(self.kinds(engine).count("INCIDENT_OPENED"), 2)
        self.assertEqual(engine.incident([LONG, OTHER], "TEMPORARY", code="X", now_ms=now()), [])  # whoever reports it

    async def test_the_result_also_closes_the_incident_of_an_outcome_nobody_follows(self):
        """#278 N1-R4: `t` is stopped while its outcome is down, and the ledger is busy the first time."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", max_positions=1)
        self.add(engine, "POLYMARKET", name="t", token=OTHER, rules=[branch(cond("GTE", 1000000))])
        program, settle, seen = self.service(polymarket=engine), engine.settle, []
        busy = sqlite3.OperationalError("database is locked")
        busy.sqlite_errorcode = sqlite3.SQLITE_BUSY

        def busy_once(token, **result):
            seen.append(token)
            if len(seen) == 2:
                raise busy
            return settle(token, **result)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2" and self.strategy(engine, "t")["last_book_ms"] is not None, tick=True)
            with patch.object(service_module, "_CONFIRM_EVERY_S", 0.001), patch.object(service_module, "_RESULT_EVERY_S", 0), \
                    patch.object(engine, "settle", side_effect=busy_once):
                self.world.rest_asks = [level("0.9")]
                await self.until(lambda: engine.has_incident(LONG) and engine.has_incident(OTHER), tick=True)
                engine.change("t", "stop", now_ms=now())
                await self.until(lambda: OTHER not in engine.watched() and all(OTHER not in source.tokens for source, _ in program.sources.values()))
                self.world.resolved = [10**6, 0]
                await self.until(lambda: self.strategy(engine)["state"] == "STOPPED")
        self.assertEqual(seen[0], OTHER)
        self.assertFalse(engine.has_incident(LONG) or engine.has_incident(OTHER))

    async def test_rest_against_one_of_two_outcomes_is_an_incident(self):
        """#278 R1 N4: the other outcome, confirmed in between, must not hide it."""
        for change in ({"rest_asks": [level("0.9")], "rest_only": LONG}, {"rest_error": LONG}):
            with self.subTest(change):
                self.setUp()
                engine = self.open("POLYMARKET")
                self.add(engine, "POLYMARKET", max_positions=1)
                self.add(engine, "POLYMARKET", name="t", token=OTHER, max_positions=1)
                program = self.service(polymarket=engine)
                async with self.running(program):
                    await self.until(lambda: {self.strategy(engine, name)["quantity"] for name in "st"} == {"2"}, tick=True)
                    with patch.object(service_module, "_CONFIRM_EVERY_S", 0.001):
                        vars(self.world).update(change)
                        before = program.status()["feeds"][0]
                        await self.until(lambda: program.status()["feeds"][0]["state"] == "DOWN")
                        after = program.status()["feeds"][0]
                        self.assertGreater(after["accepted"], before["accepted"] + 2)
                        self.assertLess(after["refused"], before["refused"] + 15)  # ten in a row, not some other trouble later
                        vars(self.world).update(rest_asks=None, rest_error=None)
                        await self.until(lambda: program.status()["feeds"][0]["state"] == "UP")

    async def test_a_silent_socket_is_not_asked_about_when_nothing_is_held(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch(cond("GTE", 1000000))])
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["last_book_ms"] == self.world.stamp)
            with patch.object(service_module, "_CONFIRM_EVERY_S", 0):
                await asyncio.sleep(20 * FAST)
                asked = self.world.gets
                await asyncio.sleep(20 * FAST)
                self.assertEqual(self.world.gets, asked)

    async def test_a_lost_connection_is_recovered_and_recorded(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch(cond("GTE", 1000000))])
        program = self.service(polymarket=engine)
        real_sleep = asyncio.sleep
        async with self.running(program):
            await self.until(lambda: "FEED_UP" in self.kinds(engine), tick=True)
            with patch.object(service_module.asyncio, "sleep", lambda s: real_sleep(min(s, 0.02))):
                self.world.drop = True
                await self.until(lambda: self.kinds(engine).count("FEED_UP") == 2, tick=True)
        self.assertGreaterEqual(self.world.sockets, 2)
        self.assertEqual([kind for kind in self.kinds(engine) if "FEED" in kind][-2:], ["FEED_DOWN", "FEED_UP"])
        self.assertIn("RECONNECTING", [row["code"] for row in engine.events() if row["kind"] == "FEED_DOWN"])

    async def test_a_refusal_is_final_until_the_operator_acts(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        self.world.http = 403
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: program.sources and program.status()["feeds"][0]["state"] == "DENIED")
            seen = self.world.gets
            await asyncio.sleep(0.05)
            self.assertEqual(self.world.gets, seen)
        self.assertIn("FEED_DENIED", self.kinds(engine))

    async def test_a_start_reopens_a_refused_feed_even_with_a_position(self):
        """R1 B2: the stop loss must work again without restarting the program."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", stop_loss="0.5")
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2", tick=True)
            for verb in ("stop", "start"):  # before the refusal: not a request to try again
                engine.change("s", verb, now_ms=now())
            await asyncio.sleep(20 * FAST)
            self.world.http = 403
            await self.until(lambda: program.status()["feeds"][0]["state"] == "DENIED", tick=True)
            self.world.http, self.world.bids = 200, [level("0.1")]
            for _ in range(20):
                self.world.stamp = now()
                await asyncio.sleep(FAST)
            self.assertEqual(self.strategy(engine)["quantity"], "2")  # nothing is retried by itself
            self.assertEqual(self.kinds(engine).count("FEED_DENIED"), 1)
            for verb in ("stop", "start"):  # in the same round
                engine.change("s", verb, now_ms=now())
            await self.until(lambda: self.strategy(engine)["quantity"] == "0", tick=True)
        self.assertIn("STOP_LOSS", self.kinds(engine))

    async def test_a_condition_written_in_capitals_is_the_same_condition(self):
        """R1 B3."""
        engine = self.open("POLYMARKET")
        with patch.dict(POLY_REF, condition="0x" + "AB" * 32):
            self.add(engine, "POLYMARKET")
        self.assertEqual(engine.markets()[LONG]["reference"]["condition"], "0x" + "ab" * 32)

    async def test_a_result_of_another_condition_is_a_visible_error(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        with patch.object(service_module, "_checked", return_value={"condition_id": "0x" + "ab" * 32, "state": "RESOLVED"}):
            program = self.service(polymarket=engine)
            async with self.running(program):
                await self.until(lambda: "FEED_DOWN" in self.kinds(engine))
                self.assertEqual(program.status()["feeds"][0]["code"], "CONDITION_MISMATCH")
        self.assertNotIn("MARKET_SETTLED", self.kinds(engine))

    async def closing_feed(self):
        """A running program whose Polymarket feed is closing after a failed read."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch(cond("GT", 0), quantity=1)])
        program, stop = self.service(polymarket=engine), asyncio.Event()
        task = asyncio.create_task(program.run(stop))
        await self.until(lambda: "RULE" in self.kinds(engine), tick=True)
        self.world.closing, self.world.http = asyncio.Event(), 503
        with patch.object(service_module, "_RESULT_EVERY_S", 0):
            async with asyncio.timeout(10):
                await self.world.closing.wait()
        self.world.http = 200
        return engine, program, stop, task

    async def test_a_stop_during_a_closing_feed_is_not_lost(self):
        """R2 B1."""
        engine, program, stop, task = await self.closing_feed()
        stop.set()
        await asyncio.sleep(3 * FAST)
        self.assertEqual((task.done(), engine._armed), (False, None))  # no fill while the feed is still closing
        bought = self.strategy(engine)["quantity"]
        await self.until(task.done, tick=True)
        task.result()
        self.assertEqual((self.strategy(engine)["quantity"], self.kinds(engine)[-1]), (bought, "SERVICE_STOPPED"))
        self.assertEqual(asyncio.all_tasks(), {asyncio.current_task()})

    async def test_a_stop_after_an_unexpected_socket_failure_is_not_lost(self):
        """R3 N1."""
        for error in (RuntimeError("x"), FeedDenied("HANDSHAKE_REFUSED", 403), ConnectionResetError()):
            with self.subTest(type(error).__name__):
                self.world.broken, engine = None, self.open("POLYMARKET", type(error).__name__.lower())
                self.add(engine, "POLYMARKET")
                program, stop = self.service(polymarket=engine), asyncio.Event()
                task = asyncio.create_task(program.run(stop))
                await self.until(lambda: "FEED_UP" in self.kinds(engine), tick=True)
                program.poll = 0.4  # the source does not look at its socket in the meantime
                await asyncio.sleep(3 * FAST)
                self.world.broken = error
                await asyncio.sleep(0.05)
                stop.set()
                await asyncio.wait_for(task, 3)
                self.assertEqual(asyncio.all_tasks(), {asyncio.current_task()})

    async def test_a_strategy_stopped_during_a_closing_feed_leaves_no_reader(self):
        """R2 B1."""
        engine, program, stop, task = await self.closing_feed()
        at = now()  # one clock reading: the book must not be a millisecond later
        engine.cashout("s", quantity=self.strategy(engine)["quantity"], request="all", now_ms=at, snapshot=Snapshot(
            LONG, at, "h", "h", at, *(((("0.4", "100"),), (("0.5", "100"),)) * 2), "OPEN"))
        engine.change("s", "stop", now_ms=now())
        await self.until(lambda: not program.sources)
        self.assertEqual(len(program.leaving), 1)
        await self.until(lambda: not program.leaving)
        gets = self.world.gets
        for _ in range(20):
            self.world.stamp = now()
            await asyncio.sleep(FAST)
        self.assertEqual(self.world.gets, gets)
        stop.set()
        await asyncio.wait_for(task, 5)

    async def test_a_feed_without_a_current_book_says_so(self):
        """A market that is only silent is neither working nor broken."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        program = self.service(polymarket=engine)
        program.accounts["polymarket"] = ("POLYMARKET", 200, engine)
        async with self.running(program):
            await self.until(lambda: program.sources and program.status()["feeds"][0]["state"] == "UP", tick=True)
            await self.until(lambda: program.status()["feeds"][0]["state"] == "WAITING")
            self.assertEqual(program.status()["feeds"][0]["code"], "STALE")
            await self.until(lambda: program.status()["feeds"][0]["state"] == "UP", tick=True)
        self.assertEqual(self.kinds(engine).count("FEED_UP"), 1)

    async def test_silence_does_not_hide_a_fault(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        program = self.service(polymarket=engine)
        program.accounts["polymarket"] = ("POLYMARKET", 200, engine)
        async with self.running(program):
            await self.until(lambda: "FEED_UP" in self.kinds(engine), tick=True)
            await self.until(lambda: program.status()["feeds"][0]["state"] == "WAITING")  # no book is left on its way
            next(iter(program.sources.values()))[0]._state("DOWN", "X")
            await self.until(lambda: program.status()["feeds"][0]["code"] == "STALE")
            self.assertEqual(program.status()["feeds"][0]["state"], "DOWN")

    async def test_a_result_is_found_on_a_silent_feed(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        program = self.service(polymarket=engine)
        # Stabilize the synthetic shared snapshot while both injected
        # readers observe it; changing it every 4 ms can starve the
        # equality check on slower CI workers. Keep the same assertions.
        async with self.running(program):
            async with asyncio.timeout(30):
                while self.strategy(engine)["quantity"] != "2":
                    self.world.stamp = now()
                    await asyncio.sleep(0.1)
            await self.until(lambda: not engine.wants(LONG, self.world.stamp), tick=True)
            await self.until(lambda: not engine.wants(LONG, self.world.stamp))  # the last book is used, no other follows
            with patch.object(service_module, "_RESULT_EVERY_S", 0):
                self.world.resolved = [0, 10**6]
                async with asyncio.timeout(8):  # before the heartbeat would reconnect and find it
                    await self.until(lambda: self.strategy(engine)["state"] == "STOPPED")
        self.assertEqual(self.strategy(engine)["realized_net"], "-1")

    async def test_a_wrong_outcome_id_never_trades(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", token="7" * 77)
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: program.sources and program.status()["feeds"][0]["code"] == "ASSET_MISMATCH")
        self.assertEqual(self.world.sockets, 0)

    async def test_a_final_market_without_payouts_keeps_the_position(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        program = self.service(polymarket=engine)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2", tick=True)
            self.world.resolved = [10**6, 10**6]
            with patch.object(service_module, "_RESULT_EVERY_S", 0):
                await self.until(lambda: "RESULT_UNUSABLE" in self.kinds(engine))
                await asyncio.sleep(0.05)
        self.assertEqual((self.strategy(engine)["quantity"], self.kinds(engine).count("RESULT_UNUSABLE")), ("2", 1))


class LocalSafetyRegressionTests(ServiceCase):
    async def test_first_notice_checkpoint_excludes_historical_rows_but_preserves_new_ones(self):
        engine = self.open("KALSHI")
        engine.note("SERVICE_STARTED", now_ms=now())
        engine.note("SERVICE_STOPPED", now_ms=now())
        with engine._ledger._connect() as con:
            con.execute("DELETE FROM ps_delivered")  # emulate an older local fixture ledger
        engine = self.open("KALSHI")
        self.assertEqual(engine.undelivered(), [])
        engine.note("SERVICE_STARTED", now_ms=now())
        notices = engine.undelivered()
        self.assertEqual([row["kind"] for row in notices], ["SERVICE_STARTED"])
        self.assertEqual(self.world.gets, 0)

    async def test_child_denial_before_outer_cancellation_is_durable(self):
        for status, expected in ((401, "REVOKED"), (403, "REFUSED"), (451, "PERMANENT")):
            with self.subTest(status=status):
                engine = self.open("POLYMARKET", name=f"p{status}")
                self.add(engine, "POLYMARKET", start=False)
                program = self.service(polymarket=engine)
                program.poll = 60  # the child fails before the outer task polls it
                source = service_module.PolymarketSource(program, engine, POLY_REF, 60000)
                source.tokens = {LONG: 1}
                signalled = asyncio.Event()
                async def fail(*args):
                    signalled.set()
                    raise FeedDenied("HANDSHAKE_REFUSED", status)
                with patch.object(service_module.MarketFeed, "run", fail):
                    task = asyncio.create_task(program._keep(source))
                    key = ("polymarket", "fixture")
                    program.sources[key] = (source, task)
                    await asyncio.wait_for(signalled.wait(), 1)
                    program._drop(key)
                    await asyncio.gather(task, return_exceptions=True)
                    program._verify()
                incidents = engine.incidents()
                self.assertEqual(len(incidents), 1)
                self.assertEqual(incidents[0]["class"], expected)
                self.assertIsNone(incidents[0]["closed_ms"])
                self.assertEqual(source.view["state"], "DENIED")

    async def test_nested_initialization_denial_survives_outer_cancellation(self):
        class QuietSocket:
            async def send(self, message):
                return None
            async def recv(self):
                await asyncio.Event().wait()

        @asynccontextmanager
        async def socket():
            yield QuietSocket()

        for status, expected in ((401, "REVOKED"), (403, "REFUSED"), (451, "PERMANENT")):
            with self.subTest(status=status):
                engine = self.open("POLYMARKET", name=f"q{status}")
                self.add(engine, "POLYMARKET", start=False)
                program = self.service(polymarket=engine)
                program.open_socket = socket
                program.poll = 60
                source = service_module.PolymarketSource(program, engine, POLY_REF, 60000)
                source.tokens = {LONG: 1}
                signalled = asyncio.Event()
                async def fail(*args):
                    signalled.set()
                    raise FeedDenied("REST_DENIED", status)
                with patch.object(service_module.MarketFeed, "reseed", fail):
                    task = asyncio.create_task(program._keep(source))
                    key = ("polymarket", "nested-fixture")
                    program.sources[key] = (source, task)
                    await asyncio.wait_for(signalled.wait(), 1)
                    program._drop(key)
                    await asyncio.gather(task, return_exceptions=True)
                    program._verify()
                incidents = engine.incidents()
                self.assertEqual(len(incidents), 1)
                self.assertEqual(incidents[0]["class"], expected)
                self.assertIsNone(incidents[0]["closed_ms"])
                self.assertEqual(source.view["state"], "DENIED")

    async def test_retirement_denial_remains_authoritative_over_temporary_error(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", start=False)
        program = self.service(kalshi=engine)
        source = service_module.KalshiSource(program, engine, {"ticker": TICKER}, 60000)
        source.tokens = {YES: 1}
        attempts = 0
        async def fail():
            nonlocal attempts
            attempts += 1
            source._state("DENIED", "REST_DENIED", incident="REFUSED")
            raise FeedError("TEMPORARY_FIXTURE")
        with patch.object(source, "run", fail):
            await asyncio.wait_for(program._keep(source), 1)
        self.assertEqual(attempts, 1)
        self.assertEqual(engine.incidents()[0]["class"], "REFUSED")
        self.assertEqual(self.world.gets, 0)

    async def test_initial_observation_reports_existing_holdings_only(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", start=False)
        source = service_module.KalshiSource(self.service(kalshi=engine), engine, {"ticker": TICKER}, 60000)
        source.tokens = {YES: 1}
        source._unavailable_observation(YES, "NO_CURRENT_OBSERVATION")
        self.assertEqual(source.view["state"], "STARTING")
        self.assertEqual(engine.incidents(), [])
        # Synthetic local record for the diagnostic, never a provider position.
        with engine._ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET qty='1' WHERE token=?", (YES,))
        self.assertTrue(engine.has_holdings(YES))
        source._unavailable_observation(YES, "NO_CURRENT_OBSERVATION")
        self.assertEqual(source.view["state"], "WAITING")
        self.assertEqual(engine.exposed()[0]["quantity"], "1")
        self.assertEqual(self.world.gets, 0)

    async def test_unavailable_observation_has_durable_incident(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", start=False)
        source = service_module.KalshiSource(self.service(kalshi=engine), engine, {"ticker": TICKER}, 60000)
        source.tokens = {YES: 1}
        source._state("WAITING", "NO_CURRENT_OBSERVATION")
        first = engine.incidents()
        self.assertEqual(len(first), 1)
        self.assertIsNone(first[0]["closed_ms"])
        source._state("WAITING", "NO_CURRENT_OBSERVATION")
        self.assertEqual(engine.incidents(), first)
        source._unusable()
        second = engine.incidents()
        self.assertEqual(len(second), 1)
        self.assertEqual(second[0]["id"], first[0]["id"])
        self.assertEqual(second[0]["code"], "RESULT_UNUSABLE")
        self.assertIsNone(second[0]["closed_ms"])
        self.assertEqual(self.world.gets, 0)

    async def test_unclean_service_with_bound_market_cannot_read_or_change_local_accounting(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", start=False)
        engine.note("SERVICE_STARTED", now_ms=now())
        before = engine._ledger.state()["receipt_count"]
        for _ in range(2):
            program = self.service(kalshi=engine)
            with self.assertRaisesRegex(AccountingStopped, "UNCLEAN_SERVICE_STATE"):
                await asyncio.wait_for(program.run(asyncio.Event()), 1)
            self.assertEqual(self.world.gets, 0)
            self.assertEqual(engine._ledger.state()["receipt_count"], before)
            self.assertFalse(program.sources)
        self.assertEqual(self.kinds(engine).count("SERVICE_STOPPED"), 0)
        self.assertTrue(engine.events()[-1]["recovery_required"])

    async def test_recovery_after_a_crash_keeps_the_position_and_waits_for_good_books_on_kalshi(self):
        await self.crash_with_a_position("KALSHI", YES)

    async def test_recovery_after_a_crash_keeps_the_position_and_waits_for_good_books_on_polymarket(self):
        await self.crash_with_a_position("POLYMARKET", LONG)

    async def crash_with_a_position(self, provider, token):
        engine = self.open(provider)
        self.add(engine, provider, stop_loss="0.5")
        async with self.running(self.service(**{provider.lower(): engine})):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2", tick=provider == "POLYMARKET")
        engine.note("SERVICE_STARTED", now_ms=now())  # a run that never recorded its end
        with engine._ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET pending=?", (json.dumps({"side": "BUY"}),))
        before, gets = engine._ledger.state(), self.world.gets
        found = engine.recover(confirm=False, now_ms=now())
        self.assertEqual((found["needed"], found["confirmed"], found["denied"]), (True, False, []))
        self.assertEqual(found["holdings"], [{"strategy": "s", "token": token, "quantity": "2"}])
        with self.assertRaisesRegex(AccountingStopped, "UNCLEAN_SERVICE_STATE"):
            await asyncio.wait_for(self.service(**{provider.lower(): engine}).run(asyncio.Event()), 1)
        self.assertTrue(engine.recover(confirm=True, now_ms=now())["confirmed"])
        self.assertEqual((engine._ledger.state(), self.world.gets), (before, gets))
        self.assertEqual([(row["code"], row["class"], row["closed_ms"]) for row in engine.incidents()][:1],
                         [("UNCLEAN_STOP", "TEMPORARY", None)])
        self.assertEqual(engine.exposed()[0]["strategy"], "s")
        with engine._ledger._connect() as con:
            self.assertEqual(con.execute("SELECT pending FROM ps_strategies").fetchall(), [(None,)])
        self.assertFalse(engine.recover(confirm=True, now_ms=now())["needed"])  # once
        self.assertEqual(self.kinds(engine).count("SERVICE_RECOVERED"), 1)
        async with self.running(self.service(**{provider.lower(): engine})):
            await self.until(lambda: engine.incidents()[0]["closed_ms"] is not None, tick=provider == "POLYMARKET")
        started = [row for row in engine.events() if row["kind"] == "SERVICE_STARTED"][-1]
        self.assertFalse(started["after_crash"])
        closed = next(row["seq"] for row in engine.events() if row["kind"] == "INCIDENT_CLOSED")
        fills = [row["seq"] for row in engine.events() if row["receipt"] is not None]
        self.assertFalse([seq for seq in fills if started["seq"] < seq < closed])  # no entry before the good books

    async def test_recovery_covers_what_a_stopped_strategy_holds(self):
        """#268 R1-5"""
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        async with self.running(self.service(kalshi=engine)):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
        engine.change("s", "stop", now_ms=now())
        engine.note("SERVICE_STARTED", now_ms=now())
        engine.recover(confirm=True, now_ms=now())
        self.assertEqual([(row["token"], row["code"]) for row in engine.incidents()], [(YES, "UNCLEAN_STOP")])

    @staticmethod
    def match(*, tag="soccer", updated=None, **event):
        stamp = datetime.fromtimestamp((updated or now()) / 1000, timezone.utc).isoformat().replace("+00:00", "Z")
        return {"tags": [{"id": "1", "slug": "sports"}, {"id": "2", "slug": tag}],
                "events": [{"live": True, "ended": False, "period": "2H", "score": "1-0", "elapsed": "60", "updatedAt": stamp} | event]}

    @staticmethod
    def fast():
        return patch.multiple(service_module, _GAME_EVERY_S=0.01, _GAME_PAUSE_S=0)

    async def play(self, *rules, until, game):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch(rule, name=f"b{n}") for n, rule in enumerate(rules)])
        self.world.game = game
        with self.fast():
            async with self.running(self.service(polymarket=engine)):
                await self.until(lambda: until(engine), tick=True)
        return engine

    async def test_a_condition_on_the_game_decides_a_trade(self):
        """Minute and score come from the provider's own row of the market."""
        rule = {"op": "ONCE", "condition": {"op": "AND", "children": [
            {"op": "GTE", "field": "game_minute", "value": 60}, {"op": "EQ", "field": "goals_difference", "value": 1},
            {"op": "EQ", "field": "goals_home", "value": 1}, {"op": "EQ", "field": "goals_away", "value": 0},
            {"op": "EQ", "field": "goals_total", "value": 1}]}}
        self.enterContext(self.fast())
        engine = await self.play(rule, until=lambda e: self.strategy(e)["quantity"] == "2", game=self.match(updated=now() - 1000))
        self.assertNotIn("GAME_UNAVAILABLE", self.kinds(engine))
        seen = self.world.game_gets
        await asyncio.sleep(0.1)
        self.assertLessEqual(self.world.game_gets, seen + 1)  # with the program, its reads end too

    async def test_the_start_is_known_before_the_game_and_for_any_sport(self):
        """Each of the two is told on its own: a game not begun does not hide its start."""
        starts = datetime.fromtimestamp(now() // 1000 + 1830, timezone.utc)
        game = self.match(tag="tennis", live=False, startTime=starts.strftime("%Y-%m-%dT%H:%M:%SZ")) | {
            "gameStartTime": starts.strftime("%Y-%m-%d %H:%M:%S+00")}
        soon = {"op": "ONCE", "condition": {"op": "BETWEEN", "field": "minutes_to_start", "value": [20, 30]}}
        engine = await self.play(soon, until=lambda e: self.strategy(e)["quantity"] == "2", game=game)
        self.assertNotIn("GAME_UNAVAILABLE", self.kinds(engine))
        self.root = self.root / "both"
        self.root.mkdir(mode=0o700)
        self.world = World()
        engine = await self.play(soon, {"op": "GT", "field": "goals_total", "value": 0}, until=lambda e: self.strategy(e)["quantity"] == "2", game=game)
        self.assertEqual([row["code"] for row in engine.events() if row["kind"] == "GAME_UNAVAILABLE"], ["SPORT_UNSUPPORTED"])

    async def test_an_older_answer_does_not_bring_back_the_old_start(self):
        """#279 R1 B2: the game was put off to tomorrow, and the page of before comes again."""
        def row(updated, minutes, **event):
            starts = datetime.fromtimestamp(now() // 1000 + minutes * 60, timezone.utc)
            return self.match(updated=updated, live=False, startTime=starts.strftime("%Y-%m-%dT%H:%M:%SZ"), **event) | {
                "gameStartTime": starts.strftime("%Y-%m-%d %H:%M:%S+00")}
        begins = {"op": "BETWEEN", "field": "minutes_to_start", "value": [0, 59]}
        for number, rules in enumerate(([begins], [begins, {"op": "GT", "field": "goals_total", "value": 9}])):
            with self.subTest(number):
                self.root = self.root / str(number)
                self.root.mkdir(mode=0o700)
                self.world = World()
                engine = self.open("POLYMARKET")
                self.add(engine, "POLYMARKET", rules=[branch(rule, name=f"b{n}") for n, rule in enumerate(rules)])
                source = service_module.PolymarketSource(self.service(polymarket=engine), engine, POLY_REF, 300000)
                source.tokens = {LONG: None}
                self.enterContext(self.fast())

                async def ask(game):
                    self.world.game = game
                    await source._ask_game()
                    return source.start and round((source.start[1] - now()) / 60000)
                fresh = now()
                self.assertEqual(await ask(row(fresh - 600_000, 30)), 30)
                self.assertEqual(await ask(row(fresh - 60_000, 1440)), 1440)
                read = source.start[0]
                self.assertEqual(await ask(row(fresh - 600_000, 30)), 1440)
                self.assertEqual(source.start[0], read)  # nor does it make the other one younger
                self.assertEqual(await ask(row(fresh + 3600_000, 30)), 1440)  # a time to come is not believed either
                self.assertEqual(await ask(row(fresh - 60_000, 1500)), 1500)  # the same time is not older
                self.assertIsNone(await ask(row(None, 30, updatedAt=None)))  # it could be an old one
                self.assertIsNone(await ask(row(fresh - 600_000, 30)))  # which did not make the old one good
                again = service_module.PolymarketSource(source.service, engine, POLY_REF, 300000)
                again.tokens, source = source.tokens, again  # the feed is opened again
                self.assertIsNone(await ask(row(fresh - 600_000, 30)))
                self.assertEqual(await ask(row(fresh - 60_000, 1500)), 1500)
                codes = [event["code"] for event in engine.events() if event["kind"] == "GAME_UNAVAILABLE"]
                self.assertEqual("START_UNKNOWN" in codes, True)
                self.assertEqual("GAME_NOT_LIVE" in codes, number == 1)  # N3: one reason does not hide the other

    async def test_a_game_that_is_not_known_never_decides(self):
        """Each rule would be true on a zero, on a guess or on the last known value."""
        rule = {"op": "NOT", "children": [{"op": "GT", "field": "goals_total", "value": 900}]}
        minute = {"op": "NOT", "children": [{"op": "GT", "field": "game_minute", "value": 900}]}
        old = now() - 200 * 1000
        for name, game, condition, code in (
                ("old", self.match(updated=old), rule, "GAME_TOO_OLD"), ("other sport", self.match(tag="tennis"), rule, "SPORT_UNSUPPORTED"),
                ("not started", self.match(live=False), rule, "GAME_NOT_LIVE"), ("ended", self.match(ended=True), rule, "GAME_NOT_LIVE"),
                ("no score", self.match(score=None), rule, None), ("odd score", self.match(score="1-0 (4-3)"), rule, None),
                ("no minute", self.match(elapsed="45+2"), minute, None), ("no time", self.match(updatedAt=None), rule, "GAME_TIME_UNKNOWN"),
                ("odd end", self.match(ended="true"), rule, "GAME_NOT_LIVE"), ("no end", self.match(ended=None), rule, "GAME_NOT_LIVE"),
                ("finished", self.match(finishedTimestamp="2026-12-28T20:00:00Z"), rule, "GAME_NOT_LIVE"),
                ("penalties", self.match(period="PEN", score="5-4"), rule, "GAME_PERIOD_UNSUPPORTED"),
                ("full time", self.match(period="FT"), rule, "GAME_PERIOD_UNSUPPORTED"),
                ("no period", self.match(period=None), rule, "GAME_PERIOD_UNSUPPORTED"),
                ("list period", self.match(period=["2H"]), rule, "GAME_PERIOD_UNSUPPORTED"),
                ("odd minute", self.match(elapsed="999"), minute, None), ("half time", self.match(period="HT", elapsed=""), minute, None),
                ("no event", self.match() | {"events": []}, rule, "GAME_NOT_LIVE"),
                ("two games", {"events": self.match()["events"] * 2, "tags": self.match()["tags"]}, rule, "GAME_NOT_LIVE")):
            with self.subTest(name):
                self.root = self.root.parent / self.root.name / name.replace(" ", "-")
                self.root.mkdir(mode=0o700)
                self.world = World()
                engine = await self.play(condition, until=lambda e: self.world.game_gets > 3 and self.program.sources and any(
                    row["accepted"] > 3 for row in self.program.status()["feeds"]), game=game)
                self.assertEqual(self.strategy(engine)["quantity"], "0")
                self.assertFalse([kind for kind in self.kinds(engine) if kind in ("RULE", "DECIDED")])
                self.assertEqual([row["code"] for row in engine.events() if row["kind"] == "GAME_UNAVAILABLE"], [code] if code else [])
                self.root = self.root.parent

    async def test_prices_go_on_without_the_game_but_a_refusal_stops_the_feed(self):
        engine = self.open("POLYMARKET")
        goals = {"op": "GTE", "field": "goals_total", "value": 0}
        self.add(engine, "POLYMARKET", rules=[branch({"op": "OR", "children": [CHEAP["condition"], goals]})], stop_loss="0.5")
        self.world.game, self.world.game_http = self.match(), 500
        with self.fast():
            async with self.running(self.service(polymarket=engine)):
                await self.until(lambda: self.strategy(engine)["quantity"] != "0", tick=True)
                self.assertEqual(self.kinds(engine).count("GAME_UNAVAILABLE"), 1)
                self.world.game_http = 403
                await self.until(lambda: self.program.status()["feeds"][0]["state"] == "DENIED", tick=True)

    async def test_a_known_score_is_forgotten_when_the_next_read_does_not_give_it(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch({"op": "GTE", "field": "goals_total", "value": 9})])
        source = service_module.PolymarketSource(self.service(polymarket=engine), engine, POLY_REF, 60000)
        source.tokens = {LONG: None}
        self.enterContext(self.fast())
        for change in ({"game_http": 500}, {"ended": True}, {"tag": "tennis"}):
            with self.subTest(change):
                self.world.game, self.world.game_http = self.match(), 200
                await source._ask_game()
                self.assertEqual(source.game[1]["goals_total"], 1)
                if "game_http" in change:
                    self.world.game_http = 500
                else:
                    self.world.game = self.match(**change)
                await source._ask_game()
                self.assertIsNone(source.game)
        engine.change("s", "suspend", now_ms=now())  # nobody asks any more
        self.world.game, self.world.game_http = self.match(), 200
        await source._ask_game()
        self.assertIsNone(source.game)

    async def test_the_game_is_read_only_for_who_asks_for_it(self):
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET")
        with self.fast():
            async with self.running(self.service(polymarket=engine)):
                await self.until(lambda: self.strategy(engine)["quantity"] != "0", tick=True)
        self.assertEqual(self.world.game_gets, 0)

    async def test_a_hedge_has_no_rules_about_the_game(self):
        """#272 B1: asking a hedge for its rules stopped the whole program."""
        for name, extra in (("price only", None), ("with the game", {"op": "GTE", "field": "goals_total", "value": 9})):
            with self.subTest(name):
                engine, other = self.open("POLYMARKET", name.replace(" ", "")), self.open("KALSHI", "k" + name.replace(" ", ""))
                self.add(engine, "POLYMARKET", rules=[branch(CHEAP)] + ([branch(extra, name="g")] if extra else []))
                operate(engine, "POLYMARKET", {"action": "add_market", "market": "m-other", "token": OTHER, "reference": POLY_REF}, now=now())
                operate(engine, "POLYMARKET", {"action": "create_hedge", "strategy": "h", "parent": "s", "token": OTHER, "loss": "0.1",
                                               "ratio": "1", "budget": "10"}, now=now())
                operate(engine, "POLYMARKET", {"action": "start", "strategy": "h"}, now=now())
                self.add(other, "KALSHI")
                self.world.game, self.world.bids, self.world.asks = self.match(), [level("0.4")], [level("0.5")]

                def quietly(check):  # with two feeds ``tick`` would move the book during its own check
                    if now() - self.world.stamp > 300:
                        self.world.stamp = now()
                    return check()
                with self.fast():
                    async with self.running(self.service(polymarket=engine, kalshi=other)):
                        await self.until(lambda: quietly(lambda: "0" not in (self.strategy(engine)["quantity"], self.strategy(other)["quantity"])))
                        await self.until(lambda: quietly(lambda: "HEDGE" in self.kinds(engine)))

    async def test_a_silent_provider_of_the_game_keeps_nobody_waiting(self):
        """#272 R1-2: book, entry and stop loss go on while the read of the game hangs."""
        engine = self.open("POLYMARKET")
        goals = {"op": "GTE", "field": "goals_total", "value": 9}
        self.add(engine, "POLYMARKET", rules=[branch(CHEAP), branch(goals, name="g")], stop_loss="0.5")
        self.world.game = self.match()
        self.world.game_gate.clear()
        try:
            with self.fast():
                async with self.running(self.service(polymarket=engine)):
                    await self.until(lambda: self.strategy(engine)["quantity"] == "2", tick=True)
                    self.world.bids, self.world.asks = [level("0.2")], [level("0.9")]
                    await self.until(lambda: "STOP_LOSS" in self.kinds(engine), tick=True)
                    self.assertEqual(self.world.game_gets, 1)
        finally:
            self.world.game_gate.set()

    async def test_an_older_answer_does_not_replace_a_newer_one(self):
        """#272 R1-7"""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch({"op": "GTE", "field": "goals_total", "value": 9})])
        source = service_module.PolymarketSource(self.service(polymarket=engine), engine, POLY_REF, 60000)
        source.tokens = {LONG: None}
        at = now()
        with self.fast():
            for updated, score, goals in ((at - 1000, "1-0", 1), (at - 5000, "0-0", 1), (at - 1000, "2-0", 2), (at - 500, "3-0", 3)):
                self.world.game = self.match(updated=updated, score=score)
                await source._ask_game()
                self.assertEqual(source.game[1]["goals_total"], goals)
            self.world.game_http = 500
            await source._ask_game()
            self.world.game_http, self.world.game = 200, self.match(updated=at - 5000)
            await source._ask_game()
        self.assertIsNone(source.game)

    async def test_a_note_that_a_busy_ledger_refused_is_written_later(self):
        """#272 R1-6"""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch({"op": "GTE", "field": "goals_total", "value": 9})])
        source = service_module.PolymarketSource(self.service(polymarket=engine), engine, POLY_REF, 60000)
        source.tokens = {LONG: None}
        self.world.game = self.match(live=False)
        busy = sqlite3.OperationalError("locked")
        busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
        with self.fast():
            with patch.object(engine, "note", side_effect=busy):
                task = asyncio.create_task(source._follow_game())
                await self.until(lambda: self.world.game_gets > 2)
                self.assertFalse(task.done())
            await self.until(lambda: "GAME_UNAVAILABLE" in self.kinds(engine))
            seen = self.world.game_gets
            await self.until(lambda: self.world.game_gets > seen + 2)
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        self.assertEqual(self.kinds(engine).count("GAME_UNAVAILABLE"), 1)

    def followed(self):
        """A market whose game is asked by hand."""
        engine = self.open("POLYMARKET")
        self.add(engine, "POLYMARKET", rules=[branch({"op": "GTE", "field": "goals_total", "value": 9})])
        source = service_module.PolymarketSource(self.service(polymarket=engine), engine, POLY_REF, 60000)
        source.tokens = {LONG: None}
        return engine, source, lambda: [row["code"] for row in engine.events() if row["kind"] == "GAME_UNAVAILABLE"]

    async def test_a_time_in_the_future_does_not_hide_the_right_ones(self):
        """#272 R2-3"""
        _, source, codes = self.followed()
        with self.fast():
            self.world.game = self.match(updated=now() + 3600_000)
            await source._ask_game()
            self.assertEqual((source.game, codes()), (None, ["GAME_TIME_AHEAD"]))
            self.world.game = self.match(updated=now() - 500)
            await source._ask_game()
            self.assertEqual(source.game[1]["goals_total"], 1)
            self.world.game = self.match(updated=now() + 3000)  # two clocks are never the same
            await source._ask_game()
            self.assertIsNotNone(source.game)

    async def test_a_source_that_comes_and_goes_does_not_fill_the_events(self):
        """#272 R2-5"""
        _, source, codes = self.followed()
        self.world.game = self.match()
        clock = Mock(wraps=time, monotonic=Mock(return_value=1000.0))
        with self.fast(), patch.object(service_module, "time", clock):
            for _ in range(5):
                for self.world.game_http in (500, 200):
                    await source._ask_game()
                    clock.monotonic.return_value += 15
            self.assertEqual(len(codes()), 1)
            self.world.game = self.match(live=False)  # another reason is not hidden
            await source._ask_game()
            self.assertEqual(codes()[1:], ["GAME_NOT_LIVE"])
            self.world.game_http = 500
            await source._ask_game()
            self.assertEqual(len(codes()), 2)
            clock.monotonic.return_value += 600  # and one that lasts is told again, once
            for _ in range(3):
                await source._ask_game()
                clock.monotonic.return_value += 600
            self.assertEqual((len(codes()), codes()[2]), (3, codes()[0]))

    async def test_an_accounting_error_of_the_game_is_never_lost(self):
        """#272 R2-4: also when the feed ends in the same moment, for another reason or because nobody needs it."""
        for reason in ("cancelled", "failed"):
            with self.subTest(reason):
                self.root = self.root.parent / self.root.name / reason
                self.root.mkdir(mode=0o700)
                _, source, _ = self.followed()
                began = asyncio.Event()

                async def broken(self):
                    began.set()
                    try:
                        await asyncio.sleep(9)
                    finally:
                        raise service_module.AccountingStopped("LEDGER_FAILED")

                async def ended(self, connect):
                    await asyncio.sleep(9 if reason == "cancelled" else 0)
                    raise service_module.FeedError("ANOTHER")
                with patch.object(service_module.PolymarketSource, "_follow_game", broken), patch.object(service_module.MarketFeed, "run", ended):
                    task = asyncio.create_task(source.run())
                    await began.wait()
                    if reason == "cancelled":
                        task.cancel()
                    with self.assertRaisesRegex(service_module.AccountingStopped, "^LEDGER_FAILED$"):
                        await task
                self.root = self.root.parent

    async def test_games_are_read_one_at_a_time(self):
        engine, inside, most = self.open("POLYMARKET"), [], []
        self.add(engine, "POLYMARKET", rules=[branch({"op": "GTE", "field": "goals_total", "value": 9})])
        program = self.service(polymarket=engine)
        self.world.game = self.match()
        read = Mock(side_effect=lambda *a, **kw: (inside.append(1), most.append(len(inside)), time.sleep(0.02),
                                                 inside.pop(), PolymarketPublicRead.read(program.readers["POLYMARKET"], *a, **kw))[-1])
        program.readers["POLYMARKET_GAME"] = Mock(read=read)
        sources = [service_module.PolymarketSource(program, engine, POLY_REF, 60000) for _ in range(5)]
        for source in sources:
            source.tokens = {LONG: None}
        began = time.monotonic()
        with self.fast(), patch.object(service_module, "_GAME_PAUSE_S", 0.05):
            await asyncio.gather(*(source._ask_game() for source in sources))
        self.assertGreaterEqual(time.monotonic() - began, 0.35)  # and with a pause after each
        self.assertEqual((max(most), read.call_count), (1, 5))
        self.assertTrue(all(source.game for source in sources))

    def test_the_channel_of_the_game_is_its_own_and_shares_every_pause(self):
        readers = service_module.direct_readers()
        pairs = [(readers[name].transport, readers[name + "_GAME"].transport) for name in ("POLYMARKET", "KALSHI")]
        for prices, game in pairs:
            self.assertIsNot(prices, game)
            self.assertIsNot(prices._lock, game._lock)
        self.assertIsNot(pairs[0][0]._hold, pairs[1][0]._hold)  # a provider's pause is not another's
        for limited, other in [*pairs, *((game, prices) for prices, game in pairs)]:
            limited._hold["until"], limited.request, other.request = 0, lambda *_: (429, b""), Mock(return_value=(200, b"{}"))
            self.assertEqual(limited("GET", "u", ())[0], 429)
            self.assertEqual(other("GET", "u", ())[0], 429)
            other.request.assert_not_called()
            limited._hold["until"] = until = time.monotonic() + 9999
            limited._pause(1)
            self.assertEqual(other._hold["until"], until)  # a short pause does not shorten a long one

    def test_a_crossing_of_the_score_is_refused(self):
        """#272 R1-4: it would be accepted and almost never seen."""
        rule = {"op": "CROSS_ABOVE", "field": "goals_total", "value": 1, "max_gap_s": 60}
        for name, wrong in (("alone", rule), ("inside", {"op": "NOT", "children": [rule]})):
            with self.subTest(name), self.assertRaisesRegex(EngineError, "^ENGINE_GAME_CROSS$"):
                self.add(self.open("POLYMARKET", name), "POLYMARKET", rules=[branch(wrong)])
        self.add(self.open("POLYMARKET", "price"), "POLYMARKET", rules=[branch(rule | {"field": "ask_micros", "value": 500000})])

    def test_a_field_nobody_tells_is_refused(self):
        rule = {"op": "GTE", "field": "goals_total", "value": 1}
        for provider in ("POLYMARKET", "KALSHI"):
            for bad in ("corners", "score"):
                engine = self.open(provider, provider.lower() + bad)
                with self.subTest(bad), self.assertRaisesRegex(ValueError, "Unknown field"):
                    self.add(engine, provider, rules=[branch(rule | {"field": bad})])
                self.assertEqual(engine.report()["strategies"], [])

    async def test_kalshi_a_condition_on_the_game_decides_a_trade(self):
        """End to end: the event of the market, its one game, and a clock that has been seen to move."""
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", rules=[branch({"op": "ONCE", "condition": {"op": "AND", "children": [
            {"op": "GTE", "field": "game_minute", "value": 60}, {"op": "EQ", "field": "goals_home", "value": 1},
            {"op": "EQ", "field": "goals_away", "value": 0}]}})], stop_loss="0.5")
        with self.fast():
            async with self.running(self.service(kalshi=engine)):
                await self.until(lambda: self.world.game_gets > 6 and self.program.status()["feeds"][0]["accepted"] > 3)
                self.assertEqual(self.strategy(engine)["quantity"], "0")  # the same minute, again and again: it could be stuck
                self.world.live = kalshi_live(time="61'")
                await self.until(lambda: self.strategy(engine)["quantity"] == "2")
                self.world.game_http = 500  # without the game the protections go on
                self.world.kalshi = {"yes_dollars": [["0.1000", "100.00"]], "no_dollars": [["0.5000", "100.00"]]}
                await self.until(lambda: {"STOP_LOSS", "GAME_UNAVAILABLE"} <= set(self.kinds(engine)))
                self.assertEqual(self.kinds(engine).count("GAME_UNAVAILABLE"), 1)
                self.world.game_http = 403
                await self.until(lambda: self.program.status()["feeds"][0]["state"] == "DENIED")
                seen = self.world.gets
                await asyncio.sleep(0.1)
                self.assertLessEqual(self.world.gets, seen + 1)

    async def test_kalshi_a_silent_provider_of_the_game_keeps_nobody_waiting(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", rules=[branch(CHEAP), branch({"op": "GTE", "field": "goals_total", "value": 9}, name="g")], stop_loss="0.5")
        self.world.game_gate.clear()
        try:
            with self.fast():
                async with self.running(self.service(kalshi=engine)):
                    await self.until(lambda: self.strategy(engine)["quantity"] == "2")
                    self.world.kalshi = {"yes_dollars": [["0.1000", "100.00"]], "no_dollars": [["0.5000", "100.00"]]}
                    await self.until(lambda: "STOP_LOSS" in self.kinds(engine))
                    self.assertEqual(self.world.game_gets, 1)
        finally:
            self.world.game_gate.set()

    async def test_kalshi_the_game_is_read_only_for_who_asks_for_it(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        with self.fast():
            async with self.running(self.service(kalshi=engine)):
                await self.until(lambda: self.strategy(engine)["quantity"] != "0")
        self.assertEqual(self.world.game_gets, 0)

    def clocked(self, *account):
        """A Kalshi source whose game is read by hand, at the times the test says."""
        engine = self.open("KALSHI", *account)
        self.add(engine, "KALSHI", rules=[branch({"op": "GTE", "field": "goals_total", "value": 9})])
        at = Mock(return_value=10**12)
        program = self.service(kalshi=engine)
        program.clock = at
        source = service_module.KalshiSource(program, engine, {"ticker": TICKER}, 60000)
        source.tokens, source.event = {YES: None}, "KXTEST-26"

        async def ask(after, **change):
            at.return_value += after * 1000
            self.world.live = kalshi_live(**change)
            await source._ask_game()
            return source.game and (round((at.return_value - source.game[0]) / 1000), source.game[1])
        return engine, source, ask, lambda: [row["code"] for row in engine.events() if row["kind"] == "GAME_UNAVAILABLE"]

    async def test_kalshi_the_age_of_the_game_is_the_last_time_its_clock_moved(self):
        """The provider publishes no time: a frozen page must not pass for a fresh one."""
        _, _, ask, codes = self.clocked()
        def values(minute, home, away=0):
            return {"game_minute": minute, "goals_home": home, "goals_away": away, "goals_total": home + away, "goals_difference": home - away}
        self.enterContext(self.fast())
        self.assertIsNone(await ask(0, time="60'"))
        self.assertIsNone(await ask(15, time="60'"))
        self.assertEqual(await ask(20, time="61'"), (20, values(61, 1)))  # it moved some time after the read before
        self.assertEqual(await ask(15, time="61'", home_same_game_score=2), (15, values(61, 2)))  # a goal does not wait for the minute
        self.assertEqual(await ask(10, time="60'", home_same_game_score=1), (25, values(61, 2)))  # an older page
        self.assertEqual(await ask(15, time="62'", home_same_game_score=1), (15, values(62, 1)))  # a goal taken back
        self.assertEqual(await ask(180 - 15, time="62'"), (180, values(62, 1)))
        self.assertEqual(codes(), [])
        self.assertIsNone(await ask(1, time="62'"))
        self.assertEqual(codes(), ["GAME_TOO_OLD"])
        self.assertEqual((await ask(15, time="63'"))[0], 15)

    async def test_kalshi_a_goal_is_a_change_once_whatever_its_minute_does(self):
        """#299 R1 B1: within a minute the clock does not move, and the goal looked like a contradiction."""
        self.enterContext(self.fast())
        rule = {"op": "CHANGED", "field": "goals_total", "max_gap_s": 300}
        for name, reads, expected in (
                ("goal in the middle of a minute", [("61'", 1), ("61'", 1), ("61'", 2), ("61'", 2), ("62'", 2)], [2]),
                ("minute that stands still", [("90'", 1), *[("90'", 1)] * 9, ("90'", 2), ("90'", 2)], [10]),
                ("older page in between", [("61'", 1), ("61'", 2), ("61'", 1), ("61'", 2), ("61'", 1), ("61'", 2), ("62'", 2)], [1]),
                ("goal taken back", [("61'", 1), ("61'", 2), ("61'", 1), ("61'", 1), ("62'", 1)], [1, 4]),
                ("two goals", [("61'", 1), ("61'", 2), ("61'", 3)], [1, 2]),
                ("taken back and scored again", [("61'", 2), ("62'", 1), ("62'", 1), ("62'", 2), ("63'", 2)], [1, 3]),
                ("older minute with a score never seen", [("61'", 1), ("60'", 4), ("61'", 1), ("61'", 4)], [3]),
                ("a page without the score", [("61'", 1), ("61'", None), ("61'", 1), ("61'", 2)], [3])):
            with self.subTest(name):
                engine, source, ask, codes = self.clocked(name.replace(" ", "-"))
                state = TemporalEvaluator(compile_rule({"version": 1, "condition": rule}, RULE_FIELDS))
                await ask(0, time="60'")
                seen, hidden = [], []
                for turn, (minute, score) in enumerate(reads):
                    now = source.service.clock.return_value + 15000
                    await ask(15, time=minute, home_same_game_score=score)
                    if source.game and minute != "60'":  # the minute is known also when the score is not
                        self.assertEqual(source.game[1]["game_minute"], int(minute[:-1]))
                        self.assertIn(source.game[1].get("goals_home"), (None, score))  # never one that the page does not say
                        hidden += [turn] * (score is not None and "goals_home" not in source.game[1])
                    if state.step(engine._game_fields(source.game), at=datetime.fromtimestamp(now / 1000, timezone.utc)).truth is Truth.TRUE:
                        seen.append(turn)
                self.assertEqual((seen, hidden), (expected, {"older page in between": [2, 4], "goal taken back": [2, 3]}.get(name, [])))
                self.assertEqual(set(codes()), {"GAME_SCORE_UNCERTAIN"} if name in ("older page in between", "goal taken back") else set())

    async def test_kalshi_a_pause_of_the_reads_proves_nothing(self):
        _, _, ask, codes = self.clocked()
        self.enterContext(self.fast())
        await ask(0, time="60'")
        self.assertIsNotNone(await ask(15, time="61'"))
        self.assertIsNone(await ask(181, time="64'"))  # it can have moved at once and then stopped
        self.assertIsNone(await ask(15, time="64'"))
        self.assertEqual((await ask(15, time="65'"))[0], 15)
        self.assertEqual(codes(), [])

    async def test_kalshi_a_page_that_cannot_be_used_proves_nothing_either(self):
        """#274 R1 N1: the clock moved since the last usable page, not since a refused one."""
        self.enterContext(self.fast())
        for refused in ({"live_data_delayed": True}, {"status": "closed"}):
            for times, told in ((4, 75), (40, None)):
                with self.subTest(refused=refused, times=times):
                    _, _, ask, _ = self.clocked(f"{next(iter(refused))[0]}{times}")
                    await ask(0, time="60'")
                    self.assertIsNotNone(await ask(15, time="61'"))
                    for _ in range(times):
                        self.assertIsNone(await ask(15, time="62'", **refused))
                    found = await ask(15, time="62'")
                    self.assertEqual(found and found[0], told)

    async def test_kalshi_a_local_clock_put_back_starts_again(self):
        """#274 R1 N2"""
        _, _, ask, _ = self.clocked()
        self.enterContext(self.fast())
        await ask(0, time="60'")
        self.assertIsNotNone(await ask(15, time="61'"))
        self.assertIsNone(await ask(-600, time="61'"))
        for _ in range(3):
            self.assertIsNone(await ask(15, time="61'"))
        self.assertEqual((await ask(15, time="62'"))[0], 15)

    async def test_kalshi_a_wrong_minute_does_not_hide_the_rest_of_the_game(self):
        _, _, ask, codes = self.clocked()
        self.enterContext(self.fast())
        await ask(0, time="60'")
        await ask(15, time="89'")
        for _ in range(12):
            await ask(15, time="61'")
        self.assertEqual(codes(), ["GAME_TOO_OLD"])
        await ask(15, time="64'")
        self.assertEqual((await ask(15, time="65'"))[1]["game_minute"], 65)

    async def test_kalshi_a_frozen_first_page_is_told(self):
        _, _, ask, codes = self.clocked()
        self.enterContext(self.fast())
        for _ in range(14):
            self.assertIsNone(await ask(15, time="60'"))
        self.assertEqual(codes(), ["GAME_TOO_OLD"])

    async def test_kalshi_through_half_time_and_added_time(self):
        _, _, ask, _ = self.clocked()
        self.enterContext(self.fast())
        await ask(0, half="1st", time="44'")
        self.assertEqual((await ask(15, half="1st", time="45'"))[1]["game_minute"], 45)
        self.assertNotIn("game_minute", (await ask(60, half="1st", time="45+1'"))[1])
        found = await ask(60, half="Halftime", time="46'")
        self.assertEqual((found[0], "game_minute" in found[1], found[1]["goals_home"]), (60, False, 1))
        self.assertEqual((await ask(15, half="Halftime", time="45'"))[0], 75)  # its clock says nothing there
        self.assertEqual((await ask(60, half="2nd", time="45'"))[1]["game_minute"], 45)
        self.assertEqual((await ask(60, half="2nd", time="90'"))[0], 60)
        self.assertNotIn("game_minute", (await ask(60, half="2nd", time="90+1'"))[1])

    async def test_kalshi_which_game_is_asked_once(self):
        _, source, ask, codes = self.clocked()
        self.enterContext(self.fast())
        event, source.event = source.event, None
        self.assertIsNone(await ask(0))
        self.assertEqual((self.world.game_gets, codes()), (0, []))  # its market has not been read yet
        source.event, good, self.world.milestones = event, self.world.milestones, []
        await ask(15)
        self.assertEqual((self.world.game_gets, codes()), (1, ["GAME_UNKNOWN"]))
        self.world.milestones = good
        await ask(15), await ask(15)
        self.assertEqual(self.world.game_gets, 4)
        self.assertIsNone(await ask(15, status="finished"))
        self.assertEqual(codes(), ["GAME_UNKNOWN", "GAME_NOT_LIVE"])

    async def test_kalshi_the_start_is_read_now_and_then_without_the_game(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", rules=[branch({"op": "BETWEEN", "field": "minutes_to_start", "value": [0, 60]})])
        program = self.service(kalshi=engine)
        source = service_module.KalshiSource(program, engine, {"ticker": TICKER}, 60000)
        at = program.clock = Mock(return_value=1798488000000)
        source.tokens, source.event = {YES: None}, None
        self.enterContext(self.fast())

        def codes():
            return [row["code"] for row in engine.events() if row["kind"] == "GAME_UNAVAILABLE"]

        async def ask(after):
            at.return_value += after * 1000
            await source._ask_game()
            return source.start and source.start[1] - 1798488000000, self.world.game_gets
        self.assertEqual((await ask(0), codes()), ((None, 0), []))  # its market has not been read yet
        source.event = "KXTEST-26"
        self.assertEqual((await ask(0), codes()), ((None, 1), ["START_UNKNOWN"]))
        self.world.milestones[0] |= {"type": "tennis_match", "start_date": "2026-12-28T21:00:00Z"}
        self.assertEqual([await ask(after) for after in (60, 299, 1)], [(3600000, 2), (3600000, 2), (3600000, 3)])
        self.world.milestones[0]["start_date"] = "2026-12-28T22:00:00Z"
        self.assertEqual(await ask(300), (7200000, 4))  # moved by an hour
        self.world.game_http = 500
        self.assertEqual((await ask(300), codes()[1:]), ((7200000, 5), ["PROVIDER_HTTP_ERROR"]))  # the engine knows for how long it holds
        self.world.game_http, self.world.milestones, good = 200, [], self.world.milestones
        self.assertEqual(await ask(300), (None, 6))
        self.world.milestones = good
        self.assertEqual([await ask(60), await ask(-20)], [(7200000, 7), (7200000, 8)])  # a clock put back: read again
        with patch.object(service_module, "_GAME_NOTE_EVERY_S", 0):
            for self.world.milestones in ([], [], good, []):
                await ask(300)
        self.assertEqual(codes()[2:], ["START_UNKNOWN"] * 2)  # told once, and again when it was known meanwhile
        engine.change("s", "stop", now_ms=at.return_value)
        source.start = 1, 2
        self.assertEqual(await ask(300), (None, 12))
        self.assertIsNone(source.game)

    async def test_kalshi_the_start_and_the_game_fail_each_on_its_own(self):
        """#279 R1 B1: another strategy asks for the start, and its route is down."""
        engine, source, ask, codes = self.clocked()
        self.add(engine, "KALSHI", name="t", rules=[branch({"op": "BETWEEN", "field": "minutes_to_start", "value": [0, 60]})])
        self.enterContext(self.fast())
        self.world.milestones[0]["start_date"] = "2026-12-28T21:00:00Z"
        await ask(0, time="60'")
        self.assertIsNotNone(await ask(15, time="61'"))
        begun = source.start
        for first, change in (62, {"milestones_http": 500}), (72, {"milestones": [self.world.milestones[0] | {"start_date": "2026-12-28T21:00:00"}]}):
            vars(self.world).update(milestones_http=200, **{} if "milestones" in change else {"milestones": self.world.milestones})
            vars(self.world).update(change)
            for minute in range(first, first + 10):
                self.assertEqual((await ask(60, time=f"{minute}'"))[1]["game_minute"], minute)
        self.assertEqual(source.start, begun)
        self.assertEqual(sorted(codes()), ["INVALID_RESPONSE", "PROVIDER_HTTP_ERROR", "START_UNKNOWN"])
        self.world.milestones, self.world.milestones_http = [self.world.milestones[0] | {"start_date": "2026-12-28T21:00:00Z"}], 200
        self.world.game_http = 500  # and now both
        self.assertIsNone(await ask(60, time="83'"))
        self.world.game_http, source._read_game = 200, AsyncMock(side_effect=KalshiReadError("PROVIDER_HTTP_ERROR", 500))
        self.assertIsNone(await ask(60, time="84'"))
        self.assertGreater(source.start[0], begun[0])  # only the game
        self.world.milestones_http = 403  # a refusal still ends the feed
        with self.assertRaises(FeedDenied):
            await ask(400)

    async def test_kalshi_an_older_page_does_not_bring_back_the_old_start(self):
        """#279 R2 N1, N5."""
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", rules=[branch({"op": "BETWEEN", "field": "minutes_to_start", "value": [0, 59]})])
        program = self.service(kalshi=engine)
        at = program.clock = Mock(return_value=1798488000000)  # 20:00
        source = service_module.KalshiSource(program, engine, {"ticker": TICKER}, 60000)
        source.tokens, source.event = {YES: None}, "KXTEST-26"
        self.enterContext(self.fast())

        async def ask(after, starts, updated, http=200):
            at.return_value += after * 1000
            self.world.milestones_http = http
            self.world.milestones = [self.world.milestones[0] | {"start_date": f"2026-12-{starts}Z", "last_updated_ts": updated and f"2026-12-{updated}Z"}]
            seen = self.world.game_gets
            await source._ask_game()
            return source.start and (source.start[1] - 1798488000000) // 60000, self.world.game_gets - seen
        old, new = ("28T20:30:00", "28T19:00:00"), ("29T20:00:00", "28T19:09:00")
        self.assertEqual(await ask(0, *old), (30, 1))
        self.assertEqual(await ask(300, *new), (1440, 1))
        self.assertEqual(await ask(300, *old), (1440, 1))
        self.assertEqual(await ask(59, *new), (1440, 0))  # not at every round
        self.assertEqual(await ask(1, *new), (1440, 1))
        self.assertEqual(await ask(300, old[0], "28T23:00:00"), (1440, 1))  # a time to come
        self.assertEqual(await ask(60, *new, http=500), (1440, 1))
        self.assertEqual([await ask(after, *new, http=500) for after in (15, 44, 1)], [(1440, 0), (1440, 0), (1440, 1)])
        self.assertEqual(await ask(-3600, *new), (1440, 1))  # a clock put back does not wait
        self.assertEqual(await ask(300, old[0], None), (None, 1))
        self.assertEqual([await ask(after, old[0], None) for after in (59, 1)], [(None, 0), (None, 1)])  # nor when it is not published
        self.assertEqual([row["code"] for row in engine.events() if row["kind"] == "GAME_UNAVAILABLE"],
                         ["GAME_TIME_AHEAD", "PROVIDER_HTTP_ERROR", "START_UNKNOWN"])

    async def test_kalshi_a_rule_that_is_off_does_not_ask_for_the_game(self):
        """#280 R1 N1: its route refuses, and prices, protections and a new start of the program go on."""
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", start=False, stop_loss="0.3", rules=[
            branch({"op": "GTE", "field": "goals_home", "value": 0}, name="goals"), branch({"op": "GTE", "field": "minutes_to_start", "value": 1}, name="start"),
            branch(CHEAP, name="price")])
        for rule in ("goals", "start"):
            engine.switch_rule("s", rule=rule, on=False, now_ms=now())
        engine.change("s", "start", now_ms=now())
        self.world.game_http = 403
        with self.fast():
            async with self.running(self.service(kalshi=engine)):
                await self.until(lambda: self.strategy(engine)["quantity"] == "2")
            engine = self.open("KALSHI")
            async with self.running(self.service(kalshi=engine)):
                self.world.kalshi = {"yes_dollars": [["0.1000", "50.00"]], "no_dollars": [["0.8500", "50.00"]]}
                await self.until(lambda: self.strategy(engine)["quantity"] == "0")
                self.assertEqual((self.world.game_gets, self.program.status()["feeds"][0]["state"]), (0, "UP"))
                engine.switch_rule("s", rule="start", on=True, now_ms=now())  # wanted again: a refusal is a refusal
                await self.until(lambda: self.program.status()["feeds"][0]["state"] == "DENIED")
                self.assertEqual(self.world.game_gets, 1)

    async def test_kalshi_a_rule_on_the_start_decides_a_trade(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", rules=[branch({"op": "ONCE", "condition": {"op": "BETWEEN", "field": "minutes_to_start", "value": [0, 60]}})])
        self.world.milestones[0]["start_date"] = datetime.fromtimestamp(now() / 1000 + 1800, timezone.utc).isoformat()
        with self.fast():
            async with self.running(self.service(kalshi=engine)):
                await self.until(lambda: self.strategy(engine)["quantity"] == "2")
        self.assertNotIn("GAME_UNAVAILABLE", self.kinds(engine))

    async def test_kalshi_an_accounting_error_of_the_game_is_never_lost(self):
        _, source, _, _ = self.clocked()
        began = asyncio.Event()

        async def broken(self):
            began.set()
            try:
                await asyncio.sleep(9)
            finally:
                raise service_module.AccountingStopped("LEDGER_FAILED")
        with patch.object(service_module.PolymarketSource, "_follow_game", broken), patch.object(service_module._Source, "_follow_game", broken):
            task = asyncio.create_task(source.run())
            await began.wait()
            task.cancel()
            with self.assertRaisesRegex(service_module.AccountingStopped, "^LEDGER_FAILED$"):
                await task

    async def test_an_account_refused_at_the_start_does_not_mark_the_others(self):
        """#268 R2-1, B: one account closed cleanly, the other not."""
        clean, crashed = self.open("KALSHI", "clean"), self.open("KALSHI", "crashed")
        for engine, end in ((clean, "SERVICE_STOPPED"), (crashed, "FEED_UP")):
            self.add(engine, "KALSHI", start=False)
            engine.note("SERVICE_STARTED", now_ms=now())
            engine.note(end, now_ms=now())
        accounts = {"clean": ("KALSHI", 60000, clean), "crashed": ("KALSHI", 60000, crashed)}

        def service():
            return PaperService(accounts, poll_ms=1000, readers=self.world.readers(), open_socket=self.world.socket)
        before = clean.events()
        for _ in range(3):
            with self.assertRaisesRegex(AccountingStopped, "UNCLEAN_SERVICE_STATE"):
                await asyncio.wait_for(service().run(asyncio.Event()), 1)
        self.assertEqual(clean.events(), before)
        self.assertEqual([engine.recover(confirm=True, now_ms=now())["needed"] for engine in (clean, crashed)], [False, True])
        async with self.running(service()):
            await self.until(lambda: self.kinds(clean)[-1] == self.kinds(crashed)[-1] == "SERVICE_STARTED")
        self.assertEqual([engine.digest("me", now_ms=now())["unclean_stops"] for engine in (clean, crashed)], [0, 1])

    async def test_a_start_that_fails_half_way_leaves_no_account_interrupted(self):
        engines = {name: self.open("KALSHI", name) for name in ("first", "second")}
        for engine in engines.values():
            self.add(engine, "KALSHI", start=False)
        program = PaperService({name: ("KALSHI", 60000, engine) for name, engine in engines.items()}, poll_ms=1000,
                               readers=self.world.readers(), open_socket=self.world.socket)
        busy = sqlite3.OperationalError("database is locked")
        busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
        with patch.object(engines["second"], "note", side_effect=busy):
            with self.assertRaisesRegex(FeedError, "LEDGER_BUSY"):
                await asyncio.wait_for(program.run(asyncio.Event()), 1)
        self.assertEqual([engine.must_recover() for engine in engines.values()], [False, False])
        self.assertEqual(self.kinds(engines["first"])[-2:], ["SERVICE_STARTED", "SERVICE_STOPPED"])
        self.assertNotIn("SERVICE_STARTED", self.kinds(engines["second"]))

    async def test_a_refused_start_that_fails_half_way_keeps_every_need_of_recovery(self):
        """#268 R3-2"""
        engines = {name: self.open("KALSHI", name) for name in ("first", "second")}
        for engine in engines.values():
            self.add(engine, "KALSHI", start=False)
            engine.note("SERVICE_STARTED", now_ms=now())
        busy = sqlite3.OperationalError("database is locked")
        busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
        program = PaperService({name: ("KALSHI", 60000, engine) for name, engine in engines.items()}, poll_ms=1000,
                               readers=self.world.readers(), open_socket=self.world.socket)
        with patch.object(engines["second"], "note", side_effect=busy), self.assertRaisesRegex(FeedError, "LEDGER_BUSY"):
            await asyncio.wait_for(program.run(asyncio.Event()), 1)
        self.assertEqual([engine.must_recover() for engine in engines.values()], [True, True])

    async def test_a_market_added_after_the_check_still_refuses_the_start(self):
        """#268 R3-1: the check saw no market, the note does."""
        engines = {name: self.open("KALSHI", name) for name in ("first", "second")}
        engines["second"].note("SERVICE_STARTED", now_ms=now())
        real = engines["second"].must_recover

        def check():
            found = real()
            self.add(engines["second"], "KALSHI", start=False)
            return found
        program = PaperService({name: ("KALSHI", 60000, engine) for name, engine in engines.items()}, poll_ms=1000,
                               readers=self.world.readers(), open_socket=self.world.socket)
        with patch.object(engines["second"], "must_recover", check), self.assertRaisesRegex(AccountingStopped, "UNCLEAN_SERVICE_STATE"):
            await asyncio.wait_for(program.run(asyncio.Event()), 1)
        self.assertEqual(self.kinds(engines["first"]), ["SERVICE_STARTED", "SERVICE_STOPPED"])
        self.assertTrue(engines["second"].must_recover())
        self.assertEqual(engines["second"].digest("me", now_ms=now())["unclean_stops"], 1)

    async def test_recovery_never_reopens_a_provider_denial(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        engine.incident([YES], "REVOKED", code="REST_DENIED", now_ms=now())
        engine.note("SERVICE_STARTED", now_ms=now())
        found = engine.recover(confirm=True, now_ms=now())
        self.assertEqual(found["denied"], [{"token": YES, "class": "REVOKED", "code": "REST_DENIED"}])
        self.assertEqual([(row["class"], row["code"]) for row in engine.incidents()], [("REVOKED", "REST_DENIED")])
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: program.sources)
            await asyncio.sleep(0.1)
            self.assertEqual(program.status()["feeds"][0]["state"], "DENIED")
        self.assertEqual(self.world.gets, 0)

    async def test_recovery_records_nothing_when_the_accounts_do_not_match(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        engine.note("SERVICE_STARTED", now_ms=now())
        with engine._ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET realized='1'")
        events = self.kinds(engine)
        with self.assertRaisesRegex(EngineError, "ENGINE_RECONCILIATION"):
            engine.recover(confirm=True, now_ms=now())
        self.assertEqual((self.kinds(engine), engine.incidents()), (events, []))

    async def test_pending_refusal_is_retained_and_uncertain_shutdown_is_not_clean(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", start=False)
        program = self.service(kalshi=engine)
        source = service_module.KalshiSource(program, engine, {"ticker": TICKER}, 60000)
        source.tokens = {YES: 1}
        source.trouble = ("REFUSED", "REST_DENIED")
        source.view.update(state="DENIED", code="REST_DENIED")
        task = asyncio.create_task(asyncio.sleep(0))
        key = ("kalshi", "fixture")
        program.sources[key] = (source, task)
        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
        with patch.object(engine, "incident", side_effect=error):
            with self.assertRaisesRegex(FeedError, "LEDGER_BUSY"):
                program._arrange()
            self.assertIn(key, program.sources)
            stop = asyncio.Event()
            stop.set()
            with self.assertRaisesRegex(FeedError, "LEDGER_BUSY"):
                await program.run(stop)
        self.assertNotIn("SERVICE_STOPPED", self.kinds(engine))
        with self.assertRaisesRegex(AccountingStopped, "UNCLEAN_SERVICE_STATE"):
            await asyncio.wait_for(self.service(kalshi=engine).run(asyncio.Event()), 1)
        self.assertEqual(self.world.gets, 0)

    async def test_individual_record_tamper_fails_before_queued_local_changes(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", name="first", start=False)
        self.add(engine, "KALSHI", name="second", start=False)
        engine.arm()
        with engine._ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET realized='1' WHERE id='first'")
            con.execute("UPDATE ps_strategies SET realized='-1' WHERE id='second'")
            before = con.execute("SELECT id,qty,basis,realized,fees FROM ps_strategies ORDER BY id").fetchall()
        self.assertEqual(self.world.gets, 0)
        with self.assertRaisesRegex(EngineError, "ENGINE_RECONCILIATION"):
            engine.serve_cashouts(None, now_ms=now())
        with engine._ledger._connect() as con:
            self.assertEqual(con.execute("SELECT id,qty,basis,realized,fees FROM ps_strategies ORDER BY id").fetchall(), before)
        self.assertEqual(self.world.gets, 0)


class KalshiTests(ServiceCase):
    async def test_a_second_provider_trades_and_settles(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        self.add(engine, "KALSHI", name="no", token=NO, rules=[branch({"op": "ONCE", "condition": cond("LTE", 600000)})])
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == self.strategy(engine, "no")["quantity"] == "2")
            # YES asks 1-0.5, NO asks 1-0.4: only bids are published.
            self.assertEqual((F(self.strategy(engine)["basis"]), F(self.strategy(engine, "no")["basis"])), (1, F("1.2")))
            self.world.market |= {"status": "finalized", "result": "yes", "settlement_value_dollars": "1.0000"}
            await self.until(lambda: self.strategy(engine)["state"] == "STOPPED")
        self.assertEqual((F(self.strategy(engine)["realized_net"]), F(self.strategy(engine, "no")["realized_net"])), (1, F("-1.2")))
        self.assertEqual(self.kinds(engine).count("FEED_UP"), 1)  # many books, one change of state
        receipt = engine._ledger.receipt(1)
        self.assertLessEqual(engine.events()[0]["at_ms"], receipt["source_timestamp_ms"])
        self.assertLess(receipt["source_timestamp_ms"], receipt["source_evidence"]["confirmed_at_ms"] - 5)  # before three reads
        self.assertEqual((receipt["source_evidence"]["kind"], receipt["source_hash"]), ("PUBLIC_POLL_V1", None))
        engine._ledger.audit()

    async def test_protections_come_back_by_themselves_after_an_outage(self):
        """No operator, no AI client: lost, waited, reconciled, stop loss done once, entries only later."""
        engine, told = self.open("KALSHI"), []
        self.add(engine, "KALSHI", stop_loss="0.5")
        self.add(engine, "KALSHI", name="eager", rules=[branch(cond("GT", 0), quantity=1)])
        program = self.service(kalshi=engine)
        program.notify = told.append
        with patch.object(service_module, "_MAX_PAUSE_S", 0.1):
            async with self.running(program):
                await self.until(lambda: self.strategy(engine)["quantity"] == "2" and self.strategy(engine, "eager")["quantity"] != "0")
                self.world.http = 503
                await self.until(lambda: program.status()["feeds"][0]["state"] == "DOWN")
                view = program.status()["feeds"][0]
                self.assertEqual((view["incident"], type(view["next_try_ms"])), ("TEMPORARY", int))
                self.assertTrue(self.strategy(engine)["incident"])
                await self.until(lambda: "kalshi" in program.status()["unprotected"])  # shown until it is over
                self.assertIn(("s", YES, "TEMPORARY"), [(row["strategy"], row["token"], row["class"])
                                                        for row in program.status()["unprotected"]["kalshi"]])
                fills = engine._ledger.state()["receipt_count"]
                self.world.kalshi["yes_dollars"][0][0] = "0.1000"
                self.world.http = 200
                await self.until(lambda: engine.incidents()[0]["closed_ms"])
                await self.until(lambda: not program.status()["unprotected"])
        self.assertEqual(self.strategy(engine)["quantity"], "0")
        kinds = self.kinds(engine)
        self.assertEqual(kinds.count("STOP_LOSS"), 1)
        start, back, end = (kinds.index("INCIDENT_" + name) for name in ("OPENED", "RECONCILED", "CLOSED"))
        self.assertLess(start, back), self.assertLess(back, kinds.index("STOP_LOSS")), self.assertLess(kinds.index("STOP_LOSS"), end)
        self.assertNotIn("RULE", kinds[start:end])  # no entry in between
        self.assertGreater(engine._ledger.state()["receipt_count"], fills)
        notices = [row["kind"] for row in told]
        for kind in ("SERVICE_STARTED", "INCIDENT_OPENED", "INCIDENT_CLOSED", "STOP_LOSS", "SERVICE_STOPPED"):
            self.assertIn(kind, notices)
        self.assertEqual(len({row["seq"] for row in told}), len(told))

    async def test_a_denial_survives_a_restart_and_other_changes(self):
        """Dot on #229: no insistence after a denial. Only a start given later asks again."""
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        self.add(engine, "KALSHI", name="other", token=NO)
        async with self.running(self.service(kalshi=engine)):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
            self.world.http = 403
            await self.until(lambda: "FEED_DENIED" in self.kinds(engine))
        self.world.http, seen, events = 200, self.world.gets, self.kinds(engine)
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: program.sources)
            await asyncio.sleep(10 * FAST)
            engine.change("other", "stop", now_ms=now())  # one outcome less: not a request
            await asyncio.sleep(10 * FAST)
            view = program.status()["feeds"][0]
            self.assertEqual((view["state"], view["incident"], view["code"]), ("DENIED", "REFUSED", "REST_DENIED"))
            self.assertEqual(self.world.gets, seen)
            self.assertEqual(self.kinds(engine).count("FEED_DENIED"), events.count("FEED_DENIED"))
            self.world.http = 403
            for verb in ("suspend", "start"):
                engine.change("s", verb, now_ms=now())
            await self.until(lambda: self.kinds(engine).count("FEED_DENIED") == 2)
        self.world.http, seen = 200, self.world.gets
        program = self.service(kalshi=engine)
        async with self.running(program):  # the second denial is later than that start
            await self.until(lambda: program.sources)
            await asyncio.sleep(10 * FAST)
            self.assertEqual(self.world.gets, seen)
            self.assertEqual([row["strategy"] for row in program.status()["unprotected"]["kalshi"]], ["s"])
            fills = engine._ledger.state()["receipt_count"]
            for verb in ("suspend", "start"):
                engine.change("s", verb, now_ms=now())
            # The operator's start proves access and feed again, then the accounts, and only then trades.
            await self.until(lambda: "INCIDENT_RECONCILED" in self.kinds(engine))
            self.assertGreater(self.world.gets, seen)
            back = self.kinds(engine).index("INCIDENT_RECONCILED")
            self.assertEqual([row for row in engine.events()[:back] if row["receipt"]][fills:], [])
            await self.until(lambda: [row["closed_ms"] for row in engine.incidents() if row["token"] == YES][0])

    async def test_a_busy_ledger_cannot_hide_a_denial(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        self.world.http, real, busy = 403, engine.incident, [2]

        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY

        def locked(*args, **kwargs):
            if busy[0]:
                busy[0] -= 1
                raise error
            return real(*args, **kwargs)
        with patch.object(engine, "incident", locked):
            async with self.running(self.service(kalshi=engine)):
                await self.until(engine.incidents)
        self.assertEqual(engine.incidents()[0]["class"], "REFUSED")

    async def test_a_busy_ledger_cannot_hide_an_incident(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        source = service_module.KalshiSource(self.service(kalshi=engine), engine, {"ticker": TICKER}, 60000)
        source.tokens = {YES: 1}
        engine.arm()
        with patch.object(engine, "incident", side_effect=FeedError("LEDGER_BUSY")), patch.object(
                source.service, "guard", lambda call, *a, **k: call(*a, **k)):
            source._state("DOWN", "X")
        self.assertEqual(engine.incidents(), [])
        source._offer(Snapshot(YES, now(), None, None, now(), *((((("0.4", "1"),), (("0.5", "1"),))) * 2),
                               "OPEN", None, PollEvidence("KALSHI_PUBLIC_REST", TICKER)))
        self.assertEqual([(row["code"], row["good_books"]) for row in engine.incidents()], [("X", 1)])

    async def test_a_notice_left_by_a_crash_is_repeated(self):
        engine, told = self.open("KALSHI"), []
        engine.halt(now_ms=now())
        program = self.service(kalshi=engine)
        program.notify = told.append
        with patch.object(engine, "delivered", side_effect=sqlite3.DatabaseError), self.assertRaises(AccountingStopped):
            await program._last_notices()
        await program._last_notices()
        self.assertEqual([row["kind"] for row in told], ["HALTED", "HALTED"])

    async def test_the_stop_waits_for_a_busy_ledger(self):
        """#250 R1-2: no later round follows a stop, so the notice is not left for the next start."""
        def hold(engine, seconds):
            con = sqlite3.connect(engine._ledger.path / DATABASE, isolation_level=None, check_same_thread=False)
            con.execute("BEGIN EXCLUSIVE")

            def release():
                con.execute("ROLLBACK")
                con.close()
            timer = threading.Timer(seconds, release)
            timer.start()
            self.addCleanup(timer.join)
        for when in ("reading", "confirming"):
            with self.subTest(when):
                engine, told = self.open("KALSHI", when), []
                engine.note("SERVICE_STOPPED", now_ms=now())
                program = self.service(kalshi=engine)

                def notify(row, engine=engine, told=told):
                    told.append(row["kind"])
                    if when == "confirming" and len(told) == 1:
                        hold(engine, 1)
                program.notify = notify
                if when == "reading":
                    hold(engine, 1)
                await program._last_notices()
                self.assertEqual((told, engine.undelivered(), program.notices), (["SERVICE_STOPPED"], [], "OK"))

    async def test_a_ledger_that_stays_busy_does_not_hold_the_stop(self):
        """One limit for all accounts; what remains is sent at the next start."""
        engines = {name: self.open(name.upper(), "busy") for name in ("kalshi", "polymarket")}
        program, waits = self.service(**engines), []
        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY

        def busy(*, wait_s):
            waits.append(wait_s)
            time.sleep(max(wait_s, 0))
            raise error
        with patch.object(service_module, "_NOTICE_WAIT_S", 0.1), patch.object(
                engines["kalshi"], "undelivered", busy), patch.object(engines["polymarket"], "undelivered", busy):
            await program._send()
            self.assertEqual(waits, [0, 0])  # while running nobody waits longer than before
            began = time.monotonic()
            await program._last_notices()
        self.assertLess(time.monotonic() - began, 1)
        self.assertTrue(0.1 < waits[2] <= 0.2 and max(waits[3:]) < 0.05, waits)
        self.assertEqual(program.notices, "FAILED")

    async def test_the_saved_status_says_when_the_stop_was_not_told(self):
        """R1-2 of #255: it kept saying OK."""
        error = sqlite3.OperationalError("database is locked")
        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
        for busy, expected in ((False, "OK"), (True, "FAILED")):
            with self.subTest(busy=busy):
                engine, saved, stop = self.open("KALSHI", "told" if not busy else "untold"), [], asyncio.Event()
                program = self.service(kalshi=engine)
                program.publish, read = saved.append, engine.undelivered

                def undelivered(**args):
                    if busy and stop.is_set():
                        raise error
                    return read(**args)
                with patch.object(engine, "undelivered", undelivered):
                    task = asyncio.create_task(program.run(stop))
                    await self.until(lambda: program.notices == "OK")
                    stop.set()
                    await task
                self.assertEqual((self.kinds(engine)[-1], saved[-1]["notices"]), ("SERVICE_STOPPED", expected))

    async def test_the_saved_status_counts_what_a_good_delivery_left_behind(self):
        """#257 R1-1: a slow channel that ends well, then a queue longer than two deliveries."""
        for slow, queued in ((True, 0), (False, 250)):
            with self.subTest(slow=slow), patch("simmer_master.strategy_paper_service._NOTICE_WAIT_S", 0.2):
                engine, saved, stop, began = self.open("KALSHI", f"q{queued}"), [], asyncio.Event(), threading.Event()
                for _ in range(queued):
                    engine.note("SERVICE_STARTED", now_ms=1)

                def notify(notice):
                    began.set()
                    if slow and notice["kind"] == "SERVICE_STARTED":
                        time.sleep(0.3)
                program = self.service(kalshi=engine)
                program.publish, program.notify, tell = saved.append, notify, program._tell
                if queued:  # nothing leaves before the stop
                    program._tell = lambda: tell() if stop.is_set() else None
                task = asyncio.create_task(program.run(stop))
                await self.until(began.is_set if slow else lambda: program.accounts and self.kinds(engine)[-1] == "SERVICE_STARTED")
                stop.set()
                await task
                self.assertEqual(engine.undelivered()[-1]["kind"], "SERVICE_STOPPED")
                self.assertEqual(saved[-1]["notices"], "WAITING")

    async def test_a_ledger_busy_at_the_last_count_is_not_a_good_delivery(self):
        """#257 R2-3."""
        engine, saved, stop = self.open("KALSHI"), [], asyncio.Event()
        program = self.service(kalshi=engine)
        guard = program.guard

        def busy(call, *args, **kw):
            if call == engine.undelivered and not kw:  # only the last count has no patience of its own
                raise FeedError("LEDGER_BUSY")
            return guard(call, *args, **kw)
        program.publish, program.notify, program.guard = saved.append, lambda notice: None, busy
        task = asyncio.create_task(program.run(stop))
        await self.until(lambda: program.accounts and self.kinds(engine))
        stop.set()
        await task
        self.assertEqual((engine.undelivered(), saved[-1]["notices"]), ([], "FAILED"))

    async def test_a_running_program_waits_a_moment_for_the_ledger(self):
        """R1-4: neither nothing nor a long wait."""
        with patch.object(PaperLedger, "_connect", autospec=True, side_effect=PaperLedger._connect) as connect:
            engine = self.open("KALSHI")
            connect.reset_mock()
            engine.undelivered(wait_s=0)
            engine.delivered(0, wait_s=0)
        self.assertEqual([call.kwargs["wait_s"] for call in connect.call_args_list], [0.05, 0.5])

    async def test_a_channel_that_nobody_reads_or_is_closed_stops_nothing(self):
        """R1 B5."""
        release = threading.Event()
        self.addCleanup(release.set)
        for name, notify, seen in (("stuck", lambda _: release.wait(30), "WAITING"), ("closed", Mock(side_effect=BrokenPipeError), "FAILED")):
            with self.subTest(name), patch.object(service_module, "_NOTICE_WAIT_S", 0.05):
                self.world.kalshi["yes_dollars"][0][0] = "0.4000"
                engine = self.open("KALSHI", name)
                self.add(engine, "KALSHI", stop_loss="0.5")
                program = self.service(kalshi=engine)
                program.notify = notify
                async with self.running(program):
                    await self.until(lambda: self.strategy(engine)["quantity"] == "2")
                    self.world.kalshi["yes_dollars"][0][0] = "0.1000"
                    await self.until(lambda: "STOP_LOSS" in self.kinds(engine))
                    await self.until(lambda: program.status()["notices"] == seen)
                self.assertEqual(self.kinds(engine)[-1], "SERVICE_STOPPED")
                self.assertEqual(engine.undelivered()[0]["kind"], "RUNNING")  # nothing is lost: the start of the strategy came first
                told, program = [], self.service(kalshi=engine)
                program.notify = told.append
                await program._last_notices()
                self.assertEqual((told[0]["kind"], told[-1]["kind"], program.notices), ("RUNNING", "SERVICE_STOPPED", "OK"))

    async def test_a_changing_book_trades_only_on_what_both_reads_offered(self):
        """In a game being played two reads are hardly ever equal; protections must not wait for that."""
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", stop_loss="0.5")
        self.world.kalshi = {"yes_dollars": [["0.3000", "5.00"], ["0.4000", "100.00"]], "no_dollars": [["0.4500", "9.00"], ["0.5000", "1.00"]]}
        self.world.other_book = {"yes_dollars": [["0.3000", "5.00"], ["0.4100", "60.00"]], "no_dollars": [["0.4500", "9.00"], ["0.5200", "1.00"]]}
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
            self.assertEqual(F(self.strategy(engine)["basis"]), F("1.05"))  # one at 0.50, not at 0.48; one at 0.55
            self.assertEqual(program.status()["feeds"][0]["state"], "UP")
            self.world.kalshi["yes_dollars"], self.world.other_book["yes_dollars"] = [["0.1000", "7.00"]], [["0.1100", "7.00"]]
            await self.until(lambda: self.strategy(engine)["quantity"] == "0")
        first, last = engine._ledger.receipt(1), engine._ledger.receipt(2)
        self.assertEqual({row["source_evidence"]["kind"] for row in (first, last)}, {"PUBLIC_POLL_COMMON_V1"})
        self.assertEqual(F(last["gross"]), F("0.2"))
        engine._ledger.audit()

    async def test_depth_already_bought_is_not_offered_again_by_a_book_that_changes_now_and_then(self):
        """#274 R1 B1: the same two shares, always there in the first read, are bought once."""
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", rules=[branch(cond("LTE", 600000))])  # it would buy again, also at 0.51
        self.world.kalshi = {"yes_dollars": [["0.4000", "100.00"]], "no_dollars": [["0.5000", "2.00"]]}
        elsewhere = {"yes_dollars": [["0.4000", "100.00"]], "no_dollars": [["0.4900", "2.00"]]}
        program = self.service(kalshi=engine)
        async with self.running(program):
            for turn in range(6):
                self.world.other_book = elsewhere if turn % 2 else None
                seen = program.status()["feeds"][0]["accepted"] if program.sources else 0
                await self.until(lambda: program.sources and program.status()["feeds"][0]["accepted"] > seen + 3)
        self.assertEqual(self.strategy(engine)["quantity"], "2")
        engine._ledger.audit()

    async def test_a_moving_or_closed_market_gives_no_book(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        self.world.moving = True
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: program.sources and program.status()["feeds"][0]["refused"] > 2)
            self.assertEqual(program.status()["feeds"][0]["code"], "BOOK_CHANGED_BETWEEN_READS")
            full, self.world.moving, self.world.kalshi = self.world.kalshi, False, {"yes_dollars": [], "no_dollars": []}
            await self.until(lambda: program.status()["feeds"][0]["code"] == "BOOK_EMPTY")
            self.world.kalshi = full
            self.world.market["status"] = "determined"
            await self.until(lambda: program.status()["feeds"][0]["state"] == "CLOSED")
        self.assertIsNone(self.strategy(engine)["last_book_ms"])

    async def test_a_feed_with_only_refused_books_is_not_up(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI", rules=[branch(cond("GTE", 1000000))])
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: "FEED_UP" in self.kinds(engine))
            self.world.moving = True
            await self.until(lambda: "FEED_DOWN" in self.kinds(engine))
            self.assertEqual(program.status()["feeds"][0]["code"], "BOOK_CHANGED_BETWEEN_READS")
            self.world.moving = False
            await self.until(lambda: self.kinds(engine).count("FEED_UP") == 2)

    async def test_scattered_refusals_do_not_add_up_to_an_outage(self):
        source = service_module.KalshiSource(self.service(kalshi=self.open("KALSHI")), self.open("KALSHI", "b"),
                                             {"ticker": TICKER}, 60000)
        for turn in range(30):
            source._refuse("BOOK_CHANGED_BETWEEN_READS")
            if turn % 5 == 0:
                source._offer(Snapshot(YES, now(), None, None, now(), (("0.4", "1"),), (("0.5", "1"),), (("0.4", "1"),),
                                       (("0.5", "1"),), "OPEN", None, PollEvidence("KALSHI_PUBLIC_REST", TICKER)))
            self.assertNotEqual(source.view["state"], "DOWN")

    async def test_books_before_the_last_one_used_are_not_accepted(self):
        """R1 B5: the local clock was ahead and has been corrected."""
        engine, ahead = self.open("KALSHI"), [30000]
        self.add(engine, "KALSHI", rules=[branch(cond("GTE", 1000000))])
        program = self.service(kalshi=engine)
        program.clock = lambda: now() + ahead[0]
        async with self.running(program):
            await self.until(lambda: "FEED_UP" in self.kinds(engine))
            ahead[0] = 0
            await self.until(lambda: "FEED_DOWN" in self.kinds(engine))
            view = program.status()["feeds"][0]
            await asyncio.sleep(0.05)
            later = program.status()["feeds"][0]
            self.assertEqual((later["state"], later["code"], later["accepted"]), ("DOWN", "BOOK_OLDER_THAN_LAST", view["accepted"]))
            ahead[0] = 60000
            await self.until(lambda: program.status()["feeds"][0]["state"] == "UP")

    async def test_an_accounting_error_of_a_leaving_feed_is_not_lost(self):
        """R1 B4: one outcome settles, the other fails once."""
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        self.add(engine, "KALSHI", name="no", token=NO)
        self.world.market |= {"status": "finalized", "result": "yes"}
        real, broken = engine.settle, []

        def settle(token, **kw):
            if engine.report() and token == NO and not broken:
                broken.append(1)
                raise sqlite3.DatabaseError
            return real(token, **kw)
        with patch.object(engine, "settle", settle), self.assertRaises(AccountingStopped):
            await asyncio.wait_for(self.service(kalshi=engine).run(asyncio.Event()), 5)
        self.assertNotIn("SERVICE_STOPPED", self.kinds(engine))

    async def test_a_failure_while_stopping_is_not_a_clean_stop(self):
        program, stop = self.service(kalshi=self.open("KALSHI")), asyncio.Event()

        async def fails():
            raise AccountingStopped("LEDGER_FAILED")
        task = asyncio.create_task(fails())
        await asyncio.sleep(0)
        program.leaving.append(task)
        stop.set()
        with self.assertRaises(AccountingStopped):
            await program.run(stop)

    async def test_a_contradictory_or_absent_result_does_not_settle(self):
        for fields in ({"result": ""}, {"result": "yes", "settlement_value_dollars": "0.3000"}, {"result": "scalar"}):
            engine = self.open("KALSHI", "k" + str(len(str(fields))))
            self.add(engine, "KALSHI")
            self.world.market |= {"status": "finalized", "settlement_value_dollars": None} | fields
            program = self.service(kalshi=engine)
            with self.subTest(fields=fields):
                async with self.running(program):
                    await self.until(lambda: "RESULT_UNUSABLE" in self.kinds(engine))
                self.assertEqual(self.strategy(engine)["state"], "RUNNING")

    async def waits(self, program, engine, first):
        """The pauses the program takes, without really taking them, until it trades."""
        waits, real_sleep = [], asyncio.sleep

        async def sleep(seconds):
            if seconds >= 1 and seconds != service_module._GAME_EVERY_S:  # of the prices, not of the game
                waits.append(seconds)
            await real_sleep(min(seconds, 0.004))
        with patch.object(service_module.asyncio, "sleep", sleep):
            async with self.running(program):
                await self.until(lambda: len(waits) >= first)
                self.world.http = 200
                await self.until(lambda: self.strategy(engine)["quantity"] == "2")
        return waits[:first]

    async def test_a_rate_limit_waits_long_and_a_fault_waits_little(self):
        for name, http, expected in (("fault", 503, [2, 4, 8]), ("limit", 429, [300])):
            with self.subTest(name):
                engine = self.open("KALSHI", name)
                self.add(engine, "KALSHI")
                self.world.http = http
                self.assertEqual(await self.waits(self.service(kalshi=engine), engine, len(expected)), expected)

    async def test_a_clock_step_restarts_the_feed_but_a_refusal_does_not(self):
        class Fake:
            view, states = {"restarts": 0, "accepted": 0}, []

            def __init__(self, error):
                self.errors = [error]
                self.trouble = None  # same diagnostic contract as the real source

            async def run(self):
                if self.errors:
                    raise self.errors.pop()

            def _state(self, *state, incident, retry_ms=None):
                self.states.append((*state, incident))
        program = self.service()
        with patch.object(service_module.asyncio, "sleep", lambda _: asyncio.wait_for(asyncio.Event().wait(), 0.001)):
            with self.assertRaises(TimeoutError):  # it did try to wait and start again
                await program._keep(Fake(FeedDenied("CLOCK_ROLLBACK")))
        await program._keep(Fake(FeedDenied("HANDSHAKE_REFUSED", 451)))
        self.assertEqual(Fake.states, [("DOWN", "CLOCK_ROLLBACK", "TEMPORARY"), ("DENIED", "HANDSHAKE_REFUSED", "PERMANENT")])

    async def test_a_denial_is_never_retried_by_itself(self):
        for error in (*(FeedDenied("HANDSHAKE_REFUSED", status) for status in (401, 403, 404, 451)),
                      FeedDenied("HANDSHAKE_UNVERIFIED"), FeedDenied("REST_UNVERIFIED")):
            waited, source = [], service_module._Source(self.service(), Mock(), {}, 1)
            source.name, source._report = lambda: "m", lambda: None

            async def run(error=error):
                raise error

            async def sleep(seconds):
                waited.append(seconds)
            source.run = run
            with self.subTest(repr(error)), patch.object(service_module.asyncio, "sleep", sleep):
                await self.service()._keep(source)
                self.assertEqual((waited, source.view["state"], source.view["next_try_ms"]), ([], "DENIED", None))

    async def test_every_denial_of_a_read_closes_the_feed(self):
        for provider in ("POLYMARKET", "KALSHI"):
            for status, kind in ((401, "REVOKED"), (403, "REFUSED"), (451, "PERMANENT")):
                with self.subTest(provider=provider, status=status):
                    self.world.http, engine = 200, self.open(provider, f"{provider.lower()}{status}")
                    self.add(engine, provider)
                    async with self.running(self.service(**{provider.lower(): engine})):
                        await self.until(lambda: "FEED_UP" in self.kinds(engine), tick=True)
                        self.world.http = status
                        await self.until(lambda: "FEED_DENIED" in self.kinds(engine), tick=True)
                        seen = self.world.gets
                        await asyncio.sleep(10 * FAST)
                    self.assertEqual((self.world.gets, engine.incidents()[0]["class"]), (seen, kind))

    async def test_a_holding_of_a_stopped_strategy_does_not_keep_an_incident_open(self):
        """R1 N2."""
        for provider in ("POLYMARKET", "KALSHI"):
            with self.subTest(provider):
                self.world.http, engine = 200, self.open(provider, provider.lower())
                self.add(engine, provider)
                async with self.running(self.service(**{provider.lower(): engine})):
                    await self.until(lambda: self.strategy(engine)["quantity"] == "2", tick=True)
                    engine.change("s", "stop", now_ms=now())
                    self.world.http = 503
                    await self.until(engine.incidents, tick=True)
                    self.world.http = 200
                    await self.until(lambda: engine.incidents()[0]["closed_ms"], tick=True)
                    await asyncio.sleep(10 * FAST)
                self.assertEqual(self.kinds(engine).count("INCIDENT_OPENED"), 1)

    async def test_an_unverified_certificate_is_a_denial_for_both_providers(self):
        from simmer_master.multiprovider.polymarket_public import ReadError
        for provider, error in (("KALSHI", service_module.KalshiReadError), ("POLYMARKET", ReadError)):
            with self.subTest(provider):
                engine = self.open(provider, provider.lower())
                self.add(engine, provider)
                with patch.object(self.world, "kal" if provider == "KALSHI" else "poly",
                                  side_effect=error("TRANSPORT_FAILED", detail="TLS_UNVERIFIED")):
                    async with self.running(self.service(**{provider.lower(): engine})):
                        await self.until(engine.incidents, tick=True)
                self.assertEqual([(row["class"], row["code"]) for row in engine.incidents()], [("REFUSED", "REST_UNVERIFIED")])

    async def test_pauses_start_again_after_a_time_that_worked(self):
        waited, clock, source = [], [0.0], service_module._Source(self.service(), Mock(), {}, 1)
        source.name, source._report = lambda: "m", lambda: None

        async def run():
            clock[0] += 61 if len(waited) == 2 else 0
            raise FeedError("X")

        async def sleep(seconds):
            waited.append(seconds)
            if len(waited) == 4:
                raise KeyboardInterrupt
        source.run = run
        with patch.object(service_module.asyncio, "sleep", sleep), patch.object(
                service_module.time, "monotonic", lambda: clock[0]), self.assertRaises(KeyboardInterrupt):
            await PaperService._keep(Mock(clock=now), source)
        self.assertEqual(waited, [2, 4, 2, 4])

    def test_every_failure_has_a_class(self):
        def read(status):
            return service_module.KalshiReadError("X", status)
        for error, expected in (
                (read(503), "TEMPORARY"), (read(None), "TEMPORARY"), (read(429), "RATE_LIMITED"), (read(401), "REVOKED"),
                (read(403), "REFUSED"), (read(451), "PERMANENT"), (FeedDenied("REST_UNVERIFIED"), "REFUSED"), (FeedRateLimited("X"), "RATE_LIMITED"),
                (FeedDenied("REST_DENIED", 401), "REVOKED"), (FeedDenied("REST_DENIED", 403), "REFUSED"),
                (FeedDenied("HANDSHAKE_UNVERIFIED"), "REFUSED"), (FeedDenied("ASSET_MISMATCH"), "PERMANENT"),
                (FeedDenied("CLOCK_ROLLBACK"), "TEMPORARY"), (FeedError("X"), "TEMPORARY"), (KeyError("x"), "TEMPORARY")):
            with self.subTest(error=repr(error)):
                self.assertEqual(service_module.classify(error)[0], expected)

    async def test_a_scalar_market_is_refused(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        self.world.market["market_type"] = "scalar"
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: program.sources and program.status()["feeds"][0]["state"] == "DENIED")

    async def test_an_outcome_started_later_joins_and_a_stopped_one_leaves(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
            self.add(engine, "KALSHI", name="no", token=NO, rules=[branch({"op": "ONCE", "condition": cond("LTE", 600000)})])
            await self.until(lambda: self.strategy(engine, "no")["quantity"] == "2")
            for name in ("s", "no"):
                engine.ask_cashout(name, request=name, now_ms=now(), expires_after_s=60)
            await self.until(lambda: engine.watched() and {row["quantity"] for row in engine.report()["strategies"]} == {"0"})
            for name in ("s", "no"):
                engine.change(name, "stop", now_ms=now())
            await self.until(lambda: not program.sources)

    async def test_a_waiting_cashout_runs_on_the_next_book(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        program = self.service(kalshi=engine)
        ask = {"action": "cashout", "strategy": "s", "request": "c1", "expires_after_s": 60}
        async with self.running(program):
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")
            # As from another process: the running program only sees the ledger.
            self.assertEqual(operate(self.open("KALSHI"), "KALSHI", ask, now=now()), "WAITING")
            await self.until(lambda: self.strategy(engine)["quantity"] == "0")
        self.assertEqual(operate(engine, "KALSHI", ask, now=now()), "FILLED")
        self.assertEqual(F(self.strategy(engine)["realized_net"]), F("-0.2"))

    async def test_a_halt_from_outside_stops_trading_and_a_release_resumes(self):
        engine, other = self.open("KALSHI"), self.open("KALSHI")
        self.add(engine, "KALSHI")
        operate(other, "KALSHI", {"action": "halt"}, now=now())
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: program.sources and program.status()["feeds"][0]["code"] == "NOT_ARMED")
            self.assertIsNone(self.strategy(engine)["last_book_ms"])
            operate(other, "KALSHI", {"action": "release"}, now=now())
            await self.until(lambda: self.strategy(engine)["quantity"] == "2")

    async def test_one_broken_market_does_not_stop_the_other_account(self):
        kalshi, poly = self.open("KALSHI"), self.open("POLYMARKET")
        self.add(kalshi, "KALSHI")
        self.add(poly, "POLYMARKET")
        program = self.service(kalshi=kalshi, polymarket=poly)
        with patch.object(service_module, "find_market", side_effect=KeyError("secret detail")):
            async with self.running(program):
                await self.until(lambda: self.strategy(kalshi)["quantity"] == "2")
                feeds = {row["account"]: row for row in program.status()["feeds"]}
        self.assertEqual(feeds["polymarket"]["code"], "UNEXPECTED_KEYERROR")
        self.assertNotIn("secret detail", json.dumps(program.status()))

    async def test_an_accounting_error_stops_the_program(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        program = self.service(kalshi=engine)
        stop = asyncio.Event()
        with patch.object(engine, "_reconcile", side_effect=EngineError("ENGINE_RECONCILIATION")):
            with self.assertRaisesRegex(AccountingStopped, "LEDGER_FAILED"):
                await asyncio.wait_for(program.run(stop), 5)
        self.assertNotIn("SERVICE_STOPPED", self.kinds(engine))
        engine.note("SERVICE_STARTED", now_ms=now())
        self.assertTrue(engine.events()[-1]["after_crash"])

    async def test_a_busy_ledger_is_retried(self):
        busy = sqlite3.OperationalError("x")
        busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        program = self.service(kalshi=engine)
        real, calls = engine.watched, []

        def watched():
            calls.append(1)
            if len(calls) < 3:
                raise busy
            return real()
        with patch.object(engine, "watched", watched):
            async with self.running(program):
                await self.until(lambda: self.strategy(engine)["quantity"] == "2")

    async def test_a_strategy_whose_market_has_no_feed_is_shown(self):
        engine = self.open("KALSHI")
        engine.create("loose", token="tok", recipe=recipe(branch(CHEAP)), budget="1", max_quantity="1", max_positions=1, now_ms=1)
        engine.change("loose", "start", now_ms=1)
        program = self.service(kalshi=engine)
        async with self.running(program):
            await self.until(lambda: program.status()["without_feed"] == {"kalshi": ["tok"]})
        other = self.open("KALSHI", "other")
        self.add(other, "POLYMARKET")
        program = self.service(kalshi=other)
        async with self.running(program):  # a market of another provider is not read either
            await self.until(lambda: program.status()["without_feed"] == {"kalshi": [LONG]})


class PollEvidenceTests(unittest.TestCase):
    def poll(self, **kw):
        values = {"token": "t", "event_ms": 1000, "ws_hash": None, "rest_hash": None, "rest_event_ms": 1200,
                  "ws_bids": (("0.4", "1"),), "ws_asks": (), "rest_bids": (("0.4", "1"),), "rest_asks": (),
                  "market_status": "OPEN", "poll_evidence": PollEvidence("KALSHI_PUBLIC_REST", "M")} | kw
        return Snapshot(**values).normalized("t", now_ms=1300, freshness_ms=500)

    def test_only_two_equal_ordered_reads_are_a_book(self):
        self.assertEqual(self.poll()[0], ((F("0.4"), 1),))
        for bad in ({"rest_event_ms": 999}, {"rest_event_ms": 1301}, {"ws_hash": "h", "rest_hash": "h"}, {"rest_bids": ()},
                    {"poll_evidence": PollEvidence("lower", "M")}, {"poll_evidence": PollEvidence("K", "")},
                    {"poll_evidence": "K"}, {"poll_evidence": PollEvidence("K", "M", 1)}, {"poll_evidence": None}, {"event_ms": 700}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.poll(**bad)


    def ledger(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return PaperLedger(Path(folder.name).resolve(), "a", mode="PAPER", opening_cash="9999", fee_rate="0", freshness_ms=500)

    @staticmethod
    def both(stamp, first, second, side):
        """A snapshot of two reads whose levels are all on the side this order trades with."""
        reads = [value for rows in (first, second) for value in (((), rows) if side == "BUY" else (rows, ()))]
        return Snapshot("t", stamp, None, None, stamp, *reads, "OPEN", None, PollEvidence("K", "M", first != second))

    @staticmethod
    def worth(rows, size, side):
        """What this size costs or brings on these levels; None: not enough."""
        total, left = F(0), F(size)
        for price, quantity in sorted(((F(p), F(q)) for p, q in rows), reverse=side == "SELL"):
            total, left = total + price * min(left, quantity), left - min(left, quantity)
        return total if not left else None

    def test_all_the_trades_together_are_never_better_than_on_a_read_that_stays(self):
        """#274 R1 B1: with what was used before, buying and selling, equal and changing reads in any order."""
        chance, filled = random.Random(5), 0

        def book():
            return tuple((f"0.{p}", str(chance.randint(1, 6))) for p in chance.sample(range(20, 28), chance.randint(1, 5)))
        for case in range(60):
            side, ledger, total, gross, stamp = ("BUY", "SELL")[case % 2], self.ledger(), F(0), F(0), 1000
            if side == "SELL":
                ledger.execute(key="b" * 16, token="t", side="BUY", quantity="400", limit_price="1", now_ms=999,
                               snapshot=self.both(999, (("0.9", "400"),), (("0.9", "400"),), "BUY"))
            stays = book()
            for turn in range(6):
                other = stays if chance.random() < 0.4 else book()
                reads = (stays, other) if chance.random() < 0.5 else (other, stays)
                stamp += 1
                got = ledger.execute(key=f"{turn:016d}", token="t", side=side, quantity=str(chance.randint(1, 9)),
                                     limit_price="1" if side == "BUY" else "0.01", now_ms=stamp, snapshot=self.both(stamp, *reads, side))
                alone = self.worth(other, got["quantity"], side)  # never better than the same trade on the other one either
                self.assertIsNotNone(alone)
                self.assertTrue(F(got["gross"]) >= alone if side == "BUY" else F(got["gross"]) <= alone, (case, turn))
                total, gross, filled = total + F(got["quantity"]), gross + F(got["gross"]), filled + (F(got["quantity"]) > 0)
                alone = self.worth(stays, total, side)
                self.assertIsNotNone(alone, (case, turn))
                self.assertTrue(gross >= alone if side == "BUY" else gross <= alone, (case, turn))
            ledger.audit()
        self.assertGreater(filled, 100)

    def test_the_levels_a_strategy_sees_are_the_worse_of_the_two_reads(self):
        """Best first, and never a price without a quantity: conditions and protections look at the first one."""
        shot = Snapshot("t", 1000, None, None, 1000, (("0.41", "2"), ("0.3", "5")), (("0.5", "1"), ("0.55", "9")),
                        (("0.4", "3"), ("0.3", "1")), (("0.48", "1"), ("0.55", "4")), "OPEN", None, PollEvidence("K", "M", True))
        self.assertEqual(shot.normalized("t", now_ms=1000, freshness_ms=1), (
            ((F("0.4"), 2), (F("0.3"), 2)), ((F("0.5"), 1), (F("0.55"), 4))))

    def test_what_both_reads_offer_is_all_taken(self):
        for side, first, second, size, gross in (
                ("BUY", (("0.5", "1"), ("0.55", "9")), (("0.48", "1"), ("0.55", "9")), "10", "5.45"),
                ("SELL", (("0.4", "3"),), (("0.41", "2"), ("0.3", "5")), "3", "1.1")):
            with self.subTest(side):
                ledger = self.ledger()
                if side == "SELL":
                    ledger.execute(key="b" * 16, token="t", side="BUY", quantity="9", limit_price="1", now_ms=999,
                                   snapshot=self.both(999, (("0.9", "9"),), (("0.9", "9"),), "BUY"))
                got = ledger.execute(key="a" * 16, token="t", side=side, quantity=size, limit_price="1" if side == "BUY" else "0.1",
                                     now_ms=1000, snapshot=self.both(1000, first, second, side))
                self.assertEqual((F(got["quantity"]), F(got["gross"])), (F(size), F(gross)))
                again = ledger.execute(key="c" * 16, token="t", side=side, quantity="1", limit_price="1" if side == "BUY" else "0.1",
                                       now_ms=1001, snapshot=self.both(1001, first, first, side))
                self.assertEqual(again["quantity"], "0")  # all of the first read is used up

    def test_a_book_of_another_market_at_the_same_instant_is_ambiguous(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ledger = PaperLedger(Path(folder.name).resolve(), "a", mode="PAPER", opening_cash="9", fee_rate="0", freshness_ms=500)
        rows = ((("0.4", "1"),), (("0.5", "1"),))
        for key, *market in (("a", "M"), ("b", "N"), ("c", "M", True)):
            order = dict(key=key * 16, token="t", side="BUY", quantity="1", limit_price="1", now_ms=1000, snapshot=Snapshot(
                "t", 1000, None, None, 1000, *rows, *rows, "OPEN", None, PollEvidence("KALSHI_PUBLIC_REST", *market)))
            if key == "a":
                ledger.execute(**order)
            else:
                with self.assertRaisesRegex(ValueError, "ambiguous"):
                    ledger.execute(**order)


class EngineAdditionsTests(ServiceCase):
    def bought(self):
        engine = self.open("KALSHI")
        self.add(engine, "KALSHI")
        engine.arm()
        for second in (1, 2):
            engine.step(self.at(second), now_ms=second * 1000)
        return engine

    @staticmethod
    def at(second, bid="0.4", depth="100"):
        rows = (((bid, depth),), (("0.5", "100"),))
        return Snapshot(YES, second * 1000, None, None, second * 1000, *rows, *rows, "OPEN", None,
                        PollEvidence("KALSHI_PUBLIC_REST", TICKER))

    def test_market_binding_never_changes(self):
        engine = self.open("KALSHI")
        bind = {"token": YES, "provider": "KALSHI", "reference": {"ticker": TICKER}, "now_ms": 1}
        engine.register_market("m", **bind)
        engine.register_market("m", **bind)
        for market, change in (("m", {"token": NO}), ("other", {}), ("m", {"reference": {"ticker": "Z"}})):
            with self.assertRaisesRegex(EngineError, "ENGINE_MARKET_BOUND"):
                engine.register_market(market, **bind | change)
        with self.assertRaisesRegex(EngineError, "ENGINE_MARKET"):
            engine.create("s", token="m", recipe=recipe(branch(CHEAP), market="m"), budget="1", max_quantity="1",
                          max_positions=1, now_ms=1)

    def test_cashout_limits_reuse_expiry_halt_and_partial_depth(self):
        engine = self.bought()
        ask = lambda request, quantity=None, at=3000, life=1: engine.ask_cashout(
            "s", request=request, quantity=quantity, now_ms=at, expires_after_s=life)
        for quantity in ("3", "0"):
            with self.assertRaises(ValueError):
                ask("bad", quantity)
        ask("old")
        with self.assertRaisesRegex(EngineError, "ENGINE_REQUEST_REUSED"):
            ask("old", "1")
        self.assertEqual(engine.serve_cashouts(self.at(4), now_ms=4000), [("old", "EXPIRED")])
        ask("part", at=5000, life=60)
        stale = self.at(1)
        self.assertEqual(engine.serve_cashouts(stale, now_ms=5000), [])  # older than the last book: keeps waiting
        self.assertEqual(engine.serve_cashouts(self.at(5, depth="0.5"), now_ms=5000), [("part", "PARTIAL")])
        self.assertEqual(engine.serve_cashouts(self.at(6), now_ms=6000), [])
        self.assertEqual(self.strategy(engine)["quantity"], "3/2")
        ask("halted", at=7000, life=60)
        engine.halt(now_ms=7000)
        self.assertEqual(ask("halted", at=7000, life=60), "CANCELLED")
        with self.assertRaisesRegex(EngineError, "ENGINE_HALTED"):
            ask("later", at=7000)

    def test_an_exit_without_bids_waits_and_never_sells_more_than_is_left(self):
        engine = self.bought()
        engine.ask_cashout("s", request="one", quantity="1.5", now_ms=3000, expires_after_s=60)
        engine.ask_cashout("s", request="two", quantity="1.5", now_ms=3000, expires_after_s=60)
        none = Snapshot(YES, 4000, None, None, 4000, (), (("0.5", "1"),), (), (("0.5", "1"),), "OPEN", None,
                        PollEvidence("KALSHI_PUBLIC_REST", TICKER))
        self.assertEqual(engine.serve_cashouts(none, now_ms=4000), [])
        self.assertEqual(engine._ledger.state()["receipt_count"], 1)
        self.assertEqual(engine.serve_cashouts(self.at(5), now_ms=5000), [("one", "FILLED"), ("two", "FILLED")])
        self.assertEqual(self.strategy(engine)["quantity"], "0")

    def test_a_book_is_behind_only_when_a_later_one_was_used(self):
        engine = self.bought()
        seen = self.strategy(engine)["last_book_ms"]
        self.assertEqual([engine.behind(YES, seen + step) for step in (-1, 0, 1)], [True, False, False])

    def test_settlement_is_exact_final_and_allowed_while_halted(self):
        engine = self.bought()
        for outcome, payout in (("RESOLVED", None), ("VOID", "1"), ("RESOLVED", "1.1"), ("OTHER", "1")):
            with self.assertRaises(ValueError):
                engine.settle(YES, outcome=outcome, payout=payout, evidence_id="e" * 16, now_ms=3000)
        engine.halt(now_ms=3000)
        engine.settle(YES, outcome="VOID", evidence_id="e" * 16, now_ms=3000)
        row = self.strategy(engine)
        self.assertEqual((row["quantity"], row["realized_net"], F(engine.report()["cash"])), ("0", "0", 100))
        self.assertIsNone(engine.settle(YES, outcome="RESOLVED", payout="1", evidence_id="f" * 16, now_ms=4000))
        self.assertEqual(engine.watched(), {})

    def test_a_finished_market_closes_what_was_waiting_and_stays_closed(self):
        engine = self.bought()
        self.assertTrue(engine.wants(YES, 2001))
        self.assertFalse(engine.wants(YES, 2000))
        engine.ask_cashout("s", request="r", now_ms=3000, expires_after_s=60)
        self.assertTrue(engine.wants(YES, 2000))
        engine.change("s", "stop", now_ms=3000)
        self.assertEqual(set(engine.watched()), {YES})  # still held, so its result is still needed
        with engine._ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET fees='1'")
        with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
            engine.settle(YES, outcome="RESOLVED", payout="1", evidence_id="e" * 16, now_ms=4000)
        with engine._ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET fees='0'")
        engine.settle(YES, outcome="RESOLVED", payout="1", evidence_id="e" * 16, now_ms=4000)
        self.assertEqual(engine.ask_cashout("s", request="r", now_ms=5000, expires_after_s=60), "SETTLED")
        with self.assertRaisesRegex(EngineError, "^ENGINE_MARKET_SETTLED$"):
            self.add(engine, "KALSHI", name="again", start=False)
        self.assertEqual(self.strategy(self.open("KALSHI"))["realized_net"], "1")  # rebuilt from receipts

    def test_an_account_made_before_these_tables_still_opens(self):
        engine = self.bought()
        with engine._ledger._connect() as con:
            con.execute("DROP TABLE ps_markets")
            con.execute("DROP TABLE ps_cashouts")
        again = self.open("KALSHI")
        self.assertEqual((self.strategy(again)["quantity"], again.markets()), ("2", {}))


class CommandTests(ServiceCase):
    def config(self, **changes):
        value = {"version": 1, "mode": "PAPER", "root": str(self.root), "poll_ms": 1000, "accounts": [
            {"account": "k", "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0.07", "freshness_ms": 15000}]} | changes
        path = self.root / "config.json"
        path.write_text(json.dumps(value))
        return str(path)

    def call(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue() + err.getvalue()

    def request(self, path, **value):
        file = self.root / "request.json"
        file.write_text(json.dumps(value))
        return self.call("request", "--config", path, "--account", "k", "--file", str(file))

    def test_operator_requests_and_refusals(self):
        path = self.config()
        self.assertEqual(self.request(path, action="add_market", market="m", token=YES, reference={"ticker": TICKER})[0], 0)
        self.assertEqual(self.request(path, action="create", strategy="s", token=YES, budget="5", max_quantity="5",
                                      max_positions=1, recipe=recipe(branch(CHEAP), market="m"))[0], 0)
        code, text = self.request(path, action="report")
        self.assertEqual((code, json.loads(text)["result"]["strategies"][0]["market"]), (0, "m"))
        for bad in ({"action": "sign"}, {"action": "start"}, {"action": "halt", "extra": 1}, {}, {"action": ["halt"]},
                    {"action": "add_market", "market": "n", "token": "other", "reference": {"ticker": TICKER}}):
            with self.subTest(bad=bad):
                self.assertEqual(self.request(path, **bad)[0], 2)

    def test_bad_configurations_are_refused(self):
        account = {"account": "k", "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 1000}
        for change in ({"mode": "LIVE"}, {"version": 2}, {"poll_ms": 10}, {"accounts": []}, {"root": "relative"}, {"extra": 1},
                       {"accounts": [account | {"provider": "OTHER"}]}, {"accounts": [account, account]},
                       {"accounts": [account | {"api_key": "x"}]}):
            with self.subTest(change=change):
                self.assertEqual(self.call("run", "--config", self.config(**change))[0], 2)

    def test_too_little_room_stops_the_program_in_order_and_keeps_it_from_starting(self):
        """The real loop and files; only the figures of the machine are chosen here."""
        path, figures = self.config(), [{"memory": 1700, "disk": 900}]
        self.assertEqual(self.request(path, action="add_market", market="m", token=YES, reference={"ticker": TICKER})[0], 0)

        def look(_):
            return figures.pop(0) if len(figures) > 1 else figures[0]

        def run(*rows, args=("--min-memory-mib", "1536", "--min-disk-mib", "256")):
            figures[:] = [{"memory": memory, "disk": disk} for memory, disk in rows]
            with patch.object(service_module.Room, "look", look), patch.object(service_module, "_CHECK_EVERY_S", 0), \
                    patch.object(service_module, "direct_readers", lambda _: self.world.readers()), patch.object(service_module, "print_notice"), \
                    patch.object(service_module.PaperService, "_arrange", lambda _: time.sleep(0.001)), \
                    patch.object(service_module.asyncio, "wait_for", side_effect=self.no_wait):
                return self.call("run", "--config", path, *args)

        def ends():
            return [(row["kind"], row.get("code")) for row in json.loads(self.request(path, action="events")[1])["result"]
                    if row["kind"].startswith("SERVICE")]
        for rows, code in (((1663, 900),), "MEMORY_BELOW_FLOOR"), (((1700, 383),), "DISK_BELOW_FLOOR"), (((None, 900),), "MEMORY_UNKNOWN"):
            self.assertEqual(run(*rows), (1, code + "\n"))
        self.assertEqual(ends(), [])  # it never started: nothing to recover
        good = (1664, 384)
        for low, code in (((1535, 900), "MEMORY_BELOW_FLOOR"), ((1700, 255), "DISK_BELOW_FLOOR"), ((1700, None), "DISK_UNKNOWN")):
            with self.subTest(code):  # twice low is not a shortage, and the floor itself is enough
                self.assertEqual(run(good, low, low, (1536, 256), low, low, low, good), (1, code + "\n"))
                self.assertEqual(ends()[-2:], [("SERVICE_STARTED", None), ("SERVICE_STOPPED", code)])
                state = read_status(self.root, now=now())
                self.assertEqual((state["alive"], state["stopped_for"], state["room_mib"]),
                                 (False, code, {"left": dict(zip(("memory", "disk"), low)), "floors": {"memory": 1536, "disk": 256}}))
                self.assertEqual(figures, [{"memory": 1664, "disk": 384}])  # and at the third it ends
        self.assertEqual(self.call("recover", "--config", path)[0], 0)
        for wrong in (("run", "--min-memory-mib", "-1"), ("status", "--min-disk-mib", "5")):
            with self.subTest(wrong), self.assertRaises(SystemExit):
                self.call(wrong[0], "--config", path, *wrong[1:])

    def test_the_room_is_read_at_the_stated_interval(self):
        """R1 N2 of #275: a shortage must last, not be read three times in an instant."""
        self.assertEqual((service_module._CHECK_EVERY_S, service_module._SHORT_READS), (10, 3))
        path, seen = self.config(), []

        def look(_):
            seen.append(time.monotonic())
            return {"memory": 1700 if len(seen) < 3 else 1, "disk": 900}
        with patch.object(service_module.Room, "look", look), patch.object(service_module, "_CHECK_EVERY_S", 0.2), \
                patch.object(service_module, "direct_readers", lambda _: self.world.readers()), patch.object(service_module, "print_notice"), \
                patch.object(service_module.asyncio, "wait_for", side_effect=self.no_wait):
            self.assertEqual(self.call("run", "--config", path, "--min-memory-mib", "1536")[0], 1)
        self.assertEqual(len(seen), 5)
        self.assertTrue(all(after - before >= 0.2 for before, after in zip(seen[1:], seen[2:])), seen)

    def test_a_ledger_held_at_the_stop_is_tried_again(self):
        """R1 N3 of #275: the stop is written as soon as the ledger is free, or the next start asks for a recover."""
        for busy, ends in ((4, 1), (5, 0)):
            with self.subTest(busy=busy):
                self.setUp()
                path, left, note = self.config(), [busy], service_module.PaperStrategyEngine.note
                self.request(path, action="add_market", market="m", token=YES, reference={"ticker": TICKER})
                looks = [{"memory": 1700, "disk": 900}, {"memory": 1, "disk": 900}]

                def held(engine, kind, **kw):
                    if kind == "SERVICE_STOPPED" and left[0]:
                        left[0] -= 1
                        error = sqlite3.OperationalError("database is locked")
                        error.sqlite_errorcode = sqlite3.SQLITE_BUSY
                        raise error
                    return note(engine, kind, **kw)
                with patch.object(service_module.Room, "look", lambda _: looks.pop(0) if len(looks) > 1 else looks[0]), \
                        patch.object(service_module, "_CHECK_EVERY_S", 0), patch.object(service_module.PaperStrategyEngine, "note", held), \
                        patch.object(service_module, "direct_readers", lambda _: self.world.readers()), patch.object(service_module, "print_notice"), \
                        patch.object(service_module.asyncio, "wait_for", side_effect=self.no_wait):
                    code, text = self.call("run", "--config", path, "--min-memory-mib", "1536")
                self.assertEqual((code, text), (1, ("MEMORY_BELOW_FLOOR" if ends else "LEDGER_BUSY") + "\n"))
                kinds = [row["kind"] for row in json.loads(self.request(path, action="events")[1])["result"]]
                self.assertEqual(kinds.count("SERVICE_STOPPED"), ends)

    def test_the_tries_at_the_stop_are_shared_and_only_for_a_held_ledger(self):
        """R1 N2 and N4 of #276"""
        from simmer_master.strategy_paper import EngineError
        locked = sqlite3.OperationalError("database is locked")
        locked.sqlite_errorcode = sqlite3.SQLITE_BUSY
        for error, fails, wanted, tries in ((locked, "xx.xx.", (1, "MEMORY_BELOW_FLOOR\n"), 6), (locked, "xx.xxx", (1, "LEDGER_BUSY\n"), 6),
                                            (EngineError("ENGINE_RECONCILIATION"), "x", (3, "LEDGER_FAILED\n"), 1)):
            with self.subTest(error=error, fails=fails):
                self.setUp()
                rows = [{"account": name, "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 15000} for name in "ab"]
                path, asked, note = self.config(accounts=rows), [], service_module.PaperStrategyEngine.note
                looks = [{"memory": 1700, "disk": 900}, {"memory": 1, "disk": 900}]

                def held(engine, kind, **kw):
                    if kind == "SERVICE_STOPPED":
                        asked.append(1)
                        if fails[len(asked) - 1] == "x":
                            raise error
                    return note(engine, kind, **kw)
                with patch.object(service_module.Room, "look", lambda _: looks.pop(0) if len(looks) > 1 else looks[0]), \
                        patch.object(service_module, "_CHECK_EVERY_S", 0), patch.object(service_module.PaperStrategyEngine, "note", held), \
                        patch.object(service_module, "direct_readers", lambda _: self.world.readers()), patch.object(service_module, "print_notice"), \
                        patch.object(service_module.asyncio, "wait_for", side_effect=self.no_wait):
                    self.assertEqual(self.call("run", "--config", path, "--min-memory-mib", "1536"), wanted)
                self.assertEqual(len(asked), tries)

    @staticmethod
    async def no_wait(waiting, _):
        waiting.close()
        await asyncio.sleep(0)
        raise TimeoutError

    def test_the_room_left_is_read_from_the_machine(self):
        room = service_module.Room(str(self.root))
        found = room.look()
        self.assertTrue(all(type(value) is int and value > 0 for value in found.values()), found)
        self.assertIsNone(room.short({"memory": None, "disk": 0}, 128))  # no floor: never short
        self.assertLess(abs(found["disk"] - (shutil.disk_usage(self.root).free >> 20)), 512)
        total, good = "MemTotal: 9999999 kB\n", "MemAvailable:    2097151 kB\n"
        for text, memory in ((total + "MemFree: 1 kB\n" + good, 2047), (total, None), (good, None), (total + "MemAvailable: x kB\n", None),
                             (total + "MemAvailable:\n", None), (total + good + "MemAvailable: 1 kB\n", None),
                             (total + "MemAvailable: 2097151 B\n", None), ("MemTotal: 2097150 kB\n" + good, None)):
            with self.subTest(text), patch("builtins.open", return_value=io.BytesIO(text.encode())):
                self.assertEqual(room.look()["memory"], memory)
        with patch("builtins.open", side_effect=OSError):
            self.assertEqual(service_module.Room(str(self.root / "gone")).look(), {"memory": None, "disk": None})

    def test_three_unreadable_figures_in_a_row_stop_the_program(self):
        """From the text of the machine to the end of the program: a good figure in between starts the count again."""
        path = self.config()
        good, bad = b"MemTotal: 4000000 kB\nMemAvailable: 2000000 kB\n", b"MemTotal: 1 kB\nMemAvailable: 2000000 kB\n"
        for texts, left in (([bad], 0), ([good, bad, bad, good, bad, bad, bad, good], 1)):
            with self.subTest(texts=len(texts)):
                real = open

                def reading(name, *args, **kw):
                    return io.BytesIO(texts.pop(0)) if name == "/proc/meminfo" else real(name, *args, **kw)
                with patch("builtins.open", reading), patch.object(service_module, "_CHECK_EVERY_S", 0), \
                        patch.object(service_module, "direct_readers", lambda _: self.world.readers()), patch.object(service_module, "print_notice"), \
                        patch.object(service_module.asyncio, "wait_for", side_effect=self.no_wait):
                    self.assertEqual(self.call("run", "--config", path, "--min-memory-mib", "1536"), (1, "MEMORY_UNKNOWN\n"))
                self.assertEqual(len(texts), left)

    def test_disk_figures_that_contradict_each_other_are_unknown(self):
        """Codex 8176309938: blocks of 4096 bytes, so 256 of them are 1 MiB; as in the neutral watcher of product_ops."""
        def disk(available, free, total, size=4096):
            return SimpleNamespace(f_bavail=available * 256, f_bfree=free * 256, f_blocks=total * 256, f_frsize=size, f_bsize=4096)
        room, none = service_module.Room(str(self.root), disk=512), service_module.Room(str(self.root))
        for figures, left, start, running in (
                ((2048, 2048, 2048), 2048, None, None), ((640, 700, 4096), 640, None, None), ((639, 700, 4096), 639, "DISK_BELOW_FLOOR", None),
                ((256, 700, 4096), 256, "DISK_BELOW_FLOOR", "DISK_BELOW_FLOOR"), ((0, 0, 4096), 0, "DISK_BELOW_FLOOR", "DISK_BELOW_FLOOR"),
                ((2048, 128, 4096), None, "DISK_UNKNOWN", "DISK_UNKNOWN"), ((2048, 2200, 128), None, "DISK_UNKNOWN", "DISK_UNKNOWN"),
                ((-1, 128, 4096), None, "DISK_UNKNOWN", "DISK_UNKNOWN"), ((2048, 2048, 4096, 0), None, "DISK_UNKNOWN", "DISK_UNKNOWN"),
                ((2048, 2048, 4096, -4096), None, "DISK_UNKNOWN", "DISK_UNKNOWN")):
            with self.subTest(figures), patch.object(service_module.os, "statvfs", return_value=disk(*figures)):
                seen = room.look()
                self.assertEqual((seen["disk"], room.short(seen, 128), room.short(seen)), (left, start, running))
                self.assertIsNone(none.short(none.look(), 128))  # no floor: never short
        path, good, bad = self.config(), disk(2048, 2200, 4096), disk(2048, 128, 4096)
        for figures, left in (([bad], 0), ([good, bad, bad, good, bad, bad, bad, good], 1)):
            with self.subTest(figures=len(figures)), patch.object(service_module.os, "statvfs", lambda _: figures.pop(0)), \
                    patch.object(service_module, "_CHECK_EVERY_S", 0), patch.object(service_module, "print_notice"), \
                    patch.object(service_module, "direct_readers", lambda _: self.world.readers()), \
                    patch.object(service_module.asyncio, "wait_for", side_effect=self.no_wait):
                self.assertEqual(self.call("run", "--config", path, "--min-disk-mib", "512"), (1, "DISK_UNKNOWN\n"))
            self.assertEqual(len(figures), left)  # refused at once; then only the third in a row, counted again after a good one

    def test_the_example_configuration_is_accepted(self):
        value = json.loads((Path(__file__).parents[1] / "ops/paper/config.example.json").read_text())
        path = self.root / "example.json"
        path.write_text(json.dumps(value | {"root": str(self.root)}))
        accounts = {row["provider"]: row["freshness_ms"] for row in service_module.load_config(path)["accounts"]}
        self.assertEqual(accounts, {"POLYMARKET": 300000, "KALSHI": 15000})

    def test_program_runs_once_reports_and_stops_cleanly_or_after_a_kill(self):
        path = self.config()
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
        command = [sys.executable, "-B", "-m", "simmer_master.strategy_paper_service", "run", "--config", path]
        self.assertEqual(self.call("status", "--config", path)[0], 1)

        def start():
            child = subprocess.Popen(command, env=env)
            self.addCleanup(lambda: child.poll() is None and child.kill())
            for _ in range(200):
                value = read_status(self.root, now=now())
                if value["alive"] and value["pid"] == child.pid:
                    return child
                time.sleep(0.05)
            self.fail("program did not start")
        first = start()
        self.assertEqual(self.call("status", "--config", path)[0], 0)
        self.assertEqual(self.call("run", "--config", path), (4, "ALREADY_RUNNING\n"))
        first.kill()
        first.wait(10)
        dead = read_status(self.root, now=now())
        self.assertEqual((dead["alive"], dead["code"]), (False, "NOT_RUNNING"))
        with single_instance(self.root, shared=True):  # another status command at the same moment
            self.assertFalse(read_status(self.root, now=now())["alive"])
        second = start()
        second.send_signal(signal.SIGTERM)
        self.assertEqual(second.wait(10), 0)
        events = json.loads(self.request(path, action="events")[1])["result"]
        self.assertEqual([(row["kind"], row.get("after_crash")) for row in events],
                         [("SERVICE_STARTED", False), ("SERVICE_STARTED", True), ("SERVICE_STOPPED", None)])

    def test_a_killed_program_starts_again_only_after_a_recovery(self):
        """Real processes and SIGKILL. No strategy runs, so no provider is ever asked."""
        path, env = self.config(), {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
        self.assertEqual(self.request(path, action="add_market", market="m", token=YES, reference={"ticker": TICKER})[0], 0)

        def run(*more):
            child = subprocess.Popen([sys.executable, "-m", "simmer_master.strategy_paper_service", "run", "--config", path, *more],
                                     env=env, stderr=subprocess.PIPE)
            self.addCleanup(child.stderr.close)
            self.addCleanup(lambda: child.poll() is None and child.kill())
            for _ in range(400):
                value = read_status(self.root, now=now())
                if child.poll() is not None or value["alive"] and value["pid"] == child.pid:
                    return child
                time.sleep(0.05)
            self.fail("program did not start")

        def kill(child):
            child.kill()
            child.wait(10)
        first = run()
        self.assertEqual(self.call("recover", "--config", path, "--confirm"), (4, "ALREADY_RUNNING\n"))
        kill(first)
        refused = run()
        self.assertEqual((refused.wait(10), refused.stderr.read()), (3, b"UNCLEAN_SERVICE_STATE\n"))
        for args, code, confirmed in (((), 1, False), (("--confirm",), 0, True)):
            got, text = self.call("recover", "--config", path, *args)
            self.assertEqual((got, json.loads(text)["k"]["confirmed"]), (code, confirmed))
        kill(run())
        last = run("--recover-after-crash")
        self.assertIsNone(last.poll())
        last.send_signal(signal.SIGTERM)
        self.assertEqual(last.wait(10), 0)
        self.assertEqual(self.call("recover", "--config", path)[0], 0)
        events = json.loads(self.request(path, action="events")[1])["result"]
        self.assertEqual([row["automatic"] for row in events if row["kind"] == "SERVICE_RECOVERED"], [False, True])
        for wrong in (("run", "--confirm"), ("recover", "--recover-after-crash")):
            with self.subTest(wrong=wrong), self.assertRaises(SystemExit):
                self.call(wrong[0], "--config", path, wrong[1])

    def test_one_kill_is_one_unclean_stop_in_every_account(self):
        """#268 R2-1, A: real processes, one account without markets listed before one that has them."""
        account = {"provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 1000}
        path = self.config(accounts=[account | {"account": "a"}, account | {"account": "k"}])
        self.assertEqual(self.request(path, action="add_market", market="m", token=YES, reference={"ticker": TICKER})[0], 0)
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}

        def run():
            child = subprocess.Popen([sys.executable, "-m", "simmer_master.strategy_paper_service", "run", "--config", path],
                                     env=env, stderr=subprocess.DEVNULL)
            self.addCleanup(lambda: child.poll() is None and child.kill())
            for _ in range(400):
                value = read_status(self.root, now=now())
                if child.poll() is not None or value["alive"] and value["pid"] == child.pid:
                    return child
                time.sleep(0.05)
            self.fail("program did not start")

        def stops():
            file = self.root / "digest.json"
            file.write_text('{"action": "digest"}')
            got = [json.loads(self.call("request", "--config", path, "--account", name, "--file", str(file))[1])["result"] for name in "ak"]
            return [row["unclean_stops"] for row in got], [row["program"]["alive"] for row in got]
        first = run()
        self.assertEqual(stops(), ([0, 0], [True, True]))
        first.kill()
        first.wait(10)
        for _ in range(3):
            self.assertEqual(run().wait(10), 3)
        self.assertEqual(stops()[0][1], 1)
        self.assertEqual(self.call("recover", "--config", path, "--confirm")[0], 0)
        last = run()
        last.send_signal(signal.SIGTERM)
        self.assertEqual(last.wait(10), 0)
        self.assertEqual(stops(), ([1, 1], [False, False]))

    def test_a_full_pipe_does_not_stop_the_program_or_its_end(self):
        """R1 B5, with the real process and standard error."""
        path = self.config()
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        fcntl.fcntl(write, fcntl.F_SETPIPE_SZ, 4096)
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
        child = subprocess.Popen([sys.executable, "-B", "-m", "simmer_master.strategy_paper_service", "run", "--config", path],
                                 env=env, stderr=write)
        os.close(write)
        self.addCleanup(lambda: child.poll() is None and child.kill())

        def status(check):
            limit = time.monotonic() + 30
            while time.monotonic() < limit:
                value = read_status(self.root, now=now())
                if value["alive"] and check(value):
                    return value
                time.sleep(0.05)
            self.fail("not reached")
        status(lambda value: value["pid"] == child.pid)
        for _ in range(40):
            self.request(path, action="halt"), self.request(path, action="release")
        stuck = status(lambda value: value["notices"] == "WAITING")
        time.sleep(0.5)
        status(lambda value: value["notices"] == "WAITING" and value["heartbeat_ms"] > stuck["heartbeat_ms"])
        child.send_signal(signal.SIGTERM)
        self.assertEqual(child.wait(20), 0)

    def test_only_a_busy_ledger_lets_the_service_manager_try_again(self):
        path = self.config()
        for number, expected in ((sqlite3.SQLITE_BUSY, 1), (sqlite3.SQLITE_LOCKED, 1), (sqlite3.SQLITE_FULL, 3), (sqlite3.SQLITE_IOERR, 3)):
            error = sqlite3.OperationalError("x")
            error.sqlite_errorcode = number
            for target, name in ((service_module, "open_accounts"), (PaperStrategyEngine, "note")):
                with self.subTest(number=number, name=name), patch.object(target, name, side_effect=error):
                    self.assertEqual(self.call("run", "--config", path)[0], expected)

    def test_a_silent_program_is_not_alive(self):
        (self.root / "paper-service.json").write_text(json.dumps({"heartbeat_ms": 1000, "poll_ms": 1000}))
        with single_instance(self.root) as mine:
            self.assertTrue(mine)
            self.assertTrue(read_status(self.root, now=31000)["alive"])
            late = read_status(self.root, now=31001)
            self.assertEqual((late["alive"], late["code"]), (False, "HEARTBEAT_LATE"))


if __name__ == "__main__":
    unittest.main()
