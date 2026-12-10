"""Optional audio feedback (off by default, never blocks the tracking thread)."""

from __future__ import annotations

import logging
import sys
import threading

log = logging.getLogger(__name__)

_ENABLED = False
_LOCK = threading.Lock()


def set_enabled(enabled: bool) -> None:
    global _ENABLED
    _ENABLED = bool(enabled)


def enabled() -> bool:
    return _ENABLED


def cue(kind: str = "click") -> None:
    """Play a short cue on a daemon thread so inference timing is unaffected."""
    if not _ENABLED or sys.platform != "win32":
        return

    def _play() -> None:
        try:
            import winsound

            freq = {"click": 880, "toggle": 1200, "error": 320}.get(kind, 880)
            duration = {"click": 35, "toggle": 45, "error": 160}.get(kind, 35)
            winsound.Beep(freq, duration)
        except Exception:  # pragma: no cover - audio is best effort
            log.debug("audio cue failed", exc_info=True)

    threading.Thread(target=_play, daemon=True, name="airpoint-audio").start()
