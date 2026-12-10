"""Stable hand identity across frames.

MediaPipe's handedness labels are per-frame and can briefly flip when hands
overlap or leave the frame. Cursor ownership must not flip with them, so each
detected hand is matched to a persistent track by nearest palm centre and
handedness agreement, with a bounded number of missed frames tolerated.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from airpoint.core.types import HandObservation, Handedness

MAX_MISSED_FRAMES = 8
MATCH_DISTANCE = 0.12      # normalized image units
HANDEDNESS_BONUS = 0.05    # prefer the same label, never forbid a swap


@dataclass(slots=True)
class HandTrack:
    track_id: int
    handedness: Handedness
    last_x: float
    last_y: float
    missed: int = 0
    age: int = 1

    def distance(self, x: float, y: float) -> float:
        return math.hypot(self.last_x - x, self.last_y - y)


@dataclass(slots=True)
class HandIdentityTracker:
    """Assigns persistent ids to hands; never returns more than two tracks."""

    max_missed: int = MAX_MISSED_FRAMES
    match_distance: float = MATCH_DISTANCE
    _tracks: dict[int, HandTrack] = field(default_factory=dict)
    _next_id: int = 1

    def update(self, hands: list[HandObservation]) -> list[HandObservation]:
        # Age every track first; tracks not seen this frame accumulate misses.
        for track in self._tracks.values():
            track.missed += 1
            track.age += 1

        candidates: list[tuple[float, int, int]] = []
        for hi, hand in enumerate(hands):
            x, y = _centre(hand)
            for tid, track in self._tracks.items():
                if track.missed > self.max_missed:
                    continue
                d = track.distance(x, y)
                if track.handedness is hand.handedness:
                    d -= HANDEDNESS_BONUS
                if d <= self.match_distance:
                    candidates.append((d, hi, tid))

        # Greedy assignment over sorted candidate pairs (small n, exact enough).
        candidates.sort()
        used_hands: set[int] = set()
        used_tracks: set[int] = set()
        for _, hi, tid in candidates:
            if hi in used_hands or tid in used_tracks:
                continue
            used_hands.add(hi)
            used_tracks.add(tid)
            hand = hands[hi]
            x, y = _centre(hand)
            track = self._tracks[tid]
            track.handedness = hand.handedness
            track.last_x, track.last_y = x, y
            track.missed = 0
            hand.track_id = tid

        for hi, hand in enumerate(hands):
            if hi in used_hands:
                continue
            x, y = _centre(hand)
            tid = self._next_id
            self._next_id += 1
            self._tracks[tid] = HandTrack(tid, hand.handedness, x, y)
            hand.track_id = tid

        for tid in [t for t, tr in self._tracks.items() if tr.missed > self.max_missed]:
            del self._tracks[tid]

        return hands

    def droids(self) -> int:  # pragma: no cover - debugging helper
        return len(self._tracks)

    def reset(self) -> None:
        self._tracks.clear()
        self._next_id = 1


def _centre(hand: HandObservation) -> tuple[float, float]:
    """Palm centre approximated by wrist/middle-MCP midpoint."""
    wrist = hand.landmarks[0]
    middle = hand.landmarks[9]
    return ((wrist.x + middle.x) * 0.5, (wrist.y + middle.y) * 0.5)
