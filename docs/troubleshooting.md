# Troubleshooting

Start with:

```powershell
python -m airpoint.main --diagnose
```

It reports Python, platform, monitor geometry, and whether both model files are present —
the three things that break most installs.

---

## "Could not start tracking"

**Model missing** — the log says `is missing from ...`. Run
`python -m airpoint.main --download-models`, or copy `hand_landmarker.task` and
`face_landmarker.task` into `models/`.

**Camera busy** — another application (Teams, Zoom, OBS) has exclusive use.
Close it, or choose another index in Settings → Camera.

**Camera permission** — Settings → Privacy → Camera → "Let desktop apps access your
camera".

**Camera shows black frames** — Airpoint warns once the feed keeps coming back black (warning under the preview in Test & Verify, plus one message in the status bar).
Check the physical privacy shutter or lens cover, then try another device in
Settings → Camera. A virtual camera that is not producing video looks identical.

**MediaPipe import error** — check `python -c "import mediapipe"`. MediaPipe has no
wheels for Python 3.13+; use 3.11 or 3.12 in the venv.

## Tracking is jittery or loses the hands

- Add light in front of you, not behind. Backlight is the most common cause.
- Keep hands roughly 40–90 cm from the camera and inside the frame.
- Lower **Performance → Inference width** (384) — small hands in a 1080p frame are
  harder to detect than the same hands at 640×480.
- Raise **Minimum confidence** only if you see false detections, not if you see none.

## Cursor is smooth but feels laggy

- Cursor sensitivity/beta: raise *Responsiveness (beta)* and lower *Smoothing baseline*.
- Turn **prediction** up (≤ 20 ms) only if you have steady hands — it can overshoot.
- Check **Performance**: if inference is > 35 ms, switch to Eco or reduce inference width.
- Use Absolute mode for direct pointing; Relative mode always has a little inertia.

## Clicks happen by accident

- Raise **Activation time** and **Pinch close threshold** slightly (Hand Control).
- Raise **Minimum confidence**.
- Pinch release threshold too close to the close threshold causes chatter; keep at least
  0.12 apart.
- Precision mode plus a smaller pinch is usually easier than tightening thresholds.

## Clicks do not happen at all

- Watch the pinch progress in the HUD: if it never fills, the threshold is too low for
  your hands. Run Calibration → Pinch calibration; it measures your own closed/open ratios.
- Check the gesture is enabled in Gesture Studio.

## Airpoint calls my right hand "left" (or the other way round)

Left/right labels come from MediaPipe, which assumes a mirrored (selfie) image. Some
camera drivers already mirror in hardware, so the labels come out flipped. Calibration →
**Swap left / right hand** corrects it immediately and is saved for every screen. Show
only one hand while flipping the switch so you can confirm the label it reports.

## Calibration does not move past a step

- The Calibration screen shows the live preview, which hands are seen, and a message for
  the current step. If it says "Waiting for tracking data", tracking is not producing
  frames - check the preview and the camera notes above.
- Head steps need face tracking. With it off they are marked **skipped** with a note;
  turn it on in Head Control → **Head tracking** (this reloads the face model). Steps that
  were skipped can be stepped past with **Next** or **Skip step**.
- A step only completes on real evidence: 12 of 20 frames with both hands, 20 degrees of
  yaw, two real clicks, and so on. The progress bar and message say what is still missing.

## Drag keeps releasing

Drag needs `drag_hold_ms` (260 ms default) *and* movement before release. If your hand
drifts while pinching, increase `drag_min_distance` slightly, or raise the release
threshold so the pinch cannot drop out.

## Emergency hotkey does not work

`Ctrl+Alt+Esc` may already be taken. The app reports this in Settings → Safety and the
log. Alternatives:

- Tray icon → **Emergency stop**.
- Enable **Stop camera when paused** and use the tray.
- Rebind in a future build via `safety.emergency_hotkey` in the settings database.

Emergency stop always works through the tray and the in-app Pause button, regardless of
the hotkey.

## Input stops working while tracking looks fine

That is intended if a physical mouse moved recently (override window, default 600 ms), or
if a secondary-hand fist is locking the cursor. The HUD shows the current owner; `physical`
means Airpoint is standing down.

## Gestures fire twice

Two bindings point at the same action. Gesture Studio warns about conflicting
assignments; check the profile for the active application (Overview → Profile).

## Camera stays on after pause

Settings → Camera → **Stop camera when paused**. Otherwise the device stays open so
resume is instant; the HUD and camera LED show it.

## Windows secure desktop / UAC

Airpoint cannot inject input into the UAC prompt or the login screen, by design. It also
will not attempt to bypass that boundary.

## Starting over

Settings → **Delete all local data** removes settings, calibration and profiles. The app
then behaves like a fresh install (models are kept; delete
`%LOCALAPPDATA%\Airpoint\models` to remove them).

Logs: `%LOCALAPPDATA%\Airpoint\airpoint.log` (rotated at 1 MB).
