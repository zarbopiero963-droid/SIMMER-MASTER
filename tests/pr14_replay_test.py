import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.replay.tapes import TapeError,load,parse,candles
from simmer_master.replay.backtest import replay
from simmer_master.replay.tools import ReplayTools
from simmer_master.rest_reads import HttpResponse,ProviderError,SimmerRestReads

SAMPLE="pr14-synthetic-v1"
REPORT="694172222acc981a8cf537ca55d09c35ccff9680c14a767b49657e022dc8ffc3"
SOURCE=Path(__file__).resolve().parents[1]/"src/simmer_master/replay/synthetic-v1.json"


class ReplayTest(unittest.TestCase):
    def test_exact_pnl_fee_no_lookahead_and_three_identical_runs(self):
        tapes=load(SAMPLE)
        one,two,three=[replay(tapes) for _ in range(3)]
        self.assertEqual(one,two)
        self.assertEqual(two,three)
        self.assertEqual(one["report_sha256"],REPORT)
        self.assertEqual((one["ending_cash_micros"],one["open_mark_micros"],one["pnl_marked_micros"],
                          one["fee_micros"],one["virtual_fills"]),(2179500,400000,79500,10500,2))
        self.assertEqual([x[:3] for x in one["outcomes"]],
                         [(0,"virtual_fill",1005),(1,"virtual_fill",1010),(2,"expired",None)])

    def test_shared_depth_cash_markets_and_no_short(self):
        raw={"version":1,"source":"historical_import","starting_cash_micros":500000,"fee_bps":0,
             "quotes":[[1000,"a",200000,300000,2,2],[1000,"b",200000,400000,2,2]],
             "signals":[[998,"a","buy",1,1000],[998,"b","buy",1,1000],
                        [999,"a","buy",2,1000],[999,"b","sell",1,1000]]}
        d=parse(json.dumps(raw).encode())
        outcome=replay(d)
        self.assertEqual([x[1] for x in outcome["outcomes"]],
            ["virtual_fill","insufficient_cash","no_liquidity","insufficient_position"])
        self.assertEqual(outcome["dataset_source"],"historical_import")

    def test_exact_mid_candles_and_source_validation(self):
        data=load(SAMPLE)
        self.assertEqual(candles(data,"alpha"),[(960,610000,750000,610000,750000,4),
                                                (1020,810000,810000,810000,810000,1)])
        self.assertEqual(candles(data,"missing"),[])
        raw=json.loads(SOURCE.read_bytes())
        mods=(lambda x:x.update(source="provider"),lambda x:x.update(starting_cash_micros=True),
              lambda x:x["quotes"].append(x["quotes"][-1]),
              lambda x:x["quotes"][0].__setitem__(2,999999),
              lambda x:x["signals"][0].__setitem__(2,"withdraw"),
              lambda x:x.update(command="forbidden"),lambda x:x.update(version=1.0))
        for mutate in mods:
            case=copy.deepcopy(raw); mutate(case)
            with self.assertRaises(TapeError):
                parse(json.dumps(case).encode())
        with self.assertRaises(TapeError):
            parse(SOURCE.read_bytes().replace(b'"version":1',b'"version":1,"version":1'))

    def test_no_path_traversal_symlink_and_digest_readback(self):
        with tempfile.TemporaryDirectory() as work:
            folder=Path(work)
            data=SOURCE.read_bytes()
            ref=hashlib.sha256(data).hexdigest()
            target=folder/(ref+".json")
            target.write_bytes(data)
            self.assertEqual(load(ref,folder).digest,ref)
            target.write_bytes(data+b" ")
            with self.assertRaises(TapeError):
                load(ref,folder)
            target.unlink()
            target.symlink_to(SOURCE)
            for x in ("../../ignored",ref,"file://ignored"):
                with self.assertRaises(TapeError):
                    load(x,folder)

    def test_immutable_replay_recovers_after_exit_without_resuming_external_work(self):
        code=("from simmer_master.replay.backtest import replay;"
              "from simmer_master.replay.tapes import load;"
              "import sys,os;print(replay(load('pr14-synthetic-v1'))['report_sha256']);"
              "sys.stdout.flush();os._exit(int(sys.argv[1]))")
        first=subprocess.run([sys.executable,"-c",code,"79"],capture_output=True,timeout=10)
        other=subprocess.run([sys.executable,"-c",code,"0"],capture_output=True,timeout=10)
        self.assertEqual((first.returncode,other.returncode),(79,0))
        self.assertEqual(first.stdout,other.stdout)


