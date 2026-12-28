"""Public-only Polymarket WS/PAPER tests; never call a provider."""
import asyncio
from contextlib import asynccontextmanager, suppress
from decimal import Decimal
import json
import sqlite3
import ssl
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mcp import types
from simmer_master.execution.paper import PaperLedger
from simmer_master.multiprovider import polymarket_market_stream as stream_module
from simmer_master.multiprovider.polymarket_market_stream import (
    ENDPOINT, FeedDenied, FeedError, FeedRateLimited, MarketFeed, find_market, open_market_socket,
)
from simmer_master.multiprovider.polymarket_paper_stdio import observation_server
from simmer_master.multiprovider.polymarket_public import ROUTES, PolymarketPublicRead
from test_polymarket_public import CONDITION, OTHER, TX, LOCAL, book, market_row, trade, page, resolution

STAMP = 1794612345678


def whole(asset="56", **changes):
    return {"event_type": "book", **{**book(asset_id=asset, hash="legacy-v"), **changes}}


def delta(seq, *, asset="56", stamp=STAMP, epoch="epoch1", **changes):
    level = {"asset_id": asset, "side": "BUY", "price": "0.329", "size": "30", **changes}
    if seq is not None:
        level.update(seq=seq, epoch=epoch)
    return {"event_type": "price_change", "market": CONDITION, "timestamp": str(stamp),
            "price_changes": [level]}


class StreamTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now, self.calls = STAMP + 10, []
        self.rows = {ROUTES["markets"]: {"markets": [
            market_row(closed=False, active=True, acceptingOrders=True, enableOrderBook=True)]},
            ROUTES["resolution"]: {"data": [resolution(status="posed", resolved_at=None,
                                                      resolved_block=None, payouts=None)]},
            ROUTES["trades"]: page([trade()])}
        self.books = {"56": book(hash="legacy-v"), "57": book(asset_id="57", hash="legacy-other")}
        self.override = {}
        self.rest = PolymarketPublicRead(self.transport, lambda: LOCAL)
        self.feed = self.fixture()
        self.gen = self.feed.begin()

    def fixture(self, **kw):
        return MarketFeed(rest=self.rest, catalog_row=find_market(self.rest, CONDITION, "v2"),
                          freshness_ms=100, clock=lambda: self.now, **kw)

    def transport(self, method, url, pairs):
        assert method == "GET"
        self.calls.append((url, dict(pairs)))
        if url in self.override:
            return self.override[url], b""
        obj = self.books[dict(pairs)["token_id"]] if url == ROUTES["book"] else self.rows[url]
        return 200, json.dumps(obj).encode()

    def send(self, value, generation=None):
        return self.feed.ingest(json.dumps(value), self.gen if generation is None else generation)

    def test_explicit_asset_subscription_and_snapshot(self):
        self.assertEqual(self.feed.subscription(), {"type": "market", "assets_ids": ["56", "57"]})
        self.assertEqual(self.feed.snapshot_view("56"), ("AWAITING_SNAPSHOT", None, None))
        self.send([whole(), whole(asset="57")])
        state, got, _ = self.feed.snapshot_view("56")
        self.assertEqual(state, "CURRENT")
        self.assertEqual(got.bids, ((Decimal("0.329"), Decimal("12.12345")),))
        self.assertEqual((got.source, got.stamp, len(self.calls)), ("WS", STAMP, 1))

    def test_numbered_snapshots_mirrors_replay_and_gap(self):
        self.send([whole(epoch="epoch1", seq=0), whole(asset="57", epoch="epoch1", seq=0)])
        self.send(delta(1))
        self.send(delta(1, asset="57"))
        self.send(delta(0, size="2"))
        self.assertEqual(self.feed.snapshot_view("56")[1].bids[0][1], Decimal("30"))
        self.send(delta(2, size="0"))
        self.assertEqual(self.feed.snapshot_view("56")[1].bids, ())
        with self.assertRaises(FeedError):
            self.send(delta(4, stamp=STAMP+2))
        self.assertEqual(self.feed.snapshot_view("56"), ("SEQUENCE_GAP", None, None))
        self.assertIsNone(self.feed.snapshot_view("57")[1])

    def test_a_refused_frame_says_which_check_refused_it_and_nothing_of_its_content(self):
        for payload, code in ((json.dumps(whole(asset="999")), "ASSET_MISMATCH"), ("{", "INVALID_FRAME"),
                              (json.dumps(whole(timestamp="secret")), "INVALID_FRAME")):
            with self.subTest(code=code):
                generation = self.feed.begin()
                with self.assertRaisesRegex(FeedError, f"^{code}$"):
                    self.feed.ingest(payload, generation)
                self.assertEqual(self.feed.last_reason, code)

    def test_a_trade_with_an_empty_hash_does_not_end_the_stream(self):
        trade = {"event_type": "last_trade_price", "market": CONDITION, "asset_id": "56", "price": "0.47", "size": "10.63",
                 "side": "BUY", "timestamp": str(STAMP), "fee_rate_bps": "0", "transaction_hash": ""}
        self.send(whole())
        self.send(trade)
        state, book, seen = self.feed.snapshot_view("56")
        self.assertEqual((state, seen.transaction_hash, seen.quantity), ("CURRENT", None, Decimal("10.63")))
        self.assertIsNotNone(book)
        self.assertEqual(asyncio.run(self.feed.correlate_trade("56", limit=5)), "INSUFFICIENT_IDENTITY")
        for wrong in ("0x", " ", 0, False):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(FeedError, "^INVALID_FRAME$"):
                self.gen = self.feed.begin()
                self.send(trade | {"transaction_hash": wrong})

    def test_first_numbered_delta_does_not_anchor_unnumbered_snapshot(self):
        self.send(whole(hash=""))
        self.send(delta(7))
        self.assertEqual(self.feed.sequence["56"], ("epoch1", 7))
        self.assertNotIn("56", self.feed.numbered_snapshot)
        self.send(whole(hash="", seq=8, epoch="epoch1", timestamp=str(STAMP+1)))
        self.assertIn("56", self.feed.numbered_snapshot)

    def test_conflicting_last_delta_invalidates_generation(self):
        self.send(whole(hash="", seq=0, epoch="epoch1"))
        self.send(delta(1))
        self.send(delta(1))
        self.assertIn("56", self.feed.numbered_snapshot)
        with self.assertRaises(FeedError):
            self.send(delta(1, size="7"))
        self.assertFalse(self.feed.numbered_snapshot)
        self.assertIsNone(self.feed.generation)

    def test_changed_epoch_or_missing_position_on_snapshot_requires_reset(self):
        for frame in (whole(hash="", seq=2, epoch="epoch2"), whole(hash="")):
            with self.subTest(frame=frame):
                self.gen = self.feed.begin()
                self.send(whole(hash="", seq=1, epoch="epoch1"))
                with self.assertRaises(FeedError):
                    self.send(frame)
                self.assertFalse(self.feed.numbered_snapshot)

    def test_snapshot_sequence_establishes_initial_gap_boundary(self):
        self.send(whole(epoch="epoch1", seq=0))
        with self.assertRaises(FeedError):
            self.send(delta(2))

    def test_same_time_advance_requires_comparable_authoritative_sequence(self):
        self.send(whole(epoch="epoch1", seq=1))
        bids = [{"price": "0.329", "size": "30"}]
        self.send(whole(epoch="epoch1", seq=2, bids=bids))
        self.assertEqual(self.feed.snapshot_view("56")[1].bids[0][1], Decimal(30))
        self.gen = self.feed.begin()
        with self.assertRaises(FeedError):
            self.send(whole(epoch="epoch2", seq=1))
        self.assertIsNone(self.feed.snapshot_view("56")[1])

    def test_invalid_missing_sequence_and_epoch_change(self):
        for d in (delta(2, epoch="wrong"), delta(True), delta(None)):
            with self.subTest(d=d):
                self.gen = self.feed.begin()
                self.send(whole(seq=1, epoch="epoch1"))
                with self.assertRaises(FeedError):
                    self.send(d)

    def test_unsequenced_same_ms_replay_does_not_restore_old_value(self):
        self.send(whole())
        a, b = delta(None, size="2"), delta(None, size="3")
        self.send(a)
        self.send(b)
        self.send(a)
        self.assertEqual(self.feed.snapshot_view("56")[1].bids[0][1], Decimal(3))

    def test_foreign_identity_invalidates_obsolete_generation(self):
        self.send(whole())
        with self.assertRaises(FeedError):
            self.send(delta(1, asset="999"))
        self.assertIsNone(self.feed.snapshot_view("56")[1])
        old = self.gen
        self.gen = self.feed.begin()
        self.assertFalse(self.send(whole(), old))
        with self.assertRaises(FeedError):
            self.send(whole(market=OTHER))

    def test_book_freshness_pong_and_clock_rollback(self):
        self.send(whole())
        self.now = STAMP + 101
        self.assertTrue(self.feed.ingest("PONG", self.gen))
        self.assertEqual(self.feed.snapshot_view("56"), ("STALE", None, None))
        self.send(whole(timestamp=str(self.now + 1)))
        self.assertIsNone(self.feed.snapshot_view("56")[1])
        self.now -= 1
        with self.assertRaisesRegex(FeedDenied, "CLOCK_ROLLBACK"):
            self.feed.snapshot_view("56")

    async def test_reseed_and_fenced_old_publication(self):
        self.send(whole(timestamp=str(STAMP+5)))
        self.gen = self.feed.begin()
        await self.feed.reseed(self.gen)
        self.assertIsNone(self.feed.snapshot_view("56")[1])
        self.assertEqual(self.feed.snapshot_view("57")[1].source, "REST")
        self.send(whole(timestamp=str(STAMP+6)))
        self.assertEqual(self.feed.snapshot_view("56")[1].source, "WS")
        self.assertEqual(self.feed.rest_resolution, "UNRESOLVED")

    async def test_rest_seed_never_bootstraps_ws_deltas_or_sequence(self):
        await self.feed.reseed(self.gen)
        self.send(delta(99))
        observed = self.feed.snapshot_view("56")[1]
        self.assertEqual(observed.source, "REST")
        self.assertEqual(observed.bids[0][1], Decimal("12.12345"))
        self.assertNotIn("56", self.feed.sequence)
        self.send(whole(epoch="epoch1", seq=40))
        self.send(delta(41, size="2", stamp=STAMP+1))
        self.assertEqual(self.feed.snapshot_view("56")[1].bids[0][1], Decimal(2))
        self.books["56"]["timestamp"] = str(STAMP+3)
        await self.feed.reseed(self.gen)
        self.assertEqual(self.feed.snapshot_view("56")[1].bids[0][1], Decimal(2))
        self.send(delta(42, size="3", stamp=STAMP+2))
        self.assertEqual(self.feed.snapshot_view("56")[1].bids[0][1], Decimal(3))

    async def test_paper_bridge_reuses_ledger_and_denies_divergence(self):
        asks = [{"price": "0.45", "size": "12"}]
        self.books["56"]["asks"] = asks
        await self.feed.reseed(self.gen)
        with self.assertRaises(FeedError):
            await self.feed.paper_snapshot("56")
        self.gen = self.feed.begin()
        self.send(whole(asks=asks))
        s = await self.feed.paper_snapshot("56")
        with tempfile.TemporaryDirectory() as d:
            ledger = PaperLedger(Path(d), "sample", mode="PAPER", opening_cash="10",
                                 fee_rate="0", freshness_ms=100)
            result = ledger.execute(key="u39-fixture-paper-1", token="56", side="BUY", quantity="1",
                                    limit_price="0.5", snapshot=s, now_ms=self.now)
            self.assertEqual(result["mode"], "PAPER")
        self.books["56"]["hash"] = "different"
        with self.assertRaises(FeedError):
            await self.feed.paper_snapshot("56")

    async def test_numbered_hashless_book_preserves_depth_across_reconnect_and_absence(self):
        def pair(seq, stamp, asks, epoch="epoch1"):
            self.books["56"].update(asks=asks, timestamp=str(stamp))
            self.send(whole(hash="", seq=seq, epoch=epoch, timestamp=str(stamp), asks=asks))

        asks = [{"price": "0.45", "size": "1"}]
        pair(0, STAMP, asks)
        admitted = await self.feed.paper_snapshot("56")
        with tempfile.TemporaryDirectory() as d:
            def opened():
                return PaperLedger(Path(d), "sample", mode="PAPER", opening_cash="10",
                                   fee_rate="0", freshness_ms=100)

            def buy(ledger, key, snap):
                return ledger.execute(key="u40-sequence-qualification-" + key, token="56", side="BUY", quantity="1",
                                      limit_price="0.5", snapshot=snap, now_ms=self.now)

            ledger = opened()
            result = buy(ledger, "first", admitted)
            self.assertEqual(result["status"], "FILLED")
            self.assertIsNone(result["source_hash"])
            self.assertEqual(result["source_evidence"]["seq"], 0)
            with sqlite3.connect(ledger.path / "paper.sqlite3") as raw:
                self.assertEqual(raw.execute("PRAGMA application_id").fetchone()[0], 0x50415033)
                ledger._order_schema(raw)
                self.assertEqual(raw.execute("PRAGMA application_id").fetchone()[0], 0x50415033)

            pair(1, STAMP+1, [])
            with self.assertRaisesRegex(ValueError, "sequence evidence"):
                buy(ledger, "expired", admitted)
            self.assertEqual(buy(ledger, "absent", await self.feed.paper_snapshot("56"))["status"], "UNFILLED")

            self.gen = self.feed.begin()
            pair(0, STAMP+2, asks, epoch="epoch2")
            restored = opened()
            again = buy(restored, "reappearance", await self.feed.paper_snapshot("56"))
            self.assertEqual(again["status"], "UNFILLED")
            self.assertEqual(again["cash"], result["cash"])
            self.assertEqual(buy(restored, "first", admitted), result)

    async def test_sequence_admission_does_not_downgrade_when_hash_appears(self):
        for seq, (ws_hash, rest_hash) in enumerate((
                ("", "rest-only"), ("same-both", "same-both"), ("", "rest-only-2"), ("ws-only", None))):
            stamp = STAMP + seq
            self.books["56"].update(timestamp=str(stamp), hash=rest_hash)
            if rest_hash is None:
                self.books["56"].pop("hash")
            self.send(whole(hash=ws_hash, timestamp=str(stamp), seq=seq, epoch="epoch1"))
            shot = await self.feed.paper_snapshot("56")
            self.assertEqual(shot.sequence_evidence.sequence, seq)
            self.assertEqual(shot.ws_hash, ws_hash or None)
        self.books["56"].update(timestamp=str(STAMP+4), hash="different-rest")
        self.send(whole(hash="different-ws", timestamp=str(STAMP+4), seq=4, epoch="epoch1"))
        with self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
            await self.feed.paper_snapshot("56")

    async def test_sequence_lease_allows_unrelated_frames_but_rejects_replaced_book(self):
        self.feed = self.fixture(include_resolution=True)
        self.gen = self.feed.begin()
        self.send([whole(hash="", seq=0, epoch="epoch1"),
                   whole(asset="57", hash="", seq=0, epoch="epoch1")])
        original = asyncio.to_thread
        async def noise(fn, *args, **kw):
            result = await original(fn, *args, **kw)
            self.send({"event_type": "best_bid_ask"})
            self.send(delta(1, asset="57"))
            return result
        with patch("asyncio.to_thread", noise):
            shot = await self.feed.paper_snapshot("56")
        shot.normalized("56", now_ms=self.now, freshness_ms=100)
        self.send(delta(1))
        with self.assertRaises(ValueError):
            shot.normalized("56", now_ms=self.now, freshness_ms=100)
        self.books["56"]["bids"][0]["size"] = "30"
        async def terminal(fn, *args, **kw):
            result = await original(fn, *args, **kw)
            self.send({"event_type": "market_resolved", "market": CONDITION,
                       "assets_ids": ["56", "57"], "winning_asset_id": "56",
                       "winning_outcome": "Yes", "timestamp": str(STAMP)})
            return result
        with patch("asyncio.to_thread", terminal):
            with self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
                await self.feed.paper_snapshot("56")

    def moving(self, *moves):
        """Around each read of the book: what the stream tells before the answer, and what the answer is."""
        original, asked, moves = asyncio.to_thread, [], list(moves)

        async def read(fn, rest, *args, **kw):
            if args[:1] != ("book",):
                asked.append("gate")
                if self.gate is not None:
                    self.gate()
                return await original(fn, rest, *args, **kw)
            asked.append("book")
            if moves:
                moves.pop(0)()
            return await original(fn, rest, *args, **kw)
        return patch("asyncio.to_thread", read), asked

    async def test_a_book_that_moves_is_confirmed_as_soon_as_the_two_sources_agree(self):
        """In a game being played the book changes during the checks; only their agreement at the end counts."""
        def both(seq, size):
            def move():
                self.send(delta(seq, size=size, stamp=STAMP + seq))
                self.books["56"].update(timestamp=str(STAMP + seq))
                self.books["56"]["bids"][0]["size"] = size
            return move

        def stream_only(seq, size):
            return lambda: self.send(delta(seq, size=size, stamp=STAMP + seq))
        self.send(whole(hash="", seq=0, epoch="epoch1"))
        self.gate = None
        patched, asked = self.moving(both(1, "31"))  # moved while the checks ran
        with patched:
            shot = await self.feed.paper_snapshot("56")
        self.assertEqual((shot.sequence_evidence.sequence, shot.event_ms, shot.ws_bids[0][1]), (1, STAMP + 1, "31"))
        self.assertEqual(asked, ["gate", "gate", "book"])  # the book last, and once
        shot.normalized("56", now_ms=self.now, freshness_ms=100)
        patched, asked = self.moving(stream_only(2, "32"), stream_only(3, "33"), both(4, "34"))
        with patched:
            shot = await self.feed.paper_snapshot("56")
        self.assertEqual((shot.sequence_evidence.sequence, asked), (4, ["gate", "gate", "book"] * 3))  # the market too, each time
        patched, asked = self.moving(stream_only(5, "35"), stream_only(6, "36"), stream_only(7, "37"), both(8, "38"))
        with patched, self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
            await self.feed.paper_snapshot("56")
        self.assertEqual(asked.count("book"), 3)  # and no more
        self.send(delta(8, size="38", stamp=STAMP + 8))
        with self.assertRaises(ValueError):  # what was confirmed before is not the book of now
            shot.normalized("56", now_ms=self.now, freshness_ms=100)

    async def test_what_ends_during_the_checks_is_never_confirmed(self):
        def again():
            self.gen = self.feed.begin()
            self.send(whole(hash="", seq=0, epoch="epoch2"))
        self.feed = self.fixture(include_resolution=True)
        resolved = {"event_type": "market_resolved", "market": CONDITION, "assets_ids": ["56", "57"], "winning_asset_id": "56",
                    "winning_outcome": "Yes", "timestamp": str(STAMP)}
        for name, happens in (("a new connection", again), ("the connection", self.feed.end), ("the market", lambda: self.send(resolved))):
            for moment in ("gate", "book"):
                with self.subTest(name, moment=moment):
                    self.feed.lifecycle = None
                    self.gen = self.feed.begin()
                    self.send(whole(hash="", seq=0, epoch="epoch1"))
                    self.gate = happens if moment == "gate" else None
                    patched, _ = self.moving(*([happens] if moment == "book" else []))
                    with patched, self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
                        await self.feed.paper_snapshot("56")

    async def test_a_market_that_does_not_trade_is_refused_before_its_book_is_read(self):
        self.gate = None
        market, result = self.rows[ROUTES["markets"]]["markets"][0], self.rows[ROUTES["resolution"]]["data"]
        good, posed = dict(market), result[0]
        self.send(whole(hash="", seq=0, epoch="epoch1"))
        for name, change in (("closed", {"closed": True}), ("active", {"active": False}), ("orders", {"acceptingOrders": False}),
                             ("book", {"enableOrderBook": False}), ("resolved", None)):
            with self.subTest(name):
                market.update(good | (change or {}))
                result[0] = posed if change else resolution()
                patched, asked = self.moving()
                with patched, self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
                    await self.feed.paper_snapshot("56")
                self.assertNotIn("book", asked)
                self.assertIs(self.feed.rest_terminal_seen, name == "resolved")  # and a result is remembered
        market.update(good)
        result[0] = posed
        self.feed = self.fixture()
        self.gen = self.feed.begin()
        patched, asked = self.moving()
        with patched, self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
            await self.feed.paper_snapshot("56")
        self.assertEqual(asked, [])  # without a book of the stream nothing is asked
        self.send(whole(hash="", seq=0, epoch="epoch1"))
        await self.feed.paper_snapshot("56")

    async def test_without_a_sequence_nothing_may_happen_during_the_read(self):
        self.send(whole())
        self.gate = None
        patched, asked = self.moving(lambda: self.send({"event_type": "best_bid_ask"}))
        with patched:
            await self.feed.paper_snapshot("56")
        self.assertEqual(asked.count("book"), 2)
        self.books["56"].pop("hash")  # with no sequence and no second hash nothing vouches for the book
        with self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
            await self.feed.paper_snapshot("56")

    async def test_transition_recovers_legacy_fill_even_when_old_book_forgot_level(self):
        asks = [{"price": "0.45", "size": "1"}]
        def frame(stamp, asks, epoch=None, seq=None):
            data = {"asks": asks, "timestamp": str(stamp)}
            self.books["56"].update(**data)
            if epoch is not None:
                data.update(hash="", epoch=epoch, seq=seq)
            self.send(whole(**data))

        with tempfile.TemporaryDirectory() as d:
            ledger = PaperLedger(Path(d), "sample", mode="PAPER", opening_cash="10",
                                 fee_rate="0", freshness_ms=100)
            async def buy(n):
                return ledger.execute(key=f"u40-legacy-seq-test-{n}", token="56",
                                      side="BUY", quantity="1", limit_price="0.5",
                                      snapshot=await self.feed.paper_snapshot("56"), now_ms=self.now)
            frame(STAMP, asks)
            first = await buy(0)
            self.assertEqual(first["status"], "FILLED")
            frame(STAMP+1, [])
            self.assertEqual((await buy(1))["status"], "UNFILLED")
            with sqlite3.connect(ledger.path / "paper.sqlite3") as raw:
                self.assertEqual(raw.execute("SELECT consumed FROM books").fetchone()[0], "{}")
            frame(STAMP+2, [], "epoch1", 0)
            self.assertEqual((await buy(2))["status"], "UNFILLED")
            frame(STAMP+3, asks, "epoch1", 1)
            back = await buy(3)
            self.assertEqual((back["status"], back["cash"]), ("UNFILLED", first["cash"]))

    async def test_hashless_sequence_denies_independent_rest_mismatch(self):
        self.send(whole(hash="", seq=0, epoch="epoch1", timestamp=str(STAMP+1)))
        with self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
            await self.feed.paper_snapshot("56")
        self.books["56"]["timestamp"] = str(STAMP+1)
        self.books["56"]["bids"][0]["size"] = "0.1"
        with self.assertRaisesRegex(FeedError, "RECONCILIATION_REQUIRED"):
            await self.feed.paper_snapshot("56")
        self.books["56"]["bids"][0]["size"] = "12.12345"
        admitted = await self.feed.paper_snapshot("56")
        self.now = STAMP + 102
        with self.assertRaisesRegex(ValueError, "sequence evidence"):
            admitted.normalized("56", now_ms=STAMP+20, freshness_ms=100)
        from dataclasses import replace
        self.now = STAMP + 50
        with self.assertRaises(ValueError):
            replace(admitted, ws_bids=(), rest_bids=()).normalized("56", now_ms=self.now, freshness_ms=100)

    async def test_deprecated_empty_hash_is_never_filled_from_rest(self):
        self.send(whole(hash=""))
        self.assertIsNone(self.feed.snapshot_view("56")[1].digest)
        await self.feed.reseed(self.gen)
        self.assertEqual(self.feed.snapshot_view("56")[1].source, "WS")
        self.assertIsNone(self.feed.snapshot_view("56")[1].digest)
        with self.assertRaises(FeedError):
            await self.feed.paper_snapshot("56")

    async def test_explicit_rest_terminal_latches_paper_refusal_after_reconnect(self):
        self.rows[ROUTES["resolution"]] = {"data": [resolution()]}
        await self.feed.reseed(self.gen)
        self.assertTrue(self.feed.rest_terminal_seen)
        self.rows[ROUTES["resolution"]] = {"data": [resolution(status="posed", resolved_at=None,
                                                              resolved_block=None, payouts=None)]}
        self.gen = self.feed.begin()
        self.send(whole())
        with self.assertRaises(FeedError):
            await self.feed.paper_snapshot("56")

    async def test_pending_nonterminal_rest_does_not_override_new_terminal_latch(self):
        self.send(whole())
        captured, release = asyncio.Event(), asyncio.Event()
        real_to_thread = asyncio.to_thread
        async def hold(function, *args, **kwargs):
            result = await real_to_thread(function, *args, **kwargs)
            if len(args) >= 2 and args[1] == "resolution" and not captured.is_set():
                self.assertEqual(result["state"], "UNRESOLVED")
                captured.set()
                await release.wait()
            return result
        with patch("simmer_master.multiprovider.polymarket_market_stream.asyncio.to_thread", hold):
            pending = asyncio.create_task(self.feed.paper_snapshot("56"))
            try:
                await asyncio.wait_for(captured.wait(), 2)
                self.rows[ROUTES["resolution"]] = {"data": [resolution()]}
                await self.feed.reseed(self.gen)
                self.assertTrue(self.feed.rest_terminal_seen)
                self.assertIsNotNone(self.feed.generation)
                release.set()
                with self.assertRaisesRegex(FeedError, "PAPER_RECONCILIATION_REQUIRED"):
                    await asyncio.wait_for(pending, 2)
            finally:
                release.set()
                if not pending.done():
                    pending.cancel()
                    await asyncio.gather(pending, return_exceptions=True)

    async def test_trade_comparison_requires_exact_asset_time_side_quantity_price(self):
        self.send({"event_type": "last_trade_price", "market": CONDITION, "asset_id": "56",
                   "price": "0.56", "size": "0.1", "side": "BUY", "timestamp": str(STAMP),
                   "transaction_hash": TX})
        self.assertEqual(await self.feed.correlate_trade("56", limit=2), "SAMPLE_MATCH")
        self.rows[ROUTES["trades"]] = page([trade(), trade()])
        self.assertEqual(await self.feed.correlate_trade("56", limit=2), "AMBIGUOUS_SAMPLE")
        self.rows[ROUTES["trades"]] = page([trade(size=30)])
        self.assertEqual(await self.feed.correlate_trade("56", limit=2), "NOT_OBSERVED")
        self.assertEqual(await self.feed.correlate_trade("57", limit=2), "INSUFFICIENT_IDENTITY")

    async def test_resolution_opt_in_identity_and_payout_comparison(self):
        r = {"event_type": "market_resolved", "market": CONDITION, "assets_ids": ["56", "57"],
             "winning_asset_id": "56", "winning_outcome": "Yes", "timestamp": str(STAMP)}
        with self.assertRaises(FeedError):
            self.send(r)
        self.feed = self.fixture(include_resolution=True)
        self.gen = self.feed.begin()
        self.assertTrue(self.feed.subscription()["custom_feature_enabled"])
        self.send(r)
        self.assertEqual(await self.feed.correlate_resolution(), "TERMINAL_NOT_CONFIRMED")
        self.rows[ROUTES["resolution"]] = {"data": [resolution(payouts=[1000000, 0])]}
        self.assertEqual(await self.feed.correlate_resolution(), "CONSISTENT_NOTICE")
        self.rows[ROUTES["resolution"]] = {"data": [resolution(payouts=[0, 1000000])]}
        self.assertEqual(await self.feed.correlate_resolution(), "INCONSISTENT_NOTICE")
        with self.assertRaises(FeedError):
            self.send({**r, "winning_asset_id": "57", "winning_outcome": "No"})
        self.assertIsNone(self.feed.lifecycle[1])

    async def test_network_policy_denial_no_reconnect(self):
        opens = []
        @asynccontextmanager
        async def socket():
            opens.append(1)
            raise FeedDenied("HANDSHAKE_REFUSED")
            yield
        with self.assertRaises(FeedDenied):
            await self.feed.run(socket, backoff=1)
        self.assertEqual(opens, [1])
        self.assertEqual(self.feed.snapshot_view("56"), ("FEED_DENIED", None, None))

    async def test_recovery_provider_rate_limit_terminal(self):
        self.override[ROUTES["book"]] = 429
        with self.assertRaisesRegex(FeedDenied, "REST_DENIED"):
            await self.feed.reseed(self.gen)

    async def test_reconnect_resubscribes_from_clean_generation(self):
        sockets = []
        sent = []
        class Dropped:
            async def send(self, value):
                sent.append(json.loads(value))
            async def recv(self):
                raise OSError("fixture socket lost")
        @asynccontextmanager
        async def open_socket():
            sockets.append(self.feed.generation)
            if len(sockets) == 1:
                yield Dropped()
            else:
                self.assertIsNone(self.feed.snapshot_view("56")[1])
                raise FeedDenied("FIXTURE_STOP")
        async def no_wait(_):
            return
        with patch("simmer_master.multiprovider.polymarket_market_stream.asyncio.sleep", no_wait):
            with self.assertRaises(FeedDenied):
                await self.feed.run(open_socket)
        self.assertEqual(len(sockets), 2)
        self.assertIsNot(sockets[0], sockets[1])
        self.assertEqual(sent, [self.feed.subscription()])

    async def test_paper_snapshot_cannot_return_after_generation_change(self):
        self.send(whole())
        async def fenced(function, *args, **kwargs):
            result = function(*args, **kwargs)
            self.feed.end()
            return result
        with patch("simmer_master.multiprovider.polymarket_market_stream.asyncio.to_thread", fenced):
            with self.assertRaises(FeedError):
                await self.feed.paper_snapshot("56")

    async def test_mcp_scope_is_paper_no_catalog_network_or_execution(self):
        self.send(whole())
        server = observation_server(self.feed)
        from mcp import Client
        async with Client(server, mode="legacy") as c:
            out = await c.session.list_tools()
            self.assertEqual([x.name for x in out.tools], ["paper_polymarket_public_view"])
            async def invoke(name, **args):
                return await c.session.call_tool(name,args)
            count = len(self.calls)
            got = await invoke("paper_polymarket_public_view", mode="PAPER", asset_id="56")
            self.assertFalse(got.is_error)
            self.assertEqual(got.structured_content["mode"], "PAPER")
            self.assertEqual(got.structured_content["source"], "INJECTED_NOT_QUALIFIED")
            for tool, args in (
                ("submit_order", {"mode": "PAPER", "asset_id": "56"}),
                ("paper_polymarket_public_view", {"mode": "LIVE", "asset_id": "56"}),
                ("paper_polymarket_public_view", {"mode": "PAPER", "asset_id": "99"}),
            ):
                self.assertTrue((await invoke(tool, **args)).is_error)
            self.assertEqual(len(self.calls), count)

    async def test_transport_configuration_no_proxy_redirect_or_auth(self):
        try:
            import websockets
        except ImportError:
            self.skipTest("Optional WebSocket dependency not installed")
        if websockets.__version__ != "16.0":
            self.skipTest("Optional pinned WebSocket version not installed")
        captured = []
        class Stub:
            def __init__(self, path, **kwargs):
                captured.append((path, kwargs))
            def process_redirect(self, exc):
                return "bad"
            async def __aenter__(self):
                exc = ValueError()
                assert self.process_redirect(exc) is exc
                return "private-fixture"
            async def __aexit__(self, *exc):
                return False
        with patch("websockets.asyncio.client.connect", Stub):
            async with open_market_socket() as s:
                self.assertEqual(s, "private-fixture")
        url, opts = captured[0]
        self.assertEqual(url, ENDPOINT)
        self.assertIsNone(opts["proxy"])
        self.assertTrue(opts["ssl"].check_hostname)
        self.assertNotIn("additional_headers", opts)
        self.assertIn("open_timeout", opts)


