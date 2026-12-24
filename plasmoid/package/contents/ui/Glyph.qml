pragma ComponentBehavior: Bound

import QtQuick

import org.kde.kirigami as Kirigami

// a3i's state as a grid of cells in a rounded frame, drawn in the theme's
// text colour. With a model loaded the grid is the model's context: the
// bottom row is lit while the model is resident, and tokens in the context
// fill the map upward from it — cells the prompt cache already holds in the
// accent colour, tokens that must be read in the text colour. So at rest the
// icon shows how much context the next request rides on and how much of it
// is already cached. Behind the map, the cells the context has not reached
// stand as a speedometer: an ember field whose height follows the engine's
// speed (`speed`, 0..1, the average of the recent turns divided by the
// fastest rate benched on this machine, skewed so slow still shows a
// crest), the context and cache tiles in front. At a glance: the field to
// the top row is fast, half way is the usual, one row peeking above the
// map is slow, hidden behind it is very slow. The map's height is the same
// across turns, so what moves is the field's edge: it rides the live rate
// while a turn runs and glints out when it ends.
// While the engine works the whole grid shimmers: reading
// a prompt sends a band of light across it diagonally, writing sets the
// filled map shimmering as one moving field, newest tokens brightest, with
// the newest breathing brighter and larger — three together when the slot
// decodes speculatively. The shimmer does not depend on how full the map is:
// the icon is busy whenever the engine is. Motion is stepped, ten frames a
// second, with fades between frames, and only while something happens; with
// animations off each state is one still frame.
// a3i itself has two motions of its own, in rings about the grid's centre
// rather than along it: starting, rings open outward in the text colour;
// updating, rings close inward in orange. While an update compiles the grid
// is its progress bar instead: orange cells fill it from the lower left, and
// the one being built pulses.
// The icon's grid is 6×6 when it is large enough and 4×4 when it is not.
// With `field` set the item is instead a map: the same drawing over the whole
// of a wide surface (the popup's map of the engine's work), with as many
// columns and rows of cells about that many pixels across as its width and
// height hold. Cells there are drawn without fades between frames, since
// hundreds of them animated at ten frames a second is more than the shell
// should carry for a texture.
// The frame's wall follows the panel's other icons: Breeze draws its own at
// one pixel thick at 22 px, so the wall is √(short side)/3.4, never more than
// two pixels whatever the surface. The frame turns red for an error and
// orange for an update under way or needing a password. Otherwise it says
// what the engine does, by colour and by motion: while a model loads a comet
// of accent light circles it; while a prompt is read it is tinted in the
// accent colour and two arcs run down its sides to meet at the bottom, again
// and again; while an answer is written, most of a turn, it is in the
// positive colour of the newest token and only breathes; and when a turn
// completes it redraws itself around in that colour and fades (a sign-off).
Item {
    id: glyph

    property string phase: "empty"
    property string rim: phase === "error" ? "error" : ""
    // An error or update frame is the whole message: a turn animation does not overlay it.
    onRimChanged: {
        rimAnim = rim === "" && motion ? phaseAnim() : "";
        rimStep = 0;
        rimCanvas.requestPaint();
    }
    property int size: 22
    property int frame: 0
    // A map rather than an icon: cells about this many pixels wide, the grid as
    // large as the item. 0: the icon's own 6×6 or 4×4 grid.
    property int field: 0
    readonly property bool wide: field > 0
    // The frame's metrics follow the shorter side, so a wide map gets the same
    // wall as an icon of that height.
    readonly property int side: wide ? Math.min(width, height) : size
    // The loaded slot's context: tokens it holds, of those the ones the
    // prompt cache keeps, and the slot's size. 0 without a loaded model.
    property int ctxUsed: 0
    property int ctxCached: 0
    property int ctxCap: 0
    // The slot is decoding with draft proposals, so a verified group is three tokens.
    property bool speculative: false
    // The engine's speed as a share of the fastest rate benched on this machine,
    // 0..1. The height of the
    // ember field behind the context map.
    property real speed: 0
    property real lastSpeed: 0
    property real drift: 0
    // The field's edge is not one flat level but a trace of the rate: one
    // sample of `speed` every half second, newest at the right edge. As a
    // sample ages it steps one column left, so a run where the rate dipped
    // reads as a valley gliding left through the field
    // (plasmoid/concepts/speed3.html, F3 chosen 12-24). Columns the trace
    // has not reached stand at its oldest sample.
    property var trace: []
    property int traceTick: 0
    // The phase of the body's gold bands, in columns: they glide right
    // through the whole turn, while the trace's hills glide left.
    property real flow: 0
    readonly property bool cooling: phase === "ready" && motion && lastSpeed > 0 && frame < 9
    // Which world the icon is drawn in: the field is bright in a dark theme and
    // a deep amber in a light one, so it never competes with the frame.
    readonly property bool onDark: Kirigami.Theme.backgroundColor.hslLightness < 0.5
    // Percent of an update's build done, drawn in the updating phase; -1 when it is not compiling.
    property int buildProgress: -1

    implicitWidth: size
    implicitHeight: size
    opacity: phase === "offline" && rim !== "update" ? 0.4 : 1

    readonly property bool motion: Kirigami.Units.longDuration > 0
    readonly property bool animated: visible && motion
        && (cooling || ["starting", "updating", "loading", "reading", "writing"].indexOf(phase) !== -1)
    // With animations off each moving phase shows one still frame.
    readonly property int shownFrame: motion ? frame : (phase === "loading" ? Math.ceil(n * n / 2) : 0)

    readonly property int n: size >= 34 ? 6 : 4
    readonly property int gap: wide ? 1 : Math.max(1, Math.round(size / (n * 3.4)))
    // One pixel at the panel's 22 px, like Breeze's own icons; two at most.
    readonly property int border: Math.max(1, Math.min(2, Math.round(Math.sqrt(side) / 3.4)))
    readonly property int radius: Math.min(12, Math.round(side * 0.18))
    readonly property int padding: wide ? border + 5 : border + Math.max(1, Math.round(size / 12))
    readonly property int areaW: width - 2 * padding
    readonly property int areaH: (wide ? height : size) - 2 * padding
    readonly property int cols: wide
        ? Math.max(4, Math.floor((areaW + gap) / (field + gap))) : n
    readonly property int rows: wide
        ? Math.max(3, Math.floor((areaH + gap) / (field + gap))) : n
    readonly property int cellW: wide
        ? Math.max(1, Math.floor((areaW - (cols - 1) * gap) / cols))
        : Math.max(1, Math.floor((areaH - (n - 1) * gap) / n))
    readonly property int cellH: wide
        ? Math.max(1, Math.floor((areaH - (rows - 1) * gap) / rows))
        : cellW
    readonly property int offsetX: padding + Math.floor(
        (areaW - (cols * cellW + (cols - 1) * gap)) / 2)
    readonly property int offsetY: padding + Math.floor(
        (areaH - (rows * cellH + (rows - 1) * gap)) / 2)

    // Per cell from the bottom left, upward, for the frame shown: `state`
    // picks the colour (0 unlit, 1 resident, 2 held by the prompt cache, 3 the
    // token just written, 4 an update, 5 the speed field, 6 a glint on it)
    // and `shine` the opacity. The map is the
    // context; the shimmer is the engine: while reading, a band of light
    // crosses the whole grid one cell a frame along its diagonals; while
    // writing, the filled cells shimmer as one moving field that peaks on the
    // newest, and the newest breathes brighter and larger.
    readonly property var map: {
        var total = cols * rows;
        var state = new Array(total);
        var shine = new Array(total);
        state.fill(0);
        shine.fill(0.15);
        var f = shownFrame;
        var pulse = 0;
        switch (phase) {
        case "starting":
        case "updating": {
            if (phase === "updating" && buildProgress >= 0) {
                var built = Math.min(total - 1, Math.floor(total * buildProgress / 100));
                for (var b = 0; b <= built; b++) {
                    state[b] = 4;
                    shine[b] = 1;
                }
                shine[built] = 0.25 + 0.75 * Math.abs(f % 10 - 5) / 5;
                break;
            }
            // Ring 0 is the centre. The ring at the head is full, the one it left
            // half, and two dark steps part one sweep from the next.
            var outward = phase === "starting";
            var rings = Math.ceil(Math.max(cols, rows) / 2);
            var head = Math.floor(f / (wide ? 1 : 3)) % (rings + 2);
            for (var c = 0; c < total; c++) {
                var ring = Math.floor(Math.max(Math.abs(2 * (c % cols) - cols + 1),
                    Math.abs(2 * Math.floor(c / cols) - rows + 1)) / 2);
                var behind = head - (outward ? ring : rings - 1 - ring);
                if (behind === 0 || behind === 1) {
                    state[c] = outward ? 1 : 4;
                    shine[c] = behind === 0 ? 1 : 0.5;
                }
            }
            break;
        }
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
                ? cols + Math.round((total - cols) * Math.min(1, ctxUsed / ctxCap))
                : cols;
            filled = Math.min(total, filled);
            var cachedShare = ctxUsed > 0 ? Math.min(1, ctxCached / ctxUsed) : 0;
            var accent = Math.min(filled, Math.round(filled * cachedShare));
            for (var k2 = 0; k2 < filled; k2++) {
                state[k2] = k2 < accent ? 2 : 1;
                shine[k2] = 1;
            }
            // Only the exposed part of the field catches light. Its edge is a
            // trace, not one level: each column stands at the rate half a second
            // per column back, so a dip in the answer rate is a valley that
            // glides left as it ages. A diagonal glint still runs through the
            // copper body and breaks gold at the crest, and bands of gold glide
            // right through the body under the surface: the two currents, pixels
            // right and hills left (`plasmoid/concepts/speed3.html`, F3).
            var rate = cooling ? lastSpeed : phase === "ready" ? 0 : speed;
            if (rate > 0) {
                // Columns the trace has not reached yet stand at its oldest
                // sample, so a fresh turn starts from where the last left off.
                var levels = new Array(cols);
                var oldest = trace.length ? trace[0] : rate;
                for (var c2 = 0; c2 < cols; c2++) {
                    var s = c2 - cols + trace.length;
                    levels[c2] = s >= 0 ? trace[s] : oldest;
                }
                var bandPeriod = Math.min(cols, 9);
                for (var col = 0; col < cols; col++) {
                    var level = levels[col] * rows;
                    var top = Math.min(rows, Math.ceil(level));
                    for (var row = 0; row < top; row++) {
                        var i = row * cols + col;
                        if (i < filled) {
                            continue;
                        }
                        var depth = level - row;
                        if (depth <= 0) {
                            continue;
                        }
                        var crest = depth <= 1;
                        var light = 0;
                        var fade = 1;
                        if (cooling) {
                            // A last catch of light, staggered across the grid.
                            var age = f - (3 * col + 2 * row) % 5;
                            light = Math.max(0, 1 - Math.abs(age) / 2);
                            fade = Math.min(1, (5 - age) / 5);
                        } else if (animated && phase === "writing") {
                            var wave = (drift + 1.7 * row - col + cols) % 5;
                            light = Math.pow(Math.max(0, 1 - Math.abs(wave - 2.5) / 1.45), 2);
                        }
                        // The body's current: one band of gold every bandPeriod
                        // columns, moving right with `flow`.
                        var band = ((col - flow) % bandPeriod + bandPeriod) % bandPeriod;
                        var rolling = Math.abs(band - bandPeriod / 2) < 0.6;
                        if (fade > 0) {
                            var lit = light > 0.38 || rolling;
                            state[i] = lit ? 6 : 5;
                            var base = crest ? 0.35 + 0.36 * depth : 0.32;
                            shine[i] = 0.15 + fade * (base - 0.15 + (1 - base)
                                * Math.max(light, rolling ? 0.85 : 0));
                        }
                    }
                }
            }
            if (animated && phase !== "ready") {
                for (var m = 0; m < total; m++) {
                    var x = m % cols;
                    var y = Math.floor(m / cols);
                    if (phase === "reading") {
                        // The sweep crosses the field too, but brightens it instead of
                        // overwriting it: the meter keeps its level while the reading
                        // band passes through.
                        var near = Math.abs(x + y - frame % (cols + rows));
                        if (state[m] === 5) {
                            if (near === 0) {
                                state[m] = 6;
                                shine[m] = 1;
                            } else if (near === 1) {
                                shine[m] = 0.78;
                            }
                        } else {
                            shine[m] = near < 2 ? (state[m] === 0 ? 0.45 : 1)
                                : state[m] === 0 ? 0.15 : state[m] === 2 ? 0.55 : 0.7;
                        }
                    } else if (state[m] === 1 || state[m] === 2) {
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

    // The frame's animation over its colour: "" none, "comet" a model is
    // loading and "converge" a prompt is being read, both kept running while
    // that lasts, "trace" a turn completed. Edged off phaseChanged; trace only
    // follows a real turn, not a finished model load. Writing has none: its
    // breath is the frame's own colour, on the grid's timer.
    property string rimAnim: ""
    property int rimStep: 0
    property string lastPhase: phase
    // A function: as a property it would still hold the last phase's in onPhaseChanged.
    function phaseAnim() {
        return phase === "loading" ? "comet" : phase === "reading" ? "converge" : "";
    }
    readonly property int convergeSteps: 32   // 1.6 s at 50 ms
    readonly property int traceSteps: 40   // 2.0 s
    readonly property int traceFade: 16    // 0.8 s
    readonly property int cometSteps: 20   // one circle a second

    onPhaseChanged: {
        if (phase !== "ready" || !visible || !motion) {
            lastSpeed = 0;
            drift = 0;
        }
        if (phase === "empty" || phase === "offline" || phase === "error") {
            trace = [];
            traceTick = 0;
            flow = 0;
        }
        frame = 0;
        if (motion && rim === "") {
            glyph.rimAnim = phase === "ready"
                && (glyph.lastPhase === "reading" || glyph.lastPhase === "writing") ? "trace" : phaseAnim();
            glyph.rimStep = 0;
            // Paint without a rim animation clears the canvas: otherwise the last
            // frame drawn stays over the border, since the timer stops with it.
            rimCanvas.requestPaint();
        }
        glyph.lastPhase = phase;
    }

    Timer {
        interval: 100
        repeat: true
        running: glyph.animated
        onTriggered: {
            if (glyph.phase === "reading" || glyph.phase === "writing") {
                glyph.lastSpeed = glyph.speed;
                // One column of the field's edge every half second, oldest at
                // the left; and the body's gold bands keep gliding right
                // through the whole turn, not only while writing.
                if (++glyph.traceTick % 5 === 0) {
                    glyph.trace = glyph.trace.concat([glyph.speed]).slice(-glyph.cols);
                }
                glyph.flow = (glyph.flow + 0.18 + glyph.speed * 0.3) % Math.min(glyph.cols, 9);
                if (glyph.phase === "writing") {
                    glyph.drift = (glyph.drift + 0.2 + glyph.speed * 0.48) % 5;
                }
            }
            glyph.frame++;
        }
    }

    Timer {
        interval: 50
        repeat: true
        running: glyph.rimAnim !== ""
        onTriggered: {
            glyph.rimStep++;
            if (glyph.rimAnim === "trace" && glyph.rimStep >= glyph.traceSteps + glyph.traceFade) {
                glyph.rimAnim = "";
            }
            rimCanvas.requestPaint();
        }
    }

    Rectangle {
        anchors.fill: parent
        color: "transparent"
        radius: glyph.radius
        border.width: glyph.border
        // Reading leaves the light to its arcs; writing breathes once in 3.2 s.
        border.color: glyph.rim === "error" ? Kirigami.Theme.negativeTextColor
            : glyph.rim === "update" ? Kirigami.Theme.neutralTextColor
            : glyph.phase === "reading" ? Qt.alpha(Kirigami.Theme.highlightColor, glyph.motion ? 0.5 : 1)
            : glyph.phase === "writing" ? Qt.alpha(Kirigami.Theme.positiveTextColor,
                0.6 + 0.4 * Math.abs(glyph.shownFrame % 32 - 16) / 16)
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
            // The frame as a path and its perimeter on any rectangle: a straight
            // run of side − 2r, then a quarter arc of r·π/2, around. Qt Quick's
            // Canvas 2D context has no roundRect (the browser prototypes do): the
            // same path through arcTo.
            var fw = width - bw;
            var fh = height - bw;
            var r = Math.min(glyph.radius, fw / 2, fh / 2);
            var runs = [fw - 2 * r, fh - 2 * r, fw - 2 * r, fh - 2 * r];
            var arc = Math.PI * r / 2;
            var per = runs[0] + runs[1] + runs[2] + runs[3] + 4 * arc;
            function framePath() {
                var x = bw / 2, y = bw / 2;
                ctx.beginPath();
                ctx.moveTo(x + r, y);
                ctx.lineTo(x + fw - r, y);
                ctx.arcTo(x + fw, y, x + fw, y + fh, r);
                ctx.lineTo(x + fw, y + fh - r);
                ctx.arcTo(x + fw, y + fh, x, y + fh, r);
                ctx.lineTo(x + r, y + fh);
                ctx.arcTo(x, y + fh, x, y, r);
                ctx.lineTo(x, y + r);
                ctx.arcTo(x, y, x + fw, y, r);
                ctx.closePath();
            }
            // pointAt walks the four pairs (run then quarter arc) by distance, which
            // is how the comet places its arc: this Canvas drops strokes that set
            // lineDashOffset, so the position is computed rather than offset in the
            // dash pattern. Pair 0 is the top edge then the top-right corner, and so
            // on clockwise; each corner turns about its own centre.
            function pointAt(s) {
                var x = bw / 2, y = bw / 2;
                while (s >= per) {
                    s -= per;
                }
                for (var corner = 0; corner < 4; corner++) {
                    if (s < runs[corner]) {
                        var t = s;
                        if (corner === 0) { return { x: x + r + t, y: y }; }
                        if (corner === 1) { return { x: x + fw, y: y + r + t }; }
                        if (corner === 2) { return { x: x + fw - r - t, y: y + fh }; }
                        return { x: x, y: y + fh - r - t };
                    }
                    s -= runs[corner];
                    if (s < arc) {
                        var a = s / r;
                        var ca = Math.cos(a), sa = Math.sin(a);
                        if (corner === 0) { return { x: x + fw - r + r * sa, y: y + r - r * ca }; }
                        if (corner === 1) { return { x: x + fw - r + r * ca, y: y + fh - r + r * sa }; }
                        if (corner === 2) { return { x: x + r - r * sa, y: y + fh - r + r * ca }; }
                        return { x: x + r - r * ca, y: y + r - r * sa };
                    }
                    s -= arc;
                }
                return { x: x + r, y: y };
            }
            ctx.lineWidth = bw;
            ctx.lineCap = "round";
            ctx.lineJoin = "round";
            function arcAlong(from, to) {
                ctx.beginPath();
                for (var k = 0; k <= 48; k++) {
                    var pt = pointAt(from + (to - from) * k / 48);
                    if (k === 0) {
                        ctx.moveTo(pt.x, pt.y);
                    } else {
                        ctx.lineTo(pt.x, pt.y);
                    }
                }
                ctx.stroke();
            }
            ctx.strokeStyle = glyph.rimAnim === "trace"
                ? Kirigami.Theme.positiveTextColor : Kirigami.Theme.highlightColor;
            var u = glyph.rimStep;
            if (glyph.rimAnim === "comet") {
                // A third of the perimeter, one circle a second, while it loads.
                var from = ((u / glyph.cometSteps) % 1) * per;
                ctx.globalAlpha = 0.95;
                arcAlong(from, from + 0.3 * per);
            } else if (glyph.rimAnim === "converge") {
                // Two arcs leave the middle of the top edge together, one down each
                // side, and run into each other at the bottom. pointAt starts at the
                // left end of the top edge.
                var top = runs[0] / 2;
                var way = (u % glyph.convergeSteps) / glyph.convergeSteps * (0.5 * per + 0.2 * per);
                var tail = Math.max(0, way - 0.2 * per);
                var tip = Math.min(0.5 * per, way);
                ctx.globalAlpha = 0.95;
                arcAlong(top + tail, top + tip);
                arcAlong(top + per - tail, top + per - tip);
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
        model: glyph.cols * glyph.rows
        delegate: Rectangle {
            required property int index
            readonly property int column: index % glyph.cols
            readonly property int row: Math.floor(index / glyph.cols)
            // map counts from the bottom; index counts from the top row.
            readonly property int k: (glyph.rows - 1 - row) * glyph.cols + column
            x: glyph.offsetX + column * (glyph.cellW + glyph.gap)
            y: glyph.offsetY + row * (glyph.cellH + glyph.gap)
            width: glyph.cellW
            height: glyph.cellH
            color: glyph.map.state[k] === 3 ? Kirigami.Theme.positiveTextColor
                : glyph.map.state[k] === 2 ? Kirigami.Theme.highlightColor
                : glyph.map.state[k] === 4 ? Kirigami.Theme.neutralTextColor
                // The speed field: a warm of its own, distinct from the update
                // states' neutral orange — deep amber in a light theme. The
                // theme's own background says which world the icon is drawn in.
                : glyph.map.state[k] === 6 ? (glyph.onDark ? "#ffe594" : "#863507")
                : glyph.map.state[k] === 5 ? (glyph.onDark ? "#ff993e" : "#c7660b")
                : Kirigami.Theme.textColor
            opacity: glyph.map.shine[k]
            scale: glyph.map.state[k] === 3
                ? 1 + glyph.gap / glyph.cellW * glyph.map.pulse : 1
            // The icon fades between its ten-frames-a-second steps; a map of a
            // couple of hundred cells steps without them.
            Behavior on opacity {
                enabled: !glyph.wide
                NumberAnimation { duration: glyph.motion ? 160 : 0 }
            }
            Behavior on scale {
                enabled: !glyph.wide
                NumberAnimation { duration: glyph.motion ? 160 : 0 }
            }
            Behavior on color {
                enabled: !glyph.wide
                ColorAnimation { duration: glyph.motion ? 160 : 0 }
            }
        }
    }
}
