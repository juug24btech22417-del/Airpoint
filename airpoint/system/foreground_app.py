"""Foreground application detection for per-application gesture profiles."""

from __future__ import annotations

import ctypes
import logging
import sys
from dataclasses import dataclass

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"


@dataclass(frozen=True, slots=True)
class ForegroundApp:
    exe: str = ""
    title: str = ""
    pid: int = 0

    @property
    def name(self) -> str:
        return self.exe.lower().replace(".exe", "")


class ForegroundDetector:
    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled and IS_WINDOWS
        self._last = ForegroundApp()
        self._cached_at = 0.0
        self._cache_s = 0.35  # polling the OS every frame is wasteful

    def peek(self, now: float) -> ForegroundApp:
        import time

        if not self.enabled:
            return ForegroundApp(exe="desktop", title="Desktop")
        if now - self._cached_at < self._cache_s * 1000.0:
            return self._last
        self._cached_at = now
        self._last = self._query()
        return self._last

    def _query(self) -> ForegroundApp:
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return ForegroundApp(exe="desktop", title="Desktop")
        length = user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value

        pid = ctypes.c_ulong(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))

        exe = ""
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
        if handle:
            try:
                size = ctypes.c_ulong(1024)
                path_buf = ctypes.create_unicode_buffer(1024)
                if kernel32.QueryFullProcessImageNameW(handle, 0, path_buf, ctypes.byref(size)):
                    exe = path_buf.value.rsplit("\\", 1)[-1]
            finally:
                kernel32.CloseHandle(handle)
        return ForegroundApp(exe=exe or "unknown", title=title, pid=int(pid.value))


# Windows shell processes that behave like the desktop for profile purposes.
DESKTOP_PROCESSES = {"explorer.exe", "progman.exe", "searchhost.exe"}

PROFILE_MATCHERS = {
    "desktop": {"explorer.exe", "progman.exe"},
    "chrome": {"chrome.exe"},
    "edge": {"msedge.exe"},
    "vscode": {"code.exe"},
    "powerpoint": {"powerpnt.exe"},
    "pdf": {"acrord32.exe", "sumatrapdf.exe", "foxitreader.exe", "pdfxcview.exe"},
    "media": {"vlc.exe", "wmplayer.exe", "mpc-hc64.exe", "potplayermini64.exe"},
    "spotify": {"spotify.exe"},
    "image": {"photos.exe", "photoshop.exe", "gimp-2.10.exe", "irfanview.exe"},
}


def resolve_profile(app: ForegroundApp) -> str:
    exe = app.exe.lower()
    for profile, exes in PROFILE_MATCHERS.items():
        if exe in exes:
            return profile
    if app.title and exe in DESKTOP_PROCESSES:
        return "desktop"
    return "default"
