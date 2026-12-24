"""Bounded private supervision of one fixed read-only MCP child and its observer.

No public publication, generic command execution, account write, or restart.
"""
from __future__ import annotations

import ctypes
from dataclasses import asdict
import hashlib
from hmac import compare_digest
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from . import observer_supervisor as observer, product_ops as ops, product_setup as setup

_OBSERVER_FIELDS = ("duration_seconds", "interval_seconds", "max_gap_seconds", "min_ram_mib", "min_disk_mib")


def _child_parent(expected):
    # Install the Linux parent-death signal before serving. Check the race in
    # which the parent has already vanished before the signal was installed.
    if sys.platform != "linux" or os.getppid() != expected:
        raise setup.SetupError("READONLY_PARENT_GONE")
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(1, int(signal.SIGKILL), 0, 0, 0) != 0 or os.getppid() != expected:
        raise setup.SetupError("READONLY_PARENT_GONE")


def _fingerprint(config):
    return hashlib.sha256(json.dumps(asdict(config), sort_keys=True,
        separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def _fixed_child_args(kind, directory, release=None, policy=None, fingerprint=None):
    root = str(Path(__file__).resolve().parents[2])
    code = ("import sys; sys.path.insert(0,sys.argv.pop(1)); "
            "from simmer_master.ops.readonly_supervisor import _child_entry; "
            "raise SystemExit(_child_entry(sys.argv[1:]))")
    argv = [sys.executable, "-I", "-c", code, root, str(os.getpid()), kind, str(directory)]
    if kind == "observe":
        for key in _OBSERVER_FIELDS:
            argv.extend(("--" + key.replace("_", "-"), str(policy[key])))
    elif kind == "serve" and release is not None and type(fingerprint) is str and setup._SHA.fullmatch(fingerprint):
        argv.extend((str(release), fingerprint))
    else:
        raise setup.SetupError("READONLY_CHILD_KIND")
    return argv


def _child_entry(args):
    # No generic executable or route may be selected by a caller.
    try:
        _child_parent(int(args[0]))
        ops._guard()
        if args[1] == "observe" and len(args) == 13:
            if args[3::2] != ["--" + key.replace("_", "-") for key in _OBSERVER_FIELDS]:
                raise setup.SetupError("READONLY_CHILD_ARGUMENTS")
            return ops.main(["observe-resources", "--filesystem-dir", args[2], *args[3:]])
        if args[1] != "serve" or len(args) != 5:
            raise setup.SetupError("READONLY_CHILD_KIND")
        config, secret = setup.load_config(args[2])
        if not setup._SHA.fullmatch(args[4]) or not compare_digest(_fingerprint(config), args[4]):
            raise setup.SetupError("READONLY_CONFIGURATION_CHANGED")
        if config.profile != setup.UNIFIED or setup._artifact(config, args[3]) != "MATCHED_LOCAL_INSTALL_RECEIPT":
            raise setup.SetupError("READONLY_PROFILE_OR_RECEIPT")
        config, app, report = setup._assemble(config, secret, args[3])
        if not report["local_launch_ready"]:
            raise setup.SetupError("READONLY_LAUNCH_PREREQUISITES")
        setup.uvicorn.run(app, host="127.0.0.1", port=config.port, proxy_headers=False,
                          access_log=False, server_header=False, ws="none", timeout_keep_alive=5,
                          limit_concurrency=20, log_level="warning", workers=1, reload=False)
        return 0
    except (setup.SetupError, OSError, ValueError, IndexError, TypeError):
        return 2


def _stop_owned(proc):
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    raise setup.SetupError("READONLY_CLEANUP_UNVERIFIED") from None
    finally:
        if proc.stdout is not None:
            proc.stdout.close()


def _directory_identity(path):
    fd = setup._directory(path)
    try:
        info = os.fstat(fd)
        return info.st_dev, info.st_ino
    finally:
        os.close(fd)


def supervise_readonly(config_dir, release_dir, directory, destination, *,
                       capture_verified_resource_stop=False, observe_local_listener=False, **policy):
    ops._guard()
    if sys.platform != "linux" or not hasattr(time, "CLOCK_BOOTTIME"):
        raise setup.SetupError("READONLY_SUPERVISOR_UNAVAILABLE")
    if type(capture_verified_resource_stop) is not bool:
        raise setup.SetupError("READONLY_STOP_MODE_INVALID")
    if type(observe_local_listener) is not bool:
        raise setup.SetupError("READONLY_LISTENER_MODE_INVALID")
    validator = ops._ObservationTranscriptValidator(**policy)
    if policy["min_ram_mib"] < 1536 or policy["min_disk_mib"] < 1024:
        raise setup.SetupError("READONLY_RESOURCE_FLOOR")
    cfg = ops._setup_config(config_dir)
    if cfg.profile != setup.UNIFIED or setup._artifact(cfg, release_dir) != "MATCHED_LOCAL_INSTALL_RECEIPT":
        raise setup.SetupError("READONLY_PROFILE_OR_RECEIPT")
    fingerprint = _fingerprint(cfg)
    target = Path(destination)
    if not target.is_absolute() or target.root != "/" or ".." in target.parts or len(target.parts) < 3:
        raise setup.SetupError("DESTINATION_PATH")
    scope = (directory, config_dir, release_dir, target.parent)
    identities = tuple(_directory_identity(path) for path in scope)
    if len({dev for dev, _ in identities}) != 1:
        raise setup.SetupError("READONLY_FILESYSTEM_SCOPE")

    def verify_scope():
        if tuple(_directory_identity(path) for path in scope) != identities:
            raise setup.SetupError("READONLY_FILESYSTEM_CHANGED")

    parent = setup._directory(target.parent)
    try:
        info = os.fstat(parent)
        if (info.st_dev, info.st_ino) != identities[-1]:
            raise setup.SetupError("READONLY_FILESYSTEM_CHANGED")
        try:
            os.stat(target.name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise setup.SetupError("DESTINATION_EXISTS")
    finally:
        os.close(parent)
    service = proc = None
    started = None
    resource_stop = None
    listener = None
    def guard():
        if service is not None and service.poll() is not None:
            raise setup.SetupError("READONLY_CHILD_EXIT")
    def on_sample():
        nonlocal service, started
        guard()
        if service is None:
            verify_scope()
            started = ops._boottime_ns()
            service = subprocess.Popen(_fixed_child_args("serve", config_dir, release_dir, fingerprint=fingerprint),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                env={}, close_fds=True)
    beginning = ops._boottime_ns()
    try:
        proc = subprocess.Popen(_fixed_child_args("observe", directory, policy=policy),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={}, close_fds=True)
        try:
            # Keep the legacy call shape/behaviour unless explicitly requested.
            options = {"capture_verified_resource_stop": True} if capture_verified_resource_stop else {}
            raw = observer._collect(proc, beginning, validator, on_sample=on_sample, guard=guard, **options)
            guard()
            if service is None or started is None:
                raise setup.SetupError("READONLY_CHILD_NOT_STARTED")
            if observe_local_listener:
                from .readonly_listener import observe_owned_listener
                listener = observe_owned_listener(service, cfg.port)
            observed_service_span = ops._boottime_ns() - started
            if observed_service_span < 0:
                raise setup.SetupError("READONLY_CLOCK")
        except observer._VerifiedResourceStop as exc:
            if (not capture_verified_resource_stop or service is None or started is None
                    or exc.received_at < started):
                raise setup.SetupError("READONLY_RESOURCE_STOP_NOT_CONFIRMED") from None
            guard()
            resource_stop = exc
    finally:
        try:
            _stop_owned(service)
        finally:
            _stop_owned(proc)
    if resource_stop is not None:
        # A validated low frame alone is not evidence that the services stopped.
        # This branch is reached only if both cleanup calls returned normally.
        if service.poll() is None or proc.poll() is None:
            raise setup.SetupError("READONLY_CLEANUP_UNVERIFIED")
        stopped = ops._boottime_ns()
        if stopped < resource_stop.received_at:
            raise setup.SetupError("READONLY_CLOCK")
        verify_scope()
        if (not compare_digest(_fingerprint(ops._setup_config(config_dir)), fingerprint)
                or setup._artifact(cfg, release_dir) != "MATCHED_LOCAL_INSTALL_RECEIPT"):
            raise setup.SetupError("READONLY_CONFIGURATION_CHANGED")
        verify_scope()
        return ops._status(mode="PRIVATE_READONLY_WORKLOAD_PROTECTIVE_STOP",
            protective_stop="VERIFIED_OWN_CHILDREN_STOPPED", reason="RESOURCE_BELOW_THRESHOLD",
            low_frame_sha256=resource_stop.frame_sha256,
            stop_confirmed_boottime_ns=stopped, owned_children_stopped=True,
            child_process_supervised=True, service_process_launched=True, service_started=None,
            service_readiness="NOT_VERIFIED", provider_authentic="NOT_RUN",
            network="NOT_VERIFIED_FOR_WORKLOAD", provider_calls=None, public_ingress_verified="NOT_RUN",
            transcript="NOT_PUBLISHED_INCOMPLETE", automatic_restart=False, launch_authorized=False,
            source_provenance="OWN_OBSERVER_CAPTURE_NOT_HOST_ATTESTATION", h24="NOT_RUN")
    report = ops._verify_observation_bytes(raw, **policy)
    verify_scope()
    ops._new_private_file(destination, ops._OBSERVATION_FILE, raw, limit=ops._OBSERVATION_LIMIT)
    return report | ({"local_listener_observation": listener} if observe_local_listener else {}) | {"mode": "PRIVATE_READONLY_WORKLOAD_SUPERVISION",
        "transcript_sha256": hashlib.sha256(raw).hexdigest(),
        "child_process_supervised": True, "owned_children_stopped": True,
        "service_process_launched": True, "service_started": None,
        "observed_child_span_ns": observed_service_span, "service_readiness": "NOT_VERIFIED",
        "provider_authentic": "NOT_RUN", "network": "NOT_VERIFIED_FOR_WORKLOAD",
        "provider_calls": None, "public_ingress": False, "public_ingress_verified": "NOT_RUN", "h24": "NOT_RUN",
        "automatic_restart": False, "operational_certification": "NOT_RUN"}
