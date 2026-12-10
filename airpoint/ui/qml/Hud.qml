import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Window

Window {
    id: hud
    property var backend

    property var snap: backend ? backend.snapshot : ({})

    width: 232
    height: body.implicitHeight + 26
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
           | (backend && backend.settingsMap.ui && backend.settingsMap.ui.hud_click_through
              ? Qt.WindowTransparentForInput : 0)
    color: "transparent"

    Rectangle {
        id: card
        anchors.fill: parent
        radius: 16
        color: "#12151C"
        opacity: backend && backend.settingsMap.ui ? backend.settingsMap.ui.hud_opacity : 0.88
        border.width: 1
        border.color: "#252B38"

        MouseArea {
            anchors.fill: parent
            acceptedButtons: Qt.LeftButton
            property point pressPos
            onPressed: (mouse) => pressPos = Qt.point(mouse.x, mouse.y)
            onPositionChanged: (mouse) => {
                if (pressed) {
                    hud.x += mouse.x - pressPos.x
                    hud.y += mouse.y - pressPos.y
                }
            }
        }

        ColumnLayout {
            id: body
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 13
            spacing: 8
            z: -1

            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Rectangle {
                    width: 7; height: 7; radius: 4
                    color: hud.snap.input_enabled ? Theme.good
                         : hud.snap.state === "active" ? Theme.warn : Theme.muted
                }
                Text {
                    text: hud.snap.input_enabled ? "Airpoint active" : "Airpoint idle"
                    color: "#F2F4F8"
                    font.pixelSize: Theme.fontXs
                    font.weight: Font.DemiBold
                    Layout.fillWidth: true
                }
                Text {
                    text: hud.snap.precision ? "PRECISE" : ""
                    color: Theme.accent
                    font.pixelSize: 9
                    font.weight: Font.Bold
                    visible: hud.snap.precision === true
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Text {
                    text: "Owner"
                    color: "#7E8698"
                    font.pixelSize: 10
                    Layout.fillWidth: true
                }
                Text {
                    text: hud.snap.owner || "none"
                    color: "#D6DAE3"
                    font.pixelSize: 10
                }
            }

            Text {
                text: hud.snap.gesture ? hud.snap.gesture.replace(/_/g, " ") : "no gesture"
                color: hud.snap.gesture ? Theme.accent : "#7E8698"
                font.pixelSize: Theme.fontSm
                font.weight: hud.snap.gesture ? Font.DemiBold : Font.Normal
                Layout.fillWidth: true
                elide: Text.ElideRight
            }

            // confidence bar
            Rectangle {
                Layout.fillWidth: true
                height: 4
                radius: 2
                color: "#222836"
                Rectangle {
                    width: parent.width * Math.max(0, Math.min(1, hud.snap.confidence || 0))
                    height: parent.height
                    radius: 2
                    color: (hud.snap.confidence || 0) > 0.6 ? Theme.good : Theme.warn
                    Behavior on width { NumberAnimation { duration: 120 } }
                }
            }

            // dwell ring
            Item {
                Layout.fillWidth: true
                height: 6
                visible: (hud.snap.dwell_progress || 0) > 0.01
                Rectangle {
                    anchors.fill: parent
                    radius: 3
                    color: "#222836"
                    Rectangle {
                        width: parent.width * (hud.snap.dwell_progress || 0)
                        height: parent.height
                        radius: 3
                        color: Theme.accent
                    }
                }
            }
        }
    }
}