class RealHandshakeTests(unittest.IsolatedAsyncioTestCase):
    """The real client against a local TLS server; the provider is never contacted."""

    async def outcome(self, answer, *, trusted=True, include_status=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        cert, key = Path(folder.name) / "c.pem", Path(folder.name) / "k.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost",
                        "-addext", "subjectAltName=DNS:localhost", "-keyout", key, "-out", cert], check=True, capture_output=True)
        server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        server_tls.load_cert_chain(cert, key)

        async def serve(reader, writer):
            with suppress(OSError, asyncio.IncompleteReadError):
                await reader.readuntil(b"\r\n\r\n")
                writer.write(answer)
                await writer.drain()
            writer.close()
        server = await asyncio.start_server(serve, "localhost", 0, ssl=server_tls)
        load = ssl.SSLContext.load_verify_locations

        def trust(context, cafile):
            if trusted:
                load(context, cafile=cert)
        with patch.object(stream_module, "ENDPOINT", f"wss://localhost:{server.sockets[0].getsockname()[1]}/"), \
                patch.object(ssl.SSLContext, "load_verify_locations", trust):
            try:
                async with open_market_socket():
                    self.fail("no handshake was offered")
            except FeedError as exc:
                result = (type(exc), str(exc))
                return result + (getattr(exc, "http_status", None),) if include_status else result
            finally:
                server.close()

    async def test_an_outage_is_retried_and_a_refusal_is_not(self):
        for answer, expected in (
                (b"", (FeedError, "HANDSHAKE_INTERRUPTED")), (b"HTTP/1.1 10", (FeedError, "HANDSHAKE_INTERRUPTED")),
                (b"HTTP/1.1 503 X\r\n\r\n", (FeedError, "HANDSHAKE_UNAVAILABLE")),
                (b"HTTP/1.1 429 X\r\n\r\n", (FeedRateLimited, "HANDSHAKE_RATE_LIMITED")),
                (b"HTTP/1.1 403 X\r\n\r\n", (FeedDenied, "HANDSHAKE_REFUSED")),
                (b"HTTP/1.1 302 X\r\nLocation: wss://localhost/\r\n\r\n", (FeedDenied, "HANDSHAKE_REFUSED")),
                (b"not http at all\r\n\r\n", (FeedDenied, "HANDSHAKE_UNVERIFIED"))):
            with self.subTest(answer=answer):
                self.assertEqual(await self.outcome(answer), expected)
        self.assertEqual(await self.outcome(b"", trusted=False), (FeedDenied, "HANDSHAKE_UNVERIFIED"))

    async def test_refusal_status_survives_the_local_tls_handshake(self):
        for status in (401, 403, 451):
            with self.subTest(status=status):
                answer = f"HTTP/1.1 {status} X\r\n\r\n".encode()
                self.assertEqual(await self.outcome(answer, include_status=True),
                                 (FeedDenied, "HANDSHAKE_REFUSED", status))

    async def test_the_pause_starts_again_after_a_connection_that_worked(self):
        feed, pauses, clock = StreamTests(), [], [0.0]
        feed.setUp()

        @asynccontextmanager
        async def broken():
            clock[0] += 61 if len(pauses) == 3 else 1
            raise OSError
            yield

        async def sleep(seconds):
            pauses.append(seconds)
            if len(pauses) == 5:
                raise KeyboardInterrupt
        with patch.object(stream_module, "time") as fake, patch.object(stream_module.asyncio, "sleep", sleep):
            fake.monotonic = lambda: clock[0]
            fake.time_ns = lambda: 1
            with self.assertRaises(KeyboardInterrupt):
                await feed.feed.run(broken)
        self.assertEqual(pauses, [2, 4, 8, 2, 4])

    async def test_a_cancellation_that_meets_a_message_is_never_lost(self):
        """Found on Python 3.11: the feed went on forever, and its owner waited for it."""
        for turns in range(6):
            case, arrived = StreamTests(), asyncio.get_running_loop().create_future()
            case.setUp()

            class Busy:
                async def send(self, _):
                    pass

                async def recv(self):
                    if arrived.done():
                        await asyncio.sleep(3600)
                    return await arrived

            @asynccontextmanager
            async def opened():
                yield Busy()
            task = asyncio.create_task(case.feed.run(opened))
            await asyncio.sleep(0.05)
            arrived.set_result("PONG")
            for _ in range(turns):
                await asyncio.sleep(0)
            task.cancel()
            with self.subTest(turns=turns):
                done, _ = await asyncio.wait([task], timeout=2)
                self.assertTrue(done and task.cancelled())
            task.cancel()

    async def test_a_child_that_fails_while_closing_is_reported(self):
        async def child():
            try:
                await asyncio.sleep(60)
            finally:
                raise RuntimeError("closing")
        task = asyncio.create_task(child())
        await asyncio.sleep(0)
        self.assertEqual(repr(await stream_module.retire(task)), "RuntimeError('closing')")

    async def test_a_refusal_found_while_the_socket_is_lost_is_not_forgotten(self):
        case = StreamTests()
        case.setUp()

        class Lost:
            async def send(self, _):
                pass

            async def recv(self):
                await asyncio.sleep(0)
                raise ConnectionResetError

        async def refused(_):
            raise FeedDenied("REST_DENIED", 403)
        with patch.object(case.feed, "reseed", refused), self.assertRaises(FeedDenied):
            await case.feed._cycle(Lost(), case.feed.begin())

    async def test_a_refusal_never_hides_a_cancellation(self):
        case = StreamTests()
        case.setUp()

        class Silent:
            async def send(self, _):
                pass

            async def recv(self):
                await asyncio.sleep(60)

        async def refused_late(_):
            try:
                await asyncio.sleep(60)
            finally:
                raise FeedDenied("REST_DENIED", 403)
        with patch.object(case.feed, "reseed", refused_late):
            task = asyncio.create_task(case.feed._cycle(Silent(), case.feed.begin()))
            await asyncio.sleep(0.01)
            task.cancel()
            await asyncio.wait([task])
        self.assertTrue(task.cancelled())
        self.assertIsInstance(case.feed.retired_denial, FeedDenied)
        self.assertEqual(case.feed.retired_denial.http_status, 403)
