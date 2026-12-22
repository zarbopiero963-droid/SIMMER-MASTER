"""Private, single-writer collector fences; no persisted market values."""
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime
import fcntl
import json
import os
import sqlite3
import stat
from threading import Lock

from .collector import Collector, Frame, Stream, _utc
from ..storage.journal import JournalDenied, private_dir, verify_files

_DB = "collector.sqlite3"
_LOCK = "collector.lock"
_VERSION = 2
_CLEAN, _UNKNOWN, _GAP = "no_gap_observed", "unknown", "gap_observed"
_LEASES = set()
_LEASE_LOCK = Lock()


def _fork_child():
    # The inherited descriptors refer to the SAME open-file description.
    # Close copies without LOCK_UN, which would unlock the parent's lease.
    try:
        for fd in _LEASES:
            os.close(fd)
        _LEASES.clear()
    finally:
        _LEASE_LOCK.release()


os.register_at_fork(before=_LEASE_LOCK.acquire, after_in_parent=_LEASE_LOCK.release,
                    after_in_child=_fork_child)

_MAX = 2**63 - 1


class RecoveryError(RuntimeError):
    """The local collector cannot establish checkpoint integrity."""


def _key(stream):
    if not isinstance(stream, Stream):
        raise ValueError("Explicit scoped stream required")
    profile = stream.market.profile
    return json.dumps([profile.provider, profile.environment.value, stream.market.native_id,
                       stream.feed, stream.transport.value], separators=(",", ":"))


def _validated_fence(epoch, seq, raw, diag):
    if (type(epoch) is not int or epoch < 1 or type(seq) is not int or seq < -1
            or diag not in {_CLEAN, _UNKNOWN, _GAP}):
        raise ValueError("Invalid fence")
    high = _utc(datetime.fromisoformat(raw)) if raw is not None else None
    if seq >= 0 and high is None:
        raise ValueError("Missing time fence")
    return epoch, seq, high, diag


class RestartableCollector(Collector):
    """Use only through open_collector; never rehydrate old market values."""

    def __init__(self, db, *, max_age, capacity, checkpoint_limit):
        super().__init__(max_age=max_age, capacity=capacity)
        self._db = db
        self._limit = checkpoint_limit
        self._failed = False
        self._owner = os.getpid()
        self._continuity = {}
        self._epochs = {}
        self._restart = {}

    def _process(self):
        if os.getpid() != self._owner:
            raise RecoveryError("Collector belongs to another process")

    def _healthy(self):
        if self._failed:
            raise RecoveryError("Collector checkpoint unavailable")

    def _load(self, stream):
        try:
            row = self._db.execute("SELECT epoch, seq, high, continuity FROM fences WHERE scope=?",
                                   (_key(stream),)).fetchone()
            if row is None:
                return None
            return _validated_fence(*row)
        except (ValueError, TypeError, sqlite3.Error) as exc:
            self._failed = True
            raise RecoveryError("Collector checkpoint unavailable") from exc

    def _save(self, stream, epoch, seq, high, diag=None):
        try:
            with self._db:
                self._db.execute(
                    "INSERT INTO fences(scope,epoch,seq,high,continuity) VALUES(?,?,?,?,?) "
                    "ON CONFLICT(scope) DO UPDATE SET epoch=excluded.epoch,"
                    "seq=excluded.seq,high=excluded.high,continuity=excluded.continuity",
                    (_key(stream), epoch, seq, high.isoformat() if high is not None else None,
                     self._continuity[stream] if diag is None else diag))
        except sqlite3.Error as exc:
            self._failed = True
            raise RecoveryError("Collector checkpoint commit failed") from exc

    def subscribe(self, stream):
        self._process()
        with self._lock:
            self._healthy()
            if stream in self._streams:
                return super().subscribe(stream)
            row = self._load(stream)
            if row is None:
                try:
                    count = self._db.execute("SELECT count(*) FROM fences").fetchone()[0]
                except sqlite3.Error as exc:
                    self._failed = True
                    raise RecoveryError("Collector checkpoint unavailable") from exc
                if count >= self._limit:
                    raise RecoveryError("Collector checkpoint capacity reached")
            generation = super().subscribe(stream)
            state = self._streams[stream]
            if row is None:
                self._continuity[stream] = _CLEAN
                self._save(stream, 1, -1, None)
                self._epochs[stream] = 1
            else:
                epoch, seq, high, diag = row
                self._continuity[stream] = _GAP if diag == _GAP else _UNKNOWN
                self._save(stream, epoch, seq, high)
                self._epochs[stream] = epoch
                self._restart[stream] = seq
                state.watermark = seq
                state.local_time_high = state.clock_floor = high
                state.status = "awaiting_recovery_snapshot"
            return generation

    def epoch(self, stream):
        self._process()
        with self._lock:
            self._healthy()
            self._state(stream)
            return self._epochs[stream]

    def _mark_uncertain(self, stream, state):
        # A fresh snapshot may clear the immediate condition but cannot
        # reconstruct continuity through a conflict, clock fault or overflow.
        if (state.status in {"conflict", "clock_error", "overflow"} and
                self._continuity[stream] != _GAP):
            self._continuity[stream] = _UNKNOWN

    def rotate(self, stream, *, generation, now):
        """Explicit adapter-authorized sequence reset; start a fresh snapshot fence."""
        now = _utc(now)
        self._process()
        with self._lock:
            self._healthy()
            active = self._active(stream, generation)
            if active is None:
                return None
            if not self._observe_time(active, now):
                self._mark_uncertain(stream, active)
                self._save(stream, self._epochs[stream], active.watermark, active.local_time_high)
                raise RecoveryError("Cannot rotate during clock regression")
            epoch = self._epochs[stream] + 1
            if epoch > _MAX:
                raise RecoveryError("Collector epoch overflow")
            self._save(stream, epoch, -1, now, _GAP if self._continuity[stream] == _GAP else _UNKNOWN)
            super().unsubscribe(stream, generation=generation)
            self._continuity.pop(stream)
            self._epochs.pop(stream)
            self._restart.pop(stream, None)
            return self.subscribe(stream)

    def unsubscribe(self, stream, *, generation):
        self._process()
        with self._lock:
            self._healthy()
            if not super().unsubscribe(stream, generation=generation):
                return False
            self._continuity.pop(stream)
            self._epochs.pop(stream)
            self._restart.pop(stream, None)
            return True

    def disconnect(self, stream, *, generation):
        self._process()
        with self._lock:
            self._healthy()
            state = self._active(stream, generation)
            if state is None:
                return False
            state.generation = object()
            state.status = "disconnected"
            self._restart[stream] = state.watermark
            state.clock_floor = state.local_time_high
            if self._continuity[stream] != _GAP:
                self._continuity[stream] = _UNKNOWN
            self._save(stream, self._epochs[stream], state.watermark, state.local_time_high)
            return True

    def ingest(self, frame, *, generation, received_at):
        if not isinstance(frame, Frame) or frame.sequence > _MAX:
            raise ValueError("Invalid checkpoint frame")
        self._process()
        with self._lock:
            self._healthy()
            state = self._active(frame.stream, generation)
            if state is None:
                return "wrong_subscription"
            prior = self._restart.get(frame.stream)
            previous_watermark = state.watermark
            if prior is not None and frame.sequence <= prior:
                self._observe_time(state, _utc(received_at))
                result = "replayed_checkpoint"
            else:
                result = super().ingest(frame, generation=generation, received_at=received_at)
                if result == "accepted":
                    self._restart.pop(frame.stream, None)
            if (result == "gap" or state.status == "gap"
                    or previous_watermark >= 0 and frame.sequence > previous_watermark + 1):
                self._continuity[frame.stream] = _GAP
            self._mark_uncertain(frame.stream, state)
            self._save(frame.stream, self._epochs[frame.stream], state.watermark, state.local_time_high)
            return result

    def read(self, stream, *, now):
        self._process()
        with self._lock:
            self._healthy()
            view = super().read(stream, now=now)
            state = self._state(stream)
            self._mark_uncertain(stream, state)
            self._save(stream, self._epochs[stream], state.watermark, state.local_time_high)
            return replace(view, continuity=self._continuity[stream])


