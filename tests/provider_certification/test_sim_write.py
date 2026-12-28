from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import simmer_master.execution as execution_pkg

from provider_certification.cert_read_only import Context
from provider_certification.cert_sim_write import run_sim_write
from provider_certification.evidence import EvidenceLog
from provider_certification.fakes import (KEY, MARKET, OTHER, PIN, FakeProviderError, FakeReads, World,
                                          fake_deps)
from provider_certification.provider import ReadOnlyProvider
from provider_certification.safety import CertificationRefused, Pacer, Redactor, SimWriteAuthorization

NOW = datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc)
ALL = ["SW-KILL-01", "SW-LIFE-01", "SW-KILL-02", "SW-PAUSE-01", "SW-IDEM-01", "SW-LIFE-02",
       "SW-LIFE-03", "SW-RECON-01", "SW-RECON-02", "SW-FREE-01"]


def authorization(**changes):
    doc = {"schema_version": "1", "run_id": "run-2026-12-17", "agent_id": PIN, "market_id": MARKET,
           "side": "yes", "buy_amount_sim": "1.5", "max_buys": 3, "expires_at": "2026-12-18T00:00:00Z",
           "cases": ALL}
    doc.update(changes)
    return SimWriteAuthorization.parse(json.dumps(doc), now=NOW)


class SimWriteTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.world = World()
        self.log = EvidenceLog(self.root / "evidence", redactor=Redactor([KEY]), meta={"mode": "sim-write"})
        self.ctx = Context(provider=ReadOnlyProvider(KEY, transport=self.world.transport()),
                           reads=FakeReads(self.world), pin=PIN, api_key=KEY, log=self.log,
                           identity=lambda: {"agent_id": PIN})
        self.now, self.sleeps = [0.0], []
        self.pacer = Pacer(clock=lambda: self.now[0],
                           sleep=lambda s: (self.sleeps.append(s), self.now.__setitem__(0, self.now[0] + s)))

    def run_suite(self, auth=None, **deps):
        return run_sim_write(self.ctx, auth or authorization(), journal_dir=self.root / "journal",
                             kill_switch_path=self.root / "switch.json", pacer=self.pacer,
                             deps=fake_deps(self.world, **deps), now=NOW)

    def test_full_lifecycle_passes_and_only_sim_orders_are_sent(self):
        results = self.run_suite()
        for case_id in ALL:
            self.assertEqual(results[case_id], "PASS", case_id)
        self.assertEqual([(p["action"], p["venue"]) for p in self.world.posts],
                         [("buy", "sim"), ("sell", "sim"), ("sell", "sim")])
        self.assertEqual(sum(1 for p in self.world.posts if p["action"] == "buy"), 1)
        self.assertEqual(self.world.positions.get((MARKET, "yes")), 0)
        # Every attempt that could reach the trade endpoint is paced, the refused
        # kill-switch and idempotency probes included: 5 attempts, 4 cooldowns.
        self.assertEqual(self.sleeps, [125.0] * 4)
        self.assertEqual(self.pacer.history and len(self.pacer.history), 5)
        # The pre-existing position in another market is never touched.
        self.assertEqual(self.world.positions[(OTHER, "no")], 3)
        lines = (self.root / "evidence" / "evidence.jsonl").read_text()
        self.assertNotIn(KEY, lines)
        self.assertIn("t-new-1", lines)

    def test_lifecycle_with_the_precision_of_the_authentic_provider(self):
        # 28/12: 1 $SIM bought 4.050559169717788 shares; the position showed 4.0505591697.
        world, reads, bought = self.world, self.ctx.reads, Decimal("4.050559169717788")
        original, positions = world.execute, reads.positions

        def execute(args):
            trade = original(args)
            if args["action"] == "buy":
                world.positions[(MARKET, "yes")] = bought
                world.trades[-1]["shares"] = str(bought)
            return trade
        for rounding in ("ROUND_HALF_EVEN", "ROUND_UP", "ROUND_DOWN"):
            def published(**args):
                page = positions(**args)
                for row in page["positions"]:
                    row["shares"] = str(Decimal(row["shares"]).quantize(Decimal("1e-10"), rounding=rounding))
                return page
            with self.subTest(rounding=rounding), patch.object(world, "execute", execute), \
                    patch.object(reads, "positions", published):
                world.trades = [t for t in world.trades if t["market_id"] != MARKET]
                world.positions.pop((MARKET, "yes"), None)
                world.posts.clear()
                self.log.results.clear()
                self.pacer.history.clear()
                results = run_sim_write(self.ctx, authorization(), journal_dir=self.root / rounding,
                                        kill_switch_path=self.root / (rounding + ".json"), pacer=self.pacer,
                                        deps=fake_deps(world), now=NOW)
                self.assertEqual({c for c in ALL if results[c] != "PASS"}, set())
                sold = sum(Decimal(p["shares"]) for p in world.posts if p["action"] == "sell")
                self.assertTrue(0 <= bought - sold < Decimal("1e-10"), sold)

    def test_an_accepted_order_that_cannot_be_re_read_is_reported_as_sent(self):
        world, reads, positions = self.world, self.ctx.reads, self.ctx.reads.positions

        def unreadable(**args):
            if world.posts:
                raise FakeProviderError("BLOCKED_PROVIDER_CONTRACT")
            return positions(**args)
        with patch.object(reads, "positions", unreadable):
            results = self.run_suite()
        self.assertEqual(results["SW-LIFE-01"], "BLOCKED")
        self.assertEqual([p["action"] for p in world.posts], ["buy"])
        rows = [json.loads(line) for line in (self.root / "evidence/evidence.jsonl").read_text().splitlines()]
        row = next(r for r in rows if r["case_id"] == "SW-LIFE-01")
        self.assertIn("order accepted", row["note"])
        self.assertTrue(row["evidence"]["order_accepted"] and row["evidence"]["receipt_ref"])
        self.assertEqual(row["state_before"]["position"], "0")

    def evidence_of(self, case_id):
        rows = [json.loads(line) for line in (self.root / "evidence/evidence.jsonl").read_text().splitlines()]
        return next(r for r in rows if r["case_id"] == case_id)

    def alter(self, action, *, shares=None, position=None, nth=1):
        """After the nth order of this kind, publish other trade shares or move the position."""
        world, original, seen = self.world, self.world.execute, []

        def execute(args):
            trade = original(args)
            seen.extend([1] * (args["action"] == action))
            if args["action"] == action and len(seen) == nth:
                if shares is not None:
                    world.trades[-1]["shares"] = str(Decimal(world.trades[-1]["shares"]) + Decimal(shares))
                if position is not None:
                    world.positions[(MARKET, "yes")] += Decimal(position)
            return trade
        world.execute = execute

    def test_buy_differing_by_one_published_step_is_a_fail(self):
        self.alter("buy", position="1e-10")
        self.assertEqual(self.run_suite()["SW-LIFE-01"], "FAIL")
        self.assertEqual([p["action"] for p in self.world.posts], ["buy"])

    def test_the_run_owns_the_smaller_of_trade_and_position(self):
        self.alter("buy", position="-9e-11")
        self.run_suite()
        self.assertEqual(sum(Decimal(p["shares"]) for p in self.world.posts[1:]), 3 - Decimal("9e-11"))

    def test_a_buy_without_a_published_position_is_a_fail(self):
        self.alter("buy", shares="-2.99999999995", position="-3")  # 5e-11 shares, position 0
        self.assertEqual(self.run_suite()["SW-LIFE-01"], "FAIL")

    def test_sell_trade_must_publish_exactly_the_requested_shares(self):
        for case_id, nth in (("SW-LIFE-02", 1), ("SW-LIFE-03", 2)):
            for shares in ("-0.75", "1e-10"):
                with self.subTest(case_id=case_id, shares=shares):
                    self.setUp()
                    self.alter("sell", shares=shares, nth=nth)  # the position still moves as requested
                    self.assertEqual(self.run_suite()[case_id], "FAIL")
                    self.assertEqual(len(self.world.posts), 1 + nth)

    def test_partial_sell_position_may_differ_by_one_step_only(self):
        for position, verdict in (("1e-10", "PASS"), ("-1e-10", "PASS"), ("2e-10", "FAIL"), ("-2e-10", "FAIL")):
            with self.subTest(position=position):
                self.setUp()
                self.alter("sell", position=position)
                self.assertEqual(self.run_suite()["SW-LIFE-02"], verdict)

    def test_any_residue_is_not_a_full_close(self):
        self.alter("sell", position="1e-10", nth=2)
        results = self.run_suite()
        self.assertEqual(results["SW-LIFE-03"], "FAIL")
        self.assertEqual(Decimal(self.evidence_of("SW-LIFE-03")["evidence"]["residual"]), Decimal("1e-10"))
        self.assertEqual(len(self.world.posts), 3)  # the residue is never sold

    def test_an_unread_sell_does_not_let_the_reconciliation_pass(self):
        positions = self.ctx.reads.positions

        def unreadable(**args):
            if len(self.world.posts) == 2:
                raise FakeProviderError("BLOCKED_PROVIDER_CONTRACT")
            return positions(**args)
        with patch.object(self.ctx.reads, "positions", unreadable):
            results = self.run_suite()
        self.assertEqual((results["SW-LIFE-01"], results["SW-LIFE-02"], results["SW-RECON-01"]),
                         ("PASS", "BLOCKED", "BLOCKED"))
        self.assertEqual(self.evidence_of("SW-RECON-01")["evidence"]["not_reconciled"], ["SW-LIFE-02"])

    def test_an_uncertain_order_stays_visible_when_the_read_fails_too(self):
        positions, reads = self.ctx.reads.positions, []

        def unreadable(**args):
            reads.append(1)
            if len(reads) > 4:  # isolation, kill switch before and after, BUY before
                raise FakeProviderError("UPSTREAM_UNAVAILABLE")
            return positions(**args)
        with patch.object(self.ctx.reads, "positions", unreadable):
            results = self.run_suite(fail_with=FakeProviderError("AMBIGUOUS_COMMIT"))
        self.assertEqual((results["SW-LIFE-01"], results["SW-RECON-01"]), ("BLOCKED", "BLOCKED"))
        row = self.evidence_of("SW-LIFE-01")
        self.assertIn("AMBIGUOUS_COMMIT: outcome uncertain", row["note"])
        self.assertIn("UPSTREAM_UNAVAILABLE", row["note"])
        self.assertIsNone(row["evidence"]["order_accepted"])

    def test_foreign_activity_after_an_accepted_order_keeps_its_receipt(self):
        world, original = self.world, self.world.execute

        def execute(args):
            trade = original(args)
            world.positions[(OTHER, "no")] += 1
            return trade
        world.execute = execute
        self.assertEqual(self.run_suite()["SW-LIFE-01"], "FAIL")
        row = self.evidence_of("SW-LIFE-01")
        self.assertIn("pre-existing positions changed; order accepted", row["note"])
        self.assertTrue(row["evidence"]["order_accepted"] and row["evidence"]["receipt_ref"])
        self.assertEqual([p["action"] for p in world.posts], ["buy"])

    def around(self, *, before=None, after=None, nth=1):
        """Act on the world around the nth executed order."""
        original, seen = self.world.execute, []

        def execute(args):
            seen.append(1)
            if before and len(seen) == nth:
                before(args)
            trade = original(args)
            if after and len(seen) == nth:
                after(args)
            return trade
        self.world.execute = execute

    def test_sell_shares_are_compared_as_the_json_numbers_they_are(self):
        # Two spellings of the same double (review R2, M1); the next double is another quantity.
        from provider_certification.cert_sim_write import SimWriteRun
        requested, spelled, following = "1.9695563088611553", "1.9695563088611554", "1.9695563088611556"
        self.assertEqual(float(requested), float(spelled))
        self.assertNotEqual(float(requested), float(following))
        for published, verdict in ((spelled, "PASS"), (following, "FAIL"), (None, "FAIL"), ("n/a", "FAIL"),
                                   ("NaN", "FAIL")):
            with self.subTest(published=published):
                self.setUp()
                self.world.positions[(MARKET, "yes")] = Decimal(requested)
                run = SimWriteRun(self.ctx, authorization(), deps=fake_deps(self.world), journal_dir=self.root / "j",
                                  kill_switch_path=self.root / "k.json", pacer=self.pacer, now=NOW)
                run.last, run.owned = run.snapshot(), Decimal(requested)
                run.protected = run.last["outside_sha256"]
                self.around(after=lambda args: self.world.trades[-1].update(shares=published))
                try:
                    run.sell_case("SW-LIFE-03", requested, "sell-x", full=True)
                except Exception as stop:
                    self.assertEqual(type(stop).__name__, "StopRun")
                self.assertEqual(self.log.results["SW-LIFE-03"], verdict)

    def test_a_second_new_trade_next_to_a_sell_is_a_fail(self):
        self.around(nth=2, after=lambda args: self.world.trades.append(
            dict(self.world.trades[-1], trade_id="t-foreign")))
        results = self.run_suite()
        self.assertEqual((results["SW-LIFE-02"], results["SW-RECON-01"]), ("FAIL", "FAIL"))

    def test_foreign_trades_between_two_writes_stop_the_run_even_if_they_cancel_out(self):
        world, sleep, slept = self.world, self.pacer.sleep, []

        def meanwhile(seconds):
            slept.append(1)
            if len(slept) == 3:  # the cooldown before the first SELL
                for n, action in enumerate(("buy", "sell")):
                    world.trades.append({"trade_id": f"t-foreign-{n}", "market_id": MARKET, "side": "yes",
                                         "action": action, "shares": "1", "cost": "0.5"})
            sleep(seconds)
        self.pacer.sleep = meanwhile
        results = self.run_suite()
        self.assertEqual(results["SW-LIFE-02"], "FAIL")
        self.assertIn("market changed between two writes", self.evidence_of("SW-LIFE-02")["note"])
        self.assertEqual([p["action"] for p in world.posts], ["buy"])

    def test_a_trade_already_read_cannot_disappear_or_change(self):
        for change in (lambda t: self.world.trades.remove(t), lambda t: t.update(cost="0.01")):
            with self.subTest():
                self.setUp()
                self.around(nth=2, after=lambda args: change(
                    next(t for t in self.world.trades if t["trade_id"] == "t-new-1")))
                results = self.run_suite()
                self.assertEqual(results["SW-LIFE-02"], "FAIL")
                self.assertIn("disappeared or changed", self.evidence_of("SW-LIFE-02")["note"])
                self.assertEqual(len(self.world.posts), 2)

    def test_balance_never_reconciles_on_an_incomplete_history(self):
        # Codex, #181: a missing receipt was skipped and the rest could still add up.
        from provider_certification.cert_sim_write import SimWriteRun
        rows = {"b": {"action": "buy", "cost": "1"}, "s": {"action": "sell", "cost": "0.4"}}
        for kept, balance, verdict in (("bs", "9.401", "PASS"), ("bs", "9.5", "FAIL"), ("s", "10.401", "FAIL"),
                                       ("", "10.001", "FAIL"), ("bsx", "9.401", "FAIL")):
            with self.subTest(kept=kept):
                self.setUp()
                run = SimWriteRun(self.ctx, authorization(), deps=fake_deps(self.world), journal_dir=self.root / "j",
                                  kill_switch_path=self.root / "k.json", pacer=self.pacer, now=NOW)
                run.balance_start = "10.001"
                run.writes = [("SW-LIFE-01", "r1", ["b"], ["b"]), ("SW-LIFE-03", "r2", ["s"], ["s"])]
                run._balance_reconciliation({"balance": balance, "trades": {
                    k: rows.get(k, {"action": "buy", "cost": "0"}) for k in kept}})
                self.assertEqual(self.log.results["SW-RECON-02"], verdict)

    def test_a_rounded_or_late_balance_is_read_again_and_never_called_equal(self):
        """28/12: 9998.0 for 9998.0000019300583743, and still 9999.0 right after the purchase."""
        from provider_certification.cert_sim_write import SimWriteRun
        reads = self.ctx.reads
        for start, later, verdict, waits in (
                ("10.001", ["9.401"], "PASS", 1), ("10.001", ["10.001", "9.401"], "PASS", 2),
                ("10.0", ["9.4"], "NOT_VERIFIABLE", 1), ("10.001", ["9.4"], "NOT_VERIFIABLE", 1),
                ("10.0", ["9.39"], "NOT_VERIFIABLE", 1), ("10.0", ["9.41"], "NOT_VERIFIABLE", 1),
                ("10.0", ["9.42"] * 9, "FAIL", 4), ("10.0", ["10.0"] * 9, "FAIL", 4),
                ("10.0", ["10.0"], "BLOCKED", 2)):
            with self.subTest(start=start, later=later):
                self.setUp()
                reads = self.ctx.reads
                run = SimWriteRun(self.ctx, authorization(), deps=fake_deps(self.world), journal_dir=self.root / "j",
                                  kill_switch_path=self.root / "k.json", pacer=self.pacer, now=NOW)
                run.balance_start, run.writes = start, [("SW-LIFE-01", "r", ["b"], ["b"])]
                answers = iter(later)
                with patch.object(reads, "portfolio", lambda **_: {"sim": {"balance": next(answers)}}):
                    run._balance_reconciliation({"balance": start, "trades": {"b": {"action": "buy", "cost": "0.6"}}})
                self.assertEqual((self.log.results["SW-RECON-02"], self.sleeps), (verdict, [15] * waits))
                self.assertEqual(len(self.evidence_of("SW-RECON-02")["evidence"]["balance_reads"]),
                                 waits + (verdict != "BLOCKED"))

    def test_the_balance_is_never_read_more_often_than_the_product_allows(self):
        """#256 R1 M1: with a balance that never moves after the purchase, one read before the order, one after it and the repeats."""
        times = []

        def portfolio(**args):
            times.append(self.now[0])
            return {"sim": {"balance": "998.625" if self.world.posts else "1000.125"}}
        with patch.object(self.ctx.reads, "portfolio", portfolio):
            results = self.run_suite()
        self.assertEqual((results["SW-RECON-02"], results["SW-FREE-01"]), ("FAIL", "PASS"))
        self.assertLessEqual(max(sum(t <= u < t + 60 for u in times) for t in times), 6)

    def test_the_local_read_budget_is_not_a_429_of_the_provider(self):
        def spent(**args):
            if len(self.world.posts) == 3:
                raise FakeProviderError("RATE_LIMITED")
            return portfolio(**args)
        portfolio = self.ctx.reads.portfolio
        with patch.object(self.ctx.reads, "portfolio", spent):
            results = self.run_suite()
        self.assertEqual((results["SW-LIFE-03"], results["SW-FREE-01"]), ("BLOCKED", "PASS"))

    def test_the_cooldown_starts_when_the_provider_has_answered(self):
        """#256 R1 M4: an order executed 28 s after it was sent, the next one after 1 s."""
        self.around(nth=1, after=lambda args: self.now.__setitem__(0, self.now[0] + 28))
        self.assertEqual(self.run_suite()["SW-FREE-01"], "PASS")
        self.assertEqual(self.sleeps, [125.0] * 4)

    def test_a_429_on_any_read_is_not_free(self):
        """R3 M1: also when a guard of the product has turned it into its own refusal."""
        limited, reads = FakeProviderError("RATE_LIMITED", status=429), self.ctx.reads
        for name, sent in (("positions", 0), ("trades", 1), ("portfolio", 2)):
            with self.subTest(name):
                self.setUp()
                reads = self.ctx.reads
                original = getattr(reads, name)

                def refuse(**args):
                    if len(self.world.posts) > sent - 1 and self.pacer.history:
                        raise limited
                    return original(**args)
                with patch.object(reads, name, refuse):
                    results = self.run_suite()
                self.assertEqual(results["SW-FREE-01"], "FAIL")
        self.setUp()

        def guarded(args):
            try:
                raise limited
            except FakeProviderError:
                raise FakeProviderError("BLOCKED_AUTHORIZATION") from None
        with patch.object(self.world, "execute", guarded):
            self.assertEqual(self.run_suite()["SW-FREE-01"], "FAIL")

    def test_a_matched_receipt_that_disappears_is_no_longer_reconciled(self):
        """R3 M2."""
        for change in (lambda t: self.world.trades.remove(t), lambda t: t.update(cost="0.01")):
            with self.subTest():
                self.setUp()
                self.around(nth=2, after=lambda args: change(
                    next(t for t in self.world.trades if t["trade_id"] == "t-new-1")))
                results = self.run_suite()
                self.assertEqual((results["SW-LIFE-02"], results["SW-RECON-01"]), ("FAIL", "FAIL"))

    def test_a_probe_that_was_sent_is_never_reconciled_nor_free(self):
        limited = FakeProviderError("RATE_LIMITED", status=429)
        results = self.run_suite(broken_idempotency=limited)
        self.assertEqual({c: results[c] for c in ("SW-IDEM-01", "SW-RECON-01", "SW-FREE-01")},
                         {"SW-IDEM-01": "FAIL", "SW-RECON-01": "BLOCKED", "SW-FREE-01": "FAIL"})

    def test_a_rate_limited_first_order_is_not_free(self):
        results = self.run_suite(fail_with=FakeProviderError("OTHER", status=429))
        self.assertEqual((results["SW-LIFE-01"], results["SW-FREE-01"]), ("BLOCKED", "FAIL"))

    def test_an_automated_order_that_escapes_the_switch_leaves_its_receipt(self):
        positions = self.ctx.reads.positions

        def unreadable(**args):
            if self.world.posts:
                raise FakeProviderError("UPSTREAM_UNAVAILABLE")
            return positions(**args)
        for reader, verdict, reconciled in ((positions, "FAIL", "PASS"), (unreadable, "BLOCKED", "BLOCKED")):
            with self.subTest(verdict=verdict), patch.object(self.ctx.reads, "positions", reader):
                results = self.run_suite(ignore_kill_switch=True)
                self.assertEqual((results["SW-KILL-01"], results["SW-RECON-01"]), (verdict, reconciled))
                row = self.evidence_of("SW-KILL-01")
                self.assertTrue(row["evidence"]["order_accepted"] and row["evidence"]["receipt_ref"])
                self.assertEqual(len(self.world.posts), 1)
            self.setUp()
            positions = self.ctx.reads.positions

    def test_an_uncertain_order_that_can_be_read_keeps_its_outcome(self):
        results = self.run_suite(fail_with=FakeProviderError("AMBIGUOUS_COMMIT"))
        row = self.evidence_of("SW-LIFE-01")
        self.assertEqual((results["SW-LIFE-01"], results["SW-RECON-01"]), ("BLOCKED", "BLOCKED"))
        self.assertIn("AMBIGUOUS_COMMIT: outcome uncertain; reconciled read-only", row["note"])
        self.assertEqual((row["evidence"]["order_accepted"], row["evidence"]["trade_posts_built"]), (None, 1))

    def test_an_unexpected_error_after_a_send_is_an_uncertain_order(self):
        results = self.run_suite(fail_with=RuntimeError("private detail"))
        row = self.evidence_of("SW-LIFE-01")
        self.assertEqual(results["SW-LIFE-01"], "BLOCKED")
        self.assertIn("RuntimeError: outcome uncertain", row["note"])
        self.assertNotIn("private detail", json.dumps(row))

    def test_a_local_refusal_says_that_nothing_was_sent(self):
        deps = fake_deps(self.world)
        parse = deps.Order.parse
        deps.Order = SimpleNamespace(parse=lambda args: dict(parse(args), amount="9"))  # permit does not match
        results = run_sim_write(self.ctx, authorization(), journal_dir=self.root / "j",
                                kill_switch_path=self.root / "k.json", pacer=self.pacer, deps=deps, now=NOW)
        row = self.evidence_of("SW-LIFE-01")
        self.assertEqual(results["SW-LIFE-01"], "BLOCKED")
        self.assertIn("BLOCKED_AUTHORIZATION: refused locally, nothing sent", row["note"])
        self.assertIs(row["evidence"]["order_accepted"], False)

    def test_pause_case_is_not_verifiable_when_the_account_is_not_paused(self):
        self.world = World(paused=False)
        self.ctx.provider = ReadOnlyProvider(KEY, transport=self.world.transport())
        self.ctx.reads = FakeReads(self.world)
        self.assertEqual(self.run_suite()["SW-PAUSE-01"], "NOT_VERIFIABLE")
        self.assertNotIn("PATCH", json.dumps(self.world.gets))

    def test_live_flag_true_at_gate_sends_nothing(self):
        self.world.settings["sdk_real_trading_enabled"] = True
        results = self.run_suite()
        self.assertEqual(self.world.posts, [])
        self.assertTrue(all(results[c] == "BLOCKED" for c in ALL))

    def test_live_flag_flipping_mid_run_stops_before_the_next_write(self):
        world = self.world
        original = world.execute

        def execute_then_flip(args):
            trade = original(args)
            world.settings["sdk_real_trading_enabled"] = None  # becomes unprovable after the BUY
            return trade
        world.execute = execute_then_flip
        results = self.run_suite()
        self.assertEqual(len(world.posts), 1)
        self.assertEqual(results["SW-LIFE-01"], "PASS")
        self.assertEqual(results["SW-IDEM-01"], "BLOCKED")
        self.assertNotIn("SW-LIFE-02", results)

    def test_kill_switch_not_honoured_is_a_fail_and_stops_the_run(self):
        results = self.run_suite(ignore_kill_switch=True)
        self.assertEqual(results["SW-KILL-01"], "FAIL")
        self.assertEqual(len(self.world.posts), 1)  # the leaked automated order, nothing after it
        self.assertNotIn("SW-LIFE-01", results)

    def test_ambiguous_write_is_blocked_reconciled_and_never_retried(self):
        results = self.run_suite(fail_with=FakeProviderError("AMBIGUOUS_COMMIT", status=500))
        self.assertEqual(results["SW-LIFE-01"], "BLOCKED")
        self.assertEqual(self.world.posts, [])
        self.assertNotIn("SW-LIFE-02", results)

    def test_zero_buy_budget_sends_no_buy(self):
        # Behaviour change (#100 review): the kill-switch probe is a potential BUY,
        # so it consumes budget too; with no budget nothing is attempted at all.
        results = self.run_suite(authorization(max_buys=0))
        self.assertEqual(results["SW-KILL-01"], "BLOCKED")
        self.assertNotIn("SW-LIFE-01", results)
        self.assertEqual((self.world.posts, self.pacer.history), ([], []))

    def test_probes_consume_budget_and_cooldown(self):
        # Budget for kill probe + BUY only: the idempotency probe (a potential second
        # BUY) is refused by the budget before reaching the write path.
        results = self.run_suite(authorization(max_buys=2))
        self.assertEqual((results["SW-KILL-01"], results["SW-LIFE-01"]), ("PASS", "PASS"))
        self.assertEqual(results["SW-IDEM-01"], "BLOCKED")
        self.assertEqual([p["action"] for p in self.world.posts], ["buy"])
        self.assertEqual(len(self.pacer.history), 2)

    def test_market_with_a_position_or_history_is_not_isolated(self):
        for name, prepare in (
                ("same side", lambda w: w.positions.__setitem__((MARKET, "yes"), 2)),
                ("other side", lambda w: w.positions.__setitem__((MARKET, "no"), 2)),
                ("history only", lambda w: w.trades.append(
                    {"trade_id": "t-prior", "market_id": MARKET, "side": "yes", "action": "buy",
                     "shares": "1", "cost": "0.5"}))):
            with self.subTest(name):
                self.setUp()
                prepare(self.world)
                before = dict(self.world.positions)
                results = self.run_suite()
                self.assertTrue(all(results[c] == "BLOCKED" for c in ALL), results)
                self.assertEqual((self.world.posts, self.world.positions), ([], before))

    def test_the_run_never_sells_more_than_it_bought(self):
        # A position that grows by more than the run's own trade (aggregated or
        # foreign shares appearing) is foreign activity: the BUY is a FAIL and the
        # run stops before any SELL, so no foreign share is ever sold.
        world = self.world
        original = world.execute

        def execute(args):
            trade = original(args)
            if args["action"] == "buy":
                world.positions[(MARKET, "yes")] += 7  # shares the run did not buy
            return trade
        world.execute = execute
        results = self.run_suite()
        self.assertEqual(results["SW-LIFE-01"], "FAIL")
        self.assertEqual([p["action"] for p in world.posts], ["buy"])
        self.assertEqual(world.positions[(MARKET, "yes")], 3 + 7)  # 1.5 $SIM -> 3 shares, untouched

    def test_sell_quantity_is_bounded_by_the_run_shares(self):
        from provider_certification.cert_sim_write import SimWriteRun
        run = SimWriteRun(self.ctx, authorization(), deps=fake_deps(self.world), journal_dir=self.root / "j",
                          kill_switch_path=self.root / "k.json", pacer=self.pacer, now=NOW)
        run.owned = Decimal("2")
        with self.assertRaises(CertificationRefused) as raised:
            run.sell_case("SW-LIFE-03", "2.5", "sell-x", full=True)
        self.assertEqual(raised.exception.code, "SELL_EXCEEDS_RUN_SHARES")
        self.assertEqual(self.world.posts, [])

    def test_pre_existing_positions_changing_stops_the_run(self):
        world = self.world
        original = world.execute

        def execute(args):
            trade = original(args)
            world.positions[(OTHER, "no")] -= 1  # something touched a protected position
            return trade
        world.execute = execute
        results = self.run_suite()
        self.assertEqual(results["SW-LIFE-01"], "FAIL")
        self.assertEqual([p["action"] for p in world.posts], ["buy"])

    def test_truncated_position_list_blocks_before_any_write(self):
        # Review B1: a pre-existing position past the first page must never let the
        # isolation check pass. 200 positions elsewhere + 7 shares on the run market.
        for i in range(200):
            self.world.positions[("m-%03d" % i, "yes")] = Decimal(1)
        self.world.positions[(MARKET, "yes")] = Decimal(7)
        results = self.run_suite()
        self.assertTrue(all(results[c] == "BLOCKED" for c in ALL))
        self.assertEqual(self.world.posts, [])
        self.assertEqual(self.world.positions[(MARKET, "yes")], 7)
        self.assertEqual(self.pacer.history, [])

    def test_unknown_completeness_of_the_position_list_blocks(self):
        reads = FakeReads(self.world)
        original = reads.positions
        reads.positions = lambda **kw: {"positions": original(**kw)["positions"], "page": {}}
        self.ctx.reads = reads
        results = self.run_suite()
        self.assertTrue(all(results[c] == "BLOCKED" for c in ALL))
        self.assertEqual(self.world.posts, [])

    def test_position_list_truncated_after_a_write_stops_the_run(self):
        world = self.world
        original = world.execute

        def execute(args):
            trade = original(args)
            for i in range(201):
                world.positions[("m-%03d" % i, "no")] = Decimal(1)
            return trade
        world.execute = execute
        results = self.run_suite()
        self.assertNotEqual(results["SW-LIFE-01"], "PASS")
        self.assertEqual([p["action"] for p in world.posts], ["buy"])

    def test_idempotency_needs_a_local_refusal_without_any_post(self):
        # Review B2: with a broken local guard the repeat reaches the provider. Whatever
        # the provider answers (a 400 or an ambiguous outcome), the case is a FAIL.
        for error in (FakeProviderError("VALIDATION_ERROR", status=400),
                      FakeProviderError("AMBIGUOUS_COMMIT"),
                      __import__("provider_certification.fakes", fromlist=["FakeAmbiguous"]).FakeAmbiguous()):
            with self.subTest(error=error.code):
                self.setUp()
                results = self.run_suite(broken_idempotency=error)
                self.assertEqual(results["SW-IDEM-01"], "FAIL")
                self.assertNotIn("SW-LIFE-02", results)
                self.assertEqual([p["action"] for p in self.world.posts], ["buy"])
                entry = [json.loads(line) for line in
                         (self.root / "evidence" / "evidence.jsonl").read_text().splitlines()
                         if json.loads(line)["case_id"] == "SW-IDEM-01"][0]
                self.assertEqual(entry["evidence"]["trade_posts_built"], 1)

    def test_idempotency_refusal_must_be_the_local_duplicate_refusal(self):
        from provider_certification.fakes import FakeAmbiguous
        with_status = FakeAmbiguous()
        with_status.status = 409
        for error in (FakeProviderError("IDEMPOTENCY_CONFLICT"), FakeProviderError("AMBIGUOUS_COMMIT"),
                      with_status):
            with self.subTest(error=(error.code, error.status)):
                self.setUp()
                results = self.run_suite(duplicate_error=error)
                self.assertEqual(results["SW-IDEM-01"], "FAIL")
                self.assertEqual([p["action"] for p in self.world.posts], ["buy"])

    def test_idempotency_pass_records_zero_posts(self):
        self.run_suite()
        entry = [json.loads(line) for line in (self.root / "evidence" / "evidence.jsonl").read_text().splitlines()
                 if json.loads(line)["case_id"] == "SW-IDEM-01"][0]
        self.assertEqual((entry["result"], entry["evidence"]["trade_posts_built"]), ("PASS", 0))

    def test_sell_must_move_the_position_by_exactly_the_requested_shares(self):
        world = self.world
        original = world.execute

        def execute(args):
            trade = original(args)
            if args["action"] == "sell":
                world.positions[(MARKET, "yes")] += Decimal("0.5")  # sold less than requested
            return trade
        world.execute = execute
        results = self.run_suite()
        self.assertEqual(results["SW-LIFE-02"], "FAIL")
        self.assertNotIn("SW-LIFE-03", results)

    def test_single_attempt_cooldown_is_not_verifiable(self):
        results = self.run_suite(authorization(cases=["SW-LIFE-01", "SW-FREE-01"], max_buys=1))
        self.assertEqual(results["SW-LIFE-01"], "PASS")
        self.assertEqual(results["SW-FREE-01"], "NOT_VERIFIABLE")

    def test_evidence_keeps_no_raw_trade_rows(self):
        self.run_suite()
        for line in (self.root / "evidence" / "evidence.jsonl").read_text().splitlines():
            entry = json.loads(line)
            for key in ("state_before", "state_after"):
                if entry[key] is not None:
                    self.assertNotIn("trades", entry[key])
                    self.assertLessEqual(set(entry[key]), {"position", "other_side", "balance",
                                                           "outside_sha256", "trade_count"})

    def test_authorization_is_checked_before_anything(self):
        auth = authorization(agent_id="another-agent")
        with self.assertRaises(CertificationRefused):
            self.run_suite(auth)
        self.assertEqual((self.world.gets, self.world.posts), ([], []))

    def test_missing_pr99_controls_block_every_case(self):
        with patch.object(execution_pkg, "sim_order", SimpleNamespace(), create=True):
            results = run_sim_write(self.ctx, authorization(), journal_dir=self.root / "j",
                                    kill_switch_path=self.root / "k.json", pacer=self.pacer, now=NOW)
        self.assertTrue(all(results[c] == "BLOCKED" for c in ALL))
        self.assertEqual((self.world.gets, self.world.posts), ([], []))


