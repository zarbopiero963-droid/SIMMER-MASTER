"""U11-10: one ceiling on the open cost of several PAPER accounts."""
from fractions import Fraction as F
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master.execution.paper import PaperLedger
from simmer_master.strategy_paper import OpenCost, PaperStrategyEngine
from simmer_master.strategy_paper_service import PaperService, ServiceError, load_config
from test_strategy_paper import book, branch, cond, recipe
from test_strategy_paper_service import FAST, ServiceCase

ALWAYS = recipe(branch(cond("GT", 0), quantity=2))



class TotalTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.engines = {name: self.open(name) for name in "ab"}
        for name, engine in self.engines.items():
            engine.register_market("m", token="t", provider="KALSHI", reference={"ticker": "A"}, now_ms=1)
            engine.create("s", token="t", recipe=ALWAYS | {"market": "m"}, budget="50", max_quantity="100", max_positions=50, now_ms=1)
            engine.change("s", "start", now_ms=1)

    def open(self, name):
        engine = PaperStrategyEngine(PaperLedger(self.root, name, mode="PAPER", opening_cash="100", fee_rate="0", freshness_ms=5000))
        engine.arm()
        return engine

    def share(self, limit):
        total = OpenCost(limit)
        for engine in self.engines.values():
            engine.share(total)
        return total

    def step(self, name, second, **kw):
        return self.engines[name].step(book(second, token="t", **kw), now_ms=second * 1000)["results"][0]["outcome"][0]

    def test_it_is_one_for_the_two_accounts_also_after_a_restart(self):
        total = self.share("2.5")
        self.assertEqual([self.step(name, second) for second in (1, 2, 3) for name in "ab"], ["DECIDED"] * 2 + ["BUY_FILLED"] * 2 + ["TOTAL_OPEN_COST"] * 2)
        self.assertEqual((total.costs, total.left()), ({"a": 1, "b": 1}, F(1, 2)))
        self.engines = {name: self.open(name) for name in "ab"}
        total = self.share("2.5")
        self.assertEqual(total.costs, {"a": 1, "b": 1})
        self.assertEqual(self.step("a", 4), "TOTAL_OPEN_COST")
        self.assertEqual([row["reason"] for row in self.engines["a"].events(notices=True) if row["kind"] == "NOT_EXECUTED"], ["TOTAL_OPEN_COST"] * 1)

    def test_a_dutch_begins_only_what_the_place_left_can_pay(self):
        engine = self.engines["a"]
        for n, name in enumerate("xy"):
            engine.register_market(name, token="t" + name, provider="KALSHI", reference={"ticker": name}, now_ms=1)
        engine.create_dutch("d", now_ms=1, shares={"x": 1, "y": 1}, stake="20", max_total="1", complete_within_s=60, if_incomplete="KEEP")
        engine.change_group("d", "start", now_ms=1)
        self.share("5.5")
        self.step("b", 1), self.step("b", 2)  # one of it is taken
        for second in (1, 2):
            for name in "xy":
                engine.step(book(second, token="t" + name), now_ms=second * 1000)
        self.assertEqual((engine.report()["groups"][0]["dutch"]["sets"], engine.report()["groups"][0]["dutch"]["stage"]), (4, "OPEN"))

    def test_what_is_sold_or_settled_gives_the_place_back(self):
        total = self.share("1.5")
        for name in "ab":
            self.step(name, 1)
        self.assertEqual((self.step("a", 2), self.step("b", 2)), ("BUY_FILLED", "TOTAL_OPEN_COST"))
        self.engines["a"].settle("t", outcome="RESOLVED", payout="0", evidence_id="kalshi-result-no-xx", now_ms=2500)
        self.assertEqual(total.left(), F(3, 2))  # it is what is open, not what was lost
        self.assertIn("BUY_FILLED", [self.step("b", second) for second in (3, 4)])

    def test_a_sale_of_another_process_frees_the_place_later_never_too_early(self):
        total = self.share("1.5")
        for second in (1, 2):
            self.step("a", second)
        self.engines["b"].step(book(2, token="t"), now_ms=2000)
        other = self.open("a")  # as the command does
        other.cashout("s", quantity="2", snapshot=book(3, token="t"), now_ms=3000, request="out")
        self.assertEqual((total.costs["a"], self.step("b", 4)), (1, "TOTAL_OPEN_COST"))
        self.engines["a"].change("s", "suspend", now_ms=4000)
        self.engines["a"].step(book(5, token="t"), now_ms=5000)
        self.assertEqual(total.costs["a"], 0)
        self.assertIn("BUY_FILLED", [self.step("b", second) for second in (6, 7)])

    def test_an_account_alone_can_use_all_of_it_and_is_counted_once(self):
        total = self.share("2")
        self.assertEqual([self.step("a", second) for second in range(1, 6)].count("BUY_FILLED"), 2)
        self.assertEqual((total.costs["a"], total.left()), (2, 0))

    def test_without_it_nothing_changes(self):
        for second in range(1, 6):
            self.assertNotIn("TOTAL_OPEN_COST", [self.step(name, second) for name in "ab"])


class ProgramTests(ServiceCase):
    async def test_the_program_counts_every_account_before_the_first_purchase(self):
        first, second = (self.open("KALSHI", name) for name in ("one", "two"))
        for engine in (first, second):
            self.add(engine, "KALSHI")
        program = PaperService({"one": ("KALSHI", 60000, first), "two": ("KALSHI", 60000, second)}, poll_ms=1000, readers=self.world.readers(),
                               open_socket=self.world.socket, total="1.5")
        program.poll = FAST
        async with self.running(program):
            await self.until(lambda: program.status()["total_open_cost"]["left"] != "3/2")
            await self.until(lambda: sum(row["kind"] == "NOT_EXECUTED" for engine in (first, second) for row in engine.events(notices=True)))
        spent = [F(engine.report()["strategies"][0]["basis"]) for engine in (first, second)]
        self.assertTrue(0 < sum(spent) <= F("1.5"), spent)
        self.assertEqual(program.status()["total_open_cost"], {"limit": "3/2", "left": str(F("1.5") - sum(spent))})
        self.assertIsNone(self.service(kalshi=first).status()["total_open_cost"])


class ConfigurationTests(unittest.TestCase):
    def test_the_amount_is_checked(self):
        with TemporaryDirectory() as folder:
            path, good = Path(folder) / "c.json", {"version": 1, "mode": "PAPER", "root": folder, "poll_ms": 1000, "accounts": [
                {"account": "a", "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 5000}]}
            for value in ("150", "0.5"):
                path.write_text(json.dumps(good | {"total_open_cost": value}))
                self.assertEqual(load_config(path)["total_open_cost"], value)
            for wrong in ("0", "-1", "", 150, None, True, "x", "1/2", ["1"]):
                path.write_text(json.dumps(good | {"total_open_cost": wrong}))
                with self.subTest(wrong), self.assertRaisesRegex(ServiceError, "INVALID_CONFIGURATION"):
                    load_config(path)


if __name__ == "__main__":
    unittest.main()
