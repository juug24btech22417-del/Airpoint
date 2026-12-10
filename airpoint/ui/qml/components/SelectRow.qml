import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls

RowLayout {
    id: row

    property string label: ""
    property string description: ""
    property var options: []
    property int currentIndex: 0
    property var values: []
    signal activated(int index)

    Layout.fillWidth: true
    spacing: 12

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 2
        Text { text: row.label; color: Theme.text; font.pixelSize: Theme.fontSm }
        Text {
            text: row.description
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            visible: row.description !== ""
        }
    }

    ComboBox {
        id: combo
        Layout.preferredWidth: 190
        model: row.options
        currentIndex: row.currentIndex
        onActivated: row.activated(index)
        background: Rectangle {
            radius: Theme.radiusSm
            color: Theme.cardAlt
            border.color: Theme.stroke
            border.width: 1
        }
        contentItem: Text {
            leftPadding: 10
            text: combo.displayText
            color: Theme.text
            font.pixelSize: Theme.fontSm
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
    }
}
