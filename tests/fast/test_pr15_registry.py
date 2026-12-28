import copy
import unittest

from jsonschema.exceptions import SchemaError

from simmer_master.mcp.registry import Registry, pack, unique_pairs
from simmer_master.mcp.stdio import enabled


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.raw = [tool for tool in pack("pr14") if "replay" in tool["name"] or tool["name"] == "sm_backtest_report"]
        self.dispatch = {tool["name"]: "fixture" for tool in self.raw}

    def test_exact_discovery_fingerprint_and_copies(self):
        registry = Registry(self.raw, self.dispatch)
        names = [tool.name for tool in registry.tools()]
        self.assertEqual(names, sorted(self.dispatch))
        self.assertEqual(registry.metadata(), Registry(self.raw[::-1], self.dispatch).metadata())
        self.raw[0]["inputSchema"]["properties"].clear()
        registry.tools()[0].input_schema.clear()
        self.assertIn("fixture_ref", registry.tools()[0].input_schema["properties"])
        self.assertEqual(registry.metadata()["tool_count"], 4)

    def test_duplicate_invalid_extra_routes_and_schema_never_advertised(self):
        first = self.raw[0]["name"]
        cases = [
            (self.raw + [self.raw[0]], self.dispatch),
            (self.raw[1:], self.dispatch),
            (self.raw, {**self.dispatch, "sm_extra": "fixture"}),
            ([dict(self.raw[0], name="sm_wallet_link")], {"sm_wallet_link": "fixture"}),
        ]
        for invalid in ({"type": "array"}, {"type": "object", "$ref": "urn:fixture:unsupported"},
                        {"type": "object", "properties": {"x": {"type": "not-a-type"}}}):
            for key in ("inputSchema", "outputSchema"):
                raw = copy.deepcopy(self.raw)
                raw[0][key] = invalid
                cases.append((raw, self.dispatch))
        for raw, dispatch in cases:
            with self.subTest(first=first, count=len(raw)), self.assertRaises((ValueError, RuntimeError, SchemaError)):
                Registry(raw, dispatch)
        with self.assertRaises(ValueError):
            unique_pairs([("type", "object"), ("type", "array")])

    def test_flag_is_strict_without_exposing_values(self):
        self.assertFalse(enabled({}, "FEATURE"))
        self.assertFalse(enabled({"FEATURE": "0"}, "FEATURE"))
        self.assertTrue(enabled({"FEATURE": "1"}, "FEATURE"))
        with self.assertRaisesRegex(ValueError, "^FEATURE must be 0 or 1$"):
            enabled({"FEATURE": "fixture-invalid"}, "FEATURE")
