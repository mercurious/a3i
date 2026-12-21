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
// a prompt sends a band of light across it diagonally, writing sets the
// filled map shimmering as one moving field, newest tokens brightest, with
// the newest breathing brighter and larger — three together when the slot
// decodes speculatively. The shimmer does not depend on how full the map is:
// the icon is busy whenever the engine is. Motion is stepped, ten frames a
// second, with fades between frames, and only while a model loads, reads a
// prompt or writes; with animations off each state is one still frame.
// The grid is 6×6 when the icon is large enough and 4×4 when it is not.
// The frame turns red for an error and orange for an update under way or
// waiting for a password, and carries two turn animations in the theme's
// accent colour: while a model loads a comet of light circles the frame,
// when a request arrives the whole frame pulses once (the reading that
// follows may be mostly cache), and when a turn completes the frame redraws
// itself around and fades (a sign-off).
Item {
    id: glyph

    property string phase: "empty"
    property string rim: phase === "error" ? "error" : ""
    // An error or update frame is the whole message: a turn animation does not overlay it.
    onRimChanged: if (rim !== "") {
        rimAnim = "";
        rimCanvas.requestPaint();
    }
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
    // writing, the filled cells shimmer as one moving field that peaks on the
    // newest, and the newest breathes brighter and larger.
    readonly property var map: {
        var total = n * n;
        var state = new Array(total);
        var shine = new Array(total);
        state.fill(0);
        shine.fill(0.15);
        var f = shownFrame;
        var pulse = 0;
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
            if (animated && phase !== "ready") {
                for (var m = 0; m < total; m++) {
                    var x = m % n;
                    var y = Math.floor(m / n);
                    if (phase === "reading") {
                        var near = Math.abs(x + y - frame % (2 * n));
                        shine[m] = near < 2 ? (state[m] === 0 ? 0.45 : 1)
                            : state[m] === 0 ? 0.15 : state[m] === 2 ? 0.55 : 0.7;
                    } else if (state[m] !== 0) {
                        // A wave over the filled map: the phase differs by cell, so the
                        // lit cells shimmer as one moving field rather than at random,
                        // which the fades between frames would wash out.
                        var w = (frame + 2 * x + 3 * y) % 12;
                        var v = 1 - Math.abs(w - 6) / 6;
                        shine[m] = state[m] === 2 ? 0.7 + 0.3 * v : 0.4 + 0.6 * v;
                    }
                }
            }
            if (phase === "writing") {
                // The newest token breathes over eight frames, brightest first: the one
                // cell that says a token just landed. It also scales up with the pulse,
                // by half the gap at most so it never touches its neighbours.
                pulse = 1 - (shownFrame % 8) / 7;
                state[filled - 1] = 3;
                shine[filled - 1] = 0.35 + 0.65 * pulse;
                if (speculative) {
                    for (var j = 1; j < 3; j++) {
                        var edge = filled - 1 - j;
                        if (edge >= 0) {
                            state[edge] = 3;
                            shine[edge] = 0.5 + 0.5 * pulse;
                        }
                    }
                }
            }
            break;
        }
        default:
            break;
        }
        return { state: state, shine: shine, pulse: pulse };
    }

    // The frame's turn animation: "" none, "comet" a model is loading (kept
    // running while it is), "pulse" a request arrived, "trace" a turn
    // completed. Edged off phaseChanged; trace only follows a real turn, not
    // a finished model load.
    property string rimAnim: ""
    property int rimStep: 0
    property string lastPhase: phase
    readonly property int pulseSteps: 24   // 1.2 s at 50 ms
    readonly property int traceSteps: 40   // 2.0 s
    readonly property int traceFade: 16    // 0.8 s
    readonly property int cometSteps: 20   // one circle a second

    onPhaseChanged: {
        frame = 0;
        if (motion && rim !== "error" && rim !== "update") {
            if (phase === "loading" && glyph.lastPhase !== "loading") {
                glyph.rimAnim = "comet";
                glyph.rimStep = 0;
            } else if (phase === "reading" && glyph.lastPhase !== "reading") {
                glyph.rimAnim = "pulse";
                glyph.rimStep = 0;
            } else if (phase === "ready"
                && (glyph.lastPhase === "reading" || glyph.lastPhase === "writing")) {
                glyph.rimAnim = "trace";
                glyph.rimStep = 0;
            }
        }
        if (phase !== "loading" && glyph.rimAnim === "comet") {
            glyph.rimAnim = "";
            // Paint without a rim animation clears the canvas: otherwise the last
            // comet frame stays drawn over the border until the timer next runs,
            // and it stops running with the animation.
            rimCanvas.requestPaint();
        }
        glyph.lastPhase = phase;
    }

    Timer {
        interval: 100
        repeat: true
        running: glyph.animated
        onTriggered: glyph.frame++
    }

    Timer {
        interval: 50
        repeat: true
        running: glyph.rimAnim !== ""
        onTriggered: {
            glyph.rimStep++;
            if (glyph.rimAnim === "trace" && glyph.rimStep >= glyph.traceSteps + glyph.traceFade) {
                glyph.rimAnim = "";
            } else if (glyph.rimAnim === "pulse" && glyph.rimStep >= glyph.pulseSteps) {
                glyph.rimAnim = "";
            }
            rimCanvas.requestPaint();
        }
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

    Canvas {
        id: rimCanvas
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d");
            ctx.reset();
            if (glyph.rimAnim === "") {
                return;
            }
            var bw = glyph.border;
            var side = glyph.size - bw;
            var r = glyph.size * 0.18;
            var per = 4 * (side - 2 * r) + 2 * Math.PI * r;
            // Qt Quick's Canvas 2D context has no roundRect (the browser prototypes do):
            // the same path through arcTo.
            function framePath() {
                var x = bw / 2, y = bw / 2, w = side, h = side;
                ctx.beginPath();
                ctx.moveTo(x + r, y);
                ctx.lineTo(x + w - r, y);
                ctx.arcTo(x + w, y, x + w, y + h, r);
                ctx.lineTo(x + w, y + h - r);
                ctx.arcTo(x + w, y + h, x, y + h, r);
                ctx.lineTo(x + r, y + h);
                ctx.arcTo(x, y + h, x, y, r);
                ctx.lineTo(x, y + r);
                ctx.arcTo(x, y, x + w, y, r);
                ctx.closePath();
            }
            // The frame as eight pieces: a straight run of side - 2r, then a quarter
            // arc of r·π/2, around. pointAt walks them by distance, which is how the
            // comet places its arc: this Canvas drops strokes that set lineDashOffset,
            // so the position is computed rather than offset in the dash pattern.
            var L = side - 2 * r;
            var A = Math.PI * r / 2;
            function pointAt(s) {
                var x = bw / 2, y = bw / 2;
                while (s >= per) {
                    s -= per;
                }
                // Each pair is the straight run then the quarter arc: t < L is on the
                // run, past it on the arc.
                var pair = Math.floor(s / (L + A));
                var t = s - pair * (L + A);
                var straight = t < L;
                var q = t - (straight ? 0 : L);
                if (pair === 0) {
                    return straight ? { x: x + r + t, y: y }
                        : { x: x + side - r + r * Math.sin(q / r), y: y + r - r * Math.cos(q / r) };
                }
                if (pair === 1) {
                    return straight ? { x: x + side, y: y + r + t }
                        : { x: x + side - r + r * Math.cos(q / r), y: y + side - r + r * Math.sin(q / r) };
                }
                if (pair === 2) {
                    return straight ? { x: x + side - r - t, y: y + side }
                        : { x: x + r + r * Math.sin(q / r), y: y + side - r + r * Math.cos(q / r) };
                }
                return straight ? { x: x, y: y + side - r - t }
                    : { x: x + r - r * Math.cos(q / r), y: y + r - r * Math.sin(q / r) };
            }
            ctx.lineWidth = bw;
            ctx.lineCap = "round";
            ctx.lineJoin = "round";
            ctx.strokeStyle = Kirigami.Theme.highlightColor;
            var u = glyph.rimStep;
            if (glyph.rimAnim === "comet") {
                // A third of the perimeter, one circle a second, while it loads.
                var from = ((u / glyph.cometSteps) % 1) * per;
                var len = 0.3 * per;
                ctx.globalAlpha = 0.95;
                ctx.beginPath();
                for (var k = 0; k <= 48; k++) {
                    var pt = pointAt(from + len * k / 48);
                    if (k === 0) {
                        ctx.moveTo(pt.x, pt.y);
                    } else {
                        ctx.lineTo(pt.x, pt.y);
                    }
                }
                ctx.stroke();
            } else if (glyph.rimAnim === "pulse") {
                ctx.globalAlpha = 0.9 * Math.sin(Math.PI * Math.min(1, u / glyph.pulseSteps));
                framePath();
                ctx.stroke();
            } else {
                // The frame drawn around from the top left, then faded back.
                var p = Math.min(1, u / glyph.traceSteps);
                ctx.setLineDash([(1 - (1 - p) * (1 - p)) * per, per]);
                ctx.globalAlpha = u > glyph.traceSteps
                    ? 0.9 * (1 - (u - glyph.traceSteps) / glyph.traceFade) : 0.9;
                framePath();
                ctx.stroke();
            }
        }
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
            scale: glyph.map.state[k] === 3 ? 1 + glyph.gap / glyph.cell * glyph.map.pulse : 1
            Behavior on opacity {
                NumberAnimation { duration: glyph.motion ? 160 : 0 }
            }
            Behavior on scale {
                NumberAnimation { duration: glyph.motion ? 160 : 0 }
            }
            Behavior on color {
                ColorAnimation { duration: glyph.motion ? 160 : 0 }
            }
        }
    }
}
