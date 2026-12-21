"""Follow-up of the 102-B review: F-R1, F-R2, N-R1 (OFFLINE / FIXTURE only).

F-R1  an uncertain reference and an acknowledgement naming the same trade
      are one conflict, whichever comes first, also in a journal written
      before the conflict list existed.
F-R2  the pre-claim accounting reference is bound once, never replaced.
N-R1  exclusivity is re-checked in the commit transaction, and a conflict
      recorded after a confirmation makes the reported outcome uncertain
      without rewriting the append-only journal or permitting a retry.
B1    an identical earlier confirmation is idempotent only while the
      reference it names is still exclusive (review of 5d8d43c).
JD    a denied journal commit keeps a dispatched attempt unresolved,
      and a competing commit is reported using the current reference (M7).
"""
import hashlib
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from pr07_portfolio_runtime_test import PIN
from simmer_master.sim_reconciliation import SimReconciler
from simmer_master.storage.journal import Journal, JournalDenied, RESTORED_INSPECTION, SimReferenceChanged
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
            self.assertEqual((result.state, result.reference, result.reason),
                             ("ESITO_INCERTO", "CONFLICTED", "REFERENCE_CONFLICT"))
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

    def test_acknowledged_then_different_uncertain_on_the_same_attempt_is_a_conflict(self):
        # F2 (review of 3123868): symmetric to the uncertain-then-acknowledged
        # order on one attempt; both digests are durably conflicted.
        op, intent = self.w.attempt("exclusive-key-0020", trade_id="t-20")
        self.assertFalse(self.w.journal.record_sim_uncertain_receipt(op, sha(intent), trade_ref("t-21")))
        with sqlite3.connect(self.w.journal.path) as conn:
            listed = {r[0] for r in conn.execute("SELECT receipt_digest FROM sim_receipt_conflicts")}
        self.assertEqual(listed, {trade_ref("t-20"), trade_ref("t-21")})
        self.assertFalse(self.w.journal.sim_acknowledgement_consistent(op, trade_ref("t-20")))
        self.assertEqual(self.w.journal.sim_reconciliation_inputs(op, sha(intent))["reference"], ("CONFLICTED", None))
        self.w.fill("t-20")
        self.assert_conflicted((op, intent))
        self.assert_conflicted((op, intent), reconciler=self.restarted())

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
        # F1 (review of 3123868): the state follows the current CONFLICTED
        # reference, not the stale ACKNOWLEDGED one evaluated before it.
        self.assertEqual((result.state, result.reference, result.reason, result.fill),
                         ("ESITO_INCERTO", "CONFLICTED", "REFERENCE_CONFLICT", None))
        self.assertFalse(result.retry_permitted)
        self.assertEqual(self.status(op), "AMBIGUOUS")
        self.w.reconciler._evaluate = evaluate
        again = self.w.reconciler.reconcile(op, intent)          # same durable state, same answer
        self.assertEqual((again.state, again.reference, again.reason),
                         (result.state, result.reference, result.reason))
        self.assert_conflicted((op, intent), other)

    def _mark_inspection_only(self):
        # The same SQLite marker written by the production journal restore.
        with sqlite3.connect(self.w.journal.path) as conn:
            conn.execute(f"PRAGMA application_id={RESTORED_INSPECTION}")

    def _assert_commit_denied_unresolved(self, op, intent, *, state, reference):
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.journal_status, result.reference),
                         (state, "AMBIGUOUS", reference))
        self.assertEqual(result.reason, "REFERENCE_CONFLICT" if reference == "CONFLICTED" else "JOURNAL_DENIED")
        self.assertFalse(result.retry_permitted)
        self.assertIsNone(result.evidence_digest)
        self.assertIsNone(result.fill)
        self.assertIsNone(result.observation)
        self.assertIsNone(result.record)
        self.assertEqual(self.status(op), "AMBIGUOUS")

    def test_inspection_only_journal_preserves_post_submit_states(self):
        for kind, state, reference in (
            ("ack", "INVIATO", "ACKNOWLEDGED"),
            ("uncertain", "ESITO_INCERTO", "UNCERTAIN"),
        ):
            with self.subTest(reference=kind):
                self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
                self.w = World(self.root)
                self.w.assertTrue, self.w.assertEqual = self.assertTrue, self.assertEqual
                op, intent = self.w.attempt("inspection-key-0001", reference=kind, trade_id="t-inspection")
                self.w.fill("t-inspection")
                self._mark_inspection_only()
                self.w.reconciler = self.restarted()
                self._assert_commit_denied_unresolved(op, intent, state=state, reference=reference)

    def test_inspection_only_between_evaluation_and_commit_rereads_reference(self):
        op, intent = self.w.attempt("inspection-key-0002", trade_id="t-inspection")
        other = self.w.attempt("inspection-key-0003", reference=None)
        self.w.fill("t-inspection")
        evaluate = self.w.reconciler._evaluate

        def racing(*args):
            outcome = evaluate(*args)
            self.w.journal.record_sim_uncertain_receipt(other[0], sha(other[1]), trade_ref("t-inspection"))
            self._mark_inspection_only()
            return outcome

        self.w.reconciler._evaluate = racing
        self._assert_commit_denied_unresolved(op, intent, state="ESITO_INCERTO", reference="CONFLICTED")

    def test_journal_denied_after_competing_commit_preserves_current_contested_reference(self):
        op, intent = self.w.attempt("inspection-key-0004", trade_id="t-inspection")
        other = self.w.attempt("inspection-key-0005", reference=None)
        self.w.fill("t-inspection")
        evaluate = self.w.reconciler._evaluate
        elected_digest = "c" * 64

        def racing(*args):
            outcome = evaluate(*args)
            self.assertNotEqual(elected_digest, outcome[0].digest)
            self.w.journal.confirm_sim_reconciliation(
                op, sha(intent), ("ACKNOWLEDGED", trade_ref("t-inspection")), elected_digest)
            self.w.journal.record_sim_uncertain_receipt(other[0], sha(other[1]), trade_ref("t-inspection"))
            return outcome

        self.w.reconciler._evaluate = racing
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.journal_status, result.reference, result.reason),
                         ("ESITO_INCERTO", "CONFIRMED", "CONFLICTED", "CONFIRMATION_CONTESTED"))
        self.assertFalse(result.retry_permitted)
        self.assertEqual(result.evidence_digest, elected_digest)
        self.assertEqual(self.status(op), "CONFIRMED")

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



