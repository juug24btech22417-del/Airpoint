import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var snap: backend ? backend.snapshot : ({})

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Overview"
            subtitle: "Live state of the touchless layer. Nothing is injected until you enable it."

            ActionButton {

                label: page.snap.input_enabled ? "Disable input" : "Enable input"
                primary: !page.snap.input_enabled
                enabledControl: page.snap.state === "active"
                onClicked: page.snap.input_enabled ? page.backend.disableInput() : page.backend.enableInput()
            }
            ActionButton {

                label: "Pause"
                enabledControl: page.snap.state === "active"
                onClicked: page.backend.pauseTracking()
            }
            ActionButton {

                label: page.snap.state === "active" ? "Stop" : "Start tracking"
                danger: page.snap.state === "active"
                onClicked: page.snap.state === "active" ? page.backend.stopTracking() : page.backend.startTracking()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.gap

            // live preview: shrinks with the window instead of pushing the
            // metric tiles off the right edge
            Rectangle {
                Layout.preferredWidth: Math.min(430, Math.max(280, page.width * 0.42))
                Layout.minimumWidth: 240
                Layout.preferredHeight: 262
                radius: Theme.radius
                color: "#05070A"
                border.color: Theme.stroke
                border.width: 1
                clip: true

                Image {
                    anchors.fill: parent
                    fillMode: Image.PreserveAspectCrop
                    cache: false
                    asynchronous: true
                    source: page.snap.state === "active"
                        ? "image://airpoint/preview?" + page.backend.previewRevision : ""
                }

                Text {
                    anchors.centerIn: parent
                    visible: page.snap.state !== "active"
                    text: "Camera idle"
                    color: Theme.muted
                    font.pixelSize: Theme.fontSm
                }

                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.margins: 10
                    height: 22
                    width: camRow.implicitWidth + 20
                    radius: 11
                    color: "#0B0D12"
                    opacity: 0.9
                    RowLayout {
                        id: camRow
                        anchors.centerIn: parent
                        spacing: 6
                        Rectangle {
                            width: 7; height: 7; radius: 4
                            color: page.snap.camera_ok ? Theme.good : Theme.muted
                        }
                        Text {
                            text: page.snap.camera_ok ? "Camera live" : "Camera off"
                            color: "#D8DCE5"
                            font.pixelSize: 10
                        }
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.gap

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.gap
                    MetricTile {
                        Layout.minimumWidth: 84
                        label: "Tracking FPS"
                        value: (page.snap.fps || 0).toFixed(0)
                        hint: page.snap.state === "active" ? "measured" : "idle"
                        tone: page.snap.fps > 20 ? Theme.good : Theme.warn
                    }
                    MetricTile {
                        Layout.minimumWidth: 84
                        label: "Inference"
                        value: (page.snap.inference_ms || 0).toFixed(1) + " ms"
                        hint: "per frame"
                    }
                    MetricTile {
                        Layout.minimumWidth: 84
                        label: "Latency"
                        value: (page.snap.latency_ms || 0).toFixed(0) + " ms"
                        hint: "capture to result"
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.gap
                    MetricTile {
                        Layout.minimumWidth: 84
                        label: "Confidence"
                        value: Math.round((page.snap.confidence || 0) * 100) + "%"
                        tone: page.snap.confidence > 0.6 ? Theme.good : Theme.warn
                    }
                    MetricTile {
                        Layout.minimumWidth: 84
                        label: "CPU"
                        value: (page.snap.cpu_percent || 0).toFixed(0) + "%"
                    }
                    MetricTile {
                        Layout.minimumWidth: 84
                        label: "Memory"
                        value: (page.snap.memory_mb || 0).toFixed(0) + " MB"
                    }
                }
            }
        }

        SectionCard {

            title: "Signals"
            RowLayout {
                Layout.fillWidth: true
                spacing: 18
                Pill {

                    label: "Right hand"
                    tone: page.snap.right_hand ? Theme.good : Theme.muted
                    filled: page.snap.right_hand
                }
                Pill {

                    label: "Left hand"
                    tone: page.snap.left_hand ? Theme.good : Theme.muted
                    filled: page.snap.left_hand
                }
                Pill {

                    label: "Head"
                    tone: page.snap.head ? Theme.good : Theme.muted
                    filled: page.snap.head
                }
                Pill {

                    label: "Precision" + (page.snap.precision ? " on" : "")
                    tone: page.snap.precision ? Theme.accent : Theme.muted
                    filled: page.snap.precision
                }
                Item { Layout.fillWidth: true }
                Text {
                    text: page.snap.gesture ? page.snap.gesture.replace(/_/g, " ") : "No gesture"
                    color: page.snap.gesture ? Theme.accent : Theme.muted
                    font.pixelSize: Theme.fontSm
                    font.weight: Font.DemiBold
                }
            }
        }

        SectionCard {

            title: "Session"
            // Flow wraps the four facts instead of pushing the last one past the
            // card edge on a narrow window.
            Flow {
                Layout.fillWidth: true
                spacing: 24
                Column {
                    spacing: 2
                    Text { text: "Mode"; color: Theme.muted; font.pixelSize: Theme.fontXs }
                    Text { text: (page.snap.mode || "-").replace(/_/g, " "); color: Theme.text; font.pixelSize: Theme.fontSm }
                }
                Column {
                    spacing: 2
                    Text { text: "Profile"; color: Theme.muted; font.pixelSize: Theme.fontXs }
                    Text { text: page.snap.profile || "default"; color: Theme.text; font.pixelSize: Theme.fontSm }
                }
                Column {
                    spacing: 2
                    Text { text: "Cursor owner"; color: Theme.muted; font.pixelSize: Theme.fontXs }
                    Text { text: page.snap.owner || "none"; color: Theme.text; font.pixelSize: Theme.fontSm }
                }
                Column {
                    spacing: 2
                    Text { text: "Emergency hotkey"; color: Theme.muted; font.pixelSize: Theme.fontXs }
                    Text {
                        text: page.snap.hotkey_ok ? "Ctrl+Alt+Esc" : "unavailable - use Pause"
                        color: page.snap.hotkey_ok ? Theme.text : Theme.warn
                        font.pixelSize: Theme.fontSm
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 58
            radius: Theme.radius
            color: page.snap.input_enabled ? Qt.rgba(0.88, 0.29, 0.29, 0.12) : Theme.cardAlt
            border.color: page.snap.input_enabled ? Theme.bad : Theme.stroke
            RowLayout {
                anchors.fill: parent
                anchors.margins: 14
                spacing: 12
                Text {
                    text: page.snap.input_enabled ? "!" : "i"
                    color: page.snap.input_enabled ? Theme.bad : Theme.muted
                    font.pixelSize: Theme.fontLg
                    font.weight: Font.Bold
                }
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.WordWrap
                    text: page.snap.input_enabled
                        ? "Airpoint is controlling your pointer. Press Ctrl+Alt+Esc or click Pause at any time. Grab your physical mouse to take over instantly."
                        : "Input injection is off. Run Test & Verify to rehearse gestures safely before enabling control."
                    color: Theme.text
                    font.pixelSize: Theme.fontXs
                }
            }
        }
    }
}
