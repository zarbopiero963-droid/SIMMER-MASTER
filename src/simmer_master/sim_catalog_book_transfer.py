"""Offline owner-private transfer for the Polymarket book archive only.

The snapshot preserves receipt links and canonical book levels, not the
separate evidence directory or external proof files. A caller-supplied pin
protects transport integrity, not custody or provider authenticity.
"""
from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from time import monotonic

from .mcp.registry import canonical
from .sim_catalog_book_archive import (
    SimCatalogBookArchive, _SCHEMA, _hash, _matches, _ms, _require,
)
from .sim_catalog_history_transfer import (
    _MAX_BYTES, _digest_stream, _open_private, _path, _platform, _read_only, _sync_directory,
)
from .sim_catalog_polymarket_book import validate_book

_TABLES = (("book_receipts", ("receipt",)), ("book_values", (
    "market", "condition", "outcome", "observed", "value_sha")),
    ("book_lineage", ("receipt", "outcome")))
_HASH = r"[a-f0-9]{64}"
_CONDITION = r"0x[a-f0-9]{64}"
_MARKET = r"[A-Za-z0-9_-]{1,128}"


def _schema_exact(db):
    query = "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"
    with closing(sqlite3.connect(":memory:")) as clean:
        clean.executescript(_SCHEMA)
        _require(list(db.execute(query)) == list(clean.execute(query)))


def _verify(db):
    _schema_exact(db)
    _require(list(db.execute("PRAGMA quick_check")) == [("ok",)]
             and db.execute("PRAGMA foreign_key_check").fetchone() is None)
    # A missing receipt/outcome or value is never passed through as verified.
    _require(db.execute("""SELECT 1 FROM book_receipts b LEFT JOIN book_lineage l USING(receipt)
        GROUP BY b.receipt HAVING count(l.outcome)<>2 LIMIT 1""").fetchone() is None)
    _require(db.execute("""SELECT 1 FROM book_values v WHERE NOT EXISTS (
        SELECT 1 FROM book_lineage l WHERE
        (v.market,v.condition,v.outcome,v.observed,v.value_sha)=
        (l.market,l.condition,l.outcome,l.observed,l.value_sha)) LIMIT 1""").fetchone() is None)
    for receipt,market,condition,capture,build,projection in db.execute("SELECT * FROM book_receipts"):
        _require(_matches(_HASH,receipt) and _matches(_MARKET,market) and _matches(_CONDITION,condition)
                 and _ms(capture) and _matches(r"[a-f0-9]{40}",build) and _matches(_HASH,projection))
    # Validate canonical stored payloads once per value, then check every link's
    # outcome, exact scope and viewing age without regenerating remote data.
    for market,condition,outcome,stamp,digest,payload in db.execute("SELECT * FROM book_values"):
        _require(_matches(_MARKET,market) and _matches(_CONDITION,condition) and outcome in ("YES","NO")
                 and _ms(stamp) and _matches(_HASH,digest) and type(payload) is str and len(payload) <= 150_000
                 and _hash(payload.encode()) == digest)
        book = json.loads(payload)
        _require(type(book) is dict and payload == canonical(book))
        wire = {"market":condition, "asset_id":"1", "timestamp":str(stamp)}
        for side in ("bids","asks"):
            levels=book.get(side)
            _require(type(levels) is list and len(levels) <= 500
                     and all(type(x) is dict and set(x) == {"price","shares"} for x in levels))
            wire[side]=[{"price":x["price"],"size":x["shares"]} for x in levels]
        rebuilt = validate_book(wire, condition=condition, token="1", outcome=outcome, as_of_ms=stamp)
        rebuilt.pop("observed_age_ms")
        _require(book == rebuilt)
    _require(db.execute("""SELECT 1 FROM book_lineage l JOIN book_receipts b USING(receipt)
       WHERE l.market<>b.market OR l.condition<>b.condition OR b.capture-l.observed NOT BETWEEN 0 AND 15000
       LIMIT 1""").fetchone() is None)
    return {table:db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table,_ in _TABLES}


