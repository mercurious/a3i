"use strict";

/* ------------------------------------------------------------------ *
 * The popup map: the widget menu's grid taken to the full width of the
 * popup, drawing the engine's work as a map rather than the panel icon's
 * 6×6 summary.
 *
 * One scripted turn, the same shape as concepts.js (idle, queued, a slot
 * restored from disk, a prefill mostly reused, a decode with proposals,
 * done) with the counts the widget already reads from /slots: what the
 * context holds, how much of it the prompt cache keeps, how much had to be
 * read, and how much has been written. The pace line adds what /a3i/status
 * gives: the slice in force, the share of time the GPU spent in paced
 * submissions and how many submissions a second.
 * ------------------------------------------------------------------ */
const MAP_T = 18;
const MAP_SEGS = [
  { name: "idle",    a: 0.0, b: 1.5, note: "model resident, nobody asking" },
  { name: "queued",  a: 1.5, b: 2.4, note: "request in, first token not out yet (TTFT)" },
  { name: "restore", a: 2.4, b: 4.0, note: "slot cache: 4,096 tokens restored from disk" },
  { name: "prefill", a: 4.0, b: 6.8, note: "reading 6,400 prompt tokens — 4,096 from disk, 2,304 read" },
  { name: "decode",  a: 6.8, b: 11.2, note: "writing 128 tokens, ~29 tok/s (proposals in the first stretch)" },
  { name: "done",    a: 11.2, b: 14.2, note: "answer finished; the map rests as the next request will ride on it" },
  { name: "idle",    a: 14.2, b: 18.0, note: "back to ready" },
];
function mapSeg(t) { return MAP_SEGS.find(s => t >= s.a && t < s.b) || MAP_SEGS[MAP_SEGS.length - 1]; }
function mp(t, a, b) { return Math.min(1, Math.max(0, (t - a) / (b - a))); }

function mapScenario(t) {
  const s = mapSeg(t);
  const S = { t, phase: s.name, note: s.note,
              capTok: 8192, resident: 0, cachedTok: 0, readTok: 0, writtenTok: 0,
              mhz: 300, watts: 4, budgetUs: 8000, submitsPerS: 0, pacedPct: 0,
              tokRate: -1, mtp: false, edge: 0, doneT: 0 };
  S.resident = 0;                       // the bottom row of the map, not the weights in tokens
  if (s.name === "restore") { S.cachedTok = Math.round(4096 * mp(t, s.a, s.b));
    S.mhz = 300 + 420 * mp(t, s.a, s.b); S.pacedPct = 30; S.submitsPerS = 260; }
  if (s.name === "queued") { S.mhz = 420; }
  if (s.name === "prefill") {
    const u = mp(t, s.a, s.b);
    S.cachedTok = 4096; S.readTok = Math.round(2304 * u);
    S.mhz = 720 + 200 * u; S.watts = 9 + 5 * u;
    S.pacedPct = 55; S.submitsPerS = 420;
    if (t < 5.0) S.budgetUs = 16000;    // desktop idle: wider slices
  }
  if (s.name === "decode") {
    const u = mp(t, s.a, s.b);
    S.cachedTok = 4096; S.readTok = 2304;
    S.writtenTok = Math.round(128 * u);
    S.mtp = u < 0.45;
    S.tokRate = S.mtp ? 42 : 27;
    S.mhz = 840 - 80 * u; S.watts = 13 - 3 * u;
    S.pacedPct = 4; S.submitsPerS = 30;
  }
  if (s.name === "done") { S.cachedTok = 4096; S.readTok = 2304; S.writtenTok = 128;
    S.mhz = 500; S.doneT = mp(t, s.a, s.b); }
  if (s.name === "idle") { S.cachedTok = 4096; S.readTok = 2304; S.writtenTok = 128; }
  S.ctx = S.cachedTok + S.readTok + S.writtenTok;
  return S;
}

