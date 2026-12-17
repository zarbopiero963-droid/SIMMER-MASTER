"""Verify SDK wiring with intercepted HTTP, no provider connection."""
from contextlib import ExitStack
from decimal import Decimal
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import httpx

from simmer_master.execution.sdk_sim_probe import invoke_pinned_sim_sdk
from simmer_master.execution.sim_order import AmbiguousOrder, Order
from simmer_master.portfolio import PortfolioReads
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads
from simmer_master.storage.journal import Journal


class SdkProbeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.journal = Journal(self.root, "fixture-owner", create=True)
        self.order = Order.parse({"market_id": "m1", "side": "yes", "action": "buy", "amount": "1",
                                  "venue": "sim", "dry_run": False, "idempotency_key": "qa-protected-intent"})
        self.identity = {"agent_id": "fixture-owner", "real_trading_enabled": True}
        self.settings = {"sdk_real_trading_enabled": False}
        self.market = {"id": "m1", "question": "Fixture", "status": "active",
                       "sim_tradeable": True, "current_probability": 0.6}
        self.positions = {"positions": []}
        self.http_calls = []
        self.wire_config = []
        self.sdk_calls = []
        self.status = 200
        self.raw = b'{"success":true,"trade_id":"fixture-only"}'
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch("simmer_master.execution.sdk_sim_probe._read_sim_write_settings",
                                  side_effect=lambda *a: (self.settings, self.identity)))
        stack.enter_context(patch.object(SimmerRestReads, "_get", side_effect=self.read))
        stack.enter_context(patch("httpx.AsyncHTTPTransport", side_effect=self.transport))
        if os.environ.get("SIMMER_SDK_RUNTIME_TEST") != "1":
            def simulate_sdk(**kwargs):
                self.sdk_calls.append(kwargs)
                session = SimpleNamespace(close=lambda: None)
                def trade(market_id, side, *, venue, action, allow_rebuy, dry_run, amount=0, shares=0):
                    reply = session.request(method="POST", params=None,
                        url=kwargs["base_url"] + "/api/sdk/trade", timeout=30,
                        json=dict(market_id=market_id, side=side, action=action, venue=venue,
                                  amount=amount, shares=shares, order_type=None))
                    reply.raise_for_status()
                    return SimpleNamespace(**reply.json())
                return SimpleNamespace(_session=session, trade=trade)
            stack.enter_context(patch.dict("sys.modules", {
                "simmer_sdk": SimpleNamespace(SimmerClient=simulate_sdk, __version__="0.27.3")}))
        else:
            from simmer_sdk import SimmerClient
            def wrapped(*a, **k):
                self.sdk_calls.append(k)
                return SimmerClient(*a, **k)
            stack.enter_context(patch("simmer_sdk.SimmerClient", side_effect=wrapped))

    def read(self, path, query=None):
        body = {
            "/api/sdk/agents/me": self.identity,
            "/api/sdk/markets": {"markets": [self.market], "total": 1},
            "/api/sdk/portfolio": {"sim": {"balance": 10000, "pnl": 0, "total_exposure": 0}},
            "/api/sdk/positions": self.positions,
        }[path]
        if path != "/api/sdk/agents/me":
            self.assertEqual(query["venue"], "sim")
        return HttpResponse(200, {"Content-Type": "application/json"}, json.dumps(body).encode())

    def transport(self, **kw):
        self.wire_config.append(kw)
        def respond(request):
            self.http_calls.append(request)
            return httpx.Response(self.status, content=self.raw,
                                  headers={"Content-Type": "application/json",
                                           "Location": "https://not-provider.invalid"})
        return httpx.MockTransport(respond)

    def invoke(self, order=None):
        order = self.order if order is None else order
        return invoke_pinned_sim_sdk(order=order, approved=order, journal=self.journal,
                                     agent="fixture-owner", api_key="fixture-bearer")

    def test_sdk_executes_through_reused_single_https_transport(self):
        result = self.invoke()
        self.assertEqual(result.trade_id, "fixture-only")
        self.assertEqual(self.wire_config, [{"retries": 0, "trust_env": False}])
        self.assertEqual(len(self.http_calls), 1)
        request = self.http_calls[0]
        self.assertEqual((request.method, str(request.url)),
                         ("POST", "https://api.simmer.markets/api/sdk/trade"))
        self.assertEqual(request.headers["Authorization"], "Bearer fixture-bearer")
        self.assertEqual(json.loads(request.content)["venue"], "sim")
        self.assertEqual(json.loads(request.content)["idempotency_key"], self.order.wire_key())
        self.assertEqual(next(self.root.glob("*.response")).read_bytes(), self.raw)
        kw = self.sdk_calls[0]
        self.assertEqual(kw["venue"], "sim")
        self.assertFalse(kw["process_risk_alerts"])
        self.assertTrue(kw["_ignore_env_wallets"])

    def test_redirect_is_never_followed_and_retains_original_rejection(self):
        self.status = 307
        with self.assertRaises(AmbiguousOrder) as err:
            self.invoke()
        self.assertEqual(err.exception.status, 307)
        self.assertEqual(len(self.http_calls), 1)
        self.assertEqual(next(self.root.glob("*.response")).read_bytes(), self.raw)
        with self.assertRaises(AmbiguousOrder):
            self.invoke()
        self.assertEqual(len(self.http_calls), 1)

    def test_explicit_disabled_sdk_live_agent_and_market_preflight(self):
        for field, attr, wrong in (("agent_id", "identity", "different"),
                                   ("sdk_real_trading_enabled", "settings", True),
                                   ("sim_tradeable", "market", False),
                                   ("status", "market", "resolved")):
            with self.subTest(field=field):
                doc = getattr(self, attr)
                value = doc[field]
                doc[field] = wrong
                with self.assertRaises(ProviderError):
                    self.invoke()
                doc[field] = value
        self.assertEqual(self.http_calls, [])
        self.assertEqual(self.sdk_calls, [])

    def test_sell_accepts_only_an_authenticated_matching_position_envelope(self):
        sell = Order.parse({"market_id": "m1", "side": "yes", "action": "sell", "shares": "1.38891",
                            "venue": "sim", "dry_run": False, "idempotency_key": "qa-envelope-sell"})
        row = {"market_id": "m1", "venue": "sim", "shares_yes": 1.3889167891, "shares_no": 0}
        for payload in (
            {"positions": [row]},
            {"agent_id": "someone-else", "positions": [row]},
            {"agent_id": "fixture-owner", "positions": [row | {"agent_id": "someone-else"}]},
            {"agent_id": "fixture-owner", "positions": [row | {"agent_id": None}]},
        ):
            with self.subTest(payload=payload), self.assertRaises(ProviderError):
                self.positions = payload
                self.invoke(sell)
        self.assertEqual(self.http_calls, [])
        self.positions = {"agent_id": "fixture-owner",
                          "positions": [row | {"resolves_at": "2028-07-01T14:00:00"}]}
        # A quantity check may ignore expiry, but no expiry consumer may
        # promote the same naive timestamp to a known time.
        with self.assertRaises(ProviderError):
            PortfolioReads._decode_positions("fixture-owner", json.loads(json.dumps(self.positions), parse_float=Decimal))
        self.invoke(sell)
        self.assertEqual(len(self.http_calls), 1)
        self.assertEqual(json.loads(self.http_calls[0].content, parse_float=Decimal)["shares"], Decimal("1.38891"))

    def test_sell_position_must_be_owned_and_cannot_be_rounded_up(self):
        self.positions = {"positions": [{"agent_id": "someone-else", "market_id": "m1",
              "venue": "sim", "shares_yes": 1.3889167891, "shares_no": 0}]}
        sell_args = {"market_id": "m1", "side": "yes", "action": "sell",
                     "venue": "sim", "dry_run": False, "idempotency_key": "qa-protected-sell-order"}
        safe = Order.parse(sell_args | {"shares": "1.38891"})
        with self.assertRaises(ProviderError):
            self.invoke(safe)
        self.positions["positions"][0]["agent_id"] = "fixture-owner"
        with self.assertRaises(ProviderError):
            self.invoke(Order.parse(sell_args | {"shares": "1.38892"}))
        self.assertEqual(self.http_calls, [])
        self.invoke(safe)
        self.assertEqual(json.loads(self.http_calls[0].content, parse_float=Decimal)["shares"], Decimal("1.38891"))
