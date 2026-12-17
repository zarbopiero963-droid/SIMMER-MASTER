"""102-B: persistent SIM order reconciliation (OFFLINE / FIXTURE evidence only).

Every test runs on the fixture read lane: a CONFERMATO here is offline
evidence, never provider certification (issue #102, criterion 14).
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import httpx

from pr07_portfolio_runtime_test import Fixture, KEY, PIN
from simmer_master.execution.sim_order import (AmbiguousOrder, Order, ProviderSimPost, SimOrders)
from simmer_master.mcp_stdio import EvidenceStore
from simmer_master.portfolio import PortfolioReads
from simmer_master.rest_reads import HttpResponse
from simmer_master.sim_reconciliation import SimReconciler
from simmer_master.storage.journal import Journal

MARKET = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def stamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def trade_ref(tid):
    return hashlib.sha256(("simmer-sim-trade:" + tid).encode("ascii")).hexdigest()


class World:
    """Fixture SIM account: balance, positions and an append-only ledger."""

    def __init__(self, root):
        self.f = Fixture()
        self.now = T0
        self.f.portfolio = PortfolioReads(self.f.reads, clock=self.tick)
        self.balance = "1000"
        self.holdings = {}
        self.ledger = []
        self.truncate = False
        self.f.payloads["/api/sdk/portfolio"] = lambda q: {"sim": {"balance": float(self.balance)}}
        # One row per market, as the provider lists it; an unlisted side is absent.
        self.f.payloads["/api/sdk/positions"] = lambda q: {"positions": [
            dict(market_id=m, venue="sim", agent_id=PIN,
                 shares_yes=float(self.holdings.get((m, "yes"), 0)),
                 shares_no=float(self.holdings.get((m, "no"), 0)))
            for m in sorted({m for m, _ in self.holdings})]}
        self.f.payloads["/api/sdk/trades"] = self.trades
        self.journal = Journal(root, PIN, create=True)
        (root / "evidence").mkdir(mode=0o700)
        self.evidence = EvidenceStore(root / "evidence", "1" * 40)
        self.reconciler = SimReconciler(journal=self.journal, evidence=self.evidence,
                                        portfolio=self.f.portfolio)

    def tick(self):
        value, self.now = self.now, self.now + timedelta(seconds=1)
        return value

    def trades(self, q):
        def at(text):
            return datetime.fromisoformat(text.replace("Z", "+00:00"))
        rows = [r for r in self.ledger
                if ("market_id" not in q or r["market_id"] == q["market_id"][0])
                and ("since" not in q or at(q["since"][0]) <= at(r["created_at"]) <= at(q["until"][0]))]
        off, lim = int(q["offset"][0]), int(q["limit"][0])
        return {"trades": rows[off:off + lim],
                "total_count": len(rows) + (1 if self.truncate else 0)}

    def row(self, tid, *, market=MARKET, side="yes", action="buy", shares="20", cost="10", at=None, **extra):
        row = dict(id=tid, venue="sim", agent_id=PIN, market_id=market, side=side, action=action,
                   shares=float(shares), cost=float(cost), created_at=stamp(at or self.now), **extra)
        self.ledger.append(row)
        return row

    def attempt(self, key, *, action="buy", quantity="10", side="yes", market=MARKET, reference="ack",
                trade_id=None, before=True, kept=True):
        field = "amount" if action == "buy" else "shares"
        intent = Order.parse({"market_id": market, "side": side, "action": action, "venue": "sim",
                              "dry_run": False, "idempotency_key": key, field: quantity})
        sha = hashlib.sha256(intent.wire()).hexdigest()
        op = self.journal.prepare(intent.key, sha, venue="sim")
        if before:
            self.reconciler.before_claim(op, intent)
        self.assertTrue(self.journal.claim_sim_attempt(op, sha))
        if trade_id is not None and reference == "ack":
            self.assertTrue(self.journal.bind_sim_acknowledgement(op, sha, trade_ref(trade_id)))
        elif trade_id is not None and reference == "uncertain":
            self.assertEqual(self.journal.record_sim_uncertain_receipt(op, sha, trade_ref(trade_id)), kept)
        return op, intent

    def fill(self, tid, *, side="yes", action="buy", shares="20", cost="10", market=MARKET, fee="0"):
        """The fixture provider executes: balance, position and ledger move together."""
        from decimal import Decimal
        sign = 1 if action == "buy" else -1
        self.balance = str(Decimal(self.balance) - sign * Decimal(cost) - Decimal(fee))
        held = Decimal(self.holdings.get((market, side), "0")) + sign * Decimal(shares)
        self.holdings[(market, side)] = str(held)
        return self.row(tid, market=market, side=side, action=action, shares=shares, cost=cost)


class SimReconciliationTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.w = World(self.root)
        self.w.assertTrue, self.w.assertEqual = self.assertTrue, self.assertEqual

    def status(self, op):
        return self.w.journal.operation_status(op)["status"]

    # Criterion 1, 3, 5, 9: INVIATO -> CONFERMATO, persistent, from history only.
    def test_sent_order_is_confirmed_from_history_and_survives_restart(self):
        op, intent = self.w.attempt("reconcile-key-0001", trade_id="t-1")
        self.w.fill("t-1")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.journal_status, result.reference, result.reason, result.lane),
                         ("CONFERMATO", "CONFIRMED", "ACKNOWLEDGED", "CONFIRMED", "fixture"))
        self.assertFalse(result.retry_permitted)
        self.assertEqual((result.fill.gross_sim, result.fill.fee_sim, result.fill.cash_delta_sim,
                          result.fill.position_after, result.fill.complete_request),
                         ("10", "0", "-10", "20", True))
        self.assertEqual(result.record["evidence_class"], "local_sim_reconciliation_fixture")
        self.assertEqual(result.record["position_basis"], ["complete_ledger", "snapshot"])
        self.assertEqual(result.record["derived_avg_price"]["label"], "DERIVED")
        self.assertEqual(self.status(op), "CONFIRMED")
        # Restart: a new journal/evidence/reconciler reports the recorded result without reads.
        journal = Journal(self.root, PIN)
        evidence = EvidenceStore(self.root / "evidence", "2" * 40, create=False)
        again = SimReconciler(journal=journal, evidence=evidence, portfolio=self.w.f.portfolio)
        calls = len(self.w.f.calls)
        recorded = again.reconcile(op, intent)
        self.assertEqual((recorded.state, recorded.reason, recorded.evidence_digest),
                         ("CONFERMATO", "RECORDED", result.evidence_digest))
        self.assertEqual(recorded.record["fill_digest"], result.evidence_digest)
        self.assertEqual(len(self.w.f.calls), calls)

    # Criterion 2: ESITO INCERTO -> CONFERMATO through the reference kept from the response.
    def test_uncertain_order_with_kept_reference_is_confirmed(self):
        op, intent = self.w.attempt("reconcile-key-0002", reference="uncertain", trade_id="t-2")
        self.w.fill("t-2")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reference), ("CONFERMATO", "UNCERTAIN"))
        self.assertEqual(self.status(op), "CONFIRMED")

    # Criterion 4, 7: no reference -> unresolved; a lookalike row is never proof.
    def test_uncertain_order_without_reference_stays_unresolved(self):
        op, intent = self.w.attempt("reconcile-key-0003", reference=None)
        self.w.fill("lookalike")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason, result.fill),
                         ("ESITO_INCERTO", "NO_UNIQUE_PROVIDER_REFERENCE", None))
        self.assertEqual(self.status(op), "AMBIGUOUS")

    def test_prepared_attempt_is_reported_as_not_dispatched(self):
        intent = Order.parse({"market_id": MARKET, "side": "yes", "action": "buy", "venue": "sim",
                              "dry_run": False, "idempotency_key": "reconcile-key-0004", "amount": "10"})
        op = self.w.journal.prepare(intent.key, hashlib.sha256(intent.wire()).hexdigest(), venue="sim")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("RIFIUTATO", "NOT_DISPATCHED"))
        self.assertEqual(self.w.f.calls, [])

    # Criterion 12: delayed history, then confirmation; repeated reconciliation.
    def test_delayed_history_then_confirmation_and_repeated_reconciliation(self):
        op, intent = self.w.attempt("reconcile-key-0005", trade_id="t-5")
        first = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((first.state, first.reason), ("INVIATO", "NOT_OBSERVED_IN_HISTORY"))
        self.assertEqual(self.status(op), "AMBIGUOUS")
        self.w.fill("t-5")
        second = self.w.reconciler.reconcile(op, intent)
        self.assertEqual(second.state, "CONFERMATO")
        third = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((third.state, third.reason, third.evidence_digest),
                         ("CONFERMATO", "RECORDED", second.evidence_digest))

    # Criterion 12: pagination over a long ledger; an incomplete ledger never confirms.
    def test_paginated_history_and_incomplete_history(self):
        for i in range(450):
            self.w.row(f"old-{i}", side="no", shares="1", cost="0.5", at=T0 - timedelta(days=1))
        self.w.holdings[(MARKET, "no")] = "450"
        op, intent = self.w.attempt("reconcile-key-0006", trade_id="t-6")
        self.w.fill("t-6")
        self.w.truncate = True
        incomplete = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((incomplete.state, incomplete.reason), ("INVIATO", "HISTORY_INCOMPLETE"))
        self.w.truncate = False
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual(result.state, "CONFERMATO")
        self.assertEqual(result.record["ledger"]["market_rows"], 451)

    # Criterion 6, 8, 12: a partial fill is confirmed as partial, never topped up.
    def test_partial_fill_is_confirmed_as_partial(self):
        op, intent = self.w.attempt("reconcile-key-0007", trade_id="t-7")
        self.w.fill("t-7", shares="12", cost="6")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.observation.execution_status, result.fill.complete_request),
                         ("CONFERMATO", "partial", False))
        self.assertFalse(result.retry_permitted)

    def test_sell_closing_the_position_with_unlisted_final_row(self):
        buy_op, buy = self.w.attempt("reconcile-key-0008", trade_id="t-8b")
        self.w.fill("t-8b")
        self.assertEqual(self.w.reconciler.reconcile(buy_op, buy).state, "CONFERMATO")
        sell_op, sell = self.w.attempt("reconcile-key-0009", action="sell", quantity="20", trade_id="t-8s")
        self.w.fill("t-8s", action="sell", shares="20", cost="11")
        del self.w.holdings[(MARKET, "yes")]  # The provider stops listing a closed row.
        result = self.w.reconciler.reconcile(sell_op, sell)
        self.assertEqual((result.state, result.fill.position_after, result.fill.cash_delta_sim),
                         ("CONFERMATO", "0", "11"))
        self.assertEqual(result.record["position_basis"], ["snapshot", "complete_ledger"])

    # Criterion 7: missing, incompatible or ambiguous data never confirm.
    def test_incompatible_or_missing_evidence_never_confirms(self):
        cases = {
            "HISTORY_CONFLICT": lambda tid: self.w.fill(tid, side="no"),
            "ACCOUNTING_MISMATCH": lambda tid: self.w.fill(tid, fee="0.01"),
            "POSITION_MISMATCH": lambda tid: (self.w.fill(tid), self.w.holdings.update({(MARKET, "yes"): "19"})),
            "POSITION_UNOBSERVED": lambda tid: (self.w.fill(tid), self.w.holdings.clear()),
            "COMPETING_ACTIVITY": lambda tid: (self.w.fill(tid), self.w.row("other", market=OTHER)),
            "NOT_OBSERVED_IN_HISTORY": lambda tid: None,
            "OUTSIDE_OBSERVATION_WINDOW": lambda tid: self.w.fill(tid).update(
                created_at=stamp(T0 - timedelta(hours=1))),
        }
        for n, (reason, act) in enumerate(cases.items()):
            with self.subTest(reason=reason):
                self.setUp()
                tid = f"t-case-{n}"
                op, intent = self.w.attempt(f"reconcile-case-{n:04d}", trade_id=tid)
                act(tid)
                result = self.w.reconciler.reconcile(op, intent)
                self.assertEqual((result.state, result.reason), ("INVIATO", reason))
                self.assertEqual(self.status(op), "AMBIGUOUS")

    def test_reference_repeated_across_history_pages_is_ambiguous(self):
        # Each page is unique on its own; the whole ledger is not.
        self.w.row("t-dup", side="no", shares="1", cost="0.5", at=T0 - timedelta(days=1))
        for i in range(250):
            self.w.row(f"old-{i}", side="no", shares="1", cost="0.5", at=T0 - timedelta(days=1))
        self.w.holdings[(MARKET, "no")] = "251"
        op, intent = self.w.attempt("reconcile-key-0016", trade_id="t-dup")
        self.w.fill("t-dup")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("INVIATO", "HISTORY_AMBIGUOUS"))

    def test_trade_just_before_the_observation_is_outside_the_window(self):
        # The history window is widened to whole seconds; the bracket itself is not.
        self.w.now = T0 + timedelta(milliseconds=500)
        op, intent = self.w.attempt("reconcile-key-0017", trade_id="t-17")
        self.w.fill("t-17")["created_at"] = "2026-01-01T00:00:00.100Z"
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("INVIATO", "OUTSIDE_OBSERVATION_WINDOW"))

    def test_missing_quantity_in_history_never_confirms(self):
        op, intent = self.w.attempt("reconcile-key-0010", trade_id="t-10")
        row = self.w.fill("t-10")
        row["shares"] = None
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("INVIATO", "HISTORY_INSUFFICIENT"))

    def test_reference_shared_by_two_attempts_is_a_conflict_for_both(self):
        # A reference that is not exclusive makes both outcomes uncertain.
        op1, intent1 = self.w.attempt("reconcile-key-0011", trade_id="t-11")
        op2, intent2 = self.w.attempt("reconcile-key-0012", reference="uncertain", trade_id="t-11",
                                      kept=False)
        self.w.fill("t-11")
        for op, intent in ((op1, intent1), (op2, intent2)):
            result = self.w.reconciler.reconcile(op, intent)
            self.assertEqual((result.state, result.reference, result.reason),
                             ("ESITO_INCERTO", "CONFLICTED", "REFERENCE_CONFLICT"))
            self.assertEqual(self.status(op), "AMBIGUOUS")

    # Criterion 4, 7 (review B2): two unaccepted responses naming the same
    # trade conflict for both attempts, durably and after a restart.
    def test_uncertain_reference_shared_by_two_attempts_is_a_persistent_conflict(self):
        op1, intent1 = self.w.attempt("reconcile-key-0021", reference="uncertain", trade_id="t-21")
        op2, intent2 = self.w.attempt("reconcile-key-0022", reference="uncertain", trade_id="t-21",
                                      kept=False)
        self.w.fill("t-21")
        restarted = SimReconciler(journal=Journal(self.root, PIN), evidence=self.w.evidence,
                                  portfolio=self.w.f.portfolio)
        for reconciler in (self.w.reconciler, restarted):
            for op, intent in ((op1, intent1), (op2, intent2)):
                result = reconciler.reconcile(op, intent)
                self.assertEqual((result.state, result.reference, result.reason),
                                 ("ESITO_INCERTO", "CONFLICTED", "REFERENCE_CONFLICT"))
                self.assertEqual(self.status(op), "AMBIGUOUS")
        # A later identical report for the first attempt does not clear the conflict.
        sha1 = hashlib.sha256(intent1.wire()).hexdigest()
        self.assertFalse(self.w.journal.record_sim_uncertain_receipt(op1, sha1, trade_ref("t-21")))
        self.assertEqual(self.w.journal.sim_reconciliation_inputs(op1, sha1)["reference"],
                         ("CONFLICTED", None))

    def test_uncertain_reference_that_changes_is_a_conflict(self):
        op, intent = self.w.attempt("reconcile-key-0023", reference="uncertain", trade_id="t-23")
        sha = hashlib.sha256(intent.wire()).hexdigest()
        self.assertFalse(self.w.journal.record_sim_uncertain_receipt(op, sha, trade_ref("t-24")))
        self.w.fill("t-23")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("ESITO_INCERTO", "REFERENCE_CONFLICT"))
        # Neither digest can be claimed by another attempt afterwards.
        other, other_intent = self.w.attempt("reconcile-key-0024", reference="uncertain",
                                             trade_id="t-24", kept=False)
        self.assertEqual(self.w.reconciler.reconcile(other, other_intent).reason, "REFERENCE_CONFLICT")

    # Review F2: missing or foreign pre-claim accounting never confirms.
    def test_missing_or_invalid_pre_claim_accounting_never_confirms(self):
        op, intent = self.w.attempt("reconcile-key-0025", trade_id="t-25", before=False)
        self.w.fill("t-25")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("INVIATO", "ACCOUNTING_BEFORE_MISSING"))
        op, intent = self.w.attempt("reconcile-key-0026", trade_id="t-26")
        self.w.fill("t-26")
        record = self.root / "evidence" / f"sim-accounting-{op}-before-fixture.json"
        record.write_bytes(record.read_bytes() + b" ")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("INVIATO", "ACCOUNTING_BEFORE_INVALID"))
        self.assertEqual(self.status(op), "AMBIGUOUS")

    def test_observation_from_another_lane_never_confirms(self):
        import dataclasses
        from simmer_master import settlement_sim
        op, intent = self.w.attempt("reconcile-key-0027", trade_id="t-27")
        self.w.fill("t-27")
        real = settlement_sim.observe_sim_accounting

        def other_lane(*args, **kwargs):
            return dataclasses.replace(real(*args, **kwargs), fixture=False)
        with patch.object(settlement_sim, "observe_sim_accounting", other_lane):
            result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("INVIATO", "LANE_MISMATCH"))
        real_decode = settlement_sim.decode_sim_accounting_receipt

        def other_before(*args, **kwargs):
            return dataclasses.replace(real_decode(*args, **kwargs), fixture=False)
        with patch.object(settlement_sim, "decode_sim_accounting_receipt", other_before):
            result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("INVIATO", "LANE_MISMATCH"))
        self.assertEqual(self.status(op), "AMBIGUOUS")
        self.assertEqual(self.w.reconciler.reconcile(op, intent).state, "CONFERMATO")

    # Criterion 12: a timeout of the provider read leaves the state unchanged.
    def test_provider_timeout_leaves_the_attempt_unresolved(self):
        op, intent = self.w.attempt("reconcile-key-0013", trade_id="t-13")
        self.w.fill("t-13")
        self.w.f.payloads["/api/sdk/trades"] = lambda q: HttpResponse(504, {}, b"")
        result = self.w.reconciler.reconcile(op, intent)
        self.assertEqual((result.state, result.reason), ("INVIATO", "PROVIDER_READ_UNAVAILABLE"))
        self.assertEqual(self.status(op), "AMBIGUOUS")

    # Criterion 11: identical intentional orders map to their own trades.
    def test_identical_intentional_orders_are_distinct(self):
        ops = []
        for n in range(2):
            op, intent = self.w.attempt(f"reconcile-same-{n:04d}", trade_id=f"t-same-{n}")
            self.w.fill(f"t-same-{n}")
            result = self.w.reconciler.reconcile(op, intent)
            self.assertEqual(result.state, "CONFERMATO")
            ops.append((op, result.observation.binding.trade_id, result.fill.position_after))
        self.assertEqual([x[1:] for x in ops], [("t-same-0", "20"), ("t-same-1", "40")])
        self.assertNotEqual(ops[0][0], ops[1][0])

    # Criterion 12: concurrent reconciliations commit a single verdict.
    def test_concurrent_reconciliation_commits_once(self):
        op, intent = self.w.attempt("reconcile-key-0014", trade_id="t-14")
        self.w.fill("t-14")
        lock = threading.Lock()
        clock = self.w.tick
        def safe_tick():
            with lock:
                return clock()
        self.w.f.portfolio.clock = safe_tick
        results = []
        def run():
            results.append(self.w.reconciler.reconcile(op, intent))
        threads = [threading.Thread(target=run) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertTrue(all(r.state == "CONFERMATO" for r in results), [r.reason for r in results])
        status = self.w.journal.sim_reconciliation_inputs(op, hashlib.sha256(intent.wire()).hexdigest())
        self.assertEqual(status["checkpoint"], (2, "CONFIRMED"))
        self.assertEqual({r.evidence_digest for r in results}, {status["evidence"]})

    def test_reads_are_get_only(self):
        # Fixture.get asserts method == "GET" on every request; no POST route exists here.
        op, intent = self.w.attempt("reconcile-key-0015", trade_id="t-15")
        self.w.fill("t-15")
        self.w.f.calls.clear()
        self.assertEqual(self.w.reconciler.reconcile(op, intent).state, "CONFERMATO")
        self.assertEqual({path for path, _ in self.w.f.calls},
                         {"/api/sdk/agents/me", "/api/sdk/portfolio", "/api/sdk/positions", "/api/sdk/trades"})


class ProviderLaneReferenceTests(unittest.TestCase):
    """SimOrders on the provider lane, offline: the reference is bound or kept."""

    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.journal = Journal(Path(d.name), PIN, create=True)

    def run_order(self, key, body, status=200):
        intent = {"market_id": MARKET, "side": "yes", "action": "buy", "venue": "sim",
                  "dry_run": False, "idempotency_key": key, "amount": "10"}
        posts = []
        def respond(request):
            posts.append(request)
            return httpx.Response(status, json=body)
        orders = SimOrders(journal=self.journal, pin=PIN, api_key=KEY, permit=Order.parse(intent),
                           identity=lambda: {"agent_id": PIN, "real_trading_enabled": False},
                           post=ProviderSimPost())
        with patch("simmer_master.execution.sim_order._verify_provider_sim_scope"), \
             patch("httpx.AsyncHTTPTransport", return_value=httpx.MockTransport(respond)):
            try:
                result, error = orders.call(**intent), None
            except AmbiguousOrder as exc:
                result, error = None, exc
        order = Order.parse(intent)
        inputs = None
        if error is not None or result:
            op = error.operation_id if error is not None else result["legs"][0]["leg_ref"]
            inputs = self.journal.sim_reconciliation_inputs(op, hashlib.sha256(order.wire()).hexdigest())
        return result, error, inputs, posts

    def test_accepted_response_binds_the_reference(self):
        body = {"success": True, "venue": "sim", "action": "buy", "side": "yes", "market_id": MARKET,
                "dry_run": False, "trade_id": "t-ok", "cost": 10, "shares_bought": 20, "new_price": 0.6,
                "fill_status": "filled"}
        result, error, inputs, posts = self.run_order("provider-lane-0001", body)
        self.assertIsNone(error)
        self.assertEqual((result["state"], result["reconciliation"]), ("submitted", "pending"))
        self.assertEqual(inputs["reference"], ("ACKNOWLEDGED", trade_ref("t-ok")))
        self.assertEqual(len(posts), 1)

    def test_unaccepted_response_keeps_the_reference_as_uncertain(self):
        body = {"success": True, "venue": "sim", "action": "sell", "side": "yes", "market_id": MARKET,
                "dry_run": False, "trade_id": "t-odd"}
        result, error, inputs, posts = self.run_order("provider-lane-0002", body)
        self.assertIsInstance(error, AmbiguousOrder)
        self.assertEqual(inputs["checkpoint"], (1, "AMBIGUOUS"))
        self.assertEqual(inputs["reference"], ("UNCERTAIN", trade_ref("t-odd")))
        self.assertEqual(len(posts), 1)

    def test_reference_already_bound_elsewhere_is_uncertain_and_conflicted(self):
        body = {"success": True, "venue": "sim", "action": "buy", "side": "yes", "market_id": MARKET,
                "dry_run": False, "trade_id": "t-dup", "cost": 10, "shares_bought": 20, "new_price": 0.6,
                "fill_status": "filled"}
        self.run_order("provider-lane-0003", body)
        result, error, inputs, posts = self.run_order("provider-lane-0004", body)
        self.assertIsInstance(error, AmbiguousOrder)
        self.assertEqual(inputs["reference"], ("CONFLICTED", None))
        self.assertEqual(len(posts), 1)

    def test_error_status_keeps_no_reference(self):
        result, error, inputs, posts = self.run_order("provider-lane-0005", {"trade_id": "t-x"}, status=500)
        self.assertIsInstance(error, AmbiguousOrder)
        self.assertEqual(inputs["reference"], (None, None))


if __name__ == "__main__":
    unittest.main()