/* The map as classes: the same five colours the icon uses, one per cell.
 * 0 empty (room the context still has), 1 resident, 2 kept by the prompt
 * cache or restored from disk, 3 read this turn, 4 written this turn. */
const EMPTY = 0, RESIDENT = 1, CACHED = 2, READ = 3, WRITTEN = 4;
const CLS_COLOR = { 0: "dim", 1: "fg", 2: "accent", 3: "fg", 4: "positive" };
const CLS_ALPHA = { 0: 0.13, 1: 0.85, 2: 0.95, 3: 0.62, 4: 1 };

const COL = { fg: [230,233,239], accent: [61,174,233], positive: [46,204,113],
              neutral: [240,169,65], negative: [224,92,92], dim: [230,233,239] };
function css(c, a) { const v = COL[c]; return `rgba(${v[0]},${v[1]},${v[2]},${a})`; }

/* ------------------------------------------------------------------ *
 * Border metrics — the frame the map sits in.
 *
 * The shipped icon strokes its frame at size/12 (`border.width:
 * Math.max(1, Math.round(size / 12))` in Glyph.qml): 2 px at 22 px, 3 px at
 * 34 px. Breeze's own panel icons at the same 22 px draw a *filled* wall of
 * one pixel — knotes (the Post-it) is `M 3,3 … M 4,4 …`: the wall is the
 * difference of two rectangles one unit in. So the shipped frame is twice
 * the neighbouring icons' wall, and far more at popup sizes, where
 * size/12 has no upper bound (35 px at 428 px).
 * ------------------------------------------------------------------ */
function borderPx(size, rule) {
  switch (rule) {
    case "shipped": return Math.max(1, Math.round(size / 12));
    case "cap2":    return Math.max(1, Math.min(2, Math.round(size / 12)));
    case "sqrt":    return Math.max(1, Math.min(2, Math.round(Math.sqrt(size) / 3.4)));
    case "hairline": return 1;
    case "hairline2": return size >= 120 ? 1.5 : 1;
  }
  return Math.max(1, Math.round(size / 12));
}
// The icon's own radius rule (0.18 of the side), and a constant one for large surfaces.
function radiusPx(size, rule) {
  switch (rule) {
    case "shipped": return Math.round(size * 0.18);
    case "const8":  return Math.min(8, size * 0.18);
    case "const12": return Math.min(12, size * 0.18);
    case "const16": return Math.min(16, size * 0.18);
  }
  return Math.round(size * 0.18);
}
// The frame as a rounded-rect path, centred on the given stroke width.
function framePath(ctx, w, h, bw, r) {
  const x = bw / 2, y = bw / 2, ww = w - bw, hh = h - bw;
  const rr = Math.min(r, ww / 2, hh / 2);
  ctx.beginPath();
  ctx.roundRect(x, y, ww, hh, rr);
}
function drawBorder(ctx, w, h, size, rim, rule, rrule) {
  const bw = borderPx(size, rule), r = radiusPx(size, rrule);
  ctx.lineWidth = bw;
  ctx.strokeStyle = rim === "error" ? css("negative", 1)
    : rim === "update" ? css("neutral", 1) : css("fg", 0.9);
  framePath(ctx, w, h, bw, r);
  ctx.stroke();
  return { bw, r };
}

/* Breeze's own 22 px wall, for the border comparison: the Post-it from
 * knotes-symbolic.svg (a filled frame one unit thick, the corner folded)
 * and a window drawn the same way. */
function drawKnotes(ctx, size) {
  const s = size / 22;
  ctx.save();
  ctx.scale(s, s);
  ctx.fillStyle = css("fg", 0.9);
  ctx.beginPath();
  ctx.roundRect(3, 3, 16, 16, 1.5);
  ctx.roundRect(4, 4, 14, 12, 0.5);
  ctx.fill("evenodd");
  ctx.restore();
}
function drawWindow(ctx, size) {
  const s = size / 22;
  ctx.save();
  ctx.scale(s, s);
  ctx.fillStyle = css("fg", 0.9);
  ctx.beginPath();
  ctx.roundRect(3, 4, 16, 14, 1.5);
  ctx.roundRect(4, 5, 14, 12, 0.5);
  ctx.fill("evenodd");
  ctx.beginPath();
  ctx.roundRect(5, 6, 3, 1, 0.5);
  ctx.fill();
  ctx.restore();
}

