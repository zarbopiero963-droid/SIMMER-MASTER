"""Fixture-only tests for bounded SIM catalogue scans; no provider credentials."""
import json
import unittest
from urllib.parse import parse_qs, urlsplit

from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads
from simmer_master.sim_catalog_scan import SimCatalogScan
from simmer_master.sim_catalog_scope import SimCatalogScope

AGENT = "fixture-agent"


def row(market_id, **kwargs):
    return {"id": market_id, "question": "Fixture "+market_id, "status": "active",
            "current_probability": 0.6, **kwargs}


def setup(values):
    calls = []

    def fixture(method, url, headers, timeout):
        target = urlsplit(url)
        assert method == "GET" and target.scheme == "https" and target.netloc == "api.simmer.markets"
        query = parse_qs(target.query)
        calls.append((target.path, query))
        if target.path == "/api/sdk/agents/me" and not query:
            data = {"agent_id": AGENT, "real_trading_enabled": True}
        elif target.path == "/api/sdk/markets" and query.get("venue") == ["sim"]:
            data = values[int(query["offset"][0])]
        else:
            raise AssertionError("Unexpected egress")
        if type(data) is HttpResponse:
            return data
        return HttpResponse(200, {"content-type": "application/json"}, json.dumps(data).encode())

    reads = SimmerRestReads(transport=fixture, catalog_enabled=True, api_key="fixture-only",
                            authorised_sim_agent_id=AGENT)
    return SimCatalogScan(SimCatalogScope(reads)), calls


