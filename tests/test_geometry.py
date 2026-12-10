"""Hand geometry: isotropy, scale invariance, pose classification, pinch hysteresis."""

from __future__ import annotations

import pytest

from airpoint.tracking.hand_geometry import (
    PinchDetector,
    compute_metrics,
)
from tests.synthetic import make_hand


def test_aspect_ratio_does_not_change_measurements():
    hand = make_hand(aspect=16 / 9)
    wide = compute_metrics(hand, aspect=16 / 9)
    # same hand captured in a square frame must yield the same palm scale
    square_hand = make_hand(aspect=1.0)
    square = compute_metrics(square_hand, aspect=1.0)
    assert wide.scale == pytest.approx(square.scale, rel=0.12)


def test_measurements_are_scale_invariant():
    small = compute_metrics(make_hand(size=0.7), aspect=16 / 9)
    large = compute_metrics(make_hand(size=1.5), aspect=16 / 9)
    assert small.thumb_index_ratio == pytest.approx(large.thumb_index_ratio, abs=0.05)
    assert small.thumb_middle_ratio == pytest.approx(large.thumb_middle_ratio, abs=0.06)
    assert small.scale < large.scale


def test_open_palm_detected():
    m = compute_metrics(make_hand(extended=("index", "middle", "ring", "pinky"), thumb_extended=True))
    assert m.is_open_palm
    assert not m.is_fist
    assert m.extended_count() >= 4


def test_fist_detected():
    m = compute_metrics(make_hand(extended=(), thumb_extended=False))
    assert m.is_fist
    assert not m.is_open_palm


def test_point_detected_with_only_index_extended():
    m = compute_metrics(make_hand(extended=("index",), thumb_extended=False))
    assert m.is_point
    assert not m.is_two_finger


def test_two_finger_detected():
    m = compute_metrics(make_hand(extended=("index", "middle"), thumb_extended=False))
    assert m.is_two_finger
    assert not m.is_point


def test_pinch_ratio_reflects_thumb_index_gap():
    far = compute_metrics(make_hand(pinch_index=0.75))
    near = compute_metrics(make_hand(pinch_index=0.10))
    assert near.thumb_index_ratio < far.thumb_index_ratio
    assert near.thumb_index_ratio < 0.30


def test_middle_pinch_ratio_independent_of_index():
    a = compute_metrics(make_hand(pinch_middle=0.10))
    assert a.thumb_middle_ratio < 0.30


def test_pinch_hysteresis_requires_release_above_open_threshold():
    det = PinchDetector(close=0.30, open=0.48)
    assert det.update(0.6) is False
    assert det.update(0.25) is True
    # Between close and open: must stay active (no chatter).
    assert det.update(0.40) is True
    assert det.update(0.47) is True
    assert det.update(0.55) is False


def test_pinch_detector_progress_tracks_closure():
    det = PinchDetector(close=0.30, open=0.50)
    det.update(0.50)
    assert det.progress == pytest.approx(0.0, abs=0.01)
    det.update(0.30)
    assert det.progress == pytest.approx(1.0, abs=0.01)


def test_pinch_detector_rejects_invalid_thresholds():
    with pytest.raises(ValueError):
        PinchDetector(close=0.5, open=0.4)


def test_roll_reported_and_rotation_changes_it():
    upright = compute_metrics(make_hand(roll=0.0))
    turned = compute_metrics(make_hand(roll=35.0))
    assert abs(upright.roll_deg) < 10
    assert turned.roll_deg > 20


def test_degenerate_landmarks_do_not_raise():
    hand = make_hand()
    collapsed = type(hand)(
        handedness=hand.handedness,
        score=hand.score,
        landmarks=tuple(type(lm)(0.5, 0.5, 0.0) for lm in hand.landmarks),
    )
    m = compute_metrics(collapsed)
    assert m.scale > 0
    assert m.is_fist  # nothing can be extended in a collapsed set
