import json
import unittest

from simmer_master.multiprovider.sx_discovery import _read_context_snapshot, read_toronto_catalog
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
            (200, {"markets": [{"marketHash": A, "sportId": 2, "leagueId": 8, "private": "do not return"}],
                   "nextKey": "p1"}),
            (200, {"markets": [{"marketHash": B, "leagueId": 8, "liveEnabled": False}]})
        ])
        result = read_toronto_catalog(reader, filters={"leagueId": 8})
        self.assertTrue(result.complete)
        self.assertEqual(result.rows, ({"marketHash": A, "sportId": 2, "leagueId": 8},
                                       {"marketHash": B, "leagueId": 8, "liveEnabled": False}))
        self.assertEqual([url for url, _ in self.requests],
                         ["https://api.toronto.sx.bet/markets/active"] * 2)
        self.assertNotIn("paginationKey", self.requests[0][1])
        self.assertEqual(self.requests[1][1]["paginationKey"], "p1")
        self.assertEqual(self.requests[0][1]["leagueId"], self.requests[1][1]["leagueId"])

    def test_documented_market_event_identity_and_legacy_alias(self):
        for identity in ({"sportXeventId":"L8"}, {"sportXEventId":"L8"},
                         {"sportXeventId":"L8","sportXEventId":"L8"}):
            with self.subTest(identity=identity):
                result = read_toronto_catalog(self.reader([(200,{"markets":[
                    {"marketHash":A, **identity}]})]), filters={"eventId":"L8"})
                self.assertTrue(result.complete)
                # Existing normalized D1 output stays stable.
                self.assertEqual(result.rows, ({"marketHash":A,"sportXEventId":"L8"},))
                self.assertEqual(self.requests[0][1]["eventId"],"L8")

    def test_published_names_with_a_tab_are_not_silently_omitted(self):
        names = {"outcomeOneName": "a\tb", "group1": "c\r\nd", "leagueLabel": "Sail GP\t"}
        result = read_toronto_catalog(self.reader([(200, {"markets": [
            {"marketHash": A, **names, "status": "ACTIVE\t", "sportLabel": "x\x1b"}]})]), filters={})
        # A status is not a name, and other control characters stay refused.
        self.assertEqual(result.rows, ({"marketHash": A, **names},))
        result = read_toronto_catalog(self.reader([(200, {"markets": [
            {"marketHash": A, "group1": "g" * 512, "leagueLabel": "l" * 513}]})]), filters={})
        self.assertEqual(result.rows, ({"marketHash": A, "group1": "g" * 512},))
        for kind, filters, row in (
                ("sports", {}, {"sportId": 1, "label": "a\t"}), ("leagues", {}, {"leagueId": 1, "sportId": 1, "label": "a\t"}),
                ("events", {"leagueId": 8}, {"eventId": "L8", "leagueId": 8, "sportId": 1, "status": 1,
                                             "participantOneName": "a\tb", "participantTwoName": "c\nd", "leagueLabel": "e\t"})):
            with self.subTest(kind=kind):
                self.assertEqual(_read_context_snapshot(self.reader([(200, [row])]), kind, filters, 30).rows, (row,))

    def test_market_event_conflicting_invalid_and_missing_identity(self):
        for identity in ({"sportXeventId":"L8","sportXEventId":"L9"},
                         {"sportXeventId":"L8","sportXEventId":None},
                         {"sportXeventId":12}, {"sportXEventId":"   "},
                         {"sportXeventId":"L9"}, {}):
            with self.subTest(identity=identity):
                result=read_toronto_catalog(self.reader([(200,{"markets":[
                    {"marketHash":A,**identity}]})]),filters={"eventId":"L8"})
                self.assertFalse(result.complete)
                self.assertEqual(result.rows, ())
        # Missing identity is not invented for an unfiltered discovery page.
        result=read_toronto_catalog(self.reader([(200,{"markets":[{"marketHash":A}]})]),
                                    filters={})
        self.assertTrue(result.complete)
        self.assertEqual(result.rows, ({"marketHash":A},))

    def test_unfiltered_conflicting_aliases_are_never_silently_selected(self):
        result=read_toronto_catalog(self.reader([(200,{"markets":[
            {"marketHash":A,"sportXeventId":"L8","sportXEventId":"L9"}]})]), filters={})
        self.assertEqual(result.rows, ())
        self.assertFalse(result.complete)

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
                self.assertEqual(row["arguments"], tool.input_schema)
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

    def test_snapshot_continuation_preserves_all_events_and_never_refetches(self):
        from simmer_master.multiprovider.sx_mcp import CONTEXT, build_isolated_registry
        native = [{"eventId": f"L{i}", "leagueId": 8} for i in range(237)]
        calls = []

        def get(url, pairs):
            calls.append((url, dict(pairs)))
            return 200, json.dumps({"status": "success", "data": native}).encode()

        reg = build_isolated_registry(profile=TORONTO, public_transport=get, discovery=True)
        other = build_isolated_registry(profile=TORONTO, public_transport=get, discovery=True)
        head = reg.dispatch[CONTEXT](kind="events", filters={"leagueId": 8}, maxRows=100)
        self.assertEqual((head["complete"], head["totalRows"], len(head["rows"])), (False, 237, 100))
        cursor = head["nextCursor"]
        self.assertTrue(reg.accepts(CONTEXT, "inputSchema", {"cursor": cursor}))
        self.assertFalse(reg.accepts(CONTEXT, "inputSchema", {"cursor": cursor, "filters": {"leagueId": 9}}))
        self.assertFalse(reg.accepts(CONTEXT, "inputSchema", {"cursor": cursor, "maxRows": 1}))
        with self.assertRaisesRegex(ValueError, "SX_CONTEXT_CURSOR_UNAVAILABLE"):
            other.dispatch[CONTEXT](cursor=cursor)
        ahead = cursor.split(".")[0] + ".200"
        with self.assertRaisesRegex(ValueError, "SX_CONTEXT_CURSOR_UNAVAILABLE"):
            reg.dispatch[CONTEXT](cursor=ahead)
        with self.assertRaisesRegex(ValueError, "SX_CONTEXT_CURSOR_UNAVAILABLE"):
            reg.dispatch[CONTEXT](cursor=cursor + "\n")
        native[:]=[{"eventId": "changed", "leagueId": 8}]
        mid = reg.dispatch[CONTEXT](cursor=cursor)
        again = reg.dispatch[CONTEXT](cursor=cursor)
        tail = reg.dispatch[CONTEXT](cursor=mid["nextCursor"])
        self.assertEqual(again["rows"], mid["rows"])
        self.assertEqual([x["eventId"] for page in (head, mid, tail) for x in page["rows"]],
                         [f"L{i}" for i in range(237)])
        self.assertEqual((tail["complete"], tail["nextCursor"]), (True, None))
        self.assertTrue(all(reg.accepts(CONTEXT, "outputSchema", page) for page in (head, mid, tail)))
        self.assertEqual(calls, [("https://api.toronto.sx.bet/fixture/active", {"leagueId": "8"})])

    def test_snapshot_expires_or_hits_capacity_without_silent_refetch_or_eviction(self):
        from simmer_master.multiprovider.sx_discovery import TorontoContextPager
        now = [0.0]
        calls = []

        def get(*args):
            calls.append(args)
            return 200, json.dumps({"status": "success", "data": [
                {"eventId": "L1", "leagueId": 8}, {"eventId": "L2", "leagueId": 8}]}).encode()

        reader = SXV3Read(TORONTO, public_transport=get)
        pager = TorontoContextPager(reader, clock=lambda: now[0])
        one = pager.open("events", {"leagueId": 8}, 1)
        two = pager.open("events", {"leagueId": 8}, 1)
        blocked = pager.open("events", {"leagueId": 8}, 1)
        self.assertEqual(blocked["reason"], "SNAPSHOT_CAPACITY")
        self.assertEqual((one["dataMode"], one["freshness"]), ("PROVIDER_RESPONSE", "WITHIN_READ_WINDOW"))
        self.assertEqual((blocked["dataMode"], blocked["freshness"]), ("NO_DATA", "UNAVAILABLE"))
        now[0] = 19.9
        recent = pager.resume(one["nextCursor"])
        self.assertEqual((recent["complete"], recent["dataMode"], recent["freshness"]),
                         (True, "LOCAL_SNAPSHOT", "WITHIN_READ_WINDOW"))
        now[0] = 20.0
        historical = pager.resume(one["nextCursor"])
        self.assertEqual((historical["complete"], historical["dataMode"], historical["freshness"]),
                         (True, "LOCAL_SNAPSHOT", "HISTORICAL_SNAPSHOT"))
        self.assertTrue(pager.resume(two["nextCursor"])["complete"])
        now[0] = 120.0
        with self.assertRaisesRegex(ValueError, "SX_CONTEXT_CURSOR_UNAVAILABLE"):
            pager.resume(one["nextCursor"])
        self.assertEqual(len(calls), 2)


    def test_invalid_tail_prevents_a_false_first_page(self):
        from simmer_master.multiprovider.sx_discovery import TorontoContextPager
        for tail, reason in (({"eventId": "L100", "leagueId": 99}, "INVALID_PAGE"),
                             ({"eventId": "L0", "leagueId": 8}, "PAGINATION_DRIFT")):
            rows = [{"eventId": f"L{i}", "leagueId": 8} for i in range(100)] + [tail]
            def get(*args):
                return 200, json.dumps({"status": "success", "data": rows}).encode()
            pager = TorontoContextPager(SXV3Read(TORONTO, public_transport=get))
            page = pager.open("events", {"leagueId": 8}, 100)
            self.assertEqual((page["rows"], page["reason"], page["complete"], page["nextCursor"]),
                             ([], reason, False, None))

    def test_market_continuation_crosses_four_pages_preserving_filter_and_line(self):
        from simmer_master.multiprovider.sx_mcp import CATALOG, build_isolated_registry
        batches = []
        def get(url, pairs):
            query = dict(pairs)
            batches.append((url, query))
            i = len(batches)
            row = {"marketHash": f"0x{i:064x}", "leagueId": 8, "line": 6.5}
            data = {"markets": [row]}
            if i < 6:
                data["nextKey"] = f"native-{i}"
            return 200, json.dumps({"status": "success", "data": data}).encode()
        registry = build_isolated_registry(profile=TORONTO, public_transport=get, discovery=True)
        args = {"filters": {"leagueId": 8, "pageSize": 1}, "maxPages": 4}
        first = registry.dispatch[CATALOG](**args)
        self.assertEqual((len(first["markets"]), first["reason"]), (4, "PAGE_BUDGET"))
        token = first["nextCursor"]
        self.assertTrue(registry.accepts(CATALOG, "inputSchema", {"cursor": token}))
        self.assertFalse(registry.accepts(CATALOG, "inputSchema", {"cursor": token, **args}))
        self.assertFalse(registry.accepts(CATALOG, "inputSchema",
                                         {"filters": {"type": [1], "betGroup": "group"}}))
        for _ in range(2):
            last = registry.dispatch[CATALOG](cursor=token)
            self.assertTrue(last["complete"])
            self.assertIsNone(last["nextCursor"])
            self.assertEqual(len(last["markets"]), 2)
            self.assertEqual(last["markets"][0]["line"], "6.5")
            self.assertTrue(registry.accepts(CATALOG, "outputSchema", last))
        self.assertEqual([q.get("paginationKey") for _, q in batches], [None] + [f"native-{i}" for i in range(1, 6)])
        self.assertTrue(all(q["leagueId"] == "8" for _, q in batches))
        self.assertNotIn("native-", repr(first))

    def test_market_continuation_rejects_wrong_parent_and_cross_batch_duplicates(self):
        from simmer_master.multiprovider.sx_mcp import CATALOG, build_isolated_registry
        for row, expected in (({"marketHash": A, "leagueId": 8}, "PAGINATION_DRIFT"),
                              ({"marketHash": "0x" + "A" * 64, "leagueId": 8}, "PAGINATION_DRIFT"),
                              ({"marketHash": B, "leagueId": 9}, "INVALID_PAGE")):
            replies = iter([{"markets": [{"marketHash": A, "leagueId": 8}], "nextKey": "next"},
                            {"markets": [row]}])
            def get(*args):
                return 200, json.dumps({"status": "success", "data": next(replies)}).encode()
            registry = build_isolated_registry(profile=TORONTO, public_transport=get, discovery=True)
            first = registry.dispatch[CATALOG](filters={"leagueId": 8}, maxPages=1)
            final = registry.dispatch[CATALOG](cursor=first["nextCursor"])
            self.assertEqual((final["markets"], final["complete"], final["reason"], final["nextCursor"]),
                             ([], False, expected, None))


    def test_market_rate_limit_reuses_only_unconsumed_continuation_and_replay_ages(self):
        from simmer_master.multiprovider.sx_discovery import TorontoMarketPager
        now = [0.0]
        calls = []
        attempts = 0

        def get(url, pairs):
            nonlocal attempts
            attempts += 1
            query = dict(pairs)
            calls.append(query.get("paginationKey"))
            if attempts in (2, 3):
                return 429, b""
            if attempts == 1:
                data = {"markets": [{"marketHash": A}], "nextKey": "native-b"}
            else:
                data = {"markets": [{"marketHash": B}]}
            return 200, json.dumps({"status": "success", "data": data}).encode()

        reader = SXV3Read(TORONTO, public_transport=get)
        pager = TorontoMarketPager(reader, clock=lambda: now[0])
        first = pager.open({}, 2)
        self.assertEqual((len(first["markets"]), first["reason"]), (1, "UPSTREAM_READ_FAILED"))
        token = first["nextCursor"]
        self.assertTrue(token)
        stopped = pager.resume(token)
        self.assertEqual((stopped["markets"], stopped["nextCursor"]), ([], token))
        tail = pager.resume(token)
        self.assertTrue(tail["complete"])
        now[0] = 20.0
        self.assertEqual(pager.resume(token)["freshness"], "HISTORICAL_BATCH")
        now[0] = 120.0
        with self.assertRaisesRegex(ValueError, "SX_MARKET_CURSOR_UNAVAILABLE"):
            pager.resume(token)
        self.assertEqual(calls, [None, "native-b", "native-b", "native-b"])

    def test_hash_case_alias_is_drift_inside_one_batch_but_wire_keeps_native_case(self):
        from simmer_master.multiprovider.sx_discovery import TorontoMarketPager
        upper = "0x" + "A" * 64
        for rows, reason in (([{"marketHash": upper}], None),
                             ([{"marketHash": upper}, {"marketHash": A}], "PAGINATION_DRIFT")):
            reader = SXV3Read(TORONTO, public_transport=lambda *args: (
                200, json.dumps({"status": "success", "data": {"markets": rows}}).encode()))
            result = TorontoMarketPager(reader).open({}, 1)
            self.assertEqual(result["reason"], reason)
            self.assertEqual(result["markets"], rows if reason is None else [])
