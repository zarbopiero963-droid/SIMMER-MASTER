"""Contract tests for the explicit SIM catalogue scope, no provider connection."""
import json
from decimal import Decimal
import unittest
from urllib.parse import parse_qs, urlsplit

from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads
from simmer_master.sim_catalog_scope import SimCatalogScope, _row

AGENT = "fixture-agent"
ROW = {"id": "a", "question": "Fictional provider fixture", "status": "active",
       "current_probability": 0.25, "tags": ["provider-group", "sport-without-taxonomy"],
       "event_id": "event-42", "event_name": "Provider event fixture", "event_ref": None,
       "outcome_name": "Option A", "sim_tradeable": False, "has_fresh_venue_price": True,
       "import_source": "polymarket", "category": "never promote uncontracted fields"}


def setup(payload, *, identity=None, market_status=200, enabled=True):
    calls = []

    def fixture(method, url, headers, timeout):
        target = urlsplit(url)
        calls.append((method, target.scheme, target.netloc, target.path, parse_qs(target.query)))
        if target.path == "/api/sdk/agents/me" and not target.query:
            data = {"agent_id": AGENT, "real_trading_enabled": True} if identity is None else identity
            status = 200
        elif target.path == "/api/sdk/markets":
            data, status = payload, market_status
        else:
            raise AssertionError("Unexpected egress")
        return HttpResponse(status, {"content-type": "application/json"}, (data if isinstance(data, bytes) else json.dumps(data).encode()))

    reads = SimmerRestReads(api_key="fixture-not-a-token", authorised_sim_agent_id=AGENT,
                            catalog_enabled=enabled, transport=fixture)
    return SimCatalogScope(reads), calls


