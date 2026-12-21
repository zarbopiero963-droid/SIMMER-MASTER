from datetime import timedelta
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from concurrent.futures import ThreadPoolExecutor
import unittest

from simmer_master.events.collector_recovery import RecoveryError, open_collector
from test_market_collector import NOW, frame, stream


AGE = timedelta(seconds=5)
LATER = NOW + timedelta(seconds=1)


class RecoveryTest(unittest.TestCase):
    def test_restart_requires_new_snapshot_and_never_restores_values(self):
        k = stream()
        with TemporaryDirectory() as path:
            with open_collector(path, max_age=AGE, initialize=True) as c:
                g = c.subscribe(k)
                self.assertEqual(c.ingest(frame(k, 2, True), generation=g, received_at=NOW), "accepted")
                self.assertTrue(c.read(k, now=NOW).values)
                self.assertEqual(c.ingest(frame(k, 4), generation=g, received_at=NOW), "gap")
            with open_collector(path, max_age=AGE) as c:
                new = c.subscribe(k)
                self.assertEqual(c.epoch(k), 1)
                self.assertFalse(c.read(k, now=LATER).values)
                self.assertEqual(c.ingest(frame(k, 4, True), generation=new, received_at=LATER),
                                 "replayed_checkpoint")
                self.assertEqual(c.ingest(frame(k, 5), generation=new, received_at=LATER),
                                 "awaiting_recovery_snapshot")
                self.assertEqual(c.ingest(frame(k, 5, True, source_at=LATER), generation=new,
                                          received_at=LATER), "accepted")
                self.assertTrue(c.read(k, now=LATER).values)
                self.assertEqual(c.ingest(frame(k, 6), generation=g, received_at=LATER),
                                 "wrong_subscription")

    def test_rotation_and_concurrent_duplicate(self):
        k = stream()
        with TemporaryDirectory() as path, open_collector(path, max_age=AGE, initialize=True) as c:
            g = c.subscribe(k)
            c.ingest(frame(k, 99, True), generation=g, received_at=NOW)
            self.assertTrue(c.disconnect(k, generation=g))
            h = c.subscribe(k)
            self.assertIsNot(g, h)
            self.assertFalse(c.disconnect(k, generation=g))
            self.assertFalse(c.read(k, now=LATER).values)
            h2 = c.rotate(k, generation=h, now=LATER)
            self.assertEqual(c.epoch(k), 2)
            fresh = frame(k, 0, True, source_at=LATER)
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(lambda _: c.ingest(fresh, generation=h2, received_at=LATER),
                                        range(8)))
            self.assertCountEqual(results, ["accepted", *(["duplicate"] * 7)])

    def test_exclusive_process_and_sigkill(self):
        k = stream()
        with TemporaryDirectory() as path:
            process = subprocess.Popen([sys.executable, "-c", """
from test_collector_recovery import AGE, NOW, frame, stream, open_collector
import sys, time
with open_collector(sys.argv[1], max_age=AGE, initialize=True) as c:
    k = stream()
    g = c.subscribe(k)
    c.ingest(frame(k, 10, True), generation=g, received_at=NOW)
    print("ready", flush=True)
    time.sleep(20)
""", path], stdout=subprocess.PIPE, text=True,
                env={**os.environ, "PYTHONPATH": f"{Path('tests').resolve()}:{os.environ.get('PYTHONPATH', '')}"})
            try:
                self.assertEqual(process.stdout.readline().strip(), "ready")
                with self.assertRaisesRegex(RecoveryError, "already active"):
                    with open_collector(path, max_age=AGE):
                        self.fail("second writer opened")
            finally:
                process.kill()
                process.wait(timeout=3)
                process.stdout.close()
            with open_collector(path, max_age=AGE) as c:
                g = c.subscribe(k)
                self.assertFalse(c.read(k, now=LATER).values)
                self.assertEqual(c.ingest(frame(k, 10, True), generation=g, received_at=LATER),
                                 "replayed_checkpoint")

    def test_clock_fence_across_restart_and_profile_isolation(self):
        k, other = stream(), stream("two")
        with TemporaryDirectory() as path:
            with open_collector(path, max_age=AGE, initialize=True) as c:
                g = c.subscribe(k)
                c.ingest(frame(k, 2, True), generation=g, received_at=NOW)
                self.assertEqual(c.read(k, now=NOW + AGE).status, "stale")
            with open_collector(path, max_age=AGE) as c:
                g, h = c.subscribe(k), c.subscribe(other)
                self.assertNotEqual(c.ingest(frame(k, 3, True), generation=g, received_at=LATER),
                                    "accepted")
                self.assertFalse(c.read(k, now=NOW + AGE).values)
                self.assertEqual(c.ingest(frame(other, 3, True), generation=h, received_at=NOW),
                                 "accepted")

    def test_no_implicit_creation_and_corrupt_file(self):
        with TemporaryDirectory() as path:
            with self.assertRaises(RecoveryError):
                with open_collector(path, max_age=AGE):
                    self.fail("missing DB opened")
            with open_collector(path, max_age=AGE, initialize=True):
                pass
            (Path(path) / "collector.sqlite3").write_bytes(b"bad")
            with self.assertRaises(RecoveryError):
                with open_collector(path, max_age=AGE):
                    self.fail("corrupt DB opened")
            with self.assertRaises(RecoveryError):
                with open_collector(path, max_age=AGE, initialize=True):
                    self.fail("overwrote corrupt file")

    def test_failed_commit_blocks_read_and_live_lease_cannot_be_recreated(self):
        k = stream()
        with TemporaryDirectory() as path:
            with open_collector(path, max_age=AGE, initialize=True) as c:
                g = c.subscribe(k)
                c.ingest(frame(k, 2, True), generation=g, received_at=NOW)
                c._db.execute("CREATE TRIGGER broken BEFORE UPDATE ON fences "
                              "BEGIN SELECT RAISE(ABORT, 'fixture failure'); END")
                with self.assertRaisesRegex(RecoveryError, "commit failed"):
                    c.ingest(frame(k, 3), generation=g, received_at=NOW)
                with self.assertRaises(RecoveryError):
                    c.read(k, now=NOW)
            (Path(path) / "collector.lock").unlink()
            with self.assertRaisesRegex(RecoveryError, "lock unavailable"):
                with open_collector(path, max_age=AGE):
                    self.fail("recreated lock")
            with self.assertRaisesRegex(RecoveryError, "already exists"):
                with open_collector(path, max_age=AGE, initialize=True):
                    self.fail("recreated lock through initialize")
            self.assertFalse((Path(path) / "collector.lock").exists())
