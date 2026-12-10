"""Qt bootstrap: engine + backend + QML window + tray."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterSingletonType
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

from airpoint.config import AppSettings
from airpoint.core.event_bus import EventBus
from airpoint.engine import AirpointEngine
from airpoint.storage.database import Database
from airpoint.system.monitors import _enable_dpi_awareness
from airpoint.ui.backend import Backend
from airpoint.ui.tray import Tray

log = logging.getLogger(__name__)

QML_DIR = Path(__file__).resolve().parent / "qml"


def build_engine(
    settings: AppSettings, db: Database, dry_run: bool = False
) -> tuple[AirpointEngine, Backend]:
    bus = EventBus()
    engine = AirpointEngine(settings=settings, bus=bus, db=db, dry_run=dry_run)
    backend = Backend(engine, settings, db)
    return engine, backend


def run_gui(argv: list[str] | None = None, minimized: bool = False, dry_run: bool = False) -> int:
    argv = argv or sys.argv
    _enable_dpi_awareness()
    # The default native style forbids customising Switch/Slider/ComboBox items.
    QQuickStyle.setStyle("Basic")
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        QGuiApplication.highDpiScaleFactorRoundingPolicy().PassThrough
    )
    app = QApplication(argv)
    app.setApplicationName("Airpoint")
    app.setOrganizationName("Airpoint")
    app.setQuitOnLastWindowClosed(False)

    db = Database()
    settings = db.load_settings()
    engine, backend = build_engine(settings, db, dry_run=dry_run)

    qmlRegisterSingletonType(
        QUrl.fromLocalFile(str(QML_DIR / "Theme.qml")), "Airpoint", 1, 0, "Theme"
    )
    qml = QQmlApplicationEngine()
    qml.addImageProvider("airpoint", backend.preview)
    qml.rootContext().setContextProperty("backend", backend)

    main_qml = QML_DIR / "Main.qml"
    qml.load(QUrl.fromLocalFile(str(main_qml)))
    if not qml.rootObjects():
        log.error("QML failed to load: %s", main_qml)
        return 2

    window = qml.rootObjects()[0]
    tray = Tray(window, backend, engine)

    if minimized:
        window.hide()
    tray.show()

    def _shutdown() -> None:
        try:
            engine.stop()
        finally:
            db.close()

    app.aboutToQuit.connect(_shutdown)
    if not tray.icon.isVisible() and minimized:
        window.show()  # never start invisible without a tray fallback
    return app.exec()


def qml_available() -> bool:
    return (QML_DIR / "Main.qml").is_file()
