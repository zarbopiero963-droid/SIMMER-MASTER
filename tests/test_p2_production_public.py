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
