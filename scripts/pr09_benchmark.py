"""Exact SIM batch mapping benchmark (local CPU only; no provider calls)."""
from concurrent.futures import ThreadPoolExecutor
import json
import resource
import statistics
import time
from simmer_master.execution.batches import batch_plan, batch_wire

trades=[dict(market_id=f"fixture-{i}",action="buy",side="yes",amount="2.25") for i in range(20)]


def read(_):
    start=time.perf_counter_ns()
    rows=batch_plan(trades,venue="sim",dry_run=True,idempotency_key="fixture-benchmark-09")
    assert b'"venue":"sim"' in batch_wire(rows,dry_run=True)
    return (time.perf_counter_ns()-start)/1e6


series=[]
for concurrency in (1,4):
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for i in range(3):
            list(pool.map(read,range(50)))
            t=sorted(pool.map(read,range(1000)))
            series.append(dict(concurrency=concurrency,n=1000,p50_ms=round(statistics.median(t),3),
                        p95_ms=round(t[949],3),p99_ms=round(t[989],3)))
rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(dict(scope="local_sim_batch_mapping_no_http",series=series,max_rss_kib_linux=rss),indent=2))
assert all(row["p95_ms"]<=100 and row["p99_ms"]<=250 for row in series)
assert rss<=512*1024
