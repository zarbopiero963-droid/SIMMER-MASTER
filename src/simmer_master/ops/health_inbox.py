"""Private, local-only service-health incident inbox; no service or delivery actions."""

import hashlib
import hmac
import json
import os
import stat
from contextlib import contextmanager
from pathlib import Path

_STATE = "health-inbox.json"
_BACKUP = "health-inbox-backup.json"
_STAGE = ".health-inbox-stage"
_SCHEMA = 1
_MAX_INCIDENTS = 512
_MAX_BYTES = 131072
_KINDS = frozenset({
    "RESOURCE_BELOW_THRESHOLD", "OBSERVATION_GAP",
    "DIAGNOSTIC_UNAVAILABLE", "SERVICE_UNAVAILABLE",
})


class HealthInboxError(RuntimeError):
    """Fixed diagnostic codes only; never reflect input or OS error details."""


def _fail(code):
    raise HealthInboxError(code)


def _require_platform():
    if (os.name != "posix" or not hasattr(os, "O_NOFOLLOW")
            or not hasattr(os, "O_DIRECTORY") or not hasattr(os, "geteuid")):
        _fail("HEALTH_INBOX_UNSUPPORTED_PLATFORM")
    import fcntl
    return fcntl


def _directory(path):
    if not isinstance(path, (str, Path)):
        _fail("HEALTH_INBOX_DIRECTORY")
    path = Path(path)
    if not path.is_absolute() or ".." in path.parts or "\x00" in str(path):
        _fail("HEALTH_INBOX_DIRECTORY")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for part in path.parts[1:]:
            next_fd = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            _fail("HEALTH_INBOX_DIRECTORY")
        result = fd
        fd = None
        return result
    finally:
        if fd is not None:
            os.close(fd)


def _same_inode(left, right):
    return (left.st_dev, left.st_ino) == (right.st_dev, right.st_ino)


def _check_directory(path, fd):
    other = _directory(path)
    try:
        if not _same_inode(os.fstat(fd), os.fstat(other)):
            _fail("HEALTH_INBOX_DIRECTORY_CHANGED")
    finally:
        os.close(other)


@contextmanager
def _locked(path):
    fcntl = _require_platform()
    try:
        fd = _directory(path)
        try:
            # One directory inode, one lock: no replaceable lock-file pathname.
            fcntl.flock(fd, fcntl.LOCK_EX)
            _check_directory(path, fd)
            yield fd
        finally:
            os.close(fd)
    except OSError:
        raise HealthInboxError("HEALTH_INBOX_IO") from None


def _check_file(info):
    if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
            or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
            or info.st_size > _MAX_BYTES):
        _fail("HEALTH_INBOX_FILE")


def _named_file(fd, name, opened):
    named = os.stat(name, dir_fd=fd, follow_symlinks=False)
    _check_file(named)
    if not _same_inode(opened, named):
        _fail("HEALTH_INBOX_FILE_CHANGED")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            _fail("HEALTH_INBOX_INVALID")
        result[key] = value
    return result


def _validate(state):
    if (type(state) is not dict or set(state) != {"schema", "records"}
            or type(state["schema"]) is not int or state["schema"] != _SCHEMA
            or type(state["records"]) is not list
            or len(state["records"]) > _MAX_INCIDENTS):
        _fail("HEALTH_INBOX_INVALID")
    active = set()
    for expected_id, row in enumerate(state["records"], start=1):
        if (type(row) is not dict
                or set(row) != {"incident_id", "kind", "acknowledged", "resolved"}
                or type(row["incident_id"]) is not int
                or row["incident_id"] != expected_id
                or type(row["kind"]) is not str or row["kind"] not in _KINDS
                or type(row["acknowledged"]) is not bool
                or type(row["resolved"]) is not bool):
            _fail("HEALTH_INBOX_INVALID")
        # No episode of this kind can be created while an earlier one is open.
        if row["kind"] in active:
            _fail("HEALTH_INBOX_INVALID")
        if not row["resolved"]:
            active.add(row["kind"])
    return state


def _read_raw(fd, name):
    try:
        opened = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=fd)
    except FileNotFoundError:
        _fail("HEALTH_INBOX_NOT_INITIALIZED")
    try:
        info = os.fstat(opened)
        _check_file(info)
        _named_file(fd, name, info)
        with os.fdopen(os.dup(opened), "rb") as stream:
            raw = stream.read(_MAX_BYTES + 1)
        after = os.fstat(opened)
        if (len(raw) > _MAX_BYTES or len(raw) != info.st_size
                or info.st_size != after.st_size
                or info.st_mtime_ns != after.st_mtime_ns
                or info.st_ctime_ns != after.st_ctime_ns):
            _fail("HEALTH_INBOX_FILE_CHANGED")
        _named_file(fd, name, after)
        try:
            state = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
        except (ValueError, RecursionError):
            raise HealthInboxError("HEALTH_INBOX_INVALID") from None
        return _validate(state), info, raw
    finally:
        os.close(opened)


