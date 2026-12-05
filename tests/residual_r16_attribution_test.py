from dataclasses import replace
from decimal import Decimal
from fractions import Fraction
import unittest

from simmer_master.execution.combo_attribution import attribute_combo
from simmer_master.markets.combos import Catalog, Leg
from simmer_master.venues.contract_matrix import classify

A, B = ("0x" + a * 64 for a in "ab")
C = Catalog((Leg(A, ("1", "2"), (Decimal(".2"), Decimal(".8"))),
             Leg(B, ("3", "4"), (Decimal(".75"), Decimal(".25")))), None, "local_fixture")
S = [(A, "YES", "1"), (B, "NO", "4")]


def review(catalog=C, selectors=S, **kwargs):
    return attribute_combo(catalog, selectors, **(dict(stake_sim="10.000001", fee_bps=25,
                                                       fee_fixed_micros=7) | kwargs))


class Attribution(unittest.TestCase):
    def test_exact_fees_losses_and_source_not_execution(self):
        r = review()
        self.assertEqual(r, review(selectors=S[::-1]))
        self.assertEqual(r.stake_micros, 10_000_001)
        self.assertEqual(r.modeled_fee_micros, 25_008)
        self.assertEqual(r.modeled_debit_micros, 10_025_009)
        self.assertEqual(r.independent_price, Fraction(1, 20))
        self.assertEqual(r.modeled_net_if_all_win_micros, 189_975_011)
        self.assertEqual(r.modeled_net_otherwise_micros, -10_025_009)
        p = review(replace(C, source="polymarket_rfq_public"))
        self.assertEqual(p.catalog_source, "polymarket_rfq_public")
        self.assertIsNone(p.provider_combo_price)
        self.assertIsNone(p.verified_live_fee)
        self.assertFalse(p.executed)

    def test_unknown_fee_and_cross_side_tokens_are_rejected(self):
        for changes in ({"fee_bps":None}, {"fee_bps":True}, {"fee_fixed_micros":-1},
                        {"selectors":[(A,"YES","2"),S[1]]}, {"selectors":[(A,"YES","3"),S[1]]},
                        {"selectors":[S[0],(A,"NO","2")]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                review(**changes)
        for catalog in (replace(C, legs=(C.legs[0], replace(C.legs[1], tokens=("1","4")))),
                        replace(C, legs=(C.legs[0], C.legs[0])),
                        replace(C, source="provider_fill"),
                        replace(C, legs=(replace(C.legs[0], prices=(Decimal("1e-100000000"),Decimal(".9"))),C.legs[1]))):
            with self.assertRaises(ValueError):
                review(catalog)

    def test_classification_separates_catalog_model_and_unknown_quote(self):
        self.assertEqual(classify("polymarket", "READ", "combo_catalog").lane, "public_read")
        self.assertEqual(classify("polymarket", "SIM", "combo_model").state, "IMPLEMENTED_LOCAL")
        self.assertEqual(classify("polymarket", "READ", "combo_rfq").state, "BLOCKED_PROVIDER_CONTRACT")
        self.assertEqual(classify("polymarket", "LIVE", "combo_submit").state, "BLOCKED_AUTHORIZATION")
        self.assertEqual(classify("polymarket", "SIM", "combo_submit").lane, "denied")
