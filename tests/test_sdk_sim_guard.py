"""No credential, provider network, or wallet calls in any case."""
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from simmer_master.execution.sdk_sim_guard import sdk_sim_dispatch
from simmer_master.execution.sim_order import AmbiguousOrder, Order
from simmer_master.rest_reads import HttpResponse, ProviderError
from simmer_master.storage.journal import Journal


class SdkSimGuardTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.journal = Journal(self.root, "fixture-owner", create=True)
        self.raw = b'{"success": true, "trade_id":"fixture-only", "cost":0.9999990462820278}'
        self.wire = []
        self.native = {"market_id": "test-market", "side": "yes", "action": "buy", "venue": "sim",
                       "order_type": None, "amount": 1, "shares": 0}
        self.base = dict(method="POST", url="https://api.simmer.markets/api/sdk/trade", params=None, timeout=30)

    def send(self, wire):
        self.wire.append(wire)
        return HttpResponse(200, {"Content-Type": "application/json"}, self.raw)

    def hook(self, *, payload=None, holdings=None, send=None):
        data = self.native if payload is None else payload
        quantity = "amount" if data["action"] == "buy" else "shares"
        order = Order.parse(dict(market_id="test-market", side="yes", venue="sim",
                                 action=data["action"], **{quantity: str(data[quantity])},
                                 dry_run=False, idempotency_key="fixed-fixture-operation"))
        return sdk_sim_dispatch(order=order, journal=self.journal, agent="fixture-owner", holdings=holdings,
                                send=self.send if send is None else send)

    def test_exact_native_body_with_only_key_added_and_raw_bytes_preserved(self):
        result = self.hook()(**self.base, json=self.native)
        self.assertTrue(result.json()["success"])
        result.raise_for_status()
        self.assertEqual(len(self.wire), 1)
        parsed = json.loads(self.wire[0])
        self.assertTrue(parsed.pop("idempotency_key").startswith("sm-order-"))
        self.assertEqual(parsed, self.native)
        self.assertEqual(next(self.root.glob("*.request.json")).read_bytes(), self.wire[0])
        raw_file = next(self.root.glob("*.response"))
        self.assertEqual(raw_file.read_bytes(), self.raw)
        self.assertEqual(raw_file.stat().st_mode & 0o777, 0o600)
        # Reopen the journal, reconstruct the hook and still deny a duplicate.
        self.journal = Journal(self.root, "fixture-owner")
        with self.assertRaises(AmbiguousOrder):
            self.hook()(**self.base, json=self.native)
        self.assertEqual(len(self.wire), 1)

    def test_deny_venue_dry_run_path_verb_alias_and_unexpected_fields_pre_dispatch(self):
        hook = self.hook()
        for bad in ({"venue": "polymarket"}, {"venue": "sandbox"}, {"dry_run": True},
                    {"venue": "kalshi"}, {"market_id": "other"}, {"idempotency_key": "external"},
                    {"side": "no"}, {"amount": 1.01}, {"amount": True}, {"amount": float("inf")},
                    {"shares": 1}, {"wallet_address": "fixture"}):
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                hook(**self.base, json=self.native | bad)
        for changes in ({"method": "GET"}, {"url": self.base["url"] + "?x=1"},
                        {"url": "https://example.test/api/sdk/trade"}, {"params": {"venue": "sim"}}):
            with self.subTest(changes=changes), self.assertRaises(ProviderError):
                hook(**(self.base | changes), json=self.native)
        self.assertEqual(self.wire, [])
        self.assertEqual(list(self.root.glob("*.request.json")), [])

    def test_sell_does_not_exceed_holdings_or_accept_sdk_rounding(self):
        sell = self.native | {"action": "sell", "amount": 0, "shares": 1.38891}
        holding = Decimal("1.3889167891")
        with self.assertRaises(ProviderError):
            self.hook(payload=sell | {"shares": 1.38892}, holdings=holding)
        hook = self.hook(payload=sell, holdings=holding)
        with self.assertRaises(ProviderError):
            hook(**self.base, json=sell | {"shares": 1.38892})
        self.assertEqual(self.wire, [])
        hook(**self.base, json=sell)
        self.assertEqual(json.loads(self.wire[0], parse_float=Decimal)["shares"], Decimal("1.38891"))

    def test_timeout_remains_consumed_and_cannot_repeat_after_restart(self):
        def ambiguous(wire):
            self.wire.append(wire)
            raise TimeoutError
        with self.assertRaises(AmbiguousOrder) as first:
            self.hook(send=ambiguous)(**self.base, json=self.native)
        self.journal = Journal(self.root, "fixture-owner")
        with self.assertRaises(AmbiguousOrder) as duplicate:
            self.hook()(**self.base, json=self.native)
        self.assertEqual(first.exception.operation_id, duplicate.exception.operation_id)
        self.assertEqual(len(self.wire), 1)
        self.assertEqual(list(self.root.glob("*.response")), [])

    def test_http_429_is_recorded_and_never_reported_retryable(self):
        def limited(wire):
            self.wire.append(wire)
            return HttpResponse(429, {"Retry-After": "9"}, b'{"secret-marker": true}')
        with self.assertRaises(AmbiguousOrder) as error:
            self.hook(send=limited)(**self.base, json=self.native)
        self.assertEqual(error.exception.status, 429)
        self.assertNotIn("secret-marker", str(error.exception))
        self.assertEqual(next(self.root.glob("*.response")).read_bytes(), b'{"secret-marker": true}')
        with self.assertRaises(AmbiguousOrder):
            self.hook()(**self.base, json=self.native)
        self.assertEqual(len(self.wire), 1)

    def test_conflicting_intent_cannot_dispatch_after_first_attempt(self):
        self.hook()(**self.base, json=self.native)
        altered = self.native | {"amount": 2}
        with self.assertRaises(ProviderError) as error:
            self.hook(payload=altered)(**self.base, json=altered)
        self.assertEqual(error.exception.code, "IDEMPOTENCY_CONFLICT")
        self.assertEqual(len(self.wire), 1)

    @unittest.skipUnless(__import__("os").environ.get("SIMMER_SDK_RUNTIME_TEST") == "1",
                         "requires separately verified SDK 0.27.3")
    def test_pinned_sdk_uses_both_exact_post_hooks_with_no_provider(self):
        from unittest.mock import patch
        from simmer_sdk import SimmerClient, __version__
        self.assertEqual(__version__, "0.27.3")
        sdk = SimmerClient(api_key="fixture-not-a-token", venue="sim", live=True)
        for action, quantity in (("buy", "1"), ("sell", "1.38891")):
            kind = "amount" if action == "buy" else "shares"
            order = Order.parse({"market_id": "test-market", "side": "yes", "action": action,
                                 "venue": "sim", "dry_run": False, kind: quantity,
                                 "idempotency_key": "fixture-pinned-sdk-" + action})
            req = sdk_sim_dispatch(order=order, journal=self.journal, agent="fixture-owner",
                                   holdings=Decimal("1.3889167891"), send=self.send)
            with patch.object(sdk._session, "request", side_effect=req) as wire:
                result = sdk.trade("test-market", "yes", venue="sim", action=action,
                                   allow_rebuy=True, **{kind: float(quantity)})
            self.assertTrue(result.success)
            self.assertEqual(result.trade_id, "fixture-only")
            self.assertEqual(wire.call_count, 1)
        self.assertEqual([json.loads(w)["action"] for w in self.wire], ["buy", "sell"])
