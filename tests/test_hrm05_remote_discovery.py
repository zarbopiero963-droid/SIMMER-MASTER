"""Remote catalog qualification preparation: native HTTP MCP, fixtures only."""
import asyncio
import json
import threading
import unittest
from unittest.mock import patch

import httpx
from mcp import ClientSession
from mcp_wire_clients import streamable_http_client

from test_toronto_http import Boundary, claims, listening, raw, CREDENTIAL, CURRENT, HASH, ISSUER, RESOURCE, OWNER
from simmer_master.mcp import toronto_http as remote

MARKET_B='0x'+'b'*64


class Fixture(Boundary):
    def __init__(self):
        super().__init__()
        self.enter=None;self.release=None

    def public(self,url,pairs):
        self.requests.append(('public',url,pairs))
        if self.enter is not None and not self.enter.is_set():
            self.enter.set();assert self.release.wait(3)
        path=url.split('api.toronto.sx.bet')[-1];q=dict(pairs)
        if path=='/sports':
            d=[{'sportId':1,'label':'Football'},{'sportId':2,'label':'Basketball'}]
        elif path=='/leagues/active':
            d=[{'leagueId':3,'sportId':1,'label':'Fixture League'}]
        elif path=='/fixture/active':
            d=[{'eventId':'L8','leagueId':3,'sportId':1,'participantOneName':'A','participantTwoName':'B'}]
        elif path=='/markets/active':
            d={'markets':[{'marketHash':MARKET_B if q.get('paginationKey') else HASH,'status':'ACTIVE',
                           'sportId':1,'sportXEventId':'L8','line':2.5,'mainLine':True} ],
               **({'nextKey':'PRIVATE-PAGE-KEY'} if not q.get('paginationKey') else {})}
        elif path=='/markets/find':
            d=[{'marketHash':HASH,'status':'ACTIVE'}]
        else:
            d=[]
        return 200,json.dumps({'status':'success','data':d}).encode()

    def app(self,port):
        return remote._app(port=port,oauth=remote.TorontoOAuth(ISSUER,RESOURCE,OWNER,self.introspect,lambda:CURRENT),
                           public=self.public,market=self.market,source='FIXTURE',discovery=True)


