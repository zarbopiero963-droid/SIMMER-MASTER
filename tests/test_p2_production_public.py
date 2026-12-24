"""Read-only production profile isolation: all provider responses are fixtures."""
import json
from datetime import datetime, timezone
from unittest import TestCase
from unittest.mock import patch, MagicMock

from simmer_master.multiprovider import production_public as p2
from simmer_master.multiprovider import polymarket_public as poly
from simmer_master.multiprovider import kalshi_public as kalshi
from simmer_master.multiprovider import sx_v3_read as sx
from simmer_master.multiprovider.core import Environment, Profile, MarketKey
from test_polymarket_public import market_row, book, CONDITION
from test_kalshi_public_r104 import MARKET

NOW = datetime(2026, 12, 22, tzinfo=timezone.utc)

def sx_envelope(data):
    return {"status": "success", "data": data}

class Scripted:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []
    def __call__(self, method, url, pairs):
        self.calls.append((method, url, pairs))
        status, body = self.responses.pop(0)
        return status, json.dumps(body).encode()

def meta(chain=4162, domain=None):
    return 200, sx_envelope({"chainId":chain, "domain":{"chainId": chain if domain is None else domain}})

class Tests(TestCase):
    def test_explicit_profiles_only_no_io_on_construction(self):
        with patch.object(p2.httpx, "Client", side_effect=AssertionError("network")):
            for profile in (p2.SX_MAINNET, p2.SIMMER_PRODUCTION, kalshi.PRODUCTION_PUBLIC, poly.PRODUCTION_PUBLIC):
                self.assertEqual(p2.direct_reader(profile).profile, profile)
            for profile in (sx.TORONTO, poly.PAPER_PUBLIC, kalshi.DEMO_PUBLIC, Profile("simmer", Environment.SIM), "LIVE", None):
                with self.assertRaises(p2.ReadError):
                    p2.direct_reader(profile)

    def test_sx_fixed_mainnet_chain_and_cursor(self):
        t = Scripted(meta(), (200,sx_envelope({"markets":[], "nextKey":"opaque/+="})),
                     meta(), (200,sx_envelope({"markets":[], "nextKey":None})))
        api = p2.SXMainnetPublicRead(t, lambda: NOW)
        a = api.read("getActiveMarkets",pageSize=3)
        self.assertEqual(a.profile,p2.SX_MAINNET)
        self.assertEqual(a.source,"SX_MAINNET_PUBLIC_INJECTED")
        self.assertEqual(a.cursor.profile,p2.SX_MAINNET)
        self.assertEqual(t.calls[0],("GET",p2.SX_ORIGIN+"/metadata/obv3",()))
        self.assertEqual(t.calls[1],("GET",p2.SX_ORIGIN+"/markets/active",(("pageSize","3"),)))
        for kwargs in ({"pageSize":4,"cursor":a.cursor},{"pageSize":3,"paginationKey":"raw"},
                       {"pageSize":3,"cursor":p2.Cursor(sx.TORONTO,a.cursor.operation,a.cursor.filters,a.cursor.token)}):
            with self.assertRaisesRegex(p2.ReadError,"CURSOR_SCOPE_DENIED"):
                api.read("getActiveMarkets",**kwargs)
        self.assertEqual(len(t.calls),2)
        b = api.read("getActiveMarkets",pageSize=3,cursor=a.cursor)
        self.assertIsNone(b.cursor)
        self.assertEqual(t.calls[-1][-1],(("pageSize","3"),("paginationKey","opaque/+=")))

    def test_sx_wrong_network_and_schema_fail_closed(self):
        for response in (meta(79479957),meta(4162,79479957),meta(True), (429,{}), (200,sx_envelope([]))):
            t=Scripted(response)
            with self.assertRaises(p2.ReadError):
                p2.SXMainnetPublicRead(t,lambda:NOW).read("getSports")
            self.assertEqual(len(t.calls),1)

    def test_sx_no_account_scoped_or_write_calls(self):
        t=Scripted()
        api=p2.SXMainnetPublicRead(t,lambda:NOW)
        for op,params in (("getUserBalanceV3",{}),("getBestOddsV3",{}),("CreateOrder",{}),
                          ("getSports",{"api_key":"secret"}),("getSports",{"account":"foo"}),
                          ("getPublicTradesV3",{"eventId":"ev","marketHash":"0x"+"ab"*32})):
            with self.assertRaises(p2.ReadError): api.read(op,**params)
        self.assertFalse(t.calls)

    def test_sx_market_page_wrong_scope_duplicates_oversize_empty_cursor(self):
        row={"marketHash":"0x"+"ab"*32,"sportXEventId":"EVENT","leagueId":1,"sportId":2}
        filters=dict(eventId="EVENT",leagueId=1,sportIds=[2],pageSize=1)
        for data,err in (
            ({"markets":[dict(row,sportXEventId="WRONG")]}, "MARKET_OUTSIDE_PARENT"),
            ({"markets":[dict(row,leagueId=True)]}, "MARKET_OUTSIDE_PARENT"),
            ({"markets":[dict(row,sportId=3)]}, "MARKET_OUTSIDE_PARENT"),
            ({"markets":[row,dict(row,marketHash="0x"+"AB"*32)]}, "DUPLICATE_MARKET_ID"),
            ({"markets":[row,dict(row,marketHash="0x"+"cd"*32)]}, "INVALID_PAGE"),
            ({"markets":[row],"nextKey":""}, "INVALID_RESPONSE")):
            t=Scripted(meta(),(200,sx_envelope(data)))
            with self.assertRaisesRegex(p2.ReadError,err):
                p2.SXMainnetPublicRead(t,lambda:NOW).read("getActiveMarkets",**filters)
        t=Scripted(meta(),(200,sx_envelope({"markets":[row]})))
        self.assertEqual(p2.SXMainnetPublicRead(t,lambda:NOW).read("getActiveMarkets",**filters).data["markets"],[row])

    def test_sx_continuation_does_not_repeat(self):
        t=Scripted(meta(),(200,sx_envelope({"markets":[],"nextKey":"same"})),
                   meta(),(200,sx_envelope({"markets":[],"nextKey":"same"})))
        api=p2.SXMainnetPublicRead(t,lambda:NOW)
        a=api.read("getActiveMarkets")
        with self.assertRaisesRegex(p2.ReadError,"INVALID_RESPONSE"):
            api.read("getActiveMarkets",cursor=a.cursor)

    def test_kalshi_fixed_production_and_demo_rejected(self):
        t=Scripted((200,{"market":MARKET}))
        api=p2.KalshiProductionPublicRead(kalshi.PRODUCTION_PUBLIC,t,lambda:NOW)
        a=api.read("GetMarket",ticker=MARKET["ticker"])
        self.assertEqual(a.market_key(MARKET["ticker"]).profile,kalshi.PRODUCTION_PUBLIC)
        self.assertEqual(a.source,"KALSHI_PUBLIC_REST_INJECTED")
        self.assertEqual(t.calls,[("GET",kalshi.ROOTS[kalshi.PRODUCTION_PUBLIC]+"/markets/"+MARKET["ticker"],())])
        with self.assertRaises(kalshi.ReadError):
            p2.KalshiProductionPublicRead(kalshi.DEMO_PUBLIC,t,lambda:NOW)

    def test_polymarket_market_identity_and_cursor_never_cross_paper(self):
        t = Scripted((200,{"markets":[market_row()],"next_cursor":"next"}),(200,book()))
        a=poly.PolymarketProductionPublicRead(t,lambda:NOW)
        snap=a.read("markets",version="v2")
        m=snap.data["markets"][0]["market"]
        self.assertEqual(m.key,MarketKey(poly.PRODUCTION_PUBLIC,CONDITION))
        self.assertEqual(snap.cursor.profile,poly.PRODUCTION_PUBLIC)
        fake=poly.Cursor(poly.PAPER_PUBLIC,snap.cursor.operation,snap.cursor.filters,snap.cursor.token)
        with self.assertRaisesRegex(poly.ReadError,"CURSOR_SCOPE_DENIED"):
            a.read("markets",version="v2",cursor=fake)
        paper=poly.PolymarketPublicRead(Scripted((200,{"markets":[market_row()]})),lambda:NOW)
        paper_market=paper.read("markets",version="v2").data["markets"][0]["market"]
        with self.assertRaises(poly.ReadError):
            a.read("book",market=paper_market,asset_id="56")
        with self.assertRaises(poly.ReadError):
            paper.read("book",market=m,asset_id="56")
        self.assertEqual(len(t.calls),1)
        res=a.read("book",market=m,asset_id="56")
        self.assertEqual(res.profile,poly.PRODUCTION_PUBLIC)

    def test_simmer_health_not_venue_availability_and_no_credentials(self):
        t=Scripted((200,{"arbitrary":"never echoed"}))
        a=p2.SimmerProductionPublicRead(t,lambda:NOW)
        for op,args in (("markets",{}),("health",{"account":"private"}),("order",{})):
            with self.assertRaises(p2.ReadError):a.read(op,**args)
        snap=a.read("health")
        self.assertEqual(t.calls,[("GET",p2.SIMMER_HEALTH,())])
        self.assertEqual(snap.data,{"http_status":200,"venue_availability":"UNKNOWN","authenticated_market_data":"NOT_RUN"})
        self.assertEqual(snap.profile,p2.SIMMER_PRODUCTION)
        self.assertEqual(snap.source,"SIMMER_PUBLIC_INJECTED")

    def test_denied_transport_never_dispatches(self):
        with patch.object(p2,"_bounded_get",side_effect=AssertionError("network")):
            for fn,method,url,q in (
                (p2._sx_get,"GET","https://api.toronto.sx.bet/sports",()),
                (p2._sx_get,"GET",p2.SX_ORIGIN+"/user/balance-v3",()),
                (p2._sx_get,"POST",p2.SX_ORIGIN+"/sports",()),
                (p2._kalshi_get,"GET",kalshi.ROOTS[kalshi.DEMO_PUBLIC]+"/markets",()),
                (p2._kalshi_get,"POST",kalshi.ROOTS[kalshi.PRODUCTION_PUBLIC]+"/markets",()),
                (p2._kalshi_get,"GET",kalshi.ROOTS[kalshi.PRODUCTION_PUBLIC]+"/portfolio/orders",()),
                (p2._kalshi_get,"GET",kalshi.ROOTS[kalshi.PRODUCTION_PUBLIC]+"/markets/../orders",()),
                (p2._simmer_get,"GET",p2.SIMMER_HEALTH,(("key","x"),)),
                (p2._simmer_get,"POST",p2.SIMMER_HEALTH,())):
                with self.assertRaises(p2.ReadError):fn(method,url,q)

    def test_direct_transport_uses_isolated_https_and_no_redirect_retry(self):
        with patch.object(p2.httpx,"Client") as client:
            response=client.return_value.__enter__.return_value.stream.return_value.__enter__.return_value
            response.status_code=302
            self.assertEqual(p2._sx_get("GET",p2.SX_ORIGIN+"/sports",()),(302,b""))
            self.assertFalse(client.call_args.kwargs["trust_env"])
            self.assertFalse(client.call_args.kwargs["follow_redirects"])
            self.assertTrue(client.call_args.kwargs["verify"])
            self.assertNotIn("Authorization",client.call_args.kwargs["headers"])
            self.assertEqual(client.call_count,1)
            response.iter_raw.assert_not_called()
            self.assertEqual(client.return_value.__enter__.return_value.stream.call_args.args,
                             ("GET",p2.SX_ORIGIN+"/sports"))

