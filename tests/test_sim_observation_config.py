from datetime import datetime, timedelta, timezone
import unittest

from simmer_master.risk.monitors import SimObservationConfig, observe_fixture_position
from simmer_master.risk.policy import RiskRefusal

POLICY = dict(stop_loss="0.20", take_profit="0.25", halted=False, max_age_seconds=10)
NOW = datetime(2026, 12, 10, tzinfo=timezone.utc)
SCOPE = dict(venue="sim", agent="agent-a", market="market-a", side="yes",
             expected_agent="agent-a", expected_market="market-a", expected_side="yes",
             now=NOW, observed_at=NOW - timedelta(seconds=5))


class SimObservationConfiguration(unittest.TestCase):
    def config(self, **overrides):
        return SimObservationConfig.from_mapping(POLICY | overrides)

    def test_configured_thresholds_and_halt_change_local_decision_only(self):
        local = self.config()
        self.assertEqual(local.evaluate(**SCOPE, pnl_ratio="-0.21"),
                         {"trigger": "stop_loss", "filled": False, "dispatched": False})
        self.assertEqual(self.config(stop_loss="0.30").evaluate(**SCOPE, pnl_ratio="-0.21")["trigger"], "none")
        self.assertEqual(local.evaluate(**SCOPE, pnl_ratio="0.25")["trigger"], "take_profit")
        self.assertEqual(self.config(halted=True).evaluate(**SCOPE, pnl_ratio="0.25")["trigger"], "none")

    def test_configured_freshness_and_scope_reject_unsafe_observations(self):
        for overrides in ({"observed_at": NOW - timedelta(seconds=11)},
                          {"observed_at": NOW + timedelta(seconds=1)},
                          {"venue": "live"}, {"market": "market-b"}):
            with self.subTest(overrides=overrides), self.assertRaises(RiskRefusal):
                self.config().evaluate(**(SCOPE | overrides), pnl_ratio="-0.21")
        obs = SCOPE | {"observed_at": NOW - timedelta(seconds=11)}
        self.assertEqual(self.config(max_age_seconds=11).evaluate(**obs, pnl_ratio="-0.21")["trigger"],
                         "stop_loss")

    def test_refuses_missing_unknown_or_invalid_policy(self):
        for config in ({}, POLICY | {"dispatch": True}, POLICY | {"halted": 0},
                       POLICY | {"max_age_seconds": True}, POLICY | {"max_age_seconds": 301},
                       POLICY | {"stop_loss": "0"}, POLICY | {"take_profit": 0.25}):
            with self.subTest(config=config), self.assertRaises(RiskRefusal):
                SimObservationConfig.from_mapping(config)

    def test_existing_fixture_position_consumes_one_policy(self):
        position = SCOPE | dict(currency="SIM", filled_shares_micros=1_000_000,
                                quote_depth_micros=1_000_000, bid_micros=750_000,
                                basis_cents=100, fee_ceiling_cents=0, exposure_cap_cents=100)
        result = observe_fixture_position(**position, config=self.config())
        self.assertEqual((result["trigger"], result["dispatched"]), ("stop_loss", False))
        self.assertEqual(observe_fixture_position(**position, config=self.config(stop_loss="0.30"))["trigger"], "none")
        with self.assertRaisesRegex(RiskRefusal, "do not mix"):
            observe_fixture_position(**position, config=self.config(), halted=True)
