"""Exits by amount, at cost, after a gain and in parts; entries that end after gains in a row. Offline and synthetic."""
from fractions import Fraction as F
import unittest

from simmer_master import strategy_paper as module
from simmer_master.strategy_paper import EngineError
from test_strategy_paper import EngineTests, book, branch, cond, recipe

ONCE = recipe(branch({"op": "ONCE", "condition": cond("GT", 0)}, quantity=10))
ALWAYS = recipe(branch(cond("GT", 0), quantity=10))
HALVES = [{"gain": "0.2", "share": "0.5"}, {"gain": "0.4", "share": "0.5"}]


class ExitTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here. Ten shares are bought at 0.5: they cost 5."""

    def held(self, rules=ONCE, **kw):
        self.add("s", rules, budget="50", cap="1000", **kw)
        self.step(1, bid="0.49"), self.step(2, bid="0.49")
        self.assertEqual(self.of("s")["quantity"], "10")

    def at(self, *prices, first=3):
        """What a protection did on each book, or else the first outcome."""
        got = [self.step(n, bid=price, ask="0.95")["s"] for n, price in enumerate(prices, first)]
        return [next((reason for reason in row if reason in module._EXITS), row[0]) for row in got]

    def left(self):
        row = self.of("s")
        return row["quantity"], F(row["realized_net"])

    def restart(self):
        self.engine = self.reopen()
        self.engine.arm()

    def test_a_loss_of_an_amount(self):
        self.held(stop_loss_amount="1")
        self.assertEqual(self.at("0.41", "0.4"), ["NO_ACTION", "STOP_LOSS"])
        self.assertEqual(self.left(), ("0", F(-1)))

    def test_a_gain_of_an_amount(self):
        self.held(take_profit_amount="1")
        self.assertEqual(self.at("0.59", "0.6"), ["NO_ACTION", "TAKE_PROFIT"])
        self.assertEqual(self.left(), ("0", F(1)))

    def test_of_an_amount_and_a_share_the_first_reached_sells(self):
        for kw, price, want in (({"stop_loss": "0.5", "stop_loss_amount": "1"}, "0.4", "STOP_LOSS"),
                                ({"stop_loss": "0.1", "stop_loss_amount": "4"}, "0.45", "STOP_LOSS"),
                                ({"take_profit": "0.5", "take_profit_amount": "1"}, "0.6", "TAKE_PROFIT"),
                                ({"take_profit": "0.1", "take_profit_amount": "4"}, "0.55", "TAKE_PROFIT")):
            with self.subTest(kw):
                self.setUp()
                self.held(**kw)
                self.assertEqual(self.at(price), [want])

    def test_the_cost_is_defended_only_after_the_gain(self):
        self.held(break_even_from="0.2")
        self.assertEqual(self.at("0.4", "0.59", "0.5"), ["NO_ACTION"] * 3)  # 18 per cent is not 20
        self.assertEqual(self.at("0.6", "0.51", first=6), ["NO_ACTION"] * 2)
        self.restart()
        self.assertEqual(self.at("0.5", first=8), ["BREAK_EVEN"])
        self.assertEqual(self.left(), ("0", F(0)))

    def test_a_trailing_exit_waits_for_its_gain(self):
        self.held(trailing_profit="0.1", trailing_profit_from="0.2")
        self.assertEqual(self.at("0.59", "0.4"), ["NO_ACTION"] * 2)  # a trailing stop would have sold
        self.assertEqual(self.at("0.6", "0.8", "0.73", first=5), ["NO_ACTION"] * 3)
        self.restart()
        self.assertEqual(self.at("0.72", first=8), ["TRAILING_PROFIT"])
        self.assertEqual(self.left(), ("0", F("2.2")))

    def test_the_gain_is_reached_exactly(self):
        self.held(trailing_profit="0.1", trailing_profit_from="0.2")
        self.assertEqual(self.at("0.6", "0.54"), ["NO_ACTION", "TRAILING_PROFIT"])

    def test_the_next_position_must_gain_again(self):
        self.held(rules=ALWAYS, break_even_from="0.2", positions=1)
        self.assertEqual(self.at("0.6", "0.5")[1], "BREAK_EVEN")
        self.step(5), self.step(6)
        self.assertEqual(self.of("s")["quantity"], "10")
        self.assertNotIn("BREAK_EVEN", self.at("0.4", first=7))

    RISE = {"break_even_from": "0.2"}, {"trailing_profit": "0.1", "trailing_profit_from": "0.2"}

    def test_a_lower_purchase_is_not_a_gain(self):
        """#290 R1: ten shares at 0.5 and ten at 0.3 cost 8; the best exit seen before, 0.49 a share, is not 20 per cent of anything."""
        for kw in self.RISE:
            with self.subTest(kw):
                self.setUp()
                self.add("s", ALWAYS, budget="50", cap="20", **kw)
                self.step(1, bid="0.49"), self.step(2, bid="0.49")
                self.assertNotIn(next(iter(module._EXITS & set(self.step(3, bid="0.29", ask="0.3")["s"])), None), module._EXITS)
                self.assertEqual(self.left(), ("20", F(0)))
                self.restart()
                self.assertFalse(module._EXITS & set(self.at("0.29", "0.39", "0.3", first=4)))
                self.assertEqual(self.left(), ("20", F(0)))
                self.assertIn(self.at("0.6", "0.4", first=7)[1], ("BREAK_EVEN", "TRAILING_PROFIT"))  # now it did gain, on what it cost then

    def test_a_higher_purchase_after_the_gain_asks_for_more(self):
        """Ten at 0.5, worth 0.6, then ten at 0.8: 13 for twenty shares, which were never worth 15.6."""
        again = branch({"op": "ONCE", "condition": cond("EQ", 800000)}, quantity=10, name="again")
        for kw in self.RISE:
            with self.subTest(kw):
                self.setUp()
                self.held(rules=recipe(branch({"op": "ONCE", "condition": cond("LTE", 500000)}, quantity=10), again), positions=2, **kw)
                self.step(3, bid="0.6", ask="0.7"), self.step(4, bid="0.6", ask="0.8"), self.step(5, bid="0.6", ask="0.8")
                self.assertEqual(self.left(), ("20", F(0)))
                self.restart()
                self.assertFalse(module._EXITS & set(self.at("0.5", "0.75", "0.6", first=6)))
                self.assertIn(self.at("0.78", "0.65", first=9)[1], ("BREAK_EVEN", "TRAILING_PROFIT"))

    def test_a_lower_purchase_does_not_give_back_a_gain_that_a_higher_one_took_away(self):
        """#290 R2: one share gains 20 per cent, ten more cost 0.61, and twenty at 0.3 lower the average again."""
        def buy(price, quantity):
            return branch({"op": "ONCE", "condition": cond("EQ", price)}, quantity=quantity, name=f"b{quantity}")
        for kw in self.RISE:
            with self.subTest(kw):
                self.setUp()
                self.add("s", recipe(buy(500000, 1), buy(610000, 10), buy(300000, 20)), budget="50", cap="1000", positions=9, **kw)
                for n, (bid, ask) in enumerate((("0.49", "0.5"), ("0.49", "0.5"), ("0.6", "0.61"), ("0.6", "0.61"), ("0.58", "0.95"), ("0.29", "0.3"), ("0.29", "0.3")), 1):
                    self.assertFalse(module._EXITS & set(self.step(n, bid=bid, ask=ask)["s"]), n)
                self.assertEqual(self.left(), ("31", F(0)))
                self.restart()
                self.assertFalse(module._EXITS & set(self.at("0.29", "0.45", "0.4", first=8)))
                self.assertTrue(module._EXITS & set(self.at("0.5", "0.4", first=11)))  # 12.6 for 31 shares: now it did gain

    def test_a_higher_purchase_takes_the_gain_away_also_while_the_book_is_thin(self):
        """#291 R1: the same purchases, but until the last book the BID covers 5 of the shares."""
        def buy(price, quantity):
            return branch({"op": "ONCE", "condition": cond("EQ", price)}, quantity=quantity, name=f"b{quantity}")
        for kw in self.RISE:
            with self.subTest(kw):
                self.setUp()
                self.add("s", recipe(buy(500000, 1), buy(610000, 10), buy(300000, 20)), budget="50", cap="1000", positions=9, **kw)
                got = [self.step(n, ask=ask, bids=((bid, "100" if n in (1, 2, 3, 7) else "5"),))["s"] for n, (bid, ask) in enumerate((
                    ("0.49", "0.5"), ("0.49", "0.5"), ("0.6", "0.61"), ("0.6", "0.61"), ("0.58", "0.95"), ("0.29", "0.3"), ("0.29", "0.3")), 1)]
                self.assertEqual([row[0] for row in got[4:6]], ["EXIT_DEPTH_INSUFFICIENT"] * 2)
                self.assertFalse(module._EXITS & set(got[6]))
                self.assertEqual(self.left(), ("31", F(0)))

    def test_a_higher_purchase_that_the_best_exit_still_covers_keeps_the_gain(self):
        """One share at 0.5 and one at 0.81; the best exit, 0.8 a share, is still 22 per cent over their cost."""
        def buy(price, name):
            return branch({"op": "ONCE", "condition": cond("EQ", price)}, quantity=1, name=name)
        for kw in self.RISE:
            with self.subTest(kw):
                self.setUp()
                self.add("s", recipe(buy(500000, "a"), buy(810000, "b")), budget="50", cap="1000", positions=9, **kw)
                for n, (bid, ask) in enumerate((("0.49", "0.5"), ("0.49", "0.5"), ("0.8", "0.81"), ("0.75", "0.81")), 1):
                    self.step(n, bid=bid, ask=ask)
                self.assertEqual(self.of("s")["quantity"], "2")
                self.assertIn(self.at("0.6", first=5)[0], ("BREAK_EVEN", "TRAILING_PROFIT"))

    def test_a_position_that_closes_leaves_the_gain_of_another_strategy(self):
        self.held(break_even_from="0.2")
        self.add("t", ONCE, budget="50", cap="1000", start=False)
        self.engine.change("t", "start", now_ms=2500)
        self.step(3, bid="0.6", ask="0.61"), self.step(4, bid="0.6", ask="0.61")
        self.assertEqual(self.of("t")["quantity"], "10")
        self.engine.cashout("t", quantity="10", snapshot=book(5, bid="0.6", ask="0.95"), now_ms=5000, request="t")
        self.assertEqual(self.at("0.5", first=6), ["BREAK_EVEN"])

    def test_a_part_needs_its_gain_now_and_not_before(self):
        """The best exit was seen under another protection; the parts came later."""
        rule = recipe(branch({"op": "ONCE", "condition": cond("EQ", 500000)}, quantity=10))
        self.held(rules=rule, trailing_stop="0.9")
        self.step(3, bid="0.7", ask="0.95")
        self.engine.change("s", "stop", now_ms=4000)
        self.engine.edit("s", recipe=rule, budget="50", max_quantity="1000", max_positions=1, partial_exits=HALVES, now_ms=4000)
        self.engine.change("s", "start", now_ms=4000)
        self.assertEqual(self.at("0.55", "0.6", first=5), ["NO_ACTION", "PARTIAL_PROFIT"])

    def test_the_gain_of_a_closed_position_is_not_of_the_next(self):
        """The first one gains and is sold; the second buys at 0.5 and at 0.3, and never gains."""
        for kw in self.RISE:
            with self.subTest(kw):
                self.setUp()
                self.add("s", ALWAYS, budget="50", cap="10", **kw)
                self.step(1, bid="0.49"), self.step(2, bid="0.49")
                self.assertIn(self.at("0.6", "0.5")[1], ("BREAK_EVEN", "TRAILING_PROFIT"))
                self.engine.change("s", "stop", now_ms=5000)
                self.engine.edit("s", recipe=ALWAYS, budget="50", max_quantity="20", max_positions=10, now_ms=5000, **kw)
                self.engine.change("s", "start", now_ms=5000)
                self.step(6, bid="0.49"), self.step(7, bid="0.49"), self.step(8, bid="0.29", ask="0.3")
                self.assertFalse(module._EXITS & set(self.at("0.29", first=9)))
                self.assertEqual(self.of("s")["quantity"], "20")

    def test_parts_are_sold_once_each_also_after_a_restart(self):
        self.held(partial_exits=HALVES)
        self.assertEqual(self.at("0.59", "0.6", "0.6"), ["NO_ACTION", "PARTIAL_PROFIT", "NO_ACTION"])
        self.assertEqual(self.left(), ("5", F("0.5")))
        self.restart()
        self.assertEqual(self.at("0.6", "0.7", "0.9", first=6), ["NO_ACTION", "PARTIAL_PROFIT", "NO_ACTION"])
        self.assertEqual(self.left(), ("3", F("0.9")))  # half of five is two whole shares
        sold = [row["gain"] for row in self.engine.events(after=0, limit=100) if row["kind"] == "PARTIAL_PROFIT"]
        self.assertEqual(sold, ["0.2", "0.4"])

    def test_a_jump_sells_one_part_per_book_and_a_protection_the_rest(self):
        self.held(partial_exits=HALVES, stop_loss="0.5", take_profit="0.8")
        self.assertEqual(self.at("0.7", "0.7", "0.7", "0.9"), ["PARTIAL_PROFIT", "PARTIAL_PROFIT", "NO_ACTION", "TAKE_PROFIT"])
        self.assertEqual(self.left()[0], "0")

    def test_the_next_position_sells_its_parts_again(self):
        self.held(rules=ALWAYS, partial_exits=HALVES[:1], take_profit="0.5", positions=1)
        self.assertEqual(self.at("0.6", "0.75"), ["PARTIAL_PROFIT", "TAKE_PROFIT"])
        self.step(5), self.step(6)
        self.assertEqual(self.of("s")["quantity"], "10")
        self.assertEqual(self.at("0.6", first=7), ["PARTIAL_PROFIT"])

    def test_parts_changed_while_a_position_is_open_never_sell_below_a_gain_already_taken(self):
        self.held(partial_exits=HALVES)
        self.at("0.7", "0.7")
        self.engine.change("s", "stop", now_ms=5000)
        self.engine.edit("s", recipe=ONCE, budget="50", max_quantity="1000", max_positions=1, now_ms=5000, partial_exits=[
            {"gain": "0.1", "share": "0.5"}, {"gain": "0.4", "share": "0.4"}, {"gain": "0.6", "share": "0.4"}])
        self.engine.change("s", "start", now_ms=5000)
        self.assertNotIn("PARTIAL_PROFIT", self.step(6, bid="0.7", ask="0.95")["s"])
        self.assertIn("PARTIAL_PROFIT", self.step(7, bid="0.8", ask="0.95")["s"])

    def test_a_part_below_one_share_is_told_and_does_not_hold_the_larger_ones(self):
        self.held(partial_exits=[{"gain": "0.2", "share": "0.05"}, {"gain": "0.4", "share": "0.5"}])
        self.assertEqual(self.at("0.6", "0.7", "0.7"), ["PARTIAL_TOO_SMALL", "PARTIAL_PROFIT", "NO_ACTION"])
        self.assertEqual(self.left()[0], "5")

    def test_no_purchase_is_decided_on_the_book_of_a_part(self):
        self.held(rules=ALWAYS, partial_exits=HALVES[:1], positions=5)
        self.engine.change("s", "suspend", now_ms=2000)  # forgets the purchase decided meanwhile
        self.engine.change("s", "start", now_ms=2000)
        self.assertEqual(self.step(3, bid="0.6", ask="0.95")["s"], ["PARTIAL_PROFIT"])

    def test_a_thin_book_sells_nothing(self):
        for kw in ({"stop_loss_amount": "1"}, {"partial_exits": HALVES}, {"take_profit_amount": "1"}):
            with self.subTest(kw):
                self.setUp()
                self.held(**kw)
                for price in ("0.3", "0.7"):
                    self.assertEqual(self.step(3 if price == "0.3" else 4, bid=price, ask="0.95", depth="9")["s"][0], "EXIT_DEPTH_INSUFFICIENT")
                self.assertEqual(self.of("s")["quantity"], "10")

    def test_the_fees_of_both_sides_count(self):
        """Rate 0.02 on price * (1 - price): ten shares cost 5.05, and give back 5.952 at 0.6 and 3.952 at 0.4."""
        for kw, prices, want in (({"take_profit_amount": "0.9"}, ("0.59", "0.599", "0.6"), "TAKE_PROFIT"), ({"stop_loss_amount": "1.05"}, ("0.41", "0.404"), "STOP_LOSS"),
                                 ({"break_even_from": "0.1"}, ("0.6", "0.51", "0.505"), "BREAK_EVEN")):
            with self.subTest(kw):
                self.setUp()
                self.root = self.root / "fees"
                self.root.mkdir(0o700)
                self.engine = self.reopen(fee="0.02")
                self.engine.arm()
                self.held(**kw)
                self.assertEqual(self.at(*prices), ["NO_ACTION"] * (len(prices) - 1) + [want])

    def test_they_work_while_suspended(self):
        for kw, prices, want in (({"stop_loss_amount": "1"}, ["0.4"], "STOP_LOSS"), ({"take_profit_amount": "1"}, ["0.6"], "TAKE_PROFIT"),
                                 ({"break_even_from": "0.1"}, ["0.6", "0.5"], "BREAK_EVEN"), ({"partial_exits": HALVES}, ["0.6"], "PARTIAL_PROFIT"),
                                 ({"trailing_profit": "0.1", "trailing_profit_from": "0.2"}, ["0.6", "0.5"], "TRAILING_PROFIT")):
            with self.subTest(kw):
                self.setUp()
                self.held(**kw)
                self.engine.change("s", "suspend", now_ms=2000)
                self.assertEqual(self.at(*prices)[-1], want)
                self.assertIn(want, [row["kind"] for row in self.engine.events(after=0, limit=100, notices=True)])

    def test_the_stops_come_before_the_profits(self):
        self.held(break_even_from="0.1", trailing_stop="0.1", trailing_profit="0.1", trailing_profit_from="0.2", max_hold_minutes=1)
        self.assertEqual(self.at("0.6"), ["NO_ACTION"])
        self.assertEqual(self.step(90, bid="0.5", ask="0.95")["s"][0], "TRAILING_STOP")

    def test_the_order_of_the_exits_on_one_book(self):
        """The first name wins; all of them are true on the last book."""
        rise = {"break_even_from": "0.1", "trailing_profit": "0.1", "trailing_profit_from": "0.2"}
        for kw, prices, want in (({"stop_loss": "0.2", "trailing_stop": "0.1"}, ["0.4"], "STOP_LOSS"), (rise, ["0.6", "0.5"], "BREAK_EVEN")):
            with self.subTest(want):
                self.setUp()
                self.held(**kw)
                self.assertEqual(self.at(*prices)[-1], want)
        self.setUp()
        self.held(max_hold_minutes=1, partial_exits=HALVES)
        self.assertEqual(self.step(90, bid="0.6", ask="0.95")["s"][0], "MAX_HOLD")
        self.assertEqual(self.left()[0], "0")

    def test_after_a_part_a_rule_may_still_decide_a_sale(self):
        sell = branch({"op": "ONCE", "condition": cond("GTE", 900000)}, action="sell", quantity=3, name="out")
        self.held(rules=recipe(branch({"op": "ONCE", "condition": cond("LTE", 500000)}, quantity=10), sell), partial_exits=HALVES)
        self.assertEqual(self.step(3, bid="0.6", ask="0.95")["s"], ["PARTIAL_PROFIT", "DECIDED"])
        self.step(4, bid="0.6", ask="0.95")
        self.assertEqual(self.left()[0], "2")

    def round(self, second, bid):
        self.step(second)
        got = self.step(second + 1)["s"][0]
        if got == "BUY_FILLED":
            self.engine.cashout("s", quantity="10", snapshot=book(second + 2, bid=bid, ask="0.95"), now_ms=(second + 2) * 1000, request=f"r{second}")
        return got

    def test_gains_in_a_row_end_the_entries_until_an_operator_starts_again(self):
        self.add("s", ALWAYS, budget="50", cap="1000", max_wins=2, max_losses=2)
        # A loss, or a position closed at its cost, begins the count again.
        self.assertEqual([self.round(n * 100 + 1, bid) for n, bid in enumerate(("0.6", "0.4", "0.6", "0.5", "0.6", "0.6", "0.6"))],
                         ["BUY_FILLED"] * 6 + ["WINS_IN_A_ROW"])
        self.restart()
        self.assertEqual(self.round(801, "0.6"), "WINS_IN_A_ROW")
        self.engine.change("s", "stop", now_ms=850000)
        self.engine.change("s", "start", now_ms=850000)
        self.assertEqual(self.round(901, "0.6"), "BUY_FILLED")

    def test_settings_that_cannot_work_are_refused(self):
        part = {"gain": "0.2", "share": "0.5"}
        bad = [{"stop_loss_amount": "0"}, {"take_profit_amount": "0"}, {"break_even_from": "0"}, {"max_wins": 0}, {"max_wins": True},
               {"trailing_profit": "0.1"}, {"trailing_profit_from": "0.2"}, {"trailing_profit": "0.1", "trailing_profit_from": "0.1"},
               {"trailing_profit": "1", "trailing_profit_from": "9"}, {"max_wins": 1001}, {"budget": "5", "stop_loss_amount": "5"}]
        parts = [[], {}, "x", [part] * 2, [part | {"gain": "0"}], [part | {"share": "1"}], [part | {"share": "0"}], [part | {"x": 1}], [{"gain": "0.2"}], ["x"],
                 [part | {"gain": "0.3"}, part], [part | {"gain": f"0.{n}"} for n in range(1, 7)]]
        for kw in bad:
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                self.add("s", **kw)
        for value in parts:
            with self.subTest(value), self.assertRaisesRegex(EngineError, "^ENGINE_PARTS$"):
                self.add("s", partial_exits=value)
        with self.assertRaisesRegex(EngineError, "^ENGINE_PARTS$"):  # it would never be reached
            self.add("s", partial_exits=[part], take_profit="0.2")
        self.assertEqual(self.engine.report()["strategies"], [])
        self.add("s", trailing_profit="0.2", trailing_profit_from="0.25", partial_exits=[part], take_profit="0.21", max_wins=1000, budget="5", stop_loss_amount="4.99")

    def test_the_settings_are_reported_and_copied(self):
        wanted = {"stop_loss_amount": "1", "take_profit_amount": "2", "break_even_from": "0.1", "trailing_profit": "0.1", "trailing_profit_from": "0.2",
                  "partial_exits": HALVES, "max_wins": 3}
        self.add("s", start=False, **wanted)
        self.engine.duplicate("t", source="s", now_ms=1)
        for name in "st":
            self.assertEqual({key: self.of(name)["settings"][key] for key in wanted}, wanted)

    def test_a_group_gives_them_to_every_market(self):
        for market in "ab":
            self.engine.register_market(market, token="t" + market, provider="kalshi", reference={"m": market}, now_ms=1)
        self.engine.create_group("g", recipe={"version": 1, "branches": ONCE["branches"]}, budget="20", market_budget="10", max_markets=2,
                                 max_quantity="100", max_positions=1, partial_exits=HALVES, now_ms=1)
        names = {market: self.engine.add_group_market("g", market=market, now_ms=1) for market in "ab"}
        self.engine.change_group("g", "start", now_ms=1)
        for n, bid in ((1, "0.4"), (2, "0.4"), (3, "0.6")):
            for market in "ab":
                self.engine.step(book(n, bid=bid if market == "a" else "0.4", ask="0.5" if n < 3 else "0.95", token="t" + market), now_ms=n * 1000)
        self.assertEqual([self.of(names[market])["quantity"] for market in "ab"], ["5", "10"])

    def test_every_protection_has_its_order(self):
        self.assertEqual(module._EXITS, set(module._ORDERED))
        self.assertTrue(module._EXITS <= set(module._NOTICES))


for _name in [name for name in dir(EngineTests) if name.startswith("test_")]:
    setattr(ExitTests, _name, None)

if __name__ == "__main__":
    unittest.main()
