import os
import subprocess


class Healer:
    """
    Option A healer: throttles the ENTIRE offending process group (all PIDs
    sharing the culprit's comm and still busy), so fork-storms are contained.
    Drop-in replacement for healer.Healer — same interface, plus rows= in heal().
    """

    CAP_GROUP = "/sys/fs/cgroup/watchdog_throttle"
    BUSY_FLOOR = 1.0    # low, so many-worker storms (small per-process CPU) are all caught

    def __init__(self, dry_run=True, cooldown_s=1):
        self.dry_run = dry_run
        self.cooldown_s = cooldown_s
        self._last_action = {}

    def _cooling_down(self, key, now):
        last = self._last_action.get(key)
        return last is not None and (now - last) < self.cooldown_s

    @staticmethod
    def service_for_pid(pid):
        try:
            with open(f"/proc/{pid}/cgroup") as f:
                data = f.read()
        except (FileNotFoundError, ProcessLookupError):
            return None
        for line in data.splitlines():
            if ".service" in line:
                seg = line.strip().split("/")[-1]
                if seg.endswith(".service"):
                    return seg
        return None

    def heal(self, diagnosis, now, rows=None):
        if diagnosis is None:
            return None
        action = diagnosis.action
        pid = action["target_pid"]
        comm = action["target_comm"]

        unit = self.service_for_pid(pid)
        if unit:
            key = f"svc:{unit}"
            if self._cooling_down(key, now):
                return None
            self._last_action[key] = now
            return self._restart_service(unit)

        key = f"grp:{comm}"
        if self._cooling_down(key, now):
            return None
        self._last_action[key] = now
        group = [r["pid"] for r in (rows or [])
                 if r["comm"] == comm and r["cpu_pct"] >= self.BUSY_FLOOR]
        if not group:
            group = [pid]
        return self._throttle_group(group, comm)

    def _restart_service(self, unit):
        if self.dry_run:
            return f"[DRY-RUN] would restart service: {unit}"
        try:
            subprocess.run(["systemctl", "restart", unit], check=True, timeout=10)
            return f"HEALED: restarted service {unit}"
        except Exception as e:
            return f"heal error restarting {unit}: {e}"

    def _ensure_cap_group(self):
        root = "/sys/fs/cgroup"
        os.makedirs(self.CAP_GROUP, exist_ok=True)
        try:
            with open(f"{root}/cgroup.subtree_control", "w") as f:
                f.write("+cpu")
        except OSError:
            pass
        with open(f"{self.CAP_GROUP}/cpu.max", "w") as f:
            f.write("20000 100000")   # 20% of one core, shared by the whole group

    def _throttle_group(self, pids, comm):
        if self.dry_run:
            return f"[DRY-RUN] would cap {len(pids)} {comm} process(es) to 20% total"
        try:
            self._ensure_cap_group()
            capped = 0
            for pid in pids:
                try:
                    with open(f"{self.CAP_GROUP}/cgroup.procs", "w") as f:
                        f.write(str(pid))
                    capped += 1
                except (FileNotFoundError, ProcessLookupError, OSError):
                    pass
            return f"HEALED: capped {capped} {comm} process(es) to 20% total CPU"
        except Exception as e:
            return f"heal error throttling group {comm}: {e}"
    def cleanup_if_idle(self, diagnosis):
        """When nothing is wrong, release any throttled processes."""
        if diagnosis is not None:
            return
        try:
            with open(f"{self.CAP_GROUP}/cgroup.procs") as f:
                pids = f.read().split()
        except (FileNotFoundError, OSError):
            return
        # move any lingering pids back to root cgroup (un-throttle)
        for pid in pids:
            try:
                with open("/sys/fs/cgroup/cgroup.procs", "w") as f:
                    f.write(pid)
            except OSError:
                pass
