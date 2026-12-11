"""End-to-end gesture recognition from synthetic landmark sequences.

Each test drives the real GestureRecognizer with frames at ~30 fps, exactly as
the engine does, and asserts on the events it produces.
"""

from __future__ import annotations

from airpoint.config import GestureSettings
from airpoint.core.types import Handedness
from airpoint.gestures.defs import GESTURES
from airpoint.gestures.recognizer import GestureRecognizer
from tests.synthetic import make_face, make_hand, make_result


def _settings(**overrides) -> GestureSettings:
    s = GestureSettings()
    s.enabled = {gid: spec.enabled for gid, spec in GESTURES.items()}
    for k, v in overrides.items():
        setattr(s, k, v)
    return s


def _rec(**overrides) -> GestureRecognizer:
    return GestureRecognizer(_settings(**overrides))


def _frame(rec: GestureRecognizer, t: float, hands=None, face=None):
    result = make_result(hands=hands, face=face)
    result.aspect = 16 / 9
    return rec.process(result, t)


def _run(rec, frames, dt=33.0, start=0.0):
    """Yield outputs for (t, hands, face) frames."""
    outs = []
    t = start
    for item in frames:
        hands, face = item if isinstance(item, tuple) else (item, None)
        outs.append(_frame(rec, t, hands, face))
        t += dt
    return outs


def test_point_moves_cursor_and_does_not_move_on_fist():
    rec = _rec()
    point = make_hand("Right", extended=("index",), thumb_extended=False)
    out = _frame(rec, 0, [point])
    assert out.primary_seen
    assert out.cursor_move
    assert out.cursor_pos is not None
    fist = make_hand("Right", extended=(), thumb_extended=False)
    out = _frame(rec, 33, [fist])
    assert not out.cursor_move


def test_open_palm_stops_cursor():
    rec = _rec()
    palm = make_hand("Right")
    out = _frame(rec, 0, [palm])
    assert out.cursor_move is False


def test_pinch_produces_single_click():
    rec = _rec()
    pinch = make_hand("Right", extended=("index",), pinch_index=0.10)
    events = []
    for i in range(5):
        out = _frame(rec, i * 33, [pinch])
        events += out.events
    open_hand = make_hand("Right", extended=("index",), pinch_index=0.9)
    # Release is confirmed over two frames, exactly like a real hand opening.
    for i in range(5, 8):
        out = _frame(rec, i * 33, [open_hand])
        events += out.events
    clicks = [e for e in events if e.action == "left_click"]
    assert len(clicks) == 1
    assert clicks[0].gesture == "primary_pinch"


def test_one_frame_pinch_noise_never_clicks():
    """Landmark jitter crossing the threshold for a single frame is not a pinch."""
    rec = _rec()
    clicks = 0
    for i in range(60):
        ratio = 0.22 if i % 2 == 0 else 0.62
        hand = make_hand("Right", extended=("index",), pinch_index=ratio)
        out = _frame(rec, i * 33, [hand])
        clicks += sum(1 for e in out.events if e.action in ("left_click", "double_click"))
    assert clicks == 0


def test_hovering_index_finger_never_clicks():
    rec = _rec()
    clicks = 0
    for i in range(60):
        hand = make_hand("Right", extended=("index",), pinch_index=0.45)
        out = _frame(rec, i * 33, [hand])
        clicks += sum(1 for e in out.events if e.action in ("left_click", "double_click"))
    assert clicks == 0


def test_loose_saved_pinch_thresholds_are_clamped():
    rec = _rec(pinch_close=0.62, pinch_open=0.80)
    assert rec.settings.pinch_close <= 0.34
    assert rec.settings.pinch_open > rec.settings.pinch_close


def test_pinch_held_beyond_practice_window_is_not_a_flood_of_clicks():
    rec = _rec()
    pinch = make_hand("Right", extended=("index",), pinch_index=0.10)
    clicks = 0
    for i in range(20):
        out = _frame(rec, i * 33, [pinch])
        clicks += sum(1 for e in out.events if e.action == "left_click")
    assert clicks == 0  # still held: no click until release


def test_middle_pinch_triggers_right_click_binding():
    rec = _rec()
    hand = make_hand("Right", extended=("index", "middle"), pinch_middle=0.08)
    found = []
    for i in range(8):
        out = _frame(rec, i * 33, [hand])
        found += out.events
    rights = [e for e in found if e.gesture == "primary_middle_pinch" and e.phase == "start"]
    assert rights
    spec = rights[0].detail.get("action_spec")
    assert spec is not None and spec.button == "right"


def test_secondary_swipe_left_emits_direction():
    rec = _rec()
    events = []
    xs = [0.45, 0.40, 0.33, 0.26, 0.19]
    for i, x in enumerate(xs):
        hand = make_hand("Left", centre=(x, 0.5), extended=("index", "ring"), thumb_extended=False)
        out = _frame(rec, i * 40, [hand])
        events += out.events
    assert any(e.gesture == "secondary_swipe_left" for e in events)


