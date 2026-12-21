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

    def test_forked_copy_is_inert_and_does_not_hold_parent_lease(self):
        with TemporaryDirectory() as path:
            script = """
import os, signal, sys, time
from test_collector_recovery import AGE, NOW, LATER, frame, stream, open_collector, RecoveryError
path = sys.argv[1]
k = stream()
with open_collector(path, max_age=AGE, initialize=True) as c:
    g = c.subscribe(k)
    c.ingest(frame(k, 2, True), generation=g, received_at=NOW)
    owner = os.getpid()
    if os.fork() != 0:
        time.sleep(20)
        os._exit(15)
    for operation in (lambda: c.subscribe(k), lambda: c.epoch(k),
                      lambda: c.read(k, now=NOW),
                      lambda: c.ingest(frame(k, 3), generation=g, received_at=NOW),
                      lambda: c.disconnect(k, generation=g),
                      lambda: c.unsubscribe(k, generation=g),
                      lambda: c.rotate(k, generation=g, now=NOW)):
        try:
            operation()
        except RecoveryError as exc:
            assert "process" in str(exc)
        else:
            raise AssertionError("inherited collector was usable")
    try:
        with open_collector(path, max_age=AGE):
            raise AssertionError("parent lease lost")
    except RecoveryError as exc:
        assert "already active" in str(exc)
    if os.fork() == 0:
        try:
            c.read(k, now=NOW)
        except RecoveryError:
            os._exit(0)
        os._exit(4)
    assert os.wait()[1] == 0
    os.kill(owner, signal.SIGKILL)
    for _ in range(100):
        try:
            with open_collector(path, max_age=AGE) as new:
                new.subscribe(k)
                assert not new.read(k, now=LATER).values
                print("success", flush=True)
                os._exit(0)
        except RecoveryError as exc:
            if "already active" not in str(exc):
                raise
            time.sleep(.01)
    raise AssertionError("inherited lease leaked after parent death")
"""
            proc = subprocess.Popen([sys.executable, "-c", script, path],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                    start_new_session=True,
                                    env={**os.environ, "PYTHONPATH":
                                         f"{Path('tests').resolve()}:{os.environ.get('PYTHONPATH', '')}"})
            try:
                stdout, stderr = proc.communicate(timeout=6)
                self.assertEqual(proc.returncode, -9, stderr)
                self.assertEqual(stdout.strip(), "success", stderr)
            finally:
                if proc.poll() is None:
                    import signal
                    os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=3)

    def test_gap_diagnosis_is_distinct_from_view_freshness_and_scope(self):
        from simmer_master.events.collector import Transport
        from simmer_master.multiprovider.core import Environment

        k = stream()
        peers = [stream(env=Environment.DEMO), stream(transport=Transport.POLL)]
        with TemporaryDirectory() as path:
            with open_collector(path, max_age=AGE, initialize=True) as c:
                g = c.subscribe(k)
                c.ingest(frame(k, 2, True), generation=g, received_at=NOW)
                self.assertEqual(c.ingest(frame(k, 4), generation=g, received_at=NOW), "gap")
                self.assertEqual(c.read(k, now=NOW).continuity, "gap_observed")
                for peer in peers:
                    c.subscribe(peer)
                    self.assertEqual(c.read(peer, now=NOW).continuity, "no_gap_observed")
            with open_collector(path, max_age=AGE) as c:
                g = c.subscribe(k)
                self.assertEqual(c.read(k, now=NOW).continuity, "gap_observed")
                c.ingest(frame(k, 5, True), generation=g, received_at=NOW)
                self.assertEqual(c.read(k, now=NOW).status, "fresh")
                self.assertEqual(c.read(k, now=NOW).continuity, "gap_observed")
                h = c.rotate(k, generation=g, now=NOW)
                c.ingest(frame(k, 0, True), generation=h, received_at=NOW)
                self.assertEqual(c.read(k, now=NOW).continuity, "gap_observed")
                for peer in peers:
                    c.subscribe(peer)
                    self.assertEqual(c.read(peer, now=NOW).continuity, "unknown")

    def test_bad_checkpoint_invariants_and_missing_directory(self):
        import sqlite3
        with TemporaryDirectory() as path:
            with self.assertRaises(RecoveryError):
                with open_collector(Path(path) / "missing", max_age=AGE):
                    self.fail("opened missing directory")
            with open_collector(path, max_age=AGE, initialize=True) as c:
                c.subscribe(stream())
            with sqlite3.connect(Path(path) / "collector.sqlite3") as db:
                db.execute("UPDATE fences SET seq=2, high=NULL")
            with self.assertRaises(RecoveryError):
                with open_collector(path, max_age=AGE):
                    self.fail("opened impossible checkpoint")
