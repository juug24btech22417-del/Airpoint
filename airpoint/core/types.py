"""Core data contracts shared by tracking, gestures, cursor and system layers.

These types are deliberately framework-free (no Qt, no MediaPipe imports) so that
every layer above the inference boundary can be unit tested with synthetic data.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from enum import Enum
from typing import Sequence

# ---------------------------------------------------------------------------
# MediaPipe hand landmark indices (21 per hand)
# ---------------------------------------------------------------------------
WRIST = 0
THUMB_CMC, THUMB_MCP, THUMB_IP, THUMB_TIP = 1, 2, 3, 4
INDEX_MCP, INDEX_PIP, INDEX_DIP, INDEX_TIP = 5, 6, 7, 8
MIDDLE_MCP, MIDDLE_PIP, MIDDLE_DIP, MIDDLE_TIP = 9, 10, 11, 12
RING_MCP, RING_PIP, RING_DIP, RING_TIP = 13, 14, 15, 16
PINKY_MCP, PINKY_PIP, PINKY_DIP, PINKY_TIP = 17, 18, 19, 20

FINGER_JOINTS = {
    "thumb": (THUMB_CMC, THUMB_MCP, THUMB_IP, THUMB_TIP),
    "index": (INDEX_MCP, INDEX_PIP, INDEX_DIP, INDEX_TIP),
    "middle": (MIDDLE_MCP, MIDDLE_PIP, MIDDLE_DIP, MIDDLE_TIP),
    "ring": (RING_MCP, RING_PIP, RING_DIP, RING_TIP),
    "pinky": (PINKY_MCP, PINKY_PIP, PINKY_DIP, PINKY_TIP),
}


class Handedness(str, Enum):
    LEFT = "Left"
    RIGHT = "Right"

    @property
    def opposite(self) -> "Handedness":
        return Handedness.LEFT if self is Handedness.RIGHT else Handedness.RIGHT


class CursorOwner(str, Enum):
    """Exactly one owner may drive the pointer at any time."""

    NONE = "none"
    HAND = "hand"
    HEAD = "head"
    DWELL = "dwell"
    PHYSICAL = "physical"


class EngineState(str, Enum):
    INACTIVE = "inactive"   # safe start; no input injection at all
    ACTIVE = "active"
    PAUSED = "paused"
    STOPPED = "stopped"
    FAULT = "fault"         # camera/model failure, requires user consent to resume


@dataclass(frozen=True, slots=True)
class Landmark:
    """A landmark in normalized image space (0..1), z is relative depth."""

    x: float
    y: float
    z: float = 0.0

    def as_tuple(self) -> tuple[float, float, float]:
        return (self.x, self.y, self.z)


@dataclass(slots=True)
class HandObservation:
    handedness: Handedness
    score: float
    landmarks: tuple[Landmark, ...]
    track_id: int | None = None

    def __post_init__(self) -> None:
        if len(self.landmarks) != 21:
            raise ValueError(f"hand observation needs 21 landmarks, got {len(self.landmarks)}")


@dataclass(slots=True)
class FaceObservation:
    landmarks: tuple[Landmark, ...]
    score: float = 1.0
    transform: tuple[float, ...] | None = None  # 4x4 row-major facial transformation matrix
    blendshapes: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class TrackingResult:
    hands: list[HandObservation] = field(default_factory=list)
    face: FaceObservation | None = None
    timestamp_ms: int = 0
    frame_id: int = 0
    aspect: float = 16 / 9   # frame width/height, needed for isotropic distances

    def hand(self, side: Handedness) -> HandObservation | None:
        for h in self.hands:
            if h.handedness is side:
                return h
        return None


@dataclass(slots=True)
class GestureEvent:
    """Emitted by the gesture layer, consumed by the action executor.

    Mutable by design: the recognizer attaches the bound action after creating
    the event, and the engine may annotate it with execution detail.
    """

    gesture: str            # canonical gesture id, e.g. "primary_pinch"
    phase: str              # "start" | "end" | "fire"
    hand: str = ""          # "Left" | "Right" | "" for head/facial
    confidence: float = 1.0
    action: str | None = None
    detail: dict = field(default_factory=dict)


@dataclass(slots=True)
class TrackingFrame:
    """One processed unit of work travelling from the pipeline to consumers."""

    result: TrackingResult
    frame: object | None = None            # BGR ndarray when preview is requested
    captured_at_ms: float = 0.0
    processed_at_ms: float = 0.0
    inference_ms: float = 0.0
    dropped: int = 0

    @property
    def latency_ms(self) -> float:
        return max(0.0, self.processed_at_ms - self.captured_at_ms)


@dataclass(slots=True)
class CursorTarget:
    """Absolute pixel target plus diagnostics, produced by the cursor engine."""

    x: float
    y: float
    monitor: int = 0
    owner: CursorOwner = CursorOwner.NONE
    precision: bool = False


def replace(obj, **changes):
    """Small helper so call-sites read cleanly without importing dataclasses."""
    return dataclasses.replace(obj, **changes)


def clamp(value: float, lo: float, hi: float) -> float:
    return lo if value < lo else hi if value > hi else value


__all__ = [
    "WRIST", "THUMB_CMC", "THUMB_MCP", "THUMB_IP", "THUMB_TIP",
    "INDEX_MCP", "INDEX_PIP", "INDEX_DIP", "INDEX_TIP",
    "MIDDLE_MCP", "MIDDLE_PIP", "MIDDLE_DIP", "MIDDLE_TIP",
    "RING_MCP", "RING_PIP", "RING_DIP", "RING_TIP",
    "PINKY_MCP", "PINKY_PIP", "PINKY_DIP", "PINKY_TIP", "FINGER_JOINTS",
    "Handedness", "CursorOwner", "EngineState", "Landmark", "HandObservation",
    "FaceObservation", "TrackingResult", "GestureEvent", "TrackingFrame",
    "CursorTarget", "clamp", "replace",
]
