"""Copies of the PAPER ledgers of the H24 program: made while it runs, checked, and never restored over existing data.

Local files only: no network, credential or order.
"""
from __future__ import annotations

from contextlib import closing
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

from .execution.paper import _DB, PaperLedger
from .storage.journal import private_dir, verify_files
from .strategy_paper import PaperStrategyEngine

_MANIFEST = "manifest.json"
_UNFINISHED = "paper-restore.unfinished"
_SCRATCH = ".paper-restore-"
_SCRATCH_NAME = re.compile(re.escape(_SCRATCH) + "[a-z0-9_]{8}")  # as made by mkdtemp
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
    if unfinished(config["root"]):
        raise BackupError("RESTORE_INCOMPLETE")
    scratch = Path(tempfile.mkdtemp(prefix=".paper-backup-", dir=parent))
    try:
        accounts = []
        for row in config["accounts"]:
            try:
                source = _ledger(config["root"], row)
            except sqlite3.OperationalError as exc:
                if exc.sqlite_errorcode != sqlite3.SQLITE_READONLY_ROLLBACK:
                    raise
                raise BackupError("RECOVER_FIRST") from None  # a write was cut off: it is undone when the program opens the ledger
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


_COPY = re.compile(r"copy-([0-9]{13})")  # by the program itself, with the time of each
_LEFT = re.compile(r"\.old-copy-[0-9]{13}")  # one being removed when the program was cut off
_CUT = re.compile(r"\.paper-backup-[a-z0-9_]{8}")  # one being made, as by mkdtemp
_MADE = ".made-"  # when the copies of a configuration were made, whatever became of them
_TWICE = 2  # copies in one interval: the one that was due, and one more if something spoils it
_CUT_AFTER_MS = 86_400_000  # nobody is still making it


def copies(folder):
    """The names of the automatic copies in a folder, the oldest first. Anything else there is not ours."""
    return sorted(name for name in os.listdir(private_dir(folder)) if _COPY.fullmatch(name) and not (Path(folder) / name).is_symlink())


@lru_cache(maxsize=1024)
def _same(files):
    for path, *_, checksum, events in files:
        if _checksum(path) != checksum:
            return False
        with closing(sqlite3.connect(Path(path).as_uri() + "?mode=ro&immutable=1", uri=True)) as con:
            if con.execute("SELECT coalesce(max(seq),0) FROM ps_events").fetchone()[0] != events:
                return False
    return True


def _accounts(rows):
    return sorted([row[name] for name in _POLICY] for row in rows)


def _made(config, folder):
    """The file with the times of the copies of these accounts in this folder, and the times."""
    file = Path(folder) / (_MADE + hashlib.sha256(json.dumps(_accounts(config["accounts"])).encode()).hexdigest()[:16])
    try:
        times = json.loads(file.read_bytes())
        return file, [time for time in times if type(time) is int]
    except (OSError, ValueError, TypeError):
        return file, []


def _of(config, place):
    """Whether it is an automatic copy of these accounts by its own manifest, even if restore would no longer take it."""
    try:
        manifest = _read(place / _MANIFEST) if not place.is_symlink() else None
        return manifest is not None and manifest["created_ms"] == int(place.name[5:]) and _accounts(manifest["accounts"]) == _accounts(config["accounts"])
    except (OSError, ValueError, TypeError):
        return False


def _whole(place):
    """The manifest of an automatic copy that restore would take, or None. The ledgers are read again only if their files changed."""
    try:
        manifest, files = _read(private_dir(place) / _MANIFEST), []
        for row in manifest["accounts"]:
            ledger = private_dir(place / PaperLedger.folder(row["account"]))
            verify_files(ledger, _DB)
            info = (ledger / _DB).lstat()
            files.append((str(ledger / _DB), info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, row["sha256"], row["events"]))
        good = files and manifest["created_ms"] == int(place.name[5:]) and _same(tuple(files))
    except (OSError, ValueError, sqlite3.Error):
        good = False
    return manifest if good else None


def due(config, folder, every_hours, *, now_ms, known=()):
    """Whether these accounts have no whole copy young enough; one from a time to come was made with a wrong clock and counts for nothing.

    What spoils or takes away one copy can do it to every other: after the second in one interval it is told and nothing more is written."""
    if any(0 <= now_ms - int(name[5:]) < every_hours * 3_600_000 and _of(config, Path(folder) / name) and _whole(Path(folder) / name) for name in copies(folder)):
        return False
    if len(made_lately(config, folder, every_hours, now_ms=now_ms, known=known)) >= _TWICE:
        raise BackupError("COPY_NOT_WHOLE")
    return True