class SimCatalogScanTests(unittest.TestCase):
    def test_scoped_pages_aggregate_observed_tags_and_only_attested_event_memberships(self):
        scope, calls = setup({
            0: {"total": 3, "markets": [row("m1", tags=["sports","nfl","sports"], event_id="e",
                                           event_name="Fixture event", outcome_name="A"),
                                        row("m2", tags=["sports"], event_id=None)]},
            2: {"total": 3, "markets": [row("m3", tags=["sports","college"], event_id="e",
                                           outcome_name="", event_ref="provider-event-ref")]},
        })
        result = scope.scan(venue="sim", limit=2, max_pages=4, tags="sports,new-tag", q="league test",
                            sort="created", tradeable_only=False, max_hours_to_resolution=72)
        self.assertEqual(result["observed_market_count"], 3)
        self.assertEqual([x["tag"] for x in result["observed_tags"]], ["college", "nfl", "sports"])
        self.assertEqual(result["observed_tags"][-1]["market_count"], 3)
        self.assertEqual(result["observed_events"], [
            {"event_id": "e", "markets": [
                {"market_id": "m1", "event_name": "Fixture event", "outcome_name": "A"},
                {"market_id": "m3", "event_ref": "provider-event-ref"},
            ]},
        ])
        self.assertEqual(result["stop_reason"], "end_of_window")
        self.assertEqual([x["accepted_count"] for x in result["pages"]], [2, 1])
        self.assertIs(result["snapshot_attested"], False)
        self.assertNotIn("global_complete", result)
        self.assertFalse({"country", "league", "category"} & set(result))
        expected = {"venue":["sim"],"limit":["2"],"tags":["sports,new-tag"],"q":["league test"],
                    "sort":["created"],"tradeable_only":["false"],"max_hours_to_resolution":["72"]}
        self.assertEqual(calls, [
            ("/api/sdk/agents/me", {}), ("/api/sdk/markets", {**expected,"offset":["0"]}),
            ("/api/sdk/agents/me", {}), ("/api/sdk/markets", {**expected,"offset":["2"]}),
        ])

    def test_headroom_budget_capped_final_and_unknown_total(self):
        cases = [
            (0, 1, 1, {"total": 4, "markets": [row("first")]}, "page_budget", 1, False),
            (999, 1, 10, {"total":1000, "markets":[row("cap")], "truncated":True},
             "capped_window", None, True),
            (0, 1, 5, {"markets":[row("unknown", tags=["novel"])]}, "unknown_window", None, False),
        ]
        for offset, limit, budget, payload, status, next_offset, capped in cases:
            with self.subTest(state=status):
                scope, calls = setup({offset: payload})
                result = scope.scan(venue="sim", offset=offset, limit=limit, max_pages=budget)
                self.assertEqual(result["stop_reason"], status)
                self.assertEqual(result["next_offset"], next_offset)
                self.assertIs(result["provider_cap_observed"], capped)
                self.assertEqual(result["observed_market_count"], 1)
                self.assertEqual(len(calls), 2)

    def test_last_page_bounded_to_remaining_provider_window(self):
        scope, calls = setup({
            997: {"total":1000, "markets":[row("a"),row("b")], "truncated":True},
            999: {"total":1000, "markets":[row("c")], "truncated":True},
        })
        result = scope.scan(venue="sim", offset=997, limit=2, max_pages=3)
        self.assertEqual([x["limit"] for x in result["pages"]], [2,1])
        self.assertEqual(result["stop_reason"], "capped_window")
        self.assertEqual(calls[-1][1]["limit"], ["1"])

    def test_drift_short_and_duplicates_preserve_only_prior_verified_observations(self):
        first = {"total":5, "markets":[row("a", tags=["observed"]), row("b")]}
        cases = [
            ({"total":6,"markets":[row("w"),row("x")]}, "total_drift"),
            ({"markets":[row("w"),row("x")]}, "total_drift"),
            ({"total":5,"markets":[row("w")]}, "short_page"),
            ({"total":5,"markets":[row("a"),row("x")]}, "repeated_market_id"),
        ]
        for second, reason in cases:
            scope, calls = setup({0:first,2:second})
            result = scope.scan(venue="sim", limit=2, max_pages=3)
            self.assertEqual(result["stop_reason"], reason)
            self.assertIsNone(result["next_offset"])
            self.assertEqual([x["market_id"] for x in result["observed_markets"]], ["a","b"])
            self.assertEqual([x["accepted_count"] for x in result["pages"]], [2,0])
            self.assertEqual(result["observed_tags"], [{"tag":"observed","market_count":1}])
            self.assertEqual(len(calls), 4)

    def test_rate_limit_has_no_retry_and_no_first_page_false_progress(self):
        limited = HttpResponse(429, {"Retry-After": "9"}, b"not disclosed")
        scope, calls = setup({0: {"total":5,"markets":[row("a")]}, 1: limited})
        result = scope.scan(venue="sim", limit=1, max_pages=4)
        self.assertEqual(result["stop_reason"], "rate_limited")
        self.assertEqual(result["failure"]["code"], "RATE_LIMITED")
        self.assertEqual(result["failure"]["retry_after_ms"], 9000)
        self.assertIsNone(result["next_offset"])
        self.assertEqual(len(calls), 4)
        scope, calls = setup({0:limited})
        with self.assertRaises(ProviderError) as caught:
            scope.scan(venue="sim", max_pages=3)
        self.assertEqual(caught.exception.code, "RATE_LIMITED")
        self.assertEqual(len(calls), 2)

    def test_bad_venue_page_budget_and_filters_never_leave_the_process(self):
        scope, calls = setup({})
        for params in ({"venue":"LIVE","max_pages":1}, {"venue":"SIM","max_pages":1},
                       {"venue":"sim","max_pages":True}, {"venue":"sim","max_pages":21},
                       {"venue":"sim","max_pages":0}, {"venue":"sim","max_pages":1,"tags":"sport,,x"},
                       {"venue":"sim","max_pages":1,"offset":999,"limit":2}):
            with self.subTest(params=params),self.assertRaises(ProviderError):
                scope.scan(**params)
        with self.assertRaises(TypeError):
            scope.scan(max_pages=1)
        self.assertEqual(calls, [])
