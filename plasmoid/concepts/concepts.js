"use strict";

/* ------------------------------------------------------------------ *
 * The scripted scenario: the telemetry a widget would see from
 * GET /a3i/status, /a3i/gpu, /slots and /a3i/requests across one turn.
 * Loop length 18 s; the done segment is long enough to watch a rim
 * animation run.
 * ------------------------------------------------------------------ */
const T = 18;
const SEGS = [
  { name: "idle",    a: 0.0, b: 1.5, note: "model resident, nobody asking" },
  { name: "queued",  a: 1.5, b: 2.4, note: "request in, first token not out yet (TTFT)" },
  { name: "restore", a: 2.4, b: 4.0, note: "slot cache: 4,096 tokens restored from disk" },
  { name: "prefill", a: 4.0, b: 6.8, note: "reading 6,400 prompt tokens — 5,888 reused, 512 new" },
  { name: "decode",  a: 6.8, b: 11.2, note: "writing 128 tokens, ~29 tok/s (MTP in the first stretch)" },
  { name: "done",    a: 11.2, b: 14.2, note: "answer finished — the turn completes; rim animations run here" },
  { name: "idle",    a: 14.2, b: 18.0, note: "back to ready" },
];
function seg(t) { return SEGS.find(s => t >= s.a && t < s.b) || SEGS[SEGS.length - 1]; }
function p(t, a, b) { return Math.min(1, Math.max(0, (t - a) / (b - a))); }

function scenario(t) {
  const s = seg(t);
  const S = { t, phase: s.name, note: s.note,
              tokRate: -1, mhz: 300, watts: 4, budgetUs: 8000, pacedPct: 0,
              cachedFrac: 0.92, restored: 0, readFrac: 0, genTok: 0, genTotal: 128,
              ctx: 0, ctxCap: 8192, mtp: false, ttftFrac: 0, doneT: 0 };
  // GPU clock/power ramps with the work.
  if (s.name === "restore") { S.mhz = 300 + 420 * p(t, s.a, s.b); S.watts = 4 + 5 * p(t, s.a, s.b); }
  if (s.name === "prefill") { S.mhz = 720 + 200 * p(t, s.a, s.b); S.watts = 9 + 5 * p(t, s.a, s.b);
    S.pacedPct = 55; S.readFrac = p(t, s.a, s.b);
    S.ctx = 4096 + 2304 * S.readFrac; }
  if (s.name === "queued") { S.mhz = 420; S.ttftFrac = p(t, s.a, s.b); }
  if (s.name === "restore") { S.restored = p(t, s.a, s.b); S.ctx = 4096 * S.restored; S.cached = 0; }
  if (s.name === "queued") S.cached = 0;
  if (s.name === "prefill") S.cached = 4096;
  if (s.name === "decode") {
    const u = p(t, s.a, s.b);
    S.mtp = u < 0.45;
    S.tokRate = S.mtp ? 42 : 27;
    S.genTok = Math.round(128 * u);
    S.mhz = 840 - 80 * u; S.watts = 13 - 3 * u;
    S.ctx = 6400 + S.genTok;
  }
  if (s.name === "done") { S.genTok = 128; S.ctx = 6528; S.cached = 6016; S.mhz = 500;
    S.doneT = p(t, s.a, s.b); }
  if (s.name === "idle") { S.ctx = 6528; S.cached = 6016; }
  // Idle desktop would widen the slice: pretend the first third of the loop had it.
  if (s.name === "prefill" && t < 5.0) S.budgetUs = 16000;
  return S;
}

/* ------------------------------------------------------------------ *
 * Drawing helpers — the same frame and cell metrics as Glyph.qml.
 * ------------------------------------------------------------------ */
const COL = { fg: [230,233,239], accent: [61,174,233], positive: [46,204,113],
              neutral: [240,169,65], dim: [230,233,239] };
function css(c, a) { const v = COL[c]; return `rgba(${v[0]},${v[1]},${v[2]},${a})`; }