/* ------------------------------------------------------------------ *
 * Map base: a rectangle the full width of the popup, cells counted from
 * the lower left, drawn with a hairline gap between them.
 * ------------------------------------------------------------------ */
class MapConcept {
  constructor(cols, rows) {
    this.cols = cols; this.rows = rows;
    const n = cols * rows;
    this.d = new Float64Array(n); this.cls = new Int8Array(n);
    this.td = new Float64Array(n); this.tc = new Int8Array(n);
  }
  cell(x, y, a, c) { const i = y * this.cols + x; this.td[i] = a; this.tc[i] = c; }
  clear() { this.td.fill(0); this.tc.fill(EMPTY); }
  step(S, t) { this.clear(); this.pose(S, t); }
  ease(dt) {
    const k = Math.min(1, dt * 10);
    for (let i = 0; i < this.d.length; i++) {
      this.d[i] += (this.td[i] - this.d[i]) * k;
      if (this.tc[i] !== this.cls[i] && (k >= 1 || Math.abs(this.td[i] - this.d[i]) > 0.3)) {
        this.cls[i] = this.tc[i];
      }
    }
  }
  // Fill `order` (classes in time order) upward from the resident row, each
  // class the share of the context window it really is.
  fillContext(S, order) {
    const { cols, rows } = this;
    const cells = cols * (rows - 1);
    const per = S.capTok / cells;
    for (let y = 1; y < rows; y++)
      for (let x = 0; x < cols; x++) {
        const k = (y - 1) * cols + x;
        const lo = k * per, hi = lo + per;
        let acc = 0, cls = EMPTY;
        for (const c of order) {
          const cnt = c === CACHED ? S.cachedTok : c === READ ? S.readTok : S.writtenTok;
          if (hi > acc && lo < acc + cnt) { cls = c; break; }
          acc += cnt;
        }
        this.cell(x, y, CLS_ALPHA[cls], cls);
      }
  }
  residentRow(alpha = CLS_ALPHA[RESIDENT]) {
    for (let x = 0; x < this.cols; x++) this.cell(x, 0, alpha, RESIDENT);
  }
  render(ctx, w, h, S, opts) {
    const o = opts || {};
    ctx.clearRect(0, 0, w, h);
    const { bw, r } = drawBorder(ctx, w, h, Math.min(w, h), o.rim || "", o.border || "hairline2", o.radius || "const12");
    this.paint(ctx, w, h, bw, r, S, o);
  }
  // Cell geometry inside the frame: inset by the frame's padding, cells with a hairline gap.
  geom(w, h, bw, r, o) {
    const pad = o.pad === undefined ? Math.max(3, borderPx(w, o.border || "hairline2") + 4) : o.pad;
    const gap = o.gap === undefined ? 1 : o.gap;
    const x0 = bw + pad, y0 = bw + pad;
    const aw = w - 2 * (bw + pad), ah = h - 2 * (bw + pad);
    const cw = (aw - (this.cols - 1) * gap) / this.cols;
    const ch = (ah - (this.rows - 1) * gap) / this.rows;
    return { x0, y0, aw, ah, gap, cw, ch };
  }
  paint(ctx, w, h, bw, r, S, o) {
    const g = this.geom(w, h, bw, r, o);
    const rad = o.cellRadius === undefined ? Math.min(2, g.cw * 0.16) : o.cellRadius;
    ctx.save();
    framePath(ctx, w, h, bw, r);
    ctx.clip();
    for (let y = 0; y < this.rows; y++)
      for (let x = 0; x < this.cols; x++) {
        const i = y * this.cols + x;
        const a = this.d[i];
        if (a <= 0.01) continue;
        ctx.fillStyle = css(CLS_COLOR[this.cls[i]], Math.min(1, a));
        const px = g.x0 + x * (g.cw + g.gap);
        const py = g.y0 + (this.rows - 1 - y) * (g.ch + g.gap);
        ctx.beginPath();
        ctx.roundRect(px, py, g.cw, g.ch, rad);
        ctx.fill();
      }
    ctx.restore();
  }
  pose() {}
}

