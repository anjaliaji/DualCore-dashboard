"""
Root-cause with a system-pressure gate + incident state machine.

- Pressure sustained for SUSTAIN_TICKS -> incident begins, we heal every tick.
- While in an incident, we KEEP diagnosing (so healer keeps sweeping new workers)
  until pressure stays below the release level for RELEASE_TICKS ticks.
This makes CPU hold flat after healing instead of oscillating.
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


# ---- tunable thresholds ----
PRESSURE_RATIO = 0.85     # enter-incident: total CPU above 85% of all cores
RELEASE_RATIO  = 0.70     # exit-incident: pressure considered relieved below 70%
SUSTAIN_TICKS  = 3        # ticks of high pressure before an incident starts
RELEASE_TICKS  = 4        # ticks of low pressure before incident ends
MIN_CULPRIT_CPU = 20.0


_state = {"in_incident": False, "high_streak": 0, "low_streak": 0}


def _cpu_analyzer(rows, cores):
    total_cpu = sum(r["cpu_pct"] for r in rows)
    capacity = cores * 100.0
    ratio = total_cpu / capacity if capacity else 0.0

    busy = sorted(rows, key=lambda r: r["cpu_pct"], reverse=True)
    top = busy[0] if busy else None
    # Is there still a heavy offender present? (the true "storm exists" signal)
    offender_present = top is not None and top["cpu_pct"] >= MIN_CULPRIT_CPU

    if not _state["in_incident"]:
        # START condition: sustained high SYSTEM pressure
        if ratio >= PRESSURE_RATIO:
            _state["high_streak"] += 1
        else:
            _state["high_streak"] = 0
        if _state["high_streak"] < SUSTAIN_TICKS:
            return None
        _state["in_incident"] = True
        _state["low_streak"] = 0
    else:
        # EXIT condition: the offender is GONE (not merely throttled).
        # We judge "gone" by absence of any heavy consumer, NOT by low total CPU
        # (low CPU is the RESULT of our capping, not proof the storm ended).
        if not offender_present:
            _state["low_streak"] += 1
        else:
            _state["low_streak"] = 0
        if _state["low_streak"] >= RELEASE_TICKS:
            _state["in_incident"] = False
            _state["high_streak"] = 0
            _state["low_streak"] = 0
            return None

    # Active incident: sweep the current top offender EVERY tick.
    if not offender_present:
        return None
    culprit = top

    victims = [r for r in rows
               if r["pid"] != culprit["pid"] and 0.5 < r["cpu_pct"] < culprit["cpu_pct"]]
    victims.sort(key=lambda r: r["cpu_pct"], reverse=True)

    verdict = (f"SYSTEM CPU {ratio*100:.0f}% of {cores} cores (incident active) — "
               f"{culprit['comm']} (PID {culprit['pid']}) leading at {culprit['cpu_pct']}%")
    action = {
        "kind": "throttle_or_kill",
        "target_pid": culprit["pid"],
        "target_comm": culprit["comm"],
        "human": f"sweep {culprit['comm']} group into cap",
    }
    return Diagnosis("CPU", culprit, victims, verdict, action)

def _mem_analyzer(rows, cores):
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
