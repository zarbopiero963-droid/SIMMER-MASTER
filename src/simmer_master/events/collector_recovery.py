"""Private, single-writer collector fences; no persisted market values."""
from contextlib import contextmanager
from datetime import datetime
import fcntl
import json
import os
import sqlite3
import stat

from .collector import Collector, Frame, Stream, _utc
from ..storage.journal import private_dir, verify_files

_DB = "collector.sqlite3"
_LOCK = "collector.lock"
_VERSION = 1
_MAX = 2**63 - 1


class RecoveryError(RuntimeError):
    """The local collector cannot establish checkpoint integrity."""


def _key(stream):
    if not isinstance(stream, Stream):
        raise ValueError("Explicit scoped stream required")
    profile = stream.market.profile
    return json.dumps([profile.provider, profile.environment.value, stream.market.native_id,
                       stream.feed, stream.transport.value], separators=(",", ":"))


class RestartableCollector(Collector):
    """Use only through open_collector; never rehydrate old market values."""

    def __init__(self, db, *, max_age, capacity, checkpoint_limit):
        super().__init__(max_age=max_age, capacity=capacity)
        self._db = db
        self._limit = checkpoint_limit
        self._failed = False
        self._epochs = {}
        self._restart = {}

    def _healthy(self):
        if self._failed:
            raise RecoveryError("Collector checkpoint unavailable")

    def _load(self, stream):
        try:
            row = self._db.execute("SELECT epoch, seq, high FROM fences WHERE scope=?",
                                   (_key(stream),)).fetchone()
            if row is None:
                return None
            epoch, seq, raw = row
            if type(epoch) is not int or epoch < 1 or type(seq) is not int or seq < -1:
                raise ValueError("Invalid fence")
            high = _utc(datetime.fromisoformat(raw)) if raw is not None else None
            if seq >= 0 and high is None:
                raise ValueError("Missing time fence")
            return epoch, seq, high
        except (ValueError, TypeError, sqlite3.Error) as exc:
            self._failed = True
            raise RecoveryError("Collector checkpoint unavailable") from exc

    def _save(self, stream, epoch, seq, high):
        try:
            with self._db:
                self._db.execute(
                    "INSERT INTO fences(scope,epoch,seq,high) VALUES(?,?,?,?) "
                    "ON CONFLICT(scope) DO UPDATE SET epoch=excluded.epoch,"
                    "seq=excluded.seq,high=excluded.high",
                    (_key(stream), epoch, seq, high.isoformat() if high is not None else None))
        except sqlite3.Error as exc:
            self._failed = True
            raise RecoveryError("Collector checkpoint commit failed") from exc

    def subscribe(self, stream):
        with self._lock:
            self._healthy()
            if stream in self._streams:
                return super().subscribe(stream)
            row = self._load(stream)
            if row is None and self._db.execute("SELECT count(*) FROM fences").fetchone()[0] >= self._limit:
                raise RecoveryError("Collector checkpoint capacity reached")
            generation = super().subscribe(stream)
            state = self._streams[stream]
            if row is None:
                self._save(stream, 1, -1, None)
                self._epochs[stream] = 1
            else:
                epoch, seq, high = row
                self._epochs[stream] = epoch
                self._restart[stream] = seq
                state.watermark = seq
                state.local_time_high = state.clock_floor = high
                state.status = "awaiting_recovery_snapshot"
            return generation

    def epoch(self, stream):
        with self._lock:
            self._healthy()
            self._state(stream)
            return self._epochs[stream]

    def rotate(self, stream, *, generation, now):
        """Explicit adapter-authorized sequence reset; start a fresh snapshot fence."""
        now = _utc(now)
        with self._lock:
            self._healthy()
            active = self._active(stream, generation)
            if active is None:
                return None
            if not self._observe_time(active, now):
                raise RecoveryError("Cannot rotate during clock regression")
            epoch = self._epochs[stream] + 1
            if epoch > _MAX:
                raise RecoveryError("Collector epoch overflow")
            self._save(stream, epoch, -1, now)
            super().unsubscribe(stream, generation=generation)
            self._epochs.pop(stream)
            self._restart.pop(stream, None)
            return self.subscribe(stream)

    def unsubscribe(self, stream, *, generation):
        with self._lock:
            self._healthy()
            if not super().unsubscribe(stream, generation=generation):
                return False
            self._epochs.pop(stream)
            self._restart.pop(stream, None)
            return True

    def disconnect(self, stream, *, generation):
        with self._lock:
            self._healthy()
            state = self._active(stream, generation)
            if state is None:
                return False
            state.generation = object()
            state.status = "disconnected"
            self._restart[stream] = state.watermark
            state.clock_floor = state.local_time_high
            return True

    def ingest(self, frame, *, generation, received_at):
        if not isinstance(frame, Frame) or frame.sequence > _MAX:
            raise ValueError("Invalid checkpoint frame")
        with self._lock:
            self._healthy()
            state = self._active(frame.stream, generation)
            if state is None:
                return "wrong_subscription"
            prior = self._restart.get(frame.stream)
            if prior is not None and frame.sequence <= prior:
                self._observe_time(state, _utc(received_at))
                result = "replayed_checkpoint"
            else:
                result = super().ingest(frame, generation=generation, received_at=received_at)
                if result == "accepted":
                    self._restart.pop(frame.stream, None)
            self._save(frame.stream, self._epochs[frame.stream], state.watermark, state.local_time_high)
            return result

    def read(self, stream, *, now):
        with self._lock:
            self._healthy()
            view = super().read(stream, now=now)
            state = self._state(stream)
            self._save(stream, self._epochs[stream], state.watermark, state.local_time_high)
            return view


@contextmanager
def open_collector(directory, *, max_age, capacity=256, checkpoint_limit=4096, initialize=False):
    """Bind the collector lifetime to a nonblocking, exclusive process lock."""
    if type(checkpoint_limit) is not int or checkpoint_limit < 1:
        raise ValueError("Positive checkpoint limit required")
    root = private_dir(directory)
    path = root / _DB
    if initialize and (path.exists() or path.is_symlink()):
        raise RecoveryError("Collector database already exists")
    flags = os.O_RDWR | os.O_NOFOLLOW | (os.O_CREAT | os.O_EXCL if initialize else 0)
    try:
        lease = os.open(root / _LOCK, flags, 0o600)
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
                           "epoch INTEGER NOT NULL, seq INTEGER NOT NULL, high TEXT) STRICT")
                db.execute(f"PRAGMA user_version={_VERSION}")
            dir_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
        if (db.execute("PRAGMA user_version").fetchone() != (_VERSION,)
                or db.execute("PRAGMA quick_check").fetchall() != [("ok",)]
                or [row[1] for row in db.execute("PRAGMA table_info(fences)")] !=
                ["scope", "epoch", "seq", "high"]):
            raise RecoveryError("Invalid collector checkpoint")
        collector = RestartableCollector(db, max_age=max_age, capacity=capacity,
                                         checkpoint_limit=checkpoint_limit)
        yield collector
    except (OSError, sqlite3.Error) as exc:
        raise RecoveryError("Collector checkpoint unavailable") from exc
    finally:
        if collector is not None:
            with collector._lock:
                collector._failed = True
        if db is not None:
            db.close()
        os.close(lease)
