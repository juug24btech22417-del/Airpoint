"""Text typing must reach the guard as ordinary key events."""

from __future__ import annotations

import pytest

from airpoint.safety.input_guard import InputGuard
from airpoint.system.text_input import char_to_key, type_text
from airpoint.system.windows_input import VK, RecordingInput


@pytest.mark.parametrize(
    "ch,expected_vk,shift",
    [
        ("a", VK["a"], False),
        ("A", VK["a"], True),
        ("7", VK["7"], False),
        (" ", VK["space"], False),
        ("!", VK["1"], True),
        ("?", VK["/"], True),
        ("-", VK["-"], False),
        ("_", VK["-"], True),
        ("\n", VK["enter"], False),
    ],
)
def test_char_mapping(ch, expected_vk, shift):
    assert char_to_key(ch) == (expected_vk, shift)


def test_unsupported_char_is_rejected():
    assert char_to_key("\u00e9") is None


def test_type_text_sends_keys_through_guard():
    rec = RecordingInput()
    guard = InputGuard(rec)
    guard.enable()

    typed, skipped = type_text(guard, "Hi!")

    assert (typed, skipped) == (3, 0)
    downs = [vk for kind, vk in ((e[0], e[1]) for e in rec.events) if kind == "keydown"]
    ups = [vk for kind, vk in ((e[0], e[1]) for e in rec.events) if kind == "keyup"]
    assert downs.count(VK["shift"]) == 2  # 'H' and '!'
    assert VK["h"] in downs and VK["i"] in downs and VK["1"] in downs
    assert sorted(downs) == sorted(ups)  # every press has a matching release


def test_type_text_does_nothing_when_disabled():
    rec = RecordingInput()
    guard = InputGuard(rec)  # disabled by default: safe start
    typed, skipped = type_text(guard, "abc")
    assert typed == 0 and skipped == 3
    assert rec.events == []
