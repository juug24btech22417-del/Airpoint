from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Keep the UI test able to load QML without a display.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from airpoint.config import AppSettings  # noqa: E402


@pytest.fixture
def settings() -> AppSettings:
    return AppSettings()


@pytest.fixture
def qml_app(qapp, tmp_path):
    """The real engine + backend + loaded QML tree, offscreen.

    Shared so UI tests and pipeline tests exercise the same objects the app
    builds at start-up.
    """
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
    from PySide6.QtQuickControls2 import QQuickStyle

    from airpoint.config import AppSettings as _AppSettings
    from airpoint.core.event_bus import EventBus
    from airpoint.engine import AirpointEngine, EngineDeps
    from airpoint.storage.database import Database
    from airpoint.system.windows_input import RecordingInput
    from airpoint.ui.backend import Backend

    qml_dir = ROOT / "airpoint" / "ui" / "qml"
    QQuickStyle.setStyle("Basic")
    qmlRegisterSingletonType(
        QUrl.fromLocalFile(str(qml_dir / "Theme.qml")), "Airpoint", 1, 0, "Theme"
    )
    db = Database(tmp_path / "ui.db")
    app_settings = _AppSettings()
    engine = AirpointEngine(
        settings=app_settings,
        bus=EventBus(),
        db=db,
        deps=EngineDeps(input_backend=RecordingInput(), hotkeys=False),
    )
    backend = Backend(engine, app_settings, db)

    engine_qml = QQmlApplicationEngine()
    engine_qml.addImageProvider("airpoint", backend.preview)
    engine_qml.rootContext().setContextProperty("backend", backend)
    warnings: list[str] = []
    engine_qml.warnings.connect(lambda errs: warnings.extend(e.toString() for e in errs))
    engine_qml.load(QUrl.fromLocalFile(str(qml_dir / "Main.qml")))
    qapp.processEvents()

    yield engine_qml, backend, engine, warnings

    engine.stop()
    db.close()
    engine_qml.deleteLater()


@pytest.fixture
def tmp_db(tmp_path):
    from airpoint.storage.database import Database

    db = Database(tmp_path / "test.db")
    yield db
    db.close()
