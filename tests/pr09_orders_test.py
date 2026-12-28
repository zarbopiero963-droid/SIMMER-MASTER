from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import unittest

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.execution.orders import FixtureOrders, Limit
from simmer_master.provider_http import ProviderError
from simmer_master.storage.journal import Journal

BASE = Limit("market-a","yes","buy","GTC","3","0.5")
KEY = "fixture-test-base-0001"


class Orders(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root=Path(td.name)
        self.journal=Journal(self.root,"orders-fixture",create=True)
        self.now=100
        self.book=FixtureOrders(self.journal,clock=lambda:self.now)

    def test_exact_tif_semantics_and_bounds(self):
        for i,(tif,state,filled) in enumerate([("FAK","canceled",1),("FOK","canceled",0),
                                              ("GTC","open",1),("GTD","open",1)]):
            order=replace(BASE,tif=tif,expires_at=400 if tif=="GTD" else None)
            f=self.book.submit(f"fixture-order-key-{i:02}",order,available="1",quote="0.5")
            self.assertEqual((f["state"],f["filled"]),(state,filled*1_000_000))
        hit=self.book.submit("fixture-order-fok-hit",replace(BASE,tif="FOK"),available="3",quote="0.4")
        self.assertEqual(hit["state"],"filled")
        miss=self.book.submit("fixture-order-limit-miss",replace(BASE,tif="FAK"),available="3",quote="0.6")
        self.assertEqual(miss["filled"],0)
        self.assertEqual(len(self.book.open()["records"]),2)

    def test_gtd_exact_expiry_and_no_post_expiry_fills(self):
        order=replace(BASE,tif="GTD",expires_at=101)
        f=self.book.submit(KEY,order,available="0",quote="0.5")
        self.now=101
        with self.assertRaises(ProviderError):
            self.book.fill("fixture-fill-key-01",f["ref"],0,qty="1",price="0.4")
        self.assertEqual(self.book.expire(),1)
        self.assertEqual(self.book.expire(),0)
        self.assertEqual(self.book.open()["records"],[])
        self.assertEqual(self.book.submit(KEY,order,available="0",quote="0.5"),f)

    def test_cancel_fill_compare_and_swap(self):
        f=self.book.submit(KEY,BASE,available="0",quote="0.5")
        def race(k):
            try:
                return (self.book.cancel("fixture-cancel-key-01",f["ref"],0) if k
                     else self.book.fill("fixture-fill-key-01",f["ref"],0,qty="3",price="0.5"))
            except ProviderError as e:
                return e.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            result=list(pool.map(race,(False,True)))
        self.assertEqual(sum(type(x) is dict for x in result),1)
        self.assertIn("AMBIGUOUS_COMMIT",result)
        self.assertEqual(self.book.open()["records"],[])

    def test_replace_does_not_increase_remaining_and_rolls_back(self):
        f=self.book.submit(KEY,BASE,available="1",quote="0.5")
        for order,quote in ((replace(BASE,quantity="2.01"),"0.5"),(replace(BASE,quantity="2"),"invalid")):
            with self.assertRaises(ProviderError):
                self.book.replace("fixture-replace-key-01",f["ref"],0,order,available="1",quote=quote)
        self.assertEqual(len(self.book.open()["records"]),1)
        f2=self.book.replace("fixture-replace-key-01",f["ref"],0,replace(BASE,quantity="2"),
                             available="1",quote="0.5")
        self.assertEqual(f2["requested"],2_000_000)
        self.assertNotEqual(f["ref"],f2["ref"])
        with self.assertRaises(ProviderError):
            self.book.fill("fixture-fill-key-01",f2["ref"],0,qty="2",price="0.5")
        distinct=FixtureOrders(Journal(self.root,"different"))
        self.assertEqual(distinct.open()["records"],[])

    def test_restart_preview_and_no_mutation(self):
        f=self.book.submit(KEY,BASE,available="0",quote="0.5")
        reopened=FixtureOrders(Journal(self.root,"orders-fixture"),clock=lambda:self.now)
        self.assertEqual(reopened.submit(KEY,BASE,available="0",quote="0.5"),f)
        with self.assertRaises(ProviderError) as err:
            reopened.submit(KEY,BASE,available="1",quote="0.5")
        self.assertEqual(err.exception.code,"IDEMPOTENCY_CONFLICT")
        p=reopened.cancel_preview(order_ref=f["ref"],venue="sim",dry_run=True,idempotency_key=KEY)
        self.assertEqual(p["state"],"preview")
        self.assertEqual(len(reopened.open()["records"]),1)

    def _fixture_checkpoints(self, *, consume=True, bind=True):
        legs = batch_plan(**dict(BATCH, dry_run=False))
        operations = {}
        for (key, order), receipt in zip(legs, ("receipt-buy", "receipt-sell")):
            intent = sha256(order.wire()).hexdigest()
            op = self.journal.prepare(key, intent, venue="sim")
            operations[key] = op
            if consume:
                self.assertTrue(self.journal.claim_sim_attempt(op, intent))
                if bind:
                    digest = sha256(("simmer-sim-trade:" + receipt).encode()).hexdigest()
                    self.assertTrue(self.journal.bind_sim_acknowledgement(op, intent, digest))
        return legs, operations

    def _fixture_buy(self, **overrides):
        return dict({"market_id": "market-a", "action": "buy", "side": "yes", "venue": "sim",
                     "state": "observed_fill", "receipt": "receipt-buy", "spent": "2",
                     "filled_shares": "4"}, **overrides)

    def _assert_fixture_intent_mismatch(self, journal, legs, key, stored_key, stored_intent, receipt):
        op = journal.prepare(stored_key, stored_intent, venue="sim")
        self.assertTrue(journal.claim_sim_attempt(op, stored_intent))
        self.assertTrue(journal.bind_sim_acknowledgement(op, stored_intent, receipt))
        with self.subTest(stored_key=stored_key), self.assertRaises(ProviderError) as err:
            reconcile_simulated_checkpoints(legs, [self._fixture_buy()], journal=journal,
                                            operations={key: op})
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def _fixture_accounting_inputs(self):
        legs, operations = self._fixture_checkpoints()
        bought = self._fixture_buy()
        sold = dict(market_id="market-b", action="sell", side="no", venue="sim",
                    state="observed_partial", receipt="receipt-sell", filled_shares="1.25")
        ledger = {}
        for (key, order), receipt, shares, gross, fee, pos0, pos1, cash0, cash1 in (
            (legs[0], "receipt-buy", "4", "1.875", "0.125", "0", "4", "10", "8"),
            (legs[1], "receipt-sell", "1.25", "0.7", "0.1", "3.25", "2", "8", "8.6"),
        ):
            binding = FillBinding(self.journal.scope, operations[key],
                                  sha256(order.wire()).hexdigest(), receipt)
            ledger[key] = FillObservation(binding, "sim", order.market, order.side, order.action,
                                          shares, gross, fee, pos0, pos1, cash0, cash1, "1"*64,
                                          "filled" if order.action == "buy" else "partial", 1)
        return legs, operations, [sold, bought], ledger

    def test_r08_cancel_remainder_preserves_partial_fill_and_replay(self):
        order = self.book.submit(KEY, BASE, available="1", quote="0.5")
        fill_key, cancel_key = "fixture-r08-fill-0001", "fixture-r08-cancel-0001"
        filled = self.book.fill(fill_key, order["ref"], 0, qty="0.75", price="0.4")
        with self.assertRaises(ProviderError) as err:
            self.book.cancel(cancel_key, order["ref"], 0)
        self.assertEqual(err.exception.code, "AMBIGUOUS_COMMIT")
        canceled = self.book.cancel(cancel_key, order["ref"], filled["revision"])
        reopened = FixtureOrders(Journal(self.root, "orders-fixture"))
        self.assertEqual(reopened.cancel(cancel_key, order["ref"], 1), canceled)
        self.assertEqual((canceled["state"], canceled["filled"], canceled["revision"]),
                         ("canceled", 1_750_000, 2))
        with self.assertRaises(ProviderError):
            reopened.fill("fixture-r08-fill-0002", order["ref"], 2, qty="1", price="0.4")

    def test_mcp_sdk_stdio_and_cancellation_gates(self):
        order=self.book.submit(KEY,BASE,available="0",quote="0.5")
        root=Path(__file__).resolve().parents[1]
        spec=StdioServerParameters(command=sys.executable,args=["-m","simmer_master.mcp_stdio",
          "--journal-dir",str(self.root),
          "--journal-scope","orders-fixture","--orders-fixture"],
          env={"PYTHONPATH":str(root/"src")})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read,write):
                    async with ClientSession(read,write) as client:
                        await client.initialize()
                        self.assertEqual(len(await self.names(client)),4)
                        cancel=dict(order_ref=order["ref"],venue="sim",dry_run=True,idempotency_key=KEY)
                        for name,args in [("sm_get_orders_open",{}),("sm_delete_orders_order_id",cancel)]:
                            x=await client.call_tool(name,args)
                            self.assertFalse(x.is_error,x.structured_content)
                            self.assertEqual(x.structured_content["provenance"],"fixture")
                        for name,args,code in [
                              ("sm_delete_orders",{"review_ref":"fixture"},"POLICY_DENIED"),
                              ("sm_delete_markets_market_id_orders",{"review_ref":"fixture"},"POLICY_DENIED"),
                              ("sm_delete_orders_order_id",dict(cancel,dry_run=False),"BLOCKED_PROVIDER_CONTRACT"),
                              ("sm_sim_batch",{},"POLICY_DENIED")]:
                            x=await client.call_tool(name,args)
                            self.assertTrue(x.is_error,x.structured_content)
                            self.assertEqual(x.structured_content["error"]["code"],code)
        anyio.run(verify)

    @staticmethod
    async def names(client):
        return {t.name for t in (await client.list_tools()).tools if t.name.startswith(
            ("sm_sim_batch","sm_delete_","sm_get_orders_open"))}
