"""Practice page behaviour: a real click bursts a bubble, full screen works.

The page is loaded directly in a QQuickView: Main.qml loads pages through an
asynchronous Loader, so reaching a page that way would race the test.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, Qt, QUrl  # noqa: E402
from PySide6.QtQml import qmlRegisterSingletonType  # noqa: E402
from PySide6.QtQuick import QQuickView  # noqa: E402
from PySide6.QtQuickControls2 import QQuickStyle  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from airpoint.config import AppSettings  # noqa: E402
from airpoint.core.event_bus import EventBus  # noqa: E402
from airpoint.engine import AirpointEngine, EngineDeps  # noqa: E402
from airpoint.storage.database import Database  # noqa: E402
from airpoint.system.windows_input import RecordingInput  # noqa: E402
from airpoint.ui.backend import Backend  # noqa: E402

QML_DIR = Path(__file__).resolve().parents[1] / "airpoint" / "ui" / "qml"


@pytest.fixture
def practice_page(qapp, tmp_path):
    QQuickStyle.setStyle("Basic")
    qmlRegisterSingletonType(
        QUrl.fromLocalFile(str(QML_DIR / "Theme.qml")), "Airpoint", 1, 0, "Theme"
    )
    db = Database(tmp_path / "practice.db")
    settings = AppSettings()
    engine = AirpointEngine(
        settings=settings,
        bus=EventBus(),
        db=db,
        deps=EngineDeps(input_backend=RecordingInput(), hotkeys=False),
    )
    backend = Backend(engine, settings, db)

    view = QQuickView()
    view.setResizeMode(QQuickView.SizeRootObjectToView)
    view.rootContext().setContextProperty("backend", backend)
    view.setSource(QUrl.fromLocalFile(str(QML_DIR / "pages" / "PracticePage.qml")))
    QTest.qWait(50)
    page = view.rootObject()
    assert page is not None, [e.toString() for e in view.errors()]
    view.resize(1200, 800)
    view.show()
    page.setProperty("backend", backend)
    QTest.qWait(100)

    # Practice running, exactly as Start practice would set it up (no camera
    # here: the page only needs the state to accept gesture events).
    backend._practice = True
    with backend._practice_lock:
        backend._practice_state = backend._empty_practice_state(running=True)
    backend.practiceChanged.emit()
    QTest.qWait(80)
    assert page.property("running") is True

    yield view, page, backend

    engine.stop()
    db.close()
    view.deleteLater()


def _bubbles(page) -> list:
    """The five bubble delegates, found under the repeater that drives them."""
    radius = page.property("bubbleRadius")
    for obj in page.findChildren(QObject):
        if obj.metaObject().className() != "QQuickRepeater":
            continue
        if obj.property("count") != 5:
            continue
        items = [c for c in obj.parentItem().childItems() if c.width() == radius * 2]
        if items:
            return items
    return []


def _pad(page) -> tuple[float, float]:
    """Pad size in pixels, derived from where the first bubble was drawn."""
    target = page.property("targets").toVariant()[0]
    radius = page.property("bubbleRadius")
    bubble = _bubbles(page)[0]
    return (bubble.x() + radius) / target["x"], (bubble.y() + radius) / target["y"]


def _click_bubble(page, index: int = 0) -> None:
    """A left click on the bubble's centre, in pad-normalized coordinates."""
    target = page.property("targets").toVariant()[index]
    page.dispatch("left", target["x"], target["y"], 0.0)


def test_a_click_bursts_the_bubble_and_it_comes_back(practice_page):
    _, page, _ = practice_page
    bubbles = _bubbles(page)
    assert len(bubbles) == 5
    assert [b.property("popped") for b in bubbles] == [False] * 5

    _click_bubble(page)

    assert page.property("targetHits").toVariant()[0] == 1
    assert page.property("misses") == 0
    assert bubbles[0].property("popped") is True

    QTest.qWait(900)  # longer than the respawn delay
    assert bubbles[0].property("popped") is False


def test_the_hit_area_matches_the_drawn_bubble(practice_page):
    """A click on the bubble's edge counts; a click well outside does not."""
    _, page, _ = practice_page
    radius = page.property("bubbleRadius")
    target = page.property("targets").toVariant()[0]
    pad_w, pad_h = _pad(page)

    centre_x = target["x"] * pad_w
    centre_y = target["y"] * pad_h
    assert page.hitAt(centre_x, centre_y) == "target0"
    assert page.hitAt(centre_x + radius, centre_y) == "target0"
    assert page.hitAt(centre_x + radius * 2.2, centre_y) == ""


def test_reset_brings_every_bubble_back(practice_page):
    _, page, _ = practice_page
    bubbles = _bubbles(page)
    _click_bubble(page)
    assert bubbles[0].property("popped") is True

    page.resetScores()
    QTest.qWait(300)
    assert page.property("targetHits").toVariant() == [0, 0, 0, 0, 0]
    assert [b.property("popped") for b in bubbles] == [False] * 5


def test_full_screen_toggles_and_restores_the_window(practice_page):
    view, page, _ = practice_page
    assert page.property("fullscreen") is False

    page.toggleFullscreen()
    QTest.qWait(150)
    assert page.property("fullscreen") is True
    assert view.windowState() == Qt.WindowFullScreen

    page.toggleFullscreen()
    QTest.qWait(150)
    assert page.property("fullscreen") is False
    assert view.windowState() == Qt.WindowNoState
    assert (view.width(), view.height()) == (1200, 800)
