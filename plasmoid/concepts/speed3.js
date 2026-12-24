"use strict";

/* ------------------------------------------------------------------ *
 * The surface of the field carries the fluctuations.
 *
 * Needs concepts.js and its palette; adds two hues to COL.
 *
 * The shipped field (W1, 12-23) stands at one flat level: it holds one
 * number — the recent average — and can only change all at once. The
 * brief for this round: the small run-to-run differences in the answer
 * rate should *show* as ups and downs along the top of the warm field,
 * the pattern drifting left as time passes while the pixels of the
 * warm body keep drifting right — two currents in one icon.
 *
 * Five ways to get a moving surface out of the telemetry the widget
 * already reads (the live rate at ten frames a second, plus what
 * `speed` averages): F1 stores the trace and scrolls it left, newest
 * at the right edge; F2 synthesizes a travelling wave whose height is
 * the recent variability, so a steady turn settles flat; F3 is F1 with
 * the body current made explicit — bands of gold gliding right under a
 * surface running left; F4 quantizes each column to whole rows, the
 * coarsest reading and the most honest one at 22 px; F5 turns each
 * boundary of a turn into one bump that launches at the right edge,
 * glides left and dissolves.
 *
 * The scenario is speed2's (one conversation, four turns at 4, 9, 15
 * and 28 tok/s against a system best of 20) with a deterministic
 * wobble inside each working stretch — periodic in the loop, so the
 * history is a pure function of t and stills stay reproducible. The
 * trace is sampled every SP3_DT seconds: the pattern moves one column
 * left per sample (about half a second), which is five or six frames
 * at the icon's ten frames a second — a slow glide, not a jump.
 * A popup map of 28 columns reads about fifteen seconds back; the
 * 4×4 panel icon, about two.
 * ------------------------------------------------------------------ */
const SP3_T = 28;
const SP3_BEST = 20;          // the fastest answer rate benched on the system
const SP3_DT = 0.55;          // seconds between samples; the leftward speed
const SP3_SEGS = [
  { name: "idle",    a: 0.0,  b: 1.0,  note: "resident; the field holds the last minute's average" },
  { name: "prefill", a: 1.0,  b: 3.2,  note: "reading 6,400 prompt tokens — another job has the GPU" },
  { name: "decode",  a: 3.2,  b: 8.0,  note: "writing at 4 tok/s — the trace sinks behind the map" },
  { name: "idle",    a: 8.0,  b: 9.5,  note: "at rest: the last of the trace has scrolled off; flat" },
  { name: "prefill", a: 9.5,  b: 11.5, note: "reading again — 5,888 of 6,400 reused from the cache" },
  { name: "decode",  a: 11.5, b: 15.0, note: "writing at 9 tok/s — the trace climbs just above the map" },
  { name: "idle",    a: 15.0, b: 16.5, note: "at rest: one row of warm peeking from behind the map" },
  { name: "prefill", a: 16.5, b: 18.5, note: "reading again — the cache carries the prompt" },
  { name: "decode",  a: 18.5, b: 22.0, note: "writing at 15 tok/s (this model's usual) — the wobble is the surface" },
  { name: "idle",    a: 22.0, b: 23.5, note: "at rest: the field stands half way up" },
  { name: "prefill", a: 23.5, b: 25.0, note: "reading again" },
  { name: "decode",  a: 25.0, b: 27.0, note: "writing at 28 tok/s with proposals — over the system's best" },
  { name: "idle",    a: 27.0, b: 28.0, note: "at rest: the field fills the grid to the top row" },
];
function sp3Seg(t) { return SP3_SEGS.find(s => s.a <= t && t < s.b) || SP3_SEGS[SP3_SEGS.length - 1]; }
function sp3(t, a, b) { return Math.min(1, Math.max(0, (t - a) / (b - a))); }
function sp3mod(t) { t %= SP3_T; return t < 0 ? t + SP3_T : t; }

