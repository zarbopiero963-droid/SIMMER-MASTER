"""Run a bounded, local-only rollback and fixture teardown qualification."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

from .replay_worker import DB, Job, ReplayWorker
from .rollback import digest, restore, snapshot

PLAN, BUILD, ROLLBACK = "1" * 64, "2" * 64, "3" * 64
JOBS = {"fixture": Job(60, "pr17-synthetic-v2")}


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def qualify(parent=None):
    """Own only a unique scratch directory, never reuse or clean another run."""
    start = monotonic()
    with TemporaryDirectory(prefix="simmer-r18-", dir=parent) as temporary:
        root = Path(temporary)
        source, backups, rollback = (root / n for n in ("source", "backups", "rollback"))
        for path in (source, backups, rollback):
            path.mkdir(mode=0o700)
        worker = ReplayWorker(source, create=True)
        worker.resume(PLAN, BUILD)
        require(worker.step(PLAN, JOBS, BUILD, 180) == "progress", "Initial replay failed")
        # No worker CLI, credentials, or network: crash in an uncommitted local transaction.
        proc = subprocess.run(
            [sys.executable, "-m", "simmer_master.ops.qualification", "--fixture-crash", str(source)],
            capture_output=True, timeout=15, check=False,
        )
        require(proc.returncode == 79, "Fixture child did not reach forced exit")
        worker = ReplayWorker(source, recover=True)
        require(worker.status()["total"] == 1, "Uncommitted receipts escaped rollback")
        worker.pause()
        saved, sha = snapshot(worker, backups)
        require(digest(saved) == sha, "Backup checksum changed")
        try:
            restore(worker, saved, "0" * 64, rollback, ROLLBACK)
        except ValueError as exc:
            require(str(exc) == "Snapshot digest mismatch", "Unexpected restore denial")
        else:
            raise RuntimeError("Bad snapshot checksum was accepted")
        require(not tuple(rollback.iterdir()), "Rejected restore leaked a temporary file")
        restored = restore(worker, saved, sha, rollback, ROLLBACK)
        require(restored.status()["paused"], "Restored journal did not start paused")
        restored.resume(PLAN, ROLLBACK)
        require(restored.step(PLAN, JOBS, ROLLBACK, 180) == "idle", "Repeated a restored slot")
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(
                lambda _: ReplayWorker(rollback).step(PLAN, JOBS, ROLLBACK, 240), range(12)
            ))
        require(outcomes.count("progress") == 1 and outcomes.count("idle") == 11,
                "Concurrent restore created duplicate work")
        require(restored.status()["total"] == 2, "Incorrect restored receipt count")
        require(worker.status()["paused"] and worker.status()["total"] == 1,
                "Original journal was modified by replay on restored copy")
        require(set(p.name for p in backups.iterdir()) == {saved.name}, "Snapshot temporary leaked")
        require(set(p.name for p in rollback.iterdir()) == {DB}, "Restore temporary leaked")
    require(not root.exists(), "Qualification left scratch data behind")
    return {"provenance": "synthetic_offline", "receipts": 2, "duplicate_slots": 0,
            "rejected_corrupt_snapshot": True, "fixture_crash_recovered": True,
            "scratch_removed": True, "elapsed_ms": round((monotonic() - start) * 1000)}


def _crash(root):
    # This internal path is only usable on a fresh qualification-owned synthetic journal.
    import os
    worker = ReplayWorker(root)
    with worker.connect(write=True) as db:
        require(db.execute("SELECT paused,plan,build FROM state").fetchone() == (0, PLAN, BUILD),
                "Not a qualification fixture")
        db.execute("PRAGMA cache_size=2")
        db.executemany("INSERT INTO schedule VALUES('discarded',?,'uncommitted')",
                       ((slot,) for slot in range(1, 1500)))
        os._exit(79)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--fixture-crash":
        _crash(sys.argv[2])
    if len(sys.argv) != 1:
        raise SystemExit("Qualification takes no arguments")
    print(json.dumps(qualify(), sort_keys=True))


if __name__ == "__main__":
    main()
