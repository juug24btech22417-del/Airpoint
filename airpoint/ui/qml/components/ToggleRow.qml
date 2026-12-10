import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls

RowLayout {
    id: row

    property string label: ""
    property string description: ""
    property bool checked: false
    property bool enabledControl: true
    signal toggled(bool value)

    Layout.fillWidth: true
    spacing: 12
    opacity: enabledControl ? 1.0 : 0.55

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

    Switch {
        checked: row.checked
        enabled: row.enabledControl
        Layout.alignment: Qt.AlignVCenter
        onToggled: row.toggled(checked)
        indicator: Rectangle {
            implicitWidth: 40
            implicitHeight: 22
            radius: 11
            color: parent.checked ? Theme.accent : Theme.cardAlt
            border.color: Theme.stroke
            Rectangle {
                x: parent.checked ? parent.width - width - 3 : 3
                y: 3
                width: 16
                height: 16
                radius: 8
                color: "#FFFFFF"
                Behavior on x { NumberAnimation { duration: Theme.animFast } }
            }
        }
        contentItem: Item { implicitWidth: 0; implicitHeight: 0 }
    }
}
