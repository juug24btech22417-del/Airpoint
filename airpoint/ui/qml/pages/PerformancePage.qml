import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import "../components"

Flickable {
    id: page
    property var backend

    readonly property var snap: backend ? backend.snapshot : ({})
    readonly property var cfg: backend ? backend.settingsMap : ({})
    readonly property var perf: cfg.performance ? cfg.performance : ({})
    readonly property var tracking: cfg.tracking ? cfg.tracking : ({})

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Performance"
            subtitle: "Real measurements from this session. Nothing here is estimated."

            ActionButton {

                label: "Export diagnostics"
                onClicked: page.backend.exportDiagnostics()
            }
            ActionButton {

                label: "Refresh"
                onClicked: page.backend.refreshDiagnostics()
            }
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.gap
            MetricTile {

                label: "FPS"
                value: (snap.fps || 0).toFixed(1)
                tone: snap.fps >= 24 ? Theme.good : Theme.warn
            }
            MetricTile {

                label: "Inference"
                value: (snap.inference_ms || 0).toFixed(1) + " ms"
            }
            MetricTile {

                label: "Latency p95"
                value: (snap.latency_p95_ms || 0).toFixed(0) + " ms"
            }
            MetricTile {

                label: "Dropped"
                value: (snap.dropped_frames || 0)
                hint: "stale frames"
            }
            MetricTile {

                label: "CPU"
                value: (snap.cpu_percent || 0).toFixed(0) + "%"
            }
            MetricTile {

                label: "Memory"
                value: (snap.memory_mb || 0).toFixed(0) + " MB"
            }
        }

        SectionCard {

            title: "Presets"
            SelectRow {

                label: "Performance mode"
                description: "Eco lowers inference resolution and frame rate for older laptops."
                options: ["Eco", "Balanced", "Performance"]
                currentIndex: perf.mode === "eco" ? 0 : perf.mode === "performance" ? 2 : 1
                onActivated: (index) => page.backend.setSetting("performance", "mode",
                    index === 0 ? "eco" : index === 2 ? "performance" : "balanced")
            }
            SliderRow {

                label: "Inference width"
                description: "Frames are downscaled to this width before inference. Lower is faster."
                from: 256; to: 960; stepSize: 32
                value: tracking.inference_width || 480
                suffix: " px"
                onEdited: (v) => page.backend.setSetting("tracking", "inference_width", v)
            }
            SliderRow {

                label: "Max processing rate"
                from: 10; to: 60; stepSize: 5
                value: perf.max_fps || 30
                suffix: " fps"
                onEdited: (v) => page.backend.setSetting("performance", "max_fps", v)
            }
            SliderRow {

                label: "Preview rate"
                from: 5; to: 30; stepSize: 1
                value: perf.preview_fps || 15
                suffix: " fps"
                onEdited: (v) => page.backend.setSetting("performance", "preview_fps", v)
            }
        }

        SectionCard {

            title: "Session detail"
            GridLayout {
                columns: 2
                Layout.fillWidth: true
                columnSpacing: 24
                rowSpacing: 6
                Text { text: "Frames processed"; color: Theme.muted; font.pixelSize: Theme.fontXs }
                Text { text: (snap.frames || 0); color: Theme.text; font.pixelSize: Theme.fontXs }
                Text { text: "Camera running"; color: Theme.muted; font.pixelSize: Theme.fontXs }
                Text { text: snap.camera_ok ? "yes" : "no"; color: Theme.text; font.pixelSize: Theme.fontXs }
                Text { text: "State"; color: Theme.muted; font.pixelSize: Theme.fontXs }
                Text { text: snap.state || "-"; color: Theme.text; font.pixelSize: Theme.fontXs }
                Text { text: "Emergency hotkey"; color: Theme.muted; font.pixelSize: Theme.fontXs }
                Text {
                    text: snap.hotkey_ok ? "registered" : "not registered"
                    color: snap.hotkey_ok ? Theme.good : Theme.warn
                    font.pixelSize: Theme.fontXs
                }
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "Targets on suitable hardware: 30 fps tracking and under 80 ms camera-to-input latency. Actual numbers depend on your webcam, lighting and CPU."
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
        }
    }
}
