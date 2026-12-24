import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from simmer_master.multiprovider.availability import Availability
from simmer_master.multiprovider.core import Environment, MarketKey, Profile
from simmer_master.multiprovider.kalshi_public import (
    DEMO_PUBLIC, PRODUCTION_PUBLIC, Cursor, KalshiPublicRead, ReadError,
)

PROD = "https://external-api.kalshi.com/trade-api/v2"
DEMO = "https://external-api.demo.kalshi.co/trade-api/v2"
NOW = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
S, E, M = "SERIES", "SERIES-DEC", "SERIES-DEC-YES"
SERIES = {"ticker": S, "title": "Synthetic series", "categories": ["Fixture"], "tags": []}
MARKET = {"ticker": M, "event_ticker": E, "market_type": "binary", "title": "Synthetic",
          "status": "closed", "result": "", "yes_bid_dollars": "0.420001",
          "yes_bid_size_fp": "13.25", "settlement_ts": None,
          "updated_time": "2026-12-21T08:50:00.123456789Z"}
EVENT = {"event_ticker": E, "series_ticker": S, "title": "Synthetic", "markets": [MARKET]}
BOOK = {"orderbook_fp":{"yes_dollars":[["0.2000","5.00"],["0.420001","13.25"]],
                        "no_dollars":[["0.560001","17.00"]]}}
TRADE = {"trade_id": "id-1", "ticker": M, "count_fp": "2.50", "yes_price_dollars": "0.420001",
         "no_price_dollars": "0.579999", "taker_outcome_side": "yes", "taker_book_side": "bid",
         "created_time": "2026-12-21T08:59:00Z", "is_block_trade": False}


