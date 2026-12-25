"""Python handle on the simulated testbench. Builds the C core on first use."""
import ctypes
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCES = [ROOT / "core/sentinel.c", ROOT / "sim/bench.c"]
LIB = ROOT / "build/libsentinel.so"

INPUTS = ["throttle", "noise", "disconnect", "spoof", "estop", "heartbeat_lost", "bus_glitch_ms", "bus_stuck",
          "adc_fail", "encoder_loss", "load"]
OUTPUTS = ["time", "state", "request", "act", "rpm", "current", "bus_mv", "health", "c_throttle", "c_imu", "c_can",
           "imu_sigma", "armed", "relay", "dtc", "recoveries", "inhibited"]
NORMAL, WARNING, DEGRADED, FAILSAFE = range(4)


def load():
    newest = max(p.stat().st_mtime for p in [*SOURCES, ROOT / "core/sentinel.h"])
    if not LIB.exists() or LIB.stat().st_mtime < newest:
        LIB.parent.mkdir(exist_ok=True)
        subprocess.run(["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC",
                        "-o", str(LIB), *map(str, SOURCES)], check=True)
    lib = ctypes.CDLL(str(LIB))
    lib.sim_get.restype = ctypes.c_float
    lib.sim_set.argtypes = [ctypes.c_int, ctypes.c_float]
    lib.sim_reset.argtypes = [ctypes.c_uint32]
    return lib


class Bench:
    """One simulated bench. The C side holds a single instance, so use one Bench at a time."""

    def __init__(self, seed=1):
        self.lib = load()
        self.lib.sim_reset(seed)

    def set(self, **inputs):
        for name, value in inputs.items():
            self.lib.sim_set(INPUTS.index(name), float(value))

    def step(self):
        self.lib.sim_step()
        return {name: self.lib.sim_get(i) for i, name in enumerate(OUTPUTS)}

    def run(self, seconds):
        return [self.step() for _ in range(round(seconds * 20))]

    def arm(self):
        self.set(throttle=0)
        return self.run(2.5)[-1]

    def ramp(self, target, seconds=1.0):
        """Move the throttle like a hand would. A jump of over 50 points counts as a fault."""
        start, n, rows = getattr(self, "_throttle", 0.0), max(1, round(seconds * 20)), []
        for i in range(1, n + 1):
            self.set(throttle=start + (target - start) * i / n)
            rows.append(self.step())
        self._throttle = target
        return rows
