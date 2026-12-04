from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from simmer_master.wallet.profiles import ManagedSIMProfile, WalletProfileError
from simmer_master.wallet.registry import ManagedWalletRegistry


def ref(kind, n):
    return f"{kind}_{n:032x}"


def profile(tenant=1, ledger=10, agents=(101, 102)):
    return ManagedSIMProfile(ref("tenant", tenant), ref("ledger", ledger),
                             frozenset(ref("agent", i) for i in agents))


class WalletRegistryTest(unittest.TestCase):
    def test_concurrent_replay_shared_ledger_and_scoping(self):
        with tempfile.TemporaryDirectory() as root:
            a = ManagedWalletRegistry(root, profile(), create=True)
            b = ManagedWalletRegistry(root, profile(2, 20, (201,)))
            with ThreadPoolExecutor(max_workers=8) as pool:
                observed = tuple(pool.map(lambda _: a.bind(ref("agent", 101), request_ref=ref("req", 12)),
                                          range(32)))
            self.assertEqual(len(set(observed)), 1)
            self.assertEqual(a.list_local(), observed[:1])
            self.assertEqual(b.list_local(), ())
            b.bind(ref("agent", 201), request_ref=ref("req", 12))
            a.bind(ref("agent", 102), request_ref=ref("req", 13))
            self.assertEqual({row.ledger_ref for row in a.list_local()}, {ref("ledger", 10)})
            self.assertEqual(tuple(row.agent_ref for row in b.list_local()), (ref("agent", 201),))

    def test_conflicts_rollback_and_roster_change(self):
        with tempfile.TemporaryDirectory() as root:
            a = ManagedWalletRegistry(root, profile(), create=True)
            a.bind(ref("agent", 101), request_ref=ref("req", 1))
            for agent, request in ((101, 2), (102, 1), (300, 9)):
                with self.assertRaises(WalletProfileError):
                    a.bind(ref("agent", agent), request_ref=ref("req", request))
            for invalid in (profile(1, 200), profile(2, 10), profile(1, 10, (102,))):
                with self.assertRaises(WalletProfileError):
                    ManagedWalletRegistry(root, invalid).bind(ref("agent", 102), request_ref=ref("req", 2))
            self.assertEqual(len(a.list_local()), 1)
            a.bind(ref("agent", 102), request_ref=ref("req", 2))
            self.assertEqual(len(a.list_local()), 2)

    def test_abrupt_exit_before_and_after_commit(self):
        with tempfile.TemporaryDirectory() as root:
            registry = ManagedWalletRegistry(root, profile(), create=True)
            prefix = """import os,sys
from simmer_master.wallet.profiles import ManagedSIMProfile
from simmer_master.wallet.registry import ManagedWalletRegistry
p = ManagedSIMProfile(sys.argv[2], sys.argv[3], frozenset({sys.argv[4]}))
registry = ManagedWalletRegistry(sys.argv[1], p)
"""
            env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[2] / "src"))
            args = [root, ref("tenant", 1), ref("ledger", 10), ref("agent", 101), ref("req", 1)]
            for script, expected_count in (
                ("with registry._connect() as conn:\n conn.execute('BEGIN IMMEDIATE')\n"
                 " conn.execute('INSERT INTO tenant VALUES(?,?,?)',(sys.argv[2],sys.argv[3],'pro'))\n"
                 " os._exit(21)\n", 0),
                ("registry.bind(sys.argv[4],request_ref=sys.argv[5])\nos._exit(21)\n", 1),
            ):
                proc = subprocess.run([sys.executable, "-c", prefix + script, *args], env=env,
                                      capture_output=True, timeout=15)
                self.assertEqual(proc.returncode, 21, proc.stderr)
                self.assertEqual(len(ManagedWalletRegistry(root, profile()).list_local()), expected_count)
            registry.bind(ref("agent", 101), request_ref=ref("req", 1))
            self.assertEqual(len(registry.list_local()), 1)
