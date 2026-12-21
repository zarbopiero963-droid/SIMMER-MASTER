import copy
from decimal import localcontext
from threading import Event, Thread
import unittest

from simmer_master.multiprovider.core import Environment, MarketKey, Profile
from simmer_master.multiprovider.kalshi_public import DEMO_PUBLIC, PRODUCTION_PUBLIC
from simmer_master.multiprovider.kalshi_ws import CHANNEL, ROOTS, Fence, KalshiFixtureBook, Scope


TICKER = "KX-27.5"
UUID = "9b0f6b43-5b68-4f9f-9f02-9a2d1b8ac1a1"
ALT = "7b0f6b43-5b68-4f9f-9f02-9a2d1b8ac1a1"
DEMO = Scope(MarketKey(DEMO_PUBLIC, TICKER), "fixture-demo", "market_data")
PROD = Scope(MarketKey(PRODUCTION_PUBLIC, TICKER), "fixture-prod", "market_data")


def ack(sid=2, identifier=1):
    return {"id": identifier, "type": "subscribed", "msg": {"channel": CHANNEL, "sid": sid}}


def snap(seq=2, clock=101, sid=2, **updates):
    return {"type": "orderbook_snapshot", "sid": sid, "seq": seq, "msg": {
        "market_ticker": TICKER, "market_id": UUID, "clock": clock,
        "yes_dollars_fp": [["0.2200", "333.00"], ["0.0800", "300.00"]],
        "no_dollars_fp": [["0.4400", "146.00"], ["0.4600", "20.00"]], **updates}}


def delta(seq=3, clock=104, sid=2, **updates):
    return {"type": "orderbook_delta", "sid": sid, "seq": seq, "msg": {
        "market_ticker": TICKER, "market_id": UUID, "clock": clock,
        "side": "no", "price_dollars": "0.44", "delta_fp": "-2.25", **updates}}


class Session:
    def __init__(self, scope, receive, disconnected):
        self.authenticated_scope = scope
        self.receive, self.disconnected = receive, disconnected
        self.commands, self.closed = [], 0

    def send(self, command):
        self.commands.append(copy.deepcopy(command))

    def close(self):
        self.closed += 1
        self.disconnected()


class KalshiFixtureTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.now = 10

    def opening(self, url, scope, receive, disconnected):
        session = Session(scope, receive, disconnected)
        self.calls.append((url, scope, session))
        return session

    def book(self, scope=DEMO, **kwargs):
        return KalshiFixtureBook(scope, open_fixture=kwargs.pop("open_fixture", self.opening),
                                 clock_ms=lambda: self.now, max_age_ms=10, **kwargs)

    def seeded(self):
        b = self.book()
        self.assertEqual(b.start(), "WAIT_ACK")
        s = self.calls[-1][2]
        self.assertEqual(s.receive(ack()), "ACK")
        self.assertEqual(s.receive(snap()), "APPLIED")
        return b, s

    def test_exact_roots_auth_scope_and_command(self):
        for scope in (DEMO, PROD):
            with self.subTest(scope=scope):
                b = self.book(scope)
                self.assertEqual(b.start(), "WAIT_ACK")
                url, selected, s = self.calls[-1]
                self.assertEqual(url, ROOTS[scope.market.profile])
                self.assertEqual(selected, scope)
                self.assertEqual(s.commands, [{"id": 1, "cmd": "subscribe", "params": {
                    "channels": ["orderbook_delta"], "market_ticker": TICKER,
                    "update_interval_ms": 0, "use_yes_price": True,
                }}])
                b.close()
                self.assertEqual(s.closed, 1)
        self.assertEqual(ROOTS[PRODUCTION_PUBLIC], "wss://external-api-ws.kalshi.com/trade-api/ws/v2")
        self.assertEqual(ROOTS[DEMO_PUBLIC], "wss://external-api-ws.demo.kalshi.co/trade-api/ws/v2")
        with self.assertRaises(ValueError):
            Scope(MarketKey(Profile("simmer", Environment.DEMO), TICKER), "x", "market_data")
        with self.assertRaises(ValueError):
            Scope(DEMO.market, "x", "private")

    def test_unverified_or_cross_profile_session_never_sends(self):
        for observed_scope in (None, PROD, Scope(DEMO.market, "different", "market_data")):
            with self.subTest(observed_scope=observed_scope):
                sessions = []
                def opener(url, scope, receive, disconnected):
                    session = Session(observed_scope, receive, disconnected)
                    sessions.append(session)
                    return session
                b = self.book(open_fixture=opener)
                self.assertEqual(b.start(), "AUTH_SCOPE_DENIED")
                self.assertEqual(sessions[0].commands, [])
                self.assertEqual(sessions[0].closed, 1)
                self.assertEqual(b.view().state, "AUTH_SCOPE_DENIED")

    def test_ack_and_snapshot_required(self):
        cases = ((ack(identifier=2), "INVALID_FRAME", False),
                 ({"type": "subscribed", "id": 1, "msg": {"sid": 2, "channel": "trade"}},
                  "INVALID_FRAME", False),
                 (snap(), "INVALID_FRAME", False),
                 (delta(), "SNAPSHOT_REQUIRED", True),
                 (snap(sid=7), "INVALID_FRAME", True))
        for frame, expected, first_ack in cases:
            with self.subTest(frame=frame):
                b = self.book()
                b.start()
                s = self.calls[-1][2]
                if first_ack:
                    self.assertEqual(s.receive(ack()), "ACK")
                self.assertEqual(s.receive(frame), expected)
                self.assertEqual(b.view().yes_bids, ())
                self.assertEqual(s.closed, 1)

    def test_fixed_point_sides_same_clock_distinct_deltas_and_replay(self):
        with localcontext() as ambient:
            ambient.prec = 2
            b, s = self.seeded()
            self.assertEqual(b.view().yes_bids, (("0.080000", "300.00"), ("0.220000", "333.00")))
            self.assertEqual(b.view().no_bids, (("0.540000", "20.00"), ("0.560000", "146.00")))
            self.assertEqual(b.view().derived_best_yes_ask, "0.440000")
            self.assertEqual(b.view().derived_best_no_ask, "0.780000")
            annotated = delta(client_order_id="private-order", subaccount=432)
            self.assertEqual(s.receive(annotated), "APPLIED")
            self.assertEqual(s.receive(delta()), "REPLAY")
            self.assertEqual(s.receive(delta(seq=4, side="yes", price_dollars="0.22",
                                             delta_fp="-333.00")), "APPLIED")
            self.assertEqual(b.view().yes_bids, (("0.080000", "300.00"),))
            self.assertEqual(b.view().no_bids[-1], ("0.560000", "143.75"))
            self.assertEqual(s.receive(delta()), "REPLAY_OLD")
            self.assertNotIn("private-order", repr(b.view()))
            self.assertEqual(b.checkpoint(), Fence(DEMO, 104, UUID))

    def test_gap_clears_and_recovery_only_from_fresh_ws_epoch_snapshot(self):
        b, first = self.seeded()
        self.assertEqual(first.receive(delta()), "APPLIED")
        self.assertEqual(first.receive(delta(seq=5, clock=600)), "SEQ_GAP")
        self.assertEqual(b.view().state, "SEQ_GAP")
        self.assertEqual(b.view().no_bids, ())
        self.assertEqual(first.closed, 1)
        f = b.checkpoint()
        self.assertEqual(f.clock, 104)
        b.start()
        second = self.calls[-1][2]
        self.assertEqual(first.receive(snap(seq=4, clock=300)), "SUPERSEDED")
        self.assertEqual(second.receive(ack(sid=7)), "ACK")
        self.assertEqual(second.receive(snap(sid=7, clock=103)), "EXCHANGE_FENCE")
        self.assertEqual(b.checkpoint(), f)
        b.start()
        third = self.calls[-1][2]
        self.assertEqual(third.receive(ack(sid=7)), "ACK")
        self.assertEqual(third.receive(snap(sid=7, seq=20, clock=105)), "APPLIED")
        self.assertEqual(b.view().exchange_clock, 105)

    def test_restart_fence_no_snapshot_replay_no_cross_market_or_profile(self):
        source, s = self.seeded()
        self.assertEqual(s.receive(delta()), "APPLIED")
        fence = source.checkpoint()
        for other in (PROD, Scope(MarketKey(DEMO_PUBLIC, "OTHER"), DEMO.auth_context, "market_data")):
            with self.assertRaises(ValueError):
                self.book(other, fence=fence)
        restarted = self.book(fence=fence)
        self.assertEqual(restarted.view().yes_bids, ())
        restarted.start()
        t = self.calls[-1][2]
        self.assertEqual(t.receive(ack()), "ACK")
        self.assertEqual(t.receive(snap(clock=104, market_id=ALT)), "EXCHANGE_FENCE")
        self.assertEqual(restarted.checkpoint(), fence)
        restarted.start()
        u = self.calls[-1][2]
        self.assertEqual(u.receive(ack()), "ACK")
        self.assertEqual(u.receive(snap(clock=104)), "APPLIED")
        self.assertEqual(u.receive(delta(clock=104)), "EXCHANGE_FENCE")
        self.assertEqual(restarted.view().no_bids, ())

    def test_snapshot_replaces_empty_is_not_settlement(self):
        b, s = self.seeded()
        replacement = snap(seq=3, clock=106)
        replacement["msg"].pop("yes_dollars_fp")
        replacement["msg"].pop("no_dollars_fp")
        self.assertEqual(s.receive(replacement), "APPLIED")
        self.assertEqual(b.view().state, "EMPTY_UNCONFIRMED")
        self.assertEqual(b.view().no_bids, ())
        self.assertEqual(b.checkpoint(), Fence(DEMO, 106, UUID))
        fresh = self.book()
        fresh.start()
        t = self.calls[-1][2]
        t.receive(ack())
        self.assertEqual(t.receive({"type": "orderbook_snapshot", "sid": 2, "seq": 2,
                                    "msg":{"market_ticker": TICKER, "market_id": "", "clock": 0}}), "APPLIED")
        self.assertEqual(fresh.view().state, "EMPTY_UNCONFIRMED")
        self.assertIsNone(fresh.checkpoint())

    def test_bad_or_conflicting_frames_fail_closed_without_fence_advance(self):
        cases = ((lambda: delta(seq=2), "SEQ_CONFLICT"),
                 (lambda: snap(seq=3, clock=101, yes_dollars_fp=[]), "SNAPSHOT_CONFLICT"),
                 (lambda: delta(clock=100), "EXCHANGE_FENCE"),
                 (lambda: delta(market_ticker="OTHER"), "INVALID_FRAME"),
                 (lambda: delta(delta_fp="-1000.00"), "INVALID_FRAME"),
                 (lambda: delta(price_dollars="0.4400001"), "INVALID_FRAME"),
                 (lambda: snap(seq=3, clock=103, yes_dollars_fp=[["0.2", "1.00"],
                                                                   ["0.20", "2.00"]]), "INVALID_FRAME"))
        for fixture, state in cases:
            with self.subTest(state=state):
                b, s = self.seeded()
                self.assertEqual(s.receive(fixture()), state)
                self.assertEqual(b.view().state, state)
                self.assertEqual(b.view().yes_bids, ())
                self.assertEqual(b.checkpoint().clock, 101)

    def test_freshness_stale_replay_does_not_refresh_and_clock_regression(self):
        b, s = self.seeded()
        self.now = 19
        self.assertEqual(s.receive(snap()), "REPLAY")
        self.now = 20
        self.assertEqual(b.view().state, "STALE")
        self.assertEqual(b.view().yes_bids, ())
        self.now = 21
        self.assertEqual(s.receive(delta()), "APPLIED")
        self.assertEqual(b.view().received_ms, 21)
        self.now = 20
        self.assertEqual(b.view().state, "LOCAL_CLOCK_INVALID")
        self.assertEqual(s.closed, 1)

    def test_overlapping_connections_and_close_during_open(self):
        entered, release = Event(), Event()
        for restart in (True, False):
            with self.subTest(restart=restart):
                sessions, results = [], []
                entered.clear()
                release.clear()
                def opener(url, scope, receive, disconnected):
                    s = Session(scope, receive, disconnected)
                    sessions.append(s)
                    if len(sessions) == 1:
                        entered.set()
                        if not release.wait(5):
                            raise ValueError("fixture barrier timeout")
                    return s
                b = self.book(open_fixture=opener)
                t = Thread(target=lambda: results.append(b.start()))
                t.start()
                try:
                    self.assertTrue(entered.wait(5))
                    if restart:
                        self.assertEqual(b.start(), "WAIT_ACK")
                        sessions[1].receive(ack())
                        sessions[1].receive(snap())
                    else:
                        b.close()
                finally:
                    release.set()
                    t.join(5)
                self.assertFalse(t.is_alive())
                self.assertEqual(results, ["SUPERSEDED"])
                self.assertEqual(sessions[0].commands, [])
                self.assertEqual(sessions[0].closed, 1)
                self.assertEqual(sessions[0].receive(snap()), "SUPERSEDED")
                self.assertEqual(b.view().state, "CURRENT" if restart else "DISCONNECTED")
                b.close()


if __name__ == "__main__":
    unittest.main()
