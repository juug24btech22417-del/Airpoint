"""Gesture channels: activation, cooldown, release, single-fire semantics."""

from __future__ import annotations

import pytest

from airpoint.gestures.state_machine import (
    ChannelConfig,
    ClickIntent,
    GestureChannel,
    HoldChannel,
    Phase,
)


def test_drag_needs_palm_motion_not_fingertip_motion():
    """Closing a pinch moves the index tip a few percent on its own. Measuring the
    drag there turned every held click into a drag that grabbed the window under
    the pointer."""
    intent = ClickIntent()
    palm = (0.50, 0.60)
    intent.update(True, 0.0, (0.50, 0.50), 0.9, "Right", motion=palm)
    actions = []
    for i in range(1, 20):
        tip = (0.50 + 0.004 * i, 0.50 + 0.002 * i)  # ~8% of tip travel, palm still
        actions += [e.action for e in intent.update(True, 40.0 * i, tip, 0.9, "Right", motion=palm)]
    assert "drag_start" not in actions

    actions = []
    for i in range(1, 6):
        moved = (0.50 + 0.02 * i, 0.60)
        actions += [e.action for e in intent.update(True, 800 + 40.0 * i, tip, 0.9, "Right", motion=moved)]
    assert "drag_start" in actions


def test_a_drag_starts_on_the_pinned_pixel():
    intent = ClickIntent()
    intent.drag_min_distance = 0.04
    intent.drag_hold_ms = 200
    intent.update(True, 0.0, (0.42, 0.31), 0.9, "Right", motion=(0.50, 0.60))
    started = None
    for i in range(1, 8):
        motion = (0.50 + 0.02 * i, 0.60)
        for event in intent.update(True, 40.0 * i, (0.42 + 0.01 * i, 0.31), 0.9, "Right", motion=motion):
            if event.action == "drag_start":
                started = i
    assert started is not None
    assert intent.drag_position((0.50 + 0.02 * started, 0.60)) == pytest.approx((0.42, 0.31))
    assert intent.drag_position((0.50 + 0.02 * started + 0.05, 0.60))[0] == pytest.approx(0.47)


def test_activation_requires_sustained_condition():
    ch = GestureChannel("g", ChannelConfig(activation_ms=100, release_ms=50, cooldown_ms=0))
    assert ch.update(True, 1.0, 0) == []
    assert ch.update(True, 1.0, 50) == []
    events = ch.update(True, 1.0, 120)
    assert len(events) == 1
    assert events[0].phase == "start"
    assert ch.phase is Phase.ACTIVE


def test_flicker_does_not_activate():
    ch = GestureChannel("g", ChannelConfig(activation_ms=100))
    ch.update(True, 1.0, 0)
    ch.update(False, 1.0, 60)
    assert ch.update(True, 1.0, 90) == []
    assert ch.update(True, 1.0, 120) == []
    assert not ch.active


def test_release_needs_release_time_and_emits_end_once():
    ch = GestureChannel("g", ChannelConfig(activation_ms=10, release_ms=80, cooldown_ms=0))
    ch.update(True, 1.0, 0)
    ch.update(True, 1.0, 20)
    assert ch.active
    assert ch.update(False, 1.0, 30) == []
    events = ch.update(False, 1.0, 120)
    assert [e.phase for e in events] == ["end"]
    assert not ch.active
    assert ch.update(False, 1.0, 200) == []


def test_cooldown_blocks_immediate_reactivation():
    ch = GestureChannel("g", ChannelConfig(activation_ms=10, release_ms=10, cooldown_ms=500))
    ch.update(True, 1.0, 0)
    ch.update(True, 1.0, 20)
    ch.update(False, 1.0, 30)
    ch.update(False, 1.0, 60)
    assert not ch.active
    assert ch.update(True, 1.0, 100) == []
    assert ch.update(True, 1.0, 200) == []  # still inside cooldown
    events = ch.update(True, 1.0, 520)
    assert events and events[0].phase == "start"


def test_low_confidence_never_activates():
    ch = GestureChannel("g", ChannelConfig(activation_ms=10, confidence_min=0.6))
    for t in range(0, 200, 10):
        assert ch.update(True, 0.4, t) == []
    assert not ch.active


