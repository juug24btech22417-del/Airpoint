import QtQuick
import Airpoint 1.0
import QtQuick.Layouts

Rectangle {
    id: tile

    property string label: ""
    property string value: "--"
    property string hint: ""
    property color tone: Theme.text

    radius: Theme.radiusSm
    color: Theme.cardAlt
    border.width: 1
    border.color: Theme.stroke
    implicitHeight: 74
    implicitWidth: 118
    Layout.fillWidth: true

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 12
        spacing: 2

        Text {
            text: tile.label
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
        Text {
            text: tile.value
            color: tile.tone
            font.pixelSize: Theme.fontLg
            font.weight: Font.DemiBold
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        Text {
            text: tile.hint
            color: Theme.muted
            font.pixelSize: 10
            visible: tile.hint !== ""
            elide: Text.ElideRight
            Layout.fillWidth: true
        }
    }
}
