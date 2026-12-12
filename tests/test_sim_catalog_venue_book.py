import json
from jsonschema import Draft202012Validator
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads
from simmer_master.sim_catalog_polymarket_book import BookObservationError
from simmer_master.sim_catalog_venue_book import SimVenueBook
from simmer_master.sim_catalog_venue_book_contract import MONETARY_PROJECTION, PROJECTION, contract

ADMIN = "fixture-agent"
ROW = {"id":"known", "question":"Synthetic?", "current_probability":0.4,
       "status":"active", "import_source":"polymarket"}
DETAIL = ROW | {"polymarket_token_id":"666101","polymarket_no_token_id":"666102","secret_field":"omit"}
BOOK = {"source":"polymarket_clob_public_book", "price_unit":"unit_claim_fraction", "size_unit":"shares",
        "timestamp_unix_ms":1776000000000, "observed_age_ms":12, "complete":False, "bids":[],
        "asks":[{"price":"0.4","shares":"1"}], "spread_exact":None,"spread_kind":"unavailable"}
RESULT = {"source":"polymarket_clob_public_book", "acquisition_utc_unix_ms":1776000000012,
          "snapshot_simultaneous_attested":False,"market_condition_id":"0x"+"a"*64,
          "books":[BOOK | {"outcome": v} for v in ("YES","NO")]}
TEMPLATE = {"outputSchema": {"oneOf":[{"type":"object","properties":{
    "status":{"const":"ok"},"complete":{"type":"boolean"},"data":{"type":"object"}}},
    {"type":"object","properties":{"status":{"const":"error"}},"required":["status"]}]}}


def fixture(admission=(ROW,), detail=DETAIL, extra=None):
    calls=[]
    def mock(method,url,headers,timeout):
        path=urlsplit(url)
        calls.append((method,path.path,parse_qs(path.query)))
        if path.path=="/api/sdk/agents/me":
            data={"agent_id":ADMIN,"real_trading_enabled":True}
        elif path.path=="/api/sdk/markets":
            data={"markets":list(admission),"total":len(admission)}
        elif path.path=="/api/sdk/markets/known":
            data={"market":detail, **(extra or {})}
        else:
            raise AssertionError("Unexpected provider path")
        return HttpResponse(200,{"content-type":"application/json"},json.dumps(data).encode())
    client=SimmerRestReads(transport=mock, catalog_enabled=True, api_key="fixture-only",
                           authorised_sim_agent_id=ADMIN)
    return SimVenueBook(client),calls