JOURNAL_SOURCE = Path(__file__).resolve().parents[1] / "src" / "simmer_master" / "storage" / "journal.py"
FIXED_IDEMPOTENT = """            if len(events) == 3 and tuple(events[2][:3]) == (2, "CONFIRMED", observation_hash):
                if self._sim_reference(conn, operation) != reference:
                    raise SimReferenceChanged("SIM reference is no longer exclusive")
                return
"""
DEFECTIVE_IDEMPOTENT = """            if len(events) == 3 and tuple(events[2][:3]) == (2, "CONFIRMED", observation_hash):
                return
"""


def journal_events(path, op):
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT seq,state,evidence_hash FROM operation_events WHERE id=? ORDER BY seq",
                            (op,)).fetchall()


class StaleIdempotentConfirmation(Base):
    """B1 (review of 5d8d43c): an identical earlier confirmation is idempotent
    only while the reference it names is still exclusive."""

    def stale_sequence(self, key, tid, *, conflict=True, journal=None):
        """Journal-level sequence: evaluate A, confirm A, B takes A's trade_id,
        then the second evaluation of A commits with its stale inputs."""
        op, intent = self.w.attempt(f"stale-attempt-{key}", trade_id=tid)
        other = self.w.attempt(f"stale-rival-{key}", reference=None)
        j, h, obs = journal or self.w.journal, sha(intent), "d" * 64
        stale = j.sim_reconciliation_inputs(op, h)["reference"]              # 1. both evaluate A
        self.assertEqual(stale, ("ACKNOWLEDGED", trade_ref(tid)))
        j.confirm_sim_reconciliation(op, h, stale, obs)                       # 2. the first confirms A
        if conflict:                                                          # 3-4. B, same trade_id
            self.assertFalse(j.bind_sim_acknowledgement(other[0], sha(other[1]), trade_ref(tid)))
            self.assertEqual(j.sim_reconciliation_inputs(op, h)["reference"], ("CONFLICTED", None))
        return op, intent, other, h, stale, obs

    def test_stale_identical_confirmation_after_a_conflict_is_refused(self):
        op, _, _, h, stale, obs = self.stale_sequence("0001", "t-b1-1")
        before = journal_events(self.w.journal.path, op)
        with self.assertRaises(SimReferenceChanged):                          # 5-6. never a success
            self.w.journal.confirm_sim_reconciliation(op, h, stale, obs)
        self.assertEqual(journal_events(self.w.journal.path, op), before)     # append-only, unchanged
        self.assertEqual(self.status(op), "CONFIRMED")

    def test_legitimate_idempotency_without_conflict_is_preserved(self):
        op, _, _, h, stale, obs = self.stale_sequence("0002", "t-b1-2", conflict=False)
        self.w.journal.confirm_sim_reconciliation(op, h, stale, obs)          # identical: still a success
        Journal(self.root, PIN).confirm_sim_reconciliation(op, h, stale, obs)  # also after a restart
        with self.assertRaises(JournalDenied):
            self.w.journal.confirm_sim_reconciliation(op, h, stale, "f" * 64)  # different observation
        self.assertEqual(len(journal_events(self.w.journal.path, op)), 3)

    def test_stale_confirmation_is_refused_after_a_restart(self):
        op, intent, _, h, stale, obs = self.stale_sequence("0003", "t-b1-3")
        reopened = Journal(self.root, PIN)
        with self.assertRaises(SimReferenceChanged):
            reopened.confirm_sim_reconciliation(op, h, stale, obs)
        self.assertEqual(reopened.sim_reconciliation_inputs(op, h)["reference"], ("CONFLICTED", None))
        self.assertEqual(reopened.operation_status(op)["status"], "CONFIRMED")
        result = self.restarted().reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("ESITO_INCERTO", "CONFIRMATION_CONTESTED"))
        self.assertFalse(result.retry_permitted)

    def two_reconcilers(self, key, tid, *, conflict=True):
        """Through SimReconciler.reconcile: the second evaluates A, then the
        first confirms A and B takes the trade_id, then the second commits."""
        op, intent = self.w.attempt(f"stale-attempt-{key}", trade_id=tid)
        other = self.w.attempt(f"stale-rival-{key}", reference=None)
        self.w.fill(tid)
        first, second = self.w.reconciler, self.restarted()
        evaluate, seen = second._evaluate, {}

        def interleaved(*args):
            started = self.w.now
            outcome = evaluate(*args)
            # Same fixture instants for the first evaluation: both evaluations
            # observe the same ledger window, so the same observation hash.
            self.w.now = started
            self.interleave(seen, first, op, intent, other, tid, conflict)
            return outcome
        second._evaluate = interleaved
        result = second.reconcile(op, intent)
        return op, intent, other, seen, result

    def interleave(self, seen, first, op, intent, other, tid, conflict):
        seen["first"] = first.reconcile(op, intent)
        if conflict:
            seen["bound"] = Journal(self.root, PIN).bind_sim_acknowledgement(
                other[0], sha(other[1]), trade_ref(tid))
        seen["events"] = journal_events(self.w.journal.path, op)
        seen["calls"] = len(self.w.f.calls)

    def assert_contested(self, op, intent, seen, result):
        self.assertEqual(seen["first"].state, "CONFERMATO")
        self.assertIs(seen["bound"], False)
        self.assertEqual((result.state, result.journal_status, result.reference, result.reason),
                         ("ESITO_INCERTO", "CONFIRMED", "CONFLICTED", "CONFIRMATION_CONTESTED"))
        self.assertFalse(result.retry_permitted)
        self.assertEqual(result.evidence_digest, seen["first"].evidence_digest)  # the identical hash
        self.assertEqual(journal_events(self.w.journal.path, op), seen["events"])  # nothing appended
        self.assertEqual(len(self.w.f.calls), seen["calls"])                    # no read, no POST after
        for reconciler in (self.w.reconciler, self.restarted()):
            again = reconciler.reconcile(op, intent)
            self.assertEqual((again.state, again.reason), ("ESITO_INCERTO", "CONFIRMATION_CONTESTED"))
            self.assertFalse(again.retry_permitted)

    def test_reconcile_never_reports_a_stale_confirmation(self):
        op, intent, other, seen, result = self.two_reconcilers("0004", "t-b1-4")
        self.assert_contested(op, intent, seen, result)
        self.assert_conflicted(other)

    def test_reconcile_keeps_legitimate_idempotency_without_conflict(self):
        op, intent, _, seen, result = self.two_reconcilers("0005", "t-b1-5", conflict=False)
        self.assertEqual(seen["first"].state, "CONFERMATO")
        self.assertEqual((result.state, result.reason), ("CONFERMATO", "CONFIRMED"))
        self.assertEqual(result.evidence_digest, seen["first"].evidence_digest)
        self.assertEqual(journal_events(self.w.journal.path, op), seen["events"])
        self.assertEqual(self.restarted().reconcile(op, intent).state, "CONFERMATO")

    def test_concurrent_stale_commit_threads(self):
        """Controlled synchronisation across threads and journal handles."""
        op, intent = self.w.attempt("stale-attempt-0007", trade_id="t-b1-7")
        other = self.w.attempt("stale-rival-0007", reference=None)
        self.w.fill("t-b1-7")
        second = self.restarted()
        evaluate = second._evaluate
        evaluated, released, box = threading.Event(), threading.Event(), {}

        def held(*args):
            box["started"] = self.w.now
            outcome = evaluate(*args)
            evaluated.set()
            if not released.wait(30):
                raise AssertionError("not released")
            return outcome
        second._evaluate = held

        def run():
            try:
                box["result"] = second.reconcile(op, intent)
            except BaseException as exc:  # pragma: no cover - reported below
                box["error"] = exc
        worker = threading.Thread(target=run)
        worker.start()
        self.assertTrue(evaluated.wait(30))
        self.w.now = box["started"]                                       # same observation hash
        seen = {"first": self.w.reconciler.reconcile(op, intent)}        # main thread: confirm A
        rival = threading.Thread(target=lambda: seen.__setitem__(
            "bound", Journal(self.root, PIN).bind_sim_acknowledgement(other[0], sha(other[1]), trade_ref("t-b1-7"))))
        rival.start()                                                     # third thread: B, same trade_id
        rival.join(30)
        seen["events"] = journal_events(self.w.journal.path, op)
        seen["calls"] = len(self.w.f.calls)
        released.set()
        worker.join(30)
        self.assertFalse(worker.is_alive())
        self.assertNotIn("error", box)
        self.assert_contested(op, intent, seen, box["result"])

    def test_mutant_reintroducing_the_defect_is_detected(self):
        """Mutation: the idempotent return before the exclusivity re-check."""
        import importlib.util
        import sys
        source = JOURNAL_SOURCE.read_text()
        self.assertEqual(source.count(FIXED_IDEMPOTENT), 1)
        spec = importlib.util.spec_from_loader("simmer_master.storage._journal_b1_mutant", loader=None)
        mutant = importlib.util.module_from_spec(spec)
        mutant.__package__ = "simmer_master.storage"
        sys.modules[spec.name] = mutant
        self.addCleanup(sys.modules.pop, spec.name, None)
        exec(compile(source.replace(FIXED_IDEMPOTENT, DEFECTIVE_IDEMPOTENT), str(JOURNAL_SOURCE), "exec"),
             mutant.__dict__)
        op, _, _, h, stale, obs = self.stale_sequence("0008", "t-b1-8")
        defective = mutant.Journal(self.root, PIN)
        defective.confirm_sim_reconciliation(op, h, stale, obs)          # the mutant reports success...
        with self.assertRaises(SimReferenceChanged):                      # ...the fix does not
            Journal(self.root, PIN).confirm_sim_reconciliation(op, h, stale, obs)


if __name__ == "__main__":
    unittest.main()
