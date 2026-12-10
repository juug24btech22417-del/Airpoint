"""Diagnostic report: real measurements only, printable and copyable."""

from __future__ import annotations

import platform
import sys
import time

from airpoint.tracking.model_assets import status as model_status


def build_report(engine, extra: dict | None = None) -> dict:
    snap = engine.snapshot() if engine is not None else {}
    stats = getattr(getattr(engine, "inference", None), "stats", None)
    report = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "app": {"name": "Airpoint", "version": _version()},
        "system": {
            "platform": platform.platform(),
            "python": sys.version.split()[0],
            "machine": platform.machine(),
            "processor": platform.processor(),
        },
        "tracking": {
            "fps": getattr(stats, "fps", 0.0) if stats else 0.0,
            "inference_ms": getattr(stats, "inference_ms", 0.0) if stats else 0.0,
            "latency_ms": getattr(stats, "latency_ms", 0.0) if stats else 0.0,
            "dropped_frames": getattr(stats, "dropped_frames", 0) if stats else 0,
            "processed_frames": getattr(stats, "processed_frames", 0) if stats else 0,
            "inference_resolution": getattr(getattr(engine, "settings", None), "tracking", None)
            and engine.settings.tracking.inference_width,
        },
        "resources": engine.resources.sample() if engine is not None else {},
        "models": [
            {"name": s.name, "present": s.present, "size": s.size, "path": s.path}
            for s in model_status()
        ],
        "runtime": {
            k: snap.get(k)
            for k in ("state", "mode", "input_enabled", "hotkey_ok", "camera_ok", "error", "owner")
        },
        "monitors": snap.get("monitors", []),
    }
    if extra:
        report.update(extra)
    return report


def _version() -> str:
    try:
        from airpoint import __version__

        return __version__
    except Exception:  # pragma: no cover
        return "unknown"


def render_markdown(report: dict) -> str:
    lines = [
        f"# Airpoint diagnostic report - {report.get('generated_at', '')}",
        "",
        "## System",
    ]
    for k, v in report.get("system", {}).items():
        lines.append(f"- **{k}**: {v}")
    lines += ["", "## Tracking"]
    for k, v in report.get("tracking", {}).items():
        lines.append(f"- **{k}**: {v}")
    lines += ["", "## Resources"]
    for k, v in report.get("resources", {}).items():
        lines.append(f"- **{k}**: {v}")
    lines += ["", "## Models"]
    for m in report.get("models", []):
        state = "present" if m["present"] else "MISSING"
        lines.append(f"- {m['name']}: {state} ({m['size']} bytes)")
    lines += ["", "## Runtime"]
    for k, v in report.get("runtime", {}).items():
        lines.append(f"- **{k}**: {v}")
    lines += ["", "## Displays"]
    for name in report.get("monitors", []):
        lines.append(f"- {name}")
    lines.append("")
    lines.append("_All values measured at runtime. Camera-dependent numbers require an active session._")
    return "\n".join(lines)
