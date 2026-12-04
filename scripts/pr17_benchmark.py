"""Measure committed offline checks and digest-bound restore only."""
import json
from pathlib import Path
import resource
import tempfile
import time

from simmer_master.ops.replay_worker import Job, ReplayWorker
from simmer_master.ops.rollback import snapshot, restore


def main():
    series, recoveries = [], []
    for _ in range(3):
        with tempfile.TemporaryDirectory() as root:
            a,b,c = (Path(root,x) for x in ("state","backup","restored"))
            for folder in (a,b,c):
                folder.mkdir(mode=0o700)
            source = ReplayWorker(a,create=True)
            plan,old,new = "1"*64,"2"*64,"3"*64
            source.resume(plan,old)
            sample = []
            for i in range(1050):
                tick = time.perf_counter_ns()
                source.step(plan,{"alpha":Job(60,"pr14-synthetic-v1"),"beta":Job(120,"pr17-synthetic-v2")},old,180+i)
                elapsed = (time.perf_counter_ns()-tick)/1e6
                if i >= 50:
                    sample.append(elapsed)
            data = sorted(sample)
            series.append(dict(n=1000,p50_ms=round(data[499],3),p95_ms=round(data[949],3),p99_ms=round(data[989],3)))
            start = time.perf_counter_ns()
            source.pause()
            file,sha = snapshot(source,b)
            target = restore(source,file,sha,c,new)
            assert target.status()["total"] == source.status()["total"]
            recoveries.append(round((time.perf_counter_ns()-start)/1e6,3))
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps(dict(scope="local_offline_replay",series=series,verified_restore_ms=recoveries,
                          peak_rss_linux_kib=rss),indent=2))
    assert all(x["p95_ms"] <= 100 and x["p99_ms"] <= 250 for x in series)
    assert max(recoveries) <= 60000 and rss <= 512*1024


if __name__ == "__main__":
    main()
