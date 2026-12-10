"""Watchdog: guarantees input is released when tracking stops behaving.

Two failure modes are covered:
* the pipeline stalls (camera unplugged, model hung) - heartbeat goes stale;
* the machine sleeps and resumes - wall clock jumps but monotonic lags, so a large
  gap in the loop is treated as a resume event and everything is released.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)


class Watchdog(threading.Thread):
    def __init__(
        self,
        on_stall: Callable[[], None],
        on_resume: Callable[[], None] | None = None,
        timeout_ms: float = 1500.0,
        interval_ms: float = 100.0,
        sleep_gap_ms: float = 3000.0,
    ) -> None:
        super().__init__(name="airpoint-watchdog", daemon=True)
        self._on_stall = on_stall
        self._on_resume = on_resume
        self.timeout_ms = timeout_ms
        self.interval_ms = interval_ms
        self.sleep_gap_ms = sleep_gap_ms
        self._last_beat = time.monotonic() * 1000.0
        # NB: not `_stop` - that name belongs to threading.Thread.
        self._stop_event = threading.Event()
        self._active = False
        self._stalled_reported = False
        self._lock = threading.Lock()

    def heartbeat(self) -> None:
        with self._lock:
            self._last_beat = time.monotonic() * 1000.0
            self._stalled_reported = False

    def set_active(self, active: bool) -> None:
        with self._lock:
            self._active = active
            if not active:
                self._stalled_reported = False

    def run(self) -> None:  # pragma: no cover - threaded
        last_tick = time.monotonic() * 1000.0
        while not self._stop_event.wait(self.interval_ms / 1000.0):
            now = time.monotonic() * 1000.0
            gap = now - last_tick
            last_tick = now
            if gap > self.sleep_gap_ms:
                log.warning("system resume detected (%.0f ms gap)", gap)
                if self._on_resume:
                    try:
                        self._on_resume()
                    except Exception:  # noqa: BLE001
                        log.exception("resume handler failed")
                continue
            with self._lock:
                active = self._active
                since = now - self._last_beat
                already = self._stalled_reported
            if active and since > self.timeout_ms and not already:
                with self._lock:
                    self._stalled_reported = True
                log.warning("tracking stalled for %.0f ms; releasing input", since)
                try:
                    self._on_stall()
                except Exception:  # noqa: BLE001
                    log.exception("stall handler failed")

    def stop(self) -> None:
        self._stop_event.set()

    def check_now(self) -> bool:
        """Synchronous check used by tests."""
        with self._lock:
            since = time.monotonic() * 1000.0 - self._last_beat
            active = self._active
            if active and since > self.timeout_ms and not self._stalled_reported:
                self._stalled_reported = True
                return True
        return False
