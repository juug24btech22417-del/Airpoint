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
                enabledControl: (state.values && Object.keys(state.values).length > 0)
                onClicked: page.backend.calibrationApply()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.gap

            SectionCard {
                Layout.preferredWidth: 360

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
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.gap
                        Rectangle {
                            Layout.preferredWidth: 360
                            Layout.preferredHeight: 220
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
                                visible: !page.running
                                text: "Press Start calibration to see the camera"
                                color: Theme.muted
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
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            RowLayout {
                                spacing: 6
                                Rectangle {
                                    width: 10; height: 10; radius: 5
                                    color: page.state.left_hand ? Theme.good : Theme.cardAlt
                                }
                                Text {
                                    text: "Left hand seen: " + (page.state.left_hand ? "yes" : "no")
                                    color: page.state.left_hand ? Theme.text : Theme.muted
                                    font.pixelSize: Theme.fontXs
                                }
                            }
                            RowLayout {
                                spacing: 6
                                Rectangle {
                                    width: 10; height: 10; radius: 5
                                    color: page.state.right_hand ? Theme.good : Theme.cardAlt
                                }
                                Text {
                                    text: "Right hand seen: " + (page.state.right_hand ? "yes" : "no")
                                    color: page.state.right_hand ? Theme.text : Theme.muted
                                    font.pixelSize: Theme.fontXs
                                }
                            }
                            ToggleRow {
                                Layout.fillWidth: true
                                label: "Swap left / right hand"
                                description: "If Airpoint calls your right hand left, turn this on. The correct label depends on how your camera mirrors the image."
                                checked: page.state.swap_handedness === true
                                onToggled: (v) => page.backend.setSetting("tracking", "swap_handedness", v)
                            }
                            Text {
                                Layout.fillWidth: true
                                wrapMode: Text.WordWrap
                                text: page.running
                                    ? "Tracking state: " + (page.state.state || "unknown")
                                    : "Tracking is not running."
                                color: Theme.muted
                                font.pixelSize: Theme.fontXs
                            }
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
                        text: page.running
                            ? (page.current && page.current.message ? page.current.message
                                : "Waiting for tracking data...")
                            : "Tracking is not running. Press Start calibration."
                        color: Theme.muted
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
