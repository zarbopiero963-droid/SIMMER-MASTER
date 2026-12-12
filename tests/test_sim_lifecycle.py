"""Offline arithmetic oracles, not evidence of provider execution."""
from dataclasses import replace
from decimal import localcontext
from hashlib import sha256
import tempfile
import unittest

from simmer_master.execution.sim_lifecycle import (
    FillBinding, FillObservation, reconcile_fill, reconcile_round_trip, reconcile_simulated_round_trip,
)
from simmer_master.execution.sim_order import Order
from simmer_master.rest_reads import ProviderError
from simmer_master.storage.journal import Journal


def step(n, action, quantity, shares, gross, fee, start_qty, end_qty, start_cash, end_cash):
    order = Order.parse(dict(market_id="market-a", side="yes", action=action, venue="sim",
                             dry_run=False, idempotency_key=f"test-lifecycle-{n:03}", **{
                               "amount" if action=="buy" else "shares": quantity,
                             }))
    binding = FillBinding("sim-test-agent", f"op_{n:032x}", sha256(order.wire()).hexdigest(), f"trade-{n}")
    obs = FillObservation(binding, "sim", order.market, order.side, order.action, shares, gross, fee,
                          start_qty, end_qty, start_cash, end_cash, f"{n:064x}", "filled", ledger_occurrences=1)
    return order, binding, obs


def scenario():
    return (
        step(1, "buy", "2.10", "4", "2", "0.10", "0", "4", "100", "97.90"),
        step(2, "sell", "1", "1", "0.70", "0.05", "4", "3", "97.90", "98.55"),
        step(3, "sell", "3", "3", "2.40", "0.15", "3", "0", "98.55", "100.80"),
    )


