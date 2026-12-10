"""Cursor ownership arbitration.

Only one source may drive the pointer at a time. The arbiter is the single place
that decides which one, with hysteresis so ownership cannot flap between head and
hand at frame rate, and a hard priority for a real physical mouse.
"""

from __future__ import annotations

from dataclasses import dataclass

from airpoint.config import AppSettings
from airpoint.core.types import CursorOwner


@dataclass
class FusionConfig:
    mode: str = "dual_hand"           # right_hand | left_hand | dual_hand | head | hybrid | custom
    hand_release_ms: float = 220.0    # grace before head may take over in hybrid
    head_release_ms: float = 260.0    # grace before hand may take over in hybrid
    head_dwell_ms: float = 400.0      # head must be stable this long before owning
    physical_priority: bool = True


class InputFusion:
    def __init__(self, config: FusionConfig | None = None) -> None:
        self.config = config or FusionConfig()
        self.owner = CursorOwner.NONE
        self._last_hand = -1e9
        self._last_head = -1e9

    def configure(self, settings: AppSettings) -> None:
        self.config.mode = settings.interaction_mode
        self.config.physical_priority = settings.safety.physical_mouse_override

    def select(self, t_ms: float, hand_present: bool, head_present: bool, physical: bool = False) -> CursorOwner:
        mode = self.config.mode
        if hand_present:
            self._last_hand = t_ms
        if head_present:
            self._last_head = t_ms

        if physical and self.config.physical_priority:
            return self._switch(CursorOwner.PHYSICAL)

        if mode in ("head",):
            return self._switch(CursorOwner.HEAD if head_present else CursorOwner.NONE)
        if mode in ("right_hand", "left_hand", "dual_hand", "custom"):
            return self._switch(CursorOwner.HAND if hand_present else CursorOwner.NONE)

        # hybrid: hand is primary, head covers gaps and coarse movement
        if hand_present:
            return self._switch(CursorOwner.HAND)
        hand_recent = (t_ms - self._last_hand) < self.config.hand_release_ms
        head_recent = (t_ms - self._last_head) < self.config.head_release_ms
        if head_recent and not hand_recent:
            return self._switch(CursorOwner.HEAD)
        if self.owner in (CursorOwner.HAND, CursorOwner.HEAD):
            # keep the incumbent during the short grace window to avoid judder
            return self.owner
        return self._switch(CursorOwner.NONE)

    def _switch(self, new: CursorOwner) -> CursorOwner:
        if new is not self.owner:
            self.owner = new
        return self.owner

    @property
    def active(self) -> bool:
        return self.owner not in (CursorOwner.NONE, CursorOwner.PHYSICAL)

    def reset(self) -> None:
        self.owner = CursorOwner.NONE
        self._last_hand = -1e9
        self._last_head = -1e9
