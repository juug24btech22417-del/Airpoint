"""Gesture orchestration: one call per processed frame -> intent + events.

This is the only place that knows how a hand pose, a swipe, a facial blendshape
and a head oscillation map onto a named gesture. It never injects input itself;
the engine routes the returned events through safety and the action executor.
"""

from __future__ import annotations

import logging
from collections import deque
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
from airpoint.tracking.hand_geometry import (
    PINCH_MIDDLE_CLOSE_MAX,
    PINCH_MIDDLE_OPEN_MAX,
    HandMetrics,
    compute_metrics,
    safe_pinch_thresholds,
)

log = logging.getLogger(__name__)

# A press pins the pointer to the point the user aimed at. It stays pinned for a
# moment after the release as well, so the button-up is injected where the user
# aimed instead of at an anchor that has already moved on.
PRESS_HOLD_MS = 140.0

# MediaPipe drops a hand for a frame or two when it moves fast or turns edge-on.
# A press or a drag has to survive that hiccup instead of being torn down.
HAND_LOST_GRACE_MS = 320.0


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
    # The pointer is pinned (mid-press or just after a click): the controller must
    # not add prediction lead, or the pointer keeps sliding past the target.
    cursor_hold: bool = False
    pinch_progress: float = 0.0
    pinch_middle_progress: float = 0.0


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
        # Anchor mode hysteresis: the cursor anchor must not flip between the
        # index tip and the palm centre every few frames, which is what made the
        # pointer jump around while the hand was held still.
        self._anchor_mode = "palm"
        self._anchor_mode_run = 0
        self._anchor_last: tuple[float, float] | None = None
        self._anchor_from: tuple[float, float] | None = None
        self._anchor_blend = 1.0
        # Pointer pinning: where the pointer was during the press, and where it
        # must stay for a moment after the release.
        self._pin_pos: tuple[float, float] | None = None
        self._hold_pos: tuple[float, float] | None = None
        self._hold_until = 0.0
        self._last_primary_at: float | None = None
        # Recent thumb<->middle distances, for the closing-motion right click.
        self._mid_hist: deque[tuple[float, float]] = deque(maxlen=48)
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
        # Clamp the pinch band. A saved or freshly calibrated threshold that is
        # too loose makes a resting hand look pinched, and the pointer starts
        # clicking everything it passes over.
        close, open_ = safe_pinch_thresholds(g.pinch_close, g.pinch_open)
        g.pinch_close, g.pinch_open = close, open_
        mid_close, mid_open = safe_pinch_thresholds(
            g.middle_pinch_close,
            g.middle_pinch_open,
            close_max=PINCH_MIDDLE_CLOSE_MAX,
            open_max=PINCH_MIDDLE_OPEN_MAX,
        )
        # Saved settings from before this fix carry the old 0.28/0.46 pair, which a
        # real thumb-on-middle pinch never reaches. Treat that exact pair as
        # "never tuned" and widen it instead of leaving right-click dead.
        if mid_close <= 0.285 and mid_open <= 0.47:
            mid_close, mid_open = (0.45, 0.65)
        g.middle_pinch_close, g.middle_pinch_open = mid_close, mid_open
        self.static.state_for("primary").configure("index", close, open_)
        self.static.state_for("primary").configure("middle", mid_close, mid_open)
        self.click.tap_max_ms = 320.0
        # Floored for saved settings: 420 ms cannot fit two confirmed pinch
        # cycles, so every double click was reported as two single clicks.
        if float(g.double_click_ms) < 450.0:
            g.double_click_ms = 500.0
        self.click.double_click_ms = float(g.double_click_ms)
        self.click.drag_hold_ms = max(220.0, float(g.drag_hold_ms))
        # Floor the drag distance: saved settings from before this fix carry 0.018,
        # which is less than the drift of a hand holding a pinch, so every click
        # would still become a drag for existing installs.
        self.click.drag_min_distance = max(0.04, float(g.drag_min_distance))
        # A quick tap is a click: the old 90 ms floor silently discarded every
        # tap that was quicker than that, so bubbles never burst. The pinch
        # detector already requires two confirming frames, so the press cannot be
        # a single noisy frame.
        if float(getattr(g, "click_min_press_ms", 90.0)) >= 85.0:
            g.click_min_press_ms = 60.0
        self.click.min_press_ms = max(55.0, float(getattr(g, "click_min_press_ms", 60.0)))
        self.click.confidence_min = conf
        for key in ("primary", "secondary"):
            self._swipe[key] = SwipeDetector(
                threshold=g.swipe_threshold,
                axis_lock=g.swipe_axis_lock,
                cooldown_ms=g.swipe_cooldown_ms,
            )
            self._rotation[key] = WristRotationDetector(degrees_per_step=g.rotation_degrees_per_step)
            # A wheel tick per 0.17 of the frame (gain 6) needed a huge hand sweep
            # before anything scrolled at all, so two-finger scrolling felt dead.
            self._scroll[key] = ScrollDetector(
                gain=max(8.0, float(g.scroll_gain) * 4.0), axis_lock=g.scroll_axis_lock
            )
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
                # Only mouse gestures are identified by their button; a scroll or
                # key gesture must not be reported as "left", which is the kind of
                # mislabelling that made a two-finger scroll look like a click.
                e.action = action.command or (
                    action.button if action.kind == "mouse" else action.kind
                )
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
            self._last_primary_at = t_ms
            events += self._process_primary(metrics["primary"], t_ms, out, primary.handedness.value)
        else:
            # A single missing frame must not tear down a click or a drag; only a
            # hand that is really gone releases the held button.
            events += self._lost_primary(t_ms, out)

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
        out.pinch_middle_progress = self.static.state_for("primary").pinch_middle.progress

        # -- click / double-click / drag ---------------------------------
        # The click must be measured at the point the pointer is drawn at. Using
        # the palm centre here made the pointer jump down and sideways the moment
        # a pinch started, and the click was injected at that wrong point.
        pos = self._anchor(m, st)
        motion = m.palm_center
        was_pressed = self.click.pressed
        click_events = self.click.update(st.pinch_index, t_ms, pos, conf, hand, motion=motion)
        if self.click.dragging:
            # Follow the palm from where the pointer was pinned, so the thing you
            # grabbed stays under the cursor instead of jumping to the fingertip.
            dragged = self.click.drag_position(motion)
            if dragged is not None:
                pos = dragged
        if self.click.pressed:
            self._pin_pos = self.click.press_pos if not self.click.dragging else pos
        elif was_pressed:
            # Released this frame: hold the pointer where it was for the click.
            self._hold_pos = self._pin_pos or pos
            self._hold_until = t_ms + PRESS_HOLD_MS
            self._pin_pos = None
        self._emit(click_events, "primary_pinch")
        events += click_events

        # The closing test only counts while the index is still extended: a hand
        # closing into a fist also brings the middle finger toward the thumb, and
        # that must never right-click.
        closing = (
            m.fingers["index"].extended
            and not st.fist
            and not st.open_palm
            and self._middle_closing(m.thumb_middle_ratio, t_ms)
        )
        middle = st.pinch_middle or closing
        if middle:
            out.pinch_middle_progress = max(out.pinch_middle_progress, 0.85)
        right = self._channels["primary_middle_pinch"].update(middle, conf, t_ms)
        self._emit(right, "primary_middle_pinch")
        events += right

        palm = self._channels["primary_open_palm"].update(st.open_palm, conf, t_ms)
        self._emit(palm, "primary_open_palm")
        events += palm
        # End a drag on a *confirmed* open palm (the channel is debounced), never
        # on one noisy frame: that single frame is what dropped drags while the
        # pinch was still held.
        if self._channels["primary_open_palm"].active and self.click.dragging:
            self._hold_pos = pos
            self._hold_until = t_ms + PRESS_HOLD_MS
            self._pin_pos = None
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
        # Hold the pointer still for the duration of a press that has not become a
        # drag. A hand always drifts a little while pinching, and without this the
        # click lands next to what the user aimed at.
        if self.click.pressed and not self.click.dragging and self.click.press_pos is not None:
            pos = self.click.press_pos
            out.cursor_hold = True
        elif self._hold_pos is not None:
            if t_ms <= self._hold_until:
                pos = self._hold_pos
                out.cursor_hold = True
            else:
                self._hold_pos = None
        out.cursor_pos = pos
        paused_pose = st.fist or st.open_palm
        out.cursor_move = bool(out.cursor_pos is not None and not paused_pose)
        out.precision = self.precision
        return events

    def _middle_closing(self, ratio: float, t_ms: float) -> bool:
        """Right click from a thumb that closes on the middle finger.

        A real pinch bottoms out near 0.30-0.45 palm units, but a slightly larger
        hand or a thumb landing on the finger's pad can stop short of the static
        threshold, and then the gesture was invisible. Requiring a *closing*
        movement (0.10 within ~180 ms) lets that pinch register without loosening
        the static band - a pointing hand's thumb is not moving, so it cannot
        right-click by itself.
        """
        self._mid_hist.append((t_ms, ratio))
        while self._mid_hist and t_ms - self._mid_hist[0][0] > 420.0:
            self._mid_hist.popleft()
        earlier = None
        for ts, value in self._mid_hist:
            if t_ms - ts >= 180.0:
                earlier = value
                break
        if earlier is None:
            return False
        return (earlier - ratio) >= 0.10 and ratio <= 0.62

    def _lost_primary(self, t_ms: float, out: GestureOutput) -> list[GestureEvent]:
        """The primary hand was not detected in this frame.

        Detection drops out for a frame or two all the time (fast motion, a turned
        wrist, a hand passing behind another). While a press or drag is live and
        the gap is short, the pointer simply stays where it was; only a real loss
        releases the button.
        """
        recent = (
            self._last_primary_at is not None
            and (t_ms - self._last_primary_at) <= HAND_LOST_GRACE_MS
        )
        if recent and (self.click.pressed or self.click.dragging):
            held = self._pin_pos or self.click.press_pos
            out.cursor_pos = held
            out.cursor_move = held is not None
            out.cursor_hold = held is not None
            return []
        events = self._drop_primary(t_ms)
        self.static.state_for("primary").pinch_index.reset()
        self.static.state_for("primary").pinch_middle.reset()
        self._last_primary_at = None
        return events

    def _drop_primary(self, t_ms: float) -> list[GestureEvent]:
        events: list[GestureEvent] = []
        self._reset_anchor()
        if self.click.dragging:
            events.append(GestureEvent("primary_drag", "end", "", 0.0, action="drag_end"))
        self.click.reset()
        for ch in self._channels.values():
            events += ch.force_release(t_ms)
        return events

    def _reset_anchor(self) -> None:
        self._anchor_mode = "palm"
        self._anchor_mode_run = 0
        self._anchor_last = None
        self._anchor_from = None
        self._anchor_blend = 1.0
        self._pin_pos = None
        self._hold_pos = None
        self._hold_until = 0.0
        self._mid_hist.clear()

    def _anchor(self, m: HandMetrics, st) -> tuple[float, float]:
        """Pick the point that drives the pointer.

        The index fingertip is the anchor for every aiming pose - pointing,
        pinching, two fingers up - and it takes effect on the same frame. Anything
        that delayed or replaced it (a palm-centre anchor, or waiting three frames
        to switch) moved the pointer by several centimetres exactly when a click
        started, which is what threw every press off target. Only losing the index
        tip (a closing fist) is debounced, and glides in, so a marginal "index
        extended" reading cannot make the pointer flicker.
        """
        lms: tuple[Landmark, ...] = m.handedness.landmarks
        tip = (lms[8].x, lms[8].y)
        pointing = bool(
            st.pinch_index or st.two_finger or st.point or m.fingers["index"].extended
        )
        if pointing:
            self._anchor_mode = "index"
            self._anchor_mode_run = 0
            raw = tip
        else:
            if self._anchor_mode == "index":
                self._anchor_mode_run += 1
                if self._anchor_mode_run >= 3:
                    self._anchor_mode = "palm"
                    self._anchor_mode_run = 0
                    self._anchor_from = self._anchor_last
                    self._anchor_blend = 0.0
            raw = tip if self._anchor_mode == "index" else m.palm_center

        if self._anchor_from is not None and self._anchor_blend < 1.0:
            self._anchor_blend = min(1.0, self._anchor_blend + 0.28)
            t = self._anchor_blend
            t = t * t * (3.0 - 2.0 * t)  # smoothstep, no velocity discontinuity
            raw = (
                self._anchor_from[0] + (raw[0] - self._anchor_from[0]) * t,
                self._anchor_from[1] + (raw[1] - self._anchor_from[1]) * t,
            )
            if self._anchor_blend >= 1.0:
                self._anchor_from = None
        self._anchor_last = raw
        return raw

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
        self._reset_anchor()
        return events

    def toggle_precision(self) -> bool:
        self.precision = not self.precision
        return self.precision


def _pinch_point(m: HandMetrics) -> tuple[float, float]:
    lms = m.handedness.landmarks
    return ((lms[4].x + lms[8].x) * 0.5, (lms[4].y + lms[8].y) * 0.5)
