import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from simmer_master import mcp_stdio as gateway
import unittest

from simmer_master.mcp.registry import Registry, pack
from simmer_master.mcp.registry_audit import compare, compare_profile

ROOT = Path(__file__).resolve().parents[1]


class ProfileRegistryTests(unittest.TestCase):
    def test_exact_profile_and_authorized_scope(self):
        contract = pack("pr14")[0]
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
        first, second = pack("pr14")[:2]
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

    def test_the_real_gateway_offers_exactly_its_contracts_in_the_recorded_scopes(self):
        report = compare(ROOT / "evidence/total-reconciliation-20261218")

        def observe(**options):
            with patch.object(gateway, "register_resources", wraps=gateway.register_resources) as registration:
                server = gateway.build_server(replay=gateway.ReplayTools(), **options)
            registry = registration.call_args.args[1]

            async def listed():
                from mcp import Client
                async with Client(server, mode="legacy") as c:
                    return await c.session.list_tools()
            names = {tool.name for tool in asyncio.run(listed()).tools}
            self.assertEqual(names, set(registry.dispatch))
            return {name: registry.profile_scopes()[name] for name in names}

        with TemporaryDirectory() as work:
            def directory(name):
                path = Path(work) / name
                path.mkdir(mode=0o700)
                return path

            journal = gateway.Journal(directory("journal"), "test-scope", create=True)
            everything = observe(
                journal=journal, score_preview=gateway.ScorePreview(gateway.fixture_book(), journal),
                fixture_orders=gateway.FixtureOrders(journal), events=gateway.LocalEvents(None),
                agents=gateway.AgentViews(), automation=gateway.ReplayWorker(directory("worker"), create=True))
        groups = {"pr05": "journal", "pr08": "score_preview", "pr09": "fixture_orders", "pr11": "events",
                  "pr12": "agents", "pr14": "replay", "pr17": "automation"}
        self.assertEqual(everything, {tool["name"]: scope for stem, scope in groups.items() for tool in pack(stem)})
        http_scope = frozenset({"sm_capabilities", "sm_replay_tape"})
        for observed, active, scope, applicable in (
                (observe(), {"replay"}, None, 19), (everything, set(groups.values()), None, 49),
                (observe(gateway_transport="streamable-http", tool_scope=http_scope), {"replay"}, http_scope, 2)):
            result = compare_profile(report, observed, active, explicit_scope=scope)
            self.assertEqual((result["unexpected"], result["scope_drift"]), ([], []))  # what is missing went with its provider
            self.assertEqual(len(result["rows"]), 131)
            rows = {row["name"] for row in result["rows"] if row["reason"] is None}
            self.assertEqual((len(rows), set(result["missing"])), (applicable, rows - observed.keys()))
        for variant, name in (("score_catalog", "sm_correct_score_catalog"), ("sim_order", "sm_sim_order")):
            self.assertIn(name, compare_profile(report, {}, {variant})["missing"])
        damaged = {name: scope for name, scope in everything.items() if name != "sm_replay_tape"}
        damaged |= {"sm_renamed": "replay", "sm_capabilities": "events"}
        diff = compare_profile(report, damaged, set(groups.values()))
        self.assertIn("sm_replay_tape", diff["missing"])
        self.assertEqual((diff["unexpected"], diff["scope_drift"]), (["sm_renamed"], ["sm_capabilities"]))
