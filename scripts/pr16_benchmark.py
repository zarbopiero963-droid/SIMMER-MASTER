"""Loopback HTTP JSON-RPC benchmark; no provider egress or real operations."""
import json
import resource
import sys
import time
from pathlib import Path

import anyio
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from hard.test_pr16_http import HEADERS, local_app, running


def summary(data):
    data = sorted(data)
    return {f"p{p}_ms":round(data[(len(data)*p + 99)//100 - 1], 3) for p in (50,95,99)} | {"n": len(data)}


async def run():
    result, starts = [], []
    with anyio.fail_after(360):
        for _ in range(3):
            async with running(lambda port: local_app(port, ttl=180), budget=110) as base, httpx2.AsyncClient(headers=HEADERS,trust_env=False) as hc:
                async with streamable_http_client(base + "/mcp", http_client=hc) as (read, write):
                    async with ClientSession(read, write) as m:
                        start = time.monotonic_ns()
                        await m.initialize()
                        starts.append((time.monotonic_ns()-start)/1e6)
                        await m.list_tools()
                        samples = []
                        for i in range(1050):
                            start = time.monotonic_ns()
                            readout = await m.call_tool("sm_capabilities")
                            elapsed = (time.monotonic_ns()-start)/1e6
                            assert not readout.is_error and readout.structured_content["provenance"]=="fixture"
                            if i >= 50:
                                samples.append(elapsed)
                        result.append(summary(samples))
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps({"scope":"loopback_http_pinned_mcp_sdk_health_fixture", "series":result,
                      "handshake":summary(starts),"peak_rss_kib_linux":rss},indent=2))
    assert all(x["p95_ms"] <= 100 and x["p99_ms"] <= 250 for x in result)
    assert summary(starts)["p95_ms"] <= 1000 and rss <= 512*1024


if __name__ == "__main__":
    anyio.run(run)
