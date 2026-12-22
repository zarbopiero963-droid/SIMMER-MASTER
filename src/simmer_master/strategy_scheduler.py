"""Private offline scheduling gate for synthetic observations; no dispatcher."""

import os
import re
import secrets
import sqlite3
import stat
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path


class ScheduleError(ValueError):
    pass


_APPLICATION_ID = 0x54314F46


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

    def __post_init__(self):
        _identifier(self.market)
        _identifier(self.sample_id)
        _time(self.observed_ms)


class OfflineScheduler:
    """One local synthetic namespace, obtained from a trusted caller.

    This gate records admission evidence, not a strategy evaluation, order,
    ledger entry, fill, or partially built dispatch operation.
    """

    def __init__(self, path, *, owner, account):
        self._scope = f"{_identifier(owner)}:{_identifier(account)}"
        self._path = Path(path).absolute()
        self._instance = secrets.token_hex(24)
        self._pid = os.getpid()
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
            if (app_id, version) == (_APPLICATION_ID, 2):
                return
            if (app_id, version) == (_APPLICATION_ID, 1):
                db.execute("UPDATE control SET active_instance=NULL")
                db.execute("UPDATE grants SET revoked=1")
                self._install_selection(db)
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

    @staticmethod
    def _install_selection(db):
        db.execute("""CREATE TABLE selection (
            scope TEXT NOT NULL, strategy TEXT NOT NULL, revision INTEGER NOT NULL,
            PRIMARY KEY(scope,strategy),
            FOREIGN KEY(scope,strategy,revision) REFERENCES schedules(scope,strategy,revision))""")
        db.execute("PRAGMA user_version=2")

    @contextmanager
    def _tx(self, *, initialize=False):
        if self._pid != os.getpid():
            raise ScheduleError("Open scheduler in this process")
        try:
            mode = self._path.lstat().st_mode
            if not stat.S_ISREG(mode) or mode & 0o077:
                raise ScheduleError("Scheduler requires a private regular database")
            with closing(sqlite3.connect(self._path.as_uri() + "?mode=rw", uri=True, timeout=3,
                                         isolation_level=None)) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                if not initialize and (db.execute("PRAGMA application_id").fetchone()[0],
                                       db.execute("PRAGMA user_version").fetchone()[0]) != (_APPLICATION_ID, 2):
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

    def receipt(self, *, strategy, revision, slot_ms):
        """Read committed evidence in this scope without enabling the scheduler."""
        key = (self._scope, _identifier(strategy), _time(revision), _time(slot_ms))
        with self._tx() as db:
            row = db.execute("""SELECT observed_ms,sample FROM evidence
                WHERE (scope,strategy,revision,slot_ms)=(?,?,?,?)""", key).fetchone()
            if row is None:
                return None
            return {"status": "HISTORICAL_SYNTHETIC", "strategy": strategy,
                    "revision": revision, "slot_ms": slot_ms, "observed_ms": row[0],
                    "sample": row[1], "executable": False}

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

    def admit(self, *, strategy, revision, grant_id, at_ms, frame):
        """Check eligibility and persist at most one non-executable receipt."""
        strategy, grant_id = _identifier(strategy), _identifier(grant_id)
        revision, at_ms = _time(revision), _time(at_ms)
        if type(frame) is not SyntheticFrame:
            raise ScheduleError("Expected a synthetic frame")
        with self._tx() as db:
            db.execute("INSERT OR IGNORE INTO control VALUES(?,NULL,-1)", (self._scope,))
            instance, high = db.execute("SELECT active_instance,high_ms FROM control WHERE scope=?",
                                        (self._scope,)).fetchone()
            if instance != self._instance:
                return {"status": "DISABLED"}
            if at_ms < high:
                return {"status": "CLOCK_REGRESSION"}
            db.execute("UPDATE control SET high_ms=? WHERE scope=?", (at_ms, self._scope))
            key = (self._scope, strategy, revision)
            row = db.execute("""SELECT market,first_ms,cutoff_ms,interval_ms,max_age_ms
                FROM schedules WHERE (scope,strategy,revision)=(?,?,?)""", key).fetchone()
            if row is None:
                return {"status": "UNKNOWN_SCHEDULE"}
            market, first, cutoff, interval, max_age = row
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
            if frame.market != market or not slot <= frame.observed_ms <= at_ms or at_ms - frame.observed_ms > max_age:
                return {"status": "FRAME_DENIED"}
            prior = db.execute("""SELECT observed_ms,sample,grant_id FROM evidence
                WHERE (scope,strategy,revision,slot_ms)=(?,?,?,?)""", (*key, slot)).fetchone()
            identity = (frame.observed_ms, frame.sample_id, grant_id)
            if prior is not None and prior != identity:
                return {"status": "SLOT_ALREADY_RECORDED"}
            if prior is None:
                db.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?)", (*key, slot, *identity))
            return {"status": "ADMITTED_SYNTHETIC", "strategy": strategy, "revision": revision,
                    "slot_ms": slot, "sample": frame.sample_id, "executable": False}