function drawFrame(ctx, size, rim) {
  const r = Math.round(size * 0.18), bw = Math.max(1, size / 12);
  ctx.lineWidth = bw;
  ctx.strokeStyle = rim === "error" ? css("negative", 1) : rim === "update" ? css("neutral", 1) : css("fg", 1);
  ctx.beginPath();
  ctx.roundRect(bw / 2, bw / 2, size - bw, size - bw, r);
  ctx.stroke();
}
function metrics(size, n) {
  const pad = Math.max(2, size / 6), area = size - 2 * pad;
  const gap = Math.max(1, size / (n * 3.4));
  const cell = (area - (n - 1) * gap) / n;
  return { pad, gap, cell };
}
function cellAt(ctx, m, size, n, x, y, v, color) {
  if (v <= 0.01) { v = 0.15; color = "dim"; }
  ctx.fillStyle = css(color, Math.min(1, v));
  const px = m.pad + x * (m.cell + m.gap), py = m.pad + (n - 1 - y) * (m.cell + m.gap);
  ctx.beginPath();
  ctx.roundRect(px, py, m.cell, m.cell, Math.max(1, m.cell * 0.18));
  ctx.fill();
}

/* ------------------------------------------------------------------ *
 * Concept base: target grid computed at 10 fps, displayed values eased
 * toward it (the "stepped but fades" motion budget).
 * ------------------------------------------------------------------ */
class Concept {
  constructor(n) {
    this.n = n;
    this.d = new Float64Array(n * n); this.dc = new Array(n * n).fill("fg");
    this.tg = new Float64Array(n * n); this.tgc = new Array(n * n).fill("fg");
    this.lastStep = -1;
  }
  set(x, y, v, color = "fg") { const i = y * this.n + x; this.tg[i] = v; this.tgc[i] = color; }
  clearTargets() { this.tg.fill(0); }
  step(S, t) {
    this.clearTargets();
    this.pose(S, t);
    if (t * 10 | 0 !== this.lastStep) { this.lastStep = t * 10 | 0; }
  }
  ease(dt) {
    const k = Math.min(1, dt * 10);
    for (let i = 0; i < this.d.length; i++) {
      const gap = Math.abs(this.tg[i] - this.d[i]);
      this.d[i] += (this.tg[i] - this.d[i]) * k;
      // The colour follows once the cell has visibly moved — or at once when the
      // step is so large it snaps in a single ease (still shots).
      if (this.tgc[i] !== this.dc[i] && (k >= 1 || gap > 0.3)) this.dc[i] = this.tgc[i];
    }
  }
  render(ctx, size, S, rim) {
    const n = this.n, m = metrics(size, n);
    ctx.clearRect(0, 0, size, size);
    drawFrame(ctx, size, rim);
    for (let y = 0; y < n; y++)
      for (let x = 0; x < n; x++) {
        const i = y * n + x;
        cellAt(ctx, m, size, n, x, y, this.d[i], this.dc[i]);
      }
    this.rim(ctx, size, S);
  }
  rim() {}
}

/* The shipped glyph: the context map, the reading sweep, the writing field
 * and the newest-token pulse, as Glyph.qml draws them now. The rim
 * prototypes below draw this and put a completion animation on the frame. */