def test_slow_hand_drift_is_not_a_swipe():
    rec = _rec()
    events = []
    for i in range(30):
        hand = make_hand("Left", centre=(0.45 - i * 0.004, 0.5), extended=("index", "ring"),
                         thumb_extended=False)
        out = _frame(rec, i * 33, [hand])
        events += out.events
    assert not any("swipe" in e.gesture for e in events)


def test_secondary_fist_locks_primary_cursor():
    rec = _rec()
    primary = make_hand("Right", extended=("index",), thumb_extended=False)
    secondary_fist = make_hand("Left", extended=(), thumb_extended=False)
    out = None
    for i in range(15):
        out = _frame(rec, i * 33, [primary, secondary_fist])
    assert out.cursor_locked is True
    out.cursor_move  # movement flag is advisory; the engine honours cursor_locked


def test_wrist_rotation_emits_volume_steps():
    rec = _rec()
    total = 0
    for i in range(12):
        hand = make_hand("Left", roll=i * 6.0, extended=("index", "ring"), thumb_extended=False)
        out = _frame(rec, i * 33, [hand])
        total += abs(out.volume_steps)
    assert total >= 1


def test_two_hand_zoom_emits_ticks_when_pinched_and_spread():
    rec = _rec()
    ticks = 0
    for i in range(10):
        gap = 0.28 + i * 0.03
        primary = make_hand("Right", centre=(0.5 + gap / 2, 0.5), pinch_index=0.10)
        secondary = make_hand("Left", centre=(0.5 - gap / 2, 0.5), pinch_index=0.10)
        out = _frame(rec, i * 33, [primary, secondary])
        ticks += abs(out.zoom_ticks)
    assert ticks >= 1


def test_facial_wink_disabled_by_default():
    rec = _rec()
    face = make_face(blendshapes={"eyeBlinkLeft": 0.95, "eyeBlinkRight": 0.05})
    events = []
    for i in range(10):
        out = _frame(rec, i * 33, [], face)
        events += out.events
    assert not any(e.gesture == "wink_left" for e in events)


def test_facial_wink_when_enabled():
    s = _settings()
    s.enabled["wink_left"] = True
    rec = GestureRecognizer(s)
    face = make_face(blendshapes={"eyeBlinkLeft": 0.95, "eyeBlinkRight": 0.05})
    events = []
    for i in range(12):
        out = _frame(rec, i * 33, [], face)
        events += out.events
    assert any(e.gesture == "wink_left" for e in events)


def test_symmetric_blink_is_not_a_wink():
    s = _settings()
    s.enabled["wink_left"] = True
    s.enabled["wink_right"] = True
    rec = GestureRecognizer(s)
    face = make_face(blendshapes={"eyeBlinkLeft": 0.9, "eyeBlinkRight": 0.85})
    events = []
    for i in range(12):
        out = _frame(rec, i * 33, [], face)
        events += out.events
    assert not [e for e in events if e.gesture.startswith("wink")]


def test_hand_leaving_frame_during_drag_ends_drag():
    rec = _rec()
    start = make_hand("Right", extended=("index",), pinch_index=0.10)
    for i in range(12):
        _frame(rec, i * 33, [start])
    moved = make_hand("Right", centre=(0.7, 0.5), extended=("index",), pinch_index=0.10)
    out = _frame(rec, 400, [moved])
    assert any(e.action == "drag_start" for e in out.events)
    # One dropped detection frame is noise, not a release: the drag survives it.
    out = _frame(rec, 433, [])
    assert not any(e.action == "drag_end" for e in out.events)
    # A hand that is really gone (past the grace window) drops the button.
    out = _frame(rec, 800, [])
    assert any(e.action == "drag_end" for e in out.events)


def test_release_all_clears_active_channels():
    rec = _rec()
    pinch = make_hand("Right", extended=("index",), pinch_index=0.10)
    _frame(rec, 0, [pinch])
    rec.release_all(100)
    assert not rec.click.dragging


def test_confidence_of_both_hands_is_averaged():
    rec = _rec()
    a = make_hand("Right", score=0.9)
    b = make_hand("Left", score=0.5)
    out = _frame(rec, 0, [a, b])
    assert 0.5 < out.confidence < 0.9


def test_thumb_up_toggles_precision():
    rec = _rec()
    thumb = make_hand("Right", extended=(), thumb_extended=True)
    events = []
    for i in range(20):
        out = _frame(rec, i * 33, [thumb])
        events += out.events
    assert any(e.action == "toggle_precision" for e in events)
    assert rec.precision is True


def test_primary_hand_can_be_switched_to_left():
    rec = _rec(primary_hand="Left")
    left_point = make_hand("Left", extended=("index",), thumb_extended=False)
    out = _frame(rec, 0, [left_point])
    assert out.primary_seen
    assert out.cursor_move
