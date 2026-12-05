"""Observe tools/list offline on known local profiles; never invoke a tool."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import anyio
import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from operational_matrix_seed import load
from verify_operational_contracts import verify
from simmer_master.ops.replay_worker import ReplayWorker
from simmer_master.storage.journal import Journal

BASE = "5f618579e6e2670e592dca27076f9e8cb75700db"
ROOT = Path(__file__).resolve().parents[1]
FLAGS = ("CATALOG", "PORTFOLIO", "RISK_READS", "EVENTS", "AGENT_VIEWS", "REPLAY", "PUBLIC_SKILLS")
PROFILES = ("stdio_default", "stdio_reads_opt_in", "stdio_journal", "stdio_order_fixtures",
            "stdio_score_legacy", "stdio_score_maximin", "stdio_offline_worker", "http_loopback")
BASE_TOOLS = {"sm_agent_status", "sm_briefing", "sm_get_health", "sm_get_version_check"}


def digest(tool):
    pair = [tool["inputSchema"], tool["outputSchema"]]
    return sha256(json.dumps(pair, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":")).encode("ascii")).hexdigest()


async def collect(session, *, expected=BASE_TOOLS):
    info = await session.initialize()
    if info.serverInfo.name != "simmer-master":
        raise ValueError("Unexpected server identity")
    page = await session.list_tools()
    if page.nextCursor:
        raise ValueError("Unexpected pagination; census would be incomplete")
    items = [t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in page.tools]
    names = {t["name"] for t in items}
    if len(names) != len(items) or not expected <= names:
        raise ValueError("Duplicate or missing baseline tool")
    return {t["name"]: digest(t) for t in items}


async def stdio(profile):
    with tempfile.TemporaryDirectory(prefix="simmer-audit-profile-") as raw:
        root = Path(raw)
        args = ["-m", "simmer_master.mcp_stdio", "--build-sha", BASE, "--evidence-dir", str(root/"evidence")]
        # No ambient paths, proxy or credentials; do not make integration calls.
        env = {"PYTHONPATH": str(ROOT/"src"), "HOME": str(root), "PATH": "/usr/bin:/bin",
               "NO_PROXY": "*", "PYTHONDONTWRITEBYTECODE": "1"}
        if profile in {"stdio_reads_opt_in", "stdio_order_fixtures"}:
            env.update({"SIMMER_MASTER_ENABLE_" + flag: "1" for flag in FLAGS})
        if profile in {"stdio_journal", "stdio_order_fixtures", "stdio_score_legacy", "stdio_score_maximin"}:
            scope = ("score-fixture" if profile.startswith("stdio_score_") else
                     "orders-fixture" if profile == "stdio_order_fixtures" else "audit-discovery")
            journal = root/"journal"
            journal.mkdir(mode=0o700)
            Journal(journal, scope, create=True)
            args += ["--journal-dir", str(journal), "--journal-scope", scope]
        if profile == "stdio_order_fixtures":
            args += ["--orders-fixture", "--sim-order-fixture"]
        elif profile.startswith("stdio_score_"):
            args += ["--correct-score-fixture"]
            if profile.endswith("maximin"):
                args += ["--dutching-maximin-fixture"]
        elif profile == "stdio_offline_worker":
            worker = root/"worker"
            worker.mkdir(mode=0o700)
            ReplayWorker(worker, create=True)
            args += ["--offline-status-dir", str(worker)]
        params = StdioServerParameters(command=sys.executable, args=args, env=env)
        with anyio.fail_after(25):
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    return await collect(session)


async def loopback():
    # Reuse the repository's tested fixture grant and loopback harness.
    sys.path.insert(0, str(ROOT/"tests"))
    from hard.test_pr16_http import HEADERS, local_app, running
    with anyio.fail_after(25):
        async with running(local_app) as base, httpx.AsyncClient(headers=HEADERS, trust_env=False) as client:
            async with streamable_http_client(base + "/mcp", http_client=client) as (read, write, _):
                async with ClientSession(read, write) as session:
                    return await collect(session)


def run(out):
    subprocess.run(["git", "diff", "--exit-code", BASE, "HEAD", "--", "src", "tests", "contracts/mcp",
                    "FULL_COVERAGE_MATRIX.csv", "pyproject.toml"], cwd=ROOT, check=True)
    subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", "src", "tests", "contracts/mcp",
                    "FULL_COVERAGE_MATRIX.csv", "pyproject.toml"], cwd=ROOT, check=True)
    if version("mcp") != "1.29.0":
        raise ValueError("Use the pinned MCP client")
    registered = {}
    for path in sorted((ROOT/"src/simmer_master").glob("pr*_tools.json")):
        for tool in json.loads(path.read_text(encoding="utf-8")):
            registered[tool["name"]] = (str(path.relative_to(ROOT)), digest(tool))
    verify(ROOT)
    observations = {p: anyio.run(loopback) if p == "http_loopback" else anyio.run(stdio, p) for p in PROFILES}
    if set(observations["stdio_default"]) != BASE_TOOLS or set(observations["http_loopback"]) != BASE_TOOLS:
        raise ValueError("Default surface drift")
    seen = {n for rows in observations.values() for n in rows}
    if seen != set(registered):
        raise ValueError("Packaged names are not exactly accounted for by profiles")
    for p, rows in observations.items():
        for name, actual in rows.items():
            if registered[name][1] != actual:
                raise ValueError("Advertised schema pair differs from pack")
    inventory, canon = load(ROOT)
    canonical = {r["name"] for r in canon}
    supplement = seen - canonical
    if supplement != {"sm_sim_fleet_accounting"}:
        raise ValueError("Unexpected operational supplement")
    with tempfile.TemporaryDirectory() as review_dir:
        subprocess.run([sys.executable, "audit/test_assertion_review.py", "--out", review_dir],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with (Path(review_dir)/"INVENTORY_TEST_CROSSWALK.csv").open(newline="", encoding="utf-8") as file:
            crosswalk = {(r["kind"], r["key"]): r for r in csv.DictReader(file)}
    keys = [("INVENTORY", r["id"], r["tool_canonico_proposto"]) for r in inventory]
    keys += [("CANONICAL_MCP", n, n) for n in sorted(canonical)]
    keys += [("OPERATIONAL_SUPPLEMENT", n, n) for n in sorted(supplement)]
    if set(crosswalk) != {(k, key) for k, key, _ in keys} or len(keys) != 505:
        raise ValueError("Exact inventory/test key drift")
    out.mkdir(parents=True, exist_ok=True)
    with (out/"MCP_PROFILE_DISCOVERY.csv").open("w", newline="", encoding="utf-8") as file:
        w = csv.writer(file, lineterminator="\n")
        w.writerow(("profile","name","pack","observed_schema_pair_sha256","observed_action"))
        for profile in PROFILES:
            for name, actual in sorted(observations[profile].items()):
                w.writerow((profile,name,registered[name][0],actual,"TOOLS_LIST_ONLY"))
    with (out/"KEY_DISCOVERY_XREF.csv").open("w", newline="", encoding="utf-8") as file:
        w = csv.writer(file, lineterminator="\n")
        w.writerow(("kind","key","planned_name","name_in_profiles","runtime_semantics",
                    "assigned_software_test_count","coverage_semantics","authentic_certification"))
        for kind, key, tool in keys:
            profiles = ";".join(p for p in PROFILES if tool in observations[p])
            row = crosswalk[kind, key]
            scope = ("PLANNED_NAME_ONLY_NO_INVENTORY_COVERAGE_INFERRED" if kind == "INVENTORY"
                     else "ADVERTISED_ONLY_NO_INVOCATION" if profiles else "NOT_ADVERTISED_IN_PROBED_PROFILES")
            w.writerow((kind,key,tool,profiles,scope,row["explicit_link_count"],row["audit_state"],"NOT_RUN"))
    stats = {"audited_sha":BASE,"scope":"initialize/tools/list only, local, no provider or tool calls",
             "mcp_client_version":version("mcp"),"profile_counts":{p:len(r) for p,r in observations.items()},
             "union":len(seen),"canonical_advertised_at_least_once":len(canonical & seen),
             "canonical_not_advertised":len(canonical-seen),"supplement_advertised":sorted(supplement),
             "keys_by_kind":dict(Counter(k for k,_,_ in keys)), "authenticated_calls":0,"tool_invocations":0}
    (out/"profile_summary.json").write_text(json.dumps(stats,sort_keys=True,indent=2)+"\n",encoding="utf-8")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    run(p.parse_args().out)
