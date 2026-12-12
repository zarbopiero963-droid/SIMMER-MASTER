from fractions import Fraction as F
import unittest

from simmer_master.sim_catalog_book_math import project_book
from simmer_master.sim_catalog_venue_money import BookEvidenceKey, ObservedFeeCurve, project_money
from simmer_master.sim_monetary_units import Unit


class VenueMoneyTests(unittest.TestCase):
    key = BookEvidenceKey("market", "NO", "a"*64)
    levels = [{"price":"0.4","shares":"1"}, {"price":"0.5","shares":"1"}]

    def model(self, **kw):
        arguments = dict(venue="polymarket", market_id="market", outcome_id="NO",
                         book_side="asks", price_unit="unit_claim_fraction", size_unit="shares",
                         notional_unit="claim_notional_unit", levels=self.levels,
                         observed_at_ms=110, as_of_ms=111, max_age_ms=10,
                         source_attested=True, stake_unit="shares", stake="3")
        return project_book(**(arguments | kw))

    def rule(self, **kw):
        return ObservedFeeCurve(**(dict(book=self.key, unit=Unit.PUSD, rate=F(3,100),
            exponent=2, source_sha256="b"*64, formula_source_sha256="c"*64,
            formula="polymarket_v2_rate_power_pretrade") | kw))

    def check_ratio(self, obj, key, expected, unit):
        value=obj[key]
        self.assertEqual(value["unit"],unit)
        self.assertEqual(F(int(value["numerator"]),int(value["denominator"])),expected)

    def test_partial_gross_and_slippage_without_usd_assumption(self):
        value=project_money(book_key=self.key,model=self.model(),levels=self.levels)
        self.check_ratio(value,"gross",F(9,10),"claim_notional_unit")
        self.check_ratio(value,"adverse_slippage",F(1,10),"claim_notional_unit")
        self.assertEqual(value["gross"]["scope"],"market:NO")
        for field in ("fee","net","unrounded_fee_estimate"):
            self.assertIsNone(value[field])

    def test_market_bound_per_level_fee_theoretical_only(self):
        # 0.03 x (0.24^2 + 0.25^2) = 0.003603 token units, before rounding.
        value=project_money(book_key=self.key,model=self.model(),levels=self.levels,observed_fee_curve=self.rule())
        self.check_ratio(value,"unrounded_fee_estimate",F(3603,1000000),"pUSD")
        self.assertIsNone(value["fee"])
        self.assertIsNone(value["net"])
        wrong=self.rule(book=BookEvidenceKey("market","YES","a"*64))
        value=project_money(book_key=self.key,model=self.model(),levels=self.levels,observed_fee_curve=wrong)
        self.assertIsNone(value["unrounded_fee_estimate"])
        for kw in (dict(rate=.03),dict(exponent=F(1,2)),dict(exponent=17),
                   dict(formula="not-pinned"),dict(unit=Unit.USD)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.rule(**kw)

    def test_fractional_bids_and_exact_shortfall(self):
        levels=list(reversed(self.levels))
        value=project_money(book_key=self.key,model=self.model(book_side="bids",levels=levels,
            stake_unit="notional",stake="0.7"),levels=levels,observed_fee_curve=self.rule())
        self.check_ratio(value,"gross",F(7,10),"claim_notional_unit")
        self.check_ratio(value,"adverse_slippage",F(1,20),"claim_notional_unit")
        self.check_ratio(value,"unrounded_fee_estimate",F(2739,1000000),"pUSD")

    def test_missing_stale_empty_and_tampered_results(self):
        for model in (self.model(as_of_ms=121),self.model(source_attested=False)):
            value=project_money(book_key=self.key,model=model,levels=self.levels,observed_fee_curve=self.rule())
            self.assertTrue(all(value[x] is None for x in ("gross","adverse_slippage","fee","net","unrounded_fee_estimate")))
        value=project_money(book_key=self.key,model=self.model(levels=[]),levels=[],observed_fee_curve=self.rule())
        self.check_ratio(value,"gross",F(0),"claim_notional_unit")
        self.assertIsNone(value["unrounded_fee_estimate"])
        model=self.model()
        for bad in (model | {"outcome_id":"YES"}, model | {"modelled_notional":{"numerator":"1","denominator":"1"}}):
            with self.assertRaises(ValueError):
                project_money(book_key=self.key,model=bad,levels=self.levels)
