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

from simmer_master.execution.batches import (batch_plan, batch_preview, batch_wire,
                                            reconcile_simulated, reconcile_simulated_accounting,
                                            reconcile_simulated_checkpoints)
from simmer_master.execution.sim_lifecycle import FillBinding, FillObservation
from simmer_master.execution.orders import FixtureOrders, Limit
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal

BASE = Limit("market-a","yes","buy","GTC","3","0.5")
KEY = "fixture-test-base-0001"
TRADES = [{"market_id":"market-a","action":"buy","side":"yes","amount":"2.00"},
          {"market_id":"market-b","action":"sell","side":"no","shares":"3.25"}]
BATCH = {"trades":TRADES,"venue":"sim","dry_run":True,"idempotency_key":"fixture-batch-0001"}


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

    def test_single_and_batch_wire_retain_exact_journal_bytes(self):
        import hashlib

        buy = "2.123456789012345678"
        sell = "3.234567890123456789"
        trades = [dict(TRADES[0], amount=buy), dict(TRADES[1], shares=sell)]
        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run):
                mode = "true" if dry_run else "false"
                legs = batch_plan(**dict(BATCH, trades=trades, dry_run=dry_run))
                expected = (
                    f'{{"venue":"sim","dry_run":{mode},"atomic":false,"trades":['
                    f'{{"market_id":"market-a","action":"buy","side":"yes","amount":{buy}}},'
                    f'{{"market_id":"market-b","action":"sell","side":"no","shares":{sell}}}]}}'
                )
                self.assertEqual(batch_wire(legs, dry_run=dry_run), expected.encode("ascii"))
                for (idempotency_key, order), field, qty in zip(legs, ("amount", "shares"), (buy, sell)):
                    prefix = "sm-preview-" if dry_run else "sm-order-"
                    key = prefix + hashlib.sha256(idempotency_key.encode("ascii")).hexdigest()
                    expected_single = (
                        f'{{"action":"{order.action}","dry_run":{mode},"idempotency_key":"{key}",'
                        f'"market_id":"{order.market}","side":"{order.side}","venue":"sim","{field}":{qty}}}'
                    )
                    self.assertEqual(order.wire(), expected_single.encode("ascii"))

    def test_batch_numeric_exact_attribution_and_preview_idempotency(self):
        legs=batch_plan(**BATCH)
        wire=json.loads(batch_wire(legs,dry_run=True),parse_float=Decimal)
        self.assertTrue(wire["dry_run"])
        self.assertFalse(wire["atomic"])
        self.assertEqual(wire["trades"][1]["shares"],Decimal("3.25"))
        self.assertEqual(wire["trades"][0]["amount"],2)
        r=batch_preview(self.journal,**BATCH)
        self.assertEqual(r["atomicity"],"not_asserted")
        self.assertEqual(r,batch_preview(self.journal,**BATCH))
        for kw in (dict(BATCH,trades=TRADES[::-1]),dict(BATCH,dry_run=False),
                   dict(BATCH,trades=TRADES+[TRADES[0]]),dict(BATCH,venue="kalshi")):
            with self.assertRaises(ProviderError):
                batch_preview(self.journal,**kw)
        legs=batch_plan(**dict(BATCH,dry_run=False))
        fixture=dict(market_id="market-a",action="buy",side="yes",venue="sim",state="ack")
        self.assertEqual(set(reconcile_simulated(legs,[fixture]).values()),{"unknown"})
        row=dict(fixture,state="observed_fill",receipt="fixture-receipt",spent="2",filled_shares="4")
        self.assertEqual(reconcile_simulated(legs,[row])[legs[0][0]],"observed_fill")
        for rows in ([row,row],[dict(row,receipt=None)],[dict(row,venue="polymarket")]):
            with self.assertRaises(ProviderError):
                reconcile_simulated(legs,rows)

    def test_batch_reconciliation_has_wire_precision_and_uses_leg_bounds(self):
        from decimal import Inexact, Rounded, localcontext

        buy = "0.001234567890123456789"
        sell = "700.123456789012345679"
        partial = "700.123456789012345678"
        trades = [dict(TRADES[0], amount=buy), dict(TRADES[1], shares=sell)]
        legs = batch_plan(**dict(BATCH, trades=trades, dry_run=False))
        bought = dict(venue="sim", market_id="market-a", side="yes", action="buy",
                      state="observed_fill", receipt="receipt-buy", spent=buy,
                      filled_shares="0.003345678901234567891")
        sold = dict(venue="sim", market_id="market-b", side="no", action="sell",
                    state="observed_partial", receipt="receipt-sell", filled_shares=partial)
        with localcontext() as ctx:
            ctx.prec = 3
            ctx.traps[Inexact] = ctx.traps[Rounded] = True
            self.assertEqual(list(reconcile_simulated(legs, [sold, bought]).values()),
                             ["observed_fill", "observed_partial"])
            self.assertEqual(reconcile_simulated(legs, [
                dict(sold, filled_shares=sell, state="observed_fill")
            ])[legs[1][0]], "observed_fill")
            for row in (dict(bought, spent="0.001234567890123456790"),
                        dict(sold, filled_shares="700.123456789012345680"),
                        dict(sold, filled_shares=sell),
                        dict(bought, filled_shares="1e-9"), dict(sold, filled_shares="0"),
                        dict(sold, filled_shares=0.25), dict(sold, filled_shares="1"*101)):
                with self.subTest(row=row), self.assertRaises(ProviderError) as err:
                    reconcile_simulated(legs, [row])
                self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_r08_batch_mixed_partial_rejected_and_missing(self):
        third = dict(market_id="market-c", action="buy", side="no", amount="1")
        legs = batch_plan(**dict(BATCH, dry_run=False, trades=[*TRADES, third]))
        partial = dict(market_id="market-b", action="sell", side="no", venue="sim",
                       state="observed_partial", receipt="receipt-b", filled_shares="1.25")
        rejected = dict(market_id="market-a", action="buy", side="yes", venue="sim", state="rejected")
        self.assertEqual(list(reconcile_simulated(legs, [partial, rejected]).values()),
                         ["rejected", "observed_partial", "unknown"])
        for bad in (dict(partial, filled_shares="3.25"), dict(partial, filled_shares="3.26"),
                    dict(partial, spent="1"), dict(partial, state="observed_fill"),
                    dict(partial, market_id=[]), dict(partial, state="ack")):
            with self.subTest(bad=bad), self.assertRaises(ProviderError):
                reconcile_simulated(legs, [bad])

    def test_r08_batch_rejects_preview_receipts_duplicate_keys_and_receipts(self):
        preview = batch_plan(**BATCH)
        with self.assertRaises(ProviderError):
            reconcile_simulated(preview, [])
        legs = batch_plan(**dict(BATCH, dry_run=False))
        with self.assertRaises(ProviderError):
            batch_wire([legs[0], legs[0]], dry_run=False)
        with self.assertRaises(ProviderError):
            batch_wire([(legs[1][0], legs[0][1]), legs[1]], dry_run=False)
        first = dict(market_id="market-a", action="buy", side="yes", venue="sim",
                     state="observed_partial", receipt="same", spent="1", filled_shares="2")
        second = dict(market_id="market-b", action="sell", side="no", venue="sim",
                      state="observed_partial", receipt="same", filled_shares="1")
        with self.assertRaises(ProviderError):
            reconcile_simulated(legs, [first, second])
        with self.assertRaises(ProviderError):
            reconcile_simulated(legs, [dict(first, spent="2.01")])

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

    def test_fixture_batch_binds_journal_after_restart_without_resolving_attempt(self):
        legs, operations = self._fixture_checkpoints()
        reopened = Journal(self.root, "orders-fixture")
        buy, sell = operations
        statuses = [reopened.operation_status(op) for op in operations.values()]
        first = self._fixture_buy()
        second = dict(market_id="market-b", action="sell", side="no", venue="sim",
                      state="observed_partial", receipt="receipt-sell", filled_shares="1.25")
        result = reconcile_simulated_checkpoints(legs, [second, first], journal=reopened,
                                                operations=operations)
        self.assertEqual(result, {
            buy: {"fixture_observation": "observed_fill", "journal_state": "AMBIGUOUS"},
            sell: {"fixture_observation": "observed_partial", "journal_state": "AMBIGUOUS"},
        })
        self.assertEqual([reopened.operation_status(op) for op in operations.values()], statuses)
        self.assertEqual(reconcile_simulated_checkpoints(
            legs, [], journal=reopened, operations={}
        )[buy], {"fixture_observation": "unknown", "journal_state": None})
        ack = dict(market_id="market-a", action="buy", side="yes", venue="sim", state="ack")
        self.assertEqual(reconcile_simulated_checkpoints(
            legs, [ack], journal=reopened, operations=operations
        )[buy], {"fixture_observation": "unknown", "journal_state": "AMBIGUOUS"})

    def test_fixture_batch_rejects_missing_or_swapped_receipts_and_checkpoints(self):
        legs, operations = self._fixture_checkpoints()
        buy, sell = operations
        variants = [
            (self._fixture_buy(receipt="unknown"), operations, self.journal),
            (self._fixture_buy(receipt="receipt-sell"), operations, self.journal),
            (self._fixture_buy(), {sell: operations[sell]}, self.journal),
            (self._fixture_buy(), {buy: operations[sell], sell: operations[buy]}, self.journal),
            (self._fixture_buy(), {buy: operations[buy], sell: operations[buy]}, self.journal),
            (self._fixture_buy(), operations, Journal(self.root, "other-account")),
        ]
        for n, (row, bindings, journal) in enumerate(variants):
            with self.subTest(case=n), self.assertRaises(ProviderError) as err:
                reconcile_simulated_checkpoints(legs, [row], journal=journal, operations=bindings)
            self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_fixture_batch_requires_both_exact_request_key_and_wire_digest(self):
        legs = batch_plan(**dict(BATCH, dry_run=False))
        key, order = legs[0]
        intent = sha256(order.wire()).hexdigest()
        receipt = sha256(b"simmer-sim-trade:receipt-buy").hexdigest()
        for stored_key, stored_intent in (("other-fixture-key", intent), (key, "1"*64)):
            with tempfile.TemporaryDirectory() as isolated:
                journal = Journal(isolated, "orders-fixture", create=True)
                self._assert_fixture_intent_mismatch(journal, legs, key, stored_key, stored_intent, receipt)

    def _assert_fixture_intent_mismatch(self, journal, legs, key, stored_key, stored_intent, receipt):
        op = journal.prepare(stored_key, stored_intent, venue="sim")
        self.assertTrue(journal.claim_sim_attempt(op, stored_intent))
        self.assertTrue(journal.bind_sim_acknowledgement(op, stored_intent, receipt))
        with self.subTest(stored_key=stored_key), self.assertRaises(ProviderError) as err:
            reconcile_simulated_checkpoints(legs, [self._fixture_buy()], journal=journal,
                                            operations={key: op})
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_fixture_batch_rejection_needs_recorded_verdict_and_cannot_override_it(self):
        legs, operations = self._fixture_checkpoints()
        op = next(iter(operations.values()))
        row = dict(market_id="market-a", action="buy", side="yes", venue="sim", state="rejected")
        with self.assertRaises(ProviderError):
            reconcile_simulated_checkpoints(legs, [row], journal=self.journal, operations=operations)
        self.journal.reconcile(op, verdict="REJECTED", observation_hash="3"*64)
        result = reconcile_simulated_checkpoints(legs, [row], journal=self.journal, operations=operations)
        self.assertEqual(next(iter(result.values())),
                         {"fixture_observation": "rejected", "journal_state": "REJECTED"})
        with self.assertRaises(ProviderError):
            reconcile_simulated_checkpoints(legs, [self._fixture_buy()], journal=self.journal,
                                            operations=operations)

    def test_fixture_batch_binds_receipt_after_consumption_and_refuses_conflicted_receipts(self):
        legs, operations = self._fixture_checkpoints(consume=False)
        key, order = legs[0]
        op = operations[key]
        intent = sha256(order.wire()).hexdigest()
        receipt = sha256(b"simmer-sim-trade:receipt-buy").hexdigest()
        for phase in ("prepared", "consumed", "conflicted"):
            if phase == "consumed":
                self.assertTrue(self.journal.claim_sim_attempt(op, intent))
            if phase == "conflicted":
                self.assertTrue(self.journal.bind_sim_acknowledgement(op, intent, receipt))
                self.assertFalse(self.journal.bind_sim_acknowledgement(op, intent, "5"*64))
            with self.subTest(phase=phase), self.assertRaises(ProviderError):
                reconcile_simulated_checkpoints(legs, [self._fixture_buy()], journal=self.journal,
                                                operations=operations)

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

    def test_fixture_batch_accounting_reuses_exact_lifecycle_for_buy_and_partial_sell(self):
        legs, operations, rows, ledger = self._fixture_accounting_inputs()
        reopened = Journal(self.root, "orders-fixture")
        with localcontext() as ctx:
            ctx.prec = 1
            ctx.Emax, ctx.Emin = 1, -1
            result = reconcile_simulated_accounting(legs, rows, journal=reopened,
                                                    operations=operations, ledger=ledger)
        buy, sell = result.values()
        self.assertEqual((buy["fixture_accounting"].cash_delta_sim, buy["fixture_accounting"].fee_sim,
                          buy["fixture_accounting"].complete_request), ("-2", "0.125", True))
        self.assertEqual((sell["fixture_accounting"].cash_delta_sim, sell["fixture_accounting"].fee_sim,
                          sell["fixture_accounting"].position_after,
                          sell["fixture_accounting"].complete_request), ("0.6", "0.1", "2", False))
        self.assertEqual({x["journal_state"] for x in result.values()}, {"AMBIGUOUS"})
        self.assertEqual([reopened.operation_status(o)["status"] for o in operations.values()],
                         ["AMBIGUOUS", "AMBIGUOUS"])

    def test_fixture_batch_accounting_refuses_mismatches_and_unknown_ledger_entries(self):
        legs, operations, rows, ledger = self._fixture_accounting_inputs()
        buy, sell = (key for key, _ in legs)
        base = ledger[buy]
        for n, corrupt in enumerate((
            replace(base, binding=replace(base.binding, operation_id=operations[sell])),
            replace(base, binding=replace(base.binding, scope="other-tenant")),
            replace(base, fee_sim=None),
            replace(base, ledger_occurrences=2),
            replace(base, balance_after="8.01"),
            replace(base, shares="3", position_after="3"),  # Internally consistent but different fill.
            replace(base, execution_status="partial"),
        )):
            with self.subTest(case=n), self.assertRaises(ProviderError) as err:
                reconcile_simulated_accounting(legs, rows, journal=self.journal,
                                                operations=operations, ledger={buy: corrupt})
            self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        with self.assertRaises(ProviderError):
            reconcile_simulated_accounting(legs, rows[1:], journal=self.journal,
                                            operations=operations, ledger=ledger)
        with self.assertRaises(ProviderError):
            reconcile_simulated_accounting(legs, rows, journal=self.journal,
                                            operations=operations, ledger={"wrong-leg": base})
        result = reconcile_simulated_accounting(legs, rows[1:], journal=self.journal,
                                                operations=operations, ledger={buy: base})
        self.assertIsNone(result[sell]["fixture_accounting"])
        self.assertEqual(result[sell]["fixture_observation"], "unknown")

    def test_fixture_batch_partial_buy_net_cash_matches_receipt_and_excludes_overbudget(self):
        legs, operations, rows, ledger = self._fixture_accounting_inputs()
        key = legs[0][0]
        row = dict(rows[1], spent="1.75", state="observed_partial")
        observation = replace(ledger[key], gross_sim="1.625", balance_after="8.25",
                              execution_status="partial")
        result = reconcile_simulated_accounting(legs, [row], journal=self.journal,
                                                operations=operations, ledger={key: observation})
        self.assertEqual(result[key]["fixture_accounting"].cash_delta_sim, "-1.75")
        for bad in (replace(observation, fee_sim="0.5", balance_after="7.875"),
                    replace(observation, fee_sim="0.25", balance_after="8.125")):
            with self.subTest(fee=bad.fee_sim), self.assertRaises(ProviderError) as err:
                reconcile_simulated_accounting(legs, [row], journal=self.journal,
                                                operations=operations, ledger={key: bad})
            self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_nonatomic_mixed_accounting_survives_restart_without_retry_or_rollback(self):
        legs = batch_plan(**dict(BATCH, dry_run=False, trades=[
            *TRADES,
            dict(market_id="market-rejected", action="buy", side="no", amount="1"),
            dict(market_id="market-unobserved", action="sell", side="yes", shares="1"),
        ]))
        operations, digests = {}, {}
        buy, partial, rejected, missing = (key for key, _ in legs)
        receipt_by_leg = {buy: "fixture-buy", partial: "fixture-partial"}
        for key, order in legs:
            digests[key] = sha256(order.wire()).hexdigest()
            operations[key] = self.journal.prepare(key, digests[key], venue="sim")
            self.assertTrue(self.journal.claim_sim_attempt(operations[key], digests[key]))
            if key in receipt_by_leg:
                receipt = sha256(("simmer-sim-trade:" + receipt_by_leg[key]).encode()).hexdigest()
                self.assertTrue(self.journal.bind_sim_acknowledgement(
                    operations[key], digests[key], receipt))
        self.journal.reconcile(operations[rejected], verdict="REJECTED", observation_hash="3"*64)
        rows = [
            dict(market_id="market-rejected", venue="sim", action="buy", side="no", state="rejected"),
            dict(market_id="market-b", venue="sim", action="sell", side="no",
                 state="observed_partial", receipt=receipt_by_leg[partial], filled_shares="1.25"),
            self._fixture_buy(receipt=receipt_by_leg[buy]),
        ]
        ledger = {}
        for (key, order), fields in zip(legs[:2], (
            ("4", "1.875", "0.125", "0", "4", "10", "8"),
            ("1.25", "0.7", "0.1", "3.25", "2", "8", "8.6"),
        )):
            pin = FillBinding(self.journal.scope, operations[key], digests[key], receipt_by_leg[key])
            ledger[key] = FillObservation(pin, "sim", order.market, order.side, order.action,
                                          *fields, "1"*64, "filled" if key == buy else "partial", 1)

        reopened = Journal(self.root, "orders-fixture")
        before = {key: reopened.operation_status(op) for key, op in operations.items()}
        result = reconcile_simulated_accounting(legs, rows, journal=reopened,
                                                operations=operations, ledger=ledger)
        self.assertEqual(list(result), [buy, partial, rejected, missing])
        self.assertEqual(result[rejected], {"fixture_observation": "rejected",
                                          "journal_state": "REJECTED", "fixture_accounting": None})
        self.assertEqual(result[missing], {"fixture_observation": "unknown",
                                         "journal_state": "AMBIGUOUS", "fixture_accounting": None})
        full, residual = (result[k]["fixture_accounting"] for k in (buy, partial))
        self.assertEqual((full.cash_delta_sim, full.position_after, full.complete_request), ("-2", "4", True))
        self.assertEqual((residual.cash_delta_sim, residual.position_after, residual.complete_request),
                         ("0.6", "2", False))
        self.assertEqual(result, reconcile_simulated_accounting(
            legs, rows[::-1], journal=reopened, operations=operations, ledger=ledger))
        for key, op in operations.items():
            self.assertFalse(reopened.claim_sim_attempt(op, digests[key]))
            self.assertEqual(reopened.operation_status(op), before[key])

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
          "--evidence-dir",str(self.root),"--build-sha","1"*40,"--journal-dir",str(self.root),
          "--journal-scope","orders-fixture","--orders-fixture"],
          env={"PYTHONPATH":str(root/"src")})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read,write):
                    async with ClientSession(read,write) as client:
                        await client.initialize()
                        self.assertEqual(len(await self.names(client)),5)
                        cancel=dict(order_ref=order["ref"],venue="sim",dry_run=True,idempotency_key=KEY)
                        for name,args in [("sm_get_orders_open",{}),("sm_sim_batch",BATCH),
                                          ("sm_delete_orders_order_id",cancel)]:
                            x=await client.call_tool(name,args)
                            self.assertFalse(x.is_error,x.structured_content)
                            self.assertEqual(x.structured_content["provenance"],"fixture")
                        for name,args,code in [
                              ("sm_delete_orders",{"review_ref":"fixture"},"POLICY_DENIED"),
                              ("sm_delete_markets_market_id_orders",{"review_ref":"fixture"},"POLICY_DENIED"),
                              ("sm_delete_orders_order_id",dict(cancel,dry_run=False),"BLOCKED_PROVIDER_CONTRACT"),
                              ("sm_sim_batch",dict(BATCH,dry_run=False),"BLOCKED_AUTHORIZATION")]:
                            x=await client.call_tool(name,args)
                            self.assertTrue(x.is_error,x.structured_content)
                            self.assertEqual(x.structured_content["error"]["code"],code)
        anyio.run(verify)

    @staticmethod
    async def names(client):
        return {t.name for t in (await client.list_tools()).tools if t.name.startswith(
            ("sm_sim_batch","sm_delete_","sm_get_orders_open"))}
