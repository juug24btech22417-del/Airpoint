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

## The camera does not turn on

Airpoint tries several Windows capture backends (Media Foundation, then DirectShow,
any) and time-boxes each attempt, so a driver that hangs can no longer freeze the
camera. If no backend answers, a red banner names the problem instead of the page
sitting silently on "Camera idle":

- **"Another app may be using it"** — close Teams/Zoom/OBS/Camera, or unplug and
  replug the webcam. Airpoint keeps retrying every few seconds and says
  "Camera connected" when it succeeds, so you do not need to restart it.
- **"Windows camera privacy may be blocking desktop apps"** — Settings → Privacy →
  Camera → turn on *Let desktop apps access your camera*.
- **Wrong device** — Settings → Camera → Index: try 1, then 2. A laptop with an
  external webcam often has the external one at 0 and the built-in at 1.
- **Still nothing** — check the log (`%LOCALAPPDATA%\Airpoint\airpoint.log`) for
  `camera 0 could not be opened with any backend`; it lists what each backend
  reported. The same text appears in the banner.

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

## The pointer clicks while I am only hovering

Airpoint now requires a pinch to stay closed for several frames and a click press to last
at least 90 ms, so single-frame jitter cannot click. If it still happens:

- Open **Practice** and hover without pinching. If the left-click counter rises, open
  Hand Control and lower **Pinch close threshold** (it must stay at or below 0.34).
- Re-run Calibration → **Pinch calibration**. It now requires two real pinches and
  refuses to finish if your open pose is too close to your closed pose.
- Check the pinch progress bar on Practice: at rest it should stay near zero.
- Enable input only after Practice shows zero clicks while hovering.

## Clicks happen by accident

- Raise **Activation time** and **Pinch close threshold** slightly (Hand Control).
- Raise **Minimum confidence**.
- Pinch release threshold too close to the close threshold causes chatter; keep at least
  0.12 apart.
- Precision mode plus a smaller pinch is usually easier than tightening thresholds.

## Some switches or guide text are cut off

The layout adapts down to the 980x640 minimum window size; if a row still clips, maximise
the window or use **Appearance → Large text** off. Every page scrolls vertically, and the
Calibration page stacks its columns when the window is narrow.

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
- A step only completes on real evidence, and every step writes what it is still
  missing into the message line, for example `Range 0.14 x 0.09 - keep sweeping to the
  corners` or `Closings counted 1/2`. Watch that line; it tells you exactly what to do
  next. The blue hint under the description is the short version.
- Pinch calibration follows *your* hand: it uses the tightest pinch it has seen as the
  reference, so a hand that cannot close below 0.32 still calibrates. If it says the open
  pose is too close to the closed pose, open your whole hand between pinches.
- Dwell measures the movement of the pointer inside a short window, so a little natural
  tremor is fine - let your hand rest completely in place.
- Each step card shows a live pointer pad: the dot is the real pointer position. Use it
  for **Cursor reach** (the dot must sweep every corner) and for **Dwell** (rest the dot
  inside the circle until the bar fills).
- Steps advance on their own a couple of seconds after they have evidence - the countdown
  is shown next to the buttons. Press **Next** to go immediately, **Back** to redo a step,
  or **Skip step** if a step will not complete after a minute. The Ready step always
  completes, and **Apply values** saves whatever was measured.

## A gesture does nothing in Practice

Check the **Detected events** list in the Live signals card: it shows every click, drag,
right-click and scroll the recogniser really produced, newest last.

- **Nothing appears when I pinch.** A click fires when the pinch is *released*, so pinch
  over the target and open your fingers. Watch **Index pinch %**: it should rise while
  you pinch and fall when you open. If it never rises, the pinch is not being detected -
  re-run the Pinch calibration. A tap may be quick: presses shorter than 60 ms are the
  only ones discarded, so a short tap is a real click.
