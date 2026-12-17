"""Follow-up of the 102-B review: F-R1, F-R2, N-R1 (OFFLINE / FIXTURE only).

F-R1  an uncertain reference and an acknowledgement naming the same trade
      are one conflict, whichever comes first, also in a journal written
      before the conflict list existed.
F-R2  the pre-claim accounting reference is bound once, never replaced.
N-R1  exclusivity is re-checked in the commit transaction, and a conflict
      recorded after a confirmation makes the reported outcome uncertain
      without rewriting the append-only journal or permitting a retry.
"""
import hashlib
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from pr07_portfolio_runtime_test import PIN
from simmer_master.sim_reconciliation import SimReconciler
from simmer_master.storage.journal import Journal, JournalDenied, SimReferenceChanged
from test_sim_reconciliation import World, trade_ref


def sha(intent):
    return hashlib.sha256(intent.wire()).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.w = World(self.root)
        self.w.assertTrue, self.w.assertEqual = self.assertTrue, self.assertEqual

    def status(self, op):
        return self.w.journal.operation_status(op)["status"]

    def restarted(self):
        return SimReconciler(journal=Journal(self.root, PIN), evidence=self.w.evidence,
                             portfolio=self.w.f.portfolio)

    def assert_conflicted(self, *pairs, reconciler=None):
        for op, intent in pairs:
            result = (reconciler or self.w.reconciler).reconcile(op, intent)
            self.assertEqual((result.reference, result.reason), ("CONFLICTED", "REFERENCE_CONFLICT"))
            self.assertIn(result.state, ("INVIATO", "ESITO_INCERTO"))
            self.assertFalse(result.retry_permitted)
            self.assertEqual(self.status(op), "AMBIGUOUS")


