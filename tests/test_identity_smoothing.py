"""Hand identity persistence and cursor smoothing behaviour."""

from __future__ import annotations

import math

import pytest

from airpoint.cursor.smoothing import CursorSmoother, Kalman1D, OneEuroFilter
from airpoint.tracking.hand_identity import HandIdentityTracker
from tests.synthetic import make_hand, shift_hand


def test_track_ids_persist_across_frames():
    tracker = HandIdentityTracker()
    hand = make_hand("Right")
    first = tracker.update([hand])[0]
    tid = first.track_id
    assert tid is not None
    moved = shift_hand(hand, 0.01, 0.005)
    second = tracker.update([moved])[0]
    assert second.track_id == tid


def test_ids_survive_a_single_mislabelled_frame():
    tracker = HandIdentityTracker()
    right = make_hand("Right", (0.6, 0.5))
    tracker.update([right])
    original = right.track_id
    mislabelled = make_hand("Left", (0.61, 0.5))
    tracker.update([mislabelled])
    # the existing track was matched by position despite the label flip
    assert mislabelled.track_id == original


def test_two_hands_get_distinct_ids():
    tracker = HandIdentityTracker()
    hands = tracker.update([make_hand("Right", (0.65, 0.5)), make_hand("Left", (0.3, 0.5))])
    ids = {h.track_id for h in hands}
    assert len(ids) == 2


def test_track_expires_after_missed_frames():
    tracker = HandIdentityTracker(max_missed=2)
    tracker.update([make_hand("Right")])
    for _ in range(4):
        tracker.update([])
    assert tracker.droids() == 0


def test_new_hand_far_away_gets_new_id():
    tracker = HandIdentityTracker()
    tracker.update([make_hand("Right", (0.2, 0.2))])
    other = tracker.update([make_hand("Right", (0.8, 0.8))])[0]
    assert other.track_id == 2


def test_one_euro_converges_and_reduces_jitter():
    f = OneEuroFilter(min_cutoff=1.0, beta=0.0)
    t = 0.0
    out = []
    for i in range(120):
        t += 1 / 60
        noisy = 100.0 + (1.5 if i % 2 else -1.5)
        out.append(f(noisy, t))
    tail = out[-40:]
    spread = max(tail) - min(tail)
    assert spread < 3.0
    assert abs(sum(tail) / len(tail) - 100.0) < 1.5


def test_one_euro_follows_large_step():
    f = OneEuroFilter(min_cutoff=1.0, beta=0.2)
    t = 0.0
    for _ in range(60):
        t += 1 / 60
        f(0.0, t)
    for _ in range(40):
        t += 1 / 60
        value = f(500.0, t)
    assert value > 400


def test_landmark_noise_does_not_shake_a_still_pointer():
    """Noise spikes used to unlock the filter's fast path, so a still hand left
    the pointer shimmering by ~11 px instead of sitting on the target."""
    import random

    random.seed(11)
    s = CursorSmoother(min_cutoff=1.1, beta=0.045)
    xs = []
    for i in range(140):
        x, _ = s.filter(1000.0 + random.gauss(0.0, 5.0), 500.0, i / 30.0)
        if i > 25:
            xs.append(x)
    assert max(xs) - min(xs) < 9.0


def test_kalman_tracks_ramp():
    k = Kalman1D(process_noise=20.0, measure_noise=2.0)
    out = 0.0
    for i in range(100):
        out = k.update(i * 2.0, 1 / 60)
    assert out > 150
    assert abs(out - 198) < 40


def test_cursor_smoother_passes_through_monotone_motion():
    s = CursorSmoother(min_cutoff=1.5, beta=0.1)
    t = 0.0
    y = 0.0
    for i in range(90):
        t += 1 / 60
        x, y = s.filter(i * 4.0, i * 2.0, t)
    assert x > 250 and y > 120


def test_tremor_gate_freezes_subthreshold_motion():
    s = CursorSmoother(tremor=3.0)
    s.filter(100.0, 100.0, 0.0)
    ox, oy = s.filter(101.0, 101.0, 1 / 60)
    assert (ox, oy) == (100.0, 100.0)


def test_smoother_reset_restores_first_sample():
    s = CursorSmoother()
    for i in range(20):
        s.filter(i * 10.0, i * 10.0, i / 60)
    s.reset()
    x, y = s.filter(500.0, 500.0, 1.0)
    assert x == pytest.approx(500.0)
    assert y == pytest.approx(500.0)


def test_distance_metric_is_symmetric():
    a = (0.2, 0.3)
    b = (0.7, 0.6)
    assert math.isclose(
        math.dist(a, b), math.hypot(b[0] - a[0], b[1] - a[1]), rel_tol=1e-9
    )
