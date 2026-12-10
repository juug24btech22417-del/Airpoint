"""Coordinate mapping from normalized camera space to multi-monitor pixels."""

from __future__ import annotations

from dataclasses import dataclass

from airpoint.core.types import clamp


@dataclass(frozen=True, slots=True)
class Monitor:
    """A display in *physical* virtual-desktop pixels."""

    index: int
    name: str
    x: int
    y: int
    width: int
    height: int
    primary: bool = False
    scale: float = 1.0

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def centre(self) -> tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px < self.right and self.y <= py < self.bottom


@dataclass(frozen=True, slots=True)
class Bounds:
    left: int
    top: int
    right: int
    bottom: int

    @property
    def width(self) -> int:
        return self.right - self.left

    @property
    def height(self) -> int:
        return self.bottom - self.top


def virtual_bounds(monitors: list[Monitor]) -> Bounds:
    """Bounding box of all monitors, which may start at negative coordinates."""
    if not monitors:
        return Bounds(0, 0, 1920, 1080)
    return Bounds(
        min(m.x for m in monitors),
        min(m.y for m in monitors),
        max(m.right for m in monitors),
        max(m.bottom for m in monitors),
    )


class ScreenMapper:
    """Maps a calibrated normalized region to a target monitor's pixels.

    The calibration region is expressed in mirrored camera space; by default the
    outer 12% of each edge maps to the screen edge, so users can reach corners
    without pushing their hand out of frame.
    """

    def __init__(
        self,
        monitors: list[Monitor] | None = None,
        region: tuple[float, float, float, float] = (0.12, 0.12, 0.88, 0.88),
        target: int | None = None,
        padding: float = 0.0,
    ) -> None:
        self.monitors = monitors or [Monitor(0, "Primary", 0, 0, 1920, 1080, True)]
        self.region = region
        self.target = target
        self.padding = max(0.0, padding)

    # -- configuration ---------------------------------------------------
    def set_monitors(self, monitors: list[Monitor]) -> None:
        if not monitors:
            return
        self.monitors = monitors
        if self.target is not None and self.target >= len(monitors):
            self.target = None

    def set_region(self, x0: float, y0: float, x1: float, y1: float) -> None:
        x0, x1 = sorted((clamp(x0, 0.0, 1.0), clamp(x1, 0.0, 1.0)))
        y0, y1 = sorted((clamp(y0, 0.0, 1.0), clamp(y1, 0.0, 1.0)))
        if x1 - x0 < 0.05 or y1 - y0 < 0.05:
            raise ValueError("calibration region must cover at least 5% of each axis")
        self.region = (x0, y0, x1, y1)

    def visible_monitors(self) -> list[Monitor]:
        if self.target is None:
            return self.monitors
        return [m for m in self.monitors if m.index == self.target]

    # -- mapping ---------------------------------------------------------
    def bounds_for(self, monitor_index: int | None = None) -> Bounds:
        if monitor_index is not None:
            for m in self.monitors:
                if m.index == monitor_index:
                    return Bounds(m.x, m.y, m.right, m.bottom)
        return virtual_bounds(self.visible_monitors() if self.target is not None else self.monitors)

    def normalize(self, x: float, y: float) -> tuple[float, float]:
        """Map camera-normalized coords into 0..1 within the calibration region."""
        x0, y0, x1, y1 = self.region
        nx = (x - x0) / (x1 - x0) if x1 > x0 else 0.5
        ny = (y - y0) / (y1 - y0) if y1 > y0 else 0.5
        return (clamp(nx, 0.0, 1.0), clamp(ny, 0.0, 1.0))

    def map(self, x: float, y: float, monitor_index: int | None = None) -> tuple[float, float]:
        nx, ny = self.normalize(x, y)
        return self.map_screen(nx, ny, monitor_index)

    def map_screen(self, nx: float, ny: float, monitor_index: int | None = None) -> tuple[float, float]:
        """Map already-normalized 0..1 screen coordinates (used by head control)."""
        nx = clamp(nx, 0.0, 1.0)
        ny = clamp(ny, 0.0, 1.0)
        b = self.bounds_for(monitor_index)
        pad_x = b.width * self.padding
        pad_y = b.height * self.padding
        px = b.left + pad_x + nx * max(1.0, b.width - 1 - 2 * pad_x)
        py = b.top + pad_y + ny * max(1.0, b.height - 1 - 2 * pad_y)
        return (px, py)

    def monitor_at(self, px: float, py: float) -> Monitor | None:
        for m in self.monitors:
            if m.contains(px, py):
                return m
        # Between-monitor gaps can exist with mixed DPI; pick the nearest centre.
        if not self.monitors:
            return None
        return min(
            self.monitors,
            key=lambda m: (m.centre[0] - px) ** 2 + (m.centre[1] - py) ** 2,
        )

    def clamp_to_bounds(self, px: float, py: float, monitor_index: int | None = None) -> tuple[float, float]:
        b = self.bounds_for(monitor_index)
        return (clamp(px, b.left, b.right - 1.0), clamp(py, b.top, b.bottom - 1.0))