class LifecycleProof(unittest.TestCase):
    def assert_contract_denied(self, operation, *args):
        with self.assertRaises(ProviderError) as err:
            operation(*args)
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_round_trip_exact_oracle_ignores_ambient_decimal_context(self):
        with localcontext() as ctx:
            ctx.prec = 2
            ctx.Emax, ctx.Emin = 1, -1
            result = reconcile_round_trip(scenario())
        self.assertEqual((result.trade_count, result.fees_sim, result.gross_pnl_sim, result.net_pnl_sim),
                         (3, "0.3", "1.1", "0.8"))
        self.assertEqual(result.digest, reconcile_round_trip(scenario()).digest)

    def test_missing_fee_wrong_balance_scope_and_binding_fail_closed(self):
        order, binding, obs = scenario()[0]
        class PretendString(str):
            pass

        cases = (
            replace(obs, market=PretendString(obs.market)),
            replace(obs, execution_status=PretendString(obs.execution_status)),
            replace(obs, binding=replace(binding, trade_id=PretendString(binding.trade_id))),
            replace(obs, fee_sim=None),
            replace(obs, ledger_occurrences=None),
            replace(obs, ledger_occurrences=2),
            replace(obs, balance_after="97.91"),
            replace(obs, binding=replace(binding, scope="other-agent")),
            replace(obs, binding=replace(binding, trade_id="some-other-trade")),
            replace(obs, venue="polymarket"),
            replace(obs, ledger_sha256=""),
            replace(obs, execution_status="pending"),
            replace(obs, shares="NaN"),
            replace(obs, shares=4),
        )
        for bad in cases:
            with self.subTest(bad=bad):
                self.assert_contract_denied(reconcile_fill, order, binding, bad)
        edited = replace(binding, intent_sha256="f"*64)
        self.assert_contract_denied(reconcile_fill, order, edited, replace(obs, binding=edited))

    def test_partial_provider_fill_is_not_full_and_cannot_close_cycle(self):
        opening, closing, _ = scenario()
        order, binding, obs = closing
        new = step(2, "sell", "2", "1", obs.gross_sim, obs.fee_sim, obs.position_before,
                   obs.position_after, obs.balance_before, obs.balance_after)
        self.assertFalse(reconcile_fill(*new).complete_request)
        self.assertFalse(reconcile_fill(order, binding, replace(obs, execution_status="partial")).complete_request)
        self.assert_contract_denied(reconcile_round_trip, (opening, new, scenario()[2]))

    def test_lifecycle_rejects_residual_duplicate_and_unrelated_ledger_activity(self):
        opening, partial, ending = scenario()
        self.assert_contract_denied(reconcile_round_trip, (opening, partial))
        order, binding, obs = ending
        duplicated = replace(binding, trade_id=partial[1].trade_id)
        self.assert_contract_denied(reconcile_round_trip,
                                    (opening, partial, (order, duplicated, replace(obs, binding=duplicated))))
        drifted = replace(obs, balance_before="98.56", balance_after="100.81")
        self.assertEqual(reconcile_fill(order, binding, drifted).cash_delta_sim, "2.25")
        self.assert_contract_denied(reconcile_round_trip, (opening, partial, (order, binding, drifted)))

    def _record_fixture_cycle(self, *, incomplete=False):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        journal = Journal(root.name, "sim-journal-fixture", create=True)
        steps = []
        for n, (order, _, obs) in enumerate(scenario()):
            intent = sha256(order.wire()).hexdigest()
            op = journal.prepare(order.key, intent, venue="sim")
            self.assertTrue(journal.claim_sim_attempt(op, intent))
            expected = FillBinding(journal.scope, op, intent, obs.binding.trade_id)
            obs = replace(obs, binding=expected)
            receipt = sha256(("simmer-sim-trade:" + expected.trade_id).encode()).hexdigest()
            self.assertTrue(journal.bind_sim_acknowledgement(op, intent, receipt))
            if not incomplete or n != 2:
                proof = reconcile_fill(order, expected, obs)
                journal.reconcile(op, verdict="CONFIRMED", observation_hash=proof.digest)
            steps.append((order, expected, obs))
        return root.name, tuple(steps)

    def test_fixture_pnl_reopens_journal_and_requires_exact_closed_confirmations(self):
        root, steps = self._record_fixture_cycle()
        journal = Journal(root, "sim-journal-fixture")
        before = [journal.operation_status(b.operation_id) for _, b, _ in steps]
        result = reconcile_simulated_round_trip(steps, journal=journal)
        self.assertEqual((result.trade_count, result.fees_sim, result.gross_pnl_sim, result.net_pnl_sim),
                         (3, "0.3", "1.1", "0.8"))
        self.assertEqual(before, [journal.operation_status(b.operation_id) for _, b, _ in steps])
        self.assertEqual([x["status"] for x in before], ["CONFIRMED"]*3)
        self.assertEqual(reconcile_round_trip(steps), result)

    def test_fixture_pnl_does_not_promote_ambiguous_or_accept_an_altered_proof(self):
        root, steps = self._record_fixture_cycle(incomplete=True)
        journal = Journal(root, "sim-journal-fixture")
        self.assertEqual(reconcile_round_trip(steps).net_pnl_sim, "0.8")
        with self.assertRaises(ProviderError) as err:
            reconcile_simulated_round_trip(steps, journal=journal)
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")
        self.assertEqual(journal.operation_status(steps[-1][1].operation_id)["status"], "AMBIGUOUS")
        root, steps = self._record_fixture_cycle()
        journal = Journal(root, "sim-journal-fixture")
        order, binding, obs = steps[1]
        edited = (steps[0], (order, binding, replace(obs, ledger_sha256="b"*64)), steps[2])
        self.assertEqual(reconcile_round_trip(edited).net_pnl_sim, "0.8")
        for candidate, source in ((edited, journal), (steps, Journal(root, "other-tenant"))):
            with self.assertRaises(ProviderError) as err:
                reconcile_simulated_round_trip(candidate, journal=source)
            self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_fixture_pnl_excludes_a_previously_confirmed_but_now_conflicted_receipt(self):
        root, steps = self._record_fixture_cycle()
        journal = Journal(root, "sim-journal-fixture")
        _, binding, _ = steps[-1]
        self.assertFalse(journal.bind_sim_acknowledgement(binding.operation_id, binding.intent_sha256, "e"*64))
        self.assertEqual(journal.operation_status(binding.operation_id)["status"], "CONFIRMED")
        with self.assertRaises(ProviderError) as err:
            reconcile_simulated_round_trip(steps, journal=journal)
        self.assertEqual(err.exception.code, "BLOCKED_PROVIDER_CONTRACT")

    def test_digest_binds_ledger_and_normalizes_numeric_values(self):
        order, binding, obs = scenario()[0]
        base = reconcile_fill(order, binding, obs)
        self.assertEqual(base.digest, reconcile_fill(order, binding, replace(obs, gross_sim="2.000")).digest)
        self.assertNotEqual(base.digest, reconcile_fill(order, binding, replace(obs, ledger_sha256="f"*64)).digest)

    def test_buy_spend_binds_total_debit_including_fee(self):
        def opening(limit):
            return step(1, "buy", limit, "4", "2", "0.10", "0", "4", "100", "97.90")

        self.assert_contract_denied(reconcile_fill, *opening("2.09"))
        self.assertTrue(reconcile_fill(*opening("2.10")).complete_request)
        self.assertFalse(reconcile_fill(*opening("2.11")).complete_request)
