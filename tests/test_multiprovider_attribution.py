from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master.multiprovider.attribution import AttributionLedger, Intent, Receipt
from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account


class AttributionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "ledger.sqlite"
        self.ledger = AttributionLedger(self.path)
        self.account = Account(Profile("provider", Environment.PAPER), "a", "p", "USD")
        self.ledger.open(self.account, scale=2, units=100)

    def put(self, name, strategy="strat", side="BUY", units=3, account=None):
        return self.ledger.submit(account or self.account, name,
                                  Intent(strategy, "pos", "market", "yes", side, units), not_before=5)

    def fill(self, name, ref, fill, units, *, account=None, observed=10, complete=True):
        account = account or self.account
        return self.ledger.reconcile(account, name, Receipt(account,name,ref,fill,units,observed),
                                     complete=complete, fresh_since=8)

    def test_partial_and_repeat_is_not_another_fill(self):
        self.put("a")
        self.put("b")
        self.assertEqual(self.fill("a","r","f",1), "PARTIAL")
        self.assertEqual(self.fill("a","r","f",1), "PARTIAL")
        self.assertEqual(self.fill("a","r","g",2), "CONFIRMED")
        self.assertEqual(self.fill("b","s","h",3), "CONFIRMED")
        self.assertEqual(AttributionLedger(self.path).shares(self.account,"strat","pos"),6)

    def test_late_collision_across_portfolios_contests_both(self):
        other = Account(self.account.profile,"a","other","USD")
        self.ledger.open(other,scale=2,units=100)
        self.put("a")
        self.put("b",account=other)
        self.fill("a","r","f",3)
        self.assertEqual(self.fill("b","r","g",3,account=other),"CONTESTED")
        self.assertEqual(self.fill("a","r","f",3),"CONTESTED")
        self.assertEqual(self.ledger.shares(self.account,"strat","pos"),3)
        self.assertEqual(self.ledger.shares(other,"strat","pos"),0)
        self.assertFalse(self.ledger.can_reactivate(other))
        self.assertEqual(self.ledger.contests(other)[0][-2],"REFERENCE_COLLISION")

    def test_uncertain_intent_needs_qualified_history(self):
        self.put("a")
        self.ledger.mark_unknown(self.account,"a")
        self.assertEqual(self.put("a"),"UNKNOWN")
        with self.assertRaises(ValueError):
            self.put("b")
        self.assertEqual(self.fill("a","r","f",3,observed=7),"UNKNOWN")
        self.assertEqual(self.fill("a","r","f",3,complete=False),"UNKNOWN")
        self.assertFalse(self.ledger.can_reactivate(self.account))
        self.assertEqual(self.fill("a","r","f",3),"CONFIRMED")
        self.assertTrue(self.ledger.can_reactivate(self.account))

    def test_cross_strategy_close_contested_without_touching_owner(self):
        self.put("a","owner")
        self.fill("a","r","f",3)
        self.put("b","other","SELL")
        self.assertEqual(self.fill("b","s","g",3),"CONTESTED")
        self.assertEqual(self.ledger.shares(self.account,"owner","pos"),3)

    def test_concurrent_close_cannot_double_consume(self):
        self.put("a")
        self.fill("a","r","f",3)
        for name in ("b","c"):
            self.put(name,side="SELL")
        with ThreadPoolExecutor(max_workers=2) as pool:
            states = list(pool.map(lambda name:self.fill(name,name,name,3),("b","c")))
        self.assertCountEqual(states,["CONFIRMED","CONTESTED"])
        self.assertEqual(self.ledger.shares(self.account,"strat","pos"),0)
