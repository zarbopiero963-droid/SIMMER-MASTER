import unittest
from dataclasses import replace
from unittest.mock import patch

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account
from simmer_master.multiprovider.sx_v3_order_fixture import (
    SingleBinding, observe_cancel_ack, observe_create_ack, reconcile_fixture,
)
from simmer_master.multiprovider.sx_v3_read import TORONTO
from simmer_master.multiprovider.sx_safe import TORONTO_CHAIN_ID


USER, WALLET, MARKET = ("0x" + "1" * 40, "0x" + "2" * 40, "0x" + "3" * 64)
ACCOUNT = Account(TORONTO, "test-account", "portfolio", "USDC")
BINDING = SingleBinding(ACCOUNT, TORONTO_CHAIN_ID, "intent", "client-id", "order-1",
                        MARKET, USER, WALLET, True, 100, "GTC", False, 10, 5)
V1 = "2026-12-20T09:00:00Z"
V2 = "2026-12-20T09:00:01Z"
V3 = "2026-12-20T09:00:02Z"
IDENTITY = dict(marketHash=MARKET, userAddress=USER, wallet=WALLET,
                isBettingOutcomeOne=True, clientOrderId="client-id")


def order(status="ACTIVE", remaining=100, reason=None, **changes):
    return dict({**IDENTITY, "id": "order-1", "totalBetSize": "100", "remainingSize": str(remaining),
                 "status": status, "inactiveReason": reason, "updatedAt": V1}, **changes)


def fill(stake=50, status="LOCKED", suffix="1", **changes):
    return dict({**IDENTITY, "id": "fill-" + suffix, "orderId": "order-1", "tradeId": "trade-1",
                 "matchId": "match-" + suffix, "fillAmount": str(stake), "status": status,
                 "isMaker": True, "isParlay": False, "usedBetCredits": False, "updatedAt": V1}, **changes)


def reconcile(binding=BINDING, **overrides):
    args = dict(account=binding.account, intent_id=binding.intent_id, chain_id=binding.chain_id,
                observed=10, fresh_since=5, complete=True, order=order(), fills=[])
    args.update(overrides)
    return reconcile_fixture(binding, **args)