def made_lately(config, folder, every_hours, *, now_ms, known=()):
    """When copies were made in this interval, by the record in the folder and by what the program itself remembers: the record can go with the copies."""
    return [time for time in {*_made(config, folder)[1], *known} if 0 <= now_ms - time < every_hours * 3_600_000]


def backup_and_prune(config, folder, keep, *, now_ms, made=None):
    """One more automatic copy and, only once it is whole, no more than `keep` of these accounts. Those of other accounts stay.

    Its time goes into ``made`` as soon as it is there, and into the record, whatever fails afterwards: it takes room all the same."""
    folder, name = private_dir(folder), f"copy-{now_ms:013d}"
    for left in os.listdir(folder):
        path = folder / left
        if not path.is_symlink() and path.is_dir() and (_LEFT.fullmatch(left) or _CUT.fullmatch(left) and now_ms - path.stat().st_mtime * 1000 > _CUT_AFTER_MS):
            shutil.rmtree(path)
    backup(config, folder / name, now_ms=now_ms)
    if made is not None:
        made.append(now_ms)
    try:
        _record(config, folder, now_ms)
    finally:
        _prune(config, folder, keep, name, now_ms)
    return name


def _prune(config, folder, keep, name, now_ms):
    # What does not say to be a copy of these accounts is not removed, whatever its name. One that is no longer whole does not count
    # among the good ones, but there are no more of those than of these.
    ours = [other for other in copies(folder) if other != name and _of(config, folder / other)]
    ours.sort(key=lambda other: (int(other[5:]) <= now_ms, other))  # first those of a clock that was ahead: they would never be old
    whole = [other for other in ours if _whole(folder / other)]
    for old in [*whole[:-(keep - 1) or None], *[other for other in ours if other not in whole][:-keep]]:
        os.rename(folder / old, folder / f".old-{old}")  # at once: never half a copy under its name
        shutil.rmtree(folder / f".old-{old}")


def _record(config, folder, now_ms):
    file, times = _made(config, folder)
    with open(os.open(scratch := folder / f"{file.name}.new", os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), "w") as stream:
        json.dump([*times[-_TWICE:], now_ms], stream)
    os.replace(scratch, file)


def unfinished(root):
    """Whether a restore began here and did not end: no ledger may be opened, or a missing account would be born empty."""
    return os.path.lexists(Path(root) / _UNFINISHED)


def _read(path):
    """The fields of a manifest, every one of its own type."""
    try:
        manifest = json.loads(path.read_bytes())
        good = (type(manifest) is dict and set(manifest) == {"version", "mode", "created_ms", "accounts"}
                and type(manifest["version"]) is int and manifest["version"] == 1 and manifest["mode"] == "PAPER"
                and type(manifest["created_ms"]) is int and manifest["created_ms"] >= 0
                and all(type(row) is dict and set(row) == {*_POLICY, "events", "sha256"} and type(row["events"]) is int
                        and type(row["account"]) is str and type(row["sha256"]) is str for row in manifest["accounts"])
                and len({row["account"] for row in manifest["accounts"]}) == len(manifest["accounts"]))
    except (OSError, ValueError, KeyError, TypeError):
        good = False
    if not good:
        raise BackupError("BACKUP_INVALID")
    return manifest


