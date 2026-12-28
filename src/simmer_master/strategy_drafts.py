"""Local B1 draft storage. Construct only with a trusted path and identity."""

import json
import os
import re
import secrets
import sqlite3
import stat
from contextlib import contextmanager, closing
from pathlib import Path

from .strategy_config import RETIRED


class DraftError(ValueError):
    pass


_APPLICATION_ID = 0x42314452  # B1DR
# The R1 wizard adds nested objects/lists around a depth-bounded rule AST.
_MAX_JSON_DEPTH = 32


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
        if depth > _MAX_JSON_DEPTH or count > 4096:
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

    def __init__(self, path, *, subject, provider, environment, account,
                 validate_for_review=None, read_only=False, existing_only=False, access_guard=None, require_current_review_validation=False):
        # Trusted local callback. Never take this from an untrusted client.
        self._validate_for_review = validate_for_review
        if type(require_current_review_validation) is not bool:
            raise DraftError("Explicit review validation setting required")
        self._require_current_review_validation=require_current_review_validation
        self._access_guard = access_guard
        if type(read_only) is not bool or type(existing_only) is not bool:
            raise DraftError("Explicit draft access mode required")
        self._read_only = read_only
        self._scope = json.dumps(tuple(map(_id, (subject, provider, environment, account))))
        self._retired = provider.lower() in {name for name, _ in RETIRED}
        self._path = Path(path).absolute()
        if self._read_only or existing_only or access_guard is not None:
            with self._tx():
                pass
            return
        if self._retired and not self._path.exists():
            raise DraftError("Provider removed: no new draft archive")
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
            if (application_id, version) == (_APPLICATION_ID, 5):
                return
            if (application_id, version) != (_APPLICATION_ID, 4):
                if (application_id, version) != (_APPLICATION_ID, 3):
                    if (application_id, version) == (_APPLICATION_ID, 1):
                        db.execute("ALTER TABLE b1_draft_requests ADD COLUMN "
                                   "operation TEXT NOT NULL DEFAULT 'SAVE'")
                    elif (application_id, version) != (_APPLICATION_ID, 2):
                        if (application_id, version) != (0, 0) or db.execute(
                            "SELECT 1 FROM sqlite_schema LIMIT 1"
                        ).fetchone():
                            raise DraftError("Not a draft database")
                        db.execute(f"PRAGMA application_id={_APPLICATION_ID}")
                        db.execute("""CREATE TABLE b1_draft_revisions (
                            scope TEXT NOT NULL, draft TEXT NOT NULL, revision INTEGER NOT NULL,
                            payload TEXT NOT NULL, PRIMARY KEY(scope, draft, revision))""")
                        db.execute("""CREATE TABLE b1_draft_requests (
                            scope TEXT NOT NULL, request TEXT NOT NULL, draft TEXT NOT NULL,
                            revision INTEGER NOT NULL, operation TEXT NOT NULL DEFAULT 'SAVE',
                            PRIMARY KEY(scope, request), FOREIGN KEY(scope, draft, revision)
                            REFERENCES b1_draft_revisions(scope, draft, revision))""")
                    db.execute("""CREATE TABLE b1_draft_reviews (
                        scope TEXT NOT NULL, draft TEXT NOT NULL, revision INTEGER NOT NULL,
                        review TEXT NOT NULL, summary TEXT NOT NULL,
                        PRIMARY KEY(scope, draft, revision), UNIQUE(scope, review),
                        FOREIGN KEY(scope, draft, revision)
                        REFERENCES b1_draft_revisions(scope, draft, revision))""")
                    db.execute("""CREATE TABLE b1_draft_confirmations (
                        scope TEXT NOT NULL, review TEXT NOT NULL, PRIMARY KEY(scope, review),
                        FOREIGN KEY(scope, review) REFERENCES b1_draft_reviews(scope, review))""")
                db.execute("ALTER TABLE b1_draft_revisions ADD COLUMN state TEXT "
                           "NOT NULL DEFAULT 'DRAFT'")
                db.execute("ALTER TABLE b1_draft_revisions ADD COLUMN recorded_at TEXT")
                db.execute("""CREATE TABLE b1_delete_previews (
                    scope TEXT NOT NULL, draft TEXT NOT NULL, revision INTEGER NOT NULL,
                    confirmation TEXT NOT NULL, PRIMARY KEY(scope,draft,revision),
                    FOREIGN KEY(scope,draft,revision)
                    REFERENCES b1_draft_revisions(scope,draft,revision))""")
            # Pending reviews produced before v5 may include unsafe overlapping
            # wizard metadata. They must be presented again; historic receipts stay.
            db.execute("""DELETE FROM b1_draft_reviews AS r WHERE NOT EXISTS (
                SELECT 1 FROM b1_draft_confirmations c
                WHERE (c.scope,c.review)=(r.scope,r.review))""")
            db.execute("PRAGMA user_version=5")

    @contextmanager
    def _tx(self, *, write=False, initialize=False):
        if write and self._read_only:
            raise DraftError("Draft storage is read-only")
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
                    if (application_id, version) != (_APPLICATION_ID, 5):
                        raise DraftError("Not a draft database")
                    if self._access_guard is not None:
                        self._access_guard.check(db, self._scope, write=write)
                yield db
                db.commit()
        except (sqlite3.Error, OSError) as exc:
            raise DraftError("Draft storage unavailable") from exc

    def _writable(self):
        # Access grants stay possible: the owner still reads old drafts and copies them out.
        if self._retired:
            raise DraftError("Provider removed: its drafts can only be read")

    @staticmethod
    def _result(draft, revision, payload, state="DRAFT"):
        return {"id": draft, "revision": revision, "state": state,
                "executable": False, "payload": json.loads(payload)}

    def save(self, draft, *, request, expected_revision, payload):
        """Revision zero creates; request IDs are unique within the scope."""
        return self._write(draft, request, expected_revision, "SAVE", encoded=_encode(payload))

    def restore(self, draft, *, request, expected_revision, source_revision):
        """Copy an immutable older snapshot to a new revision."""
        source = _revision(source_revision)
        if not 1 <= source < _revision(expected_revision):
            raise DraftError("Restore requires an older revision")
        return self._write(draft, request, expected_revision, f"RESTORE:{source}", source=source)

    def duplicate(self, source, target, *, source_revision, request):
        """Duplicate an exact same-scope revision, never its grants or reviews."""
        source, target = _id(source), _id(target)
        revision = _revision(source_revision)
        if source == target or revision == 0:
            raise DraftError("Duplicate requires a separate target and source revision")
        operation = json.dumps(["DUPLICATE", source, revision], separators=(",", ":"))
        return self._write(target, request, 0, operation, source=revision, source_id=source)

    def archive(self, draft, *, expected_revision, request):
        """Archive by appending an immutable, non-executable revision."""
        return self._write(draft, request, expected_revision, "ARCHIVE", state="ARCHIVED")

    def prepare_delete(self, draft, *, expected_revision):
        """Issue a revision-scoped confirmation for logical removal only."""
        draft, expected = _id(draft), _revision(expected_revision)
        self._writable()
        with self._tx(write=True) as db:
            head = self._head(db, draft)
            if head is None or head[0] != expected or head[2] == "REMOVED":
                raise DraftError("Draft revision conflict")
            row = db.execute("""SELECT confirmation FROM b1_delete_previews
                WHERE scope=? AND draft=? AND revision=?""", (self._scope, draft, expected)).fetchone()
            confirmation = row[0] if row else secrets.token_hex(24)
            if row is None:
                db.execute("INSERT INTO b1_delete_previews VALUES(?,?,?,?)",
                           (self._scope, draft, expected, confirmation))
            return {"id": draft, "revision": expected, "confirmation": confirmation,
                    "effect": "LOGICAL_REMOVAL_HISTORY_RETAINED"}

    def delete(self, draft, *, expected_revision, request, confirmation):
        """Hide this draft from current views; keep scoped history and receipts."""
        confirmation = _id(confirmation)
        return self._write(draft, request, expected_revision, f"DELETE:{confirmation}",
                           state="REMOVED", confirmation=confirmation)

    def _head(self, db, draft):
        return db.execute("""SELECT revision,payload,state,recorded_at FROM b1_draft_revisions
            WHERE scope=? AND draft=? ORDER BY revision DESC LIMIT 1""",
            (self._scope, draft)).fetchone()

    def _write(self, draft, request, expected_revision, operation, *, encoded=None,
               source=None, source_id=None, state="DRAFT", confirmation=None):
        draft, request = _id(draft), _id(request)
        expected = _revision(expected_revision)
        self._writable()
        with self._tx(write=True) as db:
            prior = db.execute("""SELECT r.draft,r.revision,v.payload,v.state,r.operation
                FROM b1_draft_requests r JOIN b1_draft_revisions v
                ON (v.scope,v.draft,v.revision)=(r.scope,r.draft,r.revision)
                WHERE r.scope=? AND r.request=?""", (self._scope, request)).fetchone()
            if prior is not None:
                if ((prior[0], prior[1], prior[3], prior[4]) != (draft, expected + 1, state, operation)
                        or (encoded is not None and prior[2] != encoded)):
                    raise DraftError("Request payload conflict")
                return self._result(*prior[:4])
            head = self._head(db, draft)
            current = head[0] if head else 0
            if current != expected:
                raise DraftError("Draft revision conflict")
            if head and (head[2] == "REMOVED" or (head[2] == "ARCHIVED" and state != "REMOVED")):
                raise DraftError("Draft is not editable")
            if state != "DRAFT":
                if head is None:
                    raise DraftError("Unknown draft")
                if state == "REMOVED" and not db.execute("""SELECT 1 FROM b1_delete_previews
                    WHERE scope=? AND draft=? AND revision=? AND confirmation=?""",
                    (self._scope, draft, current, confirmation)).fetchone():
                    raise DraftError("Unknown deletion confirmation")
                encoded = "{}" if state == "REMOVED" else head[1]
            if source is not None:
                if source_id is not None:
                    origin = self._head(db, source_id)
                    if origin is None or origin[2] == "REMOVED":
                        raise DraftError("Unknown source draft")
                row = db.execute("""SELECT payload FROM b1_draft_revisions
                    WHERE scope=? AND draft=? AND revision=? AND state!='REMOVED'""",
                    (self._scope, source_id or draft, source)).fetchone()
                if row is None:
                    raise DraftError("Unknown draft revision")
                encoded, = row
            revision = _revision(current + 1)
            db.execute("""INSERT INTO b1_draft_revisions (scope,draft,revision,payload,state,recorded_at)
                VALUES(?,?,?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))""",
                (self._scope, draft, revision, encoded, state))
            db.execute("""INSERT INTO b1_draft_requests
                (scope,request,draft,revision,operation) VALUES(?,?,?,?,?)""",
                (self._scope, request, draft, revision, operation))
            kind={"ARCHIVED":"ARCHIVED","REMOVED":"LOGICALLY_REMOVED"}.get(state)
            if kind is None:
                kind="RESTORED" if operation.startswith("RESTORE:") else "DUPLICATED" if source_id is not None else "DRAFT_CREATED" if current==0 else "DRAFT_UPDATED"
            self._record_local_event(db,draft,revision,kind)
            return self._result(draft, revision, encoded, state)

    def _record_local_event(self,db,draft,revision,kind):
        # Only M1 guarded mutations contribute to this local journal. Do not
        # infer notifications from old unguarded B1 revisions.
        if self._access_guard is None:
            return
        seq=db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM m1_draft_event_v1 WHERE scope=?',(self._scope,)).fetchone()[0]
        _revision(seq)
        db.execute("""INSERT INTO m1_draft_event_v1 VALUES(?,?,?,?,?,strftime('%Y-%m-%dT%H:%M:%fZ','now'))""",
                   (self._scope,seq,draft,revision,kind))

    def events_page(self,*,after=0,limit=25):
        """Append-only local configuration events, not delivered notifications."""
        after=_revision(after);limit=self._limit(limit)
        with self._tx() as db:
            present=db.execute("SELECT 1 FROM sqlite_schema WHERE type='table' AND name='m1_draft_event_v1'").fetchone()
            if not present:
                return {"items":[],"next_after":None,"next_poll_after":after,"coverage":"M1_GUARDED_EVENTS_NOT_INITIALIZED","delivery":"LOCAL_POLL_ONLY","executable":False}
            rows=db.execute("""SELECT seq,draft,revision,kind,recorded_at FROM m1_draft_event_v1
                WHERE scope=? AND seq>? ORDER BY seq LIMIT ?""",(self._scope,after,limit+1)).fetchall()
        return {"items":[{"seq":seq,"id":d,"revision":r,"kind":k,"recorded_at":t,"executable":False} for seq,d,r,k,t in rows[:limit]],
                "next_after":rows[limit-1][0] if len(rows)>limit else None,
                "next_poll_after":rows[min(len(rows),limit)-1][0] if rows else after,
                "coverage":"M1_GUARDED_EVENTS_ONLY","delivery":"LOCAL_POLL_ONLY","executable":False}

    def metadata(self, draft):
        """Current revision time (None for historical rows predating timestamps)."""
        draft = _id(draft)
        with self._tx() as db:
            head = self._head(db, draft)
        if head is None or head[2] == "REMOVED":
            raise DraftError("Unknown draft")
        return {"id": draft, "revision": head[0], "state": head[2], "recorded_at": head[3]}

    @property
    def scope(self):
        return dict(zip(("subject", "provider", "environment", "account"), json.loads(self._scope)))

    @property
    def read_only(self):
        return self._read_only

    @property
    def access_guard(self):
        return self._access_guard

    @contextmanager
    def read_authority(self):
        """Hold a scoped read admission snapshot through a local report."""
        with self._tx():
            yield

    def _review_snapshot(self, db, draft):
        head = self._head(db, draft)
        if head is None or head[2] == "REMOVED":
            raise DraftError("Unknown draft")
        revision, payload, state, recorded_at = head
        result = {"id":draft,"revision":revision,"draft_state":state,
                  "recorded_at":recorded_at,"configuration_state":state,
                  "review":None,"execution_status":"NOT_CONNECTED","executable":False,
                  "payload":json.loads(payload)}
        if state == "DRAFT":
            row = db.execute("""SELECT r.review,r.summary,c.review FROM b1_draft_reviews r
                LEFT JOIN b1_draft_confirmations c ON (c.scope,c.review)=(r.scope,r.review)
                WHERE r.scope=? AND r.draft=? AND r.revision=?""",(self._scope,draft,revision)).fetchone()
            if row:
                result["configuration_state"] = "SAVED" if row[2] is not None else "VALIDATED"
                result["review"] = self._review_result(draft,revision,row[0],row[1],result["configuration_state"])
        return result

    def review_snapshots(self, drafts):
        """Return exact payload/revision/summary/receipt from one scoped read txn."""
        if type(drafts) is not tuple or not 1<=len(drafts)<=8:
            raise DraftError("Expected bounded draft snapshots")
        identifiers=tuple(_id(d) for d in drafts)
        if len(set(identifiers))!=len(identifiers):
            raise DraftError("Repeated draft snapshot identifier")
        with self._tx() as db:
            return tuple(self._review_snapshot(db,d) for d in identifiers)

    def review_status(self, draft):
        """Distinguish draft revision from frozen review/receipt without payload."""
        snapshot,=self.review_snapshots((draft,))
        snapshot.pop("payload")
        return snapshot

    @staticmethod
    def _limit(limit):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise DraftError("Invalid page size")
        return limit

    def list_drafts(self, *, id_contains="", after=None, limit=25):
        """List latest scoped snapshots in draft-ID order; pages are live."""
        if type(id_contains) is not str or id_contains != "":
            _id(id_contains)
        after = "" if after is None else _id(after)
        limit = self._limit(limit)
        with self._tx() as db:
            rows = db.execute("""SELECT v.draft,v.revision,v.state FROM b1_draft_revisions v
                   WHERE v.scope=? AND v.draft>? AND instr(v.draft, ?)>0 AND v.state!='REMOVED'
                   AND v.revision=(SELECT MAX(n.revision) FROM b1_draft_revisions n
                                   WHERE n.scope=v.scope AND n.draft=v.draft)
                   ORDER BY v.draft LIMIT ?""",
                (self._scope, after, id_contains, limit + 1)).fetchall()
        return {
            "items": [{"id": draft, "revision": revision, "state": state,
                       "executable": False} for draft, revision, state in rows[:limit]],
            "next_after": rows[limit - 1][0] if len(rows) > limit else None,
        }

    def history(self, draft, *, after=0, limit=25):
        """List immutable revisions in ascending order."""
        draft, after = _id(draft), _revision(after)
        limit = self._limit(limit)
        with self._tx() as db:
            if not db.execute("SELECT 1 FROM b1_draft_revisions "
                              "WHERE scope=? AND draft=? LIMIT 1", (self._scope, draft)).fetchone():
                raise DraftError("Unknown draft")
            rows = db.execute("""SELECT revision FROM b1_draft_revisions
                   WHERE scope=? AND draft=? AND revision>?
                   ORDER BY revision LIMIT ?""",
                (self._scope, draft, after, limit + 1)).fetchall()
        return {"revisions": [r for (r,) in rows[:limit]],
                "next_after": rows[limit - 1][0] if len(rows) > limit else None}

    def audit_history(self,draft,*,after=0,limit=25):
        """Immutable revision metadata and any review receipt; no activation audit."""
        draft,after=_id(draft),_revision(after)
        limit=self._limit(limit)
        with self._tx() as db:
            if self._head(db,draft) is None:
                raise DraftError("Unknown draft")
            rows=db.execute("""SELECT v.revision,v.state,v.recorded_at,r.review,c.review
                FROM b1_draft_revisions v LEFT JOIN b1_draft_reviews r
                ON (v.scope,v.draft,v.revision)=(r.scope,r.draft,r.revision)
                LEFT JOIN b1_draft_confirmations c ON (r.scope,r.review)=(c.scope,c.review)
                WHERE v.scope=? AND v.draft=? AND v.revision>? ORDER BY v.revision LIMIT ?""",
                (self._scope,draft,after,limit+1)).fetchall()
        return {"items":[{"revision":r,"draft_state":s,"recorded_at":t,
                          "review_state":"SAVED" if c else "VALIDATED" if v else None,
                          "review_receipt_timestamp":None,"executable":False}
                         for r,s,t,v,c in rows[:limit]],
                "next_after":rows[limit-1][0] if len(rows)>limit else None,
                "delivery":"LOCAL_POLL_ONLY","execution_status":"NOT_CONNECTED"}

    def compare(self, draft, *, left_revision, right_revision):
        """Return two immutable scoped snapshots and changed top-level keys."""
        left = self.get(draft, revision=_revision(left_revision))
        right = self.get(draft, revision=_revision(right_revision))
        a, b = left["payload"], right["payload"]
        changed = sorted(k for k in a.keys() | b.keys()
                         if k not in a or k not in b
                         or _encode({k: a[k]}) != _encode({k: b[k]}))
        return {"left": left, "right": right, "changed_keys": changed}

    def _review_result(self, draft, revision, review, summary, state):
        return {"draft": draft, "revision": revision, "review_id": review,
                "summary_version": 1, "summary": json.loads(summary),
                "scope": dict(zip(("subject", "provider", "environment", "account"),
                                  json.loads(self._scope))),
                "state": state, "executable": False}

    def prepare_review(self, draft, *, expected_revision):
        """Freeze a review of the exact current snapshot; validation is local."""
        draft, expected = _id(draft), _revision(expected_revision)
        if not callable(self._validate_for_review):
            raise DraftError("Draft review validation not configured")
        # Validate outside the SQLite writer lock, then recheck the same
        # monotonically increasing revision in the write transaction.
        record = self.get(draft)
        if record["revision"] != expected:
            raise DraftError("Draft revision conflict")
        if record["state"] != "DRAFT":
            raise DraftError("Draft is not editable")
        summary = _encode(self._validate_for_review(record["payload"]))
        self._writable()
        with self._tx(write=True) as db:
            if self._current_revision(db, draft) != expected:
                raise DraftError("Draft revision conflict")
            existing = db.execute("""SELECT review,summary FROM b1_draft_reviews
                WHERE scope=? AND draft=? AND revision=?""", (self._scope, draft, expected)).fetchone()
            if existing is None:
                review = secrets.token_hex(24)
                db.execute("INSERT INTO b1_draft_reviews VALUES(?,?,?,?,?)",
                           (self._scope, draft, expected, review, summary))
                self._record_local_event(db,draft,expected,"REVIEW_VALIDATED")
            else:
                review, frozen = existing
                if summary != frozen:
                    raise DraftError("Review summary changed; save a new revision")
            confirmed = db.execute("SELECT 1 FROM b1_draft_confirmations WHERE scope=? AND review=?",(self._scope,review)).fetchone()
            return self._review_result(draft, expected, review, summary, "SAVED" if confirmed else "VALIDATED")

    def _current_revision(self, db, draft):
        return db.execute("""SELECT COALESCE(MAX(revision),0)
            FROM b1_draft_revisions WHERE scope=? AND draft=?""", (self._scope, draft)).fetchone()[0]

    def confirm_review(self, draft, *, revision, review_id):
        """Persist confirmation, never publish or activate a strategy.

        An exact repeat returns the historical receipt; revision still identifies
        that receipt even if the draft has since been edited.
        """
        draft, review = _id(draft), _id(review_id)
        revision = _revision(revision)
        self._writable()
        with self._tx(write=True) as db:
            row = db.execute("""SELECT r.summary,c.review FROM b1_draft_reviews r
                LEFT JOIN b1_draft_confirmations c ON (c.scope,c.review)=(r.scope,r.review)
                WHERE r.scope=? AND r.draft=? AND r.revision=? AND r.review=?""",
                (self._scope, draft, revision, review)).fetchone()
            if row is None:
                raise DraftError("Unknown draft review")
            summary, confirmed = row
            if self._require_current_review_validation:
                # Validate the immutable exact revision and frozen summary before
                # inserting a confirmation. Older unqualified callback outputs
                # are never silently confirmed by a newer management client.
                payload=db.execute("SELECT payload FROM b1_draft_revisions WHERE scope=? AND draft=? AND revision=?",(self._scope,draft,revision)).fetchone()
                if payload is None or not callable(self._validate_for_review) or _encode(self._validate_for_review(json.loads(payload[0]))) != summary:
                    raise DraftError("Frozen review must be revalidated")
            if confirmed is None:
                if self._current_revision(db, draft) != revision:
                    raise DraftError("Draft revision conflict")
                db.execute("INSERT INTO b1_draft_confirmations VALUES(?,?)", (self._scope, review))
                self._record_local_event(db,draft,revision,"CONFIGURATION_SAVED")
            return self._review_result(draft, revision, review, summary, "SAVED")

    def get(self, draft, *, revision=None):
        draft = _id(draft)
        query = "SELECT revision,payload,state FROM b1_draft_revisions WHERE scope=? AND draft=?"
        args = (self._scope, draft)
        if revision is not None:
            query += " AND revision=?"
            args += (_revision(revision),)
        with self._tx() as db:
            row = db.execute(query + " ORDER BY revision DESC LIMIT 1", args).fetchone()
        if row is None or (revision is None and row[2] == "REMOVED"):
            raise DraftError("Unknown draft")
        return self._result(draft, *row)


