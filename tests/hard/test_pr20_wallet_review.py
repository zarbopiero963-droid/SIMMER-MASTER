import dataclasses
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest

from simmer_master.wallet.link_review import WalletReviewLog
from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError


def ref(kind, n):
    return f"{kind}_{n:032x}"


AGENT1 = ref("agent", 1)
AGENT2 = ref("agent", 2)
REQUEST = ref("req", 3)


def profile(tenant=1, ledger=1):
    return ManagedSIMProfile(ref("tenant", tenant), ref("ledger", ledger), frozenset({AGENT1, AGENT2}))


class PR20WalletReview(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.now = 10_000
        self.clock = lambda: self.now
        self.store = WalletReviewLog(self.temp, profile(), create=True, clock=self.clock)

    def test_exact_expiry_and_no_revival_after_restart(self):
        pending = self.store.start_fixture(AGENT1, REQUEST, operation="link")
        self.assertEqual(pending.deadline, self.now + 300)
        self.now += 299
        self.assertEqual(self.store.start_fixture(AGENT1, REQUEST, operation="link"), pending)
        self.now += 1
        self.assertEqual(self.store.mark_reviewed(AGENT1, REQUEST).state, "expired")
        reopened = WalletReviewLog(self.temp, profile(), clock=self.clock)
        self.assertEqual(reopened.status(AGENT1, REQUEST).state, "expired")
        self.now -= 1
        with self.assertRaises(WalletProfileError):
            reopened.status(AGENT1, REQUEST)

    def test_replay_and_cross_agent_tenant_ledgers(self):
        first = self.store.start_fixture(AGENT1, REQUEST, operation="import_wallet")
        with self.assertRaises(WalletProfileError):
            self.store.start_fixture(AGENT1, REQUEST, operation="unlink")
        with self.assertRaises(WalletProfileError):
            self.store.mark_reviewed(AGENT2, REQUEST)
        with self.assertRaises(WalletProfileError):
            WalletReviewLog(self.temp, profile(2, 1), clock=self.clock).status(AGENT1, REQUEST)
        other = WalletReviewLog(self.temp, profile(2, 2), clock=self.clock)
        with self.assertRaises(WalletProfileError):
            other.status(AGENT1, REQUEST)
        other.start_fixture(AGENT1, REQUEST, operation="credential_check")
        other.mark_reviewed(AGENT1, REQUEST)
        self.assertEqual(self.store.status(AGENT1, REQUEST), first)
        self.assertEqual(other.status(AGENT1, REQUEST).state, "reviewed")

    def test_review_cancel_concurrent_observes_one_terminal_state(self):
        self.store.start_fixture(AGENT1, REQUEST, operation="deposit_wrap")
        with ThreadPoolExecutor(8) as pool:
            states = list(pool.map(lambda i: (self.store.mark_reviewed if i % 2 else self.store.cancel)(
                AGENT1, REQUEST).state, range(32)))
        self.assertEqual(len(set(states)), 1)
        self.assertIn(states[0], ("reviewed", "cancelled"))
        self.assertEqual(WalletReviewLog(self.temp, profile(), clock=self.clock).status(
            AGENT1, REQUEST).state, states[0])

    def test_cancel_terminal_and_no_sensitive_data_reflected(self):
        record = self.store.start_fixture(AGENT1, REQUEST, operation="credential_refresh")
        self.assertEqual(set(dataclasses.asdict(record)), {"operation", "deadline", "state", "source", "executable"})
        self.assertFalse(record.executable)
        self.assertEqual(record.source, "local_fixture")
        self.assertEqual(self.store.cancel(AGENT1, REQUEST).state, "cancelled")
        self.assertEqual(self.store.mark_reviewed(AGENT1, REQUEST).state, "cancelled")
        sensitive_marker = "secret-marker-not-accepted"
        with self.assertRaises(WalletProfileError) as err:
            self.store.start_fixture(AGENT1, REQUEST, operation=sensitive_marker)
        self.assertNotIn(sensitive_marker, str(err.exception))
        self.assertFalse(any(sensitive_marker.encode() in p.read_bytes()
                             for p in Path(self.temp).iterdir() if p.is_file()))
        with self.assertRaises(TypeError):
            self.store.start_fixture(AGENT1, REQUEST, operation="link", token=sensitive_marker)

    def test_committed_and_uncommitted_process_exit(self):
        self.store.start_fixture(AGENT1, REQUEST, operation="link")
        prefix = """import os,sys
from simmer_master.wallet.profiles import ManagedSIMProfile
from simmer_master.wallet.link_review import WalletReviewLog
root, tenant, ledger, agent, request = sys.argv[1:]
profile = ManagedSIMProfile(tenant, ledger, frozenset({agent}))
log = WalletReviewLog(root, profile, clock=lambda: 10000)
"""
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
        for code, expected in (
            ("with log._connect() as conn:\n conn.execute('BEGIN IMMEDIATE')\n"
             " conn.execute(\"UPDATE review SET state='cancelled' WHERE tenant=? AND request=?\", (tenant,request))\n"
             " os._exit(20)\n", "pending"),
            ("log.mark_reviewed(agent,request)\nos._exit(20)\n", "reviewed"),
        ):
            proc = subprocess.run([sys.executable, "-c", prefix + code, self.temp, ref("tenant", 1),
                                  ref("ledger", 1), AGENT1, REQUEST], capture_output=True, timeout=15, env=env)
            self.assertEqual(proc.returncode, 20, proc.stderr)
            reopened = WalletReviewLog(self.temp, profile(), clock=self.clock)
            self.assertEqual(reopened.status(AGENT1, REQUEST).state, expected)
