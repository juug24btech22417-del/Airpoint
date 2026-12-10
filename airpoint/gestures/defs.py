"""Canonical gesture catalogue and default action bindings.

Every gesture the app understands is declared once here: id, label, category,
whether it is primary/secondary/dual/facial, its default action and the
thresholds that can be tuned from Gesture Studio.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import Enum


class Category(str, Enum):
    PRIMARY = "primary"      # right hand by default: cursor + clicks
    SECONDARY = "secondary"  # left hand by default: shortcuts
    DUAL = "dual"            # both hands
    FACIAL = "facial"
    HEAD = "head"


@dataclass(frozen=True, slots=True)
class ActionSpec:
    kind: str                        # mouse | key | scroll | window | command | none
    button: str = "left"
    keys: tuple[str, ...] = ()
    command: str = ""
    repeat: int = 1
    requires_confirm: bool = False

    def describe(self) -> str:
        if self.kind == "key":
            return "+".join(self.keys).upper()
        if self.kind == "mouse":
            return self.button.replace("_", " ").title()
        if self.kind == "scroll":
            return "Scroll"
        if self.kind == "window":
            return self.command.replace("_", " ").title()
        if self.kind == "command":
            return self.command.replace("_", " ").title()
        return "None"


@dataclass(frozen=True, slots=True)
class GestureSpec:
    id: str
    label: str
    category: Category
    description: str
    default_action: ActionSpec
    hand: str = "Right"
    enabled: bool = True
    activation_ms: float = 70.0
    release_ms: float = 90.0
    cooldown_ms: float = 280.0
    confidence_min: float = 0.45
    params: dict = field(default_factory=dict)

    def with_overrides(self, **changes) -> "GestureSpec":
        return replace(self, **changes)


def _a(**kw) -> ActionSpec:
    return ActionSpec(**kw)


GESTURES: dict[str, GestureSpec] = {
    # ---- primary hand ---------------------------------------------------
    "primary_point": GestureSpec(
        "primary_point", "Point", Category.PRIMARY,
        "Index finger extended moves the cursor.",
        _a(kind="none"), hand="Right", cooldown_ms=0,
    ),
    "primary_pinch": GestureSpec(
        "primary_pinch", "Thumb + index pinch", Category.PRIMARY,
        "Pinch to click; hold and move to drag; double pinch to double-click.",
        _a(kind="mouse", button="left"), hand="Right",
        activation_ms=40, release_ms=70, cooldown_ms=220,
        params={"close": 0.30, "open": 0.48},
    ),
    "primary_middle_pinch": GestureSpec(
        "primary_middle_pinch", "Thumb + middle pinch", Category.PRIMARY,
        "Right-click.",
        _a(kind="mouse", button="right"), hand="Right",
        activation_ms=90, release_ms=90, cooldown_ms=400,
        params={"close": 0.28, "open": 0.46},
    ),
    "primary_open_palm": GestureSpec(
        "primary_open_palm", "Open palm", Category.PRIMARY,
        "Releases any active gesture and stops the cursor.",
        _a(kind="none"), hand="Right", activation_ms=120, cooldown_ms=250,
    ),
    "primary_fist": GestureSpec(
        "primary_fist", "Closed fist", Category.PRIMARY,
        "Pauses cursor movement without stopping tracking.",
        _a(kind="none"), hand="Right", activation_ms=110, cooldown_ms=0,
    ),
    "primary_two_finger": GestureSpec(
        "primary_two_finger", "Two fingers", Category.PRIMARY,
        "Index + middle up; vertical/horizontal motion scrolls.",
        _a(kind="scroll"), hand="Right", activation_ms=80,
        params={"axis_lock": 1.3, "gain": 6.0},
    ),
    "primary_thumb_up": GestureSpec(
        "primary_thumb_up", "Thumb up", Category.PRIMARY,
        "Toggles precision mode (slower, finer cursor control).",
        _a(kind="command", command="toggle_precision"), hand="Right",
        activation_ms=400, cooldown_ms=900,
    ),

    # ---- secondary hand -------------------------------------------------
    "secondary_swipe_left": GestureSpec(
        "secondary_swipe_left", "Swipe left", Category.SECONDARY,
        "Previous application.",
        _a(kind="key", keys=("alt", "shift", "tab")), hand="Left", cooldown_ms=700,
    ),
    "secondary_swipe_right": GestureSpec(
        "secondary_swipe_right", "Swipe right", Category.SECONDARY,
        "Next application.",
        _a(kind="key", keys=("alt", "tab")), hand="Left", cooldown_ms=700,
    ),
    "secondary_swipe_up": GestureSpec(
        "secondary_swipe_up", "Swipe up", Category.SECONDARY,
        "Windows Task View.",
        _a(kind="key", keys=("win", "tab")), hand="Left", cooldown_ms=800,
    ),
    "secondary_swipe_down": GestureSpec(
        "secondary_swipe_down", "Swipe down", Category.SECONDARY,
        "Show desktop.",
        _a(kind="key", keys=("win", "d")), hand="Left", cooldown_ms=900,
    ),
    "secondary_wrist_rotation": GestureSpec(
        "secondary_wrist_rotation", "Wrist rotation", Category.SECONDARY,
        "Adjust system volume.",
        _a(kind="command", command="volume_step"), hand="Left", cooldown_ms=0,
        params={"degrees_per_step": 14.0},
    ),
    "secondary_pinch": GestureSpec(
        "secondary_pinch", "Thumb + index pinch", Category.SECONDARY,
        "Configurable secondary action (default: copy).",
        _a(kind="key", keys=("ctrl", "c")), hand="Left", cooldown_ms=450,
    ),
    "secondary_fist": GestureSpec(
        "secondary_fist", "Closed fist", Category.SECONDARY,
        "Temporarily locks the primary cursor.",
        _a(kind="none"), hand="Left", activation_ms=300, cooldown_ms=300,
    ),
    "secondary_open_palm_hold": GestureSpec(
        "secondary_open_palm_hold", "Open palm held", Category.SECONDARY,
        "Opens the Airpoint command menu.",
        _a(kind="command", command="open_menu"), hand="Left", cooldown_ms=1200,
        params={"hold_ms": 1200.0},
    ),

    # ---- dual hand ------------------------------------------------------
    "dual_zoom": GestureSpec(
        "dual_zoom", "Pinch both hands + spread", Category.DUAL,
        "Zoom in/out in supported applications (Ctrl + scroll).",
        _a(kind="scroll"), hand="Both", cooldown_ms=0,
        params={"min_delta": 0.02, "gain": 1.6},
    ),
    "dual_rotate": GestureSpec(
        "dual_rotate", "Rotate both hands", Category.DUAL,
        "Rotate supported content (image editors, maps).",
        _a(kind="key", keys=("r",)), hand="Both", cooldown_ms=0,
        params={"min_degrees": 12.0},
    ),
    "dual_grab_window": GestureSpec(
        "dual_grab_window", "Both fists + move", Category.DUAL,
        "Move the active window.",
        _a(kind="window", command="move_active"), hand="Both", activation_ms=320, cooldown_ms=900,
    ),
    "dual_task_view": GestureSpec(
        "dual_task_view", "Two-hand push", Category.DUAL,
        "Open multitasking view.",
        _a(kind="key", keys=("win", "tab")), hand="Both", activation_ms=260, cooldown_ms=1200,
    ),

    # ---- facial (disabled until calibrated) ------------------------------
    "wink_left": GestureSpec(
        "wink_left", "Left wink", Category.FACIAL, "Optional left wink action.",
        _a(kind="none"), hand="", enabled=False, activation_ms=180, cooldown_ms=900,
        confidence_min=0.6,
    ),
    "wink_right": GestureSpec(
        "wink_right", "Right wink", Category.FACIAL, "Optional right wink action.",
        _a(kind="none"), hand="", enabled=False, activation_ms=180, cooldown_ms=900,
        confidence_min=0.6,
    ),
    "eyebrow_raise": GestureSpec(
        "eyebrow_raise", "Eyebrow raise", Category.FACIAL, "Optional eyebrow action.",
        _a(kind="none"), hand="", enabled=False, activation_ms=220, cooldown_ms=1000,
        confidence_min=0.6,
    ),
    "mouth_open": GestureSpec(
        "mouth_open", "Mouth open", Category.FACIAL, "Optional mouth action.",
        _a(kind="none"), hand="", enabled=False, activation_ms=220, cooldown_ms=1000,
        confidence_min=0.6,
    ),
    "head_nod": GestureSpec(
        "head_nod", "Deliberate nod", Category.FACIAL, "Optional nod action.",
        _a(kind="none"), hand="", enabled=False, cooldown_ms=900, confidence_min=0.5,
    ),
    "head_shake": GestureSpec(
        "head_shake", "Deliberate shake", Category.FACIAL, "Optional shake action.",
        _a(kind="none"), hand="", enabled=False, cooldown_ms=900, confidence_min=0.5,
    ),

    # ---- head -----------------------------------------------------------
    "head_dwell": GestureSpec(
        "head_dwell", "Dwell", Category.HEAD, "Hold the pointer still to click.",
        _a(kind="mouse", button="left"), hand="", cooldown_ms=600,
    ),
}

# Actions offered in the Gesture Studio editor (id -> ActionSpec).
ACTION_LIBRARY: dict[str, ActionSpec] = {
    "none": _a(kind="none"),
    "left_click": _a(kind="mouse", button="left"),
    "right_click": _a(kind="mouse", button="right"),
    "middle_click": _a(kind="mouse", button="middle"),
    "double_click": _a(kind="mouse", button="left", repeat=2),
    "copy": _a(kind="key", keys=("ctrl", "c")),
    "paste": _a(kind="key", keys=("ctrl", "v")),
    "cut": _a(kind="key", keys=("ctrl", "x")),
    "undo": _a(kind="key", keys=("ctrl", "z")),
    "redo": _a(kind="key", keys=("ctrl", "y")),
    "screenshot": _a(kind="key", keys=("win", "shift", "s")),
    "task_view": _a(kind="key", keys=("win", "tab")),
    "show_desktop": _a(kind="key", keys=("win", "d")),
    "next_app": _a(kind="key", keys=("alt", "tab")),
    "prev_app": _a(kind="key", keys=("alt", "shift", "tab")),
    "play_pause": _a(kind="key", keys=("media_play_pause",)),
    "next_track": _a(kind="key", keys=("media_next",)),
    "prev_track": _a(kind="key", keys=("media_prev",)),
    "volume_up": _a(kind="command", command="volume_up"),
    "volume_down": _a(kind="command", command="volume_down"),
    "mute": _a(kind="command", command="mute"),
    "browser_back": _a(kind="key", keys=("alt", "left")),
    "browser_forward": _a(kind="key", keys=("alt", "right")),
    "minimize": _a(kind="window", command="minimize"),
    "maximize": _a(kind="window", command="maximize"),
    "close_window": _a(kind="key", keys=("alt", "f4"), requires_confirm=True),
    "virtual_desktop_left": _a(kind="key", keys=("ctrl", "win", "left")),
    "virtual_desktop_right": _a(kind="key", keys=("ctrl", "win", "right")),
    "stop_tracking": _a(kind="command", command="pause_tracking"),
    "open_menu": _a(kind="command", command="open_menu"),
}


def by_category(category: Category) -> list[GestureSpec]:
    return [g for g in GESTURES.values() if g.category is category]


def get(gesture_id: str) -> GestureSpec:
    try:
        return GESTURES[gesture_id]
    except KeyError as exc:
        raise KeyError(f"unknown gesture {gesture_id!r}") from exc


def detect_conflicts(bindings: dict[str, ActionSpec]) -> list[tuple[str, str, ActionSpec]]:
    """Return pairs of gestures bound to the same non-trivial action.

    Conflicting bindings are legal but almost always a mistake, so Gesture Studio
    surfaces them instead of silently firing twice.
    """
    seen: dict[str, str] = {}
    conflicts: list[tuple[str, str, ActionSpec]] = []
    for gid, action in bindings.items():
        if action.kind == "none" or not GESTURES[gid].enabled:
            continue
        key = f"{action.kind}:{action.button}:{action.command}:{','.join(action.keys)}"
        if key in seen:
            conflicts.append((seen[key], gid, action))
        else:
            seen[key] = gid
    return conflicts
