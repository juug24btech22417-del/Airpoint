"""Headless QML smoke test: every page loads against the real backend.

Runs with QT_QPA_PLATFORM=offscreen so it works in CI and on a machine without a
display. It proves the QML tree, bindings and backend slots are wired, but it is
not a visual review.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtCore import QUrl  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402

from airpoint.config import AppSettings  # noqa: E402
from airpoint.core.event_bus import EventBus  # noqa: E402
from airpoint.engine import AirpointEngine, EngineDeps  # noqa: E402
from airpoint.storage.database import Database  # noqa: E402
from airpoint.system.windows_input import RecordingInput  # noqa: E402
from airpoint.ui.backend import NAV_ITEMS, Backend  # noqa: E402

QML_DIR = Path(__file__).resolve().parents[1] / "airpoint" / "ui" / "qml"
QML_MAIN = QML_DIR / "Main.qml"


def test_main_qml_loads_without_errors(qml_app, qtbot):
    engine_qml, backend, _, warnings = qml_app
    roots = engine_qml.rootObjects()
    assert roots, f"QML failed to load: {warnings}"
    root = roots[0]
    assert root.property("title") == "Airpoint"
    assert not [w for w in warnings if "is not defined" in w or "Unable to assign" in w]


def test_navigation_covers_every_section(qml_app, qtbot):
    engine_qml, backend, _, warnings = qml_app
    labels = [item["label"] for item in NAV_ITEMS]
    assert labels == [
        "Overview", "Test & Verify", "Practice", "Hand Control", "Head Control",
        "Hybrid Control", "Gesture Studio", "Calibration", "App Profiles",
        "Accessibility", "Performance", "Settings",
    ]


def test_every_page_instantiates(qml_app, qtbot):
    engine_qml, backend, _, warnings = qml_app
    for index in range(len(NAV_ITEMS)):
        backend.pageIndex = index
        qtbot.wait(120)
        assert backend.pageIndex == index
    critical = [w for w in warnings if "TypeError" in w or "is not a type" in w]
    assert critical == []


def test_backend_exposes_real_state(qml_app):
    _, backend, engine, _ = qml_app
    snap = backend.snapshot
    assert snap["state"] == "inactive"
    assert snap["input_enabled"] is False
    assert backend.settingsMap["interaction_mode"] in {
        "right_hand", "left_hand", "dual_hand", "head", "hybrid", "custom"
    }
    assert len(backend.gestures) >= 20
    assert any(g["id"] == "primary_pinch" for g in backend.gestures)
    assert len(backend.profiles) >= 9


def test_setting_changes_reach_the_engine(qml_app):
    _, backend, engine, _ = qml_app
    backend.setSetting("cursor", "sensitivity", 1.8)
    assert engine.settings.cursor.sensitivity == 1.8
    backend.setSetting("gestures", "primary_hand", "Left")
    assert engine.settings.gestures.primary_hand == "Left"


def test_gesture_toggle_and_action_rebinding(qml_app):
    _, backend, engine, _ = qml_app
    backend.gestureSetEnabled("wink_left", True)
    assert "wink_left" in backend.settings.gestures.enabled
    assert "wink_left" in engine._enabled_gestures
    backend.gestureSetAction("secondary_pinch", "paste")
    assert engine._bindings["secondary_pinch"].keys == ("ctrl", "v")


def test_keyboard_model_types_characters(qml_app):
    _, backend, _, _ = qml_app
    backend.keypadPress("h")
    backend.keypadPress("i")
    backend.keypadPress("space")
    assert backend.keyboardState["text"] == "hi "
    backend.keypadPress("backspace")
    assert backend.keyboardState["text"] == "hi"


def test_calibration_state_reports_live_flags(qml_app):
    _, backend, engine, _ = qml_app
    state = backend.calibrationState
    assert state["calibrating"] is False
    assert state["left_hand"] is False and state["right_hand"] is False
    assert state["swap_handedness"] is False
    assert len(state["steps"]) == 12


def test_calibration_swap_toggle_reaches_settings(qml_app):
    _, backend, engine, _ = qml_app
    backend.setSetting("tracking", "swap_handedness", True)
    assert engine.settings.tracking.swap_handedness is True
    assert backend.calibrationState["swap_handedness"] is True


def test_calibration_auto_advances_after_the_countdown(qml_app):
    """A finished step moves on by itself, and the countdown is reported to the UI."""
    import time as _time

    _, backend, _, _ = qml_app
    backend._calibrating = True
    backend.wizard.go_to(0)
    backend.wizard.current.completed = True

    backend._step_auto_advance()  # first call arms the countdown
    assert backend.calibrationState["auto_advance"]["pending"] is True
    assert backend.wizard.index == 0

    backend._auto_next_at = _time.monotonic() * 1000.0 - 1.0
    backend._step_auto_advance()
    assert backend.wizard.index == 1
    assert backend.calibrationState["auto_advance"]["pending"] is False
    backend._calibrating = False


def test_manual_navigation_cancels_auto_advance(qml_app):
    _, backend, _, _ = qml_app
    backend._calibrating = True
    backend.wizard.go_to(0)
    backend.wizard.current.completed = True
    backend._step_auto_advance()
    assert backend.calibrationState["auto_advance"]["pending"] is True
    backend.calibrationNext()
    assert backend.calibrationState["auto_advance"]["pending"] is False
    backend._calibrating = False


def test_calibration_state_carries_step_detail_and_pointer(qml_app):
    _, backend, _, _ = qml_app
    state = backend.calibrationState
    assert "detail" in state
    assert "active" in state["pointer"]


def test_practice_state_counts_only_real_gesture_events(qml_app):
    """Practice mirrors the real recogniser output; it never injects input."""
    from types import SimpleNamespace

    from airpoint.core.types import GestureEvent
    from airpoint.gestures.recognizer import GestureOutput
    from tests.synthetic import make_hand, make_result

    _, backend, engine, _ = qml_app
    state = backend.practiceState
    assert state["running"] is False
    assert state["clicks"] == 0

    backend._practice = True
    backend._practice_state = backend._empty_practice_state(running=True)
    hand = make_hand("Right", pinch_index=0.10)
    frame = SimpleNamespace(result=make_result([hand]), processed_at_ms=0, frame=None)
    out = GestureOutput(
        confidence=0.9,
        events=[GestureEvent("primary_pinch", "fire", "Right", 0.9, action="left_click")],
        primary_seen=True,
        secondary_seen=False,
        active=["primary_pinch"],
    )
    backend._practice_frame(frame, out)
    assert backend.practiceState["clicks"] == 1
    assert backend.practiceState["right_hand"] is True
    assert backend.practiceState["gesture"] == "primary_pinch"
    assert engine.guard.enabled is False  # rehearsal can never inject
    backend._stop_practice()
    assert backend.practiceState["running"] is False


def test_verification_report_starts_empty(qml_app):
    _, backend, _, _ = qml_app
    report = backend.verificationReport
    assert report["ready"] is False
    assert report["frames"] == 0
    assert len(report["items"]) > 10


def test_diagnostics_report_builds(qml_app):
    _, backend, engine, _ = qml_app
    backend.refreshDiagnostics()
    report = backend.diagnosticsReport
    assert report["app"]["name"] == "Airpoint"
    assert "system" in report and "models" in report
    assert "tracking" in report


def test_tray_actions_do_not_shadow_qobject_methods(qml_app):
    """Regression: a QAction stored as `self.show` made tray.show() a TypeError."""
    engine_qml, backend, engine, _ = qml_app
    from airpoint.ui.tray import Tray

    tray = Tray(engine_qml.rootObjects()[0], backend, engine)
    assert callable(tray.show)
    menu = tray.icon.contextMenu()
    labels = [action.text() for action in menu.actions() if action.text()]
    assert "Enable pointer control" in labels
    assert "Emergency stop" in labels
    tray.icon.hide()


def test_all_displays_selection_clears_monitor_target(qml_app):
    _, backend, engine, _ = qml_app
    backend.setSetting("cursor", "monitor_target", -1)
    assert engine.mapper.target is None
