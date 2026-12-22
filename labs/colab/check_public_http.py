"""Bounded keyless public reads via the native MCP loopback gateway."""
import argparse
from contextlib import asynccontextmanager
from importlib.metadata import version
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import socket
import tempfile
from time import time

import anyio
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from simmer_master.mcp.http import HOST, application
from simmer_master.mcp.oauth import LocalGrant
from simmer_master.mcp_stdio import EvidenceStore, canonical
from simmer_master.rest_reads import SimmerRestReads
import uvicorn

TOOL = "sm_leaderboards"
MODE = "public_mcp_http_read"
PLANS = {
    "featured-weather": (("sm_public_featured_skill_weather", {}),),
    "sdk-agents": (("sm_public_sdk_agent_leaderboard", {"limit":1}),),
    "venue-polymarket": (("sm_public_venue_leaderboard", {"venue":"polymarket","limit":1}),),
    "leaderboard": ((TOOL, {"limit": 1}),),
    "skills-weather": (("sm_skill_catalog", {"category":"weather"}),),
    "core-status": (("sm_get_health", {}), ("sm_get_version_check", {"sdk_version":"0.27.3"})),
}


def _wire_attr(obj, legacy, modern):
    client = version("mcp")
    if client == "1.29.0":
        return getattr(obj, legacy)
    if client == "2.4.0":
        return getattr(obj, modern)
    raise ValueError("Unsupported pinned MCP client")


@asynccontextmanager
async def _wire_stream(url, token):
    # This file is also embedded in the historically pinned Colab cell.
    # Select only the installed, reviewed SDK pin; never retry/fallback.
    client = version("mcp")
    if client == "1.29.0":
        import httpx
        async with httpx.AsyncClient(headers={"Authorization": "Bearer " + token},
                                     trust_env=False, follow_redirects=False) as hc:
            async with streamable_http_client(url, http_client=hc) as (read, write, _):
                yield read, write
    elif client == "2.4.0":
        import httpx2
        async with httpx2.AsyncClient(headers={"Authorization": "Bearer " + token},
                                      trust_env=False, follow_redirects=False) as hc:
            async with streamable_http_client(url, http_client=hc) as (read, write):
                yield read, write
    else:
        raise ValueError("Unsupported pinned MCP client")



def run_public_http(sha, verify_response, profile="leaderboard"):
    if type(profile) is not str or profile not in PLANS:
        raise ValueError("Unknown public QA profile")
    plan = PLANS[profile]
    names = frozenset(name for name, _ in plan)
    out = {"sha": sha, "mode": MODE, "status": "FAILED_CLOSED",
           "tool": TOOL, "transport": "streamable-http-loopback",
           "live_enabled": False, "sim_mutations_enabled": False,
           "hard_real_mcp_promoted": 0, "discovered": 0}
    if profile != "leaderboard":
        out.pop("tool")
        out.update(profile=profile, observations=[])
    token = secrets.token_urlsafe(32)
    grant = LocalGrant(hashlib.sha256(token.encode()).hexdigest(), int(time()) + 60,
                       tools=names)
    reads = SimmerRestReads(catalog_enabled=profile in {"leaderboard","venue-polymarket","sdk-agents","featured-weather"},
                            skills_enabled=profile=="skills-weather", timeout=10)
    if reads.fixture_mode:
        raise ValueError("This probe cannot use a fixture")

    async def drive():
        with tempfile.TemporaryDirectory(prefix="simmer-r32-observation-") as work, socket.socket() as sock:
            evidence = Path(work)
            sock.bind((HOST, 0))
            port = sock.getsockname()[1]
            app = application(port=port, grant=grant, reads=reads, evidence=EvidenceStore(evidence, sha))
            opts = uvicorn.Config(app, host=HOST, port=port, log_level="critical", access_log=False,
                                  proxy_headers=False, timeout_graceful_shutdown=2)
            server = uvicorn.Server(opts)
            async with anyio.create_task_group() as tasks:
                tasks.start_soon(lambda: server.serve(sockets=[sock]))
                try:
                    with anyio.fail_after(25):
                        while not server.started:
                            await anyio.sleep(.01)
                        async with _wire_stream(f"http://{HOST}:{port}/mcp", token) as (read, write):
                            async with ClientSession(read, write) as m:
                                await m.initialize()
                                tools = (await m.list_tools()).tools
                                by_name = {tool.name:tool for tool in tools}
                                if (len(tools) != len(names) or set(by_name) != names
                                        or any(t.annotations is None or _wire_attr(t.annotations, "readOnlyHint", "read_only_hint") is not True
                                               for t in tools)):
                                    raise ValueError("Unexpected loopback tool scope")
                                out["discovered"] = len(names)
                                observations = []
                                for name, args in plan:
                                    record = {"tool":name,"status":"FAILED_CLOSED"}
                                    result = await m.call_tool(name, args)
                                    body = verify_response(result, by_name[name], evidence, sha)
                                    if _wire_attr(result, "isError", "is_error"):
                                        code = body["error"]["code"]
                                        if type(code) is not str or not re.fullmatch(r"[A-Z_]{1,60}", code):
                                            raise ValueError("Invalid error category")
                                        record.update(status="PROVIDER_OBSERVATION_FAILED",code=code)
                                    else:
                                        ref = body["evidence_ref"][7:]
                                        receipt = json.loads((evidence / (ref + ".json")).read_bytes())
                                        projection = hashlib.sha256(canonical(body["data"]).encode()).hexdigest()
                                        if (body.get("source") != "simmer_rest"
                                                or receipt.get("projection_sha256") != projection
                                                or receipt.get("evidence_class") != "local_provider_read_observation"):
                                            raise ValueError("Unbound projection")
                                        record.update(status="PROVIDER_READ_OBSERVED",
                                                      receipt_sha256=ref, projection_sha256=projection)
                                    observations.append(record)
                                if profile == "leaderboard":
                                    out.update(observations[0])
                                else:
                                    out.update(observations=observations,
                                               status="PROVIDER_READ_OBSERVED" if all(
                                                   r["status"]=="PROVIDER_READ_OBSERVED" for r in observations)
                                               else "PROVIDER_OBSERVATION_FAILED")
                finally:
                    server.should_exit = True
    try:
        anyio.run(drive)
    except Exception:
        pass  # No upstream bodies, raw error strings, headers or keys in evidence.
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sha", required=True)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--profile", choices=tuple(PLANS), default="leaderboard")
    args = parser.parse_args()
    helper = runpy.run_path(str(args.repo / "labs" / "colab" / "check_lab.py"))
    sha = helper["pinned_sha"](args.sha)
    with os.fdopen(os.open(args.report, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                   "w", encoding="utf-8") as stream:
        out = run_public_http(sha, helper["verify_response"], args.profile)
        stream.write(json.dumps(out, sort_keys=True) + "\n")
    return int(out["status"] != "PROVIDER_READ_OBSERVED")


if __name__ == "__main__":
    raise SystemExit(main())
