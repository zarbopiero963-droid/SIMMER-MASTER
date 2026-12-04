"""Consistent SQLite snapshot and digest-bound restore into a fresh private directory."""
from contextlib import closing
import hashlib
import os
import sqlite3
from pathlib import Path
from uuid import uuid4

from .journal import DB, HEX, Journal, JournalDenied, RESTORED_INSPECTION, match, private_dir, verify_state


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def publish_verified(tmp, final):
    with tmp.open("rb") as stream:
        os.fsync(stream.fileno())
    # No replacement of an existing snapshot or DB, including a symlink.
    os.link(tmp, final)
    tmp.unlink()
    fd = os.open(final.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def snapshot(journal, directory):
    root = private_dir(directory)
    nonce = uuid4().hex
    tmp, final = root / (nonce + ".tmp"), root / (nonce + ".sqlite3")
    tmp.touch(mode=0o600, exist_ok=False)
    try:
        with closing(sqlite3.connect(tmp)) as target, journal.connect(write=False) as src:
            src.backup(target)
            target.execute("PRAGMA journal_mode=DELETE")
            verify_state(target)
        sha = digest(tmp)
        publish_verified(tmp, final)
        return final, sha
    finally:
        tmp.unlink(missing_ok=True)


def restore(snapshot_file: Path, sha256, directory, scope):
    match(HEX, sha256)
    root = private_dir(directory)
    if any(root.iterdir()):
        raise JournalDenied("Restore requires a fresh empty directory")
    tmp = root / (uuid4().hex + ".tmp")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as target, Path(snapshot_file).open("rb") as source:
            while chunk := source.read(1024 * 1024):
                target.write(chunk)
        if digest(tmp) != sha256:
            raise JournalDenied("Snapshot checksum mismatch")
        with closing(sqlite3.connect(tmp.as_uri() + "?mode=ro&immutable=1", uri=True)) as conn:
            conn.execute("PRAGMA trusted_schema=OFF")
            verify_state(conn)
        # A digest proves byte integrity, not freshness. Persist the inspection
        # fence in SQLite itself before publishing; a stale PREPARED snapshot
        # can never re-arm a consumed send attempt through the supported API.
        with closing(sqlite3.connect(tmp.as_uri() + "?mode=rw", uri=True)) as conn:
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute(f"PRAGMA application_id={RESTORED_INSPECTION}")
            verify_state(conn)
        publish_verified(tmp, root / DB)
        return Journal(root, scope)
    finally:
        tmp.unlink(missing_ok=True)
