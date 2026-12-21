# Icon animation concepts

Prototypes behind the shipped icon (`../package/contents/ui/Glyph.qml`), kept as the record of
what was compared and why the context map won.

Open `index.html` in a browser: five concepts, each at 132, 48 and 28 px, driven by one scripted
15 s turn (idle, queued, a slot restored from disk, a prefill with the cache reused, a decode
half speculative, done) so the phases compare side by side. `?t=<seconds>` opens the loop frozen
at a moment.

`concepts.js` is the shared scenario and the five `pose()` bodies; `snap.html?t=` draws only the
five grids, which is how `frame-*.png` were made (`google-chrome --headless=new
--screenshot=frame-5.6.png --window-size=920,180 "file://…/snap.html?t=5.6"`). The frames are
at t = 0.8 idle, 2.0 queued, 3.2 restore, 5.6 prefill, 8.3 decode, 11.5 done.

The shipped icon is concept C (context map) with concept A's accent rule: the cells the prompt
cache holds are tinted, the rest stay in the text colour.