def _read(fd):
    state, info, _ = _read_raw(fd, _STATE)
    return state, info

def _confirm_durable(path, fd, previous, name=_STATE):
    # A previous replace may be visible although its directory fsync failed.
    # Reconfirm the exact state inode and directory under the same lock.
    _check_directory(path, fd)
    opened = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                     dir_fd=fd)
    try:
        def check():
            info = os.fstat(opened)
            _check_file(info)
            if (not _same_inode(previous, info)
                    or previous.st_size != info.st_size
                    or previous.st_mtime_ns != info.st_mtime_ns
                    or previous.st_ctime_ns != info.st_ctime_ns):
                _fail("HEALTH_INBOX_FILE_CHANGED")
            _named_file(fd, name, info)
        check()
        os.fsync(opened)
        os.fsync(fd)
        check()
        _check_directory(path, fd)
    finally:
        os.close(opened)


def _remove_stage(fd):
    # Only the reserved private regular staging file may be discarded, under lock.
    # An interrupted pre-replace write is never interpreted as committed state.
    try:
        old = os.open(_STAGE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                      dir_fd=fd)
    except FileNotFoundError:
        return
    try:
        info = os.fstat(old)
        _check_file(info)
        _named_file(fd, _STAGE, info)
        os.unlink(_STAGE, dir_fd=fd)
        os.fsync(fd)
    finally:
        os.close(old)