@contextmanager
def _scratch(directory):
    fd, name = tempfile.mkstemp(prefix=".book-transfer-", dir=directory)
    os.close(fd)
    path=Path(name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def _publish(temporary, final, digest_size):
    # Atomic no-overwrite on the same filesystem; no unlink of foreign data.
    os.link(temporary, final, follow_symlinks=False)
    temporary.unlink()
    _sync_directory(final.parent)
    with _open_private(final) as check:
        _require(_digest_stream(check) == digest_size)


def _summary(digest_size, counts):
    return {"sha256":digest_size[0],"bytes":digest_size[1],"verified":counts,
            "external_receipts_included":False,"provider_signature_verified":False}


def export_book_archive(store, destination):
    """Export one consistent SQLite backup without modifying the live archive."""
    _platform()
    _require(type(store) is SimCatalogBookArchive)
    final=_path(destination)
    if os.path.lexists(final):
        raise FileExistsError("Book export target already exists.")
    with _scratch(final.parent) as temp:
        began=monotonic()
        def progress(_status, _remaining, total):
            _require(monotonic()-began < 30 and total*page_size <= _MAX_BYTES)
        with closing(store._connect()) as original, closing(sqlite3.connect(temp)) as snapshot:
            page_size=original.execute("PRAGMA page_size").fetchone()[0]
            original.backup(snapshot,pages=128,progress=progress,sleep=.01)
            snapshot.execute("PRAGMA journal_mode=DELETE")
        with closing(_read_only(temp)) as verified:
            counts=_verify(verified)
        with _open_private(temp) as f:
            os.fsync(f.fileno())
            pin=_digest_stream(f)
        _publish(temp,final,pin)
    return _summary(pin,counts)


@contextmanager
def _copy_verified(archive, destination_directory, expected_sha256):
    _require(_matches(_HASH,expected_sha256))
    source=_path(archive)
    with _scratch(destination_directory) as temp:
        fd=os.open(temp,os.O_WRONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"wb") as target, _open_private(source) as incoming:
            pin=_digest_stream(incoming,target)
            _require(pin[0] == expected_sha256)
            target.flush()
            os.fsync(target.fileno())
        # Reject SQLite WAL format: a portable export must be self-contained.
        with _open_private(temp) as f:
            _require(f.read(20)[18:20] == b"\x01\x01")
        with closing(_read_only(temp)) as db:
            counts=_verify(db)
        yield temp,pin,counts


def import_book_archive(store, archive, *, expected_sha256):
    """Append a verified replica once; never overwrite existing records."""
    _platform()
    _require(type(store) is SimCatalogBookArchive and not store.read_only)
    with _copy_verified(archive,store.directory,expected_sha256) as (temp,pin,counts):
        with closing(_read_only(temp)) as copied, closing(store._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            _schema_exact(db)
            added={}
            for table, keys in _TABLES:
                cols=[r[1] for r in db.execute(f"PRAGMA table_info({table})")]
                indices=[cols.index(k) for k in keys]
                find=" AND ".join(f"{key}=?" for key in keys)
                count=0
                for item in copied.execute(f"SELECT * FROM {table}"):
                    exists=db.execute(f"SELECT * FROM {table} WHERE {find}",tuple(item[i] for i in indices)).fetchone()
                    if exists is None:
                        marks=",".join("?" for _ in item)
                        db.execute(f"INSERT INTO {table} VALUES ({marks})",item)
                        count+=1
                    else:
                        _require(exists==item)
                added[table]=count
    return {**_summary(pin,counts),"appended":added}


def restore_book_archive(archive, directory, *, expected_sha256):
    """Restore verified snapshot bytes into a fresh private directory, no clobber."""
    _platform()
    final=_path(Path(directory)/"sim-catalog-book.sqlite3")
    paths=[final,*[final.with_name(final.name+suffix) for suffix in ("-wal","-shm","-journal")]]
    if any(os.path.lexists(path) for path in paths):
        raise FileExistsError("Book restore target is occupied.")
    with _copy_verified(archive,final.parent,expected_sha256) as (temp,pin,counts):
        _publish(temp,final,pin)
    return _summary(pin,counts)