/* M1 — Context field, full width. The shipped icon's map (the resident row,
 * then the context upward, the cached stretch in accent) with no other idea
 * added: the question this one answers is how large and how fine the grid
 * can be before it stops reading as a grid. Cards below show 12×7, 20×11,
 * 32×17 and 48×25 at the popup's width. */
class ContextField extends MapConcept {
  pose(S) {
    this.residentRow();
    this.fillContext(S, [CACHED, READ, WRITTEN]);
    if (this.rows < 2) return;
    const cells = this.cols * (this.rows - 1);
    const per = S.capTok / cells;
    const edge = Math.floor(S.ctx / per);
    const x = edge % this.cols, y = 1 + Math.floor(edge / this.cols);
    if (y < this.rows) this.cell(x, y, 1, WRITTEN);
    if (S.phase === "prefill") {
      const f = Math.floor(S.t * 10);
      for (let y2 = 1; y2 < this.rows; y2++)
        for (let x2 = 0; x2 < this.cols; x2++) {
          const i = y2 * this.cols + x2;
          if (this.cls[i] === EMPTY || this.d[i] <= 0.02) continue;
          const near = Math.abs(x2 + y2 - f % (2 * this.cols));
          if (near < 2) this.cell(x2, y2, 1, this.tc[i]);
        }
    }
    if (S.phase === "decode") {
      const f = Math.floor(S.t * 10);
      for (let y2 = 1; y2 < this.rows; y2++)
        for (let x2 = 0; x2 < this.cols; x2++) {
          const i = y2 * this.cols + x2;
          if (this.cls[i] === EMPTY || this.d[i] <= 0.02) continue;
          const w = (f + 2 * x2 + 3 * y2) % 12;
          const v = 1 - Math.abs(w - 6) / 6;
          this.cell(x2, y2, (this.cls[i] === CACHED ? 0.7 + 0.3 * v : 0.45 + 0.55 * v), this.tc[i]);
        }
      const pulse = 1 - (f % 8) / 7;
      const x3 = edge % this.cols, y3 = 1 + Math.floor(edge / this.cols);
      if (y3 < this.rows) this.cell(x3, y3, 0.4 + 0.6 * pulse, WRITTEN);
      if (S.mtp) for (let j = 1; j < 3; j++) {
        const e = edge - j;
        if (e >= 0) this.cell(e % this.cols, 1 + Math.floor(e / this.cols), 0.5 + 0.5 * pulse, WRITTEN);
      }
    }
  }
}

/* M2 — Engine cross-section: the width is the engine's width (one column per
 * thing it holds at once), the height the context window seen from below:
 * the model resident, then the tokens it read from disk (accent), then the
 * tokens it read this turn, then the tokens it wrote — each band a share of
 * the window, the newest token at the top of the last band. What is left at
 * the top is the room the conversation still has. */
