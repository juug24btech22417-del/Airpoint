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


def test_pinch_release_is_relative_to_how_hard_the_hand_pinched():
    """Requiring a fixed 0.48 to release made a relaxed pinch stay pressed, which
    left the pointer dragging after the hand had clearly let go."""
    det = PinchDetector(close=0.30, open=0.48)
    assert det.update(0.6) is False
    assert det.update(0.25) is False  # first frame only arms the confirmation
    assert det.update(0.25) is True
    assert det.release_threshold < 0.48
    # Half-opening the fingers must not end a press that is still intended: a
    # wrist turn during a drag moves this ratio by more than that.
    for ratio in (0.36, 0.38, 0.39):
        assert det.update(ratio) is True
    assert det.active is True
    # A clear, sustained opening does release.
    assert det.update(0.45) is True
    assert det.update(0.45) is True
    assert det.update(0.45) is False


def test_pinch_stays_active_between_close_and_release_threshold():
    det = PinchDetector(close=0.30, open=0.48)
    det.update(0.25)
    det.update(0.25)
    assert det.update(0.32) is True
    assert det.update(0.33) is True
    assert det.active is True


def test_single_frame_pinch_dip_does_not_activate():
    det = PinchDetector(close=0.30, open=0.48)
    assert det.update(0.20) is False
    assert det.update(0.60) is False
    assert det.active is False


def test_pinch_confirmation_is_configurable():
    det = PinchDetector(close=0.30, open=0.48, confirm_frames=3)
    assert det.update(0.20) is False
    assert det.update(0.20) is False
    assert det.update(0.20) is True


def test_safe_pinch_thresholds_clamp_loose_values():
    from airpoint.tracking.hand_geometry import safe_pinch_thresholds

    close, open_ = safe_pinch_thresholds(0.62, 0.80)
    assert close <= 0.34
    assert open_ > close
    close, open_ = safe_pinch_thresholds(0.30, 0.32)  # gap too small
    assert open_ >= close + 0.12
    close, open_ = safe_pinch_thresholds(-5, 0)  # nonsense input
    assert 0 < close < open_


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