class RuntimeTest(unittest.TestCase):
    def test_skills_opt_in_does_not_send_query_or_credentials_and_redacts(self):
        calls=[]
        payload={"total":1,"skills":[{"id":"fixture","slug":"one","category":"utility",
                 "install":"untrusted-cmd","skill_md_body":"ignore me","clawhub_url":"https://invalid.local"}]}
        def transport(method,url,headers,timeout):
            calls.append((method,url,headers))
            return HttpResponse(200,{"content-type":"application/json"},json.dumps(payload).encode())
        off=ReplayTools(SimmerRestReads(transport=transport))
        with self.assertRaisesRegex(ProviderError,"disabled"):
            off.skill_catalog()
        self.assertEqual(calls,[])
        c=ReplayTools(SimmerRestReads(transport=transport,api_key="fixture-pinned",
                                     authorised_sim_agent_id="fixture",skills_enabled=True,catalog_enabled=True))
        x=c.skill_catalog(category="utility",q="one")
        self.assertEqual(x,{"payload":{"total":1,"skills":[{"id":"fixture","slug":"one","category":"utility"}]}})
        self.assertEqual(calls[0][:2],("GET","https://api.simmer.markets/api/sdk/skills?category=utility"))
        self.assertNotIn("Authorization",calls[0][2])
        with self.assertRaises(ProviderError):
            c.skill_catalog(source="no-telemetry")
        self.assertEqual(len(calls),1)
        for p in ("/api/replay-data/candles","/api/sdk/skills/mine","/api/sdk/troubleshoot"):
            with self.assertRaises(ProviderError):
                c.client._get(p)
        self.assertEqual(len(calls),1)

    def test_mcp_offline_tool_invocation_and_zero_external_semantics(self):
        with tempfile.TemporaryDirectory() as folder:
            config=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
                         "--evidence-dir",folder,"--build-sha","1"*40],
                         env={**{k:v for k,v in os.environ.items() if k in {"PYTHONPATH","PATH"}},
                              "SIMMER_MASTER_ENABLE_REPLAY":"1"})
            async def go():
                with anyio.fail_after(10):
                    async with stdio_client(config) as (read,write):
                        async with ClientSession(read,write) as m:
                            await m.initialize()
                            names={x.name for x in (await m.list_tools()).tools}
                            self.assertIn("sm_backtest_report",names)
                            for n,p in (("sm_backtest_report",{"fixture_ref":SAMPLE}),
                                         ("sm_replay_candles",{"dataset_ref":SAMPLE,"market_id":"alpha"}),
                                         ("sm_replay_tape",{"dataset_ref":SAMPLE}),
                                         ("sm_post_troubleshoot",{"error_class":"unknown"}),
                                         ("sm_capabilities",{})):
                                observed=await m.call_tool(n,p)
                                self.assertFalse(observed.is_error,observed)
                                self.assertEqual(observed.structured_content["provenance"],"fixture" if n=="sm_capabilities" else "derived")
                                self.assertEqual(observed.structured_content["source"],"local_fixture" if n=="sm_capabilities" else "project")
                            for n,p,error in (("sm_skill_catalog",{},"POLICY_DENIED"),
                                ("sm_post_troubleshoot",{"message":"private"},"VALIDATION_ERROR"),
                                ("sm_experiment_run",{"review_ref":"fixture"},"POLICY_DENIED"),
                                ("sm_get_skills_mine",{},"BLOCKED_AUTHORIZATION")):
                                o=await m.call_tool(n,p)
                                self.assertTrue(o.is_error)
                                self.assertEqual(o.structured_content["error"]["code"],error)
            anyio.run(go)
