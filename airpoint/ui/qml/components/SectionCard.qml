import QtQuick
import Airpoint 1.0
import QtQuick.Layouts

Rectangle {
    id: card

    property string title: ""
    property string subtitle: ""
    property color accentColor: "transparent"
    default property alias content: body.data

    radius: Theme.radius
    color: Theme.card
    border.width: 1
    border.color: Theme.stroke
    implicitHeight: layout.implicitHeight + Theme.pad * 2
    implicitWidth: 320
    Layout.fillWidth: true

    ColumnLayout {
        id: layout
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: Theme.pad
        spacing: 8

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: card.title !== ""
            Rectangle {
                width: 3
                height: 16
                radius: 2
                color: card.accentColor === "transparent" ? Theme.accent : card.accentColor
                visible: card.accentColor !== "transparent" || true
            }
            Text {
                text: card.title
                color: Theme.text
                font.pixelSize: Theme.fontMd
                font.weight: Font.DemiBold
                Layout.fillWidth: true
            }
        }
        Text {
            text: card.subtitle
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            visible: card.subtitle !== ""
        }
        ColumnLayout {
            id: body
            Layout.fillWidth: true
            spacing: 8
        }
    }
}
