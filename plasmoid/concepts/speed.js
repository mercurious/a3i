"use strict";

/* ------------------------------------------------------------------ *
 * Speed concepts: a glance at the icon says whether the engine is
 * running fast, about its usual, or slow.
 *
 * Needs concepts.js on the page first: COL, css, metrics, cellAt, the
 * Concept base, Shipped (the shipped glyph) and rimArc.
 *
 * The scenario runs three turns at three speeds — a turn with another
 * job on the GPU (slow), a normal turn, a turn with proposals (fast) —
 * with an idle stretch after each so the resting icon can be compared
 * while its verdict differs. The verdict is the average of the recent
 * turns against the model's own benchmark: the widget already keeps one
 * per model in its settings, and the rates come from the `timings` the
 * governor serves at /a3i/requests — no new data.
 * ------------------------------------------------------------------ */
const SP_T = 24;
const SP_SEGS = [
  { name: "idle",    a: 0.0,  b: 1.2,  note: "resident; the verdict carries the last minute" },
  { name: "prefill", a: 1.2,  b: 4.0,  note: "reading 6,400 prompt tokens — another job has the GPU: 620 read tok/s where its benchmark is 2,100" },
  { name: "decode",  a: 4.0,  b: 9.5,  note: "writing 128 tokens at 13 tok/s — the model's benchmark is 28 (slow)" },
  { name: "idle",    a: 9.5,  b: 11.0, note: "verdict slow: the recent turns ran at half this model's benchmark" },
  { name: "prefill", a: 11.0, b: 13.2, note: "reading again — 5,888 of 6,400 reused from the cache" },
  { name: "decode",  a: 13.2, b: 16.6, note: "writing 96 tokens at 27 tok/s (average)" },
  { name: "idle",    a: 16.6, b: 18.0, note: "verdict average: back to the model's usual" },
  { name: "prefill", a: 18.0, b: 20.0, note: "reading again — the cache carries the prompt" },
  { name: "decode",  a: 20.0, b: 22.4, note: "writing 112 at 44 tok/s with proposals (fast)" },
  { name: "idle",    a: 22.4, b: 24.0, note: "verdict fast: the recent turns run well over the benchmark" },
];
function spSeg(t) { return SP_SEGS.find(s => t >= s.a && t < s.b) || SP_SEGS[SP_SEGS.length - 1]; }
function sp(t, a, b) { return Math.min(1, Math.max(0, (t - a) / (b - a))); }

// The model's own benchmark, as the widget keeps it: 28 answer and 2,100
// prompt tokens a second. The verdict is the recent turns' share of it.
const SP_BASE_TPS = 28, SP_BASE_READ = 2100;
function tierOf(r) { return r < 0.8 ? "slow" : r > 1.15 ? "fast" : "avg"; }

// The verdict as an EWMA of the turns so far, written out piecewise.
function verdictAt(t) {
  if (t < 4.0) return 1.0;
  if (t < 9.5) return 1.0 - 0.48 * sp(t, 4.0, 9.0);
  if (t < 11.0) return 0.52;
  if (t < 13.2) return 0.52 + 0.13 * sp(t, 11.0, 13.2);
  if (t < 16.6) return 0.65 + 0.35 * sp(t, 13.2, 16.4);
  if (t < 18.0) return 1.0;
  if (t < 20.0) return 1.0 + 0.1 * sp(t, 18.0, 20.0);
  if (t < 22.4) return 1.1 + 0.3 * sp(t, 20.0, 22.2);
  return 1.4 - 0.05 * sp(t, 22.4, 24.0);
}

function speedScenario(t) {
  const s = spSeg(t);
  const S = { t, phase: s.name, note: s.note,
              ctxCap: 8192, ctx: 4096, cached: 0, mtp: false,
              readFrac: 0, tokRate: -1, doneT: 0,
              verdict: verdictAt(t), live: verdictAt(t) };
  if (s.name === "prefill" && t < 11.0) { S.cached = 4096; S.readFrac = sp(t, s.a, s.b);
    S.ctx = 4096 + 2304 * S.readFrac; S.live = 620 / SP_BASE_READ; }
  if (s.name === "prefill" && t >= 11.0) { S.cached = 6016; S.readFrac = sp(t, s.a, s.b);
    S.ctx = 6528; S.live = 1.0; }
  if (s.name === "decode" && t < 11.0) {
    const u = sp(t, s.a, s.b);
    S.cached = 4096; S.ctx = 6400 + Math.round(128 * u);
    S.tokRate = 13; S.live = 13 / SP_BASE_TPS;
  }
  if (s.name === "idle" && t >= 9.5) { S.ctx = 6528; S.cached = 6016; }
  if (s.name === "decode" && t >= 13.2 && t < 18.0) {
    const u = sp(t, s.a, s.b);
    S.cached = 6016; S.ctx = 6528 + Math.round(96 * u);
    S.tokRate = 27; S.live = 27 / SP_BASE_TPS;
  }
  if (s.name === "decode" && t >= 20.0) {
    const u = sp(t, s.a, s.b);
    S.cached = 6016; S.mtp = true; S.ctx = 6624 + Math.round(112 * u);
    S.tokRate = 44; S.live = 44 / SP_BASE_TPS;
  }
  if (s.name === "idle" && t >= 16.6 && t < 22.4) { S.ctx = 6624; }
  if (s.name === "idle" && t >= 22.4) { S.ctx = 6736; }
  S.tier = tierOf(S.verdict);
  S.liveTier = tierOf(S.live);
  return S;
}

