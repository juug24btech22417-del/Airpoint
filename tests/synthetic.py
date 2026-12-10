"""Synthetic hand/face landmark builders for tests.

These generate *geometrically consistent* landmark sets so tracking-independent
logic (geometry, gestures, state machines) can be tested without a webcam. They
are a test fixture only - nothing in the application imports this module.
"""

from __future__ import annotations

import math

from airpoint.core.types import FaceObservation, HandObservation, Handedness, Landmark, TrackingResult

# canonical hand in "height units": x to the right, y down, wrist at origin
PALM_LENGTH = 0.17
PALM_WIDTH = 0.14
_MCP = {
    "index": (-0.55, -0.80),
    "middle": (-0.10, -0.90),
    "ring": (0.30, -0.85),
    "pinky": (0.62, -0.72),
}
_FINGER_NAMES = ("index", "middle", "ring", "pinky")
_SEGMENT = (0.34, 0.24, 0.20)  # MCP->PIP, PIP->DIP, DIP->TIP as fractions of PALM_LENGTH


def _rot(x: float, y: float, deg: float) -> tuple[float, float]:
    if not deg:
        return (x, y)
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return (x * c - y * s, x * s + y * c)


def make_hand(
    side: str = "Right",
    centre: tuple[float, float] = (0.5, 0.55),
    size: float = 1.0,
    extended: tuple[str, ...] = ("index", "middle", "ring", "pinky"),
    thumb_extended: bool = True,
    pinch_index: float | None = None,
    pinch_middle: float | None = None,
    roll: float = 0.0,
    aspect: float = 16 / 9,
    score: float = 0.9,
    z: float = -0.02,
) -> HandObservation:
    """Build one hand. ``pinch_index`` is the thumb-index gap / palm scale."""
    L = PALM_LENGTH * size
    W = PALM_WIDTH * size
    pts: list[tuple[float, float]] = [(0.0, 0.0)]  # 0 wrist

    # thumb: 1 CMC, 2 MCP, 3 IP, 4 TIP (unit direction, length scaled by extension)
    thumb_base = (-0.70 * W, -0.35 * L)
    dir_len = math.hypot(-0.55, -0.35)
    unit = (-0.55 / dir_len, -0.35 / dir_len)
    reach = 0.55 * L * (1.0 if thumb_extended else 0.35)
    pts.append(thumb_base)
    for frac in (0.40, 0.70, 1.0):
        pts.append((thumb_base[0] + unit[0] * reach * frac,
                    thumb_base[1] + unit[1] * reach * frac))

    for name in _FINGER_NAMES:
        mx, my = _MCP[name]
        mcp = (mx * W, my * L)
        is_ext = name in extended
        if is_ext:
            s1, s2, s3 = _SEGMENT
            pip = (mcp[0], mcp[1] - s1 * L)
            dip = (mcp[0], mcp[1] - (s1 + s2) * L)
            tip = (mcp[0], mcp[1] - (s1 + s2 + s3) * L)
        else:
            pip = (mcp[0], mcp[1] - 0.30 * L)
            dip = (mcp[0], mcp[1] - 0.16 * L)
            tip = (mcp[0], mcp[1] + 0.04 * L)
        pts.extend([mcp, pip, dip, tip])

    # Optional pinch overrides: place the thumb tip near a target tip.
    scale = 0.5 * (abs(_MCP["middle"][1]) * L + (0.62 + 0.55) * W)
    if pinch_index is not None:
        target = pts[8]
        pts[4] = (target[0] - pinch_index * scale * 0.9, target[1] + pinch_index * scale * 0.45)
    if pinch_middle is not None:
        med = pts[12]
        pts[4] = (med[0] - pinch_middle * scale * 0.9, med[1] + pinch_middle * scale * 0.45)

    rotated = [_rot(x, y, roll) for x, y in pts]
    # centre the palm midpoint on `centre`
    px = (rotated[0][0] + rotated[9][0]) * 0.5
    py = (rotated[0][1] + rotated[9][1]) * 0.5
    tx = centre[0] * aspect
    ty = centre[1]

    landmarks = []
    for i, (x, y) in enumerate(rotated):
        nx = (x - px + tx) / aspect
        ny = y - py + ty
        landmarks.append(Landmark(nx, ny, z + i * 0.0005))

    side_enum = Handedness.LEFT if str(side).lower().startswith("l") else Handedness.RIGHT
    return HandObservation(handedness=side_enum, score=score, landmarks=tuple(landmarks))


def make_both_hands(
    centre_primary: tuple[float, float] = (0.62, 0.55),
    centre_secondary: tuple[float, float] = (0.3, 0.55),
    **kwargs,
) -> list[HandObservation]:
    return [
        make_hand("Right", centre_primary, **kwargs),
        make_hand("Left", centre_secondary, **kwargs),
    ]


def rotation_matrix(yaw: float, pitch: float, roll: float) -> tuple[float, ...]:
    """Row-major 4x4 for R = Ry(yaw) * Rx(pitch) * Rz(roll), degrees."""
    y, p, r = (math.radians(v) for v in (yaw, pitch, roll))
    cy, sy = math.cos(y), math.sin(y)
    cp, sp = math.cos(p), math.sin(p)
    cr, sr = math.cos(r), math.sin(r)
    row0 = (cy * cr + sy * sp * sr, -cy * sr + sy * sp * cr, sy * cp, 0.0)
    row1 = (cp * sr, cp * cr, -sp, 0.0)
    row2 = (-sy * cr + cy * sp * sr, sy * sr + cy * sp * cr, cy * cp, 0.0)
    return (*row0, *row1, *row2, 0.0, 0.0, 0.0, 1.0)


def make_face(
    yaw: float = 0.0,
    pitch: float = 0.0,
    roll: float = 0.0,
    blendshapes: dict[str, float] | None = None,
    landmark_count: int = 478,
) -> FaceObservation:
    marks = tuple(Landmark(0.5, 0.5, 0.0) for _ in range(landmark_count))
    return FaceObservation(
        landmarks=marks,
        score=1.0,
        transform=rotation_matrix(yaw, pitch, roll),
        blendshapes=blendshapes or {},
    )


def make_result(hands=None, face=None, ts: int = 0, aspect: float = 16 / 9) -> TrackingResult:
    return TrackingResult(hands=list(hands or []), face=face, timestamp_ms=ts, aspect=aspect)


def landmarks_array(hand: HandObservation):
    """Numpy array (21,3) for tests that need vectorised geometry."""
    import numpy as np

    return np.array([[lm.x, lm.y, lm.z] for lm in hand.landmarks], dtype=float)


def shift_hand(hand: HandObservation, dx: float, dy: float) -> HandObservation:
    return HandObservation(
        handedness=hand.handedness,
        score=hand.score,
        landmarks=tuple(Landmark(lm.x + dx, lm.y + dy, lm.z) for lm in hand.landmarks),
        track_id=hand.track_id,
    )
