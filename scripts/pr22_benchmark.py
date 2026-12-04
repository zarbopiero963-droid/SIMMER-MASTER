"""Measure bounded local projection without provider or HTTP traffic."""
import json
from pathlib import Path
import resource
import sys
import time
from datetime import date

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root/"src"), str(root/"tests"/"hard"), str(root/"tests"/"fast")]
from test_pr22_public_rewards import CONDITION, page
from test_pr22_wallet_views import PROFILE, AGENT, snapshot
from simmer_master.wallet.read_views import project_managed_fixture
from simmer_master.wallet.rewards import _project

reward, position = page(), snapshot()
result = {}
for op, call in (
    ("market_fixture", lambda: _project(reward, CONDITION, date(2026, 12, 4), "local_fixture")),
    ("wallet_fixture", lambda: project_managed_fixture(PROFILE, AGENT, position)),
):
    result[op] = []
    expected = call()
    for _ in range(3):
        values = []
        for n in range(1050):
            start = time.perf_counter_ns()
            current = call()
            elapsed = time.perf_counter_ns() - start
            if current != expected:
                raise RuntimeError("Projection was inconsistent")
            if n >= 50:
                values.append(elapsed)
        values.sort()
        summary = {f"p{p}_ms": round(values[p*10-1]/1e6, 4) for p in (50, 95, 99)}
        if summary["p95_ms"] > 100 or summary["p99_ms"] > 250:
            raise RuntimeError("Local projection latency exceeded ceiling")
        result[op].append(summary)
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
if rss > 512*1024:
    raise RuntimeError("Local RSS exceeded ceiling")
print(json.dumps({"scope": "offline-fixture-projection", "n_per_series": 1000, "warmup": 50,
                  "peak_rss_kib": rss, "statistics": result}, sort_keys=True))
