"""Owner-private append-only Polymarket book archive. Never a trade ledger."""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3

from .mcp.registry import canonical
from .sim_catalog_history_store import _private
from .sim_catalog_polymarket_book import validate_book
from .sim_catalog_venue_book_contract import PROJECTION, TOOL_NAME
from .storage.journal import side_file

DEFAULT_LIMIT = 5
MAX_LIMIT = 10
_SOURCE = "polymarket_clob_public_book"
_SCHEMA = """
CREATE TABLE IF NOT EXISTS book_receipts (
  receipt TEXT PRIMARY KEY, market TEXT NOT NULL, condition TEXT NOT NULL,
  capture INTEGER NOT NULL, build TEXT NOT NULL, projection TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS book_values (
  market TEXT NOT NULL, condition TEXT NOT NULL, outcome TEXT NOT NULL,
  observed INTEGER NOT NULL, value_sha TEXT NOT NULL, payload TEXT NOT NULL,
  PRIMARY KEY (market,condition,outcome,observed,value_sha)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS book_lineage (
  receipt TEXT NOT NULL REFERENCES book_receipts, market TEXT NOT NULL, condition TEXT NOT NULL,
  outcome TEXT NOT NULL, observed INTEGER NOT NULL, value_sha TEXT NOT NULL,
  PRIMARY KEY (receipt,outcome),
  FOREIGN KEY (market,condition,outcome,observed,value_sha) REFERENCES book_values
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS book_lineage_by_value
  ON book_lineage (market,condition,outcome,observed,value_sha,receipt);
"""


def _require(ok):
    if not ok:
        raise ValueError("Unverified or invalid local book observation.")


def _matches(pattern, value):
    return type(value) is str and re.fullmatch(pattern, value) is not None


def _ms(value):
    return type(value) is int and 10**12 <= value < 10**13


def _hash(raw):
    return sha256(raw).hexdigest()


