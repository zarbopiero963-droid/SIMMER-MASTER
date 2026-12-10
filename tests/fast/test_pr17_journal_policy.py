import json
import sqlite3
from pathlib import Path
import tempfile
import unittest

from simmer_master.ops.replay_worker import (
    DB, MAX_RECORDS, ReplayWorker, configured_manifest, journal_capacity, manifest, schema_version,
)
from simmer_master.ops.rollback import digest, restore, snapshot


class ReplayJournalPolicyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "plan.json"
        self.data = {"version": 2, "mode": "offline_replay", "journal_max_records": 1,
                     "jobs": [{"job_id": "alpha", "interval_sec": 60,
                               "dataset_ref": "pr14-synthetic-v1"}]}

    def write(self, obj):
        self.path.write_text(json.dumps(obj), encoding="utf-8")
        return configured_manifest(self.path)

    def test_journal_capacity_is_consumed_and_remains_pinned_after_restart(self):
        plan = self.write(self.data)
        build = "a" * 64
        worker = ReplayWorker(self.root, create=True)
        worker.resume_plan(plan, build)
        self.assertEqual(worker.step_plan(plan, build, 60), "progress")
        self.assertEqual(worker.step_plan(plan, build, 61), "idle")
        other = self.write(dict(self.data, journal_max_records=2))
        worker = ReplayWorker(self.root, recover=True)
        with self.assertRaisesRegex(ValueError, "pin disagrees"):
            worker.step_plan(other, build, 120)
        with self.assertRaisesRegex(ValueError, "capacity disagrees"):
            worker.step(plan.sha256, plan.jobs, build, 120, max_records=MAX_RECORDS)
        self.assertEqual(worker.step(plan.sha256, plan.jobs, build, 120), "capacity-paused")
        with self.assertRaisesRegex(ValueError, "capacity disagrees"):
            worker.resume(plan.sha256, build, max_records=MAX_RECORDS)
        self.assertEqual(worker.status()["total"], 1)
        self.assertTrue(worker.status()["paused"])

    def test_config_strictness_and_legacy_behavior(self):
        self.write(self.data)
        with self.assertRaises(ValueError):
            manifest(self.path)
        for value in (True, 0, MAX_RECORDS + 1, 1.0, "1"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.write(dict(self.data, journal_max_records=value))
        legacy = dict(self.data, version=1)
        del legacy["journal_max_records"]
        self.assertEqual(self.write(legacy).journal_max_records, MAX_RECORDS)

    def test_v1_journal_migrates_on_resume_without_changing_legacy_capacity(self):
        plan = "1" * 64
        build = "2" * 64
        path = self.root / DB
        path.touch(mode=0o600)
        with sqlite3.connect(path) as db:
            db.executescript(f"""
                PRAGMA user_version=1;
                CREATE TABLE state(id INTEGER PRIMARY KEY, paused INTEGER, plan TEXT,
                                   build TEXT, heartbeat INTEGER, watermark INTEGER);
                INSERT INTO state VALUES(1,1,'{plan}','{build}',0,0);
                CREATE TABLE schedule(job TEXT, slot INTEGER, digest TEXT);
            """)
        worker = ReplayWorker(self.root)
        with worker.connect() as db:
            self.assertEqual((schema_version(db), journal_capacity(db)), (1, MAX_RECORDS))
        worker.resume(plan, build)
        with worker.connect() as db:
            self.assertEqual((schema_version(db), journal_capacity(db)), (2, MAX_RECORDS))

    def test_rollback_compares_and_preserves_capacity(self):
        plan = self.write(self.data)
        build = "a" * 64
        worker = ReplayWorker(self.root, create=True)
        worker.resume_plan(plan, build)
        worker.step_plan(plan, build, 60)
        worker.pause()
        backups = self.root / "backups"
        destination = self.root / "restored"
        for directory in (backups, destination):
            directory.mkdir(mode=0o700)
        source, sha = snapshot(worker, backups)
        restored = restore(worker, source, sha, destination, "b" * 64)
        restored.resume(plan.sha256, "b" * 64)
        self.assertEqual(restored.step(plan.sha256, plan.jobs, "b" * 64, 120), "capacity-paused")

        bad = self.root / "bad"
        bad.mkdir(mode=0o700)
        with sqlite3.connect(source) as db:
            db.execute("UPDATE state SET journal_max_records=2")
        with self.assertRaisesRegex(ValueError, "stale or incompatible"):
            restore(worker, source, digest(source), bad, "c" * 64)
