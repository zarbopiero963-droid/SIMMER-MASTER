"""Private offline scheduling gate for synthetic observations; no dispatcher."""

import json
import os
import re
import secrets
import sqlite3
import stat
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .replay.strategy_rules import OfflineRuleStream, compile_replay_strategy
from .strategy_rules import Observation, content_sha256


class ScheduleError(ValueError):
    pass


_APPLICATION_ID = 0x54314F46
_SCHEMA_VERSION = 9
_LEGACY_JOURNAL_ROWS = 512
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_FIELDS = ("bid_micros", "ask_micros", "bid_qty", "ask_qty")


def _identifier(value):
    if type(value) is not str or re.fullmatch(r"[a-zA-Z0-9._-]{1,128}", value) is None:
        raise ScheduleError("Invalid identifier")
    return value


def _time(value):
    if type(value) is not int or not 0 <= value < 2**53:
        raise ScheduleError("Invalid time or revision")
    return value


@dataclass(frozen=True)
class Schedule:
    strategy: str
    revision: int
    market: str
    spec_digest: str
    first_ms: int
    cutoff_ms: int
    interval_ms: int
    max_age_ms: int

    def __post_init__(self):
        _identifier(self.strategy)
        _identifier(self.market)
        for value in (self.revision, self.first_ms, self.cutoff_ms, self.interval_ms, self.max_age_ms):
            _time(value)
        if (self.revision == 0 or self.interval_ms == 0 or self.first_ms >= self.cutoff_ms
                or type(self.spec_digest) is not str
                or re.fullmatch(r"[0-9a-f]{64}", self.spec_digest) is None):
            raise ScheduleError("Invalid schedule")


@dataclass(frozen=True)
class SyntheticFrame:
    market: str
    observed_ms: int
    sample_id: str
    valid_before_ms: int | None = None

    def __post_init__(self):
        _identifier(self.market)
        _identifier(self.sample_id)
        _time(self.observed_ms)
        if self.valid_before_ms is not None and _time(self.valid_before_ms) <= self.observed_ms:
            raise ScheduleError("Invalid source freshness boundary")


