"""Offline qualification for the provider SIM preflight and fixed wire."""
from decimal import Decimal
import json
import unittest
from unittest.mock import Mock, patch

import anyio
import httpx

from simmer_master.execution.sim_order import (
    _cause,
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
        # Default profile: LIVE flag on -> every provider write must be denied.
        self.documents = {"/api/sdk/user/settings": {"trading_paused": False},
                          "/api/sdk/settings": {"sdk_real_trading_enabled": True}}
        def respond(req):
            self.assertEqual(req.method, "GET")
            self.assertEqual(req.url.host, "api.simmer.markets")
            return httpx.Response(200, stream=httpx.ByteStream(json.dumps(self.documents[req.url.path]).encode()),
                                  headers={"Content-Type": "application/json"})
        self.settings = Mock(side_effect=respond)
        reader = patch("httpx.HTTPTransport", return_value=httpx.MockTransport(self.settings))
        reader.start()
        self.addCleanup(reader.stop)

    def set_profile(self, *, paused, settings, identity):
        self.documents = {
            "/api/sdk/user/settings": {"trading_paused": paused},
            "/api/sdk/settings": settings,
            "/api/sdk/agents/me": identity,
        }

    def test_functional_preflight_admits_only_explicit_same_agent_no_live(self):
        base_settings = {"sdk_real_trading_enabled": False}
        base_identity = {"agent_id": "agent-a", "real_trading_enabled": False}
        self.set_profile(paused=False, settings=base_settings, identity=base_identity)
        ProviderSimPost().require_lane("agent-a", "fixture-bearer")
        self.set_profile(paused=False,
            settings=base_settings | {"wallet_address": "fixture", "hyperliquid_wallet_address": "fixture"},
            identity=base_identity | {"per_agent_wallet_address": "fixture"})
        ProviderSimPost().require_lane("agent-a", "fixture-bearer")

        # Behaviour change (PR-A, Simmer Support 15/12/2026): the provider pause
        # does not apply to SIM, so a paused account still admits SIM writes.
        for paused in (True, None, 0, "yes"):
            self.set_profile(paused=paused, settings=base_settings, identity=base_identity)
            with self.subTest(admitted_with_pause=paused):
                ProviderSimPost().require_lane("agent-a", "fixture-bearer")

        for paused, settings, identity, reason in (
            (False, base_settings | {"sdk_real_trading_enabled": True}, base_identity, "SDK real-trading setting"),
            (True, base_settings | {"sdk_real_trading_enabled": True}, base_identity, "SDK real-trading setting"),
            (False, {}, base_identity, "SDK real-trading setting"),
            (False, {"sdk_real_trading_enabled": None}, base_identity, "SDK real-trading setting"),
            (False, {"sdk_real_trading_enabled": 0}, base_identity, "SDK real-trading setting"),
            (False, {"sdk_real_trading_enabled": "false"}, base_identity, "SDK real-trading setting"),
            (False, base_settings, base_identity | {"real_trading_enabled": 1}, "agent real-trading flag"),
            (False, base_settings, base_identity | {"agent_id": "other"}, "identity does not match"),
        ):
            self.set_profile(paused=paused, settings=settings, identity=identity)
            with self.subTest(reason=reason), self.assertRaisesRegex(ProviderError, reason) as err:
                ProviderSimPost().require_lane("agent-a", "fixture-bearer")
            self.assertEqual(err.exception.phase, "local_preflight")

    def test_agent_eligibility_cannot_select_live_or_override_sdk_or_pause(self):
        for sdk in (False, True, None, 0):
            for paused in (False, True, None, 0):
                for eligible in (False, True, None, 1):
                    self.set_profile(paused=paused,
                        settings={"sdk_real_trading_enabled": sdk},
                        identity={"agent_id": "agent-a", "real_trading_enabled": eligible})
                    self.settings.reset_mock()
                    requests = []
                    def receive(request):
                        requests.append(request)
                        return httpx.Response(200, json={})

                    with self.subTest(sdk=sdk, paused=paused, eligible=eligible), patch(
                        "httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(receive)
                    ):
                        provider = ProviderSimPost()
                        if sdk is False and type(eligible) is bool:
                            provider.send(order(), "fixture-bearer", pin="agent-a")
                            self.assertEqual(len(requests), 1)
                            self.assertEqual(json.loads(requests[0].content)["venue"], "sim")
                            self.assertEqual(str(requests[0].url), "https://api.simmer.markets/api/sdk/trade")
                        else:
                            with self.assertRaises(ProviderError):
                                provider.send(order(), "fixture-bearer", pin="agent-a")
                            self.assertFalse(requests)
                        get_paths = [call.args[0].url.path for call in self.settings.call_args_list]
                        # Identity is never read unless the LIVE flag is exactly False.
                        self.assertEqual(get_paths, list(self.documents) if sdk is False else
                                         ["/api/sdk/user/settings", "/api/sdk/settings"])

    def test_preflight_live_flag_in_account_settings_stops_after_one_get(self):
        # Replaces the former "paused -> one GET" test: the pause no longer gates
        # SIM, but a real-money flag echoed by account settings is a conflict.
        seen = []
        def live(req):
            seen.append(req)
            return httpx.Response(200, stream=httpx.ByteStream(
                b'{"trading_paused":true,"sdk_real_trading_enabled":true}'),
                                  headers={"Content-Type": "application/json"})
        with patch("httpx.HTTPTransport", return_value=httpx.MockTransport(live)), \
             self.assertRaisesRegex(ProviderError, "SDK real-trading setting"):
            _read_sim_write_settings("agent-a", "fixture-bearer")
        self.assertEqual([(r.method, str(r.url)) for r in seen],
                         [("GET", "https://api.simmer.markets/api/sdk/user/settings")])

    def test_paused_account_reads_all_three_documents_and_returns(self):
        documents = {
            "/api/sdk/user/settings": {"trading_paused": True},
            "/api/sdk/settings": {"sdk_real_trading_enabled": False, "trading_paused": True},
            "/api/sdk/agents/me": {"agent_id": "agent-a", "real_trading_enabled": True},
        }
        seen = []

        def respond(req):
            seen.append(req.url.path)
            return httpx.Response(200, stream=httpx.ByteStream(json.dumps(documents[req.url.path]).encode()),
                                  headers={"Content-Type": "application/json"})

        with patch("httpx.HTTPTransport", return_value=httpx.MockTransport(respond)):
            settings, identity = _read_sim_write_settings("agent-a", "fixture-bearer")
        self.assertEqual(seen, list(documents))
        self.assertIs(settings["sdk_real_trading_enabled"], False)

    def test_unexpected_failure_during_preflight_is_a_denial(self):
        for failure in (RuntimeError("offline"), OSError("reset"), httpx.ConnectError("down"),
                        httpx.ReadTimeout("slow")):
            def boom(req, failure=failure):
                raise failure
            with self.subTest(failure=type(failure).__name__), \
                 patch("httpx.HTTPTransport", return_value=httpx.MockTransport(boom)), \
                 patch("httpx.AsyncHTTPTransport") as post, self.assertRaises(ProviderError) as err:
                ProviderSimPost().send(order(), "fixture-bearer", pin="agent-a")
            post.assert_not_called()
            self.assertEqual((err.exception.code, err.exception.phase),
                             ("BLOCKED_AUTHORIZATION", "local_preflight"))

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
        self.assertEqual(settings, {"sdk_real_trading_enabled": False})
        self.assertEqual(identity, {"agent_id": "agent-a"})
        self.assertEqual(seen, [("GET", path) for path in documents])

    def test_missing_ambiguous_or_conflicting_live_flag_stops_without_identity_or_post(self):
        for account, agent, expected in (({}, {}, 2),
                                         ({"trading_paused": True}, {"sdk_real_trading_enabled": None}, 2),
                                         ({}, {"sdk_real_trading_enabled": True}, 2),
                                         ({}, {"sdk_real_trading_enabled": "false"}, 2),
                                         ({"sdk_real_trading_enabled": True}, {"sdk_real_trading_enabled": False}, 1),
                                         ({"sdk_real_trading_enabled": None}, {"sdk_real_trading_enabled": False}, 1),
                                         ([], None, 1)):
            with self.subTest(account=account, agent=agent):
                seen = []

                def respond(req):
                    seen.append((req.method, req.url.path))
                    body = {"/api/sdk/user/settings": account, "/api/sdk/settings": agent}[req.url.path]
                    return httpx.Response(200, stream=httpx.ByteStream(json.dumps(body).encode()),
                                          headers={"Content-Type": "application/json"})

                with patch("httpx.HTTPTransport", return_value=httpx.MockTransport(respond)), \
                     patch("httpx.AsyncHTTPTransport") as post, self.assertRaises(ProviderError) as err:
                    ProviderSimPost().send(order(), "fixture-bearer", pin="agent-a")
                post.assert_not_called()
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

    def test_preflight_http_denial_stops_before_reading_other_endpoints(self):
        args = dict(market_id="market-a", action="buy", side="yes", venue="sim",
                    dry_run=False, amount="1.25", idempotency_key="test-key-00000001")
        for status in (403, 429):
            seen = []

            def refused(req):
                seen.append(req)
                return httpx.Response(status, headers={"Retry-After": "17"},
                                      json={"detail": "fixture refusal"})

            journal, identity = Mock(), Mock()
            app = SimOrders(journal=journal, pin="agent-a", api_key="fixture-bearer",
                            identity=identity, permit=Order.parse(args), post=ProviderSimPost())
            with self.subTest(status=status), \
                 patch("httpx.HTTPTransport", return_value=httpx.MockTransport(refused)), \
                 patch("httpx.AsyncHTTPTransport") as writer, \
                 self.assertRaisesRegex(ProviderError, "Could not verify SIM write settings") as err:
                app.call(**args)
            self.assertEqual((err.exception.code, err.exception.phase, err.exception.status,
                              err.exception.retry_after_ms),
                             ("BLOCKED_AUTHORIZATION", "local_preflight", None, None))
            self.assertEqual([(r.method, str(r.url)) for r in seen],
                             [("GET", "https://api.simmer.markets/api/sdk/user/settings")])
            writer.assert_not_called()
            identity.assert_not_called()
            self.assertEqual(journal.mock_calls, [])

    def test_settings_reader_returns_sdk_and_identity_documents(self):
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
        self.assertEqual(settings, {"sdk_real_trading_enabled": False})
        self.assertEqual(identity, {"agent_id": "agent-a"})
        self.assertEqual(seen, [("GET", path) for path in documents])

    def test_invalid_provider_document_prevents_order_transport(self):
        for body in (b'not-json', b'[]', b'null'):
            with self.subTest(body=body):
                seen = []
                def respond(req):
                    seen.append((req.method, req.url.path))
                    return httpx.Response(200, stream=httpx.ByteStream(body),
                                          headers={"Content-Type": "application/json"})
                with patch("httpx.HTTPTransport", return_value=httpx.MockTransport(respond)), \
                     patch("httpx.AsyncHTTPTransport") as post, self.assertRaises(ProviderError) as err:
                    ProviderSimPost().send(order(), "fixture-bearer", pin="agent-a")
                post.assert_not_called()
                self.assertEqual((err.exception.phase, err.exception.status), ("local_preflight", None))
                self.assertEqual(seen, [("GET", "/api/sdk/user/settings")])

    def test_wrong_provider_agent_denies_before_order_client_identity_or_journal(self):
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
        for request in (order(quantity="12345678901234567890.123456789"), order("sell", "0.0000000123456789")):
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
            body = json.loads(req.content, parse_float=Decimal, parse_int=Decimal)
            quantity_field = "amount" if request.action == "buy" else "shares"
            self.assertEqual(body, {"venue": "sim", "action": request.action, "side": "yes",
                "market_id": "market-a", "dry_run": False, "idempotency_key": request.wire_key(),
                quantity_field: Decimal(request.quantity)})

    def test_receipt_precision_and_exponent_are_checked_without_rounding(self):
        request = order(quantity="10000000000000000000.123456789")
        base = (b'{"success":true,"market_id":"market-a","side":"yes","venue":"sim",'
                b'"action":"buy","dry_run":false,"trade_id":"trade-a","fill_status":"filled",'
                b'"cost":10000000000000000000.123456789,"new_price":0.5,"shares_bought":')
        headers = {"content-type": "application/json"}
        for wire, expected in ((b"1e19", "10000000000000000000"),
                               (b"1e-19", "0.0000000000000000001")):
            with self.subTest(wire=wire):
                self.assertEqual(project(HttpResponse(200, headers, base + wire + b"}"), request)[1],
                                 expected)
        for wire in (b"1e1000000", b"1e-1000000", b"0"):
            with self.subTest(wire=wire), self.assertRaises(ProviderError):
                project(HttpResponse(200, headers, base + wire + b"}"), request)

    def test_preview_and_foreign_wire_refuse_before_client(self):
        provider = ProviderSimPost()
        with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \
             patch("httpx.AsyncHTTPTransport", side_effect=AssertionError("requested a client")):
            with self.assertRaises(ProviderError):
                provider.send(order(dry_run=True), "fixture-bearer", pin="agent-a")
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
        portfolio.client.fixture_mode = True
        with self.assertRaisesRegex(ValueError, "identity/lane must match"):
            SimClose(portfolio, orders)
        portfolio.client.fixture_mode = False
        closer = SimClose(portfolio, orders)
        self.settings.assert_not_called()
        with self.assertRaises(ProviderError) as raised:
            closer.call(position_ref=safe_position_ref("agent-a", "market-a", "yes"),
                        venue="sim", dry_run=False, close_all=True,
                        idempotency_key="test-key-00000001")
        self.assertEqual(raised.exception.code, "BLOCKED_AUTHORIZATION")
        self.assertEqual(orders.journal.mock_calls, [])

    def test_close_needs_a_position_whose_owner_is_attested(self):
        row = dict(market_id="market-a", venue="sim", shares_yes=2, shares_no=0)
        for owner, refused in ((None, "refused"), ("agent-a", None)):
            portfolio = object.__new__(PortfolioReads)
            portfolio.client = Mock(fixture_mode=False, _sim_pin="agent-a", _api_key="fixture-bearer")
            portfolio.client._read_explicit_sim_projection.return_value = (
                "agent-a", {"positions": [row | ({"agent_id": owner} if owner else {})]})
            orders = SimOrders(journal=Mock(), pin="agent-a", api_key="fixture-bearer",
                               identity=Mock(), permit=order("sell"), post=ProviderSimPost())
            closer = SimClose(portfolio, orders)
            with self.subTest(owner=owner), patch("simmer_master.settlement_sim._require_lane"), \
                    patch.object(SimOrders, "_call", return_value="sent") as call:
                args = dict(position_ref=safe_position_ref("agent-a", "market-a", "yes"), venue="sim",
                            dry_run=False, close_all=True, idempotency_key="test-key-00000001")
                if refused is None:
                    self.assertEqual(closer.call(**args), "sent")
                    continue
                with self.assertRaises(ProviderError):
                    closer.call(**args)
                call.assert_not_called()

    def test_provider_order_cannot_confirm_with_fixture_digest(self):
        request = order()
        journal, attest = Mock(), Mock(return_value="f" * 64)
        journal.prepare.return_value = "op-a"
        journal.sim_intent_checkpoint.return_value = (0, "PREPARED")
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

    def test_a_sale_is_compared_as_the_json_number_it_is(self):
        """#254 R3 M3: the same double, written with another last digit, is not a larger sale."""
        def sold(shares, **changes):
            row = {"success": True, "trade_id": "trade-a", "market_id": "market-a", "side": "yes", "action": "sell",
                   "venue": "sim", "dry_run": False, "new_price": 0.5, "fill_status": "filled", "shares_bought": None}
            return HttpResponse(200, {"content-type": "application/json"},
                                json.dumps(row | changes)[:-1].encode() + b',"shares_sold":' + shares + b"}")
        asked = "1.9695563088611553"
        request = order("sell", asked)
        self.assertEqual(project(sold(b"1.9695563088611554"), request), ("trade-a", asked, None))
        self.assertEqual(project(sold(b"1.9"), request), ("trade-a", None, None))
        for shares, changes, field in ((b"1.96955630886116", {}, "shares_sold"), (b"null", {}, "shares_sold"),
                                       (b"1.9", {"shares_bought": 1}, "shares_bought"), (b"1.9", {"new_price": None}, "new_price"),
                                       (b"1.9", {"venue": "kalshi"}, "venue"), (b"1.9", {"success": False}, "success"),
                                       (b"1.9", {"market_id": "b"}, "market_id"), (b"1.9", {"side": "no"}, "side"), (b"1.9", {"trade_id": "a/b"}, "trade_id")):
            with self.subTest(field=field), self.assertRaises(ProviderError) as raised:
                project(sold(shares, **changes), request)
            self.assertEqual((raised.exception.code, raised.exception.phase), ("BLOCKED_PROVIDER_CONTRACT", "response_" + field))

    def test_a_purchase_is_compared_as_the_json_number_it_is(self):
        def bought(cost):
            row = {"success": True, "trade_id": "trade-a", "market_id": "market-a", "side": "yes", "action": "buy",
                   "venue": "sim", "dry_run": False, "new_price": 0.5, "fill_status": "filled", "shares_bought": 3}
            return HttpResponse(200, {"content-type": "application/json"},
                                json.dumps(row)[:-1].encode() + b',"cost":' + cost + b"}")
        request = order("buy", "1.9695563088611553")
        self.assertEqual(project(bought(b"1.9695563088611554"), request), ("trade-a", "3", None))
        self.assertEqual(project(bought(b"1.9"), request), ("trade-a", None, None))
        for cost in (b"1.969556308861156", b"0", b"null"):
            with self.subTest(cost=cost), self.assertRaises(ProviderError) as raised:
                project(bought(cost), request)
            self.assertEqual(raised.exception.phase, "response_cost")

    def test_the_reason_of_an_uncertain_order_never_quotes_an_error(self):
        self.assertEqual(_cause(ValueError("private text")), "LOCAL_ERROR")
        self.assertEqual(_cause(ProviderError("TIMEOUT", "private text", phase="private text")), "TIMEOUT")

    def test_an_order_waits_as_long_as_the_provider_advises(self):
        self.assertEqual(ProviderSimPost().timeout, 30)
        with self.assertRaises(ValueError):
            ProviderSimPost(timeout=30.1)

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


    def test_provider_provisional_receipt_never_overrides_an_explicit_conflict(self):
        from simmer_master.execution.sim_order import AmbiguousOrder, ref
        req = order()
        base = dict(success=True, trade_id="trade-a", market_id="market-a", side="yes",
                    cost=1.249999, shares_bought=2.125, fill_status=None, new_price=0.6)
        for changes in ({}, {"venue":"sim"}, {"action":"buy","dry_run":False},
                        {"venue":"polymarket"}, {"venue":None}, {"dry_run":True},
                        {"dry_run":0}, {"dry_run":None}, {"action":"sell"}, {"action":None},
                        {"success":False}, {"trade_id":None}, {"trade_id":"a/b"},
                        {"market_id":"market-b"}, {"side":"no"}, {"agent_id":"other"},
                        {"agent_id":None}, {"shares_sold":1}, {"cost":1.26}):
            with self.subTest(changes=changes):
                journal = Mock()
                journal.prepare.return_value = "op-a"
                # First attempt is prepared; a replay observes a recorded claim.
                journal.sim_intent_checkpoint.side_effect = [(0, "PREPARED"), (1, "AMBIGUOUS")]
                journal.claim_sim_attempt.side_effect = [True, False]
                app = SimOrders(journal=journal, pin="agent-a", api_key="fixture-bearer",
                                identity=lambda: {"agent_id": "agent-a"}, permit=req,
                                post=ProviderSimPost())
                args = dict(market_id="market-a", side="yes", action="buy", venue="sim",
                            dry_run=False, idempotency_key="test-key-00000001", amount="1.25")
                handler = Mock(side_effect=lambda _: httpx.Response(200, json=base | changes))
                with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \
                     patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(handler)):
                    if not changes or changes in ({"venue":"sim"}, {"action":"buy","dry_run":False}):
                        got = app.call(**args)
                        self.assertEqual((got["state"], got["reconciliation"]), ("submitted", "pending"))
                        self.assertEqual(got["receipt_ref"], ref(b"simmer-sim-trade:trade-a"))
                        self.assertIsNone(got["legs"][0]["filled_shares"])
                        self.assertIsNone(got["legs"][0]["fill_price"])
                    else:
                        with self.assertRaises(AmbiguousOrder):
                            app.call(**args)
                    with self.assertRaises(AmbiguousOrder):
                        app.call(**args)
                handler.assert_called_once()
                journal.claim_sim_attempt.assert_called_once()
                journal.reconcile.assert_not_called()

    def test_a_receipt_already_bound_elsewhere_is_an_uncertain_order(self):
        from simmer_master.execution.sim_order import AmbiguousOrder
        for bind in (dict(return_value=False), dict(side_effect=ValueError("private text"))):
            journal = Mock()
            journal.prepare.return_value = "op-a"
            journal.sim_intent_checkpoint.return_value = (0, "PREPARED")
            journal.claim_sim_attempt.return_value = True
            journal.bind_sim_acknowledgement.configure_mock(**bind)
            app = SimOrders(journal=journal, pin="agent-a", api_key="fixture-bearer",
                            identity=lambda: {"agent_id": "agent-a"}, permit=order(), post=ProviderSimPost())
            answer = httpx.Response(200, json=dict(success=True, trade_id="trade-a", market_id="market-a", side="yes",
                                                   cost=1.25, shares_bought=2, new_price=0.6))
            with self.subTest(bind=bind), patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \
                 patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(lambda _: answer)), \
                 self.assertRaises(AmbiguousOrder) as raised:
                app.call(market_id="market-a", side="yes", action="buy", venue="sim", dry_run=False,
                         idempotency_key="test-key-00000001", amount="1.25")
            self.assertEqual(raised.exception.cause, "RECEIPT_NOT_BOUND")

    def test_only_observed_provider_status_survives_ambiguous_commit(self):
        from simmer_master.execution.sim_order import AmbiguousOrder
        req = order()
        journal = Mock()
        journal.prepare.return_value = "op-a"
        journal.sim_intent_checkpoint.side_effect = [(0, "PREPARED"), (1, "AMBIGUOUS")]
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
        journal.claim_sim_attempt.assert_called_once()
