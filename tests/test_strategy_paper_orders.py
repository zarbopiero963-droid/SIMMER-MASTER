"""How a decision of a rule becomes a simulated order: delay, attempts, all or nothing, whole shares."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master.execution.paper import PaperLedger
from simmer_master.strategy_paper import EngineError, PaperStrategyEngine
from simmer_master.strategy_paper_mcp import ACTIONS
from tests.test_strategy_paper import TOKEN, book, branch, cond, recipe

LOW, HIGH = branch(cond("LTE", 500000), quantity=4, name="low"), branch(cond("GTE", 700000, "bid_micros"), action="sell", quantity=9, name="high")


class OrderTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.engine = self.reopen()
        self.engine.arm()

    def reopen(self):
        self.ledger = PaperLedger(self.root, "fixture", mode="PAPER", opening_cash="100", fee_rate="0", freshness_ms=5000)
        return PaperStrategyEngine(self.ledger)

    def add(self, *rules, name="s", start=True, **kw):
        self.engine.create(name, token=TOKEN, recipe=recipe(*(rules or (LOW,))), budget="20", now_ms=1, **{"max_quantity": "50", "max_positions": 10} | kw)
        if start:
            self.engine.change(name, "start", now_ms=1)

    def step(self, second, *args, **kw):
        found = self.engine.step(book(second, *args, **kw), now_ms=second * 1000)["results"]
        return found[0]["outcome"] if len(found) == 1 else {row["strategy"]: row["outcome"] for row in found}

    def held(self, name="s"):
        return next(row["quantity"] for row in self.engine.report()["strategies"] if row["strategy"] == name)

    def test_a_late_order_takes_the_first_book_after_the_delay(self):
        self.add(delay_ms=3000)
        self.assertEqual(self.step(10), ["DECIDED"])
        self.assertEqual([self.step(11), self.step(12, ask="0.42")], [["DELAYED"], ["DELAYED"]])
        self.assertEqual(self.held(), "0")
        self.engine = self.reopen()  # it is in the account, not in memory
        self.engine.arm()
        self.assertEqual(self.step(13, ask="0.45"), ["BUY_FILLED", "DECIDED"])
        self.assertEqual((self.held(), self.engine.report()["strategies"][0]["basis"]), ("4", "9/5"))
        self.assertEqual(self.step(15), ["DELAYED"])  # of the second one, that has its own delay
        self.assertEqual(self.step(16), ["BUY_FILLED", "DECIDED"])

    def test_a_late_order_expires_and_stops_with_the_strategy(self):
        self.add(branch(cond("LTE", 500000), expires=5), delay_ms=4000)
        self.step(10)
        self.assertEqual(self.step(15), ["EXPIRED", "DECIDED"])
        self.engine.change("s", "suspend", now_ms=15500)
        self.assertEqual(self.step(16), ["SUSPENDED"])
        self.engine.change("s", "start", now_ms=16500)
        self.assertEqual(self.step(20), ["DECIDED"])

    def test_an_incident_drops_a_late_purchase(self):
        self.add(delay_ms=2000)
        self.step(10)
        self.engine.incident([TOKEN], "TEMPORARY", code="LOST", now_ms=10500)
        self.assertNotIn("BUY_FILLED", [name for second in range(11, 14) for name in self.step(second)])

    def test_protections_are_not_delayed_and_withdraw_what_waits(self):
        self.add(delay_ms=2000, stop_loss="0.1")
        for second, ask in ((10, "0.5"), (12, "0.5")):
            self.step(second, "0.49", ask)
        self.assertEqual(self.held(), "4")
        self.assertEqual(self.step(13, "0.3", "0.35"), ["DELAYED", "STOP_LOSS"])
        self.assertEqual((self.held(), self.engine.report()["strategies"][0]["waiting"]), ("0", False))

    def test_a_sale_takes_the_place_of_a_purchase_that_waits(self):
        self.add(HIGH, LOW, delay_ms=2000)
        for second in (10, 12):
            self.step(second)
        self.assertEqual((self.held(), self.step(13)), ("4", ["DELAYED"]))
        self.assertEqual(self.step(14, "0.7", "0.8"), ["BUY_FILLED", "DECIDED"])
        self.assertEqual(self.step(15, "0.7", "0.8"), ["DELAYED"])  # the same sale is not decided again, or it would never be done
        self.assertEqual(self.step(16, "0.7", "0.8"), ["SELL_FILLED"])
        self.assertEqual(self.held(), "0")

    def test_a_sale_replaces_a_purchase_before_it_is_made(self):
        self.add(HIGH, LOW, delay_ms=3000)
        self.step(10), self.step(13)
        self.assertEqual(self.held(), "4")
        self.assertEqual(self.step(14, "0.7", "0.8"), ["DELAYED", "DECIDED"])
        self.assertEqual(self.step(16, "0.7", "0.8"), ["DELAYED"])  # the purchase was due now
        self.assertEqual(self.step(17, "0.7", "0.8"), ["SELL_FILLED"])

    def test_the_same_order_is_tried_again_only_when_the_book_refused_it(self):
        self.add(branch(cond("LTE", 500000), quantity=4), attempts=3, max_slippage="0.1")
        self.step(10, ask="0.45")
        self.assertEqual(self.step(11, ask="0.6"), ["SLIPPAGE"])
        self.assertEqual(self.step(12, asks=()), ["BUY_UNFILLED"])
        self.assertEqual(self.step(13, ask="0.42"), ["BUY_FILLED", "DECIDED"])  # against the price it was decided on
        for second in (14, 15):
            self.assertEqual(self.step(second, ask="0.6"), ["SLIPPAGE"])
        self.assertTrue(self.engine.report()["strategies"][0]["waiting"])
        self.assertEqual(self.step(16, ask="0.6"), ["SLIPPAGE"])
        self.assertFalse(self.engine.report()["strategies"][0]["waiting"])

    def test_a_limit_is_not_tried_again_and_a_part_is_not_followed(self):
        self.add(attempts=5, max_quantity="3")
        self.step(10)
        self.assertEqual(self.step(11, ask="0.9"), ["MAX_QUANTITY"])
        self.assertFalse(self.engine.report()["strategies"][0]["waiting"])
        self.add(name="t", attempts=5)
        self.step(20, depth="1")
        self.assertEqual(self.step(21, ask="0.5", depth="1")["t"][0], "BUY_PARTIAL")
        self.assertEqual(self.held("t"), "1")
        self.assertEqual(self.step(22, ask="0.9")["t"], ["BUY_FILLED"])  # the new decision, for four

    def test_a_sale_is_tried_again_too(self):
        self.add(branch(cond("GTE", 700000, "ask_micros"), action="sell", quantity=9, name="high"), branch(cond("LTE", 400000), quantity=4), attempts=2)
        self.step(10, "0.3", "0.4"), self.step(11, "0.3", "0.5")
        self.assertEqual((self.held(), self.step(12, "0.6", "0.8")), ("4", ["DECIDED"]))
        self.assertEqual(self.step(13, ask="0.5", bids=()), ["SELL_UNFILLED"])
        self.assertEqual(self.step(14, "0.4", "0.5"), ["SELL_FILLED"])

    def test_time_between_attempts(self):
        self.add(attempts=2, retry_ms=3000)
        self.step(10)
        self.assertEqual([self.step(11, asks=()), self.step(12, ask="0.9"), self.step(13, ask="0.9")], [["BUY_UNFILLED"], ["DELAYED"], ["DELAYED"]])
        self.assertEqual(self.step(14, ask="0.9"), ["BUY_FILLED"])

    def test_all_or_nothing(self):
        self.add(fill_all=True, attempts=2)
        self.step(10)
        self.assertEqual(self.step(11, depth="3"), ["INCOMPLETE"])
        self.assertEqual((self.held(), self.engine.report()["cash"]), ("0", "100"))
        self.assertEqual(self.step(12, asks=(("0.5", "3"), ("0.6", "1")))[0], "BUY_FILLED")
        self.assertEqual(self.held(), "4")
        self.assertEqual(self.step(13, asks=()), ["BUY_UNFILLED"])  # nothing at all is not a part

    def test_whole_shares(self):
        self.add(HIGH, LOW, whole_shares=True, attempts=2)
        self.step(10)
        self.assertEqual(self.step(11, ask="0.6", depth="0.5"), ["BUY_UNFILLED"])
        self.assertEqual(self.step(12, ask="0.6", depth="2.5"), ["BUY_PARTIAL"])
        self.assertEqual(self.held(), "2")
        self.step(13, "0.7", "0.8")
        self.assertEqual(self.step(14, "0.7", "0.8", depth="1.5"), ["SELL_PARTIAL", "DECIDED"])
        self.assertEqual(self.held(), "1")

    def test_whole_shares_with_all_or_nothing_and_an_old_part_of_a_share(self):
        self.add(HIGH, LOW)
        self.step(10), self.step(11, ask="0.6", depth="1.5")
        self.assertEqual(self.held(), "3/2")
        self.engine.change("s", "stop", now_ms=11400)
        self.engine.edit("s", recipe=recipe(HIGH, LOW), budget="20", max_quantity="50", max_positions=10, now_ms=11500, whole_shares=True, fill_all=True)
        self.engine.change("s", "start", now_ms=11600)
        self.step(12, "0.7", "0.8")
        self.assertEqual(self.step(13, "0.7", "0.8"), ["SELL_FILLED"])
        self.assertEqual(self.held(), "0")
        self.step(14)
        self.assertEqual(self.step(15, ask="0.6", depth="3.5"), ["INCOMPLETE"])

    def test_a_group_and_a_copy_keep_them(self):
        terms = dict(delay_ms=2000, attempts=2, retry_ms=1000, fill_all=True, whole_shares=True)
        self.add(start=False, **terms)
        self.engine.duplicate("copy", source="s", now_ms=2)
        self.engine.register_market("one", token="t" * 20, provider="KALSHI", reference={"m": 1}, now_ms=1)
        self.engine.create_group("g", recipe={"version": 1, "branches": [LOW]}, budget="20", market_budget="10", max_markets=2, max_quantity="9", max_positions=2, now_ms=1, **terms)
        self.engine.add_group_market("g", market="one", now_ms=1)
        for row in self.engine.report()["strategies"]:
            self.assertEqual({name: row["settings"][name] for name in terms}, terms)

    def test_values_that_would_never_work_are_refused(self):
        for wrong in (dict(delay_ms=0), dict(delay_ms=60000), dict(delay_ms=True), dict(attempts=0), dict(attempts=101), dict(retry_ms=5), dict(retry_ms=5, attempts=1),
                      dict(fill_all=False), dict(fill_all=1), dict(whole_shares="yes"), dict(whole_shares=1.0), dict(whole_shares=[])):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(EngineError, "ENGINE_LIMITS"):
                self.add(start=False, **wrong)
        self.add(start=False, delay_ms=59999)
        for action in ("create", "create_group", "edit", "edit_group"):
            self.assertLessEqual({"delay_ms", "attempts", "retry_ms", "fill_all", "whole_shares"}, ACTIONS[action][2].keys())


if __name__ == "__main__":
    unittest.main()
