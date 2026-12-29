"""Backtest of PAPER strategies with their own engine: offline, no provider, no accounts of the program."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from simmer_master.execution.paper import PaperLedger, Snapshot
from simmer_master.strategy_paper import EngineError, PaperStrategyEngine
from simmer_master.strategy_paper_mcp import ACTIONS
from simmer_master.strategy_paper_replay import ReplayError, load, main, parse, replay, walk
from simmer_master.strategy_paper_service import SOURCES, ServiceError, operate
from tests.test_strategy_paper import branch, cond, recipe

CHECK = SOURCES["KALSHI"].check
ONE, TWO, THREE, OTHER = ({"token": SOURCES["KALSHI"].pair(name)[0], "reference": {"ticker": name}} for name in ("KXA-1", "KXA-2", "KXA-3", "KXA-1"))
OTHER = OTHER | {"token": SOURCES["KALSHI"].pair("KXA-1")[1]}
MARKETS = {"one": ONE, "two": TWO, "three": THREE, "other": OTHER}


def line(at, market, bid, ask, size="100", *extra):
    return ["book", at, MARKETS[market]["token"], [[bid, size]] if bid else [], [[ask, size]] if ask else [], *extra]


def result(at, market, value):
    return ["result", at, MARKETS[market]["token"], value]


def text(rows, names=("one", "two"), **head):
    first = {"format": "simmer-master-paper-tape", "version": 1, "source": "synthetic", "provider": "KALSHI", "markets": {name: MARKETS[name] for name in names}} | head
    return "".join(json.dumps(row) + "\n" for row in (first, *rows))


def tape(rows, **kw):
    raw = text(rows, **kw)
    return parse(raw.splitlines(), hashlib.sha256(raw.encode()).hexdigest())


class ReplayTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.engine = PaperStrategyEngine(PaperLedger(self.root, "mine", mode="PAPER", opening_cash="100", fee_rate="0.07", freshness_ms=1000))
        for name in ("one", "two"):
            self.engine.register_market(name, provider="KALSHI", now_ms=1, **MARKETS[name])

    def add(self, name, market="one", *, budget="10", rule=None, **kw):
        self.engine.create(name, token=MARKETS[market]["token"], recipe=recipe(rule or branch(cond("LT", 500000)), market=market), budget=budget,
                           **{"max_quantity": "20", "max_positions": 10} | kw, now_ms=1)

    def run_on(self, rows, *, fee="0", **kw):
        document = self.engine.export_settings(provider="KALSHI", now_ms=2)
        return replay(document, tape(rows, names=("one", "other", "two")), check=CHECK, opening_cash="100", fee_rate=fee, **kw)

    def test_the_same_facts_as_the_program(self):
        """The one proof that matters: the replay writes what the PAPER program writes with the same prices."""
        self.add("s", max_quantity="2", stop_loss="0.2", take_profit="0.2")
        rows = [line(1000 * n, "one", bid, ask) for n, (bid, ask) in enumerate((("0.44", "0.45"), ("0.45", "0.46"), ("0.6", "0.62"), ("0.41", "0.42"),
                ("0.42", "0.43"), ("0.3", "0.35"), ("0.31", "0.35")), 1)] + [result(8000, "one", "1")]
        document = self.engine.export_settings(provider="KALSHI", now_ms=2)
        found = replay(document, tape(rows), check=CHECK, opening_cash="100", fee_rate="0.07")
        self.engine.change("s", "start", now_ms=1000)
        self.engine.arm()
        for _, at, token, *rest in rows[:-1]:
            sides = [tuple(map(tuple, side)) for side in rest]
            self.engine.step(Snapshot(token, at, str(at), str(at), at, *sides, *sides, "OPEN"), now_ms=at)
        self.engine.settle(ONE["token"], outcome="RESOLVED", payout="1", evidence_id="a-result-long-enough", now_ms=8000)
        self.assertEqual(found["results"], self.engine.results(by="strategy"))
        self.assertGreater(found["results"]["total"]["positions"], 1)
        self.assertEqual({kind: found["events"].get(kind) for kind in ("TAKE_PROFIT", "STOP_LOSS")}, {"TAKE_PROFIT": 1, "STOP_LOSS": 1})
        self.assertEqual((found["mode"], found["used"], found["tape"]["source"]), ("BACKTEST", {"books": 7, "results": 1}, "synthetic"))

    def test_an_action_never_fills_on_the_price_it_was_decided_on(self):
        self.add("s")
        only = self.run_on([line(1000, "one", "0.4", "0.45")])
        self.assertEqual((only["open"], only["results"]["total"]["fees"]), ([], "0"))
        after = self.run_on([line(1000, "one", "0.4", "0.45"), line(2000, "one", "0.4", "0.48")])
        self.assertEqual(after["open"], [{"strategy": "s", "market": "one", "quantity": "2", "cost": "0.96", "at_last_bid": "0.8"}])
        self.assertEqual((after["open_cost"], after["open_at_last_bid"], after["net_with_open"]), ("0.96", "0.8", "-0.16"))

    def test_several_strategies_on_one_shared_budget(self):
        self.add("a"), self.add("b", "two")
        rows = [line(at, name, "0.4", "0.45") for at in (1000, 2000, 3000) for name in ("one", "two")]
        free = self.run_on(rows)
        self.assertEqual({row["strategy"] for row in free["open"]}, {"a", "b"})
        pool = [{"pool": "both", "budget": "1", "strategies": ["a", "b"], "groups": []}]
        shared = self.run_on(rows, pools=pool)
        self.assertLessEqual(float(shared["open_cost"]), 1)
        self.assertIn("SHARED_BUDGET", shared["not_executed"])
        limited = self.run_on(rows, limits={"max_open_cost": "1"})
        self.assertLessEqual(float(limited["open_cost"]), 1)

    def test_groups_and_hedges_go_with_their_markets(self):
        self.engine.create_group("g", recipe={"version": 1, "branches": recipe(branch(cond("LT", 500000)))["branches"]}, budget="10", market_budget="5", max_markets=5, max_quantity="20", max_positions=10, now_ms=1)
        self.add("s")
        self.engine.register_market("other", provider="KALSHI", now_ms=1, **OTHER)
        self.engine.create_hedge("h", parent="s", token=OTHER["token"], loss="0.05", ratio="1", budget="5", now_ms=1)
        rows = [line(1000 * n + place, name, *prices[name]) for n, prices in enumerate((
            {"one": ("0.4", "0.45"), "other": ("0.55", "0.6"), "two": ("0.4", "0.45")}, {"one": ("0.4", "0.45"), "other": ("0.55", "0.6"), "two": ("0.4", "0.45")},
            {"one": ("0.2", "0.55"), "other": ("0.45", "0.8"), "two": ("0.4", "0.45")}, {"one": ("0.2", "0.55"), "other": ("0.45", "0.8"), "two": ("0.4", "0.45")}), 1)
            for place, name in enumerate(("one", "other", "two"))]
        found = self.run_on(rows, groups={"g": ["one", "two"]}, by="group")
        self.assertIn("h", {row["strategy"] for row in found["open"]})
        self.assertEqual(sum(row["strategy"].startswith("g") for row in found["open"]), 2)
        self.assertEqual(self.run_on(rows)["without_prices"], [])
        with self.assertRaisesRegex(ReplayError, "MARKET_NOT_ON_TAPE"):
            self.run_on(rows, groups={"g": ["three"]})

    def test_a_harder_past(self):
        self.add("s", rule=branch(cond("LT", 900000), quantity=4))
        rows = [line(1000 * second, "one", "0.4", "0.45", "3") for second in range(1, 21)]
        plain = self.run_on(rows)
        self.assertEqual(plain["used"], {"books": 20})
        self.assertEqual(self.run_on(rows, stress={"gap_ms": 5000})["used"], {"books": 4, "books_too_close": 16})
        thin = self.run_on(rows, stress={"depth_share": "0.5"})
        self.assertEqual(thin["used"], {"books": 20})
        once = [self.run_on(rows[:2], stress=stress)["open"][0]["quantity"] for stress in (None, {"depth_share": "0.5"})]
        self.assertEqual(once, ["3", "1.5"])  # four asked for, and what there was
        worse = self.run_on(rows, stress={"worse_price": "0.05"})
        self.assertEqual((plain["open"][0]["at_last_bid"], round(float(worse["open"][0]["at_last_bid"]) / float(worse["open"][0]["quantity"]), 6)),
                         (str(round(float(plain["open"][0]["quantity"]) * .4, 6)).removesuffix(".0"), 0.35))
        empty = self.run_on(rows, stress={"empty_every": 2})
        self.assertEqual(empty["used"], {"books": 20, "books_emptied": 10})
        dark = self.run_on(rows, stress={"outages": [[5000, 9000]]})
        self.assertEqual(dark["used"], {"books": 16, "books_in_outages": 4})
        self.assertEqual(sum(count for kind, count in dark["events"].items() if "INCIDENT" in kind or "FEED" in kind) > 0, True, dark["events"])
        for wrong in ({"gap_ms": -1}, {"depth_share": "0"}, {"depth_share": "2"}, {"worse_price": "1"}, {"empty_every": 1}, {"outages": [[2, 1]]}, {"luck": 1}, [], {"gap_ms": True}):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ReplayError, "STRESS_INVALID"):
                self.run_on(rows, stress=wrong)

    def test_failures_recorded_on_the_tape_and_markets_that_end(self):
        self.add("a"), self.add("b", "two")
        rows = [line(1000, "one", "0.4", "0.45"), line(1000, "two", "0.4", "0.45"), line(2000, "one", "0.4", "0.45"), line(2000, "two", "0.4", "0.45"),
                ["down", 2500, ONE["token"], "TEMPORARY"], result(3000, "one", None), result(3000, "two", "0")]
        found = self.run_on(rows)
        self.assertEqual((found["used"], found["open"]), ({"books": 4, "failures": 1, "results": 2}, []))
        total = found["results"]["total"]
        self.assertEqual((found["events"]["INCIDENT_OPENED"], found["events"]["INCIDENT_CLOSED"]), (1, 1))
        self.assertEqual((total["void"], total["lost"], total["realized_net"]), (1, 1, "-0.9"))

    def test_rules_on_the_game_and_on_its_start(self):
        self.add("game", rule=branch(cond("GTE", 60, "game_minute")))
        self.add("start", rule=branch(cond("LT", 5, "minutes_to_start")))
        begin = 1_000_000
        rows = [line(begin + n, "one", "0.4", "0.45", "100", extra) for n, extra in enumerate((
            {"game": {"game_minute": 59}, "start_ms": begin + 600_000}, {"game": {"game_minute": 60}, "start_ms": begin + 600_000}, {"game": {"game_minute": 10}, "start_ms": begin + 600_000}))]
        self.assertEqual([row["strategy"] for row in self.run_on(rows)["open"]], ["game"])
        late = [row[:5] + [{"start_ms": begin + 60_000}] for row in rows]
        self.assertEqual([row["strategy"] for row in self.run_on(late)["open"]], ["start"])

    def test_the_same_outcome_under_another_name_and_a_price_never_seen(self):
        self.add("s")
        document = self.engine.export_settings(provider="KALSHI", now_ms=2)
        document["markets"]["mine"] = document["markets"].pop("one")
        document["strategies"][0]["settings"]["recipe"]["market"] = "mine"
        found = replay(document, tape([line(1000, "one", None, "0.45"), line(2000, "one", None, "0.45")]), check=CHECK, opening_cash="100", fee_rate="0")
        self.assertEqual(found["open"], [{"strategy": "s", "market": "one", "quantity": "2", "cost": "0.9", "at_last_bid": None}])
        self.assertEqual((found["open_cost"], found["open_at_last_bid"], found["net_with_open"]), ("0.9", None, None))
        blind = walk({"s": document}, tape([line(1000 * n, "one", None, "0.45") for n in range(1, 7)]), train_ms=2000, test_ms=2000, check=CHECK, opening_cash="100", fee_rate="0")
        self.assertEqual([period["code"] for period in blind["periods"]], ["NO_BID_FOR_OPEN"] * 2)
        moved = replay(document, tape([line(1000, "two", "0.4", "0.45"), line(2000, "two", "0.4", "0.45")]), check=CHECK, opening_cash="100", fee_rate="0", markets={"mine": "two"})
        self.assertEqual([row["market"] for row in moved["open"]], ["two"])  # what is asked for comes before the same outcome
        document["provider"] = "POLYMARKET"  # the same words mean nothing there: it has to be said which market it is
        with self.assertRaisesRegex(ReplayError, "MARKET_NOT_ON_TAPE"):
            replay(document, tape([line(1000, "one", None, "0.45")]), check=CHECK, opening_cash="100", fee_rate="0")
        self.assertEqual(replay(document, tape([line(1000, "one", None, "0.45")]), check=CHECK, opening_cash="100", fee_rate="0", markets={"mine": "one"})["used"], {"books": 1})

    def test_what_had_no_prices_is_said(self):
        self.add("a"), self.add("b", "two")
        self.assertEqual(self.run_on([line(1000, "one", "0.4", "0.45")])["without_prices"], ["b"])
        document = self.engine.export_settings(provider="KALSHI", now_ms=2)
        with self.assertRaisesRegex(ReplayError, "NO_PRICES_IN_PERIOD"):
            replay(document, tape([line(1000, "one", "0.4", "0.45")]), check=CHECK, opening_cash="100", fee_rate="0", from_ms=5000)
        with self.assertRaises(EngineError):
            replay({}, tape([line(1000, "one", "0.4", "0.45")]), check=CHECK, opening_cash="100", fee_rate="0")

    def test_a_tape_is_whole_or_refused(self):
        good = [line(1000, "one", "0.4", "0.45"), line(1000, "two", "0.4", "0.45", "1", {"game": {"minute": 3}, "start_ms": 900})]
        self.assertEqual(len(tape(good).rows), 2)
        book = good[0]
        for name, rows in {
                "order": [line(2000, "one", "0.4", "0.45"), line(1000, "two", "0.4", "0.45")], "twice": [book, book], "after": [book, result(2000, "one", "1"), line(3000, "one", "0.4", "0.45")],
                "unknown": [book[:2] + [THREE["token"]] + book[3:]], "price": [line(1000, "one", "0.4", "1.2")], "size": [line(1000, "one", "0.4", "0.45", "0")],
                "number": [line(1000, "one", 0.4, "0.45")], "kind": [["trade", 1000, ONE["token"], "1"]], "extra": [line(1000, "one", "0.4", "0.45", "1", {"x": 1})],
                "game": [line(1000, "one", "0.4", "0.45", "1", {"game": {"minute": 1.5}})], "payout": [book, result(2000, "one", "2")], "down": [book, ["down", 2000, ONE["token"], "MAYBE"]],
                "time": [line(True, "one", "0.4", "0.45")], "row": [book, {}]}.items():
            with self.subTest(name), self.assertRaisesRegex(ReplayError, "TAPE_INVALID"):
                tape(rows)
        for head in ({"version": 2}, {"version": True}, {"source": "real"}, {"format": "x"}, {"markets": {}}, {"markets": {"a": ONE, "b": ONE}}, {"more": 1}):
            with self.subTest(head=head), self.assertRaisesRegex(ReplayError, "TAPE_INVALID"):
                tape(good, **head)
        with self.assertRaisesRegex(ReplayError, "TAPE_EMPTY"):
            tape([])
        with self.assertRaisesRegex(ReplayError, "TAPE_INVALID"):
            parse(['{"format":1,"format":2}'], "x")
        with self.assertRaisesRegex(ReplayError, "TAPE_INVALID"):
            parse(text(good).splitlines()[:-1] + ['["book",1000'], "x")  # cut short

    def test_the_file_is_private_and_its_digest_is_of_what_was_read(self):
        path = self.root / "a.jsonl"
        raw = text([line(1000, "one", "0.4", "0.45")])
        path.write_text(raw)
        path.chmod(0o644)
        with self.assertRaisesRegex(ReplayError, "TAPE_NOT_PRIVATE"):
            load(path)
        path.chmod(0o600)
        self.assertEqual(load(path).sha256, hashlib.sha256(raw.encode()).hexdigest())
        (self.root / "b.jsonl").symlink_to(path)
        for name in ("b.jsonl", "c.jsonl"):
            with self.assertRaisesRegex(ReplayError, "TAPE_UNAVAILABLE"):
                load(self.root / name)

    def test_periods_not_looked_at_before(self):
        self.add("s", rule=branch(cond("LT", 500000), quantity=2))
        low = self.engine.export_settings(provider="KALSHI", now_ms=2)
        high = json.loads(json.dumps(low))
        high["strategies"][0]["settings"]["recipe"]["branches"][0]["quantity"] = 5
        rising = [line(1000 * n, "one", f"0.{20 + n}", f"0.{21 + n}") for n in range(1, 11)]
        falling = [line(1000 * n, "one", f"0.{40 - n}", f"0.{41 - n}") for n in range(11, 21)]
        found = walk({"low": low, "high": high}, tape(rising + falling), train_ms=10000, test_ms=5000, check=CHECK, opening_cash="100", fee_rate="0")
        first = found["periods"][0]
        self.assertEqual((first["train_from_ms"], first["test_from_ms"], first["test_to_ms"], first["chosen"]), (1000, 11000, 16000, "high"))
        self.assertGreater(float(first["train_net"]["high"]), float(first["train_net"]["low"]))
        self.assertLess(float(first["test_net"]), 0)  # what was best before was not best after: it is said
        self.assertEqual(found["test_periods"], len(found["periods"]))
        holed = walk({"low": low}, tape(rising + [line(90000, "one", "0.4", "0.45")]), train_ms=10000, test_ms=40000, check=CHECK, opening_cash="100", fee_rate="0")
        self.assertEqual([period.get("code") for period in holed["periods"]], ["NO_PRICES_IN_PERIOD"] * 2)
        self.assertEqual((holed["test_periods"], holed["test_net"]), (0, "0"))
        for wrong in ({"train_ms": 0}, {"test_ms": True}, {"train_ms": 10**9}, {"from_ms": 1}):
            with self.subTest(wrong=wrong), self.assertRaisesRegex(ReplayError, "PERIODS_INVALID"):
                walk({"low": low}, tape(rising), **{"train_ms": 5000, "test_ms": 5000, "check": CHECK, "opening_cash": "100", "fee_rate": "0"} | wrong)

    def put(self, rows, name="a"):
        folder = self.root / "tapes"
        folder.mkdir(mode=0o700, exist_ok=True)
        (folder / (name + ".jsonl")).write_text(text(rows))
        (folder / (name + ".jsonl")).chmod(0o600)

    def ask(self, **request):
        return operate(self.engine, "KALSHI", request, now=5000)

    def test_a_client_asks_and_the_account_does_not_change(self):
        self.add("a"), self.add("b", "two")
        self.engine.share_budget("both", budget="1", strategies=["a", "b"], now_ms=1)
        self.engine.limit_account(now_ms=1, max_open_cost="50")
        self.assertEqual(self.ask(action="tapes"), [])
        with self.assertRaisesRegex(ServiceError, "TAPE_UNAVAILABLE"):
            self.ask(action="backtest", tape="a")
        self.put([line(at, name, "0.4", "0.45") for at in (1000, 2000, 3000) for name in ("one", "two")])
        self.assertEqual([row["tape"] for row in self.ask(action="tapes")], ["a"])
        before = self.engine.report(), self.engine.events()
        found = self.ask(action="backtest", tape="a", by="day")
        self.assertIn("SHARED_BUDGET", found["not_executed"])
        self.assertEqual((found["shared_budgets_left_out"], found["results"]["by"]), ([], "day"))
        alone = self.ask(action="backtest", tape="a", strategies=["a"])
        self.assertEqual((alone["shared_budgets_left_out"], [row["strategy"] for row in alone["open"]]), (["both"], ["a"]))
        self.assertEqual((self.engine.report(), self.engine.events()), before)
        for name in ("../a", "a.jsonl", "", None, "b"):
            with self.subTest(name=name), self.assertRaisesRegex(ServiceError, "TAPE_UNAVAILABLE"):
                self.ask(action="backtest", tape=name)
        self.put([line(1000 + n, "one", "0.4", "0.45") for n in range(3001)], "long")
        with self.assertRaisesRegex(ServiceError, "PERIOD_TOO_LONG"):
            self.ask(action="backtest", tape="long")
        self.assertEqual(self.ask(action="backtest", tape="long", to_ms=1005)["used"], {"books": 5})
        self.assertEqual((ACTIONS["backtest"][0], ACTIONS["tapes"][0]), ("read", "read"))

    def command(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main([str(arg) for arg in args])
        return code, json.loads(out.getvalue())

    def test_the_command_from_a_table_to_the_answer(self):
        self.add("s")
        settings, markets, table, made, options = (self.root / name for name in ("mine.json", "markets.json", "t.csv", "t.jsonl", "o.json"))
        settings.write_text(json.dumps(self.engine.export_settings(provider="KALSHI", now_ms=2)))
        markets.write_text(json.dumps({"provider": "KALSHI", "markets": {"one": ONE}}))
        good = "at_ms,market,bid,ask,bid_qty,ask_qty,result\n1000,one,0.4,0.45,10,10,\n2000,one,,0.45,,10,\n3000,one,,,,,1\n"
        table.write_text(good)
        code, answer = self.command("convert", "--table", table, "--markets", markets, "--tape", made)
        self.assertEqual((code, answer["rows"], made.stat().st_mode & 0o777), (0, 3, 0o600))
        options.write_text(json.dumps({"opening_cash": "50", "stress": [None, {"worse_price": "0.02"}]}))
        code, answer = self.command("run", "--tape", made, "--settings", settings, "--options", options)
        self.assertEqual((code, [row["results"]["total"]["realized_net"] for row in answer]), (0, ["1.1", "1.06"]))
        self.assertEqual((answer[0]["tape"]["source"], answer[0]["results"]["capital"]), ("imported", "50"))
        code, answer = self.command("walk", "--tape", made, "--settings", settings, "--train-ms", 1000, "--test-ms", 1000)
        self.assertEqual((code, len(answer[0]["periods"])), (0, 2))
        self.assertEqual(self.command("convert", "--table", table, "--markets", markets, "--tape", made), (1, {"error": "INVALID_INPUT"}))
        self.assertTrue(made.exists())  # never written over
        for name, bad in {"header": good.replace("ask_qty", "size"), "market": good.replace("one", "two"), "time": good.replace("1000", "1e3"), "size": good.replace("2000,one,,0.45,,10", "2000,one,,0.45,,"),
                          "cells": good + "4000,one\n", "result": good.replace("3000,one,,", "3000,one,0.4,")}.items():
            with self.subTest(name):
                table.write_text(bad)
                target = self.root / (name + ".jsonl")
                self.assertEqual(self.command("convert", "--table", table, "--markets", markets, "--tape", target), (1, {"error": "TABLE_INVALID"}))
                self.assertFalse(target.exists())

    def test_nothing_is_left_behind(self):
        self.add("s")
        folder = Path("/dev/shm") if os.access("/dev/shm", os.W_OK | os.X_OK) else Path(self.root).parent
        before = set(folder.glob("simmer-paper-replay-*"))
        self.run_on([line(1000, "one", "0.4", "0.45")])
        self.assertEqual(set(folder.glob("simmer-paper-replay-*")) - before, set())


if __name__ == "__main__":
    unittest.main()
