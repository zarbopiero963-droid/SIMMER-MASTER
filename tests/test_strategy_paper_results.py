"""Results of closed positions: figures, periods, groupings, CSV. Offline and synthetic; every figure is computed by hand."""
import csv
import io
from fractions import Fraction as F
import unittest
from unittest.mock import patch

from simmer_master import strategy_paper_results as module
from simmer_master.strategy_paper import EngineError
from simmer_master.strategy_paper_service import operate
from test_strategy_paper import EngineTests, book, branch, cond, recipe

ALWAYS = recipe(branch(cond("GT", 0), quantity=10))
DAY = 86400


class ResultTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here. A round buys ten shares at 0.5 and sells them."""

    def round(self, second, bid, name="s"):
        self.step(second)
        self.assertEqual(self.step(second + 1)[name][0], "BUY_FILLED")
        self.engine.cashout(name, quantity="10", snapshot=book(second + 2, bid=bid, ask="0.95"), now_ms=(second + 2) * 1000, request=f"r{second}{name}")

    def rounds(self, *bids, start=1, every=100, **kw):
        self.add("s", ALWAYS, budget="50", cap="1000", **kw)
        for n, bid in enumerate(bids):
            self.round(start + n * every, bid)

    def total(self, **kw):
        return self.engine.results(**kw)["total"]

    def some(self, *names, **kw):
        total = self.total(**kw)
        return tuple(total[name] for name in names)

    def test_nothing_yet_is_null_and_not_zero(self):
        self.add("s", ALWAYS)
        got = self.engine.results()
        self.assertEqual({got["total"][name] for name in ("win_rate", "profit_factor", "yield", "average_minutes", "longest_minutes", "entry_slippage")}, {None})
        self.assertEqual((got["total"]["positions"], got["total"]["realized_net"], got["curve"]), (0, "0", []))
        self.assertEqual(self.engine.positions(), {"found": 0, "next": None, "positions": []})

    def test_the_figures(self):
        """+1, -1, -2, +3, 0 on positions of 5: won 4, lost 3, best 1, then down to -2."""
        self.rounds("0.6", "0.4", "0.3", "0.8", "0.5")
        self.assertEqual(self.some("realized_net", "won", "lost", "even", "void", "positions"), ("1", 2, 2, 1, 0, 5))
        self.assertEqual(self.some("won_net", "lost_net", "profit_factor", "win_rate"), ("4", "-3", "1.333333", "0.5"))
        self.assertEqual(self.some("max_drawdown", "longest_wins", "longest_losses"), ("3", 1, 2))
        self.assertEqual(self.some("closed_cost", "closed_net", "yield"), ("25", "1", "0.04"))
        self.assertEqual((self.some("roi"), self.some("roi", strategy="s")), (("0.01",), ("0.02",)))  # of 100 and of 50
        self.assertEqual(self.some("average_minutes", "longest_minutes"), ("0.016667", "0.016667"))

    def test_without_losses_there_is_no_profit_factor(self):
        self.rounds("0.6", "0.6")
        self.assertEqual(self.some("profit_factor", "win_rate", "longest_wins", "max_drawdown"), (None, "1", 2, "0"))

    def test_the_fees_are_in_the_cost_and_in_the_result(self):
        self.root = self.root / "fees"
        self.root.mkdir(0o700)
        self.engine = self.reopen(fee="0.02")
        self.engine.arm()
        self.rounds("0.6")  # 5 + 0.05, then 6 - 0.048
        self.assertEqual(self.some("realized_net", "fees", "closed_cost"), ("0.902", "0.098", "5.05"))
        row = self.engine.positions()["positions"][0]
        self.assertEqual((row["cost"], row["returned"], row["fees"], row["net"]), ("5.05", "5.952", "0.098", "0.902"))

    def test_a_part_counts_as_money_on_its_day_and_as_a_position_at_the_end(self):
        self.add("s", ALWAYS, budget="50", cap="10", positions=1)
        self.step(1), self.step(2)
        self.engine.cashout("s", quantity="4", snapshot=book(3, bid="0.6", ask="0.95"), now_ms=3000, request="a")
        self.assertEqual(self.some("realized_net", "positions", "closed_net"), ("0.4", 0, "0"))
        self.engine.cashout("s", quantity="6", snapshot=book(DAY + 3, bid="0.4", ask="0.95"), now_ms=(DAY + 3) * 1000, request="b")
        got = self.engine.results(by="day")
        self.assertEqual([(row["day"], row["realized_net"], row["positions"], row["closed_net"]) for row in got["rows"]],
                         [("1970-01-01", "0.4", 0, "0"), ("1970-01-02", "-0.6", 1, "-0.2")])
        self.assertEqual(got["curve"], [{"day": "1970-01-01", "net": "0.4", "total": "0.4"}, {"day": "1970-01-02", "net": "-0.6", "total": "-0.2"}])
        self.assertEqual(self.engine.positions()["positions"], [{
            "strategy": "s", "group": None, "market": ALWAYS["market"], "opened_ms": 2000, "closed_ms": (DAY + 3) * 1000, "quantity": "10", "cost": "5",
            "returned": "4.8", "fees": "0", "net": "-0.2", "result": "LOST", "closed_by": "CASHOUT"}])

    def test_the_cost_that_leaves_is_a_share_of_what_is_left(self):
        """#292 R1: ten at 0.5, five sold, ten more at 0.6; then all sold, or the result is known."""
        for last in ("sold", "won"):
            with self.subTest(last):
                self.setUp()
                self.add("s", recipe(branch(cond("EQ", 500000), quantity=10, name="a"), branch(cond("EQ", 600000), quantity=10, name="b")),
                         budget="50", cap="15", positions=9)
                self.step(1), self.step(2)
                self.engine.cashout("s", quantity="5", snapshot=book(3, bid="0.5", ask="0.95"), now_ms=3000, request="a")
                self.step(4, bid="0.55", ask="0.6"), self.step(5, bid="0.55", ask="0.6")
                if last == "won":
                    self.engine.settle("tok", outcome="RESOLVED", payout="1", evidence_id="result-0001-abcdef", now_ms=6000)
                else:
                    self.engine.cashout("s", quantity="15", snapshot=book(6, bid="0.7", ask="0.95"), now_ms=6000, request="b")
                row, = self.engine.positions()["positions"]
                self.assertEqual((row["quantity"], row["cost"], row["returned"], row["net"]), ("20", "11", *(("17.5", "6.5") if last == "won" else ("13", "2"))))
                self.assertEqual([part["net"] for part in self.engine.results(by="strategy")["curve"]], [row["net"]])

    def test_a_group_has_its_hedges_and_a_strategy_has_not(self):
        for name, token in (("yes", "ty"), ("no", "tn")):
            self.engine.register_market(name, token=token, provider="kalshi", reference={"m": 1}, now_ms=1)
        self.engine.create_group("g", recipe={"version": 1, "branches": [branch({"op": "ONCE", "condition": cond("GT", 0)}, quantity=10)]}, budget="40",
                                 market_budget="20", max_markets=2, max_quantity="100", max_positions=1, now_ms=1)
        parent = self.engine.add_group_market("g", market="yes", now_ms=1)
        self.engine.create_hedge("h", parent=parent, token="tn", loss="0.1", ratio="1", budget="20", now_ms=1)
        self.engine.change("h", "start", now_ms=1), self.engine.change_group("g", "start", now_ms=1)
        for n, bid in ((1, "0.49"), (2, "0.49"), (3, "0.4")):
            self.engine.step(book(n, bid=bid, token="ty"), now_ms=n * 1000)
        self.engine.step(book(4, token="tn"), now_ms=4000)
        self.engine.cashout("h", quantity="10", snapshot=book(5, bid="0.6", ask="0.95", token="tn"), now_ms=5000, request="a")
        self.assertEqual([self.some("realized_net", **kw)[0] for kw in ({"group": "g"}, {"strategy": parent}, {"strategy": "h"})], ["1", "0", "1"])

    def test_the_longest_is_not_the_shortest_and_the_first_rows_stay(self):
        self.add("s", ALWAYS, budget="50", cap="1000")
        self.round(1, "0.6")
        self.step(101), self.step(102)
        self.engine.cashout("s", quantity="10", snapshot=book(222, bid="0.6", ask="0.95"), now_ms=222000, request="b")
        self.assertEqual(self.some("average_minutes", "longest_minutes"), ("1.008333", "2"))
        self.add("t", ALWAYS, budget="20", cap="1000")
        self.round(301, "0.6", "t")
        with patch.object(module, "MOST_ROWS", 1):
            got = self.engine.results(by="strategy")
        self.assertEqual(([row["strategy"] for row in got["rows"]], got["rows_found"]), (["s"], 2))

    def test_a_decision_of_an_old_program_still_buys(self):
        """#292 R1: before #280 the ASK was not kept with the decision."""
        for kw, want in (({}, "BUY_FILLED"), ({"max_slippage": "0.1"}, "SLIPPAGE_UNKNOWN")):
            with self.subTest(kw):
                self.setUp()
                self.add("s", ALWAYS, budget="50", cap="10", **kw)
                self.step(1)
                with self.ledger._connect() as con:
                    con.execute("UPDATE ps_strategies SET pending=json_remove(pending,'$.ask')")
                self.assertEqual(self.step(2)["s"][0], want)
        self.setUp()
        self.add("s", ALWAYS, budget="50", cap="10")
        self.step(1)
        with self.ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET pending=json_remove(pending,'$.ask')")
        self.step(2)
        self.assertEqual(self.some("entry_slippage", "entries_with_slippage"), (None, 0))

    def test_a_period_takes_its_start_and_not_its_end(self):
        self.rounds("0.6", "0.4", "0.3")  # closed at 3, 103 and 203 seconds
        self.assertEqual(self.some("realized_net", "positions", from_ms=103000, to_ms=203000), ("-1", 1))
        self.assertEqual(self.some("realized_net", "positions", from_ms=103000), ("-3", 2))
        self.assertEqual(self.some("realized_net", "positions", to_ms=103000), ("1", 1))
        self.assertEqual(self.engine.positions(from_ms=103000, to_ms=203000)["found"], 1)

    def test_a_result_and_a_void_market(self):
        for outcome, payout, want in (("RESOLVED", "1", ("5", 1, 0, 0)), ("RESOLVED", "0", ("-5", 0, 1, 0)), ("VOID", None, ("0", 0, 0, 1))):
            with self.subTest(outcome=outcome, payout=payout):
                self.setUp()
                self.add("s", ALWAYS, budget="50", cap="10")
                self.add("empty", recipe(branch(cond("LT", 0), quantity=1)))
                self.step(1), self.step(2)
                self.engine.settle("tok", outcome=outcome, payout=payout, evidence_id="result-0001-abcdef", now_ms=9000)
                self.assertEqual(self.some("realized_net", "won", "lost", "void"), want)
                row, = self.engine.positions()["positions"]
                self.assertEqual((row["closed_by"], row["closed_ms"], row["returned"]), (outcome, 9000, str(5 + int(want[0]))))
                self.assertEqual(self.total()["win_rate"], None if outcome == "VOID" else payout)

    def test_it_agrees_with_the_account_also_after_a_restart(self):
        self.rounds("0.6", "0.37", "0.81")
        self.step(401), self.step(402)  # and one that stays open
        before = self.engine.results(by="strategy"), self.engine.positions()
        self.assertEqual(F(self.of("s")["realized_net"]), F(before[0]["total"]["realized_net"]))
        self.assertEqual(before[1]["found"], 3)
        self.engine = self.reopen()
        self.assertEqual((self.engine.results(by="strategy"), self.engine.positions()), before)

    def test_the_slippage_of_an_entry_is_from_the_price_that_was_decided_on(self):
        self.add("s", ALWAYS, budget="50", cap="10")
        self.step(1), self.step(2, ask="0.52")
        self.assertEqual(self.some("entry_slippage", "entries_with_slippage"), ("0.2", 1))

    def test_the_slippage_has_no_fees(self):
        self.root = self.root / "slip"
        self.root.mkdir(0o700)
        self.engine = self.reopen(fee="0.02")
        self.engine.arm()
        self.add("s", ALWAYS, budget="50", cap="10")
        self.step(1), self.step(2, ask="0.52")
        self.assertEqual(self.some("entry_slippage", "entries_with_slippage"), ("0.2", 1))
        self.assertNotEqual(self.total()["fees"], "0")

    def test_by_strategy_group_market_and_month(self):
        for market in "ab":
            self.engine.register_market(market, token="t" + market, provider="kalshi", reference={"m": market}, now_ms=1)
        self.engine.create_group("g", recipe={"version": 1, "branches": ALWAYS["branches"]}, budget="40", market_budget="20", max_markets=2,
                                 max_quantity="10", max_positions=1, now_ms=1)
        names = {market: self.engine.add_group_market("g", market=market, now_ms=1) for market in "ab"}
        self.engine.change_group("g", "start", now_ms=1)
        for n in (1, 2):
            for market in "ab":
                self.engine.step(book(n, token="t" + market), now_ms=n * 1000)
        for market, bid in (("a", "0.7"), ("b", "0.4")):
            self.engine.cashout(names[market], quantity="10", snapshot=book(3, bid=bid, ask="0.95", token="t" + market), now_ms=3000, request=market)
        self.rounds("0.6", start=DAY * 31 + 1)

        def rows(by, **kw):
            return [(row[by], row["realized_net"]) for row in self.engine.results(by=by, **kw)["rows"]]
        self.assertEqual(rows("group"), [("g", "1"), (None, "1")])
        self.assertEqual(rows("market"), [("a", "2"), ("b", "-1"), (ALWAYS["market"], "1")])
        self.assertEqual(rows("month"), [("1970-01", "1"), ("1970-02", "1")])
        self.assertEqual(dict(rows("strategy")), {names["a"]: "2", names["b"]: "-1", "s": "1"})
        self.assertEqual((rows("market", group="g"), rows("market", strategy=names["b"])), ([("a", "2"), ("b", "-1")], [("b", "-1")]))
        self.assertEqual(self.some("roi", group="g"), ("0.025",))

    def test_a_series_is_the_longest_and_a_void_market_does_not_end_it(self):
        def row(result):
            net = {"WON": F(1), "LOST": F(-1)}.get(result, F(0))
            return {"result": result, "net": net, "cost": F(5), "opened_ms": 0, "closed_ms": 60000}
        got = module.measure([], [row(result) for result in ("WON", "VOID", "WON", "LOST", "WON", "EVEN", "LOST", "LOST", "EVEN", "LOST")])
        self.assertEqual((got["longest_wins"], got["longest_losses"], got["win_rate"]), (2, 2, "0.428571"))

    def test_a_day_with_only_purchases_is_not_in_the_curve(self):
        self.add("s", ALWAYS)
        self.step(1), self.step(2)
        got = self.engine.results(by="day")
        self.assertEqual((got["curve"], [row["day"] for row in got["rows"]]), ([], ["1970-01-01"]))

    def test_an_account_that_does_not_add_up_gives_no_figures(self):
        self.rounds("0.6")
        with self.engine._ledger._connect() as con:
            con.execute("UPDATE ps_strategies SET realized='7'")
        for ask in (self.engine.results, self.engine.positions):
            with self.assertRaisesRegex(EngineError, "^ENGINE_RECONCILIATION$"):
                ask()

    def test_pages_and_csv(self):
        self.rounds("0.6", "0.4", "0.3")
        first, second = (self.engine.positions(after=after, limit=2, csv=True) for after in (0, 2))
        self.assertEqual((first["found"], first["next"], second["next"]), (3, 2, None))
        rows = list(csv.DictReader(io.StringIO(first["csv"] + second["csv"])))
        self.assertEqual([row["net"] for row in rows], ["1", "-1", "-2"])
        self.assertEqual(tuple(rows[0]), module.COLUMNS)
        plain = self.engine.positions()["positions"]
        self.assertEqual(rows, [{name: "" if value is None else str(value) for name, value in row.items()} for row in plain])
        self.assertEqual(self.engine.positions(limit=3)["next"], None)

    def test_long_answers_keep_the_newest_days_and_tell_how_many_there_are(self):
        self.rounds("0.6", "0.6", "0.6", every=DAY)
        old = module.MOST_DAYS, module.MOST_ROWS
        module.MOST_DAYS = module.MOST_ROWS = 2
        try:
            got = self.engine.results(by="day")
        finally:
            module.MOST_DAYS, module.MOST_ROWS = old
        self.assertEqual(([row["total"] for row in got["curve"]], got["curve_days"]), (["2", "3"], 3))
        self.assertEqual(([row["day"] for row in got["rows"]], got["rows_found"]), (["1970-01-02", "1970-01-03"], 3))

    def test_how_an_amount_is_shown(self):
        self.assertEqual([module.shown(value) for value in (None, F(0), F(-1, 3), F(100), F(1, 10 ** 7), F(-5, 2))], [None, "0", "-0.333333", "100", "0", "-2.5"])

    def test_what_cannot_be_asked(self):
        self.add("s", ALWAYS)
        for kw in ({"by": "sport"}, {"by": 1}, {"strategy": "s", "group": "g"}, {"from_ms": 5, "to_ms": 5}):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_RESULTS$"):
                self.engine.results(**kw)
        for kw in ({"limit": 0}, {"limit": 101}, {"after": -1}, {"after": True}, {"csv": 1}):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_PAGE$"):
                self.engine.positions(**kw)
        for kw in ({"strategy": "none"}, {"group": "none"}, {"from_ms": "1"}):
            with self.subTest(kw), self.assertRaises(ValueError):
                self.engine.results(**kw)

    def test_the_request_of_an_operator_changes_nothing(self):
        self.rounds("0.6")
        before = self.engine.report(), self.engine.events(after=0, limit=100)
        self.assertEqual(operate(self.engine, "KALSHI", {"action": "results", "by": "month"}, now=1)["total"]["won"], 1)
        self.assertEqual(operate(self.engine, "KALSHI", {"action": "positions", "csv": True}, now=1)["found"], 1)
        self.assertEqual((self.engine.report(), self.engine.events(after=0, limit=100)), before)


for _name in [name for name in dir(EngineTests) if name.startswith("test_")]:
    setattr(ResultTests, _name, None)

if __name__ == "__main__":
    unittest.main()
