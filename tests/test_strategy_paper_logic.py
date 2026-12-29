"""Expressions, presence and change in the rules; when a strategy may enter; how much an entry costs. Offline and synthetic."""
from datetime import datetime, timedelta, timezone
from fractions import Fraction as F
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master import strategy_paper as module
from simmer_master.strategy_paper import EngineError
from simmer_master.strategy_rules import (Field, Observation, TemporalEvaluator, Truth, calculate, compile_rule, compile_term, evaluate, node_fields,
                                          rule_sha256)
from test_strategy_paper import TOKEN, EngineTests, book, branch, cond, recipe
from test_strategy_paper_management import McpTests

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)
FIELDS = {name: Field("decimal", timedelta(seconds=60)) for name in ("a", "b", "goals")} | {"sport": Field("text", timedelta(seconds=60))}
ALWAYS = recipe(branch(cond("GT", 0), quantity=1000))
DAY = 86400


def one(name):
    return {"field": name}


def const(value):
    return {"value": value}


def calc(op, *terms):
    return {"op": op, "terms": list(terms)}


def compare(op, left, right):
    return {"op": op, "left": left, "right": right}


def rule(node):
    return compile_rule({"version": 1, "condition": node}, FIELDS)


def seen(at=NOW, **values):
    return {name: Observation(value, at) for name, value in values.items()}


