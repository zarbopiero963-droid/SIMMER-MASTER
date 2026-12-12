from fractions import Fraction as F
import unittest
from simmer_master.sim_catalog_book_math import project_book

class BookMathMatrix(unittest.TestCase):
    def test_explicit_dimensions(self):
        for outcome in ("YES", "NO"):
            for side, prices, total, full_q, full_n, notional_q, best in (
                ("asks", ("0.2", "0.5"), "1.4", "3", "0.9", "2.6", "0.2"),
                ("bids", ("0.8", "0.5"), "2.6", "3", "2.1", "3", "0.8"),
            ):
                rows = [{"price": p, "shares": "2"} for p in prices]
                for unit, req, q, n, short in (
                    ("shares", "3", full_q, full_n, "0"),
                    ("shares", "6", "4", total, "2"),
                    ("notional", "0.7" if side == "asks" else "2.1", notional_q, "0.7" if side == "asks" else "2.1", "0"),
                    ("notional", "3", "4", total, "1.6" if side == "asks" else "0.4"),
                ):
                    for condition in ("fresh", "empty", "stale", "unattested"):
                        with self.subTest(outcome=outcome, side=side, unit=unit, req=req, condition=condition):
                            value = project_book(venue="polymarket", market_id="fixture", outcome_id=outcome,
                                book_side=side, price_unit="unit_claim_fraction", size_unit="shares",
                                notional_unit="claim_notional_unit", stake_unit=unit, stake=req,
                                levels=[] if condition=="empty" else rows, observed_at_ms=101,
                                as_of_ms=112 if condition=="stale" else 111, max_age_ms=10,
                                source_attested=condition!="unattested")
                            def compare(name, expected):
                                item=value[name]
                                self.assertEqual(None if item is None else F(int(item["numerator"]), int(item["denominator"])), expected)
                            self.assertEqual(value["outcome_id"],outcome)
                            self.assertEqual(value["stake_unit"],unit)
                            self.assertEqual(value["notional_unit"],"claim_notional_unit")
                            self.assertTrue(value["hypothetical_only"])
                            self.assertFalse(value["commission_included"])
                            compare("requested_stake",F(req))
                            if condition=="fresh":
                                self.assertEqual(value["status"],"MODELLED_PARTIAL" if F(short) else "MODELLED_FULL")
                                quant, gross, ref = F(q), F(n), F(best)
                                pivot=gross/quant
                                diff=abs(pivot-ref)
                                for k,x in {"visible_shares_total":4,"visible_notional_total":F(total),
                                    "modelled_shares":quant,"modelled_notional":gross,"unfilled_stake":F(short),
                                    "reference_price":ref,"weighted_price":pivot,"adverse_price_difference":diff,
                                    "adverse_price_percent":100*diff/ref}.items():
                                    compare(k,x)
                            else:
                                self.assertEqual(value["status"], "EMPTY_BOOK" if condition=="empty" else condition.upper())
                                self.assertEqual(value["levels_used"],0)
                                for k in ("visible_shares_total","visible_notional_total","modelled_shares","modelled_notional","unfilled_stake",
                                    "reference_price","weighted_price","adverse_price_difference","adverse_price_percent"):
                                    compare(k,(F(req) if k=="unfilled_stake" else 0) if condition=="empty" and k not in
                                        ("reference_price","weighted_price","adverse_price_difference","adverse_price_percent") else None)

