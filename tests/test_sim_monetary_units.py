"""Offline qualification for explicit dimensional amounts."""
from fractions import Fraction as F
import unittest

from simmer_master.sim_monetary_units import (
    Amount, Denomination as D, Unit as U, QualifiedConversion, QualifiedFee, convert, cost_breakdown,
)


class MonetaryTests(unittest.TestCase):
    def setUp(self):
        self.pusd = D(U.PUSD)
        self.usd = D(U.USD)
        self.sim = D(U.SIM)
        self.yes = D(U.OUTCOME_SHARES, "market:YES")
        self.no = D(U.OUTCOME_SHARES, "market:NO")
        self.normalized = D(U.NORMALIZED_CLAIM_NOTIONAL, "market:quote-basis")
        self.context = "market:snapshot-1"

    def test_exact_decimal_wire_and_same_unit_arithmetic(self):
        a = Amount.from_decimal("0.100000000000000001", self.pusd)
        b = Amount.from_decimal("0.2", self.pusd)
        self.assertEqual((a+b).value, F(300000000000000001,10**18))
        self.assertEqual((a-b).value, F(-99999999999999999,10**18))
        self.assertEqual(b.wire(), dict(numerator="1",denominator="5",unit="pUSD",scope=None))
        for bad in (0.25, 4, "1e2", "1.1234567890123456789", "+1", "01", " 1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Amount.from_decimal(bad, self.pusd)

    def test_no_mixed_units_or_instrument_aliases(self):
        units = self.pusd,self.usd,self.sim,self.yes,self.no,self.normalized,D(U.NORMALIZED_CLAIM_NOTIONAL,"market2")
        for a in units:
            for b in units:
                x,y = Amount(F(1),a),Amount(F(2),b)
                if a != b:
                    with self.subTest(a=a,b=b), self.assertRaises(ValueError):
                        _ = x+y
                    with self.subTest(a=a,b=b), self.assertRaises(ValueError):
                        _ = x-y
                    with self.subTest(a=a,b=b), self.assertRaises(ValueError):
                        convert(x,b)
        for tag in (U.OUTCOME_SHARES,U.NORMALIZED_CLAIM_NOTIONAL):
            with self.assertRaises(ValueError):
                D(tag)
        with self.assertRaises(ValueError):
            D("USD")

    def test_qualified_conversion_requires_exact_direction_context_and_time(self):
        amount = Amount(F(2),self.pusd)
        rule = QualifiedConversion(self.pusd,self.usd,F(199,200),self.context,100,200,"a"*64)
        self.assertEqual(convert(amount,self.usd,rule=rule,context=self.context,as_of_ms=100),
                         Amount(F(199,100),self.usd))
        self.assertIs(convert(amount,self.pusd),amount)
        for context,ms,source,target in ((self.context,200,amount,self.usd),
            (self.context,99,amount,self.usd),("different",100,amount,self.usd),
            (self.context,100,Amount(F(2),self.usd),self.pusd),(self.context,100,amount,self.sim)):
            with self.subTest(context=context,ms=ms,target=target), self.assertRaises(ValueError):
                convert(source,target,rule=rule,context=context,as_of_ms=ms)

    def test_fee_unknown_not_zero_and_slippage_not_charged_twice(self):
        gross,slippage = Amount(F(11,10),self.normalized),Amount(F(1,10),self.normalized)
        def model(side, fee=None, slip=slippage):
            return cost_breakdown(side=side,gross=gross,context=self.context,adverse_slippage=slip,fee=fee)
        for side, expected in (("asks",F(23,20)),("bids",F(21,20))):
            unknown=model(side)
            self.assertIsNone(unknown.net)
            self.assertIsNone(unknown.fee)
            self.assertEqual(unknown.adverse_slippage,slippage)
            documented=QualifiedFee(Amount(F(1,20),self.normalized),self.context,"1"*64,"2"*64)
            self.assertEqual(model(side,documented).net.value,expected)
            explicit_zero=QualifiedFee(Amount(F(0),self.normalized),self.context,"1"*64,"2"*64)
            self.assertEqual(model(side,explicit_zero).net,gross)
            self.assertIsNone(model(side,documented,slip=None).adverse_slippage)
        for wrong in (QualifiedFee(Amount(F(0),self.pusd),self.context,"1"*64,"2"*64),
            QualifiedFee(Amount(F(0),self.normalized),"other:snapshot","1"*64,"2"*64)):
            with self.assertRaises(ValueError):
                model("asks",wrong)
        with self.assertRaises(ValueError):
            QualifiedFee(Amount(F(0),self.normalized),self.context,"unverified","2"*64)
