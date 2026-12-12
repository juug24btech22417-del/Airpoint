import QtQuick
import Airpoint 1.0
import QtQuick.Layouts
import QtQuick.Controls
import QtQuick.Window
import "../components"

/*
  Practice: a sandbox for the real pointer pipeline.

  Tracking, gesture recognition, mapping and smoothing all run exactly as they do
  in a live session, but input injection is off. The cursor you see is the cursor
  Airpoint would move on your desktop, drawn inside this page instead of Windows.

  The pad is not a picture: every control in it reacts to the real click, drag,
  right-click, double-click and scroll events the recogniser produced.
*/
Flickable {
    id: page
    property var backend

    readonly property var practice: backend ? backend.practiceState : ({})
    readonly property bool running: practice.running === true

    // Test targets in pad-normalized coordinates (0..1)
    readonly property var targets: [
        { "x": 0.12, "y": 0.20, "label": "A" },
        { "x": 0.29, "y": 0.13, "label": "B" },
        { "x": 0.46, "y": 0.21, "label": "C" },
        { "x": 0.63, "y": 0.12, "label": "D" },
        { "x": 0.80, "y": 0.19, "label": "E" }
    ]

    // The bubbles grow with the pad so a full-screen pad is easier to hit. The
    // hit test below uses this same radius, so what you see is what you hit.
    readonly property real bubbleRadius:
        Math.max(30, Math.min(64, Math.min(pad.width, pad.height) * 0.05))

    // ------------------------- full screen -------------------------
    readonly property var appWindow: Window.window
    readonly property bool fullscreen:
        page.appWindow ? page.appWindow.visibility === Window.FullScreen : false
    // The page stays loaded when you navigate away, so leaving practice has to
    // hand the desktop back instead of staying full screen behind another page.
    readonly property bool pageActive: page.parent ? page.parent.visible : true
    onPageActiveChanged: if (!page.pageActive && page.fullscreen) page.setFullscreen(false)

    property var windowGeometry: null

    function setFullscreen(on) {
        var win = page.appWindow
        if (!win) return
        if (on) {
            page.windowGeometry = {
                "x": win.x, "y": win.y, "width": win.width, "height": win.height
            }
            win.visibility = Window.FullScreen
        } else {
            win.visibility = Window.Windowed
            // Restore the size and position the window had before the pad took
            // over the screen, never a maximised copy of the desktop.
            if (page.windowGeometry) {
                win.x = page.windowGeometry.x
                win.y = page.windowGeometry.y
                win.width = page.windowGeometry.width
                win.height = page.windowGeometry.height
            }
        }
    }

    function toggleFullscreen() {
        page.setFullscreen(!page.fullscreen)
    }

    property var targetHits: [0, 0, 0, 0, 0]
    property int leftClicks: 0
    property int doubleClicks: 0
    property int rightClicks: 0
    property int dragStarts: 0
    property int dragDrops: 0
    property int scrollEvents: 0
    property int misses: 0
    property bool doubleFlash: false
    property bool draggingCard: false
    property real dragOffsetX: 0
    property real dragOffsetY: 0
    property real dragNx: 0.32
    property real dragNy: 0.52
    property bool contextVisible: false
    property real contextX: 0
    property real contextY: 0
    property string lastAction: ""

    property int targetsHit: {
        var n = 0
        for (var i = 0; i < targetHits.length; i++) if (targetHits[i] > 0) n += 1
        return n
    }

    function resetScores() {
        page.targetHits = [0, 0, 0, 0, 0]
        page.leftClicks = 0
        page.doubleClicks = 0
        page.rightClicks = 0
        page.dragStarts = 0
        page.dragDrops = 0
        page.scrollEvents = 0
        page.misses = 0
        page.doubleFlash = false
        page.draggingCard = false
        page.dragNx = 0.32
        page.dragNy = 0.52
        page.contextVisible = false
        page.lastAction = ""
        page.respawnBubbles()
    }

    function respawnBubbles() {
        for (var i = 0; i < page.targets.length; i++) {
            var item = targetRepeater.itemAt(i)
            if (item && item.popped) item.respawn()
        }
    }

    function inRect(item, px, py) {
        return item && px >= item.x && px <= item.x + item.width
            && py >= item.y && py <= item.y + item.height
    }

    function hitAt(px, py) {
        for (var i = 0; i < page.targets.length; i++) {
            var cx = pad.width * page.targets[i].x
            var cy = pad.height * page.targets[i].y
            var dx = px - cx
            var dy = py - cy
            var bubble = targetRepeater.itemAt(i)
            if (bubble && !bubble.popped && Math.hypot(dx, dy) <= page.bubbleRadius) return "target" + i
        }
        if (page.inRect(doubleTile, px, py)) return "double"
        if (page.inRect(rightTile, px, py)) return "right"
        if (page.inRect(dragCard, px, py)) return "drag"
        if (page.inRect(scrollArea, px, py)) return "scroll"
        return ""
    }

    function bumpTarget(where) {
        var index = parseInt(where.substring(6), 10)
        if (isNaN(index) || index < 0 || index >= page.targets.length) return false
        var hits = page.targetHits.slice()
        hits[index] += 1
        page.targetHits = hits
        // Pop the bubble you actually hit; the delegate respawns it by itself.
        var bubble = targetRepeater.itemAt(index)
        if (bubble && bubble.pop) bubble.pop()
        return true
    }

    function dispatch(action, x, y, value) {
        if (!page.running) return
        var px = x * pad.width
        var py = y * pad.height
        var where = page.hitAt(px, py)
        page.lastAction = action

        if (action === "left") {
            if (where === "double" || where === "drag") {
                page.leftClicks += 1
            } else if (page.bumpTarget(where)) {
                page.leftClicks += 1
            } else {
                page.misses += 1
            }
        } else if (action === "double") {
            if (where === "double") {
                page.doubleClicks += 1
                page.doubleFlash = true
                doubleFlashTimer.restart()
            } else if (page.bumpTarget(where)) {
                page.doubleClicks += 1
            } else {
                page.misses += 1
            }
        } else if (action === "right") {
            if (where === "right") page.rightClicks += 1
            else page.misses += 1
            page.contextX = Math.max(0, Math.min(pad.width - 168, px))
            page.contextY = Math.max(0, Math.min(pad.height - 64, py))
            page.contextVisible = true
            contextTimer.restart()
        } else if (action === "drag_start") {
            if (where === "drag") {
                page.dragOffsetX = px - dragCard.x
                page.dragOffsetY = py - dragCard.y
                page.draggingCard = true
                page.dragStarts += 1
            }
        } else if (action === "drag_end") {
            if (page.draggingCard) {
                page.draggingCard = false
                page.dragDrops += 1
            }
        } else if (action === "scroll") {
            page.scrollEvents += 1
            if (value === 0) return
            // Windows scrolls three lines per wheel notch; the rows here are 28 px
            // (24 + 4 spacing), so one notch should move three rows for the list
            // to feel like the real thing.
            var step = Math.max(28, Math.abs(value) * 84) * (value > 0 ? 1 : -1)
            listFlick.contentY = Math.max(0,
                Math.min(listFlick.contentHeight - listFlick.height,
                         listFlick.contentY - step))
        }
    }

    // Move the dragged card with the live pointer between gesture events.
    onPracticeChanged: {
        if (page.draggingCard && page.practice.dragging !== true) {
            // The recogniser finished the drag (release, hand left the frame or
            // an emergency release). Never leave the window stuck to the pointer.
            page.draggingCard = false
            page.dragDrops += 1
            return
        }
        if (!page.draggingCard) return
        var px = (page.practice.x || 0) * pad.width
        var py = (page.practice.y || 0) * pad.height
        page.dragNx = Math.max(0.005,
            Math.min(0.70, (px - page.dragOffsetX) / Math.max(1, pad.width)))
        page.dragNy = Math.max(0.005,
            Math.min(0.55, (py - page.dragOffsetY) / Math.max(1, pad.height)))
    }

    onRunningChanged: if (page.running) page.resetScores()

    Timer {
        id: doubleFlashTimer
        interval: 420
        onTriggered: page.doubleFlash = false
    }
    Timer {
        id: contextTimer
        interval: 2200
        onTriggered: page.contextVisible = false
    }
    // Escape is the one gesture everyone expects to give the desktop back.
    Shortcut {
        sequence: "Esc"
        enabled: page.fullscreen
        onActivated: page.setFullscreen(false)
    }

    Connections {
        target: page.backend
        function onPracticeEvent(action, x, y, value) {
            page.dispatch(action, x, y, value)
        }
    }

    contentWidth: width
    contentHeight: content.implicitHeight
    clip: true
    boundsBehavior: Flickable.StopAtBounds

    ColumnLayout {
        id: content
        width: page.width
        spacing: Theme.gap

        PageHeader {
            title: "Practice"
            subtitle: "Rehearse the pointer inside Airpoint. Real tracking and real gestures - nothing is sent to Windows."

            ActionButton {
                label: page.running ? "Stop practice" : "Start practice"
                primary: !page.running
                onClicked: page.running ? page.backend.stopPractice() : page.backend.startPractice()
            }
            ActionButton {
                label: page.fullscreen ? "Exit full screen" : "Full screen"
                onClicked: page.toggleFullscreen()
            }
            ActionButton {
                label: "Reset scores"
                onClicked: {
                    page.backend.resetPractice()
                    page.resetScores()
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            // Full screen exists so the pad can use the whole display instead of
            // a 470 px strip. The header and the gap above it are subtracted so
            // the pad fits without scrolling; the live panels stay beside it.
            Layout.preferredHeight: page.fullscreen
                ? Math.max(470, page.height - Theme.gap - 66) : 470
            spacing: Theme.gap

            // ------------------------- practice pad -------------------------
            Rectangle {
                id: pad
                Layout.fillWidth: true
                Layout.minimumWidth: 340
                Layout.fillHeight: true
                radius: Theme.radius
                color: "#080A0F"
                border.color: page.running ? Theme.accent : Theme.stroke
                border.width: 1
                clip: true

                // grid
                Repeater {
                    model: 5
                    delegate: Rectangle {
                        required property int index
                        x: pad.width * (index + 1) / 6 - width / 2
                        width: 1
                        height: pad.height
                        color: Theme.stroke
                        opacity: 0.35
                    }
                }
                Repeater {
                    model: 3
                    delegate: Rectangle {
                        required property int index
                        y: pad.height * (index + 1) / 4 - height / 2
                        width: pad.width
                        height: 1
                        color: Theme.stroke
                        opacity: 0.35
                    }
                }

                Text {
                    anchors.centerIn: parent
                    visible: !page.running
                    width: parent.width - 40
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: "Press Start practice, then move your index finger. "
                        + "A click fires when you pinch over a target and let go. Hold the pinch and move "
                        + "to drag the window, pinch thumb + middle to right-click, two fingers to scroll."
                    color: Theme.muted
                    font.pixelSize: Theme.fontSm
                }

                // ---- bursting bubbles ------------------------------------
                // A bubble pops the moment a real click reaches it and comes back
                // shortly after, so a practice run never runs out of targets.
                Repeater {
                    id: targetRepeater
                    model: page.targets.length
                    delegate: Item {
                        id: bubbleItem
                        required property int index
                        readonly property var target: page.targets[index]
                        readonly property int hits: page.targetHits[index]
                        property bool popped: false

                        // Centre the item on the target: the hit test uses the same
                        // centre, so the bubble is exactly where you must pinch.
                        x: pad.width * target.x - page.bubbleRadius
                        y: pad.height * target.y - page.bubbleRadius
                        width: page.bubbleRadius * 2
                        height: page.bubbleRadius * 2

                        function pop() {
                            if (popped) return
                            popped = true
                            popAnim.restart()
                            respawnTimer.restart()
                        }

                        function respawn() {
                            popped = false
                            respawnTimer.stop()
                            bubble.scale = 0.35
                            bubble.opacity = 0
                            growAnim.restart()
                            fadeInAnim.restart()
                        }

                        Rectangle {
                            id: bubble
                            anchors.fill: parent
                            radius: width / 2
                            color: bubbleItem.hits > 0
                                ? Qt.rgba(0.21, 0.78, 0.53, 0.22)
                                : Qt.rgba(0.18, 0.48, 1.0, 0.10)
                            border.width: 2
                            border.color: bubbleItem.hits > 0 ? Theme.good : Theme.accent

                            Text {
                                anchors.centerIn: parent
                                text: bubbleItem.target.label
                                color: bubbleItem.hits > 0 ? Theme.good : Theme.text
                                font.pixelSize: Math.max(Theme.fontMd, page.bubbleRadius * 0.55)
                                font.weight: Font.DemiBold
                            }
                        }
                        Text {
                            anchors.horizontalCenter: parent.horizontalCenter
                            anchors.top: parent.bottom
                            anchors.topMargin: 2
                            text: bubbleItem.hits > 0 ? bubbleItem.hits : ""
                            color: Theme.muted
                            font.pixelSize: 10
                        }

                        SequentialAnimation {
                            id: popAnim
                            NumberAnimation {
                                target: bubble; property: "scale"
                                from: 1.0; to: 1.55
                                duration: 150; easing.type: Easing.OutQuad
                            }
                            NumberAnimation {
                                target: bubble; property: "opacity"
                                from: 1.0; to: 0.0
                                duration: 110
                            }
                        }
                        NumberAnimation {
                            id: growAnim
                            target: bubble; property: "scale"
                            from: 0.35; to: 1.0
                            duration: 220; easing.type: Easing.OutBack
                        }
                        NumberAnimation {
                            id: fadeInAnim
                            target: bubble; property: "opacity"
                            from: 0.0; to: 1.0
                            duration: 140
                        }
                        Timer {
                            id: respawnTimer
                            interval: 520
                            onTriggered: bubbleItem.respawn()
                        }
                    }
                }

                // ---- double-click target ---------------------------------
                Rectangle {
                    id: doubleTile
                    x: pad.width * 0.03
                    y: pad.height * 0.52
                    width: pad.width * 0.25
                    height: pad.height * 0.20
                    radius: Theme.radiusSm
                    color: page.doubleFlash ? Qt.rgba(0.21, 0.78, 0.53, 0.22) : Theme.cardAlt
                    border.width: 1
                    border.color: page.doubleFlash ? Theme.good : Theme.stroke

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 2
                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: "Double-click"
                            color: Theme.text
                            font.pixelSize: Theme.fontXs
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.WordWrap
                            text: "pinch twice quickly"
                            color: Theme.muted
                            font.pixelSize: 10
                        }
                        Item { Layout.fillHeight: true }
                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: page.doubleClicks > 0 ? "✓ " + page.doubleClicks + " detected" : "not yet"
                            color: page.doubleClicks > 0 ? Theme.good : Theme.muted
                            font.pixelSize: 10
                        }
                    }
                }

                // ---- right-click target ----------------------------------
                Rectangle {
                    id: rightTile
                    x: pad.width * 0.03
                    y: pad.height * 0.76
                    width: pad.width * 0.25
                    height: pad.height * 0.20
                    radius: Theme.radiusSm
                    color: Theme.cardAlt
                    border.width: 1
                    border.color: page.contextVisible ? Theme.warn : Theme.stroke

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 8
                        spacing: 2
                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: "Right-click"
                            color: Theme.text
                            font.pixelSize: Theme.fontXs
                            font.weight: Font.DemiBold
                        }
                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.WordWrap
                            text: "thumb + middle pinch"
                            color: Theme.muted
                            font.pixelSize: 10
                        }
                        Item { Layout.fillHeight: true }
                        Text {
                            Layout.fillWidth: true
                            horizontalAlignment: Text.AlignHCenter
                            text: page.rightClicks > 0 ? "✓ " + page.rightClicks + " detected" : "not yet"
                            color: page.rightClicks > 0 ? Theme.good : Theme.muted
                            font.pixelSize: 10
                        }
                    }
                }

                // ---- draggable window ------------------------------------
                Rectangle {
                    id: dragCard
                    x: page.dragNx * pad.width
                    y: page.dragNy * pad.height
                    width: pad.width * 0.30
                    height: pad.height * 0.44
                    radius: Theme.radiusSm
                    color: page.draggingCard ? Qt.rgba(0.18, 0.48, 1.0, 0.18) : Theme.card
                    border.width: page.draggingCard ? 2 : 1
                    border.color: page.draggingCard ? Theme.accent : Theme.stroke

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 10
                        spacing: 4
                        Text {
                            Layout.fillWidth: true
                            text: page.draggingCard ? "Holding…" : "Drag this window"
                            color: page.draggingCard ? Theme.accent : Theme.text
                            font.pixelSize: Theme.fontXs
                            font.weight: Font.DemiBold
                            elide: Text.ElideRight
                        }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: "Pinch on this panel, keep holding and move your hand."
                            color: Theme.muted
                            font.pixelSize: 10
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            height: 1
                            color: Theme.stroke
                        }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: "started " + page.dragStarts + " · dropped " + page.dragDrops
                            color: page.dragDrops > 0 ? Theme.good : Theme.muted
                            font.pixelSize: 10
                        }
                        Item { Layout.fillHeight: true }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: page.dragStarts > 0 && page.dragDrops === 0
                                ? "Move while pinching, then open your hand to drop."
                                : "A drag starts when the pinch is held and the hand moves."
                            color: Theme.muted
                            font.pixelSize: 10
                        }
                    }
                }

                // ---- scrollable list -------------------------------------
                Rectangle {
                    id: scrollArea
                    x: pad.width * 0.67
                    y: pad.height * 0.35
                    width: pad.width * 0.30
                    height: pad.height * 0.61
                    radius: Theme.radiusSm
                    color: Theme.cardAlt
                    border.width: 1
                    border.color: page.scrollEvents > 0 ? Theme.accent : Theme.stroke
                    clip: true

                    Flickable {
                        id: listFlick
                        anchors.fill: parent
                        anchors.margins: 6
                        contentHeight: listColumn.height
                        interactive: false
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds

                        Column {
                            id: listColumn
                            width: listFlick.width
                            spacing: 4
                            Repeater {
                                model: 100
                                delegate: Rectangle {
                                    required property int index
                                    width: listColumn.width
                                    height: 24
                                    radius: 4
                                    color: index % 2 === 0 ? Qt.rgba(1, 1, 1, 0.04) : "transparent"
                                    Text {
                                        anchors.verticalCenter: parent.verticalCenter
                                        anchors.left: parent.left
                                        anchors.leftMargin: 6
                                        text: "Item " + (index + 1)
                                        color: Theme.muted
                                        font.pixelSize: 10
                                    }
                                }
                            }
                        }
                    }
                    // Position indicator: a hundred rows only prove scrolling
                    // works if you can see where in the list you are.
                    Rectangle {
                        width: 3
                        radius: 1.5
                        color: page.scrollEvents > 0 ? Theme.accent : Theme.muted
                        opacity: 0.6
                        x: parent.width - 6
                        height: Math.max(16, listFlick.height * listFlick.height
                                          / Math.max(1, listFlick.contentHeight))
                        y: 3 + (listFlick.height - height - 6)
                           * (listFlick.contentY / Math.max(1, listFlick.contentHeight - listFlick.height))
                    }
                    Text {
                        anchors.top: parent.top
                        anchors.right: parent.right
                        anchors.margins: 6
                        text: page.scrollEvents > 0 ? "scroll " + page.scrollEvents : "scroll here"
                        color: page.scrollEvents > 0 ? Theme.accent : Theme.muted
                        font.pixelSize: 9
                    }
                }

                // ---- right-click context menu ----------------------------
                Rectangle {
                    visible: page.contextVisible
                    x: page.contextX
                    y: page.contextY
                    width: 168
                    height: 56
                    radius: 6
                    color: Theme.card
                    border.width: 1
                    border.color: Theme.warn
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 6
                        spacing: 2
                        Text {
                            text: "Context menu"
                            color: Theme.text
                            font.pixelSize: 10
                            font.weight: Font.DemiBold
                        }
                        Text {
                            text: "Right-click reached the pad."
                            color: Theme.muted
                            font.pixelSize: 9
                        }
                    }
                }

                // ---- the in-app cursor ----------------------------------
                Item {
                    id: pointer
                    visible: page.running && page.practice.has_cursor === true
                    width: 26
                    height: 26
                    x: pad.width * (page.practice.x || 0) - width / 2
                    y: pad.height * (page.practice.y || 0) - height / 2

                    Rectangle {
                        anchors.centerIn: parent
                        width: 16
                        height: 16
                        radius: 8
                        color: page.practice.precision ? Theme.warn : Theme.accent
                        border.width: 2
                        border.color: "#FFFFFF"
                    }
                    Rectangle {
                        anchors.centerIn: parent
                        width: 28
                        height: 1
                        color: page.practice.precision ? Theme.warn : Theme.accent
                        opacity: 0.75
                    }
                    Rectangle {
                        anchors.centerIn: parent
                        width: 1
                        height: 28
                        color: page.practice.precision ? Theme.warn : Theme.accent
                        opacity: 0.75
                    }
                }
            }

            // ------------------------- live column --------------------------
            ColumnLayout {
                Layout.preferredWidth: 268
                Layout.minimumWidth: 220
                Layout.fillHeight: true
                spacing: Theme.gap

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 158
                    radius: Theme.radiusSm
                    color: "#05070A"
                    border.color: Theme.stroke
                    border.width: 1
                    clip: true

                    Image {
                        anchors.fill: parent
                        fillMode: Image.PreserveAspectCrop
                        cache: false
                        asynchronous: true
                        source: page.running
                            ? "image://airpoint/preview?" + page.backend.previewRevision : ""
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: !page.running
                        text: "Camera idle"
                        color: Theme.muted
                        font.pixelSize: Theme.fontXs
                    }
                    Text {
                        anchors.centerIn: parent
                        width: parent.width - 20
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.WordWrap
                        visible: page.running && (page.practice.camera_ok !== true || page.practice.camera_blank === true)
                        text: page.practice.camera_blank ? "The camera image is blank. Check the privacy shutter and lighting."
                            : "Camera is not running: "
                            + (page.practice.error || "waiting for the first frame...")
                        color: Theme.warn
                        font.pixelSize: Theme.fontXs
                    }
                }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    radius: Theme.radius
                    color: Theme.card
                    border.color: Theme.stroke
                    implicitHeight: 200
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 14
                        spacing: 6

                        Text {
                            text: "Live signals"
                            color: Theme.text
                            font.pixelSize: Theme.fontSm
                            font.weight: Font.DemiBold
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: 6
                            Pill {
                                label: page.practice.left_hand ? "Left hand" : "No left hand"
                                tone: page.practice.left_hand ? Theme.good : Theme.muted
                                filled: page.practice.left_hand === true
                            }
                            Pill {
                                label: page.practice.right_hand ? "Right hand" : "No right hand"
                                tone: page.practice.right_hand ? Theme.good : Theme.muted
                                filled: page.practice.right_hand === true
                            }
                            Pill {
                                label: page.practice.precision ? "Precision" : "Normal"
                                tone: page.practice.precision ? Theme.warn : Theme.muted
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: page.running
                                ? "Gesture: " + (page.practice.gesture ? page.practice.gesture.replace(/_/g, " ") : "none")
                                : "Tracking is not running."
                            color: Theme.muted
                            font.pixelSize: Theme.fontXs
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "Index pinch: " + Math.round((page.practice.pinch_progress || 0) * 100)
                                + "%  ·  middle pinch: " + Math.round((page.practice.middle_progress || 0) * 100) + "%"
                            color: Theme.muted
                            font.pixelSize: Theme.fontXs
                        }
                        Rectangle {
                            Layout.fillWidth: true
                            height: 5
                            radius: 3
                            color: Theme.cardAlt
                            Rectangle {
                                width: parent.width * Math.max(0, Math.min(1, page.practice.pinch_progress || 0))
                                height: parent.height
                                radius: 3
                                color: (page.practice.pinch_progress || 0) > 0.7 ? Theme.good : Theme.accent
                            }
                        }
                        Text {
                            Layout.fillWidth: true
                            text: page.practice.has_cursor
                                ? "Cursor: " + Math.round((page.practice.x || 0) * 100) + "% , "
                                  + Math.round((page.practice.y || 0) * 100) + "%"
                                : "Cursor: no hand detected"
                            color: Theme.muted
                            font.pixelSize: Theme.fontXs
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "FPS " + (page.practice.fps || 0).toFixed(0)
                                + " · frames " + (page.practice.frames || 0)
                            color: Theme.muted
                            font.pixelSize: Theme.fontXs
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "Detected events"
                            color: Theme.text
                            font.pixelSize: 10
                            font.weight: Font.DemiBold
                            topPadding: 4
                        }
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: (page.practice.recent && page.practice.recent.length > 0)
                                ? page.practice.recent.join("\n")
                                : "none yet - pinching, dragging, right-clicking and scrolling appear here"
                            color: Theme.muted
                            font.pixelSize: 9
                            lineHeight: 1.25
                        }
                        Item { Layout.fillHeight: true }
                    }
                }
            }
        }

        SectionCard {
            title: "Practice score"
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.gap
                MetricTile {
                    label: "Targets hit"
                    value: page.targetsHit + " / " + page.targets.length
                    tone: page.targetsHit >= page.targets.length ? Theme.good : Theme.text
                    hint: "left click"
                }
                MetricTile {
                    label: "Left clicks"
                    value: page.leftClicks
                    hint: "anywhere"
                }
                MetricTile {
                    label: "Right clicks"
                    value: page.rightClicks
                    hint: "middle pinch"
                }
                MetricTile {
                    label: "Misses"
                    value: page.misses
                    hint: "empty space"
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.gap
                MetricTile {
                    label: "Double clicks"
                    value: page.doubleClicks
                    hint: "quick double pinch"
                }
                MetricTile {
                    label: "Drags"
                    value: page.dragStarts
                    hint: page.dragDrops + " dropped"
                }
                MetricTile {
                    label: "Scroll"
                    value: page.scrollEvents
                    hint: "two fingers"
                }
                MetricTile {
                    label: "FPS"
                    value: (page.practice.fps || 0).toFixed(0)
                    tone: (page.practice.fps || 0) > 20 ? Theme.good : Theme.warn
                }
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: {
                    if (!page.running) return "Start practice to score real gestures. Nothing here can touch other applications."
                    if (page.draggingCard) return "Dragging: keep the pinch closed and move your hand, then open it to drop."
                    if (page.dragStarts > 0 && page.dragDrops === 0) return "A drag is running. Open your hand to finish it."
                    if (page.doubleClicks === 0) return "Double-click: pinch twice quickly over the double-click tile, releasing between pinches."
                    if (page.rightClicks === 0) return "Right-click: pinch thumb + middle finger and let go."
                    if (page.scrollEvents === 0) return "Scroll: raise two fingers and move them up or down over the list."
                    return "All five interactions produced real events. Input can be enabled from Overview."
                }
                color: Theme.muted
                font.pixelSize: Theme.fontXs
            }
        }

        SectionCard {
            title: "Before you enable input"
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: "1. Hover the pointer between the targets: no circle may fill in by itself.\n"
                    + "2. Pinch over each target and open your fingers: the click fires on release, so all five turn green.\n"
                    + "3. Drag the window panel across the pad, and drop it.\n"
                    + "4. Right-click with thumb + middle, and double-click with two quick pinches.\n"
                    + "5. Scroll the list with two fingers, then enable input from Overview. Ctrl+Alt+Esc stops everything."
                color: Theme.text
                font.pixelSize: Theme.fontXs
                lineHeight: 1.35
            }
            Text {
                Layout.fillWidth: true
                wrapMode: Text.WordWrap
                text: page.practice.input_disabled === false
                    ? "Warning: system input is currently ON. Press Stop practice and disable input before rehearsing."
                    : "Input injection is off in this mode. Nothing here can touch other applications."
                color: page.practice.input_disabled === false ? Theme.warn : Theme.muted
                font.pixelSize: Theme.fontXs
            }
        }
    }
}