class Shipped extends Concept {
  pose(S) {
    const n = this.n, total = n * n;
    const f = Math.floor(S.t * 10);
    const filled = S.ctxCap > 0
      ? Math.min(total, n + Math.round((total - n) * Math.min(1, (S.ctx || 0) / S.ctxCap)))
      : n;
    const cachedShare = S.ctx > 0 ? Math.min(1, (S.cached || 0) / S.ctx) : 0;
    const accent = Math.min(filled, Math.round(filled * cachedShare));
    for (let k = 0; k < filled; k++) {
      const x = k % n, y = Math.floor(k / n);
      this.set(x, y, k < accent ? 0.9 : 1, k < accent ? "accent" : "fg");
    }
    if (S.phase === "prefill") {
      for (let k = 0; k < total; k++) {
        const x = k % n, y = Math.floor(k / n);
        const near = Math.abs(x + y - f % (2 * n));
        const lit = k < filled;
        const v = near < 2 ? (lit ? 1 : 0.45) : lit ? (k < accent ? 0.55 : 0.7) : 0.15;
        this.set(x, y, v, lit && k < accent ? "accent" : "fg");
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
}

/* Rim helpers: the frame as a path and its perimeter, and one stroked arc
 * along it — u is where the arc starts around the perimeter (0 at the top
 * left, clockwise), len its share of the whole. */
function rimArc(ctx, size, u, len, color, alpha) {
  const bw = Math.max(1, size / 12), r = size * 0.18;
  const side = size - bw, P = 4 * (side - 2 * r) + 2 * Math.PI * r;
  ctx.save();
  ctx.strokeStyle = css(color, alpha);
  ctx.lineWidth = bw;
  ctx.lineCap = "round";
  ctx.setLineDash([len * P, (1 - len) * P]);
  ctx.lineDashOffset = -((u % 1) * P);
  ctx.beginPath();
  ctx.roundRect(bw / 2, bw / 2, side, side, r);
  ctx.stroke();
  ctx.restore();
}
function doneFade(S) { return S.doneT < 0.65 ? 1 : 1 - (S.doneT - 0.65) / 0.35; }
function easeOut(S) { const x = Math.min(1, S.doneT * 1.3); return 1 - (1 - x) * (1 - x); }

/* F1 comet: one arc of light runs once around the frame and dies. */
class RimComet extends Shipped {
  rim(ctx, size, S) {
    if (S.phase !== "done") return;
    rimArc(ctx, size, easeOut(S), 0.3, "accent", 0.95 * doneFade(S));
  }
}
/* F2 trace: the frame redraws itself around in accent, then fades back. */
class RimTrace extends Shipped {
  rim(ctx, size, S) {
    if (S.phase !== "done") return;
    rimArc(ctx, size, 0, easeOut(S), "accent", 0.9 * doneFade(S));
  }
}
/* F3 pulse ring: the whole frame brightens once and settles. */
class RimPulse extends Shipped {
  rim(ctx, size, S) {
    if (S.phase !== "done") return;
    const v = Math.sin(Math.PI * Math.min(1, S.doneT * 1.4));
    rimArc(ctx, size, 0, 1, "accent", 0.9 * v);
  }
}
/* F4 converge: two arcs start at the bottom middle and meet at the top. */
class RimConverge extends Shipped {
  rim(ctx, size, S) {
    if (S.phase !== "done") return;
    const u = easeOut(S) * 0.5;
    rimArc(ctx, size, 0.5 - u, 0.18, "accent", 0.9 * doneFade(S));
    rimArc(ctx, size, 0.5 + u, 0.18, "accent", 0.9 * doneFade(S));
  }
}
/* F5 corner ticks: the four corners light in step, LCD-like, then out. */
class RimTicks extends Shipped {
  rim(ctx, size, S) {
    if (S.phase !== "done") return;
    const order = [0.125, 0.375, 0.625, 0.875];
    for (let k = 0; k < 4; k++) {
      const on = S.doneT * 5 - k;
      if (on > 0) rimArc(ctx, size, order[k] - 0.04, 0.09, "accent", 0.95 * Math.min(1, on) * doneFade(S));
    }
  }
}

const RIM_CONCEPTS = [
  { id: "F1", cls: RimComet, title: "F1 · Comet", sub: "One arc of accent light runs once around the frame in about a second and dies out — the turn is complete, said once.",
    notes: ["Fastest to read as an event, not a mode.", "Direction is fixed clockwise; nothing else changes."] },
  { id: "F2", cls: RimTrace, title: "F2 · Trace", sub: "The frame redraws itself around in the accent colour, like signing off the icon, then fades back to the plain border.",
    notes: ["A completion gesture rather than a loop; the eye follows the corner-to-corner run.", "Slower than F1 at the same speed knob."] },
  { id: "F3", cls: RimPulse, title: "F3 · Pulse ring", sub: "The whole frame brightens once and settles. No direction, no travel — the calmest of the five.",
    notes: ["Cheapest to port and least likely to be misread.", "Says done somewhere happened, not a turn closed."] },
  { id: "F4", cls: RimConverge, title: "F4 · Converge", sub: "Two arcs start at the bottom middle and travel opposite ways to meet at the top — the answer coming home.",
    notes: ["Symmetric; the meeting point reads as the completion moment.", "Two arcs at 28 px may blur into one."] },
  { id: "F5", cls: RimTicks, title: "F5 · Corner ticks", sub: "The four corners light one after another and out, in step with the grid's own LCD cadence.",
    notes: ["Matches the stepped character of the grid.", "Most legible at 28 px; at 132 px it can read as blinking."] },
];

/* A — Slice sweep: the current idea taken further. A full column is a
 * time slice sweeping across; cached work enters as an accent sweep
 * before the fg one; decode is an equaliser whose height follows tok/s;
 * MTP shows as a second bump. */
class SliceSweep extends Concept {
  pose(S) {
    const n = this.n;
    const base = () => { for (let c = 0; c < n; c++) this.set(c, 0, 1); };
    if (S.phase === "idle") return base();
    if (S.phase === "done") {
      for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) this.set(x, y, 1, "positive");
      return;
    }
    if (S.phase === "queued") {
      base();
      const pulse = 0.4 + 0.6 * Math.abs(Math.sin(S.t * 5));
      this.set(0, n - 1, 0, "fg"); this.set(0, 1, pulse, "accent");
      return;
    }
    if (S.phase === "restore") {
      const h = Math.ceil(n * 0.5 * S.restored);
      base();
      for (let c = 0; c < n; c++)
        for (let y = 1; y < n; y++)
          this.set(c, y, y <= h ? 1 : 0, "accent");
      return;
    }
    if (S.phase === "prefill") {
      // Cached stretch: sweep in accent; new tokens: the last columns in fg.
      const f = S.readFrac, cachedEnd = Math.floor(n * S.cachedFrac);
      const head = Math.floor(n * f);
      for (let c = 0; c < n; c++) {
        const lit = c <= head;
        this.set(c, n - 1, lit ? 1 : 0, c < cachedEnd ? "accent" : "fg");
        for (let y = 0; y < n - 1; y++) this.set(c, y, lit ? 0.45 : 0);
      }
      base();
      return;
    }
    // decode: equaliser, heights from a ripple scaled by speed.
    const amp = Math.min(1, S.tokRate / 45);
    const table = [2, 4, 1, 3, 2, 3];
    const f = Math.floor(S.t * 10);
    for (let c = 0; c < n; c++) {
      const h = Math.max(1, Math.round((table[(c + f) % 6] / 4) * (n - 1) * amp));
      for (let y = 0; y < n - 1; y++) this.set(c, y, y < h ? 1 : 0, S.mtp && y === h - 1 ? "positive" : "fg");
      if (S.mtp) this.set(c, n - 1, (f + c) % 2 ? 1 : 0, "positive");
      else this.set(c, n - 1, 0.15, "dim");
    }
  }
}

/* B — Pulse engine: the pacer itself. One pulse crosses the grid per
 * slice; the pulse width is the budget (16 ms idle = wide, 8 ms in use
 * = narrow); the base glow is the share of time the GPU spent in paced
 * submissions. Decode stops the train: a dot runs along the bottom row
 * at the token rate; clock sets the pulse height. */
class PulseEngine extends Concept {
  pose(S) {
    const n = this.n;
    if (S.phase === "done") {
      for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) this.set(x, y, 1, "positive");
      return;
    }
    if (S.phase === "idle") { for (let c = 0; c < n; c++) this.set(c, 0, 1); return; }
    if (S.phase === "decode") {
      const dot = (S.genTok / S.genTotal) * (n - 1);
      const glow = S.mhz / 1100;
      for (let x = 0; x < n; x++) {
        const d = Math.abs(x - dot);
        this.set(x, 0, d < 0.5 ? 1 : 0.15 + 0.5 * glow * Math.max(0, 1 - d / 1.5));
      }
      if (S.mtp) { const t3 = Math.floor(S.genTok / 3) % n; this.set(t3, 1, 1, "positive"); }
      return;
    }
    // prefill / restore / queued: the train.
    const per = 0.7, pos = (S.t % per) / per;            // one crossing per 0.7 s
    const width = (S.budgetUs / 16000) * (n * 0.7);
    const head = pos * (n + width) - width / 2;
    const tall = 0.5 + 0.5 * (S.mhz / 1100);
    const rest = S.pacedPct / 100 * 0.35;
    const vertical = S.phase === "restore";
    for (let y = 0; y < n; y++)
      for (let x = 0; x < n; x++) {
        const u = vertical ? y : x;
        const d = Math.abs(u - head);
        const h = vertical ? n : Math.round(n * tall);
        const v = d < width / 2 ? (y < h || vertical ? 1 : 0.3) : rest;
        this.set(x, y, v, vertical ? "accent" : "fg");
      }
    if (S.phase === "queued") {
      const pulse = 0.4 + 0.6 * Math.abs(Math.sin(S.t * 5));
      for (let y = 0; y < n; y++) this.set(0, y, pulse, "accent");
    }
  }
}

/* C — Context map: the grid is the model's context. A disk restore
 * fills it from the bottom in accent; new prompt tokens and every
 * generated token light one more cell. Idle keeps the map lit: at a
 * glance, how much context the next request will read. */
class ContextMap extends Concept {
  pose(S) {
    const n = this.n, total = n * n;
    const cells = Math.round((S.ctx / S.ctxCap) * total);
    let restored = Math.round((4096 / S.ctxCap) * total);
    for (let i = 0; i < total; i++) {
      const x = i % n, y = Math.floor(i / n);
      if (i >= cells) { this.set(x, y, 0); continue; }
      const cached = i < restored;
      this.set(x, y, 1, cached ? "accent" : "fg");
    }
    if (S.phase === "decode") {
      const edge = cells - 1, x = edge % n, y = Math.floor(edge / n);
      const blink = (Math.floor(S.t * 8) % 2) === 0;
      this.set(x, y, blink ? 1 : 0.3, "positive");
      if (S.mtp && cells >= 3) for (let k = 1; k < 3; k++) {
        const e = cells - 1 - k;
        this.set(e % n, Math.floor(e / n), blink ? 1 : 0.4, "positive");
      }
    }
    if (S.phase === "queued") {
      const edge = cells % total;
      const pulse = 0.4 + 0.6 * Math.abs(Math.sin(S.t * 5));
      this.set(edge % n, Math.floor(edge / n), pulse, "accent");
    }
    if (S.phase === "done") {
      for (let i = 0; i < cells; i++) this.set(i % n, Math.floor(i / n), 1, "positive");
    }
  }
}

/* D — Token current: prefill is a wave rising through the grid, the
 * cache making it a two-tone wave (accent carrying the reused stretch);
 * decode is a current flowing across the rows at the token rate, its
 * lane as thick as the GPU clock is high, MTP as triplets. */
class TokenCurrent extends Concept {
  pose(S) {
    const n = this.n;
    if (S.phase === "idle") { for (let c = 0; c < n; c++) this.set(c, 0, 1); return; }
    if (S.phase === "done") {
      for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) this.set(x, y, 1, "positive");
      return;
    }
    if (S.phase === "queued" || S.phase === "restore" || S.phase === "prefill") {
      const up = S.phase === "restore";
      const prog = up ? S.restored : (S.phase === "queued" ? S.ttftFrac * 0.15 : S.readFrac);
      const edge = prog * (n + 2);
      for (let y = 0; y < n; y++)
        for (let x = 0; x < n; x++) {
          const u = up ? y : x;
          const d = u - edge;
          const v = d < 0 ? 0.35 : Math.max(0, 1 - d / 1.6);
          const cachedAhead = !up && u < n * S.cachedFrac && S.readFrac > u / n;
          this.set(x, y, v, (up || cachedAhead) ? "accent" : "fg");
        }
      return;
    }
    // decode: flow.
    const lane = 1 + Math.round(2 * (S.mhz / 1100));
    const speed = 0.55 + (S.tokRate / 60);
    const phase = (S.t * speed) % 1;
    for (let y = 1; y < n; y++) {
      const rowMid = 1 + ((y - 1) % 2);
      for (let x = 0; x < n; x++) {
        const s = ((x / n) - phase + 1) % 1;
        const crest = Math.pow(Math.max(0, Math.cos(s * Math.PI * 2)), 3);
        const v = crest * (y <= rowMid + lane - 1 && y >= rowMid ? 1 : 0.25);
        this.set(x, y, Math.max(0.15 * (y === 0 ? 1 : 0), v), "fg");
      }
    }
    for (let c = 0; c < n; c++) this.set(c, 0, 0.15, "dim");
    if (S.mtp) {
      const head = Math.floor(S.genTok / S.genTotal * n) % n;
      for (let k = 0; k < 3; k++) this.set((head + k) % n, 1 + ((Math.floor(S.genTok / 3) + k) % 2), 1, "positive");
    }
  }
}

