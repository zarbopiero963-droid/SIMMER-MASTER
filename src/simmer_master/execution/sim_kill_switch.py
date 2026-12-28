"""Local SIM automation kill switch, independent of the provider pause.

Simmer Support (15/12/2026, MASTER CONTROL #88) states that the account-wide
``trading_paused`` flag does not stop SIM orders or SIM automatic exits. This
module is the project's own, operator-controlled stop for SIM *automations*
(strategy-grant orders and strategy cashouts). It is not the LIVE block: LIVE is
structurally impossible in ``sim_order`` regardless of this switch.

State file (trusted local configuration, never an MCP argument)::

    {"schema_version": "1", "automation_halted": true}

* file absent                       -> ``HALTED_UNINITIALIZED`` (fail closed)
* valid file, ``automation_halted`` -> exactly that boolean
* anything else (unreadable, symlink, group/world-accessible, invalid JSON,
  extra or missing fields, non-boolean)          -> ``HALTED_INVALID`` (fail closed)

An absent file cannot be told apart from a lost one (deleted file or
directory, restore, new container, mistyped path), so it never means RUNNING.
The owner initializes the switch explicitly with ``--resume`` (automations
allowed) or ``--halt``; only a valid file with ``automation_halted: false``
lets automations run.

Manual single-intent SIM orders are never blocked by this switch, so manual SIM
use stays available. The switch is not engaged permanently: the operator
releases it with ``--resume``.

Usage::

    python -m simmer_master.execution.sim_kill_switch FILE --status
    python -m simmer_master.execution.sim_kill_switch FILE --halt
    python -m simmer_master.execution.sim_kill_switch FILE --resume
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

_MAX_BYTES = 256
_FIELDS = {"schema_version", "automation_halted"}


class AutomationKillSwitch:
    """Re-read on every check, so a change applies to the next automated order."""

    def __init__(self, path):
        if not isinstance(path, (str, Path)):
            raise ValueError("Kill switch requires a local file path")
        self.path = Path(path)

    def state(self):
        """Return ``"RUNNING"``, ``"HALTED"``, ``"HALTED_UNINITIALIZED"`` or ``"HALTED_INVALID"``."""
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            fd = os.open(self.path, flags)
        except FileNotFoundError:
            return "HALTED_UNINITIALIZED"
        except OSError:
            # Symlink (ELOOP), unreadable file or untraversable directory.
            return "HALTED_INVALID"
        try:
            # Checks and read use the same open descriptor (no lstat/read race).
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077
                    or info.st_size > _MAX_BYTES):
                return "HALTED_INVALID"
            raw = os.read(fd, _MAX_BYTES + 1)
            if len(raw) > _MAX_BYTES:
                return "HALTED_INVALID"
            document = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError):
            return "HALTED_INVALID"
        finally:
            os.close(fd)
        if (type(document) is not dict or set(document) != _FIELDS
                or document["schema_version"] != "1"
                or type(document["automation_halted"]) is not bool):
            return "HALTED_INVALID"
        return "HALTED" if document["automation_halted"] else "RUNNING"

    def halted(self):
        return self.state() != "RUNNING"

    def set(self, halted: bool):
        """Atomically write a private state file (0600).

        An error may come after the change took effect: check ``state`` again.
        """
        if type(halted) is not bool:
            raise ValueError("Kill switch state must be a boolean")
        data = json.dumps({"schema_version": "1", "automation_halted": halted},
                          sort_keys=True).encode("ascii")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".kill-switch-")
        try:
            os.fchmod(fd, 0o600)
            os.write(fd, data)
            os.fsync(fd)
            os.close(fd)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.close(fd)
            except OSError:
                pass
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
        # The rename is durable only once its directory is: a confirmed halt must survive a power loss.
        directory = os.open(self.path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        return self.state()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("file", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--status", action="store_true")
    group.add_argument("--halt", action="store_true")
    group.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    switch = AutomationKillSwitch(args.file)
    state = switch.state() if args.status else switch.set(bool(args.halt))
    print(json.dumps({"sim_automation_kill_switch": state}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
