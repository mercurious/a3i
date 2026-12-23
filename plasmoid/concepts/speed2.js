"use strict";

/* ------------------------------------------------------------------ *
 * The background as the speedometer.
 *
 * Needs concepts.js and its palette; adds one second warm hue to COL.
 *
 * The empty cells stop being a dim floor and become a field in a warm
 * hue that rises and falls with the token rate: its top row is the
 * fastest speed benched on the system, and the scale is skewed upward
 * so some warm cells always peek from behind the context and cache
 * tiles, which keep filling the grid from the lower left in the
 * foreground. The glance is how far up the warm field stands behind the
 * map — all the way, half way, just peeking, or so slow that only the
 * context and cache tiles show at all. The animation is the ebb and
 * flow of that edge, which follows the live rate while a turn runs and
 * holds the average of the recent turns at rest.
 *
 * One conversation across all three turns, so the map's height is the
 * same in each and the difference between them is only the field: the
 * conversation fills about three of the six rows, and the field stands
 * at four (slow), five (average) or six (fast). The scale's top is the
 * fastest answer rate benched on this system, not the loaded model's
 * own benchmark — a model at its own best can still sit mid-grid if
 * another model runs faster.
 * ------------------------------------------------------------------ */
const SP2_T = 28;
const SP2_BEST = 20;          // the fastest answer rate benched on the system (Gemma)
const SP2_SEGS = [
  { name: "idle",    a: 0.0,  b: 1.0,  note: "resident; the field holds the last minute's average" },
  { name: "prefill", a: 1.0,  b: 3.2,  note: "reading 6,400 prompt tokens — another job has the GPU" },
  { name: "decode",  a: 3.2,  b: 8.0,  note: "writing 64 tokens at 4 tok/s (system's best is 20) — the field sinks behind the map" },
  { name: "idle",    a: 8.0,  b: 9.5,  note: "at rest: so slow that only the context and cache tiles show" },
  { name: "prefill", a: 9.5,  b: 11.5, note: "reading again — 5,888 of 6,400 reused from the cache" },
  { name: "decode",  a: 11.5, b: 15.0, note: "writing 64 tokens at 9 tok/s — the field climbs to just above the map" },
  { name: "idle",    a: 15.0, b: 16.5, note: "at rest: one row of warm peeking from behind the map" },
  { name: "prefill", a: 16.5, b: 18.5, note: "reading again — the cache carries the prompt" },
  { name: "decode",  a: 18.5, b: 22.0, note: "writing 96 tokens at 15 tok/s (this model's usual)" },
  { name: "idle",    a: 22.0, b: 23.5, note: "at rest: the field stands half way up" },
  { name: "prefill", a: 23.5, b: 25.0, note: "reading again" },
  { name: "decode",  a: 25.0, b: 27.0, note: "writing 64 at 28 tok/s with proposals — over the system's best (fast)" },
  { name: "idle",    a: 27.0, b: 28.0, note: "at rest: the field fills the grid to the top row" },
];
function sp2Seg(t) { return SP2_SEGS.find(s => s.a <= t && t < s.b) || SP2_SEGS[SP2_SEGS.length - 1]; }
function sp2(t, a, b) { return Math.min(1, Math.max(0, (t - a) / (b - a))); }

// The rate as a share of the system's best: four turns, 4, 9, 15 and 28 tok/s.
function rateAt(t) {
  if (t < 1.0) return 0.75;
  if (t < 3.2) return 0.32;                       // prefill, GPU shared: already sinking
  if (t < 9.5) return 0.2;                        // 4 of 20
  if (t < 11.5) return 0.5;
  if (t < 16.5) return 0.45;                      // 9 of 20
  if (t < 18.5) return 0.65;
  if (t < 23.5) return 0.75;                      // 15 of 20
  if (t < 25.0) return 0.85;
  if (t < 27.0) return 1.0;                       // 28 of 20, capped
  return 0.95;                                    // settles to the minute's average
}
// The field's share of the height, skewed upward so the ordinary range still
// stands high, with a floor so a fast model's grid never loses the field.
// The map stands about 2.7 rows tall here, so: 0.2 → behind the map (hidden),
// 0.45 → one row peeking, 0.75 → half way, 1.0 → the top row.
function fieldAt(share) {
  const skewed = Math.pow(Math.max(0, Math.min(1.1, share)), 0.9);
  return Math.max(0.12, Math.min(1, 0.12 + 0.88 * skewed));
}