def _persist(path, fd, state, previous):
    _validate(state)
    raw = json.dumps(state, sort_keys=True, separators=(",", ":")).encode("ascii")
    if len(raw) > _MAX_BYTES:
        _fail("HEALTH_INBOX_CAPACITY")
    _check_directory(path, fd)
    _remove_stage(fd)
    staged = os.open(_STAGE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=fd)
    try:
        os.fchmod(staged, 0o600)
        _check_file(os.fstat(staged))
        with os.fdopen(os.dup(staged), "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        _named_file(fd, _STAGE, os.fstat(staged))
        _check_directory(path, fd)
        if previous is None:
            # Initialization must never overwrite an existing destination.
            try:
                os.stat(_STATE, dir_fd=fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                _fail("HEALTH_INBOX_FILE_CHANGED")
        else:
            _named_file(fd, _STATE, previous)
            latest = os.stat(_STATE, dir_fd=fd, follow_symlinks=False)
            if (latest.st_mtime_ns != previous.st_mtime_ns
                    or latest.st_ctime_ns != previous.st_ctime_ns
                    or latest.st_size != previous.st_size):
                _fail("HEALTH_INBOX_FILE_CHANGED")
        os.replace(_STAGE, _STATE, src_dir_fd=fd, dst_dir_fd=fd)
        _named_file(fd, _STATE, os.fstat(staged))
        os.fsync(fd)
        _check_directory(path, fd)
    finally:
        os.close(staged)


def initialize(directory):
    """Explicitly create an empty inbox; do not overwrite valid or corrupt state."""
    with _locked(directory) as fd:
        try:
            _, previous = _read(fd)
        except HealthInboxError as exc:
            if str(exc) != "HEALTH_INBOX_NOT_INITIALIZED":
                raise
            _persist(directory, fd, {"schema": _SCHEMA, "records": []}, None)
        else:
            _confirm_durable(directory, fd, previous)


def report(directory):
    """Read all retained records, including unacknowledged and resolved incidents."""
    with _locked(directory) as fd:
        state, _ = _read(fd)
        return state


def record(directory, kind):
    """Create one incident per active kind; retries return the same durable record."""
    if type(kind) is not str or kind not in _KINDS:
        _fail("HEALTH_INBOX_KIND")
    with _locked(directory) as fd:
        state, previous = _read(fd)
        rows = state["records"]
        for row in rows:
            if row["kind"] == kind and not row["resolved"]:
                _confirm_durable(directory, fd, previous)
                return row.copy()
        if len(rows) >= _MAX_INCIDENTS:
            _fail("HEALTH_INBOX_CAPACITY")
        row = {"incident_id": len(rows) + 1, "kind": kind,
               "acknowledged": False, "resolved": False}
        rows.append(row)
        _persist(directory, fd, state, previous)
        return row.copy()


def _mark(directory, incident_id, field):
    if type(incident_id) is not int or not 1 <= incident_id <= _MAX_INCIDENTS:
        _fail("HEALTH_INBOX_ID")
    with _locked(directory) as fd:
        state, previous = _read(fd)
        if len(state["records"]) < incident_id:
            _fail("HEALTH_INBOX_ID")
        row = state["records"][incident_id - 1]
        if not row[field]:
            row[field] = True
            _persist(directory, fd, state, previous)
        else:
            _confirm_durable(directory, fd, previous)
        return row.copy()


def acknowledge(directory, incident_id):
    """Acknowledge this exact episode; it remains unresolved until explicit resolve."""
    return _mark(directory, incident_id, "acknowledged")


def resolve(directory, incident_id):
    """Resolve this exact episode; does not restart or change any workload."""
    return _mark(directory, incident_id, "resolved")



def _snapshot_bytes(directory, *, backup=False):
    """Read the exact durable schema1 snapshot while holding the private lock."""
    name = _BACKUP if backup else _STATE
    with _locked(directory) as fd:
        if backup and set(os.listdir(fd)) != {_BACKUP}:
            _fail("HEALTH_INBOX_BACKUP_LAYOUT")
        _, info, raw = _read_raw(fd, name)
        _confirm_durable(directory, fd, info, name)
        if backup and set(os.listdir(fd)) != {_BACKUP}:
            _fail("HEALTH_INBOX_BACKUP_LAYOUT")
        _check_directory(directory, fd)
        return raw


def summary(directory):
    """Summarize one validated local snapshot without modifying its records."""
    state = report(directory)
    def counters():
        return {"retained": 0, "open": 0, "resolved": 0,
                "acknowledged": 0, "unacknowledged": 0,
                "open_unacknowledged": 0}
    totals = counters()
    by_kind = {kind: counters() for kind in sorted(_KINDS)}
    for row in state["records"]:
        for counts in (totals, by_kind[row["kind"]]):
            counts["retained"] += 1
            counts["resolved" if row["resolved"] else "open"] += 1
            counts["acknowledged" if row["acknowledged"] else "unacknowledged"] += 1
            if not row["resolved"] and not row["acknowledged"]:
                counts["open_unacknowledged"] += 1
    return {"schema": state["schema"], "timestamps_present": False,
            "totals": totals, "by_kind": by_kind,
            "capacity": {"max_records": _MAX_INCIDENTS,
                         "remaining": _MAX_INCIDENTS - totals["retained"],
                         "full": totals["retained"] == _MAX_INCIDENTS}}


def query(directory, *, incident_id=None, kind=None, resolved=None, acknowledged=None):
    """Filter one validated local snapshot; never mutate it or invent missing records."""
    if incident_id is not None and (type(incident_id) is not int
                                    or not 1 <= incident_id <= _MAX_INCIDENTS):
        _fail("HEALTH_INBOX_ID")
    if kind is not None and (type(kind) is not str or kind not in _KINDS):
        _fail("HEALTH_INBOX_KIND")
    if ((resolved is not None and type(resolved) is not bool)
            or (acknowledged is not None and type(acknowledged) is not bool)):
        _fail("HEALTH_INBOX_FILTER")
    state = report(directory)
    records = [
        row.copy() for row in state["records"]
        if (incident_id is None or row["incident_id"] == incident_id)
        and (kind is None or row["kind"] == kind)
        and (resolved is None or row["resolved"] is resolved)
        and (acknowledged is None or row["acknowledged"] is acknowledged)
    ]
    return {"schema": state["schema"], "records": records, "matched": len(records)}


def verify_backup(directory, expected_sha256):
    """Check a pinned private schema1 backup without publishing or restoring anything."""
    if (type(expected_sha256) is not str or len(expected_sha256) != 64
            or any(c not in "0123456789abcdef" for c in expected_sha256)):
        _fail("HEALTH_INBOX_BACKUP_PIN")
    with _locked(directory) as fd:
        if set(os.listdir(fd)) != {_BACKUP}:
            _fail("HEALTH_INBOX_BACKUP_LAYOUT")
        state, info, raw = _read_raw(fd, _BACKUP)
        actual = hashlib.sha256(raw).hexdigest()
        if not hmac.compare_digest(actual, expected_sha256):
            _fail("HEALTH_INBOX_BACKUP_PIN")
        _check_directory(directory, fd)
        _named_file(fd, _BACKUP, info)
        if set(os.listdir(fd)) != {_BACKUP}:
            _fail("HEALTH_INBOX_BACKUP_LAYOUT")
        return {"schema": state["schema"], "sha256": actual,
                "retained": len(state["records"]), "verified": True}
