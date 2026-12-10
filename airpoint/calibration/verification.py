"""Pre-flight verification: prove tracking and gestures work *before* enabling.

This is the engine side of the in-app Test & Verify workspace. It watches the
same tracking output the real session uses, records which gestures have actually
been recognised, and reports readiness. Nothing here injects input: the engine
runs it with a dry-run guard, so a user can rehearse every gesture safely and only
then switch Airpoint on for the whole machine.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from airpoint.core.types import TrackingFrame
from airpoint.gestures.defs import GESTURES, Category
from airpoint.gestures.recognizer import GestureOutput

# Gestures the checklist expects a user to demonstrate (facial ones are optional).
REQUIRED_GESTURES = [
    "primary_point",
    "primary_pinch",
    "primary_middle_pinch",
    "primary_fist",
    "primary_open_palm",
    "primary_two_finger",
    "secondary_swipe_left",
    "secondary_swipe_right",
    "secondary_swipe_up",
    "secondary_swipe_down",
    "secondary_wrist_rotation",
    "secondary_pinch",
    "secondary_fist",
]

HEAD_CHECKS = ["head_present", "head_yaw", "head_pitch"]
HAND_CHECKS = ["primary_hand", "secondary_hand"]


@dataclass
class ChecklistItem:
    id: str
    label: str
    category: str
    required: bool = True
    detected: bool = False
    count: int = 0
    confidence: float = 0.0
    first_seen_ms: float = 0.0
    hint: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "category": self.category,
            "required": self.required,
            "detected": self.detected,
            "count": self.count,
            "confidence": round(self.confidence, 2),
            "hint": self.hint,
        }


def _default_items(primary_side: str = "Right") -> list[ChecklistItem]:
    primary_side = "Left" if str(primary_side).lower().startswith("l") else "Right"
    secondary_side = "Left" if primary_side == "Right" else "Right"
    items = [
        ChecklistItem("primary_hand", f"{primary_side} hand visible", "hands",
                      hint="Hold your primary hand up, palm toward the camera."),
        ChecklistItem("secondary_hand", f"{secondary_side} hand visible", "hands",
                      hint="Show your second hand to test system-control gestures."),
        ChecklistItem("head_present", "Face visible", "head", required=False,
                      hint="Look at the camera to enable head control."),
        ChecklistItem("head_yaw", "Head turns left/right", "head", required=False,
                      hint="Turn your head slowly side to side."),
        ChecklistItem("head_pitch", "Head looks up/down", "head", required=False,
                      hint="Nod slowly up and down."),
        ChecklistItem("pose_stable", "Tracking is stable", "quality", required=False,
                      hint="Lighting and distance affect stability."),
    ]
    for gid in REQUIRED_GESTURES:
        spec = GESTURES[gid]
        items.append(
            ChecklistItem(
                gid,
                spec.label,
                spec.category.value,
                required=True,
                hint=spec.description,
            )
        )
    # Optional extras surfaced but not required to pass
    for gid in ("primary_thumb_up", "dual_zoom", "dual_rotate", "head_dwell"):
        spec = GESTURES[gid]
        items.append(ChecklistItem(gid, spec.label, spec.category.value, required=False,
                                   hint=spec.description))
    return items


@dataclass
class VerificationSession:
    """Accumulates evidence that each capability was actually seen working."""

    primary_side: str = "Right"
    items: list[ChecklistItem] = field(default_factory=list)
    started_at_ms: float = 0.0
    frames: int = 0
    _yaw_range: tuple[float, float] | None = None
    _pitch_range: tuple[float, float] | None = None
    _conf_sum: float = 0.0
    _conf_n: int = 0
    _last_yaw: float | None = None
    _last_pitch: float | None = None

    def __post_init__(self) -> None:
        if not self.items:
            self.items = _default_items(self.primary_side)
        self._index = {i.id: i for i in self.items}

    # ------------------------------------------------------------------
    def reset(self) -> None:
        self.items = _default_items(self.primary_side)
        self._index = {i.id: i for i in self.items}
        self.frames = 0
        self.started_at_ms = 0.0
        self._yaw_range = None
        self._pitch_range = None
        self._conf_sum = 0.0
        self._conf_n = 0
        self._last_yaw = None
        self._last_pitch = None

    # ------------------------------------------------------------------
    def update(self, frame: TrackingFrame | None, out: GestureOutput, t_ms: float) -> None:
        if not self.started_at_ms:
            self.started_at_ms = t_ms
        self.frames += 1

        hands = frame.result.hands if frame is not None else []
        left = any(h.handedness.value == "Left" for h in hands)
        right = any(h.handedness.value == "Right" for h in hands)
        primary = right if self.primary_side == "Right" else left
        secondary = left if self.primary_side == "Right" else right
        self._mark("primary_hand", primary, out.confidence, t_ms)
        self._mark("secondary_hand", secondary, out.confidence, t_ms)

        face = frame.result.face if frame is not None else None
        self._mark("head_present", face is not None, out.confidence, t_ms)

        if out.head_offset is not None:
            yaw, pitch = out.head_offset
            self._yaw_range = _expand(self._yaw_range, yaw)
            self._pitch_range = _expand(self._pitch_range, pitch)
            if self._last_yaw is not None and abs(yaw - self._last_yaw) > 1.0:
                self._mark("head_yaw", True, out.confidence, t_ms)
            if self._last_pitch is not None and abs(pitch - self._last_pitch) > 1.0:
                self._mark("head_pitch", True, out.confidence, t_ms)
            self._last_yaw, self._last_pitch = yaw, pitch

        if out.confidence > 0:
            self._conf_sum += out.confidence
            self._conf_n += 1
            self._mark("pose_stable", out.confidence >= 0.6, out.confidence, t_ms)

        for gid in out.detected:
            if out.detected[gid]:
                self._mark(gid, True, out.confidence, t_ms)

    def _mark(self, item_id: str, condition: bool, confidence: float, t_ms: float) -> None:
        item = self._index.get(item_id)
        if item is None or not condition:
            return
        item.detected = True
        item.count += 1
        item.confidence = max(item.confidence, float(confidence))
        if not item.first_seen_ms:
            item.first_seen_ms = t_ms

    # ------------------------------------------------------------------
    @property
    def average_confidence(self) -> float:
        return self._conf_sum / self._conf_n if self._conf_n else 0.0

    @property
    def head_yaw_span(self) -> float:
        return 0.0 if not self._yaw_range else self._yaw_range[1] - self._yaw_range[0]

    @property
    def head_pitch_span(self) -> float:
        return 0.0 if not self._pitch_range else self._pitch_range[1] - self._pitch_range[0]

    def missing(self) -> list[str]:
        return [i.id for i in self.items if i.required and not i.detected]

    @property
    def ready(self) -> bool:
        return not self.missing()

    def score(self) -> int:
        required = [i for i in self.items if i.required]
        if not required:
            return 0
        done = sum(1 for i in required if i.detected)
        base = int(100 * done / len(required))
        # Confidence and head coverage nudge the score, they never mask a missing gesture.
        if self.average_confidence > 0.8:
            base = min(100, base + 2)
        return base

    def report(self) -> dict:
        return {
            "ready": self.ready,
            "score": self.score(),
            "frames": self.frames,
            "average_confidence": round(self.average_confidence, 2),
            "head_yaw_span": round(self.head_yaw_span, 1),
            "head_pitch_span": round(self.head_pitch_span, 1),
            "missing": self.missing(),
            "items": [i.as_dict() for i in self.items],
            "groups": self._groups(),
        }

    def _groups(self) -> dict:
        groups: dict[str, list[dict]] = {}
        for item in self.items:
            groups.setdefault(item.category, []).append(item.as_dict())
        return groups


def _expand(rng: tuple[float, float] | None, value: float) -> tuple[float, float]:
    if rng is None:
        return (value, value)
    return (min(rng[0], value), max(rng[1], value))


CATEGORY_ORDER = [c.value for c in Category] + ["hands", "head", "quality"]
