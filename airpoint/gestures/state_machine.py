"""Generic gesture activation state machine.

A gesture is never a boolean sampled per frame. It moves through
IDLE -> ARMING -> ACTIVE -> RELEASING -> IDLE with explicit timing, so a click is
emitted exactly once per intentional pinch instead of once per frame.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from airpoint.core.types import GestureEvent


class Phase(str, Enum):
    IDLE = "idle"
    ARMING = "arming"
    ACTIVE = "active"
    RELEASING = "releasing"


@dataclass(slots=True)
class ChannelConfig:
    """Timing/robustness knobs for one gesture channel."""

    activation_ms: float = 70.0    # condition must hold this long before firing
    release_ms: float = 90.0       # condition must be absent this long before release
    cooldown_ms: float = 280.0     # minimum time between two activations
    confidence_min: float = 0.45
    enabled: bool = True

    def validated(self) -> "ChannelConfig":
        if self.activation_ms < 0 or self.release_ms < 0 or self.cooldown_ms < 0:
            raise ValueError("timings must be non-negative")
        if not 0.0 <= self.confidence_min <= 1.0:
            raise ValueError("confidence_min must be within 0..1")
        return self


class GestureChannel:
    """Debounced edge detector for a single gesture.

    `update` is called every processed frame with the raw condition and returns
    the list of events produced by this frame (usually empty, occasionally one).
    """

    def __init__(self, name: str, config: ChannelConfig | None = None, hand: str = "") -> None:
        self.name = name
        self.cfg = (config or ChannelConfig()).validated()
        self.hand = hand
        self.phase = Phase.IDLE
        self._since = 0.0          # when the current pending transition started
        self._last_activation = -1e9
        self._active = False

    @property
    def active(self) -> bool:
        return self._active

    def update(self, condition: bool, confidence: float, t_ms: float) -> list[GestureEvent]:
        if not self.cfg.enabled:
            if self._active:
                self._active = False
                self.phase = Phase.IDLE
                return [GestureEvent(self.name, "end", self.hand, confidence)]
            return []

        events: list[GestureEvent] = []
        ok = condition and confidence >= self.cfg.confidence_min

        if self.phase is Phase.IDLE:
            if ok:
                self.phase = Phase.ARMING
                self._since = t_ms
        elif self.phase is Phase.ARMING:
            if not ok:
                self.phase = Phase.IDLE
            elif t_ms - self._since >= self.cfg.activation_ms and (t_ms - self._last_activation) >= self.cfg.cooldown_ms:
                self.phase = Phase.ACTIVE
                self._active = True
                self._last_activation = t_ms
                events.append(GestureEvent(self.name, "start", self.hand, confidence))
        elif self.phase is Phase.ACTIVE:
            if not ok:
                self.phase = Phase.RELEASING
                self._since = t_ms
        elif self.phase is Phase.RELEASING:
            if ok:
                self.phase = Phase.ACTIVE
            elif t_ms - self._since >= self.cfg.release_ms:
                self.phase = Phase.IDLE
                self._active = False
                events.append(GestureEvent(self.name, "end", self.hand, confidence))
        return events

    def force_release(self, t_ms: float) -> list[GestureEvent]:
        """Safety path: drop the gesture immediately and start the cooldown."""
        self.phase = Phase.IDLE
        if self._active:
            self._active = False
            self._last_activation = t_ms
            return [GestureEvent(self.name, "end", self.hand, 0.0)]
        return []

    def reset(self) -> None:
        self.phase = Phase.IDLE
        self._active = False
        self._since = 0.0
        self._last_activation = -1e9

    @property
    def cooldown_progress(self) -> float:
        return 0.0


@dataclass(slots=True)
class HoldChannel:
    """Fires once after the condition is held for `hold_ms`; re-arms on release.

    Used for deliberate actions (huge activation delay) such as opening the radial
    menu, so ordinary momentary poses can never trigger them.
    """

    name: str
    hold_ms: float = 1200.0
    cooldown_ms: float = 800.0
    confidence_min: float = 0.6
    hand: str = ""
    _since: float | None = None
    _fired: bool = False
    _last_fired: float = -1e9
    _progress: float = 0.0

    @property
    def progress(self) -> float:
        return self._progress

    def update(self, condition: bool, confidence: float, t_ms: float) -> list[GestureEvent]:
        if not condition or confidence < self.confidence_min:
            self._since = None
            self._fired = False
            self._progress = 0.0
            return []
        if self._since is None:
            self._since = t_ms
        elapsed = t_ms - self._since
        self._progress = min(1.0, elapsed / max(1.0, self.hold_ms))
        if not self._fired and elapsed >= self.hold_ms and (t_ms - self._last_fired) >= self.cooldown_ms:
            self._fired = True
            self._last_fired = t_ms
            return [GestureEvent(self.name, "fire", self.hand, confidence)]
        return []

    def reset(self) -> None:
        self._since = None
        self._fired = False
        self._progress = 0.0


@dataclass(slots=True)
class ClickIntent:
    """Turns pinch press/release into click / double-click / drag events.

    A drag begins while the pinch is still held (after `drag_hold_ms` and
    `drag_min_distance`), which is what makes drag-and-drop feel native instead of
    requiring a second gesture.
    """

    tap_max_ms: float = 320.0
    # Measured release-to-release. Confirming the release takes ~100 ms on its
    # own, so a 420 ms window turned almost every real double pinch into two
    # separate clicks.
    double_click_ms: float = 700.0
    drag_hold_ms: float = 300.0
    # Normalized image units of travel while pinched. Small values turned every
    # click into a drag, because holding a pinch already moves the palm a couple
    # of percent, so a real click never survived.
    drag_min_distance: float = 0.05
    # A real pinch is held for a few frames. Anything shorter is landmark noise
    # and must never become a click, otherwise a hovering hand clicks by itself.
    min_press_ms: float = 90.0
    # Low-confidence frames must not *start* a press; they may still end one.
    confidence_min: float = 0.45
    _pressed_at: float | None = None
    _press_pos: tuple[float, float] | None = None
    _dragging: bool = False
    _last_click_at: float = -1e9
    _click_count: int = 1

    def update(
        self, pressed: bool, t_ms: float, pos: tuple[float, float], confidence: float, hand: str
    ) -> list[GestureEvent]:
        events: list[GestureEvent] = []
        if pressed and self._pressed_at is None:
            if confidence < self.confidence_min:
                # Shaky tracking: ignore the pose instead of acting on it.
                return events
            self._pressed_at = t_ms
            self._press_pos = pos
            self._dragging = False
        elif pressed and self._pressed_at is not None and not self._dragging:
            if (
                t_ms - self._pressed_at >= self.drag_hold_ms
                and self._press_pos is not None
                and _dist(pos, self._press_pos) >= self.drag_min_distance
            ):
                self._dragging = True
                events.append(GestureEvent("primary_drag", "start", hand, confidence, action="drag_start"))
        elif not pressed and self._pressed_at is not None:
            duration = t_ms - self._pressed_at
            if self._dragging:
                events.append(GestureEvent("primary_drag", "end", hand, confidence, action="drag_end"))
            elif duration < self.min_press_ms:
                # Too brief to be an intentional pinch: discard silently.
                pass
            else:
                # Anything that was held and not turned into a drag is a click,
                # however long it was held. Requiring a release inside tap_max_ms
                # silently discarded every deliberate, slow pinch.
                if t_ms - self._last_click_at <= self.double_click_ms:
                    self._last_click_at = -1e9
                    events.append(
                        GestureEvent("primary_pinch", "fire", hand, confidence,
                                     action="double_click", detail={"count": 2})
                    )
                else:
                    self._last_click_at = t_ms
                    events.append(
                        GestureEvent("primary_pinch", "fire", hand, confidence,
                                     action="left_click", detail={"count": 1})
                    )
            self._pressed_at = None
            self._press_pos = None
            self._dragging = False
        return events

    def reset(self) -> None:
        self._pressed_at = None
        self._press_pos = None
        self._dragging = False

    @property
    def dragging(self) -> bool:
        return self._dragging

    @property
    def pressed(self) -> bool:
        return self._pressed_at is not None

    @property
    def press_pos(self) -> tuple[float, float] | None:
        """Where the pointer was when the press started."""
        return self._press_pos


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
