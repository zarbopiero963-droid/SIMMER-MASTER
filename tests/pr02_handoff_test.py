from contextlib import contextmanager
import hashlib
import hmac
import json
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from qa.atlas.handoff import Denied, Queue, canonical, parse
from qa.atlas.queue_worker import tick

SCOPE = dict(repository="zarbopiero963-droid/SIMMER-MASTER", pull_request=2,
             installation=7, base_ref="master")
TARGET = dict(**SCOPE, head_sha="a"*40, base_sha="b"*40, merge_sha="c"*40,
              artifact_digest="sha256:"+"d"*64)
NOW = 1776000000
KEYS = {k: bytes([i])*32 for i,k in enumerate(("github-source", "requester", "runner"), 1)}
SUITE = "pr02-health-stdio"
ROOT = Path(__file__).resolve().parents[1]
NONCE = "e"*32


def signed(kind, role, body, now=NOW):
    envelope = dict(version="atlas-pr02-v1", kind=kind, role=role, issued_at=now, body=body)
    return dict(envelope, mac="sha256:"+hmac.new(KEYS[role],canonical(envelope),hashlib.sha256).hexdigest())


class AtlasHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.now = NOW
        self.db = self.root / "atlas.sqlite"
        self.q = self.open()
        self.addCleanup(lambda: self.q.db.close())

    def open(self):
        return Queue(self.db, **SCOPE, clock=lambda:self.now)

    def send(self, kind, role, body):
        return self.q.ingest(signed(kind,role,body,self.now),KEYS)

    def snapshot(self, target=TARGET, sequence=1, **rest):
        fields = dict(target, head_repository=SCOPE["repository"], sequence=sequence, observed_at=self.now)
        fields.update(rest)
        return self.send("snapshot","github-source",fields)

    def request(self,target=TARGET,nonce=NONCE, **rest):
        fields = dict(target,suite=SUITE,nonce=nonce,expires=self.now+600)
        fields.update(rest)
        return self.send("request","requester",fields)

    def evidence(self,claim,source="simmer_rest",status=200,up=True,signed_at=None):
        transcript = dict(discovered_tool="sm_get_health",arguments={}, request_id=1,
                          response_id=1,is_error=False,up=up)
        case=dict(case_id="mcp-health",outcome="PASS",discovery_digest="sha256:"+"f"*64,
                  transcript_digest="sha256:"+hashlib.sha256(canonical(transcript)).hexdigest(),
                  http_status=status,duration_ms=30,tool="sm_get_health",transport="stdio",
                  source=source,mcp=transcript)
        fields=claim.copy();fields.pop("deadline")
        return dict(fields,protocol="2025-11-25",client="OpenClaw",client_version="0.1-fixture",
                    started_at=self.now if signed_at is None else signed_at,finished_at=self.now,cases=[case])

    def test_roundtrip_and_restart(self):
        self.assertEqual(self.snapshot(),"OBSERVED")
        self.assertEqual(self.snapshot(),"DUPLICATE")
        self.assertEqual(self.request(),"READY_FOR_ATLAS")
        self.q.db.close();self.q=self.open()
        self.assertEqual(self.request(nonce="g"*32),"DUPLICATE")
        claim=self.q.claim()
        self.assertIsNone(self.q.claim())
        evidence=self.evidence(claim)
        self.assertEqual(self.send("evidence","runner",evidence),"ATLAS_PASS")
        self.assertTrue(self.q.state()[0]["current_atlas_pass"])
        with self.assertRaises(Denied):
            self.send("evidence","runner",evidence)

    def test_ref_sequence_scope_attestation_and_opaque_arguments(self):
        with self.assertRaises(Denied):
            self.snapshot(head_repository="outsider/fork")
        self.assertEqual(self.snapshot(),"OBSERVED")
        for kwargs in ({"repository":"wrong/project"},{"pull_request":3},{"installation":8},
                       {"head_sha":"0"*40},{"suite":"curl-or-shell"},{"instructions":"echo arbitrary"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(Denied):
                self.request(**kwargs)
        with self.assertRaises(Denied):
            self.snapshot(sequence=1,head_sha="1"*40)
        req=dict(TARGET,suite=SUITE,nonce=NONCE,expires=self.now+600)
        with self.assertRaises(Denied):
            self.send("request","runner",req)
        envelope=signed("request","requester",req)
        envelope["body"]["nonce"]="a"*30
        with self.assertRaises(Denied):
            self.q.ingest(envelope,KEYS)
        for raw in (b'{"role":"a","role":"b"}', b'{"value":1e9999}',b'["command"]'*3000):
            with self.assertRaises(Denied):parse(raw)

    def test_dedup_nonce_and_stale_commit(self):
        self.snapshot();self.request()
        self.request(nonce="g"*32)
        claim=self.q.claim()
        newer=dict(TARGET,head_sha="1"*40)
        self.now+=1
        self.snapshot(newer,sequence=2)
        with self.assertRaises(Denied):
            self.send("evidence","runner",self.evidence(claim))
        self.assertEqual(self.q.state()[0]["state"],"ATLAS_STALE")
        with self.assertRaises(Denied):
            self.request(newer,nonce="g"*32)
        self.assertEqual(self.request(newer,nonce="h"*32),"READY_FOR_ATLAS")

    def test_base_digest_and_merge_change_each_invalidate(self):
        self.snapshot();self.request()
        target=TARGET.copy()
        for i,k in enumerate(("base_sha","artifact_digest","merge_sha"),2):
            claim=self.q.claim()
            self.assertIsNotNone(claim)
            self.send("evidence","runner",self.evidence(claim))
            self.assertTrue(self.q.state()[-1]["current_atlas_pass"])
            target[k]="sha256:"+"1"*64 if k=="artifact_digest" else "0"*40
            self.snapshot(target,sequence=i)
            self.assertFalse(any(x["current_atlas_pass"] for x in self.q.state()))
            self.request(target,nonce=str(i)*32)

    def test_lease_fence_expiry_and_stale_snapshot(self):
        self.snapshot();self.request(expires=self.now+100)
        claim=self.q.claim()
        with self.assertRaises(Denied):
            self.send("evidence","runner",self.evidence(claim,signed_at=self.now-1))
        self.now+=101
        self.assertIsNone(self.q.claim())
        self.assertEqual(self.q.state()[0]["state"],"ATLAS_BLOCKED")
        with self.assertRaises(Denied):
            self.send("evidence","runner",self.evidence(claim))
        self.now+=300
        with self.assertRaises(Denied):self.request(nonce="h"*32)

    def test_expired_evidence_not_accepted_after_lock_wait(self):
        self.snapshot(); self.request()
        claim = self.q.claim()
        original = self.q.transaction
        envelope = signed("evidence", "runner", self.evidence(claim))

        @contextmanager
        def delayed_transaction():
            with original():
                self.now = claim["deadline"] + 1
                yield

        with patch.object(self.q, "transaction", delayed_transaction):
            with self.assertRaises(Denied):
                self.q.ingest(envelope, KEYS)
        self.assertFalse(self.q.state()[0]["current_atlas_pass"])

    def test_inbox_budget_excludes_invalid_names_and_directories(self):
        inbox = self.root / "inbox"
        inbox.mkdir()
        for i in range(128):
            (inbox / f"000.{i:03}.json").write_bytes(b"{}")
        (inbox / "000.json").mkdir()
        path = inbox / "snapshot.json"
        body = dict(TARGET, head_repository=SCOPE["repository"], sequence=1, observed_at=NOW)
        path.write_bytes(canonical(signed("snapshot", "github-source", body)))
        tick(self.q, inbox, KEYS)
        self.assertIsNotNone(self.q.current())
        self.assertFalse(path.exists())

    def test_inbox_cleanup_error_is_reported_without_hiding_next_entry(self):
        inbox = self.root / "inbox"
        inbox.mkdir()
        first = inbox / "000.json"
        first.write_bytes(b"{}")
        path = inbox / "snapshot.json"
        body = dict(TARGET, head_repository=SCOPE["repository"], sequence=1, observed_at=NOW)
        path.write_bytes(canonical(signed("snapshot", "github-source", body)))
        original = Path.unlink

        def unlink(candidate, *args, **kwargs):
            if candidate == first:
                raise PermissionError("fixture")
            return original(candidate, *args, **kwargs)

        with patch.object(Path, "unlink", unlink):
            tick(self.q, inbox, KEYS)
        self.assertIsNotNone(self.q.current())
        self.assertFalse(path.exists())

    def test_no_pass_without_expected_attestation(self):
        self.snapshot();self.request()
        claim=self.q.claim()
        for evidence in (self.evidence(claim,source="local_fixture"),
                         self.evidence(claim,status=503),
                         self.evidence(claim,up=False),
                         dict(self.evidence(claim),client="Curl"),
                         dict(self.evidence(claim),cases=[]),
                         dict(self.evidence(claim),lease="x"*32)):
            with self.subTest(evidence=evidence),self.assertRaises(Denied):
                self.send("evidence","runner",evidence)
        swapped=self.evidence(claim);swapped["cases"][0]["mcp"]["response_id"]=2
        with self.assertRaises(Denied):self.send("evidence","runner",swapped)

    def test_two_process_connections_claim_once(self):
        self.snapshot();self.request()
        def claim():
            q=self.open()
            try:return q.claim()
            finally:q.db.close()
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(r is not None for r in pool.map(lambda _:claim(),range(8))),1)

    def test_cli_no_auth_without_valid_key_and_qualified_inputs(self):
        cfg=self.root/"cfg.json";keys=self.root/"keys";keys.mkdir()
        cfg.write_bytes(canonical(dict(SCOPE,database=str(self.db))))
        for role,key in KEYS.items():(keys/role).write_bytes(key)
        cmd=[sys.executable,"-m","qa.atlas.queue_worker","--config",str(cfg),"--key-dir",str(keys)]
        malformed=subprocess.run([*cmd,"ingest"],input=b'{"command":"echo not-executed"}',
                                 capture_output=True,cwd=ROOT)
        self.assertEqual(malformed.returncode,2)
        self.assertNotIn(b"echo",malformed.stderr)
        body=dict(TARGET,head_repository=SCOPE["repository"], observed_at=NOW,sequence=1)
        stale=subprocess.run([*cmd,"ingest"],input=canonical(signed("snapshot","github-source",body)),
                             capture_output=True,cwd=ROOT)
        self.assertEqual(stale.returncode,2)
        status=subprocess.check_output([*cmd,"status"],cwd=ROOT)
        self.assertEqual(json.loads(status),[])


if __name__=="__main__":
    unittest.main()
