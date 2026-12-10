"""Monitor enumeration using Win32, with a safe single-screen fallback."""

from __future__ import annotations

import ctypes
import logging
import sys
from typing import Callable

from airpoint.cursor.screen_mapping import Monitor

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"


def _enable_dpi_awareness() -> str:
    """Opt into per-monitor DPI awareness so coordinates are physical pixels.

    Without this, a scaled secondary monitor reports logical coordinates and
    cursor targets drift by the scale factor.
    """
    if not IS_WINDOWS:
        return "none"
    try:
        # PER_MONITOR_AWARE_V2
        if ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return "per-monitor-v2"
    except Exception:
        pass
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PROCESS_PER_MONITOR_DPI_AWARE
        return "per-monitor"
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
        return "system"
    except Exception:
        return "unaware"


def enumerate_monitors() -> list[Monitor]:
    """Enumerate physical displays; never raises."""
    if not IS_WINDOWS:
        return [Monitor(0, "Primary", 0, 0, 1920, 1080, True)]
    try:
        return _enumerate_win32()
    except Exception:  # pragma: no cover - defensive
        log.exception("monitor enumeration failed; using fallback")
        return [Monitor(0, "Primary", 0, 0, 1920, 1080, True)]


if IS_WINDOWS:

    class RECT(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class MONITORINFOEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", ctypes.c_ulong),
            ("rcMonitor", RECT),
            ("rcWork", RECT),
            ("dwFlags", ctypes.c_ulong),
            ("szDevice", ctypes.c_wchar * 32),
        ]

    MONITORENUMPROC = ctypes.WINFUNCTYPE(
        ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.POINTER(RECT), ctypes.c_double
    )

    def _enumerate_win32() -> list[Monitor]:
        user32 = ctypes.windll.user32
        found: list[Monitor] = []

        def _cb(hmonitor, hdc, rect, data):  # noqa: ANN001
            info = MONITORINFOEXW()
            info.cbSize = ctypes.sizeof(MONITORINFOEXW)
            if user32.GetMonitorInfoW(hmonitor, ctypes.byref(info)):
                r = info.rcMonitor
                found.append(
                    Monitor(
                        index=len(found),
                        name=str(info.szDevice) or f"Display {len(found) + 1}",
                        x=r.left, y=r.top,
                        width=max(1, r.right - r.left),
                        height=max(1, r.bottom - r.top),
                        primary=bool(info.dwFlags & 1),
                        scale=_monitor_scale(hmonitor),
                    )
                )
            return 1

        user32.EnumDisplayMonitors(None, None, MONITORENUMPROC(_cb), 0)
        if not found:
            # EnumDisplayMonitors can fail in session-0 / remote contexts.
            w = user32.GetSystemMetrics(0) or 1920
            h = user32.GetSystemMetrics(1) or 1080
            found = [Monitor(0, "Primary", 0, 0, w, h, True)]
        # Stable ordering: primary first, then left-to-right, top-to-bottom.
        found.sort(key=lambda m: (not m.primary, m.x, m.y))
        return [Monitor(i, m.name, m.x, m.y, m.width, m.height, m.primary, m.scale)
                for i, m in enumerate(found)]

    def _monitor_scale(hmonitor) -> float:  # noqa: ANN001
        try:
            dx, dy = ctypes.c_uint(0), ctypes.c_uint(0)
            ctypes.windll.shcore.GetDpiForMonitor(hmonitor, 0, ctypes.byref(dx), ctypes.byref(dy))
            return round(dx.value / 96.0, 2) if dx.value else 1.0
        except Exception:
            return 1.0

else:  # pragma: no cover
    def _enumerate_win32() -> list[Monitor]:
        return [Monitor(0, "Primary", 0, 0, 1920, 1080, True)]


class MonitorWatcher:
    """Polls display configuration and notifies on change."""

    def __init__(self, callback: Callable[[list[Monitor]], None] | None = None,
                 provider: Callable[[], list[Monitor]] = enumerate_monitors) -> None:
        self._provider = provider
        self._callback = callback
        self._current = provider()
        self._enabled = True

    @property
    def monitors(self) -> list[Monitor]:
        return list(self._current)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled

    def poll(self) -> list[Monitor]:
        latest = self._provider()
        changed = [(m.index, m.x, m.y, m.width, m.height) for m in latest] != [
            (m.index, m.x, m.y, m.width, m.height) for m in self._current
        ]
        if changed:
            self._current = latest
            log.info("display configuration changed: %s", [m.name for m in latest])
            if self._callback and self._enabled:
                self._callback(latest)
        return list(self._current)
