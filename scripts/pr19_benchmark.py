"""Measure existing local bindings and replay, not Simmer latency."""
import json
from pathlib import Path
import resource
import sys
import tempfile
from time import perf_counter_ns

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from simmer_master.wallet.profiles import ManagedSIMProfile
from simmer_master.wallet.registry import ManagedWalletRegistry


def reference(stem, n):
    return f"{stem}_{n:032x}"


with tempfile.TemporaryDirectory() as root:
    agent = reference("agent", 1)
    request = reference("req", 1)
    profile = ManagedSIMProfile(reference("tenant", 1), reference("ledger", 1), frozenset({agent}))
    registry = ManagedWalletRegistry(root, profile, create=True)
    expected = registry.bind(agent, request_ref=request)
    result = {}
    for name, operation, value in (
        ("read", registry.list_local, (expected,)),
        ("replay", lambda: registry.bind(agent, request_ref=request), expected),
    ):
        series = []
        for _ in range(3):
            values = []
            for i in range(1050):
                start = perf_counter_ns()
                observed = operation()
                elapsed = perf_counter_ns() - start
                if observed != value:
                    raise RuntimeError("Local registry result changed")
                if i >= 50:
                    values.append(elapsed)
            values.sort()
            stats = {f"p{p}_ms": round(values[p * 10 - 1] / 1e6, 3) for p in (50, 95, 99)}
            if stats["p95_ms"] > 100 or stats["p99_ms"] > 250:
                raise RuntimeError("Local latency threshold failed")
            series.append(stats)
        result[name] = series
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if rss > 512 * 1024:
        raise RuntimeError("Local RSS exceeded ceiling")
    print(json.dumps({"scope": "linux-local-synthetic", "n_per_series": 1000, "warmup": 50,
                      "peak_rss_kib": rss, "statistics": result}, sort_keys=True))
