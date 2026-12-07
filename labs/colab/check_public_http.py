"""One explicit keyless public read via the native MCP loopback gateway."""
import argparse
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
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from simmer_master.mcp.http import HOST, application
from simmer_master.mcp.oauth import LocalGrant
from simmer_master.mcp_stdio import EvidenceStore, canonical
from simmer_master.rest_reads import SimmerRestReads
import uvicorn

TOOL = "sm_leaderboards"
MODE = "public_mcp_http_read"


def run_public_http(sha, verify_response):
    out = {"sha": sha, "mode": MODE, "status": "FAILED_CLOSED",
           "tool": TOOL, "transport": "streamable-http-loopback",
           "live_enabled": False, "sim_mutations_enabled": False,
           "hard_real_mcp_promoted": 0, "discovered": 0}
    token = secrets.token_urlsafe(32)
    grant = LocalGrant(hashlib.sha256(token.encode()).hexdigest(), int(time()) + 60,
                       tools=frozenset({TOOL}))
    reads = SimmerRestReads(catalog_enabled=True, timeout=10)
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
                        async with httpx.AsyncClient(headers={"Authorization": "Bearer " + token},
                                                     trust_env=False, follow_redirects=False) as hc:
                            async with streamable_http_client(
                                f"http://{HOST}:{port}/mcp", http_client=hc,
                            ) as (read, write, _):
                                async with ClientSession(read, write) as m:
                                    await m.initialize()
                                    tools = (await m.list_tools()).tools
                                    if len(tools) != 1 or tools[0].name != TOOL or tools[0].annotations.readOnlyHint is not True:
                                        raise ValueError("Unexpected loopback tool scope")
                                    out["discovered"] = 1
                                    result = await m.call_tool(TOOL, {"limit": 1})
                                    body = verify_response(result, tools[0], evidence, sha)
                                    if result.isError:
                                        code = body["error"]["code"]
                                        if type(code) is not str or not re.fullmatch(r"[A-Z_]{1,60}", code):
                                            raise ValueError("Invalid error category")
                                        out.update(status="PROVIDER_OBSERVATION_FAILED", code=code)
                                        return
                                    ref = body["evidence_ref"][7:]
                                    record = json.loads((evidence / (ref + ".json")).read_bytes())
                                    projection = hashlib.sha256(canonical(body["data"]).encode()).hexdigest()
                                    if (body.get("source") != "simmer_rest"
                                            or record.get("projection_sha256") != projection
                                            or record.get("evidence_class") != "local_provider_read_observation"):
                                        raise ValueError("Unbound projection")
                                    out.update(status="PROVIDER_READ_OBSERVED",
                                               receipt_sha256=ref, projection_sha256=projection)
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
    args = parser.parse_args()
    helper = runpy.run_path(str(args.repo / "labs" / "colab" / "check_lab.py"))
    sha = helper["pinned_sha"](args.sha)
    with os.fdopen(os.open(args.report, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                   "w", encoding="utf-8") as stream:
        out = run_public_http(sha, helper["verify_response"])
        stream.write(json.dumps(out, sort_keys=True) + "\n")
    return int(out["status"] != "PROVIDER_READ_OBSERVED")


if __name__ == "__main__":
    raise SystemExit(main())
