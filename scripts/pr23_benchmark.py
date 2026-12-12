"""Measure offline local settlement history and replay only."""
import json
from pathlib import Path
import resource
import sys
import tempfile
import time

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root/"src"), str(root/"tests"/"fast")]
from test_pr23_settlement_receipts import AGENT, PROFILE, envelope
from simmer_master.settlement.redemption_review import SettlementReviewLog

with tempfile.TemporaryDirectory() as folder:
    log = SettlementReviewLog(folder, PROFILE, create=True)
    evidence = envelope("yes")
    receipt = log.record_fixture(AGENT, evidence)
    result = {}
    for kind, fn, expected in (
        ("inert_replay", lambda: log.record_fixture(AGENT,evidence), receipt),
        ("local_history", lambda: log.history(AGENT,evidence["position_ref"]), (receipt,)),
    ):
        result[kind] = []
        for _ in range(3):
            values = []
            for n in range(1050):
                start = time.perf_counter_ns()
                observed = fn()
                elapsed = time.perf_counter_ns() - start
                if observed != expected:
                    raise RuntimeError("Inconsistent local settlement review")
                if n >= 50:
                    values.append(elapsed)
            values.sort()
            summary = {f"p{p}_ms": round(values[p*10-1]/1e6, 4) for p in (50,95,99)}
            if summary["p95_ms"] > 100 or summary["p99_ms"] > 250:
                raise RuntimeError("Local settlement review latency exceeded ceiling")
            result[kind].append(summary)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if rss > 512*1024:
        raise RuntimeError("Local RSS exceeded ceiling")
    print(json.dumps({"scope": "offline-settlement-review", "n_per_series": 1000, "warmup": 50,
                      "peak_rss_kib": rss, "statistics": result},sort_keys=True))
