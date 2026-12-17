"""Native MCP relay cannot launder failed preflight as approval."""
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.execution.native_mcp_relay import make_native_mcp_relay
from simmer_master.execution.sim_order import Order
from simmer_master.execution.sdk_sim_guard import sdk_sim_dispatch
from simmer_master.storage.journal import Journal
from simmer_master.policy import PROVIDER_ORIGIN
from simmer_master.rest_reads import HttpResponse, ProviderError


class NativeMcpRelayTests(unittest.TestCase):
    def setUp(self):
        self.reads, self.posts = [], []
        self.order = Order.parse({"market_id": "m1", "side": "yes", "action": "buy", "amount": "1",
            "venue": "sim", "dry_run": False, "idempotency_key": "fixture-relay-intent"})
        self.documents = {
            "/api/sdk/agents/me": {"agent_id": "piero-fixture"},
            "/api/sdk/briefing": {"risk_alerts": []},
            "/api/sdk/positions": {"agent_id": "piero-fixture", "positions": []},
        }
        def read(path, query):
            self.reads.append((path, query))
            return HttpResponse(200, {"Content-Type": "application/json"}, json.dumps(self.documents[path]).encode())
        def post(**wire):
            self.posts.append(wire)
            return "fixture"
        self.relay = make_native_mcp_relay(approved=self.order, agent="piero-fixture", read=read, dispatch=post)

    def simulate_native_post(self, payload=None):
        return self.relay(method="POST", url=PROVIDER_ORIGIN+"/api/sdk/trade",
            body=payload if payload is not None else {
                "market_id": "m1", "side": "yes", "action": "buy", "venue": "sim", "dry_run": False,
                "amount": Decimal("1")})

    def test_existing_briefing_boundary_blocks_native_fail_open_before_dispatch(self):
        self.relay(method="GET", url=PROVIDER_ORIGIN+"/api/sdk/agents/me")
        self.relay(method="GET", url=PROVIDER_ORIGIN+"/api/sdk/positions")
        with self.assertRaises(ProviderError) as err:
            self.relay(method="GET", url=PROVIDER_ORIGIN+"/api/sdk/briefing")
        self.assertEqual(err.exception.code, "POLICY_DENIED")
        with self.assertRaises(ProviderError):
            self.simulate_native_post()
        self.assertEqual(self.reads, [("/api/sdk/agents/me", {}),
                                     ("/api/sdk/positions", {"venue":"sim", "status":"active"})])
        self.assertEqual(self.posts, [])

    def test_three_successes_and_exact_literal_are_required_even_in_fixture(self):
        with patch("simmer_master.execution.native_mcp_relay.require_effect_free_read"):
            for path in self.documents:
                self.relay(method="GET",url=PROVIDER_ORIGIN+path)
            self.assertEqual(self.simulate_native_post(), "fixture")
            with self.assertRaises(ProviderError):
                self.simulate_native_post()
        self.assertEqual(len(self.posts), 1)
        self.assertEqual(self.posts[0]["json"]["venue"], "sim")
        self.assertFalse(self.posts[0]["json"]["dry_run"])

    def test_true_size_is_not_one_and_fully_verified_fixture_reuses_sdk_journal(self):
        for size in (True, "1", Decimal("1.00001")):
            with self.subTest(size=size):
                self.setUp()
                with patch("simmer_master.execution.native_mcp_relay.require_effect_free_read"):
                    for path in self.documents:
                        self.relay(method="GET", url=PROVIDER_ORIGIN+path)
                    with self.assertRaises(ProviderError):
                        self.simulate_native_post({"market_id": "m1", "side": "yes", "action": "buy",
                            "venue": "sim", "dry_run": False, "amount": size})
                self.assertEqual(self.posts, [])

        with tempfile.TemporaryDirectory() as d:
            journal = Journal(Path(d), "piero-fixture", create=True)
            sent = []
            def read(path, query):
                return HttpResponse(200, {"Content-Type": "application/json"},
                                    json.dumps(self.documents[path]).encode())
            def send(body):
                sent.append(json.loads(body))
                return HttpResponse(200, {"Content-Type": "application/json"}, b'{"success":true}')
            guard = sdk_sim_dispatch(order=self.order, journal=journal, agent="piero-fixture",
                                      holdings=None, send=send)
            binding = make_native_mcp_relay(approved=self.order, agent="piero-fixture", read=read,
                                            dispatch=guard)
            with patch("simmer_master.execution.native_mcp_relay.require_effect_free_read"):
                for path in self.documents:
                    binding(method="GET", url=PROVIDER_ORIGIN+path)
                result = binding(method="POST", url=PROVIDER_ORIGIN+"/api/sdk/trade", body={
                    "market_id": "m1", "side": "yes", "action": "buy", "venue": "sim",
                    "dry_run": False, "amount": Decimal("1")})
            self.assertTrue(result.json()["success"])
            self.assertEqual(len(sent), 1)
            self.assertEqual(sent[0]["idempotency_key"], self.order.wire_key())

    def test_unscoped_or_foreign_read_and_inconsistent_owner_fail_closed(self):
        for url in (PROVIDER_ORIGIN + "/api/sdk/positions?venue=polymarket",
                    PROVIDER_ORIGIN + "/api/sdk/context", "https://example.test/api/sdk/positions"):
            with self.subTest(url=url):
                self.setUp()
                with self.assertRaises(ProviderError):
                    self.relay(method="GET",url=url)
                self.assertEqual(self.reads, [])
        self.setUp()
        self.documents["/api/sdk/positions"]["positions"] = [{"venue":"sim","agent_id":"other"}]
        with self.assertRaises(ProviderError):
            self.relay(method="GET",url=PROVIDER_ORIGIN+"/api/sdk/positions")
        with self.assertRaises(ProviderError):
            self.simulate_native_post()
        self.assertEqual(self.posts, [])
