"""Owner-only, append-only LOCAL catalogue observation and external-price archive.

A provider receipt reference is a locator, not a signature verified by this module.
A local range returns only archived observations; it cannot establish provider
coverage, liquidity, executable quotes, removal, or a provider cursor.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat

from .storage.journal import side_file

CATALOGUE_OBSERVED = "catalogue_observed_sim"
PRICE_OFFSET = "external_price_history_offset_attested"
PRICE_CIVIL = "external_price_history_offset_unattested"
BASES = {CATALOGUE_OBSERVED: "local_observation_utc", PRICE_OFFSET: "offset_attested",
         PRICE_CIVIL: "provider_offset_not_attested"}
ORIGINS = {"provider_receipt", "fixture"}
_MAX_POINTS = 2200
_MAX_READ = 200
_LINEAGE_PREVIEW = 4
_NAME = "sim-catalog-history.sqlite3"
_OWNER_MODE = (0o600, 0o700)
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")
_HASH = re.compile(r"[0-9a-f]{64}\Z")
_OFFSET = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})"
                     r"(?:\.([0-9]{1,9}))?(Z|[+-][0-9]{2}:[0-9]{2})\Z")
_CIVIL = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\Z")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS sim_catalog_history_batches (
  dataset TEXT NOT NULL, origin TEXT NOT NULL, market TEXT NOT NULL, sample_minutes INTEGER NOT NULL,
  receipt TEXT NOT NULL, content_sha256 TEXT NOT NULL, captured_at TEXT NOT NULL,
  PRIMARY KEY (dataset, origin, market, sample_minutes, receipt)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sim_catalog_history_points (
  dataset TEXT NOT NULL, origin TEXT NOT NULL, market TEXT NOT NULL, sample_minutes INTEGER NOT NULL,
  axis TEXT NOT NULL, value_sha256 TEXT NOT NULL, payload TEXT NOT NULL,
  PRIMARY KEY (dataset, origin, market, sample_minutes, axis, value_sha256)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS sim_catalog_history_receipt_points (
  dataset TEXT NOT NULL, origin TEXT NOT NULL, market TEXT NOT NULL, sample_minutes INTEGER NOT NULL,
  receipt TEXT NOT NULL, seq INTEGER NOT NULL, axis TEXT NOT NULL, value_sha256 TEXT NOT NULL,
  raw_timestamp TEXT NOT NULL,
  PRIMARY KEY (dataset, origin, market, sample_minutes, receipt, seq),
  FOREIGN KEY (dataset, origin, market, sample_minutes, receipt)
    REFERENCES sim_catalog_history_batches (dataset, origin, market, sample_minutes, receipt),
  FOREIGN KEY (dataset, origin, market, sample_minutes, axis, value_sha256)
    REFERENCES sim_catalog_history_points (dataset, origin, market, sample_minutes, axis, value_sha256)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS sim_catalog_history_point_links
  ON sim_catalog_history_receipt_points (dataset, origin, market, sample_minutes, axis, value_sha256, receipt, seq);
"""


def _require(ok, msg="Invalid local catalogue history value."):
    if not ok:
        raise ValueError(msg)


