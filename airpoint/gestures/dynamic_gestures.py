"""Dynamic (temporal) gesture detectors: swipes, wrist rotation, scrolling.

All detectors are frame-rate independent: they use timestamps in milliseconds and
sliding windows, never a fixed number of frames.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class _Sample:
    t: float
    x: float
    y: float


@dataclass(slots=True)
class SwipeDetector:
    """Detects a deliberate straight-line palm movement.

    Requires minimum travel, a dominant axis, a speed floor and a bounded
    duration. A slow hand reposition never registers as a swipe.
    """

    threshold: float = 0.13          # normalized travel required
    axis_lock: float = 1.35          # dominant axis must beat the other by this factor
    window_ms: float = 450.0
    max_duration_ms: float = 700.0
    min_speed: float = 0.22          # normalized units per second
    cooldown_ms: float = 600.0

    _samples: list[_Sample] = field(default_factory=list)
    _last_fire: float = -1e9

    def update(self, t: float, x: float, y: float) -> str | None:
        self._samples.append(_Sample(t, x, y))
        cutoff = t - self.window_ms
        while self._samples and self._samples[0].t < cutoff:
            self._samples.pop(0)
        if len(self._samples) < 2:
            return None

        first = self._samples[0]
        dx = x - first.x
        dy = y - first.y
        dt = (t - first.t) / 1000.0
        if dt <= 0 or (t - self._last_fire) < self.cooldown_ms:
            return None

        ax, ay = abs(dx), abs(dy)
        travel = max(ax, ay)
        if travel < self.threshold:
            return None
        speed = travel / dt
        if speed < self.min_speed:
            return None

        if ax > ay * self.axis_lock:
            direction = "right" if dx > 0 else "left"
        elif ay > ax * self.axis_lock:
            direction = "down" if dy > 0 else "up"
        else:
            return None

        self._last_fire = t
        self._samples.clear()
        return direction

    def rearm(self) -> None:
        """Drop accumulated motion; used when the hand leaves the frame."""
        self._samples.clear()

    def reset(self) -> None:
        self._samples.clear()
        self._last_fire = -1e9


@dataclass(slots=True)
class WristRotationDetector:
    """Converts palm roll into discrete volume steps with unwrapping."""

    degrees_per_step: float = 14.0
    max_deg_per_s: float = 400.0
    _last_angle: float | None = None
    _accum: float = 0.0

    def update(self, t: float, roll_deg: float, dt_s: float) -> int:
        if self._last_angle is None:
            self._last_angle = roll_deg
            return 0
        delta = _shortest_delta(self._last_angle, roll_deg)
        self._last_angle = roll_deg
        if dt_s > 0 and abs(delta) / dt_s > self.max_deg_per_s:
            # Physically impossible for a deliberate wrist turn: ignore jitter.
            return 0
        self._accum += delta
        steps = int(self._accum / self.degrees_per_step)
        if steps:
            self._accum -= steps * self.degrees_per_step
        return steps

    def reset(self) -> None:
        self._last_angle = None
        self._accum = 0.0


def _shortest_delta(a: float, b: float) -> float:
    d = (b - a + 180.0) % 360.0 - 180.0
    return d


@dataclass(slots=True)
class ScrollDetector:
    """Turns two-finger motion into wheel ticks with axis locking."""

    gain: float = 6.0
    axis_lock: float = 1.3
    dead_zone: float = 0.0015
    # Motion needed before the dominant axis is trusted. Deciding per frame meant
    # a slow, slightly diagonal sweep never locked an axis and never scrolled.
    axis_confirm: float = 0.006
    _accum_x: float = 0.0
    _accum_y: float = 0.0
    _last: tuple[float, float] | None = None
    _axis: str | None = None

    def update(self, x: float, y: float) -> tuple[int, int]:
        """Returns (vertical_ticks, horizontal_ticks). Positive y = scroll up."""
        if self._last is None:
            self._last = (x, y)
            return (0, 0)
        dx = x - self._last[0]
        dy = y - self._last[1]
        self._last = (x, y)

        if self._axis is None:
            if abs(dx) < self.dead_zone and abs(dy) < self.dead_zone:
                return (0, 0)
            self._accum_x += dx
            self._accum_y += dy
            if (abs(self._accum_y) >= self.axis_confirm
                    and abs(self._accum_y) >= abs(self._accum_x) * self.axis_lock):
                self._axis = "y"
            elif (abs(self._accum_x) >= self.axis_confirm
                    and abs(self._accum_x) >= abs(self._accum_y) * self.axis_lock):
                self._axis = "x"
            else:
                return (0, 0)

        if self._axis == "y":
            self._accum_y += dy
            ticks = int(self._accum_y * self.gain)
            if ticks:
                self._accum_y -= ticks / self.gain
                return (-ticks, 0)
        else:
            self._accum_x += dx
            ticks = int(self._accum_x * self.gain)
            if ticks:
                self._accum_x -= ticks / self.gain
                return (0, ticks)
        return (0, 0)

    def release(self) -> None:
        self._last = None
        self._axis = None
        self._accum_x = 0.0
        self._accum_y = 0.0


@dataclass(slots=True)
class PinchSpanDetector:
    """Two-hand pinch-and-spread zoom, measured between the two pinch points."""

    min_delta: float = 0.02
    gain: float = 1.6
    _baseline: float | None = None
    _accum: float = 0.0

    def update(self, span: float | None) -> int:
        if span is None:
            self._baseline = None
            self._accum = 0.0
            return 0
        if self._baseline is None:
            self._baseline = span
            return 0
        delta = span - self._baseline
        if abs(delta) < self.min_delta:
            return 0
        self._accum += delta - (self.min_delta if delta > 0 else -self.min_delta)
        self._baseline = span
        ticks = int(self._accum * self.gain * 10)
        if ticks:
            self._accum -= ticks / (self.gain * 10)
            return ticks
        return 0

    def reset(self) -> None:
        self._baseline = None
        self._accum = 0.0


@dataclass(slots=True)
class RotationDetector:
    """Two-hand rotation: angle of the line joining both palms."""

    min_degrees: float = 12.0
    _last: float | None = None
    _accum: float = 0.0

    def update(self, angle_deg: float | None) -> int:
        if angle_deg is None:
            self._last = None
            self._accum = 0.0
            return 0
        if self._last is None:
            self._last = angle_deg
            return 0
        delta = _shortest_delta(self._last, angle_deg)
        self._last = angle_deg
        self._accum += delta
        steps = int(self._accum / self.min_degrees)
        if steps:
            self._accum -= steps * self.min_degrees
        return steps

    def reset(self) -> None:
        self._last = None
        self._accum = 0.0
