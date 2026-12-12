# Changelog

All notable changes to Airpoint are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project uses
semantic versioning.

## [Unreleased]

### Added
- **Full screen practice.** The practice page has a Full screen button that gives the
  pad the whole display (Esc, or leaving the page, returns the window to the size and
  position it had). The targets scale with the pad, so a bigger pad is also easier to
  hit.
- **The practice targets are bubbles that burst.** A real click or double-click pops
  the bubble you aimed at (it comes back half a second later) and Reset scores brings
  all five straight back. The hit area follows the drawn bubble, so a click that looks
  like it is on the edge counts as a hit.

### Fixed
- **Hovering near a window dragged it.** A drag was measured on the index fingertip,
  which moves several percent on its own while a pinch closes - so any click that was
  held for a moment became a drag, the pointer then jumped to the live fingertip and
  grabbed whatever was under it. Drags are now measured on the palm (immune to the
  pinch), start after 4% of palm travel, and begin on the pixel the pointer is already
  pinned to, so nothing jumps when the drag engages.
- **Quick taps did nothing.** Presses shorter than 90 ms were discarded as noise, which
  silently swallowed fast taps. The floor is 60 ms now (the pinch detector already needs
  two confirming frames), so a quick pinch bursts a bubble.
- **A double click arrived as two single clicks.** Windows only pairs two injected clicks
  inside its own DoubleClickTime; a slower pair stayed two singles forever. The second
  pinch of a pair is now injected as a real double click whenever the gap is too long for
  Windows to pair, and stays a single when Windows will pair it (so never three clicks).
- **Right-click missed a pinch that stopped slightly short.** A thumb closing onto the
  middle finger by 10% of a palm within 200 ms now fires the right click even if it does
  not reach the static threshold, while the index stays extended so a closing fist can
  never right-click.
- **The pointer shimmered by up to ~11 px while the hand was still.** Landmark noise
  is a few pixels per frame, i.e. over a hundred px/s, so it kept unlocking the One Euro
  filter's fast path and the pointer followed the noise. Speeds below 45 px/s no longer
  raise the cutoff: jitter is now ~7 px peak-to-peak under the same noise, with only
  0.5 px of extra lag on a slow deliberate move.
- **Right-click (thumb + middle) never fired.** The threshold was 0.28 palm units, but
  a real thumb touches the *pad* of the middle finger, never its tip landmark, so the
  reported gap sits at 0.30-0.45 and the pose was always just outside the band. The
  middle pinch band is now 0.45/0.65 (clamped to 0.50), and saved installs that still
  carry the old 0.28/0.46 defaults are widened automatically.
