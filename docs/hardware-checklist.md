# Manual hardware testing checklist

The automated suite cannot test a webcam, MediaPipe accuracy on a real hand, hotkey
registration, or input injection into other applications. Run this checklist on the
target laptop before trusting Airpoint with daily use. Record pass/fail and the numbers
you observe — fabricated "looks good" does not count.

## 0. Setup

- [ ] `python -m airpoint.main --diagnose` shows both models **present**.
- [ ] `python -m airpoint.main --check 10` prints JSON with `state: "active"`, `fps > 0`,
      `inference_ms` recorded. (No input is injected: no `--enable-input`.)
- [ ] `%LOCALAPPDATA%\Airpoint\airpoint.log` has no repeated warnings.

## 1. Camera

- [ ] Overview → Start tracking → preview shows you, mirrored, ~30 fps.
- [ ] Unplug the webcam while tracking. Expect: camera error in log, tracking stops,
      state becomes `fault` or `paused`, no stuck mouse button.
- [ ] Reconnect, Start tracking again. Expect: works without restarting the app.

## 2. Hands

- [ ] Raise right hand: Overview shows **Right hand** green.
- [ ] Raise left hand: **Left hand** green. Both together: both green, distinct.
- [ ] Cover one hand completely with a sheet of paper for 3 s: no crash, tracking recovers
      when uncovered.
- [ ] Move your hand right → cursor moves right (mirrored view is expected).
- [ ] Move far from camera (1 m) and close (30 cm): pinch detection still triggers.

## 3. Primary gestures (use Test & Verify, not a live session)

- [ ] Point: cursor tracks the index tip smoothly.
- [ ] Hover and move for 10 seconds without pinching: zero clicks in Practice.
- [ ] Pinch: exactly one left click per pinch (watch the HUD / checklist / Practice).
- [ ] Hold pinch and move: drag starts and stays until release.
- [ ] Double pinch: exactly one double click.
- [ ] Thumb + middle pinch: right click.
- [ ] Two fingers up/down: scrolls; sideways: horizontal scroll.
- [ ] Open palm: cursor stops and any drag releases.
- [ ] Closed fist: cursor pauses, resumes when opened.
- [ ] Thumb up: precision mode indicator appears.

## 4. Secondary hand

- [ ] Swipe left/right: previous/next app (Alt+Shift+Tab / Alt+Tab).
- [ ] Swipe up: Task View. Swipe down: show desktop.
- [ ] Wrist rotation changes volume in sensible steps, not wildly.
- [ ] Secondary pinch fires the configured action once.
- [ ] Secondary fist: primary cursor locked until the fist opens.
- [ ] Open palm held ~1.2 s opens the command menu.

## 5. Head control

- [ ] Enable face tracking, run Calibration → Neutral head pose.
- [ ] Absolute mode: looking left/right/up/down reaches the screen edges with head angles
      inside the configured range; returning to neutral centres the pointer.
- [ ] Relative mode: head tilt moves the pointer; neutral stops it.
- [ ] Dwell: holding still 900 ms clicks once; moving away re-arms.
- [ ] Drift compensation: pointer does not creep over a 5-minute idle period.

## 6. Facial gestures (optional)

- [ ] Enable one wink only. Normal blinking does **not** click.
- [ ] Deliberate wink fires once per wink, not continuously.
- [ ] Eyebrow raise / mouth open fire only when deliberately exaggerated.

## 7. Safety and failure modes

- [ ] Ctrl+Alt+Esc stops everything; no button remains pressed.
- [ ] Tray → Emergency stop does the same.
- [ ] Grab the physical mouse mid-drag: button releases, Airpoint stands down for the
      override window.
- [ ] Cover the camera for 3 s while holding a drag: button releases (watchdog /
      tracking loss), event logged.
- [ ] Sleep the laptop and resume: input is disabled until you press Enable input again.
- [ ] Kill the process with Task Manager while holding a drag: Windows may keep the
      button down until the OS releases it — note this, it is a known limitation of
      injected input. Reload the page or click once to clear it.

## 8. Multi-monitor / DPI

- [ ] With two monitors, select "All displays": the pointer crosses the seam.
- [ ] Select a specific monitor: the pointer stays inside it.
- [ ] Change display scaling to 150% and reconnect a monitor: coordinates stay correct
      (no offset).
- [ ] Rotate a display to portrait: mapping still reaches all four edges.

## 9. Applications

- [ ] Chrome: forward/back swipes work; Ctrl+wheel zoom works with both-hand pinch.
- [ ] PowerPoint slideshow: left/right swipes change slides.
- [ ] VLC or Spotify: pinch toggles play/pause.
- [ ] File Explorer: cursor, click, drag-and-drop a file.
- [ ] VS Code: click inside the editor, two-finger scroll through a file.

## 10. Performance and stability

- [ ] Run for 20 minutes with tracking active. Memory in Task Manager stays flat
      (±20 MB), CPU within a few percent of the start.
- [ ] Performance page shows FPS around your preset target and dropped frames not
      climbing indefinitely.
- [ ] Export diagnostics; confirm the numbers match Task Manager closely.

## Result record

```
Laptop:                Camera:
Windows build:         Python:
FPS (avg):             Inference (ms):        Latency p95 (ms):
CPU % (idle / active): Memory MB (start / 20 min):
Passed sections:
Failed items (with log lines):
```
