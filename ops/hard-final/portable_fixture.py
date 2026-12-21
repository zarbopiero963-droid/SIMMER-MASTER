"""Exact-candidate portability exercise with synthetic state; no provider qualification."""
import argparse
import asyncio
from importlib.util import find_spec
import json
from pathlib import Path
import shutil
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from simmer_master.mcp.admin import AdminStore, Principal
from simmer_master.multiprovider.core import Environment, Profile
from simmer_master.multiprovider.ledger import Account, Balance, Ledger, Snapshot
from simmer_master.ops.replay_worker import DB, Job, ReplayWorker
from simmer_master.ops.rollback import digest, restore, resume_handoff, snapshot

BASELINE = "7266c75862f58a85d86dc8d5b2627bfb2011c6d8"
PLAN = "1" * 64
JOBS = {"fixture": Job(60, "pr17-synthetic-v2")}
ACCOUNT = Account(Profile("fixture", Environment.PAPER), "qa", "portfolio", "USD")
BOOT = Path("/proc/sys/kernel/random/boot_id").read_text().strip()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def secure(path):
    path.mkdir(mode=0o700)
    return path


def read(path):
    return json.loads(path.read_text())


def write(path, data):
    with path.open("x") as out:
        json.dump(data, out, sort_keys=True)


def image(worker):
    with worker.connect() as db:
        return [list(row) for row in db.execute("SELECT job,slot,digest FROM schedule ORDER BY job,slot")]


def source(root, output, phase, sha, build):
    journal = ReplayWorker(root / "worker")
    require(journal.status()["paused"], "Source not paused")
    checkpoint, checksum = snapshot(journal, output)
    ledger = Ledger(root / "ledger.sqlite").snapshot()
    write(output / "ledger.json", [ledger.accounts, ledger.reservations])
    write(output / "handoff.json", dict(candidate=sha, build=build, boot=BOOT,
          phase=phase, checkpoint=checkpoint.name, checkpoint_sha=checksum, receipts=image(journal),
          ledger_sha=digest(output / "ledger.json"), **read(root / "release.json")))


async def inspect(root, ledger, phase):
    db_path = root / "admin.sqlite"
    store = AdminStore(db_path)
    client = Principal("fixture-reader", "operator")
    owner = Principal("fixture-owner", "owner")
    base = dict(account="qa", agent="account-level", strategy="account-level", venue="fixture", mode="PAPER")
    export_scope = dict(base, client=client.client, tool="sm_admin_ledger_export")
    dashboard_scope = dict(base, client=client.client, tool="sm_admin_dashboard")
    for scope in (export_scope, dashboard_scope):
        rid = store.propose(owner, "issue", scope=scope, expires=int(time.time()) + 120)
        preview = store.confirmation_preview(owner, rid)
        store.confirm(owner, rid, displayed_peers=tuple(x["grant_id"] for x in preview.get("affected_grants", [])))
    observation = root / "observation.json"
    write(observation, dict(scope=base, service_health="UP", observed_at=int(time.time()),
                           last_feed_at=None, restarts=0))
    observation.chmod(0o600)
    params = StdioServerParameters(command=sys.executable, args=[
        "-I", "-m", "simmer_master.mcp.admin_stdio", "--db", str(db_path), "--client", client.client,
        "mcp", "--role", "operator", "--ledger", str(root / "ledger.sqlite"),
        "--account-key", ACCOUNT.key(), "--observation", str(observation)], cwd=root, env={"HOME": str(root)})
    async with asyncio.timeout(20), stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            names = {tool.name for tool in (await session.list_tools()).tools}
            require(names == {export_scope["tool"], dashboard_scope["tool"]}, "Local admin scope broadened")
            outputs = []
            for scope in (export_scope, dashboard_scope):
                result = await session.call_tool(scope["tool"], {"scope": scope})
                require(not result.isError, "MCP fixture read refused")
                outputs.append(result.structuredContent or json.loads(result.content[0].text))
    export, dashboard = outputs
    available, reserved = (60, 40) if phase == "A" else (75, 25)
    require(ledger.balance(ACCOUNT) == Balance(2, available, reserved), "Ledger mismatch")
    require(export == dict(source="local_mp_ledger", scope=export_scope, portfolio="portfolio",
                           currency="USD", scale=2, available=available, held=reserved, total=100), "Export mismatch")
    require(dashboard == dict(service_health="UP", feed_freshness=None, restarts=0,
                              status="OBSERVED", live=False), "Dashboard mismatch")
    return dict(export=export, dashboard=dashboard)


