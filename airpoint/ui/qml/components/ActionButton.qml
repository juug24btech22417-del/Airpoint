import QtQuick
import Airpoint 1.0

Rectangle {
    id: button

    property string label: ""
    property bool primary: false
    property bool danger: false
    property bool compact: false
    property bool enabledControl: true
    signal clicked()

    implicitWidth: Math.max(compact ? 84 : 112, text.implicitWidth + 28)
    implicitHeight: compact ? 30 : Theme.rowHeight
    radius: Theme.radiusSm
    color: {
        if (!enabledControl) return Theme.cardAlt
        if (danger) return Theme.bad
        if (primary) return Theme.accent
        return "transparent"
    }
    border.width: primary || danger ? 0 : 1
    border.color: Theme.stroke
    opacity: enabledControl ? 1.0 : 0.5

    Text {
        id: text
        anchors.centerIn: parent
        text: button.label
        color: button.primary || button.danger ? "#FFFFFF" : Theme.text
        font.pixelSize: Theme.fontSm
        font.weight: Font.Medium
    }

    MouseArea {
        id: mouseArea
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        enabled: button.enabledControl
        onClicked: button.clicked()
    }

    Behavior on color { ColorAnimation { duration: Theme.animFast } }
    scale: mouseArea.pressed ? 0.98 : 1.0
}
