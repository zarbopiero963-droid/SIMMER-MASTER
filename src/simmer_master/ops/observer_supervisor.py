"""Private, bounded supervision of the fixed local resource observer only."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import selectors
import subprocess
import sys
import time

from . import product_ops as ops, product_setup as setup


def _argv(directory, policy):
    # Reuse the exact installed/loaded package, not a command supplied by input.
    # Isolated Python disables user site and inherited PYTHONPATH. The only
    # import root inserted is the root of this module's own package.
    root = str(Path(__file__).resolve().parents[2])
    code = ("import sys; sys.path.insert(0,sys.argv.pop(1)); "
            "from simmer_master.ops.product_ops import main; raise SystemExit(main())")
    args = [sys.executable, "-I", "-c", code, root, "observe-resources",
            "--filesystem-dir", str(directory)]
    for key, value in policy.items():
        args.extend(("--" + key.replace("_", "-"), str(value)))
    return args


def _collect(proc, duration, gap, *, ram, disk):
    """Bound receipt silence independently of the observer's own clock checks.

    Do not reset the silence deadline for partial bytes or a summary before
    success: valid whole frames are needed, then terminal EOF and exit zero.
    """
    beginning = last_frame = ops._boottime_ns()
    previous = beginning
    absolute = beginning + duration + 3*gap
    buf = bytearray()
    lines = []
    line_count = 0
    summary = False
    total_bytes = 0
    fd = proc.stdout.fileno()
    os.set_blocking(fd, False)

    def remaining():
        nonlocal previous
        now = ops._boottime_ns()
        if now < previous:
            raise setup.SetupError("OBSERVER_SUPERVISOR_CLOCK")
        previous = now
        left = min(last_frame + gap, absolute) - now
        if left <= 0:
            raise setup.SetupError("OBSERVER_SUPERVISOR_TIMEOUT")
        return now, left

    with selectors.DefaultSelector() as selector:
        selector.register(fd, selectors.EVENT_READ)
        while True:
            _, left = remaining()
            ready = selector.select(min(0.5, left/1e9))
            now, _ = remaining()
            if not ready:
                continue
            try:
                chunk = os.read(fd, 4096)
            except BlockingIOError:
                continue
            if not chunk:
                if buf or not summary:
                    raise setup.SetupError("OBSERVER_SUPERVISOR_INCOMPLETE")
                # A child which closed stdout but stayed alive is not successful.
                _, left = remaining()
                try:
                    code = proc.wait(timeout=min(1.0, left/1e9))
                except subprocess.TimeoutExpired:
                    raise setup.SetupError("OBSERVER_SUPERVISOR_EXIT") from None
                remaining()
                if code != 0:
                    raise setup.SetupError("OBSERVER_SUPERVISOR_EXIT")
                return b"".join(lines)
            total_bytes += len(chunk)
            if total_bytes > ops._OBSERVATION_LIMIT:
                raise setup.SetupError("OBSERVER_SUPERVISOR_SIZE")
            buf.extend(chunk)
            while b"\n" in buf:
                offset = buf.index(b"\n")
                if offset == 0 or offset > 4096 or summary:
                    raise setup.SetupError("OBSERVER_SUPERVISOR_FRAME")
                line = bytes(buf[:offset])
                del buf[:offset+1]
                row = setup._json(line)
                line_count += 1
                if line_count > ops._OBSERVATION_MAX_SAMPLES + 1:
                    raise setup.SetupError("OBSERVER_SUPERVISOR_SIZE")
                mode = row.get("mode")
                if mode == "PRIVATE_RESOURCE_OBSERVATION_SAMPLE":
                    if (type(row.get("sample_index")) is not int
                            or row["sample_index"] != line_count
                            or row.get("reason") is not None):
                        raise setup.SetupError("OBSERVER_SUPERVISOR_SAMPLE")
                    # An unexpected low counter or malformed timing frame stops
                    # the observer immediately, even before final transcript verification.
                    available = ops._observation_integer(row.get("ram_available_bytes"))
                    free = ops._observation_integer(row.get("disk_free_bytes"))
                    reported_gap = ops._observation_integer(row.get("gap_upper_bound_ns"))
                    window = ops._observation_integer(row.get("acquisition_window_ns"))
                    if available < ram or free < disk or reported_gap > gap or window > reported_gap:
                        raise setup.SetupError("OBSERVER_SUPERVISOR_STOP_REQUIRED")
                elif mode == "PRIVATE_RESOURCE_OBSERVATION_SUMMARY":
                    if row.get("observation") != "OBSERVATION_COMPLETE" or row.get("reason") is not None:
                        raise setup.SetupError("OBSERVER_SUPERVISOR_STOP_REQUIRED")
                    summary = True
                else:
                    raise setup.SetupError("OBSERVER_SUPERVISOR_FRAME")
                lines.append(line+b"\n")
                now, _ = remaining()
                if not summary:
                    last_frame = now
            if len(buf) > 4096:
                raise setup.SetupError("OBSERVER_SUPERVISOR_FRAME")


def supervise_observer(directory, destination, **policy):
    """Run only the existing read-only observer. No workload/service controls."""
    ops._guard()
    if sys.platform != "linux" or not hasattr(time, "CLOCK_BOOTTIME"):
        raise setup.SetupError("OBSERVER_SUPERVISOR_UNAVAILABLE")
    duration, _, gap = ops._observation_bounds(policy["duration_seconds"],
        policy["interval_seconds"], policy["max_gap_seconds"])
    ram, disk = (ops._threshold(policy[key]) for key in ("min_ram_mib", "min_disk_mib"))
    if ram is None or disk is None:
        raise setup.SetupError("OBSERVATION_THRESHOLDS_REQUIRED")
    # Fail before launch if the filesystem or destination parent is invalid.
    fd = setup._directory(directory)
    os.close(fd)
    target = Path(destination)
    if not target.is_absolute() or target.root != "/" or ".." in target.parts or len(target.parts) < 3:
        raise setup.SetupError("DESTINATION_PATH")
    parent = setup._directory(target.parent)
    try:
        try:
            os.stat(target.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise setup.SetupError("DESTINATION_EXISTS")
    finally:
        os.close(parent)
    # No inherited environment secrets or arbitrary executable/arguments.
    proc = subprocess.Popen(_argv(directory, policy), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={}, close_fds=True)
    try:
        raw = _collect(proc, duration, gap, ram=ram, disk=disk)
    finally:
        try:
            if proc.poll() is None:
                # The only target is our direct, unreaped child; never a supplied
                # PID, service, process group, or unrelated workload.
                proc.kill()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    raise setup.SetupError("OBSERVER_SUPERVISOR_CLEANUP_UNVERIFIED") from None
        finally:
            proc.stdout.close()
    report = ops._verify_observation_bytes(raw, **policy)
    # Private, immutable-by-convention new directory; never overwrite. Verify
    # candidate bytes before publication, no output until after child is gone.
    ops._new_private_file(destination, ops._OBSERVATION_FILE, raw,
                          limit=ops._OBSERVATION_LIMIT)
    return report | {"mode": "PRIVATE_SUPERVISED_RESOURCE_OBSERVATION",
                     "transcript": "OWN_CAPTURE_INTERNAL_CONSISTENCY",
                     "source_provenance": "OWN_OBSERVER_CAPTURE_NOT_HOST_ATTESTATION",
                     "observer_supervision": "COMPLETE",
                     "transcript_sha256": hashlib.sha256(raw).hexdigest(),
                     "automatic_workload_stop": False, "h24": "NOT_RUN"}
