import json
import unittest

from simmer_master.multiprovider.sx_discovery import read_toronto_catalog
from simmer_master.multiprovider.sx_v3_read import SXV3Read, TORONTO

A = "0x" + "a" * 64
B = "0x" + "b" * 64


class TorontoDiscoveryTests(unittest.TestCase):
    def reader(self, replies):
        self.requests = []
        outcomes = iter(replies)

        def get(url, pairs):
            self.requests.append((url, dict(pairs)))
            status, data = next(outcomes)
            return status, json.dumps({"status": "success", "data": data}).encode()

        return SXV3Read(TORONTO, public_transport=get)

    def test_short_page_uses_only_official_cursor_and_projects(self):
        reader = self.reader([
            (200, {"markets": [{"marketHash": A, "sportId": 2, "private": "do not return"}],
                   "nextKey": "p1"}),
            (200, {"markets": [{"marketHash": B, "liveEnabled": False}]})
        ])
        result = read_toronto_catalog(reader, filters={"leagueId": 8})
        self.assertTrue(result.complete)
        self.assertEqual(result.rows, ({"marketHash": A, "sportId": 2},
                                       {"marketHash": B, "liveEnabled": False}))
        self.assertEqual([url for url, _ in self.requests],
                         ["https://api.toronto.sx.bet/markets/active"] * 2)
        self.assertNotIn("paginationKey", self.requests[0][1])
        self.assertEqual(self.requests[1][1]["paginationKey"], "p1")
        self.assertEqual(self.requests[0][1]["leagueId"], self.requests[1][1]["leagueId"])

    def test_no_caller_cursor_identity_or_scope_override(self):
        reader = self.reader([])
        for filters in ({"paginationKey": "x"}, {"account": "other"},
                        {"environment": "LIVE"}, {"url": "https://example.invalid"}):
            with self.assertRaises(ValueError):
                read_toronto_catalog(reader, filters=filters)
        self.assertFalse(self.requests)

    def test_no_fallback_on_provider_deny_or_empty_terminal(self):
        denied = read_toronto_catalog(self.reader([(403, {})]), filters={})
        self.assertEqual((denied.rows, denied.complete, denied.reason),
                         ((), False, "UPSTREAM_READ_FAILED"))
        self.assertEqual(len(self.requests), 1)
        empty = read_toronto_catalog(self.reader([(200, {"markets": []})]), filters={})
        self.assertEqual((empty.rows, empty.complete, empty.reason), ((), True, None))


