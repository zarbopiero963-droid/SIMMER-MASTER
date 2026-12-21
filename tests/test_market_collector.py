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
        c.subscribe(key)
        assert c.read(key, now=NOW).status == "awaiting_snapshot"
        assert c.ingest(frame(key, 1), received_at=NOW) == "awaiting_snapshot"
        assert c.ingest(frame(key, 2, True), received_at=NOW) == "accepted"
        assert c.ingest(frame(key, 3), received_at=NOW) == "accepted"
        assert c.ingest(frame(key, 3), received_at=NOW) == "duplicate"
        assert c.read(key, now=NOW).values == (("bid", "2"),)
        assert c.read(key, now=NOW + timedelta(seconds=5)).status == "stale"
        assert c.read(key, now=NOW + timedelta(seconds=5)).values == ()
        assert c.ingest(frame(key, 5), received_at=NOW) == "gap"
        assert c.read(key, now=NOW).status == "gap"
        assert c.ingest(frame(key, 4), received_at=NOW) == "gap"
        assert c.ingest(frame(key, 4, True), received_at=NOW) == "older"
        assert c.ingest(frame(key, 5, True), received_at=NOW) == "accepted"


    def test_scope_and_transport_are_independent(self):
        c = Collector(max_age=timedelta(seconds=5))
        keys = [stream(), stream("two"), stream(env=Environment.PAPER), stream(transport=Transport.POLL)]
        for key in keys:
            c.subscribe(key)
        c.ingest(frame(keys[0], 1, True), received_at=NOW)
        for key in keys[1:]:
            assert c.read(key, now=NOW).status == "awaiting_snapshot"
        c.disconnect(keys[0])
        assert c.read(keys[0], now=NOW).status == "disconnected"
        assert c.ingest(frame(keys[0], 2), received_at=NOW) == "disconnected"
        assert c.ingest(frame(keys[0], 2, True), received_at=NOW) == "accepted"
        c.unsubscribe(keys[0])
        with unittest.TestCase().assertRaises(ValueError):
            c.read(keys[0], now=NOW)

    def test_conflict_requires_snapshot_and_duplicate_does_not_refresh(self):
        key = stream()
        c = Collector(max_age=timedelta(seconds=5))
        c.subscribe(key)
        c.ingest(frame(key, 0, True), received_at=NOW)
        past_limit = NOW + timedelta(seconds=5)
        self.assertEqual(c.ingest(frame(key, 0, True), received_at=past_limit), "duplicate")
        self.assertEqual(c.read(key, now=past_limit).status, "stale")
        self.assertEqual(c.ingest(frame(key, 0, True, value="3"), received_at=NOW), "conflict")
        self.assertEqual(c.read(key, now=NOW).values, ())
        self.assertEqual(c.ingest(frame(key, 1), received_at=NOW), "conflict")
        self.assertEqual(c.ingest(frame(key, 1, True), received_at=NOW), "accepted")
        self.assertEqual(c.ingest(Frame(key, 2, False, NOW, (("bid", None),)), received_at=NOW), "accepted")
        self.assertEqual(c.read(key, now=NOW).values, ())
