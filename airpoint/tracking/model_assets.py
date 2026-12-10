"""Model asset discovery and one-time download.

Airpoint ships no model binaries in git (they are ~8 MB each). They are fetched
once from Google's public MediaPipe model storage, verified, then used fully
offline. Nothing is uploaded; the download is the only network access the app
ever performs and it is skipped entirely when the files already exist.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

MODEL_URLS = {
    "hand_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
        "hand_landmarker/float16/1/hand_landmarker.task"
    ),
    "face_landmarker.task": (
        "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
        "face_landmarker/float16/1/face_landmarker.task"
    ),
}

MIN_BYTES = 1_000_000  # anything smaller is an error page, not a model


class ModelsMissing(RuntimeError):
    """Raised when a required .task file is absent and cannot be fetched."""


def models_dir() -> Path:
    override = os.environ.get("AIRPOINT_MODELS_DIR")
    if override:
        return Path(override)
    # 1) alongside the project (dev checkouts), 2) user data dir (installed app)
    here = Path(__file__).resolve().parents[2] / "models"
    if here.is_dir() and any(here.glob("*.task")):
        return here
    from airpoint.storage.database import default_data_dir

    return default_data_dir() / "models"


def model_path(name: str) -> Path:
    return models_dir() / name


def model_ready(name: str) -> bool:
    p = model_path(name)
    try:
        return p.is_file() and p.stat().st_size >= MIN_BYTES
    except OSError:
        return False


def ensure_model(name: str, allow_download: bool = True, timeout: float = 30.0) -> Path:
    """Return a path to a verified model file, downloading if permitted."""
    if name not in MODEL_URLS:
        raise ValueError(f"unknown model {name!r}")
    path = model_path(name)
    if model_ready(name):
        return path
    if not allow_download:
        raise ModelsMissing(
            f"{name} is missing from {models_dir()}. Run 'python scripts/download_models.py' "
            "or reinstall, then try again."
        )
    url = MODEL_URLS[name]
    path.parent.mkdir(parents=True, exist_ok=True)
    log.info("downloading %s -> %s", url, path)
    tmp_fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".part")
    os.close(tmp_fd)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Airpoint/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp_name, "wb") as fh:
            shutil.copyfileobj(resp, fh)
        size = os.path.getsize(tmp_name)
        if size < MIN_BYTES:
            raise ModelsMissing(f"downloaded {name} looks invalid ({size} bytes)")
        os.replace(tmp_name, path)
        return path
    except Exception as exc:
        Path(tmp_name).unlink(missing_ok=True)
        raise ModelsMissing(
            f"Could not download {name}: {exc}. Check your connection or place the file "
            f"manually in {models_dir()}."
        ) from exc


@dataclass(frozen=True)
class AssetStatus:
    name: str
    path: str
    present: bool
    size: int


def status() -> list[AssetStatus]:
    out = []
    for name in MODEL_URLS:
        p = model_path(name)
        present = model_ready(name)
        size = 0
        try:
            if p.is_file():
                size = p.stat().st_size
        except OSError:
            present = False
        out.append(AssetStatus(name, str(p), present, size))
    return out
