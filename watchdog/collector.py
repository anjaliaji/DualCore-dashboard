import os
import time

CLK_TCK = os.sysconf("SC_CLK_TCK")


def read_proc_stat(pid):
    """Return (comm, utime+stime) for a pid, or None if it vanished."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            data = f.read()
    except (FileNotFoundError, ProcessLookupError):
        return None
    rparen = data.rfind(")")
    comm = data[data.find("(") + 1 : rparen]
    fields = data[rparen + 2 :].split()
    utime = int(fields[11])
    stime = int(fields[12])
    return comm, utime + stime


def read_rss_kb(pid):
    """Resident memory (physical RAM) in KB for a pid, or 0."""
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
    except (FileNotFoundError, ProcessLookupError):
        pass
    return 0


def list_pids():
    return [int(e) for e in os.listdir("/proc") if e.isdigit()]


def snapshot():
    snap = {}
    for pid in list_pids():
        stat = read_proc_stat(pid)
        if stat is None:
            continue
        comm, cpu_ticks = stat
        snap[pid] = {"comm": comm, "cpu_ticks": cpu_ticks, "rss_kb": read_rss_kb(pid)}
    return snap


def sample(interval=1.0):
    first = snapshot()
    time.sleep(interval)
    second = snapshot()
    rows = []
    for pid, cur in second.items():
        prev = first.get(pid)
        if prev is None:
            continue
        ticks_used = cur["cpu_ticks"] - prev["cpu_ticks"]
        cpu_pct = 100.0 * (ticks_used / CLK_TCK) / interval
        rows.append({
            "pid": pid,
            "comm": cur["comm"],
            "cpu_pct": round(cpu_pct, 1),
            "rss_mb": round(cur["rss_kb"] / 1024, 1),
        })
    return rows


if __name__ == "__main__":
    import sys, time
    from detector import Detector
    from hwdog import HardwareWatchdog
    from rootcause import diagnose
    from healer import Healer

    cores = os.cpu_count() or 2
    armed = "--arm-hardware-reboot" in sys.argv
    heal_live = "--heal" in sys.argv

    hwdog = HardwareWatchdog(armed=armed)
    hwdog.open()
    detector = Detector()
    healer = Healer(dry_run=not heal_live)

    try:
        while True:
            rows = sample(1.0)
            rows = detector.update(rows)
            diag = diagnose(rows, cores=cores)
            heal_msg = healer.heal(diag, time.monotonic())

            rows.sort(key=lambda r: r["cpu_pct"], reverse=True)
            hwdog.pet()

            print("\033[2J\033[H", end="")
            armstate = "ARMED" if armed else "disarmed"
            healstate = "LIVE" if heal_live else "dry-run"
            print(f"watchdog  |  hw-reboot: {armstate}  |  self-heal: {healstate}  |  cores: {cores}")
            print(f"{'PID':>7}  {'CPU%':>6}  {'MEM(MB)':>8}  {'!':<1}  COMM")
            for r in rows[:12]:
                mark = "!" if r["anomaly"] else " "
                line = (f"{r['pid']:>7}  {r['cpu_pct']:>6}  {r['rss_mb']:>8}  {mark}  "
                        f"cz={r['cpu_z']:>5}  {r['comm']}")
                if r["anomaly"]:
                    line = f"\033[31m{line}\033[0m"
                print(line)

            print()
            if diag:
                print(f"\033[33m{diag.line()}\033[0m")
            else:
                print("no contention detected")
            if heal_msg:
                print(f"\033[36m{heal_msg}\033[0m")
    except KeyboardInterrupt:
        pass
    finally:
        hwdog.close()