class CrossSection extends MapConcept {
  pose(S) {
    const { cols, rows } = this;
    this.residentRow(0.8);
    const bands = [[CACHED, S.cachedTok], [READ, S.readTok], [WRITTEN, S.writtenTok]];
    const cells = cols * (rows - 1);
    const per = S.capTok / cells;
    for (let y = 1; y < rows; y++) {
      for (let x = 0; x < cols; x++) {
        const k = (y - 1) * cols + x;
        const lo = k * per, hi = lo + per;
        let acc = 0, cls = EMPTY;
        for (const [c, cnt] of bands) {
          if (hi > acc && lo < acc + cnt) { cls = c; break; }
          acc += cnt;
        }
        if (cls === EMPTY) { this.cell(x, y, 0.1, EMPTY); continue; }
        // Inside a band, the column carries the turn's own texture: the band
        // is brighter where the engine is working now.
        let a = CLS_ALPHA[cls];
        if (cls === WRITTEN) {
          const age = (lo - acc) / Math.max(1, S.writtenTok);   // 0 newest … 1 oldest
          a = 0.55 + 0.45 * (1 - age);
        }
        if (cls === READ) {
          const w = (Math.floor(S.t * 10) + x) % 8;
          a = 0.5 + 0.28 * (1 - Math.abs(w - 4) / 4);
        }
        this.cell(x, y, a, cls);
      }
    }
    if (S.phase === "queued") {
      const pulse = 0.35 + 0.65 * Math.abs(Math.sin(S.t * 5));
      for (let y = 1; y < rows; y++) this.cell(0, y, pulse, CACHED);
    }
    if (S.phase === "decode" || S.phase === "done") {
      // The newest token, at the top of the written band.
      const edge = Math.floor((S.cachedTok + S.readTok + Math.max(1, S.writtenTok)) / per) - 1;
      if (edge >= 0 && edge < cells) {
        const x = edge % cols, y = 1 + Math.floor(edge / cols);
        const pulse = S.phase === "decode" ? 1 - (Math.floor(S.t * 10) % 8) / 7 : 0.9;
        this.cell(x, y, 0.4 + 0.6 * pulse, WRITTEN);
      }
    }
  }
  paint(ctx, w, h, bw, r, S, o) {
    MapConcept.prototype.paint.call(this, ctx, w, h, bw, r, S, o);
    // The band edges: a hairline at the boundaries the eye can measure.
    const g = this.geom(w, h, bw, r, o);
    const cells = this.cols * (this.rows - 1);
    const per = S.capTok / cells;
    ctx.save();
    ctx.strokeStyle = css("fg", 0.35);
    ctx.lineWidth = 1;
    for (const cnt of [S.cachedTok, S.cachedTok + S.readTok]) {
      if (cnt <= 0 || cnt >= S.capTok) continue;
      const y = 1 + cnt / per;                 // grid row where the band ends
      if (y >= this.rows) continue;
      const py = g.y0 + (this.rows - y) * (g.ch + g.gap) - g.gap / 2;
      ctx.beginPath();
      ctx.moveTo(g.x0, py);
      ctx.lineTo(g.x0 + g.aw, py);
      ctx.stroke();
    }
    ctx.restore();
  }
}

/* M3 — Slice weave: the context as a field, textured by the pacer. Each
 * column is one submitted slice and the dark columns are the gaps the
 * governor sleeps in: their width is the gap and the budget in force, their
 * rate the submissions a second, and the field's overall brightness the
 * share of time the GPU spent in paced submissions. Watch the weave coarsen
 * when the desktop goes idle (16 ms slices) and stop when only tokens are
 * being written. */
class SliceWeave extends MapConcept {
  pose(S) {
    const { cols, rows } = this;
    this.residentRow(0.85);
    this.fillContext(S, [CACHED, READ, WRITTEN]);
    if (S.pacedPct <= 0) return;
    const f = S.t;
    // Slice period from the counters, in seconds, and the gap inside it.
    const period = 1 / Math.max(1, S.submitsPerS);
    const duty = Math.min(1, S.pacedPct / 100 * 1.8);
    const perCell = period * cols / 0.9;       // the width shows about 0.9 s of work
    for (let y = 1; y < rows; y++) {
      for (let x = 0; x < cols; x++) {
        const i = y * cols + x;
        if (this.tc[i] === EMPTY) continue;
        const u = (x / cols) * perCell;
        const ph = ((u - f) % period + period) % period / period;
        const inGap = ph > duty;
        // The map stays legible when the loom nearly stops (decode): the gap
        // column dims the field, it does not blank it.
        this.cell(x, y, this.td[i] * (inGap ? 0.55 : 1), this.tc[i]);
      }
    }
  }
}

