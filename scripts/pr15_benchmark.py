"""Measure JSON-RPC subprocess handshake and local error round trips (no egress)."""
import json
import os
import resource
import statistics
import sys
import tempfile
import time

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ENV = {key: value for key, value in os.environ.items() if key in {"PATH", "PYTHONPATH", "SYSTEMROOT"}}


def summary(values):
    data = sorted(values)
    index = lambda p: max(0, (len(data)*p + 99)//100 - 1)
    return dict(n=len(data), p50_ms=round(statistics.median(data), 3),
                p95_ms=round(data[index(95)], 3), p99_ms=round(data[index(99)], 3))


async def run():
    handshakes, series = [], []
    with tempfile.TemporaryDirectory() as d:
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "simmer_master.mcp_stdio",
                                             "--build-sha", "1"*40, "--evidence-dir", d], env=ENV)
        with anyio.fail_after(90):
            for _ in range(3):
                async with stdio_client(params) as (read, write):
                    async with ClientSession(read, write) as m:
                        start = time.perf_counter_ns()
                        await m.initialize()
                        handshakes.append((time.perf_counter_ns()-start)/1e6)
                        await m.list_tools()
                        samples = []
                        for i in range(1050):
                            start = time.perf_counter_ns()
                            result = await m.call_tool("sm_get_health", {"fixture-unknown": 1})
                            elapsed = (time.perf_counter_ns()-start)/1e6
                            assert result.is_error and result.structured_content["error"]["code"] == "VALIDATION_ERROR"
                            if i >= 50:
                                samples.append(elapsed)
                        series.append(summary(samples))
    rss = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
           + resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    hs = summary(handshakes)
    print(json.dumps(dict(scope="local_mcp_stdio_no_egress", series=series,
                          cold_handshake=hs, rss_upper_bound_kib_linux=rss), indent=2))
    assert all(row["p95_ms"] <= 100 and row["p99_ms"] <= 250 for row in series)
    assert rss <= 512*1024
    # Raw cold-start includes Python imports, unlike an active gateway handshake.
    # Record the roadmap's 1 s target separately; 12 s is the hard startup deadline.
    assert hs["p99_ms"] <= 12000


if __name__ == "__main__":
    anyio.run(run)