/* E — Instrument: three vertical gauges and a phase row. Densest on
 * numbers, calmest on motion: bar 1 prompt reading with the cached
 * share in accent, bar 2 output speed (hatched top when MTP), bar 3
 * GPU clock; the top row is a pip for state and slice budget. */
class Instrument extends Concept {
  pose(S) {
    const n = this.n, h = n - 1;
    // phase row
    const pipX = { idle: 0, queued: 1, restore: 2, prefill: 2, decode: 3, done: 4 }[S.phase];
    for (let x = 0; x < n; x++) this.set(x, h, x === pipX ? 1 : 0.15, "dim");
    this.set(pipX, h, 1, S.phase === "done" ? "positive" : S.phase === "queued" ? "accent" : "fg");
    const bar = (x0, w, frac, color, lo, hi) => {
      const lv = Math.round(Math.min(1, Math.max(0, frac)) * h);
      for (let c = x0; c < x0 + w; c++)
        for (let y = 0; y < h; y++) {
          const on = y < lv;
          const hatch = S.mtp && on && y >= lv - 1 && y >= 0 && (c + y) % 2 === 0;
          this.set(c, y, on ? 1 : 0, hatch ? "positive" : color);
        }
    };
    const readBar = S.phase === "restore" ? 0.15 + 0.35 * S.restored
      : S.phase === "prefill" ? 0.5 + 0.5 * S.readFrac
      : (S.phase === "decode" || S.phase === "done") ? 1 : 0;
    bar(0, 2, readBar, "accent", 0, 1);
    const speedFrac = S.phase === "decode" ? S.tokRate / 60 : 0;
    bar(2, 2, speedFrac, "fg", 0, 1);
    bar(4, 2, S.mhz / 1100, "fg", 0, 1);
    if (S.phase === "done") {
      for (let y = 0; y < h; y++) for (let x = 0; x < n; x++) this.set(x, y, 0.25, "positive");
    }
    if (S.phase === "queued") {
      const pulse = 0.4 + 0.6 * Math.abs(Math.sin(S.t * 5));
      for (let y = 0; y < h; y++) this.set(0, y, pulse, "accent");
    }
  }
}

