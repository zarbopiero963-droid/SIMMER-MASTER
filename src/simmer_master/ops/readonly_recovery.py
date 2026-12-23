"""Offline recovery-window assessment; no authorization or restart action."""
from __future__ import annotations

import hashlib
from hmac import compare_digest
import os

from . import product_setup as setup

_FILE = "readonly-recovery-evidence.json"
_MAX_FILE = 1024 * 1024
_MAX_SAMPLES = 4096
_MAX_COUNTER = (1 << 63) - 1
_NS = 1_000_000_000
_MIB = 1024 * 1024
_POLICY = {"min_ram_mib", "min_disk_mib", "recovery_ram_mib", "recovery_disk_mib",
           "stable_seconds", "cooldown_seconds", "max_gap_seconds",
           "minimum_samples", "max_attempts"}
_SAMPLE = {"start_ns", "end_ns", "ram_available_bytes", "disk_free_bytes"}
_EVIDENCE = {"schema", "policy", "samples", "stop_confirmed_ns", "now_ns",
             "same_clock_generation", "attempts_used"}


def _integer(value, low=0, high=_MAX_COUNTER):
    if type(value) is not int or not low <= value <= high:
        raise setup.SetupError("RECOVERY_INTEGER_INVALID")
    return value


def _policy(raw):
    if type(raw) is not dict or set(raw) != _POLICY:
        raise setup.SetupError("RECOVERY_POLICY_INVALID")
    out = {}
    out["min_ram_mib"] = _integer(raw["min_ram_mib"], 1536, 1048576)
    out["min_disk_mib"] = _integer(raw["min_disk_mib"], 1024, 1048576)
    for name in ("ram", "disk"):
        out[f"recovery_{name}_mib"] = _integer(raw[f"recovery_{name}_mib"],
                                              out[f"min_{name}_mib"] + 1, 1048576)
    out["stable_seconds"] = _integer(raw["stable_seconds"], 60, 86400)
    out["cooldown_seconds"] = _integer(raw["cooldown_seconds"], 60, 86400)
    out["max_gap_seconds"] = _integer(raw["max_gap_seconds"], 1, 90)
    out["minimum_samples"] = _integer(raw["minimum_samples"], 3, _MAX_SAMPLES)
    out["max_attempts"] = _integer(raw["max_attempts"], 1, 5)
    return out


def _samples(raw, now):
    if type(raw) is not list or len(raw) > _MAX_SAMPLES:
        raise setup.SetupError("RECOVERY_SAMPLES_INVALID")
    samples = []
    previous_start = previous_end = None
    for item in raw:
        if type(item) is not dict or set(item) != _SAMPLE:
            raise setup.SetupError("RECOVERY_SAMPLE_INVALID")
        start, end = _integer(item["start_ns"]), _integer(item["end_ns"])
        if (start > end or end > now or previous_start is not None
                and (start <= previous_start or start < previous_end)):
            raise setup.SetupError("RECOVERY_CLOCK_INVALID")
        ram, disk = item["ram_available_bytes"], item["disk_free_bytes"]
        if ram is not None:
            ram = _integer(ram)
        if disk is not None:
            disk = _integer(disk)
        samples.append((start, end, ram, disk))
        previous_start, previous_end = start, end
    return samples


