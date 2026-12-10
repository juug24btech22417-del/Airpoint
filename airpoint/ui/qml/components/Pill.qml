import QtQuick
import Airpoint 1.0
import QtQuick.Layouts

Rectangle {
    id: pill

    property string label: ""
    property color tone: Theme.muted
    property bool filled: false

    implicitWidth: content.implicitWidth + 18
    implicitHeight: 22
    radius: 11
    color: pill.filled ? Qt.rgba(pill.tone.r, pill.tone.g, pill.tone.b, 0.18) : "transparent"
    border.width: 1
    border.color: Qt.rgba(pill.tone.r, pill.tone.g, pill.tone.b, 0.45)

    RowLayout {
        id: content
        anchors.centerIn: parent
        spacing: 6
        Rectangle {
            width: 6
            height: 6
            radius: 3
            color: pill.tone
        }
        Text {
            text: pill.label
            color: pill.tone
            font.pixelSize: Theme.fontXs
            font.weight: Font.Medium
        }
    }
}
