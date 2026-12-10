"""Tracking backend protocol and the composite MediaPipe implementation."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from airpoint.core.types import TrackingResult
from airpoint.tracking.face_tracker import FaceTracker, FaceTrackerConfig
from airpoint.tracking.hand_identity import HandIdentityTracker
from airpoint.tracking.hand_tracker import HandTracker, HandTrackerConfig

log = logging.getLogger(__name__)


class TrackingBackend(Protocol):
    """Anything that can turn an RGB frame into a TrackingResult."""

    available: bool
    error: str | None

    def load(self) -> bool: ...
    def process(self, rgb, timestamp_ms: int) -> TrackingResult: ...
    def close(self) -> None: ...


class NullBackend:
    """Backend that reports no detections (used in tests and dry runs)."""

    available = True
    error = None

    def load(self) -> bool:
        return True

    def process(self, rgb, timestamp_ms: int) -> TrackingResult:
        return TrackingResult(timestamp_ms=int(timestamp_ms))

    def close(self) -> None:
        pass


@dataclass
class MediaPipeBackendConfig:
    hands: HandTrackerConfig | None = None
    face: FaceTrackerConfig | None = None
    enable_hands: bool = True
    enable_face: bool = False


class MediaPipeBackend:
    """Runs hand (and optional face) inference for one frame."""

    def __init__(self, config: MediaPipeBackendConfig | None = None) -> None:
        self.config = config or MediaPipeBackendConfig()
        self.hands = HandTracker(self.config.hands or HandTrackerConfig())
        self.face = FaceTracker(self.config.face or FaceTrackerConfig())
        self.identity = HandIdentityTracker()
        self.frame_id = 0
        self.available = False
        self.error: str | None = None

    def load(self) -> bool:
        ok = True
        if self.config.enable_hands:
            ok = self.hands.load()
            if not ok:
                self.error = self.hands.load_error
        if self.config.enable_face:
            face_ok = self.face.load()
            # Face tracking is optional: hands must keep working if the face model
            # is unavailable, but the reason is surfaced in diagnostics.
            if not face_ok:
                log.warning("face tracking unavailable: %s", self.face.load_error)
        self.available = ok
        if not ok:
            self.error = self.hands.load_error
        return ok

    def process(self, rgb, timestamp_ms: int) -> TrackingResult:
        self.frame_id += 1
        hands = []
        if self.config.enable_hands:
            hands = self.hands.process(rgb, timestamp_ms)
            hands = self.identity.update(hands)
        face = None
        if self.config.enable_face and self.face.loaded:
            face = self.face.process(rgb, timestamp_ms)
        return TrackingResult(
            hands=hands,
            face=face,
            timestamp_ms=int(timestamp_ms),
            frame_id=self.frame_id,
        )

    def close(self) -> None:
        self.hands.close()
        self.face.close()
        self.available = False
