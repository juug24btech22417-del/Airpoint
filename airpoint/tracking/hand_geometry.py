"""Normalized hand geometry: every measurement is scaled by palm size.

MediaPipe returns landmarks normalized by image width (x) and height (y). Those
units are anisotropic, so any distance computed directly in them is distorted by
frame aspect ratio. All geometry here converts to *height units*
(``x * aspect, y``) before measuring, which makes the same gesture produce the
same ratios at 4:3, 16:9 and 9:16, and at any camera distance or hand size.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from airpoint.core.types import (
    FINGER_JOINTS,
    INDEX_MCP,
    INDEX_PIP,
    INDEX_TIP,
    MIDDLE_MCP,
    MIDDLE_PIP,
    MIDDLE_TIP,
    PINKY_MCP,
    PINKY_TIP,
    RING_MCP,
    THUMB_IP,
    THUMB_MCP,
    THUMB_TIP,
    HandObservation,
    Landmark,
)

Point = tuple[float, float]


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _angle(a: Point, b: Point, c: Point) -> float:
    """Angle ABC in degrees (180 = fully straight)."""
    bax, bay = a[0] - b[0], a[1] - b[1]
    bcx, bcy = c[0] - b[0], c[1] - b[1]
    na = math.hypot(bax, bay)
    nc = math.hypot(bcx, bcy)
    if na < 1e-9 or nc < 1e-9:
        return 0.0
    cosv = max(-1.0, min(1.0, (bax * bcx + bay * bcy) / (na * nc)))
    return math.degrees(math.acos(cosv))


@dataclass(frozen=True, slots=True)
class FingerState:
    name: str
    extended: bool
    straightness: float  # angle at PIP, degrees
    reach: float         # tip distance from wrist / palm scale
    curled: bool


@dataclass(frozen=True, slots=True)
class HandMetrics:
    """Palm-normalized measurements for one hand in one frame."""

    handedness: HandObservation
    aspect: float
    scale: float
    points: tuple[Point, ...]
    palm_center: Point           # normalized image coords (0..1)
    fingers: dict[str, FingerState]
    thumb_index_ratio: float     # thumb tip <-> index tip distance / palm scale
    thumb_middle_ratio: float
    index_middle_ratio: float
    thumb_pinky_ratio: float
    roll_deg: float              # palm roll relative to image up-axis
    facing_camera: bool
    confidence: float

    # -- convenience -----------------------------------------------------
    def extended_count(self) -> int:
        return sum(1 for f in self.fingers.values() if f.extended)

    @property
    def is_open_palm(self) -> bool:
        return (
            self.fingers["index"].extended
            and self.fingers["middle"].extended
            and self.fingers["ring"].extended
            and self.fingers["pinky"].extended
        )

    @property
    def is_fist(self) -> bool:
        return not any(f.extended for f in self.fingers.values())

    @property
    def is_point(self) -> bool:
        f = self.fingers
        return f["index"].extended and not f["middle"].extended and not f["ring"].extended and not f["pinky"].extended

    @property
    def is_two_finger(self) -> bool:
        f = self.fingers
        return f["index"].extended and f["middle"].extended and not f["ring"].extended and not f["pinky"].extended


# Thresholds are ratios over palm scale; they are intentionally loose here and
# tightened per-user by calibration (PinchCalibration stores per-user values).
PINCH_CLOSED = 0.30
PINCH_OPEN = 0.48
STRAIGHT_ANGLE = 155.0
EXTEND_REACH_MARGIN = 1.10


def _palm_scale(pts: tuple[Point, ...]) -> float:
    """Robust palm size: mean of wrist->middle-MCP and index->pinky MCP spans."""
    length = _dist(pts[0], pts[MIDDLE_MCP])
    width = _dist(pts[INDEX_MCP], pts[PINKY_MCP])
    scale = 0.5 * (length + width)
    if scale < 1e-6:  # degenerate / collapsed landmarks: fall back to bounding box
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        scale = max(max(xs) - min(xs), max(ys) - min(ys), 1e-4)
    return scale


def compute_metrics(obs: HandObservation, aspect: float = 16 / 9) -> HandMetrics:
    """Compute palm-normalized geometry for one hand observation."""
    aspect = float(aspect) if aspect > 0 else 16 / 9
    pts: tuple[Point, ...] = tuple((lm.x * aspect, lm.y) for lm in obs.landmarks)
    scale = _palm_scale(pts)

    fingers: dict[str, FingerState] = {}
    for name, (mcp_i, pip_i, dip_i, tip_i) in FINGER_JOINTS.items():
        mcp, pip, dip, tip = pts[mcp_i], pts[pip_i], pts[dip_i], pts[tip_i]
        straight = 0.5 * (_angle(mcp, pip, tip) + _angle(pip, dip, tip))
        reach = _dist(pts[0], tip) / scale
        pip_reach = _dist(pts[0], pip) / scale
        if name == "thumb":
            # Thumb is mounted sideways: use separation from the index MCP plus
            # straightness rather than wrist reach.
            spread = _dist(tip, pts[INDEX_MCP]) / scale
            extended = spread > 0.55 and straight > 120.0
            reach = spread
            pip_reach = _dist(pip, pts[INDEX_MCP]) / scale
        else:
            extended = straight > STRAIGHT_ANGLE and reach > pip_reach * EXTEND_REACH_MARGIN
        fingers[name] = FingerState(
            name=name,
            extended=bool(extended),
            straightness=round(straight, 2),
            reach=round(reach, 3),
            curled=straight < 120.0,
        )

    wrist = pts[0]
    middle = pts[MIDDLE_MCP]
    palm_center_h = ((wrist[0] + middle[0]) * 0.5, (wrist[1] + middle[1]) * 0.5)
    # palm_center reported back in normalized image space for UI overlay use
    palm_center = (palm_center_h[0] / aspect, palm_center_h[1])

    # Roll: angle of wrist->middle MCP vector vs. image up (0 deg = fingers up).
    dx = middle[0] - wrist[0]
    dy = middle[1] - wrist[1]
    roll = math.degrees(math.atan2(dx, -dy))
    if obs.handedness.value == "Left":
        # Mirror the sign so both hands read "rotated clockwise" the same way
        # when rotated the same physical direction in the mirrored preview.
        roll = -roll

    # Palm facing: signed area of the (wrist, index MCP, pinky MCP) triangle in
    # the 3D-ish coordinate frame. MediaPipe z grows away from the camera.
    z_thumb = obs.landmarks[THUMB_TIP].z
    z_pinky = obs.landmarks[PINKY_TIP].z
    z_index = obs.landmarks[INDEX_TIP].z
    facing_camera = (z_thumb + z_pinky + z_index) / 3.0 < obs.landmarks[0].z

    return HandMetrics(
        handedness=obs,
        aspect=aspect,
        scale=scale,
        points=pts,
        palm_center=palm_center,
        fingers=fingers,
        thumb_index_ratio=_dist(pts[THUMB_TIP], pts[INDEX_TIP]) / scale,
        thumb_middle_ratio=_dist(pts[THUMB_TIP], pts[MIDDLE_TIP]) / scale,
        index_middle_ratio=_dist(pts[INDEX_TIP], pts[MIDDLE_TIP]) / scale,
        thumb_pinky_ratio=_dist(pts[THUMB_TIP], pts[PINKY_TIP]) / scale,
        roll_deg=roll,
        facing_camera=bool(facing_camera),
        confidence=float(obs.score),
    )


def pinch_ratio(metrics: HandMetrics, finger: str = "index") -> float:
    return metrics.thumb_index_ratio if finger == "index" else metrics.thumb_middle_ratio


class PinchDetector:
    """Hysteresis pinch detector.

    A pinch becomes active only below ``close`` and stays active until the ratio
    rises above ``open``. This prevents click chatter when the ratio hovers at a
    threshold, which is the single most common cause of accidental multi-clicks.
    """

    def __init__(self, close: float = PINCH_CLOSED, open: float = PINCH_OPEN) -> None:
        if open <= close:
            raise ValueError("open threshold must exceed close threshold")
        self.close = close
        self.open = open
        self._active = False
        self._progress = 0.0

    @property
    def active(self) -> bool:
        return self._active

    @property
    def progress(self) -> float:
        """0 at the open threshold, 1 at fully closed - useful for UI display."""
        return self._progress

    def update(self, ratio: float) -> bool:
        if self._active:
            if ratio >= self.open:
                self._active = False
        elif ratio <= self.close:
            self._active = True
        span = max(1e-6, self.open - self.close)
        self._progress = max(0.0, min(1.0, (self.open - ratio) / span))
        return self._active

    def reset(self) -> None:
        self._active = False
        self._progress = 0.0


def landmarks_to_points(landmarks: tuple[Landmark, ...], aspect: float) -> list[tuple[float, float]]:
    return [(lm.x * aspect, lm.y) for lm in landmarks]