class VenueBookTests(unittest.TestCase):
    def test_exact_fresh_admission_before_fixed_detail_and_hidden_tokens(self):
        scope,calls=fixture()
        with patch("simmer_master.sim_catalog_venue_book.read_binary_books",return_value=RESULT) as adapter:
            data=scope.observe(venue="sim",market_id="known")
        adapter.assert_called_once_with(yes_token="666101",no_token="666102")
        self.assertEqual(calls, [
            ("GET","/api/sdk/agents/me",{}),
            ("GET","/api/sdk/markets",{"venue":["sim"],"ids":["known"],"offset":["0"],
                                      "limit":["1"],"tradeable_only":["false"]}),
            ("GET","/api/sdk/markets/known",{})])
        self.assertNotIn("666101",str(data))
        self.assertNotIn("secret_field",str(data))
        self.assertEqual(data["market_id"],"known")

    def test_rejects_bad_scope_before_egress_and_denies_token_override(self):
        scope,calls=fixture()
        with self.assertRaises(ProviderError):
            scope.observe(venue="polymarket",market_id="known")
        with self.assertRaises(TypeError):
            scope.observe(venue="sim",market_id="known",yes_token="external-input")
        self.assertEqual(calls,[])

    def test_unattested_admission_and_detail_do_not_call_external(self):
        for inputs, expected in [
            ({"admission":[]},2),({"admission":[ROW | {"import_source":None}]},2),
            ({"admission":[ROW | {"import_source":"kalshi"}]},2),
            ({"detail":DETAIL | {"import_source":"kalshi"}},3),
            ({"detail":DETAIL | {"id":"unsolicited"}},3),
            ({"extra":{"venue":"polymarket"}},3),({"extra":{"agent_id":"other-agent"}},3)]:
            scope,calls=fixture(**inputs)
            with self.subTest(inputs=inputs),patch("simmer_master.sim_catalog_venue_book.read_binary_books") as adapter:
                with self.assertRaises(ProviderError):
                    scope.observe(venue="sim",market_id="known")
                adapter.assert_not_called()
                self.assertEqual(len(calls),expected)

    def test_venue_failure_never_falls_back(self):
        scope,calls=fixture()
        with patch("simmer_master.sim_catalog_venue_book.read_binary_books",side_effect=BookObservationError("STALE_BOOK")) as adapter:
            with self.assertRaises(ProviderError) as caught:
                scope.observe(venue="sim",market_id="known")
            self.assertEqual(caught.exception.code,"BLOCKED_PROVIDER_CONTRACT")
            self.assertEqual(adapter.call_count,1)
        self.assertEqual(len(calls),3)

    def test_hypothetical_stake_uses_pinned_outcome_side_and_exact_levels(self):
        scope,calls=fixture()
        public_result=RESULT | {"books":[
            BOOK | {"outcome":"YES","asks":[{"price":"0.4","shares":"1"},{"price":"0.5","shares":"1"}]},
            BOOK | {"outcome":"NO"}]}
        args={"venue":"sim","market_id":"known","hypothetical":{
            "outcome":"YES","book_side":"asks","stake_unit":"shares","stake":"3"}}
        with patch("simmer_master.sim_catalog_venue_book.read_binary_books",return_value=public_result):
            value=scope.observe(**args)["hypothetical"]
        self.assertEqual(value["status"],"MODELLED_PARTIAL")
        self.assertEqual(value["weighted_price"],{"numerator":"9","denominator":"20"})
        self.assertEqual(value["adverse_price_difference"],{"numerator":"1","denominator":"20"})
        self.assertEqual(value["unfilled_stake"],{"numerator":"1","denominator":"1"})
        self.assertTrue(value["hypothetical_only"])
        self.assertFalse(value["commission_included"])
        self.assertEqual(value["adverse_price_percent"],{"numerator":"25","denominator":"2"})
        self.assertEqual(value["visible_shares_total"],{"numerator":"2","denominator":"1"})
        self.assertEqual(value["visible_notional_total"],{"numerator":"9","denominator":"10"})
        calls.clear()
        for bad in ({"stake":"0"}, {"stake_unit":"eur"}, {"outcome":"unknown"}, {"stake":"1e2"}):
            with self.assertRaises(ProviderError):
                scope.observe(**{**args,"hypothetical":{**args["hypothetical"],**bad}})
        self.assertEqual(calls,[])

    def test_contract_accepts_exact_labeled_pair_and_rejects_extras(self):
        spec=contract(TEMPLATE)
        inp=spec["inputSchema"]
        self.assertFalse(inp["additionalProperties"])
        self.assertEqual(set(inp["required"]), {"venue", "market_id"})
        self.assertNotIn("token_id", inp["properties"])
        success=spec["outputSchema"]["oneOf"][0]["properties"]
        self.assertEqual(success["status"],{"const":"partial"})
        self.assertEqual(success["complete"],{"const":False})
        data=success["data"]
        self.assertFalse(data["additionalProperties"])
        self.assertNotIn("polymarket_token_id",data["properties"])
        self.assertEqual(data["properties"]["schema_id"],{"const":PROJECTION})
        pair=data["properties"]["books"]
        self.assertEqual((pair["minItems"],pair["maxItems"],pair["items"]),(2,2,False))
        self.assertEqual([x["properties"]["outcome"]["const"] for x in pair["prefixItems"]],["YES","NO"])

    def test_money_opt_in_gross_and_null_fee_legacy_unchanged(self):
        scope,calls=fixture()
        args={"venue":"sim","market_id":"known","hypothetical":{
            "outcome":"YES","book_side":"asks","stake_unit":"shares","stake":"2"}}
        with patch("simmer_master.sim_catalog_venue_book.read_binary_books",return_value=RESULT) as adapter:
            omitted=scope.observe(**args)
            explicit_false=scope.observe(**{**args,"hypothetical":{**args["hypothetical"],"include_monetary":False}})
            enabled=scope.observe(**{**args,"hypothetical":{**args["hypothetical"],"include_monetary":True}})
        self.assertEqual(adapter.call_count,3)
        self.assertEqual(len(calls),9)
        self.assertEqual(omitted,explicit_false)
        self.assertNotIn("schema_id",omitted)
        self.assertNotIn("monetary",omitted["hypothetical"])
        self.assertEqual(enabled["schema_id"],MONETARY_PROJECTION)
        money=enabled["hypothetical"]["monetary"]
        self.assertEqual(money["gross"],dict(numerator="2",denominator="5",unit="claim_notional_unit",scope="known:YES"))
        self.assertEqual(money["adverse_slippage"]["numerator"],"0")
        for field in ("fee","net","unrounded_fee_estimate"):
            self.assertIsNone(money[field])
        branches=contract(TEMPLATE)["outputSchema"]["oneOf"]
        old,new=(Draft202012Validator(branches[i]["properties"]["data"]) for i in (0,-1))
        legacy={"schema_id":PROJECTION,**omitted}
        self.assertTrue(old.is_valid(legacy))
        self.assertTrue(new.is_valid(enabled))
        self.assertFalse(old.is_valid({**enabled,"schema_id":PROJECTION}))
        self.assertFalse(new.is_valid({**legacy,"schema_id":MONETARY_PROJECTION}))

    def test_money_rejects_malformed_or_caller_proof_before_egress(self):
        scope,calls=fixture()
        args={"outcome":"YES","book_side":"asks","stake_unit":"shares","stake":"2"}
        for k,v in (("include_monetary",1),("include_monetary",None),("snapshot_sha256","a"*64),
                    ("source_attested",True),("observed_fee_curve",{})):
            with self.subTest(field=k),self.assertRaises(ProviderError):
                scope.observe(venue="sim",market_id="known",hypothetical={**args,k:v})
        self.assertEqual(calls,[])
