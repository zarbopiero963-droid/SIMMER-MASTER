"""Measure local journal status (not MCP transport or provider performance)."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import resource
import statistics
import tempfile
import time

from simmer_master.storage.checkpoint import restore, snapshot
from simmer_master.storage.journal import Journal


def main():
    report = {"scope": "local_synthetic", "series": []}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        j = Journal(root, "benchmark", create=True)
        op = j.prepare("local-benchmark-01", hashlib.sha256(b"benchmark").hexdigest(), venue="sim")
        def read(_):
            start = time.perf_counter_ns()
            if j.operation_status(op)["status"] != "PREPARED":
                raise RuntimeError("Unexpected benchmark state")
            return (time.perf_counter_ns() - start) / 1e6
        for parallelism in (1, 4):
            with ThreadPoolExecutor(max_workers=parallelism) as pool:
                for _ in range(3):
                    list(pool.map(read, range(50)))
                    values = sorted(pool.map(read, range(1000)))
                    report["series"].append({
                        "concurrency": parallelism, "n": len(values),
                        "p50_ms": round(statistics.median(values), 3),
                        "p95_ms": round(values[949], 3),
                        "p99_ms": round(values[989], 3),
                    })
        snap, digest = snapshot(j, root)
        destination = root / "restore"
        destination.mkdir(mode=0o700)
        start = time.monotonic()
        r = restore(snap, digest, destination, "benchmark")
        assert r.operation_status(op) == j.operation_status(op)
        report["restore_ms"] = round((time.monotonic() - start) * 1000, 3)
    report["max_rss_kib_linux"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    print(json.dumps(report, indent=2))
    assert all(x["p95_ms"] <= 100 and x["p99_ms"] <= 250 for x in report["series"])
    assert report["restore_ms"] <= 60_000
    assert report["max_rss_kib_linux"] <= 512 * 1024


if __name__ == "__main__":
    main()
