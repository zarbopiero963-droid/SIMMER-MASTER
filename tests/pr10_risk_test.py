from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest

from simmer_master.risk.policy import ReserveBook, RiskRefusal
from simmer_master.risk.monitors import observe


def allocate(book, intent, agent="alice", strategy="one", amount=60, venue="sim"):
    return book.reserve(venue=venue, intent=intent, agent=agent, strategy=strategy, amount=amount)


class RiskTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "risk.db"
        self.book = ReserveBook(self.path, 100)
        for a in ("alice", "bob"):
            self.book.set_budget(a, 100)
            for s in ("one", "two"):
                self.book.set_budget(a, 100, strategy=s)

    def test_kill_switch_persistent_and_inputs_fail_closed(self):
        with self.assertRaises(RiskRefusal):
            allocate(self.book, "a")
        self.book.halt(False)
        for bad in (dict(venue="polymarket"),dict(venue="SIM"),dict(amount=True),
                    dict(amount=0),dict(amount=1.5),dict(strategy="unknown")):
            with self.assertRaises(RiskRefusal):
                allocate(self.book, "a", **bad)
        self.book.halt(True)
        with self.assertRaises(RiskRefusal):
            allocate(ReserveBook(self.path, 100), "a")

    def test_parallel_competition_and_intent_replay(self):
        self.book.halt(False)
        def compete(pair):
            try:
                return pair, allocate(self.book, pair[0], agent=pair[1])
            except RiskRefusal:
                return pair, "refused"
        with ThreadPoolExecutor(max_workers=8) as pool:
            outcomes = list(pool.map(compete, [(f"i{i}", "alice" if i%2 else "bob") for i in range(32)]))
        (intent, a), = [p for p, state in outcomes if state=="held"]
        self.assertEqual(allocate(self.book, intent, agent=a), "held")
        with self.assertRaises(RiskRefusal):
            allocate(self.book, intent, agent=a, strategy="two")
        self.book.record(intent, "ambiguous")
        with self.assertRaises(RiskRefusal):
            allocate(self.book, "new")
        self.book.record(intent, "debited")
        with self.assertRaises(RiskRefusal):
            self.book.record(intent, "rejected")

    def test_agent_strategy_limits_and_confirmed_no_debit(self):
        self.book.set_budget("alice", 80, strategy="one")
        self.book.set_budget("alice", 80, strategy="two")
        self.book.set_budget("alice", 80)
        self.book.halt(False)
        self.assertEqual(allocate(self.book, "a"), "held")
        for kwargs in (dict(amount=81),dict(amount=21,strategy="two")):
            with self.assertRaises(RiskRefusal):
                allocate(self.book, "b", **kwargs)
        with self.assertRaises(RiskRefusal):
            self.book.set_budget("alice", 59, strategy="one")
        self.book.record("a", "rejected")
        self.assertEqual(allocate(self.book, "a"), "rejected")
        self.assertEqual(allocate(self.book, "b", amount=80), "held")

    def test_forced_process_exit_keeps_ambiguous_reservation(self):
        self.book.halt(False)
        code = ("from simmer_master.risk.policy import ReserveBook;"
                "from pathlib import Path;import os,sys;"
                "b=ReserveBook(Path(sys.argv[1]),100);"
                "b.reserve(venue='sim',intent='k',agent='alice',strategy='one',amount=100);"
                "b.record('k','ambiguous');os._exit(79)")
        child = subprocess.run([sys.executable,"-c",code,str(self.path)],capture_output=True,timeout=10)
        self.assertEqual(child.returncode,79,child.stderr)
        after = ReserveBook(self.path,100)
        self.assertEqual(allocate(after,"k",amount=100),"ambiguous")
        with self.assertRaises(RiskRefusal):
            allocate(after,"next",agent="bob")
        after.record("k","rejected")
        self.assertEqual(allocate(after,"next",agent="bob"),"held")
        with self.assertRaises(RiskRefusal):
            ReserveBook(self.path,101)

    def test_threshold_units_boundary_freshness_and_no_fill(self):
        now=datetime(2026,1,1,tzinfo=timezone.utc)
        case=dict(venue="sim",agent="a",market="b",side="no",expected_agent="a",
                  expected_market="b",expected_side="no",observed_at=now,now=now,
                  stop_loss="0.20",take_profit="0.50",pnl_ratio="-0.20",halted=False)
        self.assertEqual(observe(**case),dict(trigger="stop_loss",filled=False,dispatched=False))
        self.assertEqual(observe(**(case|dict(pnl_ratio="0.5")))["trigger"],"take_profit")
        self.assertEqual(observe(**(case|dict(halted=True)))["trigger"],"none")
        for delta in (dict(venue="kalshi"),dict(expected_side="yes"),dict(expected_agent="x"),
                      dict(pnl_ratio=float("nan")),dict(stop_loss="20"),dict(take_profit="0"),
                      dict(observed_at=now+timedelta(seconds=1)),
                      dict(observed_at=now-timedelta(seconds=31))):
            with self.assertRaises(RiskRefusal):
                observe(**(case|delta))