from unittest import IsolatedAsyncioTestCase
from mcp_wire_clients import create_connected_server_and_client_session
from simmer_master.multiprovider.production_public_stdio import build_server

class MCPTests(IsolatedAsyncioTestCase):
    async def test_real_sdk_lists_only_explicit_public_operations(self):
        for profile,num in ((p2.SX_MAINNET,12),(p2.SIMMER_PRODUCTION,1),
                            (kalshi.PRODUCTION_PUBLIC,8),(poly.PRODUCTION_PUBLIC,6)):
            s=build_server(p2.direct_reader(profile))
            with patch.object(p2.httpx,"Client",side_effect=AssertionError("network")):
                async with create_connected_server_and_client_session(s) as client:
                    result=await client.list_tools()
                    self.assertEqual(len(result.tools),num)
                    self.assertTrue(all(x.annotations.read_only_hint for x in result.tools))
                    self.assertTrue(all(not x.annotations.destructive_hint for x in result.tools))
                    denied=await client.call_tool("place_order",{})
                    self.assertTrue(denied.is_error)

    async def test_sx_mcp_opaque_cursor_retry_and_filter_binding(self):
        page=(200,sx_envelope({"markets":[],"nextKey":"provider-native-secret-cursor"}))
        end=(200,sx_envelope({"markets":[],"nextKey":None}))
        t=Scripted(meta(),page,meta(),end,meta(),end)
        s=build_server(p2.SXMainnetPublicRead(t,lambda:NOW))
        async with create_connected_server_and_client_session(s) as client:
            name="sm_prod_public_sx_bet_get_active_markets"
            first=await client.call_tool(name,{"pageSize":3})
            self.assertFalse(first.is_error)
            data=first.structured_content
            self.assertEqual(data["environment"],"LIVE")
            self.assertEqual(data["execution"],"DISABLED")
            self.assertEqual(data["certification"],"NOT_RUN")
            self.assertNotIn("provider-native-secret-cursor",str(data))
            cursor=data["next_cursor"]
            for args in ({"pageSize":4,"cursor": cursor},{"pageSize":3,"paginationKey":"raw"}):
                result=await client.call_tool(name,args)
                self.assertTrue(result.is_error)
            self.assertEqual(len(t.calls),2)
            for _ in range(2):
                result=await client.call_tool(name,{"pageSize":3,"cursor":cursor})
                self.assertFalse(result.is_error)
                self.assertIsNone(result.structured_content["next_cursor"])
            self.assertEqual(len(t.calls),6)

    async def test_sx_many_pages_no_absolute_traversal_cap(self):
        responses=[]
        for i in range(130):
            responses.extend((meta(),(200,sx_envelope({"markets":[],"nextKey":"cursor-"+str(i)}))))
        t=Scripted(*responses)
        async with create_connected_server_and_client_session(build_server(p2.SXMainnetPublicRead(t,lambda:NOW))) as client:
            args={}
            for i in range(130):
                r=await client.call_tool("sm_prod_public_sx_bet_get_active_markets",args)
                self.assertFalse(r.is_error,r.content)
                args={"cursor":r.structured_content["next_cursor"]}
        self.assertEqual(len(t.calls),260)

    async def test_poly_mcp_resolves_only_fresh_exact_id(self):
        t=Scripted((200,{"markets":[market_row()]}),(200,book()))
        s=build_server(poly.PolymarketProductionPublicRead(t,lambda:NOW))
        async with create_connected_server_and_client_session(s) as client:
            name="sm_prod_public_polymarket_book"
            bad=await client.call_tool(name,{"condition":CONDITION,"version":"v2",
                                            "asset_id":"56","market":{"untrusted":True}})
            self.assertTrue(bad.is_error)
            self.assertFalse(t.calls)
            good=await client.call_tool(name,{"condition":CONDITION,"version":"v2","asset_id":"56"})
            self.assertFalse(good.is_error,good.content)
            self.assertEqual(good.structured_content["data"]["asset_id"],"56")
            self.assertEqual(len(t.calls),2)

