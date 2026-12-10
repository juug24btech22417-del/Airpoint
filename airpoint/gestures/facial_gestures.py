"""Facial gesture detection from MediaPipe blendshapes.

Disabled by default (see gestures/defs.py). Blinks are rejected unless clearly
asymmetric, because a symmetric blink is almost always a natural blink rather
than a deliberate wink.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from airpoint.gestures.state_machine import ChannelConfig, GestureChannel


@dataclass(slots=True)
class FacialConfig:
    blink_threshold: float = 0.55
    open_threshold: float = 0.30
    asymmetry: float = 0.35        # closed eye must beat the open eye by this
    brow_threshold: float = 0.55
    jaw_threshold: float = 0.45
    activation_ms: float = 200.0
    cooldown_ms: float = 900.0


@dataclass(slots=True)
class FacialGestureDetector:
    cfg: FacialConfig = field(default_factory=FacialConfig)
    _channels: dict[str, GestureChannel] = field(default_factory=dict)

    def __post_init__(self) -> None:
        specs = {
            "wink_left": self.cfg.activation_ms,
            "wink_right": self.cfg.activation_ms,
            "eyebrow_raise": self.cfg.activation_ms + 40,
            "mouth_open": self.cfg.activation_ms + 40,
        }
        self._channels = {
            name: GestureChannel(
                name,
                ChannelConfig(
                    activation_ms=act,
                    release_ms=120,
                    cooldown_ms=self.cfg.cooldown_ms,
                    confidence_min=0.5,
                ),
            )
            for name, act in specs.items()
        }

    @staticmethod
    def _blend(blends: dict[str, float], name: str) -> float:
        return float(blends.get(name, 0.0))

    def conditions(self, blends: dict[str, float]) -> dict[str, tuple[bool, float]]:
        left = self._blend(blends, "eyeBlinkLeft")
        right = self._blend(blends, "eyeBlinkRight")
        brow = self._blend(blends, "browInnerUp")
        jaw = self._blend(blends, "jawOpen")

        wink_left = left > self.cfg.blink_threshold and right < self.cfg.open_threshold and (left - right) > self.cfg.asymmetry
        wink_right = right > self.cfg.blink_threshold and left < self.cfg.open_threshold and (right - left) > self.cfg.asymmetry
        return {
            "wink_left": (wink_left, min(1.0, left)),
            "wink_right": (wink_right, min(1.0, right)),
            "eyebrow_raise": (brow > self.cfg.brow_threshold, min(1.0, brow)),
            "mouth_open": (jaw > self.cfg.jaw_threshold, min(1.0, jaw)),
        }

    def update(self, blends: dict[str, float], t_ms: float, enabled: set[str] | None = None):
        events = []
        for name, (cond, conf) in self.conditions(blends).items():
            ch = self._channels[name]
            if enabled is not None and name not in enabled:
                ch.reset()
                continue
            events.extend(ch.update(cond, conf, t_ms))
        return events

    def reset(self) -> None:
        for ch in self._channels.values():
            ch.reset()
