"""The history of the notices: levels, filters, cursor, choice, summaries, what was not executed. Offline and synthetic."""
import asyncio
import json
import os
import sqlite3
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from simmer_master import strategy_paper as module
from simmer_master import strategy_paper_service as service
from simmer_master.execution.paper import PaperLedger
from simmer_master.strategy_paper import EngineError, PaperStrategyEngine
from simmer_master.strategy_paper_backup import backup, restore
from simmer_master.strategy_paper_service import PaperService, Room, load_config, open_accounts, operate
from test_strategy_paper import EngineTests, book, branch, cond, recipe
from test_strategy_paper_management import McpTests

ALWAYS = recipe(branch(cond("GT", 0), quantity=10))
ONCE = recipe(branch({"op": "ONCE", "condition": cond("GT", 0)}, quantity=10))
DAY, MONDAY = 86400, 4 * 86400  # 5 January 1970


class NoticeTests(EngineTests):
    """Same fixture as the engine tests, which are not repeated here."""

    def kinds(self, **kw):
        return [row["kind"] for row in self.engine.notifications(**kw)["notifications"]]

    def reasons(self):
        return [row["reason"] for row in self.engine.notifications(kinds=["NOT_EXECUTED"])["notifications"]]

    def test_each_notice_has_its_level(self):
        self.add("s")
        self.engine.note("SERVICE_STARTED", now_ms=1), self.engine.note("SERVICE_STOPPED", now_ms=2)
        self.engine.note("SERVICE_STARTED", now_ms=3), self.engine.note("SERVICE_STARTED", now_ms=4)  # the run before never ended
        self.engine.note("SERVICE_STOPPED", now_ms=5, code="MEMORY_BELOW_FLOOR")
        self.engine.note("CLIENT_REQUEST", now_ms=6), self.engine.note("ROOM_LOW", now_ms=7), self.engine.note("SELECTION_REFUSED", now_ms=8)
        self.engine.halt(now_ms=9)
        rows = self.engine.notifications()["notifications"]
        self.assertEqual([(row["kind"], row["level"]) for row in rows], [
            ("RUNNING", "ORDINARY"), ("SERVICE_STARTED", "ORDINARY"), ("SERVICE_STOPPED", "ORDINARY"), ("SERVICE_STARTED", "ORDINARY"),
            ("SERVICE_STARTED", "CRITICAL"), ("SERVICE_STOPPED", "CRITICAL"), ("ROOM_LOW", "CRITICAL"), ("SELECTION_REFUSED", "ORDINARY"), ("HALTED", "CRITICAL")])
        for level in ("CRITICAL", "ORDINARY"):
            self.assertEqual([row for row in rows if row["level"] == level], self.engine.notifications(level=level)["notifications"])

    def test_every_kind_is_known_and_critical_ones_are_notices(self):
        self.assertLessEqual(set(module._CRITICAL), set(module._NOTICES))
        self.assertEqual(len(module._NOTICES), len(set(module._NOTICES)))

    def test_the_level_of_every_kind(self):
        """#296 R1-7: a kind that asks for somebody must not become an ordinary one, that can be turned off."""
        critical = {"FEED_DENIED", "INCIDENT_OPENED", "INCIDENT_CHANGED", "RESULT_UNUSABLE", "HALTED", "EVALUATION_DENIED", "ROOM_LOW", "BACKUP_FAILED", "DUTCH_INCOMPLETE"}
        with self.engine._ledger._connect() as con:
            for kind in module._NOTICES:
                self.engine._event(con, None, 1, kind)
        for level, kinds in (("CRITICAL", critical), ("ORDINARY", set(module._NOTICES) - critical)):
            self.assertEqual(set(self.kinds(level=level)), kinds)
        for kind in critical:
            with self.subTest(kind), self.assertRaisesRegex(EngineError, "^ENGINE_NOTICES$"):
                self.engine.choose_notices(mute=[kind], now_ms=1)

    def test_the_reasons_that_are_told(self):
        limits = {"DAILY_LOSS", "WEEKLY_LOSS", "MONTHLY_LOSS", "ENTRIES_DAY"}
        self.assertEqual(module._TOLD, limits | {"ACCOUNT_" + name for name in limits} | {
            "DUTCH_ENTRIES_MINUTE", "BUDGET", "GROUP_BUDGET", "MARKET_BUDGET", "LEAGUE_BUDGET", "LEAGUE_UNKNOWN", "SHARED_BUDGET", "MAX_FEE", "OPPOSITE_HELD", "OPPOSITE_UNKNOWN", "DAILY_TARGET", "DRAWDOWN", "CYCLES", "MIN_STAKE",
            "LOSSES_IN_A_ROW", "WINS_IN_A_ROW", "ACCOUNT_OPEN_COST", "TOTAL_OPEN_COST", "ACCOUNT_MIN_CASH", "ACCOUNT_POSITIONS", "EXIT_DEPTH_INSUFFICIENT"})

    def test_a_note_can_have_less_patience_with_a_busy_ledger(self):
        other = sqlite3.connect(self.ledger.path / module_db(), isolation_level=None)
        self.addCleanup(other.close)
        other.execute("BEGIN IMMEDIATE")
        begun = time.monotonic()
        with self.assertRaises(sqlite3.OperationalError):
            self.engine.note("ROOM_LOW", now_ms=1, wait_s=0.05)
        self.assertLess(time.monotonic() - begun, 3)

    def test_a_reader_of_a_new_ledger_is_not_told_of_a_restore(self):
        """#296 R1-3."""
        read = self.engine.notifications()
        self.engine.note("ROOM_LOW", now_ms=1)
        got = self.engine.notifications(after=read["cursor"], history=read["history"])
        self.assertEqual((read["cursor"], got["reset"], len(got["notifications"])), (0, False, 1))

    def test_the_filters(self):
        self.add("s", ALWAYS), self.add("t", ALWAYS)
        self.step(1), self.step(2)
        self.engine.change("t", "suspend", now_ms=9000)
        self.assertEqual(self.kinds(strategy="t"), ["RUNNING", "RULE", "SUSPENDED"])
        self.assertEqual(self.kinds(kinds=["RULE", "SUSPENDED"], strategy="t"), ["RULE", "SUSPENDED"])
        self.assertEqual(self.kinds(from_ms=2000, to_ms=9000), ["RULE", "RULE"])
        self.assertEqual(self.kinds(from_ms=2001), ["SUSPENDED"])
        self.assertEqual(self.kinds(strategy="nobody"), [])

    def test_a_reader_that_goes_away_loses_and_repeats_nothing(self):
        cursor, history, seen = 0, None, []
        for turn in range(4):
            for n in range(5):
                self.engine.note("ROOM_LOW" if n % 2 else "FEED_UP", now_ms=turn * 10 + n + 1)  # FEED_UP is not a notice
            if turn == 2:
                self.engine = self.reopen()
            while True:
                got = self.engine.notifications(after=cursor, history=history, limit=1)
                self.assertFalse(got["reset"])
                seen += [row["seq"] for row in got["notifications"]]
                cursor, history = got["cursor"], got["history"]
                if not got["more"]:
                    break
            self.assertEqual(self.engine.notifications(after=cursor, history=history), got | {"notifications": [], "cursor": cursor, "more": False})
        self.assertEqual((seen, len(seen)), (sorted(set(seen)), 8))
        self.assertEqual(cursor, 20)  # also over what is no notice, or the same events would be read again each time
        self.assertFalse(self.engine.notifications(limit=8)["more"])
        self.assertTrue(self.engine.notifications(limit=7)["more"])
        with self.assertRaisesRegex(EngineError, "^ENGINE_PAGE$"):
            self.engine.notifications(after=21, history=history)
        for after, wrong, code in ((5, None, "ENGINE_HISTORY"), (5, 7, "ENGINE_PAGE")):
            with self.assertRaisesRegex(EngineError, f"^{code}$"):
                self.engine.notifications(after=after, history=wrong)

    def test_a_ledger_put_back_that_has_grown_past_the_cursor_is_another_history(self):
        """Codex 8185025982: read up to 20, put back a copy with 10, write 15 more before the next reading."""
        config = {"root": str(self.root), "accounts": [{"account": "a", "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 60000}]}
        engine = open_accounts(config)["a"][2]
        for n in range(10):
            engine.note("ROOM_LOW", now_ms=n + 1)
        copies = self.root / "copies"
        copies.mkdir(mode=0o700)
        backup(config, copies / "one", now_ms=11)
        for n in range(10, 20):
            engine.note("ROOM_LOW", now_ms=n + 1)
        read = engine.notifications()
        self.assertEqual((read["cursor"], read["reset"]), (20, False))
        histories = {read["history"]}
        for turn in range(2):  # the same copy twice: two histories
            moved = config | {"root": str(self.root / f"moved{turn}")}
            os.mkdir(moved["root"], 0o700)
            restore(moved, copies / "one", now_ms=100 + turn)
            engine = open_accounts(moved)["a"][2]
            for n in range(15):
                engine.note("ROOM_LOW", now_ms=200 + n)
            got = engine.notifications(after=read["cursor"], history=read["history"])
            self.assertEqual((got["reset"], [row["seq"] for row in got["notifications"]], got["cursor"]), (True, list(range(1, 27)), 26))
            self.assertEqual(engine.notifications(after=26, history=got["history"]), got | {"reset": False, "notifications": []})
            histories.add(got["history"])
        self.assertEqual(len(histories), 3)
        new = PaperStrategyEngine(PaperLedger(self.root / "copies", "b", mode="PAPER", opening_cash="100", fee_rate="0", freshness_ms=60000))
        new.note("ROOM_LOW", now_ms=9)  # a ledger born again, without a copy
        self.assertTrue(new.notifications(after=1, history=read["history"])["reset"])

    def test_two_restores_at_the_same_instant_are_two_histories(self):
        """Codex 8188324071: the clock says nothing about which history it is, and a late confirmation belongs to the old one."""
        config = {"root": str(self.root), "accounts": [{"account": "a", "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 60000}]}
        engine = open_accounts(config)["a"][2]
        for n in range(10):
            engine.note("ROOM_LOW", now_ms=n + 1)
        copies = self.root / "copies"
        copies.mkdir(mode=0o700)
        backup(config, copies / "one", now_ms=11)
        engines, reads = [], []
        for turn, kind in enumerate(("ROOM_LOW", "SELECTION_REFUSED")):
            moved = config | {"root": str(self.root / f"moved{turn}")}
            os.mkdir(moved["root"], 0o700)
            restore(moved, copies / "one", now_ms=100)
            engine = open_accounts(moved)["a"][2]
            for n in range(9):
                engine.note(kind, now_ms=200)
            engines.append(open_accounts(moved)["a"][2]), reads.append(engine.notifications())  # the same after a restart
            self.assertEqual(engines[-1].notifications()["history"], reads[-1]["history"])
        self.assertEqual([read["cursor"] for read in reads], [20, 20])
        got = engines[1].notifications(after=20, history=reads[0]["history"])
        self.assertEqual((got["reset"], [row["kind"] for row in got["notifications"]][11:]), (True, ["SELECTION_REFUSED"] * 9))
        old, new = (engine.digest("me", now_ms=300) for engine in engines)
        self.assertEqual(old["through"], new["through"])
        ask = {"action": "digest_seen", "through": old["through"]}
        with self.assertRaisesRegex(EngineError, "^ENGINE_HISTORY$"):
            operate(engines[1], "KALSHI", ask | {"history": old["history"]}, now=300, client="me")
        with self.assertRaisesRegex(service.ServiceError, "^INVALID_REQUEST$"):
            operate(engines[1], "KALSHI", ask, now=300, client="me")
        self.assertEqual(engines[1].digest("me", now_ms=300), new)  # nothing was taken as seen
        self.assertEqual(operate(engines[1], "KALSHI", ask | {"history": new["history"]}, now=300, client="me"), {"after": 20})

    def test_what_a_client_confirmed_before_the_copy_is_not_told_again(self):
        config = {"root": str(self.root), "accounts": [{"account": "a", "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 60000}]}
        engine = open_accounts(config)["a"][2]
        engine.note("ROOM_LOW", now_ms=1)
        read = engine.digest("me", now_ms=2)
        engine.digest_seen("me", read["through"], read["history"])
        copies = self.root / "copies"
        copies.mkdir(mode=0o700)
        backup(config, copies / "one", now_ms=3)
        moved = config | {"root": str(self.root / "moved")}
        os.mkdir(moved["root"], 0o700)
        restore(moved, copies / "one", now_ms=4)
        self.assertEqual(open_accounts(moved)["a"][2].digest("me", now_ms=5)["events"], {"SERVICE_RESTORED": 1})

    def test_reading_writes_nothing(self):
        self.add("s", ALWAYS)
        self.step(1), self.step(2)
        before = self.ledger.path.joinpath(module_db()).read_bytes()
        self.engine.notifications(level="CRITICAL"), self.engine.notifications(chosen=True)
        self.assertEqual(self.ledger.path.joinpath(module_db()).read_bytes(), before)

    def test_a_limit_is_told_once_until_a_purchase_or_a_start(self):
        self.add("s", ALWAYS, budget="5.5", cap="1000")
        for n in range(1, 6):
            self.step(n)
        self.assertEqual(self.reasons(), ["BUDGET"])
        self.engine = self.reopen()
        self.engine.arm()
        self.step(6), self.step(7)
        self.assertEqual(self.reasons(), ["BUDGET"])  # a restart does not tell it again
        self.engine.cashout("s", quantity="10", snapshot=book(8, bid="0.5", ask="0.95"), now_ms=8000, request="a")
        for n in range(9, 13):
            self.step(n)
        self.assertEqual(self.reasons(), ["BUDGET"] * 2)
        self.engine.change("s", "stop", now_ms=12000), self.engine.change("s", "start", now_ms=12000)
        self.step(13), self.step(14)
        self.assertEqual(self.reasons(), ["BUDGET"] * 3)
        row = self.engine.notifications(kinds=["NOT_EXECUTED"])["notifications"][-1]
        self.assertEqual((row["strategy"], row["book_ms"], row["level"]), ("s", 14000, "ORDINARY"))

    def test_what_is_told_of_one_strategy_is_not_of_another(self):
        self.add("s", ALWAYS, budget="5.5", cap="1000"), self.add("t", ALWAYS, budget="5.5", cap="1000")
        for n in range(1, 6):
            self.step(n)
        self.assertEqual(sorted(row["strategy"] for row in self.engine.notifications(kinds=["NOT_EXECUTED"])["notifications"]), ["s", "t"])

    def test_the_purchase_of_another_strategy_does_not_tell_it_again(self):
        self.add("s", ALWAYS, budget="5.5", cap="1000"), self.add("t", ALWAYS, budget="50", cap="1000")
        for n in range(1, 7):
            self.step(n)
        self.assertEqual(self.reasons(), ["BUDGET"])

    def test_a_strategy_that_is_full_is_not_a_notice(self):
        self.add("s", ALWAYS, budget="50", cap="10", positions=1)
        for n in range(1, 6):
            self.step(n)
        self.assertEqual(self.reasons(), [])

    def test_a_book_too_thin_for_the_protections_is_critical(self):
        self.add("s", ONCE, budget="50", cap="1000", stop_loss="0.5")
        self.step(1, bid="0.49"), self.step(2, bid="0.49")
        self.step(3, bid="0.1", ask="0.95", depth="9"), self.step(4, bid="0.1", ask="0.95", depth="9")
        self.assertEqual([row["reason"] for row in self.engine.notifications(level="CRITICAL")["notifications"]], ["EXIT_DEPTH_INSUFFICIENT"])

    def test_a_hedge_that_never_trades_is_told_for_each_position(self):
        """#296 R2-1."""
        for market, token in (("y", "tok"), ("n", "na")):
            self.engine.register_market(market, token=token, provider="KALSHI", reference={"ticker": "T"}, now_ms=1)
        self.add("s", recipe(branch(cond("GT", 0), quantity=10), market="y"), budget="50", cap="10", positions=1)
        self.engine.create_hedge("h", parent="s", token="na", loss="0.2", ratio="1", budget="50", now_ms=1)
        self.engine.change("h", "start", now_ms=1)
        for turn in range(3):
            n = turn * 10
            self.engine.limit_account(now_ms=n * 1000 + 1)
            self.step(n + 1), self.step(n + 2)
            self.engine.limit_account(max_open_cost="6", now_ms=n * 1000 + 2000)
            self.step(n + 3, bid="0.1", ask="0.2")
            self.assertEqual([self.step(n + second, token="na")["h"] for second in (4, 5)], [["ACCOUNT_OPEN_COST"]] * 2)
            self.assertEqual(self.engine.cashout("s", quantity="10", snapshot=book(n + 6), now_ms=(n + 6) * 1000, request=f"c{turn}")["status"], "FILLED")
            self.step(n + 7, token="na")
        self.assertEqual([row["strategy"] for row in self.engine.notifications(kinds=["NOT_EXECUTED"], level="CRITICAL")["notifications"]], ["h"] * 3)

    def test_facts_and_deliveries_say_their_history(self):
        """#296 R2-2 and R2-3."""
        self.engine.note("ROOM_LOW", now_ms=1), self.engine.note("ROOM_LOW", now_ms=2)
        history = self.engine.notifications()["history"]
        self.assertEqual([(row["seq"], row["history"]) for row in self.engine.undelivered()], [(1, history), (2, history)])
        self.assertEqual([row["seq"] for row in self.engine.events(after=1, history=history)], [2])
        self.assertEqual(len(self.engine.events(after=1)), 1)
        for other in ("0" * 32, "", 7):
            with self.subTest(other), self.assertRaisesRegex(EngineError, "^ENGINE_HISTORY$"):
                operate(self.engine, "KALSHI", {"action": "events", "after": 1, "history": other}, now=3)

    def test_starting_the_program_again_is_the_same_history(self):
        read = self.engine.notifications()
        for kind in ("SERVICE_STARTED", "SERVICE_STOPPED", "SERVICE_STARTED"):
            self.engine.note(kind, now_ms=1)
        self.assertEqual(self.reopen().notifications()["history"], read["history"])

    def test_a_hedge_that_a_limit_stops_is_critical(self):
        """#296 R1-6."""
        for market, token in (("y", "tok"), ("n", "na")):
            self.engine.register_market(market, token=token, provider="KALSHI", reference={"ticker": "T"}, now_ms=1)
        self.add("s", recipe(branch({"op": "ONCE", "condition": cond("GT", 0)}, quantity=10), market="y"), budget="50", cap="1000")
        self.engine.create_hedge("h", parent="s", token="na", loss="0.2", ratio="1", budget="50", now_ms=1)
        self.engine.change("h", "start", now_ms=1)
        self.step(1), self.step(2)
        self.engine.limit_account(max_open_cost="6", now_ms=2000)
        self.step(3, bid="0.1", ask="0.2")
        self.assertEqual(self.step(4, token="na")["h"], ["ACCOUNT_OPEN_COST"])
        row, = self.engine.notifications(kinds=["NOT_EXECUTED"], level="CRITICAL")["notifications"]
        self.assertEqual((row["strategy"], row["reason"], row["hedge"]), ("h", "ACCOUNT_OPEN_COST", True))
        self.engine.choose_notices(mute=["NOT_EXECUTED"], now_ms=5000)
        self.assertEqual([row["strategy"] for row in self.engine.undelivered() if row["kind"] == "NOT_EXECUTED"], ["h"])

    def test_what_an_operator_does_not_want_is_not_delivered_and_stays_in_the_history(self):
        self.engine.choose_notices(mute=["RUNNING", "SERVICE_STOPPED"], now_ms=1)
        self.add("s")
        self.engine.note("SERVICE_STOPPED", now_ms=2), self.engine.note("SERVICE_STOPPED", now_ms=3, code="X"), self.engine.note("SELECTION_REFUSED", now_ms=4)
        wanted = [("SERVICE_STOPPED", "X"), ("SELECTION_REFUSED", None)]
        self.assertEqual([(row["kind"], row.get("code")) for row in self.engine.undelivered()], wanted)  # a critical one is never quiet
        self.assertEqual([(row["kind"], row.get("code")) for row in self.engine.notifications(chosen=True)["notifications"]], wanted)
        self.assertEqual(self.kinds(), ["RUNNING", "SERVICE_STOPPED", "SERVICE_STOPPED", "SELECTION_REFUSED"])
        self.assertEqual(self.engine.notifications()["choice"], {"mute": ["RUNNING", "SERVICE_STOPPED"], "summary": None})
        self.engine.choose_notices(mute=["SELECTION_REFUSED"], now_ms=5)
        self.assertEqual([row.get("code") for row in self.engine.undelivered()], ["X"])  # the old ones do not all arrive now
        self.engine.choose_notices(now_ms=6)
        self.engine.change("s", "suspend", now_ms=7), self.engine.change("s", "start", now_ms=8), self.engine.note("SELECTION_REFUSED", now_ms=9)
        self.engine = self.reopen()
        self.assertEqual([row["kind"] for row in self.engine.undelivered()], ["SERVICE_STOPPED", "SUSPENDED", "RUNNING", "SELECTION_REFUSED"])

    def test_choices_that_cannot_be(self):
        for kw in ({"mute": ["HALTED"]}, {"mute": ["ROOM_LOW"]}, {"mute": ["NOTHING"]}, {"mute": "RULE"}, {"mute": ["RULE", "RULE"]}, {"mute": [1]},
                   {"summary": "HOURLY"}, {"summary": True}):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, "^ENGINE_NOTICES$"):
                self.engine.choose_notices(now_ms=1, **kw)
        for kw, code in (({"after": -1}, "PAGE"), ({"limit": 101}, "PAGE"), ({"limit": 0}, "PAGE"), ({"level": "HIGH"}, "PAGE"), ({"chosen": 1}, "PAGE"),
                         ({"kinds": []}, "NOTICES"), ({"kinds": ["FEED_UP"]}, "NOTICES"), ({"kinds": "RULE"}, "NOTICES")):
            with self.subTest(kw), self.assertRaisesRegex(EngineError, f"^ENGINE_{code}$"):
                self.engine.notifications(**kw)

    def test_a_summary_of_every_day_that_has_ended(self):
        self.assertFalse(self.engine.summarize(now_ms=5 * DAY * 1000))  # nobody asked
        self.engine.choose_notices(summary="DAILY", now_ms=(MONDAY + 10) * 1000)
        for token in ("x", "z"):
            self.engine.incident([token], "TEMPORARY", code="REST_FAILED", now_ms=(MONDAY + 11) * 1000)
        self.engine.note("FEED_DENIED", now_ms=(MONDAY + DAY) * 1000)  # of the next day, though already written
        self.add("s", ALWAYS, budget="5.5", cap="1000")
        self.step(MONDAY + 20), self.step(MONDAY + 21), self.step(MONDAY + 22)
        self.engine.cashout("s", quantity="10", snapshot=book(MONDAY + 23, bid="0.6", ask="0.95"), now_ms=(MONDAY + 23) * 1000, request="a")
        self.assertFalse(self.engine.summarize(now_ms=(MONDAY + DAY) * 1000 - 1))
        self.assertTrue(self.engine.summarize(now_ms=(MONDAY + DAY) * 1000))
        self.assertFalse(self.engine.summarize(now_ms=(MONDAY + DAY + 60) * 1000))
        self.engine = self.reopen()
        self.assertFalse(self.engine.summarize(now_ms=(MONDAY + DAY + 60) * 1000))
        self.assertTrue(self.engine.summarize(now_ms=(MONDAY + 4 * DAY + 60) * 1000))  # one for all the days away
        first, second = self.engine.notifications(kinds=["SUMMARY"])["notifications"]
        self.assertEqual({name: first[name] for name in ("from_ms", "to_ms", "realized_net", "fees", "positions", "won", "lost", "not_executed", "incidents", "denied")},
                         {"from_ms": (MONDAY + 10) * 1000, "to_ms": (MONDAY + DAY) * 1000, "realized_net": "1", "fees": "0", "positions": 1, "won": 1, "lost": 0,
                          "not_executed": 1, "incidents": 2, "denied": 0})
        self.assertEqual((second["from_ms"], second["to_ms"], second["positions"], second["realized_net"], second["denied"], second["not_executed"]),
                         ((MONDAY + DAY) * 1000, (MONDAY + 4 * DAY) * 1000, 0, "0", 1, 0))

    def test_a_week_ends_on_monday_and_another_choice_does_not_move_it(self):
        self.engine.choose_notices(summary="WEEKLY", now_ms=(MONDAY + 10) * 1000)
        self.engine.choose_notices(summary="WEEKLY", mute=["RULE"], now_ms=(MONDAY + DAY) * 1000)
        self.assertFalse(self.engine.summarize(now_ms=(MONDAY + 7 * DAY) * 1000 - 1))
        self.assertTrue(self.engine.summarize(now_ms=(MONDAY + 7 * DAY) * 1000))
        row, = self.engine.notifications(kinds=["SUMMARY"])["notifications"]
        self.assertEqual((row["from_ms"], row["to_ms"]), ((MONDAY + 10) * 1000, (MONDAY + 7 * DAY) * 1000))
        self.engine.choose_notices(now_ms=(MONDAY + 7 * DAY + 1) * 1000)
        self.assertFalse(self.engine.summarize(now_ms=(MONDAY + 21 * DAY) * 1000))
        self.engine.choose_notices(summary="DAILY", now_ms=(MONDAY + 21 * DAY + 5) * 1000)
        self.assertFalse(self.engine.summarize(now_ms=(MONDAY + 21 * DAY + 6) * 1000))  # it starts from the choice

    def test_the_requests_of_an_operator(self):
        operate(self.engine, "KALSHI", {"action": "choose_notices", "mute": ["RULE"], "summary": "DAILY"}, now=5)
        got = operate(self.engine, "KALSHI", {"action": "notifications", "after": 0, "level": "CRITICAL"}, now=5)
        self.assertEqual((got["notifications"], got["choice"]), ([], {"mute": ["RULE"], "summary": "DAILY"}))


def module_db():
    from simmer_master.execution.paper import _DB
    return _DB


class ProgramTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        os.mkdir(self.root / "ledger", 0o700)
        path = self.root / "c.json"
        path.write_text(json.dumps({"version": 1, "mode": "PAPER", "root": str(self.root / "ledger"), "poll_ms": 1000, "accounts": [
            {"account": name, "provider": "KALSHI", "opening_cash": "100", "fee_rate": "0", "freshness_ms": 5000} for name in "ab"]}))
        self.config = load_config(path)

    def told(self, kind):
        return {name: len(row[2].notifications(kinds=[kind])["notifications"]) for name, row in open_accounts(self.config).items()}

    async def run_with(self, *figures, clock=None):
        """The real loop, one figure of the memory for each round; the last one is the end."""
        room, stop, left = Room(self.config["root"], memory=1000), asyncio.Event(), list(figures)

        def look():
            if len(left) == 1:
                stop.set()
            return {"memory": left.pop(0) if left else figures[-1], "disk": None}
        room.look = look
        program = PaperService(open_accounts(self.config), poll_ms=1, readers={}, room=room, **({"clock": clock} if clock else {}))
        with patch.object(service, "_CHECK_EVERY_S", 0), patch.object(service, "_SUMMARY_EVERY_S", 0):
            await program.run(stop)
        return program

    async def test_little_room_is_told_before_the_stop_and_once(self):
        for figures, count in (((2000, 1128, 2000), 0), ((2000, 1127, 1100, 1127, 2000), 1), ((1127, 1255, 1127, 1127), 1), ((1127, 1256, 1127, 1127), 2)):
            with self.subTest(figures):
                before = self.told("ROOM_LOW")["a"]
                program = await self.run_with(*figures)
                self.assertIsNone(program.stopped_for)
                self.assertEqual(self.told("ROOM_LOW"), dict.fromkeys("ab", before + count))
        row = open_accounts(self.config)["a"][2].notifications(kinds=["ROOM_LOW"])["notifications"][0]
        self.assertEqual((row["code"], row["left_mib"], row["level"]), ("MEMORY_BELOW_FLOOR", {"memory": 1127, "disk": None}, "CRITICAL"))

    async def test_memory_and_disk_are_told_apart(self):
        """#296 R1-2."""
        room, stop = Room(self.config["root"], memory=1000, disk=1000), asyncio.Event()
        left = [(1100, 9000), (1100, 1050), (5000, 1050), (1100, 1050), (5000, 5000)]

        def look():
            if len(left) == 1:
                stop.set()
            return dict(zip(("memory", "disk"), left.pop(0) if left else (5000, 5000)))
        room.look = look
        with patch.object(service, "_CHECK_EVERY_S", 0):
            await PaperService(open_accounts(self.config), poll_ms=1, readers={}, room=room).run(stop)
        for _, _, engine in open_accounts(self.config).values():
            self.assertEqual([row["code"] for row in engine.notifications(kinds=["ROOM_LOW"])["notifications"]],
                             ["MEMORY_BELOW_FLOOR", "DISK_BELOW_FLOOR", "MEMORY_BELOW_FLOOR"])

    async def test_both_at_once_and_a_figure_that_cannot_be_read(self):
        """Told at the first look; a busy account is waited for once, not once for each."""
        room, stop, asked, note = Room(self.config["root"], memory=1000, disk=1000), asyncio.Event(), [], PaperStrategyEngine.note
        left = [(None, 1100)] * 2

        def look():
            if len(left) == 1:
                stop.set()
            return dict(zip(("memory", "disk"), left.pop(0) if left else (None, 1100)))

        def held(engine, kind, **kw):
            if kind == "ROOM_LOW":
                asked.append((engine._ledger.account, kw["code"]))
                if len(asked) == 1:
                    busy = sqlite3.OperationalError("database is locked")
                    busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
                    raise busy
            return note(engine, kind, **kw)
        room.look = look
        with patch.object(service, "_CHECK_EVERY_S", 0), patch.object(PaperStrategyEngine, "note", held):
            await PaperService(open_accounts(self.config), poll_ms=1, readers={}, room=room).run(stop)
        memory, disk = "MEMORY_UNKNOWN", "DISK_BELOW_FLOOR"
        self.assertEqual(asked, [("a", memory), ("b", memory), ("b", disk), ("a", memory), ("a", disk)])

    async def test_a_busy_account_is_told_later_and_the_others_once(self):
        """#296 R1-1."""
        note, asked = PaperStrategyEngine.note, []

        def held(engine, kind, **kw):
            if kind == "ROOM_LOW":
                asked.append((engine._ledger.account, kw["wait_s"]))
                if asked.count(asked[-1]) < 3 and engine._ledger.account == "a":
                    busy = sqlite3.OperationalError("database is locked")
                    busy.sqlite_errorcode = sqlite3.SQLITE_BUSY
                    raise busy
            return note(engine, kind, **kw)
        with patch.object(PaperStrategyEngine, "note", held):
            await self.run_with(1100, 1100, 1100, 1100, 1100)
        self.assertEqual(self.told("ROOM_LOW"), {"a": 1, "b": 1})
        self.assertEqual(sorted(asked), [("a", 0.5)] * 3 + [("b", 0.5)])  # not the five seconds of the rest

    async def test_the_summaries_are_looked_at_while_it_runs(self):
        open_accounts(self.config)["b"][2].choose_notices(summary="DAILY", now_ms=1000)
        times = iter([2000] * 6)
        clock = lambda: next(times, 2 * DAY * 1000)  # the day ends after the start
        await self.run_with(*[2000] * 40, clock=clock)
        self.assertEqual(self.told("SUMMARY"), {"a": 0, "b": 1})

    async def test_the_program_writes_the_summaries(self):
        open_accounts(self.config)["b"][2].choose_notices(summary="DAILY", now_ms=1000)
        await self.run_with(2000, 2000, 2000, clock=lambda: 2 * DAY * 1000)
        self.assertEqual(self.told("SUMMARY"), {"a": 0, "b": 1})


class NoticeMcpTests(McpTests):
    async def every(self, **args):
        from mcp import Client
        from simmer_master.strategy_paper_mcp import management_server
        async with Client(management_server(self.config, self.grants, "me", clock=lambda: self.now), mode="legacy") as client:
            out = await client.session.call_tool("sm_paper_accounts", args)
            return out.content[0].text if out.is_error else out.structured_content["result"]

    async def test_a_client_sees_its_accounts_and_reads_their_notices(self):
        self.assertEqual(await self.every(), [{"account": "k", "provider": "KALSHI", "permissions": ["halt", "read", "run", "strategies"]}])
        self.assertEqual(await self.every(account="k"), "PAPER_DENIED")
        from mcp import Client
        from simmer_master.strategy_paper_mcp import management_server
        async with Client(management_server(self.config, self.grants, "me", clock=lambda: self.now), mode="legacy") as client:
            tools = {row.name.removeprefix("sm_paper_"): row.input_schema for row in (await client.session.list_tools()).tools}
        self.assertEqual(tools["accounts"]["properties"], {})
        self.assertEqual(tools["notifications"]["properties"]["kinds"]["items"]["enum"], list(module._NOTICES))
        self.assertEqual(set(tools["choose_notices"]["properties"]["mute"]["items"]["enum"]), set(module._NOTICES) - set(module._CRITICAL))
        self.assertEqual([tools["notifications"]["properties"][name]["minimum"] for name in ("from_ms", "to_ms")], [1, 1])
        self.assertEqual(set(tools["digest_seen"]["required"]), {"account", "through", "history"})
        await self.ask("choose_notices", mute=["RULE"])
        await self.ask("halt")
        got = await self.ask("notifications", level="CRITICAL")
        self.assertEqual([row["kind"] for row in got["notifications"]], ["HALTED"])
        self.assertEqual(await self.ask("notifications", account="z"), "PAPER_DENIED")
        self.grant("read")
        self.assertEqual(await self.ask("choose_notices"), "PAPER_DENIED")  # who only reads does not turn anything off
        self.grant("run")
        self.assertEqual((await self.every(), await self.ask("notifications")), ("PAPER_DENIED", "PAPER_DENIED"))


for _base, _own in ((EngineTests, NoticeTests), (McpTests, NoticeMcpTests)):
    for _name in [name for name in dir(_base) if name.startswith("test_")]:
        setattr(_own, _name, None)
del EngineTests, McpTests, _base, _own

if __name__ == "__main__":
    unittest.main()
