import QtQuick
import Airpoint 1.0
import QtQuick.Layouts

Item {
    id: header

    property string title: ""
    property string subtitle: ""
    default property alias actions: actionRow.data

    implicitHeight: 62
    implicitWidth: 400
    Layout.fillWidth: true

    Column {
        anchors.left: parent.left
        anchors.top: parent.top
        spacing: 3
        Text {
            text: header.title
            color: Theme.text
            font.pixelSize: Theme.fontXl
            font.weight: Font.DemiBold
        }
        Text {
            text: header.subtitle
            color: Theme.muted
            font.pixelSize: Theme.fontSm
        }
    }

    RowLayout {
        id: actionRow
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
    }
}
