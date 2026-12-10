# Changelog

All notable changes to Airpoint are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project uses
semantic versioning.

## [Unreleased]

### Fixed

- **Calibration screen looked frozen.** The wizard was fed from the inference thread but
  never told the UI, so "Start calibration" appeared to do nothing. The screen now shows
  the live camera preview, which hands are currently seen, the tracking state, and step
  progress that updates as real evidence arrives.
- **Calibration steps that could never complete.** Positioning demanded a face even with
  face tracking off, and the head steps needed head *control* to be enabled. Head angles
  are now measured whenever a face is visible, and head steps are marked skipped (with an
  explanation) when face tracking is off.
- **Left and right hands swapped on some cameras.** Whether MediaPipe's mirrored-image
  assumption holds depends on the camera driver. There is now a "Swap left / right hand"
  switch on the Calibration screen that applies immediately, without restarting tracking.
- **Next button after a skipped step** now advances instead of refusing.

### Added

- `stopCalibration` slot and a Stop button; leaving the Calibration page ends the wizard
  session so Enable input is not blocked afterwards.
- Wizard state is guarded by a lock because it is written from the inference thread.

## [1.0.0] — 2026-12-09

First release.

### Added

- **Dual-hand tracking** with MediaPipe Hand Landmarker: 21 landmarks per hand, stable
  track ids, mirrored-feed handling, palm-normalized geometry, pinch hysteresis.
- **Cursor engine**: adaptive One Euro smoothing, optional Kalman stage, tremor gate,
  bounded prediction, velocity acceleration, sub-pixel accumulation, precision mode,
  absolute and relative modes, multi-monitor and mixed-DPI mapping.
- **Gesture system**: debounced channels with activation/release/cooldown, click,
  double-click and drag from one pinch, two-finger scrolling, secondary-hand swipes,
  wrist-rotation volume, secondary lock, held-palm menu, two-hand zoom/rotate/window grab,
  optional facial gestures with asymmetry checks.
- **Head control**: pose from the facial transformation matrix with solvePnP fallback,
  neutral calibration, dead zone, absolute/relative mapping, drift compensation, dwell
  clicking, deliberate nod/shake detection.
- **Hybrid arbitration**: explicit cursor ownership, hand-then-head fallback, physical
  mouse priority, ownership-transition smoothing.
- **Safety layer**: guarded input injection, global emergency stop (Ctrl+Alt+Esc), watchdog
  for stalled tracking, release on tracking loss, pause on resume-from-sleep, destructive
  action confirmation, safe start (inactive until enabled).
- **Test & Verify workspace**: full gesture checklist driven by real detections, plus a
  safe rehearsal mode that recognises gestures without injecting input.
- **Calibration wizard**: twelve steps with real measurement collection, individually
  recalibratable, saved per profile.
- **Gesture Studio**: enable/disable, rebind, dry-run actions, export/import profiles,
  conflict detection.
- **Application profiles** with defaults for desktop, browsers, VS Code, PowerPoint, PDF
  readers, media players, Spotify and image viewers.
- **Accessibility**: large text, high contrast, reduced motion, audio cues, left-handed
  and one-handed modes, dwell, tremor stabilisation, on-screen keyboard with local word
  suggestions.
- **HUD** overlay: draggable, translucent, click-through, shows owner/gesture/confidence/
  dwell/precision.
- **Performance**: camera and inference workers, latest-frame processing, Eco/Balanced/
  Performance presets, measured FPS/latency/CPU/memory, diagnostic report export.
- **Storage**: SQLite settings, calibration and profiles; export/import; full data wipe.
- **System integration**: tray with pause/emergency-stop, launch at login, camera device
  selection, display-change handling, single-instance guard.
- **Packaging**: `airpoint.spec` (PyInstaller one-folder build), `installer/airpoint.iss`
  (Inno Setup 6, per-user install, optional model bundling), `scripts/setup.ps1`,
  `scripts/run.ps1`, `scripts/build_exe.ps1`, `scripts/download_models.py`,
  `assets/icon.svg`, and a GitHub Actions test workflow.
- **Documentation**: README, architecture, gesture reference, accessibility guide,
  troubleshooting, hardware checklist, third-party notices.

### Fixed

- Tray menu stored its actions as `self.show` / `self.quit`, shadowing `QObject.show()`
  and crashing at startup with `TypeError: QAction object is not callable`.
- On-screen keyboard's Send button now really types through the guard
  (`airpoint/system/text_input.py`) instead of only clearing the buffer.
- Camera settings (device, resolution, mirror) restart capture immediately instead of
  waiting for the next app launch.
- `start()` while paused resumes instead of spawning a second camera/inference pair, and
  resume tears down stale workers first; the inference loop exits when its slot closes
  rather than spinning.
- "All displays" in the monitor selector maps to `None` instead of an out-of-range index.
- A covered lens or privacy shutter now raises a visible warning (under the Test &
  Verify preview plus a one-time status message) instead of silently showing zero
  detections.

### Verified

- 184 automated tests (geometry, state machines, mapping, safety, persistence, engine
  pipeline with real threads, headless QML, text typing).
- Real MediaPipe hand and face models load and run inference through the app's code paths.
- The GUI boots end to end (window, every page, tray) under `QT_QPA_PLATFORM=offscreen`.

### Known limitations

- The build machine's camera opens and streams but returns blank (black) frames, so live
  hand/face detection, hotkey registration and injection into third-party apps are
  documented and unit-tested but not verified against a real scene.
- Input injection is Windows-only.
- Head tracking is not eye tracking; secure desktop and UAC prompts are out of scope.
