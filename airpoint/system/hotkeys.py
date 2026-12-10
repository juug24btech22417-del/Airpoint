"""Global hotkey registration (RegisterHotKey + message loop thread).

Ctrl+Alt+Esc is the proposed emergency stop. Registration can fail if another
application owns the combination; failure is reported to the caller (never
swallowed) so the UI can offer an alternative instead of pretending it works.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from dataclasses import dataclass
from typing import Callable

log = logging.getLogger(__name__)
IS_WINDOWS = sys.platform == "win32"

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
PM_REMOVE = 0x0001

_MOD_MAP = {
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "alt": MOD_ALT,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
}


@dataclass(frozen=True)
class HotkeyBinding:
    hotkey_id: int
    spec: str
    modifiers: int
    vk: int


def parse_hotkey(spec: str) -> tuple[int, int]:
    """'ctrl+alt+esc' -> (MOD_CONTROL|MOD_ALT, VK_ESCAPE)."""
    from airpoint.system.windows_input import resolve_vk

    tokens = [t.strip().lower() for t in spec.split("+") if t.strip()]
    if len(tokens) < 2:
        raise ValueError("hotkey needs a modifier and a key")
    mods = 0
    key: int | None = None
    for token in tokens:
        if token in _MOD_MAP:
            mods |= _MOD_MAP[token]
        else:
            vk = resolve_vk(token)
            if vk is None:
                raise ValueError(f"unknown key {token!r}")
            key = vk
    if key is None or mods == 0:
        raise ValueError("hotkey needs a modifier and a key")
    return mods, key


class GlobalHotkeys(threading.Thread):
    def __init__(self) -> None:
        super().__init__(name="airpoint-hotkeys", daemon=True)
        self._bindings: list[HotkeyBinding] = []
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._ready = threading.Event()
        self._stop = threading.Event()
        self._thread_id = 0
        self.registered: list[str] = []
        self.failures: dict[str, str] = {}
        self._next_id = 1
        self._lock = threading.Lock()

    # -- API -------------------------------------------------------------
    def add(self, spec: str, callback: Callable[[], None]) -> bool:
        """Queue a hotkey. Returns False if the spec cannot be parsed."""
        try:
            mods, vk = parse_hotkey(spec)
        except ValueError as exc:
            self.failures[spec] = str(exc)
            log.error("invalid hotkey %r: %s", spec, exc)
            return False
        with self._lock:
            hid = self._next_id
            self._next_id += 1
            self._bindings.append(HotkeyBinding(hid, spec, mods, vk))
            self._callbacks[hid] = callback
        return True

    def start_and_wait(self, timeout: float = 2.0) -> bool:
        if not IS_WINDOWS:
            return False
        self.start()
        return self._ready.wait(timeout)

    def run(self) -> None:  # pragma: no cover - OS message loop
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        self._thread_id = int(kernel32.GetCurrentThreadId())

        # Force creation of this thread's message queue before registering.
        msg = ctypes.wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE)

        with self._lock:
            bindings = list(self._bindings)
        for b in bindings:
            if user32.RegisterHotKey(None, b.hotkey_id, b.modifiers | MOD_NOREPEAT, b.vk):
                self.registered.append(b.spec)
                log.info("registered global hotkey %s", b.spec)
            else:
                err = ctypes.get_last_error()
                self.failures[b.spec] = f"RegisterHotKey failed (error {err})"
                log.warning("could not register %s: %s", b.spec, self.failures[b.spec])
        self._ready.set()

        while not self._stop.is_set():
            got = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if got == 0 or got == -1:
                break
            if msg.message == WM_HOTKEY:
                cb = self._callbacks.get(int(msg.wParam))
                if cb:
                    try:
                        cb()
                    except Exception:  # noqa: BLE001
                        log.exception("hotkey callback failed")
        for b in bindings:
            try:
                user32.UnregisterHotKey(None, b.hotkey_id)
            except Exception:  # pragma: no cover
                pass

    def stop(self) -> None:
        self._stop.set()
        if IS_WINDOWS and self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._ready.clear()


class EmergencyStop:
    """Emergency stop wiring: hotkey + programmatic trigger + poll fallback."""

    def __init__(self, on_stop: Callable[[], None], spec: str = "ctrl+alt+esc") -> None:
        self._on_stop = on_stop
        self.spec = spec
        self.hotkeys = GlobalHotkeys()
        self.hotkey_ok = False
        self._fired = False

    def install(self) -> bool:
        if not self.hotkeys.add(self.spec, self.trigger):
            return False
        self.hotkey_ok = self.hotkeys.start_and_wait()
        return self.hotkey_ok

    @property
    def failure_reason(self) -> str:
        return self.hotkeys.failures.get(self.spec, "")

    def trigger(self) -> None:
        self._fired = True
        try:
            self._on_stop()
        except Exception:  # noqa: BLE001
            log.exception("emergency stop handler failed")

    @property
    def fired(self) -> bool:
        return self._fired

    def clear(self) -> None:
        self._fired = False

    def uninstall(self) -> None:
        try:
            self.hotkeys.stop()
        except Exception:  # pragma: no cover
            pass


if IS_WINDOWS:  # pragma: no cover
    import ctypes.wintypes  # noqa: F401
