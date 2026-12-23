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


class _VerifiedResourceStop(setup.SetupError):
    """Internal signal from the fixed observer, not a cleanup receipt."""

    def __init__(self, received_at, frame_sha256):
        super().__init__("OBSERVER_VERIFIED_RESOURCE_STOP")
        self.received_at = received_at
        self.frame_sha256 = frame_sha256


def _collect(proc, beginning, validator, *, on_sample=None, guard=None, capture_verified_resource_stop=False):
    """Bound receipt silence independently of the observer's own clock checks.

    Do not reset the silence deadline for partial bytes or a summary before
    success: valid whole frames are needed, then terminal EOF and exit zero.
    """
    last_frame = previous = beginning
    gap, duration = validator.max_gap, validator.duration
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
        if guard is not None:
            guard()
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
            received_at, _ = remaining()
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
                    if capture_verified_resource_stop and row.get("reason") == "RESOURCE_BELOW_THRESHOLD":
                        span = validator.verified_resource_stop(row)
                        # The claimed acquisition and gap windows must also fit
                        # independent parent elapsed time, not only the span.
                        window = row["acquisition_window_ns"]
                        full_span = (span + validator.first_window + window
                                     if validator.count else window)
                        if max(full_span, row["gap_upper_bound_ns"]) > received_at - beginning:
                            raise setup.SetupError("OBSERVER_SUPERVISOR_PREMATURE")
                        remaining()  # independent receipt deadline and live child guard
                        raise _VerifiedResourceStop(received_at, hashlib.sha256(line+b"\n").hexdigest())
                    # The exact same incremental validation as the pinned verifier.
                    # No malformed frame can renew the receipt deadline.
                    try:
                        validator.sample(row)
                    except setup.SetupError as exc:
                        if str(exc) == "OBSERVATION_TRANSCRIPT_STOP_REQUIRED":
                            raise setup.SetupError("OBSERVER_SUPERVISOR_STOP_REQUIRED") from None
                        raise
                elif mode == "PRIVATE_RESOURCE_OBSERVATION_SUMMARY":
                    if row.get("observation") != "OBSERVATION_COMPLETE" or row.get("reason") is not None:
                        raise setup.SetupError("OBSERVER_SUPERVISOR_STOP_REQUIRED")
                    validator.finish(row)
                    summary = True
                else:
                    raise setup.SetupError("OBSERVER_SUPERVISOR_FRAME")
                # Independent elapsed bound taken on receipt, never after
                # waiting for a premature child to exit. Span is not a
                # substitute for a real elapsed interval.
                if validator.span > received_at - beginning or (summary and received_at - beginning < duration):
                    raise setup.SetupError("OBSERVER_SUPERVISOR_PREMATURE")
                lines.append(line+b"\n")
                remaining()
                if not summary:
                    if on_sample is not None:
                        on_sample()
                    last_frame = received_at
            if len(buf) > 4096:
                raise setup.SetupError("OBSERVER_SUPERVISOR_FRAME")


def supervise_observer(directory, destination, **policy):
    """Run only the existing read-only observer. No workload/service controls."""
    ops._guard()
    if sys.platform != "linux" or not hasattr(time, "CLOCK_BOOTTIME"):
        raise setup.SetupError("OBSERVER_SUPERVISOR_UNAVAILABLE")
    validator = ops._ObservationTranscriptValidator(**policy)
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
    beginning = ops._boottime_ns()
    proc = subprocess.Popen(_argv(directory, policy), stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={}, close_fds=True)
    try:
        raw = _collect(proc, beginning, validator)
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
