"""Cursor ownership arbitration and dwell clicking."""

from __future__ import annotations

from airpoint.accessibility.dwell import DwellClicker
from airpoint.core.types import CursorOwner
from airpoint.cursor.input_fusion import FusionConfig, InputFusion


def test_head_only_mode_ignores_hands():
    f = InputFusion(FusionConfig(mode="head"))
    assert f.select(0, hand_present=True, head_present=False) is CursorOwner.NONE
    assert f.select(10, hand_present=True, head_present=True) is CursorOwner.HEAD


def test_hand_mode_ignores_head():
    f = InputFusion(FusionConfig(mode="right_hand"))
    assert f.select(0, hand_present=False, head_present=True) is CursorOwner.NONE
    assert f.select(10, hand_present=True, head_present=True) is CursorOwner.HAND


def test_physical_mouse_always_wins():
    f = InputFusion(FusionConfig(mode="dual_hand"))
    assert f.select(0, hand_present=True, head_present=True, physical=True) is CursorOwner.PHYSICAL


def test_physical_priority_can_be_disabled():
    f = InputFusion(FusionConfig(mode="dual_hand", physical_priority=False))
    assert f.select(0, hand_present=True, head_present=True, physical=True) is CursorOwner.HAND


def test_hybrid_prefers_hand_then_falls_back_to_head():
    f = InputFusion(FusionConfig(mode="hybrid", hand_release_ms=200))
    assert f.select(0, hand_present=True, head_present=True) is CursorOwner.HAND
    assert f.select(100, hand_present=False, head_present=True) is CursorOwner.HAND  # grace
    assert f.select(400, hand_present=False, head_present=True) is CursorOwner.HEAD


def test_hybrid_never_has_two_owners():
    f = InputFusion(FusionConfig(mode="hybrid"))
    owners = {
        f.select(t, hand_present=(t % 2 == 0), head_present=True)
        for t in range(0, 400, 50)
    }
    assert owners <= {CursorOwner.HAND, CursorOwner.HEAD, CursorOwner.NONE}


def test_dwell_fires_once_after_hold():
    d = DwellClicker(dwell_ms=500, radius_px=20)
    assert d.update(0, 100, 100) is False
    assert d.update(200, 102, 100) is False
    assert d.update(400, 101, 99) is False
    assert d.update(510, 100, 100) is True
    assert d.update(600, 100, 100) is False


def test_dwell_movement_resets_progress():
    d = DwellClicker(dwell_ms=400, radius_px=15)
    d.update(0, 100, 100)
    d.update(200, 100, 100)
    assert d.progress_at(200) > 0.3
    d.update(250, 300, 100)  # moved far
    assert d.update(400, 300, 100) is False


def test_dwell_rearms_only_after_moving_away_and_cooldown():
    d = DwellClicker(dwell_ms=200, radius_px=10, rearm_distance_px=40, cooldown_ms=100)
    d.update(0, 50, 50)
    assert d.update(250, 50, 50) is True
    assert d.update(300, 50, 50) is False
    assert d.update(350, 50, 50) is False
    d.update(400, 150, 50)   # moved away -> re-armed here
    d.update(500, 150, 50)
    assert d.update(620, 150, 50) is True


def test_dwell_progress_is_bounded():
    d = DwellClicker(dwell_ms=1000, radius_px=30)
    d.update(0, 10, 10)
    assert 0.0 <= d.progress_at(500) <= 1.0
    assert d.progress_at(500) == 0.5
