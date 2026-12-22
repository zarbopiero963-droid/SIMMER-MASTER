from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.policy import require_read, PolicyViolation
from simmer_master.rest_reads import HttpResponse, ProviderError, SimmerRestReads
from simmer_master.risk.policy import ReserveBook, RiskRefusal
from simmer_master.risk.monitors import observe
from simmer_master.risk.reads import RiskReads, RISK_DISPATCH


def allocate(book, intent, agent="alice", strategy="one", amount=60, venue="sim"):
    return book.reserve(venue=venue, intent=intent, agent=agent, strategy=strategy, amount=amount)


class RiskTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "risk.db"
        self.book = ReserveBook(self.path, 100)
        for a in ("alice", "bob"):
            self.book.set_budget(a, 100)
            for s in ("one", "two"):
                self.book.set_budget(a, 100, strategy=s)

    def test_kill_switch_persistent_and_inputs_fail_closed(self):
        with self.assertRaises(RiskRefusal):
            allocate(self.book, "a")
        self.book.halt(False)
        for bad in (dict(venue="polymarket"),dict(venue="SIM"),dict(amount=True),
                    dict(amount=0),dict(amount=1.5),dict(strategy="unknown")):
            with self.assertRaises(RiskRefusal):
                allocate(self.book, "a", **bad)
        self.book.halt(True)
        with self.assertRaises(RiskRefusal):
            allocate(ReserveBook(self.path, 100), "a")

    def test_parallel_competition_and_intent_replay(self):
        self.book.halt(False)
        def compete(pair):
            try:
                return pair, allocate(self.book, pair[0], agent=pair[1])
            except RiskRefusal:
                return pair, "refused"
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(compete, [(f"i{i}", "alice" if i%2 else "bob") for i in range(32)]))
        (intent, a), = [p for p, state in outcomes if state=="held"]
        self.assertEqual(allocate(self.book, intent, agent=a), "held")
        with self.assertRaises(RiskRefusal):
            allocate(self.book, intent, agent=a, strategy="two")
        self.book.record(intent, "ambiguous")
        with self.assertRaises(RiskRefusal):
            allocate(self.book, "new")
        self.book.record(intent, "debited")
        with self.assertRaises(RiskRefusal):
            self.book.record(intent, "rejected")

    def test_agent_strategy_limits_and_confirmed_no_debit(self):
        self.book.set_budget("alice", 80, strategy="one")
        self.book.set_budget("alice", 80, strategy="two")
        self.book.set_budget("alice", 80)
        self.book.halt(False)
        self.assertEqual(allocate(self.book, "a"), "held")
        for kwargs in (dict(amount=81),dict(amount=21,strategy="two")):
            with self.assertRaises(RiskRefusal):
                allocate(self.book, "b", **kwargs)
        with self.assertRaises(RiskRefusal):
            self.book.set_budget("alice", 59, strategy="one")
        self.book.record("a", "rejected")
        self.assertEqual(allocate(self.book, "a"), "rejected")
        self.assertEqual(allocate(self.book, "b", amount=80), "held")

    def test_forced_process_exit_keeps_ambiguous_reservation(self):
        self.book.halt(False)
        code = ("from simmer_master.risk.policy import ReserveBook;"
                "from pathlib import Path;import os,sys;"
                "b=ReserveBook(Path(sys.argv[1]),100);"
                "b.reserve(venue='sim',intent='k',agent='alice',strategy='one',amount=100);"
                "b.record('k','ambiguous');os._exit(79)")
        child = subprocess.run([sys.executable,"-c",code,str(self.path)],capture_output=True,timeout=10)
        self.assertEqual(child.returncode,79,child.stderr)
        after = ReserveBook(self.path,100)
        self.assertEqual(allocate(after,"k",amount=100),"ambiguous")
        with self.assertRaises(RiskRefusal):
            allocate(after,"next",agent="bob")
        after.record("k","rejected")
        self.assertEqual(allocate(after,"next",agent="bob"),"held")
        with self.assertRaises(RiskRefusal):
            ReserveBook(self.path,101)

    def test_threshold_units_boundary_freshness_and_no_fill(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        case=dict(venue="sim",agent="a",market="b",side="no",expected_agent="a",
                  expected_market="b",expected_side="no",observed_at=now,now=now,
                  stop_loss="0.20",take_profit="0.50",pnl_ratio="-0.20",halted=False)
        self.assertEqual(observe(**case),dict(trigger="stop_loss",filled=False,dispatched=False))
        self.assertEqual(observe(**(case|dict(pnl_ratio="0.5")))["trigger"],"take_profit")
        self.assertEqual(observe(**(case|dict(halted=True)))["trigger"],"none")
        for delta in (dict(venue="kalshi"),dict(expected_side="yes"),dict(expected_agent="x"),
                      dict(pnl_ratio=float("nan")),dict(stop_loss="20"),dict(take_profit="0"),
                      dict(observed_at=now+timedelta(seconds=1)),
                      dict(observed_at=now-timedelta(seconds=31))):
            with self.assertRaises(RiskRefusal):
                observe(**(case|delta))


class RiskReadsTest(unittest.TestCase):
    def test_projection_and_hard_provider_gates(self):
        calls=[]
        actor={"agent_id":"fixture-agent","real_trading_enabled":False}
        settings={"default_stop_loss_pct":0.50,"default_take_profit_pct":"0.2",
                  "auto_risk_monitor_enabled":True,"private_field":"fixture-omit"}
        def fake(method,url,headers,timeout):
            calls.append((method,url))
            data=actor if url.endswith("/agents/me") else settings
            return HttpResponse(200,{"content-type":"application/json"},json.dumps(data).encode())
        a=RiskReads(SimmerRestReads(api_key="fixture-key",authorised_sim_agent_id="fixture-agent",
                                    transport=fake,risk_enabled=True))
        first=a.user_settings()
        self.assertEqual({f["field_id"]: (f["value"],f["unit"]) for f in first["records"][0]["fields"]},
                         {"default_stop_loss_pct":("0.5","ratio"),"default_take_profit_pct":("0.2","ratio"),
                          "auto_risk_monitor_enabled":(True,None)})
        self.assertNotIn("fixture-omit",str(first))
        self.assertEqual(calls,[("GET","https://api.simmer.markets/api/sdk/agents/me"),
                                ("GET","https://api.simmer.markets/api/sdk/user/settings")])
        settings["default_take_profit_pct"]=20
        with self.assertRaises(ProviderError) as err:
            a.user_settings()
        self.assertEqual(err.exception.code,"BLOCKED_PROVIDER_CONTRACT")
        actor["real_trading_enabled"]=True
        with self.assertRaises(ProviderError) as err:
            a.user_settings()
        self.assertEqual(err.exception.code,"SCOPE_DENIED")
        self.assertEqual(calls[-1][1],"https://api.simmer.markets/api/sdk/agents/me")

    def test_strict_method_query_and_scope(self):
        good="/api/sdk/user/settings"
        self.assertTrue(require_read("GET",good,{},risk=True).authenticated)
        for verb,path,q,enabled in (("GET",good,{},False),("GET",good,{"venue":"sim"},True),
            ("GET","/api/sdk/settings",{},True),("GET","/api/sdk/positions/monitors",{},True),
            ("GET","/api/sdk/risk-alerts",{},True),("POST",good,{},True),
            ("PATCH",good,{},True),("DELETE",good,{},True)):
            with self.assertRaises(PolicyViolation):
                require_read(verb,path,q,risk=enabled)

    def test_mcp_stdio_discovery_arguments_and_refusals(self):
        with tempfile.TemporaryDirectory() as d:
            config=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
               "--evidence-dir",str(Path(d)/"evidence"),"--build-sha","a"*40],
               env={**{k:v for k,v in os.environ.items() if k in {"PATH","PYTHONPATH"}},
                    "SIMMER_MASTER_ENABLE_RISK_READS":"1"})
            async def go():
                with anyio.fail_after(10):
                    async with stdio_client(config) as (read,write):
                        async with ClientSession(read,write) as client:
                            await client.initialize()
                            names={t.name for t in (await client.list_tools()).tools}
                            self.assertLessEqual(set(RISK_DISPATCH),names)
                            for name, lane in RISK_DISPATCH.items():
                                args={"review_ref":"fixture"} if lane=="review" else {}
                                expected={"review":"POLICY_DENIED","blocked":"BLOCKED_PROVIDER_CONTRACT",
                                          "user_settings":"BLOCKED_AUTHORIZATION"}[lane]
                                out=await client.call_tool(name,args)
                                self.assertTrue(out.is_error)
                                self.assertEqual(out.structured_content["error"]["code"],expected)
                            wrong=await client.call_tool("sm_get_user_settings",{"wallet":"anything"})
                            self.assertEqual(wrong.structured_content["error"]["code"],"VALIDATION_ERROR")
            anyio.run(go)

    @unittest.skipUnless(os.environ.get("SIMMER_SDK_RUNTIME_TEST") == "1", "requires pinned SDK")
    def test_pinned_sdk_settings_rest_parity_without_side_effects(self):
        from socket import socket
        from unittest.mock import patch
        from simmer_master.adapters.sdk_read import _installed_client
        upstream = _installed_client(Path(os.environ["SIMMER_SDK_SDIST"]))
        body = {"default_stop_loss_pct":0.50,"default_take_profit_pct":None}
        routes = []
        def request(client, method, uri, **opts):
            self.assertEqual((method,uri,opts),("GET","/api/sdk/user/settings",{}))
            routes.append(uri)
            return body.copy()
        def fake(method,url,headers,timeout):
            self.assertEqual(method,"GET")
            payload=body if url.endswith("/api/sdk/user/settings") else {
                "agent_id":"fixture-agent","real_trading_enabled":False}
            return HttpResponse(200,{"content-type":"application/json"},json.dumps(payload).encode())
        reads=RiskReads(SimmerRestReads(api_key="fixture-key",authorised_sim_agent_id="fixture-agent",
                                       transport=fake,risk_enabled=True))
        with patch.object(socket,"connect",side_effect=AssertionError("egress")), \
             patch.object(upstream,"_request",request), \
             patch.object(upstream,"_process_risk_alerts",side_effect=AssertionError("risk side effect")), \
             patch.object(upstream,"_verify_skill_integrity",return_value=None):
            sdk=upstream.readonly(api_key="fixture-only",venue="sim",_ignore_env_wallets=True,
                                  process_risk_alerts=False)
            try:
                self.assertEqual(routes,[])
                observed=sdk.get_settings()
                out=reads.user_settings()["records"][0]["fields"]
                self.assertEqual(out,[dict(field_id="default_stop_loss_pct",kind="decimal",
                                          value=str(observed["default_stop_loss_pct"]),unit="ratio")])
            finally:
                sdk._session.close()
        self.assertEqual(routes,["/api/sdk/user/settings"])
