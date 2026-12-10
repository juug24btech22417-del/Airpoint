"""Head pose estimation and head-driven cursor control.

Pose comes from MediaPipe's facial transformation matrix when available (the
most stable source) and falls back to a generic-model solvePnP on six facial
landmarks. Angles are reported in degrees and are only meaningful relative to a
calibrated neutral pose - they are not absolute anatomical angles, and this is
not eye tracking.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from airpoint.core.types import FaceObservation, Landmark, clamp


@dataclass(frozen=True, slots=True)
class HeadPose:
    yaw: float
    pitch: float
    roll: float
    confidence: float = 1.0
    source: str = "matrix"

    def as_tuple(self) -> tuple[float, float, float]:
        return (self.yaw, self.pitch, self.roll)


def euler_from_matrix(m: tuple[float, ...] | list[float]) -> tuple[float, float, float]:
    """Decompose a 4x4 row-major rotation into (yaw, pitch, roll) degrees.

    Uses the R = Ry(yaw) * Rx(pitch) * Rz(roll) convention, which matches the
    canonical face model MediaPipe aligns to the camera.
    """
    if len(m) < 16:
        return (0.0, 0.0, 0.0)
    r00, r01, r02 = m[0], m[1], m[2]
    r10, r11, r12 = m[4], m[5], m[6]
    r20, r21, r22 = m[8], m[9], m[10]

    pitch = math.degrees(math.asin(clamp(-r12, -1.0, 1.0)))
    yaw = math.degrees(math.atan2(r02, r22))
    roll = math.degrees(math.atan2(r10, r11))
    return (yaw, pitch, roll)


# Generic 3D face model (millimetres) for the six-point solvePnP fallback.
_MODEL_POINTS = [
    (0.0, 0.0, 0.0),            # 1  nose tip
    (0.0, -63.6, -12.5),        # 152 chin
    (-43.3, 32.7, -26.0),       # 33 left eye outer
    (43.3, 32.7, -26.0),        # 263 right eye outer
    (-28.9, -28.9, -24.1),      # 61 left mouth corner
    (28.9, -28.9, -24.1),       # 291 right mouth corner
]
_LANDMARK_IDS = (1, 152, 33, 263, 61, 291)


def pose_from_landmarks(face: FaceObservation, width: int = 640, height: int = 480) -> HeadPose:
    """solvePnP fallback. Returns zero pose if OpenCV is unavailable."""
    try:
        import cv2
        import numpy as np
    except Exception:  # pragma: no cover - optional path
        return HeadPose(0.0, 0.0, 0.0, face.score, source="unavailable")

    ids = _LANDMARK_IDS
    if len(face.landmarks) <= max(ids):
        return HeadPose(0.0, 0.0, 0.0, face.score, source="insufficient")

    image_points = []
    for i in ids:
        lm = face.landmarks[i]
        image_points.append([lm.x * width, lm.y * height])
    np_img = np.array(image_points, dtype=np.float64)
    np_model = np.array(_MODEL_POINTS, dtype=np.float64)
    focal = float(width)
    cam = np.array(
        [[focal, 0, width / 2.0], [0, focal, height / 2.0], [0, 0, 1]], dtype=np.float64
    )
    dist = np.zeros((4, 1), dtype=np.float64)
    ok, rvec, _tvec = cv2.solvePnP(
        np_model, np_img, cam, dist, flags=cv2.SOLVEPNP_ITERATIVE
    )
    if not ok:
        return HeadPose(0.0, 0.0, 0.0, face.score, source="solvepnp-failed")
    rmat, _ = cv2.Rodrigues(rvec)
    m = [
        rmat[0][0], rmat[0][1], rmat[0][2], 0.0,
        rmat[1][0], rmat[1][1], rmat[1][2], 0.0,
        rmat[2][0], rmat[2][1], rmat[2][2], 0.0,
        0.0, 0.0, 0.0, 1.0,
    ]
    yaw, pitch, roll = euler_from_matrix(m)
    return HeadPose(yaw, pitch, roll, face.score, source="solvepnp")


class HeadPoseEstimator:
    """Turns face observations into a smoothed pose with neutral calibration."""

    def __init__(self, smoothing: float = 0.35) -> None:
        self.smoothing = clamp(smoothing, 0.0, 0.95)
        self.neutral = (0.0, 0.0, 0.0)
        self._smoothed: tuple[float, float, float] | None = None

    def estimate(self, face: FaceObservation | None) -> HeadPose | None:
        if face is None:
            self._smoothed = None
            return None
        if face.transform and len(face.transform) >= 16:
            yaw, pitch, roll = euler_from_matrix(face.transform)
            src = "matrix"
        else:
            pose = pose_from_landmarks(face)
            yaw, pitch, roll = pose.yaw, pose.pitch, pose.roll
            src = pose.source

        if self._smoothed is None:
            self._smoothed = (yaw, pitch, roll)
        else:
            a = 1.0 - self.smoothing
            sx, sp, sr = self._smoothed
            yaw = sx + a * (yaw - sx)
            pitch = sp + a * (pitch - sp)
            roll = sr + a * (roll - sr)
            self._smoothed = (yaw, pitch, roll)
        return HeadPose(yaw, pitch, roll, face.score, src)

    def calibrate_neutral(self, samples: list[tuple[float, float, float]]) -> tuple[float, float, float]:
        if not samples:
            raise ValueError("neutral calibration needs at least one sample")
        n = len(samples)
        self.neutral = (
            sum(s[0] for s in samples) / n,
            sum(s[1] for s in samples) / n,
            sum(s[2] for s in samples) / n,
        )
        return self.neutral

    def relative(self, pose: HeadPose) -> tuple[float, float]:
        """Neutral-relative (yaw, pitch) offsets in degrees."""
        return (pose.yaw - self.neutral[0], pose.pitch - self.neutral[1])


@dataclass(slots=True)
class HeadControl:
    """Maps neutral-relative head pose to a normalized cursor delta or position.

    absolute mode: offsets within +/- range map onto the full screen.
    relative mode: offsets drive a velocity, so small head movements cover large
                    screens and returning to neutral stops the pointer.
    """

    mode: str = "absolute"                       # "absolute" | "relative"
    yaw_range: float = 18.0                      # degrees for full sweep
    pitch_range: float = 14.0
    dead_zone: float = 0.06                      # fraction of range
    sensitivity: float = 1.0
    max_speed: float = 1400.0                    # px/s in relative mode
    invert_x: bool = False
    invert_y: bool = False

    def axis(self, offset: float, span: float) -> float:
        """Normalize an angular offset to -1..1 with a dead zone."""
        if span <= 1e-6:
            return 0.0
        v = clamp(offset / span, -1.0, 1.0)
        if abs(v) < self.dead_zone:
            return 0.0
        # Re-scale outside the dead zone so motion starts smoothly at its edge.
        sign = 1.0 if v > 0 else -1.0
        return sign * (abs(v) - self.dead_zone) / (1.0 - self.dead_zone)

    def absolute_target(self, dx: float, dy: float) -> tuple[float, float]:
        """Position in 0..1 screen space (0.5 = centred / neutral)."""
        nx = self.axis(dx, self.yaw_range) * self.sensitivity
        ny = self.axis(dy, self.pitch_range) * self.sensitivity
        if self.invert_x:
            nx = -nx
        if self.invert_y:
            ny = -ny
        return (clamp(0.5 + nx * 0.5, 0.0, 1.0), clamp(0.5 + ny * 0.5, 0.0, 1.0))

    def relative_velocity(self, dx: float, dy: float) -> tuple[float, float]:
        """Pixels per second implied by the current head offset."""
        nx = self.axis(dx, self.yaw_range) * self.sensitivity
        ny = self.axis(dy, self.pitch_range) * self.sensitivity
        if self.invert_x:
            nx = -nx
        if self.invert_y:
            ny = -ny
        return (nx * self.max_speed, ny * self.max_speed)


class HeadOscillationDetector:
    """Detects deliberate nods and shakes from yaw/pitch sign changes.

    Ordinary listening/reading head movement is slow and small; a deliberate
    nod is a fast reversal with amplitude. Both conditions must hold.
    """

    def __init__(self, amplitude: float = 6.0, window_ms: float = 1200.0, min_travel: float = 12.0) -> None:
        self.amplitude = amplitude
        self.window_ms = window_ms
        self.min_travel = min_travel
        self._history: list[tuple[float, float, float]] = []  # (t, yaw, pitch)

    def push(self, t_ms: float, yaw: float, pitch: float) -> str | None:
        self._history.append((t_ms, yaw, pitch))
        cutoff = t_ms - self.window_ms
        self._history = [h for h in self._history if h[0] >= cutoff]
        if len(self._history) < 3:
            return None
        ys = [h[1] for h in self._history]
        ps = [h[2] for h in self._history]
        yaw_travel = max(ys) - min(ys)
        pitch_travel = max(ps) - min(ps)
        if pitch_travel >= self.min_travel and pitch_travel > yaw_travel * 1.4 and _sign_changes(ps) >= 1:
            self._history.clear()
            return "nod"
        if yaw_travel >= self.min_travel and yaw_travel > pitch_travel * 1.4 and _sign_changes(ys) >= 1:
            self._history.clear()
            return "shake"
        return None


def _sign_changes(values: list[float]) -> int:
    changes = 0
    for a, b in zip(values, values[1:]):
        if a == 0 or b == 0:
            continue
        if (a > 0) != (b > 0):
            changes += 1
    return changes


@dataclass(slots=True)
class DriftCompensator:
    """Slowly re-centres the neutral pose when the user holds still.

    Prevents the "cursor creeps to the edge" failure of long head sessions
    without stealing intentional motion: only adjusts while the pose is inside a
    small band around neutral for a sustained period.
    """

    rate: float = 0.002
    max_offset: float = 3.0
    _accum: tuple[float, float] = (0.0, 0.0)

    def update(self, dx: float, dy: float, neutral: tuple[float, float, float]) -> tuple[float, float, float]:
        if abs(dx) < self.max_offset and abs(dy) < self.max_offset:
            ax, ay = self._accum
            ax = max(-self.max_offset, min(self.max_offset, ax + dx * self.rate))
            ay = max(-self.max_offset, min(self.max_offset, ay + dy * self.rate))
            self._accum = (ax, ay)
        else:
            self._accum = (0.0, 0.0)
        ax, ay = self._accum
        return (neutral[0] + ax, neutral[1] + ay, neutral[2])

    def reset(self) -> None:
        self._accum = (0.0, 0.0)