class RateLimitTests(TestCase):
    def test_upstream_retry_after_all_three_transports_and_poly_production(self):
        from simmer_master.multiprovider.public_read_limits import RateLimitedGET, retry_delay
        self.assertEqual(retry_delay("180"),180)
        self.assertEqual(retry_delay("1"),60)
        self.assertEqual(retry_delay("bogus"),60)
        self.assertEqual(retry_delay("9"*40),float("inf"))
        clients=[
            (p2._sx_get,p2.SX_ORIGIN+"/sports",()),
            (p2._kalshi_get,kalshi.ROOTS[kalshi.PRODUCTION_PUBLIC]+"/markets",()),
            (p2._simmer_get,p2.SIMMER_HEALTH,()),
            (poly._production_get,poly.ROUTES["events"],(("limit","1"),))]
        with patch.object(p2.httpx,"Client") as http, patch("simmer_master.multiprovider.public_read_limits.monotonic") as clock:
            http_response=http.return_value.__enter__.return_value.stream.return_value.__enter__.return_value
            http_response.status_code=429
            http_response.headers={"Retry-After":"180"}
            for fn,url,query in clients:
                clock.return_value=100
                getter=RateLimitedGET(fn)
                before=http.call_count
                with self.assertRaises((p2.ReadError,kalshi.ReadError,poly.ReadError)) as caught:
                    getter("GET",url,query)
                self.assertEqual(caught.exception.http_status,429)
                self.assertEqual(caught.exception.retry_after,180)
                clock.return_value=279
                self.assertEqual(getter("GET",url,query),(429,b""))
                self.assertEqual(http.call_count,before+1)
                clock.return_value=280
                with self.assertRaises((p2.ReadError,kalshi.ReadError,poly.ReadError)):
                    getter("GET",url,query)
                self.assertEqual(http.call_count,before+2)

