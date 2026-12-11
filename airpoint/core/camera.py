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
    # Preferred backend only - `CameraSource.open` falls back through the others
    # automatically. DirectShow is listed first here for older drivers, but it is
    # tried after Media Foundation because some drivers make it hang for minutes.
    backend: str = "CAP_ANY"
    buffer_size: int = 1


# One backend can block indefinitely inside the driver (DirectShow does this on
# some webcams), which used to leave the app with no camera, no error and no way
# to recover. Every open attempt is therefore time-boxed.
OPEN_TIMEOUT_S = 3.0
_BACKEND_FALLBACK = ("CAP_MSMF", "CAP_DSHOW", "CAP_ANY")
# Which backend actually worked for a device, so restarts in the same session do
# not have to rediscover it (and never pay the timeout again).
_backend_hint: dict[int, str] = {}


def _safe_release(cap) -> None:
    if cap is None:
        return
    try:
        cap.release()
    except Exception:  # pragma: no cover - driver teardown
        pass


def _candidate_names(index: int, preferred: str) -> list[str]:
    """Backends to try, best-known first, without duplicates."""
    names: list[str] = []
    for name in (_backend_hint.get(index, ""), "CAP_MSMF", preferred, "CAP_DSHOW", "CAP_ANY"):
        if name and name not in names:
            names.append(name)
    return names


class CameraSource:
    """cv2.VideoCapture wrapper with explicit open/read/close semantics."""

    def __init__(self, config: CameraConfig) -> None:
        self.config = config
        self._cap = None
        self.backend_name: str = ""

    def _open_backend(self, cv2, name: str, flag: int):
        """Open one backend, never blocking longer than ``OPEN_TIMEOUT_S``.

        The actual driver call runs in a throwaway thread; if it does not answer
        in time we abandon it and try the next backend. An abandoned call that
        eventually succeeds releases its handle immediately instead of stealing
        the device from the backend that did work.
        """
        box: dict[str, object] = {}
        done = threading.Event()
        abandoned = threading.Event()

        def attempt() -> None:
            cap = None
            try:
                cap = cv2.VideoCapture(self.config.index, flag)
            except Exception:  # pragma: no cover - driver specific
                log.exception("camera backend %s raised while opening", name)
            if abandoned.is_set():
                _safe_release(cap)
            else:
                box["cap"] = cap
            done.set()

        threading.Thread(
            target=attempt, name=f"airpoint-camera-open-{name}", daemon=True
        ).start()
        if not done.wait(OPEN_TIMEOUT_S):
            abandoned.set()
            if not done.wait(0.05):
                log.warning(
                    "camera backend %s did not respond within %.1fs - trying the next one",
                    name, OPEN_TIMEOUT_S,
                )
                return None
        return box.get("cap")

    def open(self) -> bool:
        if self._cap is not None:
            return True
        try:
            import cv2
        except Exception as exc:  # pragma: no cover - hardware path
            log.error("OpenCV is unavailable, so no camera can be opened: %s", exc)
            return False
        cfg = self.config
        names = [n for n in _candidate_names(cfg.index, cfg.backend) if hasattr(cv2, n)]
        if sys.platform != "win32" and hasattr(cv2, "CAP_ANY"):
            names = ["CAP_ANY"]
        failures: list[str] = []
        for name in names:
            cap = self._open_backend(cv2, name, int(getattr(cv2, name)))
            if cap is None:
                failures.append(f"{name} did not answer")
                continue
            if not cap.isOpened():
                failures.append(f"{name} unavailable")
                _safe_release(cap)
                continue
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, cfg.width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg.height)
            cap.set(cv2.CAP_PROP_FPS, cfg.fps)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, cfg.buffer_size)
            self._cap = cap
            self.backend_name = name
            _backend_hint[cfg.index] = name
            log.info("camera %s opened via %s", cfg.index, name)
            return True
        log.error(
            "camera %s could not be opened with any backend (%s); check that no other "
            "application is using it and that Windows camera privacy allows desktop apps",
            cfg.index, "; ".join(failures) or "none available",
        )
        return False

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
            _safe_release(self._cap)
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
    ``on_error`` fires once per failure streak, ``on_open`` once the device is
    actually delivering, ``on_frame`` after every store.

    A camera that cannot be opened is retried instead of being given up on: the
    usual causes (another app still holding it, a driver that needs a moment
    after sleep) fix themselves within a few seconds.
    """

    def __init__(
        self,
        slot: LatestFrameSlot,
        config: CameraConfig | None = None,
        source_factory: Callable[[CameraConfig], CameraSource] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_open: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(name="airpoint-camera", daemon=True)
        self.slot = slot
        self.config = config or CameraConfig()
        self._source_factory = source_factory or CameraSource
        self._source: CameraSource | None = None
        self._stop_event = threading.Event()
        self._on_error = on_error
        self._on_open = on_open
        self.frames_captured = 0
        self.read_failures = 0
        self.open_retries = 0
        self.retry_base_s = 1.0
        self.opened = False
        self.last_frame: Frame | None = None
        self._last_error_at = 0.0
        self._open_error_sent = False

    # -- lifecycle -------------------------------------------------------
    def _ensure_open(self) -> bool:
        """Open the device, retrying with backoff until it works or we stop."""
        attempt = 0
        while not self._stop_event.is_set():
            attempt += 1
            opened = False
            if self._source is not None:
                try:
                    opened = bool(self._source.open())
                except Exception:  # pragma: no cover - driver failure
                    log.exception("camera open raised")
            if opened:
                self.opened = True
                self.open_retries = attempt - 1
                self._open_error_sent = False
                if attempt > 1:
                    log.info("camera opened after %d retries", attempt - 1)
                if self._on_open:
                    try:
                        self._on_open()
                    except Exception:  # noqa: BLE001
                        log.exception("camera open handler failed")
                return True
            if not self._open_error_sent:
                self._open_error_sent = True
                self._emit_error("camera-open-failed")
            # 1 s, 2 s, 3 s ... capped at 5 s: quick recovery without hammering
            # a driver that is genuinely busy.
            if self._stop_event.wait(min(5.0, self.retry_base_s * attempt)):
                return False
        return False

    def run(self) -> None:  # pragma: no cover - exercised via integration test
        self._source = self._source_factory(self.config)
        try:
            if not self._ensure_open():
                return
            idx = 0
            consecutive_failures = 0
            while not self._stop_event.is_set():
                image = self._source.read()
                if image is None:
                    consecutive_failures += 1
                    self.read_failures += 1
                    if consecutive_failures == 20:
                        # ~1 s of nothing: say it once per streak, not per frame.
                        self._emit_error("camera-read-failed")
                    if consecutive_failures >= 60:
                        self.opened = False
                        self._emit_error("camera-disconnected")
                        try:
                            self._source.close()
                        except Exception:  # pragma: no cover
                            pass
                        if not self._ensure_open():
                            break
                        consecutive_failures = 0
                        continue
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
        finally:
            self.opened = False
            if self._source:
                try:
                    self._source.close()
                except Exception:  # pragma: no cover
                    pass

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

    @property
    def ready(self) -> bool:
        """True only while the device is open and frames are flowing."""
        return self.opened and self.is_alive() and not self._stop_event.is_set()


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
