"""Bounded offline replay launcher; no provider credentials, routes or writers."""
import argparse
import json
import os
from pathlib import Path
import signal
import sqlite3
from threading import Event
from time import time

from ..financial_policy import require_sim_process
from ..provider_http import ProviderError
from .replay_worker import ReplayWorker, configured_manifest, scalar, SHA
from .rollback import restore, snapshot
from .watchdog import signal_manager


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    verbs = parser.add_subparsers(dest="action", required=True)
    for action in ("init", "pause", "status", "health"):
        verbs.add_parser(action)
    for action in ("resume", "run"):
        cmd = verbs.add_parser(action)
        cmd.add_argument("--manifest", required=True, type=Path)
        cmd.add_argument("--artifact-sha256", required=True)
        if action == "run":
            cmd.add_argument("--once", action="store_true")
    backup = verbs.add_parser("snapshot")
    backup.add_argument("--destination", required=True, type=Path)
    rollback = verbs.add_parser("restore")
    rollback.add_argument("--source", required=True, type=Path)
    rollback.add_argument("--source-sha", required=True)
    rollback.add_argument("--destination", required=True, type=Path)
    rollback.add_argument("--artifact-sha256", required=True)
    args = parser.parse_args()
    try:
        require_sim_process(os.environ)
        worker = ReplayWorker(args.state_dir, create=args.action == "init", recover=args.action == "run")
        if args.action == "init":
            return
        if args.action == "pause":
            worker.pause()
            return
        if args.action in {"status", "health"}:
            result = worker.status()
            if args.action == "status":
                print(json.dumps(result,sort_keys=True))
            elif result["paused"] or not 0 <= time()-result["heartbeat"] <= 30:
                raise SystemExit(1)
            return
        if args.action == "snapshot":
            path, sha = snapshot(worker,args.destination)
            print(json.dumps({"filename":path.name,"sha256":sha}))
            return
        if args.action == "restore":
            restore(worker,args.source,args.source_sha,args.destination,args.artifact_sha256)
            return
        plan = configured_manifest(args.manifest)
        build = scalar(args.artifact_sha256,SHA)
        if args.action == "resume":
            worker.resume_plan(plan,build)
            return
        stop = Event()
        for sig in (signal.SIGINT,signal.SIGTERM):
            signal.signal(sig,lambda *_:stop.set())
        state = worker.step_plan(plan,build)
        signal_manager("READY=1\nSTATUS=Offline replay: " + state)
        while not args.once and not stop.wait(5):
            state = worker.step_plan(plan,build)
            signal_manager("WATCHDOG=1\nSTATUS=Offline replay: " + state)
        signal_manager("STOPPING=1")
    except (ValueError, sqlite3.Error, OSError, ProviderError):
        parser.exit(2, "Offline replay refused: check private state, pause, manifest and release pin.\n")


if __name__ == "__main__":
    main()