/* ------------------------------------------------------------------ *
 * The five concepts, each drawing the shipped glyph underneath and
 * adding one channel for speed.
 * ------------------------------------------------------------------ */

/* S1 — Speedometer row: the resident bottom row doubles as the gauge.
 * Its lit count is the verdict: 2 of 6 cells slow, 4 average, 6 fast.
 * The cells above the benchmark notch (level 4) go positive, so the
 * last two cells say "over your usual". While a turn runs the row reads
 * the live rate instead, and settles back to the average when it ends. */
class SpeedRow extends Shipped {
  pose(S) {
    super.pose(S);
    const n = this.n;
    const r = (S.phase === "prefill" || S.phase === "decode") ? S.live : S.verdict;
    const level = Math.max(1, Math.min(n, Math.round(Math.max(0.35, r) / 1.4 * n)));
    const bench = Math.round(1.0 / 1.4 * n);
    for (let x = 0; x < n; x++) {
      const over = x >= bench;
      this.set(x, 0, x < level ? (r < 0.8 ? 0.55 : 1) : 0.12,
        x < level && over ? "positive" : "fg");
    }
  }
}

/* S2 — Gain: no new element at all — the whole filled map simply gains
 * brightness with speed. A slow average dims it to just above the
 * empty-cell floor; the usual and above burn full. The most integrated
 * of the five, and the least assertive. */
class SpeedGain extends Shipped {
  pose(S) {
    super.pose(S);
    const g = 0.4 + 0.6 * Math.min(1, Math.max(0, (S.verdict - 0.4) / 0.8));
    for (let i = 0; i < this.tg.length; i++) {
      if (this.tgc[i] !== "dim" && this.tg[i] > 0.2) this.tg[i] *= g;
    }
  }
}

/* S3 — Signal pips: three cells held at the top right, lit one/two/three
 * for slow/average/fast, like the signal bars on a phone. They sit off
 * the context map, so they cannot be misread as tokens — at the cost of
 * three cells the map could have used. */
class SpeedPips extends Shipped {
  pose(S) {
    super.pose(S);
    const n = this.n, pips = Math.max(2, n - 3);
    const lit = S.tier === "slow" ? 1 : S.tier === "fast" ? pips : Math.max(2, Math.round(pips / 2));
    for (let k = 0; k < pips; k++) {
      const x = n - pips + k;
      this.set(x, n - 1, k < lit ? (S.tier === "fast" ? 1 : 0.85) : 0.12,
        k < lit ? "fg" : "dim");
    }
  }
}

/* S4 — Needle: a pip rides the frame's top edge, left for slow, right
 * for fast — the speedometer needle taken literally. It lives on the
 * frame, where the grid has no room left, and reads over any grid
 * animation; the frame's colour stays the phase's. */
class NeedleRim extends Shipped {
  rim(ctx, size, S) {
    if (!S.ctx) return;
    const bw = Math.max(1, size / 12), r = size * 0.18;
    const side = size - bw, P = 4 * (side - 2 * r) + 2 * Math.PI * r;
    const top = (side - 2 * r) / P;
    const u = 0.015 + (top - 0.03) * Math.min(1, Math.max(0, (S.verdict - 0.35) / 1.05));
    // Accent for the resting pip, positive past the benchmark: the frame's own
    // colour would make the pip invisible, and its colour already carries phase.
    rimArc(ctx, size, u, 0.03, S.tier === "fast" ? "positive" : "accent", 0.95);
  }
}

/* S5 — Live rate: no resting channel at all — the engine's own motion
 * carries it. The reading sweep and the writing field advance at the
 * token rate: a fast model visibly shimmers and pulses faster, a slow
 * one moves like it is wading. Nothing at rest; while it runs, the
 * speed is the animation. */
