"""Fetch the two MediaPipe model files Airpoint needs (one-time, ~8 MB).

Run:  python scripts/download_models.py
Models land in %LOCALAPPDATA%\\Airpoint\\models (or AIRPOINT_MODELS_DIR).
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from airpoint.tracking.model_assets import MODEL_URLS, ensure_model, models_dir  # noqa: E402


def main() -> int:
    print(f"models directory: {models_dir()}")
    failures = 0
    for name in MODEL_URLS:
        try:
            path = ensure_model(name, allow_download=True)
            print(f"  ok   {name} -> {path}")
        except Exception as exc:  # noqa: BLE001
            failures += 1
            print(f"  FAIL {name}: {exc}")
    if failures:
        print("\nPlace the missing .task files in the models directory manually and retry.")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
