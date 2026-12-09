"""Signed SIM catalogue recovery against a deny-by-default local provider fixture."""
from collections import deque
import json
import unittest
from urllib.parse import parse_qs, urlsplit

from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads
from simmer_master.sim_catalog_recovery import SimCatalogRecovery
from simmer_master.sim_catalog_scope import SimCatalogScope

KEY = bytes(range(32))  # deliberately non-secret test fixture; never a production key
FIXTURE_AGENT = "fixture-agent"


def row(market_id, **kwargs):
    return {"id": market_id, "question": "Fixture "+market_id, "status": "active",
            "current_probability": 0.6, **kwargs}


def page(*rows, **kwargs):
    return {"total": 3, "markets": list(rows), **kwargs}


def setup(values, *, now=None, key=KEY):
    calls = []
    remaining = {offset: deque(seq) for offset, seq in values.items()}

    def fixture(method, url, headers, timeout):
        target = urlsplit(url)
        assert method == "GET" and target.scheme == "https" and target.netloc == "api.simmer.markets"
        query = parse_qs(target.query)
        calls.append((target.path, query))
        if target.path == "/api/sdk/agents/me" and not query:
            data = {"agent_id": FIXTURE_AGENT, "real_trading_enabled": True}
        elif target.path == "/api/sdk/markets" and query.get("venue") == ["sim"]:
            data = remaining[int(query["offset"][0])].popleft()
        else:
            raise AssertionError("Unexpected egress")
        if type(data) is HttpResponse:
            return data
        return HttpResponse(200, {"content-type": "application/json"}, json.dumps(data).encode())

    reads = SimmerRestReads(catalog_enabled=True, transport=fixture, api_key="fixture-only",
                            authorised_sim_agent_id=FIXTURE_AGENT)
    kwargs = {"clock": lambda: now[0]} if now is not None else {}
    return SimCatalogRecovery(SimCatalogScope(reads), checkpoint_key=key, **kwargs), calls


def ids(result):
    return [obs["market"]["id"] for obs in result["observations"]]


def market_offsets(calls):
    return [int(query["offset"][0]) for path, query in calls if path == "/api/sdk/markets"]