// The rate as a share of the system's best, as in speed2.
function sp3Base(t) {
  if (t < 1.0) return 0.75;
  if (t < 3.2) return 0.32;
  if (t < 9.5) return 0.2;                        // 4 of 20
  if (t < 11.5) return 0.5;
  if (t < 16.5) return 0.45;                      // 9 of 20
  if (t < 18.5) return 0.65;
  if (t < 23.5) return 0.75;                      // 15 of 20
  if (t < 25.0) return 0.85;
  if (t < 27.0) return 1.0;                       // 28 of 20, capped
  return 0.95;
}
function sp3Working(t) { const p = sp3Seg(t).name; return p === "prefill" || p === "decode"; }

// Wobble while working, flat at rest. Periodic in the loop, so the
// history is a function of t; at a rest moment the trace is flat and
// the last of the working wobble simply scrolls off to the left.
function sp3Wob(t) {
  return 1 + 0.16 * Math.sin(2 * Math.PI * 6 * t / SP3_T + 1.7)
           + 0.10 * Math.sin(2 * Math.PI * 14 * t / SP3_T + 0.4);
}
function sp3ShareAt(t) {
  const b = sp3Base(sp3mod(t));
  return sp3Working(sp3mod(t)) ? b * sp3Wob(sp3mod(t)) : b;
}

// The field's share of the height — the shipped skewed scale.
function sp3Field(share) {
  const skewed = Math.pow(Math.max(0, Math.min(1.1, share)), 0.9);
  return Math.max(0.12, Math.min(1, 0.12 + 0.88 * skewed));
}

function speed3Scenario(t) {
  const s = sp3Seg(t);
  const S = { t, phase: s.name, note: s.note,
              ctxCap: 8192, ctx: 2400, cached: 0, mtp: false,
              readFrac: 0, tokRate: -1,
              live: sp3ShareAt(t), avg: sp3Base(sp3mod(t)) };
  if (s.name === "prefill" && t < 11.5) { S.cached = 4096; S.readFrac = sp3(t, s.a, s.b); }
  if (s.name === "prefill" && t >= 11.5) { S.cached = 6016; S.readFrac = sp3(t, s.a, s.b); }
  if (s.name === "decode") {
    const u = sp3(t, s.a, s.b);
    S.cached = 4096; S.ctx = 2400 + Math.round(300 * u);
    S.tokRate = t < 9.5 ? 4 : t < 16.5 ? 9 : t < 23.5 ? 15 : 28;
    S.mtp = t >= 25.0;
  }
  if (s.name === "idle") { S.cached = 6016; S.ctx = 2400 + Math.round(288 * Math.min(4, Math.floor(t / 7))); }
  S.ctx = Math.min(2700, Math.max(2400, S.ctx));
  S.field = sp3Field(S.avg);
  S.fieldLive = sp3Field(S.live);
  S.rate = S.tokRate > 0 ? S.tokRate : null;
  return S;
}

/* A warm of its own (the shipped ember) beside Breeze's neutral, and
 * the gold of the shipped glint (Glyph.qml state 6, dark theme). */
COL.ember = [232, 132, 58];
COL.gold = [255, 229, 148];

function sp3MapOf(n, S, rows) {
  const total = n * rows;
  const filled = S.ctxCap > 0
    ? Math.min(total, n + Math.round((total - n) * Math.min(1, (S.ctx || 0) / S.ctxCap)))
    : n;
  const cachedShare = S.ctx > 0 ? Math.min(1, (S.cached || 0) / S.ctx) : 0;
  const accent = Math.min(filled, Math.round(filled * cachedShare));
  return { filled, accent };
}

/* The shared pose: the shipped context map in front, the warm field
 * behind with a per-column edge — L[x] rows high — instead of one flat
 * level. The map, the reading sweep, the writing field and the newest-
 * token pulse are exactly as shipped; only the field's surface moves. */
