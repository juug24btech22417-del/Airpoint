# Accessibility guide

Airpoint is designed to be usable by people with very different abilities. Nothing here
claims medical benefit; it is a tool, and you should use whichever parts help.

## Multiple ways to do the same thing

| Need | Options |
|---|---|
| Move the pointer | Index finger, whole hand (relative mode), or head movement |
| Click | Thumb+index pinch, or dwell (head mode), or the on-screen keyboard's mouse keys |
| Right click | Thumb+middle pinch, or dwell on a modifier |
| Drag | Pinch, hold, move, release — no second gesture needed |
| Scroll | Two fingers, or dwell-free head movement over a scrollable area while scrolling with the secondary hand |
| Type | On-screen keyboard (gesture or mouse), or physical keyboard alongside Airpoint |
| Switch apps | Secondary-hand swipe, or Win+Tab shortcut bound to any gesture |
| Stop everything | Ctrl+Alt+Esc, tray menu, or grabbing the physical mouse |

## Reducing effort

- **Reduced movement mode**: raise cursor sensitivity so small hand movement covers the
  whole screen. Hand Control → Sensitivity.
- **Relative mode**: stops you needing to reach screen corners at all.
- **Precision mode**: thumb up toggles a slower pointer for small targets.
- **Dwell clicking**: no pinching at all when using head control.
- **One-handed mode**: a single hand does everything; secondary shortcuts are disabled.
- **Tremor stabilisation**: filters small involuntary movement before smoothing.
- **Larger targets**: Windows display scaling plus the large-text UI mode.

Set **Activation time** higher if gestures fire before you intend them; set
**Minimum confidence** higher in poor lighting.

## Interface accessibility

- Large text mode (scales every size token, not just headings).
- High contrast mode (raises stroke and muted-text contrast).
- Reduced motion (removes all animations).
- Keyboard-accessible settings: every control is a standard Qt Quick control, so tab,
  arrow keys, space and enter work throughout.
- Screen reader compatibility: Qt exposes accessible names for controls; windows use
  standard Qt widgets. QML text is selectable where it matters (the diagnostic report can
  be exported as Markdown instead).
- Optional audio cues on actions.

## Hands-free typing

Accessibility → **On-screen keyboard**. It supports letters, digits, punctuation,
shift, symbols layout, space, enter, backspace, delete, arrow navigation, home/end and a
local prefix word list. Keys are reachable by dwell or pinch.

## Fatigue

Calibration deliberately asks for a *comfortable* range rather than a large one, and no
step requires holding your arms up for more than a few seconds. If a step is
uncomfortable, skip it and return later; steps are independently recalibratable.

## When a gesture is hard to perform

Every gesture can be disabled, rebound to another action, or replaced by another
gesture. Facial gestures have alternatives (wink left, wink right, eyebrow, mouth, nod,
shake) because not every face can do every movement. If nothing fits, the head-only mode
plus dwell covers pointing and clicking without any hand or facial gesture.
