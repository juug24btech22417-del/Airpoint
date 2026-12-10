"""Qt-facing backend: one QObject that QML binds to.

Everything the UI shows comes from the engine's real snapshots. There are no
simulated values: when tracking is stopped the UI shows zeros, not invented
numbers.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QImage
from PySide6.QtQml import QQmlImageProviderBase
from PySide6.QtQuick import QQuickImageProvider

from airpoint.accessibility.virtual_keyboard import VirtualKeyboard, WordSuggestor
from airpoint.calibration.verification import VerificationSession
from airpoint.calibration.wizard import CalibrationWizard, StepKind
from airpoint.accessibility import audio
from airpoint.config import AppSettings, apply_performance_preset
from airpoint.core.event_bus import Topics
from airpoint.system import startup as startup_mod
from airpoint.core.types import EngineState
from airpoint.diagnostics.report import build_report, render_markdown
from airpoint.gestures.defs import ACTION_LIBRARY, GESTURES, Category, ActionSpec, detect_conflicts
from airpoint.tracking.model_assets import status as model_status

log = logging.getLogger(__name__)

NAV_ITEMS = [
    {"id": "overview", "label": "Overview", "icon": "◎"},
    {"id": "test", "label": "Test & Verify", "icon": "✓"},
    {"id": "hand", "label": "Hand Control", "icon": "✋"},
    {"id": "head", "label": "Head Control", "icon": "◉"},
    {"id": "hybrid", "label": "Hybrid Control", "icon": "⇄"},
    {"id": "gestures", "label": "Gesture Studio", "icon": "✦"},
    {"id": "calibration", "label": "Calibration", "icon": "⌖"},
    {"id": "profiles", "label": "App Profiles", "icon": "▤"},
    {"id": "accessibility", "label": "Accessibility", "icon": "♿"},
    {"id": "performance", "label": "Performance", "icon": "⚡"},
    {"id": "settings", "label": "Settings", "icon": "⚙"},
]

CALIBRATION_PAGE = 6  # index of "calibration" in NAV_ITEMS

PAGE_FILES = [
    "pages/OverviewPage.qml",
    "pages/TestVerifyPage.qml",
    "pages/HandControlPage.qml",
    "pages/HeadControlPage.qml",
    "pages/HybridPage.qml",
    "pages/GestureStudioPage.qml",
    "pages/CalibrationPage.qml",
    "pages/ProfilesPage.qml",
    "pages/AccessibilityPage.qml",
    "pages/PerformancePage.qml",
    "pages/SettingsPage.qml",
]


class PreviewProvider(QQuickImageProvider):
    """Serves the newest camera frame to QML as `image://airpoint/preview`."""

    def __init__(self) -> None:
        super().__init__(QQmlImageProviderBase.ImageType.Image)
        self._image: QImage | None = None

    def set_bgr(self, frame) -> None:
        if frame is None:
            return
        try:
            import numpy as np

            h, w = frame.shape[:2]
            rgb = frame[:, :, ::-1]  # BGR -> RGB, no copy of the source buffer
            rgb = np.ascontiguousarray(rgb)
            image = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888)
            self._image = image.copy()  # detach: numpy buffer is reused by the camera
        except Exception:  # pragma: no cover - preview must never break the app
            log.debug("preview conversion failed", exc_info=True)

    def requestImage(self, id, size, requested_size):  # noqa: N802, ANN001
        if self._image is None:
            img = QImage(640, 480, QImage.Format.Format_RGB888)
            img.fill(0x11131A)
            return img
        if size is not None:
            size.setWidth(self._image.width())
            size.setHeight(self._image.height())
        return self._image


class Backend(QObject):
    snapshotChanged = Signal()
    settingsChanged = Signal()
    pageChanged = Signal()
    verificationChanged = Signal()
    calibrationChanged = Signal()
    gesturesChanged = Signal()
    profilesChanged = Signal()
    toastChanged = Signal()
    previewChanged = Signal()
    overlayChanged = Signal()
    keypadChanged = Signal()

    def __init__(self, engine, settings: AppSettings, db, parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.settings = settings
        self.db = db
        self.preview = PreviewProvider()
        self.verification = VerificationSession(primary_side=settings.gestures.primary_hand)
        self.wizard = CalibrationWizard(
            primary_side=settings.gestures.primary_hand,
            require_face=settings.tracking.enable_face,
        )
        self.keyboard = VirtualKeyboard()
        self.keyboard.attach_suggestor(WordSuggestor())
        self._page = 0
        self._snapshot: dict = engine.snapshot()
        self._toast = ""
        self._hud_visible = bool(settings.ui.hud_enabled)
        self._keyboard_visible = False
        self._test_mode = False
        self._calibrating = False
        self._revision = 0
        self._report: dict = {}
        self._calibration_applied = False

        self._timer = QTimer(self)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(66)
        self._preview_timer.timeout.connect(self._tick_preview)
        self._preview_timer.start()

        self._camera_restart_timer = QTimer(self)
        self._camera_restart_timer.setSingleShot(True)
        self._camera_restart_timer.setInterval(700)
        self._camera_restart_timer.timeout.connect(self._restart_camera)

        self.engine.bus.subscribe(Topics.ERROR, self._on_error)

    # ==================================================================
    # properties
    # ==================================================================
    def _get_snapshot(self) -> dict:
        return self._snapshot

    snapshot = Property("QVariantMap", _get_snapshot, notify=snapshotChanged)

    def _get_settings(self) -> dict:
        return self.settings.to_dict()

    settingsMap = Property("QVariantMap", _get_settings, notify=settingsChanged)

    def _get_page(self) -> int:
        return self._page

    def _set_page(self, value: int) -> None:
        if 0 <= value < len(NAV_ITEMS) and value != self._page:
            if self._page == CALIBRATION_PAGE and value != CALIBRATION_PAGE:
                self._end_calibration()
            self._page = value
            self.pageChanged.emit()

    pageIndex = Property(int, _get_page, _set_page, notify=pageChanged)

    def _get_nav(self) -> list:
        return NAV_ITEMS

    navItems = Property("QVariantList", _get_nav, constant=True)

    def _get_pages(self) -> list:
        return PAGE_FILES

    pageFiles = Property("QVariantList", _get_pages, constant=True)

    def _get_verification(self) -> dict:
        return self.verification.report()

    verificationReport = Property("QVariantMap", _get_verification, notify=verificationChanged)

    def _get_calibration(self) -> dict:
        data = self.wizard.as_dict()
        snap = self._snapshot
        # Live evidence for the wizard screen: without these the page could show a
        # step counter that never moves and give no clue whether hands are seen.
        data["calibrating"] = bool(self._calibrating)
        data["state"] = str(snap.get("state", ""))
        data["left_hand"] = bool(snap.get("left_hand"))
        data["right_hand"] = bool(snap.get("right_hand"))
        data["camera_blank"] = bool(snap.get("camera_blank"))
        data["swap_handedness"] = bool(self.settings.tracking.swap_handedness)
        return data

    calibrationState = Property("QVariantMap", _get_calibration, notify=calibrationChanged)

    def _get_gestures(self) -> list:
        rows = []
        for gid, spec in GESTURES.items():
            bound = self.engine._bindings.get(gid, spec.default_action)
            rows.append({
                "id": gid,
                "label": spec.label,
                "category": spec.category.value,
                "description": spec.description,
                "enabled": gid in getattr(self.engine, "_enabled_gestures", set()),
                "action": bound.describe(),
                "actionKey": self._action_key(bound),
                "hand": spec.hand,
                "cooldown": spec.cooldown_ms,
                "activation": spec.activation_ms,
                "confidence": spec.confidence_min,
                "detected": bool(self._snapshot.get("detected", {}).get(gid)),
            })
        return rows

    gestures = Property("QVariantList", _get_gestures, notify=gesturesChanged)

    def _get_actionLibrary(self) -> list:
        return [{"key": k, "label": v.describe()} for k, v in ACTION_LIBRARY.items()]

    actionLibrary = Property("QVariantList", _get_actionLibrary, constant=True)

    def _get_profiles(self) -> list:
        return [
            {
                "name": p.name,
                "label": p.label,
                "apps": ", ".join(p.apps) or "all other applications",
                "enabled": p.enabled,
                "active": p.name == self.engine._profile_name,
                "bindings": len(p.bindings),
            }
            for p in self.engine.profiles.all()
        ]

    profiles = Property("QVariantList", _get_profiles, notify=profilesChanged)

    def _get_monitors(self) -> list:
        return [
            {"index": m.index, "name": m.name, "width": m.width, "height": m.height,
             "x": m.x, "y": m.y, "primary": m.primary, "scale": m.scale}
            for m in self.engine.mapper.monitors
        ]

    monitors = Property("QVariantList", _get_monitors, notify=settingsChanged)

    def _get_models(self) -> list:
        return [{"name": s.name, "present": s.present, "size": s.size} for s in model_status()]

    models = Property("QVariantList", _get_models, notify=snapshotChanged)

    def _get_toast(self) -> str:
        return self._toast

    toast = Property(str, _get_toast, notify=toastChanged)

    def _get_report(self) -> dict:
        return self._report

    diagnosticsReport = Property("QVariantMap", _get_report, notify=snapshotChanged)

    def _get_hud(self) -> bool:
        return self._hud_visible

    def _set_hud(self, value: bool) -> None:
        self._hud_visible = bool(value)
        self.overlayChanged.emit()

    hudVisible = Property(bool, _get_hud, _set_hud, notify=overlayChanged)

    def _get_keyboard_visible(self) -> bool:
        return self._keyboard_visible

    def _set_keyboard_visible(self, value: bool) -> None:
        self._keyboard_visible = bool(value)
        self.overlayChanged.emit()

    keyboardVisible = Property(bool, _get_keyboard_visible, _set_keyboard_visible, notify=overlayChanged)

    def _get_revision(self) -> int:
        return self._revision

    previewRevision = Property(int, _get_revision, notify=previewChanged)

    def _get_keyboard(self) -> dict:
        return self.keyboard.as_dict()

    keyboardState = Property("QVariantMap", _get_keyboard, notify=keypadChanged)

    # ==================================================================
    # timers
    # ==================================================================
    def _tick(self) -> None:
        snap = self.engine.snapshot()
        snap["test_mode"] = self._test_mode
        self._snapshot = snap
        self.snapshotChanged.emit()
        if self._test_mode:
            self.verificationChanged.emit()
        if self._calibrating:
            # The wizard is fed from the frame thread; the UI must be told about
            # that progress or it looks frozen.
            self.calibrationChanged.emit()
        if self._page == 5:  # gesture studio live detection column
            self.gesturesChanged.emit()

    def _tick_preview(self) -> None:
        if not self._keyboard_visible and self._page not in (0, 1, 2, 3, 6):
            return
        frame = getattr(self.engine, "preview_frame", None)
        if frame is None:
            return
        self.preview.set_bgr(frame)
        self._revision += 1
        self.previewChanged.emit()

    def _on_error(self, message: str) -> None:
        self.showToast(str(message))

    # ==================================================================
    # engine control
    # ==================================================================
    @Slot()
    def startTracking(self) -> None:
        if self.engine.start(enable_input=False):
            self.showToast("Tracking started - input injection is still OFF.")
        else:
            self.showToast(self.engine.snapshot().get("error") or "Could not start tracking.")

    @Slot()
    def stopTracking(self) -> None:
        self._test_mode = False
        self._calibrating = False
        self.calibrationChanged.emit()
        self.engine.stop()

    @Slot()
    def pauseTracking(self) -> None:
        self.engine.pause("user-pause")

    @Slot()
    def resumeTracking(self) -> None:
        if not self.engine.resume():
            self.showToast("Nothing to resume.")

    @Slot()
    def enableInput(self) -> None:
        if self._test_mode:
            if self._calibrating:
                self._end_calibration()
            else:
                self.showToast("Leave Test & Verify before enabling input.")
                return
        if self.engine.enable_input():
            self.showToast("Airpoint is now controlling the pointer.")
        else:
            self.showToast("Start tracking first.")

    @Slot()
    def disableInput(self) -> None:
        self.engine.disable_input()

    @Slot()
    def emergencyStop(self) -> None:
        self.engine.emergency_stop()
        self.showToast("Emergency stop: all input released.")

    @Slot(str)
    def setMode(self, mode: str) -> None:
        if self.engine.set_interaction_mode(mode):
            self.settings.interaction_mode = mode
            self.saveSettings()

    @Slot(str)
    def setProfile(self, name: str) -> None:
        if self.engine.set_profile(name):
            self.profilesChanged.emit()
            self.settingsChanged.emit()

    @Slot(str, str, "QVariant")
    def setSetting(self, section: str, key: str, value) -> None:
        target = getattr(self.settings, section, None)
        if target is None or not hasattr(target, key):
            log.warning("unknown setting %s.%s", section, key)
            return
        current = getattr(target, key)
        try:
            if isinstance(current, bool):
                value = bool(value)
            elif isinstance(current, int) and not isinstance(current, bool):
                value = int(value)
            elif isinstance(current, float):
                value = float(value)
        except (TypeError, ValueError):
            self.showToast(f"Invalid value for {section}.{key}")
            return
        # The UI uses -1 for "all displays"; the mapper expects None.
        if section == "cursor" and key == "monitor_target" and int(value) < 0:
            value = None
        setattr(target, key, value)
        if section == "performance" and key == "mode":
            apply_performance_preset(self.settings, value)
        if section == "ui" and key == "audio_feedback":
            audio.set_enabled(bool(value))
        self.engine.apply_settings(self.settings)
        if section == "tracking" and key == "swap_handedness":
            # The calibration screen shows and edits this switch live.
            self.calibrationChanged.emit()
        camera_keys = {"index", "width", "height", "fps", "mirror", "backend"}
        # Enabling a model changes which landmarkers must be loaded, so the
        # tracking backend has to be rebuilt - a plain settings push is not enough.
        model_keys = {"enable_face", "enable_hands"}
        if section == "tracking" and key in model_keys and self.engine.lifecycle.state.value == "active":
            self._camera_restart_timer.start()
        if section == "camera" and key in camera_keys and self.engine.lifecycle.state.value == "active":
            # Slider drags fire many updates; let the value settle before reopening
            # the device so we do not thrash the camera driver.
            self._camera_restart_timer.start()
        self.settingsChanged.emit()

    def _restart_camera(self) -> None:
        was_enabled = self.engine.snapshot().get("input_enabled")
        self.engine.stop()
        if self.engine.start(enable_input=False):
            self.showToast(
                "Tracking restarted" + (" - press Enable input again." if was_enabled else ".")
            )
        else:
            self.showToast(self.engine.snapshot().get("error") or "Camera could not start.")

    @Slot()
    def saveSettings(self) -> None:
        try:
            self.engine.apply_settings(self.settings)
            self.settingsChanged.emit()
        except Exception as exc:  # noqa: BLE001
            log.exception("save settings failed")
            self.showToast(f"Could not save settings: {exc}")

    # ==================================================================
    # Test & Verify
    # ==================================================================
    @Slot()
    def startTest(self) -> None:
        self.engine.disable_input()
        if not self.engine.start(enable_input=False):
            self.showToast(self.engine.snapshot().get("error") or "Tracking could not start.")
            return
        self.verification.reset()
        self._test_mode = True

        def hook(frame, out):
            self.verification.update(frame, out, frame.processed_at_ms)

        self.engine.set_frame_hook(hook)
        self.showToast("Safe rehearsal started - no system input will be sent.")
        self.verificationChanged.emit()

    @Slot()
    def stopTest(self) -> None:
        self._test_mode = False
        self.engine.set_frame_hook(None)
        if self._calibrating:
            self._calibrating = False
            self.calibrationChanged.emit()
        self.verificationChanged.emit()

    @Slot()
    def resetVerification(self) -> None:
        self.verification.reset()
        self.verificationChanged.emit()

    @Slot()
    def applyTestCalibration(self) -> None:
        """Apply the ranges the rehearsal actually measured."""
        report = self.verification.report()
        if report["frames"] < 10:
            self.showToast("Run the test for a few seconds first.")
            return
        applied = []
        yaw = float(report.get("head_yaw_span") or 0.0)
        pitch = float(report.get("head_pitch_span") or 0.0)
        if yaw >= 6.0:
            self.settings.head.yaw_range = round(max(8.0, min(45.0, yaw / 2.0)), 1)
            applied.append("yaw range")
        if pitch >= 4.0:
            self.settings.head.pitch_range = round(max(6.0, min(35.0, pitch / 2.0)), 1)
            applied.append("pitch range")
        if not applied:
            self.showToast("Not enough head movement measured yet.")
            return
        self.engine.apply_settings(self.settings)
        self.settingsChanged.emit()
        self.showToast("Applied " + ", ".join(applied) + " from the rehearsal.")

    # ==================================================================
    # Calibration
    # ==================================================================
    @Slot()
    def startCalibration(self) -> None:
        self.engine.disable_input()
        if not self.engine.start(enable_input=False):
            self.showToast(self.engine.snapshot().get("error") or "Camera could not start.")
            return
        self.wizard = CalibrationWizard(
            primary_side=self.settings.gestures.primary_hand,
            require_face=self.settings.tracking.enable_face,
        )
        self._test_mode = True
        self._calibrating = True

        def hook(frame, out):
            self.wizard.feed(frame, out, frame.processed_at_ms)

        self.engine.set_frame_hook(hook)
        self.calibrationChanged.emit()
        self.showToast("Calibration started - show your hands to the camera.")

    @Slot()
    def stopCalibration(self) -> None:
        self._end_calibration()

    def _end_calibration(self) -> None:
        if not self._calibrating:
            return
        self._calibrating = False
        self._test_mode = False
        self.engine.set_frame_hook(None)
        self.calibrationChanged.emit()

    @Slot()
    def calibrationNext(self) -> None:
        if not self.wizard.next():
            self.showToast("Complete this step first.")
        self.calibrationChanged.emit()

    @Slot(int)
    def calibrationBack(self, index: int = -1) -> None:
        if index >= 0:
            self.wizard.go_to(index)
        else:
            self.wizard.back()
        self.calibrationChanged.emit()

    @Slot()
    def calibrationSkip(self) -> None:
        self.wizard.skip()
        self.calibrationChanged.emit()

    @Slot()
    def calibrationApply(self) -> None:
        values = self.wizard.summary_values()
        if not values:
            self.showToast("No calibration values collected yet.")
            return
        self.engine.apply_calibration(values)
        self._end_calibration()
        self.settingsChanged.emit()
        self.showToast("Calibration applied and saved.")

    @Slot(str)
    def recalibrate(self, step_id: str) -> None:
        for i, s in enumerate(self.wizard.state):
            if s.step.id.value == step_id:
                s.completed = False
                self.wizard.go_to(i)
                self.calibrationChanged.emit()
                self.showToast(f"Recalibrating: {s.step.title}")
                return
        self.showToast("Unknown calibration step.")

    # ==================================================================
    # Gesture Studio
    # ==================================================================
    @Slot(str, bool)
    def gestureSetEnabled(self, gesture_id: str, enabled: bool) -> None:
        if gesture_id not in GESTURES:
            return
        self.settings.gestures.enabled[gesture_id] = bool(enabled)
        enabled_set = getattr(self.engine, "_enabled_gestures", set())
        if enabled:
            enabled_set.add(gesture_id)
        else:
            enabled_set.discard(gesture_id)
        self.engine.apply_settings(self.settings)
        self.gesturesChanged.emit()

    @Slot(str, str)
    def gestureSetAction(self, gesture_id: str, action_key: str) -> None:
        spec = ACTION_LIBRARY.get(action_key)
        if spec is None or gesture_id not in GESTURES:
            return
        self.engine._bindings[gesture_id] = spec
        self.engine.recognizer.set_bindings(self.engine._bindings)
        self.gesturesChanged.emit()

    @Slot()
    def gestureResetDefaults(self) -> None:
        self.engine.profiles.reset_defaults()
        self.settings.gestures.enabled = {gid: spec.enabled for gid, spec in GESTURES.items()}
        self.engine.apply_settings(self.settings)
        self.gesturesChanged.emit()
        self.showToast("Gestures reset to defaults.")

    @Slot(str)
    def gestureExport(self, path: str) -> None:
        target = Path(path.replace("file:///", "").replace("file://", ""))
        payload = {
            "version": 1,
            "enabled": self.settings.gestures.enabled,
            "bindings": {
                gid: {"kind": a.kind, "button": a.button, "keys": list(a.keys),
                      "command": a.command, "repeat": a.repeat,
                      "requires_confirm": a.requires_confirm}
                for gid, a in self.engine._bindings.items()
            },
        }
        try:
            target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            self.showToast(f"Exported to {target.name}")
        except OSError as exc:
            self.showToast(f"Export failed: {exc}")

    @Slot(str)
    def gestureImport(self, path: str) -> None:
        target = Path(path.replace("file:///", "").replace("file://", ""))
        try:
            payload = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self.showToast(f"Import failed: {exc}")
            return
        for gid, raw in (payload.get("bindings") or {}).items():
            if gid in GESTURES:
                self.engine._bindings[gid] = ActionSpec(
                    kind=raw.get("kind", "none"),
                    button=raw.get("button", "left"),
                    keys=tuple(raw.get("keys", ())),
                    command=raw.get("command", ""),
                    repeat=int(raw.get("repeat", 1)),
                    requires_confirm=bool(raw.get("requires_confirm", False)),
                )
        for gid, on in (payload.get("enabled") or {}).items():
            if gid in GESTURES:
                self.settings.gestures.enabled[gid] = bool(on)
        self.engine.apply_settings(self.settings)
        self.gesturesChanged.emit()
        self.showToast("Gesture profile imported.")

    @Slot(str, str)
    def gestureTest(self, gesture_id: str, action_key: str) -> None:
        """Dry-run the action so users can try bindings without side effects."""
        spec = ACTION_LIBRARY.get(action_key)
        if spec is None:
            return
        dry = self.engine.executor.guard.dry_run
        self.engine.executor.guard.dry_run = True
        try:
            ok = self.engine.executor.execute(spec, gesture=gesture_id, detail={})
        finally:
            self.engine.executor.guard.dry_run = dry
        self.showToast(("Tested " if ok else "Action not testable: ") + spec.describe())

    # ==================================================================
    # Profiles
    # ==================================================================
    @Slot(str)
    def profileSetEnabled(self, name: str) -> None:
        profile = self.engine.profiles.get(name)
        if profile is None:
            return
        from airpoint.profiles.manager import Profile

        self.engine.profiles.upsert(
            Profile(name, profile.label, profile.apps, profile.bindings, profile.disabled, True)
        )
        self.profilesChanged.emit()

    @Slot(str)
    def profileCreate(self, name: str) -> None:
        name = (name or "").strip().lower().replace(" ", "_")
        if not name or name in {p.name for p in self.engine.profiles.all()}:
            self.showToast("Pick a new profile name.")
            return
        from airpoint.profiles.manager import Profile

        self.engine.profiles.upsert(Profile(name, name.title(), apps=[], bindings={}))
        self.profilesChanged.emit()

    @Slot(str)
    def profileDelete(self, name: str) -> None:
        try:
            self.engine.profiles.remove(name)
            self.profilesChanged.emit()
        except ValueError as exc:
            self.showToast(str(exc))

    @Slot()
    def profileResetDefaults(self) -> None:
        self.engine.profiles.reset_defaults()
        self.profilesChanged.emit()

    # ==================================================================
    # Accessibility
    # ==================================================================
    @Slot(str)
    def keypadPress(self, key: str) -> None:
        self.keyboard.press(key)
        self.keypadChanged.emit()

    @Slot(str)
    def keypadSuggestion(self, word: str) -> None:
        self.keyboard.apply_suggestion(word)
        self.keypadChanged.emit()

    @Slot()
    def keypadClear(self) -> None:
        self.keyboard.clear()
        self.keypadChanged.emit()

    @Slot()
    def keypadSend(self) -> None:
        """Type the buffer into the focused app through the guarded backend."""
        text = self.keyboard.text
        if not text:
            return
        if not self.engine.guard.enabled:
            self.showToast("Enable input first to type into other apps.")
            return
        from airpoint.system.text_input import type_text

        typed, skipped = type_text(self.engine.guard, text)
        self.keyboard.clear()
        self.keypadChanged.emit()
        if skipped:
            self.showToast(f"Typed {typed} characters, {skipped} unsupported.")
        else:
            self.showToast(f"Typed {typed} characters into the active window.")

    # ==================================================================
    # diagnostics / data
    # ==================================================================
    @Slot(bool)
    def setStartup(self, enabled: bool) -> None:
        ok = startup_mod.set_enabled(bool(enabled))
        self.settings.ui.launch_at_startup = bool(enabled) and ok
        self.saveSettings()
        if not ok:
            self.showToast(
                "Airpoint could not update the startup entry "
                "(this needs a normal user session on Windows)."
            )

    @Slot()
    def refreshDiagnostics(self) -> None:
        self._report = build_report(self.engine)
        self.snapshotChanged.emit()

    @Slot()
    def exportDiagnostics(self) -> None:
        self._report = build_report(self.engine)
        text = render_markdown(self._report)
        target = Path.home() / "Desktop" / f"airpoint-diagnostics-{int(time.time())}.md"
        try:
            target.write_text(text, encoding="utf-8")
            self.showToast(f"Saved {target.name} to Desktop.")
        except OSError:
            self._report["markdown"] = text
            self.showToast("Saved in-app (Desktop not writable).")
        self.snapshotChanged.emit()

    @Slot()
    def deleteAllData(self) -> None:
        try:
            self.engine.stop()
        except Exception:  # noqa: BLE001
            pass
        self.db.wipe()
        self.settings = AppSettings()
        self.engine.apply_settings(self.settings)
        self.settingsChanged.emit()
        self.showToast("All local Airpoint data deleted.")

    @Slot()
    def toggleHud(self) -> None:
        self._hud_visible = not self._hud_visible
        self.settings.ui.hud_enabled = self._hud_visible
        self.overlayChanged.emit()

    @Slot()
    def toggleKeyboard(self) -> None:
        self._keyboard_visible = not self._keyboard_visible
        self.overlayChanged.emit()

    @Slot(str)
    def showToast(self, message: str) -> None:
        self._toast = message
        self.toastChanged.emit()

    # ==================================================================
    # helpers
    # ==================================================================
    @staticmethod
    def _action_key(spec: ActionSpec) -> str:
        for key, candidate in ACTION_LIBRARY.items():
            if (candidate.kind == spec.kind and candidate.button == spec.button
                    and tuple(candidate.keys) == tuple(spec.keys)
                    and candidate.command == spec.command):
                return key
        return "none"
