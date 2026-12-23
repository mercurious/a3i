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
