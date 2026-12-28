"""Local SIM-only journal. This module has no dispatcher or network access."""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import stat
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

HEX = re.compile(r"[0-9a-f]{64}")
OP = re.compile(r"op_[0-9a-f]{32}")
RECORD = re.compile(r"(?:op_|review_)[0-9a-f]{32}")
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
SCOPE = re.compile(r"[A-Za-z0-9_-]{1,128}")
DB = "operations.sqlite3"
RESTORED_INSPECTION = 0x534D5235


class JournalDenied(ValueError):
    """Fixed-message policy error."""


def match(rule, value):
    if type(value) is not str or not rule.fullmatch(value):
        raise JournalDenied("Invalid journal identifier or digest")
    return value


def journal_scope(agent):
    return hashlib.sha256(("sim/local/v1:" + match(SCOPE, agent)).encode("ascii")).hexdigest()


def private_dir(directory):
    path = Path(directory).absolute()
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077:
        raise JournalDenied("Journal requires a private directory")
    return path


def side_file(path):
    """lstat of a SQLite side file, or None when it is absent.

    SQLite removes these files while other connections open the database. A file
    unlinked during the call is still described, with no links left: it is gone.
    """
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    return None if os.name != "nt" and stat.S_ISREG(info.st_mode) and info.st_nlink == 0 else info


def verify_files(root, name=DB):
    for suffix in ("", "-wal", "-shm", "-journal"):
        path = root / (name + suffix)
        if suffix:
            item = side_file(path)
        else:
            try:
                item = path.lstat()
            except FileNotFoundError:
                item = None
        if item is None:
            continue
        if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or item.st_mode & 0o177:
            raise JournalDenied("Unsafe journal file")


def inspection_only(conn):
    value = conn.execute("PRAGMA application_id").fetchone()
    if value not in {(0,), (RESTORED_INSPECTION,)}:
        raise JournalDenied("Unrecognized journal application identifier")
    return value == (RESTORED_INSPECTION,)


def _has_strategy_tables(conn):
    count, = conn.execute(
        "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN "
        "('sim_strategy_grants', 'sim_strategy_attempts')"
    ).fetchone()
    if count == 1:
        raise JournalDenied("Incomplete SIM strategy authorization state")
    return count == 2


def verify_state(conn):
    inspection_only(conn)
    if (conn.execute("PRAGMA user_version").fetchone()[0] != 1
            or conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
            or conn.execute("PRAGMA foreign_key_check").fetchone() is not None
            or conn.execute("""
              SELECT 1 FROM operations o LEFT JOIN operation_events e ON o.id=e.id
              GROUP BY o.id HAVING count(e.seq) != coalesce(max(e.seq), -1) + 1
                 OR count(e.seq)=0
            """).fetchone() is not None
            or conn.execute("""
              SELECT 1 FROM operation_events e JOIN operations o ON o.id=e.id
              WHERE (e.seq IN (0, 1) AND e.evidence_hash != o.intent_hash)
               OR (substr(o.id, 1, 7) = 'review_' AND e.seq != 0)
            """).fetchone() is not None):
        raise JournalDenied("Invalid journal state")
    for op, scope, request_hash, intent_hash in conn.execute(
            "SELECT id,scope,request_hash,intent_hash FROM operations"):
        match(RECORD, op)
        for value in (scope, request_hash, intent_hash):
            match(HEX, value)
    for (digest,) in conn.execute("SELECT evidence_hash FROM operation_events"):
        match(HEX, digest)
    if _has_strategy_tables(conn) and conn.execute("""
        SELECT 1 FROM sim_strategy_attempts a
          JOIN operations o ON a.operation=o.id
          JOIN sim_strategy_grants g ON a.grant_id=g.grant_id
          LEFT JOIN operation_events e ON a.operation=e.id AND e.seq=1
         WHERE o.scope!=g.scope OR substr(o.id, 1, 3)!='op_'
            OR (e.id IS NULL)!=(a.claimed_at IS NULL)
            OR a.claimed_at<g.starts_at OR a.claimed_at>=g.expires_at
         LIMIT 1
    """).fetchone() is not None:
        raise JournalDenied("Invalid SIM strategy claim history")


