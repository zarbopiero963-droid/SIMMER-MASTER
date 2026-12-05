"""No database credential grants access to Simmer or makes a migration live."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest

from simmer_master.risk.policy import ReserveBook, RiskRefusal
from simmer_master.risk.writer_fence import FenceDenied, acquire, release


class WriterFenceTests(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path=Path(work.name)/"reserve.sqlite3"
        self.legacy=ReserveBook(self.path,100_000)

    def test_only_one_acquire_and_old_objects_cannot_bypass(self):
        def attempt(_):
            try:
                return acquire(self.path,"ledger-1")
            except FenceDenied:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            owner,=[item for item in pool.map(attempt,range(16)) if item is not None]
        with self.assertRaises(RiskRefusal):
            self.legacy.halt(False)
        with self.assertRaises(RiskRefusal):
            ReserveBook(self.path,100_000)
        with self.assertRaises(RiskRefusal):
            ReserveBook(self.path,100_000,writer=replace(owner,nonce="f"*64))
        self.assertNotIn(owner.nonce,repr(owner))
        writer=ReserveBook(self.path,100_000,writer=owner)
        writer.set_budget("agent",300)
        release(self.path,owner)
        successor=acquire(self.path,"ledger-1")
        self.assertEqual(successor.epoch,owner.epoch+1)
        with self.assertRaises(RiskRefusal):
            writer.set_budget("agent",400)
        with self.assertRaises(FenceDenied):
            release(self.path,owner)
        ReserveBook(self.path,100_000,writer=successor).set_budget("agent",500)

    def test_independent_processes_cannot_claim_the_same_writer(self):
        code = """from simmer_master.risk.writer_fence import acquire, FenceDenied
import sys
try:
    acquire(sys.argv[1], 'ledger-1')
except FenceDenied:
    print('DENIED')
else:
    print('ACQUIRED')
"""
        children = [subprocess.Popen([sys.executable,"-c",code,str(self.path)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                    for _ in range(6)]
        results=[]
        try:
            for proc in children:
                out, err=proc.communicate(timeout=10)
                self.assertEqual(proc.returncode,0,err)
                results.append(out.strip())
        finally:
            for proc in children:
                if proc.poll() is None:
                    proc.kill()
                    proc.communicate()
        self.assertCountEqual(results,["ACQUIRED",*["DENIED"]*5])
        with self.assertRaises(RiskRefusal):
            self.legacy.halt(False)

    def test_halt_and_ambiguous_reservation_fail_closed(self):
        self.legacy.halt(False)
        with self.assertRaises(FenceDenied):
            acquire(self.path,"ledger-1")
        self.legacy.halt(True)
        owner=acquire(self.path,"ledger-1")
        writer=ReserveBook(self.path,100_000,writer=owner)
        writer.set_budget("agent",500)
        writer.set_budget("agent",500,strategy="s1")
        writer.halt(False)
        writer.reserve(venue="sim",intent="one",agent="agent",strategy="s1",amount=100)
        writer.record("one","ambiguous")
        writer.halt(True)
        with self.assertRaises(FenceDenied):
            release(self.path,owner)
        with self.assertRaises(FenceDenied):
            acquire(self.path,"ledger-1")
        writer.record("one","rejected")
        release(self.path,owner)
        with self.assertRaises(FenceDenied):
            acquire(self.path,"ledger-2")
        self.assertEqual(acquire(self.path,"ledger-1").epoch,2)
