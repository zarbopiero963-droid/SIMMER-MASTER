"""C18 local diagnostic notification regression: no market, provider or app import."""
import ast
import asyncio
from contextlib import suppress
import os
from pathlib import Path
import sqlite3
import tempfile
from threading import Event, Thread
import time
import unittest


class FeedError(ValueError):
    pass


def service_class():
    # The exact notification methods, constructor and public diagnostic status.
    # Do not import or instantiate the trading/simulation runtime or its feeds.
    path = Path(__file__).resolve().parents[1] / "src/simmer_master/strategy_paper_service.py"
    tree = ast.parse(path.read_bytes())
    original = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "PaperService")
    names = {"__init__", "guard", "_tell", "_send", "_last_notices", "status", "_notice_state", "_patience"}
    body = [n for n in original.body if getattr(n, "name", None) in names]
    assert {"__init__", "guard", "_tell", "_send", "_last_notices", "status"} <= {n.name for n in body}
    subset = ast.ClassDef(name="PaperService", bases=[], keywords=[], body=body, decorator_list=[])
    objects = [n for n in tree.body if getattr(n, "name", None) in {"_busy", "AccountingStopped"}]
    namespace = {"asyncio": asyncio, "Event": Event, "Thread": Thread, "suppress": suppress, "sqlite3": sqlite3,
                 "FeedError": FeedError, "now_ms": lambda: 1, "open_market_socket": lambda *_: None,
                 "os": os, "time": time, "_NOTICE_WAIT_S": .01}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[*objects, subset], type_ignores=[])),
                 str(path), "exec"), namespace)
    return namespace["PaperService"], namespace["AccountingStopped"]


PaperService, AccountingStopped = service_class()


def busy():
    exc = sqlite3.OperationalError("fixture busy")
    exc.sqlite_errorcode = sqlite3.SQLITE_BUSY
    return exc


class Queue:
    """Independent synthetic queues. Only local diagnostic sequence/cursor storage."""
    def __init__(self, path, count=0):
        self.path = path
        self.read_error = self.ack_error = None
        with sqlite3.connect(path) as con:
            con.execute("CREATE TABLE IF NOT EXISTS fixture_events(seq INTEGER PRIMARY KEY)")
            con.execute("CREATE TABLE IF NOT EXISTS fixture_cursor(seq INTEGER NOT NULL)")
            con.execute("INSERT INTO fixture_cursor SELECT 0 WHERE NOT EXISTS(SELECT 1 FROM fixture_cursor)")
            con.executemany("INSERT OR IGNORE INTO fixture_events VALUES (?)", ((i,) for i in range(1, count+1)))

    def cursor(self):
        with sqlite3.connect(self.path) as con:
            return con.execute("SELECT seq FROM fixture_cursor").fetchone()[0]

    def undelivered(self, *, wait_s=0):
        if self.read_error:
            raise self.read_error
        with sqlite3.connect(self.path) as con:
            return [{"seq": seq, "kind": "LOCAL_HEALTH"} for seq, in con.execute(
                "SELECT seq FROM fixture_events WHERE seq > (SELECT seq FROM fixture_cursor) ORDER BY seq LIMIT 100")]

    def delivered(self, seq, *, wait_s=0):
        if self.ack_error:
            raise self.ack_error
        with sqlite3.connect(self.path) as con:
            con.execute("UPDATE fixture_cursor SET seq=max(seq,?)", (seq,))


class DiagnosticNoticeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)

    def queue(self, name, count):
        return Queue(self.root / (name + ".db"), count)

    def service(self, accounts, callback):
        # No provider references; placeholder fields are never used by _send.
        return PaperService({name: (None, None, q) for name, q in accounts}, poll_ms=1000,
                            readers={}, notify=callback, clock=lambda: 1)

    async def until(self, condition):
        for _ in range(200):
            if condition():
                return
            await asyncio.sleep(.005)
        self.fail("fixture callback did not reach expected state")

    async def test_hundred_notices_partial_retry_and_reopen(self):
        q = self.queue("single", 100)
        seen = []
        fail = True

        def callback(row):
            nonlocal fail
            if row["seq"] == 100 and fail:
                fail = False
                raise BrokenPipeError()
            seen.append(row["seq"])

        svc = self.service([("A", q)], callback)
        await svc._send()
        before = q.cursor()
        self.assertEqual(svc.status()["notices"], "FAILED")
        reopened = Queue(q.path)
        svc.accounts["A"] = (None, None, reopened)
        await svc._send()
        self.assertEqual(len(seen), 100)  # base: 199 successful callbacks for 100 notices
        self.assertEqual(seen, list(range(1, 101)))
        self.assertEqual(before, 99)
        self.assertEqual(reopened.cursor(), 100)
        self.assertEqual(svc.status()["notices"], "OK")

    async def test_two_accounts_both_iteration_orders_and_recovery(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                a, b = self.queue("a"+str(reverse), 2), self.queue("b"+str(reverse), 2)
                seen = []
                fail = True

                def callback(row):
                    nonlocal fail
                    if row["account"] == "A" and row["seq"] == 2 and fail:
                        fail = False
                        raise BrokenPipeError()
                    seen.append((row["account"], row["seq"]))

                accounts = [("A", a), ("B", b)]
                svc = self.service(list(reversed(accounts)) if reverse else accounts, callback)
                await svc._send()
                self.assertEqual(svc.status()["notices"], "FAILED")
                self.assertEqual((a.cursor(), b.cursor()), (1, 2))
                self.assertEqual(svc._notice_states, {"A":"FAILED","B":"OK"})
                await svc._send()
                self.assertCountEqual(seen, [("A", 1), ("A", 2), ("B", 1), ("B", 2)])
                self.assertEqual((a.cursor(), b.cursor()), (2, 2))
                self.assertEqual(svc.status()["notices"], "OK")

    async def test_total_failure_and_healthy_account_continues(self):
        a,b = self.queue("a", 2),self.queue("b", 2)
        seen = []
        def callback(row):
            if row["account"] == "A":
                raise BrokenPipeError()
            seen.append(row["seq"])
        svc = self.service([("A",a),("B",b)],callback)
        await svc._send()
        self.assertEqual((a.cursor(),b.cursor()), (0,2))
        self.assertEqual(seen,[1,2])
        self.assertEqual(svc.status()["notices"],"FAILED")

    async def test_busy_read_is_degraded_but_other_queue_continues(self):
        a,b = self.queue("a", 1),self.queue("b", 1)
        a.read_error=busy()
        seen=[]
        svc=self.service([("A",a),("B",b)],lambda row:seen.append(row["account"]))
        await svc._send()
        self.assertEqual((a.cursor(),b.cursor()), (0,1))
        self.assertEqual(svc.status()["notices"],"FAILED")
        a.read_error=None
        await svc._send()
        self.assertEqual(seen,["B","A"])
        self.assertEqual(svc.status()["notices"],"OK")

    async def test_busy_ack_is_uncertain_and_other_queue_continues(self):
        a,b=self.queue("a",1),self.queue("b",1)
        a.ack_error=busy()
        seen=[]
        svc=self.service([("A",a),("B",b)],lambda row:seen.append(row["account"]))
        await svc._send()
        self.assertEqual((a.cursor(),b.cursor()),(0,1))
        self.assertEqual(svc.status()["notices"],"FAILED")
        a.ack_error=None
        await svc._send()
        # At-least-once if callback returned but the local ack was not durable.
        self.assertEqual(seen,["A","B","A"])
        self.assertEqual((a.cursor(),b.cursor()),(1,1))
        self.assertEqual(svc.status()["notices"],"OK")

    async def test_callback_that_sends_then_raises_is_uncertain(self):
        q=self.queue("a",1)
        seen=[]
        def uncertain(row):
            seen.append(row["seq"])
            raise BrokenPipeError()
        svc=self.service([("A",q)],uncertain)
        await svc._send()
        self.assertEqual(q.cursor(),0)
        self.assertEqual(svc.status()["notices"],"FAILED")
        svc.notify=lambda row:seen.append(row["seq"])
        await svc._send()
        self.assertEqual(seen,[1,1])  # cannot infer a recipient's effect from an exception
        self.assertEqual(q.cursor(),1)
        self.assertEqual(svc.status()["notices"],"OK")

    async def test_initial_status_and_empty_or_false_return_callback(self):
        a,b=self.queue("a",0),self.queue("b",1)
        svc=self.service([("A",a),("B",b)],lambda _:False)
        self.assertEqual(svc.status()["notices"],"WAITING")
        await svc._send()
        self.assertEqual((a.cursor(),b.cursor()),(0,1))
        self.assertEqual(svc.status()["notices"],"OK")

    async def test_corrupt_storage_is_still_fatal(self):
        a,b=self.queue("a",1),self.queue("b",1)
        a.read_error=sqlite3.DatabaseError("fixture corrupt")
        svc=self.service([("A",a),("B",b)],lambda _:self.fail("unexpected callback"))
        with self.assertRaises(AccountingStopped):
            await svc._send()
        self.assertEqual((a.cursor(),b.cursor()),(0,0))

    async def test_failure_dominates_waiting_until_ack(self):
        a,b=self.queue("a",1),self.queue("b",1)
        release,entered=Event(),Event()
        def fail(row):
            if row["account"]=="A":
                raise BrokenPipeError()
        svc=self.service([("A",a),("B",b)],fail)
        await svc._send()
        self.assertEqual(svc.status()["notices"],"FAILED")

        def delayed(row):
            entered.set()
            release.wait(5)
        svc.notify=delayed
        task=asyncio.create_task(svc._send())
        try:
            await self.until(entered.is_set)
            self.assertEqual(svc.status()["notices"],"FAILED")
        finally:
            release.set()
            await task
        self.assertEqual(svc.status()["notices"],"OK")

    async def test_bounded_last_notices_does_not_duplicate_stuck_worker(self):
        q=self.queue("a",1)
        release,entered,finished=Event(),Event(),Event()
        calls=[]
        def callback(row):
            calls.append(row["seq"])
            entered.set()
            release.wait(5)
            finished.set()
        svc=self.service([("A",q)],callback)
        try:
            svc._tell()
            await self.until(entered.is_set)  # start the worker before measuring its bounded shutdown
            await asyncio.wait_for(svc._last_notices(), timeout=1)
            self.assertEqual(calls,[1])
            self.assertEqual(q.cursor(),0)
        finally:
            release.set()
            await self.until(finished.is_set)
            await asyncio.sleep(.01)
        self.assertEqual(q.cursor(),0)

    async def test_cancelled_callback_never_confirms_late(self):
        q=self.queue("a",1)
        release,entered,finished=Event(),Event(),Event()
        def callback(_):
            entered.set()
            release.wait(5)
            finished.set()
        svc=self.service([("A",q)],callback)
        task=asyncio.create_task(svc._send())
        try:
            await self.until(entered.is_set)
            self.assertEqual(svc.status()["notices"],"WAITING")
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        finally:
            release.set()
            await self.until(finished.is_set)
            await asyncio.sleep(.01)
        self.assertEqual(q.cursor(),0)


if __name__=="__main__":
    unittest.main()
