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
                        self.assertTrue(all(t.annotations.readOnlyHint for t in tools.values()))
                        a = await client.call_tool('fixture_accounting_aggregate',{})
                        self.assertFalse(a.isError,a.content)
                        self.assertEqual(a.structuredContent['aggregate']['cash'],1747)
                        self.assertFalse(a.structuredContent['executable'])
                        s = await client.call_tool('fixture_accounting_strategy',{'strategy':'alpha'})
                        self.assertFalse(s.isError,s.content)
                        self.assertEqual(s.structuredContent['report']['positions'][0]['units'],6)
                        for name,args in [('fixture_accounting_strategy',{'strategy':'unknown'}),('fixture_accounting_strategy',{'strategy':'alpha','account':'b'}),
                                          ('fixture_accounting_aggregate',{'mode':'LIVE'}),('record_history',{})]:
                            self.assertTrue((await client.call_tool(name,args)).isError)
        anyio.run(verify)
        self.assertEqual(self.path.read_bytes(),before)