class RemoteDiscoveryTest(unittest.TestCase):
    def test_native_scope_bound_catalog_context_and_market_continuation(self):
        async def verify():
            f=Fixture()
            async with listening(f,assembly=f.app) as origin,httpx.AsyncClient(
                    headers={'Authorization':'Bearer '+CREDENTIAL},trust_env=False) as http:
                async with streamable_http_client(origin+remote.PATH,http_client=http) as (r,w,session):
                    async with ClientSession(r,w) as c:
                        await c.initialize();self.assertIsNone(session())
                        tools={t.name for t in (await c.list_tools()).tools}
                        fixed={remote._tool_name(op) for op in (*remote.CATALOG_OPS,*remote.MARKET_OPS)}
                        helpers={'sm_sx_toronto_discovery_capabilities','sm_sx_toronto_catalog_scan',
                                 'sm_sx_toronto_catalog_context','sm_sx_toronto_observe_market'}
                        self.assertEqual(tools,fixed|helpers);self.assertEqual(len(tools),20)
                        self.assertFalse(f.requests)
                        caps=await c.call_tool('sm_sx_toronto_discovery_capabilities',{})
                        self.assertFalse(caps.is_error)
                        self.assertEqual({x['tool'] for x in caps.structured_content['operations']},fixed)
                        self.assertFalse(f.requests)
                        first=await c.call_tool('sm_sx_toronto_catalog_context',{'kind':'sports','filters':{},'maxRows':1})
                        self.assertFalse(first.is_error,first.content)
                        cursor=first.structured_content['nextCursor'];self.assertIsNotNone(cursor)
                        second=await c.call_tool('sm_sx_toronto_catalog_context',{'cursor':cursor})
                        self.assertTrue(second.structured_content['complete'])
                        self.assertEqual(second.structured_content['rows'][0]['label'],'Basketball')
                        self.assertEqual(len(f.requests),1)
                        leagues=await c.call_tool('sm_sx_toronto_catalog_context',{'kind':'leagues','filters':{'sportId':1}})
                        self.assertFalse(leagues.is_error)
                        events=await c.call_tool('sm_sx_toronto_catalog_context',{'kind':'events','filters':{'leagueId':3}})
                        self.assertFalse(events.is_error);self.assertEqual(events.structured_content['rows'][0]['eventId'],'L8')
                        page=await c.call_tool('sm_sx_toronto_catalog_scan',{'filters':{'sportIds':[1],'pageSize':1},'maxPages':1})
                        self.assertFalse(page.is_error,page.content)
                        cur=page.structured_content['nextCursor'];self.assertIsNotNone(cur)
                        self.assertNotIn('PRIVATE-PAGE-KEY',str(page.structured_content))
                        page2=await c.call_tool('sm_sx_toronto_catalog_scan',{'cursor':cur})
                        self.assertFalse(page2.is_error,page2.content);self.assertTrue(page2.structured_content['complete'])
                        self.assertEqual(page2.structured_content['markets'][0]['marketHash'],MARKET_B)
                        self.assertEqual(dict(f.requests[-1][2])['paginationKey'],'PRIVATE-PAGE-KEY')
                        obs=await c.call_tool('sm_sx_toronto_observe_market',{'marketHash':HASH})
                        self.assertFalse(obs.is_error,obs.content);self.assertEqual(obs.structured_content['bookState'],'EMPTY')
                        self.assertEqual(obs.structured_content['orderability'],'NOT_ASSESSED')
                        f.claims=claims(scope=remote.CATALOG)
                        reduced={t.name for t in (await c.list_tools()).tools}
                        self.assertEqual(len(reduced),16)
                        self.assertEqual(reduced,helpers|{remote._tool_name(op) for op in remote.CATALOG_OPS})
                        n=len(f.requests)
                        invalid=await c.call_tool('sm_sx_toronto_catalog_context',{'cursor':cursor})
                        self.assertTrue(invalid.is_error);self.assertEqual(len(f.requests),n)
                        obs=await c.call_tool('sm_sx_toronto_observe_market',{'marketHash':HASH})
                        self.assertFalse(obs.is_error);self.assertEqual(obs.structured_content['bookState'],'SCOPE_MISSING')
                        self.assertTrue((await c.call_tool('sm_sx_get_public_user_orders_v3',{'userAddress':'x'})).is_error)
                        self.assertTrue((await c.call_tool('sm_sx_toronto_owner_get_user_balance_v3',{'filters':{}})).is_error)
                        self.assertEqual([x[0] for x in f.requests[n:]],['public'])
        asyncio.run(verify())

    def test_discovery_assembly_fails_closed_on_contract_drift(self):
        f=Fixture()
        base=remote.ROUTES['getSports']
        for mutated in [(base[0],'ACCOUNT_READ',base[2],base[3],base[4]),
                        (base[0],base[1],{'userAddress':('string',True,{})},base[3],base[4])]:
            with patch.dict(remote.ROUTES,{'getSports':mutated}):
                with self.assertRaises(ValueError): f.app(18443)
        self.assertFalse(f.requests)

    def test_bearer_echo_and_queued_revocation_catalog(self):
        async def verify():
            f=Fixture()
            async with listening(f,assembly=f.app) as origin,httpx.AsyncClient(trust_env=False) as http:
                call={'name':'sm_sx_search_events','arguments':{'query':CREDENTIAL}}
                denied=await raw(http,origin,'tools/call',call)
                self.assertEqual(denied.status_code,400);self.assertNotIn(CREDENTIAL,denied.text)
                self.assertFalse(f.requests)
                data=json.dumps({'jsonrpc':'2.0','id':42,'method':'tools/call','params':call}).replace(CREDENTIAL,r'\u0073'+CREDENTIAL[1:])
                denied=await http.post(origin+'/mcp',content=data,headers={'Accept':'application/json, text/event-stream','Authorization':'Bearer '+CREDENTIAL,'Content-Type':'application/json'})
                self.assertEqual(denied.status_code,400);self.assertFalse(f.requests)
                f.auth.clear();f.enter=threading.Event();f.release=threading.Event()
                first=asyncio.create_task(raw(http,origin,'tools/call',{'name':'sm_sx_get_sports','arguments':{}}))
                self.assertTrue(await asyncio.to_thread(f.enter.wait,2))
                next_=asyncio.create_task(raw(http,origin,'tools/call',{'name':'sm_sx_get_market_orderbook_snapshot_v3','arguments':{'marketHash':HASH}}))
                try:
                    await asyncio.sleep(.1)
                    self.assertEqual(len(f.auth),1)
                    f.claims=claims(active=False)
                finally:f.release.set()
                results=await asyncio.gather(first,next_)
                self.assertEqual(results[0].status_code,200);self.assertEqual(results[1].status_code,401)
                self.assertEqual(len(f.requests),1);self.assertEqual(len(f.auth),2)
        asyncio.run(verify())