def _wizard_document(payload, *, kind=None):
    fields = {"schema_version", "name", "spec", "wizard"}
    if kind is not None:
        fields.add("configuration_kind")
    if (type(payload) is not dict or set(payload) != fields
            or type(payload["schema_version"]) is not int or payload["schema_version"] != 1
            or (kind is not None and payload["configuration_kind"] != kind)):
        raise DraftError("Incomplete or unsupported wizard configuration")
    name, wizard = payload["name"], payload["wizard"]
    if (type(name) is not str or not name.strip() or len(name) > 160
            or type(wizard) is not dict or set(wizard) != {"step", "selections", "decisions", "pending"}):
        raise DraftError("Incomplete wizard metadata")
    if (type(wizard["step"]) is not str or not wizard["step"].strip() or len(wizard["step"]) > 128
            or type(wizard["selections"]) is not dict or type(wizard["decisions"]) is not list
            or type(wizard["pending"]) is not list):
        raise DraftError("Invalid wizard metadata")
    if wizard["pending"]:
        raise DraftError("Wizard has pending decisions")
    # The wizard fields are navigation notes, not a second definition of the
    # strategy. Keep them in the draft; the validated review never copies them.
    return name, payload["spec"]


def _wizard_summary(kind, name, config, *limitations):
    return {
        "configuration_kind": kind,
        "name": name,
        "configuration": config,
        "limitations": ["LOCAL_CONFIRMATION_ONLY", "NO_PROVIDER_VALIDATION",
                        "NO_EXECUTION_AUTHORIZATION", *limitations],
    }


def make_legacy_wizard_validator(*, capabilities):
    """Build the offline review adapter for the existing strategy config only."""
    from .strategy_config import ConfigError, validate

    allowed = frozenset(capabilities)

    def review(payload):
        name, spec = _wizard_document(payload)
        try:
            config = json.loads(validate(spec, allowed))
        except ConfigError as exc:
            raise DraftError("Strategy configuration not supported") from exc
        return _wizard_summary("LEGACY_CONFIG_V1", name, config)

    return review


def validate_r1_wizard(payload):
    """Review a native R1 replay recipe with the same compiler as backtest."""
    from .replay.strategy_rules import compile_replay_strategy

    kind = "R1_REPLAY_V1"
    name, spec = _wizard_document(payload, kind=kind)
    try:
        # Keep the original JSON, including exact decimal strings and branch
        # order. Validation checks both conditions and simulated actions.
        compile_replay_strategy(spec)
    except ValueError as exc:
        raise DraftError("R1 strategy configuration not supported") from exc
    return _wizard_summary(kind, name, spec, "BACKTEST_RECIPE_ONLY",
                           "FEES_AND_FILL_RESULTS_DEPEND_ON_TAPE")