class SimCatalogScopeTests(unittest.TestCase):
    def assert_rejection(self, code, function, **args):
        with self.assertRaises(ProviderError) as caught:
            function(**args)
        self.assertEqual(caught.exception.code, code)

    def test_exact_sim_get_and_scope_pin_under_account_flag_on(self):
        scope, calls = setup({"agent_id": AGENT, "markets": [ROW], "total": 1000,
                              "truncated": True, "capped_at_limit": True})
        result = scope.page(venue="sim", limit=1, offset=0, status="active", q="sports",
                            tags="sports,new-provider-label", sort="recent", tradeable_only=False)
        self.assertEqual(calls, [
            ("GET", "https", "api.simmer.markets", "/api/sdk/agents/me", {}),
            ("GET", "https", "api.simmer.markets", "/api/sdk/markets",
             {"venue": ["sim"], "limit": ["1"], "offset": ["0"], "status": ["active"], "q": ["sports"],
              "tags": ["sports,new-provider-label"], "sort": ["recent"], "tradeable_only": ["false"]}),
        ])
        self.assertEqual(result["observed_tags"], ["provider-group", "sport-without-taxonomy"])
        self.assertEqual(result["markets"][0], {key: value for key, value in ROW.items() if key != "category"})
        self.assertEqual(result["page"], {"limit": 1, "offset": 0, "total": 1000, "next_offset": 1,
                                          "truncated": True, "capped_at_limit": True, "status": "capped_window"})
        self.assertNotIn("agent_id", result)

    def test_exact_lookup_preserves_provider_order_and_reports_not_returned_not_absence(self):
        scope, calls = setup({"markets": [ROW, {**ROW, "id": "c"}], "total": 2})
        out = scope.page(venue="sim", ids=["c", "missing", "a"], limit=3)
        self.assertEqual(calls[-1][-1], {"venue": ["sim"], "limit": ["3"], "offset": ["0"], "ids": ["c,missing,a"]})
        self.assertEqual([x["id"] for x in out["markets"]], ["a", "c"])
        self.assertEqual(out["id_lookup"], {"requested_ids": ["c", "missing", "a"], "not_returned_ids": ["missing"]})
        self.assertIsNone(out["page"]["next_offset"])
        self.assertNotIn("id_lookup", setup({"markets": [], "total": 0})[0].page(venue="sim"))

    def test_exact_lookup_rejects_bad_ids_before_egress_and_unsolicited_rows(self):
        scope, calls = setup({"markets": []})
        for ids, options in (([], {}), (["a", "a"], {}), (["a", False], {}),
                             (["bad/id"], {}), (["a,b"], {}), (["import"], {}),
                             ([str(i) for i in range(51)], {}), (["a"], {"offset": 1}),
                             (["a", "b"], {"limit": 1})):
            self.assert_rejection("VALIDATION_ERROR", scope.page, venue="sim", ids=ids, **options)
        self.assertEqual(calls, [])
        for payload in ({"markets": [{**ROW, "id": "b"}]}, {"markets": [ROW, ROW]},
                        {"markets": [ROW], "total": 200}):
            scope, calls = setup(payload)
            self.assert_rejection("SCHEMA_MISMATCH", scope.page, venue="sim", ids=["a"])
            self.assertEqual(len(calls), 2)

    def test_blank_outcome_label_is_missing_not_a_rejected_page(self):
        scope, calls = setup({"markets": [{**ROW, "outcome_name": ""}],
                              "total": 1})
        projected = scope.page(venue="sim", limit=1)
        self.assertIsNone(projected["markets"][0]["outcome_name"])
        self.assertEqual(projected["markets"][0]["id"], ROW["id"])
        self.assertEqual(len(calls), 2)
        scope, _ = setup({"markets": [{**ROW, "outcome_name": chr(10)}], "total": 1})
        self.assert_rejection("SCHEMA_MISMATCH", scope.page, venue="sim", limit=1)

    def test_negative_inputs_never_reach_identity_or_catalogue(self):
        scope, calls = setup({"markets": []})
        for venue in ("live", "polymarket", "SIM", "sandbox", "simmer", None):
            self.assert_rejection("SCOPE_DENIED", scope.page, venue=venue)
        for kwargs in ({"limit": 501}, {"limit": True}, {"offset": 1000}, {"offset": True},
                       {"offset": 999, "limit": 2}, {"q": "a"}, {"tags": "x,,y"},
                       {"tags": "sports,sports"}, {"tradeable_only": 1}, {"sort": ["volume"]}):
            self.assert_rejection("VALIDATION_ERROR", scope.page, venue="sim", **kwargs)
        with self.assertRaises(TypeError):
            scope.page()
        with self.assertRaises(TypeError):
            scope.page(venue="sim", import_source="polymarket")
        self.assertEqual(calls, [])

    def test_identity_fail_closed_and_cross_venue_response(self):
        for identity in ({"agent_id": "other", "real_trading_enabled": True},
                         {"agent_id": AGENT}, {"agent_id": AGENT, "real_trading_enabled": "false"}):
            scope, calls = setup({"markets": []}, identity=identity)
            self.assert_rejection("SCOPE_DENIED", scope.page, venue="sim")
            self.assertEqual(len(calls), 1)
        for payload in ({"markets": [], "agent_id": "other"}, {"markets": [], "venue": "kalshi"},
                        {"markets": [{**ROW, "venue": "polymarket"}]}):
            scope, calls = setup(payload)
            self.assert_rejection("SCOPE_DENIED", scope.page, venue="sim")
            self.assertEqual(len(calls), 2)

    def test_unknown_short_exhausted_and_limited_windows(self):
        minimal = {k: ROW[k] for k in ("id", "status", "question", "current_probability")}
        cases = [
            ({"markets": [minimal]}, 0, 1, "unknown_window", 1, None),
            ({"markets": [minimal], "total": 6}, 0, 2, "unstable_window", None, None),
            ({"markets": [minimal], "total": 6}, 5, 1, "end_of_window", None, None),
            ({"markets": [minimal], "total": 6, "truncated": False}, 0, 1, "more_in_window", 1, False),
            ({"markets": [minimal], "total": 1000}, 999, 1, "capped_window", None, None),
            ({"markets": [], "total": 0, "empty_reason": "filtered_untradeable",
              "matched_before_tradeable_filter": 20}, 0, 500, "end_of_window", None, None),
        ]
        for payload, offset, limit, state, next_offset, truncated in cases:
            with self.subTest(state=state):
                scope, calls = setup(payload)
                result = scope.page(venue="sim", offset=offset, limit=limit)
                self.assertEqual(result["page"]["status"], state)
                self.assertEqual(result["page"]["next_offset"], next_offset)
                self.assertIs(result["page"]["truncated"], truncated)
                self.assertEqual(result["observed_tags"], [])
                self.assertEqual(result["markets"], payload["markets"])
                self.assertEqual(result["empty_reason"], payload.get("empty_reason"))
                self.assertEqual(result["matched_before_tradeable_filter"],
                                 payload.get("matched_before_tradeable_filter"))
                self.assertEqual(len(calls), 2)

    def test_provider_probability_does_not_round_an_interior_value_to_certainty(self):
        payload = json.dumps({"markets": [{**ROW, "external_price_yes": 0.25}]}).encode()
        for key in ("current_probability", "external_price_yes"):
            field = ('"' + key + '": ').encode()
            for raw in (b"1e-500", b"0.99999999999999999999999999999"):
                with self.subTest(key=key, raw=raw):
                    scope, calls = setup(payload.replace(field + b"0.25", field + raw))
                    self.assert_rejection("SCHEMA_MISMATCH", scope.page, venue="sim")
                    self.assertEqual([call[3] for call in calls], ["/api/sdk/agents/me", "/api/sdk/markets"])
        for raw, expected in ((b"0", 0), (b"1", 1), (b"0.25", 0.25)):
            scope, _ = setup(payload.replace(b"0.25", raw))
            row = scope.page(venue="sim")["markets"][0]
            self.assertEqual((row["current_probability"], row["external_price_yes"]), (expected, expected))
            self.assertFalse({"price", "bid", "ask", "quote_ts"} & set(row))

    def test_observed_numbers_preserve_absent_null_zero_and_server_signed_time(self):
        scope, _ = setup({"markets": [
            {"id": "missing", "question": "One", "status": "active", "current_probability": 0.6},
            {**ROW, "id": "null", "external_price_yes": None, "volume_24h": None, "seconds_to_resolution": None},
            {**ROW, "id": "zero", "outcome_name": "", "external_price_yes": 0, "volume_24h": 0,
             "seconds_to_resolution": 0},
            {**ROW, "id": "past", "external_price_yes": 1.0, "volume_24h": 103.25,
             "seconds_to_resolution": -0.5},
            {**ROW, "id": "future", "external_price_yes": 0.625, "volume_24h": 12,
             "seconds_to_resolution": 123.75, "currency": "DO-NOT-INFER", "liquidity": 9999},
        ]})
        missing, null, zero, past, future = scope.page(venue="sim")["markets"]
        fields = ("external_price_yes", "volume_24h", "seconds_to_resolution")
        self.assertFalse(set(fields) & set(missing))
        self.assertEqual(tuple(null[k] for k in fields), (None, None, None))
        self.assertEqual(tuple(zero[k] for k in fields), (0, 0, 0))
        self.assertIsNone(zero["outcome_name"])
        self.assertEqual(tuple(past[k] for k in fields), (1.0, 103.25, -0.5))
        self.assertEqual(tuple(future[k] for k in fields), (0.625, 12, 123.75))
        self.assertFalse({"currency", "liquidity"} & set(future))

    def test_observed_numbers_reject_wrong_types_nonfinite_overflow_and_fake_zero(self):
        for key, value in (
            ("external_price_yes", "-0.01"), ("external_price_yes", True),
            ("external_price_yes", Decimal("-0.00001")), ("external_price_yes", Decimal("1.00001")),
            ("volume_24h", Decimal("-1e-500")), ("volume_24h", Decimal("1e400")),
            ("volume_24h", 10**400), ("volume_24h", []), ("volume_24h", Decimal("NaN")),
            ("seconds_to_resolution", Decimal("-Infinity")), ("seconds_to_resolution", Decimal("1e-500")),
            ("seconds_to_resolution", False), ("seconds_to_resolution", ""),
        ):
            with self.subTest(key=key, value=value):
                self.assert_rejection("SCHEMA_MISMATCH", lambda: _row({**ROW, key: value}))
        for invalid in (False, "0.5", 1.1, -0.01, float("inf")):
            scope, calls = setup({"markets": [{**ROW, "external_price_yes": invalid}]})
            self.assert_rejection("SCHEMA_MISMATCH", scope.page, venue="sim")
            self.assertEqual(len(calls), 2)

    def test_malformed_paging_does_not_fall_back(self):
        for payload in ({"markets": [ROW, ROW]}, {"markets": [ROW], "total": 0},
                        {"markets": [], "truncated": 1}, {"markets": [], "total": 1001},
                        {"markets": [{**ROW, "tags": "not-an-array"}]}):
            scope, calls = setup(payload)
            self.assert_rejection("SCHEMA_MISMATCH", scope.page, venue="sim")
            self.assertEqual(len(calls), 2)
        scope, calls = setup({}, market_status=429)
        self.assert_rejection("RATE_LIMITED", scope.page, venue="sim")
        self.assertEqual(len(calls), 2)
