"""CPU-only SIM settlement reconciliation timing. No provider traffic."""
from concurrent.futures import ThreadPoolExecutor
import json
import resource
import statistics
import time

from simmer_master.settlement_sim import SettlementObservation, reconcile_settlement

o = SettlementObservation("fixture","receipt-a","yes","yes","2","0","100","102","2")


def sample(_):
    start = time.perf_counter_ns()
    digest = reconcile_settlement(o, expected_scope="fixture", observed_receipts=frozenset())
    assert len(digest) == 64
    return (time.perf_counter_ns()-start)/1e6


series = []
for concurrency in (1,4):
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for i in range(3):
            list(pool.map(sample,range(50)))
            series_ms = sorted(pool.map(sample,range(1000)))
            series.append(dict(concurrency=concurrency,n=1000,p50_ms=round(statistics.median(series_ms),3),
                               p95_ms=round(series_ms[949],3),p99_ms=round(series_ms[989],3)))
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps({"scope":"local_fixture_settlement_no_http","series":series,"max_rss_kib_linux":rss},indent=2))
assert all(row["p95_ms"] <= 100 and row["p99_ms"] <= 250 for row in series)
assert rss <= 512*1024