class SXAdditionalContextTests(TestCase):
    def test_scoped_context_rejects_bad_rows(self):
        h="0x"+"ab"*32
        for op,params,data in (
            ("getSports",{},[{"sportId":1},{"sportId":1}]),
            ("getLeagues",{"sportId":1},[{"leagueId":2,"sportId":3}]),
            ("getActiveLeagues",{"sportId":1},[{"leagueId":2,"sportId":True}]),
            ("getActiveFixtures",{"leagueId":2},[{"eventId":"e","leagueId":3}]),
            ("getFixtureStatus",{"sportXEventIds":["e"]},{"other":{"status":1}}),
            ("getLiveScores",{"sportXEventIds":["e"]},[{"sportXeventId":"other"}]),
            ("getPublicTradesV3",{"eventId":"e1"},{"trades":[{"tradeId":"1","marketHash":h,"eventId":"e2"}]}),
            ("getPublicTradesV3",{"marketHash":h},{"trades":[{"tradeId":"1","marketHash":"0x"+"cd"*32}]}),
            ("getPublicTradesV3",{},{"trades":[{"tradeId":"1","marketHash":h},{"tradeId":"1","marketHash":h}]}),
            ("getPublicTradesV3",{},{}),
            ("findMarkets",{"marketHashes":[h]},[{"marketHash":"0x"+"cd"*32}]),
            ("getActiveMarkets",{"eventId":"event"},{"markets":[{"marketHash":h,"sportXeventId":"event","sportXEventId":"other"}]})):
            with self.subTest(op=op),self.assertRaises(p2.ReadError):
                p2.SXMainnetPublicRead(Scripted(meta(),(200,sx_envelope(data))),lambda:NOW).read(op,**params)

    def test_all_twelve_sx_routes_under_mainnet_pin(self):
        h="0x"+"ab"*32
        for op,params,data,path in (
            ("getSports",{},[{"sportId":1}],"sports"),
            ("getLeagues",{"sportId":1},[{"leagueId":2,"sportId":1}],"leagues"),
            ("getActiveLeagues",{"sportId":1},[{"leagueId":2,"sportId":1}],"leagues/active"),
            ("getActiveFixtures",{"leagueId":2},[{"eventId":"e","leagueId":2}],"fixture/active"),
            ("getFixtureStatus",{"sportXEventIds":["e"]},{"e":{"status":1}},"fixture/status"),
            ("getLiveScores",{"sportXEventIds":["e"]},[{"sportXeventId":"e"}],"live-scores"),
            ("searchEvents",{"query":"term"},[],"search"),
            ("getActiveMarkets",{"eventId":"event"},{"markets":[{"sportXeventId":"event","marketHash":h}]},"markets/active"),
            ("findMarkets",{"marketHashes":[h]},[{"marketHash":h}],"markets/find"),
            ("getPopularMarkets",{},[{"marketHash":h}],"markets/popular"),
            ("getPublicTradesV3",{"eventId":"xx"},{"trades":[{"marketHash":h,"tradeId":"1","eventId":"xx"}]},"trades-v3/public"),
            ("getMetadataObv3",{},None,"metadata/obv3")):
            t=Scripted(meta(),*([(200,sx_envelope(data))] if data is not None else []))
            result=p2.SXMainnetPublicRead(t,lambda:NOW).read(op,**params)
            self.assertEqual(t.calls[-1][1],p2.SX_ORIGIN+"/"+path)
            self.assertEqual(result.profile,p2.SX_MAINNET)

