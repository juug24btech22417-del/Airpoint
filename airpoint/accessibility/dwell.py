"""Dwell clicking with progress feedback and re-arm hysteresis."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass
class DwellClicker:
    dwell_ms: float = 900.0
    radius_px: float = 26.0
    rearm_distance_px: float = 60.0
    cooldown_ms: float = 500.0

    _anchor: tuple[float, float] | None = None
    _started_at: float | None = None
    _armed_at: float = -1e9
    _fired: bool = False

    @property
    def progress(self) -> float:
        if self._started_at is None or self.dwell_ms <= 0:
            return 0.0
        return 0.0 if self._fired else min(1.0, 0.0)

    def update(self, t_ms: float, x: float, y: float) -> bool:
        """Returns True exactly once when the dwell completes."""
        if self._anchor is None:
            self._anchor = (x, y)
            self._started_at = t_ms
            self._fired = False
            return False

        moved = math.hypot(x - self._anchor[0], y - self._anchor[1])
        after_fire = (t_ms - self._armed_at) < self.cooldown_ms

        if moved > self.radius_px:
            self._anchor = (x, y)
            self._started_at = t_ms
            self._fired = False
            return False

        if self._fired:
            if moved > self.rearm_distance_px and t_ms - self._armed_at > self.cooldown_ms:
                self._fired = False
                self._anchor = (x, y)
                self._started_at = t_ms
            return False

        if after_fire:
            return False

        if self._started_at is not None and (t_ms - self._started_at) >= self.dwell_ms:
            self._fired = True
            self._armed_at = t_ms
            self._anchor = (x, y)
            return True
        return False

    def progress_at(self, t_ms: float) -> float:
        if self._fired or self._started_at is None or self.dwell_ms <= 0:
            return 1.0 if self._fired else 0.0
        return max(0.0, min(1.0, (t_ms - self._started_at) / self.dwell_ms))

    def reset(self) -> None:
        self._anchor = None
        self._started_at = None
        self._fired = False
        self._armed_at = -1e9
