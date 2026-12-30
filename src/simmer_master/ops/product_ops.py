"""Private diagnostics, inert setup transfer and bounded own read-only test children; not a general service controller."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
from hmac import compare_digest
import json
import os
import re
from pathlib import Path
import secrets
import stat
import sys
import time

from . import health_inbox
from . import product_setup as setup

BACKUP = "setup-backup.json"
DRAFT = "setup.draft.json"
MARKED_BACKUP = "setup-backup.v2.json"
MARKED_DRAFT = "setup.draft.v2.json"
ATOMIC_PUBLICATION = "atomic-v1"
MARKED_PUBLICATION = "marked-directory-v2"
_PUBLICATIONS = (ATOMIC_PUBLICATION, MARKED_PUBLICATION)
_LIMIT = 16384
_KIND = "TORONTO_PRIVATE_SETUP_DRAFT_V1"
_MANIFEST = "manifest.json"
_MANIFEST_LIMIT = 1024 * 1024
# Same wheel name/entry cap as the U98 sealed wheelhouse installer.
_MANIFEST_WHEEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.whl")
_MANIFEST_APP_PREFIX = "simmer_master-"


def _status(**fields):
    return {"network": "NOT_RUN", "provider_calls": 0, "public_ingress": False,
            "service_started": False, "live_enabled": False, "write_enabled": False,
            "operational_certification": "NOT_RUN", **fields}


def _guard():
    setup._financial_guard()


def plan():
    return _status(mode="PLAN_ONLY", capabilities=["PRIVATE_STATIC_DIAGNOSTICS",
                   "NON_SECRET_SETUP_BACKUP", "INERT_SETUP_DRAFT_RESTORE",
                   "PRIVATE_RESOURCE_OBSERVATION", "PINNED_UPDATE_MANIFEST_COMPARISON",
                   "PINNED_RESOURCE_TRANSCRIPT_VERIFICATION", "PRIVATE_OBSERVER_SUPERVISION",
                   "BOUNDED_PRIVATE_READONLY_WORKLOAD_SUPERVISION", "PRIVATE_CPU_INTERVAL_DIAGNOSTICS", "PRIVATE_CGROUP_LOCAL_DIAGNOSTICS", "PRIVATE_READONLY_RECOVERY_ASSESSMENT", "PRIVATE_LOG_FOOTPRINT",
                   "PRIVATE_HEALTH_INBOX_CONSULTATION", "PRIVATE_HEALTH_INBOX_BACKUP_VERIFY"],
                   health_inbox={
                       "consultation_actions": ["health-inbox-report", "health-inbox-summary",
                                                "health-inbox-query", "health-inbox-verify-backup"],
                       "local_state_actions": ["health-inbox-init", "health-inbox-ack",
                                               "health-inbox-resolve", "health-inbox-backup",
                                               "health-inbox-restore"],
                       "consultation_requires": "POSIX_PRIVATE_DIRECTORY",
                       "backup_restore_requires": "LINUX_PRIVATE_DISJOINT_DESTINATION",
                       "windows": "UNSUPPORTED",
                       "timestamp_search": "UNSUPPORTED_SCHEMA1",
                       "operational_certification": "NOT_RUN",
                   },
                   excluded=["SECRETS", "DATABASES", "TOKEN_OR_GRANT_TRANSFER", "SERVICE_CONTROL",
                             "H24", "REMOTE_INGRESS", "PROVIDER_QUALIFICATION"],
                   service_control_scope="NO_EXTERNAL_OR_PERSISTENT_CONTROL; OWN_READONLY_CHILD_ONLY")


def _setup_config(directory):
    fd = setup._directory(directory)
    try:
        return setup._config(setup._file(fd, setup.CONFIG_FILE, _LIMIT, secret=True))
    finally:
        os.close(fd)


def _threshold(value):
    if value is not None and (type(value) is not int or not 1 <= value <= 1048576):
        raise setup.SetupError("RESOURCE_THRESHOLD_INVALID")
    return value * 1024 * 1024 if value is not None else None


def _assessment(value, threshold):
    if threshold is None:
        return "NOT_CONFIGURED"
    if value is None or value < 0:
        return "NOT_VERIFIABLE"
    return "ABOVE_OR_EQUAL_THRESHOLD" if value >= threshold else "BELOW_THRESHOLD"


def diagnose(directory, release_dir=None, *, min_ram_mib=None, min_disk_mib=None):
    """Never read introspection-secret/read.env or assemble/listen on MCP."""
    _guard()
    ram = _threshold(min_ram_mib)
    disk = _threshold(min_disk_mib)
    cfg = _setup_config(directory)
    artifact = setup._artifact(cfg, release_dir)
    resources = setup._resources(release_dir if artifact == "MATCHED_LOCAL_INSTALL_RECEIPT" else None)
    return _status(mode="PRIVATE_STATIC_DIAGNOSTICS", profile=cfg.profile,
                   configuration="PRIVATE_SCHEMA_VALID", artifact=artifact,
                   source_provenance="NOT_ATTESTED_BY_RECEIPT", credentials="NOT_INSPECTED",
                   resource_check=resources, thresholds={"ram_available": _assessment(resources["ram_available_bytes"], ram),
                   "disk_free": _assessment(resources["disk_free_bytes"], disk)},
                   thresholds_mib={"ram": min_ram_mib, "disk": min_disk_mib},
                   readiness="NOT_VERIFIED", port_check="NOT_RUN", h24="NOT_RUN")




_LOG_ENTRY_LIMIT = 4096
_LOG_BYTE_LIMIT = (1 << 63) - 1


def _log_metadata(info):
    # atime is intentionally excluded: enumerating a directory can update it.
    return (info.st_dev, info.st_ino, info.st_mode, info.st_uid, info.st_gid,
            info.st_nlink, info.st_size, info.st_blocks, info.st_mtime_ns,
            info.st_ctime_ns)


def _log_snapshot(fd, origin):
    if (not stat.S_ISDIR(origin[2]) or stat.S_IMODE(origin[2]) != 0o700
            or origin[3] != os.geteuid()):
        raise setup.SetupError("LOG_DIRECTORY_NOT_PRIVATE")
    entries = {}
    inodes = set()
    logical = allocated = 0
    with os.scandir(fd) as listing:
        for entry in listing:
            name = entry.name
            if len(entries) >= _LOG_ENTRY_LIMIT or name in entries:
                raise setup.SetupError("LOG_ENTRY_LIMIT_OR_DUPLICATE")
            # No entry is opened. Do not follow links or traverse directories.
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                    or info.st_uid != os.geteuid()
                    or stat.S_IMODE(info.st_mode) != 0o600
                    or info.st_dev != origin[0]
                    or info.st_size < 0 or info.st_blocks < 0):
                raise setup.SetupError("LOG_ENTRY_NOT_PRIVATE_REGULAR")
            identity = (info.st_dev, info.st_ino)
            if identity in inodes:
                raise setup.SetupError("LOG_ENTRY_IDENTITY_DUPLICATE")
            inodes.add(identity)
            entries[name] = _log_metadata(info)
            logical += info.st_size
            allocated += info.st_blocks * 512
            if max(logical, allocated) > _LOG_BYTE_LIMIT:
                raise setup.SetupError("LOG_COUNTER_LIMIT")
    if _log_metadata(os.fstat(fd)) != origin:
        raise setup.SetupError("LOG_DIRECTORY_CHANGED")
    return entries, logical, allocated


def inspect_log_footprint(directory, *, max_bytes):
    """Bounded flat metadata-only comparison; no log content, deletion or rotation."""
    _guard()
    if type(max_bytes) is not int or not 1 <= max_bytes <= _LOG_BYTE_LIMIT:
        raise setup.SetupError("LOG_THRESHOLD_INVALID")
    first = setup._directory(directory)
    try:
        origin = _log_metadata(os.fstat(first))
        snapshot = _log_snapshot(first, origin)
        # Re-open the caller's path through the same no-symlink private guard.
        second = setup._directory(directory)
        try:
            if _log_metadata(os.fstat(second)) != origin:
                raise setup.SetupError("LOG_DIRECTORY_CHANGED")
            if _log_snapshot(second, origin) != snapshot:
                raise setup.SetupError("LOG_ENTRIES_CHANGED")
            if _log_metadata(os.fstat(first)) != origin:
                raise setup.SetupError("LOG_DIRECTORY_CHANGED")
        finally:
            os.close(second)
    finally:
        os.close(first)
    entries, logical, allocated = snapshot
    return _status(mode="PRIVATE_LOG_FOOTPRINT", observation="TWO_METADATA_PASSES_MATCH",
                   file_count=len(entries), logical_bytes=logical,
                   allocated_bytes=allocated, max_bytes=max_bytes,
                   footprint_assessment="WITHIN_LIMIT" if max(logical, allocated) <= max_bytes else "LIMIT_EXCEEDED",
                   log_contents_read=False, log_action="NONE", atomic_snapshot=False,
                   resource_headroom="NOT_VERIFIED", h24="NOT_RUN")


def _manifest(directory, expected_sha256):
    """Read one bounded, private U98 manifest, not any wheel or receipt."""
    if type(expected_sha256) is not str or not setup._SHA.fullmatch(expected_sha256):
        raise setup.SetupError("UPDATE_MANIFEST_PIN_INVALID")
    fd = setup._directory(directory)
    try:
        # A manifest is declared package metadata, not a credential file.
        # Pin the exact bytes actually read, never a later pathname lookup.
        raw = setup._file(fd, _MANIFEST, _MANIFEST_LIMIT, secret=False)
    finally:
        os.close(fd)
    if not compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha256):
        raise setup.SetupError("UPDATE_MANIFEST_PIN_MISMATCH")
    value = setup._json(raw)
    if (set(value) != {"schema", "wheels"} or type(value["schema"]) is not int
            or value["schema"] != 1):
        raise setup.SetupError("UPDATE_MANIFEST_SCHEMA")
    wheels = value["wheels"]
    if (type(wheels) is not dict or not 1 <= len(wheels) <= 512
            or len({name.lower() for name in wheels}) != len(wheels)
            or any(not _MANIFEST_WHEEL.fullmatch(name) or type(digest) is not str
                   or not setup._SHA.fullmatch(digest) for name, digest in wheels.items())):
        raise setup.SetupError("UPDATE_MANIFEST_WHEELS")
    app = [name for name in wheels if name.startswith(_MANIFEST_APP_PREFIX)]
    if len(app) != 1:
        raise setup.SetupError("UPDATE_MANIFEST_APPLICATION")
    return app[0], wheels


def _manifest_delta(current, candidate):
    old_names, new_names = current.keys(), candidate.keys()
    return {"unchanged": sum(current[n] == candidate[n] for n in old_names & new_names),
            "hash_changed": sum(current[n] != candidate[n] for n in old_names & new_names),
            "removed": len(old_names - new_names), "added": len(new_names - old_names)}


def compare_update_manifests(current_dir, candidate_dir, *,
                             current_sha256, candidate_sha256):
    """Compare owner-pinned declarations; not a wheel check or update action."""
    _guard()
    old_app, old = _manifest(current_dir, current_sha256)
    new_app, new = _manifest(candidate_dir, candidate_sha256)
    if old == new:
        comparison = ("IDENTICAL_PINNED_MANIFEST" if current_sha256 == candidate_sha256
                      else "DIFFERENT_BYTES_SAME_WHEEL_DECLARATIONS")
    else:
        comparison = "DIFFERENT_WHEEL_DECLARATIONS"
    if old_app != new_app:
        application = "APPLICATION_WHEEL_NAME_CHANGED"
    elif old[old_app] != new[new_app]:
        application = "APPLICATION_WHEEL_HASH_CHANGED"
    else:
        application = "APPLICATION_WHEEL_DECLARATION_UNCHANGED"
    return _status(mode="PRIVATE_UPDATE_MANIFEST_COMPARISON",
                   comparison=comparison, application=application,
                   manifest_pins="MATCHED_EXACT_BYTES",
                   wheel_declaration_delta=_manifest_delta(old, new),
                   dependency_declaration_delta=_manifest_delta(
                       {n: v for n, v in old.items() if n != old_app},
                       {n: v for n, v in new.items() if n != new_app}),
                   wheel_payload_verification="NOT_RUN",
                   source_provenance="NOT_ATTESTED_BY_PINS",
                   installed_release_identity="NOT_VERIFIED",
                   version_ordering="NOT_INFERRED",
                   compatibility="NOT_VERIFIED",
                   update_action="NONE", activation="BLOCKED_MANIFEST_ONLY",
                   rollback="NOT_RUN", readiness="NOT_VERIFIED", h24="NOT_RUN")


def _observation_bounds(duration_seconds, interval_seconds, max_gap_seconds):
    if any(type(x) is not int or x <= 0 for x in
           (duration_seconds, interval_seconds, max_gap_seconds)):
        raise setup.SetupError("OBSERVATION_TIMING_INVALID")
    if interval_seconds >= max_gap_seconds:
        raise setup.SetupError("OBSERVATION_INTERVAL_NOT_BELOW_GAP")
    return tuple(x * 1_000_000_000 for x in
                 (duration_seconds, interval_seconds, max_gap_seconds))


def _boottime_ns():
    # Unlike CLOCK_MONOTONIC, CLOCK_BOOTTIME includes Linux suspend time.
    # No wall-clock fallback: a gap cannot be hidden by NTP or clock changes.
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def _host_available_ram():
    _, available = setup._host_memory_counters()
    return available


def _sample_resources(fd):
    # Disk availability is tied to the opened directory's filesystem, not CWD.
    # Only metadata is read; the contents of the private directory are unused.
    try:
        usage = os.fstatvfs(fd)
        valid = (usage.f_frsize > 0 and
                 0 <= usage.f_bavail <= usage.f_bfree <= usage.f_blocks)
        disk = usage.f_bavail * usage.f_frsize if valid else None
    except OSError:
        disk = None
    return _host_available_ram(), disk


def observe_resources(directory, *, duration_seconds, interval_seconds,
                      max_gap_seconds, min_ram_mib, min_disk_mib, emit):
    """Foreground, read-only host observation, not a workload/health certificate.

    Each actual sample is emitted immediately; no file writes, child processes,
    signals, network or service actions are performed by this observer. STOP_REQUIRED is an
    instruction to the owner or their separately supervised test, not a kill.
    """
    _guard()
    if not hasattr(time, "CLOCK_BOOTTIME"):
        raise setup.SetupError("BOOTTIME_NOT_AVAILABLE")
    duration, interval, gap = _observation_bounds(
        duration_seconds, interval_seconds, max_gap_seconds)
    ram, disk = _threshold(min_ram_mib), _threshold(min_disk_mib)
    if ram is None or disk is None:
        raise setup.SetupError("OBSERVATION_THRESHOLDS_REQUIRED")
    fd = setup._directory(directory)
    count = 0
    minima = [None, None]
    largest_gap = 0
    try:
        previous_start = previous_end = _boottime_ns()
        first_end = None
        while True:
            sample_start = _boottime_ns()
            values = _sample_resources(fd)
            now = _boottime_ns()
            # RAM and disk are sampled sequentially, at unknown individual
            # instants within each window. Bound *all* inter-counter gaps by
            # current end minus previous start; do not compare only completions.
            clock_ok = (previous_start <= previous_end <= sample_start <= now
                        and (first_end is None or first_end <= previous_end))
            gap_bound = now - previous_start if clock_ok else None
            # Likewise the guaranteed span from the first to latest reading
            # of either counter is current start minus first completion.
            span = (0 if first_end is None else sample_start - first_end) if clock_ok else None
            if first_end is None:
                first_end = now
            if gap_bound is not None:
                largest_gap = max(largest_gap, gap_bound)
            checks = [_assessment(value, threshold)
                      for value, threshold in zip(values, (ram, disk))]
            if not clock_ok:
                reason = "CLOCK_INVALID"
            elif gap_bound > gap:
                reason = "OBSERVATION_GAP"
            elif "NOT_VERIFIABLE" in checks:
                reason = "COUNTER_UNAVAILABLE"
            elif "BELOW_THRESHOLD" in checks:
                reason = "RESOURCE_BELOW_THRESHOLD"
            else:
                reason = None
            count += 1
            for index, value in enumerate(values):
                if value is not None and value >= 0:
                    minima[index] = value if minima[index] is None else min(minima[index], value)
            emit(_status(mode="PRIVATE_RESOURCE_OBSERVATION_SAMPLE",
                         sample_index=count, guaranteed_span_ns=span,
                         unix_time_ns=time.time_ns(), gap_upper_bound_ns=gap_bound,
                         acquisition_window_ns=now-sample_start if clock_ok else None,
                         ram_available_bytes=values[0], disk_free_bytes=values[1],
                         thresholds={"ram_available": checks[0], "disk_free": checks[1]},
                         reason=reason))
            if reason or span >= duration:
                return _status(mode="PRIVATE_RESOURCE_OBSERVATION_SUMMARY",
                               observation="STOP_REQUIRED" if reason else "OBSERVATION_COMPLETE",
                               reason=reason, samples=count, guaranteed_span_ns=span,
                               max_gap_upper_bound_ns=largest_gap, minimum_ram_bytes=minima[0],
                               minimum_disk_bytes=minima[1],
                               thresholds_mib={"ram": min_ram_mib, "disk": min_disk_mib},
                               policy={"duration_seconds": duration_seconds,
                                       "interval_seconds": interval_seconds,
                                       "max_gap_seconds": max_gap_seconds},
                               counters_scope="LINUX_VISIBLE_MEMAVAILABLE_PINNED_FILESYSTEM",
                               workload="NOT_ATTESTED", h24="NOT_RUN",
                               automatic_workload_stop=False)
            previous_start, previous_end = sample_start, now
            # Include report/output delays and suspend in the next gap check.
            # Sleep cannot cause a missed deadline to be silently accepted.
            remaining = first_end + duration - _boottime_ns()
            wait = min(interval, max(0, remaining))
            if wait:
                time.sleep(wait / 1_000_000_000)
    finally:
        os.close(fd)



# Fixed outcomes of the foreground resource observer only.
_HEALTH_REASON_KIND = {
    "RESOURCE_BELOW_THRESHOLD": "RESOURCE_BELOW_THRESHOLD",
    "OBSERVATION_GAP": "OBSERVATION_GAP",
    "COUNTER_UNAVAILABLE": "DIAGNOSTIC_UNAVAILABLE",
    "CLOCK_INVALID": "DIAGNOSTIC_UNAVAILABLE",
}


def _observe_with_health_inbox(directory, inbox_directory, *, emit, **policy):
    """Explicit local opt-in; record a terminal observation before exposing it."""
    # Require explicit prior initialization and validate storage before observation.
    health_inbox.report(inbox_directory)
    incident = None
    terminal_reason = None

    def capture(sample):
        nonlocal incident, terminal_reason
        reason = sample["reason"]
        if reason is not None:
            if reason not in _HEALTH_REASON_KIND or incident is not None:
                raise setup.SetupError("HEALTH_INBOX_OBSERVATION_INVALID")
            incident = health_inbox.record(inbox_directory, _HEALTH_REASON_KIND[reason])
            terminal_reason = reason
            sample = sample | {"health_inbox": {
                "registration": "DURABLE_RECORD_CONFIRMED", "incident": incident}}
        emit(sample)

    summary = observe_resources(directory, emit=capture, **policy)
    if (summary["reason"] != terminal_reason
            or (summary["observation"] == "STOP_REQUIRED") != (incident is not None)):
        raise setup.SetupError("HEALTH_INBOX_OBSERVATION_INVALID")
    return summary | {"health_inbox": (
        {"registration": "DURABLE_RECORD_CONFIRMED", "incident": incident}
        if incident is not None else {"registration": "NO_INCIDENT_REQUIRED"})}


def _health_inbox_action(action, directory, incident_id=None, *, kind=None,
                         resolved=None, acknowledged=None):
    if action == "health-inbox-init":
        health_inbox.initialize(directory)
        result = health_inbox.report(directory)
    elif action == "health-inbox-report":
        result = health_inbox.report(directory)
    elif action == "health-inbox-summary":
        result = health_inbox.summary(directory)
    elif action == "health-inbox-query":
        result = health_inbox.query(directory, incident_id=incident_id, kind=kind,
                                    resolved=resolved, acknowledged=acknowledged)
    elif action == "health-inbox-ack":
        result = health_inbox.acknowledge(directory, incident_id)
    elif action == "health-inbox-resolve":
        result = health_inbox.resolve(directory, incident_id)
    else:
        raise setup.SetupError("ARGUMENTS_INVALID")
    return _status(mode="PRIVATE_LOCAL_HEALTH_INBOX", result=result,
                   action=action, external_delivery="NOT_RUN", h24="NOT_RUN")


_OBSERVATION_FILE = "resource-observation.jsonl"
_OBSERVATION_LIMIT = 8 * 1024 * 1024
_OBSERVATION_MAX_SAMPLES = 10000


def _exact_json(left, right):
    # JSON integers and booleans are distinct (Python equality is not).
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def _observation_integer(value):
    if type(value) is not int or not 0 <= value <= (1 << 63) - 1:
        raise setup.SetupError("OBSERVATION_TRANSCRIPT_INTEGER")
    return value


def verify_resource_transcript(directory, *, expected_sha256, duration_seconds,
                               interval_seconds, max_gap_seconds, min_ram_mib,
                               min_disk_mib):
    """Check a completed observer transcript against independently pinned policy.

    This verifies internal arithmetic and exact bytes, NOT host identity,
    workload execution, acquisition authenticity or continuous health.
    """
    _guard()
    if type(expected_sha256) is not str or not setup._SHA.fullmatch(expected_sha256):
        raise setup.SetupError("OBSERVATION_TRANSCRIPT_PIN")
    duration, interval, max_gap = _observation_bounds(duration_seconds, interval_seconds,
                                              max_gap_seconds)
    ram, disk = _threshold(min_ram_mib), _threshold(min_disk_mib)
    if ram is None or disk is None:
        raise setup.SetupError("OBSERVATION_THRESHOLDS_REQUIRED")
    fd = setup._directory(directory)
    try:
        raw = setup._file(fd, _OBSERVATION_FILE, _OBSERVATION_LIMIT, secret=True)
    finally:
        os.close(fd)
    if not compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha256):
        raise setup.SetupError("OBSERVATION_TRANSCRIPT_PIN_MISMATCH")
    return _verify_observation_bytes(raw, duration_seconds=duration_seconds,
        interval_seconds=interval_seconds, max_gap_seconds=max_gap_seconds,
        min_ram_mib=min_ram_mib, min_disk_mib=min_disk_mib)



class _ObservationTranscriptValidator:
    """Incremental exact validation shared by offline and live observers."""

    def __init__(self, *, duration_seconds, interval_seconds, max_gap_seconds,
                 min_ram_mib, min_disk_mib):
        self.duration, self.interval, self.max_gap = _observation_bounds(
            duration_seconds, interval_seconds, max_gap_seconds)
        self.ram, self.disk = _threshold(min_ram_mib), _threshold(min_disk_mib)
        if self.ram is None or self.disk is None:
            raise setup.SetupError("OBSERVATION_THRESHOLDS_REQUIRED")
        self.policy = {"duration_seconds": duration_seconds,
                       "interval_seconds": interval_seconds,
                       "max_gap_seconds": max_gap_seconds}
        self.thresholds_mib = {"ram": min_ram_mib, "disk": min_disk_mib}
        self.span = 0
        self.previous_window = self.first_window = None
        self.minima = [None, None]
        self.largest_gap = 0
        self.count = 0

    def sample(self, sample):
        self._sample(sample, resource_stop=False)

    def verified_resource_stop(self, sample):
        """Validate a low-resource terminal frame without advancing success state."""
        return self._sample(sample, resource_stop=True)

    def _sample(self, sample, *, resource_stop):
        index = self.count + 1
        if index > _OBSERVATION_MAX_SAMPLES:
            raise setup.SetupError("OBSERVATION_TRANSCRIPT_SIZE")
        if self.span >= self.duration:
            raise setup.SetupError("OBSERVATION_TRANSCRIPT_AFTER_COMPLETION")
        reason = "RESOURCE_BELOW_THRESHOLD" if resource_stop else None
        if sample.get("reason") != reason:
            raise setup.SetupError("OBSERVATION_TRANSCRIPT_STOP_REQUIRED")
        window = _observation_integer(sample.get("acquisition_window_ns"))
        gap = _observation_integer(sample.get("gap_upper_bound_ns"))
        ts = _observation_integer(sample.get("unix_time_ns"))
        if gap > self.max_gap or window > gap:
            raise setup.SetupError("OBSERVATION_TRANSCRIPT_GAP")
        span = self.span
        if self.previous_window is None:
            first_window = window
        else:
            first_window = self.first_window
            delta = gap - window
            if delta < self.previous_window or delta <= 0:
                raise setup.SetupError("OBSERVATION_TRANSCRIPT_CLOCK")
            # sample_start(i)-sample_start(i-1) = gap(i)-window(i).
            # guaranteed_span subtracts the first sample's acquisition window.
            earliest = min(self.duration, self.interval if index == 2 else
                           span + self.previous_window + self.interval)
            span += delta - (first_window if index == 2 else 0)
            if span + 1 < earliest:
                raise setup.SetupError("OBSERVATION_TRANSCRIPT_CADENCE")
        values = [_observation_integer(sample.get(key)) for key in
                  ("ram_available_bytes", "disk_free_bytes")]
        checks = [_assessment(value, threshold)
                  for value, threshold in zip(values, (self.ram, self.disk))]
        if resource_stop:
            if "BELOW_THRESHOLD" not in checks or "NOT_VERIFIABLE" in checks:
                raise setup.SetupError("OBSERVATION_TRANSCRIPT_STOP_REQUIRED")
        elif checks != ["ABOVE_OR_EQUAL_THRESHOLD"] * 2:
            raise setup.SetupError("OBSERVATION_TRANSCRIPT_STOP_REQUIRED")
        expected = _status(mode="PRIVATE_RESOURCE_OBSERVATION_SAMPLE",
                           sample_index=index, guaranteed_span_ns=span,
                           unix_time_ns=ts, gap_upper_bound_ns=gap,
                           acquisition_window_ns=window,
                           ram_available_bytes=values[0], disk_free_bytes=values[1],
                           thresholds={"ram_available": checks[0], "disk_free": checks[1]},
                           reason=reason)
        if not _exact_json(sample, expected):
            raise setup.SetupError("OBSERVATION_TRANSCRIPT_SAMPLE")
        if resource_stop:
            return span
        self.count, self.span = index, span
        self.first_window, self.previous_window = first_window, window
        self.largest_gap = max(self.largest_gap, gap)
        self.minima = [value if old is None else min(old, value)
                       for old, value in zip(self.minima, values)]

    def finish(self, summary):
        if self.count < 2 or self.span < self.duration:
            raise setup.SetupError("OBSERVATION_TRANSCRIPT_INCOMPLETE")
        expected = _status(mode="PRIVATE_RESOURCE_OBSERVATION_SUMMARY",
                           observation="OBSERVATION_COMPLETE", reason=None,
                           samples=self.count, guaranteed_span_ns=self.span,
                           max_gap_upper_bound_ns=self.largest_gap,
                           minimum_ram_bytes=self.minima[0], minimum_disk_bytes=self.minima[1],
                           thresholds_mib=self.thresholds_mib, policy=self.policy,
                           counters_scope="LINUX_VISIBLE_MEMAVAILABLE_PINNED_FILESYSTEM",
                           workload="NOT_ATTESTED", h24="NOT_RUN",
                           automatic_workload_stop=False)
        if not _exact_json(summary, expected):
            raise setup.SetupError("OBSERVATION_TRANSCRIPT_SUMMARY")
        return _status(mode="PRIVATE_RESOURCE_TRANSCRIPT_VERIFICATION",
                       transcript="PIN_MATCHED_INTERNAL_CONSISTENCY",
                       samples=self.count, guaranteed_span_ns=self.span,
                       max_gap_upper_bound_ns=self.largest_gap,
                       minimum_ram_bytes=self.minima[0], minimum_disk_bytes=self.minima[1],
                       source_provenance="NOT_ATTESTED_BY_PIN",
                       host_identity="NOT_VERIFIED", workload="NOT_ATTESTED",
                       automatic_workload_stop=False, h24="NOT_RUN")


def _verify_observation_bytes(raw, **policy):
    validator = _ObservationTranscriptValidator(**policy)
    if len(raw) > _OBSERVATION_LIMIT:
        raise setup.SetupError("OBSERVATION_TRANSCRIPT_SIZE")
    if not raw.endswith(b"\n"):
        raise setup.SetupError("OBSERVATION_TRANSCRIPT_INCOMPLETE")
    lines = raw[:-1].split(b"\n")
    if not 3 <= len(lines) <= _OBSERVATION_MAX_SAMPLES + 1 or any(
            not line or len(line) > 4096 for line in lines):
        raise setup.SetupError("OBSERVATION_TRANSCRIPT_SIZE")
    for line in lines[:-1]:
        validator.sample(setup._json(line))
    return validator.finish(setup._json(lines[-1]))


def _json_bytes(obj):
    raw = (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
    if not raw or len(raw) > _LIMIT:
        raise setup.SetupError("BACKUP_SIZE")
    return raw


def _bundle(cfg):
    # The private payload contains non-secret OAuth identifiers, not credentials.
    # Absolute credential paths and release pins are deliberately not transferred.
    return {"schema": 1, "kind": _KIND, "configuration": {
        "schema": 1, "profile": cfg.profile, "port": cfg.port, "discovery": cfg.discovery,
        "issuer": cfg.issuer, "resource": cfg.resource, "introspection_url": cfg.introspection_url,
        "introspection_client_id": cfg.introspection_client_id, "subject": cfg.subject,
        "read_env_path": None, "artifact_sha256": None,
    }, "read_profile_rebind_required": cfg.read_env_path is not None}


def _validate_bundle(raw):
    obj = setup._json(raw)
    if (set(obj) != {"schema", "kind", "configuration", "read_profile_rebind_required"}
            or type(obj["schema"]) is not int or obj["schema"] != 1 or obj["kind"] != _KIND
            or type(obj["read_profile_rebind_required"]) is not bool):
        raise setup.SetupError("BACKUP_SCHEMA")
    config = obj["configuration"]
    if (type(config) is not dict or set(config) != setup._FIELDS or config["read_env_path"] is not None
            or config["artifact_sha256"] is not None):
        raise setup.SetupError("BACKUP_SCHEMA")
    # Validate the original static schema, using only an inert placeholder for
    # the path needed by account/unified schemas. Never read or transfer any path.
    if config["profile"] in (setup.ACCOUNT, setup.UNIFIED) and not obj["read_profile_rebind_required"]:
        raise setup.SetupError("BACKUP_SCHEMA")
    setup._config(_json_bytes(config | {"read_env_path": "/private/rebind/read.env"
                                        if obj["read_profile_rebind_required"] else None}))
    if raw != _json_bytes(obj):
        raise setup.SetupError("BACKUP_NONCANONICAL")
    return obj


def _rename_noreplace(parent, source, target):
    """Atomic Linux publication. Unsupported kernels/filesystems fail closed."""
    try:
        rename = ctypes.CDLL(None, use_errno=True).renameat2
    except AttributeError:
        raise setup.SetupError("ATOMIC_PUBLICATION_UNAVAILABLE") from None
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(parent, os.fsencode(source), parent, os.fsencode(target), 1) != 0:  # RENAME_NOREPLACE
        raise OSError(ctypes.get_errno(), "ATOMIC_PUBLICATION_FAILED")


def _inode(info):
    return info.st_dev, info.st_ino


def _private_entry(parent, name, fd, *, directory):
    """Compare a name with the original open inode; never follow links."""
    info = os.fstat(fd)
    named = os.stat(name, dir_fd=parent, follow_symlinks=False)
    def private(value):
        mode = stat.S_IMODE(value.st_mode)
        if directory:
            return value.st_uid == os.geteuid() and stat.S_ISDIR(value.st_mode) and mode == 0o700
        return (value.st_uid == os.geteuid() and stat.S_ISREG(value.st_mode)
                and mode == 0o600 and value.st_nlink == 1)
    if _inode(info) != _inode(named) or not private(info) or not private(named):
        raise setup.SetupError("PUBLICATION_IDENTITY_CHANGED")
    return info


def _verify_staged(parent, dirname, child, filename, fd, raw):
    _private_entry(parent, dirname, child, directory=True)
    if set(os.listdir(child)) != {filename}:
        raise setup.SetupError("PUBLICATION_DIRECTORY_CHANGED")
    before = _private_entry(child, filename, fd, directory=False)
    observed = os.pread(fd, len(raw) + 1, 0)
    after = _private_entry(child, filename, fd, directory=False)
    if (observed != raw or after.st_size != len(raw)
            or (before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
               (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
        raise setup.SetupError("PUBLICATION_CONTENT_CHANGED")


def _new_private_file(directory, name, raw, *, limit=_LIMIT):
    """Build a private random sibling, then atomically publish the whole directory.

    Never create/open the requested destination for writing. The newly created
    payload stays open through verification and publication. Hold descriptors,
    verify identity and contents both before and after the atomic no-replace
    rename. An uncertain stage is left untouched for private inspection.
    A process with the same UID can still alter owned files after verification;
    exclusive control of the private parent during this operation is required.
    """
    if type(raw) is not bytes or not raw or len(raw) > limit:
        raise setup.SetupError("PUBLICATION_SIZE")
    target = Path(directory)
    if not target.is_absolute() or target.root != "/" or ".." in target.parts or len(target.parts) < 3:
        raise setup.SetupError("DESTINATION_PATH")
    parent = setup._directory(target.parent)
    try:
        # Avoid creating any stage on a deterministic pre-existing destination.
        try:
            os.stat(target.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise setup.SetupError("DESTINATION_EXISTS")
        stage = ".product-ops-" + secrets.token_hex(16)
        os.mkdir(stage, mode=0o700, dir_fd=parent)
        created = os.stat(stage, dir_fd=parent, follow_symlinks=False)
        child = os.open(stage, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
        try:
            if _inode(created) != _inode(_private_entry(parent, stage, child, directory=True)) or os.listdir(child):
                raise setup.SetupError("PUBLICATION_DIRECTORY_CHANGED")
            # This name is private staging, not a published file. No named
            # temporary file is reopened or linked to the published location.
            fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600, dir_fd=child)
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(os.dup(fd), "wb") as handle:
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.fsync(child)
                _verify_staged(parent, stage, child, name, fd, raw)
                _rename_noreplace(parent, stage, target.name)
                os.fsync(parent)
                # Verify the published directory still denotes the held
                # inode and the exact fd bytes, not a substituted name.
                _verify_staged(parent, target.name, child, name, fd, raw)
                check_parent = setup._directory(target.parent)
                try:
                    if _inode(os.fstat(check_parent)) != _inode(os.fstat(parent)):
                        raise setup.SetupError("PUBLICATION_PARENT_CHANGED")
                finally:
                    os.close(check_parent)
            finally:
                os.close(fd)
        finally:
            os.close(child)
    finally:
        os.close(parent)


def _health_paths(source, destination):
    paths = []
    for value in (source, destination):
        if not isinstance(value, (str, Path)):
            raise setup.SetupError("HEALTH_INBOX_PATH")
        path = Path(value)
        if (not path.is_absolute() or path.root != "/" or ".." in path.parts
                or "\x00" in str(path) or len(path.parts) < 3):
            raise setup.SetupError("HEALTH_INBOX_PATH")
        paths.append(path)
    src, dst = paths
    if src == dst or src in dst.parents or dst in src.parents:
        raise setup.SetupError("HEALTH_INBOX_PATH_OVERLAP")
    return src, dst


def backup_health_inbox(source, destination):
    """Create a new private backup of the exact schema1 service-health bytes."""
    _guard()
    src, dst = _health_paths(source, destination)
    raw = health_inbox._snapshot_bytes(src)
    _new_private_file(dst, health_inbox._BACKUP, raw, limit=health_inbox._MAX_BYTES)
    return _status(mode="PRIVATE_HEALTH_INBOX_BACKUP", sha256=hashlib.sha256(raw).hexdigest())


def restore_health_inbox(backup_directory, expected_sha256, destination):
    """Restore a pinned schema1 backup to a fresh private destination only."""
    _guard()
    if type(expected_sha256) is not str or not setup._SHA.fullmatch(expected_sha256):
        raise setup.SetupError("HEALTH_INBOX_BACKUP_PIN")
    src, dst = _health_paths(backup_directory, destination)
    raw = health_inbox._snapshot_bytes(src, backup=True)
    actual = hashlib.sha256(raw).hexdigest()
    if not compare_digest(actual, expected_sha256):
        raise setup.SetupError("HEALTH_INBOX_BACKUP_PIN")
    _new_private_file(dst, health_inbox._STATE, raw, limit=health_inbox._MAX_BYTES)
    return _status(mode="PRIVATE_HEALTH_INBOX_RESTORED", sha256=actual,
                   history_consultation="FULL_SNAPSHOT_ONLY")


def _publication_mode(mode):
    if type(mode) is not str or mode not in _PUBLICATIONS:
        raise setup.SetupError("PUBLICATION_MODE_INVALID")
    return mode


def _marked_path(directory):
    target = Path(directory)
    if not target.is_absolute() or target.root != "/" or ".." in target.parts or len(target.parts) < 3:
        raise setup.SetupError("DESTINATION_PATH")
    return target


def _check_parent(target, parent):
    anchor = setup._directory(target.parent)
    try:
        if _inode(os.fstat(anchor)) != _inode(os.fstat(parent)):
            raise setup.SetupError("PUBLICATION_PARENT_CHANGED")
    finally:
        os.close(anchor)


def _verify_marked(parent, dirname, child, filename, fd, raw, marker, marker_fd):
    _private_entry(parent, dirname, child, directory=True)
    if set(os.listdir(child)) != {filename, marker}:
        raise setup.SetupError("PUBLICATION_DIRECTORY_CHANGED")
    _private_entry(child, marker, marker_fd, directory=True)
    if os.listdir(marker_fd):
        raise setup.SetupError("PUBLICATION_MARKER_NOT_EMPTY")
    before = _private_entry(child, filename, fd, directory=False)
    observed = os.pread(fd, len(raw) + 1, 0)
    after = _private_entry(child, filename, fd, directory=False)
    if (observed != raw or after.st_size != len(raw)
            or (before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
               (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
        raise setup.SetupError("PUBLICATION_CONTENT_CHANGED")
    _private_entry(child, marker, marker_fd, directory=True)
    _private_entry(parent, dirname, child, directory=True)
    if os.listdir(marker_fd) or set(os.listdir(child)) != {filename, marker}:
        raise setup.SetupError("PUBLICATION_DIRECTORY_CHANGED")


def _new_marked_private_file(directory, name, raw, *, limit=_LIMIT):
    """Explicit marker-last publication; not atomic whole-directory visibility.

    A v1 reader rejects the distinct v2 payload name even before the marker
    exists. Never resume or overwrite an existing destination. An incomplete
    or uncertain result is left private for inspection. The owner must have
    exclusive control of the parent; this is not protection against same-UID
    modification or a guarantee against power loss.
    """
    if name not in (MARKED_BACKUP, MARKED_DRAFT) or type(raw) is not bytes or not raw or len(raw) > limit:
        raise setup.SetupError("PUBLICATION_SIZE_OR_NAME")
    target = _marked_path(directory)
    marker = "COMPLETE-" + hashlib.sha256(raw).hexdigest()
    parent = setup._directory(target.parent)
    try:
        try:
            os.mkdir(target.name, mode=0o700, dir_fd=parent)
        except FileExistsError:
            raise setup.SetupError("DESTINATION_EXISTS") from None
        created = os.stat(target.name, dir_fd=parent, follow_symlinks=False)
        child = os.open(target.name, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=parent)
        try:
            if _inode(created) != _inode(_private_entry(parent, target.name, child, directory=True)) or os.listdir(child):
                raise setup.SetupError("PUBLICATION_DIRECTORY_CHANGED")
            fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                         0o600, dir_fd=child)
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(os.dup(fd), "wb") as handle:
                    handle.write(raw)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.fsync(child)
                os.fsync(parent)
                _verify_staged(parent, target.name, child, name, fd, raw)
                _check_parent(target, parent)
                # The marker is the only logical commit point; mkdir is
                # exclusive and the marker contains no partial byte payload.
                os.mkdir(marker, mode=0o700, dir_fd=child)
                marker_created = os.stat(marker, dir_fd=child, follow_symlinks=False)
                marker_fd = os.open(marker, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=child)
                try:
                    if _inode(marker_created) != _inode(_private_entry(child, marker, marker_fd, directory=True)):
                        raise setup.SetupError("PUBLICATION_IDENTITY_CHANGED")
                    _verify_marked(parent, target.name, child, name, fd, raw, marker, marker_fd)
                    os.fsync(marker_fd)
                    os.fsync(child)
                    os.fsync(parent)
                    _verify_marked(parent, target.name, child, name, fd, raw, marker, marker_fd)
                    _check_parent(target, parent)
                finally:
                    os.close(marker_fd)
            finally:
                os.close(fd)
        finally:
            os.close(child)
    finally:
        os.close(parent)


def _read_marked_backup(directory, expected_sha256):
    target = _marked_path(directory)
    marker = "COMPLETE-" + expected_sha256
    parent = setup._directory(target.parent)
    try:
        child = setup._directory(target)
        try:
            _private_entry(parent, target.name, child, directory=True)
            if set(os.listdir(child)) != {MARKED_BACKUP, marker}:
                raise setup.SetupError("BACKUP_DIRECTORY_LAYOUT")
            marker_fd = os.open(marker, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=child)
            try:
                _private_entry(child, marker, marker_fd, directory=True)
                if os.listdir(marker_fd):
                    raise setup.SetupError("PUBLICATION_MARKER_NOT_EMPTY")
                fd = os.open(MARKED_BACKUP, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC,
                             dir_fd=child)
                try:
                    before = _private_entry(child, MARKED_BACKUP, fd, directory=False)
                    if not 0 < before.st_size <= _LIMIT:
                        raise setup.SetupError("FILE_SIZE")
                    raw = os.pread(fd, _LIMIT + 1, 0)
                    after = _private_entry(child, MARKED_BACKUP, fd, directory=False)
                    if (len(raw) != before.st_size or
                        (before.st_size, before.st_mtime_ns, before.st_ctime_ns) !=
                        (after.st_size, after.st_mtime_ns, after.st_ctime_ns)):
                        raise setup.SetupError("PUBLICATION_CONTENT_CHANGED")
                    if not compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha256):
                        raise setup.SetupError("BACKUP_DIGEST_MISMATCH")
                    _verify_marked(parent, target.name, child, MARKED_BACKUP, fd, raw, marker, marker_fd)
                    _check_parent(target, parent)
                    return raw
                finally:
                    os.close(fd)
            finally:
                os.close(marker_fd)
        finally:
            os.close(child)
    finally:
        os.close(parent)


def backup(directory, destination, *, publication_mode=ATOMIC_PUBLICATION):
    _guard()
    mode = _publication_mode(publication_mode)
    cfg = _setup_config(directory)
    raw = _json_bytes(_bundle(cfg))
    _validate_bundle(raw)
    if mode == MARKED_PUBLICATION:
        _new_marked_private_file(destination, MARKED_BACKUP, raw)
    else:
        _new_private_file(destination, BACKUP, raw)
    return _status(mode="PRIVATE_SETUP_BACKUP", profile=cfg.profile,
                   backup_sha256=hashlib.sha256(raw).hexdigest(),
                   secret_files_included=False, credentials="NOT_INSPECTED",
                   source_provenance="NOT_ATTESTED_BY_DIGEST",
                   **({"publication_mode": mode} if mode == MARKED_PUBLICATION else {}))


def restore(backup_directory, expected_sha256, destination, *,
            backup_publication_mode=ATOMIC_PUBLICATION, destination_publication_mode=ATOMIC_PUBLICATION):
    _guard()
    input_mode = _publication_mode(backup_publication_mode)
    output_mode = _publication_mode(destination_publication_mode)
    if type(expected_sha256) is not str or not setup._SHA.fullmatch(expected_sha256):
        raise setup.SetupError("BACKUP_PIN_INVALID")
    if input_mode == MARKED_PUBLICATION:
        raw = _read_marked_backup(backup_directory, expected_sha256)
    else:
        fd = setup._directory(backup_directory)
        try:
            if set(os.listdir(fd)) != {BACKUP}:
                raise setup.SetupError("BACKUP_DIRECTORY_LAYOUT")
            raw = setup._file(fd, BACKUP, _LIMIT, secret=True)
        finally:
            os.close(fd)
    if not compare_digest(hashlib.sha256(raw).hexdigest(), expected_sha256):
        raise setup.SetupError("BACKUP_DIGEST_MISMATCH")
    obj = _validate_bundle(raw)
    # Neither draft filename is setup.json; neither has a pin or credential
    # path. No OAuth grant, service or release is restored.
    draft = _json_bytes(obj["configuration"])
    if output_mode == MARKED_PUBLICATION:
        _new_marked_private_file(destination, MARKED_DRAFT, draft)
    else:
        _new_private_file(destination, DRAFT, draft)
    return _status(mode="INERT_SETUP_DRAFT_RESTORED", profile=obj["configuration"]["profile"],
                   credentials="NOT_INSPECTED_OR_TRANSFERRED", activation="BLOCKED_DRAFT",
                   independent_owner_rebind_required=True,
                   read_profile_rebind_required=obj["read_profile_rebind_required"],
                   artifact_repin_required=True, source_provenance="NOT_ATTESTED_BY_DIGEST",
                   **({"backup_publication_mode": input_mode, "destination_publication_mode": output_mode}
                      if MARKED_PUBLICATION in (input_mode, output_mode) else {}))


class _PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse validation errors may include a supplied path or argument.
        raise setup.SetupError("ARGUMENTS_INVALID")


def main(argv=None):
    parser = _PrivateParser(description=__doc__)
    subs = parser.add_subparsers(dest="action")
    subs.add_parser("plan")
    diag = subs.add_parser("diagnose")
    diag.add_argument("--config-dir", required=True)
    diag.add_argument("--release-dir")
    diag.add_argument("--min-ram-mib", type=int)
    diag.add_argument("--min-disk-mib", type=int)
    observe = subs.add_parser("observe-resources")
    observe.add_argument("--filesystem-dir", required=True)
    observe.add_argument("--health-inbox-dir")
    for name in ("duration-seconds", "interval-seconds", "max-gap-seconds",
                 "min-ram-mib", "min-disk-mib"):
        observe.add_argument("--" + name, type=int, required=True)
    for action in ("health-inbox-init", "health-inbox-report",
                   "health-inbox-summary", "health-inbox-ack", "health-inbox-resolve"):
        health = subs.add_parser(action)
        health.add_argument("--health-inbox-dir", required=True)
        if action in ("health-inbox-ack", "health-inbox-resolve"):
            health.add_argument("--incident-id", type=int, required=True)
    query = subs.add_parser("health-inbox-query")
    query.add_argument("--health-inbox-dir", required=True)
    query.add_argument("--incident-id", type=int)
    query.add_argument("--kind")
    query.add_argument("--state", choices=("open", "resolved"))
    query.add_argument("--ack", choices=("acknowledged", "unacknowledged"))
    hb = subs.add_parser("health-inbox-backup")
    hb.add_argument("--health-inbox-dir", required=True)
    hb.add_argument("--destination", required=True)
    hv = subs.add_parser("health-inbox-verify-backup")
    hv.add_argument("--backup-dir", required=True)
    hv.add_argument("--expected-sha256", required=True)
    hr = subs.add_parser("health-inbox-restore")
    hr.add_argument("--backup-dir", required=True)
    hr.add_argument("--expected-sha256", required=True)
    hr.add_argument("--destination", required=True)
    subs.add_parser("observe-cgroup")
    footprint = subs.add_parser("inspect-log-footprint")
    footprint.add_argument("--log-dir", required=True)
    footprint.add_argument("--max-bytes", type=int, required=True)
    recovery = subs.add_parser("assess-readonly-recovery")
    recovery.add_argument("--evidence-dir", required=True)
    recovery.add_argument("--expected-sha256", required=True)
    cpu = subs.add_parser("observe-cpu")
    for name in ("interval-seconds", "max-gap-seconds"):
        cpu.add_argument("--" + name, type=int, required=True)
    verify = subs.add_parser("verify-resource-transcript")
    verify.add_argument("--transcript-dir", required=True)
    verify.add_argument("--expected-sha256", required=True)
    for name in ("duration-seconds", "interval-seconds", "max-gap-seconds",
                 "min-ram-mib", "min-disk-mib"):
        verify.add_argument("--" + name, type=int, required=True)
    supervised = subs.add_parser("supervise-resource-observer")
    supervised.add_argument("--filesystem-dir", required=True)
    supervised.add_argument("--destination", required=True)
    for name in ("duration-seconds", "interval-seconds", "max-gap-seconds",
                 "min-ram-mib", "min-disk-mib"):
        supervised.add_argument("--" + name, type=int, required=True)
    workload = subs.add_parser("supervise-readonly-workload")
    workload.add_argument("--capture-verified-resource-stop", action="store_true")
    workload.add_argument("--observe-local-listener", action="store_true")
    for name in ("config-dir", "release-dir", "filesystem-dir", "destination"):
        workload.add_argument("--" + name, required=True)
    for name in ("duration-seconds", "interval-seconds", "max-gap-seconds", "min-ram-mib", "min-disk-mib"):
        workload.add_argument("--" + name, type=int, required=True)
    update = subs.add_parser("compare-update-manifests")
    for name in ("current-dir", "candidate-dir", "current-sha256", "candidate-sha256"):
        update.add_argument("--" + name, required=True)
    b = subs.add_parser("backup")
    b.add_argument("--config-dir", required=True)
    b.add_argument("--destination", required=True)
    b.add_argument("--publication-mode", choices=_PUBLICATIONS, default=ATOMIC_PUBLICATION)
    r = subs.add_parser("restore")
    r.add_argument("--backup-dir", required=True)
    r.add_argument("--expected-sha256", required=True)
    r.add_argument("--destination", required=True)
    r.add_argument("--backup-publication-mode", choices=_PUBLICATIONS, default=ATOMIC_PUBLICATION)
    r.add_argument("--destination-publication-mode", choices=_PUBLICATIONS, default=ATOMIC_PUBLICATION)
    args = None
    try:
        args = parser.parse_args(argv)
        if args.action in (None, "plan"):
            report = plan()
        elif args.action == "diagnose":
            report = diagnose(args.config_dir, args.release_dir, min_ram_mib=args.min_ram_mib,
                              min_disk_mib=args.min_disk_mib)
        elif args.action == "observe-resources":
            policy = dict(duration_seconds=args.duration_seconds,
                          interval_seconds=args.interval_seconds, max_gap_seconds=args.max_gap_seconds,
                          min_ram_mib=args.min_ram_mib, min_disk_mib=args.min_disk_mib,
                          emit=lambda sample: print(json.dumps(sample, sort_keys=True), flush=True))
            if args.health_inbox_dir is None:
                report = observe_resources(args.filesystem_dir, **policy)
            else:
                report = _observe_with_health_inbox(args.filesystem_dir, args.health_inbox_dir,
                                                   **policy)
        elif args.action in ("health-inbox-init", "health-inbox-report",
                             "health-inbox-summary", "health-inbox-ack", "health-inbox-resolve"):
            report = _health_inbox_action(args.action, args.health_inbox_dir,
                                          getattr(args, "incident_id", None))
        elif args.action == "health-inbox-query":
            report = _health_inbox_action(
                args.action, args.health_inbox_dir, args.incident_id, kind=args.kind,
                resolved=None if args.state is None else args.state == "resolved",
                acknowledged=None if args.ack is None else args.ack == "acknowledged")
        elif args.action == "health-inbox-backup":
            report = backup_health_inbox(args.health_inbox_dir, args.destination)
        elif args.action == "health-inbox-verify-backup":
            report = _status(mode="PRIVATE_HEALTH_INBOX_BACKUP_VERIFY",
                             **health_inbox.verify_backup(args.backup_dir,
                                                          args.expected_sha256))
        elif args.action == "health-inbox-restore":
            report = restore_health_inbox(args.backup_dir, args.expected_sha256, args.destination)
        elif args.action == "assess-readonly-recovery":
            from .readonly_recovery import assess_pinned_evidence
            report = _status(mode="PRIVATE_READONLY_RECOVERY_ASSESSMENT",
                             **assess_pinned_evidence(args.evidence_dir, args.expected_sha256))
        elif args.action == "inspect-log-footprint":
            report = inspect_log_footprint(args.log_dir, max_bytes=args.max_bytes)
        elif args.action == "observe-cgroup":
            from .cgroup_observation import observe_local_cgroup
            report = _status(mode="PRIVATE_CGROUP_LOCAL_DIAGNOSTICS", **observe_local_cgroup())
        elif args.action == "observe-cpu":
            from .cpu_observation import observe_cpu
            report = _status(mode="PRIVATE_CPU_INTERVAL_DIAGNOSTICS", **observe_cpu(
                interval_seconds=args.interval_seconds, max_gap_seconds=args.max_gap_seconds))
        elif args.action == "verify-resource-transcript":
            report = verify_resource_transcript(
                args.transcript_dir, expected_sha256=args.expected_sha256,
                duration_seconds=args.duration_seconds, interval_seconds=args.interval_seconds,
                max_gap_seconds=args.max_gap_seconds, min_ram_mib=args.min_ram_mib,
                min_disk_mib=args.min_disk_mib)
        elif args.action == "supervise-resource-observer":
            from .observer_supervisor import supervise_observer
            report = supervise_observer(
                args.filesystem_dir, args.destination, duration_seconds=args.duration_seconds,
                interval_seconds=args.interval_seconds, max_gap_seconds=args.max_gap_seconds,
                min_ram_mib=args.min_ram_mib, min_disk_mib=args.min_disk_mib)
        elif args.action == "supervise-readonly-workload":
            from .readonly_supervisor import supervise_readonly
            stop_options = {"capture_verified_resource_stop": True} if args.capture_verified_resource_stop else {}
            if args.observe_local_listener:
                stop_options["observe_local_listener"] = True
            report = supervise_readonly(args.config_dir, args.release_dir, args.filesystem_dir,
                args.destination, **stop_options, duration_seconds=args.duration_seconds,
                interval_seconds=args.interval_seconds, max_gap_seconds=args.max_gap_seconds,
                min_ram_mib=args.min_ram_mib, min_disk_mib=args.min_disk_mib)
        elif args.action == "compare-update-manifests":
            report = compare_update_manifests(
                args.current_dir, args.candidate_dir, current_sha256=args.current_sha256,
                candidate_sha256=args.candidate_sha256)
        elif args.action == "backup":
            report = backup(args.config_dir, args.destination, publication_mode=args.publication_mode)
        else:
            report = restore(args.backup_dir, args.expected_sha256, args.destination,
                             backup_publication_mode=args.backup_publication_mode,
                             destination_publication_mode=args.destination_publication_mode)
        print(json.dumps(report, sort_keys=True))
        if args.action == "inspect-log-footprint" and report.get("footprint_assessment") != "WITHIN_LIMIT":
            return 2
        if args.action == "assess-readonly-recovery" and report.get("assessment") != "RECOVERY_WINDOW_SATISFIED":
            return 2
        if args.action == "observe-cgroup" and (report.get("hierarchy") == "NOT_VERIFIABLE"
                or "NOT_VERIFIABLE" in report.get("metrics", {}).values()):
            return 2
        if report.get("observation") == "STOP_REQUIRED" or report.get("protective_stop") == "VERIFIED_OWN_CHILDREN_STOPPED":
            return 2
        return 2 if report.get("thresholds") and any(v in ("BELOW_THRESHOLD", "NOT_VERIFIABLE")
                        for v in report["thresholds"].values()) else 0
    except health_inbox.HealthInboxError as exc:
        # A failed write may have reached disk before the error. Never report success.
        report = _status(mode="BLOCKED", code=str(exc), health_inbox="NOT_CONFIRMED")
        print(json.dumps(report, sort_keys=True), file=sys.stderr)
        return 2
    except setup.SetupError as exc:
        report = _status(mode="BLOCKED", code=str(exc))
        if args is not None and args.action == "supervise-readonly-workload":
            # The failure may have happened after a child was launched; the
            # error itself is not a readiness or teardown attestation.
            report.update(service_started=None, service_process_launched="NOT_VERIFIED",
                          owned_children_stopped="NOT_VERIFIED", h24="NOT_RUN",
                          network="NOT_VERIFIED_FOR_WORKLOAD", provider_calls=None, public_ingress_verified="NOT_RUN")
        print(json.dumps(report, sort_keys=True), file=sys.stderr)
        return 2
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        report = _status(mode="BLOCKED", code="PRIVATE_OPERATION_FAILED")
        if args is not None and args.action == "supervise-readonly-workload":
            report.update(service_started=None, service_process_launched="NOT_VERIFIED",
                          owned_children_stopped="NOT_VERIFIED", h24="NOT_RUN",
                          network="NOT_VERIFIED_FOR_WORKLOAD", provider_calls=None, public_ingress_verified="NOT_RUN")
        print(json.dumps(report, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
