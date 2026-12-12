"""Collector scheduler/recovery/receipt tests with subprocess-free synthetic transport."""
from pathlib import Path
import tempfile
import os
import unittest

import anyio

from simmer_master.mcp_stdio import EvidenceStore
from simmer_master.sim_catalog_history_archive import SimCatalogHistoryArchive
from simmer_master.sim_catalog_history_store import SimCatalogHistoryStore
from simmer_master.sim_history_collector import CollectorError, RunLedger, TOOL, collect, source_tree_sha256, verify_capture

BUILD = "a"*40
ARGS = {"market_id":"book-test","interval":15}


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base=Path(self.temp.name)
        self.state=base/"state"
        self.evidence=base/"evidence"
        self.archive=base/"archive"
        for path in (self.state,self.evidence,self.archive):
            path.mkdir(mode=0o700)
        self.ledger=RunLedger(self.state)
        self.ms=[100_000]
        self.calls=[]
        self.receipt="a"*64

    async def success(self, args):
        self.calls.append(args)
        return {"status":"partial"}

    def trusted_fixture_verify(self, envelope, *, args):
        return self.receipt,"offset_attested",7

    def execute(self, markets=None, *, call=None, check=None, max_markets=3):
        async def run():
            return await collect(self.ledger, markets or ["one","two","three","four"],
                                 call or self.success, check or self.trusted_fixture_verify,
                                 cadence_minutes=1,max_markets=max_markets,hours=24,interval=15,
                                 clock=lambda:self.ms[0])
        return anyio.run(run)

    def test_limit_no_rolling_boundary_burst_checkpoints_and_private_progress(self):
        self.assertEqual(self.execute()["attempted_markets"],3)
        self.assertEqual(self.execute()["outcome"],"rolling_budget")
        self.ms[0]+=59_999
        self.assertEqual(self.execute(["two"])["outcome"],"rolling_budget")
        self.ms[0]+=1
        self.assertEqual(self.execute(["two"])["estimated_max_gets"],3)
        self.assertEqual(len(self.calls),4)
        self.assertTrue(all(c["venue"]=="sim" and c["view"]=="external_price_history" for c in self.calls))
        self.assertEqual((self.state/"last-progress.json").stat().st_mode&0o777,0o600)
        with self.ledger.acquire() as acquired:
            self.assertTrue(acquired)
            self.assertEqual(self.ledger.db.execute("SELECT COUNT(*) FROM collector_checkpoints").fetchone()[0],4)

    def test_long_allowlist_never_starves_new_or_least_recent(self):
        names=["f","e","d","c","b","a","g"]
        self.assertEqual(self.execute(names)["archived_batches"],3)
        self.assertEqual([x["market_id"] for x in self.calls],["a","b","c"])
        self.ms[0]+=120_000
        self.assertEqual(self.execute(names)["archived_batches"],3)
        self.assertEqual([x["market_id"] for x in self.calls[3:]],["d","e","f"])
        self.ms[0]+=120_000
        self.assertEqual(self.execute(names)["archived_batches"],3)
        self.assertEqual([x["market_id"] for x in self.calls[6:]],["g","a","b"])

    def test_fifo_config_rejected_without_blocking_and_exact_source_tree_pin(self):
        path=self.state/"collector.lock"
        os.mkfifo(path,mode=0o600)
        with self.assertRaises(CollectorError):
            self.execute(["one"])
        scratch=self.state/"src"
        package=scratch/"simmer_master"
        package.mkdir(parents=True)
        a=package/"mcp_stdio.py"
        b=package/"helper.py"
        a.write_text("# gateway")
        b.write_text("# helper")
        digest=source_tree_sha256(scratch)
        self.assertEqual(source_tree_sha256(scratch),digest)
        b.write_text("# changed")
        self.assertNotEqual(source_tree_sha256(scratch),digest)
        b.unlink()
        b.symlink_to(a)
        with self.assertRaises(OSError):
            source_tree_sha256(scratch)

    def test_exclusive_lock_refuses_concurrent_invocation(self):
        other=RunLedger(self.state)
        with other.acquire() as acquired:
            self.assertTrue(acquired)
            report=self.execute()
            self.assertEqual(report["outcome"],"another_run_holds_lock")
            self.assertEqual(self.calls,[])

    def test_interrupted_attempt_consumes_cadence_without_a_checkpoint(self):
        first=RunLedger(self.state)
        with first.acquire():
            attempt,blocked=first.reserve("one",self.ms[0],60_000)
            self.assertIsNone(blocked)
            self.assertIsNotNone(attempt)
        recovered=self.execute(["one"])
        self.assertEqual(recovered["stale_reservations_marked_interrupted"],1)
        self.assertEqual(recovered["outcome"],"not_due")
        self.assertEqual(self.calls,[])
        with self.ledger.acquire():
            self.assertEqual(self.ledger.db.execute("SELECT status FROM collector_attempts").fetchone()[0],
                             "interrupted")
            self.assertEqual(self.ledger.db.execute("SELECT COUNT(*) FROM collector_checkpoints").fetchone()[0],0)
        self.ms[0]+=60_000
        self.assertEqual(self.execute(["one"])["outcome"],"archived")
        self.assertEqual(len(self.calls),1)

    def test_rate_limit_stops_without_retry_and_persists_provider_cooldown(self):
        async def throttle(args):
            self.calls.append(args)
            return {"status":"error","error":{"code":"RATE_LIMITED","retry_after_ms":90_000}}
        blocked=self.execute(call=throttle)
        self.assertEqual(blocked["error"],"RATE_LIMITED")
        self.assertEqual(blocked["archived_batches"],0)
        self.assertEqual(len(self.calls),1)
        self.ms[0]+=89_999
        self.assertEqual(self.execute(["two"])["outcome"],"cooldown")
        self.assertEqual(len(self.calls),1)
        self.ms[0]+=1
        self.assertEqual(self.execute(["two"])["outcome"],"archived")

    def test_verification_failure_never_commits_checkpoint(self):
        def bad(envelope,*,args):
            raise CollectorError("RECEIPT_CONTENT_MISMATCH")
        r=self.execute(check=bad)
        self.assertEqual(r["error"],"RECEIPT_CONTENT_MISMATCH")
        self.assertEqual(len(self.calls),1)
        with self.ledger.acquire():
            self.assertEqual(self.ledger.db.execute("SELECT COUNT(*) FROM collector_checkpoints").fetchone()[0],0)

    def test_readback_requires_same_call_receipt_same_scope_and_persisted_lineage(self):
        data={"view":"external_price_history","catalogue_scope":"explicit_sim_id",
              "price_origin":"provider_external_price_history","market_id":"book-test",
              "observation_status":"observed","timestamp_basis":"provider_offset_not_attested",
              "interval_minutes":15,"provider_points_received":1,
              "points":[{"timestamp":"2026-01-03 10:00:00","price_yes":0.4,"price_no":0.55}],
              "acquisition":{"source":"simmer_rest","market_id":"book-test",
                             "gateway_read_at_utc":"2026-01-03T11:00:00Z",
                             "gateway_time_is_provider_time":False}}
        source=EvidenceStore(self.evidence,BUILD)
        archive=SimCatalogHistoryArchive(SimCatalogHistoryStore(self.archive))
        request_id="b"*32
        ref=source.record(TOOL,request_id,data,False,fsync_directory=True)
        env={"data":data,"status":"partial","complete":False,"source":"project","provenance":"derived",
             "request_id":request_id,"evidence_ref":ref}
        def verify(value=env,*,args=ARGS,sha=BUILD):
            return verify_capture(value,args=args,native_build_sha=sha,evidence_dir=self.evidence,history_dir=self.archive)
        with self.assertRaisesRegex(CollectorError,"ARCHIVE_RECEIPT_LINEAGE_MISSING"):
            verify()
        archive.capture(data,ref)
        self.assertEqual(verify(),(ref.split(":")[1],"provider_offset_not_attested",1))
        with self.assertRaisesRegex(CollectorError,"RECEIPT_CONTENT_MISMATCH"):
            verify(sha="c"*40)
        with self.assertRaisesRegex(CollectorError,"PROVIDER_HISTORY_NOT_ATTESTED"):
            verify({**env,"provenance":"fixture"})
        with self.assertRaisesRegex(CollectorError,"ARCHIVE_OBSERVATION_NOT_QUALIFIED"):
            verify(args={**ARGS,"interval":60})
