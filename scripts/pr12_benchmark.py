"""Measure reads of owner fixture accounting, including a durable snapshot."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import resource
import statistics
import tempfile
import time

from simmer_master.agents import AgentViews
from simmer_master.risk.policy import ReserveBook
from simmer_master.strategy_jobs import StrategyJobs

series=[]
with tempfile.TemporaryDirectory() as work:
    db=Path(work)/"sim_fleet_fixture.sqlite"
    book=ReserveBook(db,100_000)
    jobs=StrategyJobs(book,wallet_rpm=100,agent_rpm=20,strategy_rpm=5)
    book.halt(False)
    for i in range(10):
        a=f"a{i}"
        book.set_budget(a,1000)
        jobs.enable_actor(a,True)
        for j in range(3):
            s=f"s{j}"
            book.set_budget(a,300,strategy=s)
            jobs.schedule(principal=a,strategy=s,request="intent",venue="sim",amount=50,
                          body_digest="f"*64,epoch=1000)
    view=AgentViews(db)
    def sample(_):
        start=time.perf_counter_ns()
        out=view.accounting()
        assert len(out["records"])==41
        return (time.perf_counter_ns()-start)/1e6
    for concurrent in (1,4):
        with ThreadPoolExecutor(max_workers=concurrent) as pool:
            for iteration in range(3):
                list(pool.map(sample,range(50)))
                t=sorted(pool.map(sample,range(1000)))
                series.append(dict(concurrency=concurrent,n=1000,p50_ms=round(statistics.median(t),3),
                                   p95_ms=round(t[949],3),p99_ms=round(t[989],3)))
rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
print(json.dumps(dict(scope="local_owner_sim_accounting_41_records",series=series,
                      max_rss_kib_linux=rss),indent=2))
assert all(row["p95_ms"]<=100 and row["p99_ms"]<=250 for row in series)
assert rss<=512*1024