- **Double-click never fired, and would have triple-clicked if it had.** The window was
  420 ms measured release-to-release, but confirming a release alone takes ~100 ms, so
  a real double pinch landed at ~500 ms and was reported as two single clicks. The
  window is now 500 ms (matching Windows' own DoubleClickTime) and the second click of
  the pair is injected as a single click, so Windows pairs the two instead of receiving
  a third.
- **Clicks still landed a few pixels off, and the pointer nudged down as you pinched.**
  The press pin was fed through the smoother, so the pointer glided from where the user
  was aiming onto the raw fingertip - a few pixels in the direction the hand was
  travelling. A press now freezes the pointer exactly where it is drawn and the click
  is injected at that pixel; prediction stays off while held.
- **Practice only had a ten-row list, so two-finger scrolling was hard to verify.** The
  list now holds 100 rows with a position indicator, and a wheel tick moves it 56 px.
- **Clicks and drags drifted diagonally away from the target.** A press was
  anchored on the *palm centre* while the pointer was drawn at the index fingertip,
  so the moment a pinch started the pointer jumped down and sideways, the click was
  injected at that wrong point, and it slid back on release. The press, the click and
  the pointer now share one anchor (the index fingertip, from the first frame of the
  pinch), the pointer is pinned there for a moment after the release, and the
  controller no longer adds prediction lead to a pinned pointer. This is why pinches
  did not pop the practice bubbles.
- **A drag dropped while the pinch was still held.** Three separate causes: one frame
  in which the hand was not detected ended the drag (a 320 ms grace now keeps it
  alive), one noisy frame that read as an open palm ended it (the open-palm channel is
  now debounced), and the pinch released on a small, relative opening measured against
  the hardest pinch seen (it now needs a clear, sustained opening three to four times
  the held gap).
- **The camera could stop turning on with no explanation.** DirectShow (the only
  backend Airpoint used to try) can block for minutes inside some webcam drivers, so
  the capture thread never opened the device, never reported an error and never
  delivered a frame. Opening is now time-boxed and falls back through Media
  Foundation, DirectShow and the default backend, remembers the backend that worked,
  and retries every few seconds when the device is busy, recovering on its own.
- **Failures were silent.** Camera errors are now plain sentences in a persistent,
  dismissible banner (plus a toast) instead of internal codes; Test & Verify,
  Practice and Calibration show "Camera is not running: <reason>" in the preview,
  unknown gestures, profiles, modes and settings report themselves, and a recovered
  camera says so instead of leaving a stale error on screen.
- **Clicks were being turned into drags.** A pinch only had to travel 1.8% of the
  frame while held for 260 ms to become a drag, which is less than the palm drift of
  simply holding a pinch, so most deliberate clicks never fired. The drag distance is
  now 5% of the frame (floored at 4% for saved settings) and a release that did not
  become a drag always clicks, however long it was held.
- **A pinch could latch on.** Releasing required the fingers to open past the fixed
  `open` ratio (0.48), so a hand that relaxed to 0.40 kept the button down and dragged
  the pointer. Release is now relative to how hard the hand pinched, with a floor at
  the close threshold so it still releases well before a fully open hand.
- **Practice drag never ended.** `drag_end` is emitted with phase `end` and the practice
  tap filtered it out, so the dragged window stuck to the pointer after release. End
  events are handled, and the page also drops the window if the recogniser ends a drag
  by itself (hand lost, emergency release).
- **Two-finger scrolling was far too insensitive** (one wheel tick per 17% of frame
  travel, and the axis never locked on a slow diagonal sweep). It now ticks per ~4%
  and locks the axis from accumulated motion, so rehearsing a scroll actually scrolls.
- **Scroll gestures were reported as `left`** by the action resolver, because the
  button field of a non-mouse action was used as its identifier.

### Added
- The pointer now holds still while a pinch is pressed (until it becomes a drag), so
  the click lands where the user aimed instead of a few pixels off.
- Practice shows a live list of the events the recogniser produced, plus index and
  middle pinch percentages, so a gesture that does not fire is visible instead of silent.

### Changed
- Practice instructions state that a click fires when the pinch is released, which is
  how the recogniser has always worked.

### Fixed

- **Calibration could never finish on the final "Ready" step.** The summary step waited
  for tracking evidence it never collects, so it showed "Waiting for tracking data"
  forever and Apply values stayed unreachable. Reaching the step now completes it and it
  reports which measurements were collected.
- **Calibration steps demanded evidence a real hand cannot produce.** Bumped thresholds
  are gone: hand identification accepts one steady hand (and says two-hand gestures need
  both), pinch calibration follows the tightest pinch actually measured so a hand that
  closes at 0.32 still calibrates, dwell measures the movement inside a stillness window
  instead of resetting on one noisy frame, and range/reach spans are reachable. Each step
  also shows a written hint, and re-entering a step clears its old samples so stale
  evidence cannot complete it instantly.
- **The pointer jittered while the hand was held still.** The cursor anchor flipped
  between the index tip and the palm centre whenever the "index extended" test flickered,
  which moved the pointer across a chunk of the screen. A new anchor must now hold for
  three frames and then glides in over four, so hovering is steady.
- **Practice looked like a slideshow.** Its cursor was published on the 120 ms telemetry
  tick with a 60 ms tween on top, so it moved about eight times a second. Practice now
  publishes at ~30 Hz with no tween, matching the real pointer's smoothness.
- **The pointer clicked things while the hand only hovered.** A pinch used to become
  active from a single noisy landmark frame, and click release had no minimum press
  duration, so jitter at the threshold produced repeated clicks. A pinch now needs two
  consecutive frames to close and to release, a click needs a press of at least 90 ms,
  and presses below the confidence floor are ignored. Pinch thresholds are also clamped
  to a band a resting hand cannot reach (close <= 0.34, gap >= 0.12), so a loose saved or
  freshly calibrated value can no longer turn ordinary pointing into clicking.
- **Clicking started the instant input was enabled.** `enable_input` now resets the
  recogniser, cursor and arbiter, and ignores gesture actions for a 600 ms settle window
  while the pointer starts moving.
- **Calibration could "pass" without evidence.** The pinch step accepted any hand motion;
  it now needs two real closed-then-open pinch cycles and derives the thresholds from
  the measured closed and open ratios. The sensitivity step recorded a hard-coded gain;
  it now measures real reach. The dwell step counted frames instead of stillness and
  reported a fixed 900 ms; it now measures consecutive still frames and the real hold
  duration.
- **UI was clipped at smaller window sizes.** Page headers, toggle rows and the
  calibration/test layouts overflowed to the right, leaving switches and guide text half
  visible. Headers now reserve space for their buttons and wrap, the calibration layout
  switches to a single column when narrow, cards and metrics shrink with the window, and
  rows wrap instead of being cut off. Verified: zero items beyond the page edge at
  980x640 and 1240x800 on every page.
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

- **Practice page** — an in-app cursor sandbox. It runs the real detector, mapping and
  smoothing with input injection off, draws the pointer on a practice pad, and scores
  left-clicks on targets, right-clicks, double-clicks, misses, drags and scroll ticks
  taken from the engine's real gesture events. Nothing there can touch another application.
- **Real controls to rehearse against in Practice**: a draggable window panel that follows
  the pointer while a drag is held and drops when the pinch opens, a thumb + middle
  right-click tile that opens a context menu, a double-click tile, and a scrollable list
  driven by the two-finger gesture. A `practiceEvent` signal forwards each real event to
  the page, so a control only reacts when the recogniser actually produced that gesture.
- **Calibration shows a live pointer pad** with the real pointer position, so cursor
  reach can be checked by sweeping the dot across the pad and dwell has an actual target
  circle to rest the dot in, with a fill bar for the still-frame count.
- **Calibration auto-advances** a step shortly after it has real evidence, with a visible
  countdown ("Advancing in 2.3 s"). Next, Back, Skip or jumping to a step cancels it, and
  the Ready step never auto-advances.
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
