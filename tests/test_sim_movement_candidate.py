import unittest
from dataclasses import replace
from decimal import Decimal as D
from simmer_master.execution.sim_movement import SimMovement, verify_movement


class SimMovementTests(unittest.TestCase):
    def test_buy_and_invalid_movements(self):
        m = SimMovement("t", "a", "m", "yes", "buy", "sim", D("2.5"), D("-1.05"), D(".05"))
        args = dict(expected_trade_id="t", expected_agent_id="a", expected_market_id="m",
                    expected_side="yes", expected_action="buy", balance_before=D("10"),
                    balance_after=D("8.95"), shares_before=D("0"), shares_after=D("2.5"),
                    ledger_occurrences=1)
        self.assertTrue(verify_movement(m, **args))
        for changes in (dict(venue="polymarket"), dict(agent_id="other"), dict(trade_id="other"),
                        dict(shares=D("NaN")), dict(fee=D("-1")), dict(cash_delta=D("-2"))):
            with self.subTest(changes=changes):
                self.assertFalse(verify_movement(replace(m, **changes), **args))
        for changes in (dict(ledger_occurrences=2), dict(balance_after=D("9")),
                        dict(shares_after=D("3")), dict(expected_market_id="other")):
            with self.subTest(changes=changes):
                self.assertFalse(verify_movement(m, **(args | changes)))

    def test_sell(self):
        m = SimMovement("t", "a", "m", "no", "sell", "sim", D("2"), D("1.2"), D(".1"))
        self.assertTrue(verify_movement(m, expected_trade_id="t", expected_agent_id="a",
                        expected_market_id="m", expected_side="no", expected_action="sell",
                        balance_before=D("10"), balance_after=D("11.2"),
                        shares_before=D("3"), shares_after=D("1"), ledger_occurrences=1))
