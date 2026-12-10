import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var cfg: backend ? backend.settingsMap : ({})
    readonly property var ui: cfg.ui ? cfg.ui : ({})
    readonly property var head: cfg.head ? cfg.head : ({})
    readonly property var gestures: cfg.gestures ? cfg.gestures : ({})
    readonly property var cursor: cfg.cursor ? cfg.cursor : ({})

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Accessibility"
            subtitle: "Multiple ways to do the same thing, because every body is different."

            ActionButton {

                label: page.backend && page.backend.keyboardVisible ? "Hide keyboard" : "On-screen keyboard"
                onClicked: page.backend.toggleKeyboard()
            }
        }

        SectionCard {

            title: "Interface"
            ToggleRow {

                label: "Large text"
                checked: ui.large_text === true
                onToggled: (v) => page.backend.setSetting("ui", "large_text", v)
            }
            ToggleRow {

                label: "High contrast"
                checked: ui.high_contrast === true
                onToggled: (v) => page.backend.setSetting("ui", "high_contrast", v)
            }
            ToggleRow {

                label: "Reduced motion"
                description: "Removes animations across the interface."
                checked: ui.reduced_motion === true
                onToggled: (v) => page.backend.setSetting("ui", "reduced_motion", v)
            }
            ToggleRow {

                label: "Audio feedback"
                description: "Short tones when an action fires."
                checked: ui.audio_feedback === true
                onToggled: (v) => page.backend.setSetting("ui", "audio_feedback", v)
            }
        }

        SectionCard {

            title: "Alternative controls"
            ToggleRow {

                label: "Left-handed mode"
                description: "The left hand moves the cursor; the right hand controls the system."
                checked: gestures.primary_hand === "Left"
                onToggled: (v) => page.backend.setSetting("gestures", "primary_hand",
                    v ? "Left" : "Right")
            }
            ToggleRow {

                label: "One-handed mode"
                description: "Use a single hand only; secondary shortcuts are disabled."
                checked: cfg.interaction_mode === "right_hand" || cfg.interaction_mode === "left_hand"
                onToggled: (v) => page.backend.setMode(
                    v ? (gestures.primary_hand === "Left" ? "left_hand" : "right_hand")
                      : "dual_hand")
            }
            ToggleRow {

                label: "Dwell clicking"
                description: "Hands-free clicking for head control."
                checked: head.dwell_enabled === true
                onToggled: (v) => page.backend.setSetting("head", "dwell_enabled", v)
            }
            SliderRow {

                label: "Dwell time"
                from: 400; to: 2500; stepSize: 50
                value: head.dwell_ms || 900
                suffix: " ms"
                onEdited: (v) => page.backend.setSetting("head", "dwell_ms", v)
            }
            SliderRow {

                label: "Tremor stabilisation"
                description: "Filters small involuntary movement before smoothing."
                from: 0; to: 0.02; stepSize: 0.001
                value: cursor.tremor_reduction || 0
                onEdited: (v) => page.backend.setSetting("cursor", "tremor_reduction", v)
            }
            SliderRow {

                label: "Reduced movement mode"
                description: "Lower sensitivity means less hand travel for the same effect."
                from: 0.3; to: 3.0; stepSize: 0.05
                value: cursor.sensitivity || 1
                onEdited: (v) => page.backend.setSetting("cursor", "sensitivity", v)
            }
        }

        SectionCard {

            title: "Gesture confidence"
            SliderRow {

                label: "Minimum confidence"
                description: "Gestures below this confidence are ignored entirely."
                from: 0.2; to: 0.9; stepSize: 0.05
                value: gestures.confidence_min || 0.45
                onEdited: (v) => page.backend.setSetting("gestures", "confidence_min", v)
            }
            SliderRow {

                label: "Activation time"
                description: "How long a gesture must be held before it fires."
                from: 0.5; to: 3.0; stepSize: 0.1
                value: gestures.activation_scale || 1
                suffix: "x"
                onEdited: (v) => page.backend.setSetting("gestures", "activation_scale", v)
            }
        }
    }
}
