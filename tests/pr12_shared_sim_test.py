from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.agents import AgentViews,AGENT_DISPATCH
from simmer_master.rest_reads import ProviderError
from simmer_master.risk.policy import ReserveBook,RiskRefusal
from simmer_master.strategy_jobs import StrategyJobs


class SharedSimTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.path=self.folder/"sim_fleet_fixture.sqlite"
        self.book=ReserveBook(self.path,1000)
        self.jobs=StrategyJobs(self.book,wallet_rpm=4,agent_rpm=3,strategy_rpm=2)
        for actor in ("fixture_a","fixture_b"):
            self.book.set_budget(actor,800)
            for s in ("s1","s2"):
                self.book.set_budget(actor,700,strategy=s)
            self.jobs.enable_actor(actor,True)
        self.book.halt(False)

    def hold(self, request="req", principal="fixture_a", strategy="s1", amount=100,
             epoch=1000, venue="sim", body="a"*64):
        return self.jobs.schedule(principal=principal,strategy=strategy,request=request,
             venue=venue,amount=amount,body_digest=body,epoch=epoch)

    def test_isolated_namespaces_and_idempotent_reservation(self):
        a,state=self.hold()
        b,_=self.hold(principal="fixture_b")
        c,_=self.hold(strategy="s2")
        self.assertEqual(len({a,b,c}),3)
        self.assertEqual(self.hold(),(a,"held"))
        for bad in (dict(venue="polymarket"),dict(body="b"*64),dict(amount=101),
                    dict(principal="missing"),dict(strategy="missing"),dict(epoch=True)):
            with self.assertRaises(RiskRefusal):
                self.hold(**bad)
        self.jobs.enable_actor("fixture_a",False)
        with self.assertRaises(RiskRefusal):
            self.hold(request="next")
        self.assertEqual(self.hold(),(a,"held"))
        self.assertEqual(state,"held")

    def test_atomic_two_actor_shared_cap(self):
        def attempt(a):
            try:
                return self.hold(principal=a,amount=600)
            except RiskRefusal:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes=list(pool.map(attempt,["fixture_a","fixture_b"]))
        self.assertEqual(len([out for out in outcomes if out]),1)
        self.assertEqual(self.jobs.owner_report()[1],600)

    def test_quota_caps_survive_restart_and_clock_regression(self):
        for i in range(2):
            self.hold(request=f"r{i}")
        with self.assertRaisesRegex(RiskRefusal,"quota"):
            self.hold(request="r2")
        self.hold(request="r2",strategy="s2")
        with self.assertRaisesRegex(RiskRefusal,"quota"):
            self.hold(request="r3",strategy="s2")
        self.hold(request="r1",principal="fixture_b")
        self.jobs=StrategyJobs(ReserveBook(self.path,1000),wallet_rpm=4,agent_rpm=3,strategy_rpm=2)
        with self.assertRaisesRegex(RiskRefusal,"quota"):
            self.hold(request="r2",principal="fixture_b")
        with self.assertRaisesRegex(RiskRefusal,"backwards"):
            self.hold(request="r3",principal="fixture_b",epoch=999)
        self.hold(request="r2",principal="fixture_b",epoch=1060)
        with self.assertRaises(RiskRefusal):
            StrategyJobs(self.book,wallet_rpm=5,agent_rpm=3,strategy_rpm=2)

    def test_pnl_receipt_scope_and_reconcile(self):
        one,_=self.hold()
        two,_=self.hold(principal="fixture_b")
        for op in (one,two):
            self.book.record(op,"ambiguous")
            self.book.record(op,"debited")
        kw=dict(principal="fixture_a",strategy="s1",request="req",receipt_digest="1"*64,returned=120)
        self.assertTrue(self.jobs.record_fixture_settlement(**kw))
        self.assertFalse(self.jobs.record_fixture_settlement(**kw))
        for delta in (dict(returned=121),dict(principal="fixture_b"),dict(strategy="s2")):
            with self.assertRaises(RiskRefusal):
                self.jobs.record_fixture_settlement(**(kw|delta))
        rec=self.jobs.reconcile_fixture(observed_cash=920)
        self.assertTrue(rec["matched"])
        output=AgentViews(self.path).accounting()
        arow=[r for r in output["records"] if any(x["field_id"]=="agent_ref" and x["value"]=="fixture_a" for x in r["fields"])]
        self.assertIn("realized_pnl",str(arow))
        self.assertEqual(sorted(next(v["value"] for v in x["fields"] if v["field_id"]=="realized_pnl") for x in arow),[0,20,20])
        self.assertFalse(self.jobs.reconcile_fixture(observed_cash=921)["matched"])
        with self.assertRaises(RiskRefusal):
            self.hold(request="halted")

    def test_abrupt_exit_keeps_ambiguity_and_halts_on_reconciliation(self):
        code=("from pathlib import Path;import os,sys;"
              "from simmer_master.risk.policy import ReserveBook;"
              "from simmer_master.strategy_jobs import StrategyJobs;"
              "b=ReserveBook(Path(sys.argv[1]),1000);"
              "j=StrategyJobs(b,wallet_rpm=4,agent_rpm=3,strategy_rpm=2);"
              "k,_=j.schedule(principal='fixture_a',strategy='s1',request='req',venue='sim',"
              "amount=100,body_digest='a'*64,epoch=1000);"
              "b.record(k,'ambiguous');os._exit(79)")
        r=subprocess.run([sys.executable,"-c",code,str(self.path)],capture_output=True,timeout=10)
        self.assertEqual(r.returncode,79,r.stderr)
        self.assertEqual(self.hold()[1],"ambiguous")
        state=self.jobs.reconcile_fixture(observed_cash=1000)
        self.assertEqual((state["matched"],state["ambiguous"]),(False,1))
        self.assertEqual(self.jobs.owner_report()[1],100)

    def test_runtime_mcp_owner_fixture_and_review_only(self):
        self.hold()
        config=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
           "--evidence-dir",str(self.folder/"evidence"),"--build-sha","a"*40,
           "--sim-fleet-fixture-dir",str(self.folder)],
           env={**{k:v for k,v in os.environ.items() if k in {"PATH","PYTHONPATH"}},
                "SIMMER_MASTER_ENABLE_AGENT_VIEWS":"1"})
        async def go():
            with anyio.fail_after(10):
                async with stdio_client(config) as (read,write):
                    async with ClientSession(read,write) as c:
                        await c.initialize()
                        self.assertLessEqual(set(AGENT_DISPATCH),{t.name for t in (await c.list_tools()).tools})
                        for name,f in AGENT_DISPATCH.items():
                            params=({"review_ref":"fixture"} if f=="review" else
                                   {"agent_id":"fixture_a"} if f=="cooldowns" else {})
                            res=await c.call_tool(name,params)
                            if f=="accounting":
                                self.assertFalse(res.is_error)
                                self.assertEqual(res.structured_content["provenance"],"fixture")
                                self.assertIn("SIM_cents",str(res.structured_content))
                            else:
                                self.assertTrue(res.is_error)
                                self.assertEqual(res.structured_content["error"]["code"],
                                     "POLICY_DENIED" if f=="review" else "BLOCKED_AUTHORIZATION")
        anyio.run(go)

    def test_reports_never_create_or_fallback_to_provider(self):
        Other=AgentViews(self.folder/"missing.sqlite")
        with self.assertRaises(ProviderError) as err:
            Other.accounting()
        self.assertEqual(err.exception.code,"UPSTREAM_UNAVAILABLE")
        self.assertFalse(Other.path.exists())
        with self.assertRaises(ProviderError) as err:
            Other.fleet("maybe")
        self.assertEqual(err.exception.code,"VALIDATION_ERROR")
