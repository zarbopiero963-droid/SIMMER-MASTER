"""Local replay benchmark with durable preloaded events; no remote side effects."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import resource
import statistics
import tempfile
import time
from simmer_master.events.feed import EventFeed

series=[]
with tempfile.TemporaryDirectory() as work:
    feed=EventFeed(Path(work)/"local.sqlite")
    for i in range(1,151):
        feed.append(source="project",event_ref=f"fixture-{i}",kind="price.alert",digest="a"*64)
    def sample(_):
        start=time.perf_counter_ns()
        out=feed.replay(limit=50)
        assert len(out["records"])==50 and out["page"]["truncated"]
        return (time.perf_counter_ns()-start)/1e6
    for n in (1,4):
        with ThreadPoolExecutor(max_workers=n) as pool:
            for iteration in range(3):
                list(pool.map(sample,range(50)))
                t=sorted(pool.map(sample,range(1000)))
                series.append(dict(concurrency=n,n=1000,p50_ms=round(statistics.median(t),3),
                                   p95_ms=round(t[949],3),p99_ms=round(t[989],3)))
rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(dict(scope="local_sqlite_replay_50_records",series=series,max_rss_kib_linux=rss),indent=2))
assert all(row["p95_ms"]<=100 and row["p99_ms"]<=250 for row in series)
assert rss<=512*1024
