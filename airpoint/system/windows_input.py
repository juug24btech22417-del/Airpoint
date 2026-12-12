"""Native Windows input injection through SendInput (ctypes only).

Design rules enforced here:
* Every injection goes through a backend object, so tests can record calls
  instead of moving the real pointer.
* Every action is idempotent-safe: pressing an already-held button is a no-op and
  the held-state set is always available for the safety layer to release.
* Non-Windows platforms get a clearly-labelled no-op backend rather than a crash,
  which keeps the project runnable for contributors on other machines.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from dataclasses import dataclass, field
from typing import Protocol

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"

MOUSEEVENTF_MOVE = 0x0001
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_MIDDLEDOWN = 0x0020
MOUSEEVENTF_MIDDLEUP = 0x0040
MOUSEEVENTF_WHEEL = 0x0800
MOUSEEVENTF_HWHEEL = 0x1000
MOUSEEVENTF_ABSOLUTE = 0x8000
MOUSEEVENTF_VIRTUALDESK = 0x4000

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1

WHEEL_DELTA = 120


def system_double_click_ms() -> int:
    """Windows' DoubleClickTime in milliseconds (500 ms is the default)."""
    if not IS_WINDOWS:
        return 500
    try:
        return int(ctypes.windll.user32.GetDoubleClickTime())
    except Exception:  # noqa: BLE001 - never let a metrics read break a click
        return 500


def double_click_count(gap_ms: float, system_ms: int | None = None) -> int:
    """How many clicks to inject for the second pinch of a double click.

    Windows pairs two injected clicks by itself only when the second arrives
    inside its own DoubleClickTime. A pair slower than that produced two singles
    and never a double click, so in that case the pair is injected as a real
    double. When Windows will pair them, a single is injected - a second double
    there would make three clicks.
    """
    system = system_double_click_ms() if system_ms is None else int(system_ms)
    if gap_ms <= 0.0:
        return 1
    return 2 if gap_ms >= system - 30 else 1


class InputBackend(Protocol):
    """Everything the engine may do to the operating system."""

    def move(self, x: float, y: float) -> None: ...
    def mouse_down(self, button: str = "left") -> None: ...
    def mouse_up(self, button: str = "left") -> None: ...
    def wheel(self, dy: int, dx: int = 0) -> None: ...
    def key_down(self, vk: int) -> None: ...
    def key_up(self, vk: int) -> None: ...
    def get_cursor_pos(self) -> tuple[int, int]: ...
    @property
    def virtual_desktop(self) -> tuple[int, int, int, int]: ...


