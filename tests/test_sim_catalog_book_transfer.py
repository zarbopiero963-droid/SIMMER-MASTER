"""Synthetic-only tests for owner-private book transfer; no upstream transport."""
from contextlib import closing
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from simmer_master.mcp.registry import canonical
from simmer_master.sim_catalog_book_archive import SimCatalogBookArchive
from simmer_master.sim_catalog_book_transfer import export_book_archive, import_book_archive, restore_book_archive
from simmer_master.sim_catalog_polymarket_book import validate_book
from simmer_master.sim_catalog_venue_book_contract import PROJECTION, TOOL_NAME

BUILD="a"*40
COND="0x"+"b"*64
STAMP=1776000000000


class BookTransferTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home=Path(temp.name)
        for label in ("source","target","export","restore","evidence"):
            (home/label).mkdir(mode=0o700)
        self.source=SimCatalogBookArchive(home/"source")
        self.target=SimCatalogBookArchive(home/"target")
        self.restore_dir=home/"restore"
        self.path=home/"export"/"backup.sqlite3"
        self.ev=home/"evidence"

    def capture(self, request, *, price="0.40", age=250):
        books=[]
        for i,outcome in enumerate(("YES","NO")):
            wire={"market":COND,"asset_id":"111888","timestamp":str(STAMP+i),
                  "bids":[{"price":price,"size":"12.50"}],"asks":[{"price":"0.75","size":"2"}]}
            books.append(validate_book(wire,condition=COND,token="111888",outcome=outcome,as_of_ms=STAMP+age))
        data={"market_id":"synthetic","market_condition_id":COND,"schema_id":PROJECTION,
              "source":"polymarket_clob_public_book","catalogued_import_source":"polymarket",
              "catalogue_scope":"explicit_sim_id","snapshot_simultaneous_attested":False,
              "acquisition_utc_unix_ms":STAMP+age,"books":books,"hypothetical":{"test":"not_archived_here"}}
        proof=(canonical({"build_sha":BUILD,"tool":TOOL_NAME,"request_id":request,
              "projection_sha256":sha256(canonical(data).encode()).hexdigest(),"complete":False,
              "evidence_class":"local_provider_read_observation"})+"\n").encode()
        receipt=sha256(proof).hexdigest()
        p=self.ev/(receipt+".json")
        p.touch(mode=0o600)
        p.write_bytes(proof)
        self.source.capture({"source":"project","provenance":"derived","status":"partial","complete":False,
                    "request_id":request,"data":data,"evidence_ref":"sha256:"+receipt},
                    evidence_dir=self.ev,expected_build=BUILD)
        return receipt

    def test_roundtrip_restore_and_append_only_merge(self):
        receipts={self.capture("one"),self.capture("two",age=350),self.capture("correction",price="0.41")}
        snapshot=export_book_archive(self.source,self.path)
        self.assertEqual(snapshot["verified"],{"book_receipts":3,"book_values":4,"book_lineage":6})
        self.assertFalse(snapshot["external_receipts_included"])
        self.assertNotIn(b"111888",self.path.read_bytes())
        self.assertNotIn(b"not_archived_here",self.path.read_bytes())
        pin=snapshot["sha256"]
        self.assertEqual(snapshot,restore_book_archive(self.path,self.restore_dir,expected_sha256=pin))
        reader=SimCatalogBookArchive(self.restore_dir,read_only=True)
        self.assertEqual(sha256(reader.path.read_bytes()).hexdigest(),pin)
        query={"venue":"polymarket","market_id":"synthetic","condition":COND,"outcome":"YES",
               "start_ms":STAMP-1,"end_ms":STAMP+10}
        rows=reader.read_range(**query)["observations"]
        self.assertEqual(sorted(r["receipt_count"] for r in rows),[1,2])
        self.assertEqual({x["receipt_sha256"] for r in rows for x in r["lineage"]},receipts)
        self.assertEqual({r["book"]["bids"][0]["price"] for r in rows},{"0.40","0.41"})
        self.assertEqual(import_book_archive(self.target,self.path,expected_sha256=pin)["appended"],snapshot["verified"])
        self.assertEqual(set(import_book_archive(self.target,self.path,expected_sha256=pin)["appended"].values()),{0})
        with self.assertRaises(FileExistsError):
            restore_book_archive(self.path,self.restore_dir,expected_sha256=pin)
        with self.assertRaises(FileExistsError):
            export_book_archive(self.source,self.path)

    def test_wrong_digest_or_logically_damaged_local_snapshot_never_installs(self):
        self.capture("one")
        pin=export_book_archive(self.source,self.path)["sha256"]
        with self.assertRaises(ValueError):
            restore_book_archive(self.path,self.restore_dir,expected_sha256="0"*64)
        self.assertEqual(list(self.restore_dir.iterdir()),[])
        import sqlite3
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("DELETE FROM book_lineage WHERE outcome='YES'")
        new=sha256(self.path.read_bytes()).hexdigest()
        self.assertNotEqual(new,pin)
        with self.assertRaises(ValueError):
            restore_book_archive(self.path,self.restore_dir,expected_sha256=new)
        self.assertEqual(list(self.restore_dir.iterdir()),[])

    def test_existing_conflict_rolls_back_the_whole_transaction(self):
        match=self.capture("one")
        self.capture("two")
        pin=export_book_archive(self.source,self.path)["sha256"]
        with closing(self.target._connect()) as db,db:
            db.execute("INSERT INTO book_receipts VALUES (?,?,?,?,?,?)",(match,"synthetic",COND,STAMP,BUILD,"0"*64))
        with self.assertRaises(ValueError):
            import_book_archive(self.target,self.path,expected_sha256=pin)
        with closing(self.target._connect()) as db:
            self.assertEqual(list(db.execute("SELECT receipt FROM book_receipts")),[(match,)])
            self.assertEqual(db.execute("SELECT count(*) FROM book_values").fetchone()[0],0)
