"""Integration test against the real MediaPipe models (skipped if not present).

This is the check that catches model option/API drift between MediaPipe releases.
It does not assert detections - a blank frame has none - only that loading and
one inference pass work through the exact code paths the app uses.
"""

from __future__ import annotations

import numpy as np
import pytest

from airpoint.tracking.model_assets import model_ready

mediapipe = pytest.importorskip("mediapipe")

needs_hand = pytest.mark.skipif(
    not model_ready("hand_landmarker.task"), reason="hand model not downloaded"
)
needs_face = pytest.mark.skipif(
    not model_ready("face_landmarker.task"), reason="face model not downloaded"
)


@needs_hand
def test_hand_landmarker_loads_and_runs():
    from airpoint.tracking.hand_tracker import HandTracker

    tracker = HandTracker()
    assert tracker.load(), tracker.load_error
    try:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        hands = tracker.process(frame, 0)
        assert isinstance(hands, list)
        # a second, later timestamp must also be accepted (video mode)
        assert tracker.process(frame, 33) == []
        assert tracker.inference_ms > 0
    finally:
        tracker.close()


@needs_face
def test_face_landmarker_loads_and_runs():
    from airpoint.tracking.face_tracker import FaceTracker

    tracker = FaceTracker()
    assert tracker.load(), tracker.load_error
    try:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        face = tracker.process(frame, 0)
        assert face is None or len(face.landmarks) > 0
        assert tracker.inference_ms > 0
    finally:
        tracker.close()


@needs_hand
@needs_face
def test_mediapipe_backend_runs_both_models():
    from airpoint.tracking.backend import MediaPipeBackend, MediaPipeBackendConfig

    backend = MediaPipeBackend(MediaPipeBackendConfig(enable_hands=True, enable_face=True))
    assert backend.load(), backend.error
    try:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        result = backend.process(frame, 0)
        assert result.frame_id == 1
        assert result.hands == []
    finally:
        backend.close()