def test_disabled_channel_releases_immediately():
    ch = GestureChannel("g", ChannelConfig(activation_ms=10, enabled=False))
    ch.phase = Phase.ACTIVE
    ch._active = True
    events = ch.update(True, 1.0, 100)
    assert [e.phase for e in events] == ["end"]


def test_force_release_is_idempotent():
    ch = GestureChannel("g", ChannelConfig(activation_ms=10))
    ch.update(True, 1.0, 0)
    ch.update(True, 1.0, 20)
    first = ch.force_release(100)
    second = ch.force_release(110)
    assert len(first) == 1 and second == []


def test_click_intent_single_click_per_pinch():
    ci = ClickIntent(tap_max_ms=300, double_click_ms=400)
    pos = (0.5, 0.5)
    assert ci.update(True, 0, pos, 1.0, "Right") == []
    events = ci.update(False, 150, pos, 1.0, "Right")
    assert len(events) == 1
    assert events[0].action == "left_click"
    # no further events on subsequent idle frames
    assert ci.update(False, 200, pos, 1.0, "Right") == []


def test_click_intent_double_pinch_double_click():
    ci = ClickIntent(tap_max_ms=300, double_click_ms=400)
    pos = (0.5, 0.5)
    ci.update(True, 0, pos, 1.0, "Right")
    ci.update(False, 120, pos, 1.0, "Right")
    ci.update(True, 250, pos, 1.0, "Right")
    events = ci.update(False, 400, pos, 1.0, "Right")
    assert events[0].action == "double_click"


def test_click_intent_ignores_a_flicker_shorter_than_min_press():
    """A one or two frame landmark dip must never inject a click."""
    ci = ClickIntent(tap_max_ms=320, min_press_ms=90)
    pos = (0.5, 0.5)
    ci.update(True, 0, pos, 1.0, "Right")
    assert ci.update(False, 35, pos, 1.0, "Right") == []


def test_click_intent_ignores_low_confidence_presses():
    ci = ClickIntent(min_press_ms=90, confidence_min=0.45)
    pos = (0.5, 0.5)
    ci.update(True, 0, pos, 0.2, "Right")
    assert ci.update(False, 150, pos, 0.2, "Right") == []


def test_click_intent_slow_pinch_is_still_a_click():
    """A slow, deliberate pinch must click. Dropping anything held longer than
    tap_max silently threw away most real clicks."""
    ci = ClickIntent(tap_max_ms=200, drag_hold_ms=500)
    pos = (0.5, 0.5)
    ci.update(True, 0, pos, 1.0, "Right")
    events = ci.update(False, 450, pos, 1.0, "Right")
    assert [e.action for e in events] == ["left_click"]


def test_drag_starts_while_held_and_ends_on_release():
    ci = ClickIntent(drag_hold_ms=200, drag_min_distance=0.02, tap_max_ms=250)
    start = (0.5, 0.5)
    ci.update(True, 0, start, 1.0, "Right")
    assert ci.update(True, 100, start, 1.0, "Right") == []
    moved = (0.6, 0.5)
    events = ci.update(True, 260, moved, 1.0, "Right")
    assert [e.action for e in events] == ["drag_start"]
    assert ci.dragging
    events = ci.update(False, 400, moved, 1.0, "Right")
    assert [e.action for e in events] == ["drag_end"]
    assert not ci.dragging


def test_hold_channel_fires_once_after_delay():
    hold = HoldChannel("menu", hold_ms=1000, cooldown_ms=500)
    fired = []
    for t in range(0, 1500, 100):
        fired += hold.update(True, 1.0, t)
    assert len(fired) == 1
    assert fired[0].phase == "fire"
    for t in range(1500, 2600, 100):
        fired += hold.update(True, 1.0, t)
    assert len(fired) == 1


def test_hold_channel_resets_when_condition_drops():
    hold = HoldChannel("menu", hold_ms=500)
    assert hold.update(True, 1.0, 0) == []
    assert hold.update(False, 1.0, 200) == []   # dropped before firing
    assert hold.update(True, 1.0, 300) == []     # re-armed at 300
    assert hold.update(True, 1.0, 700) == []     # 400 ms held: not yet
    assert len(hold.update(True, 1.0, 820)) == 1  # 520 ms held: fires
