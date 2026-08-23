import os
import time
import threading

from collector import sample
from detector import Detector
from hwdog import HardwareWatchdog
from rootcause import diagnose
from healer_group import Healer     # Option A: process-group throttling

state_lock = threading.Lock()
latest = {
    "rows": [],
    "rootcause": None,
    "heal": None,
    "hist": {"cpu": [], "mem": []},
    "meta": {"cores": os.cpu_count() or 4, "hw": "disarmed", "heal": "dry-run"},
}


def run_loop(armed=False, heal_live=False):
    cores = os.cpu_count() or 4
    hwdog = HardwareWatchdog(armed=armed)
    hwdog.open()
    detector = Detector()
    healer = Healer(dry_run=not heal_live)

    latest["meta"] = {
        "cores": cores,
        "hw": "ARMED" if armed else "disarmed",
        "heal": "LIVE" if heal_live else "dry-run",
    }

    while True:
        try:
            rows = sample(1.0)
            rows = detector.update(rows)
            diag = diagnose(rows, cores=cores)
            heal_msg = healer.heal(diag, time.monotonic(), rows=rows)
            print(f"[dbg] diag={'yes' if diag else 'no'} heal_msg={heal_msg!r}")

            total_cpu = round(sum(r["cpu_pct"] for r in rows), 1)
            total_mem = round(sum(r["rss_mb"] for r in rows), 1)

            rows.sort(key=lambda r: r["cpu_pct"], reverse=True)
            hwdog.pet()

            with state_lock:
                latest["rows"] = rows[:12]
                latest["rootcause"] = diag.line() if diag else None
                if heal_msg:
                    latest["heal"] = heal_msg
                h = latest["hist"]
                h["cpu"].append(total_cpu)
                h["mem"].append(total_mem)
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