@contextmanager
def open_collector(directory, *, max_age, capacity=256, checkpoint_limit=4096, initialize=False):
    """Bind the collector lifetime to a nonblocking, exclusive process lock."""
    if type(checkpoint_limit) is not int or checkpoint_limit < 1:
        raise ValueError("Positive checkpoint limit required")
    owner = os.getpid()
    try:
        root = private_dir(directory)
    except (OSError, JournalDenied) as exc:
        raise RecoveryError("Collector directory unavailable") from exc
    path = root / _DB
    if initialize and (path.exists() or path.is_symlink()):
        raise RecoveryError("Collector database already exists")
    flags = os.O_RDWR | os.O_NOFOLLOW | (os.O_CREAT | os.O_EXCL if initialize else 0)
    try:
        with _LEASE_LOCK:
            lease = os.open(root / _LOCK, flags, 0o600)
            _LEASES.add(lease)
    except OSError as exc:
        raise RecoveryError("Collector lock unavailable") from exc
    db = collector = None
    try:
        info = os.fstat(lease)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_mode & 0o077:
            raise RecoveryError("Unsafe collector lock")
        try:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RecoveryError("Collector writer already active") from exc
        verify_files(root, _DB)
        if initialize:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
        db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, check_same_thread=False)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        if initialize:
            with db:
                db.execute("CREATE TABLE fences(scope TEXT PRIMARY KEY NOT NULL, "
                           "epoch INTEGER NOT NULL, seq INTEGER NOT NULL, high TEXT, continuity TEXT NOT NULL) STRICT")
                db.execute(f"PRAGMA user_version={_VERSION}")
            dir_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        if (db.execute("PRAGMA user_version").fetchone() != (_VERSION,)
                or db.execute("PRAGMA quick_check").fetchall() != [("ok",)]
                or [row[1] for row in db.execute("PRAGMA table_info(fences)")] !=
                ["scope", "epoch", "seq", "high", "continuity"]):
            raise RecoveryError("Invalid collector checkpoint")
        rows = db.execute("SELECT scope,epoch,seq,high,continuity FROM fences LIMIT ?",
                          (checkpoint_limit + 1,)).fetchall()
        if len(rows) > checkpoint_limit:
            raise RecoveryError("Collector checkpoint capacity exceeded")
        for encoded, *row in rows:
            scope = json.loads(encoded)
            if (not isinstance(scope, list) or len(scope) != 5
                    or any(type(component) is not str or not component for component in scope)
                    or json.dumps(scope, separators=(",", ":")) != encoded):
                raise RecoveryError("Invalid collector checkpoint scope")
            _validated_fence(*row)
        collector = RestartableCollector(db, max_age=max_age, capacity=capacity,
                                         checkpoint_limit=checkpoint_limit)
    except (OSError, JournalDenied, sqlite3.Error, ValueError, TypeError) as exc:
        raise RecoveryError("Collector checkpoint unavailable") from exc
    else:
        yield collector
    finally:
        if os.getpid() == owner:
            try:
                if collector is not None:
                    with collector._lock:
                        collector._failed = True
                if db is not None:
                    db.close()
            finally:
                with _LEASE_LOCK:
                    _LEASES.remove(lease)
                    os.close(lease)
