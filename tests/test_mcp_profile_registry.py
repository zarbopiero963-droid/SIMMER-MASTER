from pathlib import Path
import unittest

from simmer_master.mcp.registry import Registry, pack
from simmer_master.mcp.registry_audit import compare

ROOT = Path(__file__).resolve().parents[1]


class ProfileRegistryTests(unittest.TestCase):
    def test_exact_profile_and_authorized_scope(self):
        contract = pack("pr02")[0]
        name = contract["name"]
        registry = Registry([contract], {name: "handler"},
                            scopes={name: "base"}, transport="streamable-http",
                            authorized_scope=frozenset({name}))
        self.assertEqual(registry.profile_scopes(), {name: "base"})
        self.assertEqual([tool.name for tool in registry.tools()], [name])
        with self.assertRaises(ValueError):
            Registry([contract], {name: "handler"}, scopes={},
                     transport="streamable-http")
        with self.assertRaises(ValueError):
            Registry([contract], {name: "handler"}, scopes={name: "base"},
                     transport="streamable-http",
                     authorized_scope=frozenset({"sm_missing"}))

    def test_hidden_tool_is_not_discovered_dispatched_or_validated(self):
        first, second = pack("pr02")[:2]
        allowed, hidden = first["name"], second["name"]
        registry = Registry([first, second], {allowed: "one", hidden: "two"},
                            scopes={allowed: "base", hidden: "base"},
                            transport="streamable-http",
                            authorized_scope=frozenset({allowed}))
        self.assertEqual(list(registry.dispatch), [allowed])
        self.assertEqual([x.name for x in registry.tools()], [allowed])
        self.assertNotIn(hidden, registry.profile_scopes())
        self.assertFalse(registry.accepts(hidden, "inputSchema", {}))
        with self.assertRaises(ValueError):
            Registry([first, second], {allowed: "one"},
                     scopes={allowed: "base", hidden: "base"},
                     transport="streamable-http", authorized_scope=frozenset({allowed}))

    def test_b_c_crosswalk_preserves_every_row_without_binding(self):
        report = compare(ROOT / "evidence/total-reconciliation-20261218")
        self.assertEqual(len(report["operations"]), 88)
        self.assertEqual(len(report["surfaces"]), 131)
        self.assertEqual(len({x["id"] for x in report["surfaces"]}), 131)
        self.assertEqual(sum(x["surface"] == "gateway" for x in report["surfaces"]), 97)
        self.assertEqual(sum(not x["nominal_surface_ids"] for x in report["operations"]), 21)
        self.assertTrue(any(x["surface"] == "cli" for x in report["surfaces"]))
        self.assertTrue(all(x["test_authentic"] == "NOT_RUN" for x in report["operations"]))