class CompleteMCPReadTests(IsolatedAsyncioTestCase):
    async def test_each_of_27_descriptors_dispatches_to_expected_fixture(self):
        from test_kalshi_public_r104 import SERIES, EVENT, BOOK, TRADE, S, E, M
        from test_polymarket_public import page, trade, resolution
        h="0x"+"ab"*32
        sx_cases=[
            ("get_sports",{},[{"sportId":1}]),
            ("get_leagues",{"sportId":1},[{"leagueId":2,"sportId":1}]),
            ("get_active_leagues",{"sportId":1},[{"leagueId":2,"sportId":1}]),
            ("get_active_fixtures",{"leagueId":2},[{"eventId":"e","leagueId":2}]),
            ("get_fixture_status",{"sportXEventIds":["e"]},{"e":{"status":1}}),
            ("get_live_scores",{"sportXEventIds":["e"]},[{"sportXeventId":"e"}]),
            ("search_events",{"query":"term"},[]),
            ("get_active_markets",{},{"markets":[{"marketHash":h}]}),
            ("find_markets",{"marketHashes":[h]},[{"marketHash":h}]),
            ("get_popular_markets",{},[{"marketHash":h}]),
            ("get_public_trades_v3",{"eventId":"xx"},{"trades":[{"marketHash":h,"tradeId":"1","eventId":"xx"}]}),
            ("get_metadata_obv3",{},None)]
        kal_cases=[
            ("get_series_list",{},{"series":[SERIES]}),
            ("get_series",{"series_ticker":S},{"series":SERIES}),
            ("get_events",{},{"events":[EVENT],"cursor":""}),
            ("get_event",{"event_ticker":E},{"event":EVENT,"markets":[MARKET]}),
            ("get_markets",{},{"markets":[MARKET],"cursor":""}),
            ("get_market",{"ticker":M},{"market":MARKET}),
            ("get_market_orderbook",{"ticker":M},BOOK),
            ("get_trades",{},{"trades":[TRADE],"cursor":""})]
        poly_cases=[
            ("events",{},[{"events":[]}]),
            ("markets",{"version":"v2"},[{"markets":[market_row()]}]),
            ("book",{"version":"v2","condition":CONDITION,"asset_id":"56"},[{"markets":[market_row()]},book()]),
            ("price",{"version":"v2","condition":CONDITION,"asset_id":"56","side":"BUY"},[{"markets":[market_row()]},{"price":"0.4"}]),
            ("trades",{"condition":CONDITION},[page([trade()])]),
            ("resolution",{"condition":CONDITION},[{"data":[resolution()]}])]
        sx_t=Scripted(*(item for _,_,d in sx_cases for item in ([meta(),(200,sx_envelope(d))] if d is not None else [meta()])))
        kal_t=Scripted(*[(200,d) for _,_,d in kal_cases])
        poly_t=Scripted(*[(200,d) for _,_,ds in poly_cases for d in ds])
        sim_t=Scripted((200,{}))
        for reader,cases,t in (
            (p2.SXMainnetPublicRead(sx_t,lambda:NOW),sx_cases,sx_t),
            (p2.KalshiProductionPublicRead(kalshi.PRODUCTION_PUBLIC,kal_t,lambda:NOW),kal_cases,kal_t),
            (poly.PolymarketProductionPublicRead(poly_t,lambda:NOW),poly_cases,poly_t),
            (p2.SimmerProductionPublicRead(sim_t,lambda:NOW),[("health",{}, {})],sim_t)):
            async with create_connected_server_and_client_session(build_server(reader)) as client:
                listed={tool.name for tool in (await client.list_tools()).tools}
                checked=set()
                for suffix,args,_ in cases:
                    name="sm_prod_public_"+reader.profile.provider+"_"+suffix
                    out=await client.call_tool(name,args)
                    self.assertFalse(out.is_error,(name,out.content))
                    self.assertEqual(out.structured_content["execution"],"DISABLED")
                    self.assertEqual(out.structured_content["certification"],"NOT_RUN")
                    self.assertEqual(out.structured_content["operation"].replace("_","").lower(),suffix.replace("_",""))
                    checked.add(name)
                self.assertEqual(checked,listed)
            self.assertFalse(t.responses)

