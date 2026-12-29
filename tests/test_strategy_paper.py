"""Offline PAPER engine: rules, budgets, shared depth, restart. No provider."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from simmer_master.execution.paper import PaperLedger, Snapshot
from simmer_master.strategy_config import ConfigStore
from simmer_master.strategy_paper import uses_game, EngineError, PaperStrategyEngine
from simmer_master.strategy_runtime import PaperRuntime

TOKEN = "tok"


def book(second, bid="0.4", ask="0.5", depth="100", *, token=TOKEN, status="OPEN", bids=None, asks=None):
    stamp = second * 1000
    bids = ((bid, depth),) if bids is None else bids
    asks = ((ask, depth),) if asks is None else asks
    return Snapshot(token, stamp, f"h-{second}", f"h-{second}", stamp, bids, asks, bids, asks, status)


def cond(op, value, field="ask_micros"):
    return {"op": op, "field": field, "value": value}


def branch(condition, action="buy", quantity=2, name="b", expires=60):
    return {"id": name, "condition": {"version": 1, "condition": condition}, "action": action,
            "quantity": quantity, "expires_after_s": expires}


def recipe(*branches, market=TOKEN):
    return {"version": 1, "market": market, "branches": list(branches)}


CHEAP = {"op": "ONCE", "condition": cond("LTE", 500000)}


class GameFieldTests(unittest.TestCase):
    def test_a_tape_of_prices_has_no_game(self):
        from simmer_master.replay.strategy_rules import compile_replay_strategy
        rules = recipe(branch({"op": "GTE", "field": "goals_total", "value": 1}))
        with self.assertRaisesRegex(ValueError, "Unknown field"):
            compile_replay_strategy(rules)
        self.assertTrue(uses_game(rules))
        self.assertFalse(uses_game(recipe(branch(CHEAP))))


class EngineTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.engine = self.reopen()
        self.engine.arm()

    def reopen(self, fee="0"):
        self.ledger = PaperLedger(self.root, "fixture", mode="PAPER", opening_cash="100", fee_rate=fee, freshness_ms=5000)
        return PaperStrategyEngine(self.ledger)

    def add(self, name, rules=None, *, budget="10", cap="20", positions=10, start=True, **kw):
        self.engine.create(name, token=TOKEN, recipe=rules or recipe(branch(CHEAP)), budget=budget,
                           max_quantity=cap, max_positions=positions, now_ms=1, **kw)
        if start:
            self.engine.change(name, "start", now_ms=1)

    def step(self, second, **kw):
        out = self.engine.step(book(second, **kw), now_ms=second * 1000)
        return {row["strategy"]: row["outcome"] for row in out["results"]} if out["status"] == "EVALUATED" else out["status"]

    def of(self, name):
        return next(row for row in self.engine.report()["strategies"] if row["strategy"] == name)

    def test_a_void_market_closes_with_different_costs_after_a_partial_sale(self):
        """#269 R2-1: the ledger gives back its own average cost, so the strategies share exactly that."""
        for sold, results in (("0", ("0", "0")), ("1", None)):
            with self.subTest(sold=sold):
                self.setUp()
                self.add("a", start=True)
                self.step(1), self.step(2)
                self.add("b", recipe(branch({"op": "ONCE", "condition": cond("GT", 0)})))
                self.step(3), self.step(4, ask="0.9")
                self.assertEqual([self.of(name)["basis"] for name in "ab"], ["1", "9/5"])
                if sold != "0":
                    self.engine.cashout("a", quantity=sold, snapshot=book(5, bid="0.4", ask="0.9"), now_ms=5000, request="r")
                before = sum(F(self.of(name)["realized_net"]) - F(self.of(name)["basis"]) for name in "ab")
                receipt = self.engine.settle(TOKEN, outcome="VOID", evidence_id="result-0001-abcdef", now_ms=6000)
                rows = [self.of(name) for name in "ab"]
                self.assertEqual([row["quantity"] for row in rows], ["0", "0"])
                self.assertEqual(sum(F(row["realized_net"]) for row in rows), before + F(receipt["gross"]))
                if results:
                    self.assertEqual(tuple(row["realized_net"] for row in rows), results)
                self.assertEqual(F(self.ledger.state()["cash"]), 100 + sum(F(row["realized_net"]) for row in rows))
                self.ledger.audit()
                self.reopen()  # the same accounts come out of the receipts

    def test_a_result_pays_every_share_its_own_part(self):
        for payout, net in (("0", "-1"), ("0.25", "-1/2"), ("1", "1")):
            with self.subTest(payout=payout):
                self.setUp()
                self.add("s")
                self.step(1), self.step(2)
                self.engine.settle(TOKEN, outcome="RESOLVED", payout=payout, evidence_id="result-0001-abcdef", now_ms=3000)
                self.assertEqual(self.of("s")["realized_net"], net)
                self.reopen()

    def test_a_rule_that_exchanges_nothing_leaves_no_receipt(self):
        """#269 R2-2"""
        self.add("s", recipe(branch(cond("GTE", 0, "bid_micros"))))
        self.step(1)
        for second in range(2, 6):
            self.assertEqual(self.step(second, asks=())["s"], ["BUY_UNFILLED", "DECIDED"])
        self.assertEqual(self.ledger.state()["receipt_count"], 0)
        self.step(6), self.engine.change("s", "stop", now_ms=6000)
        self.engine.edit("s", recipe=recipe(branch(cond("GTE", 0), "sell")), budget="10", max_quantity="20", max_positions=1, now_ms=6000)
        self.engine.change("s", "start", now_ms=6000)
        self.step(7)
        self.assertEqual((self.step(8, bids=())["s"][0], self.of("s")["quantity"]), ("SELL_UNFILLED", "2"))
        self.assertEqual(self.ledger.state()["receipt_count"], 1)

    def test_only_a_true_rule_buys_and_only_on_a_later_book(self):
        self.add("never", recipe(branch(cond("GTE", 1000000))))
        self.add("cheap")
        self.assertEqual(self.step(1), {"cheap": ["DECIDED"], "never": ["NO_ACTION"]})
        self.assertEqual(self.ledger.state()["receipt_count"], 0)
        self.assertEqual(self.step(1), {"cheap": ["NOT_NEW"], "never": ["NOT_NEW"]})
        # The price of the later book is paid, not the one that was decided on.
        self.assertEqual(self.step(2, ask="0.6"), {"cheap": ["BUY_FILLED"], "never": ["NO_ACTION"]})
        self.assertEqual((self.of("cheap")["quantity"], F(self.of("cheap")["basis"])), ("2", F("1.2")))
        self.assertEqual(self.of("never")["quantity"], "0")

    def test_and_or_not_decide(self):
        a, b = cond("LTE", 500000), cond("GTE", 450000, "bid_micros")  # true, false on the default book
        for name, rule, fires in (("and", {"op": "AND", "children": [a, b]}, False),
                                  ("or", {"op": "OR", "children": [a, b]}, True),
                                  ("not", {"op": "NOT", "children": [b]}, True)):
            with self.subTest(name):
                self.add(name, recipe(branch(rule)))
        self.assertEqual(self.step(1), {"and": ["NO_ACTION"], "or": ["DECIDED"], "not": ["DECIDED"]})

    def test_a_missing_side_is_unknown_and_never_zero(self):
        self.add("s", recipe(branch(cond("LTE", 500000, "bid_micros"))))
        self.assertEqual(self.step(1, bids=()), {"s": ["NO_ACTION"]})
        self.assertEqual(self.step(2), {"s": ["DECIDED"]})

    def test_budget_and_quantity_limits_are_enforced(self):
        always = recipe(branch(cond("GT", 0), quantity=4))
        self.add("poor", always, budget="3")
        self.add("capped", always, cap="6")
        self.step(1)
        self.assertEqual(self.step(2), {"capped": ["BUY_FILLED", "DECIDED"], "poor": ["BUY_FILLED", "DECIDED"]})
        self.assertEqual(self.step(3), {"capped": ["MAX_QUANTITY", "DECIDED"], "poor": ["BUDGET", "DECIDED"]})
        self.assertEqual((self.of("poor")["basis"], self.of("poor")["quantity"], self.of("capped")["quantity"]), ("2", "4", "4"))
        self.assertEqual(self.ledger.state()["receipt_count"], 2)
        self.ledger.audit()

    def test_the_number_of_open_entries_is_limited_until_flat(self):
        self.add("s", recipe(branch(cond("GT", 0), quantity=1)), positions=2)
        got = [self.step(n)["s"][0] for n in range(1, 5)]
        self.assertEqual(got, ["DECIDED", "BUY_FILLED", "BUY_FILLED", "MAX_POSITIONS"])
        self.engine.cashout("s", quantity="1", snapshot=book(5), now_ms=5000, request="half")
        self.assertEqual(self.step(6)["s"][0], "MAX_POSITIONS")
        self.engine.cashout("s", quantity="1", snapshot=book(7), now_ms=7000, request="rest")
        self.assertEqual(self.step(8)["s"][0], "BUY_FILLED")
        self.assertEqual(self.of("s")["open_entries"], 1)

    def test_two_engines_on_one_account_never_fill_twice(self):
        self.add("s")
        self.step(1)
        other = PaperStrategyEngine(self.ledger)
        other.arm()
        with ThreadPoolExecutor(8) as pool:
            jobs = [pool.submit(engine.step, book(2), now_ms=2000) for engine in (self.engine, other) * 8]
            got = [job.result()["results"][0]["outcome"] for job in jobs]
        self.assertEqual((got.count(["BUY_FILLED"]), got.count(["NOT_NEW"])), (1, 15))
        self.assertEqual((self.of("s")["quantity"], self.ledger.state()["receipt_count"]), ("2", 1))

    def test_budgets_cannot_promise_more_than_the_account_holds(self):
        self.add("a", budget="60")
        with self.assertRaisesRegex(EngineError, "^ENGINE_BUDGET_UNFUNDED$"):
            self.add("b", budget="41")
        self.step(1), self.step(2)
        with self.assertRaisesRegex(EngineError, "^ENGINE_BUDGET_UNFUNDED$"):
            self.add("b", budget="41")
        self.add("b", budget="40")

    def test_same_token_strategies_keep_their_own_accounts_and_share_depth(self):
        for name in ("a", "b"):
            self.add(name)
        self.step(1)
        self.assertEqual(sorted(self.step(2, depth="3").values()), [["BUY_FILLED"], ["BUY_PARTIAL"]])
        # Three shares were visible: they are not sold twice.
        self.assertEqual(F(self.of("a")["quantity"]) + F(self.of("b")["quantity"]), 3)
        with self.assertRaisesRegex(EngineError, "^ENGINE_QUANTITY$"):
            self.engine.cashout("a", quantity="2.5", snapshot=book(3), now_ms=3000, request="r")
        before = self.of("b")
        sold = self.engine.cashout("a", quantity="1", snapshot=book(3, bid="0.7", ask="0.8"), now_ms=3000, request="r")
        again = self.engine.cashout("a", quantity="1", snapshot=book(4, bid="0.9", ask="0.95"), now_ms=4000, request="r")
        self.assertEqual(sold, again)
        self.assertEqual(self.of("b"), before)
        self.assertEqual(F(self.of("a")["realized_net"]), F("0.2"))
        self.ledger.audit()

    def test_no_strategy_is_always_served_first(self):
        for name in ("a", "b"):
            self.add(name, recipe(branch(cond("GTE", 1000000))))
        first = [self.engine.step(book(n), now_ms=n * 1000)["results"][0]["strategy"] for n in range(1, 21)]
        self.assertTrue(4 <= first.count("a") <= 16, first)

    def test_different_costs_on_one_token_are_not_averaged_between_strategies(self):
        self.add("a")
        self.add("b", start=False)
        self.step(1), self.step(2)
        self.engine.change("b", "start", now_ms=3000)
        self.step(3, bid="0.1", ask="0.2"), self.step(4, bid="0.1", ask="0.2")
        self.assertEqual((F(self.of("a")["basis"]), F(self.of("b")["basis"])), (1, F("0.4")))
        self.engine.cashout("b", quantity="2", snapshot=book(5, bid="0.3", ask="0.4"), now_ms=5000, request="r")
        self.assertEqual((F(self.of("b")["realized_net"]), F(self.of("a")["realized_net"])), (F("0.2"), 0))

    def test_stop_loss_take_profit_and_rule_exit(self):
        self.add("stop", stop_loss="0.5")
        self.add("take", take_profit="0.5")
        self.add("rule", recipe(branch(CHEAP), branch(cond("GTE", 700000, "bid_micros"), "sell", 1, "x")))
        self.step(1), self.step(2)
        self.assertEqual(self.step(3), {"stop": ["NO_ACTION"], "take": ["NO_ACTION"], "rule": ["NO_ACTION"]})
        out = self.step(4, bid="0.8", ask="0.9")
        self.assertEqual((out["take"], out["stop"], out["rule"]), (["TAKE_PROFIT"], ["NO_ACTION"], ["DECIDED"]))
        out = self.step(5, bid="0.2", ask="0.6")
        self.assertEqual((out["stop"], out["rule"]), (["STOP_LOSS"], ["SELL_FILLED"]))
        self.assertEqual([self.of(n)["quantity"] for n in ("stop", "take", "rule")], ["0", "0", "1"])
        kinds = {(e["strategy"], e["kind"]) for e in self.engine.events()}
        self.assertLessEqual({("stop", "STOP_LOSS"), ("take", "TAKE_PROFIT"), ("rule", "RULE")}, kinds)
        self.ledger.audit()

    def test_fees_are_charged_to_the_strategy(self):
        self.root = self.root / "fees"
        self.root.mkdir(mode=0o700)
        self.engine = self.reopen("0.04")
        self.engine.arm()
        self.add("s")
        self.step(1), self.step(2)
        self.assertEqual((F(self.of("s")["fees"]), F(self.of("s")["basis"])), (F("0.02"), F("1.02")))

    def test_a_spread_wider_than_the_stop_closes_at_once(self):
        self.add("s", stop_loss="0.1")
        self.step(1)
        self.assertEqual(self.step(2), {"s": ["BUY_FILLED", "STOP_LOSS"]})
        self.assertEqual((self.of("s")["quantity"], F(self.of("s")["realized_net"])), ("0", F("-0.2")))

    def test_a_book_without_sellers_is_reported_as_unfilled(self):
        self.add("s")
        self.step(1)
        self.assertEqual(self.step(2, asks=()), {"s": ["BUY_UNFILLED"]})
        self.assertEqual(self.of("s")["quantity"], "0")

    def test_an_expired_decision_never_fills(self):
        self.add("s", recipe(branch(CHEAP, expires=2)))
        self.step(1)
        self.assertEqual(self.step(3), {"s": ["EXPIRED"]})
        self.assertEqual(self.of("s")["quantity"], "0")

    def test_stale_suspended_or_foreign_books_change_nothing(self):
        self.add("s")
        self.step(1)
        before = self.engine.report()
        for snapshot, now in ((book(2), 9000), (book(2, status="SUSPENDED"), 2000), (book(3), 2000), (None, 2000)):
            self.assertEqual(self.engine.step(snapshot, now_ms=now)["status"], "NO_QUALIFIED_BOOK")
        self.assertEqual(self.engine.step(book(2, token="other"), now_ms=2000)["results"], [])
        self.assertEqual(self.engine.report(), before)

    def test_book_outside_local_datetime_range_changes_nothing(self):
        self.add("fixture", recipe(branch(cond("GT", 1000000))))
        last_valid_ms = 253402300799999  # 9999-12-31T23:59:59.999Z
        before = self.engine.report(), self.ledger.state(), self.engine.events()
        for stamp in (last_valid_ms + 1, 2**53 - 1):
            with self.subTest(stamp=stamp):
                invalid = replace(book(1), event_ms=stamp, rest_event_ms=stamp)
                self.assertEqual(self.engine.step(invalid, now_ms=stamp),
                                 {"status": "NO_QUALIFIED_BOOK", "results": []})
                self.assertEqual((self.engine.report(), self.ledger.state(), self.engine.events()), before)
        valid = replace(book(1), event_ms=last_valid_ms, rest_event_ms=last_valid_ms)
        self.assertEqual(self.engine.step(valid, now_ms=last_valid_ms),
                         {"status": "EVALUATED", "results": [{"strategy": "fixture", "outcome": ["NO_ACTION"]}]})
        self.assertEqual(self.of("fixture")["last_book_ms"], last_valid_ms)
        self.assertEqual(self.ledger.state(), before[1])

    def _local_state(self):
        with self.ledger._connect() as con:
            requests = con.execute("SELECT * FROM ps_cashouts ORDER BY request").fetchall()
        return self.engine.report(), self.ledger.state(), self.engine.events(), requests

    def test_unrepresentable_book_and_clock_cannot_change_queued_state(self):
        self.add("fixture")
        self.step(1), self.step(2)
        last_valid_ms = 253402300799999
        self.engine.ask_cashout("fixture", request="fixture-request", now_ms=last_valid_ms, expires_after_s=60)
        before = self._local_state()
        invalid = replace(book(3), event_ms=last_valid_ms + 1, rest_event_ms=last_valid_ms + 1)
        self.assertEqual(self.engine.serve_cashouts(invalid, now_ms=last_valid_ms + 1), [])
        self.assertEqual(self.engine.step(invalid, now_ms=last_valid_ms + 1),
                         {"status": "NO_QUALIFIED_BOOK", "results": []})
        self.assertEqual(self._local_state(), before)
        self.assertEqual(self.engine.serve_cashouts(invalid, now_ms=last_valid_ms), [])
        self.assertEqual(self._local_state(), before)
        with self.assertRaisesRegex(EngineError, "ENGINE_TIMESTAMP_RANGE"):
            self.engine.cashout("fixture", quantity="1", snapshot=invalid, now_ms=last_valid_ms + 1,
                                request="fixture-direct")
        self.assertEqual(self._local_state(), before)
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self._local_state(), before)

    def test_clock_only_expiry_is_independent_of_rejected_book(self):
        self.add("fixture")
        self.step(1), self.step(2)
        self.engine.ask_cashout("fixture", request="fixture-expiry", now_ms=3000, expires_after_s=1)
        before = self._local_state()
        invalid = replace(book(3), event_ms=253402300800000, rest_event_ms=253402300800000)
        self.assertEqual(self.engine.serve_cashouts(invalid, now_ms=253402300800000), [])
        self.assertEqual(self._local_state(), before)
        self.assertEqual(self.engine.serve_cashouts(invalid, now_ms=4000), [("fixture-expiry", "EXPIRED")])
        self.assertEqual((self.engine.report(), self.ledger.state(), self.engine.events()), before[:3])
        self.assertEqual(self.engine.serve_cashouts(invalid, now_ms=4000), [])

    def test_restart_needs_arming_and_continues_without_repeating(self):
        self.add("s")
        self.step(1)
        self.engine = self.reopen()
        self.assertEqual(self.step(2), "NOT_ARMED")
        self.engine.arm()
        self.assertEqual(self.step(2), {"s": ["BUY_FILLED"]})
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self.step(2), {"s": ["NOT_NEW"]})
        # ONCE stays used across the restart.
        self.assertEqual(self.step(3), {"s": ["NO_ACTION"]})
        self.assertEqual(self.of("s")["quantity"], "2")

    def test_a_failure_during_a_fill_leaves_no_trace(self):
        self.add("s")
        self.step(1)
        before = self.ledger.state(), self.engine.report(), self.engine.events()
        real = self.engine._event
        self.engine._event = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("crash"))
        with self.assertRaises(RuntimeError):
            self.step(2)
        self.engine._event = real
        self.assertEqual((self.ledger.state(), self.engine.report(), self.engine.events()), before)
        self.assertEqual(self.step(2), {"s": ["BUY_FILLED"]})

    def test_halt_survives_restart_and_forgets_waiting_decisions(self):
        self.add("s")
        self.step(1)
        self.engine.halt(now_ms=1500)
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self.step(2), "NOT_ARMED")
        with self.assertRaisesRegex(EngineError, "^ENGINE_HALTED$"):
            self.engine.cashout("s", quantity="1", snapshot=book(2), now_ms=2000, request="r")
        self.engine.release(now_ms=2500)
        self.assertEqual(self.step(3), {"s": ["NO_ACTION"]})
        self.assertEqual(self.of("s")["quantity"], "0")

    def test_stop_keeps_the_position_and_remove_needs_it_closed(self):
        self.add("s", stop_loss="0.5")
        self.step(1), self.step(2)
        self.engine.change("s", "stop", now_ms=2500)
        self.assertEqual(self.step(3, bid="0.1", ask="0.2"), {})
        self.assertEqual(self.of("s")["quantity"], "2")
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
            self.engine.change("s", "remove", now_ms=3000)
        self.engine.cashout("s", quantity="2", snapshot=book(4), now_ms=4000, request="r")
        self.engine.change("s", "remove", now_ms=5000)
        for verb in ("start", "stop", "remove", "sell"):
            with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
                self.engine.change("s", verb, now_ms=6000)

    def test_invalid_definitions_are_refused(self):
        good = recipe(branch(CHEAP))
        for kw in (dict(recipe=recipe(branch(CHEAP), market="other")), dict(budget="0"), dict(max_quantity="0"),
                   dict(stop_loss="1.5"), dict(take_profit="0"), dict(recipe={}), dict(budget=5), dict(max_positions=0), dict(max_positions=True)):
            with self.subTest(kw=kw), self.assertRaises(ValueError):
                self.engine.create("x", **(dict(token=TOKEN, recipe=good, budget="1", max_quantity="1", max_positions=1, now_ms=1) | kw))
        self.add("x")
        with self.assertRaisesRegex(EngineError, "^ENGINE_STRATEGY_EXISTS$"):
            self.add("x")
        self.assertEqual(len(self.engine.report()["strategies"]), 1)

    def test_the_account_has_one_owner_and_tampering_is_detected(self):
        self.add("s")
        self.step(1), self.step(2)
        with self.assertRaisesRegex(ValueError, "runtime admission path"):
            self.ledger.execute(key="k" * 32, token=TOKEN, side="SELL", quantity="1", limit_price="0.1",
                                snapshot=book(3), now_ms=3000)
        with self.ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET qty='1'")
        with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
            self.reopen()
        self.ledger.audit()

    def test_a_receipt_without_a_strategy_stops_the_engine(self):
        self.add("s", recipe(branch(cond("GTE", 1000000))))
        self.step(1), self.step(2, asks=())
        with self.ledger._connect() as con:  # an empty fill moves no money, yet nobody owns it
            self.ledger._match(con, "k" * 32, TOKEN, "BUY", F(1), F(1), "0" * 64, book(3, asks=()), 3000)
        with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
            self.engine.report()

    def test_losses_shrink_the_budget_and_what_the_account_still_owes(self):
        self.add("s", recipe(branch(CHEAP), branch({"op": "ONCE", "condition": cond("LTE", 100000, "bid_micros")},
                                                   quantity=3, name="again")), budget="2")
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="2", snapshot=book(3, bid="0.1"), now_ms=3000, request="r")
        self.assertEqual(F(self.of("s")["realized_net"]), F("-0.8"))
        self.step(4, bid="0.1")
        self.assertEqual(self.step(5), {"s": ["BUDGET"]})  # 1.5 would fit in 2, not in what is left
        with self.assertRaisesRegex(EngineError, "^ENGINE_BUDGET_UNFUNDED$"):
            self.add("more", budget="98.01")
        self.add("exact", budget="98")

    def test_a_removed_strategy_gives_its_budget_back(self):
        self.add("a", budget="60", start=False)
        self.engine.change("a", "remove", now_ms=2)
        self.add("b", budget="100")

    def test_stopping_forgets_the_waiting_decision(self):
        self.add("s")
        self.step(1)
        self.engine.change("s", "stop", now_ms=1500)
        self.engine.change("s", "start", now_ms=1600)
        self.assertEqual(self.step(2), {"s": ["NO_ACTION"]})

    def test_release_does_not_arm_the_engine(self):
        self.add("s")
        self.engine.halt(now_ms=1)
        self.engine.release(now_ms=2)
        self.assertEqual(self.step(1), "NOT_ARMED")

    def test_a_rule_sells_at_most_what_the_strategy_owns(self):
        self.add("s", recipe(branch(CHEAP), branch(cond("GTE", 700000, "bid_micros"), "sell", 5, "x")))
        self.add("other")
        self.step(1), self.step(2), self.step(3, bid="0.7", ask="0.8")
        self.assertEqual(self.step(4)["s"], ["SELL_FILLED"])
        self.assertEqual((self.of("s")["quantity"], self.of("other")["quantity"]), ("0", "2"))

    def test_an_unfilled_buy_is_not_an_open_entry(self):
        self.add("s", recipe(branch(cond("GT", 0, "bid_micros"), quantity=1)), positions=2)
        got = [self.step(n, **({"asks": ()} if n == 3 else {}))["s"][0] for n in range(1, 6)]
        self.assertEqual(got, ["DECIDED", "BUY_FILLED", "BUY_UNFILLED", "BUY_FILLED", "MAX_POSITIONS"])

    def test_a_protective_exit_cancels_the_decision_of_that_book(self):
        self.add("s", recipe(branch(cond("GT", 0))), stop_loss="0.1")
        self.step(1)
        self.assertEqual(self.step(2), {"s": ["BUY_FILLED", "STOP_LOSS"]})
        self.assertEqual(self.step(3), {"s": ["DECIDED"]})

    def test_a_refusal_undoes_everything_that_strategy_did_on_the_book(self):
        self.add("s", stop_loss="0.5")
        self.step(1)
        with patch.object(PaperStrategyEngine, "_protect", side_effect=ValueError):
            self.assertEqual(self.step(2), {"s": ["DENIED"]})
        self.assertEqual((self.of("s")["quantity"], self.ledger.state()["receipt_count"]), ("0", 0))
        self.assertEqual(self.step(3), {"s": ["BUY_FILLED"]})

    def test_evaluation_denial_is_a_persistent_fixed_notice(self):
        for name in ("fixture_a", "fixture_b"):
            self.add(name)
        before_report, before_ledger = self.engine.report(), self.ledger.state()
        last = self.engine.events()[-1]["seq"]
        self.engine.delivered(last)
        with patch.object(PaperStrategyEngine, "_evaluate", side_effect=ValueError("PRIVATE_FIXTURE_SENTINEL")):
            for stamp in (1, 1, 2, 1):
                self.assertEqual(self.step(stamp), {"fixture_a": ["DENIED"], "fixture_b": ["DENIED"]})
            self.assertEqual(self.engine.report(), before_report)
            self.assertEqual(self.ledger.state(), before_ledger)
            self.engine = self.reopen()
            self.engine.arm()
            self.assertEqual(self.step(1), {"fixture_a": ["DENIED"], "fixture_b": ["DENIED"]})
        events = self.engine.events(after=last)
        self.assertEqual(len(events), 4)
        self.assertEqual({(e["strategy"], e["book_ms"]) for e in events},
                         {(name, stamp) for name in ("fixture_a", "fixture_b") for stamp in (1000, 2000)})
        for event in events:
            self.assertEqual(event["kind"], "EVALUATION_DENIED")
            self.assertIsNone(event["receipt"])
            self.assertEqual(set(event), {"seq", "strategy", "at_ms", "kind", "receipt", "book_ms"})
        self.assertNotIn("PRIVATE_FIXTURE_SENTINEL", repr(events))
        self.assertEqual(self.engine.events(after=last, notices=True), events)
        history = self.engine.notifications()["history"]
        self.assertEqual(self.engine.undelivered(), [event | {"history": history} for event in events])
        self.assertEqual(self.engine.report(), before_report)
        self.assertEqual(self.ledger.state(), before_ledger)

    def test_fees_are_charged_on_exit_too(self):
        self.root = self.root / "exit-fees"
        self.root.mkdir(mode=0o700)
        self.engine = self.reopen("0.04")
        self.engine.arm()
        self.add("s")
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="2", snapshot=book(3), now_ms=3000, request="r")
        own = self.of("s")
        self.assertEqual(F(own["realized_net"]), F("0.8") - 1 - F(own["fees"]))
        self.assertGreater(F(own["fees"]), F("0.02"))

    def test_altered_profit_is_detected_against_the_cash(self):
        self.add("s")
        self.step(1), self.step(2)
        with self.ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET realized='5'")
        with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
            self.engine.report()

    def test_a_protective_exit_counts_only_the_depth_still_available(self):
        """R1 B1: the second seller must not be judged on bids the first one took."""
        for name in ("a", "b"):
            self.add(name, take_profit="0.5")
        self.step(1), self.step(2)
        thin = (("0.8", "2"), ("0.1", "100"))
        self.assertEqual(sorted(self.step(3, bids=thin, ask="0.9").values()), [["NO_ACTION"], ["TAKE_PROFIT"]])
        self.assertEqual(sorted(F(self.of(n)["realized_net"]) for n in ("a", "b")), [0, F("0.6")])
        # The other one leaves when new bids really pay the threshold.
        self.step(4, bid="0.85", ask="0.9")
        self.assertEqual({self.of(n)["quantity"] for n in ("a", "b")}, {"0"})
        self.ledger.audit()

    def test_a_rule_sale_and_a_take_profit_do_not_share_the_same_bids(self):
        self.add("s", recipe(branch(CHEAP, quantity=4), branch({"op": "ONCE", "condition": cond("LTE", 300000, "bid_micros")},
                                                              "sell", 2, "x")), take_profit="0.5")
        self.step(1), self.step(2)
        self.assertEqual(self.step(3, bid="0.3"), {"s": ["DECIDED"]})
        self.assertEqual(self.step(4, bids=(("0.9", "2"), ("0.1", "100")), ask="0.95"), {"s": ["SELL_FILLED"]})
        self.assertEqual((self.of("s")["quantity"], F(self.of("s")["realized_net"])), ("2", F("0.8")))

    def test_a_stop_loss_without_enough_bids_waits_and_says_so(self):
        self.add("s", stop_loss="0.5")
        self.step(1), self.step(2)
        for second, bids in ((3, (("0.05", "1"),)), (4, ())):
            self.assertEqual(self.step(second, bids=bids), {"s": ["EXIT_DEPTH_INSUFFICIENT"]})
        self.assertEqual(self.ledger.state()["receipt_count"], 1)
        self.assertEqual(self.step(5, bid="0.05"), {"s": ["STOP_LOSS"]})

    def test_thresholds_include_fees_and_their_exact_value(self):
        self.add("s", take_profit="0.2")
        self.step(1), self.step(2)
        self.assertEqual(self.step(3, bid="0.599999", ask="0.7"), {"s": ["NO_ACTION"]})
        self.assertEqual(self.step(4, bid="0.6", ask="0.7"), {"s": ["TAKE_PROFIT"]})
        self.root = self.root / "tp-fees"
        self.root.mkdir(mode=0o700)
        self.engine = self.reopen("0.04")
        self.engine.arm()
        self.add("s", take_profit="0.2")
        self.step(1), self.step(2)
        self.assertEqual(self.step(3, bid="0.615", ask="0.7"), {"s": ["NO_ACTION"]})  # enough only before the exit fee

    def test_a_stop_loss_fires_at_exactly_its_value(self):
        self.add("s", stop_loss="0.5")
        self.step(1), self.step(2)
        self.assertEqual(self.step(3, bid="0.250001"), {"s": ["NO_ACTION"]})
        self.assertEqual(self.step(4, bid="0.25"), {"s": ["STOP_LOSS"]})

    def test_profits_do_not_raise_the_budget(self):
        """R1 B2."""
        self.add("s", recipe(branch(cond("GT", 0), quantity=2)), budget="2")
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="2", snapshot=book(3, bid="0.99", ask="1"), now_ms=3000, request="r")
        self.assertGreater(F(self.of("s")["realized_net"]), F("0.9"))
        got = [self.step(second)["s"][0] for second in range(4, 7)]
        self.assertEqual(got, ["BUY_FILLED", "BUY_FILLED", "BUDGET"])  # exactly the budget is allowed
        self.assertEqual(F(self.of("s")["basis"]), 2)
        # The profit is not lent to a new strategy: it could still be lost.
        with self.assertRaisesRegex(EngineError, "^ENGINE_BUDGET_UNFUNDED$"):
            self.add("rest", budget="98.01")
        self.add("rest", budget="98")

    def test_a_purchase_that_only_a_raised_budget_would_allow(self):
        """#257 R3-2."""
        self.add("s", recipe(branch(cond("GT", 0), quantity=2)), budget="1.5")
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="2", snapshot=book(3, bid="0.9", ask="0.91"), now_ms=3000, request="r")
        self.assertEqual(F(self.of("s")["realized_net"]), F("0.8"))
        self.assertEqual([self.step(n, bid="0.6", ask=ask)["s"][0] for n, ask in ((4, "0.8"), (5, "0.75"))],
                         ["BUDGET", "BUY_FILLED"])  # 1.6, then exactly 1.5

    def test_the_quantity_limit_can_be_reached_exactly(self):
        self.add("s", recipe(branch(cond("GT", 0), quantity=2)), cap="4")
        self.assertEqual([self.step(n)["s"][0] for n in range(1, 5)], ["DECIDED", "BUY_FILLED", "BUY_FILLED", "MAX_QUANTITY"])

    def test_a_halt_from_another_instance_also_disarms_this_one(self):
        self.add("s")
        other = PaperStrategyEngine(self.ledger)
        other.halt(now_ms=1)
        other.release(now_ms=2)
        self.assertFalse(self.engine.report()["armed"])
        self.assertEqual(self.step(1), "NOT_ARMED")
        self.engine.arm()
        self.assertTrue(self.engine.report()["armed"])
        self.assertEqual(self.step(1), {"s": ["DECIDED"]})
        self.engine.disarm()
        self.assertEqual(self.step(2), "NOT_ARMED")

    def test_a_late_book_does_not_revive_an_expired_decision(self):
        self.add("s", recipe(branch(CHEAP, expires=2)))
        self.step(1)
        self.assertEqual(self.engine.step(book(2), now_ms=6900)["results"][0]["outcome"], ["EXPIRED"])

    def test_a_cashout_request_cannot_change_its_quantity(self):
        self.add("s")
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="1", snapshot=book(3), now_ms=3000, request="r")
        with self.assertRaisesRegex(EngineError, "^ENGINE_REQUEST_REUSED$"):
            self.engine.cashout("s", quantity="0.5", snapshot=book(4), now_ms=4000, request="r")

    def test_shares_moved_between_strategies_are_detected_everywhere(self):
        for name in ("a", "b"):
            self.add(name)
        self.step(1), self.step(2)
        with self.ledger._connect() as con:  # totals still add up
            con.execute("UPDATE ps_strategies SET qty='3',basis='3/2' WHERE id='a'")
            con.execute("UPDATE ps_strategies SET qty='1',basis='1/2' WHERE id='b'")
        for action in (self.engine.report, self.reopen, lambda: self.add("c"),
                       lambda: self.engine.cashout("a", quantity="1", snapshot=book(3), now_ms=3000, request="r")):
            with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
                action()

    def test_an_evaluation_stops_when_the_totals_do_not_add_up(self):
        self.add("s")
        self.step(1), self.step(2)
        for change in ("UPDATE wallet SET cash='98'", "UPDATE positions SET qty='5'"):
            with self.subTest(change):
                with self.ledger._connect() as con:
                    before = con.execute("SELECT cash FROM wallet").fetchone(), con.execute("SELECT qty FROM positions").fetchone()
                    con.execute(change)
                with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
                    self.step(3)
                with self.ledger._connect() as con:
                    con.execute("UPDATE wallet SET cash=?", before[0])
                    con.execute("UPDATE positions SET qty=?", before[1])

    def test_a_receipt_assigned_to_nobody_is_detected(self):
        self.add("s")
        self.step(1), self.step(2)
        with self.ledger._connect() as con:
            con.execute("UPDATE ps_events SET strategy=NULL WHERE receipt=1")
        with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
            self.engine.report()

    def version(self, new=None):
        with self.ledger._connect() as con:
            if new is not None:
                con.execute("UPDATE ps_engine SET version=?", (new,))
            return con.execute("SELECT version FROM ps_engine").fetchone()[0]

    def test_an_update_keeps_the_account_and_marks_it(self):
        """From then on an older program, which accepts only its own numbers, refuses it."""
        self.assertEqual(self.version(), 14)
        self.add("s", max_price="0.6")
        self.step(1), self.step(2)
        before = self.engine.report()["strategies"]
        self.assertEqual(before[0]["quantity"], "2")
        self.version(7)
        self.engine = self.reopen()
        self.assertEqual((self.version(), self.engine.report()["strategies"]), (14, before))
        self.engine.halt(now_ms=3000)
        self.version(1)
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual((self.version(), self.engine.report()["halted"]), (14, True))  # the kill switch stays

    def test_an_account_that_does_not_add_up_is_not_marked(self):
        self.add("s")
        self.step(1), self.step(2)
        self.version(1)
        with self.ledger._connect() as con:
            con.execute("UPDATE ps_events SET strategy=NULL WHERE receipt=1")
        with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
            self.reopen()
        self.assertEqual(self.version(), 1)

    def test_only_an_unused_writable_account_of_a_known_version_opens(self):
        for wrong in (0, 15):
            self.version(wrong)
            with self.assertRaisesRegex(EngineError, "^ENGINE_VERSION$"):
                self.reopen()
            self.assertEqual(self.version(), wrong)
        for name in ("receipts", "orders"):
            root = self.root / name
            root.mkdir(mode=0o700)
            terms = dict(mode="PAPER", opening_cash="100", fee_rate="0", freshness_ms=5000)
            ledger = PaperLedger(root, "used", **terms)
            if name == "receipts":
                ledger.execute(key="k" * 32, token=TOKEN, side="BUY", quantity="1", limit_price="1", snapshot=book(1), now_ms=1000)
            else:
                ledger.submit_order(order_id="o" * 32, token=TOKEN, side="BUY", kind="LIMIT", quantity="1", limit_price="0.1",
                                    submitted_ms=1)
            with self.subTest(name), self.assertRaisesRegex(EngineError, "^ENGINE_ACCOUNT_IN_USE$"):
                PaperStrategyEngine(ledger)
            with self.assertRaisesRegex(EngineError, "^ENGINE_LEDGER$"):
                PaperStrategyEngine(PaperLedger.open_existing(root, "used", **terms))

    def test_rules_see_the_quantities_and_the_spread_of_the_book(self):
        for name, rule in (("bid", cond("EQ", 7, "bid_qty")), ("ask", cond("EQ", 9, "ask_qty")),
                           ("spread", cond("EQ", 100000, "spread_micros"))):
            self.add(name, recipe(branch(rule)))
        got = self.step(1, bids=(("0.4", "7"),), asks=(("0.5", "9"),))
        self.assertEqual(got, {name: ["DECIDED"] for name in ("bid", "ask", "spread")})

    def test_a_value_that_cannot_be_exact_is_left_out(self):
        self.add("s", recipe(branch(cond("GT", 0, "bid_qty"))))
        self.assertEqual(self.step(1, depth="1.0000000000001"), {"s": ["NO_ACTION"]})

    def test_an_account_of_the_explicit_runtime_is_not_adopted(self):
        root = self.root / "r101"
        root.mkdir(mode=0o700)
        ledger = PaperLedger(root, "fixture", mode="PAPER", opening_cash="100", fee_rate="0", freshness_ms=5000)
        config = ConfigStore(root / "c.sqlite", provider="local", environment="paper", account="fixture",
                             capabilities={"entry"})
        PaperRuntime(ledger, config)
        with self.assertRaisesRegex(EngineError, "^ENGINE_ACCOUNT_IN_USE$"):
            PaperStrategyEngine(ledger)
        with self.assertRaisesRegex(ValueError, "strategy engine account"):
            PaperRuntime(self.ledger, config)


if __name__ == "__main__":
    unittest.main()
