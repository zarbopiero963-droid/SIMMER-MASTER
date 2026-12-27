"""C18 notices with the real engine and the real local ledger; the operator's channel is a fake."""
import asyncio
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from threading import Timer

from simmer_master.execution.paper import PaperLedger
from simmer_master.strategy_paper import PaperStrategyEngine
from simmer_master.strategy_paper_service import PaperService


def engine(root, name):
    return PaperStrategyEngine(PaperLedger(root, name, mode="PAPER", opening_cash="100", fee_rate="0", freshness_ms=5000))


def service(engines, notify):
    return PaperService({name: ("KALSHI", 5000, item) for name, item in engines.items()},
                        poll_ms=1000, readers={}, notify=notify)


def note(item, count):
    for number in range(count):
        (item.release if number % 2 else item.halt)(now_ms=1000 + number)


def connection(item):
    path = next(p for p in item._ledger.path.iterdir() if p.suffix in (".sqlite3", ".sqlite", ".db"))
    return sqlite3.connect(path, isolation_level=None, check_same_thread=False)


_CHILD = """
import asyncio, sys, time
from pathlib import Path
from test_c18_notice_engine import engine, service
def notify(row):
    print(row["seq"], flush=True)
    if row["seq"] == int(sys.argv[2]):
        time.sleep(60)
asyncio.run(service({"a": engine(Path(sys.argv[1]), "a")}, notify)._send())
"""


class NoticeEngineTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def held(self, item):
        """Another process that writes in this ledger, for as long as the context lasts."""
        con = connection(item)
        con.execute("BEGIN IMMEDIATE")
        return closing(con)

    def test_busy_ledgers_do_not_hold_up_the_program(self):
        engines = {name: engine(self.root, name) for name in ("a", "b", "c")}
        for item in engines.values():
            note(item, 1)
        seen = []
        program = service(engines, seen.append)
        with self.held(engines["a"]), self.held(engines["b"]):
            began = time.monotonic()
            asyncio.run(program._send())
            self.assertLess(time.monotonic() - began, 2)  # five seconds each before
        self.assertEqual(([row["account"] for row in seen], program.notices), (["c"], "FAILED"))
        asyncio.run(program._send())  # nothing was lost
        self.assertEqual(([row["account"] for row in seen], program.notices), (["c", "a", "b"], "OK"))

    def test_a_ledger_busy_at_the_confirmation_repeats_and_never_loses(self):
        item, seen = engine(self.root, "a"), []
        note(item, 2)
        # The other process starts writing between the delivery and its confirmation.
        with closing(connection(item)) as con:
            def hold(row):
                seen.append(row["seq"])
                if len(seen) == 2:
                    con.execute("BEGIN IMMEDIATE")
            program = service({"a": item}, hold)
            began = time.monotonic()
            asyncio.run(program._send())
            self.assertLess(time.monotonic() - began, 2)
            self.assertEqual(program.notices, "FAILED")
        asyncio.run(program._send())
        self.assertEqual((seen[:2], seen[2:], item.undelivered(), program.notices), (seen[2:], seen[:2], [], "OK"))

    def test_a_short_writer_is_waited_for_at_the_confirmation(self):
        item, seen = engine(self.root, "a"), []
        note(item, 1)
        with closing(connection(item)) as con:
            def notify(row):
                seen.append(row["seq"])
                con.execute("BEGIN IMMEDIATE")
                Timer(0.1, con.execute, ("ROLLBACK",)).start()
            program = service({"a": item}, notify)
            asyncio.run(program._send())
        self.assertEqual((len(seen), item.undelivered(), program.notices), (1, [], "OK"))

    def test_a_failed_account_outweighs_a_waiting_and_a_healthy_one(self):
        engines = {name: engine(self.root, name) for name in ("a", "b", "c")}
        for item in engines.values():
            note(item, 1)
        states = []

        def notify(row):
            states.append(program.status()["notices"])
            if row["account"] == "a":
                raise BrokenPipeError
        program = service(engines, notify)
        self.assertEqual(program.status()["notices"], "WAITING")
        asyncio.run(program._send())
        # While b and c are on their way and after they arrived, the failure of a stays visible.
        self.assertEqual((states, program.status()["notices"]), (["WAITING", "FAILED", "FAILED"], "FAILED"))
        self.assertEqual([len(item.undelivered()) for item in engines.values()], [1, 0, 0])

    def test_only_notices_reach_the_operator(self):
        item, seen = engine(self.root, "a"), []
        item.note("CLIENT_REQUEST", now_ms=1000)  # in the ledger, but nothing an operator must be told
        note(item, 1)
        asyncio.run(service({"a": item}, lambda row: seen.append(row["kind"]))._send())
        self.assertEqual((seen, [row["kind"] for row in item.events()]), (["HALTED"], ["CLIENT_REQUEST", "HALTED"]))

    def test_a_full_batch_and_its_rest_with_a_failure_anywhere(self):
        for position in (1, 100, 101, 130):
            with self.subTest(position=position):
                item, seen, broken = engine(self.root, f"p{position}"), [], [True]
                note(item, 130)

                def notify(row):
                    if len(seen) == position - 1 and broken:
                        broken.clear()
                        raise BrokenPipeError
                    seen.append(row["seq"])
                program = service({"a": item}, notify)
                for _ in range(4):
                    asyncio.run(program._send())
                self.assertEqual((len(seen), seen, item.undelivered(), program.notices), (130, sorted(set(seen)), [], "OK"))

    def test_a_killed_process_repeats_only_what_was_not_confirmed(self):
        item = engine(self.root, "a")
        note(item, 3)
        sequence = [row["seq"] for row in item.undelivered()]
        with subprocess.Popen([sys.executable, "-B", "-c", _CHILD, str(self.root), str(sequence[1])],
                              stdout=subprocess.PIPE, text=True) as child:
            self.addCleanup(child.kill)
            printed = [int(child.stdout.readline()) for _ in range(2)]
            child.send_signal(signal.SIGKILL)
        self.assertEqual((printed, child.returncode), (sequence[:2], -signal.SIGKILL))
        seen = []
        again = engine(self.root, "a")
        program = service({"a": again}, lambda row: seen.append(row["seq"]))
        asyncio.run(program._send())
        self.assertEqual((seen, again.undelivered(), program.notices), (sequence, [], "OK"))


if __name__ == "__main__":
    unittest.main()
