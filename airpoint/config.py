"""Typed application settings with JSON-friendly (de)serialisation.

Every value the UI exposes lives here; nothing is hard-coded deep in the engine.
Storage writes these as one JSON blob inside SQLite (see storage/database.py).
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any


class _Serialisable:
    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for f in dataclasses.fields(self):
            v = getattr(self, f.name)
            out[f.name] = v.to_dict() if isinstance(v, _Serialisable) else v
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None):
        obj = cls()
        if not data:
            return obj
        for f in dataclasses.fields(cls):
            if f.name not in data:
                continue
            value = data[f.name]
            current = getattr(obj, f.name)
            if isinstance(current, _Serialisable):
                setattr(obj, f.name, type(current).from_dict(value))
            elif isinstance(current, dict) and isinstance(value, dict):
                setattr(obj, f.name, {**current, **value})
            elif isinstance(current, list) and isinstance(value, list):
                setattr(obj, f.name, value)
            elif value is not None:
                try:
                    setattr(obj, f.name, type(current)(value) if not isinstance(value, type(current)) else value)
                except (TypeError, ValueError):
                    setattr(obj, f.name, value)
        return obj


@dataclass
class CameraSettings(_Serialisable):
    index: int = 0
    width: int = 640
    height: int = 480
    fps: int = 30
    mirror: bool = True
    # Preferred capture backend. Any value here is only a preference: the camera
    # layer falls back through the other backends when this one fails or hangs.
    backend: str = "CAP_ANY"
    stop_capture_when_paused: bool = False


@dataclass
class TrackingSettings(_Serialisable):
    enable_hands: bool = True
    enable_face: bool = False
    max_hands: int = 2
    inference_width: int = 480          # lower = faster, fewer pixels to infer
    min_hand_detection_confidence: float = 0.5
    min_hand_presence_confidence: float = 0.5
    min_hand_tracking_confidence: float = 0.5
    min_face_confidence: float = 0.5
    swap_handedness: bool = False
    tracking_loss_ms: float = 900.0


@dataclass
class CursorSettings(_Serialisable):
    mode: str = "absolute"              # absolute | relative
    sensitivity: float = 1.0
    min_cutoff: float = 1.1             # One Euro baseline (Hz)
    beta: float = 0.085                 # One Euro speed coefficient
    use_kalman: bool = False
    tremor_reduction: float = 0.0       # 0..0.01 normalized jitter gate
    acceleration: float = 0.35
    max_speed: float = 2600.0           # px/s cap in relative mode
    prediction_ms: float = 0.0          # movement prediction (0 = off, max 40)
    precision_factor: float = 0.45      # sensitivity multiplier in precision mode
    dead_zone_px: float = 0.0
    monitor_target: int | None = None


@dataclass
class HeadSettings(_Serialisable):
    enabled: bool = False
    mode: str = "absolute"              # absolute | relative
    yaw_range: float = 18.0
    pitch_range: float = 14.0
    dead_zone: float = 0.07
    sensitivity: float = 1.0
    max_speed: float = 1500.0
    invert_x: bool = False
    invert_y: bool = False
    smoothing: float = 0.35
    drift_compensation: bool = True
    dwell_enabled: bool = True
    dwell_ms: float = 900.0
    dwell_radius_px: float = 26.0
    nod_enabled: bool = False
    shake_enabled: bool = False
    neutral: tuple[float, float, float] = (0.0, 0.0, 0.0)


@dataclass
class GestureSettings(_Serialisable):
    primary_hand: str = "Right"
    # per-gesture enable flags (see gestures/defs.py for the full catalogue)
    enabled: dict = field(default_factory=dict)
    # global modifiers
    activation_scale: float = 1.0        # multiplies every activation_ms
    confidence_min: float = 0.45
    pinch_close: float = 0.30
    pinch_open: float = 0.48
    middle_pinch_close: float = 0.45
    middle_pinch_open: float = 0.65
    click_min_press_ms: float = 60.0     # shorter presses are noise, never clicks
    drag_hold_ms: float = 300.0
    # Palm travel needed (normalized) before a held pinch becomes a drag.
    drag_min_distance: float = 0.04
    # Release-to-release. Windows only pairs two injected clicks into a double
    # click inside its own DoubleClickTime (500 ms by default), so going far
    # above that would report a double the system does not perform.
    double_click_ms: float = 500.0
    scroll_gain: float = 6.0
    scroll_axis_lock: float = 1.3
    swipe_threshold: float = 0.13
    swipe_axis_lock: float = 1.35
    swipe_cooldown_ms: float = 600.0
    rotation_degrees_per_step: float = 14.0
    secondary_lock_enabled: bool = True
    dual_zoom_gain: float = 1.6
    dual_rotation_step: float = 12.0


@dataclass
class SafetySettings(_Serialisable):
    emergency_hotkey: str = "ctrl+alt+esc"
    start_inactive: bool = True
    pause_on_tracking_loss: bool = True
    release_on_loss: bool = True
    physical_mouse_override: bool = True
    physical_override_ms: float = 600.0
    confirm_destructive_actions: bool = True
    confirm_window_ms: float = 3000.0
    watchdog_timeout_ms: float = 1500.0


@dataclass
class UISettings(_Serialisable):
    theme: str = "dark"                  # dark | light
    large_text: bool = False
    high_contrast: bool = False
    reduced_motion: bool = False
    audio_feedback: bool = False
    hud_enabled: bool = True
    hud_opacity: float = 0.85
    hud_click_through: bool = True
    hud_position: tuple[int, int] = (60, 60)
    show_preview_during_session: bool = False
    launch_at_startup: bool = False
    start_minimized_to_tray: bool = False


@dataclass
class PerformanceSettings(_Serialisable):
    mode: str = "balanced"               # eco | balanced | performance
    max_fps: int = 30
    preview_fps: int = 15
    preview_max_width: int = 640
    drop_stale_frames: bool = True
    metrics_history: int = 240


@dataclass
class AppSettings(_Serialisable):
    version: int = 1
    interaction_mode: str = "dual_hand"   # right_hand | left_hand | dual_hand | head | hybrid
    camera: CameraSettings = field(default_factory=CameraSettings)
    tracking: TrackingSettings = field(default_factory=TrackingSettings)
    cursor: CursorSettings = field(default_factory=CursorSettings)
    head: HeadSettings = field(default_factory=HeadSettings)
    gestures: GestureSettings = field(default_factory=GestureSettings)
    safety: SafetySettings = field(default_factory=SafetySettings)
    ui: UISettings = field(default_factory=UISettings)
    performance: PerformanceSettings = field(default_factory=PerformanceSettings)
    calibration_profiles: list = field(default_factory=list)
    active_calibration: str = "default"
    active_gesture_profile: str = "default"


PERFORMANCE_PRESETS = {
    # inference_width, max_fps, mirrors the UI's Eco/Balanced/Performance switch
    "eco": {"inference_width": 384, "max_fps": 20, "preview_fps": 10, "enable_face_bias": False},
    "balanced": {"inference_width": 480, "max_fps": 30, "preview_fps": 15, "enable_face_bias": False},
    "performance": {"inference_width": 640, "max_fps": 60, "preview_fps": 30, "enable_face_bias": True},
}


def apply_performance_preset(settings: AppSettings, mode: str) -> AppSettings:
    preset = PERFORMANCE_PRESETS.get(mode)
    if not preset:
        raise ValueError(f"unknown performance mode {mode!r}")
    settings.performance.mode = mode
    settings.tracking.inference_width = preset["inference_width"]
    settings.performance.max_fps = preset["max_fps"]
    settings.performance.preview_fps = preset["preview_fps"]
    return settings


INTERACTION_MODES = ("right_hand", "left_hand", "dual_hand", "head", "hybrid", "custom")
