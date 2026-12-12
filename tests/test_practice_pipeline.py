"""End-to-end tests for the real gesture pipeline behind the Practice page.

These drive the actual recogniser with synthetic hands and push the result
through `Backend._practice_frame`, so a click that never fires, a drag that never
ends or a scroll that never ticks fails here instead of only in the app.
"""

from __future__ import annotations

import math

import pytest

from airpoint.core.types import GestureEvent
from airpoint.gestures.recognizer import GestureOutput, GestureRecognizer
from airpoint.tracking.hand_geometry import compute_metrics
from tests.synthetic import make_hand, make_result

STEP_MS = 40.0


def _frames(hands, start: float = 0.0) -> list:
    return [(h, start + STEP_MS * i) for i, h in enumerate(hands)]


def _run(rec: GestureRecognizer, hands) -> list[tuple[float, GestureOutput]]:
    out = []
    for hand, t_ms in _frames(hands):
        res = make_result([hand] if hand is not None else [])
        out.append((t_ms, rec.process(res, t_ms)))
    return out


def _actions(outputs) -> list[str]:
    return [e.action or "" for _, o in outputs for e in o.events if e.action]


@pytest.fixture()
def backend(qml_app):
    return qml_app[1]


def _practice(backend, hands) -> list[tuple[str, float, float, float]]:
    rec = GestureRecognizer(backend.settings.gestures)
    backend._practice = True
    backend._practice_state = backend._empty_practice_state(running=True)
    for hand, t_ms in _frames(hands):
        res = make_result([hand] if hand is not None else [])
        out = rec.process(res, t_ms)
        frame = type("Frame", (), {"result": res, "processed_at_ms": t_ms})()
        backend._practice_frame(frame, out)
    events = list(backend._practice_events)
    backend._practice = False
    return events


def test_pinch_click_with_natural_hand_drift(backend):
    """A click must survive the small palm movement of holding a pinch."""
    hands = [make_hand("Right", centre=(0.5 + 0.004 * i, 0.55), pinch_index=0.10)
             for i in range(6)]
    hands += [make_hand("Right", centre=(0.525, 0.55)) for _ in range(4)]
    events = _practice(backend, hands)
    assert [e[0] for e in events] == ["left"], events


def test_long_slow_pinch_is_still_a_click(backend):
    """Holding a pinch for a second without moving must click on release."""
    hands = [make_hand("Right", pinch_index=0.10) for _ in range(25)]
    hands += [make_hand("Right") for _ in range(4)]
    events = _practice(backend, hands)
    assert "left" in [e[0] for e in events], events
    assert "drag_start" not in [e[0] for e in events], events


def test_deliberate_move_drags_and_drops(backend):
    hands = [make_hand("Right", centre=(0.4 + 0.03 * i, 0.55), pinch_index=0.10)
             for i in range(12)]
    hands += [make_hand("Right", centre=(0.76, 0.55)) for _ in range(4)]
    actions = [e[0] for e in _practice(backend, hands)]
    assert actions.index("drag_start") < actions.index("drag_end"), actions
    assert "left" not in actions, actions


def test_hand_lost_mid_drag_ends_the_drag(backend):
    hands = [make_hand("Right", centre=(0.4 + 0.03 * i, 0.55), pinch_index=0.10)
             for i in range(12)]
    hands += [None] * 12  # 480 ms: a real loss, past the grace window
    actions = [e[0] for e in _practice(backend, hands)]
    assert "drag_start" in actions and "drag_end" in actions, actions


def test_brief_hand_loss_does_not_drop_a_drag(backend):
    """MediaPipe drops a hand for a frame or two; the drag must survive it."""
    hands = [make_hand("Right", centre=(0.4 + 0.03 * i, 0.55), pinch_index=0.10)
             for i in range(12)]
    hands += [None, None]          # 80 ms of missing frames mid-drag
    hands += [make_hand("Right", centre=(0.8, 0.55), pinch_index=0.10)] * 8
    hands += [make_hand("Right", centre=(0.8, 0.55))] * 4  # release
    actions = [e[0] for e in _practice(backend, hands)]
    drops = [i for i, a in enumerate(actions) if a == "drag_end"]
    assert drops, actions
    assert drops[0] == actions.index("drag_end"), actions
    # Exactly one drop, and it comes after the hand came back and let go.
    assert actions.count("drag_end") == 1, actions
    assert actions.index("drag_end") > actions.index("drag_start"), actions


