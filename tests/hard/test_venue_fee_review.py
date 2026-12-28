from fractions import Fraction
import unittest

from simmer_master.execution.fee_review import kalshi_fill_before_rebate,venue_fee_component


class OfflineVenueFeeTest(unittest.TestCase):
    def fee(self,**change):
        return venue_fee_component(**(dict(venue="polymarket",market_ref="synthetic",maker_taker="taker",
                                         shares="100",price="0.50",market_rate="0.05")|change))

    def test_document_example_and_symmetric_fee_not_proportional_stake(self):
        for price,expected in (("0.30",Fraction("1.05")),("0.50",Fraction("1.25")),("0.70",Fraction("1.05"))):
            result=self.fee(price=price)
            self.assertEqual(result.exact_model_fee,expected)
            self.assertIsNone(result.billed_fee)
            self.assertEqual(result.currency,"USDC")
        self.assertEqual(self.fee(maker_taker="maker",market_rate="0").exact_model_fee,0)

    def test_no_unknown_fee_defaults_or_cross_venue_scale(self):
        for change in (dict(market_rate=None),dict(market_rate="NaN"),dict(market_rate="0.01",maker_taker="maker"),
                       dict(price="1.001"),dict(shares=True),dict(venue="unknown"),dict(market_ref=" ")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.fee(**change)
        sim=self.fee(venue="offline_sim",maker_taker="lmsr",market_rate=None)
        self.assertEqual((sim.currency,sim.exact_model_fee),("SIM",0))

    def test_kalshi_base_rounding_buy_sell_and_membership(self):
        base=self.fee(venue="kalshi",shares="2",price="0.3333",market_rate="0.07")
        self.assertEqual(base.exact_model_fee,Fraction("0.0311095554"))
        for side,amount in (("buy",Fraction("-0.6666")),("sell",Fraction("0.6666"))):
            for member,quantum in (("direct_1e4_usd",Fraction(".0001")),("non_direct_cent",Fraction(".01"))):
                with self.subTest(side=side,member=member):
                    aligned=kalshi_fill_before_rebate(component=base,signed_gross=amount,member_precision=member)
                    self.assertEqual(aligned.trade_fee,Fraction(".031110"))
                    self.assertEqual((aligned.before_rebate_balance_change/quantum).denominator,1)
                    self.assertGreaterEqual(aligned.rounding_adjustment,0)
                    self.assertLess(aligned.rounding_adjustment,quantum)
                    self.assertEqual(aligned.before_rebate_balance_change,
                                     amount-aligned.trade_fee-aligned.rounding_adjustment)
                    self.assertIsNone(aligned.net_after_rebate)
        with self.assertRaises(ValueError):
            kalshi_fill_before_rebate(component=base,signed_gross=Fraction(0),member_precision=None)
