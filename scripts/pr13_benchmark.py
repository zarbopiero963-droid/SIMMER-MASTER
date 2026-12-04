"""Local financial refusal benchmark; no network, signing or credentials."""
from concurrent.futures import ThreadPoolExecutor
import json
import resource
import statistics
import time

from simmer_master.financial_policy import registered_financial_names, review_fixture

names=tuple(registered_financial_names())


def sample(i):
    start=time.perf_counter_ns()
    verdict=review_fixture(tool=names[i%len(names)],owner_verified=True,
                           plan_verified=True,contract_verified=True)
    assert verdict.code=="POLICY_DENIED" and not verdict.executable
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
print(json.dumps(dict(scope="local_financial_default_deny",series=series,
                      max_rss_kib_linux=rss),indent=2))
assert all(row["p95_ms"]<=100 and row["p99_ms"]<=250 for row in series)
assert rss<=512*1024
