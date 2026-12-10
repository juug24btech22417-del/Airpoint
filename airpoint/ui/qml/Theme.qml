pragma Singleton
import QtQuick

/*
  Airpoint visual language: monochrome surfaces, one electric-blue accent,
  generous spacing, no gradients, no oversized headings.

  Registered as a QML singleton ("Airpoint/Theme") by app.py, so every component
  reads the same live theme instead of passing objects down the tree.
*/
QtObject {
    id: theme

    readonly property var ui: backend && backend.settingsMap && backend.settingsMap.ui
        ? backend.settingsMap.ui : ({})

    readonly property bool dark: ui.theme === undefined ? true : ui.theme !== "light"
    readonly property bool highContrast: ui.high_contrast === true
    readonly property bool largeText: ui.large_text === true
    readonly property bool reducedMotion: ui.reduced_motion === true

    readonly property color bg: dark ? "#0B0C0F" : "#F4F5F7"
    readonly property color sidebar: dark ? "#0E1014" : "#FFFFFF"
    readonly property color card: dark ? "#14171E" : "#FFFFFF"
    readonly property color cardAlt: dark ? "#181C24" : "#FAFAFB"
    readonly property color stroke: highContrast
        ? (dark ? "#4A5160" : "#9AA1AE")
        : (dark ? "#22262F" : "#E4E6EB")
    readonly property color text: highContrast
        ? (dark ? "#FFFFFF" : "#000000")
        : (dark ? "#E8EAF0" : "#15171C")
    readonly property color muted: highContrast
        ? (dark ? "#C9CDD6" : "#33363D")
        : (dark ? "#8A90A0" : "#6B7280")
    readonly property color accent: "#2F7BFF"
    readonly property color accentSoft: dark ? "#12305F" : "#DCE9FF"
    readonly property color good: "#35C687"
    readonly property color warn: "#E4A83D"
    readonly property color bad: "#E14B4B"

    readonly property int fontXs: largeText ? 13 : 11
    readonly property int fontSm: largeText ? 15 : 12
    readonly property int fontMd: largeText ? 17 : 13
    readonly property int fontLg: largeText ? 22 : 17
    readonly property int fontXl: largeText ? 30 : 24

    readonly property int radius: 14
    readonly property int radiusSm: 9
    readonly property int pad: largeText ? 22 : 18
    readonly property int gap: largeText ? 18 : 14
    readonly property int rowHeight: largeText ? 46 : 38

    readonly property int animFast: reducedMotion ? 0 : 110
    readonly property int animMed: reducedMotion ? 0 : 220

    function categoryColor(category) {
        if (category === "primary") return accent
        if (category === "secondary") return good
        if (category === "dual") return warn
        if (category === "facial") return "#A87BE8"
        return muted
    }
}