/* M4 — Token coastline: the same content with the grid dissolved — a filled
 * area whose top edge climbs one notch per cell of context, so the map reads
 * as one landscape (the conversation) rather than a lattice. The fill is
 * banded by source, the edge carries a marker that runs with the tokens and
 * leaves a bright wake while they move. */
class Coastline extends MapConcept {
  pose(S) {
    const { cols, rows } = this;
    // The width is the context window; the filled area is what it holds, and
    // its top edge climbs one notch per cell of context. The edge is given a
    // shallow ripple so the area reads as one landscape, not a bar chart.
    const full = Math.min(1, S.ctx / S.capTok);
    this.edge = new Float64Array(cols);
    for (let x = 0; x < cols; x++) {
      const t0 = (x + 0.5) / cols;              // 0 … 1 along the window
      this.edge[x] = full * (0.9 + 0.1 * Math.sin(t0 * 21 + S.t * 0.6));
      let cls = CACHED;
      if (S.ctx > 0 && t0 > S.cachedTok / S.ctx) cls = READ;
      if (S.ctx > 0 && t0 > (S.cachedTok + S.readTok) / S.ctx) cls = WRITTEN;
      const top = Math.round(this.edge[x] * (rows - 1));
      for (let y = 1; y < rows; y++) {
        this.cell(x, y, y <= top ? CLS_ALPHA[cls] : 0.08, y <= top ? cls : EMPTY);
      }
    }
    for (let x = 0; x < cols; x++) this.cell(x, 0, 0.85, RESIDENT);
    // A marker running the edge while the engine moves tokens.
    if (S.phase === "prefill" || S.phase === "decode") {
      const speed = S.phase === "prefill" ? 9 : 1.6;
      const hx = Math.floor(((S.t * speed) % 1) * cols);
      for (let k = -3; k <= 0; k++) {
        const x = (hx + k + cols) % cols;
        const top = Math.round(this.edge[x] * (rows - 1));
        if (top >= 1) this.cell(x, top, 0.55 + 0.45 * (1 + k / 3), WRITTEN);
      }
    }
  }
}

/* M5 — Console mosaic: the whole popup width as a scrollback — a column per
 * request or per slice of the last minute, its cells the phases of the turn
 * stacked (context depth down, work up). Densest of the five: it reads as a
 * map of the engine's work over the last while, not of one slot. Needs what
 * /a3i/requests gives (the timings of the requests that passed), not only
 * /slots. */
class ConsoleMosaic extends MapConcept {
  constructor(cols, rows) {
    super(cols, rows);
    // A scripted past: the last 60 s of requests, before this turn.
    this.past = [];
    for (let i = 0; i < 40; i++) {
      const kind = i % 7 === 3 ? "gap" : (i % 5 === 0 ? "restore" : "turn");
      this.past.push({ kind, depth: 0.25 + 0.6 * ((i * 37) % 100) / 100,
                       cached: 0.35 + 0.55 * ((i * 13) % 100) / 100,
                       out: 0.1 + 0.8 * ((i * 29) % 100) / 100 });
    }
  }
  pose(S) {
    const { cols, rows } = this;
    // The last columns are the turn in flight; before them, the scrollback.
    const live = Math.max(2, Math.round(cols * 0.18));
    for (let x = 0; x < cols - live; x++) {
      const p = this.past[x % this.past.length];
      const top = Math.round(p.depth * (rows - 1));
      const cachedTop = Math.round(p.cached * top);
      for (let y = 1; y < rows; y++) {
        if (p.kind === "gap" || y > top) { this.cell(x, y, 0.07, EMPTY); continue; }
        this.cell(x, y, y <= cachedTop ? 0.85 : 0.45, y <= cachedTop ? CACHED : READ);
      }
      const out = Math.round(p.out * (rows - 1));
      if (p.kind !== "gap" && out > 0) this.cell(x, Math.min(rows - 1, out), 0.9, WRITTEN);
    }
    this.residentRow(0.7);
    // The live stretch: the current map, read as the same stacked column.
    const top = Math.max(1, Math.round((S.ctx / S.capTok) * (rows - 1) * 1.0));
    for (let x = cols - live; x < cols; x++) {
      const cachedTop = Math.round((S.cachedTok / S.capTok) * (rows - 1));
      const writtenTop = Math.round(((S.cachedTok + S.readTok) / S.capTok) * (rows - 1));
      for (let y = 1; y < rows; y++) {
        if (y > top) { this.cell(x, y, 0.07, EMPTY); continue; }
        const cls = y <= cachedTop ? CACHED : y <= writtenTop ? READ : WRITTEN;
        let a = CLS_ALPHA[cls];
        if (S.phase === "decode" && cls === WRITTEN) {
          const w = (Math.floor(S.t * 10) + x + 2 * y) % 10;
          a = 0.55 + 0.45 * (1 - Math.abs(w - 5) / 5);
        }
        this.cell(x, y, a, cls);
      }
    }
  }
}