class FollowUp100Tests(unittest.TestCase):
    """FU-100-T (review of #100 at 69a74b4), assigned to 102-B: uncovered FAIL branches."""

    setUp = SimWriteTests.setUp
    run_suite = SimWriteTests.run_suite

    def test_idempotency_fails_when_history_changes_without_a_post(self):
        from provider_certification.cert_sim_write import SimWriteRun
        original, seen = SimWriteRun._manual, []

        def manual(run, args):
            if args in seen:  # the duplicate probe: a foreign trade appears meanwhile
                self.world.trades.append({"trade_id": "t-foreign", "market_id": MARKET, "side": "yes",
                                          "action": "buy", "shares": "1", "cost": "0.5"})
            seen.append(args)
            return original(run, args)

        with patch.object(SimWriteRun, "_manual", manual):
            results = self.run_suite()
        self.assertEqual(results["SW-IDEM-01"], "FAIL")
        self.assertNotIn("SW-LIFE-02", results)
        entry = [json.loads(line) for line in (self.root / "evidence" / "evidence.jsonl").read_text().splitlines()
                 if json.loads(line)["case_id"] == "SW-IDEM-01"][0]
        self.assertEqual((entry["evidence"]["refused_locally"], entry["evidence"]["trade_posts_built"],
                          entry["evidence"]["history_unchanged"]), (True, 0, False))
        self.assertEqual([p["action"] for p in self.world.posts], ["buy"])

    def test_balance_not_reconciling_with_the_trades_is_a_fail(self):
        world, original = self.world, self.world.execute

        def execute_with_hidden_charge(args):
            trade = original(args)
            world.balance -= Decimal("0.01")  # a debit no trade row explains
            return trade
        world.execute = execute_with_hidden_charge
        results = self.run_suite()
        self.assertEqual(results["SW-RECON-02"], "FAIL")
        entry = [json.loads(line) for line in (self.root / "evidence" / "evidence.jsonl").read_text().splitlines()
                 if json.loads(line)["case_id"] == "SW-RECON-02"][0]
        self.assertNotEqual(entry["evidence"]["expected_from_trades"], entry["evidence"]["balance_end"])


if __name__ == "__main__":
    unittest.main()
