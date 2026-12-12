import os
from pathlib import Path
import tempfile
import unittest

from simmer_master.sim_catalog_history_store import PRICE_CIVIL, PRICE_OFFSET, SimCatalogHistoryStore
from simmer_master.sim_catalog_history_transfer import export_history, import_history


def append(store, dataset=PRICE_CIVIL,origin="provider_receipt", receipt="a"*64, price=.4):
    return store.append(dataset=dataset,origin=origin,market_id="match",interval_minutes=15,
        captured_at="2026-01-03T00:00:00Z",receipt_sha256=receipt,
        points=[{"timestamp":"2026-01-01 10:00:00" if dataset==PRICE_CIVIL else "2026-01-01T10:00:00+02:00",
                 "price_yes":price,"price_no":.55}])


class TransferTest(unittest.TestCase):
    def setUp(self):
        w=tempfile.TemporaryDirectory()
        self.addCleanup(w.cleanup)
        home=Path(w.name)
        for part in ("source","destination","files"):
            (home/part).mkdir(mode=0o700)
        self.src=SimCatalogHistoryStore(home/"source")
        self.dst=SimCatalogHistoryStore(home/"destination")
        self.target=home/"files"/"test.sqlite3"

    def test_roundtrip_preserves_source_origin_civil_and_explicit_raw_time(self):
        append(self.src)
        append(self.src,PRICE_OFFSET,"fixture")
        append(self.src,receipt="b"*64)
        out=export_history(self.src,self.target)
        self.assertEqual((out["receipts"],out["points"],out["lineage_links"]),(3,2,3))
        self.assertFalse(out["provider_signature_verified"])
        summary=import_history(self.dst,self.target,expected_sha256=out["sha256"])
        self.assertEqual(summary["appended"],{"receipts":3,"points":2,"lineage_links":3})
        self.assertEqual(import_history(self.dst,self.target,expected_sha256=out["sha256"])["appended"],
                         {"receipts":0,"points":0,"lineage_links":0})
        r=self.dst.read_range(dataset=PRICE_OFFSET,origin="fixture",market_id="match",interval_minutes=15,
                              start="2026-01-01T07:00:00Z",end="2026-01-01T09:00:00Z")
        self.assertEqual(r["observations"][0]["point"]["timestamp"],"2026-01-01T10:00:00+02:00")
        r=self.dst.read_range(dataset=PRICE_CIVIL,origin="provider_receipt",market_id="match",interval_minutes=15,
                              start="2026-01-01 00:00:00",end="2026-01-02 00:00:00")
        self.assertEqual(r["observations"][0]["point"]["timestamp"],"2026-01-01 10:00:00")
        self.assertEqual(r["observations"][0]["receipt_count"],2)

    def test_rejects_bad_pin_tamper_no_overwrite_symlink_and_public_modes(self):
        append(self.src)
        out=export_history(self.src,self.target)
        with self.assertRaises(FileExistsError):
            export_history(self.src,self.target)
        link=self.target.with_name("link")
        link.symlink_to(self.target)
        with self.assertRaises(OSError):
            import_history(self.dst,link,expected_sha256=out["sha256"])
        self.target.chmod(0o644)
        with self.assertRaises(ValueError):
            import_history(self.dst,self.target,expected_sha256=out["sha256"])
        self.target.chmod(0o600)
        with self.target.open("ab") as f:
            f.write(b"altered")
        with self.assertRaisesRegex(ValueError,"SHA-256 mismatch"):
            import_history(self.dst,self.target,expected_sha256=out["sha256"])

    def test_conflict_rolls_back_earlier_additions(self):
        append(self.src,receipt="b"*64)
        append(self.src,receipt="c"*64)
        append(self.dst,receipt="c"*64,price=.3)
        out=export_history(self.src,self.target)
        with self.assertRaisesRegex(ValueError,"conflicts"):
            import_history(self.dst,self.target,expected_sha256=out["sha256"])
        with self.dst._connect() as db:
            self.assertEqual(list(db.execute("SELECT receipt FROM sim_catalog_history_batches")),[("c"*64,)])

    def test_backup_copies_committed_wal(self):
        append(self.src,receipt="a"*64)
        with self.src._connect() as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            append(self.src,receipt="b"*64)
            out=export_history(self.src,self.target)
            self.assertEqual(out["receipts"],2)
            result=import_history(self.dst,self.target,expected_sha256=out["sha256"])
            self.assertEqual(result["appended"]["receipts"],2)
