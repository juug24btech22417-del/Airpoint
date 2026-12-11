# Gesture reference

All thresholds are ratios of palm size, not pixels, so they behave the same on any
camera and at any distance. Everything below is configurable in **Gesture Studio**.

## Primary hand (right by default)

| Gesture | Default action | Notes |
|---|---|---|
| Point (index only) | Move cursor | Cursor anchor is the index tip. |
| Thumb + index pinch | Left click | The pinch must stay closed for 2 frames and for at least 90 ms before release counts as a click. Release within 320 ms = click. Hold and move = drag. Two pinches within 420 ms = double click. |
| Thumb + middle pinch | Right click | Separate detector, independent of the index. |
| Two fingers (index + middle) | Scroll | Axis-locked: vertical or horizontal, never diagonal jitter. |
| Open palm | Release / stop | Ends an active drag and stops cursor movement. |
| Closed fist | Pause cursor | Tracking continues; only movement stops. |
| Thumb up | Toggle precision | Slower, finer pointer movement. |

Cursor movement uses **absolute** mapping by default (calibrated region → screen) with
**relative** movement available for very large displays.

## Secondary hand (left by default)

| Gesture | Default action |
|---|---|
| Swipe left | Previous app (Alt+Shift+Tab) |
| Swipe right | Next app (Alt+Tab) |
| Swipe up | Task View (Win+Tab) |
| Swipe down | Show desktop (Win+D) |
| Wrist rotation | Volume step |
| Thumb + index pinch | Copy (configurable) |
| Closed fist | Lock the primary cursor until released |
| Open palm held 1.2 s | Airpoint command menu |

A swipe needs 13% of the frame of travel, a dominant axis, at least 0.22 units/s and a
600 ms cooldown. Slow repositioning never fires.

## Two hands

| Gesture | Action | Support |
|---|---|---|
| Pinch both + spread / close | Zoom (Ctrl + wheel) | Browsers, Office, image viewers, PDF readers that support Ctrl+wheel |
| Rotate both palms | Rotate (R / Alt+R) | Only where the application has such a shortcut; disabled in profiles that do not |
| Both fists + move | Move the active window | Uses `SetWindowPos`, works on ordinary windows |
| Both palms pushed up | Multitasking view | Win+Tab |

Rotation is not universal. Airpoint does not claim multitouch rotation in applications
that only accept a keyboard shortcut; those profiles disable the gesture.

## Head and face (optional)

| Gesture | Action | Default |
|---|---|---|
| Head movement | Cursor (absolute or relative) | Off |
| Dwell | Click after holding still | On, when head control is on |
| Deliberate nod | Configurable | Off |
| Deliberate shake | Configurable | Off |
| Left / right wink | Configurable | Off, and disabled until you turn it on |
| Eyebrow raise | Configurable | Off |
| Mouth open | Configurable | Off |

A wink requires one eye closed *and* the other clearly open (asymmetry ≥ 0.35), which
excludes normal blinking. Everything facial is off by default because misfires are
dangerous for someone using the computer all day.

## Which shortcuts each profile uses

- **Desktop / Explorer**: browse back/forward for swipes.
- **Chrome / Edge**: back/forward, media next for swipe up.
- **VS Code**: undo/redo on swipes, copy on secondary pinch, rotation disabled.
- **PowerPoint**: PageUp/PageDown for swipes (slide navigation), zoom/rotate disabled
  because the editor does not accept them.
- **PDF readers**: PageUp/PageDown.
- **Media players / Spotify**: play/pause on pinch, prev/next on swipes.
- **Image viewers**: Ctrl+/- for swipes.

Bindings are editable per profile from Gesture Studio, and conflicting bindings are
reported rather than silently double-firing.
