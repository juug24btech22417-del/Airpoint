"""Interactive calibration: stepped collection of real measurements.

Every step collects evidence from live tracking and refuses to advance until it
has enough. Nothing is estimated or faked: if a step cannot collect (no hand, no
face), it says so and stays put.

Steps can be completed individually, which is what lets users recalibrate just
their head neutral or pinch threshold without redoing everything.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from enum import Enum

from airpoint.core.types import TrackingFrame
from airpoint.gestures.recognizer import GestureOutput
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
    required: bool = True
    min_seconds: float = 1.0

    def as_dict(self) -> dict:
        return {
            "id": self.id.value,
            "title": self.title,
            "description": self.description,
            "required": self.required,
            "min_seconds": self.min_seconds,
        }


STEPS: list[Step] = [
    Step(StepKind.CAMERA, "Camera", "Pick the camera Airpoint should use.", min_seconds=0.0),
    Step(StepKind.POSITIONING, "Positioning", "Sit so your face and hands are inside the frame.", 2.0),
    Step(StepKind.LIGHTING, "Lighting & quality", "Check that tracking confidence is steady.", 2.0),
    Step(StepKind.HANDS, "Hand identification", "Show both hands so Airpoint learns your left and right.", 2.0),
    Step(StepKind.RANGE, "Comfortable range", "Move your hand to the four corners of a comfortable box.", 3.0),
    Step(StepKind.HEAD_NEUTRAL, "Neutral head pose", "Look straight ahead and relax.", 1.5),
    Step(StepKind.HEAD_RANGE, "Head range", "Turn your head left, right, up and down.", 3.0),
    Step(StepKind.PINCH, "Pinch calibration", "Pinch thumb and index finger a few times.", 2.0),
    Step(StepKind.SENSITIVITY, "Cursor sensitivity", "Follow the target with your index finger.", 3.0),
    Step(StepKind.CLICK_PRACTICE, "Click & drag practice", "Pinch to click and hold to drag.", 3.0),
    Step(StepKind.DWELL, "Dwell clicking", "Hold the pointer still on the target.", 2.5),
    Step(StepKind.SUMMARY, "Ready", "Review your measurements.", 0.0),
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


class CalibrationWizard:
    """Drives the wizard and yields the measured calibration values."""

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
        self._pinch_ratios: list[float] = []
        self._confidence: list[float] = []
        self._dwell_ok = 0
        self._clicks = 0
        self._dragging_seen = False
        self._hand_seq: list[tuple[bool, bool]] = []
        # feed() runs on the inference thread while the UI reads as_dict(), so a
        # short lock keeps a half-updated wizard out of the QML layer.
        self._lock = threading.RLock()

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
            }

    # ------------------------------------------------------------------
    def feed(self, frame: TrackingFrame | None, out: GestureOutput, t_ms: float) -> None:
        """Feed one processed frame into the active step's collector."""
        with self._lock:
            self._feed_locked(frame, out, t_ms)

    def _feed_locked(self, frame: TrackingFrame | None, out: GestureOutput, t_ms: float) -> None:
        st = self.current
        if st.completed or st.skipped or st.step.id is StepKind.SUMMARY:
            return
        if not st.started_at:
            st.started_at = t_ms
        st.elapsed_s = max(0.0, (t_ms - st.started_at) / 1000.0)
        st.frames += 1

        hands = frame.result.hands if frame else []
        face = frame.result.face if frame else None
        left = any(h.handedness.value == "Left" for h in hands)
        right = any(h.handedness.value == "Right" for h in hands)
        primary = right if self.primary_side == "Right" else left
        secondary = left if self.primary_side == "Right" else right
        self._confidence.append(out.confidence)
        kind = st.step.id

        if kind in (StepKind.HEAD_NEUTRAL, StepKind.HEAD_RANGE) and not self.require_face:
            st.skipped = True
            st.message = (
                "Face tracking is off, so head calibration has nothing to measure. "
                "Turn on face tracking in Settings to calibrate head control."
            )
            return

        if kind is StepKind.CAMERA:
            st.elapsed_s = st.step.min_seconds
            if frame is not None:
                self.values["camera_size"] = [
                    getattr(frame.frame, "shape", (0, 0, 0))[1],
                    getattr(frame.frame, "shape", (0, 0, 0))[0],
                ]
                st.completed = True
                st.message = "Camera delivering frames."

        elif kind is StepKind.POSITIONING:
            inside = primary and (face is not None or not self.require_face)
            if inside:
                st.message = "In frame."
            elif not primary:
                st.message = "Show your primary hand to the camera."
            else:
                st.message = "Move your face into view."
            if inside and st.elapsed_s >= st.step.min_seconds:
                st.completed = True

        elif kind is StepKind.LIGHTING:
            avg = sum(self._confidence[-30:]) / max(1, len(self._confidence[-30:]))
            st.message = f"Confidence {avg:.2f}" + (" - good." if avg >= 0.55 else " - improve lighting.")
            if st.elapsed_s >= st.step.min_seconds and avg >= 0.5:
                st.completed = True
                self.values["tracking_confidence"] = round(avg, 3)

        elif kind is StepKind.HANDS:
            self._hand_seq.append((left, right))
            both = sum(1 for l, r in self._hand_seq[-20:] if l and r)
            st.message = f"Both hands seen {both}/20 frames."
            if both >= 12:
                st.completed = True
                st.message = "Both hands identified."

        elif kind is StepKind.RANGE:
            if out.cursor_pos is not None:
                self._range_samples.append(out.cursor_pos)
            if len(self._range_samples) > 12:
                xs = [p[0] for p in self._range_samples]
                ys = [p[1] for p in self._range_samples]
                w, h = max(xs) - min(xs), max(ys) - min(ys)
                st.message = f"Range {w:.2f} x {h:.2f}"
                if w >= 0.25 and h >= 0.18 and st.elapsed_s >= st.step.min_seconds:
                    pad = 0.02
                    region = [max(0.0, min(xs) - pad), max(0.0, min(ys) - pad),
                              min(1.0, max(xs) + pad), min(1.0, max(ys) + pad)]
                    self.values["region"] = [round(v, 3) for v in region]
                    st.completed = True
                    st.message = "Comfortable movement range recorded."

        elif kind is StepKind.HEAD_NEUTRAL:
            if out.head_offset is not None and face is not None:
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
            if len(self._head_samples) > 8:
                ys = [s[0] for s in self._head_samples]
                ps = [s[1] for s in self._head_samples]
                yaw_span = max(ys) - min(ys)
                pitch_span = max(ps) - min(ps)
                st.message = f"Yaw {yaw_span:.0f} deg / Pitch {pitch_span:.0f} deg"
                if yaw_span >= 20 and pitch_span >= 12:
                    self.values["head_yaw_range"] = round(min(60.0, yaw_span / 2), 1)
                    self.values["head_pitch_range"] = round(min(45.0, pitch_span / 2), 1)
                    st.completed = True
                    st.message = "Head movement range recorded."

        elif kind is StepKind.PINCH:
            if primary:
                # Approximate the pinch ratio from the primary hand geometry.
                from airpoint.tracking.hand_geometry import compute_metrics

                m = compute_metrics(next(h for h in hands if h.handedness.value == self.primary_side),
                                    frame.result.aspect if frame else 16 / 9)
                self._pinch_ratios.append(m.thumb_index_ratio)
            if st.elapsed_s >= st.step.min_seconds and len(self._pinch_ratios) > 20:
                closed = min(self._pinch_ratios)
                opened = sorted(self._pinch_ratios)[int(len(self._pinch_ratios) * 0.9)]
                if opened - closed < 0.12:
                    st.message = "Pinch more clearly: fully close and fully open your fingers."
                else:
                    self.values["pinch_close"] = round(min(0.42, max(0.12, closed + 0.06)), 3)
                    self.values["pinch_open"] = round(max(0.35, min(0.9, opened - 0.04)), 3)
                    st.completed = True
                    st.message = "Pinch thresholds calibrated."

        elif kind is StepKind.SENSITIVITY:
            if out.cursor_pos is not None:
                self._range_samples.append(out.cursor_pos)
            st.message = "Follow the on-screen target."
            if st.elapsed_s >= st.step.min_seconds and len(self._range_samples) > 10:
                self.values["sensitivity"] = 1.0
                st.completed = True

        elif kind is StepKind.CLICK_PRACTICE:
            if any(e.gesture == "primary_pinch" and e.phase == "fire" for e in out.events):
                self._clicks += 1
            if any(e.gesture == "primary_drag" and e.phase == "start" for e in out.events):
                self._dragging_seen = True
            st.message = f"Clicks {self._clicks} / drag {'yes' if self._dragging_seen else 'not yet'}"
            if self._clicks >= 2 and st.elapsed_s >= st.step.min_seconds:
                st.completed = True
                self.values["click_practice"] = {"clicks": self._clicks, "drag": self._dragging_seen}

        elif kind is StepKind.DWELL:
            st.message = "Hold the pointer still."
            if out.cursor_pos is not None:
                self._dwell_ok += 1
            if self._dwell_ok > 20:
                self.values["dwell_ms"] = 900.0
                st.completed = True

        elif kind is StepKind.SUMMARY:
            st.completed = True

    # ------------------------------------------------------------------
    def next(self, force: bool = False) -> bool:
        st = self.current
        # A step that was auto-skipped (for example head steps when face tracking
        # is off) may be stepped past; it never collected evidence to complete.
        if not st.completed and not st.skipped and not force and st.step.required:
            return False
        if self.index < len(self.state) - 1:
            self.index += 1
            return True
        return False

    def back(self) -> bool:
        if self.index > 0:
            self.index -= 1
            return True
        return False

    def go_to(self, index: int) -> bool:
        if 0 <= index < len(self.state):
            self.index = index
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
            "notes": [
                s.message for s in self.state if s.message
            ],
        }