class TorontoRegistryTests(unittest.TestCase):
    def test_opt_in_and_output_contract(self):
        from simmer_master.multiprovider.sx_mcp import CATALOG, build_isolated_registry

        queries = []

        def get(url, pairs):
            queries.append((url, dict(pairs)))
            return 200, json.dumps({"status": "success", "data": {"markets": [{"marketHash": A}]}}).encode()

        disabled = build_isolated_registry(profile=TORONTO, public_transport=get)
        enabled = build_isolated_registry(profile=TORONTO, public_transport=get, discovery=True)
        self.assertNotIn(CATALOG, disabled.dispatch)
        self.assertFalse(enabled.accepts(CATALOG, "inputSchema", {"filters": {"account": "other"}}))
        self.assertFalse(enabled.accepts(CATALOG, "inputSchema", {"filters": {"paginationKey": "x"}}))
        args = {"filters": {}}
        self.assertTrue(enabled.accepts(CATALOG, "inputSchema", args))
        result = enabled.dispatch[CATALOG](**args)
        self.assertTrue(enabled.accepts(CATALOG, "outputSchema", result))
        self.assertTrue(result["complete"])
        self.assertEqual(result["source"], "ISOLATED_BACKEND")
        self.assertEqual(result["reference_environment"], "TORONTO")
        self.assertEqual(queries[0][0], "https://api.toronto.sx.bet/markets/active")

    def test_capability_view_tracks_actual_scoped_contracts_without_transport(self):
        from simmer_master.multiprovider.ledger import Account
        from simmer_master.multiprovider.sx_mcp import CAPABILITIES, build_isolated_registry

        queries = []
        def must_not_call(*args):
            queries.append(args)
            raise AssertionError("Capability discovery must not access the provider")

        public = build_isolated_registry(profile=TORONTO, public_transport=must_not_call, discovery=True)
        synthetic_owner = "0x" + "e" * 40
        scoped = build_isolated_registry(
            profile=TORONTO, public_transport=must_not_call, scoped_transport=lambda *args: must_not_call(*args),
            account=Account(TORONTO, synthetic_owner, "private-portfolio", "USDC"),
            scopes=frozenset({"MARKET_DATA_READ"}), discovery=True)
        disabled = build_isolated_registry(profile=TORONTO, public_transport=must_not_call)

        self.assertNotIn(CAPABILITIES, disabled.dispatch)
        for registry, expected in ((public, {"sx_public"}), (scoped, {"sx_public", "sx_market_data"})):
            result = registry.dispatch[CAPABILITIES]()
            self.assertTrue(registry.accepts(CAPABILITIES, "outputSchema", result))
            self.assertFalse(registry.accepts(CAPABILITIES, "inputSchema", {"includeHidden": True}))
            self.assertEqual({e["scope"] for e in result["operations"]}, expected)
            self.assertEqual(result["provider_availability"], "NOT_PROBED")
            for row in result["operations"]:
                tool = next(t for t in registry.tools() if t.name == row["tool"])
                self.assertEqual(row["arguments"], tool.inputSchema)
                self.assertEqual(set(row), {"operation", "tool", "scope", "arguments"})
            self.assertNotIn(synthetic_owner, repr(result))
            self.assertNotIn("private-portfolio", repr(result))
        self.assertNotIn("sm_sx_get_best_odds_v3",
                         {r["tool"] for r in public.dispatch[CAPABILITIES]()["operations"]})
        self.assertIn("sm_sx_get_best_odds_v3",
                      {r["tool"] for r in scoped.dispatch[CAPABILITIES]()["operations"]})
        self.assertNotIn("sm_sx_get_user_balance_v3",
                         {r["tool"] for r in scoped.dispatch[CAPABILITIES]()["operations"]})
        self.assertFalse(queries)

    def test_public_context_sports_leagues_events_and_filters(self):
        from simmer_master.multiprovider.sx_mcp import CONTEXT, build_isolated_registry
        replies = iter([[{"sportId": 5, "label": "Soccer", "extraProvider": "omitted"}],
            [{"leagueId": 8, "sportId": 5, "label": "League"}],
            [{"eventId": "L8", "leagueId": 8, "participantOneName": "Home", "status": 1,
              "externalEventId": "unnecessary"}]])
        sent = []

        def get(url, pairs):
            sent.append((url, dict(pairs)))
            return 200, json.dumps({"status": "success", "data": next(replies)}).encode()

        disabled = build_isolated_registry(profile=TORONTO, public_transport=get)
        enabled = build_isolated_registry(profile=TORONTO, public_transport=get, discovery=True)
        self.assertNotIn(CONTEXT, disabled.dispatch)
        for args in ({"kind": "events", "filters": {}}, {"kind": "sports", "filters": {"url": "x"}},
                     {"kind": "leagues", "filters": {"sportId": True}},
                     {"kind": "events", "filters": {"leagueId": 8, "environment": "LIVE"}}):
            self.assertFalse(enabled.accepts(CONTEXT, "inputSchema", args))
        self.assertEqual(sent, [])
        for kind, filters, key in (("sports", {}, "sportId"),
                                   ("leagues", {"sportId": 5}, "leagueId"),
                                   ("events", {"leagueId": 8}, "eventId")):
            args = {"kind": kind, "filters": filters}
            self.assertTrue(enabled.accepts(CONTEXT, "inputSchema", args))
            result = enabled.dispatch[CONTEXT](**args)
            self.assertTrue(enabled.accepts(CONTEXT, "outputSchema", result))
            self.assertTrue(result["complete"])
            self.assertEqual(len(result["rows"]), 1)
            self.assertIn(key, result["rows"][0])
            self.assertNotIn("extraProvider", result["rows"][0])
            self.assertNotIn("externalEventId", result["rows"][0])
        base = "https://api.toronto.sx.bet"
        self.assertEqual(sent, [(base + "/sports", {}), (base + "/leagues/active", {"sportId": "5"}),
                                (base + "/fixture/active", {"leagueId": "8"})])

    def test_public_context_disambiguates_truncated_invalid_denied_and_empty(self):
        from simmer_master.multiprovider.sx_discovery import read_toronto_context
        for status, rows, reason, size in (
            (200, [{"eventId": "L1", "leagueId": 8}, {"eventId": "L2", "leagueId": 8}], "ROW_BUDGET", 1),
            (200, [{"eventId": "L1", "leagueId": 9}], "INVALID_PAGE", 0),
            (200, [{"eventId": "L1", "leagueId": 8}, {"eventId": "L1", "leagueId": 8}], "PAGINATION_DRIFT", 0),
            (403, [], "UPSTREAM_READ_FAILED", 0), (200, [], None, 0)):
            limit = 1 if reason == "ROW_BUDGET" else 10
            reader = SXV3Read(TORONTO, public_transport=lambda *args: (
                status, json.dumps({"status": "success", "data": rows}).encode()))
            result = read_toronto_context(reader, kind="events", filters={"leagueId": 8}, max_rows=limit)
            self.assertEqual((result.reason, len(result.rows), result.complete),
                             (reason, size, reason is None))
