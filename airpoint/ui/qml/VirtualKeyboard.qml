import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Window
import QtQuick.Controls

Window {
    id: keypad
    property var backend

    property var state: backend ? backend.keyboardState : ({})

    width: 760
    height: 400
    flags: Qt.Window | Qt.WindowStaysOnTopHint
    title: "Airpoint Keyboard"
    color: Theme.card

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 10

        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 84
            radius: Theme.radiusSm
            color: Theme.cardAlt
            border.color: Theme.stroke
            Text {
                anchors.fill: parent
                anchors.margins: 10
                text: keypad.state.text ? keypad.state.text : "Type with gestures - click or pinch keys"
                color: keypad.state.text ? Theme.text : Theme.muted
                font.pixelSize: Theme.fontMd
                wrapMode: Text.Wrap
                verticalAlignment: Text.AlignTop
                clip: true
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: keypad.state.suggestions || []
                delegate: Rectangle {
                    required property var modelData
                    implicitWidth: Math.max(70, label.implicitWidth + 20)
                    implicitHeight: 30
                    radius: Theme.radiusSm
                    color: Theme.accentSoft
                    Text {
                        id: label
                        anchors.centerIn: parent
                        text: modelData
                        color: Theme.text
                        font.pixelSize: Theme.fontSm
                    }
                    MouseArea {
                        anchors.fill: parent
                        cursorShape: Qt.PointingHandCursor
                        onClicked: keypad.backend.keypadSuggestion(modelData)
                    }
                }
            }
            Item { Layout.fillWidth: true }
            Rectangle {
                implicitWidth: 96; implicitHeight: 30; radius: Theme.radiusSm
                color: "transparent"; border.color: Theme.stroke
                Text { anchors.centerIn: parent; text: "Clear"; color: Theme.text; font.pixelSize: Theme.fontSm }
                MouseArea { anchors.fill: parent; onClicked: keypad.backend.keypadClear() }
            }
            Rectangle {
                implicitWidth: 96; implicitHeight: 30; radius: Theme.radiusSm
                color: Theme.accent
                Text { anchors.centerIn: parent; text: "Send"; color: "#fff"; font.pixelSize: Theme.fontSm }
                MouseArea { anchors.fill: parent; onClicked: keypad.backend.keypadSend() }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 6
            Repeater {
                model: keypad.state.rows || []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    spacing: 6
                    Repeater {
                        model: modelData
                        delegate: Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            radius: Theme.radiusSm
                            color: {
                                if (modelData === "shift" || modelData === "sym" || modelData === "abc") return Theme.accentSoft
                                if (modelData === "enter" || modelData === "backspace") return Theme.cardAlt
                                return Theme.card
                            }
                            border.color: Theme.stroke
                            border.width: 1
                            Text {
                                anchors.centerIn: parent
                                text: modelData.length > 1
                                    ? (modelData === "backspace" ? "⌫" : modelData === "shift" ? "⇧"
                                       : modelData === "space" ? "space" : modelData)
                                    : modelData
                                color: Theme.text
                                font.pixelSize: modelData.length > 1 ? Theme.fontXs : Theme.fontSm
                            }
                            MouseArea {
                                anchors.fill: parent
                                cursorShape: Qt.PointingHandCursor
                                onClicked: keypad.backend.keypadPress(modelData)
                            }
                        }
                    }
                }
            }
        }
    }
}
