"""Measure validation of a synthetic fixture only."""
import json
from pathlib import Path
import resource
import sys
import time

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / "src"), str(root / "tests" / "hard")]
from test_pr21_typed_review import CONFIG, fixture
from simmer_master.wallet.typed_review import review_envelope

result = {}
for op in ("approval", "order"):
    result[op] = []
    envelope = fixture(op)
    expected = review_envelope(envelope, **CONFIG)
    for _ in range(3):
        values = []
        for n in range(1050):
            start = time.perf_counter_ns()
            current = review_envelope(envelope, **CONFIG)
            elapsed = time.perf_counter_ns() - start
            if current != expected or current.executable:
                raise RuntimeError("Review was inconsistent")
            if n >= 50:
                values.append(elapsed)
        values.sort()
        summary = {f"p{p}_ms": round(values[p*10-1]/1e6, 4) for p in (50, 95, 99)}
        if summary["p95_ms"] > 100 or summary["p99_ms"] > 250:
            raise RuntimeError("Validation latency threshold failed")
        result[op].append(summary)
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
if rss > 512*1024:
    raise RuntimeError("Local RSS exceeded ceiling")
print(json.dumps({"scope": "offline-fixture-review", "n_per_series": 1000, "warmup": 50,
                  "peak_rss_kib": rss, "statistics": result}, sort_keys=True))
