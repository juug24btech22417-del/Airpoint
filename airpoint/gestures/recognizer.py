"""Gesture orchestration: one call per processed frame -> intent + events.

This is the only place that knows how a hand pose, a swipe, a facial blendshape
and a head oscillation map onto a named gesture. It never injects input itself;
the engine routes the returned events through safety and the action executor.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from airpoint.config import GestureSettings
from airpoint.core.types import GestureEvent, Handedness, Landmark, TrackingResult
from airpoint.gestures.defs import GESTURES, ActionSpec
from airpoint.gestures.dynamic_gestures import (
    PinchSpanDetector,
    RotationDetector,
    ScrollDetector,
    SwipeDetector,
    WristRotationDetector,
)
from airpoint.gestures.facial_gestures import FacialGestureDetector
from airpoint.gestures.state_machine import ChannelConfig, ClickIntent, GestureChannel, HoldChannel
from airpoint.gestures.static_gestures import StaticClassifier
from airpoint.tracking.hand_geometry import HandMetrics, compute_metrics

log = logging.getLogger(__name__)


@dataclass(slots=True)
class GestureOutput:
    cursor_pos: tuple[float, float] | None = None     # normalized camera coords
    cursor_move: bool = False
    precision: bool = False
    scroll: tuple[int, int] = (0, 0)
    volume_steps: int = 0
    zoom_ticks: int = 0
    rotate_steps: int = 0
    window_delta: tuple[float, float] | None = None
    secondary_pos: tuple[float, float] | None = None
    events: list[GestureEvent] = field(default_factory=list)
    active: list[str] = field(default_factory=list)
    detected: dict[str, bool] = field(default_factory=dict)
    head_offset: tuple[float, float] | None = None
    head_gesture: str | None = None
    confidence: float = 0.0
    primary_seen: bool = False
    secondary_seen: bool = False
    face_seen: bool = False
    cursor_locked: bool = False
    pinch_progress: float = 0.0


class GestureRecognizer:
    def __init__(self, settings: GestureSettings | None = None,
                 bindings: dict[str, ActionSpec] | None = None) -> None:
        self.settings = settings or GestureSettings()
        self.bindings = dict(bindings or {gid: spec.default_action for gid, spec in GESTURES.items()})
        self.static = StaticClassifier()
        self.click = ClickIntent()
        self._channels: dict[str, GestureChannel] = {}
        self._swipe: dict[str, SwipeDetector] = {}
        self._rotation: dict[str, WristRotationDetector] = {}
        self._scroll: dict[str, ScrollDetector] = {}
        self._palm_hold = HoldChannel("secondary_open_palm_hold")
        self._facial = FacialGestureDetector()
        self._zoom = PinchSpanDetector()
        self._dual_rotate = RotationDetector()
        self._last_t: float | None = None
        self.precision = False
        self._secondary_lock = False
        self.configure(self.settings)

    # ------------------------------------------------------------------
    def configure(self, settings: GestureSettings) -> None:
        self.settings = settings
        g = settings
        scale = max(0.2, g.activation_scale)
        conf = g.confidence_min

        def ch(name: str, activation: float, release: float, cooldown: float) -> GestureChannel:
            return GestureChannel(
                name,
                ChannelConfig(
                    activation_ms=activation * scale,
                    release_ms=release * scale,
                    cooldown_ms=cooldown * scale,
                    confidence_min=conf,
                    enabled=g.enabled.get(name, GESTURES[name].enabled if name in GESTURES else True),
                ),
            )

        self._channels = {
            "primary_open_palm": ch("primary_open_palm", 120, 120, 250),
            "primary_fist": ch("primary_fist", 110, 100, 0),
            "primary_two_finger": ch("primary_two_finger", 80, 90, 0),
            "primary_middle_pinch": ch("primary_middle_pinch", 90, 90, 400),
            "secondary_pinch": ch("secondary_pinch", 90, 90, 450),
            "secondary_fist": ch("secondary_fist", 300, 150, 300),
            "primary_thumb_up": ch("primary_thumb_up", 400, 150, 900),
            "dual_task_view": ch("dual_task_view", 260, 150, 1200),
            "dual_grab_window": ch("dual_grab_window", 320, 120, 900),
        }
        self.static.state_for("primary").configure("index", g.pinch_close, g.pinch_open)
        self.static.state_for("primary").configure("middle", g.middle_pinch_close, g.middle_pinch_open)
        self.click.tap_max_ms = 320.0
        self.click.double_click_ms = g.double_click_ms
        self.click.drag_hold_ms = g.drag_hold_ms
        self.click.drag_min_distance = g.drag_min_distance
        for key in ("primary", "secondary"):
            self._swipe[key] = SwipeDetector(
                threshold=g.swipe_threshold,
                axis_lock=g.swipe_axis_lock,
                cooldown_ms=g.swipe_cooldown_ms,
            )
            self._rotation[key] = WristRotationDetector(degrees_per_step=g.rotation_degrees_per_step)
            self._scroll[key] = ScrollDetector(gain=g.scroll_gain, axis_lock=g.scroll_axis_lock)
        self._palm_hold.hold_ms = float(GESTURES["secondary_open_palm_hold"].params.get("hold_ms", 1200))
        self._palm_hold.confidence_min = conf
        self._zoom.min_delta = float(GESTURES["dual_zoom"].params.get("min_delta", 0.02))
        self._zoom.gain = g.dual_zoom_gain
        self._dual_rotate.min_degrees = g.dual_rotation_step

    def set_bindings(self, bindings: dict[str, ActionSpec]) -> None:
        self.bindings.update(bindings)

    def set_primary_hand(self, hand: str) -> None:
        self.settings.primary_hand = "Left" if str(hand).lower().startswith("l") else "Right"

    # ------------------------------------------------------------------
    def _action(self, gesture: str) -> ActionSpec | None:
        return self.bindings.get(gesture)

    def _emit(self, events: list[GestureEvent], name: str) -> None:
        action = self._action(name)
        for e in events:
            if e.action is None and action is not None:
                e.action = action.command or action.button or action.kind
                e.detail.setdefault("action_spec", action)

    def process(self, result: TrackingResult, t_ms: float) -> GestureOutput:
        out = GestureOutput()
        dt_s = 0.0 if self._last_t is None else max(0.0, (t_ms - self._last_t) / 1000.0)
        self._last_t = t_ms

        primary_side = Handedness.LEFT if str(self.settings.primary_hand).lower().startswith("l") else Handedness.RIGHT
        secondary_side = primary_side.opposite
        by_side = {h.handedness: h for h in result.hands}
        primary = by_side.get(primary_side)
        secondary = by_side.get(secondary_side)
        out.primary_seen = primary is not None
        out.secondary_seen = secondary is not None
        out.face_seen = result.face is not None

        metrics: dict[str, HandMetrics] = {}
        if primary:
            metrics["primary"] = compute_metrics(primary, self._aspect(result))
        if secondary:
            metrics["secondary"] = compute_metrics(secondary, self._aspect(result))

        confidences = [m.confidence for m in metrics.values()]
        out.confidence = sum(confidences) / len(confidences) if confidences else 0.0

        events: list[GestureEvent] = []
        if primary:
            events += self._process_primary(metrics["primary"], t_ms, out, primary.handedness.value)
        else:
            # Hand left the frame mid-drag: release immediately, never leave the
            # button stuck down.
            events += self._drop_primary(t_ms)
            self.static.state_for("primary").pinch_index.reset()

        if secondary:
            events += self._process_secondary(metrics["secondary"], t_ms, out, dt_s, secondary.handedness.value)
            out.cursor_locked = self._secondary_lock
        else:
            out.cursor_locked = False
            self._secondary_lock = False
            self._palm_hold.reset()

        if primary and secondary:
            events += self._process_dual(metrics["primary"], metrics["secondary"], t_ms, out)

        if result.face is not None and result.face.blendshapes:
            # A facial gesture is live only when its spec says enabled AND the user
            # has switched it on (they are off by default by design).
            enabled = {
                k for k, spec in GESTURES.items()
                if spec.category.value == "facial" and self.settings.enabled.get(k, spec.enabled)
            }
            for e in self._facial.update(result.face.blendshapes, t_ms, enabled):
                if e.gesture not in enabled:
                    continue
                self._emit([e], e.gesture)
                events.append(e)
                out.detected[e.gesture] = True

        for e in events:
            out.active.append(e.gesture)
            if e.phase in ("start", "fire"):
                out.detected[e.gesture] = True
        out.events = events
        out.active = sorted(set(out.active))
        return out

    @staticmethod
    def _aspect(result: TrackingResult) -> float:
        aspect = getattr(result, "aspect", None)
        return float(aspect) if aspect else 16 / 9

    # ------------------------------------------------------------------
    def _process_primary(self, m: HandMetrics, t_ms: float, out: GestureOutput, hand: str) -> list[GestureEvent]:
        events: list[GestureEvent] = []
        st = self.static.classify(m, "primary")
        conf = st.confidence
        names = st.active()
        for n in names:
            out.detected[n] = True
        out.pinch_progress = self.static.state_for("primary").pinch_index.progress

        # -- click / double-click / drag ---------------------------------
        anchor = m.palm_center
        click_events = self.click.update(st.pinch_index, t_ms, anchor, conf, hand)
        self._emit(click_events, "primary_pinch")
        events += click_events

        right = self._channels["primary_middle_pinch"].update(st.pinch_middle, conf, t_ms)
        self._emit(right, "primary_middle_pinch")
        events += right

        palm = self._channels["primary_open_palm"].update(st.open_palm, conf, t_ms)
        self._emit(palm, "primary_open_palm")
        events += palm
        if st.open_palm and self.click.dragging:
            self.click.reset()
            events.append(GestureEvent("primary_drag", "end", hand, conf, action="drag_end"))

        fist = self._channels["primary_fist"].update(st.fist, conf, t_ms)
        self._emit(fist, "primary_fist")
        events += fist

        thumb = self._channels["primary_thumb_up"].update(st.thumb_up, conf, t_ms)
        for e in thumb:
            if e.phase == "fire" or e.phase == "start":
                self.precision = not self.precision
                events.append(
                    GestureEvent("primary_thumb_up", "fire", hand, conf, action="toggle_precision",
                                 detail={"enabled": self.precision})
                )
        if thumb:
            out.detected["primary_thumb_up"] = True

        # -- scrolling with two fingers ----------------------------------
        two = self._channels["primary_two_finger"].update(st.two_finger, conf, t_ms)
        if st.two_finger:
            lms = m.handedness.landmarks
            anchor2 = ((lms[8].x + lms[12].x) * 0.5, (lms[8].y + lms[12].y) * 0.5)
            dy, dx = self._scroll["primary"].update(*anchor2)
            if dy or dx:
                out.scroll = (out.scroll[0] + dy, out.scroll[1] + dx)
                events.append(GestureEvent("primary_two_finger", "fire", hand, conf, action="scroll",
                                           detail={"dy": dy, "dx": dx}))
                out.detected["primary_two_finger"] = True
        else:
            self._scroll["primary"].release()
        self._emit(two, "primary_two_finger")
        events += two

        # -- cursor movement ---------------------------------------------
        out.cursor_pos = self._anchor(m, st)
        paused_pose = st.fist or st.open_palm
        out.cursor_move = bool(out.cursor_pos is not None and not paused_pose)
        out.precision = self.precision
        return events

    def _drop_primary(self, t_ms: float) -> list[GestureEvent]:
        events: list[GestureEvent] = []
        if self.click.dragging:
            events.append(GestureEvent("primary_drag", "end", "", 0.0, action="drag_end"))
        self.click.reset()
        for ch in self._channels.values():
            events += ch.force_release(t_ms)
        return events

    def _anchor(self, m: HandMetrics, st) -> tuple[float, float]:
        lms: tuple[Landmark, ...] = m.handedness.landmarks
        if st.pinch_index:
            # Midpoint of thumb+index tips is stable while pinching, so a click
            # never drags the pointer sideways.
            return ((lms[4].x + lms[8].x) * 0.5, (lms[4].y + lms[8].y) * 0.5)
        if st.point:
            return (lms[8].x, lms[8].y)
        if st.two_finger:
            return ((lms[8].x + lms[12].x) * 0.5, (lms[8].y + lms[12].y) * 0.5)
        return m.palm_center

    # ------------------------------------------------------------------
    def _process_secondary(self, m: HandMetrics, t_ms: float, out: GestureOutput, dt_s: float, hand: str) -> list[GestureEvent]:
        events: list[GestureEvent] = []
        st = self.static.classify(m, "secondary")
        conf = st.confidence
        out.secondary_pos = m.palm_center

        direction = self._swipe["secondary"].update(t_ms, *m.palm_center)
        if direction:
            name = f"secondary_swipe_{direction}"
            out.detected[name] = True
            events.append(GestureEvent(name, "fire", hand, conf, action="swipe"))

        steps = self._rotation["secondary"].update(t_ms, m.roll_deg, dt_s)
        if steps:
            out.volume_steps += steps
            out.detected["secondary_wrist_rotation"] = True

        pinch = self._channels["secondary_pinch"].update(st.pinch_index, conf, t_ms)
        self._emit(pinch, "secondary_pinch")
        events += pinch

        fist = self._channels["secondary_fist"].update(st.fist, conf, t_ms)
        if fist:
            out.detected["secondary_fist"] = True
        self._secondary_lock = bool(st.fist) and self.settings.secondary_lock_enabled
        self._emit(fist, "secondary_fist")
        events += fist

        hold = self._palm_hold.update(st.open_palm, conf, t_ms)
        if hold:
            out.detected["secondary_open_palm_hold"] = True
        self._emit(hold, "secondary_open_palm_hold")
        events += hold
        return events

    # ------------------------------------------------------------------
    def _process_dual(self, a: HandMetrics, b: HandMetrics, t_ms: float, out: GestureOutput) -> list[GestureEvent]:
        events: list[GestureEvent] = []
        conf = min(a.confidence, b.confidence)
        pinching = (
            self.static.state_for("primary").pinch_index.active
            and self.static.state_for("secondary").pinch_index.active
        )
        span = None
        if pinching:
            pa = _pinch_point(a)
            pb = _pinch_point(b)
            span = ((pa[0] - pb[0]) ** 2 + (pa[1] - pb[1]) ** 2) ** 0.5
        ticks = self._zoom.update(span)
        if ticks:
            out.zoom_ticks += ticks
            out.detected["dual_zoom"] = True
            events.append(GestureEvent("dual_zoom", "fire", "Both", conf, action="zoom",
                                       detail={"dy": ticks}))

        both_open = a.is_open_palm and b.is_open_palm
        angle = None
        if both_open:
            pa, pb = a.palm_center, b.palm_center
            import math

            angle = math.degrees(math.atan2(pb[1] - pa[1], pb[0] - pa[0]))
        steps = self._dual_rotate.update(angle)
        if steps:
            out.rotate_steps += steps
            out.detected["dual_rotate"] = True
            events.append(GestureEvent("dual_rotate", "fire", "Both", conf, action="rotate",
                                       detail={"steps": steps}))

        both_fist = a.is_fist and b.is_fist
        grab = self._channels["dual_grab_window"].update(both_fist, conf, t_ms)
        if grab:
            out.detected["dual_grab_window"] = True
        self._emit(grab, "dual_grab_window")
        events += grab

        # Two-hand deliberate upward push: both palms open and moving up together.
        push = both_open and self._swipe["primary"].update(t_ms, *a.palm_center) == "up"
        task = self._channels["dual_task_view"].update(bool(push), conf, t_ms)
        if task:
            out.detected["dual_task_view"] = True
        self._emit(task, "dual_task_view")
        events += task
        return events

    # ------------------------------------------------------------------
    def release_all(self, t_ms: float) -> list[GestureEvent]:
        events = self._drop_primary(t_ms)
        for ch in self._channels.values():
            events += ch.force_release(t_ms)
        self._palm_hold.reset()
        self._facial.reset()
        for d in self._swipe.values():
            d.reset()
        for r in self._rotation.values():
            r.reset()
        self._secondary_lock = False
        return events

    def toggle_precision(self) -> bool:
        self.precision = not self.precision
        return self.precision


def _pinch_point(m: HandMetrics) -> tuple[float, float]:
    lms = m.handedness.landmarks
    return ((lms[4].x + lms[8].x) * 0.5, (lms[4].y + lms[8].y) * 0.5)
