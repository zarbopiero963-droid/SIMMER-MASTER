from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.execution.dutching import ScorePreview, quote_plan, reconcile_fixture_legs
from simmer_master.markets.correct_score import bind_catalog, fixture_book
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal

NOW = datetime(2026,1,1,tzinfo=timezone.utc)
BOOK = fixture_book(NOW)
IDS = [q.market_id for q in BOOK.quotes]
ARGS = {"market_ids":IDS,"budget_sim":"100.00","venue":"sim","dry_run":True,
        "idempotency_key":"fixture-dutch-0001"}


class DutchTests(unittest.TestCase):
    def plan(self, ids=IDS, budget="100.00", book=BOOK, now=NOW):
        return quote_plan(book,ids,budget,now=now)

    def test_fee_aware_exact_cent_apportionment_and_modeled_loss(self):
        plan = self.plan()
        self.assertTrue(plan["exhaustive"])
        self.assertEqual([x["stake_sim"] for x in plan["rows"]],["20.00","25.00","25.00","30.00"])
        self.assertEqual({x["estimated_gross_sim"] for x in plan["rows"]},{"99.00"})
        self.assertEqual({x["estimated_net_sim"] for x in plan["rows"]},{"-1.00"})
        self.assertIsNone(plan["outside_selected_max_loss_sim"])
        self.assertTrue(plan["partial_fill_possible"])
        self.assertFalse(self.plan(IDS[:2])["exhaustive"])
        self.assertEqual(self.plan(IDS[:2])["outside_selected_max_loss_sim"],"100.00")

    def test_random_permutations_preserve_stakes_and_tie_breaks(self):
        rng=random.Random(8)
        for _ in range(140):
            budget=str(Decimal(rng.randrange(100,30000))/100)
            ids=IDS.copy()
            rng.shuffle(ids)
            p=self.plan(ids,budget)
            self.assertEqual(p,self.plan(IDS,budget))
            self.assertEqual(sum(Decimal(x["stake_sim"]) for x in p["rows"]),Decimal(budget))
            self.assertTrue(all(Decimal(x["stake_sim"])>=Decimal(".01") for x in p["rows"]))
        self.assertEqual([r["stake_sim"] for r in self.plan(IDS[1:3],"0.03")["rows"]],["0.02","0.01"])

    def test_no_inferred_other_group_event_venue_or_duplicates(self):
        for bad in (replace(BOOK,others_covers=("0-0","1-0")),
                    replace(BOOK,others_covers=None),
                    replace(BOOK,quotes=BOOK.quotes[:1]+(replace(BOOK.quotes[1],outcome="0-0"),)+BOOK.quotes[2:]),
                    replace(BOOK,quotes=BOOK.quotes[:1]+(replace(BOOK.quotes[1],event_id="else"),)+BOOK.quotes[2:]),
                    replace(BOOK,quotes=BOOK.quotes[:1]+(replace(BOOK.quotes[1],venue="polymarket"),)+BOOK.quotes[2:])):
            with self.assertRaises(ProviderError):
                self.plan(book=bad)
        incomplete=replace(BOOK,quotes=BOOK.quotes[:-1],others_covers=None)
        with self.assertRaises(ProviderError):
            incomplete.catalog(now=NOW,only_complete=True)
        self.assertTrue(incomplete.catalog(now=NOW,only_complete=False)["page"]["truncated"])

    def test_unknown_stale_future_illiquid_or_fractional_cent_blocked(self):
        for kw in (dict(ids=IDS[:2]+["unknown"]),dict(ids=[IDS[0]]*2),
                   dict(now=NOW+timedelta(seconds=31)),dict(now=NOW-timedelta(seconds=1)),
                   dict(budget="0.023"),dict(budget="0.02"),dict(budget="NaN"),
                   dict(book=replace(BOOK,quotes=(replace(BOOK.quotes[0],depth_shares="0.01"),)+BOOK.quotes[1:]))):
            with self.assertRaises(ProviderError):
                self.plan(**kw)

    def test_catalog_binding_uses_event_and_rules_not_market_titles(self):
        projected=[dict(id=q.market_id,event_id=BOOK.event_id,outcome_name=q.outcome,status="active",
                        question="untrusted label") for q in BOOK.quotes]
        self.assertIs(bind_catalog(BOOK,projected),BOOK)
        for rows in (projected[:-1],projected+[projected[0]],
                     [dict(projected[0],outcome_name="other")]+projected[1:]):
            with self.assertRaises(ProviderError):
                bind_catalog(BOOK,rows)

    def test_preview_key_binds_plan_after_restart_and_concurrent_use(self):
        with tempfile.TemporaryDirectory() as tmp:
            j=Journal(Path(tmp),"fixture",create=True)
            preview=ScorePreview(BOOK,j,clock=lambda:NOW)
            with ThreadPoolExecutor(max_workers=8) as pool:
                reports=list(pool.map(lambda _:preview.preview(**ARGS),range(12)))
            self.assertTrue(all(x==reports[0] for x in reports))
            self.assertTrue(all(x["filled_shares"] is None for x in reports[0]["legs"]))
            self.assertEqual(reports[0]["atomicity"],"not_asserted")
            with j.connect(write=False) as con:
                self.assertEqual(con.execute("select count(*) from operations").fetchone()[0],1)
                self.assertEqual(con.execute("select state from operation_events").fetchall(),[("PREPARED",)])
            resumed=ScorePreview(BOOK,Journal(Path(tmp),"fixture"),clock=lambda:NOW)
            self.assertEqual(resumed.preview(**dict(ARGS,market_ids=IDS[::-1])),reports[0])
            for args,code in [(dict(ARGS,budget_sim="101"),"IDEMPOTENCY_CONFLICT"),
                              (dict(ARGS,dry_run=False),"BLOCKED_AUTHORIZATION"),
                              (dict(ARGS,venue="kalshi"),"POLICY_DENIED")]:
                with self.assertRaises(ProviderError) as err:
                    resumed.preview(**args)
                self.assertEqual(err.exception.code,code)

    def test_one_leg_fill_is_not_bundle_fill(self):
        plan=self.plan()
        first=dict(leg_ref=IDS[0],state="filled",spent_sim="20",receipt_ref="fixture-receipt")
        self.assertEqual(reconcile_fixture_legs(plan,[first]),{**dict.fromkeys(IDS,"unknown"),IDS[0]:"filled"})
        for rows in ([first,first], [dict(first,spent_sim="20.01")], [dict(first,receipt_ref=None)],
                     [dict(first,state="partial")], [dict(first,leg_ref="random")]):
            with self.assertRaises(ProviderError):
                reconcile_fixture_legs(plan,rows)

    def test_fixture_plan_cannot_silently_overwrite_duplicate_or_overbudget_legs(self):
        plan = self.plan()
        first, *rest = plan["rows"]
        second, *remaining = rest
        for label, bad in (
            ("duplicate", dict(plan, rows=[first, dict(first, stake_sim="19.00"), *rest])),
            ("unallocated", dict(plan, rows=[dict(first, stake_sim="19.00"), *rest])),
            ("overbudget", dict(plan, rows=[dict(first, stake_sim="21.00"), *rest])),
            ("fractional cents", dict(plan, rows=[
                dict(first, stake_sim="20.001"), dict(second, stake_sim="24.999"), *remaining])),
            ("wrong currency", dict(plan, currency="USDC")),
            ("empty plan", dict(plan, rows=[])),
        ):
            with self.subTest(label=label):
                with self.assertRaises(ProviderError) as err:
                    reconcile_fixture_legs(bad, [])
                self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_partial_canceled_and_missing_legs_remain_separate_without_cash_proof(self):
        plan = self.plan()
        partial = dict(leg_ref=IDS[0], state="partial", spent_sim="19.99", receipt_ref="fixture-part")
        canceled = dict(leg_ref=IDS[1], state="canceled", spent_sim="0", receipt_ref=None)
        filled = dict(leg_ref=IDS[2], state="filled", spent_sim="25.00", receipt_ref="fixture-full")
        expected = {IDS[0]: "partial", IDS[1]: "canceled", IDS[2]: "filled", IDS[3]: "unknown"}
        for rows in ([partial, canceled, filled], [filled, canceled, partial]):
            self.assertEqual(reconcile_fixture_legs(plan, rows), expected)
        with self.assertRaises(ProviderError) as err:
            reconcile_fixture_legs(plan, [partial, dict(filled, receipt_ref=partial["receipt_ref"])])
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        # A fill status here is not an accounting proof. Do not mix in amounts
        # from unqualified fields or use an omitted fee as zero.
        with self.assertRaises(ProviderError) as err:
            reconcile_fixture_legs(plan, [dict(partial, fee_sim=None)])
        self.assertEqual(err.exception.code, "VALIDATION_ERROR")

    def test_mcp_sdk_stdio_preview_only_and_schema(self):
        root=Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            Journal(Path(tmp),"score-fixture",create=True)
            spec=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
                    "--evidence-dir",tmp,"--build-sha","1"*40,"--journal-dir",tmp,
                    "--journal-scope","score-fixture","--correct-score-fixture"],
                    env={"PYTHONPATH": os.pathsep.join(filter(None, (str(root/"src"), os.environ.get("PYTHONPATH"))))})
            async def verify():
                with anyio.fail_after(15):
                    async with stdio_client(spec) as (read,write):
                        async with ClientSession(read,write) as client:
                            await client.initialize()
                            names={x.name for x in (await client.list_tools()).tools}
                            self.assertTrue({"sm_correct_score_catalog","sm_sim_dutch_order"}<=names)
                            self.assertNotIn("sm_sim_order",names)
                            ret=await client.call_tool("sm_correct_score_catalog",{"event_id":BOOK.event_id})
                            self.assertFalse(ret.is_error,ret.structured_content)
                            ret=await client.call_tool("sm_sim_dutch_order",ARGS)
                            self.assertFalse(ret.is_error,ret.structured_content)
                            self.assertEqual(ret.structured_content,json.loads(ret.content[0].text))
                            self.assertEqual(ret.structured_content["provenance"],"fixture")
                            self.assertEqual(ret.structured_content["data"]["plan"],self.plan())
                            blocked=await client.call_tool("sm_sim_dutch_order",dict(ARGS,dry_run=False))
                            self.assertTrue(blocked.is_error)
                            self.assertEqual(blocked.structured_content["error"]["code"],"BLOCKED_AUTHORIZATION")
            anyio.run(verify)