def test_single_open_palm_frame_does_not_drop_a_drag(backend):
    """One noisy frame that reads as an open hand used to end the drag."""
    pinched = make_hand("Right", centre=(0.45, 0.55), pinch_index=0.10)
    hands = [pinched] * 12
    hands += [make_hand("Right", centre=(0.55, 0.55))]  # one open-palm frame
    hands += [make_hand("Right", centre=(0.6, 0.55), pinch_index=0.10)] * 6
    hands += [make_hand("Right", centre=(0.6, 0.55))] * 4
    actions = [e[0] for e in _practice(backend, hands)]
    assert actions.count("drag_end") == 1, actions


def test_press_is_pinned_on_the_aim_point_not_the_palm(backend):
    """The click used to be pinned on the palm centre, so every pinch dragged the
    pointer down and sideways and the click landed in the wrong place."""
    rec = GestureRecognizer(backend.settings.gestures)
    hand = make_hand("Right", centre=(0.5, 0.55), pinch_index=0.10)
    metrics = compute_metrics(hand)
    tip = (metrics.handedness.landmarks[8].x, metrics.handedness.landmarks[8].y)

    pinned = None
    for i in range(6):
        out = rec.process(make_result([hand]), 40.0 * i)
        if out.cursor_hold:
            pinned = out.cursor_pos
            break
    assert pinned is not None
    assert math.hypot(pinned[0] - tip[0], pinned[1] - tip[1]) < 0.01, (pinned, tip)
    assert math.hypot(pinned[0] - metrics.palm_center[0],
                      pinned[1] - metrics.palm_center[1]) > 0.04

    # Releasing keeps the pointer on the aim point for a moment, so the button-up
    # is injected there instead of at an anchor that already moved.
    open_hand = make_hand("Right", centre=(0.5, 0.55))
    for i in range(6, 9):
        out = rec.process(make_result([open_hand]), 40.0 * i)
        assert out.cursor_hold is True
        assert out.cursor_pos == pinned


def test_pointer_holds_still_while_a_pinch_is_pressed(backend):
    """Aiming must not drift between pinch and release, or clicks miss."""
    rec = GestureRecognizer(backend.settings.gestures)
    positions = []
    for i in range(10):
        hand = make_hand("Right", centre=(0.5 + 0.002 * i, 0.55), pinch_index=0.10)
        out = rec.process(make_result([hand]), 40.0 * i)
        positions.append(out.cursor_pos)
    held = positions[3:]
    assert max(abs(p[0] - held[0][0]) for p in held) < 1e-6, positions
    assert max(abs(p[1] - held[0][1]) for p in held) < 1e-6, positions


def test_pointer_lands_exactly_on_the_mapped_fingertip():
    """No offset, no shrinkage: a settled pointer sits on the mapped point."""
    from airpoint.cursor.controller import CursorController
    from airpoint.cursor.screen_mapping import Monitor, ScreenMapper

    mapper = ScreenMapper([Monitor(0, "P", 0, 0, 1920, 1080, True)])
    ctrl = CursorController(mapper=mapper)
    for i in range(40):
        target = ctrl.update((0.60, 0.40), 33.0 * i)
    want = mapper.map(0.60, 0.40)
    assert abs(target.x - want[0]) < 0.6, (target.x, want[0])
    assert abs(target.y - want[1]) < 0.6, (target.y, want[1])


def test_a_press_freezes_the_pointer_where_it_is_drawn():
    """The click must be injected at the pixel the user is looking at.

    Gliding the pointer onto the raw fingertip during the press moved it a few
    pixels in the direction the hand was travelling, which is the residual
    "drift down" that made clicks land beside the target.
    """
    from airpoint.cursor.controller import CursorController
    from airpoint.cursor.screen_mapping import Monitor, ScreenMapper

    ctrl = CursorController(mapper=ScreenMapper([Monitor(0, "P", 0, 0, 1920, 1080, True)]))
    ctrl.update((0.5, 0.5), 0)
    before = (ctrl.state.x, ctrl.state.y)
    target = ctrl.update((0.64, 0.64), 40, hold=True)
    assert target is not None
    assert (ctrl.state.x, ctrl.state.y) == before
    assert (round(target.x), round(target.y)) == (round(before[0]), round(before[1]))
    # And it starts following again as soon as the press ends.
    ctrl.update((0.64, 0.64), 80)
    assert (ctrl.state.x, ctrl.state.y) != before


