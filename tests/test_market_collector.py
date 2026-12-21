from datetime import datetime, timedelta, timezone

import unittest

from simmer_master.events.collector import Collector, Frame, Stream, Transport
from simmer_master.multiprovider.core import Environment, MarketKey, Profile

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def stream(provider="one", env=Environment.FIXTURE, transport=Transport.WEBSOCKET):
    return Stream(MarketKey(Profile(provider, env), "same-id"), "book", transport)


def frame(key, seq, snapshot=False, value="2", source_at=NOW):
    return Frame(key, seq, snapshot, source_at, (("bid", value),))


class CollectorTest(unittest.TestCase):
    def test_snapshot_delta_gap_and_staleness(self):
        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        generation = c.subscribe(key)
        assert c.read(key, now=NOW).status == "awaiting_snapshot"
        assert c.ingest(frame(key, 1), generation=generation, received_at=NOW) == "awaiting_snapshot"
        assert c.ingest(frame(key, 2, True), generation=generation, received_at=NOW) == "accepted"
        assert c.ingest(frame(key, 3), generation=generation, received_at=NOW) == "accepted"
        assert c.ingest(frame(key, 3), generation=generation, received_at=NOW) == "duplicate"
        assert c.read(key, now=NOW).values == (("bid", "2"),)
        later = NOW + timedelta(seconds=5)
        assert c.read(key, now=later).status == "stale"
        assert c.read(key, now=later).values == ()
        assert c.ingest(frame(key, 5), generation=generation, received_at=later) == "gap"
        assert c.read(key, now=later).status == "gap"
        assert c.ingest(frame(key, 4), generation=generation, received_at=later) == "gap"
        assert c.ingest(frame(key, 4, True), generation=generation, received_at=later) == "older"
        assert c.ingest(frame(key, 5, True, source_at=later), generation=generation, received_at=later) == "accepted"


    def test_scope_and_transport_are_independent(self):
        c = Collector(max_age=timedelta(seconds=5))
        keys = [stream(), stream("two"), stream(env=Environment.PAPER), stream(transport=Transport.POLL)]
        generations = [c.subscribe(key) for key in keys]
        generation = generations[0]
        c.ingest(frame(keys[0], 1, True), generation=generation, received_at=NOW)
        for key in keys[1:]:
            assert c.read(key, now=NOW).status == "awaiting_snapshot"
        c.disconnect(keys[0], generation=generation)
        assert c.read(keys[0], now=NOW).status == "disconnected"
        assert c.ingest(frame(keys[0], 2), generation=generation, received_at=NOW) == "disconnected"
        assert c.ingest(frame(keys[0], 2, True), generation=generation, received_at=NOW) == "accepted"
        c.unsubscribe(keys[0], generation=generation)
        with unittest.TestCase().assertRaises(ValueError):
            c.read(keys[0], now=NOW)

    def test_conflict_requires_snapshot_and_duplicate_does_not_refresh(self):
        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        generation = c.subscribe(key)
        c.ingest(frame(key, 0, True), generation=generation, received_at=NOW)
        past_limit = NOW + timedelta(seconds=5)
        self.assertEqual(c.ingest(frame(key, 0, True), generation=generation, received_at=past_limit), "duplicate")
        self.assertEqual(c.read(key, now=past_limit).status, "stale")
        self.assertEqual(c.ingest(frame(key, 0, True, value="3"), generation=generation, received_at=past_limit), "conflict")
        self.assertEqual(c.read(key, now=past_limit).values, ())
        self.assertEqual(c.ingest(frame(key, 1), generation=generation, received_at=past_limit), "conflict")
        self.assertEqual(c.ingest(frame(key, 1, True, source_at=past_limit), generation=generation, received_at=past_limit), "accepted")
        self.assertEqual(c.ingest(Frame(key, 2, False, past_limit, (("bid", None),)), generation=generation, received_at=past_limit), "accepted")
        self.assertEqual(c.read(key, now=past_limit).values, ())

    def test_gap_cannot_be_hidden_by_regressive_clock(self):
        for regress_source in (True, False):
            with self.subTest(regress_source=regress_source):
                key = stream()
                c = Collector(max_age=timedelta(seconds=30))
                generation = c.subscribe(key)
                t1 = NOW + timedelta(seconds=1)
                t2 = NOW + timedelta(seconds=2)
                c.ingest(frame(key, 1, True), generation=generation, received_at=NOW)
                c.ingest(frame(key, 2, source_at=t1), generation=generation, received_at=t2)
                self.assertEqual(c.ingest(frame(key, 4, source_at=NOW if regress_source else t1),
                                          generation=generation, received_at=t2 if regress_source else t1), "gap")
                self.assertEqual(c.read(key, now=t2).status, "gap")
                self.assertEqual(c.ingest(frame(key, 3, True, source_at=t2), generation=generation, received_at=t2), "older")
                self.assertEqual(c.ingest(frame(key, 4, True, source_at=t2), generation=generation, received_at=t2), "accepted")

    def test_clock_rewind_does_not_revive_expired_view(self):
        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        generation = c.subscribe(key)
        c.ingest(frame(key, 1, True), generation=generation, received_at=NOW)
        self.assertEqual(c.read(key, now=NOW).status, "fresh")
        self.assertEqual(c.read(key, now=NOW + timedelta(seconds=6)).status, "stale")
        self.assertEqual(c.read(key, now=NOW + timedelta(seconds=2)).status, "clock_error")

    def test_unrelated_or_empty_delta_does_not_refresh_a_field(self):
        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        generation = c.subscribe(key)
        c.ingest(frame(key, 1, True), generation=generation, received_at=NOW)
        t1 = NOW + timedelta(seconds=1)
        t6 = NOW + timedelta(seconds=6)
        c.ingest(Frame(key, 2, False, t1, (("ask", "3"),)), generation=generation, received_at=t1)
        self.assertEqual(c.read(key, now=t1).status, "fresh")
        c.ingest(Frame(key, 3, False, t6, ()), generation=generation, received_at=t6)
        self.assertEqual(c.read(key, now=t6).status, "stale")
        c.ingest(Frame(key, 4, False, t6, (("ask", "4"),)), generation=generation, received_at=t6)
        self.assertEqual(c.read(key, now=t6).status, "stale")
        c.ingest(Frame(key, 5, False, t6, (("bid", "2"),)), generation=generation, received_at=t6)
        self.assertEqual(c.read(key, now=t6).status, "fresh")

    def test_new_subscription_does_not_admit_previous_snapshot(self):
        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        old = c.subscribe(key)
        message = frame(key, 1, True)
        c.ingest(message, generation=old, received_at=NOW)
        c.unsubscribe(key, generation=old)
        current = c.subscribe(key)
        self.assertNotEqual(old, current)
        self.assertEqual(c.ingest(message, received_at=NOW, generation=old), "wrong_subscription")
        self.assertEqual(c.read(key, now=NOW).status, "awaiting_snapshot")
        self.assertEqual(c.ingest(message, received_at=NOW, generation=current), "accepted")

    def test_in_flight_delivery_cannot_cross_unsubscribe(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier, Event

        key, other = stream(), stream("two")
        c = Collector(max_age=timedelta(seconds=5))
        old = c.subscribe(key)
        other_token = c.subscribe(other)
        c.ingest(frame(other, 1, True), generation=other_token, received_at=NOW)
        started, resume = Barrier(2, timeout=5), Event()

        def deliver():
            started.wait()
            if not resume.wait(timeout=5):
                raise TimeoutError("Fixture delivery did not resume")
            return c.ingest(frame(key, 1, True), generation=old, received_at=NOW)

        with ThreadPoolExecutor(max_workers=1) as pool:
            in_flight = pool.submit(deliver)
            started.wait()
            c.unsubscribe(key, generation=old)
            current = c.subscribe(key)
            resume.set()
            self.assertEqual(in_flight.result(timeout=5), "wrong_subscription")
        self.assertEqual(c.read(key, now=NOW).status, "awaiting_snapshot")
        self.assertEqual(c.read(other, now=NOW).status, "fresh")
        self.assertEqual(c.ingest(frame(key, 7, True), generation=current, received_at=NOW), "accepted")
        c.disconnect(key, generation=current)
        self.assertEqual(c.ingest(frame(key, 7, True), generation=current, received_at=NOW), "duplicate")
        self.assertEqual(c.read(key, now=NOW).status, "disconnected")

    def test_ingest_rewind_after_stale_read_without_intermediate_read(self):
        for kind in ("delta", "snapshot", "duplicate", "gap"):
            with self.subTest(kind=kind):
                key, unaffected = stream(), stream("two")
                c = Collector(max_age=timedelta(seconds=5))
                token = c.subscribe(key)
                other = c.subscribe(unaffected)
                t2 = NOW + timedelta(seconds=2)
                t6 = NOW + timedelta(seconds=6)
                original = frame(key, 1, True)
                c.ingest(original, generation=token, received_at=NOW)
                self.assertEqual(c.read(key, now=t6).status, "stale")
                attempt = original if kind == "duplicate" else frame(
                    key, 4 if kind == "gap" else 2, kind == "snapshot", source_at=t2)
                expected = "gap" if kind == "gap" else "clock_error"
                self.assertEqual(c.ingest(attempt, generation=token, received_at=t2), expected)
                self.assertEqual(c.read(key, now=t6).status, expected)
                self.assertEqual(c.read(key, now=t6).values, ())
                self.assertEqual(c.ingest(frame(unaffected, 1, True, source_at=t2),
                                          generation=other, received_at=t2), "accepted")
                self.assertEqual(c.read(unaffected, now=t6).status, "fresh")
                seq = 4 if kind == "gap" else 2
                self.assertEqual(c.ingest(frame(key, seq, True, source_at=t2),
                                          generation=token, received_at=t6), expected)
                self.assertEqual(c.ingest(frame(key, seq, True, source_at=t6),
                                          generation=token, received_at=t6), "accepted")
                self.assertEqual(c.read(key, now=t6).status, "fresh")

    def test_ingest_observation_includes_duplicate_but_not_its_source_freshness(self):
        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        token = c.subscribe(key)
        original = frame(key, 1, True)
        t4 = NOW + timedelta(seconds=4)
        t6 = NOW + timedelta(seconds=6)
        c.ingest(original, generation=token, received_at=NOW)
        self.assertEqual(c.ingest(original, generation=token, received_at=t6), "duplicate")
        self.assertEqual(c.ingest(frame(key, 2, source_at=t4), generation=token, received_at=t4), "clock_error")
        self.assertEqual(c.read(key, now=t6).status, "clock_error")

    def test_late_old_close_and_cleanup_cannot_touch_new_subscription(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier, Event

        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        old = c.subscribe(key)
        started, resume = Barrier(2, timeout=5), Event()

        def retired_lifecycle():
            started.wait()
            if not resume.wait(timeout=5):
                raise TimeoutError("Fixture lifecycle did not resume")
            return (c.disconnect(key, generation=old), c.unsubscribe(key, generation=old))

        with ThreadPoolExecutor(max_workers=1) as pool:
            in_flight = pool.submit(retired_lifecycle)
            started.wait()
            c.unsubscribe(key, generation=old)
            current = c.subscribe(key)
            c.ingest(frame(key, 1, True), generation=current, received_at=NOW)
            resume.set()
            self.assertEqual(in_flight.result(timeout=5), (False, False))
        self.assertEqual(c.read(key, now=NOW).status, "fresh")
        self.assertTrue(c.disconnect(key, generation=current))
        self.assertEqual(c.read(key, now=NOW).status, "disconnected")
        self.assertTrue(c.unsubscribe(key, generation=current))
        self.assertFalse(c.unsubscribe(key, generation=current))

    def test_normal_source_lag_relative_to_read_is_not_a_local_clock_rewind(self):
        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        token = c.subscribe(key)
        t1 = NOW + timedelta(seconds=1)
        t2 = NOW + timedelta(seconds=2)
        t3 = NOW + timedelta(seconds=3)
        c.ingest(frame(key, 1, True), generation=token, received_at=NOW)
        self.assertEqual(c.read(key, now=t2).status, "fresh")
        self.assertEqual(c.ingest(frame(key, 2, source_at=t1), generation=token, received_at=t3), "accepted")
        view = c.read(key, now=t3)
        self.assertEqual((view.status, view.source_at, view.received_at), ("fresh", t1, t3))