def supervise(root, phase, sha, build, previous, trusted):
    require("site-packages" in Path(__import__("simmer_master").__file__).parts, "Not installed")
    identity = read(root / "release.json")
    require(identity["release"] == (sha if phase == "B" else BASELINE), "Wrong installed release")
    names = ("polymarket_market_stream", "polymarket_paper_stdio")
    markers = {name: find_spec("simmer_master.multiprovider." + name) for name in names}
    for spec in markers.values():
        require((spec is not None) == (phase == "B"), "Installed runtime has wrong modules")
        if spec is not None:
            require(Path(spec.origin).is_relative_to(Path(sys.prefix).resolve()), "Module outside venv")
    ledger_path = root / "ledger.sqlite"
    recovered = secure(root / "worker")
    if phase == "A":
        worker = ReplayWorker(recovered, create=True)
        worker.resume(PLAN, build)
        require(worker.step(PLAN, JOBS, build, 180) == "progress", "A slot missing")
        ledger = Ledger(ledger_path)
        ledger.open(ACCOUNT, scale=2, units=100)
        ledger.reserve(ACCOUNT, "first", 40)
    else:
        handoff = previous / "handoff.json"
        require(digest(handoff) == trusted, "Untrusted handoff")
        info = read(handoff)
        require(info["phase"] == ("A" if phase == "B" else "B") and
                info["release"] == (BASELINE if phase == "B" else sha) and
                info["application_sha"] != identity["application_sha"], "Unexpected previous release")
        require(info["candidate"] == sha and info["build"] != build and info["boot"] != BOOT, "Source identity mismatch")
        checkpoint = previous / info["checkpoint"]
        require(checkpoint.parent == previous and not checkpoint.is_symlink() and
                digest(checkpoint) == info["checkpoint_sha"], "Wrong checkpoint")
        original = secure(root / "reference")
        shutil.copyfile(checkpoint, original / DB).chmod(0o600)
        existing = ReplayWorker(original)
        worker = restore(existing, original / DB, info["checkpoint_sha"], recovered, build)
        require(worker.status()["paused"] and image(worker) == info["receipts"], "Lossy restore")
        try:
            resume_handoff(worker, PLAN, build, handoff, trusted, None)
        except ValueError:
            require(worker.status()["paused"], "Missing fence did not preserve pause")
        else:
            raise RuntimeError("Restored worker resumed with no fence")
        resume_handoff(worker, PLAN, build, handoff, trusted, read(previous / "fence.json"))
        ledger_source = previous / "ledger.json"
        require(digest(ledger_source) == info["ledger_sha"], "Wrong ledger transfer")
        data = read(ledger_source)
        expected = Snapshot(tuple(map(tuple, data[0])), tuple(map(tuple, data[1])))
        ledger = Ledger(ledger_path)
        ledger.restore(expected)
        require(ledger.snapshot() == expected, "Ledger changed on restore")
        stamp = 180 if phase == "B" else 240
        require(worker.step(PLAN, JOBS, build, stamp) == "idle" and image(worker) == info["receipts"], "Replayed receipt")
        if phase == "B":
            require(worker.step(PLAN, JOBS, build, 240) == "progress", "B slot missing")
            require(image(worker)[:-1] == info["receipts"], "Earlier receipts changed")
            ledger.release(ACCOUNT, "first")
            ledger.reserve(ACCOUNT, "advanced", 25)
        else:
            require(ledger.balance(ACCOUNT) == Balance(2, 75, 25), "Lost B advancement")
    result = asyncio.run(inspect(root, ledger, phase))
    result.update(candidate=sha, build=build, boot=BOOT, phase=phase, receipts=image(worker), classification="OFFLINE_FIXTURE",
                  u39_modules={name: spec is not None for name, spec in markers.items()}, **identity)
    write(root / ".result.tmp", result)
    (root / ".result.tmp").rename(root / "result.json")
    while True:
        time.sleep(0.1)
        worker.step(PLAN, JOBS, build, 180 if phase == "A" else 240)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("supervise", "pause", "source"))
    parser.add_argument("root", type=Path)
    parser.add_argument("phase", choices=("A", "B", "A-return"))
    parser.add_argument("sha")
    parser.add_argument("build")
    parser.add_argument("transfer", type=Path)
    parser.add_argument("trusted", nargs="?", default="none")
    a = parser.parse_args()
    if a.action == "supervise":
        supervise(a.root, a.phase, a.sha, a.build, a.transfer, a.trusted)
    elif a.action == "pause":
        ReplayWorker(a.root / "worker").pause()
    else:
        source(a.root, a.transfer, a.phase, a.sha, a.build)


if __name__ == "__main__":
    main()