class Reference(unittest.TestCase):
    def make(self, profile=PRODUCTION_PUBLIC, result=None, status=200):
        calls = []
        def callback(method, url, query):
            calls.append((method, url, query))
            return status, json.dumps(result).encode()
        return KalshiPublicRead(profile, callback, lambda: NOW), calls

    def test_exact_published_path_and_credentials_absent_in_both_profiles(self):
        matrix = [
            ("GetSeriesList", "/series", {"category":"Fixture","include_volume":True}, {"series":[SERIES]},
              (("category","Fixture"),("include_volume","true"))),
            ("GetSeries", f"/series/{S}", {"series_ticker":S}, {"series":SERIES}, ()),
            ("GetEvents", "/events", {"series_ticker":S,"with_nested_markets":True},
             {"events":[EVENT],"cursor":""}, (("series_ticker",S),("with_nested_markets","true"))),
            ("GetEvent", f"/events/{E}", {"event_ticker":E}, {"event":EVENT,"markets":[MARKET]}, ()),
            ("GetMarkets", "/markets", {"event_ticker":E,"tickers":M,"limit":200},
             {"markets":[MARKET],"cursor":""}, (("event_ticker",E),("limit","200"),("tickers",M))),
            ("GetMarket", f"/markets/{M}", {"ticker":M}, {"market":MARKET}, ()),
            ("GetMarketOrderbook", f"/markets/{M}/orderbook", {"ticker":M,"depth":2}, BOOK, (("depth","2"),)),
            ("GetTrades", "/markets/trades", {"ticker":M, "is_block_trade":False},
             {"trades":[TRADE],"cursor":""}, (("is_block_trade","false"),("ticker",M))),
        ]
        for profile, root in ((PRODUCTION_PUBLIC,PROD),(DEMO_PUBLIC,DEMO)):
            for operation, path, arguments, result, query in matrix:
                with self.subTest(operation=operation,profile=profile):
                    api,calls = self.make(profile, result)
                    response = api.read(operation, **arguments)
                    self.assertEqual(calls, [("GET", root+path, query)])
                    self.assertEqual(response.profile, profile)
                    self.assertEqual(response.received_at, NOW)
                    self.assertEqual(response.observation().state, Availability.UNKNOWN)

    def test_market_lifecycle_preserves_source_fields_and_scope(self):
        cases = [{"status":"closed","result":"","settlement_ts":None},
                 {"status":"determined","result":"yes"},
                 {"status":"finalized","result":"yes","settlement_value_dollars":"1.000000"}]
        for patch in cases:
            api,_=self.make(DEMO_PUBLIC, {"market":MARKET|patch})
            result=api.read("GetMarket",ticker=M)
            self.assertEqual(result.market_key(M),MarketKey(DEMO_PUBLIC,M))
            for k,v in patch.items():
                self.assertEqual(result.data["market"][k],v)
            self.assertEqual(result.data["market"]["updated_time"],MARKET["updated_time"])
            self.assertEqual(result.data["market"]["yes_bid_size_fp"],"13.25")
            self.assertNotEqual(result.market_key(M), MarketKey(PRODUCTION_PUBLIC,M))

    def test_scope_and_invalid_queries_never_dispatch(self):
        for profile in (Profile("kalshi",Environment.PAPER),Profile("simmer",Environment.DEMO)):
            with self.assertRaisesRegex(ReadError,"PROFILE_NOT_ENABLED"):
                self.make(profile)
        api,calls=self.make(result= {})
        bad=[("CreateOrder", {}),("GetMarket",{"ticker":"../portfolio"}),
             ("GetMarket",{"ticker":"OTHER/%3f"}),("GetMarkets",{"limit":True}),
             ("GetMarkets",{"event_ticker":"a,b"}),("GetMarkets",{"ticker":M}),
             ("GetMarkets",{"min_close_ts":2,"max_close_ts":1}),
             ("GetMarkets",{"min_updated_ts":2,"event_ticker":E}),
             ("GetMarkets",{"max_updated_ts":2,"series_ticker":S}),
             ("GetEvents",{"with_milestones":"true"}),("GetTrades",{"min_ts":-1}),("GetTrades",{"limit":0})]
        for op, args in bad:
            with self.subTest(op=op,args=args), self.assertRaises(ReadError):
                api.read(op,**args)
        self.assertEqual(calls,[])

    def test_cursor_original_filters_environment_operation_no_replay(self):
        api,calls=self.make(result={"markets":[MARKET],"cursor":"opaque+/="})
        first=api.read("GetMarkets",limit=10)
        self.assertIsInstance(first.cursor,Cursor)
        with self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
            api.read("GetMarkets",limit=10,cursor=first.cursor)
        self.assertEqual(calls[-1][-1],(("cursor","opaque+/="),("limit","10")))
        demo,dc=self.make(DEMO_PUBLIC)
        with self.assertRaisesRegex(ReadError,"CURSOR_SCOPE_DENIED"):
            demo.read("GetMarkets",limit=10,cursor=first.cursor)
        for op,args in (("GetEvents",{"limit":10}),("GetMarkets",{"limit":9})):
            with self.assertRaisesRegex(ReadError,"CURSOR_SCOPE_DENIED"):
                api.read(op, cursor=first.cursor,**args)
        self.assertEqual(dc,[])
        self.assertEqual(len(calls),2)

    def test_book_exact_complements_empty_and_depth(self):
        api,_=self.make(result=BOOK)
        result=api.read("GetMarketOrderbook",ticker=M,depth=2).data
        self.assertEqual(result["implied_best_yes_ask_dollars"],"0.439999")
        self.assertEqual(result["implied_best_no_ask_dollars"],"0.579999")
        self.assertIsNone(result["provider_timestamp"])
        with self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
            api.read("GetMarketOrderbook",ticker=M,depth=1)
        empty,_=self.make(result={"orderbook_fp":{"yes_dollars":[],"no_dollars":[]}})
        view=empty.read("GetMarketOrderbook",ticker=M).data
        self.assertTrue(view["empty_or_unknown"])
        self.assertIsNone(view["implied_best_yes_ask_dollars"])
        self.assertIsNone(view["implied_best_no_ask_dollars"])

    def test_reject_unordered_duplicate_precision_and_bad_response_identity(self):
        for levels in ([["0.3","1.00"],["0.29","1.00"]],[["0.3","1.00"],["0.30","2.00"]],
                       [["0.3000001","1.00"]],[["0.30","1.001"]],[[0.3,"1.00"]]):
            api,_=self.make(result={"orderbook_fp":{"yes_dollars":levels,"no_dollars":[]}})
            with self.subTest(levels=levels),self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                api.read("GetMarketOrderbook",ticker=M)
        variants = [("GetMarket",{"ticker":M},{"market":MARKET|{"ticker":"OTHER"}}),
                    ("GetMarkets",{"event_ticker":E},{"markets":[MARKET|{"event_ticker":"OTHER"}],"cursor":""}),
                    ("GetEvent",{"event_ticker":E},{"event":EVENT|{"markets":[MARKET|{"event_ticker":"OTHER"}]},
                                                     "markets":[]}),
                    ("GetEvents",{"series_ticker":S},{"events":[EVENT|{"series_ticker":"OTHER"}],"cursor":""}),
                    ("GetTrades",{"ticker":M},{"trades":[TRADE|{"taker_book_side":"ask"}],"cursor":""}),
                    ("GetTrades",{"ticker":M},{"trades":[TRADE|{"yes_price_dollars":"0.4"}],"cursor":""}),
                    ("GetTrades",{"ticker":M},{"trades":[TRADE|{"ticker":"OTHER"}],"cursor":""})]
        for op,args,raw in variants:
            api,_=self.make(result=raw)
            with self.subTest(op=op),self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                api.read(op,**args)

    def test_http_and_malformed_bytes_fail_once_without_fallback(self):
        for code, error in ((302,"PROVIDER_HTTP_ERROR"),(401,"PROVIDER_UNAUTHENTICATED"),
                            (404,"PROVIDER_NOT_FOUND"),(429,"PROVIDER_RATE_LIMIT"),(503,"PROVIDER_UNAVAILABLE")):
            api,calls=self.make(DEMO_PUBLIC,{},code)
            with self.assertRaisesRegex(ReadError,error) as exc:
                api.read("GetMarket",ticker=M)
            self.assertEqual(exc.exception.http_status,code)
            self.assertEqual(calls,[("GET",DEMO+"/markets/"+M,())])
        for payload in (b'{"series":[],"series":[]}',b'{"series":NaN}',b'[]',b'{"secret":"not returned"}'):
            api=KalshiPublicRead(DEMO_PUBLIC,lambda *_:(200,payload),lambda:NOW)
            with self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                api.read("GetSeriesList")

    def test_null_series_tags_are_valid_and_stay_null(self):
        # Official schema: tags is required and nullable, categories is not nullable.
        rows=[SERIES,SERIES|{"ticker":"NOTAGS","tags":None}]
        api,_=self.make(result={"series":rows})
        self.assertEqual([r["tags"] for r in api.read("GetSeriesList",category="Fixture").data["series"]],[[],None])
        api,_=self.make(result={"series":rows[1]})
        self.assertIsNone(api.read("GetSeries",series_ticker="NOTAGS").data["series"]["tags"])
        for change in ({"categories":None},{"tags":"x"},{"tags":[None]},{"tags":{}}):
            api,_=self.make(result={"series":[SERIES|change]})
            with self.subTest(change=change),self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                api.read("GetSeriesList")

    def test_line_breaks_in_descriptive_text_are_kept_exactly(self):
        text="First line\nsecond\tcolumn\r\nend"
        series=SERIES|{"title":text}
        market=MARKET|{"title":text,"rules_primary":text,"rules_secondary":text}
        event=EVENT|{"title":text,"sub_title":text,"markets":[market]}
        milestone={"id":"m-1","title":text}
        api,_=self.make(result={"series":[series]})
        self.assertEqual(api.read("GetSeriesList").data["series"][0]["title"],text)
        api,_=self.make(result={"events":[event],"milestones":[milestone],"cursor":""})
        data=api.read("GetEvents").data
        row=data["events"][0]
        self.assertEqual([row["title"],row["sub_title"],row["markets"][0]["rules_primary"],
                          row["markets"][0]["rules_secondary"],data["milestones"][0]["title"]],[text]*5)
        # Other control characters stay refused, and identifiers accept none.
        for bad in ({"title":"a\x00b"},{"title":"a\x1bb"},{"title":"a\x7fb"},{"title":"\n"*8193},{"title":["a"]},{"ticker":"SER\nIES"},
                    {"category":"a\nb"},{"tags":["a\nb"]}):
            api,_=self.make(result={"series":[SERIES|bad]})
            with self.subTest(bad=bad),self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                api.read("GetSeriesList")

    def test_every_field_keeps_its_own_text_rule(self):
        def read(operation, wrapper, row, name, value):
            api,_=self.make(result={wrapper:[row|{name:value}],**({} if wrapper=="series" else {"cursor":""})})
            return api.read(operation).data[wrapper][0][name]
        prose=[("GetSeriesList","series",SERIES,"title",8192)]
        prose+=[("GetEvents","events",EVENT,name,8192) for name in ("title","sub_title")]
        prose+=[("GetMarkets","markets",MARKET,name,65536) for name in
                ("title","subtitle","yes_sub_title","no_sub_title","rules_primary","rules_secondary")]
        rigid=[("GetSeriesList","series",SERIES,name) for name in ("ticker","frequency","category")]
        rigid+=[("GetEvents","events",EVENT,name) for name in ("category","collateral_return_type")]
        rigid+=[("GetMarkets","markets",MARKET,name) for name in ("ticker","price_level_structure","settlement_bounds_type")]
        for operation,wrapper,row,name,limit in prose:
            with self.subTest(operation=operation,name=name):
                for value in ("a\nb\tc\r\nd","\n"+"x"*(limit-1)):
                    self.assertEqual(read(operation,wrapper,row,name,value),value)
                for value in ("x"*(limit+1),"\n"+"x"*limit,*(f"a{chr(c)}b" for c in (*range(32),127)
                                                            if c not in (9,10,13))):
                    with self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                        read(operation,wrapper,row,name,value)
        for operation,wrapper,row,name in rigid:
            for value in ("a\nb","a\tb","a\rb"):
                with self.subTest(operation=operation,name=name,value=value), \
                        self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                    read(operation,wrapper,row,name,value)
        for name in ("category","type"):
            api,_=self.make(result={"events":[EVENT],"milestones":[{"id":"m-1",name:"a\nb"}],"cursor":""})
            with self.subTest(milestone=name),self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                api.read("GetEvents")

    def test_oversized_response_keeps_the_public_code_and_records_the_cause(self):
        body=json.dumps({"series":[SERIES]}).encode()
        for limit,ok in ((len(body),True),(len(body)-1,False)):
            api=KalshiPublicRead(PRODUCTION_PUBLIC,lambda *_:(200,body),lambda:NOW)
            with patch("simmer_master.multiprovider.kalshi_public.MAX_RESPONSE",limit):
                if ok:
                    self.assertEqual(len(api.read("GetSeriesList").data["series"]),1)
                else:
                    with self.assertRaises(ReadError) as error:
                        api.read("GetSeriesList")
                    self.assertEqual((error.exception.code,str(error.exception)),("INVALID_RESPONSE",)*2)
                    self.assertEqual(error.exception.detail,"RESPONSE_TOO_LARGE")
        api,_=self.make(result=[])
        with self.assertRaises(ReadError) as error:
            api.read("GetSeriesList")
        self.assertEqual((error.exception.code,error.exception.detail),("INVALID_RESPONSE",None))

    def test_unpaged_market_lookup_and_event_milestone_projection(self):
        second=MARKET|{"ticker":"OTHER"}
        api,_=self.make(result={"markets":[MARKET,second],"cursor":""})
        page=api.read("GetMarkets",event_ticker=E,limit=1)
        self.assertEqual(len(page.data["markets"]),2)  # sole filter ignores limit
        self.assertIsNone(page.cursor)
        bad,_=self.make(result={"markets":[MARKET,second],"cursor":"unexpected"})
        with self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
            bad.read("GetMarkets",event_ticker=E,limit=1)
        with self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
            api.read("GetMarkets",event_ticker=E,status="open",limit=1)
        api,_=self.make(result={"events":[EVENT],"milestones":[
            {"id":"m-1","category":"Sports","type":"fixture","title":"Synthetic milestone",
             "related_event_tickers":[E],"end_date":None,"details":{"not_forwarded":True}}],"cursor":""})
        m=api.read("GetEvents",with_milestones=True).data["milestones"][0]
        self.assertEqual(m["related_event_tickers"],[E])
        self.assertIn("end_date",m)
        self.assertNotIn("details",m)

    def test_dynamic_paths_cannot_select_fixed_operations(self):
        api,calls=self.make(result={"trades":[],"cursor":""})
        for operation, argument, peers in (
            ("GetMarket","ticker",("trades","orderbooks","candlesticks")),
            ("GetEvent","event_ticker",("multivariate","fee_changes")),
            ("GetSeries","series_ticker",("fee_changes",)),
        ):
            for peer in peers:
                with self.subTest(operation=operation,peer=peer), self.assertRaisesRegex(ReadError,"PATH_OPERATION_MISMATCH"):
                    api.read(operation,**{argument:peer})
        self.assertEqual(calls,[])
        self.assertEqual(api.read("GetTrades").data,{"trades":[]})
        self.assertEqual(calls,[("GET",PROD+"/markets/trades",())])
        api,calls=self.make(result={"market":MARKET|{"ticker":"lowercase"}})
        self.assertEqual(api.read("GetMarket",ticker="lowercase").data["market"]["ticker"],"lowercase")
        self.assertEqual(calls,[("GET",PROD+"/markets/lowercase",())])

    def test_market_timestamp_family_and_status_contract_before_transport(self):
        api,calls=self.make(result={"markets":[],"cursor":""})
        accepted=(
            {"min_created_ts":1,"max_created_ts":2},
            {"min_created_ts":1,"status":""},
            {"min_created_ts":1,"status":"unopened"},
            {"min_created_ts":1,"status":"open"},
            {"min_created_ts":1,"status":"paused"},
            {"min_close_ts":1,"max_close_ts":2,"status":"closed"},
            {"min_settled_ts":1,"max_settled_ts":2,"status":"settled"},
            {"min_updated_ts":1,"max_updated_ts":2,"series_ticker":S,"mve_filter":"exclude","status":""},
        )
        for params in accepted:
            with self.subTest(accepted=params):
                self.assertEqual(api.read("GetMarkets",**params).data,{"markets":[]})
        self.assertEqual(len(calls),len(accepted))
        invalid=(
            {"min_created_ts":1,"max_close_ts":2}, {"max_created_ts":2,"min_settled_ts":1},
            {"max_close_ts":2,"min_settled_ts":1}, {"min_updated_ts":1,"max_settled_ts":2},
            {"min_created_ts":1,"status":"closed"}, {"max_created_ts":2,"status":"settled"},
            {"min_close_ts":1,"status":"open"}, {"min_close_ts":1,"status":"settled"},
            {"min_settled_ts":1,"status":"closed"}, {"max_settled_ts":2,"status":"paused"},
            {"min_updated_ts":1,"status":"open"},
        )
        for params in invalid:
            with self.subTest(invalid=params), self.assertRaisesRegex(ReadError,"INVALID_PARAMETERS"):
                api.read("GetMarkets",**params)
        self.assertEqual(len(calls),len(accepted))

    def test_event_cannot_exclude_and_nest_markets_in_the_same_request(self):
        api,calls=self.make(result={"event":EVENT,"markets":[]})
        with self.assertRaisesRegex(ReadError,"INVALID_PARAMETERS"):
            api.read("GetEvent",event_ticker=E,exclude_markets=True,with_nested_markets=True)
        self.assertEqual(calls,[])
        for exclude,nested in ((False,False),(True,False),(False,True)):
            api.read("GetEvent",event_ticker=E,exclude_markets=exclude,with_nested_markets=nested)
        self.assertEqual(len(calls),3)

    def test_ambient_decimal_context_cannot_round_prices_or_hide_bad_sums(self):
        from decimal import localcontext
        book,_=self.make(result=BOOK)
        good,_=self.make(result={"trades":[TRADE],"cursor":""})
        bad,_=self.make(result={"trades":[TRADE|{"no_price_dollars":"0.579998"}],"cursor":""})
        with localcontext() as ambient:
            ambient.prec=2
            result=book.read("GetMarketOrderbook",ticker=M).data
            self.assertEqual(result["implied_best_yes_ask_dollars"],"0.439999")
            self.assertEqual(result["implied_best_no_ask_dollars"],"0.579999")
            self.assertEqual(len(good.read("GetTrades").data["trades"]),1)
            with self.assertRaisesRegex(ReadError,"INVALID_RESPONSE"):
                bad.read("GetTrades")
