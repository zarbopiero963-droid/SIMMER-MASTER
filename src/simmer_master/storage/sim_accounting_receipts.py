"""Private, immutable SIM accounting preimages; no network or order dispatch."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import hmac
import json
import os
import re
import stat

from .journal import OP
from ..mcp.registry import canonical

_MAX_BYTES = 4096


def _lane(operation, fixture):
    if (type(operation) is not str or OP.fullmatch(operation) is None
            or type(fixture) is not bool):
        raise ValueError("Invalid SIM accounting receipt identity")
    return "fixture" if fixture else "provider"


def _name(operation, phase, fixture):
    if type(phase) is not str or phase not in ("before", "after"):
        raise ValueError("Invalid SIM accounting phase")
    lane = _lane(operation, fixture)
    return f"sim-accounting-{operation}-{phase}-{lane}.json"


@contextmanager
def _dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
            raise ValueError("A private SIM accounting directory is required")
        yield fd
    finally:
        os.close(fd)


def _read(directory, name):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1
                or not 1 <= info.st_size <= _MAX_BYTES):
            raise ValueError("Invalid private SIM accounting file")
        data = stream.read(_MAX_BYTES + 1)
        if len(data) != info.st_size:
            raise ValueError("SIM accounting receipt size changed")
        return data


def _write(path, name, entry):
    import fcntl  # POSIX-only private receipt, not a startup dependency.

    raw = (canonical(entry) + "\n").encode()
    if not 1 <= len(raw) <= _MAX_BYTES:
        raise ValueError("SIM accounting receipt exceeds its private record format")
    with _dir(path) as directory:
        fcntl.flock(directory, fcntl.LOCK_EX)
        try:
            current = _read(directory, name)
        except FileNotFoundError:
            temp = "." + os.urandom(16).hex() + ".tmp"
            fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=directory)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.rename(temp, name, src_dir_fd=directory, dst_dir_fd=directory)
            finally:
                try:
                    os.unlink(temp, dir_fd=directory)
                except FileNotFoundError:
                    pass
            current = _read(directory, name)
        if current != raw:
            raise ValueError("Conflicting private SIM accounting receipt")
        os.fsync(directory)
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _decode(raw):
    try:
        entry = json.loads(raw)
        if type(entry) is not dict or raw != (canonical(entry) + "\n").encode():
            raise ValueError()
    except (ValueError, RecursionError):
        raise ValueError("Invalid SIM accounting receipt format") from None
    return entry


def write_accounting(path, operation, phase, fixture, entry):
    return _write(path, _name(operation, phase, fixture), entry)


def read_accounting(path, operation, phase, fixture, receipt_ref):
    with _dir(path) as directory:
        raw = _read(directory, _name(operation, phase, fixture))
    expected = "sha256:" + hashlib.sha256(raw).hexdigest()
    if (type(receipt_ref) is not str or re.fullmatch(r"sha256:[a-f0-9]{64}", receipt_ref) is None
            or not hmac.compare_digest(receipt_ref, expected)):
        raise ValueError("SIM accounting receipt hash mismatch")
    return _decode(raw)


def _index_name(operation, fixture):
    lane = _lane(operation, fixture)
    return f"sim-accounting-index-{operation}-{lane}.json"


def write_accounting_index(path, operation, fixture, entry):
    return _write(path, _index_name(operation, fixture), entry)


def read_accounting_index(path, operation, fixture):
    with _dir(path) as directory:
        return _decode(_read(directory, _index_name(operation, fixture)))
