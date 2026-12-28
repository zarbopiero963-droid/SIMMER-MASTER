"""Memory of the machine as Linux tells it; anything doubtful is unknown."""


def host_memory_counters():
    """Read both Linux-visible RAM counters from a single bounded snapshot."""
    try:
        with open("/proc/meminfo", "rb") as stream:
            raw = stream.read(65537)
        if not raw or len(raw) > 65536:
            return None, None
        counters = []
        for field in (b"MemTotal:", b"MemAvailable:"):
            values = [line.split() for line in raw.splitlines() if line.startswith(field)]
            if (len(values) != 1 or len(values[0]) != 3 or values[0][0] != field
                    or values[0][2] != b"kB" or not values[0][1].isdigit()):
                return None, None
            counters.append(int(values[0][1]))
        total, available = counters
        if total > 0 and 0 <= available <= total:
            return total * 1024, available * 1024
    except (OSError, ValueError):
        pass
    return None, None
