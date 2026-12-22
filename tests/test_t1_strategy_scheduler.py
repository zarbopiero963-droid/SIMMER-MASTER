import concurrent.futures
import json
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from simmer_master.strategy_rules import content_sha256

from simmer_master.strategy_scheduler import OfflineScheduler, Schedule, ScheduleError, SyntheticFrame


class OfflineSchedulerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "scheduler.sqlite"
        self.job = Schedule("a", 1, "market", "a" * 64, 1000, 1300, 100, 25)
        self.store = self.open()
        self.store.configure(self.job)

    def open(self, account="test"):
        return OfflineScheduler(self.path, owner="owner", account=account)

    def grant(self, store=None, *, grant="g", expires=1250):
        s = store or self.store
        s.set_enabled(True)
        s.select("a", 1)
        s.grant(grant, strategy="a", revision=1, expires_ms=expires)

    def tick(self, at, observed=None, *, sample="sample", market="market", grant="g", store=None):
        s = store or self.store
        return s.admit(strategy="a", revision=1, grant_id=grant, at_ms=at,
                       frame=SyntheticFrame(market, at if observed is None else observed, sample))

    def evidence_count(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0]

    def test_default_off_cutoff_expiry_and_durable_clock(self):
        self.assertEqual(self.tick(999)["status"], "DISABLED")
        self.grant()
        self.assertEqual(self.tick(999)["status"], "OUTSIDE_WINDOW")
        self.assertEqual(self.tick(1249)["status"], "ADMITTED_SYNTHETIC")
        self.assertEqual(self.tick(1250)["status"], "GRANT_DENIED")
        self.assertEqual(self.tick(1300)["status"], "OUTSIDE_WINDOW")
        restarted = self.open()
        self.assertEqual(self.tick(1220, store=restarted)["status"], "DISABLED")
        self.grant(restarted, grant="next", expires=1400)
        self.assertEqual(self.tick(1220, store=restarted, grant="next")["status"], "CLOCK_REGRESSION")
        self.assertEqual(self.evidence_count(), 1)

    def test_invalid_frame_and_slot_boundaries(self):
        self.grant()
        for observed, market in [(1060, "market"), (1020, "market"), (1050, "wrong")]:
            self.assertEqual(self.tick(1050, observed, market=market)["status"], "FRAME_DENIED")
        receipt = self.tick(1050, 1025)
        self.assertEqual(receipt["slot_ms"], 1000)
        self.assertFalse(receipt["executable"])
        self.assertEqual(self.tick(1099, 1099, sample="new")["status"], "SLOT_ALREADY_RECORDED")
        self.assertEqual(self.tick(1100, 1099)["status"], "FRAME_DENIED")
        self.assertEqual(self.evidence_count(), 1)

    def test_concurrent_exact_replay_and_revocation(self):
        self.grant()
        barrier = threading.Barrier(2)
        def run(_):
            barrier.wait(timeout=3)
            return self.tick(1001)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            a, b = list(pool.map(run, range(2)))
        self.assertEqual(a, b)
        self.assertEqual(a["status"], "ADMITTED_SYNTHETIC")
        self.assertEqual(self.evidence_count(), 1)
        self.assertTrue(self.open().revoke("g"))
        self.assertEqual(self.tick(1101)["status"], "GRANT_DENIED")
        self.assertEqual(self.evidence_count(), 1)

    def test_two_leases_cannot_reactivate_old_grants(self):
        self.grant()
        second = self.open()
        self.grant(second, grant="second")
        self.assertEqual(self.tick(1000)["status"], "DISABLED")
        self.store.set_enabled(True)
        self.store.select("a", 1)
        self.assertEqual(self.tick(1000)["status"], "GRANT_DENIED")
        self.assertEqual(self.tick(1000, store=second, grant="second")["status"], "DISABLED")
        with self.assertRaisesRegex(ScheduleError, "already used"):
            self.store.grant("g", strategy="a", revision=1, expires_ms=1250)
        self.grant(grant="fresh")
        self.assertEqual(self.tick(1000, grant="fresh")["status"], "ADMITTED_SYNTHETIC")
        self.store.set_enabled(False)
        self.store.set_enabled(True)
        self.store.select("a", 1)
        self.assertEqual(self.tick(1100, grant="fresh")["status"], "GRANT_DENIED")

    def test_namespace_and_immutable_config(self):
        self.grant()
        other = self.open(account="other")
        other.set_enabled(True)
        self.assertEqual(self.tick(1000, store=other)["status"], "UNKNOWN_SCHEDULE")
        other.configure(self.job)
        other.select("a", 1)
        self.assertEqual(self.tick(1000, store=other)["status"], "GRANT_DENIED")
        self.assertFalse(other.revoke("g"))
        self.assertEqual(self.tick(1000)["status"], "ADMITTED_SYNTHETIC")
        with self.assertRaisesRegex(ScheduleError, "revision conflict"):
            self.store.configure(Schedule("a", 1, "wrong", "b" * 64, 1000, 1300, 100, 25))

    def test_revision_changes_revoke_old_grants_without_hiding_history(self):
        self.grant()
        self.assertEqual(self.tick(1001)["status"], "ADMITTED_SYNTHETIC")
        self.store.configure(Schedule("a", 2, "market", "b" * 64, 1000, 1300, 100, 25))
        with self.assertRaisesRegex(ScheduleError, "not selected"):
            self.store.grant("v2", strategy="a", revision=2, expires_ms=1300)
        self.store.select("a", 2)
        self.assertEqual(self.tick(1100)["status"], "REVISION_NOT_SELECTED")
        self.store.select("a", 1)
        self.assertEqual(self.tick(1101)["status"], "GRANT_DENIED")
        self.grant(grant="fresh")
        self.store.select("a", None)
        self.assertEqual(self.tick(1102, grant="fresh")["status"], "REVISION_NOT_SELECTED")
        self.assertEqual(self.open().receipt(strategy="a", revision=1, slot_ms=1000),
                         {"status": "HISTORICAL_SYNTHETIC", "strategy": "a", "revision": 1,
                          "slot_ms": 1000, "observed_ms": 1001, "sample": "sample", "executable": False,
                          "source_validity": {"status": "EXPLICIT_NO_SOURCE_BOUND"},
                          "evidence_integrity": "BOUND"})
        self.assertIsNone(self.open(account="other").receipt(strategy="a", revision=1, slot_ms=1000))

    @staticmethod
    def _crashing_child():
        child = textwrap.dedent("""
            import json, os, sys
            from contextlib import contextmanager
            from simmer_master.strategy_scheduler import OfflineScheduler, SyntheticFrame

            class Interrupted(OfflineScheduler):
                armed = False
                @contextmanager
                def _tx(self, **kw):
                    with super()._tx(**kw) as db:
                        yield db
                        if self.armed and sys.argv[2] == "before":
                            os._exit(41)
                    if self.armed:
                        os._exit(42)

            s = Interrupted(sys.argv[1], owner="owner", account="test")
            recipe = json.loads(sys.argv[3])
            strategy = "a" if recipe is None else "rule"
            s.set_enabled(True)
            s.select(strategy, 1)
            s.grant(sys.argv[2], strategy=strategy, revision=1, expires_ms=1300)
            s.armed = True
            s.admit(strategy=strategy, revision=1, grant_id=sys.argv[2], at_ms=1001,
                    frame=SyntheticFrame("market", 1001, "sample"), recipe=recipe,
                    quotes=None if recipe is None else {"ask_micros": 40})
        """)
        return child

    def test_process_exit_on_both_sides_of_commit(self):
        for stage, code in (("before", 41), ("after", 42)):
            with self.subTest(stage=stage):
                proc = subprocess.run([sys.executable, "-c", self._crashing_child(),
                                       str(self.path), stage, "null"],
                                      capture_output=True, timeout=10)
                self.assertEqual(proc.returncode, code, proc.stderr)
                store = self.open()
                receipt = store.receipt(strategy="a", revision=1, slot_ms=1000)
                self.assertEqual(receipt is not None, stage == "after")
                self.assertEqual(self.tick(1001, store=store, grant=stage)["status"], "DISABLED")
        self.grant(grant="fresh")
        self.assertEqual(self.tick(1001, grant="fresh")["status"], "SLOT_ALREADY_RECORDED")
        self.assertEqual(self.evidence_count(), 1)

    def test_rule_journal_crash_does_not_split_trace_or_consume_once_twice(self):
        recipe = self.configure_rules({"op": "ONCE", "condition": {
            "op": "GTE", "field": "ask_micros", "value": 40,
        }})
        for stage, code in (("before", 41), ("after", 42)):
            with self.subTest(stage=stage):
                proc = subprocess.run([sys.executable, "-c", self._crashing_child(),
                                       str(self.path), stage, json.dumps(recipe)],
                                      capture_output=True, timeout=10)
                self.assertEqual(proc.returncode, code, proc.stderr)
                restarted = self.open()
                receipt = restarted.receipt(strategy="rule", revision=1, slot_ms=1000)
                with closing(sqlite3.connect(self.path)) as db:
                    count = db.execute("SELECT COUNT(*) FROM rule_journal").fetchone()[0]
                self.assertEqual(self.evidence_count(), count)
                if stage == "before":
                    self.assertIsNone(receipt)
                    self.assertEqual(count, 0)
                else:
                    self.assertEqual(receipt["rule_trace"]["selected_side"], "THEN")
                    self.assertEqual(count, 1)
                self.assertEqual(self.rule_tick(1001, recipe, {"ask_micros": 40},
                                                store=restarted, grant=stage)["status"], "DISABLED")
        self.start_rules(restarted, "fresh")
        decision = self.rule_tick(1101, recipe, {"ask_micros": 42}, store=restarted, grant="fresh")
        self.assertEqual(decision["rule_trace"]["examined"][0]["decision"]["reason"], "LATCHED")

    def test_admit_and_revoke_serialize(self):
        self.grant()
        revoker = self.open()
        barrier = threading.Barrier(2)

        def revoke():
            barrier.wait(timeout=3)
            return revoker.revoke("g")

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            result = pool.submit(revoke)
            barrier.wait(timeout=3)
            status = self.tick(1001)["status"]
            self.assertTrue(result.result(timeout=5))
        self.assertIn(status, {"ADMITTED_SYNTHETIC", "GRANT_DENIED"})
        self.assertEqual(self.evidence_count(), int(status == "ADMITTED_SYNTHETIC"))
        self.assertEqual(self.tick(1101)["status"], "GRANT_DENIED")

    def test_v1_migration_preserves_receipt_without_restoring_grants(self):
        self.grant()
        self.assertEqual(self.tick(1001)["status"], "ADMITTED_SYNTHETIC")
        # v1 and v3 have identical control, grants, schedules and evidence tables.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE selection")
            db.execute("DROP TABLE rule_checkpoint")
            db.execute("DROP TABLE rule_journal")
            db.execute("PRAGMA user_version=1")
        migrated = self.open()
        self.assertEqual(self.tick(1100, store=migrated)["status"], "DISABLED")
        self.assertEqual(migrated.receipt(strategy="a", revision=1, slot_ms=1000)["sample"],
                         "sample")
        migrated.set_enabled(True)
        self.assertEqual(self.tick(1100, store=migrated)["status"], "REVISION_NOT_SELECTED")
        migrated.select("a", 1)
        self.assertEqual(self.tick(1100, store=migrated)["status"], "GRANT_DENIED")
        with self.assertRaisesRegex(ScheduleError, "already used"):
            migrated.grant("g", strategy="a", revision=1, expires_ms=1250)
        self.assertEqual(self.evidence_count(), 1)

    def configure_rules(self, node):
        recipe = {"version": 1, "market": "market", "branches": [{
            "id": "p", "condition": {"version": 1, "condition": node},
            "action": "buy", "quantity": 1, "expires_after_s": 1,
        }]}
        self.store.configure(Schedule("rule", 1, "market", content_sha256(recipe), 1000, 1300, 100, 25))
        self.start_rules(self.store, "rule-grant")
        return recipe

    def start_rules(self, store, grant):
        store.set_enabled(True)
        store.select("rule", 1)
        store.grant(grant, strategy="rule", revision=1, expires_ms=1300)

    def rule_tick(self, at, recipe, quotes, *, store=None, grant="rule-grant"):
        return (store or self.store).admit(
            strategy="rule", revision=1, grant_id=grant, at_ms=at,
            frame=SyntheticFrame("market", at, "sample"), recipe=recipe, quotes=quotes)

    def test_terminal_report_stable_pages_scope_restart_and_no_mutation(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        first = self.rule_tick(1001, recipe, {"ask_micros": 40})
        self.assertEqual(self.rule_tick(1001, recipe, {"ask_micros": 40}), first)
        self.rule_tick(1101, recipe, {"ask_micros": 41})
        page = self.store.report_page(strategy="rule", revision=1, limit=1)
        self.assertEqual(page["through_ms"], 1100)
        self.assertEqual(page["next_after_ms"], 1000)
        self.assertEqual(page["items"][0]["synthetic_inputs"], {"ask_micros": 40})
        self.assertEqual(page["items"][0]["rule_trace"], first["rule_trace"])
        self.assertFalse(page["executable"])
        self.rule_tick(1201, recipe, {"ask_micros": 42})
        self.store.set_enabled(False)
        reopened = self.open()
        tail = reopened.report_page(strategy="rule", revision=1, limit=1,
                                    after_ms=page["next_after_ms"], through_ms=page["through_ms"])
        self.assertEqual([x["slot_ms"] for x in tail["items"]], [1100])
        self.assertIsNone(tail["next_after_ms"])
        self.assertEqual(reopened.report_page(strategy="rule", revision=1, limit=1,
                                              after_ms=1000, through_ms=1100), tail)
        self.assertEqual([x["slot_ms"] for x in reopened.report_page(
            strategy="rule", revision=1)["items"]], [1000, 1100, 1200])
        self.assertEqual(self.open(account="other").report_page(
            strategy="rule", revision=1)["items"], [])
        self.assertEqual(reopened.report_page(strategy="a", revision=1)["items"], [])
        self.assertEqual(reopened.report_page(strategy="rule", revision=2)["items"], [])
        self.assertEqual(self.evidence_count(), 3)
        self.assertEqual(self.rule_tick(1202, recipe, {"ask_micros": 42},
                                       store=reopened)["status"], "DISABLED")
        with self.assertRaises(ScheduleError):
            reopened.report_page(strategy="rule", revision=1, after_ms=1000)
        with self.assertRaises(ScheduleError):
            reopened.report_page(strategy="rule", revision=1, limit=True)
        with self.assertRaises(ScheduleError):
            reopened.report_page(strategy="rule", revision=1, through_ms=2000)

    def test_shared_fixture_identity_conflict_and_v4_migration(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        self.assertEqual(self.rule_tick(1001, recipe, {"ask_micros": 40})["status"],
                         "ADMITTED_SYNTHETIC")
        self.store.configure(Schedule("second", 1, "market", content_sha256(recipe),
                                      1000, 1300, 100, 25))
        self.store.select("second", 1)
        self.store.grant("second-grant", strategy="second", revision=1, expires_ms=1300)
        def second(store, quote, sample="sample", grant="second-grant", at=1001):
            return store.admit(strategy="second", revision=1, grant_id=grant,
                               at_ms=at, frame=SyntheticFrame("market", at, sample),
                               recipe=recipe, quotes={"ask_micros": quote})
        self.assertEqual(second(self.store, 41)["status"], "SHARED_OBSERVATION_CONFLICT")
        self.assertEqual(second(self.store, 40, "different")["status"],
                         "SHARED_OBSERVATION_CONFLICT")
        self.assertEqual(self.evidence_count(), 1)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("DROP INDEX evidence_scope_observed")
            db.execute("PRAGMA user_version=4")
            db.commit()
        restarted = self.open()
        self.assertEqual(second(restarted, 40)["status"], "DISABLED")
        restarted.set_enabled(True)
        restarted.select("second", 1)
        restarted.grant("fresh-second", strategy="second", revision=1, expires_ms=1300)
        self.assertEqual(second(restarted, 41, grant="fresh-second")["status"],
                         "SHARED_OBSERVATION_CONFLICT")
        self.assertEqual(second(restarted, 40, grant="fresh-second")["status"],
                         "ADMITTED_SYNTHETIC")
        self.assertEqual(self.evidence_count(), 2)
        self.assertIsNotNone(restarted.receipt(strategy="rule", revision=1, slot_ms=1000))
        self.assertIsNotNone(restarted.receipt(strategy="second", revision=1, slot_ms=1000))
        other = self.open(account="other")
        other.configure(Schedule("second", 1, "market", content_sha256(recipe),
                                 1000, 1300, 100, 25))
        other.set_enabled(True)
        other.select("second", 1)
        other.grant("other", strategy="second", revision=1, expires_ms=1300)
        self.assertEqual(second(other, 51, grant="other")["status"], "ADMITTED_SYNTHETIC")
        self.assertEqual(self.evidence_count(), 3)

    def test_fixture_capacity_atomic_scope_attribution_and_restart(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        quotes = {"ask_micros": 40, "ask_qty": 10, "bid_qty": 7}
        self.rule_tick(1001, recipe, quotes)
        self.store.configure(Schedule("second", 1, "market", content_sha256(recipe),
                                      1000, 1300, 100, 25))
        self.store.select("second", 1)
        self.store.grant("second-grant", strategy="second", revision=1, expires_ms=1300)
        self.store.admit(strategy="second", revision=1, grant_id="second-grant",
                         at_ms=1001, frame=SyntheticFrame("market", 1001, "sample"),
                         recipe=recipe, quotes=quotes)
        grants = {"rule": "rule-grant", "second": "second-grant"}
        def record(strategy, units, field="ask_qty", at=1001, store=None):
            return (store or self.store).record_fixture_allocation(
                strategy=strategy, revision=1, grant_id=grants[strategy], slot_ms=1000,
                at_ms=at, field=field, units=units)
        barrier = threading.Barrier(2)
        def run(strategy):
            barrier.wait(timeout=3)
            return strategy, record(strategy, 6)
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = dict(pool.map(run, grants))
        statuses = {k: v["status"] for k, v in results.items()}
        self.assertEqual(sorted(statuses.values()), ["FIXTURE_CAPACITY_EXHAUSTED",
                                                    "RECORDED_FIXTURE_ALLOCATION"])
        winner = next(k for k in grants if statuses[k] == "RECORDED_FIXTURE_ALLOCATION")
        loser = next(k for k in grants if k != winner)
        self.assertEqual(record(winner, 6), results[winner])
        self.assertEqual(record(winner, 5)["status"], "FIXTURE_ALLOCATION_CONFLICT")
        self.assertEqual(record(loser, 4)["status"], "RECORDED_FIXTURE_ALLOCATION")
        self.assertEqual(record(loser, 7, field="bid_qty")["status"],
                         "RECORDED_FIXTURE_ALLOCATION")
        self.assertEqual(record(winner, 1, field="bid_qty")["status"], "FIXTURE_CAPACITY_EXHAUSTED")
        self.store.revoke(grants[winner])
        self.assertEqual(record(winner, 6)["status"], "GRANT_DENIED")
        restarted = self.open()
        self.assertEqual(record(loser, 4, store=restarted)["status"], "DISABLED")
        self.assertEqual(restarted.fixture_allocations(strategy=winner, revision=1,
                                                       slot_ms=1000)["items"],
                         [{"field": "ask_qty", "units": 6}])
        self.assertEqual(restarted.fixture_allocations(strategy=loser, revision=1,
                                                       slot_ms=1000)["items"],
                         [{"field": "ask_qty", "units": 4}, {"field": "bid_qty", "units": 7}])
        self.assertFalse(restarted.fixture_allocations(strategy=winner, revision=1,
                                                       slot_ms=1000)["executable"])
        self.assertEqual(self.open(account="other").fixture_allocations(
            strategy=winner, revision=1, slot_ms=1000)["items"], [])
        restarted.set_enabled(True)
        restarted.select(loser, 1)
        restarted.grant("replacement", strategy=loser, revision=1, expires_ms=1300)
        self.assertEqual(restarted.record_fixture_allocation(
            strategy=loser, revision=1, grant_id="replacement", slot_ms=1000,
            at_ms=1001, field="ask_qty", units=4)["status"], "FIXTURE_EVIDENCE_DENIED")

    def test_scheduler_evidence_is_separate_from_historical_fixture_accounting(self):
        # Independent historical fixture ledger, never a receiver of scheduler actions.
        from simmer_master.multiprovider.attribution import AttributionLedger, Intent, Receipt
        from simmer_master.multiprovider.core import Environment, Profile
        from simmer_master.multiprovider.ledger import Account

        ledger_path = self.path.with_name("historical.sqlite")
        account = Account(Profile("local", Environment.FIXTURE), "test", "p", "TST")
        ledger = AttributionLedger(ledger_path)
        ledger.open(account, scale=0, units=100)
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        quotes = {"ask_micros": 40, "ask_qty": 10}
        self.rule_tick(1001, recipe, quotes)
        self.store.configure(Schedule("second", 1, "market", content_sha256(recipe),
                                      1000, 1300, 100, 25))
        self.store.select("second", 1)
        self.store.grant("second-grant", strategy="second", revision=1, expires_ms=1300)
        self.store.admit(strategy="second", revision=1, grant_id="second-grant",
                         at_ms=1001, frame=SyntheticFrame("market", 1001, "sample"),
                         recipe=recipe, quotes=quotes)
        for strategy, grant, units in (("rule", "rule-grant", 6), ("second", "second-grant", 4)):
            self.assertEqual(self.store.record_fixture_allocation(
                strategy=strategy, revision=1, grant_id=grant, slot_ms=1000,
                at_ms=1001, field="ask_qty", units=units)["status"],
                "RECORDED_FIXTURE_ALLOCATION")
            self.assertEqual(ledger.shares(account, strategy, "pos"), 0)
        self.assertEqual(ledger.balance(account).total, 100)
        self.assertEqual(ledger.balance(account).held, 0)

        # The following records are explicit test inputs unrelated to rule evaluation;
        # no transport, automatic conversion, live/PAPER order, or monetary movement.
        for strategy, amount in (("rule", 6), ("second", 4)):
            label = "historical-" + strategy
            ledger.submit(account, label, Intent(strategy, "pos", "market", "yes",
                                                "BUY", amount), not_before=5)
            receipt = Receipt(account, label, label + "-ref", label + "-fill", amount, 10)
            for _ in range(2):
                self.assertEqual(ledger.reconcile(account, label, receipt,
                                                 complete=True, fresh_since=8), "CONFIRMED")
        ledger = AttributionLedger(ledger_path)
        self.assertEqual(ledger.shares(account, "rule", "pos"), 6)
        self.assertEqual(ledger.shares(account, "second", "pos"), 4)
        ledger.submit(account, "historical-close", Intent("rule", "pos", "market", "yes",
                                                        "SELL", 6), not_before=11)
        close = Receipt(account, "historical-close", "close-ref", "close-fill", 6, 12)
        for _ in range(2):
            self.assertEqual(ledger.reconcile(account, "historical-close", close,
                                             complete=True, fresh_since=11), "CONFIRMED")
        self.assertEqual(ledger.shares(account, "rule", "pos"), 0)
        self.assertEqual(ledger.shares(account, "second", "pos"), 4)
        # Reopening both stores cannot cause a second historical mutation or enable a job.
        ledger = AttributionLedger(ledger_path)
        restored = self.open()
        self.assertFalse(restored.receipt(strategy="rule", revision=1,
                                          slot_ms=1000)["executable"])
        self.assertEqual(restored.fixture_allocations(strategy="rule", revision=1,
                                                       slot_ms=1000)["items"],
                         [{"field": "ask_qty", "units": 6}])
        self.assertEqual(ledger.shares(account, "rule", "pos"), 0)
        self.assertEqual(ledger.shares(account, "second", "pos"), 4)
        self.assertEqual(ledger.balance(account).total, 100)
        self.assertEqual(ledger.balance(account).held, 0)

    def test_canonical_journal_tamper_cannot_inflate_fixture_capacity_or_report(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        quotes = {"ask_micros": 40, "ask_qty": 10}
        self.rule_tick(1001, recipe, quotes)
        key = dict(strategy="rule", revision=1, slot_ms=1000)
        def record(units):
            return self.store.record_fixture_allocation(
                **key, grant_id="rule-grant", at_ms=1001, field="ask_qty", units=units)
        self.assertEqual(record(11)["status"], "FIXTURE_CAPACITY_EXHAUSTED")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE rule_journal SET inputs=?",
                       (json.dumps(quotes | {"ask_qty":11}, sort_keys=True, separators=(",",":")),))
        self.assertEqual(record(11)["status"], "FIXTURE_EVIDENCE_DENIED")
        self.assertEqual(self.store.fixture_allocations(**key)["items"], [])
        receipt = self.store.receipt(**key)
        report = self.store.report_page(strategy="rule", revision=1)["items"][0]
        self.assertEqual(receipt["evidence_integrity"], "INCONSISTENT")
        self.assertEqual(report["evidence_integrity"], "INCONSISTENT")
        self.assertNotIn("rule_trace", receipt)
        self.assertNotIn("synthetic_inputs", report)
        self.assertNotIn("rule_trace", report)

    def test_trace_tamper_blocks_replay_and_readback(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        quotes = {"ask_micros": 40, "ask_qty": 10}
        first = self.rule_tick(1001, recipe, quotes)
        self.assertEqual(first["rule_trace"]["selected_side"], "THEN")
        with closing(sqlite3.connect(self.path)) as db, db:
            trace = json.loads(db.execute("SELECT trace FROM rule_journal").fetchone()[0])
            trace["selected_side"] = "ELSE"
            db.execute("UPDATE rule_journal SET trace=?", (json.dumps(trace, sort_keys=True,
                                                                     separators=(",",":")),))
        self.assertEqual(self.rule_tick(1001, recipe, quotes)["status"], "SLOT_ALREADY_RECORDED")
        receipt = self.store.receipt(strategy="rule", revision=1, slot_ms=1000)
        self.assertEqual(receipt["evidence_integrity"], "INCONSISTENT")
        self.assertNotIn("rule_trace", receipt)
        self.assertNotIn("rule_trace", self.store.report_page(
            strategy="rule", revision=1)["items"][0])

    def test_migration_v8_does_not_invent_full_proof_binding(self):
        recipe = self.configure_rules({"op": "ONCE", "condition": {
            "op": "GTE", "field": "ask_micros", "value": 40}})
        quotes = {"ask_micros": 40, "ask_qty": 10}
        self.rule_tick(1001, recipe, quotes)
        key = dict(strategy="rule", revision=1, slot_ms=1000)
        self.assertEqual(self.store.record_fixture_allocation(
            **key, grant_id="rule-grant", at_ms=1001, field="ask_qty", units=3)["status"],
            "RECORDED_FIXTURE_ALLOCATION")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("ALTER TABLE source_validity DROP COLUMN proof_binding")
            db.execute("PRAGMA user_version=8")
        restored = self.open()
        self.assertEqual(restored.receipt(**key)["evidence_integrity"],
                         "UNKNOWN_LEGACY_OR_MISSING")
        self.assertEqual(restored.receipt(**key)["source_validity"]["status"],
                         "EXPLICIT_NO_SOURCE_BOUND")
        self.assertEqual(restored.fixture_allocations(**key)["items"], [{"field":"ask_qty","units":3}])
        self.assertEqual(restored.record_fixture_allocation(
            **key, grant_id="rule-grant", at_ms=1001, field="ask_qty", units=3)["status"],
            "DISABLED")
        self.start_rules(restored, "new")
        after = self.rule_tick(1101, recipe, quotes, store=restored, grant="new")
        self.assertEqual(after["rule_trace"]["examined"][0]["decision"]["reason"], "LATCHED")
        self.assertEqual(restored.receipt(strategy="rule", revision=1,
                                           slot_ms=1100)["evidence_integrity"], "BOUND")

    def test_expiry_evidence_corruption_is_detected_and_reported(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        quotes = {"ask_micros": 40, "ask_qty": 10}
        self.store.admit(strategy="rule", revision=1, grant_id="rule-grant", at_ms=1001,
                         frame=SyntheticFrame("market", 1001, "sample", 1010),
                         recipe=recipe, quotes=quotes)
        key = dict(strategy="rule", revision=1, slot_ms=1000)
        self.assertEqual(self.store.receipt(**key)["source_validity"],
                         {"status": "BOUND", "valid_before_ms": 1010})
        self.assertEqual(self.store.report_page(strategy="rule", revision=1)["items"][0]["source_validity"],
                         {"status": "BOUND", "valid_before_ms": 1010})
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE source_validity SET valid_before_ms=NULL")
        self.assertEqual(self.store.record_fixture_allocation(
            **key, grant_id="rule-grant", at_ms=1010, field="ask_qty", units=1)["status"],
            "FIXTURE_EVIDENCE_DENIED")
        self.assertEqual(self.store.fixture_allocations(**key)["items"], [])
        self.assertEqual(self.store.receipt(**key)["source_validity"], {"status": "INCONSISTENT"})
        self.assertEqual(self.store.report_page(strategy="rule", revision=1)["items"][0]["source_validity"],
                         {"status": "INCONSISTENT"})

    def test_v7_source_expiry_is_not_retroactively_attested(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        quotes = {"ask_micros": 40, "ask_qty": 10}
        self.store.admit(strategy="rule", revision=1, grant_id="rule-grant", at_ms=1001,
                         frame=SyntheticFrame("market", 1001, "sample", 1010),
                         recipe=recipe, quotes=quotes)
        key = dict(strategy="rule", revision=1, slot_ms=1000)
        self.assertEqual(self.store.record_fixture_allocation(
            **key, grant_id="rule-grant", at_ms=1001, field="ask_qty", units=3)["status"],
            "RECORDED_FIXTURE_ALLOCATION")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("ALTER TABLE source_validity DROP COLUMN proof_binding")
            db.execute("ALTER TABLE source_validity DROP COLUMN binding")
            db.execute("PRAGMA user_version=7")
        restored = self.open()
        self.assertEqual(restored.receipt(**key)["source_validity"],
                         {"status": "UNKNOWN_LEGACY_OR_MISSING"})
        self.assertEqual(restored.fixture_allocations(**key)["items"], [{"field": "ask_qty", "units": 3}])
        self.assertEqual(restored.record_fixture_allocation(
            **key, grant_id="rule-grant", at_ms=1001, field="ask_qty", units=3)["status"],
            "DISABLED")
        self.start_rules(restored, "new")
        after = restored.admit(strategy="rule", revision=1, grant_id="new", at_ms=1101,
                               frame=SyntheticFrame("market", 1101, "new", 1110),
                               recipe=recipe, quotes=quotes)
        self.assertEqual(after["status"], "ADMITTED_SYNTHETIC")
        self.assertEqual(restored.receipt(strategy="rule", revision=1, slot_ms=1100)["source_validity"],
                         {"status": "BOUND", "valid_before_ms": 1110})

    def test_source_validity_is_shared_and_v6_migration_does_not_invent_it(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        quotes = {"ask_micros": 40, "ask_qty": 10}
        for strategy in ("second", "third"):
            self.store.configure(Schedule(strategy, 1, "market", content_sha256(recipe),
                                          1000, 1300, 100, 25))
            self.store.select(strategy, 1)
            self.store.grant(strategy + "-g", strategy=strategy, revision=1, expires_ms=1300)

        def admit(store, name, grant, at, expiry):
            return store.admit(strategy=name, revision=1, grant_id=grant, at_ms=at,
                               frame=SyntheticFrame("market", at, "sample", expiry),
                               recipe=recipe, quotes=quotes)

        first = admit(self.store, "rule", "rule-grant", 1001, 1010)
        self.assertEqual(first["status"], "ADMITTED_SYNTHETIC")
        self.assertEqual(admit(self.store, "rule", "rule-grant", 1001, 1011)["status"],
                         "SLOT_ALREADY_RECORDED")
        self.assertEqual(admit(self.store, "second", "second-g", 1001, None)["status"],
                         "SHARED_OBSERVATION_CONFLICT")
        self.assertEqual(admit(self.store, "second", "second-g", 1001, 1010)["status"],
                         "ADMITTED_SYNTHETIC")
        # Emulate a pre-v7 database containing historical evidence but no expiry record.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE source_validity")
            db.execute("PRAGMA user_version=6")
        restored = self.open()
        self.assertEqual(restored.receipt(strategy="rule", revision=1, slot_ms=1000)["source_validity"],
                         {"status": "UNKNOWN_LEGACY_OR_MISSING"})
        self.assertEqual(admit(restored, "third", "third-g", 1001, 1010)["status"], "DISABLED")
        restored.set_enabled(True)
        restored.select("third", 1)
        restored.grant("next-third", strategy="third", revision=1, expires_ms=1300)
        self.assertEqual(admit(restored, "third", "next-third", 1001, 1010)["status"],
                         "SHARED_OBSERVATION_CONFLICT")
        self.assertEqual(admit(restored, "third", "next-third", 1101, 1110)["status"],
                         "ADMITTED_SYNTHETIC")
        self.assertEqual(restored.record_fixture_allocation(
            strategy="third", revision=1, grant_id="next-third", slot_ms=1100,
            at_ms=1110, field="ask_qty", units=1)["status"], "FIXTURE_EVIDENCE_STALE")

    def test_fixture_allocation_denies_missing_quantity_and_expired_receipt(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        self.rule_tick(1001, recipe, {"ask_micros": 40})
        def record(at, field, units):
            return self.store.record_fixture_allocation(
                strategy="rule", revision=1, grant_id="rule-grant", slot_ms=1000,
                at_ms=at, field=field, units=units)
        self.assertEqual(record(1001, "ask_qty", 1)["status"], "FIXTURE_CAPACITY_UNKNOWN")
        self.assertEqual(record(1027, "ask_qty", 1)["status"], "FIXTURE_EVIDENCE_STALE")
        with self.assertRaises(ScheduleError):
            record(1027, "money", 1)
        with self.assertRaises(ScheduleError):
            record(1027, "bid_qty", True)
        self.assertEqual(self.store.fixture_allocations(strategy="rule", revision=1,
                                                        slot_ms=1000)["items"], [])

    def test_journal_rebuild_after_reopen_keeps_once_and_commits_trace(self):
        recipe = self.configure_rules({"op": "ONCE", "condition": {
            "op": "GTE", "field": "ask_micros", "value": 40,
        }})
        first = self.rule_tick(1001, recipe, {"ask_micros": 40})
        self.assertEqual(first["rule_trace"]["selected_side"], "THEN")
        self.assertEqual(self.rule_tick(1001, recipe, {"ask_micros": 40}), first)
        self.assertEqual(self.rule_tick(1001, recipe, {"ask_micros": 41})["status"],
                         "SLOT_ALREADY_RECORDED")
        self.assertEqual(self.rule_tick(1001, recipe | {"branches": [
            recipe["branches"][0] | {"quantity": 2}]}, {"ask_micros": 40})["status"], "RECIPE_MISMATCH")
        restarted = self.open()
        self.assertEqual(restarted.receipt(strategy="rule", revision=1, slot_ms=1000)["rule_trace"],
                         first["rule_trace"])
        self.assertIsNone(self.open(account="other").receipt(strategy="rule", revision=1, slot_ms=1000))
        self.assertEqual(self.rule_tick(1101, recipe, {"ask_micros": 42}, store=restarted)["status"],
                         "DISABLED")
        self.start_rules(restarted, "fresh")
        denial = self.rule_tick(1101, None, None, store=restarted, grant="fresh")
        self.assertEqual(denial["status"], "RULE_INPUT_REQUIRED")
        second = self.rule_tick(1101, recipe, {"ask_micros": 42}, store=restarted, grant="fresh")
        self.assertFalse(second["executable"])
        self.assertIsNone(second["rule_trace"]["selected_side"])
        self.assertEqual(second["rule_trace"]["examined"][0]["decision"]["reason"], "LATCHED")
        self.assertEqual(self.evidence_count(), 2)

    def test_missing_slot_breaks_cross_continuity(self):
        recipe = self.configure_rules({
            "op": "CROSS_ABOVE", "field": "ask_micros", "value": 40, "max_gap_s": 10,
        })
        result = self.rule_tick(1001, recipe, {"ask_micros": 30})
        self.assertEqual(result["status"], "ADMITTED_SYNTHETIC")
        result = self.rule_tick(1201, recipe, {"ask_micros": 50})
        self.assertEqual(result["status"], "ADMITTED_SYNTHETIC")
        self.assertEqual(result["rule_trace"]["examined"][0]["decision"]["reason"],
                         "NO_CONTIGUOUS_PREDECESSOR")
        self.assertIsNone(result["rule_trace"]["selected_side"])

    def test_plain_history_cannot_be_reinterpreted_as_rule_history(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        self.assertEqual(self.rule_tick(1001, None, None)["status"], "ADMITTED_SYNTHETIC")
        self.assertEqual(self.rule_tick(1101, recipe, {"ask_micros": 50})["status"],
                         "RULE_HISTORY_DENIED")
        self.assertEqual(self.evidence_count(), 1)

    def _v3_database(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE rule_checkpoint")
            db.execute("PRAGMA user_version=3")

    def test_legacy_journal_bound_is_fail_closed(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        for at in (1001, 1101):
            self.assertEqual(self.rule_tick(at, recipe, {"ask_micros": 40})["status"],
                             "ADMITTED_SYNTHETIC")
        self._v3_database()
        restored = self.open()
        self.start_rules(restored, "fresh")
        with patch("simmer_master.strategy_scheduler._LEGACY_JOURNAL_ROWS", 1):
            result = self.rule_tick(1201, recipe, {"ask_micros": 40}, store=restored, grant="fresh")
        self.assertEqual(result["status"], "RULE_HISTORY_DENIED")
        self.assertEqual(self.evidence_count(), 2)
        self.assertIsNone(self.store.receipt(strategy="rule", revision=1, slot_ms=1200))

    def test_v3_migration_replays_once_and_preserves_once_consumption(self):
        recipe = self.configure_rules({"op": "ONCE", "condition": {
            "op": "GTE", "field": "ask_micros", "value": 40}})
        original = self.rule_tick(1001, recipe, {"ask_micros": 40})
        self.assertEqual(original["rule_trace"]["selected_side"], "THEN")
        self._v3_database()
        restored = self.open()
        self.assertEqual(self.rule_tick(1101, recipe, {"ask_micros": 40})["status"], "DISABLED")
        self.start_rules(restored, "fresh")
        after = self.rule_tick(1101, recipe, {"ask_micros": 40}, store=restored, grant="fresh")
        self.assertEqual(after["rule_trace"]["examined"][0]["decision"]["reason"], "LATCHED")
        with closing(sqlite3.connect(self.path)) as db:
            self.assertIsNotNone(db.execute("SELECT state FROM rule_checkpoint").fetchone()[0])
        self.assertEqual(self.evidence_count(), 2)

    def test_incremental_journal_more_than_512_entries_without_replay(self):
        node = {"op": "ONCE", "condition": {"op": "GTE", "field": "ask_micros", "value": 40}}
        recipe = {"version": 1, "market": "market", "branches": [{
            "id": "p", "condition": {"version": 1, "condition": node},
            "action": "buy", "quantity": 1, "expires_after_s": 1}]}
        self.store.configure(Schedule("rule", 1, "market", content_sha256(recipe), 1000, 1700, 1, 0))
        self.store.set_enabled(True)
        self.store.select("rule", 1)
        self.store.grant("rule-grant", strategy="rule", revision=1, expires_ms=1700)
        from simmer_master.replay.strategy_rules import OfflineRuleStream
        original = OfflineRuleStream.advance
        calls = []

        def advance(stream, *args, **kwargs):
            calls.append(1)
            return original(stream, *args, **kwargs)

        with patch.object(OfflineRuleStream, "advance", new=advance):
            for at in range(1000, 1520):
                result = self.rule_tick(at, recipe, {"ask_micros": 40})
                self.assertEqual(result["status"], "ADMITTED_SYNTHETIC")
                self.assertEqual(result["rule_trace"]["selected_side"], "THEN" if at == 1000 else None)
            restarted = self.open()
            restarted.set_enabled(True)
            restarted.select("rule", 1)
            restarted.grant("fresh", strategy="rule", revision=1, expires_ms=1700)
            result = self.rule_tick(1520, recipe, {"ask_micros": 40}, store=restarted, grant="fresh")
            self.assertEqual(result["rule_trace"]["examined"][0]["decision"]["reason"], "LATCHED")
        self.assertEqual(len(calls), 521)
        self.assertEqual(self.evidence_count(), 521)
        self.assertIsNotNone(self.store.receipt(strategy="rule", revision=1, slot_ms=1000))

    def test_missing_checkpoint_cannot_reset_once(self):
        recipe = self.configure_rules({"op": "ONCE", "condition": {
            "op": "GTE", "field": "ask_micros", "value": 40}})
        self.assertEqual(self.rule_tick(1001, recipe, {"ask_micros": 40})["status"],
                         "ADMITTED_SYNTHETIC")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM rule_checkpoint")
        self.assertEqual(self.rule_tick(1101, recipe, {"ask_micros": 40})["status"],
                         "RULE_HISTORY_DENIED")
        self.assertEqual(self.evidence_count(), 1)

    def test_v2_migration_preserves_receipt_and_fences_old_instance(self):
        self.grant()
        self.assertEqual(self.tick(1001)["status"], "ADMITTED_SYNTHETIC")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DROP TABLE rule_checkpoint")
            db.execute("DROP TABLE rule_journal")
            db.execute("PRAGMA user_version=2")
        migrated = self.open()
        self.assertEqual(self.tick(1100)["status"], "DISABLED")
        self.assertEqual(migrated.receipt(strategy="a", revision=1, slot_ms=1000)["sample"],
                         "sample")
        migrated.set_enabled(True)
        migrated.select("a", 1)
        self.assertEqual(self.tick(1100, store=migrated)["status"], "GRANT_DENIED")

    def test_inconsistent_prior_trace_denies_new_row_without_erasing_history(self):
        recipe = self.configure_rules({"op": "GTE", "field": "ask_micros", "value": 40})
        self.assertEqual(self.rule_tick(1001, recipe, {"ask_micros": 40})["status"],
                         "ADMITTED_SYNTHETIC")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE rule_journal SET trace='{}'")
        self.assertEqual(self.rule_tick(1101, recipe, {"ask_micros": 50})["status"],
                         "RULE_HISTORY_DENIED")
        self.assertEqual(self.evidence_count(), 1)
