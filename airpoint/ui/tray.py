"""System tray integration with pause/resume and emergency stop."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QSize
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

log = logging.getLogger(__name__)


def _fallback_icon() -> QIcon:
    """Draw a simple mark so the tray works without shipping a bitmap."""
    pix = QPixmap(QSize(64, 64))
    pix.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor("#2F7BFF"))
    painter.setPen(QColor(0, 0, 0, 0))
    painter.drawEllipse(6, 6, 52, 52)
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawEllipse(24, 24, 16, 16)
    painter.end()
    return QIcon(pix)


class Tray(QObject):
    def __init__(self, window, backend, engine) -> None:
        super().__init__()
        self.window = window
        self.backend = backend
        self.engine = engine
        self.icon = QSystemTrayIcon(self._icon(), self)
        self.icon.setToolTip("Airpoint - touchless computing")
        self.menu = QMenu()

        self.toggle_keeper = QAction("Pause / resume tracking", self.menu)
        self.toggle_keeper.triggered.connect(self._toggle_pause)
        self.menu.addAction(self.toggle_keeper)
        self.menu.addSeparator()

        # NB: attribute names must not collide with QObject methods (show/close/
        # deleteLater); a QAction stored as `self.show` makes tray.show() fail.
        self.enable_action = QAction("Enable pointer control", self.menu)
        self.enable_action.triggered.connect(self.backend.enableInput)
        self.menu.addAction(self.enable_action)

        self.disable_action = QAction("Stop pointer control", self.menu)
        self.disable_action.triggered.connect(self.backend.disableInput)
        self.menu.addAction(self.disable_action)

        self.menu.addSeparator()
        self.emergency_action = QAction("Emergency stop", self.menu)
        self.emergency_action.triggered.connect(self.backend.emergencyStop)
        self.menu.addAction(self.emergency_action)

        self.menu.addSeparator()
        self.open_action = QAction("Open Airpoint", self.menu)
        self.open_action.triggered.connect(self._show_window)
        self.menu.addAction(self.open_action)

        self.quit_action = QAction("Quit Airpoint", self.menu)
        self.quit_action.triggered.connect(self._quit)
        self.menu.addAction(self.quit_action)

        self.icon.setContextMenu(self.menu)
        self.icon.activated.connect(self._on_activated)

    def _icon(self) -> QIcon:
        svg = Path(__file__).resolve().parents[2] / "assets" / "icon.svg"
        if svg.is_file():
            icon = QIcon(str(svg))
            if not icon.isNull():
                return icon
        return _fallback_icon()

    def show(self) -> bool:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            log.warning("system tray is not available in this session")
            return False
        self.icon.show()
        return True

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show_window()

    def _show_window(self) -> None:
        self.window.showNormal()
        self.window.show()
        self.window.raise_()

    def _toggle_pause(self) -> None:
        state = self.engine.lifecycle.state.value
        if state == "active":
            self.backend.pauseTracking()
        elif state == "paused":
            self.backend.resumeTracking()

    def _quit(self) -> None:
        try:
            self.engine.stop()
        finally:
            from PySide6.QtWidgets import QApplication

            QApplication.quit()
