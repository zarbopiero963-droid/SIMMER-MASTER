"""Lossless rollback into a separate private state directory after quiescence."""
from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from .replay_worker import DB, SHA, ReplayWorker, file, journal_capacity, private, scalar, schema_version

MAX_SNAPSHOT = 32 * 1024 * 1024


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def temporary(root):
    path = root / (uuid4().hex + ".tmp")
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
    os.close(fd)
    return path


def publish(path, target):
    with path.open("r+b") as handle:
        os.fsync(handle.fileno())
    # Same private directory/filesystem: atomic creation, never overwrite.
    os.link(path, target)
    if os.name != "nt":
        fd = os.open(target.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def state(db):
    result = db.execute("SELECT paused,plan,build,watermark FROM state").fetchone()
    if not result or result[0] != 1 or not result[1] or not result[2]:
        raise ValueError("Pause the pinned offline worker before backup or rollback")
    return (*result, journal_capacity(db))


def snapshot(worker, directory):
    root = private(directory)
    temp = temporary(root)
    final = root / (temp.stem + ".sqlite3")
    try:
        with closing(sqlite3.connect(temp)) as dst, worker.connect() as src:
            src.execute("BEGIN")
            state(src)
            src.backup(dst)
            if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise ValueError("Snapshot integrity check failed")
        if not 0 < temp.stat().st_size <= MAX_SNAPSHOT:
            raise ValueError("Snapshot exceeds limit")
        sha = digest(temp)
        publish(temp, final)
        return final, sha
    finally:
        temp.unlink(missing_ok=True)


def restore(worker, source, expected_sha, directory, build):
    """Compare complete receipts with the quiesced journal; reject stale backups."""
    scalar(expected_sha, SHA)
    scalar(build, SHA)
    root = private(directory)
    if any(root.iterdir()):
        raise ValueError("Restore requires a new empty directory")
    temp = temporary(root)
    try:
        source = Path(source)
        file(source)
        with temp.open("wb") as target, source.open("rb") as data:
            copied = 0
            while chunk := data.read(256 * 1024):
                copied += len(chunk)
                if copied > MAX_SNAPSHOT:
                    raise ValueError("Snapshot exceeds limit")
                target.write(chunk)
        if digest(temp) != expected_sha:
            raise ValueError("Snapshot digest mismatch")
        with worker.connect(write=True) as current, closing(sqlite3.connect(temp)) as backup:
            backup.execute("PRAGMA trusted_schema=OFF")
            if (schema_version(backup) not in (1, 2)
                    or backup.execute("PRAGMA quick_check").fetchall() != [("ok",)]
                    or state(backup) != state(current)):
                raise ValueError("Snapshot is stale or incompatible")
            rows = "SELECT job,slot,digest FROM schedule ORDER BY job,slot"
            if backup.execute(rows).fetchall() != current.execute(rows).fetchall():
                raise ValueError("Snapshot would lose receipts")
            with backup:
                backup.execute("UPDATE state SET build=?,heartbeat=0", (build,))
            publish(temp, root / DB)
    finally:
        temp.unlink(missing_ok=True)
    return ReplayWorker(root)


def resume_handoff(worker, plan, build, handoff, expected_sha, fence):
    """Resume a restored offline worker after an operator-verified source stop.

    The supervisor observation and expected SHA must travel out of band.
    This is not a distributed lock or protection against a dishonest operator.
    """
    scalar(expected_sha, SHA)
    if (digest(handoff) != expected_sha or fence != {
        "handoff_sha256": expected_sha,
        "active_state": "inactive", "main_pid": 0, "unit_state": "masked",
        "restart_denied": True,
    }):
        raise ValueError("Source fencing not verified")
    worker.resume(plan, build)
