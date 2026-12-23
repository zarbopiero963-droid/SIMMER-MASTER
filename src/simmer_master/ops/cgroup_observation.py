"""Read-only local cgroup v2 declarations, not global effective limits."""
from __future__ import annotations

from contextlib import ExitStack
import os
import re
import stat
import sys

from . import product_setup as setup

_MAX_META = 256 * 1024
_MAX_VALUE = 16384
_MAX_U64 = (1 << 64) - 1
_KEYS = ("usage_usec", "user_usec", "system_usec", "nr_periods",
         "nr_throttled", "throttled_usec")
_FILES = ("cpu.max", "cpu.stat", "cpuset.cpus.effective", "memory.max", "memory.current")
_UNKNOWN = "NOT_VERIFIABLE"
_COMPONENT = re.compile(rb"[A-Za-z0-9._@-]{1,255}")


def _uint(token):
    if not token.isdigit() or len(token) > 20 or int(token) > _MAX_U64:
        raise ValueError("invalid bounded integer")
    return int(token)


def _ascii_rows(raw):
    # procfs/cgroup records are LF-separated. Do not let bytes.split()/strip()
    # silently normalize other ASCII controls or non-ASCII field names.
    if not raw or any(c != 10 and not 32 <= c <= 126 for c in raw):
        raise ValueError("invalid record encoding")
    if raw.endswith(b"\n"):
        raw = raw[:-1]
    rows = raw.split(b"\n")
    if any(not line or line.startswith(b" ") or line.endswith(b" ") for line in rows):
        raise ValueError("invalid record boundaries")
    return rows


def _fields(line):
    return [word for word in line.split(b" ") if word]


def _absolute_mount_path(token):
    # Kernel escaping for whitespace and backslash. Never decode these
    # paths or use them for traversal; only exact standard mount accepted.
    if (not token.startswith(b"/") or b"\\" in re.sub(rb"\\(?:040|011|012|134)", b"", token)
            or token != b"/" and any(part in (b"", b".", b"..") for part in token[1:].split(b"/"))):
        raise ValueError("invalid mount path")


def _options(token):
    parts = token.split(b",")
    if (parts[0] not in (b"ro", b"rw") or any(not part for part in parts)
            or any(part in (b"ro", b"rw") for part in parts[1:])):
        raise ValueError("invalid mount options")


def _mount_fields(left, right):
    if len(left) < 6 or len(right) != 3:
        raise ValueError("invalid mount metadata")
    identity, parent = _uint(left[0]), _uint(left[1])
    device = left[2].split(b":")
    if not identity or not parent or len(device) != 2:
        raise ValueError("invalid mount metadata")
    _uint(device[0])
    _uint(device[1])
    _absolute_mount_path(left[3])
    _absolute_mount_path(left[4])
    _options(left[5])
    _options(right[2])
    if not re.fullmatch(rb"[A-Za-z0-9._-]+", right[0]):
        raise ValueError("invalid filesystem type")
    for option in left[6:]:
        tag, sep, value = option.partition(b":")
        if not re.fullmatch(rb"[A-Za-z0-9_-]+", tag) or (sep and not value):
            raise ValueError("invalid optional mount field")
        if tag in (b"shared", b"master", b"propagate_from") and (not sep or not _uint(value)):
            raise ValueError("invalid optional mount identity")
        if tag == b"unbindable" and sep:
            raise ValueError("invalid unbindable field")
        # Future well-formed optional tags are ignored (mountinfo grammar).
    return identity


def _location(membership, mounts):
    """Only unambiguous standard unified mount; no alternate paths."""
    if len(membership) > _MAX_META or len(mounts) > _MAX_META:
        raise ValueError("oversized metadata")
    lines = _ascii_rows(membership)
    if len(lines) != 1 or not lines[0].startswith(b"0::/"):
        raise ValueError("unsupported hierarchy")
    path = lines[0][4:]
    parts = path.split(b"/") if path else []
    if len(parts) > 32 or any(not _COMPONENT.fullmatch(p) or p in (b".", b"..") for p in parts):
        raise ValueError("unsupported membership")
    found = []
    at_root = 0
    mount_ids = set()
    for line in _ascii_rows(mounts):
        # Kernel paths with whitespace/backslashes are escaped; do not decode
        # alternate roots or mountpoints into filesystem paths.
        groups = line.split(b" - ")
        if len(groups) != 2:
            raise ValueError("invalid mount metadata")
        left, right = _fields(groups[0]), _fields(groups[1])
        identity = _mount_fields(left, right)
        if identity in mount_ids:
            raise ValueError("invalid or duplicate mount identity")
        mount_ids.add(identity)
        if left[4] == b"/sys/fs/cgroup":
            at_root += 1
        if right[0] == b"cgroup":
            raise ValueError("hybrid hierarchy unsupported")
        if right[0] == b"cgroup2":
            found.append(left)
    if len(found) != 1 or at_root != 1 or found[0][3:5] != [b"/", b"/sys/fs/cgroup"]:
        raise ValueError("ambiguous or unsupported mount")
    mount_id = _uint(found[0][0])
    if not mount_id:
        raise ValueError("invalid mount identity")
    return mount_id, tuple(p.decode("ascii") for p in parts)


