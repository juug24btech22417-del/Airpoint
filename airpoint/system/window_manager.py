"""Windows window management helpers (ctypes, no elevation required)."""

from __future__ import annotations

import ctypes
import logging
import sys

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"

SW_MINIMIZE = 6
SW_MAXIMIZE = 3
SW_RESTORE = 9
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040


class WindowManager:
    """Minimal, dependency-free window control."""

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32 if IS_WINDOWS else None

    @property
    def available(self) -> bool:
        return self._user32 is not None

    def foreground_handle(self) -> int:
        if not self._user32:
            return 0
        return int(self._user32.GetForegroundWindow())

    def minimize(self, hwnd: int | None = None) -> bool:
        return self._show(hwnd, SW_MINIMIZE)

    def maximize(self, hwnd: int | None = None) -> bool:
        return self._show(hwnd, SW_MAXIMIZE)

    def restore(self, hwnd: int | None = None) -> bool:
        return self._show(hwnd, SW_RESTORE)

    def _show(self, hwnd: int | None, cmd: int) -> bool:
        if not self._user32:
            return False
        h = hwnd or self.foreground_handle()
        if not h:
            return False
        try:
            return bool(self._user32.ShowWindow(h, cmd))
        except Exception:  # pragma: no cover - defensive
            log.exception("ShowWindow failed")
            return False

    def move_by(self, dx: int, dy: int, hwnd: int | None = None) -> bool:
        """Offset the window by a pixel delta (used by the two-hand grab gesture)."""
        if not self._user32:
            return False
        h = hwnd or self.foreground_handle()
        if not h:
            return False
        try:
            rect = ctypes.wintypes.RECT()
            if not self._user32.GetWindowRect(h, ctypes.byref(rect)):
                return False
            return bool(
                self._user32.SetWindowPos(
                    h, 0, rect.left + int(dx), rect.top + int(dy), 0, 0,
                    SWP_NOSIZE | SWP_NOACTIVATE,
                )
            )
        except Exception:  # pragma: no cover
            log.exception("SetWindowPos failed")
            return False

    def set_topmost(self, hwnd: int, topmost: bool = True) -> bool:
        if not self._user32:
            return False
        try:
            return bool(
                self._user32.SetWindowPos(
                    hwnd, HWND_TOPMOST if topmost else HWND_NOTOPMOST,
                    0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
                )
            )
        except Exception:  # pragma: no cover
            return False

    def make_click_through(self, hwnd: int, enabled: bool = True) -> bool:
        """Toggle WS_EX_TRANSPARENT so the HUD ignores the mouse."""
        if not self._user32:
            return False
        GWL_EXSTYLE = -20
        WS_EX_LAYERED = 0x00080000
        WS_EX_TRANSPARENT = 0x00000020
        try:
            get_long = self._user32.GetWindowLongW
            set_long = self._user32.SetWindowLongW
            style = get_long(hwnd, GWL_EXSTYLE)
            style |= WS_EX_LAYERED
            if enabled:
                style |= WS_EX_TRANSPARENT
            else:
                style &= ~WS_EX_TRANSPARENT
            set_long(hwnd, GWL_EXSTYLE, style)
            return True
        except Exception:  # pragma: no cover
            return False


# ctypes.wintypes is imported lazily only where used, so non-Windows imports work.
if IS_WINDOWS:  # pragma: no cover
    import ctypes.wintypes  # noqa: F401
