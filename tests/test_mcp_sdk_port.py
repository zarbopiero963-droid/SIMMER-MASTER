"""MCP26-PORT golden legacy list contracts and exact adapter delegation.

All instances are explicitly local or synthetic; no provider credentials or
external I/O. Goldens are derived from main 6f1437ebb, before PORT changes.
"""
import asyncio
from contextvars import ContextVar
from datetime import timedelta
import hashlib
import os
import sys
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mcp import types, ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server import Server
from mcp_wire_clients import create_connected_server_and_client_session

from simmer_master import mcp_stdio as gateway
from simmer_master.mcp import sdk_compat, toronto_http, toronto_account_http, http, admin_stdio
from simmer_master.mcp.admin import Principal
from simmer_master.events.collector import Collector, Stream, Transport
from simmer_master.events.collector_stdio import market_data_server
from simmer_master.multiprovider.core import Environment, MarketKey, Profile
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_v3_read import TORONTO
from simmer_master.multiprovider.sx_mcp import build_isolated_server
from simmer_master.multiprovider.sx_rfq_qa import build_qa_server
from simmer_master.multiprovider.sx_toronto_orders_read_stdio import orders_read_server
from simmer_master.multiprovider.sx_toronto_orders_read import TorontoOrdersRead
from simmer_master.multiprovider.fixture_accounting import FixtureAccounting
from simmer_master.multiprovider.fixture_accounting_stdio import report_server
from simmer_master.multiprovider.polymarket_paper_stdio import observation_server
from simmer_master.paper_mcp_stdio import inspection_server
from simmer_master.strategy_config_stdio import configuration_server
from simmer_master.strategy_drafts import DraftStore
from simmer_master.draft_access import DraftAccessAdmin, DraftAccessGuard
from simmer_master.strategy_management_stdio import management_server, _m1_validator
from test_a1_toronto_account_http import Fixture as AccountFixture
from test_l1_toronto_orders_read import binding as orders_binding
from test_sx_rfq_qa import fixture as rfq_binding
import test_polymarket_market_stream as poly_fixture
from test_sx_mcp import fixture_config as sx_fixture_config


def deny_io(*args, **kwargs):
    raise AssertionError('Discovery attempted provider I/O')


