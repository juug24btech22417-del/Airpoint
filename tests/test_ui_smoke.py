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


@pytest.fixture
def qml_app(qapp, tmp_path):
    QQuickStyle.setStyle("Basic")
    qmlRegisterSingletonType(
        QUrl.fromLocalFile(str(QML_DIR / "Theme.qml")), "Airpoint", 1, 0, "Theme"
    )
    db = Database(tmp_path / "ui.db")
    settings = AppSettings()
    engine = AirpointEngine(
        settings=settings,
        bus=EventBus(),
        db=db,
        deps=EngineDeps(input_backend=RecordingInput(), hotkeys=False),
    )
    backend = Backend(engine, settings, db)

    engine_qml = QQmlApplicationEngine()
    engine_qml.addImageProvider("airpoint", backend.preview)
    engine_qml.rootContext().setContextProperty("backend", backend)
    warnings: list[str] = []
    engine_qml.warnings.connect(lambda errs: warnings.extend(e.toString() for e in errs))
    engine_qml.load(QUrl.fromLocalFile(str(QML_MAIN)))
    qapp.processEvents()

    yield engine_qml, backend, engine, warnings

    engine.stop()
    db.close()
    engine_qml.deleteLater()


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
        "Overview", "Test & Verify", "Hand Control", "Head Control", "Hybrid Control",
        "Gesture Studio", "Calibration", "App Profiles", "Accessibility",
        "Performance", "Settings",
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
