"""Inference worker: camera frame -> tracking result, off the UI thread.

Latency and memory are the two things that decide whether this feels usable, so
the worker always processes the newest frame, never queues, and publishes a
compact result plus rolling statistics.
"""

from __future__ import annotations

import collections
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from airpoint.core.camera import Frame, LatestFrameSlot
from airpoint.core.types import TrackingFrame, TrackingResult
from airpoint.tracking.backend import TrackingBackend

log = logging.getLogger(__name__)


@dataclass
class PipelineStats:
    fps: float = 0.0
    inference_ms: float = 0.0
    latency_ms: float = 0.0
    dropped_frames: int = 0
    processed_frames: int = 0
    last_frame_age_ms: float = 0.0

    def as_dict(self) -> dict:
        return {
            "fps": round(self.fps, 1),
            "inference_ms": round(self.inference_ms, 1),
            "latency_ms": round(self.latency_ms, 1),
            "dropped_frames": self.dropped_frames,
            "processed_frames": self.processed_frames,
            "frame_age_ms": round(self.last_frame_age_ms, 1),
        }


@dataclass
class PipelineConfig:
    inference_width: int = 480
    max_fps: int = 30
    publish_preview: bool = True
    preview_max_width: int = 640


class InferenceWorker(threading.Thread):
    def __init__(
        self,
        slot: LatestFrameSlot,
        backend: TrackingBackend,
        on_frame: Callable[[TrackingFrame], None],
        config: PipelineConfig | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(name="airpoint-inference", daemon=True)
        self.slot = slot
        self.backend = backend
        self.config = config or PipelineConfig()
        self._on_frame = on_frame
        self._on_error = on_error
        # NB: must not be called `_stop` - threading.Thread already defines _stop().
        self._stop_event = threading.Event()
        self.stats = PipelineStats()
        self._times: collections.deque[float] = collections.deque(maxlen=90)
        self._latencies: collections.deque[float] = collections.deque(maxlen=90)
        self._last_processed = 0.0
        self._error_reported = False

    # ------------------------------------------------------------------
    def run(self) -> None:  # pragma: no cover - threaded, covered by e2e test
        import cv2

        while not self._stop_event.is_set():
            frame = self.slot.get(timeout=0.2)
            if frame is None:
                if self.slot.closed:
                    break  # capture stopped: exit instead of spinning
                continue
            now = time.monotonic() * 1000.0
            min_interval = 1000.0 / max(1, self.config.max_fps)
            if now - self._last_processed < min_interval:
                # Throttle to max_fps without sleeping long: keeps CPU bounded.
                time.sleep(max(0.0, (min_interval - (now - self._last_processed)) / 1000.0 * 0.5))
            self._last_processed = time.monotonic() * 1000.0

            image = frame.image
            if image is None:
                continue
            try:
                small = self._resize(image, self.config.inference_width)
                rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
            except Exception:  # pragma: no cover - corrupt frame
                log.exception("frame preprocessing failed")
                continue

            t0 = time.perf_counter()
            try:
                result = self.backend.process(rgb, int(frame.captured_at_ms))
            except Exception as exc:  # pragma: no cover - model failure
                log.exception("inference failed")
                if not self._error_reported and self._on_error:
                    self._error_reported = True
                    self._on_error(f"inference-failed: {exc}")
                continue
            infer_ms = (time.perf_counter() - t0) * 1000.0

            processed_at = time.monotonic() * 1000.0
            tf = TrackingFrame(
                result=result,
                frame=image if self.config.publish_preview else None,
                captured_at_ms=frame.captured_at_ms,
                processed_at_ms=processed_at,
                inference_ms=infer_ms,
                dropped=self.slot.dropped,
            )
            self._record(tf)
            try:
                self._on_frame(tf)
            except Exception:  # pragma: no cover - never let consumer kill the loop
                log.exception("frame consumer failed")
        try:
            self.backend.close()
        except Exception:  # pragma: no cover
            pass

    # ------------------------------------------------------------------
    def _resize(self, image, target_width: int):
        import cv2
        import numpy as np

        if not isinstance(image, np.ndarray):
            raise TypeError("frame must be a numpy array")
        h, w = image.shape[:2]
        if w <= target_width:
            return image
        scale = target_width / float(w)
        return cv2.resize(image, (target_width, max(2, int(h * scale))), interpolation=cv2.INTER_AREA)

    def _record(self, tf: TrackingFrame) -> None:
        s = self.stats
        s.processed_frames += 1
        s.dropped_frames = tf.dropped
        s.inference_ms = tf.inference_ms
        s.latency_ms = tf.latency_ms
        s.last_frame_age_ms = max(0.0, tf.processed_at_ms - tf.captured_at_ms)
        self._times.append(tf.processed_at_ms / 1000.0)
        self._latencies.append(tf.latency_ms)
        if len(self._times) >= 2:
            span = self._times[-1] - self._times[0]
            s.fps = (len(self._times) - 1) / span if span > 0 else 0.0

    def latency_p95(self) -> float:
        if not self._latencies:
            return 0.0
        ordered = sorted(self._latencies)
        return ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]

    def stop(self) -> None:
        self._stop_event.set()
        self.slot.close()


class SynchronousPipeline:
    """Direct frame->result path used by tests and the Test & Verify harness."""

    def __init__(self, backend: TrackingBackend, config: PipelineConfig | None = None) -> None:
        self.backend = backend
        self.config = config or PipelineConfig()
        self.stats = PipelineStats()

    def process(self, frame: Frame) -> TrackingFrame:
        import cv2

        small = frame.image
        h, w = small.shape[:2]
        target = self.config.inference_width
        if w > target:
            scale = target / float(w)
            small = cv2.resize(small, (target, max(2, int(h * scale))), interpolation=cv2.INTER_AREA)
        rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        t0 = time.perf_counter()
        result = self.backend.process(rgb, int(frame.captured_at_ms))
        infer = (time.perf_counter() - t0) * 1000.0
        now = time.monotonic() * 1000.0
        self.stats.processed_frames += 1
        self.stats.inference_ms = infer
        return TrackingFrame(
            result=result,
            frame=frame.image,
            captured_at_ms=frame.captured_at_ms,
            processed_at_ms=now,
            inference_ms=infer,
        )
