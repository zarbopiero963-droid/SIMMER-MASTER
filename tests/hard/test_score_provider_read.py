"""Two exact mock GETs are evidence of isolation, not provider availability."""
import json
import unittest
from urllib.parse import parse_qs,urlsplit

from simmer_master.catalog import CatalogReads
from simmer_master.markets.score_provider import ScoreCatalogReads
from simmer_master.rest_reads import HttpResponse,ProviderError,SimmerRestReads

PIN="score-sim-fixture"
EXPECTED="event-fixture-1"
IDS=["m2","m1"]


def fixture():
    return {"markets":[{"id":"m1","event_ref":EXPECTED,"outcome_name":"1-0","status":"active","question":"ignore me"},
                       {"id":"m2","event_ref":EXPECTED,"outcome_name":"other","status":"active","current_probability":0.95}]}


class ScoreProviderRead(unittest.TestCase):
    def make_reader(self,data,*,real=False):
        calls=[]
        def transport(method,url,headers,timeout):
            parts=urlsplit(url)
            calls.append((method,parts.path,parse_qs(parts.query)))
            payload={"agent_id":PIN,"real_trading_enabled":real} if parts.path.endswith("/agents/me") else data
            return HttpResponse(200,{"content-type":"application/json"},json.dumps(payload).encode())
        base=SimmerRestReads("fixture-scoped-key",authorised_sim_agent_id=PIN,transport=transport,catalog_enabled=True)
        return ScoreCatalogReads(CatalogReads(base)),calls

    def test_exact_pinned_group_not_exhaustive_or_quotable(self):
        reader,calls=self.make_reader(fixture())
        out=reader.observe_selected(event_ref=EXPECTED,market_ids=IDS)
        self.assertEqual(calls,[("GET","/api/sdk/agents/me",{}),
                                ("GET","/api/sdk/markets",{"ids":["m1,m2"],"limit":["2"],"offset":["0"]})])
        self.assertEqual([(x.market_id,x.outcome) for x in out.candidates],[("m1","1-0"),("m2","other")])
        self.assertEqual(out.completeness,"NOT_ESTABLISHED")
        self.assertIsNone(out.simulation_price)
        self.assertFalse(out.execution_permitted)
        self.assertEqual(out.source,"local_fixture")
        self.assertNotIn("ignore me",repr(out))
        self.assertNotIn("0.95",repr(out))

    def test_do_not_retry_or_fall_back_on_incomplete_data(self):
        for mutation in ({"event_ref":None,"event_id":EXPECTED},{"event_ref":"different-event"},
                         {"outcome_name":"malformed 1-0"},{"outcome_name":"other"},{"status":"resolved"}):
            batch=fixture()
            batch["markets"][0].update(mutation)
            reader,calls=self.make_reader(batch)
            with self.subTest(mutation=mutation), self.assertRaises(ProviderError):
                reader.observe_selected(event_ref=EXPECTED,market_ids=IDS)
            self.assertEqual(len(calls),2)
        for data in ({"markets":fixture()["markets"][:1]},fixture()|{"truncated":True}):
            reader,calls=self.make_reader(data)
            with self.assertRaises(ProviderError):
                reader.observe_selected(event_ref=EXPECTED,market_ids=IDS)
            self.assertEqual(len(calls),2)

    def test_no_catalog_after_denied_pin_or_invalid_selection(self):
        reader,calls=self.make_reader(fixture(),real=True)
        with self.assertRaises(ProviderError):
            reader.observe_selected(event_ref=EXPECTED,market_ids=IDS)
        self.assertEqual(len(calls),1)
        for ids in (["m1","m1"],["m1","m2&extra=1"], ["m1"]):
            reader,calls=self.make_reader(fixture())
            with self.assertRaises(ProviderError):
                reader.observe_selected(event_ref=EXPECTED,market_ids=ids)
            self.assertEqual(calls,[])
