import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var cfg: backend ? backend.settingsMap : ({})
    readonly property var cursor: cfg.cursor ? cfg.cursor : ({})
    readonly property var gestures: cfg.gestures ? cfg.gestures : ({})

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Hand Control"
            subtitle: "Pointer, clicking and scrolling behaviour for the primary hand."
        }

        SectionCard {

            title: "Primary hand"
            SelectRow {

                label: "Which hand moves the cursor"
                description: "The other hand controls system shortcuts."
                options: ["Right", "Left"]
                currentIndex: page.gestures.primary_hand === "Left" ? 1 : 0
                onActivated: (index) => page.backend.setSetting("gestures", "primary_hand",
                    index === 0 ? "Right" : "Left")
            }
            SelectRow {

                label: "Movement mode"
                description: "Absolute maps your hand region to the screen. Relative lets small hand movements cover large displays."
                options: ["Absolute", "Relative"]
                currentIndex: page.cursor.mode === "relative" ? 1 : 0
                onActivated: (index) => page.backend.setSetting("cursor", "mode",
                    index === 0 ? "absolute" : "relative")
            }
            SelectRow {

                label: "Target display"
                description: "Restrict the pointer to one monitor, or span every display."
                options: {
                    var opts = ["All displays"]
                    var mons = page.backend.monitors
                    for (var i = 0; i < mons.length; i++) {
                        opts.push(mons[i].name + " (" + mons[i].width + "x" + mons[i].height + ")")
                    }
                    return opts
                }
                currentIndex: page.cursor.monitor_target === null || page.cursor.monitor_target === undefined
                    ? 0 : page.cursor.monitor_target + 1
                onActivated: (index) => page.backend.setSetting("cursor", "monitor_target",
                    index === 0 ? -1 : index - 1)
            }
        }

        SectionCard {

            title: "Cursor feel"
            SliderRow {

                label: "Sensitivity"
                description: "Overall pointer gain."
                from: 0.3; to: 3.0; stepSize: 0.05
                value: page.cursor.sensitivity || 1
                onEdited: (v) => page.backend.setSetting("cursor", "sensitivity", v)
            }
            SliderRow {

                label: "Smoothing baseline"
                description: "Lower is smoother at rest but adds a little lag."
                from: 0.4; to: 3.0; stepSize: 0.05
                value: page.cursor.min_cutoff || 1.1
                onEdited: (v) => page.backend.setSetting("cursor", "min_cutoff", v)
            }
            SliderRow {

                label: "Responsiveness (beta)"
                description: "Higher follows fast movements with less lag."
                from: 0; to: 0.25; stepSize: 0.005
                value: page.cursor.beta || 0.045
                onEdited: (v) => page.backend.setSetting("cursor", "beta", v)
            }
            SliderRow {

                label: "Tremor threshold"
                description: "Ignores jitter below this normalized distance. 0 disables."
                from: 0; to: 0.02; stepSize: 0.001
                value: page.cursor.tremor_reduction || 0
                onEdited: (v) => page.backend.setSetting("cursor", "tremor_reduction", v)
            }
            SliderRow {

                label: "Acceleration"
                description: "Extra gain during fast deliberate movement."
                from: 0; to: 2.0; stepSize: 0.05
                value: page.cursor.acceleration || 0
                onEdited: (v) => page.backend.setSetting("cursor", "acceleration", v)
            }
            SliderRow {

                label: "Prediction"
                description: "Leads the pointer slightly. 0 is safest."
                from: 0; to: 40; stepSize: 1
                value: page.cursor.prediction_ms || 0
                suffix: " ms"
                onEdited: (v) => page.backend.setSetting("cursor", "prediction_ms", v)
            }
            SliderRow {

                label: "Precision factor"
                description: "Sensitivity multiplier while precision mode is on (thumb up)."
                from: 0.15; to: 1.0; stepSize: 0.05
                value: page.cursor.precision_factor || 0.45
                onEdited: (v) => page.backend.setSetting("cursor", "precision_factor", v)
            }
            ToggleRow {

                label: "Kalman stabilisation (second stage)"
                description: "Extra smoothing on top of One Euro. Costs a little latency."
                checked: page.cursor.use_kalman === true
                onToggled: (v) => page.backend.setSetting("cursor", "use_kalman", v)
            }
        }

        SectionCard {

            title: "Click & drag"
            SliderRow {

                label: "Pinch close threshold"
                description: "Ratio of thumb-index gap to palm size that counts as closed. Kept at or below 0.34 so a resting hand cannot click."
                from: 0.06; to: 0.34; stepSize: 0.01
                value: page.gestures.pinch_close || 0.30
                onEdited: (v) => page.backend.setSetting("gestures", "pinch_close", v)
            }
            SliderRow {

                label: "Pinch release threshold"
                description: "Must rise above this to release (prevents double clicks). At least 0.12 above the close threshold."
                from: 0.30; to: 0.80; stepSize: 0.01
                value: page.gestures.pinch_open || 0.48
                onEdited: (v) => page.backend.setSetting("gestures", "pinch_open", v)
            }
            SliderRow {

                label: "Drag hold time"
                description: "Hold a pinch this long while moving to start a drag."
                from: 120; to: 700; stepSize: 10
                value: page.gestures.drag_hold_ms || 260
                suffix: " ms"
                onEdited: (v) => page.backend.setSetting("gestures", "drag_hold_ms", v)
            }
            SliderRow {

                label: "Double-click window"
                description: "Two pinches closer than this are a double click. Keep it at or below Windows' own double-click time (500 ms by default)."
                from: 450; to: 1000; stepSize: 10
                value: page.gestures.double_click_ms || 500
                suffix: " ms"
                onEdited: (v) => page.backend.setSetting("gestures", "double_click_ms", v)
            }
            SliderRow {

                label: "Scroll gain"
                description: "Scroll speed for the two-finger gesture."
                from: 1; to: 16; stepSize: 0.5
                value: page.gestures.scroll_gain || 6
                onEdited: (v) => page.backend.setSetting("gestures", "scroll_gain", v)
            }
        }
    }
}
