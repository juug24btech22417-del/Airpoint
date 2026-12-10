"""Head pose: matrix decomposition, neutral calibration, dead zones, head gestures."""

from __future__ import annotations

import pytest

from airpoint.tracking.head_pose import (
    DriftCompensator,
    HeadControl,
    HeadOscillationDetector,
    HeadPoseEstimator,
    euler_from_matrix,
)
from tests.synthetic import make_face, rotation_matrix


@pytest.mark.parametrize(
    "yaw,pitch,roll",
    [(0, 0, 0), (20, 0, 0), (0, 15, 0), (0, 0, 10), (15, -10, 5), (-25, 12, -8)],
)
def test_euler_roundtrip(yaw, pitch, roll):
    m = rotation_matrix(yaw, pitch, roll)
    gy, gp, gr = euler_from_matrix(m)
    assert gy == pytest.approx(yaw, abs=0.6)
    assert gp == pytest.approx(pitch, abs=0.6)
    assert gr == pytest.approx(roll, abs=0.6)


def test_euler_rejects_short_matrix():
    assert euler_from_matrix((1.0, 0.0, 0.0)) == (0.0, 0.0, 0.0)


def test_estimator_uses_matrix_and_smooths():
    est = HeadPoseEstimator(smoothing=0.5)
    first = est.estimate(make_face(yaw=10))
    assert first is not None
    assert first.yaw == pytest.approx(10, abs=0.5)
    assert first.source == "matrix"
    second = est.estimate(make_face(yaw=30))
    assert 10 < second.yaw < 30  # smoothed toward the new value, not jumping


def test_estimator_returns_none_without_face():
    est = HeadPoseEstimator()
    assert est.estimate(None) is None


def test_neutral_calibration_and_relative_offset():
    est = HeadPoseEstimator(smoothing=0.0)
    est.calibrate_neutral([(5.0, 2.0, 0.0), (6.0, 3.0, 0.0)])
    pose = est.estimate(make_face(yaw=25, pitch=10))
    dx, dy = est.relative(pose)
    assert dx == pytest.approx(25 - 5.5, abs=1.0)
    assert dy == pytest.approx(10 - 2.5, abs=1.0)


def test_neutral_calibration_requires_samples():
    with pytest.raises(ValueError):
        HeadPoseEstimator().calibrate_neutral([])


def test_head_control_dead_zone_and_scaling():
    c = HeadControl(yaw_range=20, pitch_range=20, dead_zone=0.1)
    assert c.axis(0.5, 20) == 0.0        # 0.025 of range -> inside dead zone
    assert c.axis(10, 20) > 0.4
    assert c.axis(-10, 20) < -0.4


def test_head_control_absolute_centres_on_neutral():
    c = HeadControl(yaw_range=20, pitch_range=20)
    assert c.absolute_target(0.0, 0.0) == pytest.approx((0.5, 0.5))
    x, y = c.absolute_target(20.0, -20.0)
    assert x == pytest.approx(1.0, abs=0.01)
    assert y == pytest.approx(0.0, abs=0.01)


def test_head_control_relative_velocity_sign_and_limits():
    c = HeadControl(yaw_range=20, pitch_range=20, max_speed=1000)
    vx, _ = c.relative_velocity(20.0, 0.0)
    assert vx == pytest.approx(1000, abs=1)
    vx2, _ = c.relative_velocity(-20.0, 0.0)
    assert vx2 == pytest.approx(-1000, abs=1)


def test_head_control_invert():
    c = HeadControl(yaw_range=20, pitch_range=20, invert_x=True)
    x, _ = c.absolute_target(20.0, 0.0)
    assert x == pytest.approx(0.0, abs=0.01)


def test_drift_compensation_moves_neutral_slowly_when_still():
    d = DriftCompensator(rate=0.5, max_offset=2.0)
    neutral = (0.0, 0.0, 0.0)
    for _ in range(10):
        new = d.update(1.0, 1.0, neutral)
    assert new[0] > 0.0
    assert new[0] <= 2.0


def test_drift_compensation_ignores_large_motion():
    d = DriftCompensator(rate=0.5, max_offset=2.0)
    before = d.update(10.0, 10.0, (0.0, 0.0, 0.0))
    assert before == (0.0, 0.0, 0.0)


def test_nod_detected_from_vertical_reversal():
    det = HeadOscillationDetector(amplitude=6, window_ms=1200, min_travel=10)
    results = []
    for i, pitch in enumerate([0, 6, 14, 20, 12, 2, -6, -12]):
        results.append(det.push(i * 120.0, 0.5, pitch))
    assert "nod" in results


def test_shake_detected_from_horizontal_reversal():
    det = HeadOscillationDetector(amplitude=6, window_ms=1200, min_travel=10)
    results = []
    for i, yaw in enumerate([0, 8, 16, 24, 14, 2, -8, -16]):
        results.append(det.push(i * 120.0, yaw, 0.5))
    assert "shake" in results


def test_slow_small_movement_is_not_a_head_gesture():
    det = HeadOscillationDetector(min_travel=12)
    for i in range(12):
        assert det.push(i * 100.0, 0.5 * ((-1) ** i), 0.3) is None
