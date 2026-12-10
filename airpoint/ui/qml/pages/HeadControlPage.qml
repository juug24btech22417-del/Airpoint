import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var cfg: backend ? backend.settingsMap : ({})
    readonly property var head: cfg.head ? cfg.head : ({})
    readonly property var tracking: cfg.tracking ? cfg.tracking : ({})

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Head Control"
            subtitle: "Hands-free pointer movement using head orientation. This is head tracking, not eye tracking."
        }

        SectionCard {

            title: "Enable"
            ToggleRow {

                label: "Head tracking"
                description: "Loads the face model and estimates head pose. Requires the face model file."
                checked: page.head.enabled === true && page.tracking.enable_face === true
                onToggled: (v) => {
                    page.backend.setSetting("tracking", "enable_face", v)
                    page.backend.setSetting("head", "enabled", v)
                }
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Calibrate a neutral position first (Calibration → Neutral head pose). Without calibration the pointer will sit off-centre."
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
        }

        SectionCard {

            title: "Mapping"
            SelectRow {

                label: "Mode"
                description: "Absolute maps head angle to screen position. Relative moves by velocity - easier for small ranges."
                options: ["Absolute", "Relative"]
                currentIndex: page.head.mode === "relative" ? 1 : 0
                onActivated: (index) => page.backend.setSetting("head", "mode",
                    index === 0 ? "absolute" : "relative")
            }
            SliderRow {

                label: "Horizontal range"
                description: "Head yaw (degrees) that spans the screen."
                from: 8; to: 45; stepSize: 1
                value: page.head.yaw_range || 18
                suffix: "°"
                onEdited: (v) => page.backend.setSetting("head", "yaw_range", v)
            }
            SliderRow {

                label: "Vertical range"
                description: "Head pitch (degrees) that spans the screen."
                from: 6; to: 35; stepSize: 1
                value: page.head.pitch_range || 14
                suffix: "°"
                onEdited: (v) => page.backend.setSetting("head", "pitch_range", v)
            }
            SliderRow {

                label: "Dead zone"
                description: "Central band where the pointer stays still."
                from: 0; to: 0.3; stepSize: 0.01
                value: page.head.dead_zone || 0.07
                onEdited: (v) => page.backend.setSetting("head", "dead_zone", v)
            }
            SliderRow {

                label: "Sensitivity"
                from: 0.3; to: 2.5; stepSize: 0.05
                value: page.head.sensitivity || 1
                onEdited: (v) => page.backend.setSetting("head", "sensitivity", v)
            }
            SliderRow {

                label: "Smoothing"
                description: "Higher is steadier but laggier."
                from: 0; to: 0.8; stepSize: 0.02
                value: page.head.smoothing || 0.35
                onEdited: (v) => page.backend.setSetting("head", "smoothing", v)
            }
            ToggleRow {

                label: "Invert horizontal"
                checked: page.head.invert_x === true
                onToggled: (v) => page.backend.setSetting("head", "invert_x", v)
            }
            ToggleRow {

                label: "Invert vertical"
                checked: page.head.invert_y === true
                onToggled: (v) => page.backend.setSetting("head", "invert_y", v)
            }
            ToggleRow {

                label: "Automatic drift compensation"
                description: "Slowly re-centres while you hold still, so the pointer does not creep."
                checked: page.head.drift_compensation === true
                onToggled: (v) => page.backend.setSetting("head", "drift_compensation", v)
            }
        }

        SectionCard {

            title: "Clicking without hands"
            ToggleRow {

                label: "Dwell clicking"
                description: "Hold the pointer still to click."
                checked: page.head.dwell_enabled === true
                onToggled: (v) => page.backend.setSetting("head", "dwell_enabled", v)
            }
            SliderRow {

                label: "Dwell time"
                from: 400; to: 2500; stepSize: 50
                value: page.head.dwell_ms || 900
                suffix: " ms"
                onEdited: (v) => page.backend.setSetting("head", "dwell_ms", v)
            }
            SliderRow {

                label: "Dwell radius"
                description: "How far the pointer may drift and still count as still."
                from: 8; to: 80; stepSize: 2
                value: page.head.dwell_radius_px || 26
                suffix: " px"
                onEdited: (v) => page.backend.setSetting("head", "dwell_radius_px", v)
            }
        }
    }
}
