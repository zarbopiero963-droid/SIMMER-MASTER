"""What one entry may cost, prices too low, the daily loss and copies. Offline and synthetic."""
from fractions import Fraction as F
import unittest
from unittest.mock import patch

from simmer_master.strategy_paper import EngineError
from test_strategy_paper import CHEAP, TOKEN, EngineTests, book, branch, cond, recipe

DAY = 86400
BIG = recipe(branch(cond("GT", 0), quantity=1000))


class SizingTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here."""

    def buy(self, name="s", rules=BIG, **kw):
        self.add(name, rules, **{"cap": "1000", "budget": "50"} | kw)
        self.step(1)
        return self.step(2)[name][0], self.of(name)

    def test_an_entry_costs_at_most_its_stake_on_the_book_it_buys(self):
        got, row = self.buy(stake="5.2")
        self.assertEqual((got, row["quantity"], F(row["basis"])), ("BUY_FILLED", "10", 5))  # whole shares at 0.5
        self.assertEqual(self.ledger.state()["receipt_count"], 1)  # the trials leave nothing behind
        self.assertEqual(self.step(3, ask="0.9")["s"][0], "BUY_FILLED")  # dearer: 5, not 10
        self.assertEqual(self.of("s")["quantity"], "15")
        self.ledger.audit()

    def test_it_counts_every_level_and_the_fees(self):
        self.root = self.root / "fees"
        self.root.mkdir(0o700)
        self.engine = self.reopen("0.1")
        self.engine.arm()
        for name, stake in (("s", "2.916"), ("t", "2.915")):
            self.add(name, BIG, cap="1000", budget="40", stake=stake)
        asks = (("0.5", "4"), ("0.8", "100"))
        self.step(1, asks=asks)
        self.engine.change("t", "suspend", now_ms=1000)
        self.step(2, asks=asks)
        row = self.of("s")
        # 4 at 0.5 with 0.025 each, then one at 0.8 with 0.016: exactly the stake.
        self.assertEqual((row["quantity"], F(row["basis"])), ("5", F("2.916")))
        self.engine.change("s", "suspend", now_ms=2000), self.engine.change("t", "start", now_ms=2000)
        asks = (("0.5", "8"), ("0.8", "100"))  # four of the eight are already used
        self.step(3, asks=asks), self.step(4, asks=asks)
        self.assertEqual(self.of("t")["quantity"], "4")  # one thousandth less: the fee does not fit

    def test_the_rule_quantity_stays_the_most_it_buys(self):
        self.assertEqual(self.buy(rules=recipe(branch(CHEAP, quantity=3)), stake="5")[1]["quantity"], "3")

    def test_a_stake_below_one_share_buys_nothing(self):
        got, row = self.buy(stake="0.4")
        self.assertEqual((got, row["quantity"], self.ledger.state()["receipt_count"]), ("STAKE_TOO_SMALL", "0", 0))

    def test_the_quantity_limit_is_checked_on_what_is_really_bought(self):
        self.assertEqual(self.buy(stake="5", cap="10")[0], "BUY_FILLED")
        self.assertEqual(self.step(3)["s"][0], "MAX_QUANTITY")

    def test_a_thin_book_gives_what_it_has(self):
        """#269 R1-1: the limit is compared with the shares bought, not with the rule's quantity."""
        once = recipe(branch(CHEAP, quantity=1000))
        for name, rules, cap in (("over", BIG, "100"), ("equal", BIG, "1000"), ("once", once, "100")):
            with self.subTest(name):
                self.setUp()
                self.add(name, rules, cap=cap, budget="60", stake="5")
                self.step(1)
                self.assertEqual(self.step(2, depth="5")[name][0], "BUY_PARTIAL")
                self.assertEqual(self.of(name)["quantity"], "5")
                if name != "once":
                    self.assertEqual(self.step(3, depth="8")[name][0], "BUY_PARTIAL")
                    self.assertEqual(self.of(name)["quantity"], "8")
                self.ledger.audit()

    def test_levels_above_the_maximum_price_do_not_count(self):
        self.add("s", BIG, cap="100", budget="60", stake="5", max_price="0.5")
        self.step(1)
        self.assertEqual(self.step(2, asks=(("0.5", "4"), ("0.6", "500")))["s"][0], "BUY_PARTIAL")
        self.assertEqual(self.of("s")["quantity"], "4")

    def test_a_book_without_offers_is_not_a_limit(self):
        self.add("s", BIG, cap="100", budget="60", stake="5")
        self.step(1)
        self.assertEqual(self.step(2, asks=())["s"][0], "BUY_UNFILLED")
        self.assertEqual(self.of("s")["quantity"], "0")

    def test_the_quantity_limit_still_refuses_what_a_thin_book_would_push_over(self):
        self.add("s", BIG, cap="7", budget="60", stake="5")
        self.step(1), self.step(2, depth="5")
        self.assertEqual(self.step(3, depth="8")["s"][0], "MAX_QUANTITY")
        self.assertEqual(self.step(4, depth="7")["s"][0], "BUY_PARTIAL")
        self.assertEqual(self.of("s")["quantity"], "7")

    def test_one_price_only_is_allowed(self):
        self.assertEqual(self.buy(rules=recipe(branch(cond("GT", 0))), min_price="0.5", max_price="0.5")[0], "BUY_FILLED")

    def test_the_accounts_are_rebuilt_once_a_day(self):
        """#269 R1-2"""
        self.add("s", recipe(branch(cond("GT", 0))), budget="50", cap="1000", max_daily_loss="2")
        with patch.object(self.engine, "_accounts", wraps=self.engine._accounts) as rebuilt:
            for second in range(1, 8):
                self.step(second)
            today = [call for call in rebuilt.call_args_list if len(call.args) == 2]
            self.assertEqual(len(today), 1)
            for second in range(DAY + 1, DAY + 6):
                self.step(second)
            self.assertEqual(len([call for call in rebuilt.call_args_list if len(call.args) == 2]), 2)

    def test_a_share_of_the_budget_shrinks_with_the_losses_and_not_with_profits(self):
        self.add("s", BIG, budget="50", cap="1000", stake_share="0.2", positions=1)
        self.step(1), self.step(2)
        self.assertEqual(self.of("s")["quantity"], "20")
        self.engine.cashout("s", quantity="20", snapshot=book(3, bid="0.25", ask="0.5"), now_ms=3000, request="loss")
        self.step(4), self.step(5)
        self.assertEqual(self.of("s")["quantity"], "18")  # (50 - 5) * 0.2 = 9
        self.engine.cashout("s", quantity="18", snapshot=book(6, bid="0.9", ask="0.95"), now_ms=6000, request="gain")
        self.assertGreater(F(self.of("s")["realized_net"]), 0)
        self.step(7), self.step(8)
        self.assertEqual(self.of("s")["quantity"], "20")

    def test_no_purchase_below_the_minimum_price(self):
        self.add("s", budget="50", min_price="0.3", max_price="0.6")
        self.step(1)
        self.assertEqual(self.step(2, bid="0.1", ask="0.29")["s"], ["MIN_PRICE"])
        self.add("edge", min_price="0.5")
        self.step(3)
        self.assertEqual(self.step(4)["edge"], ["BUY_FILLED"])

    def test_a_daily_loss_stops_entries_until_midnight_utc_and_nothing_else(self):
        always = recipe(branch(cond("GT", 0), quantity=10))
        self.add("s", always, budget="50", cap="1000", max_daily_loss="2", stop_loss="0.5")
        self.add("other", recipe(branch(cond("GT", 0), quantity=1)), budget="10", cap="1000")
        self.step(1), self.step(2)
        self.assertIn("STOP_LOSS", self.step(3, bid="0.2", ask="0.9")["s"])  # sold at a loss above 2
        self.assertLess(F(self.of("s")["realized_net"]), -2)
        self.step(4)
        got = self.step(5)
        self.assertEqual((got["s"][0], got["other"][0]), ("DAILY_LOSS", "BUY_FILLED"))
        self.step(DAY - 1)
        self.assertEqual(self.step(DAY)["s"][0], "BUY_FILLED")  # decided one second before midnight
        self.assertIn("STOP_LOSS", self.step(DAY + 1, bid="0.2", ask="0.9")["s"])
        self.step(DAY + 2)
        self.assertEqual(self.step(DAY + 3)["s"][0], "DAILY_LOSS")  # the loss of the new day alone
        self.engine = self.reopen()
        self.engine.arm()
        self.step(DAY + 4)
        self.assertEqual(self.step(DAY + 5)["s"][0], "DAILY_LOSS")  # also after a restart

    def test_a_loss_below_the_limit_or_covered_by_a_gain_blocks_nothing(self):
        always = recipe(branch(cond("GT", 0), quantity=10))
        self.add("s", always, budget="50", cap="1000", max_daily_loss="2")
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="5", snapshot=book(3, bid="0.8", ask="0.9"), now_ms=3000, request="gain")  # +1.5
        self.engine.cashout("s", quantity="5", snapshot=book(4, bid="0.1", ask="0.9"), now_ms=4000, request="loss")  # -2
        self.step(5)
        self.assertEqual(self.step(6)["s"][0], "BUY_FILLED")

    def test_a_loss_equal_to_the_limit_blocks(self):
        self.add("s", recipe(branch(cond("GT", 0), quantity=10)), budget="50", cap="1000", max_daily_loss="2")
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="10", snapshot=book(3, bid="0.3"), now_ms=3000, request="loss")
        self.step(4)
        self.assertEqual(self.step(5)["s"][0], "DAILY_LOSS")

    def test_a_loss_that_is_the_first_fact_of_the_day_counts(self):
        self.add("s", recipe(branch(cond("GT", 0), quantity=10)), budget="50", cap="1000", positions=1, max_daily_loss="2")
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="10", snapshot=book(DAY + 1, bid="0.3"), now_ms=(DAY + 1) * 1000, request="loss")
        self.step(DAY + 2)
        self.assertEqual(self.step(DAY + 3)["s"][0], "DAILY_LOSS")

    def test_wrong_settings_are_refused(self):
        for wrong in ({"stake": "0"}, {"stake": 5}, {"stake_share": "1.1"}, {"stake_share": "0"}, {"min_price": "1.1"}, {"min_price": "0"},
                      {"max_daily_loss": "0"}, {"max_daily_loss": "-1"}, {"stake": "1", "stake_share": "0.1"},
                      {"min_price": "0.6", "max_price": "0.5"}, {"unknown": "1"}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.add("s", **wrong)
        self.assertEqual(self.engine.report()["strategies"], [])

    def test_a_copy_has_the_settings_and_nothing_else(self):
        self.engine.register_market("m", token="b", provider="p", reference={"id": 1}, now_ms=1)
        self.add("s", budget="30", stake="5", stop_loss="0.5")
        self.step(1), self.step(2)
        self.engine.duplicate("same", source="s", now_ms=3000)
        self.engine.duplicate("moved", source="s", market="m", now_ms=3000)
        source, same, moved = self.of("s"), self.of("same"), self.of("moved")
        self.assertEqual((source["quantity"], same["quantity"], same["basis"], same["state"]), ("2", "0", "0", "STOPPED"))
        self.assertEqual(same["settings"], source["settings"])
        self.assertEqual((moved["token"], moved["market"], moved["settings"]["stake"]), ("b", "m", "5"))
        self.assertEqual(self.engine.events()[-1]["source"], "s")
        for name, kw, code in (("same", {}, "ENGINE_STRATEGY_EXISTS"), ("x", {"market": "none"}, "ENGINE_MARKET"),
                               ("x", {}, "ENGINE_BUDGET_UNFUNDED")):
            with self.subTest(name=name, **kw), self.assertRaisesRegex(EngineError, f"^{code}$"):
                self.engine.duplicate(name, source="s", now_ms=4000, **kw)

    def test_a_removed_strategy_can_be_copied_and_a_name_the_rules_refuse_cannot_be_the_market(self):
        self.add("s", start=False)
        self.engine.change("s", "remove", now_ms=2)
        self.engine.duplicate("copy", source="s", now_ms=3)
        self.assertEqual(self.of("copy")["state"], "STOPPED")
        self.engine.register_market("bad", token="b", provider="p", reference={"id": 1}, now_ms=1)
        with patch.object(self.engine, "_ruled", return_value=False), self.assertRaisesRegex(EngineError, "^ENGINE_MARKET_NAME$"):
            self.engine.duplicate("x", source="copy", market="bad", now_ms=4)

    def test_groups_size_limit_and_copy_like_a_strategy(self):
        for market, token in (("a", "ta"), ("b", "tb")):
            self.engine.register_market(market, token=token, provider="p", reference={"id": market}, now_ms=1)
        rules = {"version": 1, "branches": [branch(cond("GT", 0), quantity=1000)]}
        self.engine.create_group("g", recipe=rules, budget="40", market_budget="20", max_markets=2, max_quantity="1000",
                                 max_positions=10, stake="5", max_daily_loss="2", now_ms=1)
        for market in ("a", "b"):
            self.engine.add_group_market("g", market=market, now_ms=1)
        self.engine.change_group("g", "start", now_ms=1)

        def step(second, token, **kw):
            return self.engine.step(book(second, token=token, **kw), now_ms=second * 1000)["results"][0]["outcome"][0]
        for token in ("ta", "tb"):
            step(1, token)
            self.assertEqual(step(2, token), "BUY_FILLED")
        self.assertEqual(self.of("g.a")["quantity"], "10")
        self.engine.cashout("g.a", quantity="10", snapshot=book(3, token="ta", bid="0.2"), now_ms=3000, request="r")
        self.assertEqual(step(4, "tb"), "DAILY_LOSS")  # the group lost it, on another market
        self.engine.duplicate("alone", source="g.a", now_ms=5000)
        self.assertIsNone(self.of("alone")["group"])
        self.assertEqual(self.of("alone")["budget"], "20")
        self.engine.change("alone", "remove", now_ms=5000)
        self.engine.duplicate_group("h", source="g", now_ms=6000)
        groups = {row["group"]: row for row in self.engine.report()["groups"]}
        self.assertEqual((groups["h"]["settings"], groups["h"]["state"], groups["h"]["strategies"], groups["h"]["selection"]),
                         (groups["g"]["settings"], "STOPPED", [], None))
        with self.assertRaisesRegex(EngineError, "^ENGINE_GROUP_EXISTS$"):
            self.engine.duplicate_group("h", source="g", now_ms=7000)

    def test_a_hedge_is_not_copied_and_its_loss_counts_for_the_day(self):
        for market, token in (("y", "ya"), ("n", "na")):
            self.engine.register_market(market, token=token, provider="p", reference={"id": 1}, now_ms=1)
        self.engine.create("p", token="ya", recipe=recipe(branch(cond("GT", 0), quantity=10), market="y"), budget="50", max_quantity="1000",
                           max_positions=10, max_daily_loss="2", now_ms=1)
        self.engine.create_hedge("h", parent="p", token="na", loss="0.2", ratio="1", budget="20", now_ms=1)
        with self.assertRaisesRegex(EngineError, "^ENGINE_HEDGE$"):
            self.engine.duplicate("x", source="h", now_ms=1)
        for name in ("p", "h"):
            self.engine.change(name, "start", now_ms=1)

        def step(second, token, **kw):
            return self.engine.step(book(second, token=token, **kw), now_ms=second * 1000)["results"][0]["outcome"]
        step(1, "ya"), step(2, "ya")
        step(3, "ya", bid="0.3")  # the loss that activates the hedge
        self.assertEqual(step(4, "na"), ["HEDGE_FILLED"])
        self.engine.cashout("h", quantity=self.of("h")["quantity"], snapshot=book(5, token="na", bid="0.2"), now_ms=5000, request="r")
        self.assertEqual(self.of("p")["realized_net"], "0")
        self.assertEqual(step(6, "ya", bid="0.3")[0], "DAILY_LOSS")


for _name in [name for name in dir(EngineTests) if name.startswith("test_")]:
    setattr(SizingTests, _name, None)
del EngineTests

if __name__ == "__main__":
    unittest.main()