class R3ContextAndProjectionTests(TestCase):
    def test_sx_mainline_type_time_and_inplay_contradictions(self):
        row={"marketHash":"0x"+"ab"*32,"type":1,"line":2.5,"mainLine":True,"liveEnabled":True,"gameTime":100}
        cases=[({"type":[1]},dict(row,type=7)),({"gameTime":100},dict(row,gameTime=99)),
               ({"onlyMainLine":True},dict(row,mainLine=False)),({"onlyMainLine":True},{k:v for k,v in row.items() if k!="mainLine"}),
               ({"liveOnly":True},dict(row,liveEnabled=False))]
        for params,bad in cases:
            with self.subTest(params=params),self.assertRaisesRegex(p2.ReadError,"MARKET_FILTER_CONTRADICTION"):
                p2.SXMainnetPublicRead(Scripted(meta(),(200,sx_envelope({"markets":[bad]}))),lambda:NOW).read("getActiveMarkets",**params)
        a=p2.SXMainnetPublicRead(Scripted(meta(),(200,sx_envelope({"markets":[row]}))),lambda:NOW)
        snap=a.read("getActiveMarkets",type=[1],gameTime=100,onlyMainLine=True,liveOnly=True)
        self.assertIn("UNVERIFIED",dict(snap.filter_evidence)["liveOnly"])
        self.assertEqual(dict(snap.filter_evidence)["type"],"RESPONSE_CHECKED")
        # No-line types need not report a mainLine flag.
        row.pop("line"); row.pop("mainLine")
        a=p2.SXMainnetPublicRead(Scripted(meta(),(200,sx_envelope({"markets":[row]}))),lambda:NOW)
        self.assertIn("UNVERIFIED",dict(a.read("getActiveMarkets",onlyMainLine=True).filter_evidence)["onlyMainLine"])

    def test_sx_cursor_cycle_and_distinct_token_duplicate(self):
        def row(n):return {"marketHash":"0x"+("%02x"%n)*32}
        def page_row(n,key):return (200,sx_envelope({"markets":[row(n)],"nextKey":key}))
        t=Scripted(meta(),page_row(1,"A"),meta(),page_row(2,"B"),meta(),page_row(3,"A"))
        api=p2.SXMainnetPublicRead(t,lambda:NOW)
        c1=api.read("getActiveMarkets").cursor
        c2=api.read("getActiveMarkets",cursor=c1).cursor
        with self.assertRaisesRegex(p2.ReadError,"TRAVERSAL_CURSOR_CYCLE"):
            api.read("getActiveMarkets",cursor=c2)
        t=Scripted(meta(),page_row(1,"A"),meta(),page_row(1,"B"))
        api=p2.SXMainnetPublicRead(t,lambda:NOW)
        c1=api.read("getActiveMarkets").cursor
        with self.assertRaisesRegex(p2.ReadError,"TRAVERSAL_DUPLICATE_ID"):
            api.read("getActiveMarkets",cursor=c1)
        with patch.object(p2,"MAX_TRAVERSAL_TOKENS",1):
            t=Scripted(meta(),page_row(1,"A"),meta(),page_row(2,"B"))
            api=p2.SXMainnetPublicRead(t,lambda:NOW)
            c1=api.read("getActiveMarkets").cursor
            with self.assertRaisesRegex(p2.ReadError,"TRAVERSAL_LIMIT_INCOMPLETE"):
                api.read("getActiveMarkets",cursor=c1)

    def test_public_projection_omits_undocumented_unknown_nested_objects(self):
        from simmer_master.multiprovider.sx_production_projection import project_public
        raw={"markets":[{"marketHash":"0x"+"ab"*32,"line":None,"teamOneMeta":{"email":"fake@example.invalid"},
                         "marketMeta":{"apiKeyV2":"SYNTHETIC_SECRET"},"legs":[{"marketHash":"0x"+"cd"*32,"account":{"balance":"PRIVATE FIXTURE"}}]}],
             "account":{"balance":"PRIVATE FIXTURE"}}
        projected=project_public("getActiveMarkets",raw)
        self.assertEqual(projected,{"markets":[{"marketHash":"0x"+"ab"*32,"line":None,"legs":[{"marketHash":"0x"+"cd"*32}]}]})
        tape=project_public("getPublicTradesV3",{"trades":[{"tradeId":"1","userAddress":"public-wallet","username":"public-name",
                                                         "account":{"apiKeyV2":"SYNTHETIC_SECRET"}}]})
        self.assertEqual(tape["trades"],[{"tradeId":"1","userAddress":"public-wallet","username":"public-name"}])
        meta_row=project_public("getMetadataObv3",{"chainId":4162,"domain":{"chainId":4162,"private":"secret"},"activeAsset":{"symbol":"USDC","baseToken":"public-contract"}})
        self.assertEqual(meta_row,{"chainId":4162,"domain":{"chainId":4162},"activeAsset":{"symbol":"USDC","baseToken":"public-contract"}})

