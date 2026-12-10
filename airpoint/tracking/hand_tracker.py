"""MediaPipe Hand Landmarker wrapper (dual hand, video mode).

MediaPipe is imported lazily: importing it costs ~400 ms and ~150 MB of RSS, so
the app only pays that when tracking is actually started, and the unit test suite
never imports it at all.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from airpoint.core.types import HandObservation, Handedness, Landmark
from airpoint.tracking.model_assets import ModelsMissing, ensure_model

log = logging.getLogger(__name__)


@dataclass
class HandTrackerConfig:
    max_hands: int = 2
    model: str = "hand_landmarker.task"
    min_detection_confidence: float = 0.5
    min_presence_confidence: float = 0.5
    min_tracking_confidence: float = 0.5
    swap_handedness: bool = False
    allow_download: bool = True


class HandTracker:
    """Owns one MediaPipe HandLandmarker instance.

    Must be used from a single thread (the inference worker). MediaPipe's video
    mode requires strictly increasing timestamps, which is enforced here.
    """

    def __init__(self, config: HandTrackerConfig | None = None) -> None:
        self.config = config or HandTrackerConfig()
        self._landmarker = None
        self._last_ts = 0
        self.load_error: str | None = None
        self.inference_ms: float = 0.0

    @property
    def loaded(self) -> bool:
        return self._landmarker is not None

    def load(self) -> bool:
        if self._landmarker is not None:
            return True
        try:
            import mediapipe as mp
            from mediapipe.tasks import python as mp_tasks
            from mediapipe.tasks.python import vision
        except Exception as exc:  # pragma: no cover - dependency path
            self.load_error = (
                "MediaPipe is not installed. Install dependencies with "
                "'pip install -r requirements.txt' (Python 3.10-3.12 is required)."
            )
            log.error("%s (%s)", self.load_error, exc)
            return False

        try:
            path = ensure_model(self.config.model, allow_download=self.config.allow_download)
        except ModelsMissing as exc:
            self.load_error = str(exc)
            log.error("%s", exc)
            return False

        cfg = self.config
        try:
            options = vision.HandLandmarkerOptions(
                base_options=mp_tasks.BaseOptions(model_asset_path=str(path)),
                running_mode=vision.RunningMode.VIDEO,
                num_hands=max(1, min(2, cfg.max_hands)),
                min_hand_detection_confidence=cfg.min_detection_confidence,
                min_hand_presence_confidence=cfg.min_presence_confidence,
                min_tracking_confidence=cfg.min_tracking_confidence,
            )
            self._landmarker = vision.HandLandmarker.create_from_options(options)
            self._mp = mp
            self._last_ts = 0
            return True
        except Exception as exc:  # pragma: no cover - defensive
            self.load_error = f"Could not initialise the hand model: {exc}"
            log.exception("hand landmarker init failed")
            return False

    def process(self, rgb, timestamp_ms: int) -> list[HandObservation]:
        if self._landmarker is None:
            return []
        mp = self._mp
        ts = int(timestamp_ms)
        if ts <= self._last_ts:
            ts = self._last_ts + 1
        self._last_ts = ts
        t0 = time.perf_counter()
        try:
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = self._landmarker.detect_for_video(image, ts)
        except Exception:  # pragma: no cover - inference failures are non-fatal
            log.exception("hand inference failed")
            return []
        finally:
            self.inference_ms = (time.perf_counter() - t0) * 1000.0

        hands: list[HandObservation] = []
        for idx, marks in enumerate(result.hand_landmarks or []):
            score = 0.0
            label = "Right"
            if result.handedness and idx < len(result.handedness) and result.handedness[idx]:
                cat = result.handedness[idx][0]
                label = cat.category_name or "Right"
                score = float(cat.score)
            if self.config.swap_handedness:
                label = "Left" if label == "Right" else "Right"
            side = Handedness.LEFT if label.lower().startswith("l") else Handedness.RIGHT
            hands.append(
                HandObservation(
                    handedness=side,
                    score=score,
                    landmarks=tuple(Landmark(float(p.x), float(p.y), float(p.z)) for p in marks),
                )
            )
        return hands

    def close(self) -> None:
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:  # pragma: no cover
                pass
            self._landmarker = None
