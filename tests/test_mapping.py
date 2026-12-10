"""Coordinate mapping: calibration region, multi-monitor, negative coords, portrait."""

from __future__ import annotations

import pytest

from airpoint.cursor.screen_mapping import Monitor, ScreenMapper, virtual_bounds


def _monitors():
    return [
        Monitor(0, "Primary", 0, 0, 1920, 1080, primary=True),
        Monitor(1, "Left", -1920, 0, 1920, 1080),
    ]


def test_region_corners_map_to_screen_edges():
    mapper = ScreenMapper([Monitor(0, "P", 0, 0, 1920, 1080, True)], target=0)
    assert mapper.map(0.12, 0.12) == pytest.approx((0.0, 0.0), abs=1.5)
    right, bottom = mapper.map(0.88, 0.88)
    assert right == pytest.approx(1919, abs=1.5)
    assert bottom == pytest.approx(1079, abs=1.5)


def test_outside_region_is_clamped_to_screen():
    mapper = ScreenMapper([Monitor(0, "P", 0, 0, 1000, 800, True)], target=0)
    x, y = mapper.map(-2.0, 3.0)
    assert 0 <= x <= 999 and 0 <= y <= 799


def test_virtual_bounds_handle_negative_origin():
    b = virtual_bounds(_monitors())
    assert b.left == -1920
    assert b.right == 1920
    assert b.width == 3840


def test_target_monitor_restricts_mapping():
    mapper = ScreenMapper(_monitors(), target=1)
    x, y = mapper.map(0.5, 0.5)
    assert -1920 <= x <= -1
    assert mapper.bounds_for(1).left == -1920


def test_monitor_at_finds_containing_display():
    mapper = ScreenMapper(_monitors())
    assert mapper.monitor_at(-100, 100).name == "Left"
    assert mapper.monitor_at(500, 100).name == "Primary"


def test_monitor_at_picks_nearest_when_between_displays():
    mapper = ScreenMapper(_monitors())
    assert mapper.monitor_at(-2500, 400) is not None


def test_portrait_display_is_respected():
    mapper = ScreenMapper([Monitor(0, "Portrait", 0, 0, 1080, 1920, True)], target=0)
    x, y = mapper.map(0.88, 0.88)
    assert x <= 1079 and y > 1800


def test_mixed_dpi_monitors_keep_physical_coordinates():
    mapper = ScreenMapper(
        [
            Monitor(0, "Primary", 0, 0, 2560, 1440, True, 1.25),
            Monitor(1, "Secondary", 2560, -200, 1920, 1080, False, 1.0),
        ]
    )
    b = virtual_bounds(mapper.monitors)
    assert b.bottom == 1440 and b.top == -200


def test_invalid_region_rejected():
    mapper = ScreenMapper([Monitor(0, "P", 0, 0, 800, 600, True)])
    with pytest.raises(ValueError):
        mapper.set_region(0.5, 0.5, 0.51, 0.51)


def test_screen_space_mapping_bypasses_region():
    mapper = ScreenMapper([Monitor(0, "P", 0, 0, 1000, 1000, True)], target=0)
    assert mapper.map_screen(0.0, 0.0) == pytest.approx((0.0, 0.0), abs=1.0)
    assert mapper.map_screen(1.0, 1.0) == pytest.approx((999.0, 999.0), abs=1.0)


def test_clamp_to_bounds_uses_target_monitor():
    mapper = ScreenMapper(_monitors())
    x, y = mapper.clamp_to_bounds(-5000, 5000, monitor_index=1)
    assert x == -1920
    assert y == 1079
