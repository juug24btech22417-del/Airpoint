"""Thread-safe publish/subscribe bus used to decouple engine from UI."""

from __future__ import annotations

import logging
import threading
from collections import defaultdict
from typing import Any, Callable

log = logging.getLogger(__name__)

Listener = Callable[[Any], None]


class EventBus:
    """Minimal synchronous pub/sub with per-topic listener lists.

    Listeners are invoked outside the internal lock so a handler may publish or
    subscribe without deadlocking. Exceptions in listeners are logged and
    isolated: one broken UI listener must never stop input injection.
    """

    def __init__(self) -> None:
        self._listeners: dict[str, list[Listener]] = defaultdict(list)
        self._lock = threading.RLock()
        self._paused = False

    def subscribe(self, topic: str, listener: Listener) -> Callable[[], None]:
        with self._lock:
            self._listeners[topic].append(listener)

        def unsubscribe() -> None:
            with self._lock:
                if listener in self._listeners.get(topic, []):
                    self._listeners[topic].remove(listener)

        return unsubscribe

    def unsubscribe_all(self) -> None:
        with self._lock:
            self._listeners.clear()

    def set_paused(self, paused: bool) -> None:
        self._paused = paused

    def publish(self, topic: str, payload: Any = None) -> None:
        if self._paused:
            return
        with self._lock:
            listeners = list(self._listeners.get(topic, ()))
        for listener in listeners:
            try:
                listener(payload)
            except Exception:  # noqa: BLE001 - listener isolation is intentional
                log.exception("listener for topic %r failed", topic)

    def listener_count(self, topic: str) -> int:
        with self._lock:
            return len(self._listeners.get(topic, ()))


class Topics:
    """Canonical topic names (strings keep cross-thread usage trivial)."""

    TRACKING = "tracking"          # TrackingFrame
    TELEMETRY = "telemetry"        # dict of engine stats
    GESTURE = "gesture"            # GestureEvent
    STATE = "state"                # EngineState
    CURSOR = "cursor"              # CursorTarget
    DWELL = "dwell"                # float progress 0..1
    ERROR = "error"                # str
    LOG = "log"                    # str
    PROFILE = "profile"            # profile name
    HUD = "hud"                    # dict snapshot for the floating HUD
    CALIBRATION = "calibration"    # dict progress
