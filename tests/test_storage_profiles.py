"""Settings/calibration persistence and application profile behaviour."""

from __future__ import annotations

import json
import sqlite3

from airpoint.config import AppSettings
from airpoint.gestures.defs import GESTURES, ActionSpec, detect_conflicts
from airpoint.profiles.manager import DEFAULT_PROFILES, Profile, ProfileManager
from airpoint.storage.database import Database


def test_defaults_roundtrip():
    db = Database(":memory:")
    s = AppSettings()
    s.cursor.sensitivity = 1.7
    s.head.dwell_ms = 1234
    s.gestures.primary_hand = "Left"
    db.save_settings(s)
    loaded = db.load_settings()
    assert loaded.cursor.sensitivity == 1.7
    assert loaded.head.dwell_ms == 1234
    assert loaded.gestures.primary_hand == "Left"
    db.close()


def test_settings_nested_dict_survives_roundtrip():
    db = Database(":memory:")
    s = AppSettings()
    s.gestures.enabled = {"primary_pinch": True, "wink_left": False}
    db.save_settings(s)
    assert db.load_settings().gestures.enabled["wink_left"] is False
    db.close()


def test_corrupt_settings_fall_back_to_defaults(tmp_path):
    db = Database(tmp_path / "corrupt.db")
    db.close()
    with sqlite3.connect(tmp_path / "corrupt.db") as raw:
        raw.execute("INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES('app','{broken',0)")
    db = Database(tmp_path / "corrupt.db")
    loaded = db.load_settings()
    assert isinstance(loaded, AppSettings)
    assert loaded.cursor.sensitivity == 1.0
    db.close()


def test_calibration_roundtrip_and_profiles():
    db = Database(":memory:")
    db.save_calibration("alice", {"region": [0.1, 0.2, 0.9, 0.8], "pinch_close": 0.2})
    db.save_calibration("bob", {"region": [0.2, 0.2, 0.8, 0.8]})
    assert db.load_calibration("alice")["pinch_close"] == 0.2
    assert set(db.list_calibration_profiles()) == {"alice", "bob"}
    db.delete_calibration("bob")
    assert db.list_calibration_profiles() == ["alice"]
    db.close()


def test_profiles_persist_and_export_import(tmp_path):
    src = Database(tmp_path / "src.db")
    src.save_profile("app_profiles", "chrome", {"label": "Chrome", "apps": ["chrome.exe"]})
    data = src.export_all()
    dst = Database(tmp_path / "dst.db")
    dst.import_all(data)
    assert dst.load_profile("app_profiles", "chrome")["label"] == "Chrome"
    src.close()
    dst.close()


def test_wipe_clears_everything():
    db = Database(":memory:")
    db.save_settings(AppSettings())
    db.save_calibration("default", {"region": [0, 0, 1, 1]})
    db.wipe()
    assert db.load_calibration("default") == {}
    assert db.load_settings().cursor.sensitivity == 1.0
    db.close()


def test_database_rejects_unknown_profile_table():
    db = Database(":memory:")
    try:
        db.save_profile("nope", "x", {})
        raise AssertionError("should have raised")
    except ValueError:
        pass
    db.close()


def test_profile_manager_resolves_known_apps():
    pm = ProfileManager()
    assert pm.resolve("chrome.exe").name == "chrome"
    assert pm.resolve("Code.exe").name == "vscode"
    assert pm.resolve("notepad.exe").name == "default"


def test_profile_apply_removes_disabled_gestures():
    pm = ProfileManager()
    bindings, enabled = pm.apply(pm.get("powerpoint"))
    assert "dual_rotate" not in enabled
    assert "primary_pinch" in enabled
    assert bindings["secondary_swipe_right"].keys == ("pagedown",)


def test_profile_manager_persists_custom_profile(tmp_db):
    pm = ProfileManager(store=tmp_db)
    pm.upsert(Profile("mine", "Mine", apps=["foo.exe"], bindings={
        "secondary_pinch": ActionSpec(kind="key", keys=("ctrl", "v")),
    }))
    again = ProfileManager(store=tmp_db)
    loaded = again.get("mine")
    assert loaded is not None
    assert loaded.bindings["secondary_pinch"].keys == ("ctrl", "v")
    assert again.resolve("foo.exe").name == "mine"


def test_default_profile_cannot_be_deleted():
    pm = ProfileManager()
    try:
        pm.remove("default")
        raise AssertionError("should have raised")
    except ValueError:
        pass


def test_every_default_profile_targets_real_gestures():
    for name, data in DEFAULT_PROFILES.items():
        for gid in data.get("bindings", {}):
            assert gid in GESTURES, f"{name} binds unknown gesture {gid}"
        for gid in data.get("disabled", []):
            assert gid in GESTURES, f"{name} disables unknown gesture {gid}"


def test_conflict_detection():
    bindings = {
        "secondary_pinch": ActionSpec(kind="key", keys=("ctrl", "c")),
        "secondary_swipe_left": ActionSpec(kind="key", keys=("ctrl", "c")),
        "secondary_swipe_right": ActionSpec(kind="key", keys=("ctrl", "v")),
    }
    conflicts = detect_conflicts(bindings)
    assert len(conflicts) == 1
    assert {conflicts[0][0], conflicts[0][1]} == {"secondary_pinch", "secondary_swipe_left"}


def test_no_conflicts_for_none_actions():
    bindings = {gid: ActionSpec(kind="none") for gid in ("primary_point", "primary_fist")}
    assert detect_conflicts(bindings) == []