const MAP_CONCEPTS = [
  { id: "M1", cls: ContextField, cols: 20, rows: 11, title: "M1 · Context field",
    sub: "The shipped icon's map, nothing else: the resident row, the context upward, the cached stretch in accent, read and written tokens as the icon has them. The question here is only how fine the grid gets before it stops reading as a grid.",
    notes: ["20 × 11 at the popup's width: 19 px cells. The icon is 6 × 6 at 34 px: 4 px cells.",
            "Same five colours, so nothing has to be learned again.",
            "One more thing the width buys: the reading sweep and the writing field stop being a guess — a wave crossing twenty columns reads as a wave."] },
  { id: "M2", cls: CrossSection, cols: 24, rows: 13, title: "M2 · Cross-section",
    sub: "The height is the context window seen from below: the model resident, then the tokens restored from disk, then the tokens read this turn, then the tokens written — each band the share it really is. The blank at the top is the room the conversation still has.",
    notes: ["Reads as a measurement, not a pattern: the bands are proportional and their edges are drawn.",
            "The read band flickers along its length while prefill runs; the written band fades with age, brightest at the newest token.",
            "A restored slot is the accent band growing before anything is read — the disk's work visible as its own stratum."] },
  { id: "M3", cls: SliceWeave, cols: 30, rows: 12, title: "M3 · Slice weave",
    sub: "The pacer made a texture: a column is a submitted slice, the dark columns the gaps the governor sleeps in. Their width is the slice in force, their rate the submissions a second, the field's brightness the share of time the GPU was working.",
    notes: ["Watch the weave coarsen at t ≈ 4–5 s, when the desktop is idle and the slices are 16 ms instead of 8.",
            "Decode stops the loom: submissions drop to the token rate, so the texture nearly disappears.",
            "This is the only one of the five that draws a3i itself rather than the model's state — the thing the widget exists to say."] },
  { id: "M4", cls: Coastline, cols: 34, rows: 11, title: "M4 · Coastline",
    sub: "The grid dissolved: one filled area whose top edge climbs with the context, banded by where each token came from, with a marker running the edge while tokens move. Reads as a landscape of the conversation instead of a lattice.",
    notes: ["Fewest cells to draw (a path per column), so it stays cheap at any width.",
            "The edge is the one thing that visibly moves while the engine works, so it survives a small window.",
            "Weakest at rest: without the grid there is little to read at a glance."] },
  { id: "M5", cls: ConsoleMosaic, cols: 40, rows: 13, title: "M5 · Console mosaic",
    sub: "The whole width as a scrollback: a column per recent request, its cells the context it held, cached tokens in accent, an answer marked where it landed, gaps left blank. The last columns are the turn in flight.",
    notes: ["The most map: you can see the shape of the last minute of work, including the gaps.",
            "Needs more than /slots — the request history the governor already keeps at /a3i/requests, so it is a real ask and not a redraw.",
            "Risk: at panel widths the scrollback becomes noise; this one is for the popup only."] },
];