class UncertainAndAcknowledgedReferences(Base):
    """F-R1."""

    def test_uncertain_then_acknowledged_same_trade_is_a_durable_conflict(self):
        a = self.w.attempt("exclusive-key-0001", reference="uncertain", trade_id="t-1")
        b = self.w.attempt("exclusive-key-0002", reference=None)
        self.assertFalse(self.w.journal.bind_sim_acknowledgement(b[0], sha(b[1]), trade_ref("t-1")))
        self.w.fill("t-1")
        self.assert_conflicted(a, b)
        self.assert_conflicted(a, b, reconciler=self.restarted())
        # The conflict is in the durable list, not only derived from owners.
        with sqlite3.connect(self.w.journal.path) as conn:
            listed = conn.execute("SELECT receipt_digest FROM sim_receipt_conflicts").fetchall()
        self.assertIn((trade_ref("t-1"),), listed)

    def test_acknowledged_then_uncertain_same_trade_is_a_conflict(self):
        a = self.w.attempt("exclusive-key-0003", trade_id="t-3")
        b = self.w.attempt("exclusive-key-0004", reference="uncertain", trade_id="t-3", kept=False)
        self.w.fill("t-3")
        self.assert_conflicted(a, b)

    def test_conflicted_uncertain_marker_blocks_a_later_acknowledgement(self):
        a = self.w.attempt("exclusive-key-0005", reference="uncertain", trade_id="t-5")
        self.assertFalse(self.w.journal.record_sim_uncertain_receipt(a[0], sha(a[1]), trade_ref("t-6")))
        # Same attempt, a third reference: still conflicted, never exclusive.
        self.assertFalse(self.w.journal.bind_sim_acknowledgement(a[0], sha(a[1]), trade_ref("t-7")))
        self.w.fill("t-7")
        self.assert_conflicted(a)

    def test_changed_reference_lists_both_digests_as_conflicted(self):
        a = self.w.attempt("exclusive-key-0018", reference="uncertain", trade_id="t-18")
        self.assertFalse(self.w.journal.bind_sim_acknowledgement(a[0], sha(a[1]), trade_ref("t-19")))
        with sqlite3.connect(self.w.journal.path) as conn:
            listed = {r[0] for r in conn.execute("SELECT receipt_digest FROM sim_receipt_conflicts")}
        self.assertEqual(listed, {trade_ref("t-18"), trade_ref("t-19")})
        self.assert_conflicted(a)

    def test_same_attempt_same_reference_in_both_tables_stays_exclusive(self):
        op, intent = self.w.attempt("exclusive-key-0008", reference="uncertain", trade_id="t-8")
        self.assertTrue(self.w.journal.bind_sim_acknowledgement(op, sha(intent), trade_ref("t-8")))
        self.w.fill("t-8")
        self.assertEqual(self.w.reconciler.reconcile(op, intent).state, "CONFERMATO")

    def test_journal_written_before_the_conflict_list_is_still_not_exclusive(self):
        # Rows as an earlier build could leave them: one digest owned by two
        # attempts across the two tables, with no entry in the conflict list.
        a = self.w.attempt("exclusive-key-0009", reference=None)
        b = self.w.attempt("exclusive-key-0010", reference=None)
        self.assertTrue(self.w.journal.record_sim_uncertain_receipt(a[0], sha(a[1]), trade_ref("t-9")))
        db = self.w.journal.path
        with sqlite3.connect(db) as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS sim_acknowledgements (
                operation TEXT PRIMARY KEY NOT NULL REFERENCES operations(id),
                scope TEXT NOT NULL, receipt_digest TEXT,
                conflicted INTEGER NOT NULL DEFAULT 0 CHECK(conflicted IN (0,1)),
                UNIQUE(scope, receipt_digest))""")
            conn.execute("INSERT INTO sim_acknowledgements(operation,scope,receipt_digest) VALUES(?,?,?)",
                         (b[0], self.w.journal.scope, trade_ref("t-9")))
        self.w.fill("t-9")
        self.assert_conflicted(a, b)


class PreClaimAccounting(Base):
    """F-R2."""

    def test_pre_claim_reference_is_bound_once(self):
        from simmer_master.execution.sim_order import Order
        intent = Order.parse({"market_id": "11111111-1111-4111-8111-111111111111", "side": "yes",
                              "action": "buy", "venue": "sim", "dry_run": False,
                              "idempotency_key": "exclusive-key-0011", "amount": "10"})
        j, h = self.w.journal, sha(intent)
        op = j.prepare(intent.key, h, venue="sim")
        first, other = "sha256:" + "a" * 64, "sha256:" + "b" * 64
        j.record_sim_accounting_before(op, h, first)
        j.record_sim_accounting_before(op, h, first)          # identical: idempotent
        with self.assertRaises(JournalDenied):
            j.record_sim_accounting_before(op, h, other)       # never replaced
        for bad in ("a" * 64, "sha256:" + "A" * 64, "sha256:short", None):
            with self.subTest(ref=bad), self.assertRaises(JournalDenied):
                j.record_sim_accounting_before(op, h, bad)
        with self.assertRaises(JournalDenied):
            j.record_sim_accounting_before(op, "c" * 64, first)  # foreign intent
        self.assertEqual(j.sim_reconciliation_inputs(op, h)["before_ref"], first)
        self.assertTrue(j.claim_sim_attempt(op, h))
        with self.assertRaises(JournalDenied):
            j.record_sim_accounting_before(op, h, first)       # after the claim
        self.assertEqual(Journal(self.root, PIN).sim_reconciliation_inputs(op, h)["before_ref"], first)


class ConfirmationExclusivity(Base):
    """N-R1."""

    def test_conflict_between_evaluation_and_commit_prevents_the_confirmation(self):
        op, intent = self.w.attempt("exclusive-key-0012", trade_id="t-12")
        other = self.w.attempt("exclusive-key-0013", reference=None)
        self.w.fill("t-12")
        evaluate = self.w.reconciler._evaluate

        def racing(*args):
            outcome = evaluate(*args)
            self.w.journal.record_sim_uncertain_receipt(other[0], sha(other[1]), trade_ref("t-12"))
            return outcome
        self.w.reconciler._evaluate = racing
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason, result.fill), ("INVIATO", "REFERENCE_CONFLICT", None))
        self.assertEqual(self.status(op), "AMBIGUOUS")
        self.w.reconciler._evaluate = evaluate
        self.assert_conflicted((op, intent), other)

    def test_commit_api_requires_the_current_exclusive_reference(self):
        op, intent = self.w.attempt("exclusive-key-0014", trade_id="t-14")
        j, h, obs = self.w.journal, sha(intent), "d" * 64
        with self.assertRaises(SimReferenceChanged):
            j.confirm_sim_reconciliation(op, h, ("ACKNOWLEDGED", trade_ref("t-other")), obs)
        with self.assertRaises(SimReferenceChanged):
            j.confirm_sim_reconciliation(op, h, ("UNCERTAIN", trade_ref("t-14")), obs)
        for bad in (("CONFLICTED", None), (None, None), ("ACKNOWLEDGED", None), ["ACKNOWLEDGED", trade_ref("t-14")]):
            with self.subTest(reference=bad), self.assertRaises(JournalDenied):
                j.confirm_sim_reconciliation(op, h, bad, obs)
        with self.assertRaises(JournalDenied):
            j.confirm_sim_reconciliation(op, "e" * 64, ("ACKNOWLEDGED", trade_ref("t-14")), obs)
        self.assertEqual(self.status(op), "AMBIGUOUS")
        j.confirm_sim_reconciliation(op, h, ("ACKNOWLEDGED", trade_ref("t-14")), obs)
        j.confirm_sim_reconciliation(op, h, ("ACKNOWLEDGED", trade_ref("t-14")), obs)  # idempotent
        with self.assertRaises(JournalDenied):
            j.confirm_sim_reconciliation(op, h, ("ACKNOWLEDGED", trade_ref("t-14")), "f" * 64)
        self.assertEqual(self.status(op), "CONFIRMED")

    def test_prepared_attempt_cannot_be_confirmed(self):
        from simmer_master.execution.sim_order import Order
        intent = Order.parse({"market_id": "11111111-1111-4111-8111-111111111111", "side": "yes",
                              "action": "buy", "venue": "sim", "dry_run": False,
                              "idempotency_key": "exclusive-key-0015", "amount": "10"})
        op = self.w.journal.prepare(intent.key, sha(intent), venue="sim")
        with self.assertRaises(JournalDenied) as denied:
            self.w.journal.confirm_sim_reconciliation(op, sha(intent), ("ACKNOWLEDGED", "a" * 64), "b" * 64)
        self.assertIs(type(denied.exception), JournalDenied)     # a checkpoint error, not a reference race
        self.assertEqual(self.status(op), "PREPARED")

    def test_conflict_after_confirmation_is_reported_as_contested(self):
        op, intent = self.w.attempt("exclusive-key-0016", trade_id="t-16")
        self.w.fill("t-16")
        confirmed = self.w.reconciler.reconcile(op, intent)
        self.assertEqual(confirmed.state, "CONFERMATO")
        late = self.w.attempt("exclusive-key-0017", reference="uncertain", trade_id="t-16", kept=False)
        calls = len(self.w.f.calls)
        for reconciler in (self.w.reconciler, self.restarted()):
            result = reconciler.reconcile(op, intent)
            self.assertEqual((result.state, result.journal_status, result.reference, result.reason),
                             ("ESITO_INCERTO", "CONFIRMED", "CONFLICTED", "CONFIRMATION_CONTESTED"))
            self.assertEqual(result.evidence_digest, confirmed.evidence_digest)
            self.assertIsNotNone(result.record)                 # the record is kept, not rewritten
            self.assertFalse(result.retry_permitted)
        self.assertEqual(len(self.w.f.calls), calls)            # no reads, no writes
        self.assertEqual(self.status(op), "CONFIRMED")          # append-only: nothing revoked
        self.assert_conflicted(late)

    def test_concurrent_conflict_and_confirmation_never_report_an_exclusive_confirmation(self):
        for n in range(8):
            with self.subTest(round=n):
                self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
                self.w = World(self.root)          # fresh fixture read budget per round
                self.w.assertTrue, self.w.assertEqual = self.assertTrue, self.assertEqual
                op, intent = self.w.attempt(f"exclusive-race-{n:04d}", trade_id=f"t-race-{n}")
                other = self.w.attempt(f"exclusive-rival-{n:04d}", reference=None)
                self.w.fill(f"t-race-{n}")
                barrier = threading.Barrier(2)
                errors = []

                def confirm():
                    try:
                        barrier.wait()
                        self.restarted().reconcile(op, intent)
                    except Exception as exc:  # pragma: no cover - reported below
                        errors.append(exc)

                def conflict():
                    try:
                        barrier.wait()
                        Journal(self.root, PIN).bind_sim_acknowledgement(
                            other[0], sha(other[1]), trade_ref(f"t-race-{n}"))
                    except Exception as exc:  # pragma: no cover
                        errors.append(exc)
                threads = [threading.Thread(target=confirm), threading.Thread(target=conflict)]
                for t in threads:
                    t.start()
                for t in threads:
                    t.join()
                self.assertEqual(errors, [])
                final = self.restarted().reconcile(op, intent)
                self.assertNotEqual(final.state, "CONFERMATO")
                self.assertIn(final.reason, ("REFERENCE_CONFLICT", "CONFIRMATION_CONTESTED"))
                self.assertFalse(final.retry_permitted)
                self.assert_conflicted(other)


if __name__ == "__main__":
    unittest.main()
