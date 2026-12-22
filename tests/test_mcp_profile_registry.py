import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp import types
from simmer_master import mcp_stdio as gateway
import unittest

from simmer_master.mcp.registry import Registry, pack
from simmer_master.mcp.registry_audit import compare, compare_profile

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

    def test_real_gateway_discovery_and_explicit_exclusions(self):
        report = compare(ROOT / "evidence/total-reconciliation-20261218")

        def no_transport(*args):
            self.fail("Discovery attempted I/O")

        def observe(reads, **options):
            with patch.object(gateway, "register_resources", wraps=gateway.register_resources) as registration:
                server = gateway.build_server(reads, **options)
            registry = registration.call_args.args[1]
            async def listed():
                from mcp import Client
                async with Client(server, mode="legacy") as c:
                    return await c.session.list_tools()
            response = asyncio.run(listed())
            names = {tool.name for tool in response.tools}
            self.assertEqual(names, set(registry.dispatch))
            return {name: registry.profile_scopes()[name] for name in names}

        reads = gateway.SimmerRestReads(transport=no_transport, catalog_enabled=True,
                                       portfolio_enabled=True, risk_enabled=True, events_enabled=True,
                                       authorised_sim_agent_id="fixture-agent")
        base = observe(reads)
        with TemporaryDirectory() as work:
            def directory(name):
                path = Path(work) / name
                path.mkdir(mode=0o700)
                return path

            journal = gateway.Journal(directory("journal"), "test-scope", create=True)
            composite = observe(
                reads, journal=journal, sim_fixture=True,
                catalog=gateway.CatalogReads(reads), portfolio=gateway.PortfolioReads(reads),
                score_preview=gateway.ScorePreview(gateway.fixture_book(), journal),
                fixture_orders=gateway.FixtureOrders(journal), risk=gateway.RiskReads(reads),
                events=gateway.AlertReads(reads), agents=gateway.AgentViews(),
                replay=gateway.ReplayTools(reads),
                automation=gateway.ReplayWorker(directory("worker"), create=True),
                sdk_status_enabled=True, sim_catalog_page_enabled=True,
                sim_catalog_scan_enabled=True, sim_catalog_recovery_key=b"x" * 32,
                sim_market_observation_enabled=True, sim_venue_book_enabled=True,
                sim_market_history_archive=gateway.SimCatalogHistoryArchive(
                    gateway.SimCatalogHistoryStore(directory("history"))),
                sim_market_book_archive=gateway.SimCatalogBookArchive(directory("book")),
            )
        catalog = gateway.CatalogReads(reads)
        score = observe(reads, catalog=catalog, score_catalog=gateway.ScoreCatalogReads(catalog))
        http_scope = frozenset({"sm_public_featured_skill_weather",
                                "sm_public_sdk_agent_leaderboard", "sm_public_venue_leaderboard"})
        http = observe(reads, catalog=catalog, gateway_transport="streamable-http", tool_scope=http_scope)
        groups = {"base", "catalog", "journal", "sim_fixture", "portfolio", "score_preview",
                  "fixture_orders", "risk", "events", "agents", "replay", "automation",
                  "sdk_status", "sim_catalog_page", "sim_catalog_scan", "sim_catalog_recovery",
                  "sim_market_observation", "sim_venue_book", "sim_history_archive", "sim_book_archive"}
        cases = [(base, {"base"}, None), (composite, groups, None),
                 (score, {"base", "catalog", "score_catalog"}, None),
                 (http, {"base", "catalog", "http_explicit_catalog"}, http_scope)]
        covered = set()
        for observed, active, scope in cases:
            result = compare_profile(report, observed, active, explicit_scope=scope)
            self.assertEqual((result["missing"], result["unexpected"], result["scope_drift"]),
                             ([], [], []))
            self.assertEqual(len(result["rows"]), 131)
            covered.update(row["id"] for row in result["rows"] if row["reason"] is None)
        self.assertEqual(len(covered), 97)
        damaged = dict(base)
        damaged.pop("sm_briefing")
        damaged["sm_renamed"] = "base"
        damaged["sm_get_health"] = "catalog"
        diff = compare_profile(report, damaged, {"base"})
        self.assertEqual(diff["missing"], ["sm_briefing"])
        self.assertEqual(diff["unexpected"], ["sm_renamed"])
        self.assertEqual(diff["scope_drift"], ["sm_get_health"])
