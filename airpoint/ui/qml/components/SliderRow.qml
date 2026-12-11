import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls

RowLayout {
    id: row

    property string label: ""
    property string description: ""
    property real value: 0
    property real from: 0
    property real to: 1
    property real stepSize: 0.01
    property string suffix: ""
    property bool enabledControl: true
    signal edited(real value)

    Layout.fillWidth: true
    spacing: 12
    opacity: enabledControl ? 1.0 : 0.5

        ColumnLayout {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        spacing: 2
        Text {
            text: row.label
            color: Theme.text
            font.pixelSize: Theme.fontSm
            Layout.fillWidth: true
            elide: Text.ElideRight
        }
        Text
        {
            text: row.description
            color: Theme.muted
            font.pixelSize: Theme.fontXs
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
            visible: row.description !== ""
        }
    }

    Slider {
        id: slider
        Layout.preferredWidth: 150
        Layout.minimumWidth: 90
        from: row.from
        to: row.to
        stepSize: row.stepSize
        value: row.value
        enabled: row.enabledControl
        onMoved: row.edited(value)
        background: Rectangle {
            x: 0
            y: slider.topPadding + slider.availableHeight / 2 - height / 2
            width: slider.availableWidth
            height: 3
            radius: 2
            color: Theme.cardAlt
            Rectangle {
                width: slider.visualPosition * parent.width
                height: parent.height
                radius: 2
                color: Theme.accent
            }
        }
        handle: Rectangle {
            x: slider.leftPadding + slider.visualPosition * (slider.availableWidth - width)
            y: slider.topPadding + slider.availableHeight / 2 - height / 2
            width: 14
            height: 14
            radius: 7
            color: "#FFFFFF"
            border.color: Theme.accent
            border.width: 2
        }
    }

    Text {
        text: Math.round(row.value * 100) / 100 + row.suffix
        color: Theme.muted
        font.pixelSize: Theme.fontXs
        Layout.preferredWidth: 52
        horizontalAlignment: Text.AlignRight
    }
}
