from dataclasses import replace
from fractions import Fraction
from itertools import product
from math import ceil
from random import Random
import unittest

from simmer_master.execution.dutching_reprice import FixtureFill, QuoteBound, reprice_fixture


class FixtureRepriceTests(unittest.TestCase):
    def test_seeded_exhaustive_oracle_with_slippage_fee_and_prior_fill(self):
        rng = Random(100902)
        for _ in range(120):
            budget = rng.randrange(3, 18)
            debit = rng.randrange(1, budget + 1)
            credit = rng.randrange(0, 40)
            n = rng.randrange(2, 5)
            quotes = [QuoteBound(chr(65+i), rng.randrange(200_000, 800_001),
                                 rng.randrange(0, 1000), rng.randrange(0, 15000),
                                 0, budget) for i in range(n)]
            fills = [FixtureFill("r1", "A", debit, credit)]
            result = reprice_fixture(quotes, fills, budget_cents=budget)
            remaining = budget - debit
            bound = [ceil(Fraction(q.price_micros*(10000+q.adverse_slippage_bps),10000))
                     + q.fee_ceiling_micros for q in quotes]
            target = max(min((credit if i == 0 else 0) +
                             int(Fraction(a*1_000_000,bound[i])) - budget
                             for i,a in enumerate(allocation))
                         for allocation in product(range(remaining+1), repeat=n)
                         if sum(allocation) == remaining)
            self.assertEqual(result.worst_covered_net_cents,target)
            self.assertEqual(sum(r[1] for r in result.rows),remaining)
            self.assertEqual(result.uncovered_net_cents,-budget)
            self.assertFalse(result.execution_permitted)
            self.assertEqual(reprice_fixture(quotes[::-1],fills,budget_cents=budget),result)

    def test_rejects_missing_cost_and_duplicate_or_unattributable_fills(self):
        a,b = (QuoteBound(key,500_001,1,1,0,10) for key in ("A","B"))
        fill = FixtureFill("r1","A",2,4)
        for quotes,fills in (([replace(a,fee_ceiling_micros=None),b],[]),
                             ([replace(a,adverse_slippage_bps=None),b],[]),
                             ([a,b],[fill,fill]), ([a,b],[replace(fill,outcome="C")]),
                             ([a,b],[replace(fill,debit_cents=12)]),
                             ([a,b],[replace(fill,payout_floor_cents=-1)]),
                             ([a,replace(b,outcome="A")],[])):
            with self.subTest(quotes=quotes,fills=fills), self.assertRaises(ValueError):
                reprice_fixture(quotes,fills,budget_cents=10)

    def test_exact_budget_consumed_after_partial_observations(self):
        qs = [QuoteBound(key,500_000,0,0,0,10) for key in ("A","B")]
        fills = [FixtureFill("r1","A",2,4),FixtureFill("r2","B",8,16)]
        result = reprice_fixture(qs,fills,budget_cents=10)
        self.assertEqual(result.rows,(("A",0,-6),("B",0,6)))
        self.assertEqual(result.uncovered_net_cents,-10)
