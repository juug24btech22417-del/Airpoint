import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var snap: backend ? backend.snapshot : ({})
    readonly property var cfg: backend ? backend.settingsMap : ({})
    readonly property var safety: cfg.safety ? cfg.safety : ({})
    readonly property var head: cfg.head ? cfg.head : ({})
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
            title: "Hybrid Control"
            subtitle: "One pointer, several sources. Airpoint arbitrates so nothing fights for the cursor."
        }

        SectionCard {

            title: "Interaction mode"
            SelectRow {

                label: "Active mode"
                description: "Only the chosen sources may move the pointer."
                options: ["Right hand only", "Left hand only", "Dual hand", "Head only", "Head + hand hybrid", "Custom"]
                currentIndex: {
                    var modes = ["right_hand", "left_hand", "dual_hand", "head", "hybrid", "custom"]
                    var i = modes.indexOf(snap.mode)
                    return i < 0 ? 2 : i
                }
                onActivated: (index) => {
                    var modes = ["right_hand", "left_hand", "dual_hand", "head", "hybrid", "custom"]
                    page.backend.setMode(modes[index])
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 12
                Pill {

                    label: "Owner: " + (snap.owner || "none")
                    tone: snap.owner === "hand" ? Theme.accent
                        : snap.owner === "head" ? Theme.good
                        : snap.owner === "physical" ? Theme.warn : Theme.muted
                    filled: true
                }
                Pill {

                    label: "Hand " + (snap.right_hand || snap.left_hand ? "detected" : "none")
                    tone: (snap.right_hand || snap.left_hand) ? Theme.good : Theme.muted
                }
                Pill {

                    label: "Head " + (snap.head ? "detected" : "none")
                    tone: snap.head ? Theme.good : Theme.muted
                }
                Item { Layout.fillWidth: true }
            }
        }

        SectionCard {

            title: "Arbitration"
            ToggleRow {

                label: "Physical mouse override"
                description: "Move the real mouse and Airpoint yields instantly, releasing any held button."
                checked: safety.physical_mouse_override === true
                onToggled: (v) => page.backend.setSetting("safety", "physical_mouse_override", v)
            }
            SliderRow {

                label: "Override hold time"
                description: "How long after your last physical movement virtual input stays suppressed."
                from: 100; to: 2000; stepSize: 50
                value: safety.physical_override_ms || 600
                suffix: " ms"
                onEdited: (v) => page.backend.setSetting("safety", "physical_override_ms", v)
            }
            ToggleRow {

                label: "Start with input disabled"
                description: "Recommended. Airpoint always starts safe and needs an explicit enable."
                checked: safety.start_inactive === true
                onToggled: (v) => page.backend.setSetting("safety", "start_inactive", v)
            }
        }

        SectionCard {

            title: "Precision"
            SliderRow {

                label: "Precision factor"
                description: "Show thumb up to toggle precision mode for fine targeting."
                from: 0.15; to: 1.0; stepSize: 0.05
                value: cursor.precision_factor || 0.45
                onEdited: (v) => page.backend.setSetting("cursor", "precision_factor", v)
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Transitions are smoothed: when ownership changes, the pointer resets its filter instead of jumping. A real mouse always wins while it is moving."
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
        }
    }
}
