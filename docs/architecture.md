# Architecture

## One paragraph

A camera thread fills a **single-slot mailbox** with the newest frame. A separate
inference thread takes whatever is in that slot, runs MediaPipe, and hands a
`TrackingFrame` to the **engine**, which asks the **recognizer** for gesture intent,
arbitrates cursor ownership, and routes actions through an **input guard** that is the
only object allowed to touch the OS. The Qt UI never participates in that path: it polls
immutable snapshots.

```
camera thread ──► LatestFrameSlot ──► inference thread ──► AirpointEngine._on_frame
                                                              │
                    ┌─────────────────────────────────────────┼───────────────────────┐
                    ▼                     ▼                   ▼                       ▼
             GestureRecognizer      InputFusion        CursorController        ActionExecutor
                    │                     │                   │                       │
                    └─────────── events ──┴───────────────────┴──────► InputGuard ──► SendInput
                                                                          ▲
                                                    Watchdog / EmergencyStop ┘
```

## Why these boundaries

| Boundary | Reason |
|---|---|
| `LatestFrameSlot` | Bounded memory (one frame), zero queue latency. If inference is slow, stale frames are *counted and dropped*, never buffered. |
| `TrackingResult` (plain dataclass) | The whole gesture/cursor layer is testable with synthetic landmarks — no MediaPipe, no camera, no OS. |
| `InputGuard` | Exactly one place injects input, so emergency stop and release-on-failure can be exhaustive instead of best-effort. |
| Context-property `backend` | QML never calls the engine directly; one Qt object owns the marshalling. |
| Command lock in the engine | UI thread mutates config; inference thread reads it. All public mutators take `_cmd_lock`. |

## Modules

- `airpoint/core` — types, event bus, camera worker, inference worker, lifecycle state machine.
- `airpoint/tracking` — MediaPipe wrappers, model assets, palm-normalized geometry, hand identity, head pose.
- `airpoint/gestures` — static/dynamic/dual/facial detectors, state machines, recognizer, action executor, gesture catalogue.
- `airpoint/cursor` — One Euro + Kalman filters, acceleration, screen mapping, controller, ownership arbiter.
- `airpoint/safety` — input guard, watchdog, emergency stop wiring.
- `airpoint/system` — SendInput backend, monitors, window manager, hotkeys, foreground app, startup entry.
- `airpoint/calibration` — verification session (Test & Verify) and the calibration wizard.
- `airpoint/profiles` — application profiles and profile manager.
- `airpoint/storage` — SQLite settings/calibration/profile store.
- `airpoint/accessibility` — dwell clicker, virtual keyboard, word suggestions, audio cues.
- `airpoint/diagnostics` — resource sampling and the diagnostic report.
- `airpoint/ui` — Qt backend object, QML tree, tray.

## Coordinate spaces (the part that causes bugs)

1. **Camera normalized** `(x, y) ∈ [0,1]`: MediaPipe output on a mirrored frame.
   Because `x` is divided by frame width and `y` by height, distances are anisotropic —
   always multiply `x` by the aspect ratio before measuring. `compute_metrics` does this,
   which is why a pinch is the same ratio at 4:3 and 16:9.
2. **Calibrated region**: a sub-rectangle of camera space mapped to the screen edges, so
   users do not have to push their hand out of frame.
3. **Screen normalized** `(0..1)`: used by head control, which is already an absolute
   position.
4. **Virtual-desktop pixels**: physical pixels across all monitors, which may start at a
   negative coordinate. The process opts into per-monitor DPI awareness so Windows does
   not hand back logical coordinates.

## Gesture timing

Every gesture is a channel: `IDLE → ARMING → ACTIVE → RELEASING → IDLE` with
`activation_ms`, `release_ms`, `cooldown_ms` and `confidence_min`. Clicks are produced by
a separate `ClickIntent` that observes pinch press/release and decides between click,
double click and drag. That split is what stops a held pinch from spamming clicks.

## Threading rules

- Camera and inference threads are daemons; `stop()` sets an event and joins with a timeout.
- Never name a `threading.Event` attribute `_stop` on a `Thread` subclass — it shadows
  `Thread._stop()` and breaks `join()`. (This cost a real bug; there are now comments.)
- Bus listeners are isolated: an exception in a UI listener cannot break input handling.
- The watchdog marks the engine paused and releases input if frames stop arriving.

## Persistence

One SQLite file (`%LOCALAPPDATA%\Airpoint\airpoint.db`, WAL mode, one connection behind
a re-entrant lock): `settings` (JSON blob), `calibration` (per profile), `gesture_profiles`,
`app_profiles`, `meta`. Export/import is a plain JSON dump, and `wipe()` clears every table.

## Extension points

- **New gesture**: add a `GestureSpec` in `gestures/defs.py`, detect it in
  `gestures/recognizer.py`, and it appears in Gesture Studio automatically.
- **New action**: add an entry to `ACTION_LIBRARY`; the executor already understands
  `key`, `mouse`, `scroll`, `window` and `command` kinds.
- **New application profile**: add to `DEFAULT_PROFILES`.
- **New tracking backend**: implement the `TrackingBackend` protocol (`available`,
  `error`, `load`, `process`, `close`) and pass it through `EngineDeps.backend_factory`.
