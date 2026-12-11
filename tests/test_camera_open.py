"""Camera opening must never hang silently or give up on a temporarily busy device.

A backend that blocks inside the driver used to leave Airpoint with no camera, no
error message and no recovery; these tests pin the fallback, the timeout and the
retry behaviour.
"""

from __future__ import annotations

import sys
import time
import types

import numpy as np
import pytest

from airpoint.core import camera as cam_mod
from airpoint.core.camera import CameraConfig, CameraSource, CameraWorker, LatestFrameSlot

_FLAGS = {"CAP_MSMF": 1400, "CAP_DSHOW": 700, "CAP_ANY": 0}
_NAMES = {value: key for key, value in _FLAGS.items()}


class FakeCap:
    def __init__(self, ok: bool, frame=None) -> None:
        self._ok = ok
        self._frame = frame
        self.released = False
        self.settings: list[tuple[int, object]] = []

    def isOpened(self) -> bool:
        return self._ok

    def set(self, prop, value) -> bool:
        self.settings.append((prop, value))
        return True

    def read(self):
        if self._frame is None:
            return False, None
        return True, self._frame

    def release(self) -> None:
        self.released = True


def make_cv2(behaviour: dict) -> types.SimpleNamespace:
    """Stand-in for cv2 where each backend maps to a handler(index) -> capture."""
    module = types.SimpleNamespace(
        CAP_MSMF=_FLAGS["CAP_MSMF"],
        CAP_DSHOW=_FLAGS["CAP_DSHOW"],
        CAP_ANY=_FLAGS["CAP_ANY"],
        CAP_PROP_FRAME_WIDTH=3,
        CAP_PROP_FRAME_HEIGHT=4,
        CAP_PROP_FPS=5,
        CAP_PROP_BUFFERSIZE=38,
        calls=[],
    )

    def video_capture(index, backend=0):
        name = _NAMES.get(backend, "CAP_ANY")
        module.calls.append(name)
        handler = behaviour.get(name)
        return handler(index) if handler else FakeCap(False)

    module.VideoCapture = video_capture
    return module


@pytest.fixture(autouse=True)
def _clean_hint():
    cam_mod._backend_hint.clear()
    yield
    cam_mod._backend_hint.clear()


def _install(monkeypatch, module):
    monkeypatch.setitem(sys.modules, "cv2", module)
    return module


def test_falls_back_when_preferred_backend_is_unavailable(monkeypatch):
    cv2 = _install(monkeypatch, make_cv2({
        "CAP_DSHOW": lambda i: FakeCap(True),
    }))
    source = CameraSource(CameraConfig(index=0, backend="CAP_MSMF"))
    assert source.open() is True
    assert source.backend_name == "CAP_DSHOW"
    assert cam_mod._backend_hint[0] == "CAP_DSHOW"
    assert cv2.calls[:2] == ["CAP_MSMF", "CAP_DSHOW"]


def test_hanging_backend_is_skipped_and_its_handle_released(monkeypatch):
    created: list[FakeCap] = []

    def hanging(index):
        time.sleep(0.4)
        cap = FakeCap(True)
        created.append(cap)
        return cap

    _install(monkeypatch, make_cv2({
        "CAP_MSMF": hanging,
        "CAP_DSHOW": lambda i: FakeCap(True),
    }))
    monkeypatch.setattr(cam_mod, "OPEN_TIMEOUT_S", 0.15)

    source = CameraSource(CameraConfig(index=0, backend="CAP_MSMF"))
    started = time.monotonic()
    assert source.open() is True
    assert time.monotonic() - started < 2.0
    assert source.backend_name == "CAP_DSHOW"

    # The abandoned attempt must not keep the device: it releases on arrival.
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and not created:
        time.sleep(0.02)
    assert created, "the hanging backend never returned"
    while not created[0].released and time.monotonic() < deadline:
        time.sleep(0.02)
    assert created[0].released is True


def test_open_reports_failure_and_keeps_no_hint(monkeypatch):
    _install(monkeypatch, make_cv2({}))
    source = CameraSource(CameraConfig(index=0, backend="CAP_MSMF"))
    assert source.open() is False
    assert source.backend_name == ""
    assert 0 not in cam_mod._backend_hint


def test_worker_retries_a_failed_open_and_reports_once(monkeypatch):
    class FlakySource(CameraSource):
        """Fails to open twice, then delivers frames."""

        def open(self) -> bool:
            self.attempts = getattr(self, "attempts", 0) + 1
            return self.attempts >= 3

        def read(self):
            return np.zeros((8, 8, 3), dtype=np.uint8)

        def close(self) -> None:
            pass

    errors: list[str] = []
    opens: list[int] = []
    slot = LatestFrameSlot()
    worker = CameraWorker(
        slot,
        CameraConfig(index=0),
        source_factory=FlakySource,
        on_error=errors.append,
        on_open=lambda: opens.append(1),
    )
    worker.retry_base_s = 0.02
    worker.start()
    try:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and worker.frames_captured == 0:
            time.sleep(0.02)
        assert worker.frames_captured > 0, "worker never delivered a frame"
        assert worker.opened is True
        assert worker.ready is True
        assert opens == [1]
        assert errors == ["camera-open-failed"]
    finally:
        worker.stop()
        worker.join(timeout=2.0)


def test_worker_is_not_ready_before_the_device_opens():
    slot = LatestFrameSlot()

    class NeverOpens(CameraSource):
        def open(self) -> bool:
            return False

    worker = CameraWorker(slot, CameraConfig(index=0), source_factory=NeverOpens)
    assert worker.ready is False
    assert worker.opened is False
