"""Local B1 draft storage. Construct only with a trusted path and identity."""

import json
import os
import re
import sqlite3
import stat
from contextlib import contextmanager, closing
from pathlib import Path


class DraftError(ValueError):
    pass


_APPLICATION_ID = 0x42314452  # B1DR


def _id(value):
    if type(value) is not str or not re.fullmatch(r"[A-Za-z0-9._:@-]{1,128}", value):
        raise DraftError("Invalid draft identifier")
    return value


def _revision(value):
    if type(value) is not int or not 0 <= value < 2**53:
        raise DraftError("Invalid revision")
    return value


def _encode(value):
    if type(value) is not dict:
        raise DraftError("Draft must be a JSON object")
    count = characters = 0

    def check(v, depth):
        nonlocal count, characters
        count += 1
        if depth > 16 or count > 4096:
            raise DraftError("Draft too complex")
        if type(v) is dict:
            for k, item in v.items():
                if type(k) is not str or len(k) > 256:
                    raise DraftError("Invalid draft key")
                characters += len(k)
                if characters > 65_536:
                    raise DraftError("Draft too large")
                check(item, depth + 1)
        elif type(v) is list:
            for item in v:
                check(item, depth + 1)
        elif type(v) is str and len(v) <= 8192:
            characters += len(v)
            if characters > 65_536:
                raise DraftError("Draft too large")
        elif v is None or type(v) is bool or (type(v) is int and abs(v) < 2**53):
            pass
        else:
            raise DraftError("Invalid draft value; encode exact decimals as strings")

    check(value, 0)
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    if len(data) > 65_536:
        raise DraftError("Draft too large")
    return data


class DraftStore:
    """Append-only scoped snapshots; not a ConfigStore or activation source."""

    def __init__(self, path, *, subject, provider, environment, account):
        self._scope = json.dumps(tuple(map(_id, (subject, provider, environment, account))))
        self._path = Path(path).absolute()
        try:
            fd = os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        except OSError as exc:
            raise DraftError("Draft storage unavailable") from exc
        else:
            os.close(fd)
        with self._tx(write=True, initialize=True) as db:
            application_id, = db.execute("PRAGMA application_id").fetchone()
            version, = db.execute("PRAGMA user_version").fetchone()
            if (application_id, version) == (_APPLICATION_ID, 1):
                return
            if (application_id, version) != (0, 0) or db.execute(
                "SELECT 1 FROM sqlite_schema LIMIT 1"
            ).fetchone():
                raise DraftError("Not a draft database")
            db.execute(f"PRAGMA application_id={_APPLICATION_ID}")
            db.execute("PRAGMA user_version=1")
            db.execute("""CREATE TABLE b1_draft_revisions (
                scope TEXT NOT NULL, draft TEXT NOT NULL, revision INTEGER NOT NULL,
                payload TEXT NOT NULL, PRIMARY KEY(scope, draft, revision))""")
            db.execute("""CREATE TABLE b1_draft_requests (
                scope TEXT NOT NULL, request TEXT NOT NULL, draft TEXT NOT NULL,
                revision INTEGER NOT NULL, PRIMARY KEY(scope, request),
                FOREIGN KEY(scope, draft, revision)
                REFERENCES b1_draft_revisions(scope, draft, revision))""")

    @contextmanager
    def _tx(self, *, write=False, initialize=False):
        mode = "rw" if write else "ro"
        try:
            flags = self._path.lstat().st_mode
            if not stat.S_ISREG(flags) or flags & 0o077:
                raise DraftError("Draft database must be a private regular file")
            with closing(sqlite3.connect(self._path.as_uri() + "?mode=" + mode,
                                         uri=True, isolation_level=None, timeout=3)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA foreign_keys=ON")
                if write:
                    db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                if not initialize:
                    application_id, = db.execute("PRAGMA application_id").fetchone()
                    version, = db.execute("PRAGMA user_version").fetchone()
                    if (application_id, version) != (_APPLICATION_ID, 1):
                        raise DraftError("Not a draft database")
                yield db
                db.commit()
        except (sqlite3.Error, OSError) as exc:
            raise DraftError("Draft storage unavailable") from exc

    @staticmethod
    def _result(draft, revision, payload):
        return {"id": draft, "revision": revision, "state": "DRAFT",
                "executable": False, "payload": json.loads(payload)}

    def save(self, draft, *, request, expected_revision, payload):
        """Revision zero creates; request IDs are unique within the trusted scope."""
        draft, request = _id(draft), _id(request)
        expected = _revision(expected_revision)
        encoded = _encode(payload)
        with self._tx(write=True) as db:
            prior = db.execute("""SELECT r.draft,r.revision,v.payload
                FROM b1_draft_requests r JOIN b1_draft_revisions v
                ON (v.scope,v.draft,v.revision)=(r.scope,r.draft,r.revision)
                WHERE r.scope=? AND r.request=?""", (self._scope, request)).fetchone()
            if prior is not None:
                if prior != (draft, expected + 1, encoded):
                    raise DraftError("Request payload conflict")
                receipt = self._result(*prior)
            else:
                current, = db.execute("""SELECT COALESCE(MAX(revision),0)
                    FROM b1_draft_revisions WHERE scope=? AND draft=?""",
                    (self._scope, draft)).fetchone()
                if current != expected:
                    raise DraftError("Draft revision conflict")
                revision = _revision(current + 1)
                db.execute("INSERT INTO b1_draft_revisions VALUES(?,?,?,?)",
                           (self._scope, draft, revision, encoded))
                db.execute("INSERT INTO b1_draft_requests VALUES(?,?,?,?)",
                           (self._scope, request, draft, revision))
                receipt = self._result(draft, revision, encoded)
        return receipt

    def get(self, draft, *, revision=None):
        draft = _id(draft)
        query = "SELECT revision,payload FROM b1_draft_revisions WHERE scope=? AND draft=?"
        args = (self._scope, draft)
        if revision is not None:
            query += " AND revision=?"
            args += (_revision(revision),)
        with self._tx() as db:
            row = db.execute(query + " ORDER BY revision DESC LIMIT 1", args).fetchone()
        if row is None:
            raise DraftError("Unknown draft")
        return self._result(draft, *row)
