"""Losses of the week and of the month, drawdown, entries by the minute and by the day, limits of the whole account. Offline and synthetic."""
from datetime import datetime, timezone
from fractions import Fraction as F
import unittest

from simmer_master.strategy_paper import EngineError, _since
from simmer_master.strategy_paper_service import ServiceError, operate
from test_strategy_paper import EngineTests, book, branch, cond, recipe

ALWAYS = recipe(branch(cond("GT", 0), quantity=10))
ONCE = recipe(branch({"op": "ONCE", "condition": cond("GT", 0)}, quantity=10))
DAY = 86400


def at(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


class RiskTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here. A round buys ten shares at 0.5 and sells them."""

    def round(self, second, bid, name="s"):
        self.step(second)
        got = self.step(second + 1)[name][0]
        if got == "BUY_FILLED":
            self.engine.cashout(name, quantity="10", snapshot=book(second + 2, bid=bid, ask="0.95"), now_ms=(second + 2) * 1000, request=f"r{second}{name}")
        return got

    def limit(self, **kw):
        self.engine.limit_account(now_ms=1, **kw)

    def restart(self):
        self.engine = self.reopen()
        self.engine.arm()

    def add(self, name, rules=ALWAYS, *, budget="30", cap="1000", **kw):
        super().add(name, rules, budget=budget, cap=cap, **kw)

    def test_where_a_period_begins(self):
        for text, week, month in (("2026-12-29T10:00", "2026-12-28", "2026-12-01"), ("2026-12-28T00:00", "2026-12-28", "2026-12-01"),
                                  ("2026-12-27T23:59", "2026-12-21", "2026-12-01"), ("2027-01-01T00:00", "2026-12-28", "2027-01-01"),
                                  ("2028-02-29T12:00", "2028-02-28", "2028-02-01")):
            with self.subTest(text):
                now = at(text) * 1000
                self.assertEqual([_since(name, now) // 1000 for name in ("max_daily_loss", "max_weekly_loss", "max_monthly_loss")],
                                 [at(text[:10]), at(week), at(month)])

    def test_the_loss_of_a_week_and_of_a_month_lasts_until_the_next(self):
        for name, reason, first, inside, after in (
                ("max_weekly_loss", "WEEKLY_LOSS", "2026-12-15T10:00", "2026-12-20T23:00", "2026-12-21T00:00"),
                ("max_monthly_loss", "MONTHLY_LOSS", "2026-12-15T10:00", "2026-12-31T23:00", "2027-01-01T00:00")):
            with self.subTest(name):
                self.setUp()
                self.add("s", **{name: "2"})
                self.assertEqual([self.round(at(first), "0.4"), self.round(at(first) + 100, "0.4"), self.round(at(first) + 200, "0.4")],
                                 ["BUY_FILLED", "BUY_FILLED", reason])
                self.restart()
                self.assertEqual(self.round(at(inside), "0.4"), reason)
                self.assertEqual(self.round(at(after), "0.6"), "BUY_FILLED")

    def test_a_drawdown_is_from_the_best_result_and_lasts_until_a_start(self):
        self.add("s", max_drawdown="2")
        self.assertEqual([self.round(n * 100 + 1, bid) for n, bid in enumerate(("0.4", "0.8", "0.4", "0.45", "0.45", "0.9"))],
                         ["BUY_FILLED"] * 5 + ["DRAWDOWN"])  # -1, +3, then -1 -0.5 -0.5: still one above the start
        self.assertEqual(F(self.of("s")["realized_net"]), 0)
        self.restart()
        self.assertEqual(self.round(DAY * 40, "0.9"), "DRAWDOWN")
        self.engine.change("s", "stop", now_ms=DAY * 41000)
        self.engine.change("s", "start", now_ms=DAY * 41000)
        self.assertEqual(self.round(DAY * 42, "0.4"), "BUY_FILLED")

    def test_a_drawdown_cannot_be_lowered_by_a_position_that_was_open(self):
        self.add("s", max_drawdown="1")
        self.step(1), self.step(2), self.step(3)  # twenty shares, of which ten are sold at a loss
        self.engine.cashout("s", quantity="10", snapshot=book(4, bid="0.4", ask="0.95"), now_ms=4000, request="a")
        self.engine.cashout("s", quantity="10", snapshot=book(5, bid="0.9", ask="0.95"), now_ms=5000, request="b")
        self.assertEqual(self.round(101, "0.4"), "DRAWDOWN")

    def test_entries_of_a_minute_and_of_a_day(self):
        self.add("s", max_entries_minute=2, max_entries_day=3)
        self.assertEqual([self.step(second)["s"][0] for second in (1, 2, 3, 4)], ["DECIDED", "BUY_FILLED", "BUY_FILLED", "ENTRIES_MINUTE"])
        self.step(60)
        self.assertEqual(self.step(61)["s"][0], "ENTRIES_MINUTE")  # 59 seconds after the first one, at 2
        self.assertEqual(self.step(62)["s"][0], "BUY_FILLED")
        self.restart()
        self.assertEqual(self.round(301, "0.5"), "ENTRIES_DAY")
        self.assertEqual(self.round(DAY, "0.5"), "BUY_FILLED")

    def test_what_was_not_bought_is_not_an_entry(self):
        self.add("s", max_entries_day=1, max_price="0.5")
        self.step(1)
        self.assertEqual(self.step(2, ask="0.6")["s"][0], "BUY_UNFILLED")
        self.assertEqual(self.step(3)["s"][0], "BUY_FILLED")

    def group(self, **kw):
        for market in "ab":
            self.engine.register_market(market, token="t" + market, provider="kalshi", reference={"m": market}, now_ms=1)
        self.engine.create_group("g", recipe={"version": 1, "branches": ALWAYS["branches"]}, budget="40", market_budget="20", max_markets=2,
                                 max_quantity="1000", max_positions=9, now_ms=1, **kw)
        names = [self.engine.add_group_market("g", market=market, now_ms=1) for market in "ab"]
        self.engine.change_group("g", "start", now_ms=1)
        return names

    def buy(self, second, market):
        for n in (second, second + 1):
            out = self.engine.step(book(n, token="t" + market), now_ms=n * 1000)["results"][0]
        return out["outcome"][0]

    def test_a_group_counts_as_one(self):
        first, _ = self.group(max_entries_day=1)
        self.assertEqual([self.buy(1, "a"), self.buy(11, "b")], ["BUY_FILLED", "ENTRIES_DAY"])
        self.setUp()
        first, _ = self.group(max_drawdown="1")
        self.assertEqual(self.buy(1, "a"), "BUY_FILLED")
        self.engine.cashout(first, quantity="10", snapshot=book(3, bid="0.4", token="ta"), now_ms=3000, request="a")
        self.assertEqual(self.buy(11, "b"), "DRAWDOWN")
        self.engine.change_group("g", "stop", now_ms=20000)
        self.engine.change_group("g", "start", now_ms=20000)
        self.assertEqual(self.buy(31, "b"), "BUY_FILLED")

    def test_the_open_cost_of_the_account(self):
        self.add("s", ONCE), self.add("t", ONCE)
        self.limit(max_open_cost="9.99")
        self.step(1)
        got = self.step(2)
        self.assertEqual(sorted(row[0] for row in got.values()), ["ACCOUNT_OPEN_COST", "BUY_FILLED"])
        self.assertEqual(sorted(self.of(name)["quantity"] for name in "st"), ["0", "10"])
        self.setUp()
        self.add("s", ONCE), self.add("t", ONCE)
        self.limit(max_open_cost="10", min_cash="90")
        self.step(1)
        self.assertEqual({row[0] for row in self.step(2).values()}, {"BUY_FILLED"})

    def test_the_cash_that_is_never_touched(self):
        self.add("s", ONCE)
        self.limit(min_cash="95.01")
        self.step(1)
        self.assertEqual(self.step(2)["s"][0], "ACCOUNT_MIN_CASH")
        self.assertEqual((self.engine.report()["cash"], self.of("s")["quantity"]), ("100", "0"))

    def test_the_positions_open_at_the_same_time(self):
        self.add("s"), self.add("t")
        self.limit(max_open_positions=1)
        self.step(1)
        got = self.step(2)
        one, other = sorted(got, key=lambda name: got[name][0], reverse=True)
        self.assertEqual((got[one][0], got[other][0]), ("BUY_FILLED", "ACCOUNT_POSITIONS"))
        self.assertEqual(self.step(3)[one][0], "BUY_FILLED")  # more of the one it has is not another position
        self.engine.cashout(one, quantity="20", snapshot=book(4), now_ms=4000, request="out")
        self.engine.change(one, "stop", now_ms=4000)
        self.step(5)
        self.assertEqual(self.step(6)[other][0], "BUY_FILLED")

    def test_the_losses_and_the_entries_of_all_the_strategies(self):
        for kw, want in (({"max_daily_loss": "1"}, "ACCOUNT_DAILY_LOSS"), ({"max_weekly_loss": "1"}, "ACCOUNT_WEEKLY_LOSS"),
                         ({"max_monthly_loss": "1"}, "ACCOUNT_MONTHLY_LOSS"), ({"max_entries_day": 1}, "ACCOUNT_ENTRIES_DAY"),
                         ({"max_entries_minute": 1}, "ACCOUNT_ENTRIES_MINUTE")):
            with self.subTest(kw):
                self.setUp()
                self.add("s")
                self.limit(**kw)
                self.assertEqual(self.round(1, "0.4"), "BUY_FILLED")
                self.add("t")
                self.restart()
                self.step(11)
                self.assertEqual(self.step(12)["t"][0], want)
                self.limit()
                self.assertEqual(self.round(21, "0.4", "t"), "BUY_FILLED")

    def test_a_hedge_spends_the_capital_of_the_account_and_is_not_an_entry(self):
        for limits, want in (({"max_open_cost": "6"}, "ACCOUNT_OPEN_COST"), ({"min_cash": "94"}, "ACCOUNT_MIN_CASH"),
                             ({"max_open_positions": 1, "max_entries_day": 1, "max_daily_loss": "0.1"}, "HEDGE_FILLED")):
            with self.subTest(limits):
                self.setUp()
                for name, token in (("yes", "fixture-token"), ("no", "other-token")):
                    self.engine.register_market(name, token=token, provider="kalshi", reference={"m": 1}, now_ms=1)
                self.engine.create("s", token="fixture-token", recipe=ONCE | {"market": "yes"}, budget="30", max_quantity="100", max_positions=1, now_ms=1)
                self.engine.create_hedge("h", parent="s", token="other-token", loss="0.1", ratio="1", budget="30", now_ms=1)
                for name in "sh":
                    self.engine.change(name, "start", now_ms=1)
                self.limit(**limits)
                for n in (1, 2, 3):
                    self.engine.step(book(n, bid="0.49" if n < 3 else "0.4", token="fixture-token"), now_ms=n * 1000)
                got = self.engine.step(book(4, token="other-token"), now_ms=4000)["results"][0]["outcome"][0]
                self.assertEqual(got, want)

    def hedged(self, **kw):
        """s lost 1 and its hedge, which was bought at 0.5 for as many shares, 2."""
        for name, token in (("yes", "tok"), ("no", "other")):
            self.engine.register_market(name, token=token, provider="kalshi", reference={"m": 1}, now_ms=1)
        self.engine.create("s", token="tok", recipe=ALWAYS | {"market": "yes"}, budget="30", max_quantity="1000", max_positions=1, now_ms=1, **kw)
        self.engine.create_hedge("h", parent="s", token="other", loss="0.1", ratio="1", budget="30", now_ms=1)
        for name in "sh":
            self.engine.change(name, "start", now_ms=1)
        for n in (1, 2, 3):
            self.engine.step(book(n, bid="0.49" if n < 3 else "0.4", token="tok"), now_ms=n * 1000)
        self.engine.step(book(4, token="other"), now_ms=4000)
        self.assertEqual((self.of("s")["quantity"], self.of("h")["quantity"]), ("10", "10"))

    def closed(self):
        self.engine.cashout("s", quantity="10", snapshot=book(5, bid="0.4", ask="0.95"), now_ms=5000, request="s")
        self.engine.step(book(6, bid="0.3", token="other"), now_ms=6000)
        self.assertEqual((F(self.of("s")["realized_net"]), F(self.of("h")["realized_net"])), (-1, -2))
        self.step(101)
        return self.step(102)["s"][0]

    def test_the_losses_of_a_hedge_are_money_and_not_positions(self):
        for kw, want in (({"max_drawdown": "3"}, "DRAWDOWN"), ({"max_weekly_loss": "3"}, "WEEKLY_LOSS"), ({"max_drawdown": "3.1"}, "BUY_FILLED"),
                         ({"max_losses": 2}, "BUY_FILLED"), ({"max_losses": 1}, "LOSSES_IN_A_ROW")):
            with self.subTest(kw):
                self.setUp()
                self.hedged(**kw)
                self.assertEqual(self.closed(), want)

    def test_a_hedge_is_not_a_position_of_the_account(self):
        self.hedged()
        self.limit(max_open_positions=2)
        self.add("t", ONCE)
        self.step(11)
        self.assertEqual(self.step(12)["t"][0], "BUY_FILLED")

    def test_a_sale_is_not_an_entry_and_midnight_belongs_to_its_day(self):
        self.add("s", recipe(branch(cond("LTE", 500000), quantity=10), branch(cond("GTE", 900000), action="sell", quantity=10, name="out")), max_entries_day=2)
        for second, ask in ((DAY - 1, "0.5"), (DAY, "0.95"), (DAY + 1, "0.95"), (DAY + 2, "0.5")):  # the decision before midnight, the purchase on it
            got = self.step(second, bid="0.4", ask=ask)["s"][0]
        self.assertEqual((got, self.of("s")["quantity"]), ("DECIDED", "0"))
        self.assertEqual(self.step(DAY + 3)["s"][0], "BUY_FILLED")
        self.assertEqual(self.step(DAY + 4)["s"][0], "ENTRIES_DAY")

    def test_the_loss_of_another_strategy_is_not_its_own(self):
        self.add("s", max_daily_loss="1", max_entries_day=9)
        self.engine.change("s", "suspend", now_ms=1)
        self.add("t")
        self.assertEqual(self.round(1, "0.1", "t"), "BUY_FILLED")
        self.engine.change("s", "start", now_ms=9000)
        self.assertEqual(self.round(11, "0.4"), "BUY_FILLED")

    def test_few_periods_are_kept_in_memory(self):
        self.add("s", max_daily_loss="50")
        for day in range(12):
            self.round(day * DAY + 1, "0.5"), self.round(day * DAY + 101, "0.5")
        self.assertEqual(len(self.engine._before), 6)

    def test_the_periods_in_use_are_computed_once_a_day(self):
        """#291 R1: at the weekend Monday and the first of the month are the oldest, and still needed."""
        self.add("s", max_daily_loss="50", max_weekly_loss="50", max_monthly_loss="50")
        real, replays = self.engine._accounts, []
        self.engine._accounts = lambda *args: (len(args) > 1 and replays.append(args)) or real(*args)
        for day in range(4, 18):  # from Monday 5 January 1970
            self.round(day * DAY + 1, "0.5"), self.round(day * DAY + 101, "0.5")
            replays.clear()
            for second in (201, 301):
                self.assertEqual(self.round(day * DAY + second, "0.5"), "BUY_FILLED")
            self.assertEqual(replays, [], day)

    def test_the_entries_of_another_strategy_and_the_result_at_the_first_instant(self):
        self.add("t"), self.add("s", max_entries_minute=1, max_entries_day=1, start=False)
        self.round(1, "0.5", "t")
        self.engine.change("s", "start", now_ms=4000)
        self.step(5)
        self.assertEqual(self.step(6)["s"][0], "BUY_FILLED")
        self.setUp()
        self.add("s", max_daily_loss="1")
        self.step(DAY - 2), self.step(DAY - 1)
        self.engine.cashout("s", quantity="10", snapshot=book(DAY, bid="0.4", ask="0.95"), now_ms=DAY * 1000, request="a")
        self.step(DAY + 1)
        self.assertEqual(self.step(DAY + 2)["s"][0], "DAILY_LOSS")  # midnight is already the new day

    def test_no_limit_ever_stops_a_sale(self):
        self.add("s", stop_loss="0.5", max_daily_loss="0.1")
        self.step(1), self.step(2)
        self.limit(max_open_cost="0.01", min_cash="1000", max_daily_loss="0.01", max_open_positions=1, max_entries_day=1, max_entries_minute=1)
        self.assertIn("STOP_LOSS", self.step(3, bid="0.1", ask="0.95")["s"])

    def test_the_limits_are_replaced_reported_and_remembered(self):
        self.assertEqual(self.engine.report()["limits"], {})
        self.limit(max_open_cost="50", max_entries_day=9)
        self.restart()
        self.assertEqual(self.engine.report()["limits"], {"max_open_cost": "50", "max_entries_day": 9})
        self.limit(min_cash="1")
        self.assertEqual(self.engine.report()["limits"], {"min_cash": "1"})
        self.assertEqual([row for row in self.engine.events(after=0, limit=9) if row["kind"] == "ACCOUNT_LIMITS"][-1]["min_cash"], "1")

    def test_limits_that_cannot_be_are_refused(self):
        self.limit(min_cash="1")
        for kw in ({"max_open_cost": "0"}, {"max_entries_day": 0}, {"max_entries_day": True}, {"max_open_positions": "1"}, {"x": 1},
                   {"max_entries_minute": 1001}, {"stop_loss": "0.1"}):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                self.limit(**kw)
        self.assertEqual(self.engine.report()["limits"], {"min_cash": "1"})
        for kw in ({"max_weekly_loss": "0"}, {"max_drawdown": "0"}, {"max_entries_minute": 0}, {"max_entries_day": 1.0}):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_LIMITS$"):
                self.add("s", **kw)

    def test_the_request_of_an_operator(self):
        operate(self.engine, "KALSHI", {"action": "limit_account", "max_open_cost": "5"}, now=1)
        self.assertEqual(self.engine.report()["limits"], {"max_open_cost": "5"})
        with self.assertRaisesRegex(ServiceError, "^INVALID_REQUEST$"):
            operate(self.engine, "KALSHI", {"action": "limit_account", "budget": "5"}, now=1)
        operate(self.engine, "KALSHI", {"action": "limit_account"}, now=1)
        self.assertEqual(self.engine.report()["limits"], {})


for _name in [name for name in dir(EngineTests) if name.startswith("test_")]:
    setattr(RiskTests, _name, None)

if __name__ == "__main__":
    unittest.main()