function speed2Scenario(t) {
  const s = sp2Seg(t);
  const S = { t, phase: s.name, note: s.note,
              ctxCap: 8192, ctx: 2400, cached: 0, mtp: false,
              readFrac: 0, tokRate: -1,
              live: rateAt(t), avg: rateAt(t) };
  // The average lags the live rate: the field ebts after the turn.
  if (t >= 3.2 && t < 8.0) S.avg = 0.75 - 0.55 * sp2(t, 3.2, 7.5);
  else if (t >= 8.0 && t < 11.5) S.avg = 0.2 + 0.1 * sp2(t, 8.0, 11.5);
  else if (t >= 11.5 && t < 16.5) S.avg = 0.3 + 0.15 * sp2(t, 11.5, 16.0);
  else if (t >= 16.5 && t < 22.0) S.avg = 0.45 + 0.3 * sp2(t, 16.5, 21.5);
  else if (t >= 22.0 && t < 25.0) S.avg = 0.75;
  else if (t >= 25.0 && t < 27.0) S.avg = 0.75 + 0.2 * sp2(t, 25.0, 26.8);
  else if (t >= 27.0) S.avg = 0.95 - 0.05 * sp2(t, 27.0, 28.0);
  if (s.name === "prefill" && t < 11.5) { S.cached = 4096; S.readFrac = sp2(t, s.a, s.b); }
  if (s.name === "prefill" && t >= 11.5) { S.cached = 6016; S.readFrac = sp2(t, s.a, s.b); }
  if (s.name === "decode") {
    const u = sp2(t, s.a, s.b);
    S.cached = 4096; S.ctx = 2400 + Math.round(300 * u);
    S.tokRate = t < 9.5 ? 4 : t < 16.5 ? 9 : t < 23.5 ? 15 : 28;
    S.mtp = t >= 25.0;
  }
  if (s.name === "idle") { S.cached = 6016; S.ctx = 2400 + Math.round(288 * Math.min(4, Math.floor(t / 7))); }
  // One conversation throughout: the map's height is the same in every turn,
  // so the only difference between them is the field standing behind it.
  S.ctx = Math.min(2700, Math.max(2400, S.ctx));
  S.field = fieldAt(S.avg);          // the resting meter
  S.fieldLive = fieldAt(S.live);     // what the field rides while the turn runs
  S.rate = S.tokRate > 0 ? S.tokRate : null;
  return S;
}

/* A second warm hue beside Breeze's own neutral orange: one theme colour
 * for the meter keeps the update states' orange for the frame. */
COL.ember = [232, 132, 58];

/* The shared pose: the shipped context map in the foreground, the warm
 * field behind it. `behind(x, y, level)` is true where the field shows —
 * a cell the map has not filled, below the field's edge. */
function mapOf(n, S) {
  const total = n * n;
  const filled = S.ctxCap > 0
    ? Math.min(total, n + Math.round((total - n) * Math.min(1, (S.ctx || 0) / S.ctxCap)))
    : n;
  const cachedShare = S.ctx > 0 ? Math.min(1, (S.cached || 0) / S.ctx) : 0;
  const accent = Math.min(filled, Math.round(filled * cachedShare));
  return { filled, accent };
}

