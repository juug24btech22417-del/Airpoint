import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var cfg: backend ? backend.settingsMap : ({})
    readonly property var ui: cfg.ui ? cfg.ui : ({})
    readonly property var cam: cfg.camera ? cfg.camera : ({})
    readonly property var safety: cfg.safety ? cfg.safety : ({})
    readonly property var models: backend ? backend.models : []
    readonly property var monitors: backend ? backend.monitors : []

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Settings"
            subtitle: "Camera, appearance, startup and local data."
        }

        SectionCard {

            title: "Camera"
            SliderRow {

                label: "Device index"
                description: "0 is usually the built-in webcam. Try 1 or 2 for external cameras."
                from: 0; to: 4; stepSize: 1
                value: cam.index || 0
                onEdited: (v) => page.backend.setSetting("camera", "index", Math.round(v))
            }
            SliderRow {

                label: "Capture width"
                from: 320; to: 1920; stepSize: 80
                value: cam.width || 640
                suffix: " px"
                onEdited: (v) => page.backend.setSetting("camera", "width", Math.round(v))
            }
            ToggleRow {

                label: "Mirror the preview"
                description: "Matches a mirror. Gesture mapping assumes the mirrored view."
                checked: cam.mirror === true
                onToggled: (v) => page.backend.setSetting("camera", "mirror", v)
            }
            ToggleRow {

                label: "Stop camera when paused"
                description: "Privacy: releases the camera completely while paused."
                checked: cam.stop_capture_when_paused === true
                onToggled: (v) => page.backend.setSetting("camera", "stop_capture_when_paused", v)
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Body-camera note: the camera light stays on while tracking is active. Pausing with the camera fully stopped turns it off."
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
        }

        SectionCard {

            title: "Appearance"
            SelectRow {

                label: "Theme"
                options: ["Dark", "Light"]
                currentIndex: ui.theme === "light" ? 1 : 0
                onActivated: (index) => page.backend.setSetting("ui", "theme",
                    index === 0 ? "dark" : "light")
            }
            ToggleRow {

                label: "Floating HUD"
                description: "Small always-on-top status overlay."
                checked: ui.hud_enabled === true
                onToggled: (v) => page.backend.setSetting("ui", "hud_enabled", v)
            }
            SliderRow {

                label: "HUD opacity"
                from: 0.3; to: 1.0; stepSize: 0.05
                value: ui.hud_opacity || 0.85
                onEdited: (v) => page.backend.setSetting("ui", "hud_opacity", v)
            }
            ToggleRow {

                label: "HUD click-through"
                checked: ui.hud_click_through === true
                onToggled: (v) => page.backend.setSetting("ui", "hud_click_through", v)
            }
            ToggleRow {

                label: "Launch at login"
                checked: ui.launch_at_startup === true
                onToggled: (v) => page.backend.setStartup(v)
            }
            ToggleRow {

                label: "Show preview during active control"
                description: "Off by default to reduce rendering work."
                checked: ui.show_preview_during_session === true
                onToggled: (v) => page.backend.setSetting("ui", "show_preview_during_session", v)
            }
        }

        SectionCard {

            title: "Safety"
            RowLayout {
                Layout.fillWidth: true
                Text {
                    Layout.fillWidth: true
                    text: "Emergency stop hotkey"
                    color: Theme.text
                    font.pixelSize: Theme.fontSm
                }
                Pill {

                    label: safety.emergency_hotkey ? safety.emergency_hotkey.toUpperCase() : "CTRL+ALT+ESC"
                    tone: Theme.accent
                    filled: true
                }
            }
            ToggleRow {

                label: "Confirm destructive actions"
                description: "Actions like closing a window require a second activation."
                checked: safety.confirm_destructive_actions === true
                onToggled: (v) => page.backend.setSetting("safety", "confirm_destructive_actions", v)
            }
            SliderRow {

                label: "Watchdog timeout"
                description: "Release all input if tracking stops producing frames."
                from: 500; to: 4000; stepSize: 100
                value: safety.watchdog_timeout_ms || 1500
                suffix: " ms"
                onEdited: (v) => page.backend.setSetting("safety", "watchdog_timeout_ms", Math.round(v))
            }
        }

        SectionCard {

            title: "Models & displays"
            Repeater {
                model: page.models
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: modelData.name
                        color: Theme.text
                        font.pixelSize: Theme.fontXs
                    }
                    Pill {

                        label: modelData.present ? "ready" : "missing"
                        tone: modelData.present ? Theme.good : Theme.warn
                    }
                }
            }
            Repeater {
                model: page.monitors
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: modelData.name + " · " + modelData.width + "x" + modelData.height
                              + " at " + modelData.x + "," + modelData.y + (modelData.primary ? " (primary)" : "")
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                    Text {
                        text: modelData.scale + "x"
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                }
            }
        }

        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 76
            radius: Theme.radius
            color: Qt.rgba(0.88, 0.29, 0.29, 0.08)
            border.color: Theme.bad
            RowLayout {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 14
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Text { text: "Delete all local data"; color: Theme.text; font.pixelSize: Theme.fontSm; font.weight: Font.DemiBold }
                    Text {
                        text: "Removes settings, calibration and profiles. Nothing is stored anywhere else."
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                        wrapMode: Text.WordWrap
                        Layout.fillWidth: true
                    }
                }
                ActionButton {

                    label: "Delete"
                    danger: true
                    compact: true
                    onClicked: page.backend.deleteAllData()
                }
            }
        }
    }
}
