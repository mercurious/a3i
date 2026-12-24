# Icon animation concepts

Prototypes behind the shipped icon (`../package/contents/ui/Glyph.qml`), kept as the record of
what was compared and why the context map won.

Open `index.html` in a browser: five concepts, each at 132, 48 and 28 px, driven by one scripted
15 s turn (idle, queued, a slot restored from disk, a prefill with the cache reused, a decode
half speculative, done) so the phases compare side by side. `?t=<seconds>` opens the loop frozen
at a moment.

`concepts.js` is the shared scenario and the `pose()` and `rim()` bodies; `snap.html?t=&r=` draws
only the grids — the five concepts at `t` and the five rim prototypes at `r` — which is how the
`frame-*.png` were made (`google-chrome --headless=new --screenshot=frame-5.6.png
--window-size=920,180 "file://…/snap.html?t=5.6"`). The phase frames are at t = 0.8 idle,
2.0 queued, 3.2 restore, 5.6 prefill, 8.3 decode, 11.5 done; `frame-rims-*.png` at
r = 11.5 / 12.2 / 13.0 inside the done segment.

The shipped icon is concept C (context map) with concept A's accent rule: the cells the prompt
cache holds are tinted, the rest stay in the text colour.

The rim prototypes (F1–F5) put a completion animation on the frame — an accent glow that runs
around it when a turn finishes — drawn over a copy of the shipped glyph (`Shipped` in
`concepts.js`, which mirrors `Glyph.qml`'s map, sweep, field and pulse). `Glyph.qml` took F1 for
loading a model, F2 for a completed turn and, since 12-23, F4 for reading a prompt, looped and
turned to run from the top down. The done segment runs 11.2–14.2 s of the loop for watching them.

## The second round: the popup map, and the frame's wall — `map.html`

Open `map.html` in a browser. It answers the two things the first round left open.

**The map (M1–M5).** The grid taken to the full width of the popup (428 px inside its margins)
as a detailed map of the engine's work, not the icon's 6×6 summary. One scripted turn, the same
shape as above (`mapScenario`), and only telemetry the widget already reads — `/slots` for what
the context holds and where each token came from, `/a3i/status` for the slice in force, the
submissions a second and the share of time the GPU spent in paced submissions. M5 asks for one
more source, the request history the governor already serves at `/a3i/requests`. Five cells:
the context as a field (M1), as a cross-section of the window with its bands drawn to scale
(M2), as the pacer's own weave (M3), as one filled coastline (M4), and as a scrollback of the
last minute (M5). The grid selector takes the density up and down; the frame selector changes
the wall underneath them all. At the bottom, a mock of the popup at its real width with the map
under the header and above the model rows, and a lab of the frame rules beside Breeze's own icons.

`map.js` is that scenario and the five classes; `snap-map.html?t=` draws the five maps at `t`
and is how the `map-frame-*.png` were made (`google-chrome --headless=new --screenshot=snap-map.png
--window-size=1620,1150 "file://…/snap-map.html?t=5.6"`, then one row cropped per phase):
`map-frame-prefill.png` at t = 5.6, `map-frame-decode.png` at 8.3, `map-frame-done.png` at 12.2,
`map-frame-border.png` the border lab from `map.html`.

**The wall.** `Glyph.qml` strokes the frame at `max(1, round(size/12))` — 2 px at the panel's
22 px, 3 px at 34 px, and at a popup's width, where the rule has no upper bound, 35 px. Breeze's
own panel icons at 22 px draw a *filled* wall one pixel thick: `knotes` (the Post-it) is
`M 3,3 … M 4,4 …`, the difference of two rectangles one unit in. The lab compares the shipped
rule with a cap at 2 px, a `√size / 3.4` rule capped at 2, and a hairline (1 px, 1.5 px at a
popup's width), the a3i icon beside knotes and a window at 22 and 28 px, and the map's corner at
its own size. **Shipped on 12-21:** the `√size / 3.4` rule capped at 2 px (`Glyph.qml`'s
`border`), and M1's context field as the popup's map — `Glyph.qml` in `field` mode, as wide as
the popup (`main.qml`, cells about 15 px). M2–M5 stayed concepts.

## The third round: speed at a glance — `speed.html`

Open `speed.html` in a browser. The question: can the owner glance at the corner and tell whether
the engine is running **fast, about as fast as it usually does, or slow** — without numbers. The
verdict is the recent turns against **the model's own benchmark**, which the widget already keeps per
model; the rates themselves come from the `timings` the governor already serves at `/a3i/requests`.
So the channel needs no new data, only a comparison.

The scenario (`speed.js`) runs three turns at three speeds — a turn while another job has the GPU
(13 tok/s against a benchmark of 28), a normal turn (27), a turn with proposals (44) — and an idle
stretch after each, long enough to compare the icons **at rest** while their verdicts differ. The
freeze selector jumps to those moments; the panel strip at the top draws all five at the panel's own
22 px, in the 4×4 grid the shipped rule picks below 34 px, beside a window and the Post-it for scale.
`snap-speed.html` is the same sheet as a still at t = 10.3 / 17.4 / 23.3 (the three verdicts at rest)
and t = 8.0 / 15.0 / 21.5 (the three live rates), which is how `snap-speed.png` and
`panel-verdicts.png` were made (`google-chrome --headless=new --screenshot=… --window-size=1044,1200
"file://…/snap-speed.html"`, `speed.html?t=` for the strips).

Five channels, each over the shipped glyph: **S1** makes the resident bottom row the gauge (its lit
count is the verdict, the cells past the benchmark notch positive); **S2** draws nothing new and lets
the whole map gain brightness with speed; **S3** holds three pips at the top right, one/two/three lit;
**S4** rides the frame's top edge with an accent pip, left slow and right fast; **S5** draws no
resting channel at all and scales the shimmer and the newest-token pulse to the live rate.

The stills found two things. **S3 collapses at 4×4**: the pips rule leaves only two cells there, so
average and fast are the same icon at panel size. **S4's pip must not be drawn in the frame's own
colour** — at slow and average it was invisible against the border; it is accent, positive past the
benchmark. At 22 px the pip is also only two pixels of the wall: legible, but the faintest of the five.
`Glyph.qml` never paints its rim canvas while the icon is at rest, so S4 needs that to hold a verdict.

## The fourth round: the background as the speedometer — `speed2.html`

Open `speed2.html` in a browser. The owner's direction for the second idea: don't add a mark — make
the **grey background tiles** themselves the meter. They take a contrasting warm hue and **stand at a
height proportional to the token rate**, the top row the fastest speed benched on the system, the
scale skewed upward so some warm cells always peek from behind the context and cache tiles, which
keep filling the grid from the lower left in front. The glance is how far up the warm stands behind
the map: **the whole way, half way, one row peeking, or so slow that only the context and cache tiles
show**. The animation is the ebb and flow of that edge.

The scenario (`speed2.js`) holds **one conversation throughout** (about three rows of map, 2,400→2,700
tokens) so the map's height is the same in every turn, and runs four turns at four speeds — 4, 9, 15
and 28 tok/s against a system best of 20 (the field's top row) — each ending at a rest moment that is
one of the four glances. The field rides the live rate while a turn runs and holds the recent average
at rest, so the edge visibly ebts after a turn ends. The freeze selector jumps to all eight moments.

Five treatments of that one field: **W1 Ebb** a flat warm field with a bright crest row; **W2 Tide**
the same with the crest drifting along a slow wave across the columns (the ebb made liquid); **W3
Ember** the field cooling downward from a hot crest in a second warm hue (`COL.ember`) to deep amber
at the bottom; **W4 Two scales** the crest turning positive over the loaded model's own benchmark row,
so absolute speed and this model's usual read in one edge; **W5 Crest line** only the crest row drawn,
everything under it left as the shipped dim floor.

At panel size (`snap-speed2-panel.html`, zoomed 4× for the stills): the four glances read at 22 px in
all five; the map's blue/green tiles stay distinct from the warm field, and W4's positive crest is the
only one that adds a fourth colour to a grid that already carries three. The open costs the stills
show: the warm field is the same hue family as the update states' orange (compiling fills the grid in
orange from the lower left), and W2 means an icon that is never quite still while a model is resident.
`snap-speed2.png` is the five cards at a rest moment and `speed2-panel.png` the four verdicts at 22 px
(`google-chrome --headless=new --screenshot=snap-speed2.png --window-size=1044,1560
"file://…/speed2.html?t=27.5"`, `…--window-size=1400,740 "file://…/snap-speed2-panel.html"`).

**Chosen on 12-23: W1 with a warm of its own.** The owner picked the plain ebb and a distinct ember
rather than Breeze's neutral orange, so the update states keep theirs. Ported to `Glyph.qml` as cell
state 5 in `Qt.hsva(0.07, 0.75, …)`, bright amber on a dark theme and deep amber on a light one.
Porting moved the curve: the benchmarks kept on this machine span an order of magnitude (Gemma 316,
Inkling 106, Qwen4 27 tok/s written), so a `share^0.6` scale leaves the model in daily use behind the
map at its own usual, where the glance reads as "very slow" whatever happens. The shipped scale lifts
the share with `share^0.45`, which puts Qwen4's usual at the map's top edge, its turns with
proposals a row above, a turn while another job has the GPU behind the map, and the model that owns
the ceiling at the top row (`main.qml`'s `speed`). The ebb needs no wave of its own in QML: the cells
fade between the ten-frames-a-second steps, and `speed` itself rides the live rate during a write.

## The fifth round: a surface that moves — `speed3.html`

Open `speed3.html` in a browser. The owner's brief for the shipped field (W1, 12-23): instead of a
flat top, the small fluctuations in the token rate should show as **ups and downs along the top of
the warm field**, the pattern drifting **left** as time passes while the pixels of the warm body
drift **right** — two currents in one grid. The scenario is speed2's (one conversation, turns at 4,
9, 15 and 28 tok/s against a system best of 20) with a deterministic wobble inside each working
stretch, sampled every 0.55 s, so a pattern step moves one column every half second — a five-frame
glide at the icon's ten frames a second, not a jump.

Five surfaces, drawn by the same field code with a per-column level instead of one flat one:
**F1 Trace** stores the live rate, one sample per column, newest at the right — the hills are
samples that really dipped, and at rest the last turn's wobble scrolls off to the left.
**F2 Swell** stores nothing: a travelling wave whose height is the spread of the last few samples,
so a steady turn lies flat and the hills say *bumpy*, not *this dipped here* — the cheapest port.
**F3 Counterflow** is F1's surface plus the brief's second current: bands of gold (the shipped
glint colour) glide right through the warm body under the crest.
**F4 Steps** keeps F1's trace but quantizes each column to whole rows: at the panel's 4×4, where a
trace holds barely two samples, it is what the icon can honestly carry.
**F5 Wake** draws no samples at all: each turn boundary (reading starts, writing starts, done)
launches one bump the size of the jump, which glides left and flattens — the calmest at rest, and
blind to a turn's internal wobble.

The sheet's two moving exhibits: the drift strip (F1's trace and F3's bands frozen 0.275 s apart —
half a sample — so the left step and the right slide are both visible in stills), and the popup-
width strips: the same surfaces at 30 × 6 cells, where 30 samples read about sixteen seconds back
and the trace is a landscape instead of a slope. Each is drawn under the loaded conversation (2,400
of 8,192 tokens — the map covers five rows and the surface keeps only its crest row) and under a
short one (800 tokens — the whole landscape exposed). **How much of the surface the conversation
hides is the round's central cost**: a long conversation buries the meter it was added for.
`snap-speed3.png` is the sheet at t = 20.5 — writing at 15 tok/s, the wobble at its fullest
(`chromium-browser --headless=new --screenshot=snap-speed3.png --window-size=1044,4200
"file://…/speed3.html?t=20.5"`). No choice yet: the five await the owner's eye.