def _begin(root):
    """The mark comes before anything else is written, and empty: nothing is in place yet."""
    os.close(os.open(root / _UNFINISHED, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    _sync(root / _UNFINISHED)
    _sync(root)


def _mark(root, scratch, made, placed):
    """Replace the mark at once: the working folders of the restores, and what is about to be in place, by checksum."""
    file = scratch / _UNFINISHED
    with open(os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
        json.dump({"scratch": made, "placed": placed}, stream)
    _sync(file)
    os.rename(file, root / _UNFINISHED)
    _sync(root)


def _marked(root, names):
    """What the restores before this one have written of themselves: only that is theirs to move or to remove."""
    try:
        verify_files(root, _UNFINISHED)
        mark = json.loads((root / _UNFINISHED).read_bytes() or b'{"scratch": [], "placed": {}}')
        good = (type(mark) is dict and mark.keys() == {"scratch", "placed"} and type(mark["placed"]) is dict
                and mark["placed"].keys() <= names and type(mark["scratch"]) is list
                and all(type(name) is str and _SCRATCH_NAME.fullmatch(name) for name in mark["scratch"]))
    except (OSError, ValueError):
        good = False
    if not good:
        raise BackupError("RESTORE_INCOMPLETE")
    made = [name for name in mark["scratch"] if os.path.lexists(root / name)]
    if any((root / name).is_symlink() or not (root / name).is_dir() for name in made):
        raise BackupError("RESTORE_INCOMPLETE")
    return made, mark["placed"]


def _unchanged(root, placed):
    """The accounts an interrupted restore had put here. If one has changed since, it stays, and so does the mark."""
    there = [name for name in placed if os.path.lexists(root / name)]
    if any(not (root / name).is_dir() or os.listdir(root / name) != [_DB]
           or _checksum(root / name / _DB) != placed[name] for name in there):
        raise BackupError("RESTORE_INCOMPLETE")
    return there


def _withdraw(root, scratch, placed):
    aside = Path(tempfile.mkdtemp(prefix="undone-", dir=scratch))
    for name in _unchanged(root, placed):
        os.rename(root / name, aside / name)  # at once: never half a folder
    _sync(root)


def restore(config, source, *, now_ms, account=None):
    """Put a copy in the place of ledgers that do not exist. The program then asks for recover, as after a crash.

    ``account``: only that one, while the others stay as they are. If others are missing too, the mark stays until each is back.
    The caller must hold the lock of the program. From the first write to the end a mark keeps everybody else out:
    whatever stops a restore, the accounts stay closed, and the next restore takes back what this one had placed.
    """
    source, root = private_dir(source), private_dir(config["root"])
    manifest = _read(source / _MANIFEST)
    known = {row["account"]: row for row in manifest["accounts"]}
    rows = config["accounts"]
    if account is not None:
        rows = [row for row in rows if row["account"] == account]
    if not rows or not (set(known) == {row["account"] for row in rows} if account is None else account in known) or any(
            known[row["account"]][name] != row[name] for row in rows for name in _POLICY):
        raise BackupError("BACKUP_OF_ANOTHER_CONFIGURATION")
    names = {row["account"]: PaperLedger.folder(row["account"]) for row in rows}
    others = {row["account"]: PaperLedger.folder(row["account"]) for row in config["accounts"] if row["account"] not in names}
    if any(name not in known and not os.path.lexists(root / folder) for name, folder in others.items()):
        raise BackupError("OTHER_LEDGERS_MISSING")  # this copy cannot give it back, and the program would open it empty
    if not unfinished(root):
        if any(os.path.lexists(root / name) for name in names.values()):
            raise BackupError("LEDGER_EXISTS")
        _begin(root)
    leftovers, before = _marked(root, set(names.values()))
    _unchanged(root, before)
    if any(source.resolve().is_relative_to((root / name).resolve()) for name in leftovers):
        raise BackupError("SOURCE_IN_WORKING_FOLDER")  # it is about to be removed
    scratch, whole = Path(tempfile.mkdtemp(prefix=_SCRATCH, dir=root)), False
    try:
        _mark(root, scratch, [*leftovers, scratch.name], before)  # from now on the next restore knows it as ours
        placed = {}
        for row in rows:
            name = names[row["account"]]
            private_dir(source / name)
            verify_files(source / name, _DB)
            (scratch / name).mkdir(mode=0o700)
            try:
                with open(source / name / _DB, "rb") as old, open(
                        os.open(scratch / name / _DB, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as new:
                    shutil.copyfileobj(old, new)
            except FileNotFoundError:
                raise BackupError("BACKUP_INVALID") from None
            if _checksum(scratch / name / _DB) != known[row["account"]]["sha256"]:
                raise BackupError("BACKUP_DAMAGED")
            engine, events = _check(scratch, row)
            if events != known[row["account"]]["events"]:
                raise BackupError("BACKUP_DAMAGED")
            # What happened after the copy is not in it: the program must not go on as if it had only been stopped.
            engine.note("SERVICE_RESTORED", now_ms=now_ms, backup_ms=manifest["created_ms"])
            placed[name] = _checksum(scratch / name / _DB)
        # Only now, with whole new copies: what was placed before can be the last good one.
        whole = True
        _withdraw(root, scratch, before)
        for name in leftovers:
            shutil.rmtree(root / name)
        if any(os.path.lexists(root / name) for name in placed):  # made by a client that had passed the check before the mark
            raise BackupError("LEDGER_EXISTS")
        _mark(root, scratch, [scratch.name], placed)
        for name in placed:
            _publish(scratch / name, root / name)
    except BaseException:
        if not whole:  # otherwise it can hold the last good copy: the next restore removes it, once it has its own
            shutil.rmtree(scratch, ignore_errors=True)
        raise
    done = {"backup_ms": manifest["created_ms"], "accounts": [row["account"] for row in rows]}
    missing = [name for name, folder in others.items() if not os.path.lexists(root / folder)]
    if missing:  # what is in place stays, and everything stays closed until they are back too
        _mark(root, scratch, [scratch.name], {})
        shutil.rmtree(scratch, ignore_errors=True)
        return done | {"still_missing": missing}
    shutil.rmtree(scratch, ignore_errors=True)
    os.unlink(root / _UNFINISHED)
    _sync(root)
    return done
