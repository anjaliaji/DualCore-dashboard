import os


class HardwareWatchdog:
    """
    Wraps the Pi's /dev/watchdog hardware timer.

    Once opened (and armed), the kernel starts a countdown (~15s default on
    bcm2835-wdt). We must pet() before it expires or the SoC reboots the board.

    Safe-close rule: writing 'V' before closing disarms the timer, so a *clean*
    shutdown of our daemon does NOT reboot. Only a crash / kill -9 (which skips
    the clean close) leaves it armed → reboot. That's what makes it a real failsafe.
    """

    DEVICE = "/dev/watchdog"

    def __init__(self, armed=False):
        self.armed = armed      # when False, we simulate instead of touching hardware
        self._fd = None

    def open(self):
        if not self.armed:
            print("[hwdog] DISARMED — not opening /dev/watchdog (simulation mode)")
            return
        # O_WRONLY opens (and thereby ARMS) the hardware watchdog
        self._fd = os.open(self.DEVICE, os.O_WRONLY)
        print("[hwdog] ARMED — /dev/watchdog open, countdown running")

    def pet(self):
        """Reset the countdown. Call this every loop tick."""
        if not self.armed:
            return              # simulation: nothing to pet
        if self._fd is not None:
            os.write(self._fd, b"w")   # any byte resets the timer; 'w' by convention

    def close(self):
        """Clean shutdown: disarm with 'V' so we DON'T reboot on normal exit."""
        if not self.armed or self._fd is None:
            return
        try:
            os.write(self._fd, b"V")   # magic 'V' = disarm on close
            os.close(self._fd)
            print("[hwdog] disarmed and closed cleanly (no reboot)")
        except OSError as e:
            print(f"[hwdog] close error: {e}")
        finally:
            self._fd = None
