pragma ComponentBehavior: Bound

import QtQuick

import org.kde.kirigami as Kirigami

// a3i's state as a grid of cells in a rounded frame, drawn in the theme's
// text colour. With a model loaded the grid is the model's context: the
// bottom row is lit while the model is resident, and tokens in the context
// fill the map upward from it — cells the prompt cache already holds in the
// accent colour, tokens that must be read in the text colour. So at rest the
// icon shows how much context the next request rides on and how much of it
// is already cached. While the engine works the whole grid shimmers: reading
// a prompt sends a band of light across it diagonally, writing twinkles every
// cell at its own step — cached cells quietly, the region under work harder —
// with the newest token blinking, three together when the slot decodes
// speculatively. The shimmer does not depend on how full the map is: the
// icon is busy whenever the engine is. Motion is stepped, ten frames a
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

    // Per cell from the bottom left, upward, for the frame shown: `state`
    // picks the colour (0 unlit, 1 resident, 2 held by the prompt cache,
    // 3 the token just written) and `shine` the opacity. The map is the
    // context; the shimmer is the engine: while reading, a band of light
    // crosses the whole grid one cell a frame along its diagonals; while
    // writing, every cell twinkles at a step of its own, the accent cells
    // within a small range and the rest over the whole one.
    readonly property var map: {
        var total = n * n;
        var state = new Array(total);
        var shine = new Array(total);
        state.fill(0);
        shine.fill(0.15);
        var f = shownFrame;
        switch (phase) {
        case "loading": {
            var lit = f % (total + 1);
            for (var k = 0; k < total; k++) {
                if (k < lit) {
                    state[k] = 1;
                    shine[k] = 1;
                }
            }
            break;
        }
        case "ready":
        case "reading":
        case "writing": {
            // The bottom row stays lit while the model is resident; the
            // context fills the rest of the map in proportion.
            var filled = ctxCap > 0
                ? n + Math.round((total - n) * Math.min(1, ctxUsed / ctxCap))
                : n;
            filled = Math.min(total, filled);
            var cachedShare = ctxUsed > 0 ? Math.min(1, ctxCached / ctxUsed) : 0;
            var accent = Math.min(filled, Math.round(filled * cachedShare));
            for (var k2 = 0; k2 < filled; k2++) {
                state[k2] = k2 < accent ? 2 : 1;
                shine[k2] = 1;
            }
            if (phase === "writing") {
                var on = !motion || Math.floor(frame / 2) % 2 === 0;
                var run = speculative ? 3 : 1;
                for (var j = 0; j < run; j++) {
                    var edge = filled - 1 - j;
                    if (edge >= 0 && on) {
                        state[edge] = 3;
                    }
                }
            }
            if (animated && phase !== "ready") {
                for (var m = 0; m < total; m++) {
                    var x = m % n;
                    var y = Math.floor(m / n);
                    if (phase === "reading") {
                        var near = Math.abs(x + y - frame % (2 * n));
                        shine[m] = near < 2 ? (state[m] === 0 ? 0.45 : 1)
                            : state[m] === 0 ? 0.15 : state[m] === 2 ? 0.55 : 0.7;
                    } else {
                        // A different step per cell and frame; the low bits of a hash are enough.
                        var h = (x * 73856093 ^ y * 19349663 ^ frame * 2654435761) & 0xff;
                        shine[m] = state[m] === 0 ? (h % 4 === 0 ? 0.35 : 0.15)
                            : state[m] === 2 ? 0.75 + 0.25 * (h % 12) / 11
                            : 0.45 + 0.55 * (h % 16) / 15;
                    }
                }
            }
            for (var b = 0; b < total; b++) {
                if (state[b] === 3) {
                    shine[b] = 1;
                }
            }
            break;
        }
        default:
            break;
        }
        return { state: state, shine: shine };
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
            // map counts from the bottom; index counts from the top row.
            readonly property int k: (glyph.n - 1 - Math.floor(index / glyph.n)) * glyph.n + column
            x: glyph.offset + column * (glyph.cell + glyph.gap)
            y: Math.floor(index / glyph.n) * (glyph.cell + glyph.gap) + glyph.offset
            width: glyph.cell
            height: glyph.cell
            color: glyph.map.state[k] === 3 ? Kirigami.Theme.positiveTextColor
                : glyph.map.state[k] === 2 ? Kirigami.Theme.highlightColor
                : Kirigami.Theme.textColor
            opacity: glyph.map.shine[k]
            Behavior on opacity {
                NumberAnimation { duration: glyph.motion ? 160 : 0 }
            }
            Behavior on color {
                ColorAnimation { duration: glyph.motion ? 160 : 0 }
            }
        }
    }
}
