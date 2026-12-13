"""Offline recovery analysis; historical wire values are not new provider calls."""
from decimal import Decimal, localcontext
from fractions import Fraction
import unittest

from simmer_master.settlement_sim import SimAccountingSnapshot, compare_sim_close_quantities
from simmer_master.sim_monetary_units import Amount, Denomination, Unit

SCOPE = "1" * 64
POSITION = "simpos_" + "2" * 64
SHARES = Denomination(Unit.OUTCOME_SHARES, POSITION)


def shares(text):
    return None if text is None else Amount.from_decimal(text, SHARES)


def snapshot(holding):
    return SimAccountingSnapshot(SCOPE, POSITION, None, shares(holding))


class SimCloseQuantityCheckTest(unittest.TestCase):
    def compare(self, buy, holding, request, sold, after=None):
        return compare_sim_close_quantities(
            snapshot(holding), snapshot(after), buy_fill=shares(buy), requested=shares(request),
            sell_fill=shares(sold),
        )

    def assert_deltas(self, outcome, expected):
        values = (outcome.reported_buy_minus_visible_before, outcome.visible_before_minus_requested,
                  outcome.requested_minus_reported_sold, outcome.reported_buy_minus_reported_sold)
        self.assertEqual(tuple(x.value for x in values), tuple(Fraction(x) for x in expected))
        self.assertEqual(values[0] + values[1] + values[2], values[3])

    def test_piero_rest_reported_cycle_separates_request_from_provider_fill(self):
        # MASTER CONTROL #88, 7663077864. Historical public evidence, no IDs or account credentials.
        with localcontext() as ctx:
            ctx.prec = 3
            proof = self.compare("1.3889101367455563", "1.3889101367", "1.3889101367",
                                 "1.3889088121320747")
        self.assert_deltas(proof, ("0.0000000000455563", "0", "0.0000013245679253",
                                  "0.0000013246134816"))
        self.assertIsNone(proof.reported_close_quantity_matches)

    def test_piero_sdk_reported_cycle_distinguishes_floor_from_smaller_fill(self):
        # MASTER CONTROL #88, 7670230021 + 7670360011. History attribution, never an SDK HTTP ACK.
        proof = self.compare("2.926165620680303", "2.9261656207", "2.92616", "2.9261572093963624")
        self.assert_deltas(proof, ("-0.000000000019697", "0.0000056207", "0.0000027906036376",
                                  "0.0000084112839406"))
        self.assertIsNone(proof.reported_close_quantity_matches)
        self.assertLess(proof.reported_buy_minus_visible_before.value, Decimal(0))

    def test_explicit_zero_and_exact_visible_quantities_are_required(self):
        self.assertIsNone(self.compare("4", "4", "4", "4").reported_close_quantity_matches)
        self.assertTrue(self.compare(None, "4", "4", "4", "0").reported_close_quantity_matches)
        self.assertFalse(self.compare("4", "4", "4", "3.999", "0").reported_close_quantity_matches)
        self.assertFalse(self.compare("4", "4", "4", "4", "0.1").reported_close_quantity_matches)
        self.assertFalse(self.compare("4", "4", "3", "4", "0").reported_close_quantity_matches)
        self.assertIsNone(self.compare("4", "4", "4", None, "0").reported_close_quantity_matches)

    def test_anomalous_signed_deltas_are_not_clipped(self):
        proof = self.compare("4", "4", "4.01", "4.02", "0")
        self.assert_deltas(proof, ("0", "-0.01", "-0.01", "-0.02"))
        self.assertFalse(proof.reported_close_quantity_matches)

    def test_cross_position_and_invalid_amount_fail_closed(self):
        request = shares("1")
        for after in (SimAccountingSnapshot("3"*64, POSITION, None, None),
                      SimAccountingSnapshot(SCOPE, "simpos_"+"4"*64, None, None)):
            with self.assertRaises(ValueError):
                compare_sim_close_quantities(snapshot("1"), after, buy_fill=None,
                                             requested=request, sell_fill=request)
        for fill in (shares("-1"), shares("0"), 1.0, Amount.from_decimal("1", Denomination(Unit.SIM))):
            with self.assertRaises(ValueError):
                compare_sim_close_quantities(snapshot("1"), snapshot("0"), buy_fill=None,
                                             requested=request, sell_fill=fill)
