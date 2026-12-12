from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import unittest

from simmer_master.execution.sim_lifecycle import FillBinding
from simmer_master.execution.sim_order import Order
from simmer_master.execution.sim_receipt import SimExecutionEvidence, compare_sim_receipt
from simmer_master.portfolio import safe_position_ref
from simmer_master.settlement_sim import ObservedSimAccounting, SimAccountingSnapshot
from simmer_master.sim_monetary_units import Amount, Denomination, Unit


def scenario(action="buy"):
    buy = action == "buy"
    order = Order.parse({"market_id":"market-a", "venue":"sim", "dry_run":False,
        "action":action, "side":"yes", "idempotency_key":"test-key-00000001",
        ("amount" if buy else "shares"):("1.1" if buy else "4")})
    digest = sha256(order.wire()).hexdigest()
    pin = "agent-a"
    expected = FillBinding(pin, "op_" + "1"*32, digest, "trade-1")
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    instant = lambda i: now + timedelta(seconds=i)
    pos = safe_position_ref(pin,"market-a","yes")
    scope = sha256(("sim/local/v1:" + pin).encode()).hexdigest()

    def snap(t, balance, holding):
        b = Amount.from_decimal(balance, Denomination(Unit.SIM))
        h = Amount.from_decimal(holding, Denomination(Unit.OUTCOME_SHARES, pos))
        return ObservedSimAccounting(digest, instant(t), instant(t+1), instant(t+2),
            SimAccountingSnapshot(scope,pos,b,h), False)

    receipt = SimExecutionEvidence(pin,"trade-1","sim","market-a","yes",action,
        "filled" if buy else "partial","2","1","0.1","0.5","a"*64)
    return order, dict(expected=expected, receipt=receipt,
        ledger=replace(receipt, evidence_sha256="b"*64), ledger_occurrences=1,
        before=snap(0,"10","0" if buy else "4"),
        after=snap(5,"8.9" if buy else "10.9","2"),
        attempt_started_utc=instant(3), attempt_finished_utc=instant(4))


class ReceiptAccountingTest(unittest.TestCase):
    def test_buy_and_partial_sell_match_without_certifying_provider(self):
        for action, expected_delta, complete in (("buy","-1.1",True),("sell","0.9",False)):
            with self.subTest(action=action):
                order, kwargs = scenario(action)
                result = compare_sim_receipt(order, **kwargs)
                self.assertEqual(result.status, "ACCOUNTING_MATCH")
                self.assertEqual(result.fill.cash_delta_sim, expected_delta)
                self.assertEqual(result.fill.complete_request, complete)
                self.assertEqual(result.receipt_sha256, "a"*64)
                self.assertEqual(result.ledger_sha256, "b"*64)

    def test_unqualified_evidence_blocks(self):
        order, data = scenario()
        r, l, b, a = (data[key] for key in ("receipt","ledger","before","after"))
        changes = (
            ({"expected":replace(data["expected"], scope="agent misplaced")},"order_scope"),
            ({"expected":replace(data["expected"], scope="agént")},"order_scope"),
            ({"receipt":None},"receipt_or_ledger_missing"),
            ({"ledger_occurrences":2},"ledger_not_unique"),
            ({"ledger_occurrences":True},"ledger_not_unique"),
            ({"ledger":replace(l,scope="agent-b")},"receipt_or_ledger_scope"),
            ({"ledger":replace(l,venue="polymarket")},"receipt_or_ledger_scope"),
            ({"ledger":replace(l,market="market-b")},"receipt_or_ledger_scope"),
            ({"ledger":replace(l,side="no")},"receipt_or_ledger_scope"),
            ({"ledger":replace(l,action="sell")},"receipt_or_ledger_scope"),
            ({"ledger":replace(l,trade_id="another")},"receipt_or_ledger_scope"),
            ({"ledger":replace(l,status="submitted")},"execution_not_observed"),
            ({"ledger":replace(l,shares="3")},"receipt_ledger_disagree"),
            ({"ledger":replace(l,gross_sim="0.9")},"receipt_ledger_disagree"),
            ({"ledger":replace(l,charged_fee_sim=None)},"execution_amount_missing_or_invalid"),
            ({"ledger":replace(l,fill_price=None)},"execution_amount_missing_or_invalid"),
            ({"ledger":replace(l,charged_fee_sim="0")},"receipt_ledger_disagree"),
            ({"ledger":replace(l,evidence_sha256=r.evidence_sha256)},"separate_ledger_evidence_missing"),
            ({"receipt":replace(r, fill_price="0.4"),"ledger":replace(l,fill_price="0.4")},
                "execution_price_convention_unqualified"),
            ({"before":replace(b,fixture=True)},"scoped_nonfixture_snapshots_missing"),
            ({"after":replace(a,snapshot=replace(a.snapshot,holding=None))},"snapshot_or_fill_mismatch"),
            ({"after":replace(a,snapshot=replace(a.snapshot,balance=b.snapshot.balance))},"snapshot_or_fill_mismatch"),
            ({"after":replace(a,snapshot=replace(a.snapshot,scope_sha256="d"*64))},"snapshot_or_fill_mismatch"),
            ({"after":replace(a,started_utc=b.started_utc)},"snapshot_time_bounds"),
        )
        for params, reason in changes:
            with self.subTest(params=params):
                result = compare_sim_receipt(order, **(data | params))
                self.assertEqual(result.status, "BLOCKED")
                self.assertEqual(result.reason, reason)
                self.assertIsNone(result.fill)


    def test_rounded_historical_style_price_is_not_silently_matched(self):
        order, data = scenario()
        # Historical-style SIM numbers used as fixture only. Rounded display
        # price has no qualified error bound and does not prove a bad receipt.
        fields = {"shares": "10.00234065", "gross_sim": "9.99999046",
                  "fill_price": "0.99976796", "charged_fee_sim": "0"}
        data["receipt"] = replace(data["receipt"], **fields)
        data["ledger"] = replace(data["ledger"], **fields)
        result = compare_sim_receipt(order, **data)
        self.assertEqual((result.status, result.reason),
                         ("BLOCKED", "execution_price_convention_unqualified"))
        self.assertIsNone(result.fill)
