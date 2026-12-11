"""End-to-end engine tests: camera thread -> inference thread -> input injection.

The camera and model are replaced with deterministic stand-ins (a synthetic frame
source and a scripted landmark backend), so this exercises the *real* threading,
arbitration, gesture and safety code paths without a physical webcam. Input
injection is recorded, never sent to the OS.
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import numpy as np
import pytest

from airpoint.config import AppSettings
from airpoint.core.event_bus import EventBus, Topics
from airpoint.core.types import TrackingResult
from airpoint.engine import AirpointEngine, EngineDeps
from airpoint.system.windows_input import RecordingInput
from tests.synthetic import make_face, make_hand, make_result


def _blank_frames(count: int):
    tf = SimpleNamespace(frame=np.zeros((48, 64, 3), dtype=np.uint8))
    return tf


class ScriptedBackend:
    """Returns a moving pointing hand every frame (no MediaPipe, no camera)."""

    available = True
    error = None

    def __init__(self, mode: str = "point", vanish_after: int | None = None) -> None:
        self.mode = mode
        self.frames = 0
        self.vanish_after = vanish_after

    def load(self) -> bool:
        return True

    def process(self, rgb, timestamp_ms: int) -> TrackingResult:
        self.frames += 1
        if self.vanish_after is not None and self.frames > self.vanish_after:
            return make_result([], None, int(timestamp_ms))
        phase = (self.frames % 60) / 60.0
        x = 0.35 + 0.3 * phase
        if self.mode == "point":
            hand = make_hand("Right", (x, 0.5), extended=("index",), thumb_extended=False)
        elif self.mode == "pinch":
            hand = make_hand("Right", (x, 0.5), extended=("index",), pinch_index=0.10)
        else:
            hand = make_hand("Right", (x, 0.5))
        return make_result([hand], None, int(timestamp_ms))

    def close(self) -> None:
        pass


def _engine(tmp_path, backend, recording=None, **setting_overrides):
    settings = AppSettings()
    settings.camera.width = 320
    settings.camera.height = 240
    settings.tracking.inference_width = 256
    settings.performance.max_fps = 60
    settings.performance.preview_fps = 10
    for section, key, value in setting_overrides.get("overrides", []):
        setattr(getattr(settings, section), key, value)

    from airpoint.core.camera import SyntheticCamera
    from airpoint.storage.database import Database

    db = Database(tmp_path / "e2e.db")
    deps = EngineDeps(
        input_backend=recording,
        backend_factory=lambda s: backend,
        camera_factory=lambda cfg: SyntheticCamera(cfg, frames=10_000_000),
        hotkeys=False,
    )
    engine = AirpointEngine(settings=settings, bus=EventBus(), db=db, deps=deps)
    return engine, db


def _wait_for(predicate, timeout: float = 5.0, interval: float = 0.05) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


def test_engine_starts_pipeline_and_publishes_telemetry(tmp_path):
    rec = RecordingInput()
    engine, db = _engine(tmp_path, ScriptedBackend(), rec)
    telemetry = []
    engine.bus.subscribe(Topics.TELEMETRY, telemetry.append)
    try:
        assert engine.start() is True
        assert _wait_for(lambda: engine.snapshot()["frames"] > 3)
        assert _wait_for(lambda: len(telemetry) > 0)
        snap = engine.snapshot()
        assert snap["state"] == "active"
        assert snap["input_enabled"] is False
        assert snap["fps"] > 0
        assert telemetry[-1]["right_hand"] is True
        assert engine.camera is not None and engine.camera.is_alive()
        # nothing was injected while input is off
        assert rec.events == []
    finally:
        engine.stop()
        db.close()


def test_enable_input_moves_cursor_through_guard(tmp_path):
    rec = RecordingInput()
    rec.desktop = (0, 0, 1920, 1080)
    engine, db = _engine(tmp_path, ScriptedBackend(), rec)
    try:
        assert engine.start()
        assert _wait_for(lambda: engine.snapshot()["frames"] > 3)
        assert engine.enable_input() is True
        assert _wait_for(lambda: rec.count("move") >= 2, timeout=6.0)
        xs = [e[1] for e in rec.events if e[0] == "move"]
        assert len(xs) >= 2
        assert all(isinstance(x, int) for x in xs)
        assert 0 <= xs[-1] <= 1920
        assert engine.snapshot()["input_enabled"] is True
    finally:
        engine.stop()
        db.close()


def test_disable_input_releases_and_stops_moving(tmp_path):
    rec = RecordingInput()
    engine, db = _engine(tmp_path, ScriptedBackend(), rec)
    try:
        engine.start()
        _wait_for(lambda: engine.snapshot()["frames"] > 2)
        engine.enable_input()
        _wait_for(lambda: rec.count("move") > 0, timeout=5.0)
        engine.guard.mouse_down("left")
        engine.disable_input()
        assert ("up", "left") in rec.events
        assert not engine.guard.enabled
        before = rec.count("move")
        time.sleep(0.35)
        assert rec.count("move") == before
    finally:
        engine.stop()
        db.close()


def test_emergency_stop_path_releases_everything(tmp_path):
    rec = RecordingInput()
    engine, db = _engine(tmp_path, ScriptedBackend(), rec)
    try:
        engine.start()
        _wait_for(lambda: engine.snapshot()["frames"] > 2)
        engine.enable_input()
        engine.guard.mouse_down("left")
        engine.guard.key_down(0x11)
        engine.emergency_stop()
        assert ("up", "left") in rec.events
        assert ("keyup", 0x11) in rec.events
        assert engine.snapshot()["state"] == "paused"
        assert engine.snapshot()["input_enabled"] is False
        assert engine.guard.held_buttons == set()
        # input cannot be re-enabled without resuming tracking first
        assert engine.enable_input() is False
    finally:
        engine.stop()
        db.close()


def test_tracking_loss_releases_held_button(tmp_path):
    rec = RecordingInput()
    backend = ScriptedBackend(mode="pinch", vanish_after=8)
    engine, db = _engine(tmp_path, backend, rec)
    engine.settings.tracking.tracking_loss_ms = 150
    errors = []
    engine.bus.subscribe(Topics.ERROR, errors.append)
    try:
        engine.start()
        _wait_for(lambda: engine.snapshot()["frames"] > 2)
        engine.enable_input()
        _wait_for(lambda: rec.count("move") > 0, timeout=5.0)
        engine.guard.mouse_down("left")
        assert _wait_for(lambda: ("up", "left") in rec.events, timeout=6.0)
        assert any("Tracking lost" in str(e) for e in errors)
    finally:
        engine.stop()
        db.close()


def test_pause_and_resume_keep_input_disabled(tmp_path):
    rec = RecordingInput()
    engine, db = _engine(tmp_path, ScriptedBackend(), rec)
    try:
        engine.start()
        _wait_for(lambda: engine.snapshot()["frames"] > 2)
        engine.enable_input()
        engine.pause("test")
        assert engine.snapshot()["state"] == "paused"
        assert engine.resume() is True
        assert engine.snapshot()["state"] == "active"
        assert engine.snapshot()["input_enabled"] is False
    finally:
        engine.stop()
        db.close()


def test_head_pose_is_measured_while_head_control_is_off(tmp_path):
    """Calibration and the rehearsal need head angles even when pointer control by
    head is disabled, otherwise those steps can never complete."""

    class FaceBackend:
        available = True
        error = None

        def load(self):
            return True

        def process(self, rgb, ts):
            return make_result([], make_face(yaw=4.0, pitch=1.0), int(ts))

        def close(self):
            pass

    engine, db = _engine(tmp_path, FaceBackend())
    try:
        assert engine.settings.head.enabled is False
        assert engine.start()
        assert _wait_for(
            lambda: engine._last_output is not None
            and engine._last_output.head_offset is not None
        )
    finally:
        engine.stop()
        db.close()


def test_swap_handedness_reaches_a_running_tracker(tmp_path):
    backend = ScriptedBackend()
    backend.hands = SimpleNamespace(config=SimpleNamespace(swap_handedness=False))
    resets: list[int] = []
    backend.identity = SimpleNamespace(reset=lambda: resets.append(1))

    engine, db = _engine(tmp_path, backend)
    try:
        assert engine.start()
        engine.settings.tracking.swap_handedness = True
        engine.apply_settings(engine.settings)
        assert backend.hands.config.swap_handedness is True
        assert resets, "identity tracks must be dropped when the labels flip"
    finally:
        engine.stop()
        db.close()


def test_enable_input_arms_a_settle_window_and_resets_gestures(tmp_path):
    """Enabling must not act on a gesture that was half-detected while off."""
    rec = RecordingInput()
    engine, db = _engine(tmp_path, ScriptedBackend("pinch"), rec)
    try:
        assert engine.start()
        assert _wait_for(lambda: engine._last_output is not None)
        engine._last_output = None
        gate = engine.guard
        assert engine.enable_input() is True
        now = time.monotonic() * 1000.0
        assert engine._input_arm_at > now
        before = len(rec.events)
        from airpoint.core.types import GestureEvent
        from airpoint.gestures.recognizer import GestureOutput

        out = GestureOutput(events=[
            GestureEvent("primary_pinch", "fire", "Right", 0.9, action="left_click")
        ])
        engine._dispatch(out, now)
        assert len(rec.events) == before, "no click may be injected during the settle window"
    finally:
        engine.stop()
        db.close()


def test_calibration_clamps_a_loose_pinch_threshold(tmp_path):
    rec = RecordingInput()
    engine, db = _engine(tmp_path, ScriptedBackend(), rec)
    try:
        engine.apply_calibration({"pinch_close": 0.62, "pinch_open": 0.80})
        assert engine.settings.gestures.pinch_close <= 0.34
        assert engine.settings.gestures.pinch_open > engine.settings.gestures.pinch_close
    finally:
        engine.stop()
        db.close()


def test_calibration_values_are_applied_and_persisted(tmp_path):
    rec = RecordingInput()
    engine, db = _engine(tmp_path, ScriptedBackend(), rec)
    try:
        engine.apply_calibration(
            {"region": [0.2, 0.2, 0.8, 0.8], "pinch_close": 0.22, "pinch_open": 0.5,
             "head_neutral": [3.0, -1.0, 0.5], "sensitivity": 1.4},
            profile="alice",
        )
        assert engine.mapper.region == (0.2, 0.2, 0.8, 0.8)
        assert engine.settings.cursor.sensitivity == 1.4
        stored = db.load_calibration("alice")
        assert stored["pinch_close"] == 0.22
    finally:
        engine.stop()
        db.close()


def test_stop_is_idempotent_and_safe(tmp_path):
    rec = RecordingInput()
    engine, db = _engine(tmp_path, ScriptedBackend(), rec)
    engine.stop()
    engine.stop()
    assert engine.snapshot()["state"] == "stopped"
    assert engine.guard.enabled is False
    db.close()


def test_backend_failure_puts_engine_in_fault_and_refuses_input(tmp_path):
    class BrokenBackend:
        available = False
        error = "model file missing"

        def load(self):
            return False

        def process(self, rgb, ts):
            return make_result([], None, ts)

        def close(self):
            pass

    rec = RecordingInput()
    engine, db = _engine(tmp_path, BrokenBackend(), rec)
    errors = []
    engine.bus.subscribe(Topics.ERROR, errors.append)
    try:
        assert engine.start() is False
        assert engine.snapshot()["state"] == "fault"
        assert engine.snapshot()["error"] == "model file missing"
        assert engine.enable_input() is False
        assert errors
    finally:
        engine.stop()
        db.close()


def test_hotkey_parser_accepts_default_and_rejects_invalid():
    from airpoint.gestures.actions import parse_hotkey

    codes = parse_hotkey("ctrl+alt+esc")
    assert codes == (0x11, 0x12, 0x1B)
    for bad in ("", "esc", "ctrl+", "ctrl+notakey"):
        with pytest.raises(ValueError):
            parse_hotkey(bad)


def test_blank_camera_frames_raise_a_visible_warning(tmp_path):
    """A covered lens must be reported, not silently shown as 'nothing detected'."""
    engine, db = _engine(tmp_path, ScriptedBackend())
    errors: list[str] = []
    engine.bus.subscribe(Topics.ERROR, errors.append)

    dark = _blank_frames(1)
    for _ in range(40):
        engine._check_camera_quality(dark)

    assert engine.camera_blank is True
    assert any("blank" in str(e).lower() for e in errors)

    engine._check_camera_quality(SimpleNamespace(frame=np.full((48, 64, 3), 120, np.uint8)))
    assert engine.camera_blank is False
    assert engine.snapshot()["camera_blank"] is False
    db.close()
