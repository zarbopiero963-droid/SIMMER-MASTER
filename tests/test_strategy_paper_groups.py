"""Offline PAPER engine: price limit, one configuration on several markets, one shared budget. No provider."""
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from simmer_master.execution.paper import PaperLedger
from simmer_master.strategy_paper import EngineError, PaperStrategyEngine
from simmer_master.strategy_paper_service import ServiceError, operate
from test_strategy_paper import CHEAP, book, branch, cond, recipe

ALWAYS = branch(cond("GT", 0), quantity=2)


def rules(*branches):
    value = recipe(*(branches or (ALWAYS,)))
    del value["market"]
    return value


class Base(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.engine = self.reopen()
        self.engine.arm()
        for name in ("a", "b", "c", "d"):
            self.engine.register_market(name, token="t" + name, provider="KALSHI", reference={"ticker": name.upper()}, now_ms=1)
        self.engine.register_market("not-a", token="na", provider="KALSHI", reference={"ticker": "A"}, now_ms=1)

    def reopen(self):
        self.ledger = PaperLedger(self.root, "fixture", mode="PAPER", opening_cash="100", fee_rate="0", freshness_ms=5000)
        return PaperStrategyEngine(self.ledger)

    settings = {"recipe": rules(), "budget": "3", "market_budget": "2", "max_markets": 3, "max_quantity": "20", "max_positions": 10}

    def group(self, *markets, start=True, **changes):
        self.engine.create_group("g", now_ms=1, **self.settings | changes)
        for market in markets:
            self.engine.add_group_market("g", market=market, now_ms=1)
        if start:
            self.engine.change_group("g", "start", now_ms=1)

    def step(self, market, second, **kw):
        out = self.engine.step(book(second, token="t" + market, **kw), now_ms=second * 1000)
        return {row["strategy"]: row["outcome"] for row in out["results"]}

    def of(self, name):
        return next(row for row in self.engine.report()["strategies"] if row["strategy"] == name)

    def total(self):
        return self.engine.report()["groups"][0]

    def states(self):
        return {row["strategy"]: row["state"] for row in self.engine.report()["strategies"]}


class PriceLimitTests(Base):
    def add(self, name, *branches, **kw):
        self.engine.create(name, token="ta", recipe=recipe(*(branches or (branch(CHEAP),)), market="a"), budget="10",
                           max_quantity="20", max_positions=5, now_ms=1, **kw)
        self.engine.change(name, "start", now_ms=1)

    def test_a_price_that_rises_after_the_decision_is_not_paid(self):
        """S4: the rule sees 0.50, the next book asks 0.60."""
        self.add("limited", max_price="0.5")
        self.add("free")
        self.step("a", 1, ask="0.5")
        self.assertEqual(self.step("a", 2, ask="0.6"), {"limited": ["BUY_UNFILLED"], "free": ["BUY_FILLED"]})
        self.assertEqual((self.of("limited")["quantity"], self.of("limited")["basis"], self.of("limited")["open_entries"]), ("0", "0", 0))
        self.assertEqual((self.of("limited")["settings"]["max_price"], self.of("free")["settings"]["max_price"]), ("0.5", None))
        self.assertEqual(self.step("a", 3, ask="0.5")["limited"], ["NO_ACTION"])  # the rest is never tried again

    def test_only_the_part_within_the_limit_is_bought(self):
        self.add("s", branch(CHEAP, quantity=5), max_price="0.5")
        self.step("a", 1)
        self.assertEqual(self.step("a", 2, bid="0.3", asks=(("0.4", "1"), ("0.5", "2"), ("0.51", "100")))["s"], ["BUY_PARTIAL"])
        self.assertEqual((self.of("s")["quantity"], F(self.of("s")["basis"])), ("3", F("1.4")))
        self.ledger.audit()

    def test_an_exit_has_no_limit(self):
        self.add("s", max_price="0.5", stop_loss="0.5")
        self.step("a", 1)
        self.step("a", 2)
        self.assertEqual(self.step("a", 3, bid="0.01", ask="0.02")["s"], ["STOP_LOSS"])
        self.assertEqual(self.of("s")["quantity"], "0")

    def test_the_limit_can_be_edited_and_survives_a_restart(self):
        self.add("s", max_price="0.5")
        self.engine.change("s", "stop", now_ms=1)
        self.engine.edit("s", recipe=recipe(branch(CHEAP), market="a"), budget="10", max_quantity="20", max_positions=5,
                         max_price="0.45", now_ms=1)
        self.engine.change("s", "start", now_ms=1)
        self.step("a", 1)
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self.step("a", 2, ask="0.46")["s"], ["BUY_UNFILLED"])

    def test_a_hedge_has_its_own_limit(self):
        self.add("p")
        self.engine.create_hedge("h", parent="p", token="na", loss="0.2", ratio="1", budget="5", max_price="0.7", now_ms=1)
        self.engine.change("h", "start", now_ms=1)
        for second, bid in ((1, "0.4"), (2, "0.4"), (3, "0.2")):
            self.step("a", second, bid=bid)
        out = [self.engine.step(book(n, token="na", ask=ask), now_ms=n * 1000)["results"][0]["outcome"] for n, ask in ((4, "0.8"), (5, "0.7"))]
        self.assertEqual(out, [["HEDGE_UNFILLED"], ["HEDGE_FILLED"]])

    def test_a_limit_that_means_nothing_is_refused(self):
        for wrong in ("0", "1.1", "-1", 0.5, "x"):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.add("s", max_price=wrong)
        self.add("p")
        with self.assertRaises(EngineError):
            self.engine.create_hedge("h", parent="p", token="na", loss="0.2", ratio="1", budget="5", max_price="1.1", now_ms=1)


