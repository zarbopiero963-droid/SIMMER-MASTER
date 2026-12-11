"""Offline qualification for the provider SIM preflight and fixed wire."""
import json
import unittest
from unittest.mock import Mock, patch

import anyio
import httpx

from simmer_master.execution.sim_order import (
    HttpResponse, Order, ProviderSimPost, SimOrders, project, _read_sim_write_settings,
)
from simmer_master.portfolio import PortfolioReads, safe_position_ref
from simmer_master.rest_reads import ProviderError
from simmer_master.settlement_sim import SimClose


def order(action="buy", quantity="1.25", dry_run=False):
    return Order.parse(dict(market_id="market-a", side="yes", action=action,
        venue="sim", dry_run=dry_run, idempotency_key="test-key-00000001",
        **{"amount" if action == "buy" else "shares": quantity}))


class TestProviderSimTransport(unittest.TestCase):
    def setUp(self):
        reader = patch("simmer_master.execution.sim_order._read_sim_write_settings",
                       return_value=({"trading_paused": True}, {}))
        self.settings = reader.start()
        self.addCleanup(reader.stop)

    def test_functional_preflight_admits_only_explicit_same_agent_no_live(self):
        self.settings.return_value = ({"trading_paused": False, "sdk_real_trading_enabled": False,
                                       "wallet_address": None, "deposit_wallet_address": None,
                                       "solana_wallet_address": None, "hyperliquid_wallet_address": None,
                                       "has_legacy_wallet": False, "wallet_uses_deposit_wallet": False},
                                      {"agent_id": "agent-a", "real_trading_enabled": False,
                                       "per_agent_wallet_address": None, "per_agent_deposit_wallet_address": None,
                                       "per_agent_dw_active": None})
        ProviderSimPost().require_lane("agent-a", "fixture-bearer")
        base_settings, base_identity = self.settings.return_value
        without_catalog_wallet = {k: v for k, v in base_settings.items()
                                  if k != "hyperliquid_wallet_address"}
        self.settings.return_value = (without_catalog_wallet, base_identity)
        ProviderSimPost().require_lane("agent-a", "fixture-bearer")
        self.settings.return_value = (base_settings | {"hyperliquid_wallet_address": "fixture"},
                                      base_identity)
        with self.assertRaisesRegex(ProviderError, "wallet metadata"):
            ProviderSimPost().require_lane("agent-a", "fixture-bearer")
        self.settings.return_value = (base_settings | {"sdk_real_trading_enabled": True}, base_identity)
        with self.assertRaisesRegex(ProviderError, "SDK real-trading setting"):
            ProviderSimPost().require_lane("agent-a", "fixture-bearer")
        self.settings.return_value = (base_settings, base_identity | {"real_trading_enabled": True})
        with self.assertRaisesRegex(ProviderError, "agent real-trading flag"):
            ProviderSimPost().require_lane("agent-a", "fixture-bearer")
        for ns, ni in (({"trading_paused": True}, {}), ({}, {"real_trading_enabled": True}),
                       ({}, {"deposit_wallet_address": "fixture"}), ({}, {"agent_id": "other"})):
            self.settings.return_value = (base_settings | ns, base_identity | ni)
            with self.assertRaises(ProviderError) as err:
                ProviderSimPost().require_lane("agent-a", "fixture-bearer")
            self.assertEqual(err.exception.phase, "local_preflight")
        self.settings.return_value = (base_settings, {k: v for k, v in base_identity.items()
                                                     if k != "per_agent_wallet_address"})
        with self.assertRaisesRegex(ProviderError, "wallet metadata"):
            ProviderSimPost().require_lane("agent-a", "fixture-bearer")

    def test_preflight_dispatches_only_one_get_when_paused(self):
        seen = []
        def paused(req):
            seen.append(req)
            return httpx.Response(200, stream=httpx.ByteStream(b'{"trading_paused":true}'),
                                  headers={"Content-Type": "application/json"})
        with patch("httpx.HTTPTransport", return_value=httpx.MockTransport(paused)), \
             self.assertRaisesRegex(ProviderError, "reports a trading pause"):
            _read_sim_write_settings("agent-a", "fixture-bearer")
        self.assertEqual([(r.method, str(r.url)) for r in seen],
                         [("GET", "https://api.simmer.markets/api/sdk/user/settings")])

    def test_unpaused_account_is_authoritative_when_agent_omits_pause(self):
        seen = []
        documents = {
            "/api/sdk/user/settings": {"trading_paused": False},
            "/api/sdk/settings": {"sdk_real_trading_enabled": False},
            "/api/sdk/agents/me": {"agent_id": "agent-a"},
        }

        def respond(req):
            seen.append((req.method, req.url.path))
            return httpx.Response(200, stream=httpx.ByteStream(json.dumps(documents[req.url.path]).encode()),
                                  headers={"Content-Type": "application/json"})

        with patch("httpx.HTTPTransport", return_value=httpx.MockTransport(respond)):
            settings, identity = _read_sim_write_settings("agent-a", "fixture-bearer")
        self.assertIs(settings["trading_paused"], False)
        self.assertEqual(identity, {"agent_id": "agent-a"})
        self.assertEqual(seen, [("GET", path) for path in documents])

    def test_missing_ambiguous_or_conflicting_pause_stops_without_identity_or_post(self):
        for account, agent, expected in (({}, None, 1),
                                         ({"trading_paused": 0}, None, 1),
                                         ({"trading_paused": False}, {"trading_paused": True}, 2)):
            with self.subTest(account=account, agent=agent):
                seen = []

                def respond(req):
                    seen.append((req.method, req.url.path))
                    body = {"/api/sdk/user/settings": account, "/api/sdk/settings": agent}[req.url.path]
                    return httpx.Response(200, stream=httpx.ByteStream(json.dumps(body).encode()),
                                          headers={"Content-Type": "application/json"})

                with patch("httpx.HTTPTransport", return_value=httpx.MockTransport(respond)), \
                     self.assertRaises(ProviderError) as err:
                    _read_sim_write_settings("agent-a", "fixture-bearer")
                self.assertEqual(err.exception.phase, "local_preflight")
                self.assertEqual(seen, [("GET", path) for path in
                                       ("/api/sdk/user/settings", "/api/sdk/settings")[:expected]])

    def test_denial_is_before_client_identity_journal_or_connection(self):
        provider = ProviderSimPost()
        identity = Mock(side_effect=AssertionError("identity not expected"))
        journal = Mock()
        app = SimOrders(journal=journal, pin="agent-a", api_key="fixture-bearer",
                       identity=identity, permit=order(), post=provider)
        with patch.dict("os.environ", {"ENABLE_PROVIDER_SIM": "yes", "WALLET_PRIVATE_KEY": "synthetic"}), \
             patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("socket path not expected")):
            for fn in (lambda: provider.send(order(), "fixture-bearer", pin="agent-a"),
                       lambda: anyio.run(provider._post, order(), "fixture-bearer", "agent-a"),
                       lambda: app.call(market_id="market-a", side="yes", action="buy",
                         venue="sim", dry_run=False, idempotency_key="test-key-00000001",
                         amount="1.25")):
                with self.assertRaises(ProviderError) as raised:
                    fn()
                self.assertEqual(raised.exception.code, "BLOCKED_AUTHORIZATION")
        identity.assert_not_called()
        self.assertEqual(journal.mock_calls, [])

    def test_provider_send_runs_one_preflight_and_never_redirects_or_retries(self):
        provider = ProviderSimPost()
        for request in (order(), order("sell", "0.00123")):
            seen = []
            def fake(req):
                seen.append(req)
                return httpx.Response(307, headers={"location": "https://example.test/live"})
            with patch("simmer_master.execution.sim_order._verify_provider_sim_scope") as gate, \
                 patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(fake)) as transport:
                response = provider.send(request, "fixture-bearer", pin="agent-a")
            self.assertEqual(response.status, 307)
            transport.assert_called_once_with(retries=0, trust_env=False)
            gate.assert_called_once_with("agent-a", "fixture-bearer")
            self.assertEqual(len(seen), 1)
            req = seen[0]
            self.assertEqual((req.method, str(req.url)),
                             ("POST", "https://api.simmer.markets/api/sdk/trade"))
            self.assertEqual(req.headers["Authorization"], "Bearer fixture-bearer")
            body = json.loads(req.content)
            quantity_field = "amount" if request.action == "buy" else "shares"
            self.assertEqual(body, {"venue": "sim", "action": request.action, "side": "yes",
                "market_id": "market-a", "dry_run": False, "idempotency_key": request.wire_key(),
                quantity_field: float(request.quantity)})

    def test_precision_preview_and_foreign_wire_refuse_before_client(self):
        provider = ProviderSimPost()
        with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \
             patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("requested a client")):
            for req in (order(quantity="1.001"), order("sell", "0.000001"), order(dry_run=True)):
                with self.subTest(req=req), self.assertRaises(ProviderError):
                    provider.send(req, "fixture-bearer", pin="agent-a")
            with self.assertRaises(ProviderError):
                anyio.run(provider._post, b'{"venue":"polymarket"}', "fixture-bearer", "agent-a")

    def test_unqualified_identity_and_subclass_cannot_construct_client(self):
        class UnexpectedLane(ProviderSimPost):
            def require_lane(self, pin, key):
                pass
        provider = ProviderSimPost()
        with patch("simmer_master.execution.sim_order._verify_provider_sim_scope") as gate, \
             patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("requested a client")):
            for fn in (lambda: UnexpectedLane().send(order(), "fixture-bearer", pin="agent-a"),
                       lambda: anyio.run(UnexpectedLane()._post, order(), "fixture-bearer", "agent-a"),
                       lambda: provider.send(order(), "fixture-bearer", pin=None),
                       lambda: anyio.run(provider._post, order(), "bad\nkey", "agent-a")):
                with self.assertRaises(ProviderError) as raised:
                    fn()
                self.assertEqual(raised.exception.code, "BLOCKED_AUTHORIZATION")
            gate.assert_not_called()

    def test_close_checks_same_credential_lane_and_rechecks_before_positions(self):
        class ReadSpy:
            fixture_mode = False
            _sim_pin = "agent-a"
            _api_key = "fixture-bearer"

            def _read_explicit_sim_projection(self, path, *, venue):
                raise AssertionError("unqualified close reached provider read")

        portfolio = object.__new__(PortfolioReads)
        portfolio.client = ReadSpy()
        orders = SimOrders(journal=Mock(), pin="agent-a", api_key="fixture-bearer",
                          identity=Mock(), permit=order("sell"), post=ProviderSimPost())
        with self.assertRaises(ProviderError) as raised:
            SimClose(portfolio, orders)
        self.assertEqual(raised.exception.code, "BLOCKED_AUTHORIZATION")
        with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"):
            portfolio.client.fixture_mode = True
            with self.assertRaisesRegex(ValueError, "identity/lane must match"):
                SimClose(portfolio, orders)
            portfolio.client.fixture_mode = False
            closer = SimClose(portfolio, orders)
        with self.assertRaises(ProviderError) as raised:
            closer.call(position_ref=safe_position_ref("agent-a", "market-a", "yes"),
                        venue="sim", dry_run=False, close_all=True,
                        idempotency_key="test-key-00000001")
        self.assertEqual(raised.exception.code, "BLOCKED_AUTHORIZATION")
        self.assertEqual(orders.journal.mock_calls, [])

    def test_provider_order_cannot_confirm_with_fixture_digest(self):
        request = order()
        journal, attest = Mock(), Mock(return_value="f" * 64)
        journal.prepare.return_value = "op-a"
        journal.claim_sim_attempt.return_value = True
        app = SimOrders(journal=journal, pin="agent-a", api_key="fixture-bearer",
                        identity=lambda: {"agent_id": "agent-a", "real_trading_enabled": True},
                        permit=request, post=ProviderSimPost(), attest=attest)
        def fake(_):
            return httpx.Response(200, json={"success": True, "trade_id": "trade-a",
               "market_id": "market-a", "side": "yes", "action": "buy", "venue": "sim",
               "dry_run": False, "cost": 1.25, "shares_bought": 2, "new_price": 0.6,
               "fill_status": "filled"})
        with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \
             patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(fake)):
            observed = app.call(market_id="market-a", side="yes", action="buy",
                         venue="sim", dry_run=False, idempotency_key="test-key-00000001",
                         amount="1.25")
        self.assertEqual(observed["state"], "submitted")
        self.assertEqual(observed["reconciliation"], "pending")
        journal.reconcile.assert_not_called()
        attest.assert_not_called()

    def test_receipt_buy_has_no_unrelated_share_ceiling(self):
        def receipt(**changes):
            row = {"success": True, "trade_id": "trade-a", "market_id": "market-a",
                   "side": "yes", "action": "buy", "venue": "sim", "dry_run": False,
                   "shares_bought": 1000001, "cost": 1.25, "new_price": 0.000001,
                   "fill_status": "filled"}
            return HttpResponse(200, {"content-type": "application/json"},
                                json.dumps(row | changes).encode())

        self.assertEqual(project(receipt(), order()), ("trade-a", "1000001", None))
        for changes in ({"cost": 1.26}, {"new_price": 1.01}, {"shares_bought": 0},
                        {"shares_sold": 1}):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                project(receipt(**changes), order())
        sell = order("sell", "1000001")
        self.assertEqual(project(receipt(action="sell", shares_bought=0, shares_sold=1000001),
                                 sell), ("trade-a", "1000001", None))
        with self.assertRaises(ProviderError):
            project(receipt(action="sell", shares_bought=0, shares_sold=1000002), sell)

    def test_missing_server_scope_is_not_defaulted_from_request(self):
        req = order()
        def fake(_):
            return httpx.Response(200, json={"success": True, "trade_id": "trade-a",
               "market_id": "market-a", "side": "yes", "cost": 1.25, "shares_bought": 2})
        with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \
             patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(fake)):
            observed = ProviderSimPost().send(req, "fixture-bearer", pin="agent-a")
        with self.assertRaises(ProviderError) as raised:
            project(observed, req)
        self.assertEqual(raised.exception.code, "BLOCKED_PROVIDER_CONTRACT")


    def test_only_observed_provider_status_survives_ambiguous_commit(self):
        from simmer_master.execution.sim_order import AmbiguousOrder
        req = order()
        journal = Mock()
        journal.prepare.return_value = "op-a"
        journal.claim_sim_attempt.side_effect = [True, False]
        app = SimOrders(journal=journal, pin="agent-a", api_key="fixture-bearer",
                        identity=lambda: {"agent_id": "agent-a"}, permit=req, post=ProviderSimPost())
        args = dict(market_id="market-a", side="yes", action="buy", venue="sim",
                    dry_run=False, idempotency_key="test-key-00000001", amount="1.25")
        with self.assertRaises(ProviderError) as local:
            app.call(**args)
        self.assertEqual((local.exception.phase, local.exception.status), ("local_preflight", None))
        journal.prepare.assert_not_called()
        handler = Mock(return_value=httpx.Response(403, json={"error": "must not surface raw body"}))
        with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \
             patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(handler)):
            with self.assertRaises(AmbiguousOrder) as response:
                app.call(**args)
            with self.assertRaises(AmbiguousOrder) as replay:
                app.call(**args)
        self.assertEqual((response.exception.phase, response.exception.status), ("provider_response", 403))
        self.assertNotIn("raw body", str(response.exception))
        self.assertIsNone(replay.exception.status)
        handler.assert_called_once()
