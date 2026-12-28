"""Copies of the PAPER ledgers of the H24 program: made while it runs, checked, and never restored over existing data.

Local files only: no network, credential or order.
"""
from __future__ import annotations

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile

from .execution.paper import _DB, PaperLedger
from .storage.journal import private_dir, verify_files
from .strategy_paper import PaperStrategyEngine

_MANIFEST = "manifest.json"
_POLICY = ("account", "provider", "opening_cash", "fee_rate", "freshness_ms")


class BackupError(ValueError):
    """Fixed diagnostics only."""


def _ledger(root, row, *, create=False):
    settings = dict(mode="PAPER", **{name: row[name] for name in _POLICY[2:]})
    return PaperLedger(root, row["account"], **settings) if create else PaperLedger.open_existing(root, row["account"], **settings)


def _checksum(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _sync(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _check(root, row):
    """Accounts and receipts of a copy must add up, as they must for the program itself."""
    ledger = _ledger(root, row, create=True)
    engine = PaperStrategyEngine(ledger)
    ledger.audit()
    with ledger._connect() as con:
        return engine, con.execute("SELECT coalesce(max(seq),0) FROM ps_events").fetchone()[0]


def _publish(scratch, target):
    """Everything is on disk before the name appears; a name already there is never replaced."""
    for folder, _, files in os.walk(scratch, topdown=False):
        for name in files:
            _sync(Path(folder) / name)
        _sync(folder)
    if os.path.lexists(target):
        raise BackupError("DESTINATION_EXISTS")
    os.rename(scratch, target)
    _sync(target.parent)


def backup(config, destination, *, now_ms):
    """A consistent copy of every account in a new private folder; the program may be running meanwhile."""
    target = Path(destination).absolute()
    parent = private_dir(target.parent)
    if os.path.lexists(target):
        raise BackupError("DESTINATION_EXISTS")
    scratch = Path(tempfile.mkdtemp(prefix=".paper-backup-", dir=parent))
    try:
        accounts = []
        for row in config["accounts"]:
            source = _ledger(config["root"], row)
            copy = scratch / source.path.name
            copy.mkdir(mode=0o700)
            os.close(os.open(copy / _DB, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            with closing(sqlite3.connect((source.path / _DB).as_uri() + "?mode=ro", uri=True, timeout=5)) as old, \
                    closing(sqlite3.connect(copy / _DB)) as new:
                old.backup(new)  # one step: one moment of the ledger, whoever writes waits
            _, events = _check(scratch, row)
            accounts.append({name: row[name] for name in _POLICY} | {"events": events, "sha256": _checksum(copy / _DB)})
        with open(os.open(scratch / _MANIFEST, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
            json.dump({"version": 1, "mode": "PAPER", "created_ms": now_ms, "accounts": accounts}, stream, indent=2)
        _publish(scratch, target)
    except BaseException:
        shutil.rmtree(scratch, ignore_errors=True)
        raise
    return {"created_ms": now_ms, "accounts": accounts}


def restore(config, source, *, now_ms):
    """Put a copy in the place of ledgers that do not exist. The program then asks for recover, as after a crash.

    The caller must hold the lock of the program.
    """
    source, root = private_dir(source), private_dir(config["root"])
    try:
        manifest = json.loads((source / _MANIFEST).read_bytes())
        known = {row["account"]: row for row in manifest["accounts"]}
        good = manifest["version"] == 1 and manifest["mode"] == "PAPER" and len(known) == len(manifest["accounts"])
    except (OSError, ValueError, KeyError, TypeError):
        raise BackupError("BACKUP_INVALID") from None
    rows = config["accounts"]
    if not good or set(known) != {row["account"] for row in rows} or any(
            known[row["account"]].get(name) != row[name] for row in rows for name in _POLICY):
        raise BackupError("BACKUP_OF_ANOTHER_CONFIGURATION")
    scratch = Path(tempfile.mkdtemp(prefix=".paper-restore-", dir=root))
    placed = []
    try:
        for row in rows:
            name = PaperLedger.folder(row["account"])
            if os.path.lexists(root / name):
                raise BackupError("LEDGER_EXISTS")
            private_dir(source / name)
            verify_files(source / name, _DB)
            (scratch / name).mkdir(mode=0o700)
            with open(source / name / _DB, "rb") as old, open(
                    os.open(scratch / name / _DB, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as new:
                shutil.copyfileobj(old, new)
            if _checksum(scratch / name / _DB) != known[row["account"]]["sha256"]:
                raise BackupError("BACKUP_DAMAGED")
            engine, _ = _check(scratch, row)
            # What happened after the copy is not in it: the program must not go on as if it had only been stopped.
            engine.note("SERVICE_RESTORED", now_ms=now_ms, backup_ms=manifest["created_ms"])
        for row in rows:
            name = PaperLedger.folder(row["account"])
            _publish(scratch / name, root / name)
            placed.append(root / name)
    except BaseException:
        for folder in placed:  # all the accounts or none; only what was put here a moment ago
            shutil.rmtree(folder, ignore_errors=True)
        raise
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    return {"backup_ms": manifest["created_ms"], "accounts": [row["account"] for row in rows]}
