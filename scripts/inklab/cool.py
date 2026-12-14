"""A process-local duty limiter for long HIP loops. No writes to hardware settings."""

from pathlib import Path
import os
import time
import torch


class Pacer:
    def __init__(self, sensor):
        self.sensor = sensor
        self.last = time.monotonic()
        self.report = self.last
        self.high = 0.0
        self.cycles = 0
        self.duty = 0.41

    def read(self):
        value = int(self.sensor.read_text()) * 0.001
        if not 0 < value < 145:
            raise RuntimeError("invalid hwmon junction temperature")
        return value

    def finish(self):
        # Synchronization keeps the host from enqueuing another long window of work.
        torch.cuda.synchronize()
        now = time.monotonic()
        busy = min(0.08, max(0.002, now - self.last))
        t = self.read()
        self.high = max(t, self.high)
        self.cycles += 1
        if t >= 94:
            self.duty = max(0.16, self.duty * 0.76)
            while t > 81:
                time.sleep(0.2)
                t = self.read()
                if time.monotonic() - now > 90:
                    raise RuntimeError("GPU remains hot; stopped")
        elif t >= 90:
            self.duty = max(0.20, self.duty - 0.018)
        elif t <= 85:
            self.duty = min(0.63, self.duty + 0.001)
        time.sleep(busy * (1 / self.duty - 1))
        self.last = time.monotonic()
        if self.last - self.report > 45:
            print(
                f"GPU junction {t:.0f} C, peak {self.high:.0f} C, duty {self.duty:.2f}", flush=True
            )
            self.report = self.last


def amdgpu_sensor():
    env = os.getenv("INK_HWMON")
    if env:
        return Path(env)
    for f in sorted(Path("/sys/class/drm").glob("card*/device/hwmon/hwmon*/temp*_label")):
        if f.read_text().strip().lower() == "junction":
            return f.with_name(f.name.replace("_label", "_input"))
    return None


_pacer = None


def pace(device):
    global _pacer
    if not torch.version.hip or str(device).split(":")[0] != "cuda":
        return
    if _pacer is None:
        sensor = amdgpu_sensor()
        if sensor is None:
            if os.getenv("INK_HWMON"):
                raise RuntimeError("hwmon not found")
            _pacer = False
        else:
            _pacer = Pacer(sensor)
            print("GPU pacing", sensor, flush=True)
    if _pacer:
        _pacer.finish()
