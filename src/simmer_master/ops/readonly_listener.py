"""Private point-in-time Linux listener metadata for an unreaped owned child.

No connect, HTTP request, provider operation or arbitrary PID command.
"""
import os
import re
import struct
import sys

from . import product_setup as setup

_MAX_TABLE = 1024 * 1024
_MAX_FDS = 4096
_MAX_ROWS = 8192
_SOCKET = re.compile(r"socket:\[([1-9][0-9]{0,19})\]")
_IPV4_LOOPBACK = f"{struct.unpack('=I', bytes((127, 0, 0, 1)))[0]:08X}"


def _read(fd, path, limit):
    child = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
    try:
        # procfs may provide short reads; do not assume one read is complete.
        raw = bytearray()
        while len(raw) <= limit:
            part = os.read(child, min(65536, limit + 1 - len(raw)))
            if not part:
                return bytes(raw)
            raw.extend(part)
        raise ValueError
    finally:
        os.close(child)


def _identity(fd, pid):
    raw = _read(fd, "stat", 8192)
    prefix, delim, tail = raw.rpartition(b") ")
    fields = tail.split()
    if not delim or not prefix.startswith(str(pid).encode() + b" (") or len(fields) < 20:
        raise ValueError
    # Fields 3 onward: state, ppid, ..., starttime (22).
    if fields[0] in (b"Z", b"X", b"x") or int(fields[1]) != os.getpid():
        raise ValueError
    start = int(fields[19])
    if start <= 0:
        raise ValueError
    namespace = os.readlink("ns/net", dir_fd=fd)
    if not re.fullmatch(r"net:\[[1-9][0-9]{0,19}\]", namespace):
        raise ValueError
    return start, namespace


def _owned_sockets(fd):
    directory = os.open("fd", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=fd)
    try:
        sockets = set()
        with os.scandir(directory) as entries:
            for index, entry in enumerate(entries):
                if index >= _MAX_FDS or not entry.name.isascii() or not entry.name.isdecimal():
                    raise ValueError
                target = os.readlink(entry.name, dir_fd=directory)
                match = _SOCKET.fullmatch(target)
                if match is not None:
                    sockets.add(int(match[1]))
        return sockets
    finally:
        os.close(directory)


def _matching_listener(raw, owned, port):
    # Kernel TCP metadata uses ASCII records delimited by LF. Do not normalize
    # foreign control characters into a valid-looking listening socket.
    if type(raw) is not bytes or any(c not in (9, 10) and not 32 <= c <= 126 for c in raw):
        raise ValueError
    rows = raw.decode("ascii").split("\n")
    if rows[-1] == "":
        rows.pop()
    if not rows or len(rows) - 1 > _MAX_ROWS or rows[0].split()[:4] != [
            "sl", "local_address", "rem_address", "st"]:
        raise ValueError
    expected = f"{_IPV4_LOOPBACK}:{port:04X}"
    matches = set()
    for row in rows[1:]:
        fields = row.split()
        if len(fields) < 10:
            raise ValueError
        # Match the canonical unsigned decimal representation used by the
        # owned socket links; int() alone also accepts signs and underscores.
        if not re.fullmatch(r"0|[1-9][0-9]{0,19}", fields[9]):
            raise ValueError
        inode = int(fields[9])
        if inode in owned and fields[3] == "0A" and fields[1] == expected and fields[2] == "00000000:0000":
            if inode in matches:
                raise ValueError
            matches.add(inode)
    if len(matches) != 1:
        raise ValueError
    return next(iter(matches))


def observe_owned_listener(child, port):
    """Only call with the supervisor's own Popen, before cleanup/reaping.

    Two bounded observations agree on child start identity, namespace,
    and one expected loopback listening socket held by that child.
    """
    try:
        if sys.platform != "linux" or type(port) is not int or not 1024 <= port <= 65535:
            raise ValueError
        pid = child.pid
        if type(pid) is not int or pid <= 0 or child.poll() is not None:
            raise ValueError
        # The child has not been reaped. The opened process directory is pinned;
        # identity and liveness are checked again after the procfs observations.
        fd = os.open(f"/proc/{pid}", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            identity = _identity(fd, pid)
            matches = []
            for _ in range(2):
                owned = _owned_sockets(fd)
                # The namespace table may contain other sockets; retain only
                # matches with the owned child descriptor inodes.
                raw = _read(fd, "net/tcp", _MAX_TABLE)
                match = _matching_listener(raw, owned, port)
                if match not in _owned_sockets(fd) or _identity(fd, pid) != identity:
                    raise ValueError
                matches.append(match)
            if matches[0] != matches[1] or child.poll() is not None:
                raise ValueError
        finally:
            os.close(fd)
    except (OSError, ValueError, UnicodeError, TypeError, AttributeError):
        raise setup.SetupError("READONLY_LISTENER_UNVERIFIED") from None
    return "OWN_CHILD_LOOPBACK_LISTENER_OBSERVED"