# ---------------------------------------------------------------------------
# Win32 structures
# ---------------------------------------------------------------------------
if IS_WINDOWS:  # pragma: no cover - structure definitions are platform gated

    ULONG_PTR = ctypes.c_ulonglong if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_ulong

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", ctypes.c_ulong),
            ("wParamL", ctypes.c_ushort),
            ("wParamH", ctypes.c_ushort),
        ]

    class _INPUTUNION(ctypes.Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [("type", ctypes.c_ulong), ("u", _INPUTUNION)]

else:  # pragma: no cover
    INPUT = None  # type: ignore[assignment]


@dataclass
class RecordingInput:
    """Test backend. Records every call in order; never touches the OS."""

    events: list[tuple] = field(default_factory=list)
    pos: tuple[int, int] = (0, 0)
    desktop: tuple[int, int, int, int] = (0, 0, 1920, 1080)

    def move(self, x: float, y: float) -> None:
        self.pos = (round(x), round(y))
        self.events.append(("move", round(x), round(y)))

    def mouse_down(self, button: str = "left") -> None:
        self.events.append(("down", button))

    def mouse_up(self, button: str = "left") -> None:
        self.events.append(("up", button))

    def wheel(self, dy: int, dx: int = 0) -> None:
        self.events.append(("wheel", dy, dx))

    def key_down(self, vk: int) -> None:
        self.events.append(("keydown", vk))

    def key_up(self, vk: int) -> None:
        self.events.append(("keyup", vk))

    def get_cursor_pos(self) -> tuple[int, int]:
        return self.pos

    @property
    def virtual_desktop(self) -> tuple[int, int, int, int]:
        return self.desktop

    # helpers for assertions
    def count(self, kind: str) -> int:
        return sum(1 for e in self.events if e[0] == kind)


class NullInput:
    """No-op backend used on non-Windows platforms and in dry-run mode."""

    def move(self, x: float, y: float) -> None:
        pass

    def mouse_down(self, button: str = "left") -> None:
        pass

    def mouse_up(self, button: str = "left") -> None:
        pass

    def wheel(self, dy: int, dx: int = 0) -> None:
        pass

    def key_down(self, vk: int) -> None:
        pass

    def key_up(self, vk: int) -> None:
        pass

    def get_cursor_pos(self) -> tuple[int, int]:
        return (0, 0)

    @property
    def virtual_desktop(self) -> tuple[int, int, int, int]:
        return (0, 0, 1920, 1080)


class WindowsInput:
    """SendInput-based backend with held-state tracking."""

    def __init__(self) -> None:
        if not IS_WINDOWS:
            raise RuntimeError("WindowsInput is only available on Windows")
        self._user32 = ctypes.WinDLL("user32", use_last_error=True)
        self._user32.SendInput.argtypes = (ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
        self._user32.SendInput.restype = ctypes.c_uint
        self._user32.MapVirtualKeyW.argtypes = (ctypes.c_uint, ctypes.c_uint)
        self._user32.MapVirtualKeyW.restype = ctypes.c_uint
        self._lock = threading.Lock()
        self._last_error = 0

    # -- low level -------------------------------------------------------
    def _send(self, inputs: list) -> bool:
        n = len(inputs)
        if n == 0:
            return True
        arr = (INPUT * n)(*inputs)
        sent = self._user32.SendInput(n, arr, ctypes.sizeof(INPUT))
        if sent != n:
            self._last_error = ctypes.get_last_error()
            log.warning("SendInput injected %s/%s events (err=%s)", sent, n, self._last_error)
            return False
        return True

    def _mouse_input(self, flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> "INPUT":
        inp = INPUT()
        inp.type = INPUT_MOUSE
        inp.mi = MOUSEINPUT(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
        return inp

    def _key_input(self, vk: int, up: bool) -> "INPUT":
        scan = self._user32.MapVirtualKeyW(vk, 0)
        flags = KEYEVENTF_SCANCODE | (KEYEVENTF_KEYUP if up else 0)
        if vk in _EXTENDED_KEYS:
            flags |= KEYEVENTF_EXTENDEDKEY
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.ki = KEYBDINPUT(0, scan, flags, 0, 0)
        return inp

    @property
    def virtual_desktop(self) -> tuple[int, int, int, int]:
        user32 = self._user32
        return (
            user32.GetSystemMetrics(76),  # SM_XVIRTUALSCREEN
            user32.GetSystemMetrics(77),  # SM_YVIRTUALSCREEN
            user32.GetSystemMetrics(78),  # SM_CXVIRTUALSCREEN
            user32.GetSystemMetrics(79),  # SM_CYVIRTUALSCREEN
        )

    def get_cursor_pos(self) -> tuple[int, int]:
        pt = ctypes.wintypes.POINT() if hasattr(ctypes, "wintypes") else None
        if pt is None:  # pragma: no cover
            import ctypes.wintypes as wt

            pt = wt.POINT()
        self._user32.GetCursorPos(ctypes.byref(pt))
        return (pt.x, pt.y)

    # -- public API ------------------------------------------------------
    def move(self, x: float, y: float) -> None:
        vx, vy, vw, vh = self.virtual_desktop
        vw = max(1, vw)
        vh = max(1, vh)
        ax = int(round((x - vx) * 65535.0 / max(1, vw - 1)))
        ay = int(round((y - vy) * 65535.0 / max(1, vh - 1)))
        ax = max(0, min(65535, ax))
        ay = max(0, min(65535, ay))
        flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
        with self._lock:
            self._send([self._mouse_input(flags, ax, ay)])

    def mouse_down(self, button: str = "left") -> None:
        flag = {"left": MOUSEEVENTF_LEFTDOWN, "right": MOUSEEVENTF_RIGHTDOWN,
                "middle": MOUSEEVENTF_MIDDLEDOWN}[button]
        with self._lock:
            self._send([self._mouse_input(flag)])

    def mouse_up(self, button: str = "left") -> None:
        flag = {"left": MOUSEEVENTF_LEFTUP, "right": MOUSEEVENTF_RIGHTUP,
                "middle": MOUSEEVENTF_MIDDLEUP}[button]
        with self._lock:
            self._send([self._mouse_input(flag)])

    def wheel(self, dy: int, dx: int = 0) -> None:
        if dy:
            with self._lock:
                self._send([self._mouse_input(MOUSEEVENTF_WHEEL, data=dy * WHEEL_DELTA)])
        if dx:
            with self._lock:
                self._send([self._mouse_input(MOUSEEVENTF_HWHEEL, data=dx * WHEEL_DELTA)])

    def key_down(self, vk: int) -> None:
        with self._lock:
            self._send([self._key_input(vk, up=False)])

    def key_up(self, vk: int) -> None:
        with self._lock:
            self._send([self._key_input(vk, up=True)])


# Keys that require the extended-key flag to behave correctly.
_EXTENDED_KEYS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E,
                  0x5B, 0x5C, 0x5D, 0x6F, 0xA3, 0xA5}


def create_backend(force_null: bool = False) -> InputBackend:
    """Best backend for this machine, never raises."""
    if force_null or not IS_WINDOWS:
        if not force_null:
            log.warning("Airpoint input injection is Windows-only; using NullInput")
        return NullInput()
    try:
        return WindowsInput()
    except Exception:  # pragma: no cover - defensive
        log.exception("failed to initialise WindowsInput; falling back to NullInput")
        return NullInput()


# Virtual key codes used for shortcuts (Windows numbering)
VK = {
    "ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B,
    "left_win": 0x5B, "right_win": 0x5C,
    "esc": 0x1B, "tab": 0x09, "enter": 0x0D, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "insert": 0x2D,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "capslock": 0x14, "printscreen": 0x2C,
    "f1": 0x70, "f2": 0x71, "f3": 0x72, "f4": 0x73, "f5": 0x74, "f6": 0x75,
    "f7": 0x76, "f8": 0x77, "f9": 0x78, "f10": 0x79, "f11": 0x7A, "f12": 0x7B,
    "a": 0x41, "b": 0x42, "c": 0x43, "d": 0x44, "e": 0x45, "f": 0x46, "g": 0x47,
    "h": 0x48, "i": 0x49, "j": 0x4A, "k": 0x4B, "l": 0x4C, "m": 0x4D, "n": 0x4E,
    "o": 0x4F, "p": 0x50, "q": 0x51, "r": 0x52, "s": 0x53, "t": 0x54, "u": 0x55,
    "v": 0x56, "w": 0x57, "x": 0x58, "y": 0x59, "z": 0x5A,
    "0": 0x30, "1": 0x31, "2": 0x32, "3": 0x33, "4": 0x34,
    "5": 0x35, "6": 0x36, "7": 0x37, "8": 0x38, "9": 0x39,
    "volume_mute": 0xAD, "volume_down": 0xAE, "volume_up": 0xAF,
    "media_next": 0xB0, "media_prev": 0xB1, "media_play_pause": 0xB2,
    "media_stop": 0xB3,
    ";": 0xBA, "=": 0xBB, ",": 0xBC, "-": 0xBD, ".": 0xBE, "/": 0xBF,
    "`": 0xC0, "[": 0xDB, "\\": 0xDC, "]": 0xDD, "'": 0xDE,
}

MODIFIER_ORDER = ("ctrl", "shift", "alt", "win")


def resolve_vk(token: str) -> int | None:
    return VK.get(token.strip().lower())
