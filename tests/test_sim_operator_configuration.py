"""Trusted config ingress does not open a provider transport or choose a default."""
import unittest
from unittest.mock import Mock, patch

import httpx

from simmer_master.execution.sim_order import (
    Order, ProviderSimPost, SimOrders, SimPost, export_sim_operator_config, parse_sim_operator_config,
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

    def test_import_legacy_and_export_canonical_v1_without_authority(self):
        for raw in (CONFIG, b'{"mode":"SIM","venue":"sim","limits":{}}'):
            parsed = parse_sim_operator_config(raw)
            exported = export_sim_operator_config(parsed)
            self.assertIn(b'"schema_version":"1"', exported)
            self.assertEqual(parse_sim_operator_config(exported), parsed)
            self.assertEqual(export_sim_operator_config(parse_sim_operator_config(exported)), exported)
            self.assertNotIn(b"provider_verified", exported)
        with self.assertRaises(ValueError):
            export_sim_operator_config({"max_buy_sim": "10"})

    def test_rejects_unknown_invalid_and_duplicate_versions(self):
        for suffix in (b',"schema_version":"2"}', b',"schema_version":null}',
                       b',"schema_version":1}', b',"schema_version":"1","schema_version":"1"}'):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                parse_sim_operator_config(CONFIG[:-1] + suffix)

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
        # Two refusals at the first account-settings read, before identity,
        # journal or trade transport: an HTTP refusal (PR #96) and the LIVE
        # flag echoed by account settings (PR #99 hard block).
        live_on = b'{"trading_paused":true,"sdk_real_trading_enabled":true}'
        for name, response in (
                ("http_403", lambda: httpx.Response(403, json={"detail": "fixture refusal"})),
                ("live_flag_true", lambda: httpx.Response(200, stream=httpx.ByteStream(live_on),
                                                          headers={"Content-Type": "application/json"}))):
            with self.subTest(name):
                identity = Mock()
                journal = Mock()
                service = self.make_order(CONFIG, post=ProviderSimPost(), journal=journal, identity=identity)
                seen = []

                def denied(req, response=response):
                    seen.append((req.method, str(req.url)))
                    return response()
                with patch("httpx.AsyncHTTPTransport") as transport, patch(
                        "httpx.HTTPTransport", return_value=httpx.MockTransport(denied)):
                    with self.assertRaises(ProviderError) as err:
                        service.call(**REQUEST)
                self.assertEqual(err.exception.code, "BLOCKED_AUTHORIZATION")
                if name == "http_403":
                    self.assertEqual((err.exception.phase, err.exception.status), ("local_preflight", None))
                transport.assert_not_called()
                self.assertEqual(seen, [("GET", "https://api.simmer.markets/api/sdk/user/settings")])
                identity.assert_not_called()
                self.assertEqual(journal.mock_calls, [])