const CONCEPTS = [
  { id: "A", cls: SliceSweep, title: "A · Slice sweep", sub: "The current idea taken further: a full column is still one time slice, but the sweep is tinted where the work was already in the cache, and decode answers back at the token rate.",
    notes: ["<b>reading</b>: a column sweeps across — accent while the tokens come from the prompt cache / a restored slot, text colour for the tokens that must actually be read.",
            "<b>writing</b>: equaliser; column heights scale with tok/s, so a faster model visibly dances taller.",
            "<b>MTP</b>: a second lit row flickers while proposals are being verified.",
            "<b>queued</b>: an accent cell breathes at the left edge — asked, not yet answering.",
            "Cheapest to port: one more colour and one more input to <code>levels</code>."] },
  { id: "B", cls: PulseEngine, title: "B · Pulse engine", sub: "The pacer made visible: each pulse crossing the grid is one submitted slice — its width is the budget (watch it double when the desktop goes idle), its height the GPU clock.",
    notes: ["<b>pacing</b>: train rate = submissions; pulse width = budget_us (idle 16 ms pulses are visibly fatter); base glow = share of wall time in paced submissions.",
            "<b>restore</b>: the train turns upward and accent — work coming off disk.",
            "<b>decode</b>: the train stops; one dot runs along the bottom at the token rate, trailed by clock glow; MTP lights triples.",
            "Most expressive; risks reading as noise at 28 px — check the small copies."] },
  { id: "C", cls: ContextMap, title: "C · Context map", sub: "The grid is the context window itself: a disk restore floods the map in accent, every new prompt token and every generated token lights one more cell — and when idle the lit map shows how much context the next request will ride on.",
    notes: ["<b>slots / cache</b>: restore is the fastest accent fill; the accent border marks tokens taken from the cache vs read fresh.",
            "<b>decode</b>: the newest cell blinks positive, in triples under MTP.",
            "<b>idle</b>: keeps the map lit — fullness of context at a glance, the one concept that says something while nothing runs.",
            "Most informative; needs a context-size normalisation the widget already sees in /slots."] },
  { id: "D", cls: TokenCurrent, title: "D · Token current", sub: "Flow instead of steps: prefill rises through the grid as a two-tone wave (cache carries the reused stretch), decode is a current flowing along the rows — lane thickness is the GPU clock, flow speed the token rate.",
    notes: ["<b>speed</b>: flow rate = tok/s; <b>GPU</b>: lane thickness = clock.",
            "<b>cache</b>: the wave front splits — accent current in front while work is cache hits.",
            "<b>MTP</b>: three dots run ahead of the current.",
            "Most organic; the fades matter most here, so it needs the 10 fps + easing budget."] },
  { id: "E", cls: Instrument, title: "E · Instrument", sub: "Three gauges and a phase pip: prompt reading with its cached share, output speed, GPU clock. Almost no motion, maximum legibility — the dashboard shrunk onto the icon.",
    notes: ["<b>every signal</b> gets a fixed home; nothing to learn, nothing to misread.",
            "<b>bar 1</b>: accent up to the cached fraction, then text colour for freshly read tokens.",
            "<b>bar 2</b> hatches positive while MTP proposes.",
            "<b>top row</b>: where in the turn we are, and (by pip pair) the 8 ms vs 16 ms slice in force.",
            "Reads best at 28 px; least alive at panel sizes."] },
];


