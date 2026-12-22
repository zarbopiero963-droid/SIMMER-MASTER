import hashlib
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from simmer_master.storage.checkpoint import restore, snapshot
from simmer_master.storage.journal import DB, Journal, JournalDenied

ROOT = Path(__file__).resolve().parents[1]
ENV = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
KEY = "request-synthetic-001"
DIGEST = hashlib.sha256(b"test-intent").hexdigest()
SEEN = hashlib.sha256(b"test-observation").hexdigest()
SCOPE = "isolated"
CRASH = """
import os,sys
from simmer_master.storage.journal import Journal
p, step, key, digest, seen = sys.argv[1:]
j = Journal(p, 'isolated')
op = j.prepare(key, digest, venue='sim')
if step != '0':
    j.mark_ambiguous(op, digest)
if step == 'during':
    with j.connect() as conn:
        conn.execute('BEGIN IMMEDIATE')
        conn.execute("INSERT INTO operation_events VALUES (?,2,'CONFIRMED',?)",(op,seen))
        os._exit(83)
if step == '2':
    j.reconcile(op, verdict='CONFIRMED', observation_hash=seen)
os._exit(83)
"""


class RuntimeStorage(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.journal = Journal(self.directory("journal"), SCOPE, create=True)

    def directory(self, name):
        path = self.root / name
        path.mkdir(mode=0o700)
        return path

    def test_multi_connection_dedup_and_isolation(self):
        def prepare(_):
            return self.journal.prepare(KEY, DIGEST, venue="sim")
        with ThreadPoolExecutor(max_workers=8) as pool:
            ops = list(pool.map(prepare, range(32)))
        self.assertEqual(len(set(ops)), 1)
        other = Journal(self.journal.root, "other")
        self.assertEqual(other.operation_status(ops[0])["status"], "NOT_FOUND")
        with self.assertRaises(JournalDenied):
            other.mark_ambiguous(ops[0], DIGEST)
        self.assertNotEqual(other.prepare(KEY, DIGEST, venue="sim"), ops[0])

    def test_attempt_and_receipt_fail_closed(self):
        j = self.journal
        for venue in ("live", "polymarket", "kalshi", "SIM", None):
            with self.assertRaises(JournalDenied):
                j.prepare(KEY, DIGEST, venue=venue)
        with self.assertRaises(JournalDenied):
            j.prepare("short", DIGEST, venue="sim")
        op = j.prepare(KEY, DIGEST, venue="sim")
        with self.assertRaises(JournalDenied):
            j.prepare(KEY, SEEN, venue="sim")
        with self.assertRaises(JournalDenied):
            j.reconcile(op, verdict="CONFIRMED", observation_hash=SEEN)
        j.mark_ambiguous(op, DIGEST)
        j.mark_ambiguous(op, DIGEST)
        with self.assertRaises(JournalDenied):
            j.mark_ambiguous(op, SEEN)
        with self.assertRaises(JournalDenied):
            j.reconcile(op, verdict="UNKNOWN", observation_hash=SEEN)
        j.reconcile(op, verdict="REJECTED", observation_hash=SEEN)
        j.reconcile(op, verdict="REJECTED", observation_hash=SEEN)
        with self.assertRaises(JournalDenied):
            j.reconcile(op, verdict="CONFIRMED", observation_hash=SEEN)
        self.assertEqual(j.operation_status(op)["status"], "REJECTED")

    def test_process_crashes_resume_no_duplicate(self):
        for step, expected in (("0","PREPARED"), ("1","AMBIGUOUS"),
                               ("during","AMBIGUOUS"), ("2","CONFIRMED")):
            with self.subTest(step=step):
                path = self.directory("crash-" + step)
                Journal(path, SCOPE, create=True)
                p = subprocess.run([sys.executable,"-c",CRASH,str(path),step,KEY,DIGEST,SEEN],
                                   env=ENV,capture_output=True, timeout=15)
                self.assertEqual(p.returncode,83,p.stderr)
                start = time.monotonic()
                j = Journal(path,SCOPE)
                op = j.prepare(KEY,DIGEST,venue="sim")
                self.assertEqual(j.operation_status(op)["status"],expected)
                with j.connect(write=False) as conn:
                    self.assertEqual(conn.execute("SELECT COUNT(*) FROM operations").fetchone()[0],1)
                self.assertLess(time.monotonic()-start,60)

    def test_verified_restore_and_no_overwrite(self):
        j = self.journal
        op = j.prepare(KEY,DIGEST,venue="sim")
        j.mark_ambiguous(op, DIGEST)
        f, sha = snapshot(j,self.directory("snapshots"))
        j.reconcile(op, verdict="CONFIRMED", observation_hash=SEEN)
        restored_dir = self.directory("restore")
        start = time.monotonic()
        r = restore(f,sha,restored_dir,SCOPE)
        self.assertEqual(r.operation_status(op)["resolution"], "RECONCILE_READ_ONLY_NO_RETRY")
        self.assertEqual(r.prepare(KEY,DIGEST,venue="sim"),op)
        self.assertEqual(j.operation_status(op)["status"],"CONFIRMED")
        self.assertLess(time.monotonic()-start,60)
        with self.assertRaises(JournalDenied):
            restore(f,sha,restored_dir,SCOPE)
        tc = self.directory("tamper")
        f.write_bytes(f.read_bytes()+b"X")
        with self.assertRaises(JournalDenied):
            restore(f,sha,tc,SCOPE)
        self.assertEqual(list(tc.iterdir()),[])

    def test_symlink_unknown_version_and_nonprivate_state_rejected(self):
        root = self.directory("symlink")
        (root / DB).symlink_to(self.journal.path)
        with self.assertRaises(JournalDenied):
            Journal(root,SCOPE)
        root.chmod(0o755)
        with self.assertRaises(JournalDenied):
            Journal(root,SCOPE)
        with self.journal.connect() as conn:
            conn.execute("PRAGMA user_version=9")
        with self.assertRaises(JournalDenied):
            Journal(self.journal.root,SCOPE)
        missing = self.directory("missing")
        with self.assertRaises(sqlite3.OperationalError):
            Journal(missing,SCOPE)

    def test_real_mcp_stdio_sdk_local_derived_status(self):
        op = self.journal.prepare(KEY,DIGEST,venue="sim")
        self.journal.mark_ambiguous(op, DIGEST)
        evidence = self.directory("evidence")
        spec = StdioServerParameters(command=sys.executable,
           args=["-m","simmer_master.mcp_stdio","--build-sha","1"*40,
                 "--evidence-dir",str(evidence),"--journal-dir",str(self.journal.root),
                 "--journal-scope",SCOPE], env={"PYTHONPATH":str(ROOT/"src")})
        async def verify():
            with anyio.fail_after(15):
                async with stdio_client(spec) as (read,write):
                    async with ClientSession(read,write) as client:
                        await client.initialize()
                        tools = {t.name:t for t in (await client.list_tools()).tools}
                        tool = tools["sm_operation_status"]
                        self.assertTrue(tool.annotations.read_only_hint)
                        result = await client.call_tool(tool.name,{"operation_id":op})
                        row = result.structured_content
                        self.assertFalse(result.is_error,row)
                        self.assertEqual(json.loads(result.content[0].text),row)
                        self.assertEqual((row["source"],row["provenance"]),("project","derived"))
                        record = {x["field_id"]:x["value"] for x in row["data"]["records"][0]["fields"]}
                        self.assertEqual(record,self.journal.operation_status(op))
                        for args in ({"operation_id":op,"scope":"other"},{"operation_id":"../../etc"}):
                            error = await client.call_tool(tool.name,args)
                            self.assertTrue(error.is_error)
                            self.assertEqual(error.structured_content["error"]["code"], "VALIDATION_ERROR")
                        miss = await client.call_tool(tool.name,{"operation_id":"op_"+"0"*32})
                        self.assertEqual(miss.structured_content["data"]["records"][0]["fields"][0]["value"],"NOT_FOUND")
                        self.assertEqual(list(evidence.iterdir()),[])
        anyio.run(verify)