class OfflineScheduler:
    """One local synthetic namespace, obtained from a trusted caller.

    This gate records synthetic evaluation evidence, not an order, ledger
    entry, fill, or partially built dispatch operation. Its database and parent
    directory must be protected by the trusted local owner.
    """

    def __init__(self, path, *, owner, account, read_only=False):
        self._scope = f"{_identifier(owner)}:{_identifier(account)}"
        if type(read_only) is not bool:
            raise ScheduleError("Explicit scheduler access mode required")
        self._read_only = read_only
        self._path = Path(path).absolute()
        self._instance = secrets.token_hex(24)
        self._pid = os.getpid()
        if self._read_only:
            with self._tx(read=True):
                pass
            return
        try:
            fd = os.open(self._path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        except OSError as exc:
            raise ScheduleError("Scheduler storage unavailable") from exc
        else:
            os.close(fd)
        with self._tx(initialize=True) as db:
            app_id = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if (app_id, version) == (_APPLICATION_ID, _SCHEMA_VERSION):
                return
            if app_id == _APPLICATION_ID and version in (1, 2, 3, 4, 5, 6, 7, 8):
                db.execute("UPDATE control SET active_instance=NULL")
                db.execute("UPDATE grants SET revoked=1")
                if version == 1:
                    self._install_selection(db)
                else:
                    db.execute("DELETE FROM selection")
                if version < 3:
                    self._install_journal(db)
                if version < 4:
                    self._install_checkpoint(db)
                if version == 3:
                    # Only schema migration may mark an existing stream for replay.
                    db.execute("""INSERT INTO rule_checkpoint
                        SELECT scope,strategy,revision,MAX(slot_ms),NULL,NULL
                        FROM rule_journal GROUP BY scope,strategy,revision""")
                self._install_shared_observation_index(db)
                self._install_fixture_holds(db)
                self._install_source_validity(db)
                return
            if (app_id, version) != (0, 0) or db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                raise ScheduleError("Not a scheduler database")
            db.execute(f"PRAGMA application_id={_APPLICATION_ID}")
            db.execute("""CREATE TABLE control (
                scope TEXT PRIMARY KEY, active_instance TEXT, high_ms INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE schedules (
                scope TEXT NOT NULL, strategy TEXT NOT NULL, revision INTEGER NOT NULL,
                market TEXT NOT NULL, spec_digest TEXT NOT NULL, first_ms INTEGER NOT NULL,
                cutoff_ms INTEGER NOT NULL, interval_ms INTEGER NOT NULL, max_age_ms INTEGER NOT NULL,
                PRIMARY KEY(scope,strategy,revision))""")
            db.execute("""CREATE TABLE grants (
                scope TEXT NOT NULL, id TEXT NOT NULL, strategy TEXT NOT NULL,
                revision INTEGER NOT NULL, instance TEXT NOT NULL, expires_ms INTEGER NOT NULL,
                revoked INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(scope,id),
                FOREIGN KEY(scope,strategy,revision) REFERENCES schedules(scope,strategy,revision))""")
            db.execute("""CREATE TABLE evidence (
                scope TEXT NOT NULL, strategy TEXT NOT NULL, revision INTEGER NOT NULL,
                slot_ms INTEGER NOT NULL, observed_ms INTEGER NOT NULL, sample TEXT NOT NULL,
                grant_id TEXT NOT NULL, PRIMARY KEY(scope,strategy,revision,slot_ms),
                FOREIGN KEY(scope,strategy,revision) REFERENCES schedules(scope,strategy,revision))""")

            self._install_selection(db)
            self._install_journal(db)
            self._install_checkpoint(db)
            self._install_shared_observation_index(db)
            self._install_fixture_holds(db)
            self._install_source_validity(db)

    @staticmethod
    def _install_selection(db):
        db.execute("""CREATE TABLE selection (
            scope TEXT NOT NULL, strategy TEXT NOT NULL, revision INTEGER NOT NULL,
            PRIMARY KEY(scope,strategy),
            FOREIGN KEY(scope,strategy,revision) REFERENCES schedules(scope,strategy,revision))""")

    @staticmethod
    def _install_journal(db):
        db.execute("""CREATE TABLE rule_journal (
            scope TEXT NOT NULL, strategy TEXT NOT NULL, revision INTEGER NOT NULL,
            slot_ms INTEGER NOT NULL, inputs TEXT NOT NULL, trace TEXT NOT NULL,
            PRIMARY KEY(scope,strategy,revision,slot_ms),
            FOREIGN KEY(scope,strategy,revision,slot_ms) REFERENCES evidence(scope,strategy,revision,slot_ms))""")

    @staticmethod
    def _install_checkpoint(db):
        db.execute("""CREATE TABLE rule_checkpoint (
            scope TEXT NOT NULL, strategy TEXT NOT NULL, revision INTEGER NOT NULL,
            slot_ms INTEGER NOT NULL, state TEXT, binding TEXT,
            PRIMARY KEY(scope,strategy,revision),
            FOREIGN KEY(scope,strategy,revision,slot_ms)
                REFERENCES rule_journal(scope,strategy,revision,slot_ms),
            CHECK ((state IS NULL) = (binding IS NULL)))""")
    @staticmethod
    def _install_shared_observation_index(db):
        db.execute("""CREATE INDEX IF NOT EXISTS evidence_scope_observed
                      ON evidence(scope,observed_ms)""")

    @staticmethod
    def _install_fixture_holds(db):
        db.execute("""CREATE TABLE IF NOT EXISTS fixture_quantity_hold (
            scope TEXT NOT NULL, strategy TEXT NOT NULL, revision INTEGER NOT NULL,
            slot_ms INTEGER NOT NULL, field TEXT NOT NULL CHECK(field IN ('bid_qty','ask_qty')),
            units INTEGER NOT NULL CHECK(units>0 AND units<=1000000000000),
            PRIMARY KEY(scope,strategy,revision,slot_ms,field),
            FOREIGN KEY(scope,strategy,revision,slot_ms)
                REFERENCES rule_journal(scope,strategy,revision,slot_ms))""")
    @staticmethod
    def _install_source_validity(db):
        db.execute("""CREATE TABLE IF NOT EXISTS source_validity (
            scope TEXT NOT NULL, strategy TEXT NOT NULL, revision INTEGER NOT NULL,
            slot_ms INTEGER NOT NULL, valid_before_ms INTEGER, binding TEXT, proof_binding TEXT,
            PRIMARY KEY(scope,strategy,revision,slot_ms),
            FOREIGN KEY(scope,strategy,revision,slot_ms)
                REFERENCES evidence(scope,strategy,revision,slot_ms))""")
        if "binding" not in {row[1] for row in db.execute("PRAGMA table_info(source_validity)")}:
            # Do not invent a verified binding for v7 historical records.
            db.execute("ALTER TABLE source_validity ADD COLUMN binding TEXT")
        if "proof_binding" not in {row[1] for row in db.execute("PRAGMA table_info(source_validity)")}:
            # Historical v8 source bindings did not cover inputs or trace.
            # Preserve them, but never retroactively attest the old proof.
            db.execute("ALTER TABLE source_validity ADD COLUMN proof_binding TEXT")
        db.execute(f"PRAGMA user_version={_SCHEMA_VERSION}")

    @contextmanager
    def _tx(self, *, initialize=False, read=False):
        if self._read_only and not read:
            raise ScheduleError("Scheduler opened read-only")
        if self._pid != os.getpid():
            raise ScheduleError("Open scheduler in this process")
        try:
            mode = self._path.lstat().st_mode
            if not stat.S_ISREG(mode) or mode & 0o077:
                raise ScheduleError("Scheduler requires a private regular database")
            with closing(sqlite3.connect(self._path.as_uri() + ("?mode=ro" if read else "?mode=rw"), uri=True, timeout=3,
                                         isolation_level=None)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA foreign_keys=ON")
                if not read:
                    db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN" if read else "BEGIN IMMEDIATE")
                if not initialize and (db.execute("PRAGMA application_id").fetchone()[0],
                                       db.execute("PRAGMA user_version").fetchone()[0]) != (_APPLICATION_ID, _SCHEMA_VERSION):
                    raise ScheduleError("Not a scheduler database")
                yield db
                db.commit()
        except (sqlite3.Error, OSError) as exc:
            raise ScheduleError("Scheduler storage unavailable") from exc

    def set_enabled(self, enabled):
        """Install or retire this local process lease; no inherited grants."""
        if type(enabled) is not bool:
            raise ScheduleError("Expected boolean")
        with self._tx() as db:
            prior = db.execute("SELECT active_instance FROM control WHERE scope=?",
                               (self._scope,)).fetchone()
            active = self._instance if enabled else None
            if prior != (active,):
                db.execute("DELETE FROM selection WHERE scope=?", (self._scope,))
                db.execute("UPDATE grants SET revoked=1 WHERE scope=?", (self._scope,))
            db.execute("""INSERT INTO control VALUES(?,?,-1)
                ON CONFLICT(scope) DO UPDATE SET active_instance=excluded.active_instance""",
                (self._scope, active))

    def configure(self, schedule):
        if type(schedule) is not Schedule:
            raise ScheduleError("Expected a schedule")
        values = (schedule.market, schedule.spec_digest, schedule.first_ms, schedule.cutoff_ms,
                  schedule.interval_ms, schedule.max_age_ms)
        key = (self._scope, schedule.strategy, schedule.revision)
        with self._tx() as db:
            row = db.execute("""SELECT market,spec_digest,first_ms,cutoff_ms,interval_ms,max_age_ms
                FROM schedules WHERE (scope,strategy,revision)=(?,?,?)""", key).fetchone()
            if row is None:
                db.execute("INSERT INTO schedules VALUES(?,?,?,?,?,?,?,?,?)", (*key, *values))
            elif row != values:
                raise ScheduleError("Schedule revision conflict")

    def select(self, strategy, revision):
        """Select an immutable revision, or retire the selection with None."""
        key = (self._scope, _identifier(strategy))
        if revision is not None:
            _time(revision)
        with self._tx() as db:
            if db.execute("SELECT active_instance FROM control WHERE scope=?",
                          (self._scope,)).fetchone() != (self._instance,):
                raise ScheduleError("Scheduler disabled")
            prior = db.execute("SELECT revision FROM selection WHERE (scope,strategy)=(?,?)",
                               key).fetchone()
            if revision is None:
                db.execute("DELETE FROM selection WHERE (scope,strategy)=(?,?)", key)
            elif prior != (revision,):
                db.execute("""INSERT INTO selection VALUES(?,?,?)
                    ON CONFLICT(scope,strategy) DO UPDATE SET revision=excluded.revision""",
                    (*key, revision))
            if prior is not None and prior != (revision,):
                db.execute("UPDATE grants SET revoked=1 WHERE (scope,strategy)=(?,?)", key)

    @property
    def read_only(self):
        return self._read_only

    @property
    def scope(self):
        owner,account=self._scope.split(":",1)
        return {"owner":owner,"account":account}

    def fixture_status(self, *, strategy, revision):
        """Scoped local evaluation metadata; a lease is not proof of running H24."""
        key=(self._scope,_identifier(strategy),_time(revision))
        with self._tx(read=True) as db:
            configured=db.execute("SELECT 1 FROM schedules WHERE (scope,strategy,revision)=(?,?,?)",key).fetchone() is not None
            control=db.execute("SELECT active_instance,high_ms FROM control WHERE scope=?",(self._scope,)).fetchone()
            selection=db.execute("SELECT revision FROM selection WHERE (scope,strategy)=(?,?)",key[:2]).fetchone()
            count,revoked=db.execute("SELECT COUNT(*),COALESCE(SUM(revoked),0) FROM grants WHERE (scope,strategy,revision)=(?,?,?)",key).fetchone()
            last=db.execute("SELECT MAX(slot_ms) FROM evidence WHERE (scope,strategy,revision)=(?,?,?)",key).fetchone()[0]
        return {"strategy":strategy,"revision":revision,"configured":configured,
                "selection_matches":selection==(revision,),"fixture_lease_present":bool(control and control[0] is not None),
                "historical_high_ms":None if control is None or control[1]<0 else control[1],
                "recorded_grants":count,"recorded_revoked_grants":revoked,"grant_current_validity":"NOT_EVALUATED",
                "last_committed_fixture_slot_ms":last,"runtime_liveness":"NOT_VERIFIED","executable":False}

    def receipt(self, *, strategy, revision, slot_ms):
        """Read committed evidence in this scope without enabling the scheduler."""
        key = (self._scope, _identifier(strategy), _time(revision), _time(slot_ms))
        with self._tx(read=True) as db:
            row = db.execute("""SELECT e.observed_ms,e.sample,e.grant_id,v.valid_before_ms,v.binding,
                    j.inputs,j.trace,v.proof_binding
                FROM evidence e LEFT JOIN source_validity v USING(scope,strategy,revision,slot_ms)
                LEFT JOIN rule_journal j USING(scope,strategy,revision,slot_ms)
                WHERE (e.scope,e.strategy,e.revision,e.slot_ms)=(?,?,?,?)""", key).fetchone()
            if row is None:
                return None
            integrity = _proof_status(key, *row[:3], row[4], *row[5:])
            result = {"status": "HISTORICAL_SYNTHETIC", "strategy": strategy,
                    "revision": revision, "slot_ms": slot_ms, "observed_ms": row[0],
                    "sample": row[1], "executable": False,
                    "source_validity": _source_status(key, *row[:5]),
                    "evidence_integrity": integrity}
            if row[6] is not None and integrity != "INCONSISTENT":
                result["rule_trace"] = json.loads(row[6])
            return result

    def report_page(self, *, strategy, revision, after_ms=None, through_ms=None, limit=100):
        """Read the immutable terminal evidence log, never a dispatch queue.

        Pass the returned through_ms and next_after_ms for continuation.
        Each page is scoped to one strategy and immutable revision. The
        upper bound excludes subsequently admitted slots. No ack, delivery
        flag, grant or order descriptor is returned or mutated.
        """
        key = (self._scope, _identifier(strategy), _time(revision))
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ScheduleError("Invalid report page size")
        after = -1 if after_ms is None else _time(after_ms)
        if through_ms is not None:
            _time(through_ms)
        if after_ms is not None and (through_ms is None or after >= through_ms):
            raise ScheduleError("Invalid report continuation")
        with self._tx(read=True) as db:
            if through_ms is None:
                through_ms = db.execute("""SELECT MAX(slot_ms) FROM evidence
                    WHERE (scope,strategy,revision)=(?,?,?)""", key).fetchone()[0]
            elif db.execute("""SELECT 1 FROM evidence
                    WHERE (scope,strategy,revision,slot_ms)=(?,?,?,?)""",
                    (*key, through_ms)).fetchone() is None:
                raise ScheduleError("Unknown report boundary")
            rows = [] if through_ms is None else db.execute("""SELECT e.slot_ms,
                e.observed_ms,e.sample,j.inputs,j.trace,e.grant_id,v.valid_before_ms,v.binding,v.proof_binding FROM evidence e
                LEFT JOIN rule_journal j USING(scope,strategy,revision,slot_ms)
                LEFT JOIN source_validity v USING(scope,strategy,revision,slot_ms)
                WHERE (e.scope,e.strategy,e.revision)=(?,?,?)
                AND e.slot_ms>? AND e.slot_ms<=? ORDER BY e.slot_ms LIMIT ?""",
                (*key, after, through_ms, limit + 1)).fetchall()
            items = []
            for slot, observed, sample, inputs, trace, grant, expiry, binding, proof in rows[:limit]:
                integrity = _proof_status((*key,slot), observed, sample, grant, binding, inputs, trace, proof)
                record = {"status": "HISTORICAL_SYNTHETIC", "strategy": strategy,
                          "revision": revision, "slot_ms": slot, "observed_ms": observed,
                          "sample": sample, "executable": False,
                          "source_validity": _source_status((*key,slot), observed, sample,
                                                            grant, expiry, binding),
                          "evidence_integrity": integrity}
                if integrity == "INCONSISTENT":
                    items.append(record)
                    continue
                if (inputs is None) != (trace is None):
                    raise ScheduleError("Incomplete report evidence")
                if inputs is not None:
                    try:
                        decoded = json.loads(inputs)
                        if _quote_inputs(decoded) != inputs:
                            raise ScheduleError("Invalid historical input")
                        history = json.loads(trace)
                        if (type(history) is not dict or set(history) !=
                                {"selected_side", "examined", "deferred"}):
                            raise ScheduleError("Invalid historical trace")
                    except (ValueError, TypeError) as exc:
                        raise ScheduleError("Report evidence unavailable") from exc
                    record.update(synthetic_inputs=decoded, rule_trace=history)
                items.append(record)
            return {"through_ms": through_ms, "items": items,
                    "next_after_ms": items[-1]["slot_ms"] if len(rows) > limit else None,
                    "executable": False}

    def record_fixture_allocation(self, *, strategy, revision, grant_id,
                                  slot_ms, at_ms, field, units):
        """Allocate abstract fixture quantity, never currency or a position.

        This explicit, local test-only operation uses an already committed
        synthetic evaluation. It does not interpret a rule as an order.
        The source quantity is single-use per account, market, time and field.
        A hold has no release/dispatch path: it is terminal fixture evidence.
        """
        strategy, grant_id = _identifier(strategy), _identifier(grant_id)
        revision, slot_ms, at_ms = _time(revision), _time(slot_ms), _time(at_ms)
        if field not in ("bid_qty", "ask_qty") or type(units) is not int or not 1 <= units <= 10**12:
            raise ScheduleError("Invalid fixture allocation")
        key = (self._scope, strategy, revision, slot_ms)
        with self._tx() as db:
            gate = self._observe_clock(db, at_ms)
            if gate != "READY":
                return {"status": gate, "executable": False}
            if db.execute("""SELECT revision FROM selection
                WHERE (scope,strategy)=(?,?)""", key[:2]).fetchone() != (revision,):
                return {"status": "REVISION_NOT_SELECTED", "executable": False}
            grant = db.execute("""SELECT instance,expires_ms,revoked FROM grants
                WHERE (scope,id,strategy,revision)=(?,?,?,?)""",
                (self._scope, grant_id, strategy, revision)).fetchone()
            if grant is None or grant[0] != self._instance or at_ms >= grant[1] or grant[2]:
                return {"status": "GRANT_DENIED", "executable": False}
            row = db.execute("""SELECT s.market,s.cutoff_ms,s.interval_ms,s.max_age_ms,
                    e.observed_ms,e.sample,e.grant_id,j.inputs,v.valid_before_ms,v.binding,
                    j.trace,v.proof_binding
                FROM evidence e JOIN schedules s USING(scope,strategy,revision)
                JOIN rule_journal j USING(scope,strategy,revision,slot_ms)
                JOIN source_validity v USING(scope,strategy,revision,slot_ms)
                WHERE (scope,strategy,revision,slot_ms)=(?,?,?,?)""", key).fetchone()
            if row is None or row[6] != grant_id:
                return {"status": "FIXTURE_EVIDENCE_DENIED", "executable": False}
            market, cutoff, interval, max_age, observed, sample, _, inputs, expiry, binding, trace, proof = row
            if (_source_status(key, observed, sample, grant_id, expiry, binding)["status"] not in (
                    "BOUND", "EXPLICIT_NO_SOURCE_BOUND") or
                    _proof_status(key, observed, sample, grant_id, binding, inputs, trace, proof) != "BOUND"):
                return {"status": "FIXTURE_EVIDENCE_DENIED", "executable": False}
            if (not observed <= at_ms < min(cutoff, slot_ms + interval)
                    or at_ms - observed > max_age or expiry is not None and at_ms >= expiry):
                return {"status": "FIXTURE_EVIDENCE_STALE", "executable": False}
            try:
                values = json.loads(inputs)
                if _quote_inputs(values) != inputs or field not in values:
                    raise ScheduleError("Missing or invalid fixture capacity")
            except (ValueError, TypeError):
                return {"status": "FIXTURE_CAPACITY_UNKNOWN", "executable": False}
            # Older schemas may contain conflicting observations; do not
            # allocate from an ambiguous historical capacity.
            if not _shared_observation_agrees(db, self._scope, observed, market, sample, inputs, expiry):
                return {"status": "SHARED_OBSERVATION_CONFLICT", "executable": False}
            held, = db.execute("""SELECT COALESCE(SUM(h.units),0) FROM fixture_quantity_hold h
                JOIN evidence e USING(scope,strategy,revision,slot_ms)
                JOIN schedules s USING(scope,strategy,revision)
                WHERE h.scope=? AND e.observed_ms=? AND s.market=? AND h.field=?""",
                (self._scope, observed, market, field)).fetchone()
            prior = db.execute("""SELECT units FROM fixture_quantity_hold
                WHERE (scope,strategy,revision,slot_ms,field)=(?,?,?,?,?)""",
                (*key, field)).fetchone()
            capacity = values[field]
            if not 0 <= held <= capacity:
                raise ScheduleError("Broken fixture capacity invariant")
            if prior is not None and prior != (units,):
                return {"status": "FIXTURE_ALLOCATION_CONFLICT", "executable": False}
            if prior is None:
                if units > capacity - held:
                    return {"status": "FIXTURE_CAPACITY_EXHAUSTED", "executable": False}
                db.execute("INSERT INTO fixture_quantity_hold VALUES(?,?,?,?,?,?)",
                           (*key, field, units))
            return {"status": "RECORDED_FIXTURE_ALLOCATION", "strategy": strategy,
                    "revision": revision, "slot_ms": slot_ms, "field": field,
                    "units": units, "executable": False}

    def fixture_allocations(self, *, strategy, revision, slot_ms):
        """Historical per-strategy attribution; no current grant or activation."""
        key = (self._scope, _identifier(strategy), _time(revision), _time(slot_ms))
        with self._tx(read=True) as db:
            rows = db.execute("""SELECT field,units FROM fixture_quantity_hold
                WHERE (scope,strategy,revision,slot_ms)=(?,?,?,?) ORDER BY field""",
                key).fetchall()
            return {"status": "HISTORICAL_FIXTURE_ALLOCATIONS", "strategy": strategy,
                    "revision": revision, "slot_ms": slot_ms,
                    "items": [{"field": field, "units": units} for field, units in rows],
                    "executable": False}

    def grant(self, grant_id, *, strategy, revision, expires_ms):
        grant_id, strategy = _identifier(grant_id), _identifier(strategy)
        revision, expires_ms = _time(revision), _time(expires_ms)
        with self._tx() as db:
            if db.execute("SELECT active_instance FROM control WHERE scope=?",
                          (self._scope,)).fetchone() != (self._instance,):
                raise ScheduleError("Scheduler disabled")
            if db.execute("""SELECT 1 FROM grants WHERE scope=? AND id=?""",
                          (self._scope, grant_id)).fetchone():
                raise ScheduleError("Grant ID already used")
            if db.execute("SELECT revision FROM selection WHERE (scope,strategy)=(?,?)",
                          (self._scope, strategy)).fetchone() != (revision,):
                raise ScheduleError("Schedule revision not selected")
            db.execute("""INSERT INTO grants(scope,id,strategy,revision,instance,expires_ms)
                       VALUES(?,?,?,?,?,?)""",
                       (self._scope, grant_id, strategy, revision, self._instance, expires_ms))

    def revoke(self, grant_id):
        with self._tx() as db:
            return db.execute("UPDATE grants SET revoked=1 WHERE scope=? AND id=?",
                              (self._scope, _identifier(grant_id))).rowcount == 1

    def _observe_clock(self, db, at_ms):
        db.execute("INSERT OR IGNORE INTO control VALUES(?,NULL,-1)", (self._scope,))
        instance, high = db.execute("SELECT active_instance,high_ms FROM control WHERE scope=?",
                                    (self._scope,)).fetchone()
        if instance != self._instance:
            return "DISABLED"
        if at_ms < high:
            return "CLOCK_REGRESSION"
        db.execute("UPDATE control SET high_ms=? WHERE scope=?", (at_ms, self._scope))
        return "READY"

    def observe_clock(self, at_ms):
        """Fence a local cycle even when no synthetic observation is available."""
        with self._tx() as db:
            return self._observe_clock(db, _time(at_ms))

    def admit(self, *, strategy, revision, grant_id, at_ms, frame, recipe=None, quotes=None):
        """Check eligibility and persist at most one non-executable receipt."""
        strategy, grant_id = _identifier(strategy), _identifier(grant_id)
        revision, at_ms = _time(revision), _time(at_ms)
        if type(frame) is not SyntheticFrame:
            raise ScheduleError("Expected a synthetic frame")
        with self._tx() as db:
            clock_status = self._observe_clock(db, at_ms)
            if clock_status != "READY":
                return {"status": clock_status}
            key = (self._scope, strategy, revision)
            row = db.execute("""SELECT market,first_ms,cutoff_ms,interval_ms,max_age_ms,spec_digest
                FROM schedules WHERE (scope,strategy,revision)=(?,?,?)""", key).fetchone()
            if row is None:
                return {"status": "UNKNOWN_SCHEDULE"}
            market, first, cutoff, interval, max_age, spec_digest = row
            if not first <= at_ms < cutoff:
                return {"status": "OUTSIDE_WINDOW"}
            if db.execute("SELECT revision FROM selection WHERE (scope,strategy)=(?,?)",
                          (self._scope, strategy)).fetchone() != (revision,):
                return {"status": "REVISION_NOT_SELECTED"}
            grant = db.execute("""SELECT instance,expires_ms,revoked FROM grants
                WHERE (scope,id,strategy,revision)=(?,?,?,?)""",
                (self._scope, grant_id, strategy, revision)).fetchone()
            if grant is None or grant[0] != self._instance or at_ms >= grant[1] or grant[2]:
                return {"status": "GRANT_DENIED"}
            slot = first + ((at_ms - first) // interval) * interval
            if (frame.market != market or not slot <= frame.observed_ms <= at_ms
                    or at_ms - frame.observed_ms > max_age
                    or frame.valid_before_ms is not None and at_ms >= frame.valid_before_ms):
                return {"status": "FRAME_DENIED"}
            inputs = None
            if (recipe is None) != (quotes is None):
                return {"status": "RULE_INPUT_DENIED"}
            if recipe is not None:
                if frame.observed_ms >= 4_102_444_800_000:
                    return {"status": "RULE_INPUT_DENIED"}
                try:
                    market_id, branches = compile_replay_strategy(recipe)
                    if market_id != market or spec_digest != content_sha256(recipe):
                        return {"status": "RECIPE_MISMATCH"}
                    inputs = _quote_inputs(quotes)
                except (ValueError, TypeError, OverflowError):
                    return {"status": "RULE_INPUT_DENIED"}
            prior = db.execute("""SELECT e.observed_ms,e.sample,e.grant_id,j.inputs,j.trace,
                    v.slot_ms,v.valid_before_ms,v.binding,v.proof_binding
                FROM evidence e LEFT JOIN rule_journal j USING(scope,strategy,revision,slot_ms)
                LEFT JOIN source_validity v USING(scope,strategy,revision,slot_ms)
                WHERE (e.scope,e.strategy,e.revision,e.slot_ms)=(?,?,?,?)""", (*key, slot)).fetchone()
            identity = (frame.observed_ms, frame.sample_id, grant_id)
            trace = None
            if prior is not None:
                if (prior[:4] != (*identity, inputs) or prior[5:7] != (slot, frame.valid_before_ms)
                        or _source_status((*key,slot), *identity, prior[6], prior[7])["status"]
                            not in ("BOUND", "EXPLICIT_NO_SOURCE_BOUND")
                        or _proof_status((*key,slot), *identity, prior[7], prior[3], prior[4], prior[8])
                            != "BOUND"):
                    return {"status": "SLOT_ALREADY_RECORDED"}
                trace = prior[4]
            else:
                if inputs is not None:
                    # A fixture observation is a common fact across strategies.
                    # A contradictory sample at the same market/time must not
                    # establish a second, incompatible observation. This is
                    # evidence isolation, NOT liquidity or position allocation.
                    if not _shared_observation_agrees(db, self._scope, frame.observed_ms, market,
                                                      frame.sample_id, inputs, frame.valid_before_ms):
                        return {"status": "SHARED_OBSERVATION_CONFLICT"}
                tail = db.execute("""SELECT e.slot_ms,e.observed_ms,e.sample,e.grant_id,j.inputs,j.trace
                    FROM evidence e LEFT JOIN rule_journal j USING(scope,strategy,revision,slot_ms)
                    WHERE (e.scope,e.strategy,e.revision)=(?,?,?)
                    ORDER BY e.slot_ms DESC LIMIT 1""", key).fetchone()
                checkpoint = db.execute("""SELECT slot_ms,state,binding FROM rule_checkpoint
                    WHERE (scope,strategy,revision)=(?,?,?)""", key).fetchone()
                if inputs is None:
                    if checkpoint is not None or db.execute("""SELECT 1 FROM rule_journal
                        WHERE (scope,strategy,revision)=(?,?,?) LIMIT 1""", key).fetchone():
                        return {"status": "RULE_INPUT_REQUIRED"}
                else:
                    try:
                        stream = _restore_stream(db, key, spec_digest, branches, interval,
                                                 tail, checkpoint)
                        if tail is not None:
                            _break_gap(stream, tail[0], tail[1], slot, frame.observed_ms, interval)
                        trace = _trace(stream, frame.observed_ms, inputs)
                        state = json.dumps(stream.checkpoint(), sort_keys=True, separators=(",", ":"))
                        binding = _state_binding(key, spec_digest, (slot, *identity, inputs, trace), state)
                    except (ValueError, TypeError, ArithmeticError):
                        return {"status": "RULE_HISTORY_DENIED"}
                db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?)", (*key, slot, *identity))
                source_binding = _source_binding((*key,slot), *identity, frame.valid_before_ms)
                db.execute("INSERT INTO source_validity VALUES(?,?,?,?,?,?,?)",
                           (*key, slot, frame.valid_before_ms, source_binding,
                            _proof_binding((*key,slot), *identity, source_binding, inputs, trace)))
                if trace is not None:
                    db.execute("INSERT INTO rule_journal VALUES(?,?,?,?,?,?)",
                               (*key, slot, inputs, trace))
                    db.execute("""INSERT INTO rule_checkpoint VALUES(?,?,?,?,?,?)
                        ON CONFLICT(scope,strategy,revision) DO UPDATE SET
                        slot_ms=excluded.slot_ms,state=excluded.state,binding=excluded.binding""",
                        (*key, slot, state, binding))
            result = {"status": "ADMITTED_SYNTHETIC", "strategy": strategy, "revision": revision,
                      "slot_ms": slot, "sample": frame.sample_id, "executable": False}
            if trace is not None:
                result["rule_trace"] = json.loads(trace)
            return result


def _source_binding(key, observed, sample, grant, expiry):
    # Integrity consistency only, not a signature or adversarial tamper proof.
    return content_sha256(["scheduler-source-validity-v1", key, observed, sample, grant, expiry])


def _source_status(key, observed, sample, grant, expiry, binding):
    if binding is None:
        return {"status": "UNKNOWN_LEGACY_OR_MISSING"}
    try:
        if ((expiry is not None and _time(expiry) <= observed)
                or binding != _source_binding(key, observed, sample, grant, expiry)):
            raise ScheduleError("Inconsistent source validity")
    except (ValueError, TypeError):
        return {"status": "INCONSISTENT"}
    return ({"status": "EXPLICIT_NO_SOURCE_BOUND"} if expiry is None else
            {"status": "BOUND", "valid_before_ms": expiry})


def _proof_binding(key, observed, sample, grant, source_binding, inputs, trace):
    return content_sha256(["scheduler-evidence-v1", key, observed, sample, grant,
                           source_binding, inputs, trace])


def _proof_status(key, observed, sample, grant, source_binding, inputs, trace, proof):
    if proof is None:
        return "UNKNOWN_LEGACY_OR_MISSING"
    try:
        if ((inputs is None) != (trace is None) or
                proof != _proof_binding(key, observed, sample, grant, source_binding, inputs, trace)):
            return "INCONSISTENT"
    except (ValueError, TypeError):
        return "INCONSISTENT"
    return "BOUND"


def _shared_observation_agrees(db, scope, observed, market, sample, inputs, expiry):
    rows = db.execute("""SELECT e.strategy,e.revision,e.slot_ms,e.sample,e.grant_id,j.inputs,
                v.valid_before_ms,v.binding,j.trace,v.proof_binding
        FROM evidence e JOIN schedules s USING(scope,strategy,revision)
        LEFT JOIN rule_journal j USING(scope,strategy,revision,slot_ms)
        LEFT JOIN source_validity v USING(scope,strategy,revision,slot_ms)
        WHERE e.scope=? AND e.observed_ms=? AND s.market=?""", (scope, observed, market))
    for strategy, revision, slot, prior_sample, grant, prior_inputs, prior_expiry, binding, trace, proof in rows:
        identity = (scope, strategy, revision, slot)
        if _proof_status(identity, observed, prior_sample, grant, binding, prior_inputs, trace, proof) != "BOUND":
            return False
        if prior_inputs is None:
            continue  # verified plain receipt does not assert fixture quote capacity
        if ((prior_sample, prior_inputs, prior_expiry) != (sample, inputs, expiry)
                or _source_status((scope,strategy,revision,slot), observed, prior_sample,
                                  grant, prior_expiry, binding)["status"]
                    not in ("BOUND", "EXPLICIT_NO_SOURCE_BOUND")):
            return False
    return True


def _state_binding(key, digest, tail, state):
    # Detect accidental inconsistency of the local state and journal tail.
    # This digest is not a signature or protection against a malicious DB editor.
    return content_sha256(["scheduler-checkpoint-v1", key, digest, tail, state])


def _break_gap(stream, prev_slot, prev_observed, slot, observed, interval):
    if slot <= prev_slot or observed <= prev_observed:
        raise ScheduleError("Unordered rule history")
    if slot > prev_slot + interval:
        stream.advance({}, at=_EPOCH + timedelta(milliseconds=prev_observed + 1))


def _restore_stream(db, key, digest, branches, interval, tail, checkpoint):
    if tail is None:
        if checkpoint is not None:
            raise ScheduleError("Checkpoint without history")
        return OfflineRuleStream(branches)
    if (tail[4] is None or tail[5] is None or checkpoint is None or
            tail[0] != checkpoint[0]):
        raise ScheduleError("Incomplete checkpoint history")
    _, state, binding = checkpoint
    if state is not None:
        if binding != _state_binding(key, digest, tail, state):
            raise ScheduleError("Checkpoint tail mismatch")
        restored = json.loads(state)
        stream = OfflineRuleStream.from_checkpoint(branches, restored)
        if restored[0]["at"] != (_EPOCH + timedelta(milliseconds=tail[1])).isoformat():
            raise ScheduleError("Checkpoint observation mismatch")
        return stream

    # v3 migration only. Verify the complete bounded legacy prefix once.
    history = db.execute("""SELECT e.slot_ms,e.observed_ms,j.inputs,j.trace
        FROM evidence e LEFT JOIN rule_journal j USING(scope,strategy,revision,slot_ms)
        WHERE (e.scope,e.strategy,e.revision)=(?,?,?)
        ORDER BY e.slot_ms LIMIT ?""", (*key, _LEGACY_JOURNAL_ROWS + 1)).fetchall()
    if not history or len(history) > _LEGACY_JOURNAL_ROWS or history[-1][0] != tail[0]:
        raise ScheduleError("Legacy history is incomplete")
    stream = OfflineRuleStream(branches)
    previous = None
    for slot, observed, inputs, trace in history:
        if inputs is None:
            raise ScheduleError("Incomplete legacy rule history")
        if previous is not None:
            _break_gap(stream, *previous, slot, observed, interval)
        if _trace(stream, observed, inputs) != trace:
            raise ScheduleError("Historical rule trace differs")
        previous = (slot, observed)
    return stream


def _quote_inputs(quotes):
    if type(quotes) is not dict or set(quotes) - set(_FIELDS):
        raise ScheduleError("Unexpected synthetic quote fields")
    if any(type(n) is not int or not 0 <= n <= 10**12 for n in quotes.values()):
        raise ScheduleError("Invalid synthetic quote value")
    if {"bid_micros", "ask_micros"} <= quotes.keys() and quotes["bid_micros"] > quotes["ask_micros"]:
        raise ScheduleError("Crossed synthetic quote")
    return json.dumps(quotes, sort_keys=True, separators=(",", ":"))


def _trace(stream, observed, inputs):
    at = _EPOCH + timedelta(milliseconds=observed)
    quotes = json.loads(inputs)
    if {"bid_micros", "ask_micros"} <= quotes.keys():
        quotes["spread_micros"] = quotes["ask_micros"] - quotes["bid_micros"]
    # Do not export the action descriptor. Only the simulated branch trace
    # crosses the scheduler boundary, and it has no execution consumer.
    _, selected_side, examined, deferred = stream.advance(
        {name: Observation(v, at) for name, v in quotes.items()}, at=at)
    return json.dumps({"selected_side": selected_side, "examined": examined, "deferred": deferred},
                      sort_keys=True, separators=(",", ":"))
