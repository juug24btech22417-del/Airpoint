"""Action execution: turns gesture bindings into guarded OS input."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from airpoint.gestures.defs import ActionSpec
from airpoint.safety.input_guard import InputGuard
from airpoint.system.windows_input import MODIFIER_ORDER, VK, resolve_vk

log = logging.getLogger(__name__)

MODIFIER_TOKENS = set(MODIFIER_ORDER)


@dataclass
class ConfirmationGate:
    """Two-step confirmation for destructive actions (e.g. Alt+F4).

    First activation arms the action for `window_ms`; a second activation inside
    that window executes it. Everything else expires silently.
    """

    window_ms: float = 3000.0
    _pending: str | None = None
    _armed_at: float = 0.0

    def request(self, action_id: str, t_ms: float) -> bool:
        if self._pending == action_id and (t_ms - self._armed_at) <= self.window_ms:
            self._pending = None
            return True
        self._pending = action_id
        self._armed_at = t_ms
        return False

    def cancel(self) -> None:
        self._pending = None

    @property
    def pending(self) -> str | None:
        return self._pending


@dataclass
class ActionExecutor:
    guard: InputGuard
    window_manager: object | None = None
    on_command: Callable[[str, dict], None] | None = None
    confirm_enabled: bool = True
    confirm_window_ms: float = 3000.0
    gate: ConfirmationGate = field(default_factory=ConfirmationGate)
    executed: list[tuple[str, bool]] = field(default_factory=list)

    # ------------------------------------------------------------------
    def execute(self, action: ActionSpec, gesture: str = "", detail: dict | None = None,
                t_ms: float | None = None) -> bool:
        detail = detail or {}
        now = time.monotonic() * 1000.0 if t_ms is None else t_ms

        if action.requires_confirm and self.confirm_enabled:
            if not self.gate.request(gesture or action.command, now):
                log.info("action %r armed; activate again to confirm", gesture)
                self.executed.append((gesture, False))
                return False

        ok = self._dispatch(action, gesture, detail)
        self.executed.append((gesture or action.kind, ok))
        return ok

    def _dispatch(self, action: ActionSpec, gesture: str, detail: dict) -> bool:
        kind = action.kind
        if kind == "none":
            return True
        if kind == "mouse":
            return self._mouse(action)
        if kind == "key":
            return self._keys(action.keys, action.repeat)
        if kind == "scroll":
            return self.guard.wheel(int(detail.get("dy", 0)), int(detail.get("dx", 0)))
        if kind == "window":
            return self._window(action.command, detail)
        if kind == "command":
            return self._command(action.command, detail)
        log.warning("unknown action kind %r", kind)
        return False

    # ------------------------------------------------------------------
    def _mouse(self, action: ActionSpec) -> bool:
        if action.repeat > 1:
            ok = True
            for _ in range(action.repeat):
                ok &= self.guard.mouse_down(action.button)
                ok &= self.guard.mouse_up(action.button)
            return ok
        return self.guard.mouse_down(action.button) and self.guard.mouse_up(action.button)

    def click(self, button: str = "left", count: int = 1) -> bool:
        ok = True
        for _ in range(max(1, count)):
            ok &= self.guard.mouse_down(button)
            ok &= self.guard.mouse_up(button)
        return ok

    def _keys(self, keys: tuple[str, ...] | list[str], repeat: int = 1) -> bool:
        if not keys:
            return False
        mods: list[int] = []
        main: int | None = None
        for token in keys:
            vk = resolve_vk(token)
            if vk is None:
                log.warning("unknown key token %r", token)
                return False
            if token.lower() in MODIFIER_TOKENS:
                mods.append(vk)
            else:
                main = vk
        if main is None:
            # Modifier-only binding is meaningless; refuse rather than hold a key.
            return False
        ok = True
        for _ in range(max(1, repeat)):
            ok &= self.guard.tap(main, tuple(mods))
        return ok

    def _window(self, command: str, detail: dict) -> bool:
        wm = self.window_manager
        if wm is None:
            return False
        if command == "minimize":
            return bool(wm.minimize())
        if command == "maximize":
            return bool(wm.maximize())
        if command == "restore":
            return bool(wm.restore())
        if command == "move_active":
            dx = detail.get("dx", 0.0)
            dy = detail.get("dy", 0.0)
            return bool(wm.move_by(dx, dy))
        if command == "set_topmost":
            hwnd = detail.get("hwnd")
            return bool(wm.set_topmost(hwnd, True)) if hwnd else False
        log.warning("unknown window command %r", command)
        return False

    def _command(self, command: str, detail: dict) -> bool:
        if command in ("volume_up", "volume_down", "mute"):
            vk = {"volume_up": VK["volume_up"], "volume_down": VK["volume_down"], "mute": VK["volume_mute"]}[command]
            return self.guard.tap(vk)
        if command == "volume_step":
            steps = int(detail.get("steps", 0))
            if steps == 0:
                return True
            vk = VK["volume_up"] if steps > 0 else VK["volume_down"]
            ok = True
            for _ in range(min(abs(steps), 10)):
                ok &= self.guard.tap(vk)
            return ok
        if self.on_command:
            self.on_command(command, detail)
            return True
        log.info("command %r has no handler", command)
        return False


def parse_hotkey(spec: str) -> tuple[int, ...]:
    """Parse 'ctrl+alt+esc' into virtual key codes. Raises ValueError if invalid."""
    tokens = [t.strip().lower() for t in spec.split("+") if t.strip()]
    if not tokens:
        raise ValueError("empty hotkey")
    codes: list[int] = []
    for token in tokens:
        vk = resolve_vk(token)
        if vk is None:
            raise ValueError(f"unknown key {token!r} in hotkey {spec!r}")
        codes.append(vk)
    if not any(t in MODIFIER_TOKENS for t in tokens):
        raise ValueError("hotkey must include at least one modifier")
    if all(t in MODIFIER_TOKENS for t in tokens):
        raise ValueError("hotkey must include a non-modifier key")
    return tuple(codes)
