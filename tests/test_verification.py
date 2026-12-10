"""Test & Verify session: readiness requires real detections."""

from __future__ import annotations

from airpoint.calibration.verification import REQUIRED_GESTURES, VerificationSession
from airpoint.gestures.recognizer import GestureOutput
from tests.synthetic import make_face, make_hand, make_result


def _frame(hands=None, face=None):
    result = make_result(hands=hands, face=face)
    return type("TF", (), {"result": result})()


def test_starts_incomplete():
    v = VerificationSession()
    report = v.report()
    assert report["ready"] is False
    assert report["score"] == 0
    assert len(report["missing"]) >= len(REQUIRED_GESTURES)


def test_hands_and_gestures_mark_items():
    v = VerificationSession()
    out = GestureOutput(detected={g: True for g in REQUIRED_GESTURES}, confidence=0.9,
                        primary_seen=True, secondary_seen=True)
    v.update(_frame([make_hand("Right"), make_hand("Left")]), out, 100)
    report = v.report()
    assert report["ready"] is True
    assert report["score"] >= 95
    assert report["missing"] == []


def test_missing_one_gesture_blocks_readiness():
    v = VerificationSession()
    detected = {g: True for g in REQUIRED_GESTURES if g != "secondary_fist"}
    v.update(_frame([make_hand("Right"), make_hand("Left")]), GestureOutput(detected=detected), 100)
    report = v.report()
    assert report["ready"] is False
    assert report["missing"] == ["secondary_fist"]


def test_only_primary_hand_detected_keeps_secondary_missing():
    v = VerificationSession()
    out = GestureOutput(detected={g: True for g in REQUIRED_GESTURES}, confidence=0.8)
    v.update(_frame([make_hand("Right")]), out, 100)
    assert v.report()["ready"] is False
    assert "secondary_hand" in v.report()["missing"]


def test_head_checks_are_optional_but_tracked():
    v = VerificationSession()
    v.update(_frame(face=make_face()), GestureOutput(), 100)
    assert v.report()["items"]
    head_items = [i for i in v.report()["items"] if i["category"] == "head"]
    assert any(i["detected"] for i in head_items)


def test_head_motion_span_is_measured():
    v = VerificationSession()
    for i, yaw in enumerate([-8, -4, 0, 5, 10]):
        out = GestureOutput(head_offset=(yaw, yaw / 2))
        v.update(None, out, i * 100)
    assert v.report()["head_yaw_span"] >= 10


def test_reset_clears_evidence():
    v = VerificationSession()
    out = GestureOutput(detected={g: True for g in REQUIRED_GESTURES})
    v.update(_frame([make_hand("Right"), make_hand("Left")]), out, 100)
    assert v.report()["ready"]
    v.reset()
    assert not v.report()["ready"]
