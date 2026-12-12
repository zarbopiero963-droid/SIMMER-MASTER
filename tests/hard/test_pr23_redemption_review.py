from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from simmer_master.settlement.redemption_review import SettlementReviewLog
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError

_FAST = Path(__file__).resolve().parents[1] / "fast"
sys.path.insert(0, str(_FAST))
from test_pr23_settlement_receipts import AGENT, PROFILE, envelope, ref
sys.path.remove(str(_FAST))


class PR23RedemptionReview(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(tempfile.TemporaryDirectory())
        self.store = SettlementReviewLog(self.root, PROFILE, create=True)

    def test_ambiguous_is_held_without_rollback_or_duplicate(self):
        a = envelope()
        b = envelope("void", receipt=2)
        pending = self.store.record_fixture(AGENT, a)
        self.assertEqual(pending.state, "AMBIGUOUS")
        self.assertEqual(self.store.record_fixture(AGENT, a).state, "AMBIGUOUS")
        with self.assertRaises(WalletProfileError):
            self.store.record_fixture(AGENT, envelope(receipt=3))
        self.assertEqual(self.store.record_fixture(AGENT, b, pending_sha256=pending.evidence_sha256).state, "VOID")
        self.assertEqual(self.store.record_fixture(AGENT, a).state, "VOID")
        self.assertEqual(self.store.record_fixture(AGENT, b).state, "VOID")
        with self.assertRaises(WalletProfileError):
            self.store.record_fixture(AGENT, envelope("yes", receipt=3))
        self.assertEqual([r.state for r in self.store.history(AGENT, a["position_ref"])], ["AMBIGUOUS", "VOID"])

    def test_concurrent_replay_and_cross_agent_same_position_blocked(self):
        e = envelope("no")
        with ThreadPoolExecutor(8) as pool:
            receipts = list(pool.map(lambda _: self.store.record_fixture(AGENT, e), range(32)))
        self.assertEqual(len(set(receipts)), 1)
        self.assertEqual(len(self.store.history(AGENT, e["position_ref"])), 1)
        with self.assertRaises(WalletProfileError):
            self.store.record_fixture(AGENT, envelope("no", pos=2))
        with self.assertRaises(WalletProfileError):
            self.store.history(ref("agent", 2), e["position_ref"])
        other = ManagedSIMProfile(ref("tenant", 2), ref("ledger", 2), frozenset({AGENT}))
        self.assertEqual(SettlementReviewLog(self.root, other).history(AGENT, e["position_ref"]), ())

    def test_anchor_rejects_stale_unrelated_or_missing_and_concurrent_reread(self):
        a = envelope()
        b = envelope("yes", receipt=2)
        pending = self.store.record_fixture(AGENT, a)
        other = self.store.record_fixture(AGENT, envelope(pos=2, receipt=3))

        for anchor in (None, other.evidence_sha256, "f" * 64, True):
            with self.subTest(anchor=anchor), self.assertRaises(WalletProfileError):
                self.store.record_fixture(AGENT, b, pending_sha256=anchor)
        self.assertEqual(self.store.history(AGENT, a["position_ref"]), (pending,))

        reopened = SettlementReviewLog(self.root, PROFILE)
        with ThreadPoolExecutor(8) as pool:
            outcomes = list(pool.map(lambda _: reopened.record_fixture(
                AGENT, b, pending_sha256=pending.evidence_sha256), range(32)))
        self.assertEqual(len(set(outcomes)), 1)
        self.assertEqual(reopened.history(AGENT, a["position_ref"]), (pending, outcomes[0]))
        with self.assertRaises(WalletProfileError):
            reopened.record_fixture(AGENT, b, pending_sha256=other.evidence_sha256)
        self.assertEqual(reopened.history(AGENT, envelope(pos=2)["position_ref"]), (other,))

    def test_new_process_before_and_after_commit_never_redeems(self):
        e = envelope("yes")
        pending = self.store.record_fixture(AGENT, envelope(receipt=2))
        prefix = """import json,os,sys
sys.path.insert(0,sys.argv[1])
from simmer_master.wallet.profiles import ManagedSIMProfile
from simmer_master.settlement.redemption_review import SettlementReviewLog
e=json.load(sys.stdin)
p=ManagedSIMProfile(e["tenant_ref"],e["ledger_ref"],frozenset({e["agent_ref"]}))
log=SettlementReviewLog(sys.argv[2],p)
"""
        for code, states in (
            ("with log._connect() as conn:\n conn.execute('BEGIN IMMEDIATE')\n"
             " conn.execute('DELETE FROM receipt')\n os._exit(23)\n", ("AMBIGUOUS",)),
            ('log.record_fixture(e["agent_ref"],e,pending_sha256=sys.argv[3])\nos._exit(23)\n', ("AMBIGUOUS", "RESOLVED")),
        ):
            ran = subprocess.run([sys.executable, "-c", prefix+code, str(Path(__file__).resolve().parents[2]/"src"), self.root, pending.evidence_sha256],
                                 input=json.dumps(e), text=True, capture_output=True, timeout=15)
            self.assertEqual(ran.returncode, 23, ran.stderr)
            fresh = SettlementReviewLog(self.root, PROFILE)
            self.assertEqual(tuple(r.state for r in fresh.history(AGENT,e["position_ref"])), states)
        self.assertEqual(self.store.record_fixture(AGENT, e).state, "RESOLVED")
        self.assertEqual(len(self.store.history(AGENT, e["position_ref"])), 2)
