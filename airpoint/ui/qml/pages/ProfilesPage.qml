import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var rows: backend ? backend.profiles : []

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Application Profiles"
            subtitle: "Different bindings per foreground application. Profiles only use shortcuts the app actually supports."

            ActionButton {

                label: "Reset defaults"
                onClicked: page.backend.profileResetDefaults()
            }
        }

        SectionCard {

            title: "Profiles"
            Repeater {
                model: page.rows
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: 10

                    Rectangle {
                        width: 8; height: 8; radius: 4
                        color: modelData.active ? Theme.accent : Theme.stroke
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Text { text: modelData.label; color: Theme.text; font.pixelSize: Theme.fontSm }
                        Text {
                            text: modelData.apps + " · " + modelData.bindings + " custom binding(s)"
                            color: Theme.muted
                            font.pixelSize: 10
                            elide: Text.ElideRight
                            Layout.fillWidth: true
                        }
                    }
                    ActionButton {

                        label: modelData.active ? "Active" : "Use"
                        compact: true
                        enabledControl: !modelData.active
                        onClicked: page.backend.setProfile(modelData.name)
                    }
                    ActionButton {

                        label: "Delete"
                        compact: true
                        enabledControl: modelData.name !== "default"
                        onClicked: page.backend.profileDelete(modelData.name)
                    }
                }
            }
        }

        SectionCard {

            title: "New profile"
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Create a profile, then bind its gestures from Gesture Studio with the profile active."
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                TextField {
                    id: nameField
                    Layout.fillWidth: true
                    placeholderText: "Profile name (e.g. blender)"
                    color: Theme.text
                    font.pixelSize: Theme.fontXs
                    background: Rectangle {
                        radius: Theme.radiusSm
                        color: Theme.cardAlt
                        border.color: Theme.stroke
                    }
                }
                ActionButton {

                    label: "Create"
                    compact: true
                    onClicked: {
                        page.backend.profileCreate(nameField.text)
                        nameField.text = ""
                    }
                }
            }
        }
    }
}
