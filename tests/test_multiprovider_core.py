from datetime import datetime, timezone
from decimal import Decimal
import subprocess
import sys
import unittest
from pathlib import Path

from simmer_master.multiprovider.core import (
    Capability, Environment, Market, MarketKey, Outcome, Profile, Registry,
    UnboundCapability,
)


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.sim = Profile("simmer", Environment.SIM)
        self.paper = Profile("simmer", Environment.PAPER)
        self.toronto = Profile("sx-bet", Environment.TORONTO)

    def test_empty_and_no_fallback(self):
        registry = Registry()
        self.assertEqual(registry.bindings, ())
        adapter = object()
        registry.bind(self.sim, Capability.MARKET_DATA, adapter)
        self.assertIs(registry.require(self.sim, Capability.MARKET_DATA), adapter)
        for profile, capability in (
            (self.paper, Capability.MARKET_DATA),
            (self.toronto, Capability.MARKET_DATA),
            (self.sim, Capability.EXECUTION),
            (Profile("simmer", Environment.LIVE), Capability.MARKET_DATA),
        ):
            with self.assertRaises(UnboundCapability):
                registry.require(profile, capability)
        with self.assertRaises(ValueError):
            registry.bind(self.sim, Capability.MARKET_DATA, object())
        self.assertIs(registry.require(self.sim, Capability.MARKET_DATA), adapter)

    def test_no_live_execution_binding(self):
        with self.assertRaises(ValueError):
            Registry().bind(Profile("sx-bet", Environment.LIVE), Capability.EXECUTION, object())

    def test_standalone_startup_without_provider_sdk_or_network(self):
        src = str(Path(__file__).resolve().parents[1] / "src")
        script = """
import sys
def deny(event, args):
    if event in ("socket.connect", "socket.getaddrinfo"):
        raise AssertionError("Startup attempted a network operation")
    if event == "import" and args[0].split(".")[0] in ("simmer_sdk", "mcp"):
        raise AssertionError("Startup requires an optional SDK or client")
sys.addaudithook(deny)
sys.path.insert(0, sys.argv[1])
from simmer_master.multiprovider.core import Registry
assert Registry().bindings == ()
"""
        subprocess.run([sys.executable, "-I", "-B", "-S", "-c", script, src],
                       env={}, check=True, timeout=10)

    def test_namespace_and_original_fields(self):
        source = MarketKey(self.sim, "000AbC/42")
        fields = dict(title="Same title", currency="USDC", tick=Decimal("0.005"),
                      precision=3, expires_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
                      resolution_rules="Includes overtime", outcomes=(Outcome("000Yes", "Yes"),))
        market = Market(source, **fields)
        other = Market(MarketKey(self.toronto, source.native_id), **fields)
        self.assertNotEqual(market.key, other.key)
        self.assertNotEqual(market.key, MarketKey(self.paper, source.native_id))
        self.assertEqual(market.key.native_id, "000AbC/42")
        self.assertEqual(market.outcomes[0].native_id, "000Yes")
        for field, value in fields.items():
            self.assertEqual(getattr(market, field), value)
        self.assertFalse(market.can_compare(other))
        self.assertFalse(market.can_compare(Market(source, **(fields | {"resolution_rules": "Regulation time"}))))
        self.assertFalse(market.can_compare(Market(source, **(fields | {"resolution_rules": None}))))
        self.assertTrue(market.can_compare(Market(source, **fields)))

    def test_normalize_and_export_independent_boundary_record(self):
        record = {
            "provider": "sx-bet", "environment": "TORONTO",
            "native_id": "000AbC/42", "title": "Same title",
            "currency": "USDC", "tick": "0.0050", "precision": 3,
            "expires_at": "2030-01-02T03:04:05.001234+05:30",
            "resolution_rules": "Includes overtime.",
            "outcomes": [{"native_id": "000Yes", "label": "Yes"},
                         {"native_id": "No/2", "label": "No"}],
        }
        market = Market.from_record(record)
        self.assertEqual(market.key, MarketKey(self.toronto, "000AbC/42"))
        self.assertEqual(market.tick.as_tuple(), Decimal("0.0050").as_tuple())
        self.assertEqual(market.expires_at.isoformat(), record["expires_at"])
        self.assertEqual(market.to_record(), record)
        self.assertEqual(Market.from_record(market.to_record()), market)
        sparse = {k: record[k] for k in ("provider", "environment", "native_id", "title")}
        self.assertEqual(Market.from_record(sparse).to_record(), sparse)
        self.assertEqual(Market.from_record(sparse | {"tick": None}).to_record(), sparse)
        for override in (
            {"provider": None}, {"environment": "toronto"}, {"tick": 0.005},
            {"tick": "NaN"}, {"precision": True}, {"expiry": 1},
            {"expires_at": "2030-01-01T00:00:00"}, {"outcomes": [42]},
            {"outcomes": [{"native_id": "X", "label": "X", "unmapped": True}]},
        ):
            with self.subTest(override=override), self.assertRaises(ValueError):
                Market.from_record(record | override)

    def test_reject_lossy_or_ambiguous_values(self):
        key = MarketKey(self.sim, "X")
        for values in ({"tick": 0.1}, {"tick": Decimal("NaN")},
                       {"tick": Decimal("0.005"), "precision": 2},
                       {"expires_at": datetime(2030, 1, 1)},
                       {"outcomes": (Outcome("X", "Yes"), Outcome("X", "No"))}):
            with self.subTest(values=values), self.assertRaises(ValueError):
                Market(key, title="Market", **values)
        with self.assertRaises(ValueError):
            Profile("simmer", "SIM")
        with self.assertRaises(ValueError):
            MarketKey(self.sim, "")
        with self.assertRaises(ValueError):
            Registry().bind(self.sim, Capability.MARKET_DATA, None)
