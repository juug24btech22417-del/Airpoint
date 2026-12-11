# Airpoint

**Your body is the interface.**

Airpoint is an open-source Windows desktop application that lets you control the whole
computer — cursor, clicks, scrolling, shortcuts, media, head movement — with a standard
webcam. No subscriptions, no accounts, no cloud, no extra hardware.

It is built as a real alternative input system: palm-normalized gesture recognition,
adaptive cursor filtering, explicit cursor ownership, per-application profiles, and a
safety layer that never leaves a mouse button held down.

```
Point your index finger     → move the cursor
Pinch thumb + index         → click (hold + move = drag, twice = double click)
Thumb + middle pinch        → right click
Two fingers up/down         → scroll
Second hand swipe           → previous / next app, Task View, show desktop
Second hand wrist rotation  → volume
```

---

## Requirements

| | |
|---|---|
| OS | Windows 10 or 11 (input injection is Windows-only; the engine and tests run anywhere) |
| Python | 3.10, 3.11 or 3.12 (**3.11 recommended** — MediaPipe does not publish wheels for 3.13+) |
| Camera | any webcam the OS can open (720p is plenty) |
| CPU | a modern laptop CPU; no GPU required |
| Disk | ~250 MB with dependencies, plus ~8 MB of models |

The app is deliberately light: one 640×480 capture feed, one bounded frame slot
(stale frames are dropped, never queued), inference at 480 px wide by default, and a UI
that only reads snapshots. Memory stays flat in long sessions; the Eco preset drops
inference to 384 px and 20 fps on older laptops.

---

## Install (from source)

```powershell
git clone <your-repo-url> Airpoint
cd Airpoint

# use Python 3.11 explicitly if it is not your default
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt

# optional: pre-fetch the two model files now instead of on first launch
python -m airpoint.main --download-models

python -m airpoint.main
```

If PowerShell blocks the activation script:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Or use the helper: `powershell -ExecutionPolicy Bypass -File scripts/setup.ps1`

---

## First run — do this in order

1. **Test & Verify** (left sidebar). Press **Start rehearsal**. This runs the *real*
   pipeline with input injection switched off, so nothing can move your mouse.
   Work through the checklist: point, pinch, middle pinch, fist, open palm, two-finger
   scroll, all four secondary swipes, wrist rotation and the secondary pinch. Each row
   turns green only after that gesture was genuinely recognised.
2. **Calibration**. Run the wizard once: camera, positioning, lighting, hand
   identification, comfortable range, neutral head pose, head range, pinch, cursor reach,
   click/drag practice, dwell. Steps wait for real measurements; nothing is estimated, and
   each step prints what it is still missing so you always know what to do next.
3. **Practice**. Rehearse the pointer *inside* Airpoint before it touches Windows. The
   page runs the real detector, mapping and smoothing with injection off, at ~30 Hz: your
   cursor is drawn on the practice pad, five targets turn green only when a real pinch
   click lands on them, and there are real controls for the other gestures - a window
   panel you drag and drop, a thumb + middle right-click tile, a double-click tile, and a
   list you scroll with two fingers. Hover, move, click every target - if merely hovering
   produces clicks, do not enable input.
4. **Overview → Enable input**. Only now does Airpoint touch the pointer.
5. **Ctrl + Alt + Esc** stops everything instantly. So does the tray menu, and so does
   grabbing your physical mouse (it always wins).

Airpoint always starts inactive. It never re-enables input by itself after a pause,
crash, camera loss or Windows resume.

---

## What is implemented

**Tracking** — dual-hand MediaPipe Hand Landmarker (21 landmarks per hand), face
landmarks with pose matrix, stable hand identity across frames, confidence reporting,
graceful recovery when hands leave the frame. All gesture distances are divided by palm
size, so hand size and camera distance do not change thresholds.

**Cursor** — adaptive One Euro filtering, optional Kalman stage, tremor gate, bounded
prediction, velocity acceleration, sub-pixel accumulation, precision mode (thumb up),
absolute and relative modes, multi-monitor mapping with negative coordinates, mixed DPI
and portrait displays.

