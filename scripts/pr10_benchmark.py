"""Measure local SL/TP observation only; no provider and no real capital."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import resource
import statistics
import time

from simmer_master.risk.monitors import observe

now = datetime(2026,1,1,tzinfo=timezone.utc)
case = dict(venue="sim",agent="fixture",market="book",side="yes",
            expected_agent="fixture",expected_market="book",expected_side="yes",
            now=now,observed_at=now,pnl_ratio="-0.30",stop_loss="0.20",take_profit="0.50",
            halted=False)


def sample(_):
    start=time.perf_counter_ns()
    result=observe(**case)
    assert result==dict(trigger="stop_loss",filled=False,dispatched=False)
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
print(json.dumps(dict(scope="local_sl_tp_observation_no_execution",series=series,
                      max_rss_kib_linux=rss),indent=2))
assert all(row["p95_ms"]<=100 and row["p99_ms"]<=250 for row in series)
assert rss<=512*1024