- **Right-click does nothing.** Watch **middle pinch %** while pinching thumb + middle;
  if it stays low, the middle fingertip has not come near the thumb. Let the middle
  finger curl so its tip meets the thumb pad - you do not need to touch the very tip,
  the detector allows about 4 cm between the two landmarks. A right-click also fires on
  the *closing movement* itself (the thumb coming down onto the middle finger by 10% of
  a palm within a fifth of a second) while the index stays extended, so a pinch that
  stops slightly short still registers. It fires once, on the press.
- **Double-click does nothing.** The two pinches must be released within about half a
  second of each other (the **Double-click window** in Hand Control, 500 ms by default).
  If your pair is slower than Windows' own double-click time, the app now injects the
  second one as a real double click instead of relying on Windows to pair it, so the
  double still happens. Two clicks further apart than the window stay two singles.
- **The dragged window will not stop.** It drops when the drag ends: open your fingers,
  or take your hand out of the frame. If the window still follows the pointer, stop and
  restart Practice.
- **Scrolling does nothing.** Raise index + middle, keep the other fingers folded, and
  move the hand up or down; the list needs about 4% of the camera frame per wheel tick.
  The practice list holds 100 rows and its scroll bar shows where in the list you are,
  so a few ticks are clearly visible.
- **Everything is a drag.** Dragging needs the pinch held while the **palm** travels
  4% of the frame; the fingertip moving as the pinch closes does not count any more,
  which is what used to turn a held click into a drag that grabbed the window under the
  pointer. The drag also starts on the pixel the pointer is already on, so nothing jumps
  when it engages.
- **The click lands next to the bubble.** A press freezes the pointer exactly where it
  is drawn - it does not glide onto the raw fingertip any more - and the click is sent at
  that pixel, so pinch with the pointer circle on the target. If it lands consistently
  off in the same direction, run Calibration (Range): the pointer maps the calibrated
  region to the screen.

## How accurate is the pointer?

In absolute mode the pointer sits on the mapped fingertip with **no offset**: a settled
pointer is within a pixel of the point the calibration region maps to, and a press does
not move it at all - the click is injected at the exact pixel you were looking at. The
practice pad and the real desktop use the same pipeline, so what you score here is what
Windows receives.

What still limits precision is your hand, not the mapping:

- **Aim, then pinch.** The pointer only freezes when the pinch is recognised; pinching
  while the circle is still travelling freezes it wherever it had got to.
- **Precision mode** (thumb up, or the toggle in Hand Control) scales movement to 45%
  around the pointer. Use it for small targets; it is the fastest way to gain precision.
- **Smoothing** (Hand Control) trades stability for lag. Lower *Smoothing baseline* for
  a steadier pointer; raise it if the pointer feels behind your hand.
- **Light** matters more than any setting: dim, back-lit rooms make MediaPipe jitter by
  several pixels, and no filter can tell that noise from a real movement.

## Practice feels jerky, or a control does not react

- The pad cursor runs at ~30 Hz from the real inference thread. If it still stutters, the
  camera itself is slow: check the FPS tile and Performance → **Frame rate**, and try
  Eco/Balanced, or lower the camera resolution in Settings.
- Each control only reacts to the gesture it is for. Hovering must never fill a circle;
  a left-click needs a thumb + index pinch, the right-click tile a thumb + middle pinch,
  the double-click tile two quick pinches, the window panel a pinch held while moving,
  and the list the two-finger gesture.
- The score card shows which interaction has not been detected yet and what is missing.

## Drag keeps releasing

A drag now survives a dropped detection frame, a single frame that reads as an open
hand, and the small change in thumb-to-index gap that a wrist turn produces, so a pinch
that is really held stays held. It ends when you open your fingers clearly (about three
times the gap you pinched with), when the hand is out of frame for more than a third of
a second, or when input is released by Pause / the emergency hotkey. If your hand opens
on its own - for example because it turns edge-on to the camera - re-run Pinch
calibration so the thresholds match the pose it sees.

A drag also needs `drag_hold_ms` (300 ms default) *and* ~4% of palm travel first;
anything smaller stays a click. The travel is measured on the palm, so the finger
movement of the pinch itself can never start a drag, and the drag begins on the pixel
the pointer is pinned to rather than jumping to the fingertip.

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
