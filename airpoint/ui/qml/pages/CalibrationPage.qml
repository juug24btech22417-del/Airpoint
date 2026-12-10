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

                label: "Start calibration"
                primary: true
                onClicked: page.backend.startCalibration()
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

                    title: page.steps.length > 0 && page.steps[state.index]
                        ? page.steps[state.index].title : "Calibration"
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: page.steps.length > 0 && page.steps[state.index]
                            ? page.steps[state.index].description : "Press Start calibration."
                        color: Theme.text
                        font.pixelSize: Theme.fontSm
                    }
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: page.steps.length > 0 && page.steps[state.index]
                            ? (page.steps[state.index].message || "Waiting for tracking data...") : ""
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        height: 6
                        radius: 3
                        color: Theme.cardAlt
                        Rectangle {
                            width: parent.width * (page.steps.length > 0 && page.steps[state.index]
                                ? page.steps[state.index].progress : 0)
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
                            enabledControl: page.steps.length > 0 && page.steps[state.index]
                                && page.steps[state.index].progress >= 1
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
