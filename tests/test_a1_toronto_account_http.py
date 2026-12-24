"""Loopback private resource with native MCP client; all provider data synthetic."""
import asyncio
from contextlib import asynccontextmanager
import json
import socket
import threading
from time import monotonic
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import urlsplit, parse_qs

import httpx
import uvicorn
from mcp import ClientSession
from mcp_wire_clients import streamable_http_client

from simmer_master.mcp import toronto_account_http as remote
from simmer_master.mcp import toronto_http as catalog
from simmer_master.multiprovider.sx_toronto_account_read import AccountRead
from simmer_master.multiprovider.sx_toronto_runtime import ReadConfig
from simmer_master.multiprovider import sx_toronto_runtime as tor
from simmer_master.multiprovider.sx_v3_read import ORIGIN
from simmer_master.multiprovider.sx_safe import TORONTO_CHAIN_ID
from unittest.mock import patch

OWNER='fixture-person';KEY='only-fixture-secret';TOKEN='fixture-account-token'
RESOURCE='https://owner.example.test/mcp/account';ISSUER='https://auth.example.test'
PROXY='0x'+'1'*40;USER='0x'+'2'*40;ASSET='0x'+'3'*40;ESCROW='0x'+'4'*40
M='0x'+'a'*64;O='0x'+'b'*64
CURRENT=100


def claims(**kw):
    return {'active':True,'iss':ISSUER,'sub':OWNER,'aud':[RESOURCE],'scope':remote.ACCOUNT+' '+remote.ORDERS,'exp':200,**kw}


def response(data):
    return 200,json.dumps({'status':'success','data':data}).encode()


class Fixture:
    def __init__(self):
        self.info=claims();self.calls=[];self.auth=[];self.proxy=PROXY;self.chain=TORONTO_CHAIN_ID
        self.bad_wallet=False;self.echo=False;self.fail=None;self.repeat_next=False;self.enter=None;self.release=None
        self.reader=AccountRead(ReadConfig(KEY,PROXY),request=self.request)

    async def introspect(self,token):
        self.auth.append(token)
        return self.info if token==TOKEN.encode() else None

    def request(self,url,key):
        assert url.startswith(ORIGIN)
        path=urlsplit(url).path; q=parse_qs(urlsplit(url).query)
        self.calls.append((path,key,q))
        if path=='/metadata/obv3':
            if self.enter is not None and not self.enter.is_set():
                self.enter.set();assert self.release.wait(3)
            assert key is None
            return response({'chainId':self.chain,'domain':{'chainId':self.chain},
                             'activeAsset':{'symbol':'USDC','baseToken':ASSET,'escrowAddress':ESCROW,'decimals':6}})
        assert key==KEY
        if path=='/user/proxy': return response({'obv3ProxyWalletAddress':self.proxy,'deployed':True})
        if self.fail: return self.fail,b''
        wallet=USER if self.bad_wallet else PROXY
        if path=='/user/balance-v3':
            return response({'balances':[{'userAddress':USER,'wallet':wallet,'tokenAddress':ASSET,'escrowAddress':ESCROW,
                                         'availableAmount':'200000000','pendingAvailableAmount':'0','escrowedAmount':'0','pendingEscrowAmount':'0'}]})
        if path=='/user/fees-v3':
            return response({'makerPayoutFee':'0','takerPayoutFee':'1','refundFee':'0','makerParlayPayoutFee':'5','takerParlayPayoutFee':'5',
                             'unprojected':KEY if self.echo else 'ignore'})
        if path=='/trades-v3':
            row={'tradeId':'fixture-trade','wallet':wallet,'userAddress':USER,'marketHash':M,'totalStake':'100','status':'SETTLED',
                 'ownOrderIds':[O],'settlement':{'settleReturnAmount':'104','settleFeeAmount':'1','privateKey':'not-exposed'}}
            return response({'trades':[row],**({'nextKey':'PRIVATE-PAGE-KEY'} if not q.get('nextKey') else {'nextKey':'CHILD-PRIVATE-KEY'} if self.repeat_next else {})})
        if path=='/fills-v3':
            return response({'fills':[{'id':'fixture-fill','wallet':wallet,'userAddress':USER,'tradeId':'fixture-trade',
                                      'orderId':O,'marketHash':M,'fillAmount':'100','status':'SETTLED','txHash':'not-exposed'}]})
        if path=='/trades-v3/fixture-trade':
            return response({'trade':{'tradeId':'fixture-trade','wallet':wallet,'userAddress':USER,'marketHash':M,'totalStake':'100','status':'SETTLED'}})
        if path=='/trades-v3/not-returned':
            return 404,b''
        if path=='/user/privacy-v3':
            return response({'isPrivate':True,'wallet':PROXY})
        if path=='/positions-v3':
            return response({'positions':[{'marketHash':M,'market':{'marketHash':M,'outcomeOneName':'fixture outcome','privateKey':'not-exposed'},
                                          'totalStake':'100','maxWin':'150','netMaxWin':'149','maxLoss':'100','isOutcomeOneMaxWin':True}]})
        if path=='/ledger-v3':
            return response({'entries':[{'tokenAddress':ASSET,'escrowAddress':ESCROW,'eventType':'SETTLEMENT','eventStatus':'SUCCESS',
                                         'availableAmount':'10','transactionHash':'not-exposed'}]})
        if path=='/orders-v3':
            return response({'orders':[]})
        if path=='/orders-v3/'+O:
            return 404,b''
        if path in ('/orders-v3/batch','/orders-v3/client/example'):
            row={'id':O,'marketHash':M,'wallet':PROXY,'userAddress':USER,'isBettingOutcomeOne':True,
                 'percentageOdds':'40000000000000000000','totalBetSize':'1000000','remainingSize':'1000000',
                 'status':'PENDING','expiry':None,'eventId':'L8','clientOrderId':'example',
                 'createdAt':'2026-07-31T18:45:07Z','updatedAt':'2026-07-31T18:46:07Z'}
            return response({'orders':[row]} if path.endswith('/batch') else {'order':row})
        raise AssertionError('unexpected path')


