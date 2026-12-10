"""Virtual keyboard, word suggestions and the calibration wizard."""

from __future__ import annotations

from airpoint.accessibility.virtual_keyboard import VirtualKeyboard, WordSuggestor
from airpoint.calibration.wizard import CalibrationWizard, StepKind
from airpoint.core.types import TrackingFrame
from airpoint.gestures.recognizer import GestureOutput
from tests.synthetic import make_face, make_hand, make_result


# ---------------------------------------------------------------------------
# virtual keyboard
# ---------------------------------------------------------------------------
def test_typing_and_shift():
    kb = VirtualKeyboard()
    kb.press("h")
    kb.press("i")
    assert kb.text == "hi"
    kb.press("shift")
    kb.press("a")
    assert kb.text == "hiA"
    assert kb.layout == "lower"  # shift resets after one character


def test_space_comma_period_and_enter():
    kb = VirtualKeyboard()
    for key in ("a", "space", "b", "comma", "period", "enter"):
        kb.press(key)
    assert kb.text == "a b,.\n"


def test_backspace_and_delete():
    kb = VirtualKeyboard()
    for ch in "abc":
        kb.press(ch)
    kb.press("backspace")
    assert kb.text == "ab"
    kb.press("home")
    kb.press("delete")
    assert kb.text == "b"


def test_navigation_moves_caret():
    kb = VirtualKeyboard()
    for ch in "xy":
        kb.press(ch)
    kb.press("left")
    kb.press("z")
    assert kb.text == "xzy"
    kb.press("home")
    assert kb.caret == 0
    kb.press("end")
    assert kb.caret == len(kb.text)


def test_symbols_layout():
    kb = VirtualKeyboard()
    kb.press("sym")
    assert kb.layout == "symbols"
    kb.press("1")
    assert kb.text == "1"
    kb.press("abc")
    assert kb.layout == "lower"


def test_text_buffer_is_bounded():
    kb = VirtualKeyboard(max_length=20)
    for _ in range(50):
        kb.press("a")
    assert len(kb.text) == 20
    assert kb.caret <= 20


def test_suggestions_come_from_local_word_list():
    s = WordSuggestor(["hello", "help", "helm", "world"])
    assert s.suggest("hel")[:3] == ["hello", "help", "helm"]
    assert s.suggest("") == []
    kb = VirtualKeyboard()
    kb.attach_suggestor(s)
    for ch in "hel":
        kb.press(ch)
    assert "hello" in kb.suggestions
    kb.apply_suggestion("hello")
    assert kb.text == "hello "


def test_learned_words_are_suggested():
    s = WordSuggestor(["alpha"])
    s.learn("zebra")
    assert "zebra" in s.suggest("zeb")


# ---------------------------------------------------------------------------
# calibration wizard
# ---------------------------------------------------------------------------
def _tf(hands=None, face=None, image_shape=(240, 320, 3)):
    result = make_result(hands=hands, face=face)
    frame = type("Frame", (), {"shape": image_shape})()
    return TrackingFrame(result=result, frame=frame, processed_at_ms=0.0)


def _run_step(wizard, kind, frames, dt=100.0):
    """Advance the wizard to `kind` and feed frames into it."""
    for i, s in enumerate(wizard.state):
        if s.step.id is kind:
            wizard.go_to(i)
            break
    t = 1000.0
    for hands, face, out in frames:
        wizard.feed(_tf(hands, face), out, t)
        t += dt
    return wizard


def test_wizard_starts_at_camera_step():
    w = CalibrationWizard()
    assert w.current.step.id is StepKind.CAMERA
    assert not w.done


def test_camera_step_completes_on_first_frame():
    w = CalibrationWizard()
    w.feed(_tf([make_hand("Right")]), GestureOutput(confidence=0.8), 1000)
    assert w.current.completed
    assert w.values["camera_size"] == [320, 240]


def test_next_refuses_incomplete_required_step():
    w = CalibrationWizard()
    assert w.next() is False
    w.skip()
    assert w.index == 1


def test_positioning_needs_hand_and_face():
    w = CalibrationWizard()
    w.go_to(1)
    out = GestureOutput(confidence=0.8)
    w.feed(_tf([make_hand("Right")]), out, 1000)
    assert not w.current.completed
    w.feed(_tf([make_hand("Right")], make_face()), out, 4000)
    assert w.current.completed


def test_head_steps_are_skipped_when_face_tracking_is_off():
    """Without the face model there is nothing to measure, so the step must say so
    instead of waiting forever."""
    w = CalibrationWizard(require_face=False)
    assert w.go_to(5)
    w.feed(_tf(face=make_face()), GestureOutput(confidence=0.8, head_offset=(0.0, 0.0)), 1000)
    assert w.current.skipped
    assert "Face tracking is off" in w.current.message
    assert w.current.step.id is StepKind.HEAD_NEUTRAL
    assert w.next() is True  # the UI's Next button must be able to move on
    assert w.current.step.id is StepKind.HEAD_RANGE


def test_positioning_only_needs_a_hand_when_face_tracking_is_off():
    w = CalibrationWizard(require_face=False)
    w.go_to(1)
    out = GestureOutput(confidence=0.8)
    w.feed(_tf([make_hand("Right")]), out, 1000)
    assert not w.current.completed  # still inside min_seconds
    w.feed(_tf([make_hand("Right")]), out, 4000)
    assert w.current.completed


def test_range_step_records_region_from_movement():
    w = CalibrationWizard()
    w.go_to(4)
    out = GestureOutput(confidence=0.8)
    t = 1000.0
    for i in range(40):
        out.cursor_pos = (0.25 + (i % 10) * 0.04, 0.3 + (i % 8) * 0.03)
        w.feed(_tf([make_hand("Right")]), out, t)
        t += 100
    assert w.current.completed
    region = w.values["region"]
    assert len(region) == 4
    assert region[0] < region[2] and region[1] < region[3]


def test_pinch_step_produces_thresholds():
    w = CalibrationWizard()
    w.go_to(7)
    out = GestureOutput(confidence=0.8)
    t = 1000.0
    for i in range(40):
        ratio = 0.08 if i % 2 == 0 else 0.85
        hand = make_hand("Right", extended=("index",), pinch_index=ratio)
        w.feed(_tf([hand]), out, t)
        t += 100
    assert w.current.completed
    assert w.values["pinch_close"] < w.values["pinch_open"]


def test_head_neutral_collects_samples():
    w = CalibrationWizard()
    w.go_to(5)
    out = GestureOutput(confidence=0.8, head_offset=(0.0, 0.0))
    t = 1000.0
    for _ in range(25):
        w.feed(_tf(face=make_face(yaw=4.0, pitch=1.0)), out, t)
        t += 100
    assert w.current.completed
    assert w.values["head_neutral"][0] > 0


def test_summary_values_are_json_friendly():
    import json

    w = CalibrationWizard()
    w.values.update({"region": [0.1, 0.1, 0.9, 0.9], "pinch_close": 0.2})
    json.dumps(w.summary_values())
    report = w.final_report()
    assert report["steps_total"] == len(w.state)
    assert "values" in report


def test_recalibration_can_jump_to_a_step():
    w = CalibrationWizard()
    assert w.go_to(5)
    assert w.current.step.id is StepKind.HEAD_NEUTRAL
    assert w.go_to(99) is False
