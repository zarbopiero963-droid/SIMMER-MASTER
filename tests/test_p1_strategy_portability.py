"""Private P1 inactive draft copy and exact source/target authority."""
import copy
import os
import sys
import sqlite3
import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from simmer_master.draft_access import DraftAccessAdmin, DraftAccessGuard
from simmer_master.strategy_drafts import DraftError, DraftStore, _encode
from simmer_master.strategy_management_stdio import _m1_validator,PORTABILITY_PREVIEW,PORTABILITY_COPY,CATALOG,READ
from simmer_master.strategy_portability import DraftPortability, _PROFILES

BASE = dict(subject='owner', provider='sx_bet', environment='TORONTO', account='TorontoAccount')
TARGET = dict(subject='owner', provider='sx_bet', environment='LIVE', account='UnconfiguredLiveAccount')
PAYLOAD = {'schema_version': 1, 'configuration_kind': 'R1_REPLAY_V1', 'name': 'PRIVATE_SOURCE_NAME',
           'spec': {'version': 1, 'market': 'private-source-market',
                    'branches': [{'id': 'private-branch', 'condition': {'version': 1, 'condition': {
                        'op': 'LT', 'field': 'ask_micros', 'value': '42'}}, 'action': 'buy',
                        'quantity': 1, 'expires_after_s': 10, 'else': {'action':'sell','quantity':3,'expires_after_s':20}}]},
           'wizard': {'step': 'summary', 'selections': {'notes':'PRIVATE_SOURCE_NOTES'}, 'decisions': [], 'pending': []}}


