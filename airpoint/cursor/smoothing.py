"""Adaptive smoothing filters for cursor and landmark streams.

One Euro filter: fast during large movements, stable during slow precise ones.
A 1-D Kalman filter is available as an optional second stage.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def _alpha(cutoff: float, dt: float) -> float:
    tau = 1.0 / (2.0 * math.pi * max(cutoff, 1e-6))
    return 1.0 / (1.0 + tau / max(dt, 1e-6))


class LowPass:
    __slots__ = ("y", "initialized")

    def __init__(self) -> None:
        self.y: float = 0.0
        self.initialized = False

    def filter(self, x: float, alpha: float) -> float:
        if not self.initialized:
            self.y = x
            self.initialized = True
        else:
            self.y = alpha * x + (1.0 - alpha) * self.y
        return self.y

    def reset(self) -> None:
        self.initialized = False
        self.y = 0.0


class OneEuroFilter:
    """Casiez et al. adaptive low-pass.

    Parameters
    ----------
    min_cutoff: baseline cutoff in Hz. Lower = smoother but laggier at rest.
    beta: speed coefficient. Higher = less lag during fast movement.
    d_cutoff: cutoff for the derivative estimate.
    speed_floor: speeds below this (px/s) do not raise the cutoff. Landmark
        noise at rest is a few pixels per frame, i.e. over a hundred px/s, so
        without a floor every wobble unlocked the fast path and the pointer
        shimmered by ~10 px while the hand was still - the opposite of precise.
    """

    __slots__ = ("min_cutoff", "beta", "d_cutoff", "speed_floor", "_x", "_dx", "_t_prev", "_raw_prev")

    def __init__(
        self,
        min_cutoff: float = 1.2,
        beta: float = 0.04,
        d_cutoff: float = 1.0,
        speed_floor: float = 0.0,
    ) -> None:
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.d_cutoff = d_cutoff
        self.speed_floor = max(0.0, float(speed_floor))
        self._x = LowPass()
        self._dx = LowPass()
        self._t_prev: float | None = None
        self._raw_prev: float | None = None

    def reset(self, value: float | None = None, t: float = 0.0) -> None:
        self._x.reset()
        self._dx.reset()
        self._raw_prev = value
        self._t_prev = t if value is not None else None
        if value is not None:
            self._x.filter(value, 1.0)

    def __call__(self, x: float, t: float) -> float:
        t = float(t)
        if self._t_prev is None:
            self._t_prev = t
            dt = 1.0 / 60.0
        else:
            dt = t - self._t_prev
            self._t_prev = t
        dt = min(max(dt, 1e-4), 0.2)  # ignore stalls and timestamp regressions

        dx = 0.0 if self._raw_prev is None else (x - self._raw_prev) / dt
        self._raw_prev = x
        dx_hat = self._dx.filter(dx, _alpha(self.d_cutoff, dt))
        speed = max(0.0, abs(dx_hat) - self.speed_floor)
        cutoff = self.min_cutoff + self.beta * speed
        return self._x.filter(x, _alpha(cutoff, dt))


@dataclass(slots=True)
class Kalman1D:
    """Scalar constant-velocity Kalman filter with process/measurement noise."""

    process_noise: float = 12.0
    measure_noise: float = 6.0
    x: float = 0.0
    v: float = 0.0
    p00: float = 1.0
    p01: float = 0.0
    p11: float = 1.0
    initialized: bool = False

    def reset(self) -> None:
        self.x = self.v = 0.0
        self.p00 = self.p11 = 1.0
        self.p01 = 0.0
        self.initialized = False

    def update(self, z: float, dt: float) -> float:
        dt = min(max(dt, 1e-4), 0.2)
        if not self.initialized:
            self.x = z
            self.v = 0.0
            self.initialized = True
            return self.x
        # predict
        self.x += self.v * dt
        q = self.process_noise
        self.p00 += dt * (2.0 * self.p01 + dt * self.p11) + q * dt * dt
        self.p01 += dt * self.p11
        self.p11 += q * dt
        # update
        s = self.p00 + self.measure_noise
        k0 = self.p00 / s
        k1 = self.p01 / s
        y = z - self.x
        self.x += k0 * y
        self.v += k1 * y
        self.p00 *= (1.0 - k0)
        self.p01 *= (1.0 - k0)
        self.p11 -= k1 * self.p01
        return self.x


class CursorSmoother:
    """Two-axis adaptive smoothing with optional Kalman pre-filter."""

    def __init__(
        self,
        min_cutoff: float = 1.2,
        beta: float = 0.045,
        use_kalman: bool = False,
        tremor: float = 0.0,
        speed_floor: float = 65.0,
    ) -> None:
        self.fx = OneEuroFilter(min_cutoff, beta, speed_floor=speed_floor)
        self.fy = OneEuroFilter(min_cutoff, beta, speed_floor=speed_floor)
        self.kx = Kalman1D() if use_kalman else None
        self.ky = Kalman1D() if use_kalman else None
        self.tremor = max(0.0, tremor)
        self._prev: tuple[float, float] | None = None

    def reset(self) -> None:
        self.fx.reset()
        self.fy.reset()
        if self.kx:
            self.kx.reset()
        if self.ky:
            self.ky.reset()
        self._prev = None

    def filter(self, x: float, y: float, t: float) -> tuple[float, float]:
        if self.tremor > 0.0 and self._prev is not None:
            # Tremor reduction: ignore sub-sensitivity jitter entirely, which is
            # better than heavy smoothing for tremor because it adds no lag.
            px, py = self._prev
            if math.hypot(x - px, y - py) < self.tremor:
                return (px, py)
        sx, sy = x, y
        if self.kx and self.ky:
            dt = 1.0 / 60.0 if self._prev is None else max(1e-3, t - getattr(self, "_last_t", t - 1 / 60))
            sx = self.kx.update(x, dt)
            sy = self.ky.update(y, dt)
        fx = self.fx(sx, t)
        fy = self.fy(sy, t)
        self._prev = (fx, fy)
        self._last_t = t
        return (fx, fy)
