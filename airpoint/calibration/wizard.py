"""Interactive calibration: stepped collection of real measurements.

Every step collects evidence from live tracking and refuses to advance until it
has enough. Nothing is estimated or faked: if a step cannot collect (no hand, no
face), it says so and stays put - or skips itself with a plain explanation when
the hardware cannot deliver the data at all.

Steps can be completed individually, which is what lets users recalibrate just
their head neutral or pinch threshold without redoing everything.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from enum import Enum

from airpoint.core.types import TrackingFrame
from airpoint.gestures.recognizer import GestureOutput
from airpoint.tracking.hand_geometry import compute_metrics, safe_pinch_thresholds
from airpoint.tracking.head_pose import HeadPoseEstimator


class StepKind(str, Enum):
    CAMERA = "camera"
    POSITIONING = "positioning"
    LIGHTING = "lighting"
    HANDS = "hands"
    RANGE = "range"
    HEAD_NEUTRAL = "head_neutral"
    HEAD_RANGE = "head_range"
    PINCH = "pinch"
    SENSITIVITY = "sensitivity"
    CLICK_PRACTICE = "click_practice"
    DWELL = "dwell"
    SUMMARY = "summary"


@dataclass(frozen=True)
class Step:
    id: StepKind
    title: str
    description: str
    hint: str = ""
    required: bool = True
    min_seconds: float = 1.0

    def as_dict(self) -> dict:
        return {
            "id": self.id.value,
            "title": self.title,
            "description": self.description,
            "hint": self.hint,
            "required": self.required,
            "min_seconds": self.min_seconds,
        }


STEPS: list[Step] = [
    Step(StepKind.CAMERA, "Camera", "Pick the camera Airpoint should use.",
         "A frame arrives the moment tracking starts.", min_seconds=0.0),
    Step(StepKind.POSITIONING, "Positioning", "Sit so your face and hands are inside the frame.",
         "Keep your primary hand relaxed in view, about an arm's length from the camera.", min_seconds=2.0),
    Step(StepKind.LIGHTING, "Lighting & quality", "Check that tracking confidence is steady.",
         "Face a window or a lamp. Backlight (a bright screen behind you) lowers confidence.", min_seconds=2.0),
    Step(StepKind.HANDS, "Hand identification", "Show both hands so Airpoint learns your left and right.",
         "If only one hand is visible the step still passes, but two-hand gestures stay off.", min_seconds=2.0),
    Step(StepKind.RANGE, "Comfortable range", "Move your hand to the four corners of a comfortable box.",
         "Sweep left, right, up and down without stretching. This becomes your screen area.", min_seconds=2.5),
    Step(StepKind.HEAD_NEUTRAL, "Neutral head pose", "Look straight ahead and relax.",
         "Needs face tracking. Hold still for about a second.", min_seconds=1.5),
    Step(StepKind.HEAD_RANGE, "Head range", "Turn your head left, right, up and down.",
         "Small movements are enough - do not strain your neck.", min_seconds=3.0),
    Step(StepKind.PINCH, "Pinch calibration", "Pinch thumb and index finger a few times.",
         "Fully close the pinch, then open your hand wide between pinches.", min_seconds=2.0),
    Step(StepKind.SENSITIVITY, "Cursor reach", "Sweep your finger across your whole comfortable area.",
         "Watch the dot on this page: it must reach every corner of the pad.", min_seconds=2.5),
    Step(StepKind.CLICK_PRACTICE, "Click & drag practice", "Pinch to click and hold to drag.",
         "Two clean pinches complete the step; a pinch held while moving counts as a drag.", min_seconds=3.0),
    Step(StepKind.DWELL, "Dwell clicking", "Hold the pointer still on the target.",
         "Rest the dot inside the circle on this page and let your hand settle.", min_seconds=2.0),
    Step(StepKind.SUMMARY, "Ready", "Review your measurements.", "Press Apply values to save them.", min_seconds=0.0),
]


@dataclass
class StepState:
    step: Step
    completed: bool = False
    skipped: bool = False
    started_at: float = 0.0
    elapsed_s: float = 0.0
    frames: int = 0
    message: str = ""

    @property
    def progress(self) -> float:
        if self.step.min_seconds <= 0:
            return 1.0 if self.completed else 0.0
        return min(1.0, self.elapsed_s / self.step.min_seconds)


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(len(ordered) * fraction)))
    return ordered[index]


def expand_region(
    x0: float, y0: float, x1: float, y1: float, min_w: float = 0.50, min_h: float = 0.40
) -> list[float]:
    """Grow a measured box to a usable mapping region without moving its centre.

    The region divides a tiny hand movement across the whole screen. Recording only
    the box the user happened to sweep makes that division very aggressive, which
    amplifies every last millimetre of landmark noise into visible cursor jitter.
    The box is therefore widened to a minimum size (centred on what was measured,
    shifted rather than shrunk at the frame edges).
    """
    cx = (x0 + x1) * 0.5
    cy = (y0 + y1) * 0.5
    w = min(1.0, max(x1 - x0, min_w))
    h = min(1.0, max(y1 - y0, min_h))
    x0, x1 = cx - w * 0.5, cx + w * 0.5
    y0, y1 = cy - h * 0.5, cy + h * 0.5
    if x0 < 0.0:
        x1 -= x0
        x0 = 0.0
    if x1 > 1.0:
        x0 -= x1 - 1.0
        x1 = 1.0
    if y0 < 0.0:
        y1 -= y0
        y0 = 0.0
    if y1 > 1.0:
        y0 -= y1 - 1.0
        y1 = 1.0
    return [round(max(0.0, x0), 3), round(max(0.0, y0), 3),
            round(min(1.0, x1), 3), round(min(1.0, y1), 3)]


class CalibrationWizard:
    """Drives the wizard and yields the measured calibration values."""

    # Evidence windows. These are deliberately forgiving: a real hand is never
    # perfectly still and a laptop camera is noisy, so demanding exact geometry
    # would leave every user stuck on a step forever.
    RANGE_SPAN = (0.22, 0.16)
    REACH_SPAN = (0.28, 0.20)
    STILL_SPREAD = 0.025          # normalized units across the stillness window
    STILL_FRAMES = 18
    PINCH_CYCLES = 2
    FACE_TIMEOUT_S = 15.0

    def __init__(
        self,
        primary_side: str = "Right",
        steps: list[Step] | None = None,
        require_face: bool = True,
    ) -> None:
        self.primary_side = "Left" if str(primary_side).lower().startswith("l") else "Right"
        # Face tracking is optional. When it is off the head steps can never
        # collect data, so they say so instead of hanging forever.
        self.require_face = bool(require_face)
        self.steps = steps or STEPS
        self.state: list[StepState] = [StepState(s) for s in self.steps]
        self.index = 0
        self.values: dict = {}
        self.estimator = HeadPoseEstimator(smoothing=0.2)
        self._neutral_samples: list[tuple[float, float, float]] = []
        self._range_samples: list[tuple[float, float]] = []
        self._head_samples: list[tuple[float, float]] = []
        self._pinch_closed: list[float] = []
        self._pinch_open: list[float] = []
        self._pinch_cycles = 0
        self._pinch_closed_run = 0
        self._pinch_floor = 1.0
        self._reach_samples: list[tuple[float, float]] = []
        self._dwell_samples: list[tuple[float, float]] = []
        self._confidence: list[float] = []
        self._hand_seq: list[tuple[bool, bool]] = []
        self._clicks = 0
        self._dragging_seen = False
        self._face_frames = 0
        self._step_frames = 0
        # Live numbers for the current step, so the Calibration page can draw a
        # target and a progress ring instead of only text.
        self._detail: dict = {}
        # feed() runs on the inference thread while the UI reads as_dict(), so a
        # short lock keeps a half-updated wizard out of the QML layer.
        self._lock = threading.RLock()
        self._enter(0)

    # ------------------------------------------------------------------
    @property
    def current(self) -> StepState:
        return self.state[self.index]

    @property
    def done(self) -> bool:
        return all(s.completed or s.skipped for s in self.state)

    def as_dict(self) -> dict:
        with self._lock:
            return {
                "index": self.index,
                "total": len(self.state),
                "done": self.done,
                "steps": [
                    {
                        "id": s.step.id.value,
                        "title": s.step.title,
                        "description": s.step.description,
                        "hint": s.step.hint,
                        "required": s.step.required,
                        "completed": s.completed,
                        "skipped": s.skipped,
                        "progress": round(s.progress, 2),
                        "message": s.message,
                        "active": i == self.index,
                    }
                    for i, s in enumerate(self.state)
                ],
                "values": self.summary_values(),
                "detail": dict(self._detail),
            }

    # ------------------------------------------------------------------
    def _enter(self, index: int) -> None:
        """Move to a step and clear the buffers that belong to a measurement.

        Without this a step re-entered after `Back` would still hold the samples
        from the previous visit and could complete itself instantly with stale
        data - which looks like the wizard accepting nothing at all.
        """
        if not 0 <= index < len(self.state):
            return
        self.index = index
        st = self.state[index]
        st.started_at = 0.0
        st.elapsed_s = 0.0
        st.frames = 0
        self._neutral_samples.clear()
        self._range_samples.clear()
        self._head_samples.clear()
        self._pinch_closed.clear()
        self._pinch_open.clear()
        self._reach_samples.clear()
        self._dwell_samples.clear()
        self._confidence.clear()
        self._hand_seq.clear()
        self._pinch_cycles = 0
        self._pinch_closed_run = 0
        self._pinch_floor = 1.0
        self._clicks = 0
        self._dragging_seen = False
        self._step_frames = 0
        self._detail = {}
        if st.step.id is StepKind.SUMMARY:
            st.completed = True
            st.elapsed_s = st.step.min_seconds
            missing = [
                s.step.title
                for s in self.state
                if s.step.required and not s.completed and not s.skipped
            ]
            st.message = (
                "Every step has evidence. Press Apply values to save it."
                if not missing
                else "Not measured yet: " + ", ".join(missing) + ". Press Apply values to keep what you have."
            )

    # ------------------------------------------------------------------
    def feed(self, frame: TrackingFrame | None, out: GestureOutput, t_ms: float) -> None:
        """Feed one processed frame into the active step's collector."""
        with self._lock:
            self._feed_locked(frame, out, t_ms)

    def _feed_locked(self, frame: TrackingFrame | None, out: GestureOutput, t_ms: float) -> None:
        st = self.current
        kind = st.step.id
        hands = frame.result.hands if frame else []
        face = frame.result.face if frame else None

        if kind is StepKind.SUMMARY:
            # The final step collects nothing; reaching it *is* the result.
            # Leaving it uncompleted is what used to strand users on "Ready".
            st.completed = True
            if not st.message:
                st.message = "Press Apply values to save the measurements."
            return
        if st.completed or st.skipped:
            return
        if not st.started_at:
            st.started_at = t_ms
        st.elapsed_s = max(0.0, (t_ms - st.started_at) / 1000.0)
        st.frames += 1
        self._step_frames += 1

        left = any(h.handedness.value == "Left" for h in hands)
        right = any(h.handedness.value == "Right" for h in hands)
        primary_seen = right if self.primary_side == "Right" else left
        if face is not None:
            self._face_frames += 1
        self._confidence.append(out.confidence)
        if len(self._confidence) > 120:
            del self._confidence[:-60]
        self._hand_seq.append((left, right))
        if len(self._hand_seq) > 240:
            del self._hand_seq[:-120]

        if kind in (StepKind.HEAD_NEUTRAL, StepKind.HEAD_RANGE) and not self.require_face:
            st.skipped = True
            st.message = (
                "Face tracking is off, so head calibration has nothing to measure. "
                "Turn on face tracking in Settings to calibrate head control."
            )
            return
        if kind in (StepKind.HEAD_NEUTRAL, StepKind.HEAD_RANGE) and self._face_frames == 0:
            if st.elapsed_s >= self.FACE_TIMEOUT_S:
                st.skipped = True
                st.message = (
                    "No face was detected in this step, so head calibration was skipped. "
                    "Check the camera angle, or turn face tracking off if you do not need it."
                )
            else:
                st.message = "Waiting for a face - look towards the camera."
            return

        if kind is StepKind.CAMERA:
            if frame is not None:
                shape = getattr(frame.frame, "shape", (0, 0, 0))
                self.values["camera_size"] = [shape[1], shape[0]]
                st.completed = True
                st.message = "Camera delivering frames."

        elif kind is StepKind.POSITIONING:
            if primary_seen and (face is not None or not self.require_face):
                st.message = "In frame."
                if st.elapsed_s >= st.step.min_seconds:
                    st.completed = True
                    st.message = "Positioning confirmed."
            elif primary_seen:
                st.message = "Hand seen. Move your face into the camera view."
                if st.elapsed_s >= 12.0:
                    # Hands work without a face, so do not trap the user here.
                    st.completed = True
                    st.message = (
                        "Hands confirmed. No face was detected, so head control needs "
                        "face tracking enabled before it can work."
                    )
            else:
                st.message = "Show your primary hand to the camera."

        elif kind is StepKind.LIGHTING:
            recent = self._confidence[-30:]
            avg = sum(recent) / max(1, len(recent))
            if not primary_seen:
                st.message = "Show your primary hand so confidence can be measured."
            else:
                st.message = f"Tracking confidence {avg:.2f}"
                st.message += " - good." if avg >= 0.55 else (" - workable." if avg >= 0.35 else " - improve lighting.")
                if avg >= 0.35 and st.elapsed_s >= st.step.min_seconds:
                    self.values["tracking_confidence"] = round(avg, 3)
                    st.completed = True
                    st.message = f"Tracking confidence {avg:.2f} is steady."

        elif kind is StepKind.HANDS:
            recent = self._hand_seq[-24:]
            both = sum(1 for l, r in recent if l and r)
            mine = sum(1 for l, r in recent if (r if self.primary_side == "Right" else l))
            if len(recent) >= 12:
                if both >= max(8, int(0.45 * len(recent))):
                    self.values["hands"] = "both"
                    st.completed = True
                    st.message = "Both hands identified."
                elif mine >= int(0.8 * len(recent)) and st.elapsed_s >= st.step.min_seconds:
                    self.values["hands"] = "primary"
                    st.completed = True
                    st.message = (
                        "Primary hand identified. Only one hand was visible, so two-hand "
                        "gestures stay off until both are seen."
                    )
                else:
                    st.message = f"Primary hand {mine}/{len(recent)} frames, both hands {both}/{len(recent)}."
            else:
                st.message = "Show your primary hand, then your other hand."

        elif kind is StepKind.RANGE:
            if out.cursor_pos is not None:
                self._range_samples.append(out.cursor_pos)
                if len(self._range_samples) > 400:
                    del self._range_samples[:-200]
            if len(self._range_samples) >= 12:
                xs = [p[0] for p in self._range_samples]
                ys = [p[1] for p in self._range_samples]
                w, h = max(xs) - min(xs), max(ys) - min(ys)
                self._detail = {
                    "kind": "range",
                    "span": [round(w, 3), round(h, 3)],
                    "need": list(self.RANGE_SPAN),
                }
                st.message = f"Range {w:.2f} x {h:.2f} - keep sweeping to the corners."
                if w >= self.RANGE_SPAN[0] and h >= self.RANGE_SPAN[1] and st.elapsed_s >= st.step.min_seconds:
                    pad = 0.02
                    self.values["region"] = expand_region(
                        max(0.0, min(xs) - pad), max(0.0, min(ys) - pad),
                        min(1.0, max(xs) + pad), min(1.0, max(ys) + pad),
                    )
                    st.completed = True
                    st.message = "Comfortable movement range recorded."
            elif not primary_seen:
                st.message = "Show your primary hand to the camera."

        elif kind is StepKind.HEAD_NEUTRAL:
            if face is not None:
                pose = self.estimator.estimate(face)
                if pose is not None:
                    self._neutral_samples.append((pose.yaw, pose.pitch, pose.roll))
            need = 12
            st.message = f"Hold still: {min(len(self._neutral_samples), need)}/{need}"
            if len(self._neutral_samples) >= need and st.elapsed_s >= st.step.min_seconds:
                n = len(self._neutral_samples)
                neutral = [sum(s[i] for s in self._neutral_samples) / n for i in range(3)]
                self.values["head_neutral"] = [round(v, 2) for v in neutral]
                st.completed = True
                st.message = "Neutral head pose saved."

        elif kind is StepKind.HEAD_RANGE:
            if out.head_offset is not None:
                self._head_samples.append(out.head_offset)
            st.message = "Turn your head left, right, up and down."
            if len(self._head_samples) > 8:
                ys = [s[0] for s in self._head_samples]
                ps = [s[1] for s in self._head_samples]
                yaw_span = max(ys) - min(ys)
                pitch_span = max(ps) - min(ps)
                st.message = f"Yaw {yaw_span:.0f} deg / Pitch {pitch_span:.0f} deg"
                if yaw_span >= 15 and pitch_span >= 10:
                    self.values["head_yaw_range"] = round(min(60.0, yaw_span / 2), 1)
                    self.values["head_pitch_range"] = round(min(45.0, pitch_span / 2), 1)
                    st.completed = True
                    st.message = "Head movement range recorded."

        elif kind is StepKind.PINCH:
            if primary_seen:
                obs = next(h for h in hands if h.handedness.value == self.primary_side)
                m = compute_metrics(obs, frame.result.aspect if frame else 16 / 9)
                ratio = m.thumb_index_ratio
                self._pinch_floor = min(self._pinch_floor, ratio)
                # The close probe follows the tightest pinch actually seen, so a
                # hand that cannot close below 0.32 can still calibrate.
                probe = min(0.34, self._pinch_floor + 0.06)
                if ratio <= probe:
                    self._pinch_closed_run += 1
                    self._pinch_closed.append(ratio)
                else:
                    if self._pinch_closed_run >= 2:
                        self._pinch_cycles += 1
                        self._pinch_closed_run = 0
                    self._pinch_open.append(ratio)
                self._detail = {
                    "kind": "pinch",
                    "cycles": min(self._pinch_cycles, self.PINCH_CYCLES),
                    "need": self.PINCH_CYCLES,
                    "gap": round(ratio, 3),
                }
                st.message = (
                    f"Closings counted {min(self._pinch_cycles, self.PINCH_CYCLES)}/{self.PINCH_CYCLES} "
                    f"- current gap {ratio:.2f}. Open your hand wide between pinches."
                )
            else:
                st.message = "Show your primary hand to the camera."
            if (st.elapsed_s >= st.step.min_seconds and self._pinch_cycles >= self.PINCH_CYCLES
                    and len(self._pinch_closed) >= 3 and len(self._pinch_open) >= 6):
                closed = _median(self._pinch_closed)
                opened = _percentile(self._pinch_open, 0.8)
                if opened - closed < 0.12:
                    st.message = (
                        f"Pinch measured at {closed:.2f}, open hand at {opened:.2f}. "
                        "Open your whole hand between pinches so the two can be told apart."
                    )
                else:
                    # Sit the thresholds between the measured pinch and the
                    # measured open pose, biased toward the closed pose so a
                    # resting hand can never reach them.
                    close = closed + 0.25 * (opened - closed)
                    open_ = closed + 0.65 * (opened - closed)
                    close, open_ = safe_pinch_thresholds(close, open_)
                    self.values["pinch_close"] = close
                    self.values["pinch_open"] = open_
                    st.completed = True
                    st.message = (
                        f"Pinch thresholds calibrated ({close:.2f} / {open_:.2f}) "
                        f"from {self._pinch_cycles} real pinches."
                    )

        elif kind is StepKind.SENSITIVITY:
            if out.cursor_pos is not None:
                self._reach_samples.append(out.cursor_pos)
                if len(self._reach_samples) > 400:
                    del self._reach_samples[:-200]
            st.message = "Sweep your finger to every edge of your comfortable area."
            if len(self._reach_samples) > 10:
                xs = [p[0] for p in self._reach_samples]
                ys = [p[1] for p in self._reach_samples]
                span_x, span_y = max(xs) - min(xs), max(ys) - min(ys)
                self._detail = {
                    "kind": "reach",
                    "span": [round(span_x, 3), round(span_y, 3)],
                    "need": list(self.REACH_SPAN),
                }
                st.message = f"Reach {span_x:.2f} x {span_y:.2f} of the frame"
                if (span_x >= self.REACH_SPAN[0] and span_y >= self.REACH_SPAN[1]
                        and st.elapsed_s >= st.step.min_seconds):
                    # Record what was actually measured; no invented gain value.
                    self.values["cursor_reach"] = [round(span_x, 3), round(span_y, 3)]
                    st.completed = True
                    st.message = "Full reach confirmed. The region step maps this to your screen."

        elif kind is StepKind.CLICK_PRACTICE:
            for e in out.events:
                if e.gesture == "primary_pinch" and e.action in ("left_click", "double_click"):
                    self._clicks += 1
                if e.gesture == "primary_drag" and e.phase == "start":
                    self._dragging_seen = True
            st.message = f"Clicks {min(self._clicks, 2)}/2, drag {'yes' if self._dragging_seen else 'not yet'}"
            if self._clicks >= 2 and st.elapsed_s >= st.step.min_seconds:
                st.completed = True
                self.values["click_practice"] = {"clicks": self._clicks, "drag": self._dragging_seen}

        elif kind is StepKind.DWELL:
            # Measure real stillness: the whole recent window of pointer positions
            # must stay inside a small box. Counting frames that merely *have* a
            # position (or demanding an exact radius per frame) is not evidence -
            # one noisy frame used to reset the counter forever.
            if out.cursor_pos is not None:
                self._dwell_samples.append(out.cursor_pos)
                if len(self._dwell_samples) > self.STILL_FRAMES * 2:
                    del self._dwell_samples[:-self.STILL_FRAMES]
            window = self._dwell_samples[-self.STILL_FRAMES:]
            if len(window) >= self.STILL_FRAMES // 2:
                xs = [p[0] for p in window]
                ys = [p[1] for p in window]
                side = max(max(xs) - min(xs), max(ys) - min(ys))
                still = len(window) if side <= self.STILL_SPREAD else 0
                self._detail = {
                    "kind": "dwell",
                    "still": still,
                    "need": self.STILL_FRAMES,
                    "spread": round(side, 3),
                }
                st.message = f"Hold the pointer still: {still}/{self.STILL_FRAMES} frames (movement {side:.3f})"
                if still >= self.STILL_FRAMES and st.elapsed_s >= st.step.min_seconds:
                    frame_s = st.elapsed_s / max(1, st.frames)
                    self.values["dwell_hold_ms"] = round(still * frame_s * 1000.0)
                    st.completed = True
                    st.message = "Stable hold confirmed - dwell clicking will work here."
            else:
                st.message = "Point at the screen and hold still."

    # ------------------------------------------------------------------
    def next(self, force: bool = False) -> bool:
        st = self.current
        # A step that was auto-skipped (for example head steps when face tracking
        # is off) may be stepped past; it never collected evidence to complete.
        if not st.completed and not st.skipped and not force and st.step.required:
            return False
        if self.index < len(self.state) - 1:
            self._enter(self.index + 1)
            return True
        return False

    def back(self) -> bool:
        if self.index > 0:
            self._enter(self.index - 1)
            return True
        return False

    def go_to(self, index: int) -> bool:
        if 0 <= index < len(self.state):
            self._enter(index)
            return True
        return False

    def skip(self) -> bool:
        self.current.skipped = True
        return self.next(force=True)

    def reset(self) -> None:
        self.__init__(primary_side=self.primary_side, steps=self.steps,  # type: ignore[misc]
                      require_face=self.require_face)

    # ------------------------------------------------------------------
    def summary_values(self) -> dict:
        with self._lock:
            return dict(self.values)

    def final_report(self) -> dict:
        completed = sum(1 for s in self.state if s.completed)
        applicable = sum(1 for s in self.state if s.step.required)
        return {
            "complete": self.done,
            "steps_completed": completed,
            "steps_total": len(self.state),
            "required_total": applicable,
            "values": self.summary_values(),
            "notes": [s.message for s in self.state if s.message],
        }
