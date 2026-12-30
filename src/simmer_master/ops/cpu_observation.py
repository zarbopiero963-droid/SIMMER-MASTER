"""Bounded local Linux CPU interval diagnostics, never service control."""
from __future__ import annotations

import sys
import time

from . import product_setup as setup

_MAX_STAT = 1024 * 1024
_MAX_COUNTER = (1 << 64) - 1
_FIELDS = ("user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal",
           "guest", "guest_nice")


def parse_cpu(raw: bytes) -> tuple[int, ...]:
    """Accept one aggregate record; per-CPU rows are not summed again."""
    if type(raw) is not bytes or not raw or len(raw) > _MAX_STAT:
        raise setup.SetupError("CPU_STAT_INVALID")
    # Kernel stat records are ASCII and LF-delimited. Do not normalize other
    # control characters (for example form-feed and vertical tab) into fields.
    if any(c not in (9, 10) and not 32 <= c <= 126 for c in raw):
        raise setup.SetupError("CPU_STAT_INVALID")
    rows = []
    for line in raw.split(b"\n"):
        tokens = line.split()
        if tokens[:1] == [b"cpu"]:
            rows.append(tokens)
    if len(rows) != 1 or not 9 <= len(rows[0]) <= 11:
        raise setup.SetupError("CPU_STAT_INVALID")
    tokens = rows[0][1:]
    if any(not t.isdigit() or len(t) > 20 for t in tokens):
        raise setup.SetupError("CPU_COUNTER_INVALID")
    values = tuple(int(t) for t in tokens)
    if any(v > _MAX_COUNTER for v in values):
        raise setup.SetupError("CPU_COUNTER_INVALID")
    # Linux guest and guest_nice are already included in user/nice.
    if (len(values) >= 9 and values[8] > values[0]
            or len(values) == 10 and values[9] > values[1]):
        raise setup.SetupError("CPU_COUNTER_INVALID")
    return values


def _read_cpu():
    with open("/proc/stat", "rb") as stream:
        return parse_cpu(stream.read(_MAX_STAT + 1))


def _clock():
    return time.clock_gettime_ns(time.CLOCK_BOOTTIME)


def _delta(before, after):
    if len(before) != len(after) or any(b > a for b, a in zip(before, after)):
        raise setup.SetupError("CPU_COUNTER_DISCONTINUITY")
    delta = tuple(a - b for b, a in zip(before, after))
    if (len(delta) >= 9 and delta[8] > delta[0]
            or len(delta) == 10 and delta[9] > delta[1]):
        raise setup.SetupError("CPU_COUNTER_DISCONTINUITY")
    total = sum(delta[:8])
    if not total:
        raise setup.SetupError("CPU_NO_COUNTER_PROGRESS")
    return delta, total


def observe_cpu(*, interval_seconds: int, max_gap_seconds: int):
    """Two bounded snapshots; no workload attribution or readiness claim."""
    setup._financial_guard()
    if (type(interval_seconds) is not int or type(max_gap_seconds) is not int
            or not 1 <= interval_seconds < max_gap_seconds <= 90):
        raise setup.SetupError("CPU_INTERVAL_INVALID")
    if sys.platform != "linux" or not hasattr(time, "CLOCK_BOOTTIME"):
        raise setup.SetupError("CPU_CLOCK_NOT_AVAILABLE")
    start = _clock()
    before = _read_cpu()
    first_end = _clock()
    time.sleep(interval_seconds)
    second_start = _clock()
    after = _read_cpu()
    end = _clock()
    if (not 0 <= start <= first_end <= second_start <= end
            or second_start - first_end < interval_seconds * 1_000_000_000
            or end - start > max_gap_seconds * 1_000_000_000):
        raise setup.SetupError("CPU_INTERVAL_NOT_VERIFIABLE")
    delta, total = _delta(before, after)
    idle, iowait, steal = delta[3], delta[4], delta[7]
    def bps(value):
        return value * 10000 // total
    return {
        "schema": "PRIVATE_CPU_INTERVAL_V1",
        "cpu_scope": "KERNEL_VISIBLE_AGGREGATE",
        "cpu_quota": "NOT_VERIFIABLE",
        "cpuset_limit": "NOT_VERIFIABLE",
        "cgroup_attribution": "NOT_VERIFIABLE",
        "cpu_time_unit": "KERNEL_USER_HZ_TICKS",
        "interval_lower_bound_ns": second_start - first_end,
        "interval_upper_bound_ns": end - start,
        "counter_delta": dict(zip(_FIELDS[:8], delta[:8])),
        "total_delta_ticks": total,
        "nonidle_including_steal_bps": bps(total - idle - iowait),
        "idle_bps": bps(idle),
        "iowait_bps": bps(iowait),
        "steal_bps": bps(steal),
        "resource_headroom": "NOT_VERIFIED",
        "h24": "NOT_RUN",
    }
