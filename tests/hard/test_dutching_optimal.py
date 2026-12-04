"""Independent exhaustive comparison for bounded offline portfolios."""
from fractions import Fraction
from itertools import product
import random
import unittest

from simmer_master.execution.dutching_optimal import Leg,maximize_worst_payout


def brute(legs,budget,sunk):
    values=[]
    for stakes in product(*(range(leg.minimum_cents,min(leg.capacity_cents,budget)+1) for leg in legs)):
        if sum(stakes)!=budget:
            continue
        pnl=[leg.confirmed_credit_cents+int(Fraction(a*10**6,leg.upper_unit_cost_micros))-budget-sunk
             for leg,a in zip(legs,stakes)]
        values.append(min(pnl))
    return max(values) if values else None


class ExactPortfolioTest(unittest.TestCase):
    def calc(self,legs,budget,sunk=0,coverage="exhaustive_fixture"):
        return maximize_worst_payout(legs,remaining_cents=budget,spent_cents=sunk,coverage=coverage)

    def test_independent_exhaustion_small_bounded_models(self):
        randomizer=random.Random(38491)
        successes=0
        for seq in range(120):
            n=2+seq%4
            budget=randomizer.randint(4,17)
            sunk=0 if seq%2 else 4
            legs=[Leg(f"x{i}",randomizer.randint(2,20)*100_000,randomizer.randint(0,1),
                      randomizer.randint(2,9),randomizer.randint(0,8) if sunk else 0)
                  for i in range(n)]
            expected=brute(legs,budget,sunk)
            with self.subTest(case=seq):
                if expected is None:
                    with self.assertRaises(ValueError):
                        self.calc(legs,budget,sunk)
                else:
                    actual=self.calc(legs,budget,sunk)
                    self.assertEqual(actual.worst_covered_net_cents,expected)
                    self.assertEqual(sum(r[1] for r in actual.rows),budget)
                    self.assertEqual(actual,self.calc(legs[::-1],budget,sunk))
                    successes+=1
        self.assertGreater(successes,80)

    def test_hundred_sim_against_all_two_leg_allocations(self):
        legs=[Leg("0-0",440_000,10,10_000,0),Leg("1-0",575_000,10,10_000,0)]
        budget=10_000
        # This independent single split enumeration never calls the production search.
        all_split_min=max(min(n*1000//440,(budget-n)*1000//575)-budget for n in range(10,budget-9))
        opt=self.calc(legs,budget,coverage="uncovered_possible")
        self.assertEqual(opt.worst_covered_net_cents,all_split_min)
        self.assertEqual(opt.uncovered_net_cents,-10_000)
        self.assertFalse(opt.execution_permitted)

    def test_permanent_counterexample_at_100_sim(self):
        prices=[533000,532000,581000,69000]
        legacy=[3108,3102,3388,402]  # fractional then largest-remainder heuristic
        self.assertEqual(min(a*1_000_000//p for a,p in zip(legacy,prices))-10_000,-4174)
        opt=self.calc([Leg(str(i),p,1,10000,0) for i,p in enumerate(prices)],10000)
        self.assertEqual(opt.worst_covered_net_cents,-4171)
        # Exact next gross objective 58.30 requires at least these four stakes.
        self.assertEqual([x[1] for x in opt.rows],[3108,3102,3387,403])
        min_for_next=[3108,3102,3388,403]
        self.assertEqual(sum(min_for_next),10001)
        self.assertTrue(all(floor*1_000_000//p>=5830 and (floor-1)*1_000_000//p<5830
                            for floor,p in zip(min_for_next,prices)))

    def test_partial_credits_depth_cap_and_higher_cost_bound(self):
        base=[Leg("0-0",500000,0,9,13),Leg("1-0",400000,1,5,0),Leg("2-0",650000,0,8,2)]
        improved_cost=[base[0],Leg("1-0",600000,1,5,0),base[2]]
        baseline=self.calc(base,10,9)
        tightened=self.calc(improved_cost,10,9)
        self.assertEqual(baseline.worst_covered_net_cents,brute(base,10,9))
        self.assertEqual(tightened.worst_covered_net_cents,brute(improved_cost,10,9))
        self.assertLessEqual(tightened.worst_covered_net_cents,baseline.worst_covered_net_cents)
        self.assertEqual(tightened.committed_cents,19)

    def test_unknown_cost_or_infeasibility_never_falls_back(self):
        known=[Leg("a",500000,1,4,0),Leg("b",400000,1,3,0)]
        for legs,budget,sunk in ((known,8,0),(known,1,0),(known,True,0),(known,-1,0),
                                ([known[0],Leg("b",None,0,3,0)],3,0),
                                ([known[0],Leg("b",400000,0,3,4)],3,0),
                                ([known[0],known[0]],3,0)):
            with self.assertRaises(ValueError):
                self.calc(legs,budget,sunk)