def _json(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def _hash(obj):
    return sha256(_json(obj).encode("ascii")).hexdigest()


def _utc(value):
    match = _OFFSET.fullmatch(value) if type(value) is str else None
    _require(match is not None, "A timestamp with an explicit UTC offset is required.")
    base, fraction, zone = match.groups()
    _require(zone != "-00:00", "Unknown offset cannot be compared as UTC.")
    if zone != "Z":
        _require(int(zone[1:3]) < 24 and int(zone[4:]) < 60)
    instant = datetime.fromisoformat(base + ("+00:00" if zone == "Z" else zone)).astimezone(timezone.utc)
    return instant.replace(tzinfo=None).isoformat(timespec="seconds") + "." + (fraction or "").ljust(9, "0") + "Z"


def _axis(dataset, value):
    if dataset != PRICE_CIVIL:
        return _utc(value)
    _require(type(value) is str and _CIVIL.fullmatch(value) is not None,
             "Offset-unattested history requires literal provider civil-clock labels.")
    datetime.fromisoformat(value)  # Calendar validity, no timezone assignment or conversion.
    return value


def _namespace(dataset, origin, market_id, interval_minutes):
    _require(type(dataset) is str and dataset in BASES and type(origin) is str and origin in ORIGINS)
    _require(type(market_id) is str and _ID.fullmatch(market_id))
    if dataset == CATALOGUE_OBSERVED:
        _require(interval_minutes is None, "Catalogue capture has no sampling interval.")
        return (dataset, origin, market_id, 0)
    _require(type(interval_minutes) is int and 5 <= interval_minutes <= 1440)
    return (dataset, origin, market_id, interval_minutes)


def _number(value, low=None, high=None):
    if value is None:
        return
    _require(type(value) in (int, float))
    try:
        _require(math.isfinite(value))
    except OverflowError:
        raise ValueError("Invalid local catalogue history value.") from None
    _require((low is None or value >= low) and (high is None or value <= high))


def _point(dataset, row, captured):
    _require(type(row) is dict and "timestamp" in row)
    keys = row.keys() - {"timestamp"}
    axis = _axis(dataset, row["timestamp"])
    if dataset == CATALOGUE_OBSERVED:
        _require(axis == captured, "Catalogue observations use their local capture time.")
        _require(keys <= {"external_price_yes", "volume_24h", "seconds_to_resolution"})
        for key in keys:
            low, high = (0, 1) if key == "external_price_yes" else (0, None) if key == "volume_24h" else (None, None)
            _number(row[key], low, high)
    else:
        _require(keys == {"price_yes", "price_no"})
        _number(row["price_yes"], 0, 1)
        _number(row["price_no"], 0, 1)
    # Mathematically identical integer/finite integral float observations use
    # one value identity. Missing and null remain distinct. Raw time stays in
    # the receipt link even if two explicit offsets represent the same instant.
    canonical = {key: int(row[key]) if type(row[key]) is float and row[key].is_integer()
                 else row[key] for key in keys}
    return axis, _hash(canonical), _json(canonical), row["timestamp"]


def _private(st, *, directory=False):
    mode = _OWNER_MODE[1 if directory else 0]
    _require(st.st_uid == os.geteuid() and stat.S_IMODE(st.st_mode) == mode
             and (stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1),
             "Local catalogue history requires private owner paths.")


class SimCatalogHistoryStore:
    """No scheduler, provider I/O, implicit timestamp interpretation, or deletes."""
    def __init__(self, directory: Path):
        requested = Path(directory).absolute()
        _private(requested.lstat(), directory=True)
        self.directory = requested.resolve(strict=True)
        self.path = self.directory / _NAME
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            _private(os.fstat(fd))
        finally:
            os.close(fd)
        db = self._connect()
        try:
            legacy = db.execute("SELECT 1 FROM sqlite_master WHERE name='sim_catalog_history_rows'").fetchone()
            _require(legacy is None, "Legacy local archive requires an explicit reviewed migration.")
            db.executescript(_SCHEMA)
        finally:
            db.close()

    def _connect(self):
        _private(self.directory.lstat(), directory=True)
        _private(self.path.lstat())
        for suffix in ("-journal", "-wal", "-shm"):
            path = self.path.with_name(self.path.name + suffix)
            info = side_file(path)
            if info is not None:
                _private(info)
        db = sqlite3.connect(self.path.as_uri() + "?mode=rw", uri=True, timeout=5)
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        return db

    def append(self, *, dataset, origin, market_id, interval_minutes, captured_at,
               receipt_sha256, points):
        scope = _namespace(dataset, origin, market_id, interval_minutes)
        capture = _utc(captured_at)
        _require(type(receipt_sha256) is str and _HASH.fullmatch(receipt_sha256))
        _require(type(points) is list and len(points) <= _MAX_POINTS)
        if dataset == CATALOGUE_OBSERVED:
            _require(len(points) <= 1, "One local observation per market/capture/receipt.")
        normalized = [_point(dataset, v, capture) for v in points]
        _require(all(a[0] < b[0] for a, b in zip(normalized, normalized[1:])),
                 "Points inside an individual receipt must be strictly ordered.")
        key = (*scope, receipt_sha256)
        checksum = _hash([capture, normalized])
        db = self._connect()
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                row = db.execute("""SELECT content_sha256 FROM sim_catalog_history_batches
                    WHERE (dataset,origin,market,sample_minutes,receipt)=(?,?,?,?,?)""", key).fetchone()
                if row is not None:
                    _require(row[0] == checksum, "Conflicting content for an existing receipt.")
                    return {"inserted": 0, "duplicate_receipt": True, "lineage_links_added": 0}
                db.execute("INSERT INTO sim_catalog_history_batches VALUES (?,?,?,?,?,?,?)",
                           (*key, checksum, capture))
                inserted = 0
                for i, (axis, value_hash, payload, wire_time) in enumerate(normalized):
                    point_key = (*scope, axis, value_hash)
                    write = db.execute("""INSERT INTO sim_catalog_history_points VALUES (?,?,?,?,?,?,?)
                        ON CONFLICT (dataset,origin,market,sample_minutes,axis,value_sha256) DO NOTHING""",
                                       (*point_key, payload))
                    if write.rowcount == 0:
                        existing, = db.execute("""SELECT payload FROM sim_catalog_history_points
                            WHERE (dataset,origin,market,sample_minutes,axis,value_sha256)=(?,?,?,?,?,?)""",
                                               point_key).fetchone()
                        _require(existing == payload, "Conflicting canonical value identity.")
                    inserted += write.rowcount
                    db.execute("INSERT INTO sim_catalog_history_receipt_points VALUES (?,?,?,?,?,?,?,?,?)",
                               (*key, i, axis, value_hash, wire_time))
            return {"inserted": inserted, "duplicate_receipt": False, "lineage_links_added": len(normalized)}
        finally:
            db.close()

    def read_range(self, *, dataset, origin, market_id, interval_minutes, start, end,
                   limit=100, local_after=None):
        scope = _namespace(dataset, origin, market_id, interval_minutes)
        low, high = _axis(dataset, start), _axis(dataset, end)
        _require(low < high and type(limit) is int and 1 <= limit <= _MAX_READ)
        query = _hash([*scope, low, high])
        tail = ()
        sql_tail = ""
        if local_after is not None:
            _require(type(local_after) is dict and set(local_after) == {"query", "axis", "value_sha256"}
                     and local_after["query"] == query)
            axis, value_hash = _axis(dataset, local_after["axis"]), local_after["value_sha256"]
            _require(low <= axis < high and type(value_hash) is str and _HASH.fullmatch(value_hash))
            sql_tail = "AND (axis,value_sha256) > (?,?)"
            tail = (axis,value_hash)
        db = self._connect()
        try:
            # One local read transaction makes lineage counts and previews
            # consistent with this range call, but not across cursor requests.
            with db:
                db.execute("BEGIN")
                records = db.execute("""SELECT axis,value_sha256,payload FROM sim_catalog_history_points
                    WHERE (dataset,origin,market,sample_minutes) = (?,?,?,?)
                          AND axis >= ? AND axis < ? """ + sql_tail +
                    " ORDER BY axis,value_sha256 LIMIT ?", (*scope,low,high,*tail,limit + 1)).fetchall()
                observed = []
                for axis,value_hash,payload in records[:limit]:
                    point = (*scope,axis,value_hash)
                    count, = db.execute("""SELECT count(*) FROM sim_catalog_history_receipt_points
                        WHERE (dataset,origin,market,sample_minutes,axis,value_sha256)=(?,?,?,?,?,?)""",
                                        point).fetchone()
                    lineage = self._lineage(db, point, limit=_LINEAGE_PREVIEW)
                    _require(count > 0 and bool(lineage), "History point is missing receipt lineage.")
                    first = lineage[0]
                    observed.append({"axis":axis, "value_sha256":value_hash, "receipt_count":count,
                                     "lineage":lineage, "lineage_truncated":count > len(lineage),
                                     "receipt_sha256":first["receipt_sha256"],
                                     "stored_capture_utc":first["stored_capture_utc"],
                                     "point":{"timestamp":first["raw_timestamp"], **json.loads(payload)}})
        finally:
            db.close()
        next_local = None
        if len(records) > limit:
            axis,value_hash,_ = records[limit - 1]
            next_local = {"query":query,"axis":axis,"value_sha256":value_hash}
        return {
            "dataset":dataset,"origin":origin,"market_id":market_id,"interval_minutes":interval_minutes,
            "timestamp_basis":BASES[dataset],"scope_venue":"sim" if dataset == CATALOGUE_OBSERVED else None,
            "start":low,"end":high,"local_after":next_local,"provider_coverage_attested":False,
            "read_snapshot_attested":False,"observations":observed,
        }

    @staticmethod
    def _lineage(db, point, *, limit, after=None):
        more, params = ("",(*point,limit)) if after is None else ("AND l.receipt > ?",(*point,after,limit))
        rows = db.execute("""SELECT l.receipt,b.captured_at,l.raw_timestamp,l.seq
            FROM sim_catalog_history_receipt_points l JOIN sim_catalog_history_batches b
            USING (dataset,origin,market,sample_minutes,receipt)
            WHERE (l.dataset,l.origin,l.market,l.sample_minutes,l.axis,l.value_sha256)=(?,?,?,?,?,?)
            """ + more + " ORDER BY l.receipt LIMIT ?", params)
        return [{"receipt_sha256":receipt,"stored_capture_utc":captured,"raw_timestamp":stamp,"ordinal":seq}
                for receipt,captured,stamp,seq in rows]

    def read_lineage(self, *, dataset, origin, market_id, interval_minutes, axis, value_sha256,
                     limit=100, after_receipt=None):
        scope = _namespace(dataset, origin, market_id, interval_minutes)
        axis = _axis(dataset, axis)
        _require(type(value_sha256) is str and _HASH.fullmatch(value_sha256)
                 and type(limit) is int and 1 <= limit <= _MAX_READ
                 and (after_receipt is None or type(after_receipt) is str and _HASH.fullmatch(after_receipt)))
        db = self._connect()
        try:
            found = self._lineage(db, (*scope,axis,value_sha256), limit=limit + 1, after=after_receipt)
        finally:
            db.close()
        return {"timestamp_basis":BASES[dataset],"axis":axis,"value_sha256":value_sha256,
                "lineage":found[:limit],"local_after_receipt":found[limit - 1]["receipt_sha256"]
                if len(found)>limit else None,"read_snapshot_attested":False}
