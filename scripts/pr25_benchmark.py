"""Measure local book projection only, never provider latency."""
import json
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from simmer_master.venues.hyperliquid import _project

book = {"coin":"#291", "time":1781123123876,
        "levels":[[{"px":"0.41", "sz":"11.9", "n":1}], [{"px":"0.58", "sz":"24", "n":2}]]}
expected = _project(book, "#291", "local_fixture")
series = []
for _ in range(3):
    runs = []
    for i in range(1050):
        start = time.perf_counter_ns()
        observed = _project(book, "#291", "local_fixture")
        elapsed = (time.perf_counter_ns()-start)/1e6
        if observed != expected:
            raise RuntimeError("Venue projection drift")
        if i >= 50:
            runs.append(elapsed)
    runs.sort()
    percentiles = {f"p{p}_ms":round(runs[p*10-1],4) for p in (50,95,99)}
    if percentiles["p95_ms"] > 100 or percentiles["p99_ms"] > 250:
        raise RuntimeError("Local venue projection latency exceeded ceiling")
    series.append(percentiles)
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
if rss > 512*1024:
    raise RuntimeError("Local venue projection RSS exceeded ceiling")
print(json.dumps({"scope":"local_book_projection","n_per_series":1000,"warmup":50,"peak_rss_kib":rss,
                  "series":series},sort_keys=True))
