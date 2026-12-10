from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Keep the UI test able to load QML without a display.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from airpoint.config import AppSettings  # noqa: E402


@pytest.fixture
def settings() -> AppSettings:
    return AppSettings()


@pytest.fixture
def tmp_db(tmp_path):
    from airpoint.storage.database import Database

    db = Database(tmp_path / "test.db")
    yield db
    db.close()