**Gestures** — state machines with activation delays, release hysteresis, cooldowns and
confidence gates; click / double-click / drag from a single pinch channel; two-hand
zoom (Ctrl + wheel), rotation, window grab; optional facial gestures (off until you
enable them, and a symmetric blink is never treated as a wink).

**Safety** — `InputGuard` owns every injection; `release_all()` on pause, watchdog
stall, tracking loss, physical-mouse override, system resume, or emergency stop.
Destructive actions (Alt+F4) need a second deliberate activation.

**Interface** — PySide6 + QML, dark/light, large text, high contrast, reduced motion.
Overview, Test & Verify, Practice, Hand, Head, Hybrid, Gesture Studio, Calibration,
Application Profiles, Accessibility, Performance, Settings. Floating HUD (draggable, click-through),
on-screen gesture keyboard with local suggestions.

**Profiles** — foreground-app detection with defaults for desktop/Explorer, Chrome,
Edge, VS Code, PowerPoint, PDF readers, media players, Spotify and image viewers. Only
documented shortcuts are used; rotation/zoom is only claimed where the app supports it.

---

## Honest limitations

- **This is head tracking, not eye tracking.** Webcam gaze estimation cannot be
  accurate enough to colour it otherwise, and the UI says so.
- **Secure desktop / UAC prompts, the login screen, and some protected applications do
  not accept injected input.** Airpoint respects that boundary rather than trying to
  bypass it.
- **Two-hand rotation and multitouch zoom depend on the target application.** Where an
  app has no shortcut, the gesture is disabled in that profile instead of pretending.
- **Windows only for input injection.** On other platforms the engine, UI and tests run,
  but no input is injected (clearly logged).
- **No claim of clinical or medical benefit.** This is an assistive input tool.

## Verification status on this build

Checked here, with results:

- 169 automated tests pass (`python -m pytest`), covering coordinate mapping, pinch
  detection, gesture state transitions and cooldowns, hand identity, smoothing, head
  pose mapping, input ownership, dwell, tracking loss, emergency stop, mouse/key release,
  multi-monitor mapping, profiles, persistence, the virtual keyboard, the calibration
  wizard, the full engine pipeline with a real thread stack, and a headless QML load of
  every page.
- The real MediaPipe hand **and** face models load and run inference through the exact
  app code paths (`tests/test_mediapipe_integration.py`).
- The GUI boots, all pages load, and the tray builds (offscreen).

**Not verified here:** physical webcam behaviour, real hand/face detection accuracy,
`solvePnP` head pose on a live face, global hotkey registration success, and actual
Windows input injection into other applications. This machine has no camera. Use
`docs/hardware-checklist.md` to validate those on your laptop.

---

## Testing

```powershell
python -m pytest                    # full suite (169 tests)
python -m pytest -q tests/test_e2e_engine.py     # pipeline end-to-end
python -m pytest -q tests/test_ui_smoke.py       # QML loads headlessly
python -m airpoint.main --check 10               # 10 s headless run on the real camera
python -m airpoint.main --diagnose               # environment + model report
```

`--check` prints real FPS, inference time, dropped frames, CPU and memory as JSON. No
input is injected unless you add `--enable-input`.

---

## Packaging

```powershell
pip install pyinstaller
powershell -ExecutionPolicy Bypass -File scripts/build_exe.ps1
# then compile installer/airpoint.iss with Inno Setup 6
```

Models are downloaded on first launch by default; to ship them inside the installer,
copy `%LOCALAPPDATA%\Airpoint\models\*.task` into `models/` before building.

---

## Privacy

All camera processing is local. No frames are uploaded, stored or recorded. No account,
no telemetry, no network access after the one-time model download. `Settings → Delete all
local data` wipes settings, calibration and profiles. The HUD shows camera activity, and
the camera can be fully released when paused.

---

## License

MIT — see [LICENSE](LICENSE) and [docs/third-party.md](docs/third-party.md) for the
bundled model and dependency notices.
