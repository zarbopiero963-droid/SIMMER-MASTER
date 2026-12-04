"""Time the local exact model and fixture attribution, not provider latency."""
from decimal import Decimal
import json
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from simmer_master.execution.combo_review import compare_fixture_receipt, preview
from simmer_master.markets.combos import Catalog, Leg

a, b = ("0x" + x * 64 for x in "ab")
catalog = Catalog((Leg(a, ("1", "2"), (Decimal(".2"), Decimal(".8"))),
                   Leg(b, ("3", "4"), (Decimal(".75"), Decimal(".25")))), None, "local_fixture")
selection = [(a, "YES"), (b, "NO")]
rows = [(a, "YES", "OBSERVED"), (b, "NO", "UNAVAILABLE")]

def run():
    return compare_fixture_receipt(preview(catalog, selection, "10.000001"), rows)

expected = run()
series = []
for _ in range(3):
    runs = []
    for step in range(1050):
        start = time.perf_counter_ns()
        observed = run()
        end = time.perf_counter_ns()
        if observed != expected:
            raise RuntimeError("Combo fixture attribution drift")
        if step >= 50:
            runs.append((end - start) / 1e6)
    runs.sort()
    percentiles = {f"p{p}_ms": round(runs[p * 10 - 1], 4) for p in (50, 95, 99)}
    if percentiles["p95_ms"] > 100 or percentiles["p99_ms"] > 250:
        raise RuntimeError("Local combo review latency ceiling exceeded")
    series.append(percentiles)
rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
if rss > 512 * 1024:
    raise RuntimeError("Local combo review RSS ceiling exceeded")
print(json.dumps({"scope": "combo_model_and_fixture_attribution", "n_per_series": 1000, "warmup": 50,
                  "peak_rss_kib": rss, "fixture_digest": expected["digest"], "series": series}, sort_keys=True))
