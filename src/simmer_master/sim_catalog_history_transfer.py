"""Private, SQLite-consistent export and transactional replica merge.

A SHA-256 pin is an integrity check, not an upstream provider signature.
This POSIX implementation uses the history store's existing owner-only checks.
"""
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from time import monotonic

from .sim_catalog_history_store import (
    CATALOGUE_OBSERVED, SimCatalogHistoryStore, _HASH, _MAX_POINTS, _SCHEMA,
    _hash, _namespace, _point, _private, _require, _utc,
)

_MAX_BYTES = 256 * 1024 * 1024
_TABLES = ("sim_catalog_history_batches", "sim_catalog_history_points",
           "sim_catalog_history_receipt_points")


def _platform():
    _require(os.name == "posix" and hasattr(os, "O_NOFOLLOW") and hasattr(os, "geteuid"),
             "History transfer requires POSIX owner-only path checks.")


def _path(value):
    path = Path(value).absolute()
    _private(path.parent.lstat(), directory=True)
    return path.parent.resolve(strict=True) / path.name


def _digest_stream(source, target=None):
    digest, size = sha256(), 0
    while chunk := source.read(1024 * 1024):
        size += len(chunk)
        _require(size <= _MAX_BYTES, "History transfer exceeded its file bound.")
        digest.update(chunk)
        if target is not None:
            target.write(chunk)
    return digest.hexdigest(), size