class TestSXOrderFixture(unittest.TestCase):
    def test_scoped_context_before_accepting_evidence(self):
        for args in (dict(account=replace(ACCOUNT, account="other")),
                     dict(account=replace(ACCOUNT, portfolio="other")),
                     dict(account=replace(ACCOUNT, currency="USD")),
                     dict(account=replace(ACCOUNT, profile=Profile("sx_bet", Environment.LIVE))),
                     dict(account=replace(ACCOUNT, profile=Profile("sim", Environment.SIM))),
                     dict(chain_id=4162), dict(intent_id="different")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                reconcile(**args)
        with self.assertRaises(ValueError):
            replace(BINDING, chain_id=4162)

    def test_no_transport_local_only(self):
        with patch("socket.socket", side_effect=AssertionError("network not allowed")):
            self.assertEqual(reconcile().state, "OPEN")

    def test_partial_match_then_lock_then_replay(self):
        first = reconcile(order=order(remaining=50), fills=[fill(status="MATCHED")])
        self.assertEqual((first.state, first.locked_or_settled_delta), ("OPEN", 0))
        second = reconcile(order=order(remaining=50), fills=[fill(updatedAt=V2)], observed=11,
                           previous=first.checkpoint)
        self.assertEqual(second.locked_or_settled_delta, 50)
        again = reconcile(order=order(remaining=50), fills=[fill(updatedAt=V2)], observed=11,
                          previous=second.checkpoint)
        self.assertEqual(again.locked_or_settled_delta, 0)
        self.assertEqual(reconcile(previous=second.checkpoint).state, "UNKNOWN")

    def test_ioc_no_liquidity_can_have_partial_fill(self):
        binding = replace(BINDING, tif="IOC")
        result = reconcile(binding, order=order("INACTIVE", 0, "NO_LIQUIDITY"),
                           fills=[fill(isMaker=False)])
        self.assertEqual((result.state, result.locked_or_settled_delta), ("TERMINAL_PARTIAL", 50))
        self.assertFalse(result.checkpoint.fills[0].maker)
        with self.assertRaises(ValueError):
            reconcile(binding)

    def test_fok_is_all_or_nothing(self):
        binding = replace(BINDING, tif="FOK")
        self.assertEqual(reconcile(binding, order=order("INACTIVE", 0, "NO_LIQUIDITY")).state,
                         "TERMINAL_ZERO")
        self.assertEqual(reconcile(binding, order=order("INACTIVE", 0, "NO_LIQUIDITY"),
                                   fills=[fill(isMaker=False)]).state, "CONFLICT")
        self.assertEqual(reconcile(binding, order=order("INACTIVE", 0, "FILLED"),
                                   fills=[fill(100, isMaker=False)]).state, "TERMINAL_FULL")

    def test_dust_is_not_an_extra_fill(self):
        row = order("INACTIVE", 0, "FILLED")
        result = reconcile(order=row, fills=[fill(95)])
        self.assertEqual((result.state, result.discarded_dust, result.locked_or_settled_delta),
                         ("TERMINAL_PARTIAL", 5, 95))
        self.assertEqual(reconcile(order=row, fills=[fill(90)]).state, "UNKNOWN")
        self.assertEqual(reconcile(order=row).state, "UNKNOWN")

    def test_ack_cannot_finalize_and_late_fill_is_reconciled(self):
        for group, reason in (("unconfirmed", ""), ("notCancelled", "CANCEL_PENDING"),
                              ("notCancelled", "CANCEL_AFTER_MATCH")):
            self.assertEqual(observe_cancel_ack("order-1", {group: [{"orderId": "order-1",
                                                                       "reason": reason}]}), "PENDING")
        self.assertEqual(observe_cancel_ack("order-1", {"cancelled": [{"orderId": "order-1"}]}),
                         "ACK_CANCELLED")
        self.assertEqual(reconcile(order=None).state, "UNKNOWN")
        terminal = order("INACTIVE", 0, "USER_REQUESTED")
        seen = reconcile(order=terminal, fills=[fill(status="MATCHED")])
        self.assertEqual((seen.state, seen.locked_or_settled_delta), ("AWAITING_LOCK", 0))
        late = reconcile(order=terminal, fills=[fill(updatedAt=V2)], observed=11, previous=seen.checkpoint)
        self.assertEqual((late.state, late.locked_or_settled_delta), ("TERMINAL_PARTIAL", 50))

    def test_mixed_create_ack_not_atomic_or_idempotency(self):
        matching = dict(orderId="order-1", clientOrderId="client-id", commandId="c",
                        status="SUBMITTED", outcome={"state": "FULLY_FILLED"})
        failure = dict(orderId="other", status="FAILED")
        self.assertEqual(observe_create_ack(BINDING, [failure, matching]), "ACK_FULLY_FILLED")
        self.assertEqual(observe_create_ack(BINDING, [dict(matching, outcome={"state": "TIMEOUT"})]),
                         "UNKNOWN")
        self.assertEqual(observe_create_ack(BINDING, [failure]), "UNKNOWN")
        with self.assertRaises(ValueError):
            observe_create_ack(BINDING, [matching, matching])

    def test_optional_client_order_tag_preserves_trusted_order_identity(self):
        binding = replace(BINDING, client_order_id=None)
        ack = dict(orderId="order-1", commandId="c", status="SUBMITTED")
        self.assertEqual(observe_create_ack(binding, [ack]), "SUBMITTED")
        self.assertEqual(observe_create_ack(BINDING, [ack]), "SUBMITTED")
        self.assertEqual(observe_create_ack(binding, [dict(ack, orderId="other")]), "UNKNOWN")
        with self.assertRaises(ValueError):
            observe_create_ack(binding, [dict(ack, clientOrderId="bad-tag")])
        row = order()
        row.pop("clientOrderId")
        self.assertEqual(reconcile(binding, order=row).state, "OPEN")

    def test_pnl_uses_net_refund_and_net_settlement_once(self):
        final = order("INACTIVE", 0, "FILLED")
        first = fill(100, status="SETTLED", ceRefundAmount="5", ceRefundFeeAmount="2",
                     settlement={"settleReturnAmount": "120", "settleFeeAmount": "3",
                                 "settleCeRefundAmount": "10"})
        a = reconcile(order=final, fills=[first])
        self.assertEqual((a.historical_settled_pnl_delta, a.pnl_complete), (25, True))
        b = reconcile(order=final, fills=[first], observed=11, previous=a.checkpoint)
        self.assertEqual((b.historical_settled_pnl_delta, b.locked_or_settled_delta), (0, 0))
        revised = dict(first, ceRefundAmount="6", updatedAt=V2)
        c = reconcile(order=final, fills=[revised], observed=12, previous=b.checkpoint)
        self.assertEqual(c.historical_settled_pnl_delta, 1)
        first.pop("ceRefundAmount")
        self.assertFalse(reconcile(order=final, fills=[first]).pnl_complete)

    def test_contradictions_missing_and_stale_observation_have_no_effect(self):
        a = reconcile(order=order(remaining=50), fills=[fill()])
        for args in (dict(complete=False), dict(observed=9), dict(fresh_since=11),
                     dict(order=None), dict(fills=None)):
            v = reconcile(previous=a.checkpoint, **args)
            self.assertEqual((v.state, v.locked_or_settled_delta, v.checkpoint),
                             ("UNKNOWN", 0, a.checkpoint))
        for observed, other in ((10, fill(status="MATCHED")), (11, fill(status="MATCHED")),
                                (11, fill(tradeId="new")), (11, None)):
            rows = [] if other is None else [other]
            v = reconcile(order=order(remaining=50), fills=rows, observed=observed, previous=a.checkpoint)
            self.assertEqual((v.state, v.checkpoint), ("CONFLICT", a.checkpoint))

    def test_not_matched_and_failed_cannot_move_money(self):
        row = order("INACTIVE", 0, "SYSTEM")
        first = reconcile(order=row, fills=[fill(status="MATCHED")])
        second = reconcile(order=row, fills=[fill(status="FAILED", updatedAt=V2)], observed=11,
                           previous=first.checkpoint)
        self.assertEqual((second.state, second.locked_or_settled_delta), ("TERMINAL_ZERO", 0))

    def test_terminal_reasons_are_v3_not_legacy_and_ack_never_changes_status(self):
        for reason in ("USER_REQUESTED", "EXPIRED", "NO_LIQUIDITY", "INSUFFICIENT_BALANCE",
                       "EVENT_LIFECYCLE", "MARKET_HALTED", "HEARTBEAT_TIMEOUT",
                       "POST_ONLY_WOULD_CROSS", "SYSTEM"):
            with self.subTest(reason=reason):
                value = reconcile(order=order("INACTIVE", 0, reason))
                self.assertEqual(value.state, "TERMINAL_ZERO")
                self.assertEqual(value.checkpoint.reason, reason)
        for reason in ("CANCEL_PENDING", "CANCEL_AFTER_MATCH", "CANCELLED", None):
            self.assertEqual(reconcile(order=order("INACTIVE", 0, reason)).state, "UNKNOWN")

    def test_provider_fill_revision_is_independent_of_arrival_time(self):
        final = order("INACTIVE", 0, "FILLED")
        row = fill(100, status="SETTLED", ceRefundAmount="15", updatedAt=V2,
                   settlement={"settleReturnAmount": "120"})
        seen = reconcile(order=final, fills=[row])
        def check(**changes):
            arrival = changes.pop("arrival", 11)
            return reconcile(order=final, fills=[dict(row, **changes)], observed=arrival,
                             previous=seen.checkpoint)
        for version in (V1, None, "corrupt", "2026-12-20T09:00:05",
                        "2026-12-20T09:00:05.0000001Z"):
            r = check(ceRefundAmount="5", updatedAt=version)
            self.assertEqual((r.state, r.historical_settled_pnl_delta, r.checkpoint),
                             ("UNKNOWN", 0, seen.checkpoint))
        equiv = "2026-12-20T10:00:01+01:00"
        conflict = check(ceRefundAmount="5", updatedAt=equiv)
        self.assertEqual((conflict.state, conflict.historical_settled_pnl_delta), ("CONFLICT", 0))
        conflict = check(ceRefundFeeAmount="1", updatedAt=equiv)
        self.assertEqual((conflict.state, conflict.checkpoint), ("CONFLICT", seen.checkpoint))
        replay = check(updatedAt=equiv)
        self.assertEqual((replay.state, replay.historical_settled_pnl_delta), ("TERMINAL_FULL", 0))
        revised = check(ceRefundAmount="16", updatedAt=V3)
        self.assertEqual(revised.historical_settled_pnl_delta, 1)
        replay = reconcile(order=final, fills=[dict(row, ceRefundAmount="16", updatedAt=V3)],
                           observed=12, previous=revised.checkpoint)
        self.assertEqual(replay.historical_settled_pnl_delta, 0)
        row.pop("updatedAt")
        self.assertEqual(reconcile(order=final, fills=[row]).state, "UNKNOWN")

    def test_provider_order_revision_is_independent_of_arrival_time(self):
        seen = reconcile(order=order(updatedAt=V2))
        for version in (V1, None, "2026-12-20T10:00:01"):
            result = reconcile(order=order("INACTIVE", 0, "USER_REQUESTED", updatedAt=version),
                               observed=11, previous=seen.checkpoint)
            self.assertEqual((result.state, result.checkpoint), ("UNKNOWN", seen.checkpoint))
        same = reconcile(order=order("INACTIVE", 0, "USER_REQUESTED",
                                     updatedAt="2026-12-20T10:00:01+01:00"),
                         observed=11, previous=seen.checkpoint)
        self.assertEqual((same.state, same.checkpoint), ("CONFLICT", seen.checkpoint))
        confirmed = reconcile(order=order("INACTIVE", 0, "USER_REQUESTED", updatedAt=V3),
                              observed=11, previous=seen.checkpoint)
        self.assertEqual(confirmed.state, "TERMINAL_ZERO")
        row = order()
        row.pop("updatedAt")
        self.assertEqual(reconcile(order=row).state, "UNKNOWN")

    def test_ioc_fok_only_taker_but_gtc_can_fill_either_role(self):
        for tif in ("IOC", "FOK"):
            with self.subTest(tif=tif), self.assertRaises(ValueError):
                reconcile(replace(BINDING, tif=tif),
                          order=order("INACTIVE", 0, "FILLED"),
                          fills=[fill(100, isMaker=True)])
        for maker in (True, False):
            with self.subTest(maker=maker):
                self.assertEqual(reconcile(order=order(remaining=50),
                                           fills=[fill(isMaker=maker)]).state, "OPEN")

    def test_illegal_wire_values_and_wrong_surface_rejected(self):
        for value in (fill(fillAmount="1.0"), fill(fillAmount=50), fill(isMaker=0),
                      fill(isParlay=True), fill(usedBetCredits=True), fill(clientOrderId=None),
                      fill(marketHash="wrong"), fill(wallet="wrong"), fill(orderId="different")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reconcile(fills=[value])
        with self.assertRaises(ValueError):
            reconcile(fills=[fill(), fill()])
        with self.assertRaises(ValueError):
            reconcile(order=order("FILLED"))
        with self.assertRaises(ValueError):
            reconcile(replace(BINDING, post_only=True), fills=[fill(isMaker=False)])
        with self.assertRaises(ValueError):
            replace(BINDING, tif="IOC", post_only=True)


if __name__ == "__main__":
    unittest.main()
