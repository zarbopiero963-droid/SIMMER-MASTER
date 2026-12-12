"""Measure the local wallet review store only, with bounded Linux RSS."""
import json
from pathlib import Path
import resource
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from simmer_master.wallet.link_review import WalletReviewLog
from simmer_master.wallet.profiles import ManagedSIMProfile


def ref(kind, n):
    return f"{kind}_{n:032x}"


with tempfile.TemporaryDirectory() as directory:
    agent, request = ref("agent", 1), ref("req", 1)
    profile = ManagedSIMProfile(ref("tenant", 1), ref("ledger", 1), frozenset({agent}))
    log = WalletReviewLog(directory, profile, create=True, clock=lambda: 1000)
    log.start_fixture(agent, request, operation="link")
    expected = log.cancel(agent, request)
    result = {}
    for kind, fn in (
        ("status", lambda: log.status(agent, request)),
        ("replay", lambda: log.start_fixture(agent, request, operation="link")),
    ):
        result[kind] = []
        for _ in range(3):
            values = []
            for n in range(1050):
                start = time.perf_counter_ns()
                observed = fn()
                elapsed = time.perf_counter_ns() - start
                if observed != expected:
                    raise RuntimeError("Review terminal state changed")
                if n >= 50:
                    values.append(elapsed)
            values.sort()
            summary = {f"p{p}_ms": round(values[p * 10 - 1] / 1e6, 3) for p in (50, 95, 99)}
            if summary["p95_ms"] > 100 or summary["p99_ms"] > 250:
                raise RuntimeError("Local review latency limit exceeded")
            result[kind].append(summary)
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if rss > 512 * 1024:
        raise RuntimeError("Local review RSS limit exceeded")
    print(json.dumps({"scope": "linux-offline-wallet-fixture", "warmup": 50, "n_per_series": 1000,
                      "peak_rss_kib": rss, "statistics": result}, sort_keys=True))
