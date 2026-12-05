"""Print JSON readiness and resource counters for the private replay state."""
import argparse
import json
from pathlib import Path
import shutil
import sqlite3
from time import time

from simmer_master.ops.replay_worker import ReplayWorker


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state", type=Path)
    args = parser.parse_args()
    try:
        worker = ReplayWorker(args.state)
        stat = worker.status()
        ready = not stat["paused"] and 0 <= time() - stat["heartbeat"] <= 30
        print(json.dumps({"ready": ready, "disk_free_bytes": shutil.disk_usage(worker.root).free,
                          "mode": "offline_replay"}))
    except (OSError, sqlite3.Error, ValueError):
        print(json.dumps({"ready": False, "mode": "offline_replay"}))
        ready = False
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
