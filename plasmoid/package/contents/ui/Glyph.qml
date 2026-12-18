pragma ComponentBehavior: Bound

import QtQuick

import org.kde.kirigami as Kirigami

// a3i's state as a 4×4 grid of segments in a rounded frame, drawn in the
// theme's text colour. Motion is stepped, four frames a second, LCD-like,
// and only while a model loads, reads a prompt or writes. The frame turns
// red for an error and orange for an update under way or waiting for a password.
Item {
    id: glyph

    property string phase: "empty"
    property string rim: phase === "error" ? "error" : ""
    property int size: 22
    property int frame: 0

    implicitWidth: size
    implicitHeight: size
    width: size
    height: size
    opacity: phase === "offline" && rim !== "update" ? 0.4 : 1

    readonly property bool motion: Kirigami.Units.longDuration > 0
    readonly property bool animated: visible && motion
        && ["loading", "reading", "writing"].indexOf(phase) !== -1
    // With animations off each moving phase shows one still frame.
    readonly property int shownFrame: motion ? frame : (phase === "loading" ? 8 : 0)

    readonly property int border: Math.max(1, Math.round(size / 12))
    readonly property int padding: border + Math.max(1, Math.round(size / 12))
    readonly property int area: size - 2 * padding
    readonly property int gap: Math.max(1, Math.round(size / 24))
    readonly property int cell: Math.max(1, Math.floor((area - 3 * gap) / 4))
    readonly property int offset: padding + Math.floor((area - (4 * cell + 3 * gap)) / 2)

    // Lit segments per column, bottom-up, 0–4.
    readonly property var levels: {
        var f = shownFrame;
        switch (phase) {
        case "ready":
            // A lit baseline: the model is resident.
            return [1, 1, 1, 1];
        case "loading": {
            var n = f % 17;
            return [0, 1, 2, 3].map(function (c) {
                return Math.max(0, Math.min(4, n - 4 * c));
            });
        }
        case "reading": {
            // One time slice sweeping across.
            var lit = f % 4;
            return [0, 1, 2, 3].map(function (c) {
                return c === lit ? 4 : 1;
            });
        }
        case "writing": {
            var table = [[2, 4, 1, 3], [3, 2, 4, 1], [1, 3, 2, 4], [4, 1, 3, 2], [2, 3, 1, 4], [3, 1, 4, 2]];
            return table[f % 6];
        }
        default:
            return [0, 0, 0, 0];
        }
    }

    onPhaseChanged: frame = 0

    Timer {
        interval: 250
        repeat: true
        running: glyph.animated
        onTriggered: glyph.frame++
    }

    Rectangle {
        anchors.fill: parent
        color: "transparent"
        radius: Math.round(glyph.size * 0.18)
        border.width: glyph.border
        border.color: glyph.rim === "error" ? Kirigami.Theme.negativeTextColor
            : glyph.rim === "update" ? Kirigami.Theme.neutralTextColor
            : Kirigami.Theme.textColor
    }

    Repeater {
        model: 16
        delegate: Rectangle {
            required property int index
            readonly property int column: index % 4
            readonly property int row: Math.floor(index / 4)
            x: glyph.offset + column * (glyph.cell + glyph.gap)
            y: glyph.offset + row * (glyph.cell + glyph.gap)
            width: glyph.cell
            height: glyph.cell
            color: Kirigami.Theme.textColor
            opacity: (3 - row) < glyph.levels[column] ? 1 : 0.15
        }
    }
}
