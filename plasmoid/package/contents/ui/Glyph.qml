pragma ComponentBehavior: Bound

import QtQuick

import org.kde.kirigami as Kirigami

// a3i's state as a grid of cells in a rounded frame, drawn in the theme's
// text colour. With a model loaded the grid is the model's context: the
// bottom row is lit while the model is resident, and tokens in the context
// fill the map upward from it — cells the prompt cache already holds in the
// accent colour, tokens that must be read in the text colour. Reading a
// prompt grows the map; writing blinks the newest cell, three together when
// the slot is decoding speculatively. Motion is stepped, ten frames a
// second, with fades between frames, and only while a model loads, reads a
// prompt or writes; with animations off each state is one still frame.
// The grid is 6×6 when the icon is large enough and 4×4 when it is not.
// The frame turns red for an error and orange for an update under way or
// waiting for a password.
Item {
    id: glyph

    property string phase: "empty"
    property string rim: phase === "error" ? "error" : ""
    property int size: 22
    property int frame: 0
    // The loaded slot's context: tokens it holds, of those the ones the
    // prompt cache keeps, and the slot's size. 0 without a loaded model.
    property int ctxUsed: 0
    property int ctxCached: 0
    property int ctxCap: 0
    // The slot is decoding with draft proposals, so a verified group is three tokens.
    property bool speculative: false

    implicitWidth: size
    implicitHeight: size
    opacity: phase === "offline" && rim !== "update" ? 0.4 : 1

    readonly property bool motion: Kirigami.Units.longDuration > 0
    readonly property bool animated: visible && motion
        && ["loading", "reading", "writing"].indexOf(phase) !== -1
    // With animations off each moving phase shows one still frame.
    readonly property int shownFrame: motion ? frame : (phase === "loading" ? Math.ceil(n * n / 2) : 0)

    readonly property int n: size >= 34 ? 6 : 4
    readonly property int border: Math.max(1, Math.round(size / 12))
    readonly property int padding: border + Math.max(1, Math.round(size / 12))
    readonly property int area: size - 2 * padding
    readonly property int gap: Math.max(1, Math.round(size / (n * 3.4)))
    readonly property int cell: Math.max(1, Math.floor((area - (n - 1) * gap) / n))
    readonly property int offset: padding + Math.floor((area - (n * cell + (n - 1) * gap)) / 2)

    // Per cell from the bottom left, upward: 0 unlit, 1 resident, 2 held by
    // the prompt cache, 3 the token just written.
    readonly property var cells: {
        var total = n * n;
        var s = new Array(total);
        s.fill(0);
        var f = shownFrame;
        switch (phase) {
        case "loading": {
            var lit = f % (total + 1);
            for (var k = 0; k < total; k++) {
                s[k] = k < lit ? 1 : 0;
            }
            break;
        }
        case "ready":
        case "reading":
        case "writing": {
            // The bottom row stays lit while the model is resident; the
            // context fills the rest of the map in proportion.
            var filled = glyph.ctxCap > 0
                ? n + Math.round((total - n) * Math.min(1, glyph.ctxUsed / glyph.ctxCap))
                : n;
            filled = Math.min(total, filled);
            var cachedShare = glyph.ctxUsed > 0 ? Math.min(1, glyph.ctxCached / glyph.ctxUsed) : 0;
            var accent = Math.min(filled, Math.round(filled * cachedShare));
            for (var k2 = 0; k2 < filled; k2++) {
                s[k2] = k2 < accent ? 2 : 1;
            }
            if (phase === "writing") {
                var blink = motion ? Math.floor(f / 2) % 2 === 0 : true;
                var run = glyph.speculative ? 3 : 1;
                for (var j = 0; j < run; j++) {
                    var edge = filled - 1 - j;
                    if (edge >= 0) {
                        s[edge] = blink ? 3 : 1;
                    }
                }
            }
            break;
        }
        default:
            break;
        }
        return s;
    }

    onPhaseChanged: frame = 0

    Timer {
        interval: 100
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
        model: glyph.n * glyph.n
        delegate: Rectangle {
            required property int index
            readonly property int column: index % glyph.n
            // cells counts from the bottom; index counts from the top row.
            readonly property int k: (glyph.n - 1 - Math.floor(index / glyph.n)) * glyph.n + column
            readonly property int lit: glyph.cells[k]
            x: glyph.offset + column * (glyph.cell + glyph.gap)
            y: Math.floor(index / glyph.n) * (glyph.cell + glyph.gap) + glyph.offset
            width: glyph.cell
            height: glyph.cell
            color: lit === 3 ? Kirigami.Theme.positiveTextColor
                : lit === 2 ? Kirigami.Theme.highlightColor
                : Kirigami.Theme.textColor
            opacity: lit === 0 ? 0.15 : 1
            Behavior on opacity {
                NumberAnimation { duration: glyph.motion ? 160 : 0 }
            }
            Behavior on color {
                ColorAnimation { duration: glyph.motion ? 160 : 0 }
            }
        }
    }
}