class R3MCPTests(IsolatedAsyncioTestCase):
    async def test_sdk_sx_no_unknown_account_or_malformed_search(self):
        row={"sportId":1,"label":"sport","account":{"balance":"PRIVATE FIXTURE","email":"fake@example.invalid","apiKeyV2":"SYNTHETIC_SECRET"}}
        t=Scripted(meta(),(200,sx_envelope([row])),meta(),(200,sx_envelope([1])),
                   meta(),(200,sx_envelope([{"gameTime":"t","teamOneName":"a","teamTwoName":"b","providerEventId":"p",
                                             "type":[1],"eventId":"e","chainVersion":"SXR","league":{"label":"l","leagueId":1,"sportId":1,"account":{"email":"no"}}}])) )
        async with create_connected_server_and_client_session(build_server(p2.SXMainnetPublicRead(t,lambda:NOW))) as client:
            sports=await client.call_tool("sm_prod_public_sx_bet_get_sports",{})
            self.assertFalse(sports.is_error)
            self.assertEqual(sports.structured_content["data"],[{"sportId":1,"label":"sport"}])
            bad=await client.call_tool("sm_prod_public_sx_bet_search_events",{"query":"term"})
            self.assertTrue(bad.is_error)
            good=await client.call_tool("sm_prod_public_sx_bet_search_events",{"query":"term"})
            self.assertFalse(good.is_error)
            self.assertNotIn("account",good.structured_content["data"][0]["league"])
    async def test_generic_mcp_cycle_kalshi_and_duplicate_poly_not_complete(self):
        from test_kalshi_public_r104 import MARKET
        t=Scripted(*[(200,{"markets":[dict(MARKET,ticker="TEST-"+str(i))],"cursor":key})
                     for i,key in enumerate(("A","B","A"))])
        async with create_connected_server_and_client_session(build_server(p2.KalshiProductionPublicRead(kalshi.PRODUCTION_PUBLIC,t,lambda:NOW))) as client:
            name="sm_prod_public_kalshi_get_markets"
            first=await client.call_tool(name,{})
            self.assertFalse(first.is_error)
            second=await client.call_tool(name,{"cursor":first.structured_content["next_cursor"]})
            self.assertFalse(second.is_error)
            third=await client.call_tool(name,{"cursor":second.structured_content["next_cursor"]})
            self.assertTrue(third.is_error)
            self.assertIn("TRAVERSAL_CURSOR_CYCLE",third.content[0].text)
        t=Scripted((200,{"markets":[market_row()],"next_cursor":"A"}),
                   (200,{"markets":[market_row()],"next_cursor":"B"}))
        async with create_connected_server_and_client_session(build_server(poly.PolymarketProductionPublicRead(t,lambda:NOW))) as client:
            name="sm_prod_public_polymarket_markets"
            first=await client.call_tool(name,{"version":"v2"})
            self.assertFalse(first.is_error)
            self.assertIn("NOT_COMPLETE",first.structured_content["coverage"])
            second=await client.call_tool(name,{"version":"v2","cursor":first.structured_content["next_cursor"]})
            self.assertTrue(second.is_error)
            self.assertIn("TRAVERSAL_DUPLICATE_ID",second.content[0].text)
