"""Synthetic source/destination qualification; never a production migration tool."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import time

from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account, Balance, Ledger, Snapshot
from simmer_master.ops.replay_worker import DB, Job, ReplayWorker
from simmer_master.ops.rollback import digest, restore, snapshot

PLAN = "1" * 64
JOBS = {"fixture": Job(60, "pr17-synthetic-v2")}
ACCOUNT = Account(Profile("fixture", Environment.PAPER), "qa", "portfolio", "USD")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def private(root, name):
    path = root / name
    path.mkdir(mode=0o700)
    return path


def replay_image(worker):
    with worker.connect() as db:
        return db.execute("SELECT job,slot,digest FROM schedule ORDER BY job,slot").fetchall()


def supervise(root, build):
    journal = ReplayWorker(private(root, "origin"), create=True)
    journal.resume(PLAN, build)
    journal.step(PLAN, JOBS, build, 180)
    (root / "ready").touch()
    while True:
        time.sleep(0.1)
        journal.step(PLAN, JOBS, build, 180)


def pause_source(root):
    journal = ReplayWorker(root / "origin")
    require(len(replay_image(journal)) == 1, "Expected one original receipt")
    journal.pause()


def source(root, artifact, build):
    journal = ReplayWorker(root / "origin")
    require(journal.step(PLAN, JOBS, build, 240) == "paused", "Origin was not fenced")
    image, sha = snapshot(journal, artifact)
    ledger = Ledger(root / "ledger.sqlite")
    ledger.open(ACCOUNT, scale=2, units=100)
    ledger.reserve(ACCOUNT, "kept-hold", 40)
    ledger.reserve(ACCOUNT, "released-hold", 10)
    ledger.release(ACCOUNT, "released-hold")
    saved = ledger.snapshot()
    (artifact / "ledger.json").write_text(json.dumps([saved.accounts, saved.reservations]))
    (artifact / "handoff.json").write_text(json.dumps({
        "backup": image.name, "backup_sha256": sha,
        "ledger_sha256": digest(artifact / "ledger.json"),
        "receipts": replay_image(journal), "origin_build": build,
        "origin_paused": journal.status()["paused"],
    }))


def destination(root, artifact, build, expected_sha):
    from simmer_master.ops.rollback import resume_handoff
    info = json.loads((artifact / "handoff.json").read_text())
    require(info["origin_build"] != build and info["origin_paused"],
            "Expected distinct release pins and an offline paused origin")
    transferred = artifact / Path(info["backup"]).name
    require(not transferred.is_symlink() and transferred.is_file(), "Expected plain fixture artifact")
    backup = private(root, "private-transfer") / transferred.name
    shutil.copyfile(transferred, backup).chmod(0o600)
    require(digest(backup) == info["backup_sha256"], "Bad transfer digest")
    source_dir = private(root, "transferred-reference")
    shutil.copyfile(backup, source_dir / DB).chmod(0o600)
    reference = ReplayWorker(source_dir)
    target_dir = private(root, "target")
    try:
        restore(reference, backup, "0" * 64, target_dir, build)
    except ValueError as exc:
        require(str(exc) == "Snapshot digest mismatch" and not list(target_dir.iterdir()),
                "Bad transfer was not rejected cleanly")
    else:
        raise RuntimeError("Bad transfer was accepted")
    target = restore(reference, backup, info["backup_sha256"], target_dir, build)
    require(target.status()["paused"] and target.status()["heartbeat"] == 0,
            "Restored candidate must start paused")
    before = [tuple(row) for row in info["receipts"]]
    require(replay_image(target) == before, "Restore changed receipts")
    manifest = artifact / "handoff.json"
    fence = json.loads((artifact / "fence.json").read_text())
    observed_active = json.loads((artifact / "unfenced.json").read_text())
    require(observed_active["active_state"] == "active" and observed_active["main_pid"] > 0,
            "Missing actual observation of running source")
    for bad in (None, observed_active, {**fence, "restart_denied": False},
                {**fence, "unit_state": "enabled"}, {**fence, "handoff_sha256": "0"*64}):
        try:
            resume_handoff(target, PLAN, build, manifest, expected_sha, bad)
        except ValueError as exc:
            require(str(exc) == "Source fencing not verified" and target.status()["paused"],
                    "Fence refusal changed destination state")
        else:
            raise RuntimeError("Destination accepted unverified source fence")
    print("PASS destination stayed paused with missing or restartable source fence")
    resume_handoff(target, PLAN, build, manifest, expected_sha, fence)
    require(target.step(PLAN, JOBS, build, 180) == "idle", "Restored slot ran twice")
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(lambda _: ReplayWorker(target_dir).step(PLAN, JOBS, build, 240),
                                 range(8)))
    require(outcomes.count("progress") == 1 and outcomes.count("idle") == 7,
            "Concurrent replay duplicated a slot")
    target.pause()
    after = replay_image(target)
    require(len(after) == len(before) + 1 and after[:-1] == before, "Incorrect target receipts")
    fresh_backup, sha = snapshot(target, private(root, "post-update-backup"))
    returning = private(root, "rollback")
    try:
        restore(target, backup, info["backup_sha256"], returning, info["origin_build"])
    except ValueError:
        require(not list(returning.iterdir()), "Stale rollback left data")
    else:
        raise RuntimeError("Rollback accepted stale state")
    replay = restore(target, fresh_backup, sha, returning, info["origin_build"])
    require(replay.status()["paused"] and replay_image(replay) == after,
            "Rollback lost post-update receipt or became active")
    require(reference.status()["paused"] and replay_image(reference) == before,
            "Original transfer reference changed")
    ledger_file = artifact / "ledger.json"
    require(digest(ledger_file) == info["ledger_sha256"], "Ledger transfer digest mismatch")
    accounts, reservations = json.loads(ledger_file.read_text())
    image = Snapshot(tuple(map(tuple, accounts)), tuple(map(tuple, reservations)))
    ledger = Ledger(root / "target-ledger.sqlite")
    ledger.restore(image)
    require(ledger.snapshot() == image and ledger.balance(ACCOUNT) == Balance(2, 60, 40),
            "Ledger accounting differs after transfer")
    ledger.release(ACCOUNT, "kept-hold")
    ledger.reserve(ACCOUNT, "post-update-hold", 25)
    advanced = ledger.snapshot()
    require(ledger.balance(ACCOUNT) == Balance(2, 75, 25), "Wrong advanced balance")
    previous_ledger = Ledger(returning / "ledger.sqlite")
    previous_ledger.restore(advanced)
    require(previous_ledger.snapshot() == advanced, "Advanced accounting lost")
    (root / "expected-rollback.json").write_text(json.dumps(after))
    print("PASS synthetic handoff/paused restore, deduplication, rollback and ledger equivalence")


def restart_previous(root, artifact, build):
    journal = ReplayWorker(root / "rollback")
    expected = [tuple(row) for row in json.loads((root / "expected-rollback.json").read_text())]
    require(journal.status()["paused"] and replay_image(journal) == expected,
            "Previous executable cannot read the preserved checkpoint")
    journal.resume(PLAN, build)
    require(journal.step(PLAN, JOBS, build, 240) == "idle", "Previous release repeated a slot")
    journal.pause()
    ledger = Ledger(root / "rollback" / "ledger.sqlite")
    require(ledger.balance(ACCOUNT) == Balance(2, 75, 25) and
            len(ledger.snapshot().reservations) == 3, "Previous release lost advanced accounting")
    require(replay_image(journal) == expected, "Previous release changed recovered receipts")
    print("PASS previous executable resumed offline without repeating work")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("supervise", "pause-source", "source", "destination", "restart-previous"))
    parser.add_argument("root", type=Path)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("build")
    parser.add_argument("--expected-sha")
    opts = parser.parse_args()
    if opts.phase == "restart-previous":
        return restart_previous(opts.root, opts.artifact, opts.build)
    if opts.phase == "pause-source":
        return pause_source(opts.root)
    if opts.phase == "source":
        return source(opts.root, opts.artifact, opts.build)
    require(not opts.root.exists(), "Use a fresh scratch directory")
    opts.root.mkdir(mode=0o700)
    if opts.phase == "supervise":
        return supervise(opts.root, opts.build)
    return destination(opts.root, opts.artifact, opts.build, opts.expected_sha)


if __name__ == "__main__":
    main()
