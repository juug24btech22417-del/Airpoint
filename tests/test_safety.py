"""Safety layer: guard gating, release, physical override, watchdog, lifecycle."""

from __future__ import annotations

import time

from airpoint.core.lifecycle import Lifecycle
from airpoint.core.types import EngineState
from airpoint.safety.input_guard import InputGuard
from airpoint.safety.watchdog import Watchdog
from airpoint.system.windows_input import RecordingInput


def _guard(**kw):
    rec = RecordingInput()
    return InputGuard(rec), rec


def test_guard_is_disabled_by_default_and_suppresses_everything():
    guard, rec = _guard()
    assert not guard.enabled
    assert guard.move(10, 10) is False
    assert guard.mouse_down() is False
    assert guard.key_down(0x41) is False
    assert rec.events == []
    assert guard.stats.suppressed >= 3


def test_enable_allows_input_and_tracks_state():
    guard, rec = _guard()
    guard.enable()
    assert guard.move(100, 200)
    guard.mouse_down("left")
    guard.key_down(0x10)
    assert ("move", 100, 200) in rec.events
    assert guard.held_buttons == {"mouse:left"}
    assert guard.held_keys == {"key:16"}


def test_double_press_is_ignored():
    guard, rec = _guard()
    guard.enable()
    guard.mouse_down("left")
    guard.mouse_down("left")
    assert rec.count("down") == 1


def test_emergency_stop_releases_buttons_and_modifiers():
    guard, rec = _guard()
    guard.enable()
    guard.mouse_down("left")
    guard.key_down(0x11)  # ctrl
    guard.key_down(0x10)  # shift
    guard.emergency_stop()
    assert not guard.enabled
    assert guard.held_buttons == set()
    assert guard.held_keys == set()
    assert ("up", "left") in rec.events
    assert ("keyup", 0x11) in rec.events
    assert ("keyup", 0x10) in rec.events


def test_disable_releases_without_injecting_afterwards():
    guard, rec = _guard()
    guard.enable()
    guard.mouse_down("right")
    guard.disable()
    assert ("up", "right") in rec.events
    before = len(rec.events)
    guard.move(1, 2)
    assert len(rec.events) == before


def test_tap_sends_modifiers_and_key_in_order():
    guard, rec = _guard()
    guard.enable()
    assert guard.tap(0x56, (0x11, 0x10))  # ctrl+shift+v
    kinds = [e[0] for e in rec.events]
    assert kinds == ["keydown", "keydown", "keydown", "keyup", "keyup", "keyup"]
    assert rec.events[0] == ("keydown", 0x11)


def test_dry_run_tracks_state_but_never_touches_backend():
    rec = RecordingInput()
    guard = InputGuard(rec, dry_run=True)
    guard.enable()
    assert guard.move(50, 50)
    assert guard.mouse_down("left")
    assert guard.mouse_up("left")
    assert guard.key_down(0x41)
    assert guard.wheel(2)
    assert rec.events == []


def test_physical_override_detects_external_cursor_movement():
    rec = RecordingInput()
    guard = InputGuard(rec)
    guard.enable()
    guard.move(300, 300)
    guard.begin_physical_watch()
    assert not guard.physical_active()
    rec.pos = (900, 300)  # a real mouse moved the pointer
    assert guard.physical_active()
    assert guard.stats.physical_overrides == 1
    # while overridden, virtual input is suppressed
    assert guard.move(310, 300) is False


def test_watchdog_reports_stall_once():
    calls = []
    wd = Watchdog(on_stall=lambda: calls.append("stall"), timeout_ms=50, interval_ms=10)
    wd.set_active(True)
    time.sleep(0.08)
    assert wd.check_now() is True
    assert wd.check_now() is False
    wd.heartbeat()
    assert wd.check_now() is False


def test_watchdog_inactive_never_stalls():
    wd = Watchdog(on_stall=lambda: None, timeout_ms=1, interval_ms=10)
    time.sleep(0.02)
    assert wd.check_now() is False


def test_lifecycle_blocks_unsafe_transitions():
    lc = Lifecycle()
    assert lc.state is EngineState.INACTIVE
    assert lc.injection_allowed is False
    assert not lc.set(EngineState.PAUSED)  # cannot go inactive -> paused directly
    assert lc.set(EngineState.ACTIVE)
    assert lc.allow_injection(True)
    assert lc.injection_allowed
    assert lc.set(EngineState.FAULT)
    assert not lc.injection_allowed  # fault always revokes injection
    assert not lc.allow_injection(True)


def test_lifecycle_rejects_injection_outside_active():
    lc = Lifecycle()
    assert not lc.allow_injection(True)
    lc.set(EngineState.ACTIVE)
    lc.set(EngineState.PAUSED)
    assert not lc.allow_injection(True)
