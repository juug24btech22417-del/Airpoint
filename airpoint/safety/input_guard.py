"""Safety layer sitting between gesture recognition and OS input injection.

Nothing in this process may call the InputBackend for pointing/clicking without
passing through InputGuard. The guard owns:
  * an enable/disable gate (starts disabled - safe by default),
  * held mouse buttons and held modifier keys, always releasable,
  * dry-run mode for the in-app Test & Verify workspace,
  * physical-mouse detection so a real mouse instantly wins over virtual input.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from airpoint.system.windows_input import InputBackend, NullInput

log = logging.getLogger(__name__)

MODIFIER_VKS = (0x11, 0x10, 0x12, 0x5B)  # ctrl, shift, alt, win


@dataclass
class GuardStats:
    suppressed: int = 0
    injected_moves: int = 0
    injected_clicks: int = 0
    injected_keys: int = 0
    releases: int = 0
    physical_overrides: int = 0


class InputGuard:
    def __init__(self, backend: InputBackend | None = None, dry_run: bool = False) -> None:
        self.backend: InputBackend = backend or NullInput()
        self._enabled = False
        self.dry_run = dry_run
        self._lock = threading.RLock()
        self._buttons: set[str] = set()
        self._keys: set[str] = set()
        self.stats = GuardStats()
        self._last_injected_pos: tuple[int, int] | None = None
        self._physical_until = 0.0
        self.physical_override_ms = 600.0
        self._physical_arm_at = 0.0

    # -- gate ------------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return self._enabled

    def enable(self) -> None:
        with self._lock:
            self._enabled = True
            self._physical_until = 0.0

    def disable(self) -> None:
        """Disable and release everything. Safe to call from any thread."""
        with self._lock:
            self._enabled = False
            self.release_all_locked()

    # -- physical override ----------------------------------------------
    def begin_physical_watch(self) -> None:
        """Call when virtual input becomes active so a real mouse can preempt."""
        with self._lock:
            self._physical_arm_at = time.monotonic()
            try:
                self._last_injected_pos = self.backend.get_cursor_pos()
            except Exception:  # pragma: no cover
                self._last_injected_pos = None

    def note_injected_position(self, x: float, y: float) -> None:
        self._last_injected_pos = (round(x), round(y))

    def physical_active(self) -> bool:
        """True when the pointer moved without us moving it."""
        if self.dry_run:
            return False
        if time.monotonic() < self._physical_until:
            return True
        if self._last_injected_pos is None:
            return False
        try:
            cur = self.backend.get_cursor_pos()
        except Exception:  # pragma: no cover
            return False
        expected = self._last_injected_pos
        drift = abs(cur[0] - expected[0]) + abs(cur[1] - expected[1])
        if drift > 4:
            self._physical_until = time.monotonic() + self.physical_override_ms / 1000.0
            self.stats.physical_overrides += 1
            log.info("physical mouse override detected (drift=%spx)", drift)
            return True
        return False

    # -- input ------------------------------------------------------------
    def move(self, x: float, y: float) -> bool:
        with self._lock:
            if not self._can_inject():
                self.stats.suppressed += 1
                return False
            if self.dry_run:
                self.stats.injected_moves += 1
                return True
            try:
                self.backend.move(x, y)
            except Exception:  # pragma: no cover - defensive
                log.exception("cursor move failed")
                return False
            self.stats.injected_moves += 1
            self._last_injected_pos = (round(x), round(y))
            return True

    def mouse_down(self, button: str = "left") -> bool:
        return self._press(f"mouse:{button}", lambda: self.backend.mouse_down(button), "button", button)

    def mouse_up(self, button: str = "left") -> bool:
        return self._release(f"mouse:{button}", lambda: self.backend.mouse_up(button), "button", button)

    def wheel(self, dy: int, dx: int = 0) -> bool:
        with self._lock:
            if not self._can_inject() or (dy == 0 and dx == 0):
                self.stats.suppressed += bool(dy or dx)
                return False
            if self.dry_run:
                return True
            try:
                self.backend.wheel(dy, dx)
            except Exception:  # pragma: no cover
                log.exception("wheel failed")
                return False
            return True

    def key_down(self, vk: int) -> bool:
        return self._press(f"key:{vk}", lambda: self.backend.key_down(vk), "key", vk)

    def key_up(self, vk: int) -> bool:
        return self._release(f"key:{vk}", lambda: self.backend.key_up(vk), "key", vk)

    def tap(self, vk: int, modifiers: tuple[int, ...] = ()) -> bool:
        """Press modifiers + key, release in reverse. Fully atomic under the lock."""
        with self._lock:
            if not self._can_inject():
                self.stats.suppressed += 1
                return False
            if self.dry_run:
                self.stats.injected_keys += 1
                return True
            pressed: list[int] = []
            try:
                for m in modifiers:
                    self.backend.key_down(m)
                    pressed.append(m)
                self.backend.key_down(vk)
                self.backend.key_up(vk)
            except Exception:  # pragma: no cover
                log.exception("key tap failed")
            finally:
                for m in reversed(pressed):
                    try:
                        self.backend.key_up(m)
                    except Exception:  # pragma: no cover
                        pass
            self.stats.injected_keys += 1
            return True

    def _press(self, token: str, fn, kind: str, ident) -> bool:
        with self._lock:
            if not self._can_inject():
                self.stats.suppressed += 1
                return False
            if token in (self._buttons if kind == "button" else self._keys):
                return True  # already held: never double-press
            if self.dry_run:
                (self._buttons if kind == "button" else self._keys).add(token)
                if kind == "button":
                    self.stats.injected_clicks += 1
                else:
                    self.stats.injected_keys += 1
                return True
            try:
                fn()
            except Exception:  # pragma: no cover
                log.exception("input press failed for %s", token)
                return False
            (self._buttons if kind == "button" else self._keys).add(token)
            if kind == "button":
                self.stats.injected_clicks += 1
            else:
                self.stats.injected_keys += 1
            return True

    def _release(self, token: str, fn, kind: str, ident) -> bool:
        with self._lock:
            container = self._buttons if kind == "button" else self._keys
            if token not in container:
                return True
            container.discard(token)
            if self.dry_run:
                return True
            try:
                fn()
            except Exception:  # pragma: no cover
                log.exception("input release failed for %s", token)
            return True

    # -- safety ------------------------------------------------------------
    def release_all_locked(self) -> None:
        """Release every held button and key. Must be called with the lock held."""
        released = 0
        for button in list(self._buttons):
            try:
                if not self.dry_run:
                    self.backend.mouse_up(button.split(":", 1)[1])
                released += 1
            except Exception:  # pragma: no cover
                log.exception("failed to release %s", button)
        for key in list(self._keys):
            try:
                if not self.dry_run:
                    self.backend.key_up(int(key.split(":", 1)[1]))
                released += 1
            except Exception:  # pragma: no cover
                log.exception("failed to release %s", key)
        self._buttons.clear()
        self._keys.clear()
        if released:
            self.stats.releases += 1
            log.info("released %s held input(s)", released)

    def release_all(self) -> None:
        with self._lock:
            self.release_all_locked()

    def emergency_stop(self) -> None:
        """Idempotent panic path: disable, release, forget pointer ownership."""
        with self._lock:
            self._enabled = False
            self.release_all_locked()
            self._last_injected_pos = None

    @property
    def held_buttons(self) -> set[str]:
        return set(self._buttons)

    @property
    def held_keys(self) -> set[str]:
        return set(self._keys)

    def _can_inject(self) -> bool:
        return self._enabled and time.monotonic() >= self._physical_until

    def __enter__(self) -> "InputGuard":
        with self._lock:
            self.release_all_locked()
        return self

    def __exit__(self, *exc) -> None:
        self.emergency_stop()
