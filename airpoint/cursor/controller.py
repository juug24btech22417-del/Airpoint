"""Cursor intelligence: mapping, smoothing, acceleration, prediction, precision.

Owns the pointer's float position so that sub-pixel movement accumulates instead
of being lost to rounding, and so a monitor switch never produces a jump.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

from airpoint.config import CursorSettings
from airpoint.core.types import CursorOwner, CursorTarget, clamp
from airpoint.cursor.screen_mapping import Bounds, ScreenMapper
from airpoint.cursor.smoothing import CursorSmoother
from airpoint.safety.input_guard import InputGuard

log = logging.getLogger(__name__)


@dataclass
class CursorState:
    x: float = 0.0
    y: float = 0.0
    initialized: bool = False
    last_sent: tuple[int, int] = (-1, -1)
    owner: CursorOwner = CursorOwner.NONE


class CursorController:
    def __init__(
        self,
        settings: CursorSettings | None = None,
        mapper: ScreenMapper | None = None,
        guard: InputGuard | None = None,
    ) -> None:
        self.settings = settings or CursorSettings()
        self.mapper = mapper or ScreenMapper()
        self.guard = guard
        self.smoother = CursorSmoother(
            min_cutoff=self.settings.min_cutoff,
            beta=self.settings.beta,
            use_kalman=self.settings.use_kalman,
            tremor=1080.0 * self.settings.tremor_reduction,
        )
        self.state = CursorState()
        self._prev_norm: tuple[float, float] | None = None
        self._last_px: tuple[float, float] | None = None
        self._last_t: float | None = None

    # ------------------------------------------------------------------
    def configure(self, settings: CursorSettings) -> None:
        self.settings = settings
        self.smoother = CursorSmoother(
            min_cutoff=settings.min_cutoff,
            beta=settings.beta,
            use_kalman=settings.use_kalman,
            tremor=1080.0 * settings.tremor_reduction,
        )
        self.reset_motion()

    def reset(self) -> None:
        self.state = CursorState()
        self.reset_motion()

    def reset_motion(self) -> None:
        """Discard sample history while preserving the displayed pointer."""
        self.smoother.reset()
        self._prev_norm = None
        self._last_px = None
        self._last_t = None

    # ------------------------------------------------------------------
    def update(
        self,
        position: tuple[float, float] | None,
        t_ms: float,
        move: bool = True,
        precision: bool = False,
        owner: CursorOwner = CursorOwner.HAND,
        monitor_index: int | None = None,
        screen_space: bool = False,
        predict: bool = True,
        hold: bool = False,
    ) -> CursorTarget | None:
        """Advance the cursor from a normalized camera position.

        ``screen_space`` marks the input as an already-normalized 0..1 screen
        position (head control) instead of a camera-space point. ``predict=False``
        suppresses the velocity lead, which is what a pinned pointer needs: while
        a click is being pressed the pointer must sit exactly on the aim point.

        ``hold=True`` freezes the pointer exactly where it is drawn. Feeding the
        raw fingertip through the smoother during a press moved the pointer a few
        pixels past what the user was aiming at, so the click landed next to the
        target even though nothing jumped. A press is a button, not a move: the
        click is injected at the pixel the user saw.
        """
        if position is None or not move:
            self.reset_motion()
            return None

        if self._last_t is not None and (t_ms <= self._last_t or t_ms - self._last_t > 200):
            self.reset_motion()

        if hold and self.state.initialized:
            if self.settings.mode == "relative" and not screen_space:
                self._prev_norm = None
                self.smoother.reset()
            self._last_px = None
            self._last_t = t_ms
            return CursorTarget(
                x=self.state.x,
                y=self.state.y,
                monitor=monitor_index or 0,
                owner=owner,
                precision=precision,
            )

        s = self.settings
        dt_s = 0.0 if self._last_t is None else max(1e-3, (t_ms - self._last_t) / 1000.0)
        self._last_t = t_ms

        b = self.mapper.bounds_for(monitor_index)
        if s.mode == "relative" and not screen_space:
            target_px = self._relative(position, dt_s, precision, b)
        else:
            target_px = self._absolute(position, precision, monitor_index, screen_space, dt_s, predict)

        if target_px is None:
            return None

        fx, fy = target_px
        fx, fy = self.mapper.clamp_to_bounds(fx, fy, monitor_index)
        self.state.x, self.state.y = fx, fy
        self.state.initialized = True
        self.state.owner = owner

        self._emit(fx, fy)
        return CursorTarget(x=fx, y=fy, monitor=monitor_index or 0, owner=owner, precision=precision)

    # ------------------------------------------------------------------
    def _absolute(self, position: tuple[float, float], precision: bool, monitor_index: int | None,
                  screen_space: bool, dt_s: float, predict: bool):
        s = self.settings
        if screen_space:
            px, py = self.mapper.map_screen(position[0], position[1], monitor_index)
        else:
            px, py = self.mapper.map(position[0], position[1], monitor_index)
        b = self.mapper.bounds_for(monitor_index)

        if precision:
            # Precision mode zooms the mapping around the current pointer instead
            # of scaling the raw input, which keeps the pointer where it is.
            cx = self.state.x if self.state.initialized else b.left + b.width / 2
            cy = self.state.y if self.state.initialized else b.top + b.height / 2
            f = clamp(s.precision_factor, 0.05, 1.0)
            px = cx + (px - cx) * f
            py = cy + (py - cy) * f

        # Tune in reference-display units so camera noise has the same effect
        # on an HD laptop and a 4K display, including monitors with offsets.
        scale_x, scale_y = b.width / 1920.0, b.height / 1080.0
        x, y = self.smoother.filter((px - b.left) / scale_x, (py - b.top) / scale_y,
                                    self._last_t / 1000.0)
        sx, sy = b.left + x * scale_x, b.top + y * scale_y
        fx, fy = sx, sy
        if self._last_px is not None and dt_s > 0 and predict and s.prediction_ms > 0:
            lead = clamp(s.prediction_ms, 0.0, 40.0) / (1000.0 * dt_s)
            # Lead toward the current observation, never past it on a stop.
            fx += clamp((sx - self._last_px[0]) * lead, min(0.0, px - sx), max(0.0, px - sx))
            fy += clamp((sy - self._last_px[1]) * lead, min(0.0, py - sy), max(0.0, py - sy))
        self._last_px = (sx, sy)
        return fx, fy

    def _relative(self, position: tuple[float, float], dt_s: float, precision: bool, b: Bounds):
        s = self.settings
        previous = self._prev_norm
        self._prev_norm = position
        if previous is not None and max(abs(position[i] - previous[i]) for i in (0, 1)) > 0.22:
            self.smoother.reset()
            self._last_px = None
        x, y = self.smoother.filter(position[0] * 1920.0, position[1] * 1080.0,
                                    self._last_t / 1000.0)
        last = self._last_px
        self._last_px = (x, y)
        if last is None:
            return None
        dx, dy = (x - last[0]) / 1920.0, (y - last[1]) / 1080.0

        speed = math.hypot(dx, dy) / dt_s if dt_s > 0 else 0.0
        gain = 1.0 + max(0.0, s.acceleration) * min(1.0, speed / 1.2)
        scale = b.width * s.sensitivity
        if precision:
            scale *= clamp(s.precision_factor, 0.05, 1.0)

        step_x = dx * scale * gain
        step_y = dy * scale * gain
        distance = math.hypot(step_x, step_y)
        max_step = max(0.0, s.max_speed) * dt_s
        if distance > max_step:
            step_x *= max_step / distance
            step_y *= max_step / distance

        cx = self.state.x if self.state.initialized else b.left + b.width / 2
        cy = self.state.y if self.state.initialized else b.top + b.height / 2
        return (cx + step_x, cy + step_y)

    # ------------------------------------------------------------------
    def _emit(self, x: float, y: float) -> None:
        ix, iy = int(round(x)), int(round(y))
        if (ix, iy) == self.state.last_sent:
            return
        if self.guard is not None:
            if not self.guard.enabled:
                return
            self.guard.move(ix, iy)
        self.state.last_sent = (ix, iy)

    def update_velocity(
        self,
        vx: float,
        vy: float,
        dt_s: float,
        precision: bool = False,
        owner: CursorOwner = CursorOwner.HEAD,
        monitor_index: int | None = None,
    ) -> CursorTarget | None:
        """Integrate a velocity (px/s) into the cursor position (head relative mode)."""
        if vx == 0.0 and vy == 0.0 and not self.state.initialized:
            return None
        b = self.mapper.bounds_for(monitor_index)
        dt_s = min(max(dt_s, 0.0), 0.1)
        f = clamp(self.settings.precision_factor, 0.05, 1.0) if precision else 1.0
        cx = self.state.x if self.state.initialized else b.left + b.width / 2
        cy = self.state.y if self.state.initialized else b.top + b.height / 2
        nx, ny = self.mapper.clamp_to_bounds(cx + vx * dt_s * f, cy + vy * dt_s * f, monitor_index)
        self.state.x, self.state.y = nx, ny
        self.state.initialized = True
        self.state.owner = owner
        self._emit(nx, ny)
        return CursorTarget(x=nx, y=ny, monitor=monitor_index or 0, owner=owner, precision=precision)

    def apply_screen_change(self, mapper: ScreenMapper) -> None:
        """Display configuration changed: remap without teleporting the pointer."""
        self.mapper = mapper
        self.reset_motion()
        b = mapper.bounds_for(self.settings.monitor_target)
        if self.state.initialized:
            self.state.x = clamp(self.state.x, b.left, b.right - 1.0)
            self.state.y = clamp(self.state.y, b.top, b.bottom - 1.0)
            self.state.last_sent = (-1, -1)
