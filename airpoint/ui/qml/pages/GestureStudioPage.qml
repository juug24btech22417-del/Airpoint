import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var rows: backend ? backend.gestures : []
    readonly property var library: backend ? backend.actionLibrary : []

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    function actionIndex(key) {
        for (var i = 0; i < library.length; i++) {
            if (library[i].key === key) return i
        }
        return 0
    }

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Gesture Studio"
            subtitle: "Enable gestures, rebind actions and watch live detection. Test actions without executing them."

            ActionButton {

                label: "Reset defaults"
                onClicked: page.backend.gestureResetDefaults()
            }
        }

        SectionCard {

            title: "Bindings"
            subtitle: "The dot shows live detection from the camera. Changes apply immediately."
            Repeater {
                model: page.rows
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 10

                    Rectangle {
                        width: 8; height: 8; radius: 4
                        color: modelData.detected ? Theme.good : Theme.stroke
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        spacing: 1
                        Text {
                            text: modelData.label
                            color: Theme.text
                            font.pixelSize: Theme.fontSm
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }
                        Text {
                            text: modelData.id + " · " + modelData.category + " · " + modelData.hand
                            color: Theme.muted
                            font.pixelSize: 10
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                        }
                    }
                    ComboBox {
                        Layout.preferredWidth: 170
                        Layout.minimumWidth: 104
                        model: page.library.map(function (a) { return a.label })
                        currentIndex: page.actionIndex(modelData.actionKey)
                        onActivated: (index) => page.backend.gestureSetAction(
                            modelData.id, page.library[index].key)
                        background: Rectangle {
                            radius: Theme.radiusSm
                            color: Theme.cardAlt
                            border.color: Theme.stroke
                        }
                        contentItem: Text {
                            leftPadding: 9
                            text: parent.displayText
                            color: Theme.text
                            font.pixelSize: Theme.fontXs
                            verticalAlignment: Text.AlignVCenter
                            elide: Text.ElideRight
                        }
                    }
                    ActionButton {

                        label: "Test"
                        compact: true
                        onClicked: page.backend.gestureTest(modelData.id, modelData.actionKey)
                    }
                    Switch {
                        checked: modelData.enabled
                        onToggled: page.backend.gestureSetEnabled(modelData.id, checked)
                    }
                }
            }
        }

        SectionCard {

            title: "Profile files"
            subtitle: "Export to share a gesture setup, import to restore one."
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                TextField {
                    id: pathField
                    Layout.fillWidth: true
                    placeholderText: "C:/Users/you/Desktop/airpoint-gestures.json"
                    color: Theme.text
                    font.pixelSize: Theme.fontXs
                    background: Rectangle {
                        radius: Theme.radiusSm
                        color: Theme.cardAlt
                        border.color: Theme.stroke
                    }
                }
                ActionButton {

                    label: "Export"
                    compact: true
                    onClicked: page.backend.gestureExport(pathField.text)
                }
                ActionButton {

                    label: "Import"
                    compact: true
                    onClicked: page.backend.gestureImport(pathField.text)
                }
            }
        }
    }
}
