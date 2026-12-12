from datetime import datetime, timedelta, timezone
import unittest

from simmer_master.risk.monitors import observe_fixture_position
from simmer_master.risk.policy import RiskRefusal


NOW = datetime(2026, 12, 4, tzinfo=timezone.utc)
BASE = dict(currency="SIM", filled_shares_micros=2_000_000, quote_depth_micros=2_000_000,
            bid_micros=450_000, basis_cents=100, fee_ceiling_cents=10, exposure_cap_cents=100,
            stop_loss="0.2", take_profit="0.5", halted=False, venue="sim",
            agent="agent-a", market="market-a", side="no", expected_agent="agent-a",
            expected_market="market-a", expected_side="no", observed_at=NOW, now=NOW)


class FixtureRiskTests(unittest.TestCase):
    def test_exact_fee_threshold_and_no_send(self):
        for inputs, net, trigger in (({}, 80, "stop_loss"),
                                      (dict(fee_ceiling_cents=9),81,"none"),
                                      (dict(bid_micros=800_000),150,"take_profit"),
                                      (dict(bid_micros=799_999),149,"none"),
                                      (dict(halted=True),80,"none")):
            result = observe_fixture_position(**(BASE | inputs))
            self.assertEqual((result["net_proceeds_floor_cents"],result["trigger"]),(net,trigger))
            for k in ("filled","dispatched","provider_monitor_verified"):
                self.assertIs(result[k],False)

    def test_scope_units_limits_freshness_and_no_assumed_fee(self):
        for inputs in (dict(currency="USD"), dict(venue="polymarket"),
                       dict(expected_agent="other"), dict(expected_side="yes"), dict(expected_market="other"),
                       dict(quote_depth_micros=1_999_999), dict(exposure_cap_cents=99),
                       dict(fee_ceiling_cents=None), dict(fee_ceiling_cents=91),
                       dict(bid_micros=True), dict(observed_at=NOW-timedelta(seconds=31)),
                       dict(observed_at=NOW+timedelta(microseconds=1))):
            with self.subTest(inputs=inputs), self.assertRaises(RiskRefusal):
                observe_fixture_position(**(BASE | inputs))

    def test_zero_proceeds_only_when_explicit_and_no_fee(self):
        result=observe_fixture_position(**(BASE | dict(bid_micros=0,fee_ceiling_cents=0,
                                                      stop_loss="1")))
        self.assertEqual((result["net_proceeds_floor_cents"],result["trigger"]),(0,"stop_loss"))
