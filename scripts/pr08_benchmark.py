"""CPU-only correct-score allocation benchmark. No provider traffic."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import resource
import statistics
import time

from simmer_master.execution.dutching import quote_plan
from simmer_master.markets.correct_score import fixture_book

now=datetime(2026,1,1,tzinfo=timezone.utc)
book=fixture_book(now)
ids=[row.market_id for row in book.quotes]


def sample(_):
    start=time.perf_counter_ns()
    report=quote_plan(book,ids,"100",now=now)
    assert report["exhaustive"] and len(report["rows"])==4
    return (time.perf_counter_ns()-start)/1e6


series=[]
for concurrency in (1,4):
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        for i in range(3):
            list(pool.map(sample,range(50)))
            t=sorted(pool.map(sample,range(1000)))
            series.append(dict(concurrency=concurrency,n=1000,p50_ms=round(statistics.median(t),3),
                               p95_ms=round(t[949],3),p99_ms=round(t[989],3)))
rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(dict(scope="local_dutch_preview_no_http",series=series,max_rss_kib_linux=rss),indent=2))
assert all(row["p95_ms"]<=100 and row["p99_ms"]<=250 for row in series)
assert rss<=512*1024
