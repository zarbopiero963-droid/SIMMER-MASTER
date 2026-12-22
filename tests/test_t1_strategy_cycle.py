import json
import tempfile
import unittest
from pathlib import Path

from simmer_master.strategy_cycle import CycleJob, OfflineCycle, SyntheticQuote
from simmer_master.strategy_rules import content_sha256
from simmer_master.strategy_scheduler import OfflineScheduler, Schedule, ScheduleError, SyntheticFrame


class SyntheticClock:
    def __init__(self):
        self.ms = 1000
        self.stopped = False

    def now(self):
        return self.ms

    def is_set(self):
        return self.stopped

    def wait(self, seconds):
        self.ms += round(seconds * 1000)
        return self.stopped


class CycleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = OfflineScheduler(Path(tmp.name) / "local.db", owner="owner", account="synthetic")
        self.recipe = {"version": 1, "market": "m", "branches": [{
            "id": "p", "condition": {"version": 1, "condition": {
                "op": "ONCE", "condition": {"op": "GTE", "field": "ask_micros", "value": 10},
            }}, "action": "buy", "quantity": 1, "expires_after_s": 1,
        }]}
        self.jobs = tuple(CycleJob(name, 1, "m", name + "-grant", json.dumps(self.recipe))
                          for name in ("alpha", "beta"))
        for job in self.jobs:
            self.store.configure(Schedule(job.strategy, 1, "m", content_sha256(self.recipe),
                                          1000, 1500, 100, 25))
        self.cycle = OfflineCycle(self.store, self.jobs)
        self.clock = SyntheticClock()

    def authorize(self):
        self.store.set_enabled(True)
        for job in self.jobs:
            self.store.select(job.strategy, 1)
            self.store.grant(job.grant_id, strategy=job.strategy, revision=1, expires_ms=1500)

    def quote(self, now):
        return (SyntheticQuote(SyntheticFrame("m", now, "sample"),
                               (("bid_micros", 9), ("ask_micros", 10))),)

    def run_(self, source):
        return list(self.cycle.run(source, stop=self.clock, until_ms=1450,
                                   poll_ms=100, clock_ms=self.clock.now))

    def test_autonomous_local_loop_uses_current_slot_and_two_isolated_rules(self):
        self.authorize()
        seen = []

        def source(now):
            seen.append(now)
            return () if now == 1200 else self.quote(now)

        reports = self.run_(source)
        self.assertEqual(seen, [1000, 1100, 1200, 1300, 1400])
        self.assertEqual([r["at_ms"] for r in reports], seen)
        for strategy in ("alpha", "beta"):
            first = self.store.receipt(strategy=strategy, revision=1, slot_ms=1000)
            self.assertEqual(first["rule_trace"]["selected_side"], "THEN")
            self.assertIsNone(self.store.receipt(strategy=strategy, revision=1, slot_ms=1200))
            last = self.store.receipt(strategy=strategy, revision=1, slot_ms=1400)
            self.assertEqual(last["rule_trace"]["examined"][0]["decision"]["reason"], "LATCHED")
            self.assertFalse(last["executable"])
        self.assertEqual([r["result"]["status"] for r in reports[2]["results"]],
                         ["NO_FRAME", "NO_FRAME"])

    def test_clock_fences_empty_frame_and_refuses_rollback(self):
        self.authorize()
        self.assertEqual(self.cycle.step(1100, ())["status"], "READY")
        self.assertEqual(self.cycle.step(1000, self.quote(1000))["status"], "CLOCK_REGRESSION")
        self.assertIsNone(self.store.receipt(strategy="alpha", revision=1, slot_ms=1000))

    def test_all_observed_clock_reads_are_fenced_even_on_exit(self):
        for reads, stop_in_source, reports in (
                ((1500,), False, 0),             # initial cutoff
                ((1000, 1500), False, 0),        # cutoff after collection
                ((1000, 1450), True, 0),         # stop after collection
                ((1000, 1000, 1500), False, 1),  # cutoff after yielding report
        ):
            with self.subTest(reads=reads, stop_in_source=stop_in_source):
                tmp = tempfile.TemporaryDirectory()
                self.addCleanup(tmp.cleanup)
                store = OfflineScheduler(Path(tmp.name) / "clock.db", owner="owner",
                                         account="synthetic")
                for job in self.jobs:
                    store.configure(Schedule(job.strategy, 1, "m", content_sha256(self.recipe),
                                             1000, 1600, 100, 25))
                store.set_enabled(True)
                for job in self.jobs:
                    store.select(job.strategy, 1)
                    store.grant(job.grant_id, strategy=job.strategy, revision=1, expires_ms=1600)
                cycle = OfflineCycle(store, self.jobs)
                stop = SyntheticClock()
                times = iter(reads)

                def source(now):
                    stop.stopped = stop_in_source
                    return ()

                self.assertEqual(len(list(cycle.run(source, stop=stop, until_ms=1500,
                                                    poll_ms=100, clock_ms=lambda: next(times)))), reports)
                self.assertEqual(cycle.step(1100, self.quote(1100))["status"], "CLOCK_REGRESSION")
                self.assertIsNone(store.receipt(strategy="alpha", revision=1, slot_ms=1100))

    def test_wait_clock_regression_never_allows_another_source_read(self):
        self.authorize()
        times = iter((1000, 1000, 999))
        calls = []

        def source(now):
            calls.append(now)
            return ()

        reports = list(self.cycle.run(source, stop=self.clock, until_ms=1450,
                                     poll_ms=100, clock_ms=lambda: next(times)))
        self.assertEqual([r["status"] for r in reports], ["READY", "CLOCK_REGRESSION"])
        self.assertEqual(calls, [1000])

    def test_disabled_does_not_collect_or_activate(self):
        def forbidden(_):
            self.fail("source called while disabled")
        reports = self.run_(forbidden)
        self.assertEqual([r["status"] for r in reports], ["DISABLED"])

    def test_stop_during_collection_creates_no_receipt(self):
        self.authorize()

        def source(now):
            self.clock.stopped = True
            return self.quote(now)

        self.assertEqual(self.run_(source), [])
        self.assertIsNone(self.store.receipt(strategy="alpha", revision=1, slot_ms=1000))

    def test_revoke_during_collection_denies_only_revoked_job(self):
        self.authorize()

        def source(now):
            self.store.revoke("alpha-grant")
            return self.quote(now)

        reports = self.run_(source)
        self.assertEqual(reports[0]["results"][0]["result"]["status"], "GRANT_DENIED")
        self.assertEqual(reports[0]["results"][1]["result"]["status"], "ADMITTED_SYNTHETIC")
        self.assertIsNone(self.store.receipt(strategy="alpha", revision=1, slot_ms=1000))

    def test_expired_input_after_collection_not_admitted(self):
        self.authorize()

        def source(now):
            self.clock.ms += 40
            return self.quote(now)

        reports = self.run_(source)
        self.assertEqual(reports[0]["at_ms"], 1040)
        self.assertEqual([r["result"]["status"] for r in reports[0]["results"]],
                         ["FRAME_DENIED", "FRAME_DENIED"])
        self.assertIsNone(self.store.receipt(strategy="beta", revision=1, slot_ms=1000))

    def test_invalid_duplicate_sample_and_job_fail_before_admission(self):
        self.authorize()
        with self.assertRaises(ScheduleError):
            OfflineCycle(self.store, (self.jobs[0], self.jobs[0]))
        with self.assertRaises(ScheduleError):
            CycleJob("alpha", 1, "m", "grant", '{"version": 1, "version": 1}')
        with self.assertRaises(ScheduleError):
            self.cycle.step(1000, self.quote(1000) * 2)
        with self.assertRaises(ScheduleError):
            SyntheticQuote(SyntheticFrame("m", 1000, "x"), (("bid_qty", 1), ("bid_qty", 2)))
        self.assertIsNone(self.store.receipt(strategy="alpha", revision=1, slot_ms=1000))

    def test_source_error_not_retried(self):
        self.authorize()
        calls = []

        def source(now):
            calls.append(now)
            raise RuntimeError("local fixture unavailable")

        with self.assertRaisesRegex(RuntimeError, "fixture unavailable"):
            self.run_(source)
        self.assertEqual(calls, [1000])
        self.assertIsNone(self.store.receipt(strategy="alpha", revision=1, slot_ms=1000))


