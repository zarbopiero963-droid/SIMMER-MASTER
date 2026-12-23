"""One read-only URL, separate grants; fixture-only real MCP loopback."""
import asyncio
import json
import threading
import unittest
import httpx
from unittest.mock import patch
from mcp import ClientSession
from mcp_wire_clients import streamable_http_client
from simmer_master.mcp import toronto_http as catalog, toronto_account_http as owner, toronto_unified_http as unified
from simmer_master.multiprovider import sx_toronto_runtime as tor
from simmer_master.multiprovider.sx_toronto_orders_read_stdio import _NAMES
from test_toronto_http import Boundary, listening, RESOURCE, ISSUER, OWNER, CREDENTIAL, CURRENT, claims, raw, HASH
from test_a1_toronto_account_http import Fixture, name, USER


def assembly(b, f, discovery=False):
    return lambda port: unified._app(port=port, oauth=unified.UnifiedOAuth(
        ISSUER, RESOURCE, OWNER, b.introspect, lambda: CURRENT), public=b.public,
        market=b.market, reader=f.reader, source='FIXTURE', discovery=discovery)


class UnifiedTests(unittest.TestCase):
    def setUp(self):
        p = patch.object(tor, '_MIN_INTERVAL_SECONDS', 0)
        p.start()
        self.addCleanup(p.stop)

    def test_scopes_and_actual_call(self):
        async def proof(modern, discovery):
            b, f = Boundary(), Fixture()
            async with listening(b, assembly=assembly(b,f,discovery)) as origin, httpx.AsyncClient(
                    headers={'Authorization':'Bearer '+CREDENTIAL}, trust_env=False) as http:
                async with streamable_http_client(origin+catalog.PATH,http_client=http) as (r,w,session):
                    async with ClientSession(r,w) as c:
                        if modern:
                            await c.discover()
                            self.assertEqual(c.protocol_version,'2026-07-28')
                        else:
                            await c.initialize()
                        cat = {catalog._tool_name(x) for x in catalog.CATALOG_OPS}
                        if discovery:
                            cat |= {catalog.CAPABILITIES,catalog.D1_CATALOG,catalog.CONTEXT,catalog.OBSERVE}
                        market = {catalog._tool_name(x) for x in catalog.MARKET_OPS}
                        acc = {name(catalog._tool_name(x).removeprefix('sm_sx_'))
                               for x in (*owner.ACCOUNT_OPS,*owner.POINT_OPS)}
                        orders = set(_NAMES)
                        pub = [('',set()),(catalog.CATALOG,cat),(catalog.CATALOG+' '+catalog.MARKET,cat|market)]
                        priv = [('',set()),(owner.ACCOUNT,acc),(owner.ACCOUNT+' '+owner.ORDERS,acc|orders)]
                        for ps,pn in pub:
                            for qs,qn in priv:
                                if not ps and not qs: continue
                                b.claims = claims(scope=' '.join(s for s in (ps,qs) if s))
                                listed = (await c.list_tools()).tools
                                self.assertEqual([x.name for x in listed], sorted(pn|qn))
                                self.assertTrue(all(x.annotations.read_only_hint is True and
                                                    x.annotations.destructive_hint is False for x in listed))
                        self.assertEqual(f.calls,[]);self.assertEqual(b.requests,[])
                        self.assertIsNone(session())
                        self.assertFalse((await c.call_tool('sm_sx_get_sports',{})).is_error)
                        self.assertFalse((await c.call_tool('sm_sx_get_market_orderbook_snapshot_v3',{'marketHash':HASH})).is_error)
                        reply = await c.call_tool(name('get_user_balance_v3'),{'filters':{}})
                        self.assertFalse(reply.is_error,reply.content)
                        self.assertEqual(reply.structured_content['data']['balances'][0]['availableAmount'],'200000000')
                        self.assertFalse((await c.call_tool(name('orders_active'),{'filters':{}})).is_error)
                        before=(len(f.calls),len(b.requests));b.claims=claims(scope=catalog.CATALOG)
                        for tool,args in [(name('get_user_balance_v3'),{'filters':{}}),
                            ('sm_sx_get_market_orderbook_snapshot_v3',{'marketHash':HASH}),
                            ('sm_sx_create_orders_v3',{})]:
                            self.assertTrue((await c.call_tool(tool,args)).is_error)
                        self.assertEqual(before,(len(f.calls),len(b.requests)))
        for modern in (False,True):
            for discovery in (False,True):
                with self.subTest(modern=modern,discovery=discovery):asyncio.run(proof(modern,discovery))

    def test_documented_market_event_identity_on_unified_discovery(self):
        class MarketBoundary(Boundary):
            def __init__(self):
                super().__init__()
                self.conflict=False
            def public(self,url,pairs):
                self.requests.append(("public",url,pairs))
                data={"markets":[{"marketHash":HASH,"sportXeventId":"L8",
                     **({"sportXEventId":"L9"} if self.conflict else {})}]}
                return 200,json.dumps({"status":"success","data":data}).encode()
        async def proof():
            b,f=MarketBoundary(),Fixture()
            async with listening(b,assembly=assembly(b,f,True)) as origin,httpx.AsyncClient(
                    headers={"Authorization":"Bearer "+CREDENTIAL},trust_env=False) as http:
                async with streamable_http_client(origin+catalog.PATH,http_client=http) as (r,w,_):
                    async with ClientSession(r,w) as c:
                        await c.discover()
                        raw_result=await c.call_tool("sm_sx_get_active_markets",{"eventId":"L8"})
                        self.assertFalse(raw_result.is_error,raw_result.content)
                        self.assertEqual(raw_result.structured_content["data"]["markets"][0]["sportXeventId"],"L8")
                        args={"filters":{"eventId":"L8"},"maxPages":1}
                        projected=await c.call_tool(catalog.D1_CATALOG,args)
                        self.assertFalse(projected.is_error,projected.content)
                        self.assertTrue(projected.structured_content["complete"])
                        self.assertEqual(projected.structured_content["markets"],
                                         [{"marketHash":HASH,"sportXEventId":"L8"}])
                        b.conflict=True
                        denied=await c.call_tool(catalog.D1_CATALOG,args)
                        self.assertFalse(denied.is_error,denied.content)
                        self.assertFalse(denied.structured_content["complete"])
                        self.assertEqual(denied.structured_content["reason"],"INVALID_PAGE")
                        self.assertEqual(denied.structured_content["markets"],[])
        asyncio.run(proof())

    def test_invalid_claims_and_legacy_path(self):
        async def proof():
            b,f=Boundary(),Fixture()
            async with listening(b,assembly=assembly(b,f)) as origin,httpx.AsyncClient(trust_env=False) as http:
                metadata=await http.get(origin+catalog.WELL_KNOWN)
                self.assertEqual(metadata.json()['scopes_supported'],list(unified.SCOPES))
                for fields,status in [({'active':False},401),({'iss':'https://wrong.test'},401),({'sub':'wrong'},401),
                    ({'aud':RESOURCE+'/account'},401),({'aud':[RESOURCE,RESOURCE+'/account']},401),({'exp':CURRENT},401),
                    ({'nbf':CURRENT+1},401),({'scope':catalog.MARKET},403),({'scope':owner.ORDERS},403),
                    ({'scope':catalog.CATALOG+' '+catalog.CATALOG},403),({'scope':catalog.CATALOG+' unknown'},403),
                    ({'scope':' '+catalog.CATALOG},403),({'scope':''},403),({'scope':[catalog.CATALOG]},403)]:
                    b.claims=claims(**fields);r=await raw(http,origin)
                    self.assertEqual(r.status_code,status,fields);self.assertEqual(r.headers['cache-control'],'no-store')
                b.claims=claims(scope=' '.join(unified.SCOPES))
                response=await http.post(origin+'/mcp/account',json={'jsonrpc':'2.0','id':1,'method':'tools/list'},
                    headers={'Authorization':'Bearer '+CREDENTIAL,'Accept':'application/json, text/event-stream'})
                self.assertEqual(response.status_code,404)
                self.assertEqual(f.calls,[]);self.assertEqual(b.requests,[])
        asyncio.run(proof())

    def test_static_collision(self):
        b=Boundary();child=catalog._server(b.public,None,source='FIXTURE');names=frozenset({'sm_sx_get_sports'})
        with self.assertRaises(ValueError): unified._compose(((child,names),(child,names)),discovery=False)

    def test_queued_requests_recheck_revocation_expiry_scope(self):
        async def proof(changes,expected):
            b,f=Boundary(),Fixture();f.enter=threading.Event();f.release=threading.Event()
            b.claims=claims(scope=' '.join(unified.SCOPES))
            async with listening(b,assembly=assembly(b,f)) as origin,httpx.AsyncClient(trust_env=False) as http:
                first=asyncio.create_task(raw(http,origin,'tools/call',{'name':name('get_user_balance_v3'),'arguments':{'filters':{}}}))
                self.assertTrue(await asyncio.to_thread(f.enter.wait,2))
                second=asyncio.create_task(raw(http,origin,'tools/call',{'name':name('orders_active'),'arguments':{'filters':{}}}))
                try:
                    await asyncio.sleep(.1);self.assertEqual(len(b.auth),1)
                    b.claims=claims(**changes)
                finally: f.release.set()
                r1,r2=await asyncio.gather(first,second)
                self.assertEqual(r1.status_code,200);self.assertFalse(r1.json()['result']['isError'])
                self.assertEqual(r2.status_code,expected)
                if expected==200: self.assertTrue(r2.json()['result']['isError'])
                self.assertEqual([x[0] for x in f.calls],['/metadata/obv3','/user/proxy','/user/balance-v3'])
                self.assertEqual(len(b.auth),2)
        for changes,expected in [({'active':False},401),({'exp':CURRENT},401),({'scope':owner.ACCOUNT},200)]:
            with self.subTest(changes=changes): asyncio.run(proof(changes,expected))

    def test_secret_echo_and_owner_pin(self):
        async def proof():
            b,f=Boundary(),Fixture();b.claims=claims(scope=' '.join(unified.SCOPES))
            async with listening(b,assembly=assembly(b,f)) as origin,httpx.AsyncClient(trust_env=False) as http:
                params={'name':name('get_fills_v3'),'arguments':{'filters':{'tradeId':CREDENTIAL}}}
                reply=await raw(http,origin,'tools/call',params)
                self.assertEqual(reply.status_code,400);self.assertNotIn(CREDENTIAL,reply.text)
                data=json.dumps({'jsonrpc':'2.0','id':42,'method':'tools/call','params':params}).replace(CREDENTIAL,r'\u0073'+CREDENTIAL[1:])
                reply=await http.post(origin+catalog.PATH,content=data,headers={'Accept':'application/json, text/event-stream',
                    'Authorization':'Bearer '+CREDENTIAL,'Content-Type':'application/json'})
                self.assertEqual(reply.status_code,400);self.assertNotIn(CREDENTIAL,reply.text)
                self.assertFalse(f.calls);self.assertFalse(b.requests)
                f.proxy=USER
                reply=await raw(http,origin,'tools/call',{'name':name('get_user_balance_v3'),'arguments':{'filters':{}}})
                self.assertTrue(reply.json()['result']['isError'])
                self.assertEqual([x[0] for x in f.calls],['/metadata/obv3','/user/proxy'])
                self.assertNotIn(USER,reply.text)
        asyncio.run(proof())

    def test_application_guard_shared_transport_and_legacy_descriptors(self):
        from urllib.parse import urlsplit
        from test_a1_toronto_account_http import KEY, PROXY, response
        from simmer_master.multiprovider.sx_safe import TORONTO_CHAIN_ID
        from simmer_master.multiprovider.sx_toronto_runtime import ReadConfig
        async def proof():
            b,f=Boundary(),Fixture(); valid_chain=False; calls=[]
            b.claims=claims(scope=' '.join(unified.SCOPES))
            def fake_get(url,key):
                path=urlsplit(url).path;calls.append((path,key))
                if path=='/metadata/obv3' and not valid_chain:
                    return response({'chainId':1,'domain':{'chainId':1}})
                if path=='/sports':
                    self.assertIsNone(key);return response([])
                if path==unified.ROUTES['getMarketOrderbookSnapshotV3'][0]:
                    self.assertEqual(key,KEY)
                    return response({'version':'fixture','marketHash':HASH,'outcomeOne':[],'outcomeTwo':[]})
                return f.request(url,key)
            async def fake_introspect(self, token):
                info=await b.introspect(token)
                return None if info is None else dict(info,exp=catalog.time()+60)
            def build(port):
                return unified.application(port=port,issuer=ISSUER,resource=RESOURCE,subject=OWNER,
                    introspection_url=ISSUER+'/introspect',introspection_client_id='fixture-id',
                    introspection_client_secret='fixture-secret',read_env='/fixture/read.env')
            with (patch.object(unified,'_curl_get',side_effect=fake_get),
                  patch.object(unified,'load_read_env',return_value=ReadConfig(KEY,PROXY)),
                  patch.object(unified.HTTPSIntrospection,'__call__',fake_introspect)):
                async with listening(b,assembly=build) as origin,httpx.AsyncClient(trust_env=False) as http:
                    self.assertEqual((await raw(http,origin)).status_code,200);self.assertEqual(calls,[])
                    r=await raw(http,origin,'tools/call',{'name':'sm_sx_get_sports','arguments':{}})
                    self.assertTrue(r.json()['result']['isError']);self.assertEqual(calls,[('/metadata/obv3',None)])
                    valid_chain=True
                    r=await raw(http,origin,'tools/call',{'name':'sm_sx_get_sports','arguments':{}})
                    self.assertFalse(r.json()['result']['isError']);self.assertEqual(calls[-2:],[('/metadata/obv3',None),('/sports',None)])
                    r=await raw(http,origin,'tools/call',{'name':'sm_sx_get_market_orderbook_snapshot_v3','arguments':{'marketHash':HASH}})
                    self.assertFalse(r.json()['result']['isError']);self.assertEqual(calls[-1][1],KEY)
                    r=await raw(http,origin,'tools/call',{'name':name('get_user_balance_v3'),'arguments':{'filters':{}}})
                    self.assertFalse(r.json()['result']['isError']);self.assertEqual(calls[-3:],[('/metadata/obv3',None),('/user/proxy',KEY),('/user/balance-v3',KEY)])
                    self.assertNotIn(KEY,r.text);self.assertNotIn(PROXY,r.text)
                    before=len(calls);b.claims=claims(scope=catalog.CATALOG)
                    current=(await raw(http,origin)).json()['result']['tools']
                    other=Boundary();other.claims=claims(scope=catalog.CATALOG)
                    def legacy_build(port):
                        return catalog._app(port=port,oauth=catalog.TorontoOAuth(ISSUER,RESOURCE,OWNER,other.introspect,lambda:CURRENT),
                            public=other.public,market=other.market,source='TORONTO_HTTPS_GET')
                    async with listening(other,assembly=legacy_build) as legacy:
                        old=(await raw(http,legacy)).json()['result']['tools']
                    self.assertEqual({x['name']:x for x in current},{x['name']:x for x in old})
                    self.assertEqual(len(calls),before)
        asyncio.run(proof())