class Journal:
    def __init__(self, directory, scope, *, create=False):
        self.root = private_dir(directory)
        self.scope = journal_scope(scope)
        self.path = self.root / DB
        verify_files(self.root)
        if create:
            self.path.touch(mode=0o600, exist_ok=False)
            with self.connect() as conn:
                conn.executescript(files("simmer_master.storage").joinpath("migrations/v1.sql").read_text())
                conn.execute("PRAGMA journal_mode=WAL")
        with self.connect(write=False) as conn:
            verify_state(conn)

    @contextmanager
    def connect(self, *, write=True):
        verify_files(self.root)
        conn = sqlite3.connect(self.path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                               uri=True, timeout=5)
        try:
            conn.execute("PRAGMA trusted_schema=OFF")
            conn.execute("PRAGMA foreign_keys=ON")
            if write:
                if inspection_only(conn):
                    raise JournalDenied("Restored journals are for inspection only")
                conn.execute("PRAGMA synchronous=FULL")
            with conn:
                yield conn
        finally:
            conn.close()

    def prepare(self, request_key, intent_hash, *, venue):
        if venue != "sim":
            raise JournalDenied("Non-SIM operation denied")
        return self._prepare(request_key, intent_hash, prefix="op_")

    def prepare_review(self, request_key, intent_hash):
        """Persist a local review that can never be claimed for dispatch."""
        return self._prepare(request_key, intent_hash, prefix="review_")

    def _prepare(self, request_key, intent_hash, *, prefix):
        key = hashlib.sha256(match(KEY, request_key).encode("ascii")).hexdigest()
        match(HEX, intent_hash)
        with self.connect(write=False) as read:
            if inspection_only(read):
                row = read.execute("SELECT id,intent_hash FROM operations WHERE scope=? AND request_hash=?",
                                   (self.scope, key)).fetchone()
                if not row or row[1] != intent_hash or not row[0].startswith(prefix):
                    raise JournalDenied("Restored journals cannot prepare operations")
                self._events(read, row[0])
                return row[0]
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT id,intent_hash FROM operations WHERE scope=? AND request_hash=?",
                               (self.scope, key)).fetchone()
            if row:
                if row[1] != intent_hash or not row[0].startswith(prefix):
                    raise JournalDenied("Idempotency conflict")
                if self._strategy_bound(conn, row[0]):
                    raise JournalDenied("Idempotency conflict")
                return row[0]
            op = prefix + uuid4().hex
            conn.execute("INSERT INTO operations VALUES(?,?,?,?)", (op, self.scope, key, intent_hash))
            conn.execute("INSERT INTO operation_events VALUES(?,0,'PREPARED',?)", (op, intent_hash))
            return op

    def _events(self, conn, op):
        rows = conn.execute("""
            SELECT e.seq,e.state,e.evidence_hash,o.intent_hash
            FROM operations o JOIN operation_events e ON o.id=e.id
            WHERE o.id=? AND o.scope=? ORDER BY e.seq""", (op, self.scope)).fetchall()
        if rows and ([r[0] for r in rows] != list(range(len(rows))) or
                     tuple(r[1] for r in rows) not in {
                         ("PREPARED",), ("PREPARED", "AMBIGUOUS"),
                         ("PREPARED", "AMBIGUOUS", "CONFIRMED"),
                         ("PREPARED", "AMBIGUOUS", "REJECTED"),
                     } or any(r[2] != r[3] for r in rows[:2])):
            raise JournalDenied("Invalid journal state")
        if op.startswith("review_") and len(rows) > 1:
            raise JournalDenied("Review record cannot contain a dispatch checkpoint")
        for row in rows:
            match(HEX, row[2])
        return rows

    def _append(self, op, seq, state, digest):
        match(OP, op)
        match(HEX, digest)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = self._events(conn, op)
            if seq > len(rows) or not rows:
                raise JournalDenied("Missing previous operation checkpoint")
            if seq == 1 and rows[0][3] != digest:
                raise JournalDenied("Attempt digest must match the prepared operation")
            if seq == len(rows):
                if seq == 1 and self._strategy_bound(conn, op):
                    raise JournalDenied("Retired strategy operation cannot be claimed")
                conn.execute("INSERT INTO operation_events VALUES(?,?,?,?)", (op, seq, state, digest))
            elif tuple(rows[seq][:3]) != (seq, state, digest):
                raise JournalDenied("Checkpoint evidence conflict")

    def mark_ambiguous(self, op, attempt_hash):
        """Persist before a potentially ambiguous action. This is not a dispatch permit."""
        self._append(op, 1, "AMBIGUOUS", attempt_hash)

    def claim_sim_attempt(self, op, attempt_hash):
        """Atomically consume the single attempt before any transport call."""
        match(OP, op)
        match(HEX, attempt_hash)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = self._events(conn, op)
            if not rows:
                raise JournalDenied("Operation is outside the configured journal")
            if rows[0][3] != attempt_hash:
                raise JournalDenied("Attempt digest must match the prepared operation")
            if len(rows) != 1:
                return False
            if self._strategy_bound(conn, op):
                raise JournalDenied("Retired strategy operation cannot be claimed")
            conn.execute("INSERT INTO operation_events VALUES(?,1,'AMBIGUOUS',?)",
                         (op, attempt_hash))
        return True

    @staticmethod
    def _strategy_bound(conn, op):
        """An operation of the removed SIM strategy grants: readable, never usable again."""
        return _has_strategy_tables(conn) and conn.execute(
            "SELECT 1 FROM sim_strategy_attempts WHERE operation=?", (op,)).fetchone() is not None

    def reconcile(self, op, *, verdict, observation_hash):
        """Commit a caller-verified read observation, never replay the action."""
        if verdict not in ("CONFIRMED", "REJECTED"):
            raise JournalDenied("A conclusive read observation is required")
        self._append(op, 2, verdict, observation_hash)

    def operation_status(self, operation_id):
        match(RECORD, operation_id)
        with self.connect(write=False) as conn:
            events = self._events(conn, operation_id)
        state, seq = "NOT_FOUND", None
        if events:
            seq, state = events[-1][:2]
        return {
            "status": state,
            "checkpoint": seq,
            "resolution": {"NOT_FOUND": "NONE", "PREPARED": "NO_DISPATCH",
                           "AMBIGUOUS": "RECONCILE_READ_ONLY_NO_RETRY",
                           "CONFIRMED": "RETURN_RECORDED_RESULT",
                           "REJECTED": "RETURN_RECORDED_RESULT"}[state],
        }