class CollectorBridgeTests(unittest.TestCase):
    def setUp(self):
        from datetime import timedelta
        from simmer_master.events.collector import Stream, Transport
        from simmer_master.events.collector_recovery import open_collector
        from simmer_master.multiprovider.core import Environment, MarketKey, Profile
        from simmer_master.strategy_cycle import SyntheticCollectorSource

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        self.open_collector = open_collector
        self.max_age = timedelta(milliseconds=100)
        self.context = open_collector(self.directory, max_age=self.max_age, initialize=True)
        self.collector = self.context.__enter__()
        self.addCleanup(self.close_collector)
        self.stream = Stream(MarketKey(Profile("local", Environment.FIXTURE), "m"),
                             "synthetic-book", Transport.POLL)
        self.generation = self.collector.subscribe(self.stream)
        self.source = SyntheticCollectorSource(self.collector, (self.stream,))

    def close_collector(self):
        if self.context is not None:
            self.context.__exit__(None, None, None)
            self.context = None

    def ingest(self, seq, at, fields, *, snapshot=True):
        from datetime import datetime, timedelta, timezone
        from simmer_master.events.collector import Frame

        now = datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=at)
        return self.collector.ingest(Frame(self.stream, seq, snapshot, now, fields),
                                     generation=self.generation, received_at=now)

    def test_collection_to_same_offline_cycle_without_retimestamping(self):
        self.assertEqual(self.ingest(1, 1000, (("bid_micros", "9"), ("ask_micros", "10"))),
                         "accepted")
        quote, = self.source(1010)
        self.assertEqual(quote.frame.observed_ms, 1000)
        self.assertEqual(self.source(1020), (quote,))
        recipe = {"version": 1, "market": "m", "branches": [{
            "id": "p", "condition": {"version": 1, "condition": {
                "op": "GTE", "field": "ask_micros", "value": 10}},
            "action": "buy", "quantity": 1, "expires_after_s": 1,
        }]}
        store = OfflineScheduler(self.directory / "synthetic.db", owner="owner", account="fixture")
        store.configure(Schedule("a", 1, "m", content_sha256(recipe), 1000, 1500, 100, 25))
        store.set_enabled(True)
        store.select("a", 1)
        store.grant("g", strategy="a", revision=1, expires_ms=1500)
        cycle = OfflineCycle(store, (CycleJob("a", 1, "m", "g", json.dumps(recipe)),))
        result = cycle.step(1020, self.source(1020))["results"][0]["result"]
        self.assertEqual(result["status"], "ADMITTED_SYNTHETIC")
        first = store.receipt(strategy="a", revision=1, slot_ms=1000)
        self.assertEqual(first["observed_ms"], 1000)
        self.assertFalse(first["executable"])

    def test_delta_different_field_time_does_not_make_synchronized_quote(self):
        self.ingest(1, 1000, (("bid_micros", "9"), ("ask_micros", "10")))
        self.ingest(2, 1010, (("bid_micros", "9"),), snapshot=False)
        self.assertEqual(self.source(1010), ())
        self.ingest(3, 1020, (("bid_micros", "9"), ("ask_micros", "11")))
        self.assertEqual(len(self.source(1020)), 1)
        self.assertEqual(self.source(1120), ())

    def test_gap_and_recovery_with_unknown_continuity_are_not_synthetic_proof(self):
        self.ingest(1, 1000, (("ask_micros", "10"),))
        self.assertEqual(self.ingest(3, 1010, (("ask_micros", "11"),), snapshot=False), "gap")
        self.assertEqual(self.source(1010), ())
        self.assertEqual(self.ingest(4, 1020, (("ask_micros", "11"),)), "accepted")
        self.assertEqual(self.source(1020), ())

    def test_reopened_collector_never_restores_prior_values_or_continuity(self):
        self.ingest(1, 1000, (("ask_micros", "10"),))
        self.assertEqual(len(self.source(1010)), 1)
        self.close_collector()
        self.context = self.open_collector(self.directory, max_age=self.max_age)
        self.collector = self.context.__enter__()
        self.generation = self.collector.subscribe(self.stream)
        from simmer_master.strategy_cycle import SyntheticCollectorSource
        self.source = SyntheticCollectorSource(self.collector, (self.stream,))
        self.assertEqual(self.source(1020), ())
        self.ingest(2, 1030, (("ask_micros", "12"),))
        self.assertEqual(self.source(1030), ())

    def test_wrong_profile_duplicate_market_and_invalid_values(self):
        from simmer_master.events.collector import Stream, Transport
        from simmer_master.multiprovider.core import Environment, MarketKey, Profile
        from simmer_master.strategy_cycle import SyntheticCollectorSource
        external = Stream(MarketKey(Profile("sx", Environment.TORONTO), "m"),
                          "market", Transport.POLL)
        with self.assertRaises(ScheduleError):
            SyntheticCollectorSource(self.collector, (external,))
        with self.assertRaises(ScheduleError):
            SyntheticCollectorSource(self.collector, (self.stream, self.stream))
        self.ingest(1, 1000, (("ask_micros", "1.25"),))
        self.assertEqual(self.source(1000), ())

    def test_collector_expiry_survives_handoff_and_allocation(self):
        self.ingest(1, 1000, (("ask_micros", "10"), ("ask_qty", "10")))
        quote = self.source(1010)
        recipe = {"version": 1, "market": "m", "branches": [{
            "id": "p", "condition": {"version": 1, "condition": {
                "op": "GTE", "field": "ask_micros", "value": 10}},
            "action": "buy", "quantity": 1, "expires_after_s": 1,
        }]}
        store = OfflineScheduler(self.directory / "expiry.db", owner="owner", account="fixture")
        store.set_enabled(True)
        jobs = []
        for name in ("early", "late"):
            store.configure(Schedule(name, 1, "m", content_sha256(recipe), 1000, 2000, 1000, 500))
            store.select(name, 1)
            store.grant(name + "-g", strategy=name, revision=1, expires_ms=2000)
            jobs.append(CycleJob(name, 1, "m", name + "-g", json.dumps(recipe)))
        early = OfflineCycle(store, (jobs[0],))
        late = OfflineCycle(store, (jobs[1],))
        self.assertEqual(early.step(1099, quote)["results"][0]["result"]["status"],
                         "ADMITTED_SYNTHETIC")
        self.assertEqual(late.step(1100, quote)["results"][0]["result"]["status"], "FRAME_DENIED")
        self.assertIsNone(store.receipt(strategy="late", revision=1, slot_ms=1000))
        result = store.record_fixture_allocation(strategy="early", revision=1, grant_id="early-g",
                                                 slot_ms=1000, at_ms=1100, field="ask_qty", units=1)
        self.assertEqual(result["status"], "FIXTURE_EVIDENCE_STALE")

    def test_conflict_recovered_between_polls_cannot_be_hidden_by_fresh_snapshot(self):
        self.ingest(1, 1000, (("ask_micros", "10"),))
        self.assertEqual(len(self.source(1000)), 1)
        self.assertEqual(self.ingest(1, 1000, (("ask_micros", "11"),)), "conflict")
        # No source read while the conflict exists. A snapshot repairs view
        # freshness, not the historical certainty used by this fixture bridge.
        self.assertEqual(self.ingest(2, 1010, (("ask_micros", "12"),)), "accepted")
        self.assertEqual(self.source(1010), ())