def test_pointer_follows_again_once_dragging(backend):
    """A drag moves the pointer with the hand, from the pixel it was pinned to."""
    rec = GestureRecognizer(backend.settings.gestures)
    seen = []
    for i in range(16):
        hand = make_hand("Right", centre=(0.35 + 0.02 * i, 0.55), pinch_index=0.10)
        out = rec.process(make_result([hand]), 40.0 * i)
        seen.append((out.cursor_pos, rec.click.dragging))
    first = next(i for i, (_, dragging) in enumerate(seen) if dragging)
    before, at = seen[first - 1][0], seen[first][0]
    # No jump when the drag is confirmed: it starts where the pointer already is.
    assert math.hypot(at[0] - before[0], at[1] - before[1]) < 0.01, (before, at)
    # And afterwards it follows the palm one to one.
    assert seen[-1][0][0] > at[0] + 0.02, (at, seen[-1][0])


def test_a_quick_tap_is_a_click(backend):
    """The old 90 ms press floor swallowed every quick tap, so bubbles never burst."""
    pinch = make_hand("Right", extended=("index",), pinch_index=0.10)
    open_hand = make_hand("Right", extended=("index",), pinch_index=0.9)
    hands = [open_hand] * 3 + [pinch] * 4 + [open_hand] * 5
    actions = [e[0] for e in _practice(backend, hands)]
    assert "left" in actions, actions
    assert "drag_start" not in actions, actions


def test_a_slow_pair_is_injected_as_a_real_double_click():
    """Windows only pairs two clicks inside its own DoubleClickTime; a slower
    pair has to be injected as a double or it stays two singles forever."""
    from airpoint.system.windows_input import double_click_count

    assert double_click_count(200.0, system_ms=500) == 1
    assert double_click_count(700.0, system_ms=500) == 2
    assert double_click_count(0.0) == 1


def test_middle_pinch_is_a_right_click(backend):
    hands = [make_hand("Right", pinch_middle=0.10) for _ in range(6)]
    hands += [make_hand("Right") for _ in range(3)]
    assert "right" in [e[0] for e in _practice(backend, hands)]


def test_right_click_survives_a_thumb_on_the_middle_finger_pad(backend):
    """A real thumb touches the middle finger's pad, never its tip landmark, so
    the tip centres stay ~0.3-0.4 palm units apart. The old 0.28 threshold made
    right-click impossible for an actual hand."""
    hands = [make_hand("Right", extended=("index", "middle"), pinch_middle=0.40)
             for _ in range(8)]
    hands += [make_hand("Right", extended=("index", "middle")) for _ in range(4)]
    assert "right" in [e[0] for e in _practice(backend, hands)]


def test_double_pinch_at_a_human_speed_double_clicks(backend):
    """Two quick pinches are reported as one single click plus one double.

    The first click was already injected when it happened, so the double is the
    *second* click of the pair (Windows pairs the two); a second double-click
    injection would give three clicks.
    """
    pinch = make_hand("Right", extended=("index",), pinch_index=0.10)
    open_hand = make_hand("Right", extended=("index",), pinch_index=0.9)
    hands = [pinch] * 4 + [open_hand] * 6 + [pinch] * 4 + [open_hand] * 6
    actions = [e[0] for e in _practice(backend, hands)]
    assert actions == ["left", "double"], actions


def test_two_finger_motion_scrolls(backend):
    hands = [make_hand("Right", extended=("index", "middle"),
                       centre=(0.5, 0.35 + 0.03 * i)) for i in range(10)]
    assert "scroll" in [e[0] for e in _practice(backend, hands)]


def test_two_finger_scroll_never_reports_a_click():
    """The two-finger channel used to resolve to a left click."""
    rec = GestureRecognizer()
    outputs = _run(rec, [make_hand("Right", extended=("index", "middle"),
                                   centre=(0.5, 0.35 + 0.03 * i)) for i in range(10)])
    actions = _actions(outputs)
    assert "left_click" not in actions and "left" not in actions, actions
    assert "scroll" in actions, actions
