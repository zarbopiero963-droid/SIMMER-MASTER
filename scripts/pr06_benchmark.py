"""Measure CPU-only synthetic preview and exact wire mapping; no HTTP."""
from concurrent.futures import ThreadPoolExecutor
import json
import resource
import statistics
import time

from simmer_master.execution.sim_order import Order
from simmer_master.execution.sim_preview import preview_fixture_order

FIXTURE = {"venue":"sim","action":"buy","side":"yes","market_id":"fixture-market",
           "amount":"1.0500","dry_run":True,"idempotency_key":"fixture-bench-key-0001"}


def sample(_):
    start = time.perf_counter_ns()
    result = preview_fixture_order(FIXTURE,fixture_scope="fixture-benchmark")
    assert result["provenance"] == "fixture"
    assert b'"amount":1.05' in Order.parse(FIXTURE).wire()
    return (time.perf_counter_ns()-start)/1e6


series = []
for concurrency in (1,4):
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for i in range(3):
            list(pool.map(sample,range(50)))
            values = sorted(pool.map(sample, range(1000)))
            series.append(dict(concurrency=concurrency,n=1000,p50_ms=round(statistics.median(values),3),
                               p95_ms=round(values[949],3),p99_ms=round(values[989],3)))
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps({"scope":"local_preview_wire_no_http","series":series,"max_rss_kib_linux":rss},indent=2))
assert all(row["p95_ms"] <= 100 and row["p99_ms"] <= 250 for row in series)
assert rss <= 512*1024
