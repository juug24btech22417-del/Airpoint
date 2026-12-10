"""Real performance measurements - never fabricated numbers.

FPS and latency come from the pipeline's own timestamps; CPU is derived from
process CPU time; memory is the process working set reported by the OS.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field

IS_WINDOWS = sys.platform == "win32"


class _ProcessMemory:
    def __init__(self) -> None:
        self._available = False
        if not IS_WINDOWS:
            return
        import ctypes

        class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        self._ctypes = ctypes
        self._struct = PROCESS_MEMORY_COUNTERS
        self._psapi = ctypes.WinDLL("psapi")
        self._kernel32 = ctypes.WinDLL("kernel32")
        self._kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        # Explicit signatures: without them ctypes guesses C int and overflows on
        # a 64-bit HANDLE.
        self._psapi.GetProcessMemoryInfo.argtypes = (
            ctypes.c_void_p,
            ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
            ctypes.c_ulong,
        )
        self._psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        self._available = True

    def working_set_mb(self) -> float:
        if not self._available:
            try:
                import resource

                return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
            except Exception:
                return 0.0
        counters = self._struct()
        counters.cb = self._ctypes.sizeof(self._struct)
        handle = self._ctypes.c_void_p(self._kernel32.GetCurrentProcess())
        if self._psapi.GetProcessMemoryInfo(handle, self._ctypes.byref(counters), counters.cb):
            return counters.WorkingSetSize / (1024.0 * 1024.0)
        return 0.0


_mem = _ProcessMemory()


@dataclass
class ResourceSampler:
    """Samples CPU% and RSS with a bounded history (no unbounded growth)."""

    history: int = 60
    _last_wall: float = field(default_factory=time.monotonic)
    _last_cpu: float = field(default_factory=time.process_time)
    _cpu_history: list[float] = field(default_factory=list)
    _mem_history: list[float] = field(default_factory=list)

    def sample(self) -> dict:
        wall = time.monotonic()
        cpu = time.process_time()
        dw = max(1e-6, wall - self._last_wall)
        dc = max(0.0, cpu - self._last_cpu)
        self._last_wall, self._last_cpu = wall, cpu
        pct = min(999.0, dc / dw * 100.0)
        mem = _mem.working_set_mb()

        self._cpu_history.append(pct)
        self._mem_history.append(mem)
        if len(self._cpu_history) > self.history:
            del self._cpu_history[: len(self._cpu_history) - self.history]
        if len(self._mem_history) > self.history:
            del self._mem_history[: len(self._mem_history) - self.history]

        return {
            "cpu_percent": round(pct, 1),
            "memory_mb": round(mem, 1),
            "cpu_avg": round(sum(self._cpu_history) / len(self._cpu_history), 1),
            "memory_peak_mb": round(max(self._mem_history), 1),
        }

    def reset(self) -> None:
        self._cpu_history.clear()
        self._mem_history.clear()
        self._last_wall = time.monotonic()
        self._last_cpu = time.process_time()
