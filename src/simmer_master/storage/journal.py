"""Local SIM-only journal. This module has no dispatcher or network access."""
from __future__ import annotations

import hashlib
import re
import sqlite3
import stat
from contextlib import contextmanager
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

HEX = re.compile(r"[0-9a-f]{64}")
OP = re.compile(r"op_[0-9a-f]{32}")
KEY = re.compile(r"[A-Za-z0-9_-]{16,128}")
SCOPE = re.compile(r"[A-Za-z0-9_-]{1,128}")
DB = "operations.sqlite3"


class JournalDenied(ValueError):
    """Fixed-message policy error."""


def match(rule, value):
    if type(value) is not str or not rule.fullmatch(value):
        raise JournalDenied("Invalid journal identifier or digest")
    return value


def private_dir(directory):
    path = Path(directory).absolute()
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077:
        raise JournalDenied("Journal requires a private directory")
    return path


def verify_files(root, name=DB):
    for suffix in ("", "-wal", "-shm", "-journal"):
        try:
            item = (root / (name + suffix)).lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(item.st_mode) or item.st_nlink != 1 or item.st_mode & 0o177:
            raise JournalDenied("Unsafe journal file")


def verify_state(conn):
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
              WHERE e.seq=0 AND e.evidence_hash != o.intent_hash
            """).fetchone() is not None):
        raise JournalDenied("Invalid journal state")
    for op, scope, request_hash, intent_hash in conn.execute(
            "SELECT id,scope,request_hash,intent_hash FROM operations"):
        match(OP, op)
        for value in (scope, request_hash, intent_hash):
            match(HEX, value)
    for (digest,) in conn.execute("SELECT evidence_hash FROM operation_events"):
        match(HEX, digest)


class Journal:
    def __init__(self, directory, scope, *, create=False):
        self.root = private_dir(directory)
        self.scope = hashlib.sha256(
            ("sim/local/v1:" + match(SCOPE, scope)).encode("ascii")
        ).hexdigest()
        self.path = self.root / DB
        verify_files(self.root)
        if create:
            self.path.touch(mode=0o600, exist_ok=False)
            with self.connect() as conn:
                conn.executescript(files("simmer_master.storage").joinpath("migrations/v1.sql").read_text())
                conn.execute("PRAGMA journal_mode=WAL")
        with self.connect() as conn:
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
                conn.execute("PRAGMA synchronous=FULL")
            with conn:
                yield conn
        finally:
            conn.close()

    def prepare(self, request_key, intent_hash, *, venue):
        if venue != "sim":
            raise JournalDenied("Non-SIM operation denied")
        key = hashlib.sha256(match(KEY, request_key).encode("ascii")).hexdigest()
        match(HEX, intent_hash)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT id,intent_hash FROM operations WHERE scope=? AND request_hash=?",
                               (self.scope, key)).fetchone()
            if row:
                if row[1] != intent_hash:
                    raise JournalDenied("Idempotency conflict")
                return row[0]
            op = "op_" + uuid4().hex
            conn.execute("INSERT INTO operations VALUES(?,?,?,?)", (op, self.scope, key, intent_hash))
            conn.execute("INSERT INTO operation_events VALUES(?,0,'PREPARED',?)", (op, intent_hash))
            return op

    def _events(self, conn, op):
        rows = conn.execute("""
            SELECT e.seq,e.state,e.evidence_hash,o.intent_hash
            FROM operations o JOIN operation_events e ON o.id=e.id
            WHERE o.id=? AND o.scope=? ORDER BY e.seq""", (op, self.scope)).fetchall()
        if rows and ([r[0] for r in rows] != list(range(len(rows))) or rows[0][2] != rows[0][3]):
            raise JournalDenied("Invalid journal state")
        return rows

    def _append(self, op, seq, state, digest):
        match(OP, op)
        match(HEX, digest)
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = self._events(conn, op)
            if seq > len(rows) or not rows:
                raise JournalDenied("Missing previous operation checkpoint")
            if seq == len(rows):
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
            if len(rows) != 1:
                return False
            conn.execute("INSERT INTO operation_events VALUES(?,1,'AMBIGUOUS',?)",
                         (op, attempt_hash))
        return True

    def reconcile(self, op, *, verdict, observation_hash):
        """Commit a caller-verified read observation, never replay the action."""
        if verdict not in ("CONFIRMED", "REJECTED"):
            raise JournalDenied("A conclusive read observation is required")
        self._append(op, 2, verdict, observation_hash)

    def operation_status(self, operation_id):
        match(OP, operation_id)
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
