import os
import time
import threading
from datetime import datetime

from collector import sample
from detector import Detector
from hwdog import HardwareWatchdog
from rootcause import diagnose
from healer_group import Healer
from sysinfo import mem_info, PerCoreCpu, cpu_temp

state_lock = threading.Lock()

# tunable config the dashboard can change live
config = {
    "pressure_ratio": 0.60,   # matches rootcause default; dashboard can override
}

latest = {
    "rows": [],
    "rootcause": None,
    "heal": None,
    "hist": {"cpu": [], "mem": [], "temp": []},
    "percore": [],
    "temp": {"celsius": None, "state": "unknown"},
    "mem": {"used_mb": 0, "total_mb": 0, "used_pct": 0},
    "watchdog": {"mode": "simulated", "timeout_s": 15, "since_pet_s": 0, "remaining_s": 15},
    "incidents": [],          # log of past incidents
    "alert": None,            # transient notification for the GUI
    "meta": {"cores": os.cpu_count() or 4, "hw": "disarmed", "heal": "dry-run"},
}

MAX_INCIDENTS = 30


def _add_incident(culprit_comm, culprit_pid, detail, action):
    entry = {
        "time": datetime.now().strftime("%H:%M:%S"),
        "comm": culprit_comm,
        "pid": culprit_pid,
        "detail": detail,
        "action": action,
    }
    latest["incidents"].insert(0, entry)      # newest first
    del latest["incidents"][MAX_INCIDENTS:]


def run_loop(armed=False, heal_live=False):
    cores = os.cpu_count() or 4
    hwdog = HardwareWatchdog(armed=armed)
    hwdog.open()
    detector = Detector()
    healer = Healer(dry_run=not heal_live)
    percore = PerCoreCpu()

    with state_lock:
        latest["meta"] = {
            "cores": cores,
            "hw": "ARMED" if armed else "disarmed",
            "heal": "LIVE" if heal_live else "dry-run",
        }

    was_incident = False   # to detect incident start/end for logging + alerts

    while True:
        try:
            rows = sample(1.0)
            rows = detector.update(rows)

            # push live tunable into rootcause module
            import rootcause
            rootcause.PRESSURE_RATIO = config["pressure_ratio"]

            diag = diagnose(rows, cores=cores)
            heal_msg = healer.heal(diag, time.monotonic(), rows=rows)
            hwdog.pet()

            core_stats = percore.sample()
            used_mb, total_mb, used_pct = mem_info()
            temp_c, temp_state = cpu_temp()
            total_cpu = round(sum(r["cpu_pct"] for r in rows), 1)

            rows.sort(key=lambda r: r["cpu_pct"], reverse=True)

            # incident start/end tracking for log + alert
            now_incident = diag is not None
            alert = None
            if now_incident and not was_incident and diag is not None:
                # incident just started — log it and raise an alert
                c = diag.culprit
                _add_incident(diag.action["target_comm"], c["pid"],
                              diag.verdict, diag.action["human"])
                alert = {
                    "kind": "incident",
                    "text": f"{diag.action['target_comm']} is consuming heavy resources — containing it",
                    "time": datetime.now().strftime("%H:%M:%S"),
                }
            was_incident = now_incident

            with state_lock:
                latest["rows"] = rows[:15]
                latest["rootcause"] = diag.line() if diag else None
                if heal_msg:
                    latest["heal"] = heal_msg
                latest["percore"] = core_stats["cores"]
                latest["mem"] = {"used_mb": used_mb, "total_mb": total_mb, "used_pct": used_pct}
                latest["temp"] = {"celsius": temp_c, "state": temp_state}
                latest["watchdog"] = hwdog.telemetry()
                if alert:
                    latest["alert"] = alert
                h = latest["hist"]
                h["cpu"].append(min(total_cpu, cores * 100))
                h["mem"].append(used_pct)
                if temp_c is not None:
                    h["temp"].append(temp_c)
                    h["temp"] = h["temp"][-60:]
                h["cpu"] = h["cpu"][-60:]
                h["mem"] = h["mem"][-60:]
        except KeyboardInterrupt:
            break
        except Exception as e:
            import traceback
            print("[loop error]", e)
            traceback.print_exc()
            time.sleep(1)

    hwdog.close()
