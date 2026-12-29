"""Several outcomes bought together, what each result gives, a hedge after a gain. Offline and synthetic."""
from fractions import Fraction
import json
import random
import unittest

from simmer_master.strategy_paper import EngineError
from simmer_master.strategy_paper_mcp import ACTIONS
from simmer_master.strategy_paper_service import _REQUESTS, operate
from test_strategy_paper import EngineTests, book, branch, cond, recipe

ONCE = recipe(branch({"op": "ONCE", "condition": cond("GT", 0)}, quantity=10))


class DutchTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here. Three outcomes, a, b and c: tokens ta, tb and tc."""

    def bind(self, names="abc"):
        for n, name in enumerate(names):
            self.engine.register_market(name, token="t" + name, provider="kalshi", reference={"m": n}, now_ms=1)

    def dutch(self, start=True, names="abc", **kw):
        self.bind(names)
        self.engine.create_dutch("d", now_ms=1, **{"shares": dict.fromkeys(names, 1), "stake": "20", "max_total": "0.95",
                                                   "complete_within_s": 100, "if_incomplete": "KEEP"} | kw)
        if start:
            self.engine.change_group("d", "start", now_ms=1)

    def offer(self, second, **asks):
        """One book for each named outcome; an ask alone, or (bid, ask) or (bid, ask, size)."""
        out = {}
        for name, price in asks.items():
            bid, ask, *size = price if type(price) is tuple else ("0.01", price)
            row = book(second, bid=bid, ask=ask, token="t" + name, **({"depth": size[0]} if size else {}))
            out[name] = self.engine.step(row, now_ms=second * 1000)["results"][0]["outcome"]
        return out

    def state(self):
        return self.engine.report()["groups"][0]["dutch"]

    def held(self):
        return {row["market"]: row["quantity"] for row in self.engine.report()["strategies"]}

    def kinds(self):
        return [row["kind"] for row in self.engine.events(after=0, limit=100) if row["kind"].startswith("DUTCH")]

    def opened(self, **kw):
        self.dutch(**kw)
        self.offer(1, a="0.4", b="0.3", c="0.2")
        self.offer(2, a="0.4", b="0.3", c="0.2")

    def test_it_waits_for_every_price_and_then_buys_the_same_shares(self):
        self.dutch()
        self.assertEqual(self.offer(1, a="0.4", b="0.3"), {"a": ["DUTCH_PRICES_MISSING"], "b": ["DUTCH_PRICES_MISSING"]})
        self.assertEqual(self.offer(1, c="0.3"), {"c": ["DUTCH_TOO_DEAR"]})
        self.assertEqual(self.offer(2, c="0.25"), {"c": ["DECIDED"]})  # 0.95 is still allowed
        self.assertEqual((self.held(), self.state()), (dict.fromkeys("abc", "0"), {"stage": "OPENING", "sets": 21, "deadline_ms": 102000}))
        self.assertEqual(self.offer(3, a="0.4", b="0.3"), {"a": ["DUTCH_FILLED"], "b": ["DUTCH_FILLED"]})
        self.assertEqual((self.offer(3, c="0.25"), self.held()), ({"c": ["DUTCH_FILLED"]}, dict.fromkeys("abc", "21")))
        self.assertEqual((self.state(), self.kinds()), ({"stage": "OPEN", "sets": 21, "deadline_ms": None}, ["DUTCH_DECIDED", "DUTCH", "DUTCH", "DUTCH", "DUTCH_COMPLETE"]))
        self.assertEqual(self.offer(4, a="0.1", b="0.1", c="0.1"), dict.fromkeys("abc", ["NO_ACTION"]))
        [row] = self.engine.scenarios()
        self.assertEqual((row["dutch"], row["cost"], row["worst"], row["best"]), ("d", "399/20", "-399/20", "21/20"))
        self.assertEqual(row["scenarios"], [{"wins": name, "net": "21/20"} for name in "abc"] + [{"wins": None, "net": "-399/20"}])

    def test_other_shares_and_a_fee(self):
        self.engine._ledger.rate = self.engine._ledger.rate + Fraction(1, 2)
        self.dutch(names="ab", shares={"a": 2, "b": 1}, max_total="1.6", stake="10")
        self.offer(1, a="0.4", b="0.5")  # 2*(0.4+0.12) + 0.5+0.125 = 1.665
        self.assertEqual(self.state()["stage"], "WAITING")
        self.assertEqual(self.offer(2, b="0.4"), {"b": ["DECIDED"]})  # 1.56
        self.offer(3, a="0.4", b="0.4")
        self.assertEqual(self.held(), {"a": "12", "b": "6"})  # 10 / 1.6
        self.assertEqual(self.engine.scenarios()[0]["cost"], "234/25")

    def test_a_leg_never_makes_a_set_dearer_than_allowed(self):
        self.dutch()
        self.offer(1, a="0.4", b="0.3", c="0.2")  # 0.9
        self.assertEqual(self.offer(2, a="0.46"), {"a": ["DUTCH_TOO_DEAR"]})
        self.assertEqual(self.offer(3, a="0.45"), {"a": ["DUTCH_FILLED"]})
        self.assertEqual(self.offer(4, b="0.31"), {"b": ["DUTCH_TOO_DEAR"]})  # a is paid for, c is at 0.2
        self.assertEqual(self.offer(5, c="0.18", b="0.32"), {"c": ["DUTCH_FILLED"], "b": ["DUTCH_FILLED"]})
        self.assertEqual(self.engine.scenarios()[0]["cost"], "399/20")

    def test_a_part_is_completed_at_the_price_that_is_left(self):
        self.dutch(names="ab", stake="9", max_total="0.9")
        self.offer(1, a="0.4", b="0.5")
        self.assertEqual(self.offer(2, a=("0.01", "0.4", "4")), {"a": ["DUTCH_PARTIAL"]})
        self.assertEqual(self.offer(3, a="0.41"), {"a": ["DUTCH_TOO_DEAR"]})
        self.assertEqual(self.offer(4, a="0.4", b=("0.01", "0.5", "3")), {"a": ["DUTCH_FILLED"], "b": ["DUTCH_PARTIAL"]})
        self.assertEqual(self.state()["stage"], "OPENING")
        self.assertEqual(self.offer(5, b="0.5"), {"b": ["DUTCH_FILLED"]})
        self.assertEqual((self.held(), self.engine.scenarios()[0]["cost"]), ({"a": "10", "b": "10"}, "9"))

    def test_an_old_price_of_another_leg_is_not_used(self):
        self.dutch(names="ab")
        fresh = self.engine._ledger.freshness // 1000
        self.offer(1, a="0.4")
        self.assertEqual(self.offer(2 + fresh, b="0.4"), {"b": ["DUTCH_PRICES_MISSING"]})
        self.assertEqual(self.offer(2 + 2 * fresh, a="0.4"), {"a": ["DECIDED"]})
        self.assertEqual(self.offer(3 + 3 * fresh, b="0.4"), {"b": ["DUTCH_PRICES_MISSING"]})
        self.assertEqual(self.offer(4 + 3 * fresh, a="0.4", b="0.4"), {"a": ["DUTCH_FILLED"], "b": ["DUTCH_FILLED"]})

    def test_what_is_not_complete_in_time_is_kept_or_sold(self):
        for then, stage, quantity in (("KEEP", "OPEN", "10"), ("SELL", "CLOSING", "0")):
            with self.subTest(then):
                self.setUp()
                self.dutch(names="ab", stake="9", max_total="0.9", complete_within_s=10, if_incomplete=then)
                self.offer(1, a="0.4", b="0.5"), self.offer(2, a="0.4")
                self.assertEqual(self.offer(10, b="0.6"), {"b": ["DUTCH_TOO_DEAR"]})
                self.assertEqual(self.offer(11, b="0.5"), {"b": ["DUTCH_INCOMPLETE"]})  # too late, also at a good price
                self.offer(12, a=("0.3", "0.4"), b="0.5")
                self.assertEqual((self.state()["stage"], self.held()), (stage, {"a": quantity, "b": "0"}))
                [told] = [row for row in self.engine.notifications(level="CRITICAL")["notifications"] if row["kind"] == "DUTCH_INCOMPLETE"]
                self.assertEqual({name: told[name] for name in ("missing", "then")}, {"missing": {"d.b": "10"}, "then": then})

    def test_a_restart_changes_nothing(self):
        self.dutch()
        self.offer(1, a="0.4", b="0.3", c="0.2"), self.offer(2, a="0.4")
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self.offer(3, b="0.3", c="0.2"), {"b": ["DUTCH_FILLED"], "c": ["DUTCH_FILLED"]})
        self.assertEqual(self.state()["stage"], "OPEN")

    def test_one_leg_that_cannot_be_bought_stops_the_others(self):
        self.dutch()
        self.engine.incident(["tc"], "TEMPORARY", code="X", now_ms=500)
        self.assertEqual(self.offer(1, a="0.4", b="0.3"), dict.fromkeys("ab", ["ENTRY_BLOCKED"]))
        self.setUp()
        self.dutch()
        self.offer(1, a="0.4", b="0.3", c="0.2")
        self.engine.change("d.b", "stop", now_ms=1500)
        self.assertEqual(self.offer(2, a="0.4"), {"a": ["ENTRY_BLOCKED"]})
        self.engine.change("d.b", "start", now_ms=2500), self.engine.change("d.a", "suspend", now_ms=2500)
        self.assertEqual(self.offer(3, a="0.4", c="0.2"), {"a": ["SUSPENDED"], "c": ["ENTRY_BLOCKED"]})

    def test_it_ends_with_the_results_and_starts_again_only_when_asked(self):
        self.opened()
        for name, payout in (("a", "1"), ("b", "0")):
            self.engine.settle("t" + name, outcome="RESOLVED", payout=payout, evidence_id="evidence-0000-000" + name, now_ms=3000)
        self.assertEqual(self.engine.report()["groups"][0]["realized_net"], "63/10")
        with self.assertRaisesRegex(EngineError, "^ENGINE_QUANTITY$"):
            self.engine.cashout("d.c", quantity="999", snapshot=book(5, token="tc"), now_ms=5000, request="r")
        self.engine.close_dutch("d", now_ms=5500)
        self.offer(6, c=("0.1", "0.2"))
        self.assertEqual(self.held()["c"], "0")
        self.engine.change_group("d", "stop", now_ms=7000)
        with self.assertRaisesRegex(EngineError, "^ENGINE_MARKET_SETTLED$"):
            self.engine.change_group("d", "start", now_ms=7000)

    def test_closed_by_hand_and_started_again(self):
        self.opened()
        self.engine.change("d.c", "stop", now_ms=2500)
        self.assertEqual(self.engine.close_dutch("d", now_ms=2500), {"stopped": ["d.c"]})
        self.engine.close_dutch("d", now_ms=2600)
        self.assertEqual(self.kinds().count("DUTCH_CLOSING"), 1)
        for ask in (lambda: self.engine.ask_cashout("d.a", request="q", now_ms=2600, expires_after_s=60),
                    lambda: self.engine.cashout("d.a", quantity="1", snapshot=book(3, token="ta"), now_ms=3000, request="r")):
            with self.assertRaisesRegex(EngineError, "^ENGINE_DUTCH$"):
                ask()
        self.assertEqual(self.offer(3, a=("0.4", "0.5"), b=("0.3", "0.4")), dict.fromkeys("ab", ["DUTCH_SOLD_FILLED"]))
        self.engine.change("d.c", "start", now_ms=3500)
        self.assertEqual(self.offer(4, c=("0.2", "0.3"), a="0.1"), {"c": ["DUTCH_SOLD_FILLED"], "a": ["NO_ACTION"]})
        self.assertEqual(self.offer(5, a="0.1", b="0.1", c="0.1"), dict.fromkeys("abc", ["NO_ACTION"]))
        with self.assertRaisesRegex(EngineError, "^ENGINE_QUANTITY$"):
            self.engine.close_dutch("d", now_ms=5000)
        self.engine.change_group("d", "stop", now_ms=6000), self.engine.change_group("d", "start", now_ms=6000)
        self.assertEqual(self.state(), {"stage": "WAITING", "sets": 0, "deadline_ms": None})
        self.assertEqual(self.offer(7, a="0.3", b="0.3", c="0.3")["a"], ["DECIDED"])

    def test_a_start_with_shares_goes_on_from_there(self):
        self.opened()
        self.engine.change_group("d", "stop", now_ms=3000), self.engine.change_group("d", "start", now_ms=3000)
        self.assertEqual((self.state()["stage"], self.offer(4, a="0.1")), ("OPEN", {"a": ["NO_ACTION"]}))

    def test_new_shares_sell_what_is_too_much_and_buy_what_is_missing(self):
        self.opened()  # 21 sets
        self.engine.rebalance_dutch("d", shares={"a": 0, "b": 2, "c": 1}, max_total="0.85", now_ms=3000)
        self.assertEqual(self.offer(4, a=("0.4", "0.5"), b="0.36", c="0.2"), {"a": ["DUTCH_SOLD_FILLED"], "b": ["DUTCH_TOO_DEAR"], "c": ["NO_ACTION"]})
        self.assertEqual(self.offer(5, b="0.35"), {"b": ["DUTCH_FILLED"]})
        self.assertEqual((self.held(), self.state()["stage"]), ({"a": "0", "b": "42", "c": "21"}, "OPEN"))
        self.assertIn("GROUP_EDITED", json.dumps(self.engine.settings_history(group="d")))
        self.engine.rebalance_dutch("d", shares={"a": 0, "b": 1, "c": 1}, max_total="0.85", now_ms=6000)
        self.assertEqual(self.state()["deadline_ms"], 106000)
        self.assertEqual(self.offer(7, b=("0.3", "0.4"), a="0.1"), {"b": ["DUTCH_SOLD_FILLED"], "a": ["DUTCH_COMPLETE"]})
        for kw, code in (({"shares": {"a": 1, "b": 1}}, "ENGINE_DUTCH"), ({"shares": dict.fromkeys("abc", 0)}, "ENGINE_DUTCH"), ({"max_total": "4"}, "ENGINE_LIMITS")):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, f"^{code}$"):
                self.engine.rebalance_dutch("d", now_ms=8000, **{"shares": dict.fromkeys("abc", 1), "max_total": "0.9"} | kw)
        self.engine.change_group("d", "suspend", now_ms=8000)
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
            self.engine.rebalance_dutch("d", shares=dict.fromkeys("abc", 1), max_total="0.9", now_ms=8000)

    def test_the_limits_of_the_account_and_a_shared_budget(self):
        for limits, sets, outcome in (({"max_open_cost": "5.9"}, 5, "DECIDED"), ({"min_cash": "91.0"}, 9, "DECIDED"), ({"max_open_cost": "0.8"}, 0, "STAKE_TOO_SMALL"),
                                      ({"max_open_positions": 1}, 0, "ACCOUNT_POSITIONS"), ({"max_open_positions": 2}, 50, "DECIDED")):
            with self.subTest(limits):
                self.setUp()
                self.dutch(names="ab", stake="50", max_total="1")
                self.engine.limit_account(now_ms=1, **limits)
                self.offer(1, a="0.4")
                self.assertEqual((self.offer(1, b="0.5"), self.state()["sets"]), ({"b": [outcome]}, sets))
        self.setUp()
        self.dutch(names="ab", stake="50", max_total="1")
        self.add("s", ONCE, budget="10", cap="1000", start=False)
        self.engine.share_budget("p", budget="10.9", strategies=["s"], groups=["d"], now_ms=1)
        self.offer(1, a="0.4", b="0.5")
        self.assertEqual(self.state()["sets"], 10)

    def test_a_loss_of_before_and_what_others_spend_meanwhile(self):
        self.dutch(names="ab", stake="10", max_total="1")
        self.offer(1, a="0.4", b="0.5"), self.offer(2, a="0.4", b="0.5")
        self.engine.close_dutch("d", now_ms=2500)
        self.offer(3, a=("0.1", "0.9"), b=("0.1", "0.9"))  # 7 lost of 10
        self.engine.change_group("d", "stop", now_ms=3500), self.engine.change_group("d", "start", now_ms=3500)
        self.offer(4, a="0.4", b="0.5")
        self.assertEqual(self.state()["sets"], 3)
        self.setUp()
        self.dutch(names="ab", stake="10", max_total="1")
        self.add("s", ONCE, budget="50", cap="1000")
        self.offer(1, a="0.4", b="0.5"), self.step(1)
        self.engine.share_budget("q", budget="0.1", strategies=["s"], groups=["d"], now_ms=1500)  # after the decision
        self.assertEqual(self.offer(2, a="0.4"), {"a": ["SHARED_BUDGET"]})
        self.assertEqual(self.held()["a"], "0")
        self.engine.share_budget("q", budget="0.1", strategies=["s"], groups=["d"], now_ms=1500)
        self.setUp()
        self.dutch(names="ab", stake="10", max_total="1")
        self.add("s", ONCE, budget="20", cap="1000", start=False), self.add("t", ONCE, budget="20", cap="1000", start=False)
        self.engine.share_budget("q", budget="0.1", strategies=["s", "t"], now_ms=1)  # not its own
        self.offer(1, a="0.4", b="0.5")
        self.assertEqual(self.state()["sets"], 10)

    def test_entries_of_the_day_and_a_hedge_that_is_not_a_position(self):
        self.engine.register_market("no", token="tn", provider="kalshi", reference={"m": 7}, now_ms=1)
        self.engine.register_market("yes", token="ty", provider="kalshi", reference={"m": 7}, now_ms=1)
        self.engine.create("s", token="ty", recipe=ONCE | {"market": "yes"}, budget="20", max_quantity="100", max_positions=1, now_ms=1)
        self.engine.create_hedge("h", parent="s", token="tn", loss="0.1", ratio="1", budget="20", now_ms=1)
        for name in "sh":
            self.engine.change(name, "start", now_ms=1)
        for n in (1, 2):
            self.engine.step(book(n, token="ty"), now_ms=n * 1000)
        self.engine.step(book(3, token="tn"), now_ms=3000)
        self.dutch(names="ab")
        self.engine.limit_account(now_ms=1, max_entries_day=1)
        self.assertEqual(self.offer(4, a="0.4", b="0.5")["b"], ["ACCOUNT_ENTRIES_DAY"])
        self.engine.limit_account(now_ms=1, max_open_positions=3)
        self.assertEqual(self.offer(5, a="0.4"), {"a": ["DECIDED"]})

    def test_nobody_buys_and_one_leg_is_not_removed_alone(self):
        self.opened(if_incomplete="SELL", complete_within_s=10)
        self.engine.close_dutch("d", now_ms=2500)
        before = len(self.engine.events(after=0, limit=100))
        row = book(3, token="ta", bids=())
        self.assertEqual(self.engine.step(row, now_ms=3000)["results"][0]["outcome"], ["DUTCH_SOLD_UNFILLED"])
        self.assertEqual(len(self.engine.events(after=0, limit=100)), before)
        self.setUp()
        self.dutch(if_incomplete="SELL", complete_within_s=10)
        self.offer(1, a="0.4", b="0.3", c="0.2"), self.offer(2, a="0.4")
        self.assertEqual(self.offer(11, a=("0.3", "0.4")), {"a": ["DUTCH_INCOMPLETE", "DUTCH_SOLD_FILLED"]})
        self.setUp()
        self.dutch()
        self.engine.change("d.c", "stop", now_ms=1)
        with self.assertRaisesRegex(EngineError, "^ENGINE_DUTCH$"):  # without it the others would look whole
            self.engine.change("d.c", "remove", now_ms=1)
        self.engine.change_group("d", "stop", now_ms=1), self.engine.change_group("d", "remove", now_ms=1)
        self.assertEqual({row["state"] for row in self.engine.report()["strategies"]}, {"REMOVED"})

    def test_two_markets_are_not_two_outcomes_of_one(self):
        self.dutch(names="ab", max_total="0.95")
        self.offer(1, a="0.4", b="0.5"), self.offer(2, a="0.4", b="0.5")
        [row] = self.engine.scenarios()
        self.assertEqual([each["wins"] for each in row["scenarios"]], ["a", "b", None])

    def test_a_sale_by_hand_is_refused_while_it_buys(self):
        self.dutch()
        self.offer(1, a="0.4", b="0.3", c="0.2"), self.offer(2, a="0.4")
        with self.assertRaisesRegex(EngineError, "^ENGINE_DUTCH$"):
            self.engine.ask_cashout("d.a", request="q", now_ms=2600, expires_after_s=60)
        self.offer(3, b="0.3", c="0.2")
        self.assertEqual(self.engine.ask_cashout("d.a", request="q", now_ms=3600, expires_after_s=60), "WAITING")
        self.engine.settle("tb", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-000b", now_ms=4000)
        self.engine.change_group("d", "stop", now_ms=4000), self.engine.change_group("d", "start", now_ms=4000)  # with shares: no new purchase

    def test_no_purchase_against_what_a_strategy_holds(self):
        self.dutch(names="ab")
        self.engine.register_market("no", token="tn", provider="kalshi", reference={"m": 1}, now_ms=1)  # the other outcome of b
        self.engine.create("s", token="tn", recipe=ONCE | {"market": "no"}, budget="10", max_quantity="100", max_positions=1, now_ms=1)
        self.engine.change("s", "start", now_ms=1)
        self.engine.limit_account(now_ms=1, refuse_opposite=True)
        for n in (1, 2):
            self.engine.step(book(n, token="tn"), now_ms=n * 1000)
        self.assertEqual(self.offer(3, a="0.4", b="0.4")["b"], ["OPPOSITE_HELD"])
        self.assertEqual([(row["dutch"], [each["wins"] for each in row["scenarios"]]) for row in self.engine.scenarios()], [(None, ["no", None])])

    def test_what_cannot_be_asked(self):
        good = {"shares": {"a": 1, "b": 1}, "stake": "10", "max_total": "0.9", "complete_within_s": 60, "if_incomplete": "KEEP"}
        self.bind()
        for kw, code in (({"shares": {"a": 1}}, "ENGINE_DUTCH"), ({"shares": {"a": 1, "b": 0}}, "ENGINE_DUTCH"), ({"shares": {"a": 1, "b": True}}, "ENGINE_DUTCH"),
                         ({"shares": ["a", "b"]}, "ENGINE_DUTCH"), ({"shares": {"a": 1, "z": 1}}, "ENGINE_MARKET"), ({"stake": "0"}, "ENGINE_LIMITS"), ({"max_total": "2.1"}, "ENGINE_LIMITS"),
                         ({"max_total": "0"}, "ENGINE_LIMITS"), ({"complete_within_s": 9}, "ENGINE_DUTCH"), ({"if_incomplete": "WAIT"}, "ENGINE_DUTCH"), ({"more": 1}, "ENGINE_DUTCH"),
                         ({"stake": "101"}, "ENGINE_BUDGET_UNFUNDED")):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, f"^{code}$"):
                self.engine.create_dutch("d", now_ms=1, **good | kw)
        self.assertEqual(self.engine.report()["groups"], [])
        self.engine.create_dutch("d", now_ms=1, **good)
        rules = {"version": 1, "branches": ONCE["branches"]}
        calls = {"edit": lambda: self.engine.edit_group("d", recipe=rules, budget="10", market_budget="5", max_markets=2, max_quantity="9", max_positions=1, now_ms=1),
                 "copy": lambda: self.engine.duplicate_group("e", source="d", now_ms=1), "one": lambda: self.engine.duplicate("e", source="d.a", now_ms=1),
                 "more": lambda: self.engine.add_group_market("d", market="c", now_ms=1), "search": lambda: self.engine.select_markets("d", selection={}, now_ms=1),
                 "rule": lambda: self.engine.switch_group_rule("d", rule="r", on=False, now_ms=1), "order": lambda: self.engine.order_group_rules("d", rules=[], now_ms=1)}
        for name, call in calls.items():
            with self.subTest(name), self.assertRaisesRegex(EngineError, "^ENGINE_DUTCH$"):
                call()
        self.engine.register_market("no", token="tn", provider="kalshi", reference={"m": 0}, now_ms=1)
        with self.assertRaisesRegex(EngineError, "^ENGINE_HEDGE$"):
            self.engine.create_hedge("h", parent="d.a", token="tn", loss="0.1", ratio="1", budget="5", now_ms=1)
        with self.assertRaisesRegex(EngineError, "^ENGINE_QUANTITY$"):
            self.engine.close_dutch("d", now_ms=1)
        self.engine.create_group("g", recipe=rules, budget="10", market_budget="5", max_markets=2, max_quantity="9", max_positions=1, now_ms=1)
        with self.assertRaisesRegex(EngineError, "^ENGINE_DUTCH$"):
            self.engine.close_dutch("g", now_ms=1)
        self.assertEqual(self.engine.wants_game(["ta"]), (False, False))

    def test_it_never_spends_more_whatever_the_books(self):
        whole = 0
        for seed in range(12):
            draw = random.Random(seed)
            self.setUp()
            shares, most = {name: draw.randint(1, 3) for name in "abc"}, Fraction(draw.randint(80, 100), 100)
            self.dutch(shares=shares, max_total=str(float(most * sum(shares.values()) / 3)), if_incomplete=draw.choice(["KEEP", "SELL"]), complete_within_s=30)
            for second in range(1, 40):
                name = draw.choice("abc")
                price = f"0.{draw.randint(20, 38)}"
                self.offer(second, **{name: ("0.15", price, str(draw.randint(1, 12)))})
                rows, state = self.engine.report()["strategies"], self.state()
                cost, limit = sum(Fraction(row["basis"]) for row in rows), Fraction(self.engine.report()["groups"][0]["settings"]["dutch"]["max_total"])
                self.assertLessEqual(cost, 20)
                self.assertTrue(all(Fraction(row["quantity"]) <= state["sets"] * shares[row["market"]] for row in rows))
                if state["stage"] == "OPEN" and all(Fraction(row["quantity"]) == state["sets"] * shares[row["market"]] for row in rows):
                    self.assertLessEqual(cost, limit * state["sets"])
                    whole += 1
                    break
        self.assertGreater(whole, 3)

    def test_both_outcomes_of_one_market_always_pay_one(self):
        self.engine.register_market("a", token="ta", provider="kalshi", reference={"m": 1}, now_ms=1)
        self.engine.register_market("b", token="tb", provider="kalshi", reference={"m": 1}, now_ms=1)
        self.engine.create_dutch("d", now_ms=1, shares={"a": 1, "b": 1}, stake="9", max_total="0.95", complete_within_s=60, if_incomplete="KEEP")
        self.engine.change_group("d", "start", now_ms=1)
        self.offer(1, a="0.4", b="0.5"), self.offer(2, a="0.4", b="0.5")
        [row] = self.engine.scenarios(group="d")
        self.assertEqual((row["worst"], row["best"], len(row["scenarios"])), ("9/10", "9/10", 2))

    def test_a_hedge_after_a_gain_takes_the_result_whatever_wins(self):
        for name, token in (("yes", "ty"), ("no", "tn")):
            self.engine.register_market(name, token=token, provider="kalshi", reference={"m": 1}, now_ms=1)
        self.engine.create("s", token="ty", recipe=ONCE | {"market": "yes"}, budget="20", max_quantity="100", max_positions=1, now_ms=1)
        for kw in ({}, {"loss": "0.1", "gain": "0.1"}, {"gain": "0"}):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                self.engine.create_hedge("h", parent="s", token="tn", ratio="1", budget="20", now_ms=1, **kw)
        self.engine.create_hedge("h", parent="s", token="tn", gain="0.2", ratio="1", budget="20", now_ms=1)
        for name in "sh":
            self.engine.change(name, "start", now_ms=1)
        for n, bid, ask in ((1, "0.4", "0.5"), (2, "0.4", "0.5"), (3, "0.59", "0.6")):  # bought at 0.5: a loss of a fifth is not a gain
            self.engine.step(book(n, bid=bid, ask=ask, token="ty"), now_ms=n * 1000)
        self.assertEqual(self.engine.step(book(3, bid="0.3", ask="0.4", token="tn"), now_ms=3000)["results"][0]["outcome"], ["NO_ACTION"])
        self.engine.step(book(4, bid="0.6", ask="0.61", token="ty"), now_ms=4000)
        self.assertEqual(self.engine.step(book(5, bid="0.3", ask="0.4", token="tn"), now_ms=5000)["results"][0]["outcome"], ["HEDGE_FILLED"])
        for chosen in ({"strategy": "s"}, {}):
            [row] = self.engine.scenarios(**chosen)
            self.assertEqual((row["strategies"], row["scenarios"]), (["h", "s"], [{"wins": "no", "net": "1"}, {"wins": "yes", "net": "1"}]))
        with self.assertRaisesRegex(EngineError, "^ENGINE_RESULTS$"):
            self.engine.scenarios(strategy="s", group="d")
        document = self.engine.export_settings(provider="kalshi", now_ms=6000)
        self.setUp()
        self.engine.import_settings(document, check=lambda token, reference: reference, provider="kalshi", now_ms=5)
        self.assertEqual([row["settings"]["hedge"] for row in self.engine.report()["strategies"]], [{"parent": "s", "loss": None, "ratio": "1", "gain": "0.2"}, None])

    def test_in_a_file_and_back(self):
        self.dutch(names="ab", shares={"a": 2, "b": 1}, max_total="1.4")
        document = json.loads(json.dumps(operate(self.engine, "KALSHI", {"action": "export_settings"}, now=5)))
        self.setUp()
        check = {"check": lambda token, reference: reference, "provider": "KALSHI", "now_ms": 5}
        self.engine.register_market("x", token="tx", provider="KALSHI", reference={"m": 9}, now_ms=1)
        self.assertEqual(self.engine.import_settings(document, markets={"a": "nowhere"}, **check), {"imported": False, "markets_needed": ["a"]})
        self.assertEqual(self.engine.report()["groups"], [])
        self.engine.import_settings(document, markets={"a": "x"}, names={"d": "e"}, **check)
        [group] = self.engine.report()["groups"]
        self.assertEqual((group["group"], group["state"], group["dutch"]["stage"], group["settings"]["dutch"]["shares"], group["strategies"]),
                         ("e", "STOPPED", "WAITING", {"x": 2, "b": 1}, ["e.b", "e.x"]))
        self.assertEqual({name: group["settings"]["dutch"][name] for name in ("stake", "max_total")}, {"stake": "20", "max_total": "1.4"})
        document["groups"][0]["settings"]["dutch"]["shares"]["x"] = 1
        document["groups"][0]["markets"].append("x")
        document["markets"]["x"] = document["markets"]["b"] | {"token": "tx", "reference": {"m": 9}}
        with self.assertRaisesRegex(EngineError, "^ENGINE_DUTCH$"):  # two of them would silently become one
            self.engine.import_settings(document, markets={"a": "x"}, names={"d": "f"}, **check)

    def test_a_file_of_before_the_hedge_after_a_gain(self):
        for name in "ab":
            self.engine.register_market(name, token="t" + name, provider="kalshi", reference={"m": 1}, now_ms=1)
        self.engine.create("s", token="ta", recipe=ONCE | {"market": "a"}, budget="20", max_quantity="100", max_positions=1, now_ms=1)
        self.engine.create_hedge("h", parent="s", token="tb", loss="0.1", ratio="1", budget="20", now_ms=1)
        document = self.engine.export_settings(provider="kalshi", now_ms=5)
        self.assertIsNone(document["hedges"][0].pop("gain"))
        self.setUp()
        answer = self.engine.import_settings(document, check=lambda token, reference: reference, provider="kalshi", now_ms=5)
        self.assertEqual((answer["strategies"], answer["hedges"]), (["s"], ["h"]))
        self.assertEqual(self.engine.report()["strategies"][0]["settings"]["hedge"], {"parent": "s", "loss": "0.1", "ratio": "1"})
        document["hedges"] = ["h"]
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSFER$"):
            self.engine.import_settings(document, check=lambda token, reference: reference, provider="kalshi", now_ms=5)

    def test_a_dutch_that_ended_or_with_a_share_of_nothing_does_not_stop_the_others_in_the_file(self):
        def back(document, **kw):
            self.setUp()
            return self.engine.import_settings(document, check=lambda token, reference: reference, provider="kalshi", now_ms=5, **kw)
        self.opened()
        self.add("solo", ONCE, budget="10", cap="1000", start=False)
        self.engine.rebalance_dutch("d", shares={"a": 0, "b": 1, "c": 1}, max_total="0.95", now_ms=3000)
        zero = self.engine.export_settings(provider="kalshi", now_ms=5)
        for name in "ab":
            self.engine.settle("t" + name, outcome="RESOLVED", payout="0", evidence_id="evidence-0000-000" + name, now_ms=4000)
        over = self.engine.export_settings(provider="kalshi", now_ms=5)
        answer = back(zero)
        self.assertEqual((answer["groups"], answer["left_out"]), (["d"], []))
        self.assertEqual(self.engine.report()["groups"][0]["settings"]["dutch"]["shares"], {"a": 0, "b": 1, "c": 1})
        self.engine.change_group("d", "start", now_ms=1)
        self.assertEqual(self.offer(1, b="0.3", c="0.3"), {"b": ["DUTCH_PRICES_MISSING"], "c": ["DECIDED"]})  # what is not bought needs no price
        self.assertEqual(self.offer(2, a="0.3", b="0.3", c="0.3"), {"a": ["NO_ACTION"], "b": ["DUTCH_FILLED"], "c": ["DUTCH_FILLED"]})
        answer = back(over)
        self.assertEqual((answer["strategies"], answer["groups"], answer["left_out"]), (["solo"], [], [{"group": "d", "finished": ["a", "b"]}]))
        whole = json.loads(json.dumps(over))
        whole["groups"][0]["markets"] = ["b", "c"]
        whole["groups"][0]["settings"]["dutch"]["shares"] = {"a": 0, "b": 1, "c": 1}
        answer = back(whole)  # the one that ended was not needed
        self.assertEqual((answer["groups"], answer["left_out"]), (["d"], []))
        self.assertEqual(self.engine.report()["groups"][0]["settings"]["dutch"]["shares"], {"b": 1, "c": 1})
        whole["groups"][0]["markets"] = ["b"]
        whole["groups"][0]["settings"]["dutch"]["shares"] = {"a": 0, "b": 1}
        self.assertEqual(back(whole)["left_out"], [{"group": "d", "finished": ["a"]}])
        over["markets"] |= {name: {"token": "t" + name, "reference": {"m": name}} for name in "xy"}
        self.setUp()
        self.bind("xy")
        answer = self.engine.import_settings(over, check=lambda token, reference: reference, provider="kalshi", now_ms=5, markets={"a": "x", "b": "y"})
        self.assertEqual((answer["groups"], answer["left_out"]), (["d"], []))
        self.assertEqual(self.engine.report()["groups"][0]["settings"]["dutch"]["shares"], {"x": 0, "y": 1, "c": 1})
        over["groups"][0]["selection"] = {}
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSFER$"):
            back(over)

    def test_the_purchases_count_and_the_account_can_say_no_at_each_of_them(self):
        for name, reason in (("max_entries_day", "ACCOUNT_ENTRIES_DAY"), ("max_entries_minute", "DUTCH_ENTRIES_MINUTE")):
            with self.subTest(name):
                self.setUp()
                self.dutch(names="ab")
                self.engine.limit_account(now_ms=1, **{name: 1})
                self.assertEqual(self.offer(1, a="0.4", b="0.5")["b"], [reason])  # half of it is not what was asked
                self.assertEqual([row["reason"] for row in self.engine.notifications()["notifications"] if row["kind"] == "NOT_EXECUTED"], [reason])
                self.engine.limit_account(now_ms=1, **{name: 2})
                self.assertEqual(self.offer(2, a="0.4"), {"a": ["DECIDED"]})
                self.assertEqual(self.offer(3, a="0.4", b="0.5"), dict.fromkeys("ab", ["DUTCH_FILLED"]))
                self.add("s", ONCE, budget="10", cap="1000")
                self.step(4), self.step(5)
                self.assertEqual(self.engine.report()["strategies"][-1]["quantity"], "0")
        for limits, reason in (({"max_open_positions": 2}, "ACCOUNT_POSITIONS"), ({"max_entries_day": 2}, "ACCOUNT_ENTRIES_DAY")):
            with self.subTest(reason):
                self.setUp()
                self.dutch(names="ab")
                self.engine.limit_account(now_ms=1, **limits)
                self.add("s", ONCE, budget="10", cap="1000")
                self.step(1), self.offer(1, a="0.4", b="0.5"), self.step(2)
                self.assertEqual(self.offer(2, a="0.4"), {"a": [reason]})
        self.setUp()
        self.dutch(names="ab")
        self.add("s", ONCE, budget="10", cap="1000")
        self.offer(1, a="0.4", b="0.5"), self.step(1)
        self.assertEqual(self.offer(2, a="0.4"), {"a": ["DUTCH_FILLED"]})
        self.engine.limit_account(now_ms=2500, max_open_positions=2), self.step(3)
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self.offer(3, b="0.5"), {"b": ["ACCOUNT_POSITIONS"]})  # also half way, and after a restart
        self.assertEqual(self.offer(101, a="0.4"), {"a": ["DUTCH_INCOMPLETE"]})

    def test_a_leg_bought_in_parts_is_one_entry(self):
        self.dutch(names="ab", stake="9", max_total="0.9")
        self.engine.limit_account(now_ms=1, max_entries_day=2)
        self.offer(1, a="0.4", b="0.5")
        for second, depth, outcome in ((2, "4", "DUTCH_PARTIAL"), (3, "8", "DUTCH_PARTIAL"), (4, "100", "DUTCH_FILLED")):
            self.assertEqual(self.offer(second, a=("0.01", "0.4", depth)), {"a": [outcome]})
        self.engine.limit_account(now_ms=1, max_entries_day=1)
        self.assertEqual(self.offer(5, b="0.5"), {"b": ["ACCOUNT_ENTRIES_DAY"]})
        self.engine.limit_account(now_ms=1, max_entries_day=2)
        self.assertEqual(self.offer(6, b="0.5"), {"b": ["DUTCH_FILLED"]})
        with self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):  # new shares are new entries, also of a leg that is held
            self.engine.rebalance_dutch("d", shares={"a": 1, "b": 2}, max_total="0.9", now_ms=7000)

    def test_two_that_begin_together_never_pass_a_limit(self):
        for limits, reason in (({"max_entries_day": 3}, "ACCOUNT_ENTRIES_DAY"), ({"max_open_positions": 3}, "ACCOUNT_POSITIONS")):
            with self.subTest(limits):
                self.setUp()
                self.dutch(names="ab", stake="10", max_total="1")
                self.bind("abxy")
                self.engine.create_dutch("e", now_ms=1, shares={"x": 1, "y": 1}, stake="10", max_total="1", complete_within_s=100, if_incomplete="KEEP")
                self.engine.limit_account(now_ms=1, **limits), self.engine.change_group("e", "start", now_ms=1)
                self.offer(1, a="0.4", b="0.5"), self.offer(1, x="0.4", y="0.5")
                self.assertEqual(self.offer(2, a="0.4", x="0.4", b="0.5", y="0.5"), {"a": ["DUTCH_FILLED"], "x": ["DUTCH_FILLED"], "b": ["DUTCH_FILLED"], "y": [reason]})

    def test_a_loss_or_the_other_outcome_between_the_decision_and_the_purchase(self):
        self.engine.register_market("other", token="tz", provider="kalshi", reference={"m": 0}, now_ms=1)  # of the market of a
        self.engine.create("s", token="tz", recipe=ONCE | {"market": "other"}, budget="20", max_quantity="100", max_positions=1, now_ms=1)
        self.engine.change("s", "start", now_ms=1)
        self.dutch(names="ab")
        self.engine.step(book(1, token="tz"), now_ms=1000), self.offer(1, a="0.4", b="0.5"), self.engine.step(book(2, token="tz"), now_ms=2000)
        self.engine.limit_account(now_ms=1, refuse_opposite=True)
        self.assertEqual(self.offer(2, a="0.4"), {"a": ["OPPOSITE_HELD"]})
        self.engine.limit_account(now_ms=1, max_daily_loss="1")
        self.engine.settle("tz", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-0001", now_ms=3000)
        self.assertEqual(self.offer(4, a="0.4"), {"a": ["ACCOUNT_DAILY_LOSS"]})

    def test_its_own_other_leg_is_not_an_opposite_one(self):
        def begin(names="ab", **kw):
            self.setUp()
            for n, name in enumerate("abc"):
                self.engine.register_market(name, token="t" + name, provider="kalshi", reference={"m": n // 2}, now_ms=1)  # a and b of one market
            self.engine.create_dutch("d", now_ms=1, **{"shares": dict.fromkeys(names, 1), "stake": "9", "max_total": "0.95", "complete_within_s": 10, "if_incomplete": "SELL"} | kw)
            self.engine.change_group("d", "start", now_ms=1), self.engine.limit_account(now_ms=1, refuse_opposite=True)
        begin()
        self.offer(1, a="0.4", b="0.5"), self.offer(2, a="0.4")
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual((self.offer(3, b="0.5"), self.held(), self.state()["stage"]), ({"b": ["DUTCH_FILLED"]}, {"a": "9", "b": "9"}, "OPEN"))
        self.engine.rebalance_dutch("d", shares={"a": 1, "b": 1}, max_total="0.96", now_ms=3500)
        begin("abc", max_total="1.2")
        self.offer(1, a="0.4", b="0.5", c="0.2")
        self.assertEqual(self.offer(2, a="0.4", b="0.5", c="0.2"), dict.fromkeys("abc", ["DUTCH_FILLED"]))
        for group in (False, True):  # somebody else really holds the other outcome, alone or in a group
            begin()
            if group:
                self.engine.create_group("g", recipe={name: value for name, value in ONCE.items() if name != "market"}, budget="20", market_budget="20", max_markets=2, max_quantity="100", max_positions=1, now_ms=1)
                self.engine.add_group_market("g", market="b", now_ms=1), self.engine.change_group("g", "start", now_ms=1)
            else:
                self.engine.create("s", token="tb", recipe=ONCE | {"market": "b"}, budget="20", max_quantity="100", max_positions=1, now_ms=1)
                self.engine.change("s", "start", now_ms=1)
            self.offer(1, a="0.4", b="0.5"), self.engine.step(book(2, token="tb"), now_ms=2000)
            with self.subTest(group=group):
                self.assertEqual(self.offer(3, a="0.4"), {"a": ["OPPOSITE_HELD"]})

    def test_new_shares_that_can_no_longer_be_bought(self):
        self.opened(if_incomplete="SELL")
        ask = lambda total="0.95", **shares: self.engine.rebalance_dutch("d", shares={"a": 1, "b": 1, "c": 1} | shares, max_total=total, now_ms=3000)
        for kw in ({"a": 0, "b": 2, "total": "0.5"}, {"a": 0, "b": 3, "total": "0.5"}):  # 0.5 already paid for each
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                ask(**kw)
        for verb in ("stop", "start"):
            self.engine.change("d.b", verb, now_ms=2500)
            if verb == "stop":
                for kw in ({"b": 0}, {"a": 0}, {"a": 0, "c": 2}):
                    with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
                        ask(**kw)
        self.assertEqual(self.state()["stage"], "OPEN")
        ask(a=0, b=2, total="0.81")
        self.offer(4, a=("0.4", "0.5")), self.offer(5, b="0.3")
        self.assertEqual((self.held(), self.state()["stage"]), ({"a": "0", "b": "42", "c": "21"}, "OPEN"))
        self.engine.settle("ta", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-0001", now_ms=5500)
        ask(a=0, b=1)  # stopped because it ended, and not needed

    def test_one_not_begun_ends_with_the_first_of_its_markets(self):
        for verb, share in (("start", 1), ("suspend", 1), ("start", 0)):
            with self.subTest(verb, share=share):
                self.setUp()
                self.dutch()
                self.offer(1, a="0.4", b="0.9", c="0.9")
                if verb == "suspend":
                    self.engine.change_group("d", verb, now_ms=1500)
                if not share:  # begun, sold, and with a leg that is not needed any more
                    self.offer(2, a="0.4", b="0.3", c="0.2"), self.offer(3, a="0.4", b="0.3", c="0.2")
                    self.engine.rebalance_dutch("d", shares={"a": 0, "b": 1, "c": 1}, max_total="0.95", now_ms=3000)
                    self.engine.settle("ta", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-0001", now_ms=4000)
                    self.assertNotIn("DUTCH_INCOMPLETE", self.kinds())
                    self.engine.close_dutch("d", now_ms=4500)
                    self.offer(5, b=("0.3", "0.4"), c=("0.2", "0.3"))
                    self.engine.change_group("d", "stop", now_ms=6000), self.engine.change_group("d", "start", now_ms=6000)
                    self.assertEqual(self.offer(7, b="0.3", c="0.2"), {"b": ["DECIDED"], "c": ["DUTCH_FILLED"]})
                    continue
                self.engine.settle("ta", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-0001", now_ms=4000)
                self.assertEqual((self.engine.report()["groups"][0]["state"], {row["state"] for row in self.engine.report()["strategies"]}), ("STOPPED", {"STOPPED"}))
                self.assertEqual(sorted(row["strategy"] for row in self.engine.notifications()["notifications"] if row["kind"] == "STOPPED"), ["d.a", "d.b", "d.c"])
        self.setUp()
        self.dutch(start=False)
        self.engine.settle("ta", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-0001", now_ms=4000)
        self.assertNotIn("GROUP_STOPPED", [row["kind"] for row in self.engine.events(after=0, limit=100)])

    def test_new_shares_that_could_not_be_bought_are_refused_at_once(self):
        self.opened(if_incomplete="SELL")
        ask = lambda total="0.95", **shares: self.engine.rebalance_dutch("d", shares={"a": 1, "b": 1, "c": 1} | shares, max_total=total, now_ms=3000)
        for kw, limits in (({"a": 3, "total": "0.96"}, {}), ({"a": 2}, {"max_open_cost": "19"}), ({"a": 2}, {"min_cash": "81"}), ({"a": 2}, {"max_entries_day": 3}),
                           ({"total": "2.8", "a": 3, "b": 3, "c": 3}, {})):
            with self.subTest(kw, limits=limits):
                self.engine.limit_account(now_ms=1, **limits)
                with self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                    ask(**kw)
                self.assertEqual((self.state()["stage"], self.held()), ("OPEN", dict.fromkeys("abc", "21")))
        self.engine.limit_account(now_ms=1, max_entries_day=3, max_open_cost="1")
        ask(a=0)  # selling is always allowed
        self.offer(4, a=("0.4", "0.5")), self.offer(5, a=("0.4", "0.5"))
        self.assertEqual((self.state()["stage"], self.held()["a"]), ("OPEN", "0"))
        self.engine.limit_account(now_ms=1)
        self.engine.settle("ta", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-0001", now_ms=5500)
        with self.assertRaisesRegex(EngineError, "^ENGINE_MARKET_SETTLED$"):
            ask()
        ask(a=0, b=2)
        self.assertEqual(self.offer(6, b="0.3"), {"b": ["DUTCH_FILLED"]})  # the one that ended is not needed
        self.assertEqual(self.state()["stage"], "OPEN")
        self.engine.change_group("d", "stop", now_ms=7000), self.engine.change_group("d", "start", now_ms=7000)

    def test_a_sale_asked_before_the_new_shares_is_not_bought_again(self):
        self.opened()
        self.engine.ask_cashout("d.a", quantity="5", request="q", now_ms=2500, expires_after_s=60)
        with self.assertRaisesRegex(EngineError, "^ENGINE_DUTCH$"):
            self.engine.rebalance_dutch("d", shares=dict.fromkeys("abc", 1), max_total="0.95", now_ms=2600)
        self.engine.serve_cashouts(book(3, token="ta"), now_ms=3000)
        self.engine.rebalance_dutch("d", shares=dict.fromkeys("abc", 1), max_total="0.95", now_ms=3500)
        self.assertEqual(self.offer(4, a="0.4"), {"a": ["DUTCH_FILLED"]})

    def test_the_kill_switch_forgets_what_was_only_decided(self):
        for bought, stage in ((False, "WAITING"), (True, "OPENING")):
            with self.subTest(bought):
                self.setUp()
                self.dutch()
                self.offer(1, a="0.4", b="0.3", c="0.2")
                if bought:
                    self.offer(2, a="0.4")
                self.engine.halt(now_ms=2500)
                self.assertEqual((self.state()["stage"], self.state()["sets"]), (stage, 21 if bought else 0))

    def test_the_kill_switch_does_not_start_again_what_was_sold(self):
        self.opened()
        self.engine.close_dutch("d", now_ms=2500)
        self.offer(3, a=("0.4", "0.5"), b=("0.3", "0.4"), c=("0.2", "0.3"))
        self.engine.halt(now_ms=3500), self.engine.release(now_ms=3600), self.engine.arm()
        self.offer(4, a="0.4", b="0.3", c="0.2"), self.offer(5, a="0.4", b="0.3", c="0.2")
        self.assertEqual(self.held(), dict.fromkeys("abc", "0"))
        self.setUp()
        self.dutch(complete_within_s=10)
        self.offer(1, a="0.4", b="0.3", c="0.2"), self.offer(12, a="0.4", b="0.3", c="0.2")  # too late, and nothing was bought
        self.engine.halt(now_ms=12500), self.engine.release(now_ms=12600), self.engine.arm()
        self.assertEqual((self.state()["stage"], self.offer(13, a="0.4", b="0.3", c="0.2")), ("OPEN", dict.fromkeys("abc", ["NO_ACTION"])))

    def test_a_market_that_ends_before_it_is_whole_says_so_at_once(self):
        for then, stage in (("KEEP", "OPEN"), ("SELL", "CLOSING")):
            with self.subTest(then):
                self.setUp()
                self.dutch(if_incomplete=then)
                self.offer(1, a="0.4", b="0.3", c="0.2"), self.offer(2, a="0.4", b="0.3")
                self.engine.settle("ta", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-0001", now_ms=3000)
                self.assertEqual(self.state()["stage"], stage)
                [told] = [row for row in self.engine.notifications(level="CRITICAL")["notifications"] if row["kind"] == "DUTCH_INCOMPLETE"]
                self.assertEqual(told["missing"], {"d.c": "21"})
        self.setUp()
        self.opened()
        self.engine.settle("ta", outcome="RESOLVED", payout="0", evidence_id="evidence-0000-0001", now_ms=3000)
        self.assertNotIn("DUTCH_INCOMPLETE", self.kinds())

    def test_only_what_is_really_promised_is_set_aside(self):
        def two(second, other=lambda: None, **pools):
            self.setUp()
            self.dutch(names="ab", stake="10", max_total="1")
            self.bind("abxy")
            self.engine.create_dutch("e", now_ms=1, shares={"x": 1, "y": 1}, stake="10", max_total="1", complete_within_s=100, if_incomplete="KEEP")
            self.engine.limit_account(now_ms=1, max_open_cost="13"), self.engine.change_group("e", "start", now_ms=1)
            self.offer(1, a="0.4", b="0.5")
            other()
            self.offer(second, x="0.4", y="0.5")
            return self.engine.report()["groups"][1]["dutch"]["sets"]
        self.assertEqual(two(2), 3)
        self.assertEqual(two(101), 10)  # its time is over
        self.assertEqual(two(2, lambda: self.engine.change_group("d", "suspend", now_ms=1500)), 10)

        def pool():
            self.add("s", ONCE, budget="10", cap="1000", start=False)
            self.engine.limit_account(now_ms=1), self.engine.share_budget("p", budget="8", groups=["e"], strategies=["s"], now_ms=1)
        self.assertEqual(two(2, pool), 8)  # not a budget of the other

        def less():  # it holds more than it may now cost, until it has sold: that is no money for the other
            self.offer(2, a="0.4", b="0.5")
            self.engine.rebalance_dutch("d", shares={"a": 1, "b": 0}, max_total="0.1", now_ms=2500)
            self.engine.limit_account(now_ms=1, max_open_cost="13")
        self.assertEqual(two(3, less), 4)
        self.setUp()
        self.dutch(names="ab", stake="10", max_total="1")
        self.offer(1, a="0.4", b="0.5")
        self.engine.rebalance_dutch("d", shares={"a": 1, "b": 1}, max_total="1", now_ms=1500)  # its own promise is not another's
        self.engine.limit_account(now_ms=1, max_open_cost="15")
        self.engine.rebalance_dutch("d", shares={"a": 1, "b": 1}, max_total="1", now_ms=1500)

    def test_new_shares_are_new_entries_but_not_new_positions(self):
        self.dutch(names="ab", stake="20", max_total="0.95")
        self.offer(1, a="0.3", b="0.3"), self.offer(2, a="0.3", b="0.3")
        self.engine.limit_account(now_ms=1, max_open_positions=2, max_entries_day=3)
        self.engine.rebalance_dutch("d", shares={"a": 1, "b": 2}, max_total="0.95", now_ms=3000)
        self.assertEqual(self.offer(4, b="0.3"), {"b": ["DUTCH_FILLED"]})
        self.engine.limit_account(now_ms=1, max_entries_day=3)
        self.add("s", ONCE, budget="10", cap="1000"), self.step(5)
        self.assertEqual(self.step(6), {"s": ["ACCOUNT_ENTRIES_DAY"]})
        self.setUp()
        self.opened()
        self.engine.rebalance_dutch("d", shares={"a": 0, "b": 1, "c": 1}, max_total="0.95", now_ms=3000)
        self.engine.close_dutch("d", now_ms=3500)
        self.offer(4, a=("0.4", "0.5"), b=("0.3", "0.4"), c=("0.2", "0.3"))
        self.engine.change_group("d", "stop", now_ms=5000), self.engine.change_group("d", "start", now_ms=5000)
        self.engine.limit_account(now_ms=1, max_open_positions=2)
        self.offer(6, a="0.4", b="0.3", c="0.2"), self.offer(7, a="0.4", b="0.3", c="0.2")
        self.assertEqual((self.held()["a"], self.state()["stage"]), ("0", "OPEN"))

    def test_two_of_them_do_not_count_on_the_same_money(self):
        self.dutch(names="ab", stake="10", max_total="1")
        self.engine.register_market("x", token="tx", provider="kalshi", reference={"m": 8}, now_ms=1)
        self.engine.register_market("y", token="ty", provider="kalshi", reference={"m": 9}, now_ms=1)
        self.engine.create_dutch("e", now_ms=1, shares={"x": 1, "y": 1}, stake="10", max_total="1", complete_within_s=100, if_incomplete="KEEP")
        self.engine.share_budget("p", budget="13", groups=["d", "e"], now_ms=1)
        self.engine.change_group("e", "start", now_ms=1)
        self.offer(1, a="0.4", b="0.5"), self.offer(1, x="0.4", y="0.5")
        self.assertEqual([row["dutch"]["sets"] for row in self.engine.report()["groups"]], [10, 3])
        self.assertEqual(self.offer(2, a="0.4", b="0.5", x="0.4", y="0.5"), dict.fromkeys("abxy", ["DUTCH_FILLED"]))
        for limits, sets in (({"max_open_cost": "13"}, 3), ({"min_cash": "88"}, 2)):
            with self.subTest(limits):
                self.setUp()
                self.dutch(names="ab", stake="10", max_total="1")
                self.bind("abxy")
                self.engine.create_dutch("e", now_ms=1, shares={"x": 1, "y": 1}, stake="10", max_total="1", complete_within_s=100, if_incomplete="KEEP")
                self.engine.limit_account(now_ms=1, **limits), self.engine.change_group("e", "start", now_ms=1)
                self.offer(1, a="0.4", b="0.5"), self.offer(1, x="0.4", y="0.5")
                self.assertEqual(self.engine.report()["groups"][1]["dutch"]["sets"], sets)

    def test_with_nothing_left_there_is_no_receipt_and_what_closes_is_not_reopened(self):
        self.dutch(names="ab", stake="10", max_total="1")
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
            self.engine.rebalance_dutch("d", shares={"a": 1, "b": 1}, max_total="1", now_ms=1)
        self.engine.create("a", token="ta", recipe=ONCE | {"market": "a"}, budget="10", max_quantity="100", max_positions=1, now_ms=1)
        self.engine.change("a", "start", now_ms=1)
        self.offer(1, a="0.4", b="0.5")
        rows = self.engine.step(book(3, bid="0.01", ask="0.4", token="ta", depth="10"), now_ms=3000)["results"]
        self.assertEqual({row["strategy"]: row["outcome"] for row in rows}["d.a"], ["DUTCH_UNFILLED"])  # the other bought it all
        self.assertEqual(self.kinds(), ["DUTCH_DECIDED"])
        self.setUp()
        self.opened()
        self.engine.close_dutch("d", now_ms=2500)
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
            self.engine.rebalance_dutch("d", shares=dict.fromkeys("abc", 1), max_total="0.95", now_ms=2600)

    def test_every_price_that_is_still_allowed_is_used(self):
        self.dutch(names="ab", stake="9", max_total="0.9")
        self.offer(1, a="0.3", b="0.5")
        self.engine.step(book(2, bid="0.01", token="ta", asks=(("0.3", "4"), ("0.4", "100"))), now_ms=2000)
        self.assertEqual(self.held()["a"], "10")

    def test_the_requests_of_an_operator(self):
        self.bind()
        ask = lambda action, **kw: operate(self.engine, "KALSHI", {"action": action, **kw}, now=1)
        self.assertEqual(ask("create_dutch", group="d", shares=dict.fromkeys("abc", 1), stake="20", max_total="0.95", complete_within_s=60, if_incomplete="SELL"),
                         {name: "d." + name for name in "abc"})
        ask("start_group", group="d")
        self.offer(1, a="0.4", b="0.3", c="0.2"), self.offer(2, a="0.4", b="0.3", c="0.2")
        self.assertEqual(ask("scenarios", group="d")[0]["best"], "21/10")
        ask("rebalance_dutch", group="d", shares={"a": 1, "b": 1, "c": 0}, max_total="0.95")
        self.assertEqual(ask("close_dutch", group="d"), {"stopped": []})
        for name in ("create_dutch", "rebalance_dutch", "close_dutch", "scenarios", "create_hedge"):
            needed, optional = _REQUESTS[name]
            _, _, fields, left = ACTIONS[name]
            self.assertEqual((set(fields) - set(left), set(left)), (needed, optional))
        self.assertEqual([ACTIONS[name][0] for name in ("create_dutch", "rebalance_dutch", "close_dutch", "scenarios")], ["strategies", "run", "run", "read"])


for _name in [name for name in dir(EngineTests) if name.startswith("test_")]:
    setattr(DutchTests, _name, None)
del EngineTests, _name

if __name__ == "__main__":
    unittest.main()
