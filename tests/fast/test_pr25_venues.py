from decimal import Decimal
import unittest

from simmer_master.venues.contract_matrix import classify
from simmer_master.venues.kalshi import review_quote_fixture


class VenueRules(unittest.TestCase):
    def test_explicit_matrix_never_converts_to_live(self):
        for venue in ("hyperliquid", "kalshi"):
            for action in ("order", "submit", "cancel", "approve"):
                for mode in ("SIM", "LIVE", "live", "TESTNET"):
                    self.assertEqual(classify(venue, mode, action).lane, "denied")
        self.assertEqual(classify("hyperliquid", "READ", "order_book").lane, "public_read")
        self.assertEqual(classify("hyperliquid", "SIM", "order_book").lane, "denied")
        self.assertEqual(classify("kalshi", "READ", "quote").lane, "offline_fixture")

    def test_kalshi_inert_exact_projection(self):
        evidence = {"success":True, "in_amount":"15", "out_amount":"30", "price":"0.5000"}
        for action, amount, shares in (("buy", "15", "0"), ("sell", "0", "30")):
            result = review_quote_fixture({"side":"no","action":action,"amount":amount,"shares":shares}, evidence)
            self.assertEqual(result.price_reported, Decimal("0.5"))
            self.assertFalse(result.executed)
            self.assertEqual(result.units, "provider_units_unverified")

    def test_kalshi_reject_secret_context_ambiguity_and_bad_units(self):
        req = {"side":"no","action":"buy","amount":"15","shares":"0"}
        res = {"success":True,"in_amount":"15","out_amount":"30","price":"0.5"}
        for a,b in ((req|{"shares":"1"},res),(req|{"mode":"LIVE"},res),
                    (req,res|{"transaction":"inert"}),(req,res|{"success":1}),
                    (req,res|{"price":"NaN"}),(req,res|{"out_amount":30})):
            with self.subTest(a=a,b=b), self.assertRaises(ValueError):
                review_quote_fixture(a,b)
