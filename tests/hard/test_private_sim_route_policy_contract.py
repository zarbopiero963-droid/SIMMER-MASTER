"""Offline audit: a provider documenting JWT does not authorize an API-key read."""
import hashlib
import json
from pathlib import Path
import unittest

from simmer_master.policy import PolicyViolation, require_read


ROOT = Path(__file__).resolve().parents[2]
PREFIX = "/api/sdk/agents/{agent_id}/"
JWT_SCOPED = ("sim-positions", "sim-trades", "sim-resolved")
OPT_INS = dict(catalog=True, portfolio=True, risk=True, events=True, skills=True)


class PrivateSimContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (ROOT / "docs_acquired/openapi.md").read_bytes()
        expected = "ae38aedafd82c48578d210b003bdbb3fc04c2a8b63bdf7716247e03d533bb4c1"
        if hashlib.sha256(raw).hexdigest() != expected:
            raise AssertionError("Private SIM review requires the pinned provider OpenAPI")
        cls.spec = json.loads(raw)

    def test_jwt_routes_are_distinct_from_the_pinned_identity_get(self):
        for suffix in JWT_SCOPED:
            with self.subTest(suffix=suffix):
                private = self.spec["paths"][PREFIX + suffix]["get"]
                self.assertIn("requires jwt authentication", private["description"].casefold())
                self.assertTrue(any(p["name"] == "agent_id" and p["in"] == "path"
                                    and p["required"] is True for p in private["parameters"]))
                path = PREFIX.replace("{agent_id}", "fixture-agent") + suffix
                with self.assertRaises(PolicyViolation):
                    require_read("GET", path, {}, **OPT_INS)
        identity = require_read("GET", "/api/sdk/agents/me", {})
        self.assertTrue(identity.authenticated)

    def test_typed_positions_and_untyped_history_do_not_qualify_the_same_way(self):
        for suffix in JWT_SCOPED:
            response = self.spec["paths"][PREFIX + suffix]["get"]["responses"]["200"]
            schema = response["content"]["application/json"]["schema"]
            if suffix == "sim-positions":
                self.assertEqual(schema, {"$ref": "#/components/schemas/AgentPositionsResponse"})
                required = self.spec["components"]["schemas"]["AgentPositionsResponse"]["required"]
                self.assertIn("agent_id", required)
                position = self.spec["components"]["schemas"]["AgentMarketPositionResponse"]
                self.assertNotIn("venue", position["properties"])
            else:
                self.assertEqual(schema, {})

    def test_cooldown_without_explicit_ownership_and_schema_stays_closed(self):
        route = self.spec["paths"][PREFIX + "cooldowns"]["get"]
        self.assertNotIn("jwt", route["description"].casefold())
        schema = route["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(schema, {})
        with self.assertRaises(PolicyViolation):
            require_read("GET", "/api/sdk/agents/fixture-agent/cooldowns", {}, **OPT_INS)


if __name__ == "__main__":
    unittest.main()
