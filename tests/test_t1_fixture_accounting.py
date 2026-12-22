"""Synthetic historical records: no scheduler, provider or order calls."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.fixture_accounting import FixtureAccounting, HistoricalFill


class HistoricalAccountingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)/'history.db'
        self.account = Account(Profile('local-synthetic',Environment.FIXTURE),'a','p','TEST')
        self.store = FixtureAccounting(self.path)
        self.store.initialize_history(self.account, {'alpha':1000,'beta':1000})

    def fill(self, receipt='a1', strategy='alpha', quantity=6, **kwargs):
        return HistoricalFill(**({'receipt':receipt,'group':receipt,'strategy':strategy,'market':'m','outcome':'o',
                                 'snapshot':'s1','observed':1,'side':'BUY','quantity':quantity,'group_quantity':quantity,
                                 'price':42,'fee':1,'observed_depth':10} | kwargs))

    def test_partial_and_separate_fifo_then_aggregate_comparison(self):
        a = self.fill(group='g',quantity=3,group_quantity=6)
        b = self.fill('b1','beta',4)
        c = self.fill('a2',quantity=3,group='g',group_quantity=6)
        self.store.record_history(self.account,(a,b,c))
        sell = self.fill('a3',quantity=4,side='SELL',snapshot='s2',observed=2,price=50,fee=2)
        self.store.record_history(self.account,(sell,))
        r = FixtureAccounting.read_report(self.path,self.account)
        self.assertEqual(r['strategies']['alpha']['cash'],944)
        self.assertEqual(r['strategies']['alpha']['cost_exposure'],84)
        self.assertEqual(r['strategies']['alpha']['realized_gross'],32)
        self.assertEqual(r['strategies']['alpha']['fees'],4)
        self.assertEqual(r['strategies']['beta']['cash'],831)
        self.assertEqual(r['aggregate']['cash'],1775)
        self.assertEqual(r['aggregate']['positions'],[{'market':'m','outcome':'o','units':6}])
        self.assertIsNone(r['aggregate']['mark_to_market_pnl'])
        self.assertEqual(FixtureAccounting.compare_aggregate(self.path,self.account,cash=1775,positions=(('m','o',6),),complete=True)['status'],'MATCH')
        diff = FixtureAccounting.compare_aggregate(self.path,self.account,cash=1774,positions=(('m','o',7),),complete=True)
        self.assertEqual(diff['position_differences'][0]['difference_units'],1)
        self.assertFalse(diff['attribution_inferred'])
        self.assertEqual(FixtureAccounting.compare_aggregate(self.path,self.account,cash=None,positions=None,complete=False)['status'],'NOT_VERIFIABLE')

    def test_revived_store_replays_and_conflicts(self):
        f = self.fill()
        self.store.record_history(self.account,(f,))
        restored = FixtureAccounting(self.path)
        before = restored.report(self.account)
        restored.record_history(self.account,(f,f))
        self.assertEqual(restored.report(self.account),before)
        for other in (replace(f,fee=9), self.fill('b1','beta',6), self.fill('b1','beta',6,snapshot='renamed'),
                      self.fill('s','beta',1,side='SELL',snapshot='s2',observed=2)):
            with self.assertRaises(ValueError):
                restored.record_history(self.account,(other,))
            self.assertEqual(restored.report(self.account),before)
        with self.assertRaises(ValueError):
            restored.initialize_history(self.account,{'alpha':999,'beta':1000})

    def test_concurrent_competing_imports_one_cannot_consume_twice(self):
        def ingest(f):
            try:
                FixtureAccounting(self.path).record_history(self.account,(f,)); return True
            except ValueError:
                return False
        with ThreadPoolExecutor(2) as pool:
            result=list(pool.map(ingest,(self.fill(),self.fill('b','beta',6))))
        self.assertEqual(sorted(result),[False,True])
        self.assertEqual(self.store.report(self.account)['aggregate']['positions'][0]['units'],6)

    def test_accounts_isolated_and_live_cannot_be_read_or_imported(self):
        other=replace(self.account,account='b')
        self.store.initialize_history(other,{'alpha':1})
        self.store.record_history(self.account,(self.fill(),))
        self.assertEqual(self.store.report(other)['aggregate']['cash'],1)
        live=replace(self.account,profile=Profile('local-synthetic',Environment.LIVE))
        for action in (lambda: self.store.initialize_history(live,{'alpha':1}),
                       lambda: self.store.record_history(live,(self.fill(),)),
                       lambda: FixtureAccounting.read_report(self.path,live)):
            with self.assertRaises(ValueError): action()
        before=self.path.read_bytes()
        FixtureAccounting.read_report(self.path,self.account)
        self.assertEqual(self.path.read_bytes(),before)

    def test_native_mcp_scoped_reports_only(self):
        import anyio
        import os
        import sys
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        self.store.record_history(self.account,(self.fill(),))
        before=self.path.read_bytes()
        params=StdioServerParameters(command=sys.executable,args=['-m','simmer_master.multiprovider.fixture_accounting_stdio',
            '--mode','FIXTURE','--db',str(self.path),'--fixture-provider','local-synthetic','--account','a',
            '--portfolio','p','--currency','TEST'],env={'PYTHONPATH':os.pathsep.join(map(str,sys.path))})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        tools = {t.name:t for t in (await client.list_tools()).tools}
                        self.assertEqual(set(tools),{'fixture_accounting_aggregate','fixture_accounting_strategy'})
                        self.assertTrue(all(t.annotations.read_only_hint for t in tools.values()))
                        a = await client.call_tool('fixture_accounting_aggregate',{})
                        self.assertFalse(a.is_error,a.content)
                        self.assertEqual(a.structured_content['aggregate']['cash'],1747)
                        self.assertFalse(a.structured_content['executable'])
                        s = await client.call_tool('fixture_accounting_strategy',{'strategy':'alpha'})
                        self.assertFalse(s.is_error,s.content)
                        self.assertEqual(s.structured_content['report']['positions'][0]['units'],6)
                        for name,args in [('fixture_accounting_strategy',{'strategy':'unknown'}),('fixture_accounting_strategy',{'strategy':'alpha','account':'b'}),
                                          ('fixture_accounting_aggregate',{'mode':'LIVE'}),('record_history',{})]:
                            self.assertTrue((await client.call_tool(name,args)).is_error)
        anyio.run(verify)
        self.assertEqual(self.path.read_bytes(),before)

    def test_fifo_multiple_prices_realized_unrealized_and_marks(self):
        a = self.fill(quantity=3,price=10,fee=5)
        b = self.fill('a2',quantity=3,price=20,fee=2,snapshot='s2',observed=2)
        c = self.fill('a3',quantity=4,price=30,fee=3,snapshot='s3',observed=3,side='SELL')
        self.store.record_history(self.account,(a,b,c))
        r=self.store.report(self.account)['strategies']['alpha']
        # FIFO: three at 10 and one at 20; all first fee 5 and floor(2/3)=0 of second.
        self.assertEqual((r['cash'],r['cost_exposure'],r['realized_gross'],r['realized_fee'],r['realized_net'],r['unrealized_fee_basis']),(1020,40,70,8,62,2))
        self.assertIsNone(r['mark_to_market_pnl'])
        self.store.record_marks(self.account,observed=4,marks=(('m','o',25),))
        r=self.store.report(self.account)['strategies']['alpha']
        self.assertEqual((r['marked_value'],r['unrealized_gross'],r['unrealized_net'],r['pnl_gross'],r['mark_to_market_pnl']),(50,10,8,80,70))
        self.assertEqual(FixtureAccounting.read_report(self.path,self.account)['aggregate']['mark_to_market_pnl'],70)
        self.store.record_marks(self.account,observed=4,marks=(('m','o',25),))
        with self.assertRaises(ValueError):
            self.store.record_marks(self.account,observed=4,marks=(('m','o',26),))
        with self.assertRaises(ValueError):
            self.store.record_marks(self.account,observed=3,marks=(('m','o',25),))
        self.store.record_history(self.account,(self.fill('a4',quantity=1,side='SELL',price=25,observed=4,snapshot='s4',fee=1),))
        self.assertIsNone(self.store.report(self.account)['aggregate']['mark_to_market_pnl'])
        self.store.record_marks(self.account,observed=5,marks=(('m','o',0),))
        r=self.store.report(self.account)['strategies']['alpha']
        self.assertEqual(r['marked_value'],0)
        self.assertEqual(r['unrealized_net'],-21)
        self.assertEqual(r['realized_fee']+r['unrealized_fee_basis'],r['fees'])

    def test_incomplete_mark_snapshot_never_invents_zero(self):
        self.store.record_history(self.account,(self.fill(),self.fill('b1','beta',1,market='other')))
        self.store.record_marks(self.account,observed=2,marks=(('m','o',40),))
        r=self.store.report(self.account)
        self.assertIsNotNone(r['strategies']['alpha']['mark_to_market_pnl'])
        self.assertIsNone(r['strategies']['beta']['mark_to_market_pnl'])
        self.assertIsNone(r['aggregate']['mark_to_market_pnl'])
        self.store.record_marks(self.account,observed=3,marks=(('other','o',40),))
        self.assertIsNone(self.store.report(self.account)['strategies']['alpha']['mark_to_market_pnl'])

    def test_atomic_batch_rollback_and_backup_restore(self):
        import sqlite3
        a=self.fill()
        before=self.store.report(self.account)
        conflict=self.fill('bad','beta',6)
        with self.assertRaises(ValueError): self.store.record_history(self.account,(a,conflict))
        self.assertEqual(self.store.report(self.account),before)
        self.store.record_history(self.account,(a,))
        self.store.record_marks(self.account,observed=2,marks=(('m','o',45),))
        expected=self.store.report(self.account)
        restored=self.path.with_name('restored.db')
        with sqlite3.connect(self.path) as source, sqlite3.connect(restored) as destination:
            source.backup(destination)
        self.assertEqual(FixtureAccounting.read_report(restored,self.account),expected)
        self.assertEqual(FixtureAccounting(restored).report(self.account),expected)

    def test_read_only_legacy_without_marks_and_schema_addition(self):
        import sqlite3
        self.store.record_history(self.account,(self.fill(),))
        with sqlite3.connect(self.path) as db:
            db.execute('DROP TABLE fixture_mark_v1')
        before=self.path.read_bytes()
        expected=FixtureAccounting.read_report(self.path,self.account)
        self.assertEqual(before,self.path.read_bytes())
        self.assertEqual(expected['mark_status'],'UNKNOWN_OR_STALE')
        self.assertEqual(FixtureAccounting(self.path).report(self.account),expected)
        self.assertIsNone(expected['aggregate']['mark_to_market_pnl'])

    def test_process_crash_inside_real_import_rolls_back(self):
        import os
        import subprocess
        import sys
        self.store.record_history(self.account,(self.fill(),))
        expected=self.store.report(self.account)
        child = '''
import sys, os
from contextlib import contextmanager
from simmer_master.multiprovider.fixture_accounting import FixtureAccounting,HistoricalFill
from simmer_master.multiprovider.ledger import Account
class Crash(FixtureAccounting):
    armed=False
    @contextmanager
    def _transaction(self, *, write=False):
        with super()._transaction(write=write) as db:
            yield db
            if self.armed and write: os._exit(73)
s=Crash(sys.argv[1]); s.armed=True
s.record_history(Account.from_key(sys.argv[2]),(HistoricalFill('b','b','beta','m','o','s1',1,'BUY',4,4,42,1,10),))
'''
        env=dict(os.environ,PYTHONPATH=os.pathsep.join(map(str,sys.path)))
        result=subprocess.run([sys.executable,'-c',child,str(self.path),self.account.key()],env=env,capture_output=True,timeout=10)
        self.assertEqual(result.returncode,73,result.stderr)
        restored=FixtureAccounting(self.path)
        self.assertEqual(restored.report(self.account),expected)
        restored.record_history(self.account,(self.fill('b','beta',4),))
        self.assertEqual(restored.report(self.account)['aggregate']['positions'][0]['units'],10)

    def test_unattributed_external_aggregate_not_fabricated(self):
        before=self.store.report(self.account)
        diff=FixtureAccounting.compare_aggregate(self.path,self.account,cash=2000,positions=(('legacy-market','yes',7),),complete=True)
        self.assertEqual(diff['position_differences'],[{'market':'legacy-market','outcome':'yes','difference_units':7}])
        self.assertEqual(diff['status'],'MISMATCH')
        self.assertFalse(diff['attribution_inferred'])
        self.assertEqual(self.store.report(self.account),before)

    def test_tail_deletion_and_mark_tamper_detected(self):
        import sqlite3
        self.store.record_history(self.account,(self.fill(),))
        self.store.record_marks(self.account,observed=2,marks=(('m','o',45),))
        with sqlite3.connect(self.path) as db:
            db.execute('UPDATE fixture_mark_v1 SET payload=? WHERE scope=?',('[ ["m","o",46] ]'.replace(' ',''),self.account.key()))
        with self.assertRaises(ValueError): FixtureAccounting.read_report(self.path,self.account)
        with sqlite3.connect(self.path) as db:
            db.execute('UPDATE fixture_mark_v1 SET payload=? WHERE scope=?',('[["m","o",45]]',self.account.key()))
            db.execute('DELETE FROM fixture_receipt_v1 WHERE scope=? AND ordinal=1',(self.account.key(),))
        with self.assertRaises(ValueError): FixtureAccounting.read_report(self.path,self.account)
        with self.assertRaises(ValueError): self.store.record_history(self.account,(self.fill(),))

    def test_legacy_unbound_is_never_retroactively_attested(self):
        import sqlite3
        self.store.record_history(self.account,(self.fill(),))
        with sqlite3.connect(self.path) as db:
            db.execute('DROP TABLE fixture_integrity_v1')
            db.execute('DROP TABLE fixture_mark_v1')
        read=FixtureAccounting.read_report(self.path,self.account)
        self.assertEqual(read['integrity'],'LEGACY_UNBOUND')
        self.assertEqual(read['aggregate']['positions'][0]['units'],6)
        migrated=FixtureAccounting(self.path)
        self.assertEqual(migrated.report(self.account)['integrity'],'LEGACY_UNBOUND')
        migrated.initialize_history(self.account,{'alpha':1000,'beta':1000})
        with self.assertRaises(ValueError): migrated.record_history(self.account,(self.fill(),))
        with self.assertRaises(ValueError): migrated.record_marks(self.account,observed=2,marks=(('m','o',45),))
        self.assertEqual(FixtureAccounting.compare_aggregate(self.path,self.account,cash=1747,positions=(('m','o',6),),complete=True)['status'],'NOT_VERIFIABLE')

    def test_native_mcp_pagination_is_scope_and_snapshot_bound(self):
        import anyio
        import os
        import sys
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        self.store.record_history(self.account,(self.fill(),self.fill('another',market='m2',quantity=2)))
        params=StdioServerParameters(command=sys.executable,args=['-m','simmer_master.multiprovider.fixture_accounting_stdio',
            '--mode','FIXTURE','--db',str(self.path),'--fixture-provider','local-synthetic','--account','a',
            '--portfolio','p','--currency','TEST'],env={'PYTHONPATH':os.pathsep.join(map(str,sys.path))})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(params) as channels:
                    async with ClientSession(*channels) as client:
                        await client.initialize()
                        result=await client.call_tool('fixture_accounting_aggregate',{'page_size':1})
                        p=result.structured_content['aggregate']; self.assertEqual(p['positions_total'],2)
                        self.assertEqual(p['strategy_ids'],['alpha','beta']); cursor=p['next_cursor']
                        result=await client.call_tool('fixture_accounting_aggregate',{'page_size':1,'cursor':cursor})
                        q=result.structured_content['aggregate']; self.assertIsNone(q['next_cursor'])
                        self.assertEqual([x['market'] for x in p['positions']+q['positions']],['m','m2'])
                        self.assertEqual(q['cash'],p['cash'])
                        cross=await client.call_tool('fixture_accounting_strategy',{'strategy':'alpha','cursor':cursor})
                        self.assertTrue(cross.is_error)
                        self.store.record_marks(self.account,observed=2,marks=(('m','o',50),('m2','o',40)))
                        changed=await client.call_tool('fixture_accounting_aggregate',{'cursor':cursor})
                        self.assertTrue(changed.is_error)
        anyio.run(verify)

    def test_orphaned_scope_cannot_be_reinitialized_or_reattested(self):
        import sqlite3
        self.store.record_history(self.account,(self.fill(),))
        with sqlite3.connect(self.path) as db:
            db.execute('DELETE FROM fixture_receipt_v1 WHERE scope=?',(self.account.key(),))
        with self.assertRaises(ValueError):
            self.store.initialize_history(self.account,{'alpha':1000,'beta':1000})
        with sqlite3.connect(self.path) as db:
            db.execute('DELETE FROM fixture_budget_v1 WHERE scope=?',(self.account.key(),))
            before=db.execute('SELECT digest FROM fixture_integrity_v1 WHERE scope=?',(self.account.key(),)).fetchone()
        with self.assertRaises(ValueError):
            self.store.initialize_history(self.account,{'alpha':900})
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute('SELECT digest FROM fixture_integrity_v1 WHERE scope=?',(self.account.key(),)).fetchone(),before)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM fixture_budget_v1 WHERE scope=?',(self.account.key(),)).fetchone()[0],0)

    def test_aggregate_numeric_bound_rejects_batch_atomically(self):
        from simmer_master.multiprovider.ledger import MAX_UNITS
        account=replace(self.account,account='large')
        self.store.initialize_history(account,{'alpha':MAX_UNITS//2,'beta':MAX_UNITS//2})
        buys=(self.fill('a','alpha',1,price=1,fee=0),self.fill('b','beta',1,price=1,fee=0))
        self.store.record_history(account,buys)
        sales=(self.fill('a2','alpha',1,price=2,fee=0,side='SELL',observed=2,snapshot='s2'),
               self.fill('b2','beta',1,price=2,fee=0,side='SELL',observed=2,snapshot='s2'))
        before=self.store.report(account)
        with self.assertRaises(ValueError): self.store.record_marks(account,observed=2,marks=(('m','o',MAX_UNITS),))
        self.assertEqual(self.store.report(account),before)
        with self.assertRaises(ValueError): self.store.record_history(account,sales)
        self.assertEqual(self.store.report(account),before)
        self.store.record_history(account,(sales[0],))
        r=self.store.report(account)['aggregate']
        self.assertEqual(FixtureAccounting.compare_aggregate(self.path,account,cash=r['cash'],positions=(('m','o',1),),complete=True)['status'],'MATCH')
        with self.assertRaises(ValueError): self.store.record_history(account,(sales[1],))
