import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Window
import Airpoint 1.0

Window {
    id: root
    // `backend` arrives as a QML context property from app.py; Theme is a singleton.

    width: 1240
    height: 800
    minimumWidth: 980
    minimumHeight: 640
    visible: true
    title: "Airpoint"
    color: Theme.bg

    readonly property var snap: backend ? backend.snapshot : ({})
    readonly property string errorText: snap && snap.error ? String(snap.error) : ""
    // A real failure stays on screen until it is fixed or dismissed; a 4 s toast
    // was too easy to miss and then the app looked like it was doing nothing.
    property bool errorDismissed: false
    onErrorTextChanged: errorDismissed = false

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ---------------- sidebar ----------------
        Rectangle {
            Layout.preferredWidth: 232
            Layout.fillHeight: true
            color: Theme.sidebar

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 14
                spacing: 6

                ColumnLayout {
                    Layout.topMargin: 8
                    Layout.bottomMargin: 10
                    spacing: 2
                    Text {
                        text: "Airpoint"
                        color: Theme.text
                        font.pixelSize: Theme.fontLg
                        font.weight: Font.Bold
                        font.letterSpacing: 0.4
                    }
                    Text {
                        text: "Your body is the interface"
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                }

                Repeater {
                    model: backend ? backend.navItems : []
                    delegate: Rectangle {
                        required property var modelData
                        required property int index
                        Layout.fillWidth: true
                        implicitHeight: Theme.rowHeight
                        radius: Theme.radiusSm
                        color: backend.pageIndex === index ? Theme.accentSoft : "transparent"

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: 10
                            spacing: 10
                            Text {
                                text: modelData.icon
                                color: backend.pageIndex === index ? Theme.accent : Theme.muted
                                font.pixelSize: Theme.fontSm
                                Layout.preferredWidth: 16
                            }
                            Text {
                                text: modelData.label
                                color: backend.pageIndex === index ? Theme.text : Theme.muted
                                font.pixelSize: Theme.fontSm
                                font.weight: backend.pageIndex === index ? Font.DemiBold : Font.Normal
                                Layout.fillWidth: true
                                elide: Text.ElideRight
                            }
                        }
                        MouseArea {
                            anchors.fill: parent
                            cursorShape: Qt.PointingHandCursor
                            onClicked: backend.pageIndex = index
                        }
                    }
                }

                Item { Layout.fillHeight: true }

                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 1
                    color: Theme.stroke
                }

                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Rectangle {
                        width: 8; height: 8; radius: 4
                        color: root.snap.input_enabled ? Theme.good
                             : root.snap.state === "active" ? Theme.warn : Theme.muted
                    }
                    Text {
                        text: root.snap.input_enabled ? "Controlling"
                             : root.snap.state === "active" ? "Tracking (input off)"
                             : root.snap.state ? root.snap.state : "Inactive"
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                        Layout.fillWidth: true
                        elide: Text.ElideRight
                    }
                    Text {
                        text: (root.snap.fps || 0).toFixed(0) + " fps"
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                }
            }
        }

        // ---------------- content ----------------
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            color: Theme.bg

            Item {
                anchors.fill: parent

                Repeater {
                    model: backend ? backend.pageFiles : []
                    delegate: Loader {
                        required property var modelData
                        required property int index
                        anchors.fill: parent
                        anchors.margins: 20
                        source: modelData
                        active: backend.pageIndex === index
                        visible: active
                        asynchronous: true
                        onLoaded: item.backend = backend
                    }
                }
            }
        }
    }

    Hud {
        backend: root.snap ? backend : null
        x: backend && backend.settingsMap.ui ? backend.settingsMap.ui.hud_position[0] : 60
        y: backend && backend.settingsMap.ui ? backend.settingsMap.ui.hud_position[1] : 60
        visible: backend ? backend.hudVisible : false
    }

    VirtualKeyboard {
        backend: root.snap ? backend : null
        visible: backend ? backend.keyboardVisible : false
    }

    // ---------------- persistent error banner ----------------
    Rectangle {
        id: errorBanner
        objectName: "errorBanner"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 14
        width: Math.min(parent.width - 120, 820)
        height: Math.max(42, errorBannerText.implicitHeight + 20)
        radius: 10
        color: "#2A1A1C"
        border.color: Theme.warn
        border.width: 1
        visible: root.errorText.length > 0 && !root.errorDismissed
        z: 40

        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: 14
            anchors.rightMargin: 10
            spacing: 12

            Text {
                id: errorBannerText
                Layout.fillWidth: true
                text: root.errorText
                color: Theme.text
                font.pixelSize: Theme.fontSm
                wrapMode: Text.WordWrap
            }
            Text {
                text: "Dismiss"
                color: Theme.muted
                font.pixelSize: Theme.fontXs
                Layout.alignment: Qt.AlignTop | Qt.AlignRight
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: root.errorDismissed = true
                }
            }
        }
    }

    // ---------------- toast ----------------
    Rectangle {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 22
        width: Math.min(parent.width - 80, toastText.implicitWidth + 36)
        height: 38
        radius: 19
        color: "#1B2030"
        border.color: Theme.stroke
        opacity: 0
        visible: opacity > 0.01

        Text {
            id: toastText
            anchors.centerIn: parent
            text: backend ? backend.toast : ""
            color: "#FFFFFF"
            font.pixelSize: Theme.fontSm
            elide: Text.ElideRight
            width: parent.width - 30
            horizontalAlignment: Text.AlignHCenter
        }

        Connections {
            target: backend
            function onToastChanged() {
                toast.opacity = backend.toast ? 1 : 0
                hideTimer.restart()
            }
        }
        Timer {
            id: hideTimer
            interval: 4200
            onTriggered: toast.opacity = 0
        }
        Behavior on opacity { NumberAnimation { duration: 180 } }
    }
}