class SimCatalogBookArchive:
    """Verified local receipts; owner-private paths are not tamper-proof storage."""
    def __init__(self, directory, *, read_only=False):
        _require(os.name == "posix" and hasattr(os, "O_NOFOLLOW") and type(read_only) is bool)
        self.read_only = read_only
        d = Path(directory).absolute()
        _private(d.lstat(), directory=True)
        self.directory = d.resolve(strict=True)
        self.path = self.directory / "sim-catalog-book.sqlite3"
        flags = os.O_RDONLY if read_only else os.O_CREAT | os.O_RDWR
        fd = os.open(self.path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            _private(os.fstat(fd))
        finally:
            os.close(fd)
        with closing(self._connect()) as db:
            if read_only:
                _require({r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                         == {"book_receipts", "book_values", "book_lineage"})
            else:
                db.executescript(_SCHEMA)

    def _connect(self):
        _private(self.directory.lstat(), directory=True)
        _private(self.path.lstat())
        for suffix in ("-wal", "-shm", "-journal"):
            st = side_file(self.path.with_name(self.path.name + suffix))
            if st is None:
                continue
            _require(not self.read_only)
            _private(st)
        if self.read_only:
            # Do not let SQLite create a WAL shared-memory file on a read.
            # This archive's writable profile uses rollback journaling.
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as f:
                _private(os.fstat(f.fileno()))
                _require(f.read(20)[18:20] == b"\x01\x01")
        db = sqlite3.connect(self.path.as_uri() + ("?mode=ro" if self.read_only else "?mode=rw"),
                             uri=True, timeout=5)
        db.execute("PRAGMA foreign_keys=ON")
        if self.read_only:
            db.execute("PRAGMA query_only=ON")
        else:
            db.execute("PRAGMA synchronous=FULL")
        return db

    def capture(self, envelope, *, evidence_dir, expected_build):
        _require(not self.read_only)
        ref = envelope.get("evidence_ref")
        _require(_matches(r"sha256:[a-f0-9]{64}", ref) and _matches(r"[a-f0-9]{40}", expected_build)
                 and envelope.get("status") == "partial" and envelope.get("complete") is False
                 and envelope.get("source") == "project" and envelope.get("provenance") == "derived")
        receipt = ref[7:]
        store = Path(evidence_dir).absolute()
        _private(store.lstat(), directory=True)
        fd = os.open(store / (receipt + ".json"), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as f:
            _private(os.fstat(f.fileno()))
            raw = f.read(16_385)
        _require(len(raw) <= 16_384 and _hash(raw) == receipt)
        data = envelope.get("data")
        _require(type(data) is dict and data.get("schema_id") == PROJECTION and data.get("source") == _SOURCE
                 and data.get("catalogue_scope") == "explicit_sim_id" and data.get("catalogued_import_source") == "polymarket"
                 and data.get("snapshot_simultaneous_attested") is False)
        projection = _hash(canonical(data).encode())
        _require(json.loads(raw) == {"build_sha": expected_build, "tool": TOOL_NAME,
            "request_id": envelope.get("request_id"), "projection_sha256": projection,
            "complete": False, "evidence_class": "local_provider_read_observation"})
        market, condition, capture = (data.get(k) for k in ("market_id","market_condition_id","acquisition_utc_unix_ms"))
        _require(_matches(r"[A-Za-z0-9_-]{1,128}", market) and _matches(r"0x[a-f0-9]{64}", condition) and _ms(capture))
        books = data.get("books")
        _require(type(books) is list and len(books) == 2)
        points = []
        for label, book in zip(("YES","NO"),books):
            _require(type(book) is dict and book.get("outcome") == label and _ms(book.get("timestamp_unix_ms")))
            stamp = book["timestamp_unix_ms"]
            wire = {"market":condition, "asset_id":"1", "timestamp":str(stamp)}
            for side in ("bids","asks"):
                levels = book.get(side)
                _require(type(levels) is list and len(levels) <= 500
                         and all(type(x) is dict and set(x) == {"price","shares"} for x in levels))
                wire[side] = [{"price":x["price"],"size":x["shares"]} for x in levels]
            _require(book == validate_book(wire, condition=condition, token="1", outcome=label, as_of_ms=capture))
            payload = canonical({k:v for k,v in book.items() if k != "observed_age_ms"})
            points.append((market, condition, label, stamp, _hash(payload.encode()), payload))
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            record = (receipt, market, condition, capture, expected_build, projection)
            old = db.execute("SELECT * FROM book_receipts WHERE receipt=?", (receipt,)).fetchone()
            if old is not None:
                _require(old == record)
                return
            db.execute("INSERT INTO book_receipts VALUES (?,?,?,?,?,?)", record)
            for record in points:
                inserted = db.execute("INSERT INTO book_values VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING", record)
                if not inserted.rowcount:
                    _require(db.execute("""SELECT payload FROM book_values
                        WHERE (market,condition,outcome,observed,value_sha)=(?,?,?,?,?)""",
                        record[:5]).fetchone() == record[5:])
                db.execute("INSERT INTO book_lineage VALUES (?,?,?,?,?,?)", (receipt,*record[:5]))

    def read_range(self, *, venue, market_id, condition, outcome, start_ms, end_ms, limit=DEFAULT_LIMIT, local_after=None):
        _require(venue == "polymarket" and _matches(r"[A-Za-z0-9_-]{1,128}",market_id)
                 and _matches(r"0x[a-f0-9]{64}",condition) and outcome in ("YES","NO")
                 and _ms(start_ms) and _ms(end_ms) and start_ms < end_ms and type(limit) is int and 1 <= limit <= MAX_LIMIT)
        scope=(market_id,condition,outcome)
        bound=_hash(canonical([venue,*scope,start_ms,end_ms]).encode())
        suffix, tail = "", ()
        if local_after is not None:
            _require(type(local_after) is dict and set(local_after) == {"query","observed","value_sha256"}
                     and local_after["query"] == bound and _ms(local_after["observed"])
                     and start_ms <= local_after["observed"] < end_ms
                     and _matches(r"[a-f0-9]{64}",local_after["value_sha256"]))
            suffix, tail = " AND (observed,value_sha)>(?,?)", (local_after["observed"],local_after["value_sha256"])
        data=[]
        with closing(self._connect()) as db, db:
            db.execute("BEGIN")
            records=db.execute("""SELECT observed,value_sha,payload FROM book_values
                WHERE (market,condition,outcome)=(?,?,?) AND observed>=? AND observed<?"""+suffix+
                " ORDER BY observed,value_sha LIMIT ?", (*scope,start_ms,end_ms,*tail,limit+1)).fetchall()
            for at,digest,payload in records[:limit]:
                joins=""" FROM book_lineage l JOIN book_receipts b USING(receipt)
                    WHERE (l.market,l.condition,l.outcome,l.observed,l.value_sha)=(?,?,?,?,?)"""
                point=(*scope,at,digest)
                count=db.execute("SELECT count(*)"+joins,point).fetchone()[0]
                _require(count > 0 and _hash(payload.encode()) == digest)
                data.append({"book":json.loads(payload),"value_sha256":digest,"receipt_count":count,
                    "lineage_truncated":count>4,"lineage":[{"receipt_sha256":r,"capture_utc_unix_ms":c,"build_sha":b}
                    for r,c,b in db.execute("SELECT receipt,capture,build"+joins+" ORDER BY receipt LIMIT 4",point)]})
        cursor=None
        if len(records)>limit:
            at,digest,_=records[limit-1]
            cursor={"query":bound,"observed":at,"value_sha256":digest}
        return {"market_id":market_id,"venue":venue,"condition":condition,"outcome":outcome,"observations":data,
                "local_after":cursor,"provider_coverage_attested":False,"read_snapshot_attested":False}
