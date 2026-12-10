"""Frame capture with a dedicated worker thread.

The camera thread does only one job: read the newest frame, stamp it, hand it to
a bounded latest-frame slot. It never waits on inference, so a slow model can
never cause the capture buffer to grow (which is what makes webcam apps eat RAM
over long sessions).
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

log = logging.getLogger(__name__)


@dataclass
class Frame:
    image: object                      # numpy BGR array (H, W, 3)
    captured_at_ms: float
    index: int
    width: int = 0
    height: int = 0
    mirrored: bool = True


class LatestFrameSlot:
    """Single-slot mailbox: the consumer always gets the freshest frame.

    Stale frames are counted as drops and discarded, never queued. This is the
    core of the 'latest-frame processing' requirement and bounds memory to one
    frame regardless of how far behind inference falls.
    """

    def __init__(self) -> None:
        self._frame: Frame | None = None
        self._lock = threading.Lock()
        self._event = threading.Event()
        self.dropped = 0
        self._closed = False

    def put(self, frame: Frame) -> None:
        with self._lock:
            if self._frame is not None:
                self.dropped += 1
            self._frame = frame
        self._event.set()

    def get(self, timeout: float = 0.25) -> Frame | None:
        if not self._event.wait(timeout):
            return None
        with self._lock:
            frame = self._frame
            self._frame = None
            self._event.clear()
        if frame is None and self._closed:
            # Closed with no pending frame: the consumer should stop, not spin.
            return None
        return frame

    def peek(self) -> Frame | None:
        with self._lock:
            return self._frame

    def close(self) -> None:
        self._closed = True
        self._event.set()

    @property
    def closed(self) -> bool:
        return self._closed

    def clear(self) -> None:
        with self._lock:
            self._frame = None
            self._event.clear()

    @property
    def empty(self) -> bool:
        with self._lock:
            return self._frame is None


@dataclass
class CameraConfig:
    index: int = 0
    width: int = 640
    height: int = 480
    fps: int = 30
    mirror: bool = True
    backend: str = "CAP_DSHOW"      # DirectShow is the reliable backend on Windows
    buffer_size: int = 1


class CameraSource:
    """cv2.VideoCapture wrapper with explicit open/read/close semantics."""

    def __init__(self, config: CameraConfig) -> None:
        self.config = config
        self._cap = None

    def open(self) -> bool:
        try:
            import cv2
        except Exception as exc:  # pragma: no cover - hardware path
            log.error("OpenCV unavailable: %s", exc)
            return False
        cfg = self.config
        backend = getattr(cv2, cfg.backend, cv2.CAP_ANY) if sys.platform == "win32" else cv2.CAP_ANY
        cap = cv2.VideoCapture(cfg.index, backend)
        if not cap.isOpened():
            cap.release()
            log.error("camera %s could not be opened", cfg.index)
            return False
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.height)
        cap.set(cv2.CAP_PROP_FPS, cfg.fps)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, cfg.buffer_size)
        self._cap = cap
        return True

    def read(self) -> object | None:
        if self._cap is None:
            return None
        try:
            ok, frame = self._cap.read()
        except Exception:  # pragma: no cover - driver errors
            log.exception("camera read raised")
            return None
        if not ok or frame is None:
            return None
        if self.config.mirror:
            import cv2

            frame = cv2.flip(frame, 1)
        return frame

    def close(self) -> None:
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:  # pragma: no cover
                pass
            self._cap = None

    def reconnect(self, attempts: int = 3) -> bool:
        self.close()
        for i in range(attempts):
            time.sleep(0.35 * (i + 1))
            if self.open():
                return True
        return False


class CameraWorker(threading.Thread):
    """Capture loop feeding a LatestFrameSlot.

    Emits callbacks (not events) to keep the hot path allocation-free:
    ``on_error`` fires once per failure streak, ``on_frame`` after every store.
    """

    def __init__(
        self,
        slot: LatestFrameSlot,
        config: CameraConfig | None = None,
        source_factory: Callable[[CameraConfig], CameraSource] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(name="airpoint-camera", daemon=True)
        self.slot = slot
        self.config = config or CameraConfig()
        self._source_factory = source_factory or CameraSource
        self._source: CameraSource | None = None
        self._stop_event = threading.Event()
        self._on_error = on_error
        self.frames_captured = 0
        self.read_failures = 0
        self.last_frame: Frame | None = None
        self._last_error_at = 0.0

    # -- lifecycle -------------------------------------------------------
    def run(self) -> None:  # pragma: no cover - exercised via integration test
        self._source = self._source_factory(self.config)
        if not self._source.open():
            self._emit_error("camera-open-failed")
            return
        idx = 0
        consecutive_failures = 0
        while not self._stop_event.is_set():
            image = self._source.read()
            if image is None:
                consecutive_failures += 1
                self.read_failures += 1
                if consecutive_failures % 30 == 1:
                    self._emit_error("camera-read-failed")
                if consecutive_failures >= 60:
                    if self._source.reconnect():
                        consecutive_failures = 0
                    else:
                        self._emit_error("camera-disconnected")
                        break
                time.sleep(0.05)
                continue
            consecutive_failures = 0
            idx += 1
            h, w = getattr(image, "shape", (0, 0))[:2]
            frame = Frame(image=image, captured_at_ms=time.monotonic() * 1000.0,
                          index=idx, width=int(w), height=int(h),
                          mirrored=self.config.mirror)
            self.frames_captured += 1
            self.last_frame = frame
            self.slot.put(frame)
        if self._source:
            self._source.close()

    def _emit_error(self, code: str) -> None:
        now = time.monotonic()
        if now - self._last_error_at < 1.0:
            return
        self._last_error_at = now
        log.warning("camera error: %s", code)
        if self._on_error:
            try:
                self._on_error(code)
            except Exception:  # noqa: BLE001
                log.exception("camera error handler failed")

    def stop(self) -> None:
        self._stop_event.set()
        self.slot.close()

    @property
    def running(self) -> bool:
        return self.is_alive() and not self._stop_event.is_set()


class SyntheticCamera(CameraSource):
    """Deterministic frame generator used by the headless test harness.

    It is intentionally *not* wired into the app: `CameraWorker` only uses it when
    a test injects this factory, so production runs always use a real device.
    """

    def __init__(self, config: CameraConfig, frames: int = 10_000) -> None:
        super().__init__(config)
        self.frames = frames

    def open(self) -> bool:
        return True

    def read(self) -> object | None:
        try:
            import numpy as np
        except Exception:  # pragma: no cover
            return None
        self.frames -= 1
        if self.frames <= 0:
            return None
        h, w = self.config.height, self.config.width
        img = np.zeros((h, w, 3), dtype=np.uint8)
        return img

    def close(self) -> None:
        pass
