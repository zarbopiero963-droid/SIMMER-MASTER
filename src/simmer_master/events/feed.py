"""Bounded local event journal; durable order, cursors and idempotent append."""
from contextlib import closing, contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from ..projections import fields, page, typed
from ..provider_http import ProviderError


class EventRejected(ValueError):
    """Fixed diagnostic only; never includes received untrusted content."""


_TOKEN = re.compile(r"[A-Za-z0-9_-]{1,96}")
_CURSOR = re.compile(r"v2[.]([a-f0-9]{32})[.](0|[1-9][0-9]{0,5})[.]([a-f0-9]{64})")
KINDS = frozenset({"price.movement","market.resolved","trade.executed","price.alert"})
SOURCES = frozenset({"local_fixture", "project"})


def token(value):
    if type(value) is not str or not _TOKEN.fullmatch(value):
        raise EventRejected("Invalid event identifier")
    return value


class EventFeed:
    """One trusted DB per feed. No raw payload storage or provider polling."""
    def __init__(self, path: Path, *, capacity=100_000):
        if type(capacity) is not int or not 1 <= capacity <= 100_000:
            raise EventRejected("Invalid journal capacity")
        self.path = Path(path).resolve()
        with self._db(write=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS metadata (id INTEGER PRIMARY KEY CHECK(id=1), stream TEXT NOT NULL, cap INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, source TEXT NOT NULL, event_ref TEXT NOT NULL, kind TEXT NOT NULL, digest TEXT NOT NULL, UNIQUE(source,event_ref))")
            db.execute("INSERT OR IGNORE INTO metadata VALUES(1,?,?)",(uuid4().hex,capacity))
            self.stream, cap = db.execute("SELECT stream,cap FROM metadata").fetchone()
            if capacity != cap:
                raise EventRejected("Journal capacity mismatch")
        self.capacity = capacity

    @contextmanager
    def _db(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            if write:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA synchronous=FULL")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db

    def append(self, *, source, event_ref, kind, digest):
        token(event_ref)
        if (type(source) is not str or source not in SOURCES or type(kind) is not str or kind not in KINDS
                or type(digest) is not str or not re.fullmatch(r"[a-f0-9]{64}", digest)):
            raise EventRejected("Invalid provenance or event digest")
        with self._db(write=True) as db:
            old = db.execute("SELECT seq,kind,digest FROM events WHERE source=? AND event_ref=?",
                             (source,event_ref)).fetchone()
            if old:
                if old[1:] != (kind,digest):
                    raise EventRejected("Conflicting event replay")
                return old[0], False
            seq = db.execute("SELECT coalesce(max(seq),0)+1 FROM events").fetchone()[0]
            if seq > self.capacity:
                raise EventRejected("Journal capacity reached; ingestion paused")
            db.execute("INSERT INTO events VALUES(?,?,?,?,?)",(seq,source,event_ref,kind,digest))
            return seq, True

    def _anchor(self, db, offset):
        prior = None
        if offset:
            prior = db.execute("SELECT source,event_ref,kind,digest FROM events WHERE seq=?", (offset,)).fetchone()
            if prior is None:
                raise ProviderError("UPSTREAM_UNAVAILABLE", "Checkpoint event missing")
        encoded = json.dumps([self.stream, offset, prior], separators=(",", ":"), ensure_ascii=True)
        return sha256(encoded.encode("ascii")).hexdigest()

    def replay(self, cursor=None, limit=50):
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ProviderError("VALIDATION_ERROR", "Event page limit out of range")
        q = _CURSOR.fullmatch(cursor) if type(cursor) is str else None
        if cursor is not None and (q is None or q[1] != self.stream):
            raise ProviderError("VALIDATION_ERROR","Cursor does not belong to this feed or version")
        offset = int(q[2]) if q else 0
        with self._db() as db:
            count, start, end = db.execute(
                "SELECT count(*),coalesce(min(seq),0),coalesce(max(seq),0) FROM events").fetchone()
            if count != end or start != (1 if end else 0):
                raise ProviderError("UPSTREAM_UNAVAILABLE","Journal discontinuity; restore a verified snapshot")
            if offset > end:
                raise ProviderError("VALIDATION_ERROR","Cursor beyond the journal head")
            if q is not None and q[3] != self._anchor(db, offset):
                raise ProviderError("UPSTREAM_UNAVAILABLE","Checkpoint changed; verify the restored journal")
            rows = db.execute("SELECT seq,kind,source,digest FROM events WHERE seq>? ORDER BY seq LIMIT ?",
                              (offset,limit)).fetchall()
            last = rows[-1][0] if rows else offset
            checkpoint = f"v2.{self.stream}.{last}.{self._anchor(db, last)}"
        records = [dict(record_id=str(seq),fields=fields(
            sequence=("integer",seq,None), event=("string",kind,None),
            source=("string",source,None), payload_sha256=("string",digest,None)))
            for seq,kind,source,digest in rows]
        return typed("local-events.derived-v1",records,page(limit,mode="opaque_cursor",total=end,
                     cursor=checkpoint,more=last<end))
