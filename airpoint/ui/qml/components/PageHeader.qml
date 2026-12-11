import QtQuick
import Airpoint 1.0
import QtQuick.Layouts

Item {
    id: header

    property string title: ""
    property string subtitle: ""
    default property alias actions: actionRow.data

    // Height follows the wrapped text so a long subtitle is never clipped.
    implicitHeight: Math.max(62, headerText.implicitHeight + 12)
    implicitWidth: 400
    Layout.fillWidth: true

    Column {
        id: headerText
        anchors.left: parent.left
        anchors.verticalCenter: parent.verticalCenter
        // Reserve room for the action buttons: the text column may never run
        // underneath them (that is what cut subtitles in half).
        width: Math.max(160, header.width - actionRow.width - 24)
        spacing: 3

        Text {
            width: parent.width
            text: header.title
            color: Theme.text
            font.pixelSize: Theme.fontXl
            font.weight: Font.DemiBold
            elide: Text.ElideRight
        }
        Text {
            width: parent.width
            text: header.subtitle
            color: Theme.muted
            font.pixelSize: Theme.fontSm
            wrapMode: Text.WordWrap
            visible: header.subtitle !== ""
        }
    }

    RowLayout {
        id: actionRow
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        spacing: 8
    }
}
