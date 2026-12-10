"""Static (pose-based) gesture classification from palm-normalized geometry."""

from __future__ import annotations

from dataclasses import dataclass, field

from airpoint.tracking.hand_geometry import HandMetrics, PinchDetector


@dataclass(slots=True)
class StaticState:
    """Per-hand recognizer state that must persist between frames."""

    pinch_index: PinchDetector = field(default_factory=PinchDetector)
    pinch_middle: PinchDetector = field(
        default_factory=lambda: PinchDetector(close=0.28, open=0.46)
    )

    def configure(self, which: str, close: float, open: float) -> None:
        if which == "index":
            self.pinch_index = PinchDetector(close, open)
        else:
            self.pinch_middle = PinchDetector(close, open)


@dataclass(frozen=True, slots=True)
class StaticResult:
    point: bool
    open_palm: bool
    fist: bool
    two_finger: bool
    pinch_index: bool
    pinch_middle: bool
    thumb_up: bool
    confidence: float

    def active(self) -> set[str]:
        names = set()
        if self.point:
            names.add("primary_point")
        if self.open_palm:
            names.add("primary_open_palm")
        if self.fist:
            names.add("primary_fist")
        if self.two_finger:
            names.add("primary_two_finger")
        if self.pinch_index:
            names.add("primary_pinch")
        if self.pinch_middle:
            names.add("primary_middle_pinch")
        return names


class StaticClassifier:
    """Classifies a hand pose and keeps pinch hysteresis across frames."""

    def __init__(self) -> None:
        self._states: dict[str, StaticState] = {}

    def state_for(self, key: str) -> StaticState:
        if key not in self._states:
            self._states[key] = StaticState()
        return self._states[key]

    def classify(self, metrics: HandMetrics, key: str = "primary") -> StaticResult:
        st = self.state_for(key)
        pi = st.pinch_index.update(metrics.thumb_index_ratio)
        pm = st.pinch_middle.update(metrics.thumb_middle_ratio)

        fingers = metrics.fingers
        # Pinch implies thumb+index are curled toward each other, which can make
        # the plain "index extended" test false. Treat a pinch as its own pose.
        point = metrics.is_point and not pi
        open_palm = metrics.is_open_palm and not pi and not pm
        fist = metrics.is_fist and not pi and not pm
        two_finger = metrics.is_two_finger and not pi

        thumb_up = (
            fingers["thumb"].extended
            and not fingers["index"].extended
            and not fingers["middle"].extended
            and not fingers["ring"].extended
            and not fingers["pinky"].extended
        )

        return StaticResult(
            point=point,
            open_palm=open_palm,
            fist=fist,
            two_finger=two_finger,
            pinch_index=pi,
            pinch_middle=pm,
            thumb_up=thumb_up,
            confidence=metrics.confidence,
        )

    def reset(self) -> None:
        self._states.clear()