def assess_recovery(evidence):
    """Assess caller-supplied evidence. Even a satisfied window never authorizes launch."""
    setup._financial_guard()
    if (type(evidence) is not dict or set(evidence) != _EVIDENCE
            or type(evidence["schema"]) is not int or evidence["schema"] != 1
            or type(evidence["same_clock_generation"]) is not bool):
        raise setup.SetupError("RECOVERY_EVIDENCE_INVALID")
    policy = _policy(evidence["policy"])
    now = _integer(evidence["now_ns"])
    stop = evidence["stop_confirmed_ns"]
    used = evidence["attempts_used"]
    if stop is not None:
        stop = _integer(stop, 0, now)
    if used is not None:
        used = _integer(used)
    samples = _samples(evidence["samples"], now)
    if stop is not None and any(start < stop for start, _, _, _ in samples):
        raise setup.SetupError("RECOVERY_SAMPLE_BEFORE_STOP")
    output = {"schema": "PRIVATE_READONLY_RECOVERY_ASSESSMENT_V1",
              "assessment": "RECOVERY_NOT_SATISFIED", "reason": None,
              "evidence_scope": "SUPPLIED_EVIDENCE_ONLY",
              "source_provenance": "NOT_ATTESTED",
              "stop_identity": "NOT_ATTESTED",
              "clock_generation": "NOT_ATTESTED",
              "retry_history": "NOT_ATTESTED",
              "observed_samples": len(samples),
              "stable_samples": 0, "guaranteed_span_ns": 0,
              "max_gap_seconds": policy["max_gap_seconds"],
              "policy": policy, "automatic_restart": False,
              "launch_authorized": False, "readiness": "NOT_VERIFIED",
              "h24": "NOT_RUN"}
    if stop is None or used is None or not evidence["same_clock_generation"]:
        return output | {"reason": "STOP_OR_HISTORY_NOT_ESTABLISHED"}
    if used >= policy["max_attempts"]:
        return output | {"reason": "RETRY_LIMIT_REACHED"}
    if not samples:
        return output | {"reason": "NO_SAMPLES"}

    gap = policy["max_gap_seconds"] * _NS
    ram_floor = policy["recovery_ram_mib"] * _MIB
    disk_floor = policy["recovery_disk_mib"] * _MIB
    count = 0
    first_end = previous_start = None
    last_reason = "RECOVERY_WINDOW_TOO_SHORT"
    for start, end, ram, disk in samples:
        # Count only a suffix of valid acquisition windows, bounded by the
        # worst possible inter-counter gap (current end - previous start).
        if (previous_start is not None and end - previous_start > gap):
            count, first_end = 0, None
        if end - start > gap:
            count, first_end = 0, None
            last_reason = "ACQUISITION_GAP"
        elif ram is None or disk is None:
            count, first_end = 0, None
            last_reason = "COUNTER_UNAVAILABLE"
        elif ram < ram_floor or disk < disk_floor:
            count, first_end = 0, None
            last_reason = "RECOVERY_THRESHOLD_NOT_MET"
        else:
            if first_end is None:
                first_end = end
            count += 1
            last_reason = "RECOVERY_WINDOW_TOO_SHORT"
        previous_start = start

    last_start = samples[-1][0]
    if now - last_start > gap:
        return output | {"reason": "STALE_SAMPLE"}
    span = max(0, last_start - first_end) if first_end is not None else 0
    output.update(stable_samples=count, guaranteed_span_ns=span)
    if (count < policy["minimum_samples"] or span < policy["stable_seconds"] * _NS):
        return output | {"reason": last_reason}
    if now - stop < policy["cooldown_seconds"] * _NS:
        return output | {"reason": "COOLDOWN_NOT_ELAPSED"}
    return output | {"assessment": "RECOVERY_WINDOW_SATISFIED", "reason": None}


def assess_pinned_evidence(directory, expected_sha256):
    """Read only one private file and verify its external exact byte pin."""
    setup._financial_guard()
    if type(expected_sha256) is not str or not setup._SHA.fullmatch(expected_sha256):
        raise setup.SetupError("RECOVERY_PIN_INVALID")
    fd = setup._directory(directory)
    try:
        raw = setup._file(fd, _FILE, _MAX_FILE, secret=True)
    finally:
        os.close(fd)
    if not compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha256):
        raise setup.SetupError("RECOVERY_PIN_MISMATCH")
    return assess_recovery(setup._json(raw)) | {"evidence_pin": "MATCHED_EXACT_BYTES"}
