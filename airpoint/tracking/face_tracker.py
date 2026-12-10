"""MediaPipe Face Landmarker wrapper: head pose matrix + blendshapes."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

from airpoint.core.types import FaceObservation, Landmark
from airpoint.tracking.model_assets import ModelsMissing, ensure_model

log = logging.getLogger(__name__)


@dataclass
class FaceTrackerConfig:
    model: str = "face_landmarker.task"
    min_face_confidence: float = 0.5
    with_blendshapes: bool = True
    with_transform: bool = True
    allow_download: bool = True


class FaceTracker:
    """Owns one MediaPipe FaceLandmarker instance (single face, video mode)."""

    def __init__(self, config: FaceTrackerConfig | None = None) -> None:
        self.config = config or FaceTrackerConfig()
        self._landmarker = None
        self._mp = None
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
        except Exception as exc:  # pragma: no cover
            self.load_error = "MediaPipe is not installed; face tracking is unavailable."
            log.error("%s (%s)", self.load_error, exc)
            return False
        try:
            path = ensure_model(self.config.model, allow_download=self.config.allow_download)
        except ModelsMissing as exc:
            self.load_error = str(exc)
            log.error("%s", exc)
            return False
        try:
            options = vision.FaceLandmarkerOptions(
                base_options=mp_tasks.BaseOptions(model_asset_path=str(path)),
                running_mode=vision.RunningMode.VIDEO,
                num_faces=1,
                min_face_detection_confidence=self.config.min_face_confidence,
                min_face_presence_confidence=self.config.min_face_confidence,
                # NOTE: the face landmarker names this min_tracking_confidence
                # (unlike the hand landmarker's min_tracking_confidence, which has
                # the same name but is documented separately).
                min_tracking_confidence=self.config.min_face_confidence,
                output_face_blendshapes=self.config.with_blendshapes,
                output_facial_transformation_matrixes=self.config.with_transform,
            )
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
            self._mp = mp
            self._last_ts = 0
            return True
        except Exception as exc:  # pragma: no cover
            self.load_error = f"Could not initialise the face model: {exc}"
            log.exception("face landmarker init failed")
            return False

    def process(self, rgb, timestamp_ms: int) -> FaceObservation | None:
        if self._landmarker is None:
            return None
        ts = int(timestamp_ms)
        if ts <= self._last_ts:
            ts = self._last_ts + 1
        self._last_ts = ts
        t0 = time.perf_counter()
        try:
            image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
            result = self._landmarker.detect_for_video(image, ts)
        except Exception:  # pragma: no cover
            log.exception("face inference failed")
            return None
        finally:
            self.inference_ms = (time.perf_counter() - t0) * 1000.0

        if not result.face_landmarks:
            return None
        marks = result.face_landmarks[0]
        blends: dict[str, float] = {}
        if result.face_blendshapes:
            for cat in result.face_blendshapes[0]:
                blends[cat.category_name] = float(cat.score)
        matrix = None
        if result.facial_transformation_matrixes:
            m = result.facial_transformation_matrixes[0]
            try:
                matrix = tuple(float(v) for v in (m.flatten() if hasattr(m, "flatten") else m))
            except Exception:
                matrix = None
        score = 0.0
        if result.face_blendshapes and blends:
            score = 1.0 - blends.get("_neutral", 0.0)
        return FaceObservation(
            landmarks=tuple(Landmark(float(p.x), float(p.y), float(p.z)) for p in marks),
            score=score or 1.0,
            transform=matrix,
            blendshapes=blends,
        )

    def close(self) -> None:
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:  # pragma: no cover
                pass
            self._landmarker = None
