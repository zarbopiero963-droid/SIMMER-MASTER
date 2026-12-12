"""Inert migration roundtrip; no database hosting or dispatch."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from simmer_master.storage.journal import Journal, JournalDenied
from simmer_master.storage.portable_journal import capture_sqlite, restore_sqlite_inspection


class PortableJournalTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        for name in ("source","target"):
            (self.root/name).mkdir(mode=0o700)
        self.source=Journal(self.root/"source","fixture-ledger",create=True)
        self.op=self.source.prepare("fixture-journal-key-01","a"*64,venue="sim")
        self.target=self.root/"target"

    def test_lossless_roundtrip_never_rearms_ambiguous_intent(self):
        self.source.claim_sim_attempt(self.op,"a"*64)
        self.source.prepare_review("fixture-review-key-01","c"*64)
        raw,digest=capture_sqlite(self.source)
        dst=restore_sqlite_inspection(raw,digest,self.target,"fixture-ledger")
        self.assertEqual(capture_sqlite(dst),(raw,digest))
        self.assertEqual(dst.operation_status(self.op)["resolution"],"RECONCILE_READ_ONLY_NO_RETRY")
        for attempt in (lambda: dst.claim_sim_attempt(self.op,"a"*64),
                        lambda: dst.prepare("fixture-new-key-001","d"*64,venue="sim"),
                        lambda: restore_sqlite_inspection(raw,digest,self.target,"fixture-ledger")):
            with self.assertRaises(JournalDenied):
                attempt()

    def test_integrity_alone_cannot_bless_invalid_history_or_other_scope(self):
        raw,digest=capture_sqlite(self.source)
        image=json.loads(raw)
        image["events"][0][3]="b"*64
        forged=json.dumps(image,sort_keys=True,separators=(",",":")).encode()
        with self.assertRaises(JournalDenied):
            restore_sqlite_inspection(forged,hashlib.sha256(forged).hexdigest(),self.target,"fixture-ledger")
        with self.assertRaises(JournalDenied):
            restore_sqlite_inspection(raw,digest,self.target,"other-ledger")
        with self.assertRaises(JournalDenied):
            restore_sqlite_inspection(raw+b" ",digest,self.target,"fixture-ledger")
        self.assertEqual(list(self.target.iterdir()),[])

    def test_mixed_scopes_are_never_silently_discarded(self):
        other=Journal(self.root/"source","other-ledger")
        other.prepare("fixture-journal-key-01","a"*64,venue="sim")
        with self.assertRaises(JournalDenied):
            capture_sqlite(self.source)