class P1PortabilityTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'drafts.db'
        self.now=100
        self.source=DraftStore(self.path,**BASE)
        self.target=DraftStore(self.path,**TARGET,validate_for_review=_m1_validator)
        self.source_admin=DraftAccessAdmin(self.source,clock=lambda:self.now)
        self.target_admin=DraftAccessAdmin(self.target,clock=lambda:self.now)
        self.source_admin.issue(client='client',grant='source-read',permissions=('read',),expires=200)
        self.target_admin.issue(client='client',grant='target-edit',permissions=('read','edit'),expires=200)
        self.source.save('original',request='create',expected_revision=0,payload=PAYLOAD)
        self.service=self.make_service()

    def make_service(self,base=BASE,target=TARGET,source_grant='source-read',target_grant='target-edit',client='client'):
        source=DraftStore(self.path,**base,read_only=True,existing_only=True,
                          access_guard=DraftAccessGuard(client,source_grant,clock=lambda:self.now))
        dest=DraftStore(self.path,**target,existing_only=True,
                        access_guard=DraftAccessGuard(client,target_grant,'edit',clock=lambda:self.now))
        return DraftPortability(source,dest)

    def plan(self,target='copy'):
        return self.service.preview('original',source_revision=1,target_id=target)

    def save(self,plan=None,request='copy-request'):
        p=plan or self.plan()
        return self.service.copy('original',source_revision=1,target_id=p['target_id'],request=request,preview_sha256=p['preview_sha256'])

    def test_preview_read_only_and_incomplete_inactive_copy(self):
        before=self.path.read_bytes()
        p=self.plan()
        self.assertEqual(self.path.read_bytes(),before)
        self.assertEqual(p,self.plan())
        self.assertEqual(p['compatibility'],'NOT_VERIFIED')
        self.assertFalse(p['executable']);self.assertEqual(p['source_market'],'private-source-market')
        result=self.save(p)
        self.assertEqual(result['state'],'DRAFT');self.assertFalse(result['executable'])
        text=str(result)
        for value in ('PRIVATE_SOURCE_NAME','private-source-market','private-branch','PRIVATE_SOURCE_NOTES','quantity','TorontoAccount','source-read','target-edit'):
            self.assertNotIn(value,text)
        self.assertEqual(result['payload']['spec']['branches'][0]['condition'],PAYLOAD['spec']['branches'][0]['condition'])
        self.assertNotIn('market',result['payload']['spec'])
        with self.assertRaises(DraftError):self.target.prepare_review('copy',expected_revision=1)
        self.assertEqual(self.source.get('original')['payload'],PAYLOAD)
        self.assertEqual(len(self.target.events_page()['items']),1)

    def test_stale_preview_and_target_conflict(self):
        p=self.plan()
        self.source.save('original',request='changed',expected_revision=1,payload=PAYLOAD|{'name':'new'})
        with self.assertRaises(DraftError):self.save(p)
        with self.assertRaises(DraftError):self.target.get('copy')
        p=self.service.preview('original',source_revision=2,target_id='copy')
        self.target.save('copy',request='other',expected_revision=0,payload={})
        with self.assertRaises(DraftError):self.service.copy('original',source_revision=2,target_id='copy',request='new',preview_sha256=p['preview_sha256'])
        self.assertEqual(self.target.get('copy')['payload'],{})

    def test_invalid_confirmation_and_idempotent_replay(self):
        p=self.plan()
        with self.assertRaises(DraftError):self.service.copy('original',source_revision=1,target_id='copy',request='x',preview_sha256='0'*64)
        r=self.save(p);self.assertEqual(r,self.save(p))
        self.target.save('copy',request='edit',expected_revision=1,payload={})
        self.assertEqual(r,self.save(p))
        self.assertEqual(self.target.get('copy')['revision'],2)
        with self.assertRaises(DraftError):self.service.copy('original',source_revision=1,target_id='copy2',request='copy-request',preview_sha256=p['preview_sha256'])

    def test_no_replay_after_source_or_target_revoked(self):
        p=self.plan();self.save(p)
        self.source_admin.revoke('source-read')
        with self.assertRaises(DraftError):self.save(p)

    def test_target_revocation_before_write(self):
        p=self.plan();self.target_admin.revoke('target-edit')
        with self.assertRaises(DraftError):self.save(p)
        with self.assertRaises(DraftError):self.target.get('copy')

    def test_source_expiry_before_write(self):
        p=self.plan();self.now=200
        with self.assertRaises(DraftError):self.save(p)
        with self.assertRaises(DraftError):self.target.get('copy')

    def test_distinct_owner_and_same_profile_denied(self):
        for scope in (TARGET|{'subject':'other'},BASE|{'account':'other'}):
            other=DraftStore(self.path,**scope);admin=DraftAccessAdmin(other,clock=lambda:self.now)
            admin.issue(client='client',grant='other-edit',permissions=('read','edit'),expires=200)
            with self.assertRaises(DraftError):self.make_service(target=scope,target_grant='other-edit')

    def test_a_draft_of_the_removed_provider_is_copied_out_never_into(self):
        old=TARGET|{'provider':'simmer','environment':'SIM','account':'old'}
        store=DraftStore(self.path,**old);admin=DraftAccessAdmin(store,clock=lambda:self.now)
        admin.issue(client='client',grant='old-edit',permissions=('read','edit'),expires=200)
        with self.assertRaises(DraftError):self.make_service(target=old,target_grant='old-edit')
        store._retired=False  # as when the previous version saved it
        store.save('previous',request='create',expected_revision=0,payload=PAYLOAD)
        store=DraftStore(self.path,**old)
        service=self.make_service(base=old,source_grant='old-edit')
        p=service.preview('previous',source_revision=1,target_id='kept')
        copied=service.copy('previous',source_revision=1,target_id='kept',request='request',preview_sha256=p['preview_sha256'])
        self.assertEqual(copied['state'],'DRAFT')
        self.assertEqual(store.get('previous')['payload'],PAYLOAD)

    def test_all_six_profiles_explicit(self):
        self.assertEqual(len(_PROFILES),6)
        for provider,environment in sorted(_PROFILES-{('sx_bet','TORONTO')}):
            scope=TARGET|{'provider':provider,'environment':environment,'account':'target-'+provider+environment}
            other=DraftStore(self.path,**scope);admin=DraftAccessAdmin(other,clock=lambda:self.now)
            admin.issue(client='client',grant='other-edit',permissions=('read','edit'),expires=200)
            copy_service=self.make_service(target=scope,target_grant='other-edit')
            p=copy_service.preview('original',source_revision=1,target_id='new')
            self.assertEqual((p['target']['provider'],p['target']['environment']),(provider,environment))
            self.assertFalse(copy_service.copy('original',source_revision=1,target_id='new',request='request',preview_sha256=p['preview_sha256'])['executable'])

    def test_concurrent_exact_request_and_other_request(self):
        p=self.plan()
        with ThreadPoolExecutor(max_workers=4) as pool:
            result=list(pool.map(lambda _:self.save(p),range(4)))
        self.assertEqual(result,[result[0]]*4)
        self.assertEqual(len(self.target.events_page()['items']),1)
        with self.assertRaises(DraftError):self.save(p,request='other-request')

    def test_rollback_after_insert(self):
        p=self.plan()
        with patch.object(DraftStore,'_record_local_event',side_effect=DraftError('synthetic crash')):
            with self.assertRaises(DraftError):self.save(p)
        with self.assertRaises(DraftError):self.target.get('copy')
        self.assertEqual(self.target.events_page()['items'],[])
        self.save(p)

    def test_mutated_source_and_receipt_fail_closed(self):
        plan=self.plan()
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE b1_draft_revisions SET payload=payload||' ' WHERE scope=? AND draft='original'",(self.source._scope,))
        with self.assertRaises(DraftError):self.save(plan)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE b1_draft_revisions SET payload=rtrim(payload) WHERE scope=? AND draft='original'",(self.source._scope,))
        self.save(plan)
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE b1_draft_revisions SET payload='{}' WHERE scope=? AND draft='copy'",(self.target._scope,))
        with self.assertRaises(DraftError):self.save(plan)

    def test_canonical_same_revision_mutation_invalidates_preview(self):
        plan=self.plan()
        changed=copy.deepcopy(PAYLOAD)
        changed['spec']['branches'][0]['quantity']=999
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE b1_draft_revisions SET payload=? WHERE scope=? AND draft='original'",(_encode(changed),self.source._scope))
        self.assertNotEqual(plan['source_payload_sha256'],self.plan()['source_payload_sha256'])
        self.assertNotEqual(plan['preview_sha256'],self.plan()['preview_sha256'])
        with self.assertRaises(DraftError):self.save(plan)
        with self.assertRaises(DraftError):self.target.get('copy')

    def test_valid_large_recipe_not_rejected_by_preview_wrapper(self):
        leaf={'op':'LT','field':'ask_micros','value':'42'}
        groups=[{'op':'AND','children':[copy.deepcopy(leaf) for _ in range(n)]} for n in (31,30,30,30)]
        large=copy.deepcopy(PAYLOAD)
        large['spec']['branches']=[{'id':f'r-{i}','condition':{'version':1,'condition':{'op':'AND','children':copy.deepcopy(groups)}},'action':'buy','quantity':1,'expires_after_s':10} for i in range(8)]
        _m1_validator(large)
        self.source.save('original',request='large',expected_revision=1,payload=large)
        plan=self.service.preview('original',source_revision=2,target_id='big')
        result=self.service.copy('original',source_revision=2,target_id='big',request='big-copy',preview_sha256=plan['preview_sha256'])
        self.assertEqual(len(result['payload']['spec']['branches']),8)
        self.assertFalse(result['executable'])

    def test_non_portability_request_receipt_conflict(self):
        plan=self.plan()
        self.target.save('other',request='copy-request',expected_revision=0,payload={})
        with self.assertRaises(DraftError):self.save(plan)
        with self.assertRaises(DraftError):self.target.get('copy')
        self.assertEqual(self.target.get('other')['payload'],{})

    def test_target_read_only_cannot_write(self):
        self.target_admin.issue(client='client',grant='read-only-target',permissions=('read',),expires=200)
        service=self.make_service(target_grant='read-only-target')
        plan=service.preview('original',source_revision=1,target_id='copy')
        with self.assertRaises(DraftError):service.copy('original',source_revision=1,target_id='copy',request='r',preview_sha256=plan['preview_sha256'])
        with self.assertRaises(DraftError):self.target.get('copy')

    def test_native_mcp_explicit_cross_profile_tools(self):
        args=['-m','simmer_master.multiprovider.stdio','--without-simmer','--strategy-management',
              '--database',str(self.path),'--subject',BASE['subject'],'--provider',BASE['provider'],
              '--environment',BASE['environment'],'--account',BASE['account'],
              '--client-id','client','--grant-id','wire-source',
              '--portability-target-provider',TARGET['provider'],'--portability-target-environment',TARGET['environment'],
              '--portability-target-account',TARGET['account'],'--portability-target-grant-id','wire-target']
        from time import time
        self.source_admin=DraftAccessAdmin(self.source)
        self.target_admin=DraftAccessAdmin(self.target)
        self.source_admin.issue(client='client',grant='wire-source',permissions=('read',),expires=int(time())+3600)
        self.target_admin.issue(client='client',grant='wire-target',permissions=('read','edit'),expires=int(time())+3600)
        async def verify():
            with anyio.fail_after(15):
                config=StdioServerParameters(command=sys.executable,args=args,env={'PYTHONPATH':os.pathsep.join(map(str,sys.path))})
                async with stdio_client(config) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        tools={t.name:t for t in (await client.list_tools()).tools}
                        self.assertEqual(set(tools),{CATALOG,READ,PORTABILITY_PREVIEW,PORTABILITY_COPY})
                        self.assertTrue(tools[PORTABILITY_PREVIEW].annotations.read_only_hint)
                        self.assertFalse(tools[PORTABILITY_COPY].annotations.read_only_hint)
                        self.assertFalse(tools[PORTABILITY_COPY].annotations.open_world_hint)
                        inp={'source_id':'original','source_revision':1,'target_id':'wire-copy'}
                        a=await client.call_tool(PORTABILITY_PREVIEW,{'verb':'preview',**inp})
                        self.assertFalse(a.is_error,a.content)
                        plan=a.structured_content['data'];self.assertFalse(plan['executable'])
                        self.assertTrue((await client.call_tool(PORTABILITY_PREVIEW,{'verb':'preview',**inp,'target_account':'other'})).is_error)
                        b=await client.call_tool(PORTABILITY_COPY,{'verb':'copy',**inp,'request':'wire-copy-r','preview_sha256':plan['preview_sha256']})
                        self.assertFalse(b.is_error,b.content);self.assertFalse(b.structured_content['executable'])
                        self.assertEqual(b.structured_content['data']['target_scope'],TARGET)
                        self.target_admin.revoke('wire-target')
                        self.assertEqual({t.name for t in (await client.list_tools()).tools},{CATALOG,READ})
                        self.assertTrue((await client.call_tool(PORTABILITY_COPY,{'verb':'copy',**inp,'request':'wire-copy-r','preview_sha256':plan['preview_sha256']})).is_error)
        anyio.run(verify)
        self.assertEqual(self.target.get('wire-copy')['state'],'DRAFT')

    def test_incomplete_or_secret_shaped_source_denied(self):
        bad=copy.deepcopy(PAYLOAD);bad['wizard']['selections']['apiKey']='fixture-only'
        self.source.save('original',request='bad',expected_revision=1,payload=bad)
        with self.assertRaises(DraftError):self.service.preview('original',source_revision=2,target_id='copy')
        with self.assertRaises(DraftError):self.target.get('copy')

if __name__=='__main__':unittest.main()
