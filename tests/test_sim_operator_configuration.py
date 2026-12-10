"""Trusted config ingress does not open a provider transport or choose a default."""
import unittest
from unittest.mock import Mock, patch

import httpx

from simmer_master.execution.sim_order import (
    Order, ProviderSimPost, SimOrders, SimPost, parse_sim_operator_config,
)
from simmer_master.rest_reads import ProviderError

CONFIG = b'{"mode":"SIM","venue":"sim","limits":{"max_buy_sim":"10","max_sell_shares":"100"}}'
REQUEST = dict(market_id="fixture-market", action="buy", side="yes", venue="sim",
               dry_run=False, idempotency_key="fixture-config-0001", amount="11")


class SimOperatorConfiguration(unittest.TestCase):
    def make_order(self, config, *, post, journal, identity):
        return SimOrders.from_operator_config(config, journal=journal, pin="fixture-agent",
                                              api_key="fixture-token", identity=identity,
                                              permit=Order.parse(REQUEST), post=post)

    def test_explicit_mode_and_separate_units(self):
        parsed = parse_sim_operator_config(CONFIG)
        self.assertEqual((parsed.max_buy_sim, parsed.max_sell_shares), ("10", "100"))
        empty_limits = parse_sim_operator_config(b'{"mode":"SIM","venue":"sim","limits":{}}')
        self.assertIsNone(empty_limits.max_sell_shares)

    def test_ambiguous_malformed_or_unauthorized_configuration_is_denied(self):
        for raw in (
            b'{"venue":"sim","limits":{}}',
            b'{"mode":"SIM","limits":{}}',
            b'{"mode":"LIVE","venue":"kalshi","limits":{}}',
            b'{"mode":"SIM","venue":"polymarket","limits":{}}',
            b'{"mode":"SIM","venue":"sim","limits":{},"provider_verified":true}',
            b'{"mode":"SIM","venue":"sim","limits":{"max_buy_sim":"1","max_buy_sim":"2"}}',
            b'{"mode":"SIM","mode":"LIVE","venue":"sim","limits":{}}',
            b'{"mode":"SIM","venue":"sim","limits":{"max_buy_sim":10}}',
            b'{"mode":"SIM","venue":"sim","limits":{"max_buy_sim":NaN}}',
            b'{' + b' ' * 4096,
            b'\xff',
            '{"mode":"SIM","venue":"sim","limits":{}}',
        ):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, "Invalid SIM operator configuration"):
                parse_sim_operator_config(raw)

    def test_configured_cap_is_enforced_by_order_adapter_before_effects(self):
        wire = Mock()
        journal = Mock()
        identity = Mock()
        service = self.make_order(CONFIG, post=SimPost(transport=httpx.MockTransport(wire)),
                                  journal=journal, identity=identity)
        with self.assertRaises(ProviderError) as err:
            service.call(**REQUEST)
        self.assertEqual(err.exception.code, "POLICY_DENIED")
        wire.assert_not_called()
        identity.assert_not_called()
        self.assertEqual(journal.mock_calls, [])

    def test_config_cannot_authorize_provider_transport(self):
        identity = Mock()
        journal = Mock()
        service = self.make_order(CONFIG, post=ProviderSimPost(), journal=journal, identity=identity)
        with patch("httpx.AsyncHTTPTransport") as transport:
            with self.assertRaises(ProviderError) as err:
                service.call(**REQUEST)
        self.assertEqual(err.exception.code, "BLOCKED_AUTHORIZATION")
        transport.assert_not_called()
        identity.assert_not_called()
        self.assertEqual(journal.mock_calls, [])