class FlowField extends Shipped {
  // `rows` is the grid's height: 6 for the icon, 6 for the popup map too.
  constructor(n, rows) { super(n); this.rows = rows || n; }
  // The height of the field's edge over each column, as a share of the
  // grid's height. One sample per column, oldest at the left edge: the
  // wider the grid, the further back the trace reads.
  colLevel(cols, S) {
    const L = new Float64Array(cols);
    for (let x = 0; x < cols; x++) L[x] = sp3Field(sp3ShareAt(S.t - (cols - 1 - x) * SP3_DT));
    return L;
  }
  pose(S) {
    const n = this.n, rows = this.rows;
    const f = Math.floor(S.t * 10);
    const L = this.colLevel(n, S);
    const { filled, accent } = sp3MapOf(n, S, rows);
    for (let y = 0; y < rows; y++)
      for (let x = 0; x < n; x++) {
        const d = this.edge(n, rows, x, y, L[x], f, S);
        if (d === null) continue;
        this.set(x, y, d.v, d.color);
      }
    this.body(n, rows, L, f, S, filled);
    for (let k = 0; k < filled; k++) {
      const x = k % n, y = Math.floor(k / n);
      this.set(x, y, k < accent ? 0.9 : 1, k < accent ? "accent" : "fg");
    }
    if (S.phase === "prefill") {
      for (let k = 0; k < n * rows; k++) {
        const x = k % n, y = Math.floor(k / n);
        if (k >= filled && y >= L[x] * rows) continue;
        const near = Math.abs(x + y - f % (n + rows));
        if (k < filled) {
          const v = near < 2 ? 1 : k < accent ? 0.55 : 0.7;
          this.set(x, y, v, k < accent ? "accent" : "fg");
        } else {
          this.set(x, y, near < 2 ? 1 : 0.6, "ember");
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
  body() {}
  edge() { return null; }
}

/* F1 · Trace — the literal reading: the last few seconds of the live
 * rate, one column per sample, newest at the right edge. As a sample
 * ages it moves a column left, so the hills and valleys run left and
 * scroll off. The crest cell's brightness carries the part-row height,
 * so the surface moves in fractions of a row, not row by row. */
class TraceField extends FlowField {
  edge(n, rows, x, y, L) {
    const h = L * rows;
    if (y >= h) return null;
    const cover = Math.min(1, h - y);
    if (h - y <= 1) return { v: 0.45 + 0.45 * cover, color: "ember" };
    return { v: 0.42, color: "ember" };
  }
}

/* F2 · Swell — no stored trace: a travelling wave whose height is the
 * recent variability. A steady turn flattens the surface; a bumpy one
 * lifts it to a row or more. The wave runs left at exactly the same
 * speed F1's history moves (one column per sample period), and costs
 * one sine and no ring buffer to port. */
class SwellField extends FlowField {
  colLevel(cols, S) {
    const L = new Float64Array(cols);
    const now = sp3Field(sp3ShareAt(S.t));
    let lo = 1, hi = 0;
    for (let k = 0; k <= cols; k++) {
      const v = sp3Field(sp3ShareAt(S.t - k * SP3_DT));
      if (v < lo) lo = v; if (v > hi) hi = v;
    }
    // The wave's height is the recent spread, as a share of the grid.
    const amp = Math.min(0.28, (hi - lo) * 0.9);
    const P = cols;                          // one wave across the grid
    const w = 2 * Math.PI / (P * SP3_DT);    // one column per sample, leftward
    for (let x = 0; x < cols; x++) L[x] = now + amp * Math.sin(2 * Math.PI * x / P + w * S.t);
    return L;
  }
  edge(n, rows, x, y, L) {
    const h = L * rows;
    if (y >= h) return null;
    const cover = Math.min(1, h - y);
    if (h - y <= 1) return { v: 0.45 + 0.45 * cover, color: "ember" };
    return { v: 0.42, color: "ember" };
  }
}

/* F3 · Counterflow — F1's leftward surface, and the body current made
 * explicit: bands of gold glide right through the warm body under the
 * crest. Both currents run at once, which is exactly the brief —
 * pixels to the right, hills to the left. The shipped glint already
 * moves right while writing; this is that motion, kept in the field
 * for the whole turn. */
class CounterField extends TraceField {
  body(n, rows, L, f, S, filled) {
    if (!sp3Working(sp3mod(S.t))) return;
    const P = Math.min(n, 9);                 // a band every nine columns
    for (let x = 0; x < n; x++) {
      const top = Math.min(rows, Math.ceil(L[x] * rows));
      for (let y = 0; y < top; y++) {
        if (y >= L[x] * rows) continue;
        const k = y * n + x;
        if (k < filled) continue;
        const near = Math.abs(((x - f * 0.18) % P + P) % P - (P >> 1));
        if (near < 0.9) this.set(x, y, 0.85, "gold");
        else if (near < 1.9) this.set(x, y, 0.6, "ember");
      }
    }
  }
}

/* F4 · Steps — the same trace as F1, but each column is one solid bar
 * at a whole number of rows: no fractional crests, no connecting
 * surface. At the panel's 4×4 it is four bars that dance a row up and
 * down; the coarsest reading, and the one that cannot lie at 22 px. */
class StepsField extends FlowField {
  edge(n, rows, x, y, L) {
    const h = Math.max(0, Math.min(rows, Math.round(L * rows)));
    if (y >= h) return null;
    return { v: y === h - 1 ? 0.85 : 0.45, color: "ember" };
  }
}

/* F5 · Wake — no trace and no wave: each boundary of a turn (reading
 * starts, writing starts, the answer ends) launches one bump at the
 * right edge with the size of the jump, which glides left at the
 * sample speed and flattens. The hills are events, not samples: at
 * rest the surface is flat except for the last turn's wake leaving. */
const SP3_EVENTS = SP3_SEGS.slice(0, -1).map(s => {
  const before = sp3Field(sp3ShareAt(s.a - 0.05));
  const after = sp3Field(sp3ShareAt(s.b - 0.05));
  return { t: s.b, d: after - before };   // the jump in field height, in grid shares
});
class WakeField extends FlowField {
  colLevel(cols, S) {
    const L = new Float64Array(cols);
    const base = sp3Field(sp3ShareAt(S.t));
    for (let x = 0; x < cols; x++) L[x] = base;
    for (const e of SP3_EVENTS) {
      const age = sp3mod(S.t - e.t);
      const x0 = (cols - 1) - age / SP3_DT;
      if (x0 < -1.5) continue;
      // The bump: the size of the jump, flattening over one full pass.
      const amp = Math.max(-0.3, Math.min(0.3, e.d * 0.75)) * Math.exp(-age / (cols * SP3_DT * 0.8));
      for (let x = 0; x < cols; x++) {
        const dx = x - x0;
        if (Math.abs(dx) < 1.4) L[x] += amp * 0.5 * (1 + Math.cos(Math.PI * dx / 1.4));
      }
    }
    return L;
  }
  edge(n, rows, x, y, L) {
    const h = L * rows;
    if (y >= h) return null;
    const cover = Math.min(1, h - y);
    if (h - y <= 1) return { v: 0.45 + 0.45 * cover, color: "ember" };
    return { v: 0.42, color: "ember" };
  }
}

/* The popup map (Glyph.qml's `field` mode): the same concept verbatim over
 * a grid as wide as the popup — 30 columns, 6 rows — where a trace of 30
 * samples reads about sixteen seconds back. Only the grid is wide. */
class WideFlow {
  constructor(cls, cols, rows) {
    this.inst = new cls(cols, rows);
    this.cols = cols; this.rows = rows;
  }
  step(S, t) { this.inst.step(S, t); }
  ease(dt) { this.inst.ease(dt); }
  render(ctx, w, h) {
    const cols = this.cols, rows = this.rows, gap = 1;
    const cw = (w - (cols - 1) * gap) / cols, ch = (h - (rows - 1) * gap) / rows;
    ctx.clearRect(0, 0, w, h);
    for (let y = 0; y < rows; y++)
      for (let x = 0; x < cols; x++) {
        const i = y * cols + x;
        const v = this.inst.d[i];
        if (v <= 0.01) continue;
        ctx.fillStyle = css(this.inst.dc[i], Math.min(1, v));
        ctx.beginPath();
        ctx.roundRect(x * (cw + gap), h - ch - y * (ch + gap), cw, ch, 1.5);
        ctx.fill();
      }
  }
}

const SPEED3_CONCEPTS = [
  { id: "F1", cls: TraceField, title: "F1 · Trace",
    sub: "The literal reading: the last few seconds of the live rate in the columns, newest at the right edge. The pattern runs left as samples age; the crest cell's brightness carries part-row heights, so hills move in fractions of a row.",
    notes: ["<b>the hills are the data</b>: a valley in the surface is a moment the rate actually dipped — nothing is invented.",
            "<b>the motion</b>: one column per half second — at ten frames a second, a five-frame glide, not a jump.",
            "<b>at rest</b> the trace is flat, and what remains of a turn's wobble scrolls off to the left: the surface settles without a fade.",
            "<b>cost</b>: the widget must keep a ring of live-rate samples (ten a second, about thirty deep) — new state Glyph.qml does not have today."] },
  { id: "F2", cls: SwellField, title: "F2 · Swell",
    sub: "No stored trace: a travelling wave whose height is the recent variability. A steady turn flattens the surface; a bumpy turn lifts it to a row or more. Runs left at the same speed F1's history moves.",
    notes: ["<b>cheapest to port</b>: one sine, no ring — and the amplitude is a real reading (the spread of the last few samples), so a steady model lies flat.",
            "<b>the hills are not samples</b>: the shape is synthesized, only its height is measured. It says <i>bumpy</i>, not <i>this dipped here</i>.",
            "<b>at rest</b>: flat at once, no wake.",
            "<b>at 22 px</b> four columns carry one and a half wavelengths: the wave reads as breathing more than as shape."] },
  { id: "F3", cls: CounterField, title: "F3 · Counterflow",
    sub: "F1's leftward surface, and the body current made explicit: bands of gold glide right through the warm body under the crest — pixels right, hills left, the brief read literally.",
    notes: ["<b>the two currents</b> are what make one grid feel like moving water; the eye reads flow without either being fast.",
            "<b>near kin</b>: the shipped writing glint already drifts right through the field; F3 is that motion, kept for the whole turn and under the surface.",
            "<b>cost</b>: the most moving thing proposed — a resident model with a live average always has gold crossing it.",
            "<b>gold is state 6</b>, already themed; no new colour."] },
  { id: "F4", cls: StepsField, title: "F4 · Steps",
    sub: "The same trace as F1, each column one solid bar at a whole number of rows: no fractional crest, no connecting surface. Four bars that dance a row up and down at panel size.",
    notes: ["<b>honest at 22 px</b>: a four-column icon cannot show a curve; four bars say what it can actually carry.",
            "<b>cheapest to port</b>: whole rows, no fractional alpha — Glyph.qml already works cell by cell.",
            "<b>the risk</b>: a step of one whole row every half second can read as flicker rather than flow; the 160 ms cell fades smooth it, and only that saves it.",
            "<b>no surface</b>: nothing connects the bars, so the reading is four separate gauges."] },
  { id: "F5", cls: WakeField, title: "F5 · Wake",
    sub: "Neither a trace nor a wave: each boundary of a turn launches one bump at the right edge, the size of the jump in rate, which glides left and flattens. The hills are events.",
    notes: ["<b>reads as happening</b>: you see the answer start push a bump in and cross the icon while the turn runs.",
            "<b>at rest</b> the surface is flat except for the last turn's wake leaving — the calmest of the five.",
            "<b>the event list is small</b>: reading starts, writing starts, done — all phases the widget already sees.",
            "<b>cost</b>: it says nothing about a turn's internal wobbles — one bump per boundary, no more."] },
];