class WarmField extends Shipped {
  fieldShare(S) { return S.phase === "prefill" || S.phase === "decode" ? S.fieldLive : S.field; }
  pose(S) {
    const n = this.n;
    const f = Math.floor(S.t * 10);
    const share = this.fieldShare(S);
    const level = share * n;                      // in rows, fractional
    const { filled, accent } = mapOf(n, S);
    // The field first: every cell under its edge, warm, brightest at the edge.
    for (let y = 0; y < n; y++)
      for (let x = 0; x < n; x++) {
        const d = this.edge(n, x, y, level, f);
        if (d === null) continue;
        this.set(x, y, d.v, d.color);
      }
    // The map over it, exactly as shipped.
    for (let k = 0; k < filled; k++) {
      const x = k % n, y = Math.floor(k / n);
      this.set(x, y, k < accent ? 0.9 : 1, k < accent ? "accent" : "fg");
    }
    if (S.phase === "prefill") {
      // The sweep crosses the map as shipped; over the field it brightens the
      // warm cells instead of painting over them, so the meter reads through
      // the turn.
      const top = Math.ceil(share * n);
      for (let k = 0; k < n * n; k++) {
        const x = k % n, y = Math.floor(k / n);
        if (k >= filled && y >= top) continue;
        const near = Math.abs(x + y - f % (2 * n));
        if (k < filled) {
          const v = near < 2 ? 1 : k < accent ? 0.55 : 0.7;
          this.set(x, y, v, k < accent ? "accent" : "fg");
        } else {
          this.set(x, y, near < 2 ? 1 : 0.6, "neutral");
        }
      }
    }
    if (S.phase === "decode") {
      for (let k = 0; k < filled; k++) {
        const x = k % n, y = Math.floor(k / n);
        const w = (f + 2 * x + 3 * y) % 12;
        const v = 1 - Math.abs(w - 6) / 6;
        const isAcc = k < accent;
        this.set(x, y, isAcc ? 0.7 + 0.3 * v : 0.4 + 0.6 * v, isAcc ? "accent" : "fg");
      }
      const pulse = 1 - (f % 8) / 7;
      const edge = filled - 1;
      this.set(edge % n, Math.floor(edge / n), 0.35 + 0.65 * pulse, "positive");
      if (S.mtp) {
        for (let j = 1; j < 3; j++) {
          const e2 = edge - j;
          this.set(e2 % n, Math.floor(e2 / n), 0.5 + 0.5 * pulse, "positive");
        }
      }
    }
  }
  // One row of the field, straight: the crest bright, the rest held low so the
  // warm reads as the ground, not as more tiles in the foreground.
  edge(n, x, y, level, f) {
    if (y >= level) return null;
    const crest = y >= Math.floor(level) - 0.001 || level - y < 1;
    return crest ? { v: 0.8, color: "neutral" } : { v: 0.45, color: "neutral" };
  }
}

/* W1 · Ebb — the plain version: a straight warm edge across the grid,
 * rising and falling with the rate, the map in front of it. */
class EbbField extends WarmField {}

/* W2 · Tide — the same field with a live surface: the edge drifts along
 * a slow wave, so the meter ebts like water rather than snapping row by
 * row. The wave is the animation of the speed, not extra information. */
class TideField extends WarmField {
  edge(n, x, y, level, f) {
    const w = 0.45 * Math.sin((x / n) * Math.PI * 2 + f / 9);
    const lim = level + w;
    if (y >= lim) return null;
    const crest = lim - y < 1.0;
    return crest ? { v: 0.85, color: "neutral" } : { v: 0.42, color: "neutral" };
  }
}

/* W3 · Ember — the field cools downward: brightest at the crest in the
 * hot hue, dimming to a deep amber at the bottom, so the edge is a
 * gradient rather than two flat levels. Costs a second warm colour that
 * Breeze does not theme. */
class EmberField extends WarmField {
  edge(n, x, y, level, f) {
    if (y >= level) return null;
    const up = (level - 1 - y) / Math.max(1, level - 1);
    const crest = level - y < 1;
    return crest ? { v: 0.95, color: "ember" } : { v: 0.3 + 0.35 * up, color: "neutral" };
  }
}

