import os
import time


class HardwareWatchdog:
    """
    Wraps the Pi's /dev/watchdog hardware timer.

    Exposes timer telemetry for the dashboard:
      - timeout_s: the configured watchdog timeout (countdown length)
      - since_pet_s: seconds since we last petted
      - remaining_s: timeout_s - since_pet_s (the live countdown)

    When armed, these reflect the real hardware. When disarmed, we SIMULATE the
    same countdown (based on a fixed timeout) so the dashboard shows a live timer
    either way, clearly labelled as simulated.
    """

    DEVICE = "/dev/watchdog"
    DEFAULT_TIMEOUT = 15   # bcm2835-wdt default is ~15s

    def __init__(self, armed=False):
        self.armed = armed
        self._fd = None
        self.timeout_s = self.DEFAULT_TIMEOUT
        self._last_pet = time.monotonic()

    def open(self):
        if not self.armed:
            print("[hwdog] DISARMED — simulated countdown only")
            self._last_pet = time.monotonic()
            return
        self._fd = os.open(self.DEVICE, os.O_WRONLY)
        self._last_pet = time.monotonic()
        print("[hwdog] ARMED — /dev/watchdog open, countdown running")

    def pet(self):
        self._last_pet = time.monotonic()
        if not self.armed:
            return
        if self._fd is not None:
            os.write(self._fd, b"w")

    def telemetry(self):
        """Return dict the dashboard renders: timeout, elapsed, remaining, mode."""
        since = time.monotonic() - self._last_pet
        remaining = max(0.0, self.timeout_s - since)
        return {
            "armed": self.armed,
            "mode": "ARMED" if self.armed else "simulated",
            "timeout_s": self.timeout_s,
            "since_pet_s": round(since, 1),
            "remaining_s": round(remaining, 1),
        }

    def close(self):
        if not self.armed or self._fd is None:
            return
        try:
            os.write(self._fd, b"V")
            os.close(self._fd)
            print("[hwdog] disarmed and closed cleanly (no reboot)")
        except OSError as e:
            print(f"[hwdog] close error: {e}")
        finally:
            self._fd = None
