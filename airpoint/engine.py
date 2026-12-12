"""Airpoint engine: the single object that owns tracking, gestures and input.

Threading model
---------------
camera thread -> LatestFrameSlot -> inference thread -> ``_on_frame`` -> input.

Only the inference thread touches the recognizer and cursor, so no locks are
needed on the hot path. The UI thread reads immutable snapshots and publishes
commands through the public methods, which are guarded by a command lock.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from airpoint.accessibility.dwell import DwellClicker
from airpoint.config import AppSettings, apply_performance_preset
from airpoint.core.camera import CameraConfig, CameraWorker, LatestFrameSlot
from airpoint.core.event_bus import EventBus, Topics
from airpoint.core.lifecycle import Lifecycle
from airpoint.core.pipeline import InferenceWorker, PipelineConfig
from airpoint.core.types import CursorOwner, EngineState, GestureEvent, TrackingFrame
from airpoint.cursor.controller import CursorController
from airpoint.cursor.input_fusion import FusionConfig, InputFusion
from airpoint.cursor.screen_mapping import ScreenMapper, virtual_bounds
from airpoint.diagnostics.metrics import ResourceSampler
from airpoint.gestures.actions import ActionExecutor
from airpoint.gestures.defs import ACTION_LIBRARY, GESTURES, ActionSpec
from airpoint.gestures.recognizer import GestureOutput, GestureRecognizer
from airpoint.profiles.manager import ProfileManager
from airpoint.safety.input_guard import InputGuard
from airpoint.safety.watchdog import Watchdog
from airpoint.system.foreground_app import ForegroundDetector, resolve_profile
from airpoint.system.hotkeys import EmergencyStop
from airpoint.system.monitors import MonitorWatcher, enumerate_monitors
from airpoint.system.window_manager import WindowManager
from airpoint.system.windows_input import VK, create_backend, double_click_count
from airpoint.tracking.backend import MediaPipeBackend, MediaPipeBackendConfig
from airpoint.tracking.face_tracker import FaceTrackerConfig
from airpoint.tracking.hand_tracker import HandTrackerConfig
from airpoint.tracking.head_pose import DriftCompensator, HeadControl, HeadPose, HeadPoseEstimator

log = logging.getLogger(__name__)

CTRL_VK = VK["ctrl"]


@dataclass
class EngineDeps:
    """Injectable collaborators (tests replace these)."""

    input_backend: object | None = None
    backend_factory: Callable[[AppSettings], object] | None = None
    camera_factory: Callable | None = None
    monitor_provider: Callable[[], list] = enumerate_monitors
    window_manager: object | None = None
    hotkeys: bool = True


class AirpointEngine:
    def __init__(
        self,
        settings: AppSettings | None = None,
        bus: EventBus | None = None,
        db=None,
        deps: EngineDeps | None = None,
        dry_run: bool = False,
    ) -> None:
        self.settings = settings or AppSettings()
        self.bus = bus or EventBus()
        self.db = db
        self.deps = deps or EngineDeps()
        self.dry_run = dry_run
        self._cmd_lock = threading.RLock()

        backend_override = self.deps.input_backend
        self.guard = InputGuard(
            backend=backend_override or create_backend(force_null=dry_run),
            dry_run=dry_run,
        )
        target = self.settings.cursor.monitor_target
        self.mapper = ScreenMapper(
            self.deps.monitor_provider(),
            target=target if (target is not None and int(target) >= 0) else None,
        )
        self.cursor = CursorController(self.settings.cursor, self.mapper, self.guard)
        self.profiles = ProfileManager(store=db)
        bindings, enabled = self.profiles.apply(self.profiles.get("default"))
        self._apply_saved_gesture_prefs(bindings, enabled)
        self.settings.gestures.enabled = {gid: (gid in self._enabled_gestures) for gid in GESTURES}
        self.recognizer = GestureRecognizer(self.settings.gestures, bindings)
        self.executor = ActionExecutor(
            self.guard,
            window_manager=self.deps.window_manager or WindowManager(),
            on_command=self._on_command,
            confirm_enabled=self.settings.safety.confirm_destructive_actions,
            confirm_window_ms=self.settings.safety.confirm_window_ms,
        )
        self.fusion = InputFusion(FusionConfig(mode=self.settings.interaction_mode))
        self.head_estimator = HeadPoseEstimator(self.settings.head.smoothing)
        self.head_control = self._build_head_control()
        self.drift = DriftCompensator()
        self.dwell = DwellClicker(
            dwell_ms=self.settings.head.dwell_ms,
            radius_px=self.settings.head.dwell_radius_px,
        )
        self.watchdog = Watchdog(
            on_stall=self._on_stall,
            on_resume=self._on_resume,
            timeout_ms=self.settings.safety.watchdog_timeout_ms,
        )
        self.lifecycle = Lifecycle(on_change=self._on_state_change)
        self.resources = ResourceSampler()
        self.foreground = ForegroundDetector()
        self.monitor_watcher = MonitorWatcher(self._on_monitors_changed, provider=self.deps.monitor_provider)
        self.emergency = EmergencyStop(self.emergency_stop, self.settings.safety.emergency_hotkey)
        self._hotkeys_installed = False

        self.backend = None
        self.slot: LatestFrameSlot | None = None
        self.camera: CameraWorker | None = None
        self.inference: InferenceWorker | None = None

        self._last_telemetry = 0.0
        self._last_gesture: str = ""
        self._last_gesture_at = 0.0
        self._last_frame_at = 0.0
        self._last_seen_at = 0.0
        self._input_enabled = False
        self._input_arm_at = 0.0
        self._loss_reported = False
        self._owner = CursorOwner.NONE
        self._grabbing = False
        self._grab_anchor: tuple[float, float] | None = None
        self._dwell_progress = 0.0
        self._frame_counter = 0
        self._error_message = ""
        self._last_target = None
        self._last_output: GestureOutput | None = None
        self.preview_frame = None
        self._last_preview_ms = 0.0
        self._blank_frames = 0
        self.camera_blank = False
        self._profile_name = "default"
        self._on_frame_hook: Callable[[TrackingFrame, GestureOutput], None] | None = None

    # ==================================================================
    # construction helpers
    # ==================================================================
    def _build_head_control(self) -> HeadControl:
        h = self.settings.head
        return HeadControl(
            mode=h.mode,
            yaw_range=h.yaw_range,
            pitch_range=h.pitch_range,
            dead_zone=h.dead_zone,
            sensitivity=h.sensitivity,
            max_speed=h.max_speed,
            invert_x=h.invert_x,
            invert_y=h.invert_y,
        )

    def _apply_saved_gesture_prefs(self, bindings: dict, enabled: set) -> None:
        g = self.settings.gestures
        for gid, on in (g.enabled or {}).items():
            if gid not in GESTURES:
                continue
            if on:
                enabled.add(gid)
            else:
                enabled.discard(gid)
        self._enabled_gestures = enabled
        self._bindings = bindings

    def _default_backend(self) -> MediaPipeBackend:
        t = self.settings.tracking
        return MediaPipeBackend(
            MediaPipeBackendConfig(
                enable_hands=t.enable_hands,
                enable_face=t.enable_face,
                hands=HandTrackerConfig(
                    max_hands=t.max_hands,
                    min_detection_confidence=t.min_hand_detection_confidence,
                    min_presence_confidence=t.min_hand_presence_confidence,
                    min_tracking_confidence=t.min_hand_tracking_confidence,
                    swap_handedness=t.swap_handedness,
                ),
                face=FaceTrackerConfig(min_face_confidence=t.min_face_confidence),
            )
        )

    # ==================================================================
    # lifecycle commands
    # ==================================================================
    def start(self, enable_input: bool = False) -> bool:
        with self._cmd_lock:
            if self.lifecycle.state is EngineState.PAUSED:
                resumed = self.resume()
                if resumed and enable_input:
                    self.enable_input()
                return resumed
            if self.lifecycle.state is EngineState.ACTIVE and self.inference and self.inference.is_alive():
                if enable_input:
                    self.enable_input()
                return True
            # Any half-dead workers must go before new ones start, otherwise two
            # inference threads would fight over one slot.
            self._stop_workers()
            if not self._load_backend():
                return False
            self._start_workers()
            if not self.lifecycle.set(EngineState.ACTIVE, "user-start"):
                self.lifecycle.set(EngineState.ACTIVE, "user-start", force=True)
            if not self.watchdog.is_alive():
                self.watchdog.start()
            self.watchdog.set_active(False)
            self._install_hotkeys()
            if enable_input:
                self.enable_input()
            return True

    def _load_backend(self) -> bool:
        if self.backend is not None and getattr(self.backend, "available", False):
            return True
        factory = self.deps.backend_factory
        backend = factory(self.settings) if factory else self._default_backend()
        if not backend.load():
            self._error_message = getattr(backend, "error", "") or "Tracking backend unavailable"
            self.lifecycle.set(EngineState.FAULT, "backend-unavailable", force=True)
            self.bus.publish(Topics.ERROR, self._error_message)
            self.backend = backend
            return False
        self.backend = backend
        self._error_message = ""
        return True

    def _stop_workers(self) -> None:
        for worker in (self.inference, self.camera):
            if worker is not None:
                try:
                    worker.stop()
                except Exception:  # pragma: no cover
                    pass
        for worker in (self.inference, self.camera):
            if worker is not None and worker.is_alive():
                worker.join(timeout=1.5)
        self.inference = None
        self.camera = None
        self.slot = None

    def _start_workers(self) -> None:
        self._blank_frames = 0
        self.camera_blank = False
        cam = self.settings.camera
        self.slot = LatestFrameSlot()
        self.camera = CameraWorker(
            self.slot,
            CameraConfig(
                index=cam.index, width=cam.width, height=cam.height,
                fps=cam.fps, mirror=cam.mirror, backend=cam.backend,
            ),
            source_factory=self.deps.camera_factory,
            on_error=self._on_camera_error,
            on_open=self._on_camera_open,
        )
        self.camera.start()
        perf = self.settings.performance
        self.inference = InferenceWorker(
            self.slot,
            self.backend,
            on_frame=self._on_frame,
            config=PipelineConfig(
                inference_width=self.settings.tracking.inference_width,
                max_fps=perf.max_fps,
                # The preview only holds a reference to a frame we already decoded,
                # so it costs no extra memory and keeps Test & Verify live.
                publish_preview=True,
                preview_max_width=perf.preview_max_width,
            ),
            on_error=self._on_pipeline_error,
        )
        self.inference.start()

    def _install_hotkeys(self) -> None:
        if self._hotkeys_installed or not self.deps.hotkeys:
            return
        self._hotkeys_installed = True
        ok = self.emergency.install()
        if not ok:
            msg = (
                f"Emergency stop hotkey {self.settings.safety.emergency_hotkey!r} could not be "
                f"registered ({self.emergency.failure_reason or 'unavailable'}). "
                "Use the tray menu or the in-app Pause control instead."
            )
            log.warning(msg)
            self.bus.publish(Topics.ERROR, msg)
        self._hotkey_ok = ok

    def stop(self) -> None:
        with self._cmd_lock:
            self.guard.emergency_stop()
            self._input_enabled = False
            self._stop_workers()
            self.watchdog.set_active(False)
            if self.watchdog.is_alive():
                self.watchdog.stop()
            self.backend = None
            self.lifecycle.set(EngineState.STOPPED, "user-stop", force=True)

    def pause(self, reason: str = "user-pause") -> None:
        with self._cmd_lock:
            self._release_gestures("pause")
            self.guard.disable()
            self._input_enabled = False
            self.lifecycle.allow_injection(False)
            self.watchdog.set_active(False)
            self.lifecycle.set(EngineState.PAUSED, reason, force=True)
            if self.settings.camera.stop_capture_when_paused and self.camera is not None:
                try:
                    self.camera.stop()
                except Exception:  # pragma: no cover
                    pass

    def resume(self) -> bool:
        """Resume tracking. Input always stays disabled until the user enables it."""
        with self._cmd_lock:
            if self.lifecycle.state is not EngineState.PAUSED:
                return False
            if not (self.camera is not None and self.camera.is_alive()):
                self._stop_workers()
                self._start_workers()
            self.emergency.clear()
            self.dwell.reset()
            self.fusion.reset()
            self.cursor.reset()
            self.recognizer.release_all(time.monotonic() * 1000.0)
            ok = self.lifecycle.set(EngineState.ACTIVE, "user-resume", force=True)
            if ok:
                self.lifecycle.allow_injection(False)
                self._input_enabled = False
            return ok

    def enable_input(self) -> bool:
        with self._cmd_lock:
            if self.lifecycle.state is not EngineState.ACTIVE:
                return False
            if not self.lifecycle.allow_injection(True):
                return False
            now = time.monotonic() * 1000.0
            # Start from a clean gesture state. Anything that was half-detected
            # while input was off (a relaxed pinch, a hand passing the frame)
            # must not complete itself into a click the instant input goes live.
            self.recognizer.release_all(now)
            self.cursor.reset()
            self.fusion.reset()
            self.dwell.reset()
            self.guard.enable()
            self.guard.begin_physical_watch()
            self.watchdog.set_active(True)
            self._input_enabled = True
            self._loss_reported = False
            # Short settle window: the pointer moves, but no gesture acts yet.
            # Without this the first frame after enabling can fire a click.
            self._input_arm_at = now + 600.0
            self.bus.publish(Topics.STATE, self.lifecycle.state)
            return True

    def disable_input(self) -> None:
        with self._cmd_lock:
            self._release_gestures("disable-input")
            self.guard.disable()
            self._input_enabled = False
            self.lifecycle.allow_injection(False)
            self.watchdog.set_active(False)
            self.bus.publish(Topics.STATE, self.lifecycle.state)

    def emergency_stop(self) -> None:
        """Panic path: instant, releases everything, requires explicit resume."""
        log.warning("EMERGENCY STOP")
        with self._cmd_lock:
            self.guard.emergency_stop()
            self._input_enabled = False
            self.lifecycle.allow_injection(False)
            self.watchdog.set_active(False)
            try:
                self.recognizer.release_all(time.monotonic() * 1000.0)
            except Exception:  # noqa: BLE001
                pass
            self._release_gestures("emergency")
            self.lifecycle.set(EngineState.PAUSED, "emergency-stop", force=True)
            self.bus.publish(Topics.STATE, self.lifecycle.state)

    # ==================================================================
    # frame path
    # ==================================================================
    def _on_frame(self, tf: TrackingFrame) -> None:
        if self.lifecycle.state is EngineState.STOPPED:
            return
        self.watchdog.heartbeat()
        self._check_camera_quality(tf)
        self._frame_counter += 1
        now = tf.processed_at_ms
        sample_ms = tf.captured_at_ms or now
        dt_s = max(0.0, (sample_ms - self._last_frame_at) / 1000.0) if self._last_frame_at else 0.0
        self._last_frame_at = sample_ms

        result = tf.result
        result.aspect = self._aspect()
        out = self.recognizer.process(result, now)

        head_valid = False
        head_norm: tuple[float, float] | None = None
        head_vel = (0.0, 0.0)
        pose = self.head_estimator.estimate(result.face, dt_s)
        if pose is not None:
            dx, dy = self.head_estimator.relative(pose)
            # Always expose the measured pose: calibration and the rehearsal
            # need it even while head *control* is switched off. Only the
            # pointer-moving part below is gated on the setting.
            out.head_offset = (dx, dy)
            if self.settings.head.enabled:
                head_valid = True
                if (self.settings.head.drift_compensation
                        and abs(dx) <= self.head_control.yaw_range * self.head_control.dead_zone
                        and abs(dy) <= self.head_control.pitch_range * self.head_control.dead_zone):
                    drifted = self.drift.update(dx, dy, self.head_estimator.neutral, dt_s)
                    self.head_estimator.neutral = drifted
                if self.settings.head.mode == "absolute":
                    head_norm = self.head_control.absolute_target(dx, dy)
                else:
                    head_vel = self.head_control.relative_velocity(dx, dy)


        if result.hands or result.face is not None:
            self._last_seen_at = now
        self._check_tracking_loss(result, now)

        physical = self.settings.safety.physical_mouse_override and not self.dry_run and self.guard.physical_active()
        owner = self.fusion.select(
            now,
            hand_present=out.primary_seen and not out.cursor_locked,
            head_present=head_valid,
            physical=physical,
        )
        if owner is not self._owner:
            self.cursor.reset_motion()
            self.dwell.reset()
            self._dwell_progress = 0.0
            self._owner = owner
        target = None
        if owner is CursorOwner.HAND and not out.cursor_locked:
            if out.cursor_pos is not None and out.cursor_move:
                target = self.cursor.update(
                    out.cursor_pos, sample_ms, move=True, precision=out.precision,
                    owner=CursorOwner.HAND, monitor_index=self.settings.cursor.monitor_target,
                    # Never add lead to a pinned pointer, and freeze it outright:
                    # a press must not move the pointer even onto its own pin, or
                    # the click lands a few pixels off what the user aimed at.
                    predict=not out.cursor_hold,
                    hold=out.cursor_hold,
                )
        elif owner is CursorOwner.HEAD:
            if self.settings.head.mode == "absolute" and head_norm is not None:
                target = self.cursor.update(
                    head_norm, sample_ms, move=True, precision=out.precision,
                    owner=CursorOwner.HEAD, monitor_index=self.settings.cursor.monitor_target,
                    screen_space=True,
                )
            elif head_valid and self.settings.head.mode == "relative":
                target = self.cursor.update_velocity(
                    head_vel[0], head_vel[1], dt_s, out.precision,
                    owner=CursorOwner.HEAD, monitor_index=self.settings.cursor.monitor_target,
                )
            if target is not None and self.settings.head.dwell_enabled:
                if dt_s > 0.2:
                    self.dwell.reset()
                fired = self.dwell.update(now, target.x, target.y)
                self._dwell_progress = self.dwell.progress_at(now)
                if fired:
                    event = GestureEvent("head_dwell", "fire", "", out.confidence, action="left_click")
                    out.events.append(event)
                    self.bus.publish(Topics.GESTURE, event)
            else:
                self.dwell.reset()
                self._dwell_progress = 0.0
        elif owner is CursorOwner.PHYSICAL:
            if self._grabbing:
                self.guard.mouse_up("left")
                self._grabbing = False

        self._dispatch(out, now)
        self._last_target = target
        self._last_output = out

        if tf.frame is not None:
            interval = 1000.0 / max(1, self.settings.performance.preview_fps)
            if now - self._last_preview_ms >= interval:
                self.preview_frame = tf.frame
                self._last_preview_ms = now

        if self._on_frame_hook is not None:
            try:
                self._on_frame_hook(tf, out)
            except Exception:  # noqa: BLE001
                log.exception("frame hook failed")

        self._publish(tf, out, target, owner, now)

    def _check_camera_quality(self, tf: TrackingFrame) -> None:
        """Warn once if the camera keeps delivering black frames.

        A covered lens or a privacy shutter looks exactly like broken tracking, and
        without this the UI would silently show nothing forever.
        """
        frame = tf.frame
        if frame is None:
            return
        try:
            bright = float(frame.mean())
        except Exception:  # noqa: BLE001 - never break the frame path
            return
        if bright > 4.0:
            self._blank_frames = 0
            self.camera_blank = False
            return
        self._blank_frames += 1
        if self._blank_frames == 40 and not self.camera_blank:
            self.camera_blank = True
            log.warning("camera is delivering blank frames")
            self.bus.publish(
                Topics.ERROR,
                "Camera is sending blank frames - check the lens cover or pick another camera in Settings.",
            )

    def _check_tracking_loss(self, result, now: float) -> None:
        if result.hands or result.face is not None:
            self._loss_reported = False
            return
        if not self._input_enabled or self._loss_reported:
            return
        if (now - self._last_seen_at) > self.settings.tracking.tracking_loss_ms:
            self._loss_reported = True
            self._release_gestures("tracking-loss")
            self.bus.publish(Topics.ERROR, "Tracking lost: pointer input released.")

    def _release_gestures(self, reason: str) -> None:
        """Release held buttons/keys from any active gesture (never leaves a stuck press)."""
        try:
            events = self.recognizer.release_all(time.monotonic() * 1000.0)
        except Exception:  # noqa: BLE001
            events = []
        self.guard.release_all()
        self._grabbing = False
        self._grab_anchor = None
        if events:
            log.info("released gestures (%s): %s", reason, [e.gesture for e in events])

    # ------------------------------------------------------------------
    def _dispatch(self, out: GestureOutput, now: float) -> None:
        if not self._input_enabled or now < self._input_arm_at:
            # Practice consumes the recognized events through the frame hook.
            # Window commands also need this gate since they bypass InputGuard.
            return
        for event in out.events:
            self._handle_event(event, now)
        if out.scroll != (0, 0):
            self.guard.wheel(out.scroll[0], out.scroll[1])
        if out.volume_steps:
            self.executor.execute(
                ActionSpec(kind="command", command="volume_step"),
                gesture="secondary_wrist_rotation",
                detail={"steps": out.volume_steps},
                t_ms=now,
            )
            self._note_gesture("secondary_wrist_rotation", now)
        if out.zoom_ticks:
            self._zoom(out.zoom_ticks)
        if self._grabbing and out.secondary_pos is not None:
            self._move_window(out.secondary_pos)

    def _handle_event(self, event: GestureEvent, now: float) -> None:
        action = event.action or ""
        spec = event.detail.get("action_spec")
        if spec is None:
            spec = self._bindings.get(event.gesture)

        if action == "drag_start":
            self.guard.mouse_down("left")
            self._grabbing = True
            self._note_gesture(event.gesture, now)
            return
        if action == "drag_end":
            self.guard.mouse_up("left")
            self._grabbing = False
            self._note_gesture("primary_drag", now)
            return
        if action in ("left_click", "right_click", "double_click"):
            button = {"left_click": "left", "right_click": "right", "double_click": "left"}[action]
            # The first click of the pair was already injected when it happened.
            # Windows pairs two clicks inside its own DoubleClickTime; a pair that
            # was slower than that was arriving as two singles and a double click
            # never happened, so then the pair is injected as a real double.
            count = double_click_count(float(event.detail.get("gap_ms", 0.0)))
            if self.executor.click(button, count):
                from airpoint.accessibility import audio

                audio.cue("click")
            self._note_gesture(event.gesture, now)
            return
        if action == "toggle_precision":
            enabled = event.detail.get("enabled")
            self.recognizer.precision = bool(enabled)
            self.bus.publish(Topics.HUD, {"precision": self.recognizer.precision})
            self._note_gesture("precision", now)
            return
        if event.gesture == "dual_zoom" and event.phase == "fire":
            self._note_gesture("dual_zoom", now)
            return
        if event.gesture == "dual_grab_window":
            self._grabbing = event.phase == "start"
            self._grab_anchor = None
            self._note_gesture("dual_grab_window", now)
            return
        if spec is not None and event.phase in ("fire", "start"):
            self.executor.execute(spec, gesture=event.gesture, detail=event.detail, t_ms=now)
            self._note_gesture(event.gesture, now)

    def _zoom(self, ticks: int) -> None:
        """Ctrl + wheel: the zoom shortcut browsers/Office/image viewers share."""
        self.guard.key_down(CTRL_VK)
        try:
            self.guard.wheel(ticks)
        finally:
            self.guard.key_up(CTRL_VK)
        self._note_gesture("dual_zoom", time.monotonic() * 1000.0)

    def _move_window(self, pos: tuple[float, float]) -> None:
        if self._grab_anchor is None:
            self._grab_anchor = pos
            return
        dx = pos[0] - self._grab_anchor[0]
        dy = pos[1] - self._grab_anchor[1]
        b = virtual_bounds(self.mapper.monitors)
        px, py = dx * b.width, dy * b.height
        if abs(px) >= 2 or abs(py) >= 2:
            self.executor.execute(
                ActionSpec(kind="window", command="move_active"),
                gesture="dual_grab_window",
                detail={"dx": int(px), "dy": int(py)},
            )
            self._grab_anchor = pos

    def _note_gesture(self, name: str, now: float) -> None:
        self._last_gesture = name
        self._last_gesture_at = now

    # ------------------------------------------------------------------
    def _publish(self, tf: TrackingFrame, out: GestureOutput, target, owner: CursorOwner, now: float) -> None:
        if (now - self._last_telemetry) < 120.0:
            return
        self._last_telemetry = now
        res = self.resources.sample()
        stats = self.inference.stats if self.inference else None
        snapshot = {
            "state": self.lifecycle.state.value,
            "input_enabled": self._input_enabled,
            "mode": self.settings.interaction_mode,
            "fps": round(stats.fps, 1) if stats else 0.0,
            "inference_ms": round(stats.inference_ms, 1) if stats else 0.0,
            "latency_ms": round(stats.latency_ms, 1) if stats else 0.0,
            "latency_p95_ms": round(self.inference.latency_p95(), 1) if self.inference else 0.0,
            "dropped_frames": stats.dropped_frames if stats else 0,
            "frames": stats.processed_frames if stats else 0,
            "cpu_percent": res["cpu_percent"],
            "memory_mb": res["memory_mb"],
            "left_hand": any(h.handedness.value == "Left" for h in tf.result.hands),
            "right_hand": any(h.handedness.value == "Right" for h in tf.result.hands),
            "head": tf.result.face is not None,
            "confidence": round(out.confidence, 2),
            "gesture": self._last_gesture if (now - self._last_gesture_at) < 1200 else "",
            "active_gestures": out.active,
            "detected": out.detected,
            "owner": owner.value,
            "precision": self.recognizer.precision,
            "dwell_progress": round(self._dwell_progress, 2),
            "profile": self._profile_name,
            "cursor": {"x": round(target.x), "y": round(target.y)} if target else None,
            "pinch_progress": round(out.pinch_progress, 2),
            "head_offset": out.head_offset,
            "camera_ok": bool(self.camera and self.camera.ready),
            "camera_blank": self.camera_blank,
            "hotkey_ok": getattr(self, "_hotkey_ok", False),
            "error": self._error_message,
        }
        self.bus.publish(Topics.TELEMETRY, snapshot)
        self.bus.publish(Topics.HUD, snapshot)
        if target is not None:
            self.bus.publish(Topics.CURSOR, target)

    def _aspect(self) -> float:
        cam = self.settings.camera
        return (cam.width / cam.height) if cam.height else 16 / 9

    # ==================================================================
    # settings / calibration / profiles
    # ==================================================================
    def apply_settings(self, settings: AppSettings) -> None:
        with self._cmd_lock:
            self.settings = settings
            self.cursor.configure(settings.cursor)
            self.mapper.set_monitors(self.deps.monitor_provider())
            target = settings.cursor.monitor_target
            self.mapper.target = target if (target is not None and int(target) >= 0) else None
            self.fusion.configure(settings)
            self.head_control = self._build_head_control()
            self.head_estimator.smoothing = settings.head.smoothing
            self.dwell.dwell_ms = settings.head.dwell_ms
            self.dwell.radius_px = settings.head.dwell_radius_px
            self.watchdog.timeout_ms = settings.safety.watchdog_timeout_ms
            self.executor.confirm_enabled = settings.safety.confirm_destructive_actions
            bindings, enabled = self.profiles.apply(self.profiles.get(self._profile_name) or self.profiles.get("default"))
            self._apply_saved_gesture_prefs(bindings, enabled)
            self.recognizer.set_bindings(self._bindings)
            self.settings.gestures.enabled = {gid: (gid in self._enabled_gestures) for gid in GESTURES}
            self.recognizer.configure(settings.gestures)
            from airpoint.accessibility import audio

            audio.set_enabled(settings.ui.audio_feedback)
            if self.inference is not None:
                self.inference.config.inference_width = settings.tracking.inference_width
                self.inference.config.max_fps = settings.performance.max_fps
            # Left/right labels depend on the camera, so the swap can be toggled
            # while tracking runs. Drop the identity tracks so the new labels are
            # not glued to the old ones.
            live_hands = getattr(self.backend, "hands", None)
            if live_hands is not None and bool(live_hands.config.swap_handedness) != bool(
                settings.tracking.swap_handedness
            ):
                live_hands.config.swap_handedness = settings.tracking.swap_handedness
                identity = getattr(self.backend, "identity", None)
                if identity is not None:
                    identity.reset()
            if self.db is not None:
                try:
                    self.db.save_settings(settings)
                except Exception:  # pragma: no cover
                    log.exception("failed to persist settings")

    def apply_calibration(self, values: dict, profile: str | None = None) -> None:
        """Apply a calibration result (region, neutral head, pinch ratios, sensitivity)."""
        with self._cmd_lock:
            region = values.get("region")
            if isinstance(region, (list, tuple)) and len(region) == 4:
                try:
                    self.mapper.set_region(*region)
                except ValueError as exc:
                    log.warning("ignoring invalid calibration region: %s", exc)
            neutral = values.get("head_neutral")
            if isinstance(neutral, (list, tuple)) and len(neutral) == 3:
                self.head_estimator.neutral = tuple(float(v) for v in neutral)
                self.settings.head.neutral = tuple(float(v) for v in neutral)
            if "pinch_close" in values and "pinch_open" in values:
                from airpoint.tracking.hand_geometry import safe_pinch_thresholds

                close, open_ = safe_pinch_thresholds(
                    float(values["pinch_close"]), float(values["pinch_open"])
                )
                if 0 < close < open_ <= 1.0:
                    self.settings.gestures.pinch_close = close
                    self.settings.gestures.pinch_open = open_
            if "sensitivity" in values:
                self.settings.cursor.sensitivity = max(0.2, min(3.0, float(values["sensitivity"])))
            self.recognizer.configure(self.settings.gestures)
            self.cursor.configure(self.settings.cursor)
            self.head_control = self._build_head_control()
            if self.db is not None:
                profile_name = profile or self.settings.active_calibration
                try:
                    self.db.save_calibration(profile_name, values)
                except Exception:  # pragma: no cover
                    log.exception("failed to persist calibration")

    def load_calibration(self, profile: str) -> dict:
        if self.db is None:
            return {}
        values = self.db.load_calibration(profile)
        if values:
            self.apply_calibration(values, profile)
        return values

    def set_interaction_mode(self, mode: str) -> bool:
        from airpoint.config import INTERACTION_MODES

        if mode not in INTERACTION_MODES:
            return False
        with self._cmd_lock:
            self.settings.interaction_mode = mode
            self.fusion.config.mode = mode
            return True

    def set_profile(self, name: str) -> bool:
        profile = self.profiles.get(name)
        if profile is None:
            return False
        with self._cmd_lock:
            bindings, enabled = self.profiles.apply(profile)
            self._apply_saved_gesture_prefs(bindings, enabled)
            self.recognizer.set_bindings(self._bindings)
            self._profile_name = name
            self.settings.active_gesture_profile = name
            self.bus.publish(Topics.PROFILE, name)
            return True

    def _on_command(self, command: str, detail: dict) -> None:
        if command == "pause_tracking":
            self.pause("gesture-pause")
        elif command == "open_menu":
            self.bus.publish(Topics.HUD, {"menu": True})
        elif command == "toggle_precision":
            self.recognizer.toggle_precision()

    # ==================================================================
    # safety callbacks
    # ==================================================================
    def _on_stall(self) -> None:
        log.warning("watchdog: releasing input after tracking stall")
        with self._cmd_lock:
            self.guard.emergency_stop()
            self._input_enabled = False
            self.lifecycle.allow_injection(False)
            self._release_gestures("stall")
            if self.lifecycle.state is EngineState.ACTIVE:
                self.lifecycle.set(EngineState.PAUSED, "tracking-stall")
            self.bus.publish(Topics.ERROR, "Tracking stalled - input released and paused.")

    def _on_resume(self) -> None:
        log.info("watchdog: system resume")
        with self._cmd_lock:
            self.guard.release_all()
            self.recognizer.release_all(time.monotonic() * 1000.0)
            self.dwell.reset()
            self.cursor.reset()
            self.fusion.reset()
            self._grabbing = False
            if self._input_enabled:
                self.disable_input()
            self.bus.publish(Topics.ERROR, "System resumed: input disabled until you re-enable it.")

    def _on_state_change(self, state: EngineState, reason: str) -> None:
        self.bus.publish(Topics.STATE, state)

    # Human wording for every camera failure: a code alone tells the user nothing
    # and used to leave the UI silent about a camera that never opened.
    CAMERA_ERROR_TEXT = {
        "camera-open-failed": (
            "No camera could be opened. Another app may be using it, Windows camera "
            "privacy may be blocking desktop apps, or the device is unplugged. "
            "Airpoint keeps retrying - pick a different camera index in Settings."
        ),
        "camera-disconnected": (
            "The camera stopped responding and was disconnected. Check the cable or "
            "lens cover; Airpoint is trying to reconnect."
        ),
        "camera-read-failed": (
            "The camera is not sending frames. Check the lens cover, the USB "
            "connection, or pick another camera in Settings."
        ),
    }

    def _on_camera_error(self, code: str) -> None:
        message = self.CAMERA_ERROR_TEXT.get(code, f"Camera error: {code}")
        self._error_message = message
        self.guard.release_all()
        log.warning("camera error: %s (%s)", code, message)
        self.bus.publish(Topics.ERROR, message)
        if code in ("camera-open-failed", "camera-disconnected"):
            self.lifecycle.set(EngineState.FAULT, code, force=True)

    def _on_camera_open(self) -> None:
        """The device opened: clear a camera fault so the app is usable again."""
        self._error_message = ""
        if self.lifecycle.state is EngineState.FAULT:
            self.lifecycle.set(EngineState.ACTIVE, "camera-recovered", force=True)
            self.bus.publish(Topics.STATE, self.lifecycle.state)

    def _on_pipeline_error(self, message: str) -> None:
        self._error_message = message
        self.guard.release_all()
        self.bus.publish(Topics.ERROR, message)

    def _on_monitors_changed(self, monitors) -> None:
        with self._cmd_lock:
            mapper = ScreenMapper(monitors, region=self.mapper.region,
                                  target=self.settings.cursor.monitor_target)
            self.cursor.apply_screen_change(mapper)
            self.mapper = mapper

    # ==================================================================
    # introspection
    # ==================================================================
    def snapshot(self) -> dict:
        stats = self.inference.stats if self.inference else None
        out = self._last_output
        return {
            "state": self.lifecycle.state.value,
            "reason": self.lifecycle.reason,
            "input_enabled": self._input_enabled,
            "mode": self.settings.interaction_mode,
            "profile": self._profile_name,
            "fps": round(stats.fps, 1) if stats else 0.0,
            "inference_ms": round(stats.inference_ms, 1) if stats else 0.0,
            "latency_ms": round(stats.latency_ms, 1) if stats else 0.0,
            "dropped_frames": stats.dropped_frames if stats else 0,
            "frames": stats.processed_frames if stats else 0,
            "left_hand": bool(out and out.secondary_seen),
            "right_hand": bool(out and out.primary_seen),
            "head": bool(out and out.face_seen),
            "confidence": round(out.confidence, 2) if out else 0.0,
            "gesture": self._last_gesture,
            "owner": self._owner.value,
            "precision": self.recognizer.precision,
            "dwell_progress": round(self._dwell_progress, 2),
            "camera_ok": bool(self.camera and self.camera.ready),
            "camera_blank": self.camera_blank,
            "hotkey_ok": getattr(self, "_hotkey_ok", False),
            "error": self._error_message,
            "monitors": [m.name for m in self.mapper.monitors],
            "models": [],
        }

    def set_frame_hook(self, hook: Callable[[TrackingFrame, GestureOutput], None] | None) -> None:
        self._on_frame_hook = hook
