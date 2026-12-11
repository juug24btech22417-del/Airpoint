import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var snap: backend ? backend.snapshot : ({})
    readonly property var report: backend ? backend.verificationReport : ({})

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Test & Verify"
            subtitle: "Rehearse every gesture with zero system input, then enable control when the checklist is complete."

            ActionButton {

                label: page.snap.test_mode ? "Stop rehearsal" : "Start rehearsal"
                primary: !page.snap.test_mode
                onClicked: page.snap.test_mode ? page.backend.stopTest() : page.backend.startTest()
            }
            ActionButton {

                label: "Reset checklist"
                onClicked: page.backend.resetVerification()
            }
            ActionButton {

                label: "Enable control"
                enabledControl: page.report.ready === true
                onClicked: page.backend.enableInput()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.gap

            Rectangle {
                Layout.preferredWidth: Math.min(400, Math.max(260, page.width * 0.40))
                Layout.minimumWidth: 220
                Layout.preferredHeight: 250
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
                    source: page.snap.test_mode
                        ? "image://airpoint/preview?" + page.backend.previewRevision : ""
                }
                Text {
                    anchors.centerIn: parent
                    width: parent.width - 24
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    visible: !page.snap.test_mode
                    text: "Start a rehearsal to see the camera"
                    color: Theme.muted
                    font.pixelSize: Theme.fontSm
                }
                Text {
                    anchors.centerIn: parent
                    width: parent.width - 24
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    visible: page.snap.test_mode && page.snap.camera_ok !== true
                    text: "Camera is not running: "
                        + (page.snap.error || "waiting for the first frame...")
                    color: Theme.warn
                    font.pixelSize: Theme.fontSm
                }
                Text {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.margins: 10
                    visible: page.snap.test_mode && page.snap.camera_blank === true
                    text: "Camera is sending blank frames - check the lens cover or pick another camera in Settings."
                    color: Theme.warn
                    wrapMode: Text.WordWrap
                    font.pixelSize: Theme.fontSm
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Theme.gap

                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.gap
                    MetricTile {

                        label: "Readiness"
                        value: (page.report.score || 0) + "%"
                        tone: page.report.ready ? Theme.good : Theme.warn
                        hint: page.report.ready ? "all gestures seen" : "keep rehearsing"
                    }
                    MetricTile {

                        label: "Confidence"
                        value: Math.round((page.report.average_confidence || 0) * 100) + "%"
                    }
                    MetricTile {

                        label: "Frames"
                        value: (page.report.frames || 0)
                        hint: "rehearsal samples"
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.gap
                    MetricTile {

                        label: "Head yaw span"
                        value: (page.report.head_yaw_span || 0).toFixed(0) + "°"
                        hint: "tracked range"
                    }
                    MetricTile {

                        label: "Head pitch span"
                        value: (page.report.head_pitch_span || 0).toFixed(0) + "°"
                    }
                    MetricTile {

                        label: "Mode"
                        value: page.snap.test_mode ? "safe" : "idle"
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Theme.radius
                    color: Theme.cardAlt
                    border.color: Theme.stroke
                    implicitHeight: 80
                    Text {
                        anchors.fill: parent
                        anchors.margins: 14
                        wrapMode: Text.WordWrap
                        text: page.report.ready
                            ? "Everything required has been recognised at least once. You can enable control - press Ctrl+Alt+Esc to stop instantly."
                            : "Missing: " + (page.report.missing ? page.report.missing.join(", ").replace(/_/g, " ") : "start the rehearsal")
                        color: page.report.ready ? Theme.text : Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                }
            }
        }

        SectionCard {

            title: "Gesture checklist"
            subtitle: "Each row turns green only after that gesture has actually been recognised in this rehearsal."

            Repeater {
                model: page.report.items ? page.report.items : []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 10
                    Rectangle {
                        width: 18; height: 18; radius: 9
                        color: modelData.detected ? Qt.rgba(0.21, 0.78, 0.53, 0.2) : Theme.cardAlt
                        border.color: modelData.detected ? Theme.good : Theme.stroke
                        Text {
                            anchors.centerIn: parent
                            text: modelData.detected ? "✓" : ""
                            color: Theme.good
                            font.pixelSize: 11
                            font.weight: Font.Bold
                        }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        Text {
                            text: modelData.label
                            color: Theme.text
                            font.pixelSize: Theme.fontSm
                        }
                        Text {
                            text: modelData.hint
                            color: Theme.muted
                            font.pixelSize: 10
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                    Pill {

                        label: modelData.category
                        tone: Theme.categoryColor(modelData.category)
                    }
                    Text {
                        text: modelData.required ? "required" : "optional"
                        color: Theme.muted
                        font.pixelSize: 10
                        Layout.preferredWidth: 52
                        horizontalAlignment: Text.AlignRight
                    }
                }
            }
        }
    }
}
