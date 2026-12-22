"""One genuine unauthenticated REST read through the real MCP STDIO process."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run(sha):
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as directory:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "simmer_master.mcp_stdio", "--build-sha", sha, "--evidence-dir", directory],
            env={"SIMMER_MASTER_READ_API_KEY": "", "SIMMER_MASTER_READ_AGENT_ID": "",
                 **{k: os.environ[k] for k in ("SIMMER_MASTER_PUBLIC_HEALTH_PROXY", "SSL_CERT_FILE")
                    if k in os.environ}},
        )
        with anyio.fail_after(20):
            async with stdio_client(params) as (reader, writer):
                async with ClientSession(reader, writer) as session:
                    await session.initialize()
                    tools = {t.name for t in (await session.list_tools()).tools}
                    assert tools == {"sm_get_health", "sm_agent_status", "sm_briefing", "sm_get_version_check"}
                    response = await session.call_tool("sm_get_health", {})
        result = response.structured_content
        if response.is_error:
            print(json.dumps({"class": "AUTHENTIC_PUBLIC_REST", "status": "NOT_PASS",
                              "tool_error": result["error"]["code"], "sha": sha}))
            return 1
        assert result["data"] == {"up": True, "http_status": 200}
        assert result["source"] == "simmer_rest" and result["provenance"] == "provider"
        digest = result["evidence_ref"].split(":", 1)[1]
        entry = (Path(directory) / (digest + ".json")).read_bytes()
        assert hashlib.sha256(entry).hexdigest() == digest
        assert json.loads(entry)["build_sha"] == sha
        print(json.dumps({"class": "AUTHENTIC_PUBLIC_REST", "status": "PASS_AUTHENTIC_READ",
                          "client": "Python MCP SDK; NOT OpenClaw", "sha": sha,
                          "elapsed_ms": round((time.monotonic() - started) * 1000),
                          "receipt": json.loads(entry), "evidence_ref": result["evidence_ref"],
                          "http_status": 200}, sort_keys=True))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"[a-f0-9]{40}", sys.argv[1]):
        raise SystemExit("Supply the exact verified build SHA.")
    raise SystemExit(anyio.run(run, sys.argv[1]))
