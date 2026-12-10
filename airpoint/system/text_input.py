"""Type arbitrary text through the guarded SendInput backend.

Used by the on-screen keyboard's Send button so that the buffer really reaches the
focused application instead of being discarded.
"""

from __future__ import annotations

import logging

from airpoint.safety.input_guard import InputGuard
from airpoint.system.windows_input import VK

log = logging.getLogger(__name__)

_SHIFTED = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7",
    "*": "8", "(": "9", ")": "0",
    ":": ";", '"': "'", "<": ",", ">": ".", "?": "/", "_": "-", "+": "=",
    "{": "[", "}": "]", "|": "\\", "~": "`",
}

DIRECT = {
    " ": "space", "\n": "enter", "\t": "tab", "-": "-", "=": "=", "[": "[",
    "]": "]", "\\": "\\", ";": ";", "'": "'", ",": ",", ".": ".", "/": "/",
    "`": "`",
}


def char_to_key(ch: str) -> tuple[int, bool] | None:
    """Return (virtual key, needs_shift) for a character, or None if unsupported."""
    if ch == "\n":
        return (VK["enter"], False)
    if ch == "\t":
        return (VK["tab"], False)
    if ch in DIRECT:
        vk = VK.get(DIRECT[ch])
        return (vk, False) if vk is not None else None
    if ch.isalpha():
        vk = VK.get(ch.lower())
        # Non-ASCII letters (é, ü, ...) have no single VK on a US layout.
        return (vk, ch.isupper()) if vk is not None else None
    if ch.isdigit():
        return (VK[ch], False)
    if ch in _SHIFTED:
        vk = VK.get(_SHIFTED[ch])
        return (vk, True) if vk is not None else None
    return None


def type_text(guard: InputGuard, text: str) -> tuple[int, int]:
    """Type text with the guard. Returns (typed, skipped) character counts."""
    typed = skipped = 0
    shift = VK["shift"]
    for ch in text:
        mapped = char_to_key(ch)
        if mapped is None:
            skipped += 1
            continue
        vk, needs_shift = mapped
        ok = guard.tap(vk, (shift,) if needs_shift else ())
        typed += 1 if ok else 0
        skipped += 0 if ok else 1
    if skipped:
        log.info("typed %s chars, skipped %s unsupported", typed, skipped)
    return (typed, skipped)
