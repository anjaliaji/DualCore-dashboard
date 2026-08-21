import os
import subprocess


class Healer:
    """
    Acts on a Diagnosis.action.
    dry_run=True (default): only logs what it WOULD do.
    dry_run=False (--heal): actually acts. Restart service, or throttle runaway.
    No hard kills in the auto path. Cooldown stops repeated action on the same target.
    """

    def __init__(self, dry_run=True, cooldown_s=15):
        self.dry_run = dry_run
        self.cooldown_s = cooldown_s
        self._last_action = {}

    def _cooling_down(self, key, now):
        last = self._last_action.get(key)
        return last is not None and (now - last) < self.cooldown_s

    @staticmethod
    def service_for_pid(pid):
        """Which systemd .service owns this pid (via cgroup), or None."""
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

    def heal(self, diagnosis, now):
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
        else:
            key = f"pid:{pid}"
            if self._cooling_down(key, now):
                return None
            self._last_action[key] = now
            return self._throttle(pid, comm)

    def _restart_service(self, unit):
        if self.dry_run:
            return f"[DRY-RUN] would restart service: {unit}"
        try:
            subprocess.run(["systemctl", "restart", unit], check=True, timeout=10)
            return f"HEALED: restarted service {unit}"
        except Exception as e:
            return f"heal error restarting {unit}: {e}"

    def _throttle(self, pid, comm):
        if self.dry_run:
            return f"[DRY-RUN] would cap {comm} (PID {pid}) CPU to 20%"
        try:
            cg = f"/sys/fs/cgroup/watchdog_throttle"
            os.makedirs(cg, exist_ok=True)
            # 20000 100000 = 20ms every 100ms = 20% of one core
            with open(f"{cg}/cpu.max", "w") as f:
                f.write("20000 100000")
            with open(f"{cg}/cgroup.procs", "w") as f:
                f.write(str(pid))
            return f"HEALED: capped {comm} (PID {pid}) to 20% of one core"
        except Exception as e:
            return f"heal error throttling {pid}: {e}"
