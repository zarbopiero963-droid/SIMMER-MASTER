"""Official-shaped, synthetic owner-order GET fixtures; no wager or write."""
import json
import os
import sys
import unittest
from unittest.mock import patch
import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.multiprovider.core import Environment,Profile
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_toronto_orders_read import TorontoOrdersRead,OrdersReadBinding,ActiveOrderPager,ORDERS_READ
from simmer_master.multiprovider.sx_toronto_orders_read_stdio import ACTIVE,BY_ID,BATCH,BY_CLIENT
from simmer_master.multiprovider.sx_v3_read import TORONTO,ORIGIN
from simmer_master.multiprovider.sx_safe import TORONTO_CHAIN_ID

A='0x'+'a'*64;B='0x'+'b'*64;MARKET='0x'+'c'*64;PROXY='0x'+'d'*40;USER='0x'+'e'*40


def order(id=A,**kw):
    return {'id':id,'marketHash':MARKET,'userAddress':USER,'wallet':PROXY,'isBettingOutcomeOne':True,
            'percentageOdds':'40000000000000000000','totalBetSize':'2000000','remainingSize':'1000000',
            'expiry':'2026-07-31T19:45:07.000Z','status':'ACTIVE','inactiveReason':None,'eventId':'L8',
            'clientOrderId':'example','createdAt':'2026-07-31T18:45:07.437Z','updatedAt':'2026-07-31T18:46:12.100Z',
            'signature':'DO-NOT-RETURN','otherPrivate':'DO-NOT-RETURN'} | kw


def body(data): return json.dumps({'status':'success','data':data}).encode()


def binding(): return OrdersReadBinding(Account(TORONTO,PROXY,PROXY,'USDC'),TORONTO_CHAIN_ID,frozenset({ORDERS_READ}))