/* W4 · Two scales — the field stands on the system's best, and the row
 * at the loaded model's own benchmark is notched: while the field is
 * over that row the crest turns positive. Absolute speed and this
 * model's usual, in one edge. */
class NotchField extends WarmField {
  edge(n, x, y, level, f) {
    if (y >= level) return null;
    const crest = level - y < 1;
    const bench = 16 / SP2_BEST;            // this model's benchmark, 16 of 20
    if (crest && level / n > bench) return { v: 0.9, color: "positive" };
    return crest ? { v: 0.8, color: "neutral" } : { v: 0.45, color: "neutral" };
  }
}

/* W5 · Crest line — only the edge is drawn: one warm row at the speed
 * level, everything under it left as the shipped dim floor. The least
 * that can carry the reading, and the least it can cost the map. */
class CrestLine extends WarmField {
  edge(n, x, y, level, f) {
    if (y >= level || y < Math.floor(level) - (level % 1 < 0.4 ? 1 : 0)) return null;
    return { v: 0.9, color: "neutral" };
  }
}

const SPEED2_CONCEPTS = [
  { id: "W1", cls: EbbField, title: "W1 · Ebb",
    sub: "The background tiles as the meter: a warm field rising and falling with the token rate, its crest bright, the rows below held low, the context and cache tiles filling in front of it from the lower left.",
    notes: ["<b>the glance</b>: how far up the warm stands behind the map — top row, half way, one row peeking, or none at all.",
            "<b>the scale</b>: the top row is the fastest answer rate benched on the system (20 tok/s here), skewed upward so the ordinary range still stands high.",
            "<b>the ebb</b>: while a turn runs the edge rides the live rate; at rest it holds the last minute's average and settles after the turn ends.",
            "<b>cost</b>: the empty cells stop being neutral — the grid now says two things at once, which is the point but also the risk."] },
  { id: "W2", cls: TideField, title: "W2 · Tide",
    sub: "The same meter with a live surface: the edge drifts along a slow wave across the columns, so the speed ebts like water instead of snapping row by row.",
    notes: ["<b>the animation</b> is the speed itself: watch the surface lift as a turn speeds up.",
            "<b>at 22 px</b> the wave moves the crest cell of each column by one row, which reads as the whole edge breathing.",
            "<b>risk</b>: motion where the shipped icon is at rest — an icon that is never quite still with a model loaded."] },
  { id: "W3", cls: EmberField, title: "W3 · Ember",
    sub: "The field cools downward: a hot crest in a second warm hue, dimming to deep amber at the bottom, so the edge reads as a gradient rather than two flat levels.",
    notes: ["<b>the crest</b> is the reading and it is the brightest thing in the grid — the fastest read of the five.",
            "<b>cost</b>: Breeze themes one warm colour (neutralTextColor, the orange the update states already use); a second warm is off-theme and must be picked by hand.",
            "The two hues stay legible against both the accent and the positive colours the map already uses."] },
  { id: "W4", cls: NotchField, title: "W4 · Two scales",
    sub: "The field stands on the system's best, and the crest turns positive when the field is over the loaded model's own benchmark row — absolute speed and this model's usual in one edge.",
    notes: ["<b>two questions</b> at once: is anything running fast on this machine, and is this model running at its usual.",
            "<b>cost</b>: three states to learn (warm low, warm high, positive) against one for the others.",
            "The benchmark row needs the widget's saved benchmark for the loaded model, which it already keeps."] },
  { id: "W5", cls: CrestLine, title: "W5 · Crest line",
    sub: "Only the edge drawn: one warm row at the speed level, everything under it left as the shipped dim floor. The least that can carry the reading.",
    notes: ["<b>cheapest on the grid</b>: the empty cells keep their dim floor, so nothing else in the icon changes meaning.",
            "<b>at 22 px</b> it is one row of four warm cells: legible, but the smallest of the five, and it can be mistaken for a filled row of the map.",
            "Good as a fallback if the field turns out to fight the context map."] },
];
