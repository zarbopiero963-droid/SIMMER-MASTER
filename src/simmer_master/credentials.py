"""Protected loader for the owner's Simmer credential file.

One place loads the credentials for every consumer (REST client, official SDK,
official MCP server, provider certification suite). The file is plain data and
is never executed or sourced by a shell::

    Simmer key: <api key>
    Agent ID: <agent id>

Checks (fail closed, fixed error codes, never the file content):

* opened with ``O_NOFOLLOW`` (no symlink) and verified on the open descriptor:
  regular file, owned by the current user, no group/world permission bits,
  at most 4 KiB;
* the parent directory is a real directory (not a symlink), owned by the current
  user, with no group/world bits;
* exactly the two labelled lines (blank lines allowed), no duplicates, values of
  ``[A-Za-z0-9_-]`` only.

``SimmerCredentials`` never shows the key in ``repr``/``str``. Child processes
(official SDK, official MCP) receive it only through ``child_env``, which builds
a minimal environment instead of inheriting the parent's.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat

DEFAULT_PATH = Path("/home/node/config/simmer-master/simmer_credenziali.txt")
ENV_PATH = "SIMMER_CREDENTIALS_FILE"
_LABELS = {"Simmer key": "api_key", "Agent ID": "agent_id"}
_VALUE = re.compile(r"[A-Za-z0-9_-]{1,512}")
_MAX_BYTES = 4096


class CredentialError(Exception):
    """Fixed code only; never the file path content or a value."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


class SimmerCredentials:
    __slots__ = ("_api_key", "agent_id")

    def __init__(self, api_key, agent_id):
        self._api_key = api_key
        self.agent_id = agent_id

    @property
    def api_key(self):
        return self._api_key

    def secrets(self):
        """Values a redactor must remove from anything written or printed."""
        return (self._api_key, self.agent_id)

    def child_env(self, *, path=None, home=None, extra=None):
        """Minimal environment for the official SDK / MCP child processes."""
        env = {"PATH": path if path is not None else os.environ.get("PATH", "/usr/bin:/bin"),
               "SIMMER_API_KEY": self._api_key, "SIMMER_AGENT_ID": self.agent_id}
        if home is not None:
            env["HOME"] = home
        env.update(extra or {})
        return env

    def __repr__(self):
        return "SimmerCredentials(api_key=[REDACTED], agent_id=[REDACTED])"

    __str__ = __repr__


def credentials_path(env=None):
    env = os.environ if env is None else env
    value = env.get(ENV_PATH)
    return Path(value) if value else DEFAULT_PATH


def load_credentials(path=None):
    path = Path(path) if path is not None else credentials_path()
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        raise CredentialError("CREDENTIALS_MISSING") from None
    except OSError:
        raise CredentialError("CREDENTIALS_UNREADABLE") from None
    try:
        info = os.fstat(fd)
        try:
            parent = os.lstat(path.parent)  # the directory itself, never a symlink to one
        except OSError:
            raise CredentialError("CREDENTIALS_UNSAFE") from None
        uid = os.geteuid()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077
                or not stat.S_ISDIR(parent.st_mode) or parent.st_uid != uid or parent.st_mode & 0o077 or info.st_size > _MAX_BYTES):
            raise CredentialError("CREDENTIALS_UNSAFE")
        raw = os.read(fd, _MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > _MAX_BYTES:
        raise CredentialError("CREDENTIALS_UNSAFE")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise CredentialError("CREDENTIALS_FORMAT") from None
    values = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        label, sep, value = line.partition(":")
        name = _LABELS.get(label.strip())
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not sep or name is None or name in values or not _VALUE.fullmatch(value):
            raise CredentialError("CREDENTIALS_FORMAT")
        values[name] = value
    if set(values) != set(_LABELS.values()):
        raise CredentialError("CREDENTIALS_FORMAT")
    return SimmerCredentials(values["api_key"], values["agent_id"])
