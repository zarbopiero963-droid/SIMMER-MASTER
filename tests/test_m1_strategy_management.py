"""M1 local draft MCP only; no provider, scheduler activation or execution."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.strategy_drafts import DraftError,DraftStore
from simmer_master.strategy_management_stdio import CATALOG,READ,EDIT,CONFIRM
from simmer_master.replay.strategy_rules import REPLAY_FIELD_NAMES


SCOPE=dict(subject='owner',provider='fixture',environment='fixture',account='acct')
PAYLOAD={'schema_version':1,'configuration_kind':'R1_REPLAY_V1','name':'Offline replay review',
         'spec':{'version':1,'market':'m','branches':[{'id':'r','condition':{'version':1,'condition':{'op':'LT','field':'ask_micros','value':'42'}},
                 'action':'buy','quantity':1,'expires_after_s':10}]},
         'wizard':{'step':'summary','selections':{},'decisions':[],'pending':[]}}


class M1DraftTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'drafts.db'
        self.store=DraftStore(self.path,**SCOPE)

    def params(self,*,edits=False,confirm=False,account='acct'):
        args=['-m','simmer_master.strategy_management_stdio','--database',str(self.path),
              '--subject','owner','--provider','fixture','--environment','fixture','--account',account]
        if edits: args.append('--allow-draft-edits')
        if confirm: args.append('--allow-draft-confirmations')
        return StdioServerParameters(command=sys.executable,args=args,env={'PYTHONPATH':os.pathsep.join(map(str,sys.path))})

    def test_native_read_only_discovery_and_scope(self):
        self.store.save('draft',request='new',expected_revision=0,payload={})
        before=self.path.read_bytes()
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(self.params()) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        tools={t.name:t for t in (await client.list_tools()).tools}
                        self.assertEqual(set(tools),{CATALOG,READ})
                        self.assertTrue(all(t.annotations.readOnlyHint for t in tools.values()))
                        cat=await client.call_tool(CATALOG,{})
                        c=cat.structuredContent['data']; self.assertEqual({f['name'] for f in c['fields']},set(REPLAY_FIELD_NAMES))
                        self.assertEqual(c['provider_capabilities'],'NOT_QUERIED');self.assertFalse(c['executable'])
                        r=await client.call_tool(READ,{'verb':'get','id':'draft','revision':None})
                        self.assertEqual(r.structuredContent['data']['revision'],1)
                        self.assertFalse(r.structuredContent['executable'])
                        self.assertTrue((await client.call_tool(EDIT,{'verb':'save','id':'draft','request':'x','expected_revision':1,'payload':{}})).isError)
                        self.assertTrue((await client.call_tool(READ,{'verb':'get','id':'draft','revision':None,'account':'other'})).isError)
                        self.assertTrue((await client.call_tool(READ,{'verb':'activate','id':'draft'})).isError)
                async with stdio_client(self.params(account='other')) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        self.assertTrue((await client.call_tool(READ,{'verb':'get','id':'draft','revision':None})).isError)
        anyio.run(verify)
        self.assertEqual(before,self.path.read_bytes())

    def test_native_resume_cas_summary_and_explicit_confirmation(self):
        async def call(client,tool,args):
            r=await client.call_tool(tool,args);self.assertFalse(r.isError,r.content)
            self.assertFalse(r.structuredContent['executable']);return r.structuredContent['data']
        async def verify():
            with anyio.fail_after(20):
                async with stdio_client(self.params(edits=True)) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        self.assertNotIn(CONFIRM,{t.name for t in (await client.list_tools()).tools})
                        a={'verb':'save','id':'d','request':'new','expected_revision':0,'payload':{}}
                        self.assertEqual(await call(client,EDIT,a),await call(client,EDIT,a))
                        invalid=await client.call_tool(EDIT,{'verb':'prepare_review','id':'d','expected_revision':1})
                        self.assertTrue(invalid.isError)
                        rev=await call(client,EDIT,{'verb':'save','id':'d','request':'edit','expected_revision':1,'payload':PAYLOAD})
                        self.assertEqual(rev['revision'],2)
                        review=await call(client,EDIT,{'verb':'prepare_review','id':'d','expected_revision':2})
                        self.assertEqual(review['state'],'VALIDATED')
                        self.assertTrue((await client.call_tool(CONFIRM,{'verb':'confirm_review','id':'d','revision':2,'review_id':review['review_id']})).isError)
                async with stdio_client(self.params(edits=True,confirm=True)) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        status=await call(client,READ,{'verb':'status','id':'d'})
                        self.assertEqual(status['configuration_state'],'VALIDATED')
                        self.assertEqual(status['review']['review_id'],review['review_id'])
                        await call(client,EDIT,{'verb':'save','id':'d','request':'rev3','expected_revision':2,'payload':PAYLOAD|{'name':'changed'}})
                        self.assertTrue((await client.call_tool(CONFIRM,{'verb':'confirm_review','id':'d','revision':2,'review_id':review['review_id']})).isError)
                        review3=await call(client,EDIT,{'verb':'prepare_review','id':'d','expected_revision':3})
                        confirm={'verb':'confirm_review','id':'d','revision':3,'review_id':review3['review_id']}
                        saved=await call(client,CONFIRM,confirm)
                        self.assertEqual(saved,await call(client,CONFIRM,confirm));self.assertEqual(saved['state'],'SAVED')
                        status=await call(client,READ,{'verb':'status','id':'d'})
                        self.assertEqual(status['configuration_state'],'SAVED');self.assertEqual(status['execution_status'],'NOT_CONNECTED')
                        self.assertTrue((await client.call_tool(EDIT,{'verb':'start','id':'d'})).isError)
                        dup=await call(client,EDIT,{'verb':'duplicate','source':'d','target':'copy','request':'duplicate','source_revision':3})
                        self.assertEqual(dup['state'],'DRAFT')
                        preview=await call(client,EDIT,{'verb':'prepare_delete','id':'copy','expected_revision':1})
                        self.assertTrue((await client.call_tool(CONFIRM,{'verb':'delete','id':'copy','expected_revision':1,'request':'remove','confirmation':'wrong'})).isError)
                        deleted=await call(client,CONFIRM,{'verb':'delete','id':'copy','expected_revision':1,'request':'remove','confirmation':preview['confirmation']})
                        self.assertEqual(deleted['state'],'REMOVED')
                        self.assertEqual((await call(client,READ,{'verb':'get','id':'copy','revision':1}))['state'],'DRAFT')
        anyio.run(verify)

    def test_direct_read_only_cannot_create_migrate_or_write(self):
        before=self.path.read_bytes()
        read=DraftStore(self.path,**SCOPE,read_only=True)
        with self.assertRaises(DraftError): read.save('a',request='x',expected_revision=0,payload={})
        self.assertEqual(before,self.path.read_bytes())
        absent=self.path.with_name('absent.db')
        with self.assertRaises(DraftError): DraftStore(absent,**SCOPE,read_only=True)
        self.assertFalse(absent.exists())

    def test_scoped_historical_reports_no_scheduler_or_database_mutation(self):
        from simmer_master.strategy_scheduler import OfflineScheduler,Schedule,ScheduleError,SyntheticFrame
        from simmer_master.multiprovider.fixture_accounting import FixtureAccounting,HistoricalFill
        from simmer_master.multiprovider.core import Environment,Profile
        from simmer_master.multiprovider.ledger import Account
        from simmer_master.strategy_management_stdio import REPORT,management_server
        scope=SCOPE|{'provider':'local','environment':'FIXTURE'}
        drafts=DraftStore(self.path,**scope)
        sched_path=self.path.with_name('sched.db'); hist_path=self.path.with_name('hist.db')
        sched=OfflineScheduler(sched_path,owner='owner',account='acct')
        sched.configure(Schedule('a',1,'m','a'*64,1000,1300,100,25))
        sched.set_enabled(True);sched.select('a',1);sched.grant('g',strategy='a',revision=1,expires_ms=1250)
        self.assertEqual(sched.admit(strategy='a',revision=1,grant_id='g',at_ms=1001,frame=SyntheticFrame('m',1001,'sample'))['status'],'ADMITTED_SYNTHETIC')
        hist=FixtureAccounting(hist_path);hist_path.chmod(0o600)
        account=Account(Profile('local',Environment.FIXTURE),'acct','p','TEST')
        hist.initialize_history(account,{'a':100})
        hist.record_history(account,(HistoricalFill('f','g','a','m','o','s',1,'BUY',1,1,42,1,10),))
        before=[p.read_bytes() for p in (self.path,sched_path,hist_path)]
        ro=OfflineScheduler(sched_path,owner='owner',account='acct',read_only=True)
        with self.assertRaises(ScheduleError): ro.set_enabled(False)
        with self.assertRaises(ValueError): management_server(drafts,scheduler=sched)
        with self.assertRaises(ValueError): management_server(DraftStore(self.path,**(scope|{'provider':'other'})),scheduler=ro)
        # The report-only process never takes a scheduler lease or writes marks.
        params=self.params()
        params.args[params.args.index('--provider')+1]='local'; params.args[params.args.index('--environment')+1]='FIXTURE'
        params.args+=['--scheduler-db',str(sched_path),'--fixture-accounting-db',str(hist_path),'--fixture-portfolio','p','--fixture-currency','TEST']
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        tools={t.name:t for t in (await client.list_tools()).tools}
                        self.assertEqual(set(tools),{CATALOG,READ,REPORT});self.assertTrue(tools[REPORT].annotations.readOnlyHint)
                        a=await client.call_tool(REPORT,{'verb':'scheduler_report','strategy':'a','revision':1,'after_ms':None,'through_ms':None,'limit':1})
                        self.assertFalse(a.isError,a.content);self.assertEqual(a.structuredContent['data']['items'][0]['sample'],'sample')
                        self.assertFalse(a.structuredContent['executable']);self.assertNotIn('grant_id',a.structuredContent['data']['items'][0])
                        b=await client.call_tool(REPORT,{'verb':'accounting_strategy','strategy':'a'})
                        self.assertFalse(b.isError,b.content);self.assertEqual(b.structuredContent['data']['report']['cash'],57)
                        self.assertTrue((await client.call_tool(REPORT,{'verb':'accounting_aggregate','account':'other'})).isError)
                        self.assertTrue((await client.call_tool(REPORT,{'verb':'activate','strategy':'a'})).isError)
        anyio.run(verify)
        self.assertEqual(before,[p.read_bytes() for p in (self.path,sched_path,hist_path)])
        self.assertEqual(sched.admit(strategy='a',revision=1,grant_id='g',at_ms=1101,frame=SyntheticFrame('m',1101,'next'))['status'],'ADMITTED_SYNTHETIC')

    def test_explicit_credential_keys_denied_and_never_echoed(self):
        self.store.save('legacy',request='legacy',expected_revision=0,payload={'api_key':'SYNTHETIC-NOT-A-SECRET'})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(self.params(edits=True)) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        for tool,args in [(EDIT,{'verb':'save','id':'new','request':'new','expected_revision':0,'payload':{'nested':{'private_key':'SYNTHETIC-NOT-A-SECRET'}}}),
                                          (READ,{'verb':'get','id':'legacy','revision':None}),
                                          (EDIT,{'verb':'duplicate','source':'legacy','target':'copy','request':'copy','source_revision':1})]:
                            result=await client.call_tool(tool,args)
                            self.assertTrue(result.isError);self.assertNotIn('SYNTHETIC-NOT-A-SECRET',str(result))
        anyio.run(verify)
        for name in ('new','copy'):
            with self.assertRaises(DraftError): self.store.get(name)
