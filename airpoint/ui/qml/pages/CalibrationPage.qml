import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var state: backend ? backend.calibrationState : ({})
    readonly property var steps: state.steps ? state.steps : []
    readonly property var current: (steps.length > 0 && state.index < steps.length)
        ? steps[state.index] : null
    readonly property bool running: state.calibrating === true
    readonly property var detail: state.detail ? state.detail : ({})
    readonly property var autoAdvance: state.auto_advance ? state.auto_advance : ({})
    readonly property bool dwellStep: !!page.current && page.current.id === "dwell"
    readonly property real dwellProgress: page.dwellStep && page.detail.kind === "dwell"
        ? Math.min(1, (page.detail.still || 0) / Math.max(1, page.detail.need || 18))
        : 0

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Calibration"
            subtitle: "Measure your own range, pinch and neutral pose. Every step waits for real evidence."

            ActionButton {

                label: page.running ? "Restart calibration" : "Start calibration"
                primary: !page.running
                onClicked: page.backend.startCalibration()
            }
            ActionButton {

                label: "Stop"
                visible: page.running
                onClicked: page.backend.stopCalibration()
            }
            ActionButton {

                label: "Apply values"
                enabledControl: !!state.values && Object.keys(state.values).length > 0
                onClicked: page.backend.calibrationApply()
            }
        }

        // Two columns on a wide window, one column when narrow. A fixed
        // side-by-side split is what pushed the right card past the page edge.
        GridLayout {
            Layout.fillWidth: true
            columns: page.width >= 820 ? 2 : 1
            columnSpacing: Theme.gap
            rowSpacing: Theme.gap

            SectionCard {
                Layout.preferredWidth: 300
                Layout.minimumWidth: 240
                Layout.maximumWidth: page.width >= 820 ? 340 : 100000

                title: "Steps"
                Repeater {
                    model: page.steps
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        implicitHeight: 34
                        radius: Theme.radiusSm
                        color: modelData.active ? Theme.accentSoft : "transparent"

                        RowLayout {
                            anchors.fill: parent
                            anchors.margins: 6
                            spacing: 8
                            Rectangle {
                                width: 16; height: 16; radius: 8
                                color: modelData.completed ? Qt.rgba(0.21, 0.78, 0.53, 0.25) : Theme.cardAlt
                                border.color: modelData.completed ? Theme.good : Theme.stroke
                                Text {
                                    anchors.centerIn: parent
                                    text: modelData.completed ? "✓" : (index + 1)
                                    color: modelData.completed ? Theme.good : Theme.muted
                                    font.pixelSize: 9
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: modelData.title
                                color: modelData.active ? Theme.text : Theme.muted
                                font.pixelSize: Theme.fontXs
                                elide: Text.ElideRight
                            }
                            Text {
                                text: modelData.skipped ? "skipped" : Math.round(modelData.progress * 100) + "%"
                                color: Theme.muted
                                font.pixelSize: 9
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            onClicked: page.backend.calibrationBack(index)
                        }
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.gap

                SectionCard {

                    title: "Live check"
                    subtitle: "This is the real detector, not a simulation. If hands or head do not appear here, tracking is not working."
                    // Stacked instead of side-by-side: the status text and the
                    // swap switch get the full card width and can never be cut off.
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Rectangle {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 210
                            radius: Theme.radiusSm
                            color: "#05070A"
                            border.color: Theme.stroke
                            border.width: 1
                            clip: true
                            Image {
                                anchors.fill: parent
                                fillMode: Image.PreserveAspectCrop
                                cache: false
                                asynchronous: true
                                source: page.running
                                    ? "image://airpoint/preview?" + page.backend.previewRevision : ""
                            }
                            Text {
                                anchors.centerIn: parent
                                width: parent.width - 24
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.WordWrap
                                visible: !page.running
                                text: "Press Start calibration to see the camera"
                                color: Theme.muted
                                font.pixelSize: Theme.fontXs
                            }
                            Text {
                                anchors.centerIn: parent
                                width: parent.width - 24
                                horizontalAlignment: Text.AlignHCenter
                                wrapMode: Text.WordWrap
                                visible: page.running && page.state.camera_ok !== true
                                text: "Camera is not running: "
                                    + (page.state.error || "waiting for the first frame...")
                                color: Theme.warn
                                font.pixelSize: Theme.fontXs
                            }
                            Text {
                                anchors.left: parent.left
                                anchors.right: parent.right
                                anchors.bottom: parent.bottom
                                anchors.margins: 8
                                visible: page.running && page.state.camera_blank === true
                                text: "Camera is sending blank frames - check the lens cover or pick another camera in Settings."
                                color: Theme.warn
                                wrapMode: Text.WordWrap
                                font.pixelSize: Theme.fontXs
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 8
                            Pill {
                                label: "Left hand: " + (page.state.left_hand ? "seen" : "not seen")
                                tone: page.state.left_hand ? Theme.good : Theme.muted
                                filled: page.state.left_hand === true
                            }
                            Pill {
                                label: "Right hand: " + (page.state.right_hand ? "seen" : "not seen")
                                tone: page.state.right_hand ? Theme.good : Theme.muted
                                filled: page.state.right_hand === true
                            }
                            Pill {
                                label: page.running
                                    ? "Tracking: " + (page.state.state || "unknown")
                                    : "Tracking: not running"
                                tone: page.running ? Theme.accent : Theme.muted
                            }
                        }
                        ToggleRow {
                            Layout.fillWidth: true
                            label: "Swap left / right hand"
                            description: "If Airpoint calls your right hand left, turn this on. The correct label depends on how your camera mirrors the image."
                            checked: page.state.swap_handedness === true
                            onToggled: (v) => page.backend.setSetting("tracking", "swap_handedness", v)
                        }
                    }
                }

                SectionCard {

                    title: page.current ? page.current.title : "Calibration"
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: page.current ? page.current.description : "Press Start calibration."
                        color: Theme.text
                        font.pixelSize: Theme.fontSm
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        visible: !!page.current && !!page.current.hint
                        text: page.current ? page.current.hint : ""
                        color: Theme.accent
                        font.pixelSize: Theme.fontXs
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: page.running
                            ? (page.current && page.current.message ? page.current.message
                                : "Waiting for tracking data...")
                            : "Tracking is not running. Press Start calibration."
                        color: page.current && page.current.completed ? Theme.good : Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        height: 6
                        radius: 3
                        color: Theme.cardAlt
                        Rectangle {
                            width: parent.width * (page.current ? page.current.progress : 0)
                            height: parent.height
                            radius: 3
                            color: Theme.accent
                        }
                    }
                    // Live pointer pad: shows where Airpoint's pointer really is
                    // while the step runs, with a target for the dwell step.
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 148
                        radius: Theme.radiusSm
                        color: "#080A0F"
                        border.width: 1
                        border.color: Theme.stroke
                        clip: true
                        visible: page.running

                        Text {
                            anchors.left: parent.left
                            anchors.top: parent.top
                            anchors.margins: 8
                            text: page.dwellStep
                                ? "Rest the dot inside the circle and stop moving your hand"
                                : "Live pointer - sweep it across the whole pad"
                            color: Theme.muted
                            font.pixelSize: 10
                        }

                        Rectangle {
                            anchors.centerIn: parent
                            width: 78
                            height: 78
                            radius: 39
                            color: "transparent"
                            border.width: 2
                            border.color: page.dwellProgress >= 1 ? Theme.good : Theme.accent
                            visible: page.dwellStep
                        }

                        Rectangle {
                            visible: page.state.pointer && page.state.pointer.active === true
                            width: 14
                            height: 14
                            radius: 7
                            color: Theme.accent
                            border.width: 2
                            border.color: "#FFFFFF"
                            x: Math.max(0, Math.min(parent.width - width,
                                parent.width * (page.state.pointer ? page.state.pointer.x : 0.5) - width / 2))
                            y: Math.max(0, Math.min(parent.height - height,
                                parent.height * (page.state.pointer ? page.state.pointer.y : 0.5) - height / 2))
                        }

                        Text {
                            visible: !page.state.pointer || page.state.pointer.active !== true
                            anchors.centerIn: parent
                            width: parent.width - 30
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.WordWrap
                            text: "No pointer yet - show your primary hand to the camera"
                            color: Theme.muted
                            font.pixelSize: Theme.fontXs
                        }

                        Rectangle {
                            visible: page.dwellStep
                            anchors.left: parent.left
                            anchors.right: parent.right
                            anchors.bottom: parent.bottom
                            anchors.margins: 8
                            height: 5
                            radius: 3
                            color: Theme.cardAlt
                            Rectangle {
                                width: parent.width * page.dwellProgress
                                height: parent.height
                                radius: 3
                                color: Theme.good
                            }
                        }
                    }

                    RowLayout {
                        spacing: 8
                        ActionButton {

                            label: "Next"
                            primary: true
                            enabledControl: page.current !== null
                                && (page.current.completed === true || page.current.skipped === true)
                            onClicked: page.backend.calibrationNext()
                        }
                        ActionButton {

                            label: "Back"
                            onClicked: page.backend.calibrationBack(-1)
                        }
                        ActionButton {

                            label: "Skip step"
                            onClicked: page.backend.calibrationSkip()
                        }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: page.autoAdvance.pending === true
                                ? "Advancing in " + page.autoAdvance.remaining.toFixed(1) + " s"
                                : ""
                            color: Theme.accent
                            font.pixelSize: Theme.fontXs
                        }
                    }
                }

                SectionCard {

                    title: "Measured values"
                    Repeater {
                        model: page.state.values ? Object.keys(page.state.values) : []
                        delegate: RowLayout {
                            required property var modelData
                            Layout.fillWidth: true
                            Text {
                                text: modelData.replace(/_/g, " ")
                                color: Theme.muted
                                font.pixelSize: Theme.fontXs
                                Layout.fillWidth: true
                            }
                            Text {
                                text: JSON.stringify(page.state.values[modelData])
                                color: Theme.text
                                font.pixelSize: Theme.fontXs
                            }
                        }
                    }
                    Text {
                        visible: !page.state.values || Object.keys(page.state.values).length === 0
                        text: "Nothing measured yet."
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                }
            }
        }
    }
}
