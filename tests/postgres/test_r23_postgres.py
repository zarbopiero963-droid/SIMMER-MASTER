"""Real, disposable PostgreSQL only. No account credentials or provider requests."""
from concurrent.futures import ThreadPoolExecutor
import os
import unittest

from simmer_master.risk.policy import RiskRefusal
from simmer_master.risk.postgres_book import PostgresReserveBook, acquire_postgres, release_postgres
from simmer_master.strategy_jobs import StrategyJobs


@unittest.skipUnless(os.environ.get("SIMMER_TEST_POSTGRES_DSN"), "isolated PostgreSQL fixture not configured")
class RealPostgresTests(unittest.TestCase):
    def setUp(self):
        import psycopg
        from psycopg.conninfo import conninfo_to_dict
        fields=conninfo_to_dict(os.environ["SIMMER_TEST_POSTGRES_DSN"])
        if (fields.get("host") not in {"127.0.0.1","::1"} or fields.get("dbname")!="simmer_r23_fixture"
                or fields.get("user")!="simmer_fixture"
                or any(k not in {"host","port","dbname","user","password","connect_timeout"} for k in fields)):
            self.fail("Only a dedicated local test database can be used")
        fields["connect_timeout"]="3"
        self.connect=lambda: psycopg.connect(**fields)
        with self.connect() as conn:
            conn.execute("DROP SCHEMA IF EXISTS simmer_ledger CASCADE")
        self.addCleanup(self.cleanup)

    def cleanup(self):
        with self.connect() as conn:
            conn.execute("DROP SCHEMA IF EXISTS simmer_ledger CASCADE")

    def test_exact_writer_scope_and_same_strategy_projection(self):
        def acquire(_):
            try:
                return acquire_postgres(self.connect,"scope-1",1_000)
            except RiskRefusal:
                return None

        with ThreadPoolExecutor(max_workers=8) as pool:
            writer,=[p for p in pool.map(acquire,range(12)) if p is not None]
        book=PostgresReserveBook(self.connect,1_000,writer=writer)
        job=StrategyJobs(book,wallet_rpm=10,agent_rpm=5,strategy_rpm=2)
        book.set_budget("agent",300)
        book.set_budget("agent",300,strategy="s1")
        job.enable_actor("agent",True)
        book.halt(False)
        params=dict(principal="agent",strategy="s1",request="intent",venue="sim",amount=150,
                    body_digest="f"*64,epoch=1000)
        ref,status=job.schedule(**params)
        self.assertEqual(status,"held")
        self.assertEqual(job.schedule(**params),(ref,"held"))
        cfg,used,unknown,scopes=job.owner_report()
        self.assertEqual((cfg,used,unknown),((1000,0),150,0))
        self.assertEqual(scopes,[("agent","",300,150,0,0),("agent","s1",300,150,0,0)])
        self.assertIs(type(used),int)
        book.halt(True)
        with self.assertRaises(RiskRefusal):
            release_postgres(self.connect,writer)
        book.record(ref,"rejected")
        release_postgres(self.connect,writer)
        successor=acquire_postgres(self.connect,"scope-1",1_000)
        self.assertEqual(successor.epoch,writer.epoch+1)
        with self.assertRaises(RiskRefusal):
            book.halt(False)
        self.assertEqual(StrategyJobs(PostgresReserveBook(self.connect,1_000,writer=successor),
                         wallet_rpm=10,agent_rpm=5,strategy_rpm=2).owner_report()[1],0)

    def test_sqlite_to_postgres_lossless_inspection_cannot_activate_writer(self):
        from pathlib import Path
        import tempfile

        from simmer_master.risk.policy import ReserveBook
        from simmer_master.risk.writer_fence import acquire
        from simmer_master.storage.journal import Journal
        from simmer_master.storage.portable_accounting import capture
        from simmer_master.storage.postgres_inspection import export_postgres_inspection, restore_postgres_inspection

        with tempfile.TemporaryDirectory() as raw:
            root=Path(raw)
            path=root/"book.sqlite3"
            scope="fixture-migration"
            ReserveBook(path,1000)
            writer=acquire(path,scope)
            book=ReserveBook(path,1000,writer=writer)
            jobs=StrategyJobs(book,wallet_rpm=10,agent_rpm=5,strategy_rpm=2)
            book.set_budget("agent",300)
            book.set_budget("agent",300,strategy="s1")
            jobs.enable_actor("agent",True)
            book.halt(False)
            intent,_=jobs.schedule(principal="agent",strategy="s1",request="intent",venue="sim",amount=150,
                                  body_digest="f"*64,epoch=1000)
            book.record(intent,"ambiguous")
            book.record(intent,"debited")
            self.assertTrue(jobs.record_fixture_settlement(principal="agent",strategy="s1",request="intent",
                                                          receipt_digest="e"*64,returned=190))
            book.halt(True)
            state=root/"journal"
            state.mkdir(mode=0o700)
            journal=Journal(state,scope,create=True)
            operation=journal.prepare("fixture-journal-key-01","a"*64,venue="sim")
            journal.claim_sim_attempt(operation,"a"*64)
            bundle,digest=capture(book,ledger=scope,journal=journal,journal_scope=scope)
            self.assertEqual(restore_postgres_inspection(self.connect,bundle,digest,ledger=scope,journal_scope=scope),digest)
            self.assertEqual(export_postgres_inspection(self.connect,ledger=scope,journal_scope=scope),(bundle,digest))
            with self.assertRaisesRegex(RiskRefusal,"quarantined"):
                acquire_postgres(self.connect,scope,1000)
            with self.assertRaisesRegex(RiskRefusal,"empty"):
                restore_postgres_inspection(self.connect,bundle,digest,ledger=scope,journal_scope=scope)
