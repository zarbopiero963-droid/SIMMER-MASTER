"""Restoration is for inspect/reconcile planning, never mutation replay."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest

from simmer_master.storage.checkpoint import restore, snapshot
from simmer_master.storage.journal import Journal, JournalDenied

KEY = "test-intent-key-0001"
INTENT = "a" * 64
OTHER = "b" * 64


class DurableJournalFence(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.live = Journal(self.directory("active"), "local-test", create=True)
        self.op = self.live.prepare(KEY, INTENT, venue="sim")

    def directory(self, name):
        path = self.root / name
        path.mkdir(mode=0o700)
        return path

    def test_stale_backup_cannot_rearm_consumed_attempt_even_after_reopen(self):
        f, sha = snapshot(self.live, self.directory("snapshot"))
        self.assertTrue(self.live.claim_sim_attempt(self.op, INTENT))
        self.assertFalse(self.live.claim_sim_attempt(self.op, INTENT))
        dst = self.directory("inspection")
        restore(f, sha, dst, "local-test")
        inspection = Journal(dst, "local-test")
        self.assertEqual(inspection.prepare(KEY, INTENT, venue="sim"), self.op)
        self.assertEqual(inspection.operation_status(self.op)["status"], "PREPARED")
        for call in (
            lambda: inspection.claim_sim_attempt(self.op, INTENT),
            lambda: inspection.mark_ambiguous(self.op, INTENT),
            lambda: inspection.reconcile(self.op, verdict="CONFIRMED", observation_hash=OTHER),
            lambda: inspection.prepare("new-operation-key", INTENT, venue="sim"),
        ):
            with self.assertRaises(JournalDenied):
                call()
        self.assertEqual(self.live.operation_status(self.op)["status"], "AMBIGUOUS")

    def test_review_namespace_never_receives_attempts(self):
        local = self.live.prepare_review("local-review-key-01", INTENT)
        self.assertTrue(local.startswith("review_"))
        self.assertEqual(self.live.prepare_review("local-review-key-01", INTENT), local)
        self.assertEqual(self.live.operation_status(local)["resolution"], "NO_DISPATCH")
        with self.assertRaises(JournalDenied):
            self.live.claim_sim_attempt(local, INTENT)
        with self.assertRaises(JournalDenied):
            self.live.prepare("local-review-key-01", INTENT, venue="sim")
        with self.assertRaises(JournalDenied):
            self.live.prepare_review(KEY, INTENT)

    def test_attempt_requires_exact_original_digest_then_one_winner(self):
        for fn in (self.live.claim_sim_attempt, self.live.mark_ambiguous):
            with self.assertRaises(JournalDenied):
                fn(self.op, OTHER)
        self.assertEqual(self.live.operation_status(self.op)["status"], "PREPARED")
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(lambda _: self.live.claim_sim_attempt(self.op, INTENT), range(12)))
        self.assertEqual(sum(outcomes), 1)
        self.assertEqual(Journal(self.live.root, "local-test").operation_status(self.op)["resolution"],
                         "RECONCILE_READ_ONLY_NO_RETRY")

    def test_inconsistent_attempt_checkpoint_fails_on_reopen_and_status(self):
        self.live.claim_sim_attempt(self.op, INTENT)
        with self.live.connect() as conn:
            conn.execute("UPDATE operation_events SET evidence_hash=? WHERE id=? AND seq=1", (OTHER, self.op))
        with self.assertRaises(JournalDenied):
            self.live.operation_status(self.op)
        with self.assertRaises(JournalDenied):
            Journal(self.live.root, "local-test")