class TorontoOrdersTest(unittest.TestCase):
    def reader(self,replies):
        self.calls=[];replies=iter(replies)
        def transport(url,pairs):
            self.calls.append((url,dict(pairs)));return next(replies)
        return TorontoOrdersRead(binding(),transport)

    def test_exact_four_reads_and_redaction_no_false_terminal(self):
        r=self.reader([(200,body({'orders':[order()]})),(200,body({'order':order(status='INACTIVE',inactiveReason='FILLED',remainingSize='0')})),
                       (200,body({'orders':[order()]})),(200,body({'order':order()})),(404,b'')])
        list_=r.list_active_page({'eventId':'L8','perPage':2})
        one=r.by_id(A); batch=r.batch([A,B]); client=r.by_client_id('example'); missing=r.by_id(B)
        self.assertEqual(list_['orders'][0]['remainingSize'],'1000000');self.assertEqual(one['orders'][0]['status'],'INACTIVE')
        self.assertEqual(batch['not_returned'],[B]);self.assertEqual(batch['coverage'],'PARTIAL_NOT_RETURNED_UNKNOWN')
        self.assertEqual(client['orders'][0]['id'],A);self.assertEqual(missing['coverage'],'NOT_RETURNED_UNKNOWN')
        for value in (list_,one,batch,client,missing):
            self.assertEqual(value['settlement'],'NOT_INFERRED');self.assertFalse(value['executable']);self.assertNotIn(PROXY,str(value));self.assertNotIn(USER,str(value));self.assertNotIn('DO-NOT-RETURN',str(value))
        self.assertEqual([url for url,_ in self.calls],[ORIGIN+'/orders-v3',ORIGIN+'/orders-v3/'+A,ORIGIN+'/orders-v3/batch',ORIGIN+'/orders-v3/client/example',ORIGIN+'/orders-v3/'+B])
        self.assertEqual(self.calls[2][1],{'orderIds':A+','+B})

    def test_invalid_queries_denied_before_io_and_mismatches_fail_closed(self):
        r=self.reader([])
        for f in (lambda:r.by_id('../all'),lambda:r.by_client_id('x/y'),lambda:r.batch([A,A.upper().replace('0X','0x')]),lambda:r.list_active_page({'eventId':'L8','marketHash':MARKET}),lambda:r.list_active_page({'url':'https://example.com'}),lambda:r.list_active_page({'perPage':True})):
            with self.assertRaises(ValueError): f()
        self.assertFalse(self.calls)
        for row in (order(wallet='0x'+'1'*40),order(id=B),order(remainingSize='3000000'),order(updatedAt='2020-01-01T00:00:00Z')):
            r=self.reader([(200,body({'order':row}))])
            with self.assertRaises(ValueError): r.by_id(A)
        r=self.reader([(200,body({'order':order(clientOrderId='wrong')}))])
        with self.assertRaises(ValueError): r.by_client_id('example')
        with self.assertRaises(ValueError): OrdersReadBinding(Account(Profile('sx_bet',Environment.LIVE),PROXY,PROXY,'USDC'),TORONTO_CHAIN_ID,frozenset({ORDERS_READ}))
        with self.assertRaises(ValueError): OrdersReadBinding(binding().account,TORONTO_CHAIN_ID,frozenset({'ACCOUNT_READ'}))

    def test_pagination_replay_drift_and_missing_distinct(self):
        r=self.reader([(200,body({'orders':[order()],'nextKey':'PRIVATE-CURSOR'})),(200,body({'orders':[order(B)]}))]);now=[0]
        pager=ActiveOrderPager(r,clock=lambda:now[0])
        first=pager.open({'perPage':1});self.assertFalse(first['complete_active_traversal']);self.assertNotIn('PRIVATE-CURSOR',str(first))
        c=first['nextCursor'];second=pager.resume(c);self.assertTrue(second['complete_active_traversal']);self.assertEqual(second['orders'][0]['id'],B)
        repeat=pager.resume(c);self.assertEqual(repeat['freshness'],'HISTORICAL_PAGE_REPLAY');self.assertEqual(len(self.calls),2)
        now[0]=121
        with self.assertRaises(ValueError): pager.resume(c)
        r=self.reader([(200,body({'orders':[order()],'nextKey':'x'})),(200,body({'orders':[order()]}))]);p=ActiveOrderPager(r)
        page=p.resume(p.open({'perPage':1})['nextCursor']);self.assertEqual(page['coverage'],'PAGINATION_DRIFT_UNKNOWN');self.assertFalse(page['complete_active_traversal'])
        for code in (401,403,429,503):
            r=self.reader([(code,b'PRIVATE')])
            with self.assertRaises(ValueError) as e: r.by_id(A)
            self.assertNotIn('PRIVATE',str(e.exception));self.assertEqual(len(self.calls),1)

    def test_runtime_preflight_and_get_transport(self):
        from simmer_master.multiprovider import sx_toronto_runtime as tor
        from simmer_master.multiprovider.sx_toronto_orders_read_stdio import build_owner_read_runtime
        config=tor.ReadConfig('synthetic-key',PROXY)
        calls=[]
        with self.assertRaises(ValueError): build_owner_read_runtime(None,request=lambda *a: self.fail('unexpected request'))
        def req(url,key):
            calls.append((url,key))
            if url==ORIGIN+'/metadata/obv3':
                return 200,body({'chainId':TORONTO_CHAIN_ID,'domain':{'chainId':TORONTO_CHAIN_ID}})
            if url==ORIGIN+'/user/proxy':
                return 200,body({'obv3ProxyWalletAddress':PROXY,'deployed':True})
            raise AssertionError('unexpected network request')
        with patch.object(tor,'_MIN_INTERVAL_SECONDS',0):
            server=build_owner_read_runtime(config,request=req)
        self.assertIsNotNone(server)
        self.assertEqual(calls,[(ORIGIN+'/metadata/obv3',None),(ORIGIN+'/user/proxy','synthetic-key')])
        def mismatch(url,key):
            return 200,body({'chainId':TORONTO_CHAIN_ID,'domain':{'chainId':1}})
        with self.assertRaises(ValueError): build_owner_read_runtime(config,request=mismatch)

    def test_pending_and_nullable_expiry_native_runtime(self):
        script="""
import asyncio
from test_l1_toronto_orders_read import body,order,PROXY,A,B
from simmer_master.multiprovider import sx_toronto_runtime as tor
from simmer_master.multiprovider.sx_toronto_orders_read_stdio import build_owner_read_runtime,_serve
from simmer_master.multiprovider.sx_v3_read import ORIGIN
from simmer_master.multiprovider.sx_safe import TORONTO_CHAIN_ID
class FakeTime:
    value=0.0
    def monotonic(self): return self.value
    def sleep(self,delay): self.value+=delay
tor.time=FakeTime()
tor._MIN_INTERVAL_SECONDS=1.0
last=None
def request(url,key):
    global last
    now=tor.time.monotonic()
    if last is not None: assert now-last>=1.0
    last=now
    assert url.startswith(ORIGIN)
    path=url[len(ORIGIN):]
    if path=='/metadata/obv3':
        assert key is None
        return 200,body({'chainId':TORONTO_CHAIN_ID,'domain':{'chainId':TORONTO_CHAIN_ID}})
    assert key=='synthetic-key'
    if path=='/user/proxy':
        return 200,body({'obv3ProxyWalletAddress':PROXY,'deployed':True})
    if path.startswith('/orders-v3?'):
        return 200,body({'orders':[order(expiry=None)]})
    if path=='/orders-v3/'+A:
        return 200,body({'order':order(status='PENDING',expiry=None)})
    if path.startswith('/orders-v3/batch?'):
        return 200,body({'orders':[order(status='PENDING',expiry=None)]})
    if path=='/orders-v3/client/example':
        value=order(status='PENDING')
        del value['expiry']
        return 200,body({'order':value})
    raise AssertionError(path)
asyncio.run(_serve(build_owner_read_runtime(tor.ReadConfig('synthetic-key',PROXY),request=request)))
"""
        params=StdioServerParameters(command=sys.executable,args=['-c',script],env={'PYTHONPATH':os.pathsep.join(map(str,sys.path))})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        for n,params_,status,expiry in ((ACTIVE,{'filters':{}},'ACTIVE','NULL'),(BY_ID,{'order_id':A},'PENDING','NULL'),(BATCH,{'order_ids':[A,B]},'PENDING','NULL'),(BY_CLIENT,{'client_id':'example'},'PENDING','NOT_RETURNED')):
                            read=await client.call_tool(n,params_)
                            self.assertFalse(read.is_error,read.content)
                            row=read.structured_content['orders'][0]
                            self.assertEqual((row['status'],row['expiry'],row['expiryState']),(status,None,expiry))
                            self.assertFalse(row['executable'])
                            self.assertEqual(read.structured_content['source'],'ISOLATED_FIXTURE')
        anyio.run(verify)
        r=self.reader([(200,body({'orders':[order(status='PENDING',expiry=None)]}))])
        with self.assertRaises(ValueError): r.list_active_page({})

    def test_pager_cap_retains_valid_parent_and_returned_child(self):
        r=self.reader([(200,body({'orders':[order()],'nextKey':'child-key'}))])
        pager=ActiveOrderPager(r,clock=lambda:1)
        tokens=[('%024d'%i) for i in range(128)]
        pager.pages={c:(0,{},'old-'+c,set(),{'old-'+c},None) for c in tokens}
        result=pager.resume(tokens[0])
        self.assertEqual(len(pager.pages),128)
        self.assertIn(result['nextCursor'],pager.pages)
        self.assertIn(tokens[0],pager.pages)
        self.assertEqual(pager.resume(tokens[0])['freshness'],'HISTORICAL_PAGE_REPLAY')

    def test_refused_page_is_not_cached_behind_its_cursor(self):
        for low in ('a\udc00b','a\udfffb'):
            with self.assertRaisesRegex(ValueError,'^SX_ORDER_INVALID_VALUE$'):
                self.reader([(200,body({'orders':[order(eventId=low)]}))]).list_active_page({})
        r=self.reader([(200,body({'orders':[order()],'nextKey':'k2'})),(200,body({'orders':[order(B,eventId='a\ud800b')],'nextKey':'k3'})),
                       (200,body({'orders':[order(B,eventId='\U0001f600 ok')]}))])
        pager=ActiveOrderPager(r);cursor=pager.open({'perPage':1})['nextCursor']
        with self.assertRaisesRegex(ValueError,'^SX_ORDER_INVALID_VALUE$'): pager.resume(cursor)
        self.assertEqual(list(pager.pages),[cursor])
        page=pager.resume(cursor)
        self.assertEqual((page['freshness'],page['orders'][0]['eventId']),('WITHIN_READ_WINDOW','\U0001f600 ok'))
        self.assertEqual(len(self.calls),3)

    def test_native_mcp_four_read_tools_only(self):
        script='''
import asyncio
from test_l1_toronto_orders_read import binding,body,order
from simmer_master.multiprovider.sx_toronto_orders_read import TorontoOrdersRead
from simmer_master.multiprovider.sx_toronto_orders_read_stdio import orders_read_server,_serve
r=TorontoOrdersRead(binding(),lambda u,q:(200,body({'orders':[order()]} if u.endswith('/orders-v3') else {'order':order()})))
asyncio.run(_serve(orders_read_server(r)))
'''
        params=StdioServerParameters(command=sys.executable,args=['-c',script],env={'PYTHONPATH':os.pathsep.join(map(str,sys.path))})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize();tools={t.name:t for t in (await client.list_tools()).tools}
                        self.assertEqual(set(tools),{ACTIVE,BY_ID,BATCH,BY_CLIENT});self.assertTrue(all(t.annotations.read_only_hint for t in tools.values()))
                        read=await client.call_tool(ACTIVE,{'filters':{}});self.assertFalse(read.is_error,read.content);self.assertEqual(read.structured_content['source'],'ISOLATED_FIXTURE');self.assertFalse(read.structured_content['executable'])
                        one=await client.call_tool(BY_ID,{'order_id':A});self.assertFalse(one.is_error,one.content)
                        self.assertTrue((await client.call_tool(BY_ID,{'order_id':A,'account':'other'})).is_error)
                        self.assertTrue((await client.call_tool('sm_sx_create_orders_v3',{})).is_error)
        anyio.run(verify)
