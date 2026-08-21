"""
Root-cause analysis. Extensible: each analyzer handles one resource.
Add an analyzer function to ANALYZERS to cover a new resource.
"""


class Diagnosis:
    def __init__(self, resource, culprit, victims, verdict, action):
        self.resource = resource
        self.culprit = culprit
        self.victims = victims
        self.verdict = verdict
        self.action = action

    def line(self):
        vic = ", ".join(f"{v['comm']}({v['pid']})" for v in self.victims[:3]) or "none yet"
        return (f"ROOT CAUSE [{self.resource}]: {self.verdict}  "
                f"| victims: {vic}  | suggest: {self.action['human']}")


def _cpu_analyzer(rows, cores):
    """Fire if any anomalous process is dominating a CPU core."""
    anomalous = [r for r in rows if r.get("anomaly")]
    if not anomalous:
        return None

    culprit = max(anomalous, key=lambda r: r["cpu_pct"])
    # A single process using ~a full core (>=50%) is already a CPU problem.
    if culprit["cpu_pct"] < 50:
        return None

    victims = [r for r in rows
               if r["pid"] != culprit["pid"] and 0.5 < r["cpu_pct"] < culprit["cpu_pct"]]
    victims.sort(key=lambda r: r["cpu_pct"], reverse=True)

    verdict = (f"{culprit['comm']} (PID {culprit['pid']}) is saturating the CPU "
               f"at {culprit['cpu_pct']}%, contending for {cores} cores")
    action = {
        "kind": "throttle_or_kill",
        "target_pid": culprit["pid"],
        "target_comm": culprit["comm"],
        "human": f"throttle or restart {culprit['comm']} (PID {culprit['pid']})",
    }
    return Diagnosis("CPU", culprit, victims, verdict, action)


def _mem_analyzer(rows, cores):
    """Fire if an anomalous process shows abnormal memory growth."""
    anomalous = [r for r in rows if r.get("anomaly")]
    mem_suspects = [r for r in anomalous if r.get("mem_z", 0) > 3.0]
    if not mem_suspects:
        return None
    culprit = max(mem_suspects, key=lambda r: r["rss_mb"])
    verdict = (f"{culprit['comm']} (PID {culprit['pid']}) memory climbing to "
               f"{culprit['rss_mb']}MB — possible leak, risk of OOM kill")
    action = {
        "kind": "restart",
        "target_pid": culprit["pid"],
        "target_comm": culprit["comm"],
        "human": f"restart {culprit['comm']} (PID {culprit['pid']}) before OOM",
    }
    return Diagnosis("MEMORY", culprit, [], verdict, action)


ANALYZERS = [_cpu_analyzer, _mem_analyzer]


def diagnose(rows, cores=2):
    for analyzer in ANALYZERS:
        d = analyzer(rows, cores)
        if d is not None:
            return d
    return None