class GroupTests(Base):
    def test_one_configuration_trades_every_market_with_separate_accounts(self):
        self.group("a", "b", budget="10")
        for second in (1, 2):
            self.step("a", second)
            self.step("b", second, bid="0.3", ask="0.4")
        self.assertEqual((F(self.of("g.a")["basis"]), F(self.of("g.b")["basis"])), (1, F("0.8")))
        self.assertEqual((self.of("g.a")["group"], self.of("g.a")["settings"]["recipe"]["market"], self.of("g.b")["market"]), ("g", "a", "b"))
        total = self.total()
        self.assertEqual((F(total["basis"]), F(total["budget_left"]), total["markets_open"], total["strategies"], total["state"]),
                         (F("1.8"), F("8.2"), 2, ["g.a", "g.b"], "RUNNING"))
        self.ledger.audit()

    def test_the_budget_is_one_for_all_the_markets(self):
        """S3: 3 for all of them; each could spend 2 alone."""
        self.group("a", "b")
        self.step("a", 1), self.step("b", 1)
        self.assertEqual((self.step("a", 2)["g.a"][0], self.step("b", 2)["g.b"][0]), ("BUY_FILLED", "BUY_FILLED"))
        self.assertEqual(self.step("a", 3)["g.a"][0], "BUY_FILLED")  # 2 + 1
        self.assertEqual(self.step("a", 4)["g.a"][0], "BUDGET")
        self.assertEqual(self.step("b", 3)["g.b"][0], "GROUP_BUDGET")
        self.assertEqual((F(self.total()["basis"]), self.total()["budget_left"]), (3, "0"))
        # An exit gives the cost back to all of them, and what it lost is spent for all of them.
        self.engine.cashout("g.a", quantity="4", snapshot=book(5, bid="0.25", token="ta"), now_ms=5000, request="out")
        self.assertEqual((F(self.total()["realized_net"]), F(self.total()["budget_left"])), (-1, 1))
        self.assertEqual((self.step("b", 6)["g.b"][0], self.step("a", 6)["g.a"][0]), ("BUY_FILLED", "GROUP_BUDGET"))

    def test_concurrent_purchases_never_exceed_the_shared_budget(self):
        self.group("a", "b", "c")
        for market in "abc":
            self.step(market, 1)
        other = self.reopen()
        other.arm()
        with ThreadPoolExecutor(6) as pool:
            jobs = [pool.submit(engine.step, book(second, token="t" + market), now_ms=9000)
                    for second in (5, 6, 7) for market in "abc" for engine in (self.engine, other)]
            got = [row["outcome"][0] for job in jobs for row in job.result()["results"]]
        self.assertEqual(got.count("BUY_FILLED"), 3)
        self.assertEqual(F(self.total()["basis"]), 3)
        self.ledger.audit()

    def test_the_account_reserves_the_budget_of_a_group_once(self):
        self.group("a", "b", "c", budget="60", market_budget="60")
        with self.assertRaisesRegex(EngineError, "ENGINE_BUDGET_UNFUNDED"):
            self.engine.create("s", token="td", recipe=recipe(ALWAYS, market="d"), budget="41", max_quantity="1", max_positions=1, now_ms=1)
        self.engine.create("s", token="td", recipe=recipe(ALWAYS, market="d"), budget="40", max_quantity="1", max_positions=1, now_ms=1)
        with self.assertRaisesRegex(EngineError, "ENGINE_BUDGET_UNFUNDED"):
            self.engine.create_group("g2", now_ms=1, **self.settings | {"budget": "1", "market_budget": "1"})
        self.engine.change_group("g", "stop", now_ms=1)
        self.engine.change_group("g", "remove", now_ms=1)
        self.engine.create_group("g2", now_ms=1, **self.settings | {"budget": "60"})

    def test_a_removed_market_does_not_give_its_losses_back(self):
        self.group("a", "b")
        self.step("a", 1), self.step("a", 2)
        self.engine.cashout("g.a", quantity="2", snapshot=book(3, bid="0.1", token="ta"), now_ms=3000, request="out")
        self.engine.change("g.a", "stop", now_ms=1)
        self.engine.change("g.a", "remove", now_ms=1)
        self.assertEqual((F(self.total()["budget_left"]), self.total()["markets_open"]), (F("2.2"), 1))
        with self.assertRaisesRegex(EngineError, "ENGINE_STRATEGY_EXISTS"):
            self.engine.add_group_market("g", market="a", now_ms=1)

    def test_a_hedge_spends_the_budget_of_the_group(self):
        self.group("a", budget="1.5", market_budget="1.5", start=False)
        self.engine.create_hedge("h", parent="g.a", token="na", loss="0.2", ratio="1", budget="5", now_ms=1)
        self.engine.change_group("g", "start", now_ms=1)
        self.assertEqual(self.states(), {"g.a": "RUNNING", "h": "RUNNING"})
        for second, bid in ((1, "0.4"), (2, "0.4"), (3, "0.2")):
            self.step("a", second, bid=bid)
        out = [self.engine.step(book(n, token="na", bid="0.1", ask=ask), now_ms=n * 1000)["results"][0]["outcome"] for n, ask in ((4, "0.3"), (5, "0.2"))]
        self.assertEqual(out, [["GROUP_BUDGET"], ["HEDGE_FILLED"]])
        self.assertEqual((F(self.total()["basis"]), self.total()["markets_open"]), (F("1.4"), 1))

    def test_a_market_and_its_hedge_share_the_budget_of_that_market(self):
        """Codex, #181: 1 of the parent and 0.4 of the hedge passed a market budget of 1."""
        self.group("a", "b", budget="3", market_budget="1.5", start=False)
        self.engine.create_hedge("h", parent="g.a", token="na", loss="0.2", ratio="1", budget="5", now_ms=1)
        self.engine.change_group("g", "start", now_ms=1)
        for second, bid in ((1, "0.4"), (2, "0.4"), (3, "0.2")):
            self.step("a", second, bid=bid)
        self.engine = self.reopen()  # also after a restart
        self.engine.arm()
        out = [self.engine.step(book(n, token="na", bid="0.1", ask=ask), now_ms=n * 1000)["results"][0]["outcome"] for n, ask in ((4, "0.3"), (5, "0.25"))]
        self.assertEqual(out, [["MARKET_BUDGET"], ["HEDGE_FILLED"]])  # 1.6, then exactly 1.5
        self.assertEqual({tuple(row["strategies"]): (F(row["basis"]), F(row["budget_left"])) for row in self.total()["markets"]},
                         {("g.a", "h"): (F("1.5"), 0), ("g.b",): (0, F("1.5"))})
        self.step("b", 4), self.step("b", 5)
        self.assertEqual(F(self.of("g.b")["basis"]), 1)  # the other market is not touched

    def test_a_rule_of_the_group_is_not_one_of_its_hedges(self):
        """#280 R1 N5."""
        self.group("a", start=False)
        self.engine.create_hedge("h", parent="g.a", token="na", loss="0.2", ratio="1", budget="5", now_ms=1)
        rule = self.total()["settings"]["recipe"]["branches"][0]["id"]
        self.engine.switch_group_rule("g", rule=rule, on=False, now_ms=1)
        self.assertEqual((self.of("g.a")["settings"]["off"], bool(self.of("h")["settings"]["off"])), ([rule], False))

    def test_what_a_hedge_lost_is_no_longer_there_for_its_market(self):
        self.group("a", budget="9", market_budget="1.5", start=False)
        self.engine.create_hedge("h", parent="g.a", token="na", loss="0.2", ratio="1", budget="5", now_ms=1)
        self.engine.change_group("g", "start", now_ms=1)
        for second, bid in ((1, "0.4"), (2, "0.4"), (3, "0.2")):
            self.step("a", second, bid=bid)
        self.engine.step(book(4, token="na", bid="0.1", ask="0.2"), now_ms=4000)  # 0.4
        self.engine.cashout("g.a", quantity="2", snapshot=book(5, bid="0.5", ask="0.51", token="ta"), now_ms=5000, request="out")
        self.engine.step(book(6, token="na", bid="0.05", ask="0.2"), now_ms=6000)  # sold at 0.1: 0.3 lost
        self.assertEqual((F(self.of("h")["realized_net"]), F(self.total()["markets"][0]["budget_left"])), (F("-0.3"), F("1.2")))
        self.engine.change("h", "stop", now_ms=6000), self.engine.change("h", "remove", now_ms=6000)  # its loss stays
        self.assertEqual([self.step("a", n, ask=ask)["g.a"][0] for n, ask in ((7, "0.61"), (8, "0.6"))],
                         ["MARKET_BUDGET", "BUY_FILLED"])  # 1.22, then exactly 1.2

    def test_the_two_outcomes_of_a_market_share_its_budget(self):
        self.engine.register_market("0", token="t0", provider="KALSHI", reference={"ticker": "0"}, now_ms=1)
        self.group("0", "a", "not-a", budget="9", market_budget="1.5")  # the first market has all its budget
        self.step("a", 1), self.step("a", 2)
        self.engine.step(book(1, token="na"), now_ms=1000)
        self.assertEqual(self.engine.step(book(2, token="na"), now_ms=2000)["results"][0]["outcome"][0], "MARKET_BUDGET")

    def test_a_suspended_group_names_what_nothing_protects(self):
        """#257 R1-2."""
        self.group("a", "b", stop_loss="0.5")
        self.step("a", 1), self.step("a", 2)
        self.engine.change("g.a", "stop", now_ms=1)
        self.assertEqual(self.engine.change_group("g", "suspend", now_ms=1), {"unprotected": ["g.a"]})
        self.assertEqual((self.states(), self.total()["unprotected"]), ({"g.a": "STOPPED", "g.b": "SUSPENDED"}, ["g.a"]))
        self.assertEqual(self.engine.change_group("g", "start", now_ms=1), {"unprotected": []})
        self.assertEqual(self.engine.change_group("g", "suspend", now_ms=1), {"unprotected": []})
        self.assertEqual(self.engine.change_group("g", "stop", now_ms=1), {"unprotected": ["g.a"]})
        with self.assertRaisesRegex(EngineError, "ENGINE_TRANSITION"):
            self.engine.change_group("g", "suspend", now_ms=1)
        self.assertEqual((self.total()["state"], self.states()), ("STOPPED", {"g.a": "STOPPED", "g.b": "STOPPED"}))

    def test_a_suspended_group_is_still_hedged_or_says_it_is_not(self):
        """#257 R2-1."""
        self.group("a", budget="9", start=False)
        self.engine.create_hedge("h", parent="g.a", token="na", loss="0.2", ratio="1", budget="5", now_ms=1)
        self.engine.change_group("g", "start", now_ms=1)
        self.step("a", 1), self.step("a", 2)
        self.assertEqual(self.engine.change_group("g", "suspend", now_ms=2000), {"unprotected": []})
        self.assertEqual(self.states(), {"g.a": "SUSPENDED", "h": "RUNNING"})
        for verb in ("suspend", "stop"):  # the hedge alone
            self.engine.change("h", verb, now_ms=2000)
            self.assertEqual(self.engine.change_group("g", "suspend", now_ms=2000) if verb == "stop" else self.total()["unprotected"],
                             {"unprotected": ["g.a"]} if verb == "stop" else ["g.a"])
        self.engine.change("h", "start", now_ms=2000)
        self.assertEqual(self.total()["unprotected"], [])
        self.step("a", 3, bid="0.1")
        self.assertEqual(self.engine.step(book(4, token="na"), now_ms=4000)["results"][0]["outcome"], ["HEDGE_FILLED"])
        self.engine.change_group("g", "stop", now_ms=4000)
        self.assertEqual(self.total()["unprotected"], ["g.a", "h"])

    def test_two_groups_never_give_their_markets_the_same_name(self):
        """#257 R1-3. "a.b" is a name given before #258 R2-2: the rules never accepted it."""
        self.engine.register_market("a.b", token="tx", provider="KALSHI", reference={"ticker": "X"}, now_ms=1)
        with patch.object(self.engine, "_ruled", return_value=True):
            for group, market in (("g", "a.b"), ("g.a", "b")):
                self.engine.create_group(group, now_ms=1, **self.settings)
                self.engine.add_group_market(group, market=market, now_ms=1)
        self.assertEqual(len(self.states()), 2)

    def test_adding_a_market_starts_nothing_and_a_start_brings_it_in(self):
        self.group("a")
        self.engine.add_group_market("g", market="b", now_ms=1)
        self.assertEqual(self.states(), {"g.a": "RUNNING", "g.b": "STOPPED"})
        self.engine.change_group("g", "start", now_ms=1)
        self.assertEqual(self.states(), {"g.a": "RUNNING", "g.b": "RUNNING"})
        self.engine.change_group("g", "suspend", now_ms=1)
        self.assertEqual(self.states(), {"g.a": "SUSPENDED", "g.b": "SUSPENDED"})

    def test_a_finished_market_makes_room_and_does_not_stop_the_others(self):
        self.group("a", "b", max_markets=2)
        with self.assertRaisesRegex(EngineError, "ENGINE_GROUP_FULL"):
            self.engine.add_group_market("g", market="c", now_ms=1)
        self.assertEqual(len(self.states()), 2)
        self.engine.settle("ta", outcome="VOID", evidence_id="result-0001-abcdef", now_ms=2000)
        self.engine.add_group_market("g", market="c", now_ms=1)
        self.engine.change_group("g", "start", now_ms=1)
        self.assertEqual(self.states(), {"g.a": "STOPPED", "g.b": "RUNNING", "g.c": "RUNNING"})

    def test_all_the_markets_change_or_none(self):
        self.group("a", "b")
        self.step("b", 1), self.step("b", 2)
        with self.assertRaisesRegex(EngineError, "ENGINE_TRANSITION"):
            self.engine.change_group("g", "remove", now_ms=1)
        self.engine.change_group("g", "stop", now_ms=1)
        with self.assertRaisesRegex(EngineError, "ENGINE_TRANSITION"):  # b holds something; a is not removed either
            self.engine.change_group("g", "remove", now_ms=1)
        self.assertEqual((self.states(), self.of("g.b")["quantity"]), ({"g.a": "STOPPED", "g.b": "STOPPED"}, "2"))
        self.engine.cashout("g.b", quantity="2", snapshot=book(3, token="tb"), now_ms=3000, request="out")
        self.engine.change_group("g", "remove", now_ms=1)
        self.assertEqual((self.states(), self.total()["state"]), ({"g.a": "REMOVED", "g.b": "REMOVED"}, "REMOVED"))
        for call in (lambda: self.engine.add_group_market("g", market="c", now_ms=1),
                     lambda: self.engine.change_group("g", "start", now_ms=1),
                     lambda: self.engine.create_group("g", now_ms=1, **self.settings)):
            with self.assertRaises(EngineError):
                call()

    def test_a_market_started_alone_keeps_the_group_from_being_removed(self):
        self.group("a", "b", start=False)
        self.engine.change("g.b", "start", now_ms=1)
        with self.assertRaisesRegex(EngineError, "ENGINE_TRANSITION"):
            self.engine.change_group("g", "remove", now_ms=1)
        self.assertEqual(self.states(), {"g.a": "STOPPED", "g.b": "RUNNING"})

    def test_after_an_edit_the_rules_start_again(self):
        self.group("a", recipe=rules(branch(CHEAP)))
        self.step("a", 1)
        self.engine.change_group("g", "stop", now_ms=1)
        self.engine.edit_group("g", now_ms=1, **self.settings | {"recipe": rules(branch(CHEAP))})
        self.engine.change_group("g", "start", now_ms=1)
        self.assertEqual(self.step("a", 2)["g.a"], ["DECIDED"])  # neither the old decision nor a spent ONCE

    def test_a_group_with_a_hedge_can_be_removed(self):
        self.group("a", start=False)
        self.engine.create_hedge("h", parent="g.a", token="na", loss="0.2", ratio="1", budget="1", now_ms=1)
        self.engine.change_group("g", "remove", now_ms=1)
        self.assertEqual(self.states(), {"g.a": "REMOVED", "h": "REMOVED"})

    def test_editing_changes_every_market_and_only_when_stopped(self):
        self.group("a", "b")
        changed = self.settings | {"recipe": rules(branch(CHEAP)), "market_budget": "1", "max_price": "0.3"}
        with self.assertRaisesRegex(EngineError, "ENGINE_TRANSITION"):
            self.engine.edit_group("g", now_ms=1, **changed)
        self.engine.change_group("g", "stop", now_ms=1)
        self.engine.edit_group("g", now_ms=1, **changed)
        for name in ("g.a", "g.b"):
            self.assertEqual((self.of(name)["budget"], self.of(name)["settings"]["max_price"], self.of(name)["market"]), ("1", "0.3", name[2:]))
        with self.assertRaisesRegex(EngineError, "ENGINE_GROUP_FULL"):
            self.engine.edit_group("g", now_ms=1, **changed | {"max_markets": 1})
        self.assertEqual(self.total()["settings"]["max_markets"], 3)
        with self.assertRaisesRegex(EngineError, "ENGINE_GROUP"):  # one market cannot leave the common settings
            self.engine.edit("g.a", recipe=recipe(ALWAYS, market="a"), budget="9", max_quantity="9", max_positions=9, now_ms=1)

    def test_a_restart_keeps_the_group_and_never_buys_twice(self):
        self.group("a", "b")
        self.step("a", 1), self.step("a", 2), self.step("b", 1)
        before = self.total()
        self.engine = self.reopen()
        self.assertEqual(self.engine.step(book(3, token="ta"), now_ms=3000)["status"], "NOT_ARMED")
        self.engine.arm()
        self.assertEqual((self.total(), self.step("a", 2)["g.a"]), (before, ["NOT_NEW"]))
        self.assertEqual(self.step("b", 2)["g.b"][0], "BUY_FILLED")

    def test_an_account_from_before_groups_opens_and_works(self):
        with self.ledger._connect() as con:
            con.execute("DROP TABLE ps_groups")
        self.engine = self.reopen()
        self.assertEqual(self.engine.report()["groups"], [])
        self.group("a")

    def test_wrong_settings_are_refused_and_leave_nothing(self):
        for wrong in ({"recipe": recipe(ALWAYS)}, {"recipe": None}, {"max_markets": 0}, {"max_markets": 101}, {"max_markets": True},
                      {"market_budget": "3.1"}, {"budget": "0", "market_budget": "0"}, {"budget": "101"}, {"max_price": "2"}, {"stop_loss": "0"}):
            with self.subTest(wrong), self.assertRaises(ValueError):
                self.engine.create_group("g", now_ms=1, **self.settings | wrong)
        self.assertEqual(self.engine.report()["groups"], [])
        self.group(start=False)
        for call in (lambda: self.engine.add_group_market("g", market="unknown", now_ms=1),
                     lambda: self.engine.add_group_market("none", market="a", now_ms=1),
                     lambda: self.engine.change_group("g", "sell", now_ms=1), lambda: self.engine.change_group("none", "start", now_ms=1)):
            with self.assertRaises(EngineError):
                call()
        self.assertEqual(self.states(), {})

    def test_a_long_name_stays_valid_and_unique(self):
        for suffix in "xy":
            self.engine.register_market("m" * 62 + suffix, token="long" + suffix, provider="KALSHI", reference={"ticker": suffix}, now_ms=1)
        self.engine.create_group("g", now_ms=1, **self.settings)
        names = {self.engine.add_group_market("g", market="m" * 62 + suffix, now_ms=1) for suffix in "xy"}
        self.assertEqual((len(names), max(map(len, names)) <= 64), (2, True))

    def test_every_request_of_the_operator(self):
        def ask(action, **values):
            return operate(self.engine, "KALSHI", {"action": action, "group": "g", **values}, now=1)
        ask("create_group", **self.settings, max_price="0.5")
        self.assertEqual(ask("add_group_market", market="a"), "g.a")
        for verb, state in (("start", "RUNNING"), ("suspend", "SUSPENDED"), ("stop", "STOPPED")):
            ask(verb + "_group")
            self.assertEqual((self.states()["g.a"], self.total()["state"]), (state, state))
        ask("edit_group", **self.settings)
        ask("remove_group")
        self.assertEqual(self.states(), {"g.a": "REMOVED"})
        with self.assertRaises(ServiceError):
            ask("start_group", market="a")


if __name__ == "__main__":
    unittest.main()