def _read_bounded(path, limit):
    with open(path, "rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("oversized metadata")
    return raw


def _current_location():
    return _location(_read_bounded("/proc/self/cgroup", _MAX_META),
                     _read_bounded("/proc/self/mountinfo", _MAX_META))


def _mount_id(fd):
    raw = _read_bounded(f"/proc/self/fdinfo/{fd}", _MAX_VALUE)
    rows = [line for line in raw.split(b"\n") if line.startswith(b"mnt_id:")]
    match = re.fullmatch(rb"mnt_id:[ \t]+([0-9]+)", rows[0]) if len(rows) == 1 else None
    if match is None:
        raise ValueError("mount identity unavailable")
    identity = _uint(match[1])
    if not identity:
        raise ValueError("mount identity unavailable")
    return identity


def _opened_directory(stack, parent, name, mount_id=None):
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                 dir_fd=parent)
    stack.callback(os.close, fd)
    if mount_id is not None and _mount_id(fd) != mount_id:
        raise ValueError("mount identity changed")
    return fd


def _open_group(stack, loc):
    mount_id, parts = loc
    fd = _opened_directory(stack, None, "/")
    for name in ("sys", "fs"):
        fd = _opened_directory(stack, fd, name)
    root = _opened_directory(stack, fd, "cgroup", mount_id)
    fd = root
    for part in parts:
        fd = _opened_directory(stack, fd, part, mount_id)
    return root, fd


def _identity(fd):
    s = os.fstat(fd)
    return (s.st_dev, s.st_ino, _mount_id(fd))


def _read_metric(fd, mount_id, name):
    if name not in _FILES:
        raise ValueError("unsupported metric")
    with ExitStack() as stack:
        # Pin the inode first without opening a device or FIFO for I/O.
        pin = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
        stack.callback(os.close, pin)
        if not stat.S_ISREG(os.fstat(pin).st_mode) or _mount_id(pin) != mount_id:
            raise ValueError("metric identity unavailable")
        identity = _identity(pin)
        item = os.open(f"/proc/self/fd/{pin}", os.O_RDONLY | os.O_CLOEXEC | os.O_NONBLOCK)
        stack.callback(os.close, item)
        if not stat.S_ISREG(os.fstat(item).st_mode) or _identity(item) != identity:
            raise ValueError("metric identity changed")
        # A regular cgroup pseudo-file may be read in chunks.
        out = bytearray()
        while len(out) <= _MAX_VALUE:
            block = os.read(item, _MAX_VALUE + 1 - len(out))
            if not block:
                break
            out.extend(block)
        if len(out) > _MAX_VALUE:
            raise ValueError("oversized metric")
        return bytes(out)


def _parse_metric(name, raw):
    if len(raw) > _MAX_VALUE:
        raise ValueError("oversized metric")
    if name == "cpu.stat":
        result = {}
        seen = set()
        for line in _ascii_rows(raw):
            tokens = _fields(line)
            if (len(tokens) != 2 or tokens[0] in seen
                    or not re.fullmatch(rb"[A-Za-z0-9_.-]+", tokens[0])):
                raise ValueError("invalid cpu.stat")
            seen.add(tokens[0])
            value = _uint(tokens[1])
            if tokens[0] in [k.encode("ascii") for k in _KEYS]:
                result[tokens[0].decode("ascii")] = value
        if "usage_usec" not in result:
            raise ValueError("missing cpu usage")
        return result
    rows = _ascii_rows(raw)
    if len(rows) != 1:
        raise ValueError("invalid metric")
    line = rows[0]
    if name == "cpuset.cpus.effective":
        ranges = line.split(b",")
        previous = -1
        count = 0
        for item in ranges:
            tokens = item.split(b"-")
            if len(tokens) not in (1, 2):
                raise ValueError("invalid cpuset")
            lo, hi = _uint(tokens[0]), _uint(tokens[-1])
            if not previous < lo <= hi <= 1048575:
                raise ValueError("invalid cpuset")
            count += hi - lo + 1
            previous = hi
        return count
    tokens = _fields(line)
    if name == "cpu.max":
        if len(tokens) != 2:
            raise ValueError("invalid cpu.max")
        quota = "MAX_LOCAL_DECLARATION" if tokens[0] == b"max" else _uint(tokens[0])
        period = _uint(tokens[1])
        if quota == 0 or period == 0:
            raise ValueError("invalid cpu.max")
        return {"quota_usec": quota, "period_usec": period}
    if len(tokens) != 1 or name not in ("memory.max", "memory.current"):
        raise ValueError("invalid memory metric")
    if name == "memory.max" and tokens[0] == b"max":
        return "MAX_LOCAL_DECLARATION"
    return _uint(tokens[0])


def observe_local_cgroup():
    """Report only current group's sampled declarations; never infer headroom."""
    setup._financial_guard()
    result = {"schema": "PRIVATE_CGROUP_LOCAL_V1", "scope": "CURRENT_VISIBLE_CGROUP_ONLY",
              "hierarchy": _UNKNOWN, "metrics": {name: _UNKNOWN for name in _FILES},
              "ancestor_limits": _UNKNOWN, "effective_capacity": _UNKNOWN,
              "resource_headroom": "NOT_VERIFIED", "h24": "NOT_RUN",
              "snapshot_atomic": False}
    if sys.platform != "linux" or not hasattr(os, "O_PATH"):
        return result
    try:
        location = _current_location()
        with ExitStack() as stack:
            root, group = _open_group(stack, location)
            identities = (_identity(root), _identity(group))
            values = {}
            for name in _FILES:
                try:
                    values[name] = _parse_metric(name, _read_metric(group, location[0], name))
                except (OSError, ValueError):
                    values[name] = _UNKNOWN
            # Reopen through the standard path and recheck current membership.
            if _current_location() != location:
                return result
            with ExitStack() as check:
                second_root, second_group = _open_group(check, location)
                if identities != (_identity(second_root), _identity(second_group)):
                    return result
                if _current_location() != location:
                    return result
            result["hierarchy"] = "VISIBLE_STANDARD_MOUNT_MATCHED"
            result["metrics"] = values
    except (OSError, ValueError):
        return result
    return result
