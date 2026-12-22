"""Actual local STDIO client parity; not a provider or remote MCP test."""
from datetime import datetime,timezone
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

import anyio
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.execution.dutching import ScorePreview,quote_plan,quote_plan_maximin
from simmer_master.markets.correct_score import fixture_book
from simmer_master.storage.journal import Journal
from simmer_master.rest_reads import ProviderError

ROOT=Path(__file__).resolve().parents[2]
NOW=datetime(2026,1,1,tzinfo=timezone.utc)
BOOK=fixture_book(NOW)
IDS=[q.market_id for q in BOOK.quotes]
ARGS=dict(market_ids=IDS,budget_sim="100.00",venue="sim",dry_run=True,idempotency_key="maximin-mcp-fixture-001")


class MaximinMCPTest(unittest.TestCase):
    def test_scoped_profile_algorithm_parity_and_no_execution(self):
        async def verify(path, opt_in):
            opts=["-m","simmer_master.mcp_stdio","--evidence-dir",path,"--build-sha","1"*40,
                  "--journal-dir",path,"--journal-scope","score-fixture","--correct-score-fixture"]
            if opt_in:
                opts.append("--dutching-maximin-fixture")
            spec=StdioServerParameters(command=sys.executable,args=opts,env={"PYTHONPATH":str(ROOT/"src")})
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read,write):
                    async with ClientSession(read,write) as client:
                        await client.initialize()
                        tools={t.name for t in (await client.list_tools()).tools}
                        self.assertIn("sm_sim_dutch_order",tools)
                        self.assertNotIn("sm_sim_order",tools)
                        reply=await client.call_tool("sm_sim_dutch_order",ARGS)
                        self.assertFalse(reply.is_error,reply.structured_content)
                        self.assertEqual(reply.structured_content,json.loads(reply.content[0].text))
                        self.assertEqual(reply.structured_content["provenance"],"fixture")
                        plan=reply.structured_content["data"]["plan"]
                        expected=(quote_plan_maximin if opt_in else quote_plan)(BOOK,IDS,"100.00",now=NOW)
                        self.assertEqual(plan,expected)
                        if opt_in:
                            self.assertEqual(plan["algorithm_version"],"fixture-maximin-v1")
                            repeat=await client.call_tool("sm_sim_dutch_order",ARGS|{"market_ids":IDS[::-1]})
                            self.assertEqual(repeat.structured_content["data"]["plan"],plan)
                        else:
                            self.assertNotIn("algorithm_version",plan)
                        rejection=await client.call_tool("sm_sim_dutch_order",ARGS|{"dry_run":False})
                        self.assertTrue(rejection.is_error)
                        self.assertEqual(rejection.structured_content["error"]["code"],"BLOCKED_AUTHORIZATION")
        for opt_in in (False,True):
            with self.subTest(opt_in=opt_in), tempfile.TemporaryDirectory() as raw:
                journal=Journal(Path(raw),"score-fixture",create=True)
                anyio.run(verify,raw,opt_in)
                with journal.connect(write=False) as con:
                    self.assertEqual(con.execute("select state from operation_events").fetchall(),[("PREPARED",)])


    def test_explicit_fee_and_cross_algorithm_idempotency(self):
        missing=replace(BOOK,quotes=(replace(BOOK.quotes[0],fee_rate=None),*BOOK.quotes[1:]))
        with self.assertRaises(ProviderError):
            quote_plan_maximin(missing,IDS,"100.00",now=NOW)
        with tempfile.TemporaryDirectory() as raw:
            j=Journal(Path(raw),"score-fixture",create=True)
            legacy=ScorePreview(BOOK,j,clock=lambda:NOW)
            new=ScorePreview(BOOK,j,clock=lambda:NOW,maximin_fixture=True)
            legacy.preview(**ARGS)
            with self.assertRaises(ProviderError) as err:
                new.preview(**ARGS)
            self.assertEqual(err.exception.code,"IDEMPOTENCY_CONFLICT")
            lo=quote_plan_maximin(BOOK,IDS[:2],"0.02",now=NOW)
            self.assertEqual([r["stake_sim"] for r in lo["rows"]],["0.01","0.01"])
            self.assertEqual(lo["outside_selected_max_loss_sim"],"0.02")