class LiveRate extends Shipped {
  pose(S) {
    const n = this.n, total = n * n;
    const k = Math.max(0.35, Math.min(2, S.live));
    const f = Math.floor(S.t * 10 * ((S.phase === "prefill" || S.phase === "decode") ? k : 1));
    const filled = S.ctxCap > 0
      ? Math.min(total, n + Math.round((total - n) * Math.min(1, (S.ctx || 0) / S.ctxCap)))
      : n;
    const cachedShare = S.ctx > 0 ? Math.min(1, (S.cached || 0) / S.ctx) : 0;
    const accent = Math.min(filled, Math.round(filled * cachedShare));
    for (let i = 0; i < filled; i++) {
      const x = i % n, y = Math.floor(i / n);
      this.set(x, y, i < accent ? 0.9 : 1, i < accent ? "accent" : "fg");
    }
    if (S.phase === "prefill") {
      for (let i = 0; i < total; i++) {
        const x = i % n, y = Math.floor(i / n);
        const near = Math.abs(x + y - f % (2 * n));
        const lit = i < filled;
        const v = near < 2 ? (lit ? 1 : 0.45) : lit ? (i < accent ? 0.55 : 0.7) : 0.15;
        this.set(x, y, v, lit && i < accent ? "accent" : "fg");
      }
    }
    if (S.phase === "decode") {
      for (let i = 0; i < filled; i++) {
        const x = i % n, y = Math.floor(i / n);
        const w = (f + 2 * x + 3 * y) % 12;
        const v = 1 - Math.abs(w - 6) / 6;
        const isAcc = i < accent;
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

const SPEED_CONCEPTS = [
  { id: "S1", cls: SpeedRow, title: "S1 · Speedometer row",
    sub: "The resident bottom row becomes the gauge: two of six cells lit is slow, four is the model's usual, six is over it — the cells past the benchmark notch in the positive colour. It lives in the inert grid, where the owner asked for it.",
    notes: ["<b>at rest</b>: the row is the average of the recent turns against the model's benchmark — the glance answer.",
            "<b>while running</b>: the row reads the live rate, so you see the turn itself speed up or drag.",
            "<b>cost</b>: the row stops being only the resident pip; the map above it is untouched.",
            "Port: one more input to the map (the verdict) and the bottom row's values."] },
  { id: "S2", cls: SpeedGain, title: "S2 · Gain",
    sub: "Nothing new is drawn: the filled map simply gains brightness with speed. A slow stretch dims the whole map to just above the empty floor; the usual burns as it does now; fast is full.",
    notes: ["<b>at rest</b>: the map itself looks subdued or alive — the most integrated, least to learn.",
            "<b>limit</b>: average and fast are hard to tell apart once the map is at full gain; it says slow vs not-slow better than fast vs usual.",
            "<b>clash</b>: the offline icon is the whole icon dimmed; a dim map has to stay clearly above that.",
            "Cheapest port of the five: one multiplier on the cell alpha."] },
  { id: "S3", cls: SpeedPips, title: "S3 · Signal pips",
    sub: "Three cells held at the top right light one, two or three for slow, average, fast — the phone's signal bars. They sit outside the map, so they can never be misread as tokens.",
    notes: ["<b>at rest</b>: an unambiguous three-state read, the easiest to glance.",
            "<b>cost</b>: three of the thirty-six cells leave the context map; at 4×4 only two pips fit and the states blur.",
            "It adds a fixed element the map round deliberately removed — worth checking it does not read as clutter beside Breeze's icons."] },
  { id: "S4", cls: NeedleRim, title: "S4 · Needle",
    sub: "The speedometer taken literally: a short pip rides the frame's top edge, far left slow, far right fast, over any grid animation the phase is running.",
    notes: ["<b>at rest and at work</b>: the pip holds the average while the grid does its phase.",
            "<b>frame budget</b>: the frame already carries phase by colour and the rim animations; a standing pip is the first permanent mark on it.",
            "Needs the rim canvas painted while idle, which it currently is not."] },
  { id: "S5", cls: LiveRate, title: "S5 · Live rate",
    sub: "The engine's own motion carries the speed: the reading sweep and the writing field advance at the token rate, so a fast model visibly shimmers faster and a slow one wades. Nothing at rest.",
    notes: ["<b>while running</b>: the truest read — you watch the work itself speed up, no symbol at all.",
            "<b>at rest</b>: says nothing; a glance after the turn is over keeps no verdict.",
            "<b>cost</b>: none on the grid — the shimmer already exists, the clock just scales.",
            "Complements rather than replaces a resting channel: S1+S5 or S2+S5 are the pairs to weigh."] },
];
