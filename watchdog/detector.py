class Stat:
    """Running EWMA mean and variance for one metric of one process."""
    def __init__(self, alpha=0.3):
        self.alpha = alpha
        self.mean = None
        self.var = 0.0
        self.n = 0
        self.warmup_guard = 5
    def update(self, x):
        """Feed a new reading; return its z-score. Freezes learning during spikes."""
        self.n += 1
        if self.mean is None:
            self.mean = x
            return 0.0

        std = self.var ** 0.5
        # z-score computed against the CURRENT (pre-update) baseline
        z = 0.0 if std < 1e-6 else (x - self.mean) / std

        # Freeze baseline learning while the reading looks anomalous (|z| high).
        # This stops a sustained hog from "teaching" the baseline that 100% is normal.
        if abs(z) < 3.0 or self.n < self.warmup_guard:
            diff = x - self.mean
            self.mean += self.alpha * diff
            self.var = (1 - self.alpha) * (self.var + self.alpha * diff * diff)

        return z

class Detector:
    """
    Tracks per-process CPU and memory baselines and flags anomalies.
    Thresholds are plain attributes so the dashboard can tune them live later.
    """
    def __init__(self):
        self.z_threshold = 3.0        # how many std-devs = suspicious
        self.cpu_floor = 20.0         # ignore CPU anomalies below this %
        self.mem_floor_mb = 50.0      # ignore mem anomalies below this MB
        self.warmup = 5               # samples needed before trusting z-scores
        self._stats = {}              # {pid: {"cpu":Stat,"mem":Stat,"comm":str}}
        self.cpu_ceiling = 85.0    # any process above this is flagged regardless of history
    def update(self, rows):
        seen = set()
        out = []
        for r in rows:
            pid = r["pid"]
            seen.add(pid)
            s = self._stats.get(pid)
            if s is None:
                s = {"cpu": Stat(), "mem": Stat(), "comm": r["comm"]}
                self._stats[pid] = s

            cpu_z = s["cpu"].update(r["cpu_pct"])
            mem_z = s["mem"].update(r["rss_mb"])

            warm = s["cpu"].n >= self.warmup
            cpu_anom = ((warm and cpu_z > self.z_threshold and r["cpu_pct"] >= self.cpu_floor) or r["cpu_pct"] >= self.cpu_ceiling)      # absolute: this much CPU is always suspicious
            mem_anom = warm and mem_z > self.z_threshold and r["rss_mb"] >= self.mem_floor_mb

            r = dict(r)
            r["cpu_z"] = round(cpu_z, 1)
            r["mem_z"] = round(mem_z, 1)
            r["anomaly"] = cpu_anom or mem_anom
            r["reason"] = self._reason(cpu_anom, mem_anom, r)
            out.append(r)

        for dead in set(self._stats) - seen:
            del self._stats[dead]
        return out

    @staticmethod
    def _reason(cpu_anom, mem_anom, r):
        parts = []
        if cpu_anom:
            parts.append(f"CPU {r['cpu_pct']}% (z={r['cpu_z']})")
        if mem_anom:
            parts.append(f"MEM {r['rss_mb']}MB (z={r['mem_z']})")
        return " + ".join(parts)
