import os
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import unittest

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account, Balance, Ledger, Snapshot


class LedgerTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = os.path.join(directory.name, "new.sqlite")
        self.ledger = Ledger(self.path)
        self.account = Account(Profile("provider", Environment.PAPER), "a", "p", "USD")
        self.other = Account(Profile("provider", Environment.DEMO), "a", "p", "USD")
        self.ledger.open(self.account, scale=2, units=100)

    def test_isolation_and_persistence(self):
        self.ledger.open(self.other, scale=2, units=250)
        self.ledger.reserve(self.account, "r", 40)
        self.ledger.reserve(self.other, "r", 120)
        reopened = Ledger(self.path)
        self.assertEqual(reopened.balance(self.account), Balance(2, 60, 40))
        self.assertEqual(reopened.balance(self.other), Balance(2, 130, 120))
        reopened.release(self.other, "r")
        self.assertEqual(reopened.balance(self.other), Balance(2, 250, 0))
        self.assertEqual(reopened.balance(self.account).total, 100)

    def test_atomic_concurrent_reservations(self):
        def reserve(order):
            try:
                self.ledger.reserve(self.account, order, 70)
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(reserve, ("o1", "o2"))), [False, True])
        self.assertEqual(self.ledger.balance(self.account), Balance(2, 30, 70))

    def test_invalid_and_duplicate_commands_do_not_change_money(self):
        for amount in (True, 1.0, 0, -1, 101):
            with self.assertRaises((ValueError, TypeError)):
                self.ledger.reserve(self.account, "invalid", amount)
        self.ledger.reserve(self.account, "r", 33)
        with self.assertRaises(ValueError):
            self.ledger.reserve(self.account, "r", 34)
        self.ledger.release(self.account, "r")
        with self.assertRaises(ValueError):
            self.ledger.release(self.account, "r")
        with self.assertRaises(ValueError):
            self.ledger.reserve(self.account, "r", 33)
        self.assertEqual(self.ledger.balance(self.account), Balance(2, 100, 0))

    def test_snapshot_round_trip_and_failed_restore_rollback(self):
        self.ledger.reserve(self.account, "active", 15)
        self.ledger.reserve(self.account, "used", 15)
        self.ledger.release(self.account, "used")
        key = '["provider","PAPER","a","p","USD"]'
        snapshot = Snapshot(((key, 2, 100),), ((key, "active", 15, 1), (key, "used", 15, 0)))
        self.assertEqual(self.ledger.snapshot(), snapshot)
        target = Ledger(self.path + ".copy")
        bad = Snapshot(snapshot.accounts, snapshot.reservations + snapshot.reservations[:1])
        with self.assertRaises(ValueError):
            target.restore(bad)
        self.assertEqual(target.snapshot(), Snapshot((), ()))
        for broken in (
            Snapshot(snapshot.accounts, ((key, "too-much", 101, 1),)),
            Snapshot(snapshot.accounts, ((key, "first", 70, 1), (key, "second", 70, 1))),
            Snapshot(snapshot.accounts, ((key.replace('"PAPER"', '"SIM"'), "foreign", 1, 1),)),
        ):
            with self.assertRaises(ValueError):
                target.restore(broken)
            self.assertEqual(target.snapshot(), Snapshot((), ()))
        target.restore(snapshot)
        self.assertEqual(target.snapshot(), snapshot)
        rollback = Ledger(self.path + ".rollback")
        rollback.restore(target.snapshot())
        self.assertEqual(rollback.snapshot(), snapshot)
        self.assertEqual(rollback.balance(self.account), Balance(2, 85, 15))
        with self.assertRaises(ValueError):
            rollback.reserve(self.account, "used", 1)
        with self.assertRaises(ValueError):
            target.restore(snapshot)
        self.assertEqual(target.snapshot(), snapshot)
