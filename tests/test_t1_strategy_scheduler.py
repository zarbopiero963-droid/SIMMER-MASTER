import concurrent.futures
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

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
        self.assertEqual(self.tick(1000)["status"], "GRANT_DENIED")
        self.assertEqual(self.tick(1000, store=second, grant="second")["status"], "DISABLED")
        with self.assertRaisesRegex(ScheduleError, "already used"):
            self.store.grant("g", strategy="a", revision=1, expires_ms=1250)
        self.grant(grant="fresh")
        self.assertEqual(self.tick(1000, grant="fresh")["status"], "ADMITTED_SYNTHETIC")
        self.store.set_enabled(False)
        self.store.set_enabled(True)
        self.assertEqual(self.tick(1100, grant="fresh")["status"], "GRANT_DENIED")

    def test_namespace_and_immutable_config(self):
        self.grant()
        other = self.open(account="other")
        other.set_enabled(True)
        self.assertEqual(self.tick(1000, store=other)["status"], "UNKNOWN_SCHEDULE")
        other.configure(self.job)
        self.assertEqual(self.tick(1000, store=other)["status"], "GRANT_DENIED")
        self.assertFalse(other.revoke("g"))
        self.assertEqual(self.tick(1000)["status"], "ADMITTED_SYNTHETIC")
        with self.assertRaisesRegex(ScheduleError, "revision conflict"):
            self.store.configure(Schedule("a", 1, "wrong", "b" * 64, 1000, 1300, 100, 25))
