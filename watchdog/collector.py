import os
import time

# Clock ticks per second — how /proc/<pid>/stat counts CPU time.
# Almost always 100 on Linux, but read it properly instead of hardcoding.
CLK_TCK = os.sysconf("SC_CLK_TCK")


def read_proc_stat(pid):
    """Return (comm, utime+stime) for a pid, or None if it vanished."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            data = f.read()
    except (FileNotFoundError, ProcessLookupError):
        return None  # process died between listing and reading — normal

    # The process name is in parens and can itself contain spaces or ')',
    # so split on the LAST ')' to stay safe, then parse the rest by spaces.
    rparen = data.rfind(")")
    comm = data[data.find("(") + 1 : rparen]
    fields = data[rparen + 2 :].split()

    # After the ') ', field indices shift. utime is field 14 and stime 15
    # in the man-page numbering (1-based); here that's index 11 and 12.
    utime = int(fields[11])
    stime = int(fields[12])
    return comm, utime + stime


def read_rss_kb(pid):
    """Resident memory (physical RAM) in KB for a pid, or 0."""
    try:
        with open(f"/proc/{pid}/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])  # value is in KB
    except (FileNotFoundError, ProcessLookupError):
        pass
    return 0


def list_pids():
    """Every numeric entry in /proc is a live process id."""
    return [int(e) for e in os.listdir("/proc") if e.isdigit()]


def snapshot():
    """One reading: {pid: {'comm', 'cpu_ticks', 'rss_kb'}}."""
    snap = {}
    for pid in list_pids():
        stat = read_proc_stat(pid)
        if stat is None:
            continue
        comm, cpu_ticks = stat
        snap[pid] = {"comm": comm, "cpu_ticks": cpu_ticks, "rss_kb": read_rss_kb(pid)}
    return snap


def sample(interval=1.0):
    """Take two snapshots `interval` apart and compute CPU% per process."""
    first = snapshot()
    time.sleep(interval)
    second = snapshot()

    rows = []
    for pid, cur in second.items():
        prev = first.get(pid)
        if prev is None:
            continue  # process appeared during the interval — skip this round
        ticks_used = cur["cpu_ticks"] - prev["cpu_ticks"]
        # ticks_used / CLK_TCK = CPU-seconds used; divide by wall interval → fraction of one core
        cpu_pct = 100.0 * (ticks_used / CLK_TCK) / interval
        rows.append({
            "pid": pid,
            "comm": cur["comm"],
            "cpu_pct": round(cpu_pct, 1),
            "rss_mb": round(cur["rss_kb"] / 1024, 1),
        })
    return rows


if __name__ == "__main__":
    import sys
    from detector import Detector
    from hwdog import HardwareWatchdog

    # Hardware reboot is OFF unless you pass --arm-hardware-reboot
    armed = "--arm-hardware-reboot" in sys.argv
    hwdog = HardwareWatchdog(armed=armed)
    hwdog.open()

    detector = Detector()
    try:
        while True:
            rows = sample(1.0)
            rows = detector.update(rows)
            rows.sort(key=lambda r: r["cpu_pct"], reverse=True)

            hwdog.pet()   # tell the hardware "I'm alive" every tick

            print("\033[2J\033[H", end="")
            armstate = "ARMED" if armed else "disarmed"
            print(f"watchdog  |  hw-reboot: {armstate}")
            print(f"{'PID':>7}  {'CPU%':>6}  {'MEM(MB)':>8}  {'!':<1}  COMM")
            for r in rows[:15]:
                mark = "!" if r["anomaly"] else " "
                line = (f"{r['pid']:>7}  {r['cpu_pct']:>6}  {r['rss_mb']:>8}  {mark}  "
                        f"cz={r['cpu_z']:>5}  {r['comm']}")
                if r["anomaly"]:
                    line = f"\033[31m{line}\033[0m   <-- {r['reason']}"
                print(line)
    except KeyboardInterrupt:
        pass
    finally:
        hwdog.close()   # clean disarm on Ctrl+C — no reboot
