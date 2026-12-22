"""M1 local draft MCP only; no provider, scheduler activation or execution."""
import os
import sys
import tempfile
from time import time
import unittest
from pathlib import Path

import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.strategy_drafts import DraftError,DraftStore
from simmer_master.strategy_management_stdio import CATALOG,READ,EDIT,CONFIRM
from simmer_master.draft_access import DraftAccessAdmin,DraftAccessGuard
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
        self.admin=DraftAccessAdmin(self.store)
        self.admin.issue(client="client",grant="grant",permissions=("read","edit","confirm"),expires=int(time())+3600)

    def params(self,*,edits=False,confirm=False,account='acct'):
        args=['-m','simmer_master.multiprovider.stdio','--without-simmer','--strategy-management','--database',str(self.path),
              '--subject','owner','--provider','fixture','--environment','fixture','--account',account]
        if edits: args+=['--allow-draft-edits','--client-id','client','--grant-id','grant']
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
                        self.assertTrue(all(t.annotations.read_only_hint for t in tools.values()))
                        self.assertTrue(all(t.name.startswith('sm_') and t.output_schema for t in tools.values()))
                        cat=await client.call_tool(CATALOG,{})
                        c=cat.structured_content['data']; self.assertEqual({f['name'] for f in c['fields']},set(REPLAY_FIELD_NAMES))
                        self.assertEqual(c['provider_capabilities'],'NOT_QUERIED');self.assertFalse(c['executable'])
                        r=await client.call_tool(READ,{'verb':'get','id':'draft','revision':None})
                        self.assertEqual(r.structured_content['data']['revision'],1)
                        self.assertFalse(r.structured_content['executable'])
                        self.assertTrue((await client.call_tool(EDIT,{'verb':'save','id':'draft','request':'x','expected_revision':1,'payload':{}})).is_error)
                        self.assertTrue((await client.call_tool(READ,{'verb':'get','id':'draft','revision':None,'account':'other'})).is_error)
                        self.assertTrue((await client.call_tool(READ,{'verb':'activate','id':'draft'})).is_error)
                async with stdio_client(self.params(account='other')) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        self.assertTrue((await client.call_tool(READ,{'verb':'get','id':'draft','revision':None})).is_error)
        anyio.run(verify)
        self.assertEqual(before,self.path.read_bytes())

    def test_native_resume_cas_summary_and_explicit_confirmation(self):
        async def call(client,tool,args):
            r=await client.call_tool(tool,args);self.assertFalse(r.is_error,r.content)
            self.assertFalse(r.structured_content['executable']);return r.structured_content['data']
        async def verify():
            with anyio.fail_after(20):
                async with stdio_client(self.params(edits=True)) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        self.assertNotIn(CONFIRM,{t.name for t in (await client.list_tools()).tools})
                        a={'verb':'save','id':'d','request':'new','expected_revision':0,'payload':{}}
                        self.assertEqual(await call(client,EDIT,a),await call(client,EDIT,a))
                        guide=await call(client,READ,{'verb':'guide','id':'d'})
                        self.assertEqual(guide['validation'],'INCOMPLETE_OR_UNSUPPORTED');self.assertIn('spec',guide['missing_top_level_fields']);self.assertFalse(guide['activation_allowed'])
                        invalid=await client.call_tool(EDIT,{'verb':'prepare_review','id':'d','expected_revision':1})
                        self.assertTrue(invalid.is_error)
                        rev=await call(client,EDIT,{'verb':'save','id':'d','request':'edit','expected_revision':1,'payload':PAYLOAD})
                        self.assertEqual(rev['revision'],2)
                        review=await call(client,EDIT,{'verb':'prepare_review','id':'d','expected_revision':2})
                        self.assertEqual(review['state'],'VALIDATED')
                        self.assertTrue((await client.call_tool(CONFIRM,{'verb':'confirm_review','id':'d','revision':2,'review_id':review['review_id']})).is_error)
                async with stdio_client(self.params(edits=True,confirm=True)) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        status=await call(client,READ,{'verb':'status','id':'d'})
                        self.assertEqual(status['configuration_state'],'VALIDATED')
                        self.assertEqual(status['review']['review_id'],review['review_id'])
                        await call(client,EDIT,{'verb':'save','id':'d','request':'rev3','expected_revision':2,'payload':PAYLOAD|{'name':'changed'}})
                        self.assertTrue((await client.call_tool(CONFIRM,{'verb':'confirm_review','id':'d','revision':2,'review_id':review['review_id']})).is_error)
                        review3=await call(client,EDIT,{'verb':'prepare_review','id':'d','expected_revision':3})
                        event_before=await call(client,READ,{'verb':'events','after':0,'limit':100}); last=event_before['items'][-1]; self.assertEqual(last['kind'],'REVIEW_VALIDATED'); self.assertEqual(last['revision'],3)
                        confirm={'verb':'confirm_review','id':'d','revision':3,'review_id':review3['review_id']}
                        saved=await call(client,CONFIRM,confirm)
                        self.assertEqual(saved,await call(client,CONFIRM,confirm));self.assertEqual(saved['state'],'SAVED')
                        event_after=await call(client,READ,{'verb':'events','after':last['seq'],'limit':100}); self.assertEqual([(x['kind'],x['revision']) for x in event_after['items']],[('CONFIGURATION_SAVED',3)]);self.assertEqual(event_after['delivery'],'LOCAL_POLL_ONLY');self.assertEqual(event_after['next_poll_after'],event_after['items'][0]['seq'])
                        repeated=await call(client,EDIT,{'verb':'prepare_review','id':'d','expected_revision':3});self.assertEqual(repeated['state'],'SAVED');self.assertEqual(repeated['review_id'],saved['review_id'])
                        status=await call(client,READ,{'verb':'status','id':'d'})
                        self.assertEqual(status['configuration_state'],'SAVED');self.assertEqual(status['execution_status'],'NOT_CONNECTED')
                        guide=await call(client,READ,{'verb':'guide','id':'d'})
                        self.assertEqual(guide['validation'],'VALID_LOCAL_REPLAY_RECIPE'); self.assertEqual(guide['readiness'],'NOT_OPERATIONALLY_QUALIFIED');self.assertNotIn('prepare_review',guide['available_local_steps'])
                        audit=await call(client,READ,{'verb':'audit','id':'d','after':0,'limit':2})
                        self.assertEqual([x['revision'] for x in audit['items']],[1,2]);self.assertEqual(audit['next_after'],2)
                        tail=await call(client,READ,{'verb':'audit','id':'d','after':2,'limit':2});self.assertEqual(tail['items'][0]['review_state'],'SAVED');self.assertIsNone(tail['items'][0]['review_receipt_timestamp']);self.assertEqual(tail['delivery'],'LOCAL_POLL_ONLY')
                        self.assertTrue((await client.call_tool(EDIT,{'verb':'start','id':'d'})).is_error)
                        dup=await call(client,EDIT,{'verb':'duplicate','source':'d','target':'copy','request':'duplicate','source_revision':3})
                        self.assertEqual(dup['state'],'DRAFT')
                        preview=await call(client,EDIT,{'verb':'prepare_delete','id':'copy','expected_revision':1})
                        self.assertTrue((await client.call_tool(CONFIRM,{'verb':'delete','id':'copy','expected_revision':1,'request':'remove','confirmation':'wrong'})).is_error)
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
        with self.assertRaises(ValueError): management_server(DraftStore(self.path,**scope,read_only=True),scheduler=sched)
        with self.assertRaises(ValueError): management_server(DraftStore(self.path,**(scope|{'provider':'other'}),read_only=True),scheduler=ro)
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
                        self.assertEqual(set(tools),{CATALOG,READ,REPORT});self.assertTrue(tools[REPORT].annotations.read_only_hint)
                        a=await client.call_tool(REPORT,{'verb':'scheduler_report','strategy':'a','revision':1,'after_ms':None,'through_ms':None,'limit':1})
                        self.assertFalse(a.is_error,a.content);self.assertEqual(a.structured_content['data']['items'][0]['sample'],'sample')
                        self.assertFalse(a.structured_content['executable']);self.assertNotIn('grant_id',a.structured_content['data']['items'][0])
                        state=await client.call_tool(REPORT,{'verb':'scheduler_status','strategy':'a','revision':1});self.assertFalse(state.is_error);state=state.structured_content['data'];self.assertTrue(state['fixture_lease_present']);self.assertEqual(state['runtime_liveness'],'NOT_VERIFIED');self.assertEqual(state['grant_current_validity'],'NOT_EVALUATED')
                        b=await client.call_tool(REPORT,{'verb':'accounting_strategy','strategy':'a'})
                        self.assertFalse(b.is_error,b.content);self.assertEqual(b.structured_content['data']['report']['cash'],57)
                        self.assertTrue((await client.call_tool(REPORT,{'verb':'accounting_aggregate','account':'other'})).is_error)
                        self.assertTrue((await client.call_tool(REPORT,{'verb':'activate','strategy':'a'})).is_error)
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
                            self.assertTrue(result.is_error);self.assertNotIn('SYNTHETIC-NOT-A-SECRET',str(result))
        anyio.run(verify)
        for name in ('new','copy'):
            with self.assertRaises(DraftError): self.store.get(name)

    def test_native_client_revocation_while_connected(self):
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(self.params(edits=True,confirm=True)) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        self.assertIn(EDIT,{t.name for t in (await client.list_tools()).tools})
                        ok=await client.call_tool(EDIT,{'verb':'save','id':'a','request':'new','expected_revision':0,'payload':{}})
                        self.assertFalse(ok.is_error)
                        self.assertTrue(self.admin.revoke('grant'))
                        self.assertEqual((await client.list_tools()).tools,[])
                        for tool,args in [(CATALOG,{}),(READ,{'verb':'status','id':'a'}),(EDIT,{'verb':'save','id':'a','request':'after','expected_revision':1,'payload':{}}),
                                          (CONFIRM,{'verb':'confirm_review','id':'a','revision':1,'review_id':'x'})]:
                            self.assertTrue((await client.call_tool(tool,args)).is_error)
        anyio.run(verify)
        self.assertEqual(self.store.get('a')['revision'],1)
        with self.assertRaises(DraftError):
            DraftStore(self.path,**SCOPE,read_only=True,access_guard=DraftAccessGuard('client','grant'))
        with self.assertRaises(DraftError): self.admin.issue(client='client',grant='grant',permissions=('read',),expires=int(time())+3600)

    def test_expiry_and_read_only_grant_denies_changes_no_scope_fallback(self):
        fixed=[100]
        admin=DraftAccessAdmin(self.store,clock=lambda:fixed[0]);admin.issue(client='readonly',grant='ro',permissions=('read',),expires=110)
        ro=DraftStore(self.path,**SCOPE,read_only=True,access_guard=DraftAccessGuard('readonly','ro',clock=lambda:fixed[0]))
        guarded_edit=DraftStore(self.path,**SCOPE,existing_only=True,access_guard=DraftAccessGuard('readonly','ro','edit',clock=lambda:fixed[0]))
        self.assertEqual(ro.list_drafts()['items'],[])
        with self.assertRaises(DraftError): guarded_edit.save('a',request='deny',expected_revision=0,payload={})
        for overrides in ({'account':'wrong'},{'subject':'other'}):
            with self.assertRaises(DraftError): DraftStore(self.path,**(SCOPE|overrides),read_only=True,access_guard=DraftAccessGuard('readonly','ro',clock=lambda:fixed[0]))
        with self.assertRaises(DraftError): DraftStore(self.path,**SCOPE,read_only=True,access_guard=DraftAccessGuard('another','ro',clock=lambda:fixed[0]))
        fixed[0]=110
        with self.assertRaises(DraftError): ro.list_drafts()
        fixed[0]=105
        with self.assertRaises(DraftError): ro.list_drafts()
        self.assertTrue(admin.revoke('ro')); self.assertTrue(admin.audit()[-1]['revoked'])

    def test_edit_and_revocation_serialize_atomically_and_audit_persists(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        guard=DraftAccessGuard('client','grant','edit')
        writer=DraftStore(self.path,**SCOPE,existing_only=True,access_guard=guard)
        barrier=Barrier(2)
        def edit():
            barrier.wait(timeout=3)
            try: writer.save('race',request='first',expected_revision=0,payload={}); return True
            except DraftError: return False
        def revoke():
            barrier.wait(timeout=3); return self.admin.revoke('grant')
        with ThreadPoolExecutor(2) as pool:
            a=pool.submit(edit);b=pool.submit(revoke); admitted=a.result(timeout=5);self.assertTrue(b.result(timeout=5))
        if admitted: self.assertEqual(self.store.get('race')['revision'],1)
        else:
            with self.assertRaises(DraftError): self.store.get('race')
        with self.assertRaises(DraftError): writer.save('race',request='second',expected_revision=int(admitted),payload={})
        restored=DraftAccessAdmin(DraftStore(self.path,**SCOPE))
        row=restored.audit()[0];self.assertTrue(row['revoked']);self.assertIsNotNone(row['revoked_at'])
        with self.assertRaises(DraftError): DraftStore(self.path,**SCOPE,read_only=True,access_guard=DraftAccessGuard('client','grant'))
        with self.assertRaises(DraftError): DraftAccessAdmin(writer)

    def test_native_backtest_frozen_saved_recipe_synthetic_trace_only(self):
        import json
        from simmer_master.strategy_drafts import validate_r1_wizard
        from simmer_master.strategy_management_stdio import BACKTEST,management_server
        scope=SCOPE|{'provider':'local','environment':'FIXTURE'}
        draft=DraftStore(self.path,**scope,validate_for_review=validate_r1_wizard)
        draft.save('r',request='r1',expected_revision=0,payload=PAYLOAD)
        review=draft.prepare_review('r',expected_revision=1);draft.confirm_review('r',revision=1,review_id=review['review_id'])
        raw={'version':1,'source':'synthetic','quotes':[[1,'m',39,40,10,10],[2,'m',40,42,10,10],[3,'m',50,51,10,10]],'signals':[],'starting_cash_micros':1000,'fee_bps':100}
        tape=self.path.with_name('tape.json');tape.write_text(json.dumps(raw));tape.chmod(0o600)
        params=self.params();params.args[params.args.index('--provider')+1]='local';params.args[params.args.index('--environment')+1]='FIXTURE';params.args+=['--synthetic-tape',str(tape)]
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        self.assertIn(BACKTEST,{t.name for t in (await client.list_tools()).tools})
                        args={'verb':'replay','id':'r','revision':1,'end_epoch_s':4,'slippage_bps':0,'page_size':1}
                        res=await client.call_tool(BACKTEST,args);self.assertFalse(res.is_error,res.content)
                        p=res.structured_content['data']; self.assertEqual((p['gross_pnl_micros'],p['net_pnl_micros'],p['fee_micros']),(8,7,1))
                        self.assertFalse(p['executable']);self.assertEqual(p['trace_total'],3);self.assertNotIn('signal_index',p['trace'][0]);self.assertNotIn('signals',p)
                        second=await client.call_tool(BACKTEST,args|{'cursor':p['next_cursor']});self.assertFalse(second.is_error);q=second.structured_content['data'];self.assertEqual(q['trace_offset'],1);self.assertEqual(q['report_sha256'],p['report_sha256'])
                        draft.save('r',request='r2',expected_revision=1,payload=PAYLOAD)
                        self.assertTrue((await client.call_tool(BACKTEST,args)).is_error)
        anyio.run(verify)
        invalid=json.dumps(raw|{'source':'historical_import'}).encode()
        ro=DraftStore(self.path,**scope,read_only=True)
        with self.assertRaises(ValueError): management_server(ro,synthetic_tape=invalid)
        with self.assertRaises(ValueError): management_server(ro,synthetic_tape=json.dumps(raw|{'signals':[[1,'m','buy',1,2]]}).encode())

    def test_legacy_unqualified_review_denied_before_confirmation_write(self):
        legacy=DraftStore(self.path,**SCOPE,validate_for_review=lambda _: {'api_key':'SYNTHETIC-NOT-A-SECRET'})
        legacy.save('bad',request='bad',expected_revision=0,payload=PAYLOAD)
        review=legacy.prepare_review('bad',expected_revision=1)
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(self.params(edits=True,confirm=True)) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        res=await client.call_tool(CONFIRM,{'verb':'confirm_review','id':'bad','revision':1,'review_id':review['review_id']})
                        self.assertTrue(res.is_error);self.assertNotIn('SYNTHETIC-NOT-A-SECRET',str(res))
        anyio.run(verify)
        self.assertEqual(self.store.review_status('bad')['configuration_state'],'VALIDATED')

    def test_universal_bootstrap_default_providerless_stays_empty(self):
        import subprocess
        async def verify():
            with anyio.fail_after(10):
                default=StdioServerParameters(command=sys.executable,args=['-m','simmer_master.multiprovider.stdio','--without-simmer'],env={'PYTHONPATH':os.pathsep.join(map(str,sys.path))})
                async with stdio_client(default) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize();self.assertEqual((await client.list_tools()).tools,[])
        anyio.run(verify)
        denied=subprocess.run([sys.executable,'-m','simmer_master.multiprovider.stdio','--strategy-management'],env=dict(os.environ,PYTHONPATH=os.pathsep.join(map(str,sys.path))),capture_output=True,timeout=10)
        self.assertNotEqual(denied.returncode,0)
        self.assertIn(b'explicit providerless bootstrap',denied.stderr)

    def test_legacy_frozen_recipe_mismatch_denies_backtest_and_guide_confirmation(self):
        import json
        from simmer_master.strategy_drafts import validate_r1_wizard
        from simmer_master.strategy_management_stdio import BACKTEST
        scope=SCOPE|{'provider':'local','environment':'FIXTURE'}
        def alter(payload):
            summary=validate_r1_wizard(payload)
            summary['configuration']['branches'][0]['quantity']=3
            return summary
        draft=DraftStore(self.path,**scope,validate_for_review=alter)
        for name in ('saved','pending'):
            draft.save(name,request=name,expected_revision=0,payload=PAYLOAD)
            review=draft.prepare_review(name,expected_revision=1)
            if name=='saved': draft.confirm_review(name,revision=1,review_id=review['review_id'])
        # Independent scope needs its own explicitly issued local client grant.
        DraftAccessAdmin(draft).issue(client='client',grant='grant',permissions=('read','edit','confirm'),expires=int(time())+3600)
        raw={'version':1,'source':'synthetic','quotes':[[1,'m',39,40,10,10],[2,'m',40,42,10,10],[3,'m',50,51,10,10]],'signals':[],'starting_cash_micros':1000,'fee_bps':100}
        tape=self.path.with_name('bad-tape.json');tape.write_text(json.dumps(raw));tape.chmod(0o600)
        params=self.params(edits=True,confirm=True);params.args[params.args.index('--provider')+1]='local';params.args[params.args.index('--environment')+1]='FIXTURE';params.args+=['--synthetic-tape',str(tape)]
        before=self.path.read_bytes()
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        res=await client.call_tool(BACKTEST,{'verb':'replay','id':'saved','revision':1,'end_epoch_s':4,'slippage_bps':0})
                        self.assertTrue(res.is_error)
                        guide=await client.call_tool(READ,{'verb':'guide','id':'pending'})
                        self.assertFalse(guide.is_error);g=guide.structured_content['data']
                        self.assertEqual(g['review_qualification'],'REVIEW_MISMATCH');self.assertIn('save_new_revision_to_revalidate',g['available_local_steps']);self.assertNotIn('confirm_exact_configuration',g['available_local_steps'])
        anyio.run(verify)
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(draft.review_status('saved')['configuration_state'],'SAVED')
        self.assertEqual(draft.review_status('pending')['configuration_state'],'VALIDATED')

    def test_native_synthetic_comparison_exact_two_drafts_without_action(self):
        import json
        from copy import deepcopy
        from simmer_master.strategy_drafts import validate_r1_wizard
        from simmer_master.strategy_management_stdio import BACKTEST
        scope=SCOPE|{'provider':'local','environment':'FIXTURE'}
        draft=DraftStore(self.path,**scope,validate_for_review=validate_r1_wizard)
        changed=deepcopy(PAYLOAD);changed['spec']['branches'][0]['quantity']=2
        for name,p in [('a',PAYLOAD),('b',changed)]:
            draft.save(name,request=name,expected_revision=0,payload=p)
            review=draft.prepare_review(name,expected_revision=1);draft.confirm_review(name,revision=1,review_id=review['review_id'])
        raw={'version':1,'source':'synthetic','quotes':[[1,'m',39,40,10,10],[2,'m',40,42,10,10],[3,'m',50,51,10,10]],'signals':[],'starting_cash_micros':1000,'fee_bps':100}
        tape=self.path.with_name('compare.json');tape.write_text(json.dumps(raw));tape.chmod(0o600)
        params=self.params();params.args[params.args.index('--provider')+1]='local';params.args[params.args.index('--environment')+1]='FIXTURE';params.args+=['--synthetic-tape',str(tape)]
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        args={'verb':'compare','left_id':'a','left_revision':1,'right_id':'b','right_revision':1,'end_epoch_s':4,'slippage_bps':0}
                        before=self.path.read_bytes()
                        res=await client.call_tool(BACKTEST,args);self.assertFalse(res.is_error,res.content);r=res.structured_content['data']
                        self.assertEqual(r['left']['gross_pnl_micros'],8);self.assertEqual(r['right']['gross_pnl_micros'],16)
                        ready=await client.call_tool(READ,{'verb':'guide','id':'a'});self.assertEqual(ready.structured_content['data']['local_replay_readiness'],'READY_FOR_HISTORICAL_SYNTHETIC_REPLAY');self.assertEqual(ready.structured_content['data']['readiness'],'NOT_OPERATIONALLY_QUALIFIED')
                        self.assertEqual(r['right_minus_left']['gross_pnl_micros'],8);self.assertFalse(r['executable']);self.assertIn('INDEPENDENT_COUNTERFACTUALS_NOT_ADDITIVE',r['limitations'])
                        self.assertEqual(before,self.path.read_bytes())
                        notices=await client.call_tool(READ,{'verb':'notices','id':'a'});self.assertFalse(notices.is_error);self.assertIn('SAVED_CONFIGURATION_NOT_ACTIVE',notices.structured_content['data']['codes']);self.assertEqual(notices.structured_content['data']['delivery'],'LOCAL_POLL_ONLY')
                        self.assertTrue((await client.call_tool(BACKTEST,args|{'right_id':'a'})).is_error)
                        draft.save('b',request='b2',expected_revision=1,payload=changed)
                        self.assertTrue((await client.call_tool(BACKTEST,args)).is_error)
        anyio.run(verify)

    def test_native_m1_d1_reference_discovery_pagination_and_provenance(self):
        import json
        from simmer_master.strategy_management_stdio import DISCOVERY
        scope=SCOPE|{'provider':'local','environment':'FIXTURE'}
        DraftStore(self.path,**scope)
        a='0x'+'a'*64;b='0x'+'b'*64
        def response(path,query,data): return {'path':path,'query':query,'status':200,'data':data}
        raw={'source':'synthetic','reference_environment':'TORONTO','responses':[
            response('/sports',[],[{'sportId':5,'label':'Soccer'},{'sportId':6,'label':'Basketball'}]),
            response('/leagues/active',[['sportId','5']],[{'leagueId':8,'sportId':5,'label':'League'}]),
            response('/fixture/active',[['leagueId','8']],[{'eventId':'L8','leagueId':8,'participantOneName':'Home','status':1}]),
            response('/markets/active',[['leagueId','8'],['pageSize','1']],{'markets':[{'marketHash':a,'leagueId':8}], 'nextKey':'next'}),
            response('/markets/active',[['leagueId','8'],['paginationKey','next'],['pageSize','1']],{'markets':[{'marketHash':b,'leagueId':8}]})]}
        path=self.path.with_name('d1-reference.json');path.write_text(json.dumps(raw));path.chmod(0o600)
        params=self.params();params.args[params.args.index('--provider')+1]='local';params.args[params.args.index('--environment')+1]='FIXTURE';params.args+=['--d1-fixture-reference',str(path)]
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        self.assertIn(DISCOVERY,{t.name for t in (await client.list_tools()).tools})
                        cat=await client.call_tool(CATALOG,{});self.assertTrue(cat.structured_content['data']['synthetic_reference_discovery_available']);self.assertEqual(cat.structured_content['data']['provider_capabilities'],'NOT_QUERIED')
                        async def get(verb,request):
                            result=await client.call_tool(DISCOVERY,{'verb':verb,'request':request});self.assertFalse(result.is_error,result.content)
                            self.assertEqual(result.structured_content['source'],'D1_SYNTHETIC_REFERENCE');out=result.structured_content['data'];self.assertEqual(out['provider_availability'],'NOT_PROBED');self.assertEqual(out['live_freshness'],'NOT_VERIFIED');self.assertFalse(out['executable']);return out['catalog']
                        x=await get('context',{'kind':'sports','filters':{},'maxRows':1})
                        self.assertEqual(x['rows'][0]['sportId'],5);self.assertIsNotNone(x['nextCursor'])
                        y=await get('context',{'cursor':x['nextCursor']});self.assertEqual(y['rows'][0]['sportId'],6);self.assertTrue(y['complete'])
                        self.assertEqual((await get('context',{'kind':'leagues','filters':{'sportId':5}}))['rows'][0]['leagueId'],8)
                        self.assertEqual((await get('context',{'kind':'events','filters':{'leagueId':8}}))['rows'][0]['eventId'],'L8')
                        first=await get('markets',{'filters':{'leagueId':8,'pageSize':1},'maxPages':1})
                        self.assertEqual(first['markets'][0]['marketHash'],a);self.assertIsNotNone(first['nextCursor'])
                        second=await get('markets',{'cursor':first['nextCursor']});self.assertEqual(second['markets'][0]['marketHash'],b)
                        unknown=await get('context',{'kind':'leagues','filters':{'sportId':99}});self.assertFalse(unknown['complete']);self.assertEqual(unknown['dataMode'],'NO_DATA')
                        denied=await client.call_tool(DISCOVERY,{'verb':'context','request':{'kind':'sports','filters':{'account':'other'}}});self.assertTrue(denied.is_error)
        anyio.run(verify)

    def test_event_atomicity_with_missing_event_table_and_legacy_no_inference(self):
        import sqlite3
        self.store.save('legacy',request='legacy',expected_revision=0,payload={})
        self.assertEqual(self.store.events_page()['items'],[])
        writer=DraftStore(self.path,**SCOPE,existing_only=True,access_guard=DraftAccessGuard('client','grant','edit'))
        with sqlite3.connect(self.path) as db: db.execute('DROP TABLE m1_draft_event_v1')
        before=self.path.read_bytes()
        with self.assertRaises(DraftError): writer.save('legacy',request='no-event',expected_revision=1,payload={})
        self.assertEqual(self.store.get('legacy')['revision'],1);self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(self.store.events_page()['coverage'],'M1_GUARDED_EVENTS_NOT_INITIALIZED')
        DraftAccessAdmin(self.store)
        writer.save('legacy',request='new-event',expected_revision=1,payload={})
        page=self.store.events_page();self.assertEqual([(x['seq'],x['revision'],x['kind']) for x in page['items']],[(1,2,'DRAFT_UPDATED')])