@asynccontextmanager
async def listening(f):
    with socket.socket() as sock:
        sock.bind((catalog.HOST,0));port=sock.getsockname()[1]
        app=remote._app(port=port,oauth=remote.AccountOAuth(ISSUER,RESOURCE,OWNER,f.introspect,lambda:CURRENT),reader=f.reader)
        server=uvicorn.Server(uvicorn.Config(app,proxy_headers=False,access_log=False,log_level='critical',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(5):
                while not server.started: await asyncio.sleep(.01)
            yield f'http://{catalog.HOST}:{port}'
        finally:
            server.should_exit=True
            await task


async def raw(http,origin,method='tools/list',params=None,path=remote.PATH,token=TOKEN,headers=None,modern=False):
    h={'Accept':'application/json, text/event-stream'}
    if token: h['Authorization']='Bearer '+token
    h.update(headers or {})
    body={'jsonrpc':'2.0','id':42,'method':method}
    if params is not None: body['params']=params
    if modern:
        h.update({'MCP-Protocol-Version':'2026-07-28','Mcp-Method':method})
        if method=='tools/call': h['Mcp-Name']=params['name']
        body['params']={**(params or {}),'_meta':{
            'io.modelcontextprotocol/protocolVersion':'2026-07-28',
            'io.modelcontextprotocol/clientCapabilities':{}}}
    return await http.post(origin+path,json=body,headers=h)


def name(op): return 'sm_sx_toronto_owner_'+op


class A1Tests(unittest.TestCase):
    def setUp(self):
        p=patch.object(tor,'_MIN_INTERVAL_SECONDS',0);p.start();self.addCleanup(p.stop)

    def test_native_wire_all_six_gets_and_orders_scope(self):
        async def proof(modern):
            f=Fixture()
            async with listening(f) as origin, httpx.AsyncClient(headers={'Authorization':'Bearer '+TOKEN},trust_env=False) as http:
                async with streamable_http_client(origin+remote.PATH,http_client=http) as (r,w,session):
                    async with ClientSession(r,w) as c:
                        if modern: await c.discover()
                        else: await c.initialize()
                        if modern: self.assertEqual(c.protocol_version,"2026-07-28")
                        self.assertEqual(c.server_info.version,"2.4.0")
                        tools={t.name:t for t in (await c.list_tools()).tools}
                        self.assertEqual(len(tools),12);self.assertIsNone(session())
                        self.assertTrue(all(t.annotations.read_only_hint for t in tools.values()))
                        self.assertEqual(f.calls,[])
                        for op,args in [('get_user_balance_v3',{}),('get_user_fees_v3',{}),('get_trades_v3',{}),
                                        ('get_fills_v3',{}),('get_positions_v3',{'status':'SETTLED'}),('get_ledger_v3',{})]:
                            result=await c.call_tool(name(op),{'filters':args})
                            self.assertFalse(result.is_error,result.content)
                            data=result.structured_content
                            for secret in (KEY,PROXY,USER,ASSET,ESCROW,'PRIVATE-PAGE-KEY','not-exposed'):
                                self.assertNotIn(secret,str(data))
                            self.assertEqual(data['source'],'ISOLATED_FIXTURE')
                            self.assertFalse(data['executable'])
                            if op=='get_user_balance_v3':
                                self.assertEqual(data['data']['balances'][0]['assetSymbol'],'USDC')
                                self.assertEqual(data['data']['balances'][0]['availableAmount'],'200000000')
                            if op=='get_trades_v3':
                                cursor=data['nextCursor'];self.assertIsNotNone(cursor)
                        point=await c.call_tool(name('get_trade_v3_by_id'),{'trade_id':'fixture-trade'})
                        self.assertFalse(point.is_error,point.content);self.assertEqual(point.structured_content['data']['trade']['tradeId'],'fixture-trade')
                        self.assertNotIn(PROXY,str(point.structured_content))
                        missing=await c.call_tool(name('get_trade_v3_by_id'),{'trade_id':'not-returned'})
                        self.assertFalse(missing.is_error);self.assertEqual(missing.structured_content['coverage'],'NOT_RETURNED_UNKNOWN')
                        privacy=await c.call_tool(name('get_user_privacy_v3'),{})
                        self.assertEqual(privacy.structured_content['data'],{'isPrivate':True})
                        before=len(f.calls)
                        page=await c.call_tool(name('get_trades_v3'),{'cursor':cursor})
                        self.assertFalse(page.is_error);self.assertIsNone(page.structured_content['nextCursor'])
                        self.assertEqual(f.calls[-1][2]['nextKey'],['PRIVATE-PAGE-KEY'])
                        self.assertEqual(len(f.calls),before+3)
                        again=await c.call_tool(name('get_trades_v3'),{'cursor':cursor})
                        self.assertEqual(again.structured_content['freshness'],'HISTORICAL_PAGE_REPLAY')
                        self.assertEqual(len(f.calls),before+3)
                        order=await c.call_tool(name('orders_active'),{'filters':{}})
                        self.assertFalse(order.is_error);self.assertEqual(order.structured_content['orders'],[])
                        self.assertEqual(f.calls[-1][0],'/orders-v3')
                        batch=await c.call_tool(name('orders_by_ids'),{'order_ids':[O,'0x'+'c'*64]})
                        self.assertFalse(batch.is_error);self.assertEqual(batch.structured_content['coverage'],'PARTIAL_NOT_RETURNED_UNKNOWN')
                        detail=await c.call_tool(name('order_by_client_id'),{'client_id':'example'})
                        self.assertFalse(detail.is_error);self.assertEqual(detail.structured_content['orders'][0]['status'],'PENDING')
                        self.assertNotIn(PROXY,str(detail.structured_content))
                        f.info=claims(scope=remote.ACCOUNT)
                        reduced=(await c.list_tools()).tools;self.assertEqual(len(reduced),8)
                        call_count=len(f.calls)
                        self.assertTrue((await c.call_tool(name('orders_active'),{'filters':{}})).is_error)
                        self.assertEqual(len(f.calls),call_count)
                        f.info=claims(active=False)
                        denied=await raw(http,origin,'tools/call',{'name':name('get_user_balance_v3'),'arguments':{'filters':{}}},modern=modern)
                        self.assertEqual(denied.status_code,401);self.assertEqual(len(f.calls),call_count)
        for modern in (False,True):
            with self.subTest(modern=modern): asyncio.run(proof(modern))

    def test_wrong_subject_audience_scope_path_and_transport_rejected_before_provider(self):
        async def proof():
            f=Fixture()
            async with listening(f) as origin,httpx.AsyncClient(trust_env=False) as http:
                meta=await http.get(origin+remote.WELL_KNOWN)
                self.assertEqual(meta.json()['scopes_supported'],[remote.ACCOUNT,remote.ORDERS])
                self.assertEqual(meta.headers['Cache-Control'],'no-store')
                for changes,status in [
                    ({'aud':'https://owner.example.test/mcp'},401),({'sub':'wrong'},401),({'iss':'https://evil.example.test'},401),
                    ({'exp':100},401),({'nbf':101},401),({'scope':remote.ORDERS},403),({'scope':catalog.CATALOG+' '+catalog.MARKET},403)]:
                    f.info=claims(**changes)
                    resp=await raw(http,origin,'tools/call',{'name':name('get_user_balance_v3'),'arguments':{'filters':{}}})
                    self.assertEqual(resp.status_code,status)
                    self.assertEqual(resp.headers['Cache-Control'],'no-store')
                f.info=claims()
                self.assertEqual((await raw(http,origin,path='/mcp')).status_code,404)
                self.assertEqual((await raw(http,origin,headers={'Host':'evil.example.test'})).status_code,403)
                self.assertEqual((await raw(http,origin,headers={'Origin':'https://evil.example.test'})).status_code,403)
                self.assertEqual((await raw(http,origin,token=None)).status_code,401)
                self.assertFalse(f.calls)
        asyncio.run(proof())

    def test_owner_chain_pin_filters_and_redaction_fail_closed(self):
        with self.assertRaises(ValueError): AccountRead(ReadConfig(KEY),request=lambda *_:self.fail('network'))
        f=Fixture()
        with self.assertRaises(ValueError):f.reader.read('getTradesV3',{'account':'other'})
        with self.assertRaises(ValueError):f.reader.read('getPositionsV3',{'status':'BAD'})
        self.assertFalse(f.calls)
        f.chain=1
        with self.assertRaises(ValueError):f.reader.read('getUserBalanceV3',{})
        self.assertEqual([x[0] for x in f.calls],['/metadata/obv3'])
        f.chain=TORONTO_CHAIN_ID;f.proxy=USER;f.calls.clear()
        with self.assertRaises(ValueError):f.reader.read('getUserFeesV3',{})
        self.assertEqual([x[0] for x in f.calls],['/metadata/obv3','/user/proxy'])
        f.proxy=PROXY;f.bad_wallet=True
        with self.assertRaises(ValueError):f.reader.read('getTradesV3',{})
        with self.assertRaises(ValueError):f.reader.read('getUserBalanceV3',{})
        f.bad_wallet=False;f.echo=True
        with self.assertRaises(ValueError) as e:f.reader.read('getUserFeesV3',{})
        self.assertNotIn(KEY,str(e.exception))
        f.echo=False;first=f.reader.read('getTradesV3',{});n=len(f.calls)
        with self.assertRaises(ValueError):f.reader.read('getLedgerV3',cursor=first['nextCursor'])
        self.assertEqual(len(f.calls),n)

    def test_rate_limit_restart_and_protected_assembly(self):
        f=Fixture()
        f.fail=429
        with self.assertRaises(ValueError) as e:
            f.reader.read('getUserBalanceV3',{})
        self.assertIn('RATE_LIMIT',str(e.exception))
        n=len(f.calls)
        with self.assertRaises(ValueError):
            f.reader.read('getUserFeesV3',{})
        self.assertEqual(len(f.calls),n)
        previous=Fixture()
        cursor=previous.reader.read('getTradesV3',{})['nextCursor']
        restarted=Fixture()
        with self.assertRaises(ValueError):
            restarted.reader.read('getTradesV3',cursor=cursor)
        self.assertFalse(restarted.calls)
        with TemporaryDirectory() as tmp:
            directory=Path(tmp)/'toronto';directory.mkdir(mode=0o700)
            path=directory/'read.env';path.write_text(tor.KEY+'='+KEY+'\n');path.chmod(0o600)
            params=dict(port=18761,issuer=ISSUER,resource=RESOURCE,subject=OWNER,
                        introspection_url=ISSUER+'/introspect',introspection_client_id='fixture-client',
                        introspection_client_secret='fixture-secret',read_env=str(path))
            with patch.object(remote,'_curl_get',side_effect=AssertionError('assembly I/O')) as no_network:
                with self.assertRaises(ValueError):remote.application(**params)
                path.write_text(tor.KEY+'='+KEY+'\n'+tor.PROXY+'='+PROXY+'\n')
                self.assertTrue(callable(remote.application(**params)))
                no_network.assert_not_called()

    def test_bearer_echo_never_forwarded_even_json_escaped(self):
        async def proof(modern):
            f=Fixture()
            async with listening(f) as origin,httpx.AsyncClient(trust_env=False) as http:
                params={'name':name('get_fills_v3'),'arguments':{'filters':{'tradeId':TOKEN}}}
                r=await raw(http,origin,'tools/call',params,modern=modern)
                self.assertEqual(r.status_code,400);self.assertNotIn(TOKEN,r.text)
                payload={'jsonrpc':'2.0','id':42,'method':'tools/call','params':params}
                headers={'Accept':'application/json, text/event-stream','Authorization':'Bearer '+TOKEN,'Content-Type':'application/json'}
                if modern:
                    payload['params']={**params,'_meta':{'io.modelcontextprotocol/protocolVersion':'2026-07-28','io.modelcontextprotocol/clientCapabilities':{}}}
                    headers.update({'MCP-Protocol-Version':'2026-07-28','Mcp-Method':'tools/call','Mcp-Name':params['name']})
                data=json.dumps(payload).replace(TOKEN,r'\u0066'+TOKEN[1:])
                r=await http.post(origin+remote.PATH,content=data,headers=headers)
                self.assertEqual(r.status_code,400);self.assertNotIn(TOKEN,r.text)
                self.assertFalse(f.calls)
        for modern in (False,True):
            with self.subTest(modern=modern): asyncio.run(proof(modern))

    def test_queued_requests_recheck_revocation_expiry_and_scope(self):
        async def proof(changes,expected,modern):
            f=Fixture();f.enter=threading.Event();f.release=threading.Event()
            async with listening(f) as origin,httpx.AsyncClient(trust_env=False) as http:
                first=asyncio.create_task(raw(http,origin,'tools/call',{'name':name('get_user_balance_v3'),'arguments':{'filters':{}}},modern=modern))
                self.assertTrue(await asyncio.to_thread(f.enter.wait,2))
                second=asyncio.create_task(raw(http,origin,'tools/call',{'name':name('orders_active'),'arguments':{'filters':{}}},modern=modern))
                try:
                    await asyncio.sleep(.1)
                    self.assertEqual(len(f.auth),1)
                    f.info=claims(**changes)
                finally:
                    f.release.set()
                results=await asyncio.gather(first,second)
                self.assertEqual(results[0].status_code,200)
                self.assertEqual(results[1].status_code,expected)
                if expected==200: self.assertTrue(results[1].json()['result']['isError'])
                self.assertEqual([x[0] for x in f.calls],['/metadata/obv3','/user/proxy','/user/balance-v3'])
                self.assertEqual(len(f.auth),2)
        for changes,expected in [({'active':False},401),({'exp':CURRENT},401),({'scope':remote.ACCOUNT},200)]:
            for modern in (False,True):
                with self.subTest(changes=changes,modern=modern): asyncio.run(proof(changes,expected,modern))

    def test_cursor_bound_keeps_child_and_valid_parent(self):
        f=Fixture();f.repeat_next=True
        now=monotonic()
        tokens=[('%024d'%i) for i in range(128)]
        f.reader._cursors={c:(now,'getTradesV3',{},'old-'+c,{'old-'+c},None) for c in tokens}
        result=f.reader.read('getTradesV3',cursor=tokens[0])
        self.assertEqual(len(f.reader._cursors),128)
        self.assertIn(result['nextCursor'],f.reader._cursors)
        self.assertIn(tokens[0],f.reader._cursors)
        self.assertEqual(f.reader.read('getTradesV3',cursor=tokens[0])['freshness'],'HISTORICAL_PAGE_REPLAY')

    def test_refused_page_is_not_cached_behind_its_cursor(self):
        f=Fixture();status=[]
        original=f.reader._read.read
        def read(op,**kw):
            result=original(op,**kw)
            if status: result['data']['trades'][0]['status']=status.pop()
            return result
        cursor=f.reader.read('getTradesV3',{})['nextCursor'];f.repeat_next=True
        with patch.object(f.reader._read,'read',read):
            for bad in ('a\ud800b','a\udfffb'):
                status.append(bad)
                with self.assertRaisesRegex(remote.ReadError,'^INVALID_RESPONSE$'): f.reader.read('getTradesV3',cursor=cursor)
                self.assertEqual(list(f.reader._cursors),[cursor])
            status.append('\U0001f600 \uffe6')
            page=f.reader.read('getTradesV3',cursor=cursor)
        self.assertEqual((page['freshness'],page['data']['trades'][0]['status']),('OBSERVED_NOW','\U0001f600 \uffe6'))

    def test_unusable_next_key_refuses_the_page(self):
        f=Fixture();original=f.reader._read.read
        for key in ('a\ud800b','a\udfffb','a\nb','a\x7f'):
            def read(op,**kw):
                result=original(op,**kw);result['data']['nextKey']=key
                return result
            with patch.object(f.reader._read,'read',read), self.assertRaisesRegex(remote.ReadError,'^INVALID_RESPONSE$'):
                f.reader.read('getTradesV3',{})
            self.assertEqual(f.reader._cursors,{})
        key='\U0001f600 \uffe6+/='
        with patch.object(f.reader._read,'read',read):
            self.assertIsNotNone(f.reader.read('getTradesV3',{})['nextCursor'])

    def test_no_caller_identity_or_mutation_and_get_unknown(self):
        async def proof():
            f=Fixture()
            async with listening(f) as origin,httpx.AsyncClient(headers={'Authorization':'Bearer '+TOKEN},trust_env=False) as http:
                async with streamable_http_client(origin+remote.PATH,http_client=http) as (r,w,_):
                    async with ClientSession(r,w) as c:
                        await c.initialize()
                        for n,args in [(name('get_user_balance_v3'),{'filters':{'account':'other'}}),
                                       ('sm_sx_create_orders_v3',{}),(name('get_sports'),{}),
                                       (name('get_trades_v3'),{'filters':{'nextKey':'guessed'}})]:
                            self.assertTrue((await c.call_tool(n,args)).is_error)
                        self.assertFalse(f.calls)
                        order=await c.call_tool(name('order_by_id'),{'order_id':O})
                        self.assertFalse(order.is_error);self.assertEqual(order.structured_content['coverage'],'NOT_RETURNED_UNKNOWN')
                        self.assertEqual(order.structured_content['settlement'],'NOT_INFERRED')
        asyncio.run(proof())
