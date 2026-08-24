import time


def cpu_temp():
    """
    Return (celsius, state) for the CPU/SoC.
    Pi thermal zone reports millidegrees in /sys/class/thermal/thermal_zone0/temp.
    state: 'normal' (<60), 'warm' (60-79), 'hot' (80+, Pi soft-throttles ~80-85).
    Returns (None, 'unknown') if unreadable (e.g. non-Pi hardware).
    """
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            milli = int(f.read().strip())
        c = round(milli / 1000.0, 1)
    except (OSError, ValueError):
        return None, "unknown"
    if c >= 80:
        state = "hot"
    elif c >= 60:
        state = "warm"
    else:
        state = "normal"
    return c, state


def mem_info():
    """Return (used_mb, total_mb, used_pct) for system RAM."""
    total = avail = None
    with open("/proc/meminfo") as f:
        for line in f:
            if line.startswith("MemTotal:"):
                total = int(line.split()[1])      # kB
            elif line.startswith("MemAvailable:"):
                avail = int(line.split()[1])       # kB
            if total is not None and avail is not None:
                break
    if total is None or avail is None:
        return 0.0, 0.0, 0.0
    used_kb = total - avail
    return round(used_kb / 1024, 1), round(total / 1024, 1), round(100.0 * used_kb / total, 1)


def _read_cpu_lines():
    """Return {cpu_name: [jiffies...]} for 'cpu' and each 'cpuN'."""
    out = {}
    with open("/proc/stat") as f:
        for line in f:
            if line.startswith("cpu"):
                parts = line.split()
                name = parts[0]
                out[name] = list(map(int, parts[1:]))
            elif not line.startswith("cpu"):
                break
    return out


class PerCoreCpu:
    """Compute per-core CPU% from successive /proc/stat reads."""
    def __init__(self):
        self._prev = _read_cpu_lines()

    def sample(self):
        """Return {'total': pct, 'cores': [pct, pct, ...]} since last call."""
        cur = _read_cpu_lines()
        result = {"total": 0.0, "cores": []}
        # overall
        result["total"] = self._pct(self._prev.get("cpu"), cur.get("cpu"))
        # per core, in order cpu0, cpu1, ...
        i = 0
        while f"cpu{i}" in cur:
            result["cores"].append(self._pct(self._prev.get(f"cpu{i}"), cur.get(f"cpu{i}")))
            i += 1
        self._prev = cur
        return result

    @staticmethod
    def _pct(prev, cur):
        if not prev or not cur:
            return 0.0
        prev_idle = prev[3] + (prev[4] if len(prev) > 4 else 0)
        cur_idle = cur[3] + (cur[4] if len(cur) > 4 else 0)
        prev_total = sum(prev)
        cur_total = sum(cur)
        dt = cur_total - prev_total
        di = cur_idle - prev_idle
        if dt <= 0:
            return 0.0
        return round(100.0 * (dt - di) / dt, 1)
