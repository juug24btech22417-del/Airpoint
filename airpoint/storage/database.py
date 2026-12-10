"""SQLite persistence for settings, calibration and gesture/application profiles.

Single connection guarded by a re-entrant lock, WAL journal, and no cursor state
kept open between calls: safe to use from the UI thread and the engine thread.
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from airpoint.config import AppSettings

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS calibration (
    profile TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (profile, key)
);
CREATE TABLE IF NOT EXISTS gesture_profiles (
    name TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS app_profiles (
    name TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def default_data_dir() -> Path:
    base = os.environ.get("AIRPOINT_DATA_DIR")
    if base:
        return Path(base)
    if os.name == "nt":
        root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return Path(root) / "Airpoint"
    return Path.home() / ".airpoint"


class Database:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path else default_data_dir() / "airpoint.db"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.executescript(SCHEMA)
            self._conn.commit()

    @contextmanager
    def _cursor(self):
        with self._lock:
            cur = self._conn.cursor()
            try:
                yield cur
                self._conn.commit()
            finally:
                cur.close()

    # -- settings --------------------------------------------------------
    def save_settings(self, settings: AppSettings, key: str = "app") -> None:
        payload = json.dumps(settings.to_dict(), separators=(",", ":"))
        with self._cursor() as cur:
            cur.execute(
                "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (key, payload, time.time()),
            )

    def load_settings(self, key: str = "app") -> AppSettings:
        with self._cursor() as cur:
            row = cur.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if not row:
            return AppSettings()
        try:
            return AppSettings.from_dict(json.loads(row["value"]))
        except (json.JSONDecodeError, TypeError, ValueError):
            log.exception("stored settings are corrupt; falling back to defaults")
            return AppSettings()

    # -- calibration -----------------------------------------------------
    def save_calibration(self, profile: str, values: dict) -> None:
        now = time.time()
        with self._cursor() as cur:
            for k, v in values.items():
                cur.execute(
                    "INSERT INTO calibration(profile,key,value,updated_at) VALUES(?,?,?,?) "
                    "ON CONFLICT(profile,key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                    (profile, k, json.dumps(v), now),
                )

    def load_calibration(self, profile: str = "default") -> dict:
        with self._cursor() as cur:
            rows = cur.execute("SELECT key,value FROM calibration WHERE profile=?", (profile,)).fetchall()
        out = {}
        for row in rows:
            try:
                out[row["key"]] = json.loads(row["value"])
            except json.JSONDecodeError:
                continue
        return out

    def list_calibration_profiles(self) -> list[str]:
        with self._cursor() as cur:
            rows = cur.execute("SELECT DISTINCT profile FROM calibration ORDER BY profile").fetchall()
        return [r["profile"] for r in rows]

    def delete_calibration(self, profile: str) -> None:
        with self._cursor() as cur:
            cur.execute("DELETE FROM calibration WHERE profile=?", (profile,))

    # -- gesture / app profiles -------------------------------------------
    def save_profile(self, table: str, name: str, data: dict) -> None:
        if table not in ("gesture_profiles", "app_profiles"):
            raise ValueError(f"invalid profile table {table!r}")
        with self._cursor() as cur:
            cur.execute(
                f"INSERT INTO {table}(name,data,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                (name, json.dumps(data, separators=(",", ":")), time.time()),
            )

    def load_profile(self, table: str, name: str) -> dict | None:
        if table not in ("gesture_profiles", "app_profiles"):
            raise ValueError(f"invalid profile table {table!r}")
        with self._cursor() as cur:
            row = cur.execute(f"SELECT data FROM {table} WHERE name=?", (name,)).fetchone()
        if not row:
            return None
        try:
            return json.loads(row["data"])
        except json.JSONDecodeError:
            return None

    def list_profiles(self, table: str) -> list[str]:
        if table not in ("gesture_profiles", "app_profiles"):
            raise ValueError(f"invalid profile table {table!r}")
        with self._cursor() as cur:
            rows = cur.execute(f"SELECT name FROM {table} ORDER BY name").fetchall()
        return [r["name"] for r in rows]

    def delete_profile(self, table: str, name: str) -> None:
        if table not in ("gesture_profiles", "app_profiles"):
            raise ValueError(f"invalid profile table {table!r}")
        with self._cursor() as cur:
            cur.execute(f"DELETE FROM {table} WHERE name=?", (name,))

    # -- maintenance ------------------------------------------------------
    def wipe(self) -> None:
        """Delete every stored row (used by the privacy 'delete all data' action)."""
        with self._cursor() as cur:
            for table in ("settings", "calibration", "gesture_profiles", "app_profiles", "meta"):
                cur.execute(f"DELETE FROM {table}")

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:  # pragma: no cover
                pass

    def export_all(self) -> dict:
        with self._cursor() as cur:
            return {
                "settings": {r["key"]: json.loads(r["value"]) for r in cur.execute("SELECT * FROM settings")},
                "calibration": [
                    {"profile": r["profile"], "key": r["key"], "value": json.loads(r["value"])}
                    for r in cur.execute("SELECT * FROM calibration")
                ],
                "gesture_profiles": {r["name"]: json.loads(r["data"]) for r in cur.execute("SELECT * FROM gesture_profiles")},
                "app_profiles": {r["name"]: json.loads(r["data"]) for r in cur.execute("SELECT * FROM app_profiles")},
            }

    def import_all(self, data: dict) -> None:
        settings = data.get("settings", {})
        if "app" in settings:
            self.save_settings(AppSettings.from_dict(settings["app"]))
        for item in data.get("calibration", []):
            self.save_calibration(item["profile"], {item["key"]: item["value"]})
        for name, payload in data.get("gesture_profiles", {}).items():
            self.save_profile("gesture_profiles", name, payload)
        for name, payload in data.get("app_profiles", {}).items():
            self.save_profile("app_profiles", name, payload)
