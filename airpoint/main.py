"""Command-line entry point.

`airpoint` starts the GUI. The extra flags exist for verification on machines
without a desktop session and for headless smoke tests, which is how the
pipeline can be validated against a real webcam from a terminal.
"""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import sys
import time
from pathlib import Path

log = logging.getLogger("airpoint")


def _configure_logging(data_dir: Path, verbose: bool = False) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    level = logging.DEBUG if verbose else logging.INFO
    root = logging.getLogger()
    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")

    file_handler = logging.handlers.RotatingFileHandler(
        data_dir / "airpoint.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(fmt)
    root.addHandler(console)


def _single_instance() -> bool:
    """Windows named mutex so two copies cannot fight over the camera."""
    if sys.platform != "win32":
        return True
    import ctypes

    handle = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\AirpointSingleInstance")
    if not handle:
        return True
    already = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    return not already


def cmd_download_models() -> int:
    from airpoint.tracking.model_assets import MODEL_URLS, ensure_model

    failed = 0
    for name in MODEL_URLS:
        try:
            path = ensure_model(name, allow_download=True)
            print(f"ok   {name} -> {path}")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"FAIL {name}: {exc}")
    return 1 if failed else 0


def cmd_diagnose() -> int:
    from airpoint.diagnostics.report import build_report, render_markdown
    from airpoint.system.monitors import enumerate_monitors
    from airpoint.tracking.model_assets import status

    class _Stub:
        resources = type("R", (), {"sample": staticmethod(lambda: {})})()
        settings = None
        inference = None

        def snapshot(self):
            return {"monitors": [m.name for m in enumerate_monitors()]}

    report = build_report(_Stub())
    report["models"] = [
        {"name": s.name, "present": s.present, "size": s.size, "path": s.path} for s in status()
    ]
    print(render_markdown(report))
    return 0


def cmd_check(seconds: float, enable_input: bool, camera: int) -> int:
    """Headless pipeline check against the real camera (no window)."""
    from airpoint.config import AppSettings
    from airpoint.core.event_bus import EventBus, Topics
    from airpoint.engine import AirpointEngine

    settings = AppSettings()
    settings.camera.index = camera
    engine = AirpointEngine(settings=settings, bus=EventBus())
    seen = {"frames": 0, "hands": 0, "face": 0}

    bus = engine.bus
    bus.subscribe(Topics.TELEMETRY, lambda s: seen.update(
        frames=seen["frames"] + 1,
        hands=seen["hands"] + (1 if (s.get("left_hand") or s.get("right_hand")) else 0),
        face=seen["face"] + (1 if s.get("head") else 0),
    ))

    if not engine.start(enable_input=enable_input):
        print(json.dumps({"ok": False, "error": engine.snapshot().get("error")}))
        return 1

    deadline = time.time() + seconds
    try:
        while time.time() < deadline:
            time.sleep(0.2)
    finally:
        snap = engine.snapshot()
        engine.stop()

    snap["telemetry_samples"] = seen
    print(json.dumps(snap, indent=2, default=str))
    ok = seen["frames"] > 0 and snap.get("fps", 0) > 0
    return 0 if ok else 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="airpoint", description="Airpoint - touchless computing. Your body is the interface."
    )
    parser.add_argument("--camera", type=int, default=None, help="camera device index")
    parser.add_argument("--minimized", action="store_true", help="start minimised to the tray")
    parser.add_argument("--dry-run", action="store_true", help="never inject real OS input")
    parser.add_argument("--no-gui", action="store_true", help="headless (use with --check)")
    parser.add_argument("--check", type=float, default=0.0, metavar="SECONDS",
                        help="run the pipeline headlessly for N seconds and print a report")
    parser.add_argument("--enable-input", action="store_true",
                        help="with --check, enable real pointer input during the run")
    parser.add_argument("--download-models", action="store_true", help="fetch model files and exit")
    parser.add_argument("--diagnose", action="store_true", help="print a diagnostic report and exit")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    from airpoint.storage.database import default_data_dir

    _configure_logging(default_data_dir(), args.verbose)
    log.info("Airpoint starting (python %s)", sys.version.split()[0])

    if args.download_models:
        return cmd_download_models()
    if args.diagnose:
        return cmd_diagnose()
    if args.check:
        return cmd_check(args.check, args.enable_input, args.camera if args.camera is not None else 0)

    if args.no_gui:
        parser.error("--no-gui requires --check, --diagnose or --download-models")

    if not _single_instance():
        log.warning("Airpoint is already running")
        return 0

    from airpoint.ui.app import qml_available, run_gui

    if not qml_available():
        log.error("QML assets are missing; reinstall Airpoint")
        return 2

    if args.camera is not None:
        from airpoint.config import AppSettings
        from airpoint.storage.database import Database

        db = Database()
        settings = db.load_settings()
        settings.camera.index = args.camera
        db.save_settings(settings)
        db.close()

    if args.dry_run:
        log.warning("dry-run requested: the GUI will not inject input")

    return run_gui([sys.argv[0]], minimized=args.minimized, dry_run=args.dry_run)


def cli() -> None:
    raise SystemExit(main())


if __name__ == "__main__":
    cli()
