"""Engine lifecycle state machine with an explicit safe default.

Legal transitions are enforced in one place so no code path can jump straight
from FAULT to injecting input without the user asking for it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable

from airpoint.core.types import EngineState

log = logging.getLogger(__name__)

_TRANSITIONS: dict[EngineState, set[EngineState]] = {
    EngineState.INACTIVE: {EngineState.ACTIVE, EngineState.FAULT, EngineState.STOPPED},
    EngineState.ACTIVE: {EngineState.PAUSED, EngineState.INACTIVE, EngineState.FAULT, EngineState.STOPPED},
    EngineState.PAUSED: {EngineState.ACTIVE, EngineState.INACTIVE, EngineState.STOPPED},
    EngineState.FAULT: {EngineState.INACTIVE, EngineState.STOPPED, EngineState.PAUSED},
    EngineState.STOPPED: {EngineState.INACTIVE},
}


@dataclass
class Lifecycle:
    on_change: Callable[[EngineState, str], None] | None = None
    state: EngineState = EngineState.INACTIVE
    reason: str = "startup"
    injection_allowed: bool = False

    def can(self, target: EngineState) -> bool:
        return target in _TRANSITIONS.get(self.state, set())

    def set(self, target: EngineState, reason: str = "", force: bool = False) -> bool:
        if target is self.state:
            return True
        if not force and not self.can(target):
            log.warning("illegal lifecycle transition %s -> %s (%s)", self.state, target, reason)
            return False
        previous = self.state
        self.state = target
        self.reason = reason or target.value
        if target in (EngineState.INACTIVE, EngineState.PAUSED, EngineState.FAULT, EngineState.STOPPED):
            self.injection_allowed = False
        log.info("lifecycle %s -> %s (%s)", previous.value, target.value, self.reason)
        if self.on_change:
            try:
                self.on_change(target, self.reason)
            except Exception:  # noqa: BLE001
                log.exception("lifecycle listener failed")
        return True

    def allow_injection(self, allowed: bool) -> bool:
        """Input may only be enabled while the engine is ACTIVE."""
        if allowed and self.state is not EngineState.ACTIVE:
            return False
        self.injection_allowed = allowed
        return True

    @property
    def running(self) -> bool:
        return self.state is not EngineState.STOPPED
