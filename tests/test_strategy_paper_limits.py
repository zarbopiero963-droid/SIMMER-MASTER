"""Daily target, losses in a row, longest holding and hours of entry. Offline and synthetic."""
from datetime import datetime, timezone
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from simmer_master import strategy_paper as module
from simmer_master.strategy_paper import EngineError, _closed
from simmer_master.strategy_paper_mcp import ACTIONS
from simmer_master.strategy_paper_service import operate
from test_strategy_paper import CHEAP, TOKEN, EngineTests, book, branch, cond, recipe

ALWAYS = recipe(branch(cond("GT", 0), quantity=10))
ONCE = recipe(branch({"op": "ONCE", "condition": cond("GT", 0)}))
DAY = 86400


def at(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


class LimitTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here."""

    def round(self, second, bid, name="s"):
        """Buy ten at 0.5 and sell them all at `bid`; the answer of the purchase. Far apart: no decision is left over."""
        self.step(second)
        got = self.step(second + 1)[name][0]
        if got == "BUY_FILLED":
            self.engine.cashout(name, quantity="10", snapshot=book(second + 2, bid=bid, ask="0.95"), now_ms=(second + 2) * 1000,
                                request=f"r{second}")
        return got

    def restart(self):
        self.engine = self.reopen()
        self.engine.arm()

    def start(self, second, name="s"):
        self.engine.change(name, "stop", now_ms=second * 1000)
        self.engine.change(name, "start", now_ms=second * 1000)

    def test_a_profit_that_reaches_the_target_ends_the_entries_of_the_day(self):
        self.add("s", ALWAYS, budget="50", cap="1000", daily_target="3")
        self.assertEqual(self.round(1, "0.7"), "BUY_FILLED")  # +2: not yet
        self.assertEqual(self.round(101, "0.6"), "BUY_FILLED")  # +1: exactly the target
        self.assertEqual(self.round(201, "0.9"), "DAILY_TARGET")
        self.restart()
        self.assertEqual(self.round(301, "0.9"), "DAILY_TARGET")
        self.assertEqual(self.round(DAY, "0.9"), "BUY_FILLED")

    def test_losses_in_a_row_stop_entries_until_an_operator_starts_again(self):
        self.add("s", ALWAYS, budget="50", cap="1000", max_losses=2)
        self.assertEqual([self.round(1, "0.4"), self.round(101, "0.4"), self.round(201, "0.4")],
                         ["BUY_FILLED", "BUY_FILLED", "LOSSES_IN_A_ROW"])
        self.restart()
        self.assertEqual(self.round(301, "0.4"), "LOSSES_IN_A_ROW")
        self.assertEqual(self.round(DAY + 1, "0.4"), "LOSSES_IN_A_ROW")  # midnight changes nothing
        self.start(DAY + 105)
        self.assertEqual([self.round(DAY + n, "0.4") for n in (106, 206, 306)], ["BUY_FILLED", "BUY_FILLED", "LOSSES_IN_A_ROW"])

    def test_a_position_closed_without_a_loss_begins_the_count_again(self):
        for bid in ("0.5", "0.6"):
            with self.subTest(bid):
                self.setUp()
                self.add("s", ALWAYS, budget="50", cap="1000", max_losses=2)
                got = [self.round(second, price) for second, price in ((1, "0.4"), (101, bid), (201, "0.4"), (301, "0.4"), (401, "0.4"))]
                self.assertEqual(got, ["BUY_FILLED"] * 4 + ["LOSSES_IN_A_ROW"])

    def test_a_position_counts_whole_and_only_when_it_is_closed(self):
        self.add("s", ALWAYS, budget="50", cap="1000", max_losses=1)
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="5", snapshot=book(3, bid="0.1", ask="0.95"), now_ms=3000, request="a")  # -2
        self.step(4)
        self.assertEqual(self.step(5)["s"][0], "BUY_FILLED")  # still open: nothing is lost yet
        self.engine.cashout("s", quantity="15", snapshot=book(6, bid="0.7", ask="0.95"), now_ms=6000, request="b")  # +3
        self.assertEqual(self.round(107, "0.7"), "BUY_FILLED")

    def test_another_strategy_has_its_own_count(self):
        self.add("s", ALWAYS, budget="50", cap="1000", max_losses=1)
        self.add("t", ALWAYS, budget="40", cap="1000", max_losses=1)
        self.engine.change("t", "suspend", now_ms=1)
        self.assertEqual(self.round(1, "0.4"), "BUY_FILLED")
        self.engine.change("t", "start", now_ms=4000)
        self.assertEqual(self.round(101, "0.4", "t"), "BUY_FILLED")
        self.assertEqual(self.round(201, "0.4"), "LOSSES_IN_A_ROW")  # the start of t was not a start of s

    def group(self, name="g", markets="abc", **settings):
        """{market: strategy} of a running group, that without other settings stops after two losses in a row."""
        for market in markets:
            self.engine.register_market(market, token="t" + market, provider="kalshi", reference={"m": market}, now_ms=1)
        self.engine.create_group(name, recipe={"version": 1, "branches": ALWAYS["branches"]}, budget="45", market_budget="20", max_markets=4,
                                 max_quantity="1000", max_positions=1, now_ms=1, **(settings or {"max_losses": 2}))
        names = {market: self.engine.add_group_market(name, market=market, now_ms=1) for market in markets}
        self.engine.change_group(name, "start", now_ms=1)
        return names

    def on(self, second, market, **kw):
        out = self.engine.step(book(second, token="t" + market, **kw), now_ms=second * 1000)
        return [row["outcome"][0] for row in out["results"]]

    def sell(self, second, strategy, market, bid="0.4"):
        self.engine.cashout(strategy, quantity="10", snapshot=book(second, token="t" + market, bid=bid, ask="0.95"), now_ms=second * 1000,
                            request=f"q{second}")

    def test_a_group_has_one_count_also_for_finished_markets(self):
        names = self.group(markets="abcd")
        self.on(1, "a"), self.on(2, "a")
        self.engine.settle("ta", outcome="RESOLVED", payout="0", evidence_id="result-0001-abcdef", now_ms=3000)  # one loss
        self.engine.settle("td", outcome="RESOLVED", payout="0", evidence_id="result-0002-abcdef", now_ms=3000)  # never bought: nothing
        self.on(4, "b")
        self.assertEqual(self.on(5, "b"), ["BUY_FILLED"])
        self.sell(6, names["b"], "b")
        self.engine.change(names["c"], "stop", now_ms=6000), self.engine.change(names["c"], "start", now_ms=6000)
        self.group("other", "e")
        self.on(7, "c")
        self.assertEqual(self.on(8, "c"), ["LOSSES_IN_A_ROW"])  # only the start of this whole group counts
        self.engine.change_group("g", "stop", now_ms=9000), self.engine.change_group("g", "start", now_ms=9000)
        self.on(10, "c")
        self.assertEqual(self.on(11, "c"), ["BUY_FILLED"])

    def test_the_block_of_a_group_is_not_lifted_by_what_was_already_open(self):
        for end in ("gain", "even", "void"):
            with self.subTest(end):
                self.setUp()
                names = self.group(markets="abcd")
                for market in "abc":
                    self.on(1, market), self.on(2, market)
                self.sell(3, names["a"], "a"), self.sell(4, names["b"], "b")
                self.on(5, "d")
                self.assertEqual(self.on(6, "d"), ["LOSSES_IN_A_ROW"])
                if end == "void":
                    self.engine.settle("tc", outcome="VOID", evidence_id="result-0001-abcdef", now_ms=7000)
                else:
                    self.sell(7, names["c"], "c", bid="0.7" if end == "gain" else "0.5")
                self.restart()
                self.on(8, "d")
                self.assertEqual(self.on(9, "d"), ["LOSSES_IN_A_ROW"])
                self.engine.change_group("g", "stop", now_ms=10000), self.engine.change_group("g", "start", now_ms=10000)
                self.on(11, "d")
                self.assertEqual(self.on(12, "d"), ["BUY_FILLED"])

    def test_the_loss_of_a_hedge_is_not_one_more(self):
        self.engine.register_market("a-no", token="tn", provider="kalshi", reference={"m": "a"}, now_ms=1)
        names = self.group(markets="ab")
        self.engine.create_hedge("h", parent=names["a"], token="tn", loss="0.1", ratio="1", budget="10", now_ms=1)
        self.engine.change("h", "start", now_ms=1)
        self.on(1, "a"), self.on(2, "a"), self.on(3, "a", bid="0.4")
        self.assertEqual(self.on(4, "n"), ["HEDGE_FILLED"])
        self.sell(5, names["a"], "a")
        self.assertEqual(self.on(6, "n", bid="0.3"), ["HEDGE_CLOSED_FILLED"])
        self.on(7, "b")
        self.assertEqual(self.on(8, "b"), ["BUY_FILLED"])

    def test_cycles_are_counted_on_each_market(self):
        names = self.group(markets="ab", max_cycles=1)
        self.on(1, "a"), self.on(2, "a")
        self.sell(3, names["a"], "a")
        self.assertIn(["CYCLES"], [self.on(second, "a") for second in (4, 5)])
        self.assertEqual(self.of(names["a"])["quantity"], "0")
        self.on(6, "b")
        self.assertEqual(self.on(7, "b"), ["BUY_FILLED"])

    def test_the_stakes_of_a_group_follow_all_its_markets_without_the_hedges(self):
        self.engine.register_market("a-no", token="tn", provider="kalshi", reference={"m": "a"}, now_ms=1)
        names = self.group(markets="ab", stake="4", stake_progression={"after": "LOSS", "factor": "0.5", "max_steps": 3})
        self.engine.create_hedge("h", parent=names["a"], token="tn", loss="0.1", ratio="1", budget="10", now_ms=1)
        self.engine.change("h", "start", now_ms=1)
        self.on(1, "a"), self.on(2, "a"), self.on(3, "a", bid="0.4")
        self.assertEqual((self.of(names["a"])["basis"], self.on(4, "n")), ("4", ["HEDGE_FILLED"]))
        self.engine.cashout(names["a"], quantity="8", snapshot=book(5, token="ta", bid="0.4", ask="0.95"), now_ms=5000, request="q5")
        self.assertEqual(self.on(6, "n", bid="0.3"), ["HEDGE_CLOSED_FILLED"])  # a second loss, but of the hedge
        self.on(7, "b"), self.on(8, "b")
        self.assertEqual(self.of(names["b"])["basis"], "2")

    def test_a_position_is_sold_when_it_is_open_for_too_long(self):
        self.add("s", ALWAYS, budget="50", cap="1000", positions=2, max_hold_minutes=10)
        self.step(1), self.step(2), self.step(3)
        self.assertEqual(self.of("s")["quantity"], "20")  # the second purchase does not start the time again
        self.assertNotIn("MAX_HOLD", self.step(601)["s"])
        self.restart()
        self.engine.change("s", "suspend", now_ms=601000)  # a protection: also without rules
        self.assertEqual(self.step(602)["s"], ["MAX_HOLD"])
        self.assertEqual(self.of("s")["quantity"], "0")
        self.assertIn("MAX_HOLD", [row["kind"] for row in self.engine.events(notices=True)])
        self.engine.change("s", "start", now_ms=602000)
        self.step(603), self.step(604)
        self.assertEqual(self.of("s")["quantity"], "10")
        self.assertNotIn("MAX_HOLD", self.step(1203)["s"])  # the time of the new position
        self.assertIn("MAX_HOLD", self.step(1204)["s"])

    def test_no_sale_for_the_time_on_a_book_too_thin(self):
        self.add("s", ALWAYS, budget="50", cap="1000", positions=1, max_hold_minutes=1)
        self.step(1), self.step(2)
        self.assertIn("EXIT_DEPTH_INSUFFICIENT", self.step(70, depth="9")["s"])
        self.assertIn("MAX_HOLD", self.step(71)["s"])

    def test_outside_its_hours_a_rule_waits_and_is_not_spent(self):
        self.add("s", ONCE, entry_hours={"from": "18:00", "to": "20:00", "zone": "Europe/Rome"})
        day = at("2026-12-28T16:59:00")
        self.assertEqual([self.step(day + n)["s"] for n in (0, 59)], [["OUTSIDE_HOURS"]] * 2)
        self.assertEqual([self.step(day + n)["s"] for n in (60, 61)], [["DECIDED"], ["BUY_FILLED"]])

    def test_a_decision_is_not_bought_after_the_end_and_a_sale_still_is(self):
        rules = recipe(branch(cond("LTE", 500000), quantity=10), branch(cond("GTE", 800000), "sell", 10, "exit"))
        self.add("s", rules, budget="50", cap="1000", entry_hours={"from": "00:00", "to": "20:00", "zone": "UTC"})
        end = at("2026-12-28T20:00:00")
        self.assertEqual(self.step(end - 1)["s"], ["DECIDED"])
        self.assertEqual(self.step(end)["s"][0], "OUTSIDE_HOURS")
        self.assertEqual(self.of("s")["quantity"], "0")
        self.step(end + 4 * 3600), self.step(end + 4 * 3600 + 1)
        self.assertEqual(self.of("s")["quantity"], "10")
        self.step(end + DAY, bid="0.7", ask="0.9"), self.step(end + DAY + 1, bid="0.7", ask="0.9")
        self.assertEqual(self.of("s")["quantity"], "0")

    def test_a_purchase_that_is_refused_does_not_hide_the_sale_below_it(self):
        def once(price):
            return {"op": "ONCE", "condition": cond("LTE", price)}
        rules = recipe(branch(once(500000)), branch(once(400000), name="more"), branch(cond("LTE", 300000, "bid_micros"), "sell", 20, "exit"))
        self.add("s", rules, budget="50", cap="1000", entry_hours={"from": "00:00", "to": "01:00", "zone": "UTC"})
        self.step(DAY), self.step(DAY + 1)
        low = {"bid": "0.2", "ask": "0.3"}
        self.assertEqual(self.step(DAY + 3600, **low)["s"], ["OUTSIDE_HOURS", "DECIDED"])
        self.assertEqual(self.step(DAY + 3601, **low)["s"][0], "SELL_FILLED")
        self.assertEqual(self.of("s")["quantity"], "0")
        self.assertEqual(self.step(2 * DAY, **low)["s"][-1], "DECIDED")  # and the purchase was not spent
        self.assertEqual(self.step(2 * DAY + 1, **low)["s"][0], "BUY_FILLED")

    def test_during_an_incident_too_the_sale_below_a_purchase_is_seen(self):
        self.add("s", recipe(branch(cond("LTE", 500000)), branch({"op": "ONCE", "condition": cond("LTE", 300000, "bid_micros")}, "sell", 20, "exit")), budget="50")
        self.step(1), self.step(2)
        self.engine.incident([TOKEN], "TEMPORARY", code="X", now_ms=3000)
        self.assertEqual(self.step(4, bid="0.2")["s"][-2:], ["ENTRY_BLOCKED", "DECIDED"])
        self.assertEqual(self.step(5, bid="0.2")["s"][0], "SELL_FILLED")

    def test_a_crossing_outside_the_hours_is_old_when_they_begin(self):
        self.add("s", recipe(branch({"op": "CROSS_ABOVE", "field": "ask_micros", "value": 600000, "max_gap_s": 3600})),
                 entry_hours={"from": "18:00", "to": "20:00", "zone": "UTC"})
        six = at("2026-12-28T18:00:00")
        self.assertEqual([self.step(six + n, ask=ask)["s"] for n, ask in ((-3000, "0.5"), (-1800, "0.7"), (0, "0.7"), (1, "0.5"), (2, "0.7"))],
                         [["NO_ACTION"], ["OUTSIDE_HOURS"], ["NO_ACTION"], ["NO_ACTION"], ["DECIDED"]])

    def test_the_hours_follow_the_zone_the_days_and_midnight(self):
        evening = {"from": "22:00", "to": "02:00", "zone": "Europe/Rome", "days": [6]}  # 26/12/2026 is a Saturday
        summer = {"from": "18:00", "to": "24:00", "zone": "Europe/Rome"}
        night = {"from": "02:00", "to": "03:00", "zone": "Europe/Rome"}
        for hours, moment, closed in (
                (evening, "2026-12-26T21:00:00", False), (evening, "2026-12-26T20:59:59", True),
                (evening, "2026-12-27T00:59:59", False), (evening, "2026-12-27T01:00:00", True),
                (evening, "2026-12-26T00:30:00", True), (evening, "2026-12-27T21:30:00", True),
                (evening | {"days": [7]}, "2026-12-28T00:30:00", False),  # Monday, of the window opened on Sunday
                (summer, "2026-07-01T16:00:00", False), (summer, "2026-12-01T16:00:00", True), (summer, "2026-12-01T22:59:59", False),
                (summer, "2026-12-01T23:00:00", True),
                (night, "2026-10-25T00:30:00", False), (night, "2026-10-25T01:30:00", False), (night, "2026-10-25T02:00:00", True),
                (night, "2026-03-29T00:59:59", True), (night, "2026-03-29T01:00:00", True)):
            with self.subTest(hours=hours, moment=moment):
                self.assertEqual(_closed(hours, at(moment) * 1000), "OUTSIDE_HOURS" if closed else None)
        self.assertEqual(_closed(summer, 253402300799000), "ENTRY_HOURS_UNKNOWN")

    def test_without_the_zone_nothing_is_bought_and_protections_work(self):
        self.add("s", ALWAYS, budget="50", cap="1000", stop_loss="0.5", entry_hours={"from": "00:00", "to": "24:00", "zone": "Europe/Rome"})
        self.step(1), self.step(2)
        with patch.object(module, "_zone", return_value=None):
            self.assertEqual(self.step(3)["s"], ["ENTRY_HOURS_UNKNOWN"] * 2)
            self.assertIn("STOP_LOSS", self.step(4, bid="0.1", ask="0.9")["s"])

    def test_the_minutes_to_the_start_of_the_game(self):
        """Rounded down, below zero from the start on, and unknown when nobody has read it lately."""
        start = 100000 * 1000
        rules = {name: recipe(branch({"op": op, "field": "minutes_to_start", "value": value}))
                 for name, op, value in (("ten", "EQ", 10), ("nine", "EQ", 9), ("zero", "EQ", 0), ("begun", "LT", 0))}
        rules["not"] = recipe(branch({"op": "NOT", "children": [{"op": "GT", "field": "minutes_to_start", "value": 99999}]}))
        for name, rule in rules.items():
            self.add(name, rule, cap="1000")

        def decided(second, start=start, read=None):
            told = None if start is None else (second * 1000 if read is None else read, start)
            out = self.engine.step(book(second), now_ms=second * 1000, start=told)
            return {row["strategy"] for row in out["results"] if "DECIDED" in row["outcome"]}
        self.assertEqual(decided(90000, None), set())
        self.assertEqual(decided(99400), {"ten", "not"})
        self.assertEqual(decided(99401), {"nine", "not"})
        self.assertEqual(decided(99999), {"zero", "not"})
        self.assertEqual(decided(100000), {"zero", "not"})
        self.assertEqual(decided(100001), {"begun", "not"})
        self.assertEqual(decided(100600, read=100000 * 1000), {"begun", "not"})
        self.assertEqual(decided(100601, read=100000 * 1000), set())  # read more than ten minutes ago
        self.assertEqual(decided(100602, read=100603 * 1000), set())  # or after now: a clock went back
        self.assertEqual(self.engine.wants_game([TOKEN]), (False, True))
        with self.assertRaisesRegex(EngineError, "^ENGINE_GAME_CROSS$"):
            self.add("x", recipe(branch({"op": "CROSS_BELOW", "field": "minutes_to_start", "value": 60, "max_gap_s": 60})))

    def changes(self, second, bid="0.4", ask="0.5", **kw):
        """What a rule sees of the changes, rounded as it is."""
        seen = {}
        with patch.object(self.engine, "_evaluate", side_effect=lambda *args: seen.update(args[-1]) or ["NO_ACTION"]):
            self.step(second, **{"bid": bid, "ask": ask} | kw)
        return {name: str(row.value) for name, row in seen.items() if "change" in name and name.endswith(("_5m", "_15m", "_60m"))}

    def test_the_change_of_a_price_over_a_window(self):
        self.add("s")
        self.assertEqual(self.changes(1000), {})
        self.assertEqual(self.changes(1299, ask="0.55"), {})  # one second short of five minutes
        self.assertEqual(self.changes(1300, bid="0.3", ask="0.55"), {"bid_change_5m": "-25.000000", "ask_change_5m": "10.000000"})
        self.assertEqual(self.changes(1599, bid="0.3", ask="0.55")["ask_change_5m"], "0.000000")
        self.assertEqual(self.changes(1900, bid="0.399", ask="0.6"), {
            "bid_change_5m": "33.000000", "ask_change_5m": "9.090909", "bid_change_15m": "-0.250000", "ask_change_15m": "20.000000"})
        self.assertEqual(self.changes(4600, bid="0.4", ask="0.5")["ask_change_60m"], "0.000000")
        self.assertEqual(self.changes(4898, bid="0.4", ask="0.5")["ask_change_60m"], "0.000000")
        self.assertEqual(self.changes(4899, bid="0.4", ask="0.5")["ask_change_60m"], "-9.090909")
        self.assertEqual([stamp for stamp, _ in self.engine._prices[TOKEN]], [1299000, 1300000, 1900000, 4600000])  # the price of an hour ago, and nothing before it

    def test_a_change_is_unknown_after_a_gap_or_without_a_side(self):
        self.add("s")
        self.changes(1000), self.changes(1100, asks=())
        self.assertEqual(self.changes(1400, bid="0.44"), {"bid_change_5m": "10.000000"})  # there was no offer then
        self.assertEqual(self.changes(1701, asks=()), {"bid_change_5m": "-9.090909"})  # nor now
        self.engine.incident([TOKEN], "TEMPORARY", code="X", now_ms=1702000)
        self.assertEqual(self.changes(1703), {})
        self.assertEqual(self.changes(2002), {})
        self.assertEqual(set(self.changes(2003)), {"bid_change_5m", "ask_change_5m"})
        self.engine.forget_prices([TOKEN, "other"])
        self.assertEqual(self.changes(2400), {})
        self.assertNotEqual(self.changes(2700), {})
        self.assertEqual([self.changes(second) for second in (2000, 2299)], [{}, {}])  # the local clock went back: from the beginning
        self.assertEqual(set(self.changes(2300)), {"bid_change_5m", "ask_change_5m"})
        self.engine.halt(now_ms=2301000)
        self.step(2302)
        self.engine.release(now_ms=2303000), self.engine.arm()
        self.assertEqual([self.changes(second) for second in (2601, 2900)], [{}, {}])  # what happened during the halt is not known
        self.assertNotEqual(self.changes(2901), {})
        self.restart()
        self.assertEqual(self.changes(3300), {})

    def test_a_rule_on_a_change_decides(self):
        self.add("s", recipe(branch({"op": "GTE", "field": "ask_change_5m", "value": "9.5"})))
        self.add("t", recipe(branch({"op": "LTE", "field": "ask_change_5m", "value": "-1"})))
        self.step(1000)
        self.assertEqual(self.step(1300, ask="0.55"), {"s": ["DECIDED"], "t": ["NO_ACTION"]})

    def test_a_price_that_rises_after_the_decision_is_not_followed(self):
        self.add("s", ALWAYS, budget="50", cap="1000", max_slippage="0.1")
        self.assertEqual(self.step(1), {"s": ["DECIDED"]})
        self.assertEqual(self.step(2, ask="0.551")["s"], ["SLIPPAGE", "DECIDED"])  # from 0.5; and the next decision sees 0.551
        self.assertEqual(self.step(3, ask="0.6061")["s"][0], "BUY_FILLED")
        self.assertEqual(self.step(4, bid="0.4", ask="0.5")["s"][0], "BUY_FILLED")  # cheaper is always good
        self.assertEqual(self.step(5, asks=(("0.55", "4"), ("0.56", "100")))["s"][0], "BUY_PARTIAL")  # only what is within it
        self.assertEqual(F(self.of("s")["quantity"]), 24)

    def test_slippage_goes_with_the_other_limits(self):
        self.add("s", ALWAYS, budget="50", cap="1000", max_slippage="0.5", max_price="0.52")
        self.step(1)
        self.assertEqual(self.step(2, ask="0.53")["s"][0], "BUY_UNFILLED")
        self.add("t", ALWAYS, budget="40", cap="4", max_slippage="0.1", stake="5.5")  # the cap counts what is within the limit
        self.step(100)
        self.assertEqual(self.step(101, asks=(("0.55", "4"), ("0.56", "100")))["t"][0], "BUY_PARTIAL")
        self.add("u", recipe(branch({"op": "GT", "field": "bid_micros", "value": 0})), budget="5", max_slippage="0.1")
        self.assertEqual(self.step(200, asks=())["u"], ["DECIDED"])
        self.assertEqual(self.step(201)["u"][0], "SLIPPAGE_UNKNOWN")

    def test_no_new_entry_for_a_while_after_a_position(self):
        self.add("s", ALWAYS, budget="50", cap="1000", cooldown_minutes=10)
        self.step(1)
        self.assertEqual(self.step(2)["s"][0], "BUY_FILLED")
        self.assertEqual(self.step(3)["s"][0], "BUY_FILLED")  # the same position: nothing was closed
        self.engine.cashout("s", quantity="5", snapshot=book(4, bid="0.4"), now_ms=4000, request="part")
        self.step(5)
        self.assertEqual(self.step(6)["s"][0], "BUY_FILLED")
        self.engine.cashout("s", quantity=self.of("s")["quantity"], snapshot=book(7, bid="0.4"), now_ms=7000, request="all")
        self.assertEqual(self.step(8)["s"], ["COOLDOWN", "COOLDOWN"])  # the decision taken before the sale, and a new one
        self.restart()
        self.start(500)
        self.assertEqual([self.step(second)["s"] for second in (606, 607)], [["COOLDOWN"], ["DECIDED"]])
        self.assertEqual(self.step(608)["s"][0], "BUY_FILLED")

    def test_a_once_rule_buys_when_the_pause_ends(self):
        """#280 R1 N2."""
        self.add("s", recipe(branch({"op": "ONCE", "condition": cond("LTE", 400000)}, name="low"),
                             branch({"op": "ONCE", "condition": cond("GTE", 500000)}, name="high")), budget="50", cap="1000", cooldown_minutes=1)
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity=self.of("s")["quantity"], snapshot=book(3, bid="0.4"), now_ms=3000, request="all")
        cheap = dict(ask="0.4", bid="0.3")
        self.assertEqual([self.step(second, **cheap)["s"] for second in (4, 62, 63)], [["COOLDOWN"], ["COOLDOWN"], ["DECIDED"]])
        self.assertEqual(self.step(64, **cheap)["s"][0], "BUY_FILLED")

    def test_a_sale_is_not_spent_without_shares_during_the_pause(self):
        """#281 R1 N1: it would be missing from the next position."""
        self.add("s", recipe(branch(cond("LTE", 500000), name="in"), branch({"op": "ONCE", "condition": cond("LTE", 350000, "bid_micros")}, "sell", 20, "exit")),
                 budget="50", cap="1000", cooldown_minutes=1)
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity=self.of("s")["quantity"], snapshot=book(3, bid="0.4"), now_ms=3000, request="all")
        low = dict(ask="0.36", bid="0.35")
        self.assertEqual([self.step(second, **low)["s"] for second in (4, 5)], [["COOLDOWN", "COOLDOWN"], ["COOLDOWN"]])
        self.assertEqual([self.step(second, ask="0.5", bid="0.4")["s"][0] for second in (63, 64)], ["DECIDED", "BUY_FILLED"])
        self.step(65, ask="0.6", bid="0.3")
        self.assertEqual(self.step(66, ask="0.6", bid="0.3")["s"][0], "SELL_FILLED")
        self.assertEqual(self.of("s")["quantity"], "0")

    def test_a_sale_is_not_spent_without_shares_when_purchases_are_refused(self):
        """#281 R2 N1: outside the hours and during an incident too."""
        rules = recipe(branch(cond("LTE", 500000), name="in"), branch({"op": "ONCE", "condition": cond("LTE", 350000, "bid_micros")}, "sell", 20, "exit"))
        low = dict(ask="0.36", bid="0.35")
        self.add("s", rules, budget="50", cap="1000", entry_hours={"from": "01:00", "to": "02:00", "zone": "UTC"})
        self.assertEqual(self.step(1, **low)["s"], ["OUTSIDE_HOURS"])
        self.add("t", rules, budget="50", cap="1000")
        self.engine.incident([TOKEN], "TEMPORARY", code="X", now_ms=2000)
        self.assertEqual(self.step(3, **low)["t"][-1], "ENTRY_BLOCKED")
        for second in range(4, 4 + module._CLEAN):  # good books close the incident
            self.step(second, ask="0.7", bid="0.6")
        for second, ask, bid in ((3600, "0.5", "0.4"), (3601, "0.5", "0.4"), (3602, "0.6", "0.3"), (3603, "0.6", "0.3")):
            self.step(second, ask=ask, bid=bid)
        self.assertEqual([self.of(name)["quantity"] for name in "st"], ["0", "0"])

    def test_a_rule_is_not_spent_on_the_book_that_closes_the_position(self):
        """#281 R2 N1, N5: with a pause and without."""
        rules = recipe(branch(cond("BETWEEN", [490000, 500000]), name="in"), branch({"op": "ONCE", "condition": cond("LTE", 350000, "bid_micros")}, "sell", 20, "exit"))
        self.add("s", rules, budget="40", cap="1000", stop_loss="0.25", cooldown_minutes=1)
        self.add("t", rules, budget="40", cap="1000", stop_loss="0.25")
        self.add("u", ALWAYS, budget="20", cap="1000", stop_loss="0.25")  # its purchase is not decided, nor called refused
        self.step(1), self.step(2)
        self.assertEqual(self.step(3, ask="0.6", bid="0.3"), dict.fromkeys("stu", ["BUY_FILLED", "STOP_LOSS"]))
        with self.engine._ledger._connect() as con:
            for (state,) in con.execute("SELECT rules FROM ps_strategies").fetchall():
                self.assertNotIn('"once_used":true', state.replace(" ", ""))

    def test_every_protection_that_closes_leaves_the_rule_unspent(self):
        """#282 R1 N1, N5: the purchase not yet used can be decided on the next book, unless there is a pause."""
        rules = recipe(branch({"op": "ONCE", "condition": cond("BETWEEN", [490000, 500000])}, name="in"),
                       branch({"op": "ONCE", "condition": cond("GTE", 600000)}, name="again"))
        for start, (reason, bid, later, limits) in enumerate((
                ("STOP_LOSS", "0.3", "DECIDED", {"stop_loss": "0.25"}), ("TAKE_PROFIT", "0.59", "DECIDED", {"take_profit": "0.1"}),
                ("TRAILING_STOP", "0.45", "DECIDED", {"trailing_stop": "0.05"}), ("MAX_HOLD", "0.5", "DECIDED", {"max_hold_minutes": 1}),
                ("TAKE_PROFIT", "0.59", "COOLDOWN", {"take_profit": "0.1", "cooldown_minutes": 5}))):
            name, at = f"s{start}", 1 + 100 * start
            self.add(name, rules, budget="10", cap="1000", **limits)
            self.step(at), self.step(at + 1, bid="0.49"), self.step(at + 2, bid="0.49")
            with self.subTest(reason, later=later):
                self.assertEqual(self.step(at + 70, ask="0.6", bid=bid)[name][0], reason)
                self.assertEqual(self.step(at + 71, ask="0.6", bid=bid)[name], [later])
            self.engine.change(name, "stop", now_ms=(at + 72) * 1000)

    def test_a_sale_waits_for_shares(self):
        """#282 R2 N2: on any book, whoever sold them. #284 R1 N1: it still comes before the branches below."""
        sale = {"op": "ONCE", "condition": cond("LTE", 350000, "bid_micros")}
        rules = recipe(branch(sale, "sell", 20, "exit"), branch(cond("BETWEEN", [490000, 500000]), name="in"))
        self.add("s", rules, budget="30", cap="1000", stop_loss="0.4")
        self.assertEqual(self.step(1, bid="0.3")["s"], ["NOTHING_TO_SELL"])  # the sale is true: no purchase, and it is kept
        self.assertEqual(self.step(2)["s"], ["DECIDED"])
        self.step(3, ask="0.55")
        self.assertEqual(self.step(4, ask="0.6", bid="0.3")["s"], ["STOP_LOSS"])
        self.assertEqual([self.step(at, ask="0.6", bid="0.3")["s"] for at in (5, 6)], [["NOTHING_TO_SELL"]] * 2)
        self.engine.change("s", "stop", now_ms=6000)
        two = recipe(branch(cond("BETWEEN", [490000, 500000]), name="in"),
                     *(branch({"op": "ONCE", "condition": cond("GTE", least, "bid_micros")}, "sell", 20, name) for name, least in (("a", 700000), ("b", 600000))))
        self.add("t", two, budget="30", cap="1000")
        for at, ask, bid in ((11, "0.5", "0.4"), (12, "0.8", "0.7"), (13, "0.8", "0.7")):
            got = self.step(at, ask=ask, bid=bid)["t"]
        self.assertEqual(got, ["SELL_FILLED"])  # the second sale is true here, and is kept
        for at, ask, bid in ((14, "0.5", "0.4"), (15, "0.8", "0.6"), (16, "0.8", "0.6")):
            got = self.step(at, ask=ask, bid=bid)["t"]
        self.assertEqual((got[0], self.of("t")["quantity"]), ("SELL_FILLED", "0"))

    def test_a_sale_and_a_purchase_true_together_do_not_trade_over_and_over(self):
        """#284 R1 N1, R2 1: nothing is bought, and the outcome says why."""
        for name, sale in (("s", cond("LTE", 350000, "bid_micros")), ("t", {"op": "ONCE", "condition": cond("LTE", 350000, "bid_micros")})):
            self.add(name, recipe(branch(sale, "sell", 10, "exit"), branch(cond("LTE", 500000), quantity=10, name="in")), budget="40", cap="1000")
        for second in range(1, 11):
            self.assertEqual(self.step(second, ask="0.34", bid="0.32"), {"s": ["NOTHING_TO_SELL"], "t": ["NOTHING_TO_SELL"]})
        self.step(11, ask="0.5", bid="0.4"), self.step(12, ask="0.6", bid="0.4")
        self.assertEqual(self.of("t")["quantity"], "10")
        self.step(13, ask="0.6", bid="0.3"), self.step(14, ask="0.6", bid="0.3")
        self.assertEqual([self.of(name)["quantity"] for name in "st"], ["0", "0"])  # the ONCE was still there

    def test_a_rule_still_sells_a_part_when_a_protection_finds_no_depth(self):
        """#282 R1 N5: only a protection that sold ends what the book decides."""
        rules = recipe(branch(cond("BETWEEN", [490000, 500000]), quantity=10, name="in"), branch(cond("LTE", 300000, "bid_micros"), "sell", 3, "part"))
        self.add("s", rules, budget="10", cap="1000", stop_loss="0.25")
        self.step(1), self.step(2, bid="0.4")
        self.step(3, ask="0.6")
        shallow = dict(ask="0.6", bids=(("0.2", "3"),))
        self.assertEqual(self.step(4, **shallow)["s"], ["EXIT_DEPTH_INSUFFICIENT", "DECIDED"])
        self.assertEqual(self.step(5, **shallow)["s"][0], "SELL_FILLED")
        self.assertEqual(self.of("s")["quantity"], "7")

    def test_the_fees_of_a_purchase(self):
        """RB08: the fee of the account is rate x price x (1 - price), so 5% of what is paid at 0.5."""
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()  # another account: the fee of one never changes
        self.engine = self.reopen(fee="0.1")
        self.engine.arm()
        self.add("s", ALWAYS, budget="40", cap="1000", max_fee="0.05")
        self.add("t", ALWAYS, budget="40", cap="1000", max_fee="0.049")
        self.step(1)
        got = self.step(2)
        self.assertEqual((got["s"][0], got["t"][0]), ("BUY_FILLED", "MAX_FEE"))
        self.assertEqual((self.of("t")["quantity"], self.of("t")["fees"], F(self.of("s")["fees"])), ("0", "0", F(1, 4)))
        self.assertEqual(self.engine._ledger.audit()["receipt_count"], 1)
        self.engine.cashout("s", quantity="10", snapshot=book(3, bid="0.1", ask="0.6"), now_ms=3000, request="out")  # 9%: a sale has no limit
        self.assertEqual(self.of("s")["quantity"], "0")

    def test_a_sale_alone_during_the_pause_is_not_called_refused(self):
        self.add("s", recipe(branch(cond("GTE", 500000), name="in"), branch(cond("LTE", 350000, "bid_micros"), "sell", 20, "exit")),
                 budget="50", cap="1000", cooldown_minutes=1)
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity=self.of("s")["quantity"], snapshot=book(3, bid="0.4"), now_ms=3000, request="all")
        self.step(4, ask="0.36", bid="0.35")
        self.assertEqual(self.step(5, ask="0.36", bid="0.35")["s"], ["NOTHING_TO_SELL"])

    def test_an_old_purchase_of_nothing_is_not_a_closed_position(self):
        """#280 R1 N4."""
        self.add("s", ALWAYS, cooldown_minutes=10)
        rows = lambda *found: Mock(execute=Mock(return_value=[*found]))
        self.assertEqual(self.engine._turns(rows((1, None, "BUY", "0")), "s"), (1, None, 0))
        self.assertEqual(self.engine._turns(rows((1, None, "BUY", "0"), (2, None, "BUY", "3"), (3, None, "SELL", "3")), "s"), (2, 3, 0))

    def test_the_game_is_not_asked_for_rules_switched_off(self):
        """#280 R1 N1."""
        self.add("s", recipe(branch({"op": "GTE", "field": "goals_home", "value": 1}, name="goals"),
                             branch({"op": "GTE", "field": "minutes_to_start", "value": 1}, name="start"), branch(cond("GT", 0), name="price")))
        self.assertEqual(self.engine.wants_game([TOKEN]), (True, True))
        self.engine.switch_rule("s", rule="goals", on=False, now_ms=1000)
        self.assertEqual(self.engine.wants_game([TOKEN]), (False, True))
        self.engine.switch_rule("s", rule="start", on=False, now_ms=1000)
        self.assertEqual(self.engine.wants_game([TOKEN]), (False, False))
        self.add("t", recipe(branch({"op": "GTE", "field": "minutes_to_start", "value": 1}, name="start")))
        self.assertEqual(self.engine.wants_game([TOKEN]), (False, True))  # another strategy needs it
        self.engine.switch_rule("s", rule="goals", on=True, now_ms=1000)
        self.assertEqual(self.engine.wants_game([TOKEN]), (True, True))

    def test_a_decision_that_does_not_say_whose_it_is_is_withdrawn(self):
        """#280 R1 N5: a decision of version 4, and a strategy that is gone."""
        self.add("s", ALWAYS)
        self.step(1)
        with self.engine._ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET pending=json_remove(pending,'$.rule')")
        self.engine.switch_rule("s", rule=ALWAYS["branches"][0]["id"], on=False, now_ms=1000)
        self.assertFalse(self.of("s")["waiting"])
        self.engine.change("s", "stop", now_ms=1000)
        self.engine.change("s", "remove", now_ms=1000)
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
            self.engine.switch_rule("s", rule=ALWAYS["branches"][0]["id"], on=True, now_ms=1000)

    def test_the_depth_of_the_whole_book_in_a_rule(self):
        self.add("s", recipe(branch({"op": "AND", "children": [{"op": "GTE", "field": "ask_depth", "value": 30}, {"op": "GTE", "field": "bid_depth", "value": 12}]})))
        levels = dict(asks=(("0.5", "10"), ("0.6", "20")), bids=(("0.4", "2"), ("0.3", "10")))
        self.assertEqual(self.step(1, **levels), {"s": ["DECIDED"]})
        self.assertEqual(self.step(100, **levels | {"asks": (("0.5", "10"), ("0.6", "19"))})["s"][-1], "EXPIRED")
        self.assertEqual(self.step(200, **levels | {"bids": (("0.4", "2"),)})["s"], ["NO_ACTION"])

    def test_a_rule_that_is_off_does_not_touch_the_others(self):
        rules = recipe(branch({"op": "ONCE", "condition": {"op": "LTE", "field": "ask_micros", "value": 500000}}, quantity=7, name="first"),
                       branch({"op": "GTE", "field": "goals_home", "value": 0}, quantity=5, name="unknown"),
                       branch({"op": "LTE", "field": "ask_micros", "value": 500000}, quantity=3, name="last"))
        self.add("s", rules, budget="90", cap="1000")
        self.assertEqual(self.step(1), {"s": ["DECIDED"]})
        self.engine.switch_rule("s", rule="last", on=False, now_ms=1000)  # not whose decision is waiting
        self.engine.switch_rule("s", rule="last", on=True, now_ms=1000)
        self.engine.switch_rule("s", rule="first", on=True, now_ms=1000)  # it was already
        self.assertTrue(self.of("s")["waiting"])
        self.engine.switch_rule("s", rule="first", on=False, now_ms=1000)
        self.assertFalse(self.of("s")["waiting"])  # withdrawn with it
        self.assertEqual(self.step(2), {"s": ["NO_ACTION"]})  # the second has no data, so the third does not speak
        self.engine.switch_rule("s", rule="unknown", on=False, now_ms=2000)
        self.assertEqual(self.of("s")["settings"]["off"], ["first", "unknown"])
        self.assertEqual(self.step(3), {"s": ["DECIDED"]})
        self.restart()
        self.step(4)
        self.assertEqual(F(self.of("s")["quantity"]), 3)
        for rule in ("first", "unknown"):
            self.engine.switch_rule("s", rule=rule, on=True, now_ms=4000)
        self.engine.switch_rule("s", rule="first", on=False, now_ms=4000)
        self.assertTrue(self.of("s")["waiting"])
        self.engine.switch_rule("s", rule="first", on=True, now_ms=4000)
        self.assertTrue(self.of("s")["waiting"])  # the third had decided again
        self.assertEqual(self.of("s")["settings"]["off"], [])
        self.step(5), self.step(6)  # ONCE was consumed by its own decision, before it was switched off
        self.assertEqual(F(self.of("s")["quantity"]), 6)
        self.assertEqual([row["kind"] for row in self.engine.events(limit=100) if row["kind"].startswith("RULE_O")],
                         ["RULE_OFF", "RULE_ON", "RULE_ON", "RULE_OFF", "RULE_OFF", "RULE_ON", "RULE_ON", "RULE_OFF", "RULE_ON"])

    def test_a_rule_of_a_group_is_switched_for_all_its_markets(self):
        for market, token in (("one", "11"), ("two", "22")):
            self.engine.register_market(market, token=token, provider="KALSHI", reference={"m": market}, now_ms=1000)
        rules = {name: value for name, value in ALWAYS.items() if name != "market"}
        self.engine.create_group("g", recipe=rules, budget="20", market_budget="10", max_markets=3, max_quantity="100", max_positions=5, now_ms=1000)
        self.engine.add_group_market("g", market="one", now_ms=1000)
        name = rules["branches"][0]["id"]
        self.engine.switch_group_rule("g", rule=name, on=False, now_ms=1000)
        self.engine.add_group_market("g", market="two", now_ms=1000)
        self.engine.duplicate_group("copy", source="g", now_ms=1000)
        self.assertEqual([row["settings"]["off"] for row in self.engine.report()["strategies"]], [[name], [name]])
        self.assertEqual([row["settings"]["off"] for row in self.engine.report()["groups"]], [[name], [name]])
        for call, code in ((lambda: self.engine.switch_rule("g.one", rule=name, on=True, now_ms=1000), "ENGINE_GROUP"),
                           (lambda: self.engine.switch_group_rule("g", rule="none", on=True, now_ms=1000), "ENGINE_RULE"),
                           (lambda: self.engine.switch_group_rule("g", rule=name, on=1, now_ms=1000), "ENGINE_RULE")):
            with self.assertRaisesRegex(EngineError, f"^{code}$"):
                call()
        self.engine.switch_group_rule("g", rule=name, on=True, now_ms=1000)
        self.assertEqual([row["settings"]["off"] for row in self.engine.report()["strategies"]], [[], []])

    def test_the_order_of_the_rules_changes_while_running(self):
        """RB17, RB22"""
        rules = recipe(branch({"op": "ONCE", "condition": cond("LTE", 500000)}, quantity=7, name="once"),
                       branch({"op": "FOR", "duration_s": 10, "max_gap_s": 60, "condition": cond("LTE", 500000)}, quantity=5, name="held"),
                       branch(cond("LTE", 500000), quantity=3, name="last"))
        self.add("s", rules, budget="90", cap="1000")
        self.assertEqual(self.step(1)["s"], ["DECIDED"])
        operate(self.engine, "KALSHI", {"action": "order_rules", "strategy": "s", "rules": ["held", "last", "once"]}, now=1000)
        self.assertTrue(self.of("s")["waiting"])  # what was decided stays
        self.assertEqual([rule["id"] for rule in self.of("s")["settings"]["recipe"]["branches"]], ["held", "last", "once"])
        self.engine = self.reopen()
        self.engine.arm()
        self.assertEqual(self.step(2)["s"], ["BUY_FILLED", "DECIDED"])
        self.assertEqual(self.of("s")["quantity"], "7")
        self.step(9)
        self.assertEqual(self.of("s")["quantity"], "10")  # the last rule, now before the one that is spent
        self.step(11), self.step(12)
        self.assertEqual(self.of("s")["quantity"], "18")  # three decided at 9, then five: the wait began at 1, not at the change
        self.engine.order_rules("s", rules=["once", "held", "last"], now_ms=12000)
        self.step(13), self.step(14)
        self.assertEqual(self.of("s")["quantity"], "28")  # the first is still spent
        for wrong in (["once", "held"], ["once", "held", "held"], ["once", "held", "last", "last"], ["once", "held", "none"], "once", None, [1, 2, 3], [["once"], "held", "last"]):
            with self.subTest(wrong), self.assertRaisesRegex(EngineError, "^ENGINE_RULE$"):
                self.engine.order_rules("s", rules=wrong, now_ms=14000)
        self.assertEqual([(row["before"][0], row["after"][0]) for row in self.engine.events(limit=100) if row["kind"] == "RULES_ORDERED"],
                         [("once", "held"), ("held", "once")])
        self.engine.change("s", "stop", now_ms=14000)
        self.engine.order_rules("s", rules=["last", "once", "held"], now_ms=14000)
        self.add("r", start=False)
        self.engine.change("r", "remove", now_ms=14000)
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
            self.engine.order_rules("r", rules=["b"], now_ms=14000)
        self.assertEqual([ACTIONS[name][0] for name in ("order_rules", "order_group_rules")], ["run", "run"])  # as for switch_rule

    def test_the_order_of_a_group_passes_over_its_removed_markets(self):
        """#284 R2 5: they keep the rules they had, which may be others."""
        def rules(*names):
            return {name: value for name, value in recipe(*(branch(cond("LTE", 500000), name=name) for name in names)).items() if name != "market"}
        terms = dict(budget="20", market_budget="10", max_markets=3, max_quantity="100", max_positions=5, now_ms=1000)
        self.engine.create_group("g", recipe=rules("a", "b"), **terms)
        for market, token in (("one", "11"), ("two", "22")):
            self.engine.register_market(market, token=token, provider="KALSHI", reference={"m": market}, now_ms=1000)
            self.engine.add_group_market("g", market=market, now_ms=1000)
        self.engine.change("g.one", "remove", now_ms=1000)
        self.engine.edit_group("g", recipe=rules("c", "d"), **terms)
        self.engine.order_group_rules("g", rules=["d", "c"], now_ms=1000)
        self.assertEqual([[b["id"] for b in self.of(name)["settings"]["recipe"]["branches"]] for name in ("g.one", "g.two")], [["a", "b"], ["d", "c"]])

    def test_the_order_of_a_group_is_the_one_of_all_its_markets(self):
        for market, token in (("one", "11"), ("two", "22")):
            self.engine.register_market(market, token=token, provider="KALSHI", reference={"m": market}, now_ms=1000)
        rules = {name: value for name, value in recipe(branch(cond("LTE", 500000), quantity=2, name="a"), branch(cond("GTE", 1), quantity=3, name="b")).items() if name != "market"}
        self.engine.create_group("g", recipe=rules, budget="20", market_budget="10", max_markets=3, max_quantity="100", max_positions=5, now_ms=1000)
        self.engine.add_group_market("g", market="one", now_ms=1000)
        self.engine.register_market("not-one", token="12", provider="KALSHI", reference={"m": "one"}, now_ms=1000)
        self.engine.create_hedge("h", parent="g.one", token="12", loss="0.5", ratio="0.5", budget="1", now_ms=1000)  # it has no rules
        with self.assertRaisesRegex(EngineError, "^ENGINE_HEDGE$"):
            self.engine.order_rules("h", rules=["b", "a"], now_ms=1000)
        self.engine.switch_group_rule("g", rule="a", on=False, now_ms=1000)
        operate(self.engine, "KALSHI", {"action": "order_group_rules", "group": "g", "rules": ["b", "a"]}, now=1000)
        self.engine.add_group_market("g", market="two", now_ms=1000)
        report = self.engine.report()
        report["strategies"] = [row for row in report["strategies"] if row["strategy"] != "h"]
        self.assertEqual([(row["before"], row["after"]) for row in self.engine.events(limit=100) if row["kind"] == "GROUP_RULES_ORDERED"], [(["a", "b"], ["b", "a"])])
        for row in (*report["strategies"], *report["groups"]):
            self.assertEqual(([rule["id"] for rule in row["settings"]["recipe"]["branches"]], row["settings"]["off"]), (["b", "a"], ["a"]))
        self.assertEqual({row["settings"]["recipe"]["market"] for row in report["strategies"]}, {"one", "two"})
        for call, code in ((lambda: self.engine.order_rules("g.one", rules=["a", "b"], now_ms=1000), "ENGINE_GROUP"),
                           (lambda: self.engine.order_group_rules("g", rules=["a"], now_ms=1000), "ENGINE_RULE")):
            with self.assertRaisesRegex(EngineError, f"^{code}$"):
                call()
        self.engine.change_group("g", "remove", now_ms=1000)
        with self.assertRaisesRegex(EngineError, "^ENGINE_TRANSITION$"):
            self.engine.order_group_rules("g", rules=["a", "b"], now_ms=1000)

    def test_wrong_settings_are_refused(self):
        good = {"from": "18:00", "to": "20:00", "zone": "Europe/Rome"}
        for extra in ({"daily_target": "0"}, {"daily_target": 3}, {"max_losses": 0}, {"max_losses": 1001}, {"max_losses": "2"},
                      {"max_losses": True}, {"max_hold_minutes": 0}, {"max_hold_minutes": 1.5}, {"max_hold_minutes": 525601},
                      {"cooldown_minutes": 0}, {"cooldown_minutes": 525601}, {"max_slippage": "0"}, {"max_slippage": 0.1},
                      {"max_fee": "0"}, {"max_fee": "1.01"}, {"max_fee": 0.1}):
            with self.subTest(extra), self.assertRaises(ValueError):
                self.add("x", **extra)
        for hours in ([], {}, good | {"to": "18:00"}, good | {"from": "24:00"}, good | {"from": "8:00"}, good | {"to": "25:00"},
                      good | {"to": "19:60"}, good | {"to": "20:00\n"}, good | {"zone": "Europe/Nowhere"}, good | {"zone": "../etc"},
                      good | {"zone": "Europe"}, good | {"zone": ""}, good | {"zone": None}, good | {"days": []}, good | {"days": [0]}, good | {"days": [8]},
                      good | {"days": [1, 1]}, good | {"days": [True]}, good | {"days": "1"}, good | {"day": 1}, {"from": "18:00", "to": "20:00"}):
            with self.subTest(hours), self.assertRaisesRegex(EngineError, "^ENGINE_HOURS$"):
                self.add("x", entry_hours=hours)
        self.assertEqual(self.engine.report()["strategies"], [])

    def test_the_settings_are_reported_copied_and_replaced(self):
        wanted = {"daily_target": "3", "max_losses": 2, "max_hold_minutes": 90, "cooldown_minutes": 5, "max_slippage": "0.02", "max_fee": "0.03",
                  "entry_hours": {"from": "18:00", "to": "20:00", "zone": "Europe/Rome", "days": [6, 7]}}
        self.add("s", start=False, **wanted)
        self.engine.duplicate("t", source="s", now_ms=1)
        for name in "st":
            settings = self.of(name)["settings"]
            self.assertEqual({key: settings[key] for key in wanted}, wanted)
        self.engine.edit("s", recipe=recipe(branch(CHEAP)), budget="10", max_quantity="20", max_positions=1, now_ms=2)
        self.assertEqual({self.of("s")["settings"][key] for key in wanted}, {None})


# The inherited engine tests run in their own module.
for _name in [name for name in dir(EngineTests) if name.startswith("test_")]:
    setattr(LimitTests, _name, None)
del EngineTests

if __name__ == "__main__":
    unittest.main()
