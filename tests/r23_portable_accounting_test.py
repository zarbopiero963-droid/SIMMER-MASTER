"""Portable book and operation journal, without claiming cross-store handoff."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from simmer_master.risk.policy import ReserveBook, RiskRefusal
from simmer_master.risk.writer_fence import acquire
from simmer_master.storage.journal import Journal
from simmer_master.storage.portable_accounting import capture, validate
from simmer_master.strategy_jobs import StrategyJobs


class PortableAccountingTests(unittest.TestCase):
    def setUp(self):
        scope="fixtures"
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root=Path(work.name)
        store=root/"book.sqlite3"
        ReserveBook(store,1000)
        self.book=ReserveBook(store,1000,writer=acquire(store,scope))
        self.jobs=StrategyJobs(self.book,wallet_rpm=10,agent_rpm=5,strategy_rpm=2)
        self.book.set_budget("agent",300)
        self.book.set_budget("agent",300,strategy="s1")
        self.jobs.enable_actor("agent",True)
        self.book.halt(False)
        params=dict(principal="agent",strategy="s1",request="intent",venue="sim",amount=150,
                    body_digest="f"*64,epoch=1000)
        self.intent,_=self.jobs.schedule(**params)
        self.book.record(self.intent,"ambiguous")
        state=root/"journal"
        state.mkdir(mode=0o700)
        self.journal=Journal(state,scope,create=True)
        self.op=self.journal.prepare("fixture-journal-key-01","a"*64,venue="sim")
        self.journal.claim_sim_attempt(self.op,"a"*64)
        self.scope=scope

    def snapshot(self):
        return capture(self.book,ledger=self.scope,journal=self.journal,journal_scope=self.scope)

    def test_independent_snapshot_preserves_pending_and_no_authority(self):
        with self.assertRaisesRegex(RiskRefusal,"paused"):
            self.snapshot()
        self.book.halt(True)
        raw,digest=self.snapshot()
        bundle=validate(raw,digest,ledger=self.scope,journal_scope=self.scope)
        self.assertEqual(self.snapshot(),(raw,digest))
        self.assertFalse(bundle["atomic_handoff"])
        self.assertEqual(bundle["accounting"]["holds"],[[self.intent,"agent","s1",150,"ambiguous"]])
        self.assertEqual(json.loads(bundle["journal"])["events"][1],[self.op,1,"AMBIGUOUS","a"*64])
        self.assertNotIn(self.book._writer.nonce.encode(),raw)

    def test_recomputing_digest_cannot_clear_history_or_exceed_cap(self):
        self.book.halt(True)
        raw,digest=self.snapshot()
        for change in ("handoff","amount","body"):
            with self.subTest(change=change):
                modified=json.loads(raw)
                if change=="handoff":
                    modified["atomic_handoff"]=True
                elif change=="amount":
                    modified["accounting"]["holds"][0][3]=301
                else:
                    modified["accounting"]["strategy_jobs"][0][4]="bad"
                invalid=json.dumps(modified,sort_keys=True,separators=(",",":")).encode()
                with self.assertRaises(RiskRefusal):
                    validate(invalid,sha256(invalid).hexdigest(),ledger=self.scope,journal_scope=self.scope)
