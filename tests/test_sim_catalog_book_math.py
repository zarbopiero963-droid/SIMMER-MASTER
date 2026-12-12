from fractions import Fraction
import unittest

from simmer_master.sim_catalog_book_math import project_book


def case(**kwargs):
    return project_book(**(dict(venue="demo", market_id="sample", outcome_id="synthetic_outcome",
        book_side="asks", price_unit="unit_claim_fraction", size_unit="shares",
        notional_unit="hypothetical_currency", levels=[
            {"price":"0.4","shares":"3"}, {"price":"0.6","shares":"2"}],
        observed_at_ms=101, as_of_ms=111, max_age_ms=10, source_attested=True,
        stake_unit="shares", stake="4") | kwargs))


def ratio(result, field):
    d = result[field]
    return Fraction(int(d["numerator"]), int(d["denominator"]))


class BookProjectionTests(unittest.TestCase):
    def test_share_weighted_asks(self):
        r = case()
        self.assertEqual(r["status"], "MODELLED_FULL")
        self.assertEqual(ratio(r,"weighted_price"), Fraction(9,20))
        self.assertEqual(ratio(r,"adverse_price_difference"), Fraction(1,20))
        self.assertEqual(ratio(r,"modelled_notional"), Fraction(9,5))

    def test_bid_shortfall_and_side_specific_adverse_difference(self):
        r = case(book_side="bids", levels=[{"price":"0.6","shares":"1"},
                                           {"price":"0.4","shares":"2"}], stake="7")
        self.assertEqual(r["status"], "MODELLED_PARTIAL")
        self.assertEqual(ratio(r,"unfilled_stake"), 4)
        self.assertEqual(ratio(r,"weighted_price"), Fraction(7,15))
        self.assertEqual(ratio(r,"adverse_price_difference"), Fraction(2,15))

    def test_exact_notional_and_finite_depth(self):
        r = case(stake_unit="notional", stake="1", levels=[{"price":"0.3","shares":"6"}])
        self.assertEqual(ratio(r,"modelled_shares"), Fraction(10,3))
        self.assertEqual(ratio(r,"modelled_notional"), 1)
        r = case(stake_unit="notional", stake="5")
        self.assertEqual(ratio(r,"modelled_notional"), Fraction(12,5))
        self.assertEqual(ratio(r,"unfilled_stake"), Fraction(13,5))

    def test_unattested_stale_and_verified_empty_are_distinct(self):
        for args, status in [({"source_attested":False}, "UNATTESTED"),
                             ({"as_of_ms":112}, "STALE"),
                             ({"levels":[]}, "EMPTY_BOOK")]:
            r = case(**args)
            self.assertEqual(r["status"], status)
            self.assertIsNone(r["weighted_price"])
            self.assertEqual(r["hypothetical_only"], True)
        self.assertEqual(ratio(case(levels=[]),"unfilled_stake"), 4)
        self.assertIsNone(case(as_of_ms=112)["unfilled_stake"])

    def test_rejects_bad_inputs_and_tail_beyond_stake(self):
        for args in ({"stake":"1e-2"}, {"stake":.1}, {"stake":"0"}, {"as_of_ms":99},
                     {"size_unit":"unknown"}, {"stake_unit":"EUR"}, {"outcome_id":""},
                     {"book_side":"asks","stake":"1","levels":[{"price":"0.4","shares":"10"},
                                                               {"price":"0.4","shares":"1"}]}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                case(**args)