def _open_private(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        _private(os.fstat(fd))
        return os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise


def _read_only(path):
    db = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _schema_exact(db):
    def manifest(conn):
        return list(conn.execute("SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"))
    with closing(sqlite3.connect(":memory:")) as reference:
        reference.executescript(_SCHEMA)
        _require(manifest(db) == manifest(reference), "Unexpected history transfer schema.")


def _verify(db):
    _schema_exact(db)
    _require(list(db.execute("PRAGMA quick_check")) == [("ok",)], "Corrupt history transfer.")
    _require(db.execute("PRAGMA foreign_key_check").fetchone() is None, "Invalid receipt lineage.")
    totals = [0, 0, 0]
    for batch in db.execute("SELECT * FROM sim_catalog_history_batches"):
        dataset, origin, market, interval, receipt, digest, capture = batch
        scope = _namespace(dataset, origin, market, None if dataset == CATALOGUE_OBSERVED else interval)
        _require(tuple(batch[:4]) == scope and type(receipt) is str and _HASH.fullmatch(receipt)
                 and _utc(capture) == capture, "Invalid receipt scope or capture.")
        normalized = []
        links = db.execute("""SELECT l.seq,l.axis,l.value_sha256,l.raw_timestamp,p.payload
            FROM sim_catalog_history_receipt_points l JOIN sim_catalog_history_points p
            USING (dataset,origin,market,sample_minutes,axis,value_sha256)
            WHERE (l.dataset,l.origin,l.market,l.sample_minutes,l.receipt)=(?,?,?,?,?) ORDER BY l.seq""",
                           batch[:5])
        for seq, axis, value_sha, raw, payload in links:
            _require(seq == len(normalized) and seq < _MAX_POINTS, "Invalid receipt ordinal.")
            fields = json.loads(payload)
            _require(type(fields) is dict and "timestamp" not in fields)
            item = _point(dataset, {"timestamp": raw, **fields}, capture)
            _require(item == (axis, value_sha, payload, raw) and (not normalized or normalized[-1][0] < axis),
                     "Invalid point integrity or chronology.")
            normalized.append(item)
        _require(dataset != CATALOGUE_OBSERVED or len(normalized) <= 1)
        _require(_hash([capture,normalized]) == digest, "Conflicting receipt content SHA-256.")
        totals[0] += 1
        totals[2] += len(normalized)
    _require(db.execute("SELECT count(*) FROM sim_catalog_history_receipt_points").fetchone()[0] == totals[2])
    _require(db.execute("""SELECT 1 FROM sim_catalog_history_points p
        WHERE NOT EXISTS (SELECT 1 FROM sim_catalog_history_receipt_points l
        WHERE (p.dataset,p.origin,p.market,p.sample_minutes,p.axis,p.value_sha256)=
              (l.dataset,l.origin,l.market,l.sample_minutes,l.axis,l.value_sha256)) LIMIT 1""").fetchone() is None,
             "History transfer has an orphan point.")
    totals[1] = db.execute("SELECT count(*) FROM sim_catalog_history_points").fetchone()[0]
    return dict(zip(("receipts","points","lineage_links"),totals))


def export_history(store, destination):
    """Export a SQLite backup once. Return byte SHA-256 pin; never overwrite."""
    _platform()
    _require(type(store) is SimCatalogHistoryStore)
    target = _path(destination)
    if os.path.lexists(target):
        raise FileExistsError("History export target is already occupied.")
    fd, scratch = tempfile.mkstemp(prefix=".history-export-", dir=target.parent)
    os.close(fd)
    temporary = Path(scratch)
    started = monotonic()
    def progress(_status, _remaining, total):
        _require(monotonic()-started < 30 and total*page_size <= _MAX_BYTES, "History backup exceeded its bound.")
    try:
        with closing(store._connect()) as original, closing(sqlite3.connect(temporary)) as snapshot:
            page_size = original.execute("PRAGMA page_size").fetchone()[0]
            original.backup(snapshot, pages=128, progress=progress, sleep=0.01)
            snapshot.execute("PRAGMA journal_mode=DELETE")
        with closing(_read_only(temporary)) as snapshot:
            counts = _verify(snapshot)
        with _open_private(temporary) as f:
            os.fsync(f.fileno())
            digest, size = _digest_stream(f)
        # Atomic no-clobber publication in the private directory; temporary and
        # final share the same inode only until the temporary link is removed.
        os.link(temporary,target,follow_symlinks=False)
        temporary.unlink()
        _sync_directory(target.parent)
        with _open_private(target) as f:
            _require(_digest_stream(f) == (digest,size), "Export readback SHA-256 mismatch.")
        return {"sha256":digest,"bytes":size,**counts,"provider_signature_verified":False}
    finally:
        temporary.unlink(missing_ok=True)


def import_history(store, archive, *, expected_sha256):
    """Verify a sealed private copy, then append all new records in one transaction."""
    _platform()
    _require(type(store) is SimCatalogHistoryStore and type(expected_sha256) is str
             and _HASH.fullmatch(expected_sha256), "An exact archive SHA-256 pin is required.")
    source = _path(archive)
    with tempfile.TemporaryDirectory(prefix=".history-import-", dir=store.directory) as work:
        temporary = Path(work)/"snapshot.sqlite3"
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,"wb") as target, _open_private(source) as original:
            digest, size = _digest_stream(original,target)
            _require(digest == expected_sha256,"History transfer SHA-256 mismatch.")
        with closing(_read_only(temporary)) as snapshot:
            counts = _verify(snapshot)
            with closing(store._connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                _schema_exact(db)
                appended = {}
                for table, keys, label in zip(_TABLES,(5,6,6),("receipts","points","lineage_links")):
                    positions = tuple(row[1] for row in db.execute(f"PRAGMA table_info({table})"))
                    find = " AND ".join(f"{key}=?" for key in positions[:keys])
                    for record in snapshot.execute(f"SELECT * FROM {table}"):
                        previous = db.execute(f"SELECT * FROM {table} WHERE {find}",record[:keys]).fetchone()
                        if previous is not None:
                            _require(previous == record,"Existing history record conflicts with transfer.")
                            continue
                        slots = ",".join("?" for _ in record)
                        db.execute(f"INSERT INTO {table} VALUES ({slots})",record)
                        appended[label] = appended.get(label,0)+1
        return {"sha256":digest,"bytes":size,"verified":counts,
                "appended":{k:appended.get(k,0) for k in counts},"provider_signature_verified":False}


def main():
    """Local operator tool. No MCP mutation surface or network access."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store-dir", type=Path, required=True)
    ops = parser.add_subparsers(dest="op", required=True)
    export = ops.add_parser("export")
    export.add_argument("--archive", type=Path, required=True)
    ingest = ops.add_parser("import")
    ingest.add_argument("--archive", type=Path, required=True)
    ingest.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        _platform()
        store = SimCatalogHistoryStore(args.store_dir)
        result = (export_history(store, args.archive) if args.op == "export"
                  else import_history(store, args.archive, expected_sha256=args.sha256))
    except (ValueError, sqlite3.Error, OSError):
        parser.exit(2, "Private history transfer failed; recheck archive integrity and path permissions.\n")
    print(json.dumps({"operation": args.op, **result}, sort_keys=True))


if __name__ == "__main__":
    main()
