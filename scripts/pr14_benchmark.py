"""Measure deterministic local replay; no network or order dispatch."""
from concurrent.futures import ThreadPoolExecutor
import json
import resource
import statistics
import time
from simmer_master.replay.tapes import load
from simmer_master.replay.backtest import replay

data=load("pr14-synthetic-v1")
expected=replay(data)["report_sha256"]

def sample(_):
    start=time.perf_counter_ns()
    report=replay(data)
    assert report["report_sha256"]==expected
    return (time.perf_counter_ns()-start)/1e6

series=[]
for n in (1,4):
    with ThreadPoolExecutor(max_workers=n) as pool:
        for iteration in range(3):
            list(pool.map(sample,range(50)))
            t=sorted(pool.map(sample,range(1000)))
            series.append(dict(concurrency=n,n=1000,p50_ms=round(statistics.median(t),3),
                               p95_ms=round(t[949],3),p99_ms=round(t[989],3)))
rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(dict(scope="local_deterministic_virtual_fill_replay",series=series,
                      max_rss_kib_linux=rss),indent=2))
assert all(row["p95_ms"]<=100 and row["p99_ms"]<=250 for row in series)
assert rss<=512*1024