class ExpressionTests(unittest.TestCase):
    def test_two_fields_are_compared_exactly(self):
        for op, below, same, above in (("LT", 1, 0, 0), ("LTE", 1, 1, 0), ("GT", 0, 0, 1), ("GTE", 0, 1, 1), ("EQ", 0, 1, 0), ("NEQ", 1, 0, 1)):
            for value, expected in (("0.3", below), ("0.300000000001", same), ("0.300000000002", above)):
                with self.subTest(op=op, value=value):
                    got = evaluate(rule(compare(op, one("a"), one("b"))), seen(a=value, b="0.300000000001"), at=NOW)
                    self.assertEqual((got.truth, got.reason), (Truth.TRUE if expected else Truth.FALSE, "COMPARED"))

    def test_every_operation(self):
        for op, terms, expected in (
                ("ADD", (one("a"), one("b"), const("0.5")), F("6.5")), ("SUB", (one("a"), one("b")), F(-2)), ("MUL", (one("a"), one("b"), const(3)), F(24)),
                ("DIV", (one("a"), const(3)), F(2, 3)), ("MIN", (one("b"), one("a"), const(9)), F(2)), ("MAX", (one("a"), one("b"), const(-1)), F(4)),
                ("ABS", (calc("SUB", one("a"), one("b")),), F(2))):
            with self.subTest(op=op):
                self.assertEqual(calculate(compile_term(calc(op, *terms), FIELDS), seen(a=2, b=4), at=NOW), expected)
        third = compare("EQ", calc("MUL", calc("DIV", one("a"), const(3)), const(3)), one("a"))
        self.assertIs(evaluate(rule(third), seen(a=1), at=NOW).truth, Truth.TRUE)  # nothing is rounded on the way

    def test_what_is_not_known_stays_unknown(self):
        spec = compare("GTE", calc("DIV", one("a"), one("b")), const(0))
        for facts, reason, field in (
                (seen(a=1), "MISSING", "b"), (seen(b=1), "MISSING", "a"), (seen(a=1) | seen(NOW - timedelta(seconds=61), b=1), "STALE", "b"),
                (seen(a=1) | seen(NOW + timedelta(seconds=1), b=1), "FUTURE", "b"), (seen(a=1, b="x"), "INVALID", "b"), (seen(a=1, b=0), "DIVISION_BY_ZERO", None)):
            with self.subTest(reason):
                got = evaluate(rule({"op": "NOT", "children": [spec]}), facts, at=NOW)
                self.assertEqual((got.truth, got.children[0].reason, got.children[0].field), (Truth.UNKNOWN, reason, field))
        self.assertIsNone(calculate(compile_term(one("a"), FIELDS), {}, at=NOW))

    def test_expressions_that_cannot_be(self):
        deep, wide = one("a"), calc("ADD", *[one("a")] * 32)
        for _ in range(12):
            deep = calc("ABS", deep)
        for node in (compare("GT", const(1), const(2)), compare("BETWEEN", one("a"), const(2)), compare("GT", one("sport"), const(2)),
                     compare("GT", one("c"), const(2)), compare("GT", {"field": "a", "value": 1}, const(2)), compare("GT", one("a"), const(0.5)),
                     compare("GT", one("a"), "1"), compare("GT", calc("POW", one("a"), const(2)), const(1)), compare("GT", {"op": ["ADD"], "terms": []}, const(1)),
                     compare("GT", {"op": "ADD", "terms": one("a")}, const(1)), *(compare("GT", calc(op, one("a")), const(1)) for op in ("ADD", "SUB", "DIV", "MIN")),
                     compare("GT", calc("ABS", one("a"), one("b")), const(1)), compare("GT", calc("SUB", one("a"), one("a"), one("a")), const(1)),
                     compare("GT", calc("ADD", *[one("a")] * 33), const(1)), compare("GT", deep, const(1)), compare("GT", calc("ADD", *[wide] * 4), const(1)),
                     compare("GT", one("a"), one("b")) | {"field": "a"}, {"op": "GT", "left": one("a")}):
            with self.subTest(node), self.assertRaises(ValueError):
                rule(node)
        rule(compare("GT", calc("ADD", *[wide] * 3), const(1)))

    def test_exists_is_never_unknown(self):
        for facts, expected in ((seen(a=0), Truth.TRUE), ({}, Truth.FALSE), (seen(NOW - timedelta(seconds=61), a=1), Truth.FALSE), (seen(a=None), Truth.FALSE)):
            with self.subTest(facts):
                self.assertIs(evaluate(rule({"op": "EXISTS", "field": "a"}), facts, at=NOW).truth, expected)
        self.assertIs(evaluate(rule({"op": "EXISTS", "field": "sport"}), seen(sport="x"), at=NOW).truth, Truth.TRUE)
        for wrong in ({"op": "EXISTS", "field": "c"}, {"op": "EXISTS", "field": "a", "value": 1}, {"op": "EXISTS"}):
            with self.assertRaises(ValueError):
                rule(wrong)

    def test_not_between_leaves_out_both_ends(self):
        node = cond("NOT_BETWEEN", ["1", "2"], "a")
        self.assertEqual([evaluate(rule(node), seen(a=value), at=NOW).truth.value for value in ("0.9", "1", "2", "2.1")], ["TRUE", "FALSE", "FALSE", "TRUE"])
        for wrong in (["2", "1"], ["1"], "1"):
            with self.assertRaises(ValueError):
                rule(cond("NOT_BETWEEN", wrong, "a"))
        with self.assertRaises(ValueError):
            rule(cond("NOT_BETWEEN", ["a", "b"], "sport"))

    def test_a_change_is_told_once(self):
        """The rows come more often than what they look at."""
        compiled = rule({"op": "CHANGED", "field": "goals", "max_gap_s": 100})
        for restart in (False, True):
            engine, got = TemporalEvaluator(compiled), []
            for second, at, value in ((1, 0, 0), (2, 0, 0), (3, 3, 1), (4, 3, 1), (5, 5, 1), (6, None, None), (7, 7, 2), (8, 6, 1), (9, 9, 2), (200, 199, 3)):
                facts = {} if at is None else seen(NOW + timedelta(seconds=at), goals=value)
                got.append(engine.step(facts, at=NOW + timedelta(seconds=second)).truth.value)
                if restart:
                    engine = TemporalEvaluator.from_checkpoint(compiled, engine.checkpoint())
            with self.subTest(restart=restart):
                self.assertEqual(got, ["UNKNOWN", "FALSE", "TRUE", "FALSE", "FALSE", "UNKNOWN", "TRUE", "UNKNOWN", "FALSE", "UNKNOWN"])
        for wrong in ({"op": "CHANGED", "field": "goals"}, {"op": "CHANGED", "field": "goals", "max_gap_s": 0}, {"op": "CHANGED", "field": "sport", "max_gap_s": 1},
                      {"op": "CHANGED", "field": "c", "max_gap_s": 1}):
            with self.assertRaises(ValueError):
                rule(wrong)
        with self.assertRaisesRegex(ValueError, "TemporalEvaluator"):
            evaluate(compiled, seen(goals=1), at=NOW)

    def test_one_observation_that_says_two_things_is_not_a_change(self):
        """Codex 8193467389, on #298: 0, 1, 0, 1 with one timestamp gave a change every time."""
        compiled = rule({"op": "CHANGED", "field": "goals", "max_gap_s": 100})
        for restart in (False, True):
            engine, got = TemporalEvaluator(compiled), []
            for second, at, value in ((1, 0, 0), (2, 0, 1), (3, 0, 0), (4, 0, 1), (5, 5, 1), (6, 5, 0), (7, 5, 1), (8, 4, 0), (9, 9, 1), (10, 10, 0), (11, 10, 0)):
                made = engine.step(seen(NOW + timedelta(seconds=at), goals=value), at=NOW + timedelta(seconds=second))
                got.append(made.reason if made.truth is Truth.UNKNOWN else made.truth.value)
                if restart:
                    engine = TemporalEvaluator.from_checkpoint(compiled, engine.checkpoint())
            two = "CONTRADICTORY_OBSERVATION"
            with self.subTest(restart=restart):
                self.assertEqual(got, ["NO_CONTIGUOUS_PREDECESSOR", two, "FALSE", two, "TRUE", two, "FALSE", "NONADVANCING_OBSERVATION", "FALSE", "TRUE", "FALSE"])

    def test_the_rules_of_before_keep_their_digest(self):
        """The memory of a strategy that runs is bound to it: another one would refuse every evaluation after an update."""
        node = {"op": "AND", "children": [cond("CROSS_ABOVE", "1", "a") | {"max_gap_s": 5}, cond("BETWEEN", ["1", "2"], "b")]}
        self.assertEqual(rule_sha256(rule(node)), "6867ab6585e24a4148a3fc82e93b5d16171a52212ec5e0bd358d12b725c223f3")

    def test_the_fields_of_a_node(self):
        self.assertEqual(node_fields(rule(compare("GT", calc("ADD", one("a"), calc("ABS", one("b"))), one("goals"))).root), {"a", "b", "goals"})
        self.assertEqual(node_fields(rule(cond("GT", 1, "a")).root), {"a"})


class LogicTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here."""

    def cycle(self, second, bid, name="s"):
        """Sell everything by hand at this price."""
        self.engine.cashout(name, quantity=self.of(name)["quantity"], snapshot=book(second, bid=bid, ask="0.99"), now_ms=second * 1000, request=f"r{second}")

    def test_a_rule_compares_what_the_book_gives(self):
        wide = compare("GT", calc("SUB", one("ask_probability"), one("bid_probability")), const("0.1"))
        self.add("s", recipe(branch(wide)))
        self.assertEqual(self.step(1, bid="0.4", ask="0.5")["s"], ["NO_ACTION"])
        self.assertEqual(self.step(2, bid="0.39", ask="0.5")["s"], ["DECIDED"])
        self.assertEqual(self.step(3, bids=())["s"], ["BUY_FILLED"])  # and with no side it is unknown

    def test_a_condition_inside_an_expression_asks_for_the_game(self):
        """Otherwise the program would never read it."""
        self.add("s", recipe(branch(compare("GT", one("goals_home"), one("goals_away")))))
        self.assertEqual(self.engine.wants_game([TOKEN]), (True, False))
        self.assertEqual(self.engine.step(book(1), now_ms=1000, game=(1000, {"goals_home": 2, "goals_away": 1}))["results"][0]["outcome"], ["DECIDED"])

    def test_a_goal_makes_the_rule_act_on_one_book(self):
        self.add("s", recipe(branch({"op": "CHANGED", "field": "goals_total", "max_gap_s": 300}), branch(cond("GT", 0), name="low")))
        got = []
        for second, at, goals in ((1, 1, 0), (2, 1, 0), (3, 3, 1), (4, 3, 1)):
            got.append(self.engine.step(book(second), now_ms=second * 1000, game=(at * 1000, {"goals_total": goals}))["results"][0]["outcome"])
        self.assertEqual(got, [["NO_ACTION"], ["DECIDED"], ["BUY_FILLED", "DECIDED"], ["BUY_FILLED", "DECIDED"]])
    def test_a_score_that_contradicts_itself_decides_nothing(self):
        self.add("s", recipe(branch({"op": "CHANGED", "field": "goals_total", "max_gap_s": 300})))
        got = []
        for second, at, goals in ((1, 1, 0), (2, 1, 1), (3, 1, 0), (4, 1, 1), (5, 5, 1), (6, 5, 0), (7, 5, 1)):
            if second in (3, 7):
                self.engine = self.reopen()
                self.engine.arm()
            got.append(self.engine.step(book(second), now_ms=second * 1000, game=(at * 1000, {"goals_total": goals}))["results"][0]["outcome"])
        self.assertEqual(got, [["NO_ACTION"]] * 4 + [["DECIDED"], ["BUY_FILLED"], ["NO_ACTION"]])
        self.assertEqual(self.ledger.state()["receipt_count"], 1)

    def test_a_crossing_of_the_game_is_refused(self):
        for op in ("CROSS_ABOVE", "CROSS_BELOW"):
            with self.assertRaisesRegex(EngineError, "^ENGINE_GAME_CROSS$"):
                self.add("x", recipe(branch(cond(op, 1, "goals_total") | {"max_gap_s": 5})))

    def test_every_minute_up_to_sixty_has_its_change(self):
        self.add("s", recipe(branch(cond("GTE", 10, "ask_change_7m"))))
        for second, ask in ((1, "0.5"), (100, "0.52"), (420, "0.55")):
            self.assertEqual(self.step(second, ask=ask)["s"], ["NO_ACTION"])
        self.assertEqual(self.step(421, ask="0.55")["s"], ["DECIDED"])
        for name in ("ask_change_0m", "ask_change_61m", "bid_change_07m"):
            with self.assertRaisesRegex(ValueError, "Unknown field"):
                self.add("x", recipe(branch(cond("GT", 1, name))))

    def test_every_field_is_told_with_its_unit(self):
        known = module.fields_known()
        self.assertEqual({row["name"] for row in known}, set(module.DATA))
        self.assertEqual(set(module.DATA), set(module.RULE_FIELDS))
        self.assertTrue(all(row["unit"] and row["meaning"] and row["source"] for row in known))
        ages = {row["name"]: row["max_age_s"] for row in known}
        self.assertEqual([ages[name] for name in ("ask_micros", "ask_change_5m", "goals_home", "minutes_to_start")], [0, 180, 180, 180])
        self.assertEqual(module._LIVE_FIELDS, ("game_minute", "goals_home", "goals_away", "goals_total", "goals_difference"))

    # When it may enter --------------------------------------------------

    def test_the_periods_in_which_it_may_buy(self):
        self.add("s", ALWAYS, budget="50", cap="1000", stake="1", stop_loss="0.9", entry_dates=[
            {"from": "1970-01-01T01:00:10+01:00", "until": "1970-01-01T00:00:20Z"}, {"from": "1970-01-01T00:00:30Z"}])
        self.assertEqual([self.step(second)["s"] for second in (9, 10, 19, 20, 29, 30, 99999)], [
            ["OUTSIDE_DATES"], ["DECIDED"], ["BUY_FILLED", "DECIDED"], ["OUTSIDE_DATES", "OUTSIDE_DATES"], ["OUTSIDE_DATES"], ["DECIDED"], ["EXPIRED", "DECIDED"]])
        self.assertEqual(self.of("s")["quantity"], "2")

    def test_a_protection_works_outside_the_dates(self):
        self.add("s", ALWAYS, budget="50", cap="1000", stake="1", stop_loss="0.5", entry_dates=[{"from": "1970-01-01T00:00:01Z", "until": "1970-01-01T00:00:03Z"}])
        self.step(1), self.step(2)
        self.assertEqual(self.step(3, bid="0.1", ask="0.2")["s"][:2], ["OUTSIDE_DATES", "STOP_LOSS"])

    def test_dates_that_cannot_be(self):
        a, b, c = (f"2027-01-{day}T00:00:00Z" for day in ("01", "02", "03"))
        for wrong in ([], {}, [{"until": a}], [{"from": a, "until": a}], [{"from": b, "until": a}], [{"from": a}, {"from": b}], [{"from": a, "until": c}, {"from": b}],
                      [{"from": "2027-01-01T00:00:00"}], [{"from": "2027-01-01"}], [{"from": 1}], [{"from": a, "x": b}], [{"from": a, "until": None}],
                      [{"from": "1960-01-01T00:00:00Z"}], [{"from": "0001-01-01T00:00:00+05:00"}], [a], [{"from": a, "until": b}] * 21):
            with self.subTest(wrong), self.assertRaisesRegex(EngineError, "^ENGINE_DATES$"):
                self.add("x", entry_dates=wrong)
        self.add("x", entry_dates=[{"from": a, "until": b}, {"from": b, "until": c}])

    def test_before_or_after_the_published_start(self):
        def step(second, **kw):
            return {row["strategy"]: row["outcome"][-1] for row in self.engine.step(book(second), now_ms=second * 1000, **kw)["results"]}
        for name, phase in (("before", "PRE_MATCH"), ("during", "LIVE")):
            self.add(name, recipe(branch(cond("GT", 0), "buy", 1)), phase=phase)
        self.assertEqual(self.engine.wants_game([TOKEN]), (False, True))  # no rule reads the start, and it is needed
        self.assertEqual(step(1), {"before": "PHASE_UNKNOWN", "during": "PHASE_UNKNOWN"})
        self.assertEqual(step(2, start=(2000, 3000)), {"before": "DECIDED", "during": "OTHER_PHASE"})
        self.assertEqual(step(3, start=(2000, 3000)), {"before": "DECIDED", "during": "OTHER_PHASE"})  # zero is still before
        self.assertEqual(step(4, start=(2000, 3000)), {"before": "OTHER_PHASE", "during": "DECIDED"})
        with self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
            self.add("x", phase="BOTH")

    def test_the_most_positions_on_one_market(self):
        self.add("s", ALWAYS, budget="50", cap="1000", stake="1", max_cycles=2)
        self.step(1), self.step(2), self.cycle(3, "0.5")
        self.step(4), self.step(5)  # more shares of the second position
        self.assertEqual(self.of("s")["quantity"], "4")
        self.cycle(6, "0.5")
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self.step(7)["s"][0], "CYCLES")
        self.assertEqual([row["reason"] for row in self.engine.notifications(kinds=["NOT_EXECUTED"])["notifications"]], ["CYCLES"])
        self.engine.change("s", "suspend", now_ms=8000), self.engine.change("s", "start", now_ms=8000)
        self.step(9)
        self.assertEqual(self.step(10)["s"][0], "BUY_FILLED")

    # How much it costs --------------------------------------------------

    def test_the_least_an_entry_may_cost(self):
        self.add("s", ALWAYS, budget="50", cap="1000", stake="5", min_stake="2")
        self.step(1)
        self.assertEqual(self.step(2, depth="3")["s"][0], "MIN_STAKE")
        self.assertEqual((self.of("s")["quantity"], self.ledger.state()["receipt_count"]), ("0", 0))
        self.assertEqual(self.step(3, asks=())["s"][0], "BUY_UNFILLED")
        self.step(4)
        self.assertEqual(self.step(5, depth="4")["s"][0], "BUY_PARTIAL")  # exactly the least
        for wrong in ({"min_stake": "6", "stake": "5"}, {"min_stake": "11"}, {"min_stake": "0"}):
            with self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                self.add("x", **wrong)
        self.add("x", min_stake="10", stake="10", start=False)

    def test_the_least_an_entry_may_cost_counts_the_fee(self):
        for least, answer in (("2.02", "BUY_FILLED"), ("2.03", "MIN_STAKE")):
            with self.subTest(least), TemporaryDirectory() as folder:
                self.root = Path(folder).resolve()
                self.engine = self.reopen(fee="0.02")
                self.engine.arm()
                self.add("s", recipe(branch(cond("GT", 0), quantity=4)), min_stake=least)
                self.step(1)
                self.assertEqual(self.step(2)["s"][0], answer)  # 4 at 0.5, and a fee of 0.02 × 0.5 × 0.5 on each

    def test_a_stake_that_shrinks_cannot_go_below_the_least(self):
        """#298 R1 1: only a result brings the stake back, and without entries there would be none."""
        less = {"after": "LOSS", "factor": "0.5", "max_steps": 2}
        with self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
            self.add("x", stake="4", min_stake="1.01", stake_progression=less)
        self.add("x", stake="4", min_stake="1", stake_progression=less, start=False)

    def test_profits_go_back_to_work_only_as_far_as_asked(self):
        for share, extra in ((None, 0), ("0.5", 1), ("1", 2)):
            with self.subTest(share):
                self.setUp()
                self.add("s", ALWAYS, budget="10", cap="1000", stake_share="0.5", **({"reinvest": share} if share else {}))
                self.step(1), self.step(2)
                self.cycle(3, "0.7")  # ten shares, from 0.5
                self.assertEqual(self.engine._allowance({"budget": "10", "reinvest": share}, "2"), 10 + extra)
                self.step(4)
                self.assertEqual(F(self.of("s")["basis"]), F(10 + extra, 2))
        self.assertEqual(self.engine._allowance({"budget": "10", "reinvest": "0.5"}, "-3"), 7)  # a loss counts whole
        for wrong in ({"reinvest": "0"}, {"reinvest": "1.1"}, {"stop_loss_amount": "10"}):
            with self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                self.add("x", **wrong)
        self.add("x", stop_loss_amount="10", reinvest="0.1", start=False)  # with the profits a position can cost more than the budget

    def test_a_group_reinvests_on_the_market_too(self):
        self.engine.register_market("m", token=TOKEN, provider="KALSHI", reference={"ticker": "m"}, now_ms=1)
        rules = {"version": 1, "branches": ALWAYS["branches"]}
        self.engine.create_group("g", recipe=rules, budget="10", market_budget="10", max_markets=1, max_quantity="1000", max_positions=10, reinvest="1", stake="10", now_ms=1)
        self.engine.add_group_market("g", market="m", now_ms=1), self.engine.change_group("g", "start", now_ms=1)
        name = self.engine.report()["strategies"][0]["strategy"]
        self.step(1), self.step(2)
        self.cycle(3, "0.7", name)  # twenty shares, from 0.5: four of profit
        got = self.engine.report()["groups"][0]
        self.assertEqual((got["budget_left"], [row["budget_left"] for row in got["markets"]]), ("14", ["14"]))
        with self.ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET basis='12',realized='2' WHERE id=?", (name,))
            spec = json.loads(self.engine._row(con, name)["spec"])
            self.assertIsNone(self.engine._over_budget(con, name, spec))
            con.execute("UPDATE ps_strategies SET basis='12.01' WHERE id=?", (name,))
            self.assertEqual(self.engine._over_budget(con, name, spec), "BUDGET")
            con.execute("ROLLBACK")

    def stakes(self, results, second=2, **progression):
        """What each entry costs, when the positions before end like this."""
        self.setUp()
        self.add("s", ALWAYS, budget="90", cap="1000", stake="1", stake_progression=progression)
        costs = []
        self.step(second - 1)
        for result in [*results, None]:
            self.step(second)  # and decides the next one
            costs.append(self.of("s")["basis"])
            if result:
                self.cycle(second + 1, {"LOSS": "0.4", "WIN": "0.6", "EVEN": "0.5"}[result])
            second += 2
        return costs

    def test_a_stake_that_follows_the_results(self):
        lost = {"after": "LOSS", "factor": "2", "max_steps": 3, "max_stake": "100"}
        self.assertEqual(self.stakes(["LOSS", "LOSS", "EVEN", "WIN", "LOSS"], **lost), ["1", "2", "4", "4", "1", "2"])
        self.assertEqual(self.stakes(["LOSS"] * 4, **lost), ["1", "2", "4", "8", "8"])
        self.assertEqual(self.stakes(["LOSS"] * 3, **lost | {"max_stake": "3"}), ["1", "2", "3", "3"])
        self.assertEqual(self.stakes(["WIN", "WIN", "LOSS"], **lost | {"after": "WIN"}), ["1", "2", "4", "1"])
        self.assertEqual(self.stakes(["LOSS", "WIN"], after="LOSS", factor="0.5", max_steps=2), ["1", "1/2", "1"])

    def test_progressions_that_cannot_be(self):
        good = {"after": "LOSS", "factor": "2", "max_steps": 3, "max_stake": "4"}
        for wrong in ({}, [], good | {"after": "EVEN"}, good | {"factor": "1"}, good | {"factor": "0"}, good | {"factor": "10.1"}, good | {"max_steps": 0},
                      good | {"max_steps": 21}, good | {"max_steps": True}, good | {"max_stake": "0.9"}, good | {"factor": "0.5"}, good | {"more": 1},
                      {name: value for name, value in good.items() if name != "max_stake"}, {"after": "LOSS", "factor": "1", "max_steps": 3}):
            with self.subTest(wrong), self.assertRaisesRegex(EngineError, "^ENGINE_PROGRESSION$"):
                self.add("x", stake="1", stake_progression=wrong)
        with self.assertRaisesRegex(EngineError, "^ENGINE_PROGRESSION$"):
            self.add("x", stake_share="0.1", stake_progression=good)
        self.add("x", stake="1", stake_progression=good | {"factor": "10", "max_steps": 20, "max_stake": "1"}, start=False)

    def test_a_stake_from_a_formula(self):
        """Ten times the distance of the price from 0.6: what it costs changes with the book on which it buys."""
        formula = calc("MUL", const(10), calc("SUB", const("0.6"), one("ask_probability")))
        self.add("s", ALWAYS, budget="90", cap="1000", stake="3", stake_formula=formula)
        self.step(1)
        self.assertEqual((self.step(2, ask="0.4", bid="0.3")["s"][0], self.of("s")["basis"]), ("BUY_FILLED", "2"))
        self.assertEqual((self.step(3, ask="0.1", bid="0.05")["s"][0], self.of("s")["basis"]), ("BUY_FILLED", "5"))  # no more than the stake
        for ask in ("0.6", "0.7"):
            self.assertEqual(self.step(int(F(ask) * 10), ask=ask)["s"][0], "STAKE_TOO_SMALL")
        self.assertEqual(self.step(8, asks=())["s"][0], "STAKE_UNKNOWN")
        for wrong in ({"stake": "3", "stake_formula": const(1)}, {"stake": "3", "stake_formula": one("none")}, {"stake_formula": formula}, {"stake": "3", "stake_formula": 7},
                      {"stake": "3", "stake_formula": formula, "stake_progression": {"after": "LOSS", "factor": "0.5", "max_steps": 1}}):
            with self.subTest(wrong), self.assertRaisesRegex(EngineError, "^ENGINE_FORMULA$"):
                self.add("x", **wrong)
        self.add("t", ALWAYS, budget="1", stake="1", stake_formula=one("goals_total"))
        self.assertEqual(self.engine.wants_game([TOKEN]), (True, False))


class FieldMcpTests(McpTests):
    async def test_a_client_can_ask_what_a_rule_reads(self):
        from mcp import Client
        from simmer_master.strategy_paper_mcp import management_server
        async with Client(management_server(self.config, self.grants, "me", clock=lambda: self.now), mode="legacy") as client:
            async def ask(**args):
                out = await client.session.call_tool("sm_paper_fields", args)
                return out.content[0].text if out.is_error else out.structured_content["result"]
            self.assertEqual(await ask(), module.fields_known())
            self.assertEqual(await ask(account="k"), "PAPER_DENIED")
            self.grant("run")
            self.assertEqual(await ask(), "PAPER_DENIED")


for _base, _own in ((EngineTests, LogicTests), (McpTests, FieldMcpTests)):
    for _name in [name for name in dir(_base) if name.startswith("test_")]:
        setattr(_own, _name, None)
del EngineTests, McpTests, _base, _own

if __name__ == "__main__":
    unittest.main()