class SimCatalogRecoveryTests(unittest.TestCase):
    def rejects(self, fn, code, **kwargs):
        with self.assertRaises(ProviderError) as caught:
            fn(**kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_signed_checkpoint_resumes_exact_filters_across_driver_instances(self):
        kwargs = {"venue":"sim","limit":1,"tags":"sports,new-facet","tradeable_only":False}
        a = row("a", event_id="e", outcome_name="A", tags=["z","a"], external_price_yes=0.1)
        b = row("b", event_id="e", outcome_name="B")
        running, calls = setup({0:[page(a)]})
        first = running.run(max_requests=1, **kwargs)
        self.assertEqual(ids(first), ["a"])
        self.assertEqual(first["observed_market_count"],1)
        self.assertEqual(first["next_offset"],1)
        self.assertEqual(market_offsets(calls),[0])
        replacement, calls = setup({0:[page({**a,"tags":["a","z"],"external_price_yes":0.95,
                                          "volume_24h":300,"seconds_to_resolution":23})],
                                    1:[page(b)],2:[page(row("c"))]})
        resumed = replacement.run(max_requests=3, checkpoint=first["checkpoint"], **kwargs)
        self.assertEqual(ids(resumed),["b","c"])
        self.assertEqual(resumed["observed_market_count"],3)
        self.assertEqual(resumed["episode_id"],first["episode_id"])
        self.assertEqual([x["disposition"] for x in resumed["pages"]],["anchor_matched","accepted","accepted"])
        self.assertFalse(resumed["snapshot_attested"])
        self.assertEqual(resumed["stop_reason"],"end_of_window")
        self.assertEqual(market_offsets(calls),[0,1,2])
        for path, q in calls:
            if path == "/api/sdk/markets":
                self.assertEqual(q["venue"], ["sim"])
                self.assertEqual(q["tags"],["sports,new-facet"])
                self.assertEqual(q["tradeable_only"],["false"])

    def test_same_total_order_drift_restarts_once_in_separate_episode(self):
        first_rows = (row("a", event_id="e", outcome_name="A"),row("b"))
        new_rows = first_rows[::-1]
        recovery, calls = setup({0:[page(*first_rows),page(*new_rows),page(*new_rows)]})
        first = recovery.run(venue="sim", limit=2, max_requests=1)
        adapted = recovery.run(venue="sim", limit=2, max_requests=2, checkpoint=first["checkpoint"])
        self.assertEqual(market_offsets(calls),[0,0,0])
        self.assertEqual(ids(adapted),["b","a"])
        self.assertNotEqual(first["episode_id"],adapted["episode_id"])
        self.assertEqual(adapted["prior_episode_id"],first["episode_id"])
        prior, = adapted["prior_episodes"]
        self.assertEqual(prior["observed_market_count"],2)
        self.assertEqual(prior["observations"],[])
        self.assertEqual(prior["reason"],"anchor_drift")
        self.assertEqual([x["disposition"] for x in adapted["pages"]],["anchor_drift","accepted"])
        self.assertNotEqual(adapted["pages"][0]["episode_id"],adapted["pages"][1]["episode_id"])
        old = recovery.run(venue="sim", limit=2, max_requests=2, checkpoint=prior["checkpoint"])
        self.assertEqual(old["stop_reason"],"restart_required")
        self.assertEqual(market_offsets(calls),[0,0,0])

    def test_same_id_but_stable_field_drift_allows_explicit_restart(self):
        orig, changed = row("a",event_id="e",outcome_name="old"),row("a",event_id="e",outcome_name="new")
        recovery, calls = setup({0:[page(orig),page(changed),page(changed)]})
        first = recovery.run(venue="sim",limit=1,max_requests=1)
        denied = recovery.run(venue="sim",limit=1,max_requests=2,adapt_drift=False,checkpoint=first["checkpoint"])
        self.assertEqual(denied["stop_reason"],"anchor_drift")
        self.assertEqual(ids(denied),[])
        self.assertEqual(denied["observed_market_count"],1)
        self.assertIsNone(denied["next_offset"])
        restarted = recovery.run(venue="sim",limit=1,max_requests=1,restart_episode=True,
                                 checkpoint=denied["checkpoint"])
        self.assertEqual(restarted["prior_episode_id"],first["episode_id"])
        self.assertEqual(restarted["observations"][0]["market"]["outcome_name"],"new")
        self.assertEqual(market_offsets(calls),[0,0,0])

    def test_drift_with_no_remaining_budget_never_autorestarts(self):
        recovery, calls = setup({0:[page(row("a"))],1:[page(row("a"))]})
        result = recovery.run(venue="sim",limit=1,max_requests=2)
        self.assertEqual(result["stop_reason"], "repeated_market_id")
        self.assertEqual(result["prior_episodes"],[])
        self.assertEqual(ids(result),["a"])
        self.assertEqual(market_offsets(calls),[0,1])

    def test_at_most_one_automatic_drift_restart_even_when_budget_remains(self):
        recovery, calls = setup({0:[page(row("a")),page(row("b"))],
                                  1:[page(row("a")),page(row("b"))]})
        result = recovery.run(venue="sim",limit=1,max_requests=8)
        prior, = result["prior_episodes"]
        self.assertEqual(result["stop_reason"],"repeated_market_id")
        self.assertEqual(ids(result),["b"])
        self.assertEqual(ids(prior),["a"])
        self.assertEqual(market_offsets(calls),[0,1,0,1])
        self.assertEqual(result["observed_market_count"],1)

    def test_forgery_wrong_key_query_or_venue_fail_without_egress(self):
        running, _ = setup({0:[page(row("a"))]})
        first = running.run(venue="sim",limit=1,max_requests=1,q="private query")
        empty, calls = setup({})
        token = first["checkpoint"]
        base = {"venue":"sim","limit":1,"max_requests":3,"q":"private query","checkpoint":token}
        for change in ({"q":"another query"},{"limit":2},{"offset":1},{"venue":"polymarket"},
                       {"checkpoint":token[:-1]+("1" if token[-1]!="1" else "0")}, {"checkpoint":"x"*100001}):
            self.rejects(empty.run,"SCOPE_DENIED",**{**base,**change})
        other, other_calls = setup({},key=bytes(reversed(range(32))))
        self.rejects(other.run,"SCOPE_DENIED",**base)
        self.assertNotIn("private query",token)
        self.assertEqual(calls, [])
        self.assertEqual(other_calls, [])

    def test_rate_limit_and_transient_errors_never_retried_even_if_budget_remains(self):
        now=[100.0]
        limited=HttpResponse(429, {"Retry-After":"9"}, b"not disclosed")
        running,calls=setup({0:[page(row("a")),page(row("a"))],1:[limited,page(row("b"))]},now=now)
        partial=running.run(venue="sim",limit=1,max_requests=7)
        self.assertEqual(partial["stop_reason"],"rate_limited")
        self.assertEqual(partial["failure"]["retry_after_ms"],9000)
        self.assertEqual(ids(partial),["a"])
        self.assertEqual(market_offsets(calls),[0,1])
        cool=running.run(venue="sim",limit=1,max_requests=7,checkpoint=partial["checkpoint"],restart_episode=True)
        self.assertEqual(cool["stop_reason"],"cooldown")
        self.assertEqual(market_offsets(calls),[0,1])
        now[0]+=9
        later=running.run(venue="sim",limit=1,max_requests=2,checkpoint=cool["checkpoint"])
        self.assertEqual(ids(later),["b"])
        self.assertEqual(market_offsets(calls),[0,1,0,1])
        for status in (401,503):
            first,calls=setup({0:[HttpResponse(status,{},b"upstream detail")]})
            result=first.run(venue="sim",limit=1,max_requests=8)
            self.assertEqual(result["stop_reason"],"provider_error")
            self.assertEqual(market_offsets(calls),[0])
            self.assertEqual(result["observed_market_count"],0)
            self.assertNotIn("upstream detail",str(result))

    def test_anchor_counts_against_budget_and_does_not_create_new_observation(self):
        scope,calls=setup({0:[page(row("a"))]})
        first=scope.run(venue="sim",limit=1,max_requests=1)
        denied=scope.run(venue="sim",limit=1,max_requests=1,checkpoint=first["checkpoint"])
        self.assertEqual(denied["stop_reason"],"anchor_budget_required")
        self.assertEqual(ids(denied),[])
        self.assertEqual(denied["observed_market_count"],1)
        self.assertEqual(market_offsets(calls),[0])