def digest(tools):
    # Full descriptor including order, description, aliases, input/output
    # schemas, annotations, and any other advertised fields.
    wire = [x.model_dump(mode='json', by_alias=True, exclude_none=True) for x in tools]
    return [len(wire), hashlib.sha256(json.dumps(wire, ensure_ascii=True,
                   sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()]


async def snapshot(mode='legacy'):
    result = {}
    async def observe(name, server):
        from mcp import Client
        async with Client(server, mode=mode) as client:
            if mode == "legacy":
                expected_version = ("0.2.0" if name.startswith("gateway_") else
                                    "0.1.0" if name.startswith("http_fixture_") else "2.4.0")
                assert client.session.server_info.version == expected_version, name
            result[name] = digest((await client.session.list_tools()).tools)
    reads = gateway.SimmerRestReads(transport=deny_io, catalog_enabled=True,
                                   portfolio_enabled=True, risk_enabled=True, events_enabled=True,
                                   authorised_sim_agent_id='fixture-agent')
    with TemporaryDirectory() as work:
        work = Path(work)
        def directory(name):
            path=work/name; path.mkdir(mode=0o700); return path
        journal = gateway.Journal(directory('journal'), 'test-scope', create=True)
        await observe('gateway_base', gateway.build_server(reads))
        await observe('gateway_composite', gateway.build_server(
            reads, journal=journal, sim_fixture=True, catalog=gateway.CatalogReads(reads),
            portfolio=gateway.PortfolioReads(reads), score_preview=gateway.ScorePreview(gateway.fixture_book(), journal),
            fixture_orders=gateway.FixtureOrders(journal), risk=gateway.RiskReads(reads),
            events=gateway.AlertReads(reads), agents=gateway.AgentViews(), replay=gateway.ReplayTools(reads),
            automation=gateway.ReplayWorker(directory('worker'), create=True), sdk_status_enabled=True,
            sim_catalog_page_enabled=True, sim_catalog_scan_enabled=True, sim_catalog_recovery_key=b'x'*32,
            sim_market_observation_enabled=True, sim_venue_book_enabled=True,
            sim_market_history_archive=gateway.SimCatalogHistoryArchive(gateway.SimCatalogHistoryStore(directory('history'))),
            sim_market_book_archive=gateway.SimCatalogBookArchive(directory('book'))))
        catalog=gateway.CatalogReads(reads)
        await observe('gateway_score',gateway.build_server(reads,catalog=catalog,score_catalog=gateway.ScoreCatalogReads(catalog)))
        scope=frozenset({'sm_public_featured_skill_weather','sm_public_sdk_agent_leaderboard','sm_public_venue_leaderboard'})
        await observe('gateway_http_scope',gateway.build_server(reads,catalog=catalog,gateway_transport='streamable-http',tool_scope=scope))
        cv=ContextVar('fixture',default=None)
        await observe('http_fixture_denied',http._strategy_fixture_server(cv))
        cv.set(lambda:None)
        await observe('http_fixture_allowed',http._strategy_fixture_server(cv))
        for name,factory in [('catalog',toronto_http._server),('discovery',toronto_http._discovery_server)]:
            for lane,market in [('basic',None),('market',lambda *a, **k: deny_io(*a, **k))]:
                await observe('toronto_'+name+'_'+lane,factory(deny_io,market,source='FIXTURE'))
        af=AccountFixture()
        for orders in (False,True):
            await observe('toronto_account_'+str(orders),toronto_account_http._server(af.reader,orders))
        assert not af.calls
        await observe('toronto_orders',orders_read_server(TorontoOrdersRead(orders_binding(),deny_io)))
        await observe('sx_isolated_public',build_isolated_server(profile=TORONTO,public_transport=deny_io))
        account=Account(TORONTO,'fixture-account','fixture-portfolio','USDC')
        await observe('sx_isolated_scoped',build_isolated_server(profile=TORONTO,public_transport=deny_io,account=account,
                      scoped_transport=lambda *a, **k: deny_io(*a, **k),scopes=frozenset({'MARKET_DATA_READ','ACCOUNT_READ'}),discovery=True))
        sx_full=sx_fixture_config('all');sx_full.update(public_transport=deny_io,scoped_transport=lambda *a, **k: deny_io(*a, **k),wallet=deny_io,discovery=True)
        await observe('sx_isolated_full_fixture',build_isolated_server(**sx_full))
        for role in ('maker','taker'):
            await observe('sx_rfq_'+role,build_qa_server(rfq_binding(role)))
        await observe('paper_inspection',inspection_server(None))
        poly=poly_fixture.StreamTests();poly.setUp()
        await observe('poly_paper_observation',observation_server(poly.feed))
        c=Collector(max_age=timedelta(seconds=1));key=Stream(MarketKey(Profile('fixture',Environment.FIXTURE),'x'),'book',Transport.WEBSOCKET)
        await observe('collector',market_data_server(c,[key]))
        from simmer_master.strategy_config import ConfigStore
        cs=ConfigStore(work/'config.db',provider='local',environment='offline',account='acct',capabilities={'entry','exit'})
        for edits in (False,True):await observe('strategy_config_'+str(edits),configuration_server(cs,allow_changes=edits))
        props=dict(subject='owner',provider='fixture',environment='fixture',account='acct')
        path=work/'drafts.db';owner=DraftStore(path,**props);da=DraftAccessAdmin(owner,clock=lambda:100);da.issue(client='client',grant='grant',permissions=('read','edit','confirm'),expires=200)
        def draft(permission=None):
            return DraftStore(path,**props,validate_for_review=_m1_validator,read_only=permission is None,
                              existing_only=True,access_guard=DraftAccessGuard('client','grant',permission,clock=lambda:100),
                              require_current_review_validation=permission=='confirm')
        for edits,confirm in ((False,False),(True,False),(True,True)):
            await observe('strategy_management_'+str(edits)+'_'+str(confirm),management_server(draft(),allow_edits=edits,allow_confirmations=confirm,edit_store=draft('edit') if edits else None,confirmation_store=draft('confirm') if confirm else None))
        from simmer_master.strategy_scheduler import OfflineScheduler
        from simmer_master.multiprovider.d1_fixture_reference import D1FixtureReference
        local_props={**props,'provider':'local','environment':'FIXTURE'}
        DraftStore(path,**local_props)
        local=DraftStore(path,**local_props,read_only=True)
        sp=work/'scheduler.db';OfflineScheduler(sp,owner='owner',account='acct')
        scheduler=OfflineScheduler(sp,owner='owner',account='acct',read_only=True)
        hist=work/'m1history.db';acct=Account(Profile('local',Environment.FIXTURE),'acct','p','TEST');FixtureAccounting(hist).initialize_history(acct,{'alpha':100});hist.chmod(0o600)
        tape=json.dumps({'version':1,'source':'synthetic','quotes':[[1,'m',39,40,10,10]],'signals':[],'starting_cash_micros':1000,'fee_bps':100}).encode()
        reference=D1FixtureReference(json.dumps({'source':'synthetic','reference_environment':'TORONTO','responses':[{'path':'/sports','query':[],'status':200,'data':[]}]}).encode())
        await observe('strategy_management_reports_scheduler',management_server(local,scheduler=scheduler))
        await observe('strategy_management_reports_accounting',management_server(local,accounting=(hist,acct)))
        await observe('strategy_management_reports_all',management_server(local,scheduler=scheduler,accounting=(hist,acct),synthetic_tape=tape,d1_reference=reference))
        fa=Account(Profile('local-synthetic',Environment.FIXTURE),'a','p','TEST');fp=work/'history.db';FixtureAccounting(fp).initialize_history(fa,{'alpha':1000})
        await observe('fixture_accounting',report_server(fp,fa))
        for role in ('owner','admin','operator','auditor'):
            profile=SimpleNamespace(store=object(),principal=Principal('fixture-client',role),dispatch=deny_io)
            await observe('admin_'+role, admin_stdio.make_server(profile))
    async with stdio_client(StdioServerParameters(command=sys.executable,args=['-m','simmer_master.multiprovider.stdio','--without-simmer'],env={'PYTHONPATH':os.pathsep.join(map(str,sys.path))})) as streams:
        async with ClientSession(*streams) as client:
            if mode == 'legacy': await client.initialize()
            else: await client.discover()
            assert client.server_info.version == "2.4.0"
            result['providerless_core']=digest((await client.list_tools()).tools)
    return result


# Exact source 6f1437ebb: filled from the independent baseline script output.
GOLDEN = {'admin_admin': [4, 'e5dcec7bfb5fc524cb926964edf29129be869b7cbc1b7bf8e60f6720bac7dfc5'],
 'admin_auditor': [3, '93d4b358446a72567174e410cfb3e31a86bf61a425447db5fac766b1b391df4f'],
 'admin_operator': [2, '1edd4351336534c1f8c7c97ea843169cc5bb1e5282b7513759bfa1034fa192cc'],
 'admin_owner': [5, 'd25e9dc338e9089fd5691de3beed45a3db0af50eea43e2a046450d9e5562df70'],
 'collector': [1, '64e5cf9e2a308f48187edcc9dc5c8496c3ea7d9a0f8d9c091d17c080194b127c'],
 'fixture_accounting': [2, '389d2e2ecc8163c3e9b1faf6fbf1aa0ed845584ab3bcffa38bebd86e94c9c841'],
 'gateway_base': [4, 'd24a658ac3f94070f6bba2ee6f190fe5c84399e01fcd00baaf766c456963afcf'],
 'gateway_composite': [94, '98408fbec08bede4b9ca867f0a9ae056afdd967fbe480ca1224251a6217f34c2'],
 'gateway_http_scope': [3, '9704a37829ec6c31d469c2c3441a54a1782574b13cd29abf5470e3cdc1e3726b'],
 'gateway_score': [16, 'a24312bd15ce6a8316a1a59ced37faa1e7e7e75aad622091cc1fe9e8faa53a4e'],
 'http_fixture_allowed': [1, 'd357e93349b6dd8edb1e1b63fcffba7a245c2ae1e7e616960dbf26642f91e13b'],
 'http_fixture_denied': [0, '4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945'],
 'paper_inspection': [3, '6bf9dbf2e651ecc4976ee4029c3ce9ce0b7c43ab00c006c8632461f89ad7150e'],
 'poly_paper_observation': [1, '7b85fa0ddd535135a2ceab44048673ec3b16294fb2d2de72b51617b967ca95d9'],
 'providerless_core': [0, '4f53cda18c2baa0c0354bb5f9a3ecbe5ed12ab4d8e11ba873c2f11161202b945'],
 'strategy_config_False': [1, 'b8149cc1c6a6a39737e77f2727245a18aed41b8a5a6ecf16890640cc368e520b'],
 'strategy_config_True': [2, '1b4677156bfb19a0d7f239bf08bb0a7334d6c0e78058c98481dbac283203df53'],
 'strategy_management_False_False': [2, '8412977cfde987441b6e7862b289fd4f81a06532e0317627f27ec8f33245f23e'],
 'strategy_management_True_False': [3, '3c877e5c43b3736dff88e5aa0e62b38294a57b65e15abbb5dc4582ce2a46efa5'],
 'strategy_management_True_True': [4, '880162a5ad5f412cbdafca3745137925597da77a42707c005845293b23585220'],
 'strategy_management_reports_accounting': [3,
                                            'bf41d017ad759b43cd7898134f2e4da6c8a0e1ae80541e6744d615b11b9a4719'],
 'strategy_management_reports_all': [5, '0fabcb07db93482f7d20318be893e39d23b2455b823b9ee40e30bbf1297e8902'],
 'strategy_management_reports_scheduler': [3,
                                           '993ceef9fa93220a0bcd9d2d831b6b589e0e85b69eed2abe5a071793729a7b71'],
 'sx_isolated_full_fixture': [31, 'b46d9a087a6e82d90f20e0cc401a7caae4b0eb9dde9ba0e110c72d756e474758'],
 'sx_isolated_public': [12, 'ecadfdc9f1c3b50f20e0727f9a742b3bce7b59e02a32961aca0800a93fea502a'],
 'sx_isolated_scoped': [28, 'aa444551d6fd41d3721278a49f42a90beecfe99dae4f78ea1869713089408f6f'],
 'sx_rfq_maker': [1, 'd50158be40482d24933dd56be48a1638dd343fe87dbec61b4490689eb13ebc5d'],
 'sx_rfq_taker': [1, 'b4c5ba56ca4e03a85083956d1adc6a7462f1fa004e001cc3ce9d09b9fd4ac400'],
 'toronto_account_False': [8, '6154cd123e48ca111507e4f7f62005b16cc821a7217016af5dce0ff71bc026e4'],
 'toronto_account_True': [12, 'ce3bb2843e9b9edc9cc533265d90e7f6a244b29022d4e9ad8b5470c1a5f3259b'],
 'toronto_catalog_basic': [12, 'f616689b8fec3ff3991d491eb1b151caddbc0445765902c608de808c7dee9c04'],
 'toronto_catalog_market': [16, 'f164ec6f712c89f0a35210876aa24138c9ff271e76f7aae260dc7854553f1fb3'],
 'toronto_discovery_basic': [16, 'b430e4d5346afefdf74364889c7e74764289c9b01e1287d2f6dd56cceae42457'],
 'toronto_discovery_market': [20, '2cdcff24810106f74dacdb4157e8c59b8805bbb0f1e7d41bfcb8f69887449614'],
 'toronto_orders': [4, 'c51d2e10985a0fa53e1fa05b2e306b7f969deb4a4921060ae7ab352625f3ec64']}


class SDKPortTests(unittest.TestCase):
    def test_exact_legacy_descriptor_goldens(self):
        self.assertEqual(asyncio.run(snapshot()), GOLDEN)

    def test_exact_modern_descriptor_goldens(self):
        self.assertEqual(asyncio.run(snapshot("2026-07-28")), GOLDEN)

    def test_adapter_delegation_and_error_contract(self):
        async def exercise(factory, list_deco, call_deco, get_delegate, set_delegate, *, validate):
            s=factory('fixture');seen=[]
            @list_deco(s)
            async def tools():
                return [types.Tool(name='fixture',description='Fixture',inputSchema={'type':'object','properties':{'n':{'type':'integer'}},'required':['n'],'additionalProperties':False},outputSchema={'type':'object','properties':{'n':{'type':'integer'}},'required':['n']})]
            @call_deco(s,validate_input=validate)
            async def call(name,args):
                seen.append((name,args));return {'n':args['n'] if type(args['n']) is int else 0}
            prev=get_delegate(s)
            async def fenced(ctx, params):
                if params.name!='fixture':return types.CallToolResult(isError=True,content=[types.TextContent(type='text',text='DENIED')])
                return await prev(ctx, params)
            set_delegate(s,fenced)
            async with create_connected_server_and_client_session(s) as c:
                rows=[]
                for name,args in [('fixture',{'n':2}),('fixture',{'n':'bad'}),('unknown',{}),('fixture',{'n':2,'x':1})]:
                    row=(await c.call_tool(name,args)).model_dump(mode='json',by_alias=True,exclude_none=True)
                    # SDK2 unified client model supplies this default even on legacy.
                    self.assertEqual(row.pop('resultType'), 'complete')
                    rows.append(row)
            return rows,seen
        # Exact SDK1 native results captured on immutable PORT baseline.
        def ok(n):
            return {'content':[{'type':'text','text':json.dumps({'n':n},indent=2)}],
                    'structuredContent':{'n':n},'isError':False}
        def denied(message):
            return {'content':[{'type':'text','text':message}],'isError':True}
        for validate in (True,False):
            compat=asyncio.run(exercise(sdk_compat.new_server,sdk_compat.register_list_tools,sdk_compat.register_call_tool,sdk_compat.call_tool_delegate,sdk_compat.set_call_tool_delegate,validate=validate))
            expected_rows=[ok(2),
                denied("Input validation error: 'bad' is not of type 'integer'") if validate else ok(0),
                denied('DENIED'),
                denied("Input validation error: Additional properties are not allowed ('x' was unexpected)") if validate else ok(2)]
            self.assertEqual(compat[0],expected_rows)
            expected=[('fixture',{'n':2})] if validate else [('fixture',{'n':2}),('fixture',{'n':'bad'}),('fixture',{'n':2,'x':1})]
            self.assertEqual(compat[1],expected)
        self.assertEqual(sdk_compat.tool_input_schema(types.Tool(name='x',inputSchema={'type':'object'})),{'type':'object'})
        self.assertIsNone(sdk_compat.tool_output_schema(types.Tool(name='x',inputSchema={'type':'object'})))
        self.assertEqual(sdk_compat.result_structured_content(types.CallToolResult(content=[],structuredContent={'n':2})),{'n':2})
        self.assertEqual(sdk_compat.rpc_error(types.ErrorData(code=-32002,message='Resource not found')).error.code,-32002)

    def test_exact_legacy_http_versions_and_modern_denial(self):
        import httpx
        from test_toronto_http import Boundary, CREDENTIAL, listening
        async def verify():
            f=Boundary()
            async with listening(f) as origin,httpx.AsyncClient(trust_env=False) as c:
                h={'Accept':'application/json, text/event-stream','Authorization':'Bearer '+CREDENTIAL}
                for version in ('2025-03-26','2025-06-18','2025-11-25'):
                    init=await c.post(origin+'/mcp',headers=h,json={'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':version,'capabilities':{},'clientInfo':{'name':'fixture','version':'1'}}})
                    self.assertEqual(init.status_code,200);self.assertEqual(init.json()['result']['protocolVersion'],version)
                    listed=await c.post(origin+'/mcp',headers={**h,'MCP-Protocol-Version':version},json={'jsonrpc':'2.0','id':2,'method':'tools/list'})
                    self.assertEqual(listed.status_code,200);self.assertEqual(len(listed.json()['result']['tools']),16)
                for denied in ('2024-11-05','2026-07-28','2099-01-01'):
                    r=await c.post(origin+'/mcp',headers={**h,'MCP-Protocol-Version':denied},json={'jsonrpc':'2.0','id':3,'method':'tools/list'})
                    self.assertEqual(r.status_code,400)
            self.assertEqual(f.requests,[])
        asyncio.run(verify())

    def test_exact_legacy_stdio_versions_without_provider(self):
        async def verify():
            with TemporaryDirectory() as home:
                for version in ('2024-11-05','2025-03-26','2025-06-18','2025-11-25'):
                    env={'PATH':os.environ.get('PATH',os.defpath),'HOME':home,
                         'PYTHONPATH':os.pathsep.join(map(str,sys.path))}
                    p=await asyncio.create_subprocess_exec(sys.executable,'-m','simmer_master.multiprovider.stdio','--without-simmer',
                          env=env,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL)
                    async def send(value):
                        p.stdin.write((json.dumps(value)+'\n').encode());await p.stdin.drain()
                    async def recv():
                        return json.loads(await asyncio.wait_for(p.stdout.readline(),8))
                    try:
                        await send({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'protocolVersion':version,'capabilities':{},'clientInfo':{'name':'fixture','version':'1'}}})
                        result=await recv();self.assertEqual(result['result']['protocolVersion'],version)
                        await send({'jsonrpc':'2.0','method':'notifications/initialized'})
                        await send({'jsonrpc':'2.0','id':2,'method':'tools/list'})
                        result=await recv();self.assertEqual(result['result']['tools'],[])
                    finally:
                        p.stdin.close()
                        try:await asyncio.wait_for(p.wait(),5)
                        except asyncio.TimeoutError:
                            p.kill();await p.wait()
        asyncio.run(verify())
