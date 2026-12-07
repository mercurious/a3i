# a3i feasibility dossier

2026-12-06. MacBook Pro 14" M1 Max (8P+2E, 62 GiB), kernel 7.3.4-asahi 16K, Mesa 26.2.8 Honeykrisp
(Vulkan 1.4), KDE Plasma 6.8.4 Wayland, 120 Hz panel.

## 1. Verdict

**The submit patch can be built, and on the model size you care about it costs too much.** Gate 1
of the spike (§4.8) passed 2 of 8 cells. Paced submission in llama.cpp's Vulkan backend took the
desktop from unusable during inference (Chrome scrolling at 2–3 fps in prefill, 23–40 in decode)
to 104–120 FPS with a 0.5 ms gap, Chrome scrolling at 112–120 fps. On the 5 GB model that costs
a third of prefill speed and a sixth of decode speed. On the 17.6 GB model it costs half of
prefill, and what is left (33–38 t/s) is 1.2–1.4x what the CPU does without disturbing the
desktop (27 t/s on a shorter prompt, §4.3); that model already decodes faster on the CPU. For
13–20 GB models the patch is therefore not a project. What is left there is routing (§9) and the
kernel route.

| Idea | Call | Deciding evidence |
|---|---|---|
| Ground-up engine for Asahi | **No** | The choke is a GPU *scheduling* problem (§4.3, §4.5), not an engine-architecture problem. Throughput is capped by the driver: on a 17.6 GB model the CPU decodes faster than the GPU (12.0 vs 7.8 t/s, §4.3). A new engine inherits both limits and costs months against a budget of a few weekends. |
| Fork Strata | **No** | No Vulkan backend exists upstream; Linux aarch64 is CUDA-only. Your install has no engine component at all (§3). A fork means writing the Vulkan backend from zero inside someone else's codebase. |
| llama.cpp + submit patch + Rust governor ("thin a3i") | **Not for 13–20 GB models** | Gate 1 (§4.8). 5 GB model: prefill 67% of stock at 109–120 FPS (pass), decode 82–84% at 117–120 FPS (bar 85%). 17.6 GB model: prefill 45–53% at 105–116 FPS (bar 60%), decode 78–80% (bar 85%), and the CPU decodes that model at 12.0 t/s against the paced GPU's 6.1. |
| Kernel/Mesa route (compute preemption) | **Next** | The only route found that would not trade speed for smoothness. You allow driver-depth work. The kernel driver already allocates compute preemption buffers; nothing found says it is active. One weekend to learn whether G13 does it. |

What is new here relative to public work: frame pacing measured on a logged-in compositor.
omarchy-mlx, the closest prior art, caps submissions at 2–6 ms and states it never measured that.
This lab did. Short submissions alone were not enough in any run (§4.5), and the duty a desktop
can spare depends on what is in front (§4.7). Gate 1 adds what bounded, gapped submission costs in
tokens per second, that a dispatch cannot be cut finer than one workgroup runs, and that cutting
with `vkCmdDispatchBase` works on Honeykrisp (§4.8).

## 2. Brief (from the interview)

| Question | Answer |
|---|---|
| Workloads | Chat, coding/agent loops, unattended batch, voice. No training. |
| Foreground while it runs | Browser, editor, terminals |
| Symptoms | Cursor/scroll stutter, typing and app-launch lag, UI freezes of a second or more |
| Speed vs responsiveness | Adaptive: full speed when idle, yield immediately on input |
| Model class | 13–20 GB (27–35B, including MoE) |
| llama.cpp Vulkan tried directly | No, or not sure it was on the GPU |
| Audience | You, this machine |
| Stack depth allowed | Anything, including Mesa and kernel patches |
| If tuned llama.cpp plus a yield layer is enough | Ship that as v0; new engine only where it measurably wins |
| Interfaces | OpenAI HTTP, Ollama API, GGUF as-is |
| Language | Rust (no `rustc`/`cargo` installed yet) |
| Effort | A few weekends: prove or kill |

## 3. Premise check: what the tools do on this machine

The starting claim was that Unsloth, Strata and Alpaca ignore the GPU and hammer the CPU. That is
true for one of the three.

| Tool | What it runs here | GPU used? | Evidence |
|---|---|---|---|
| Ollama 0.40.14 / Alpaca | llama.cpp, CPU backends only | No | `/usr/local/lib/ollama` holds `libggml-cpu-*.so` and CUDA dirs, no `libggml-vulkan.so`. Alpaca's managed Ollama under `~/.var/app/com.jeffser.Alpaca` likewise (research agent's file listing). An upstream PR to ship Vulkan for linux-arm64 was reported open ([ollama#18466](https://github.com/ollama/ollama/pull/18466), not re-read by me). |
| Unsloth Studio 2026.12.3 | `llama-server`, llama.cpp b13019, bundle `linux-vulkan-arm64` | **Yes** | `~/.unsloth/llama.cpp/UNSLOTH_PREBUILT_INFO.json` (`"backend": "vulkan"`), `build/bin/libggml-vulkan.so`. Studio's own logs show `Vulkan0: Apple M1 Max (G13C C0)`, 42/42 layers offloaded, 12–16 t/s decode on Qwen4-35B-A3B IQ2_S (research agent's reading of `~/.unsloth/studio/logs`). |
| Strata 0.2.13 | Control and Terminal components only | No engine installed | `~/.local/share/strata/components/` contains only `control`; `.updates/state.json` has `"engine": {}`. Upstream ([Niko1221/Strata](https://github.com/Niko1221/Strata), MIT) ships CUDA, HIP, SYCL, Metal; linux-aarch64 is CUDA for DGX Spark only (research agent, not re-read). |

So with Unsloth the desktop choked *while* the GPU was doing the work. The GPU being used is the
cause of the stutter, not the cure. §4 measures that directly.

## 4. Measurements

Raw data, instruments and rerun commands: `lab/` (`lab/README.md`).

### 4.1 Method and limits

Three stand-ins for the desktop run beside each load:

- `es2gears_wayland`: a real vsynced client presented through KWin. **Headline metric.** Idle: 117–120 FPS.
- `vkprobe probe`: a trivial compute dispatch at 120 Hz from a second process; submit-to-fence latency.
- `cpuprobe`: a UI-thread stand-in at 120 Hz: wake latency, a 2 ms CPU slice, a 16 MiB memcpy.
  Idle: wake p99 0.06 ms, slice p50 2.0 / p99 3.0 ms, memcpy p50 0.63 / p99 1.1 ms.

Limits that matter when reading the tables:

- The desktop was in use throughout (Chrome, a music player, this agent). Repeats differ, sometimes
  by a lot; ranges are shown and §4.6 is about exactly that.
- es2gears gives 5 s averages, not frame-time distributions. "n/r" means it produced no complete
  window inside the phase, which happens when frames arrive too slowly or irregularly; it is not a number.
- Most cells are one or two runs of 10–50 s. Treat single values as indicative.
- The Asahi DRM driver exposes no per-client GPU time (`fdinfo` has no `drm-` keys), so GPU duty is
  computed from the load's own job count and length.
- The multi-second freezes you reported were **not reproduced**. Largest single stall seen: 140 ms
  on the GPU side, 112 ms on the CPU side.

### 4.2 Status quo: Ollama (CPU-only), quiet desktop

| Model | Prefill t/s | Decode t/s | FPS | UI wake p99 / max (ms) | 2 ms slice p99 / max (ms) |
|---|---|---|---|---|---|
| gemma4:12b Q4_K_M (8 GB) | 32.2 | 5.3 | 109–117 | 7.5 / 66 | 11.6 / 54 |
| qwen3.8:27b (17 GB) | 18.0 | 3.0 | 100–117 | 8.7 / 112 | 9.9 / 43 |

Frames mostly survive. What breaks is CPU-side tail latency: a UI thread waits up to 112 ms to
run and a 2 ms slice takes up to 54 ms. That matches "typing and app-launch lag". CPU pressure
(PSI `some`) sat at 18–22%. And it is slow.

### 4.3 llama.cpp b13019: CPU against stock Vulkan

Same binary, same GGUF, `-c 8192`, one slot. Prefill is a ~3,200–3,400-token prompt (996 tokens for
CPU on the mid model); decode is 320 tokens (small) or 128 (mid). Two values = two runs. A first
run on an earlier harness is left out; it had CPU decode on the small model at 23.0 t/s.

| Model | Path | Prefill t/s | Decode t/s | FPS prefill | FPS decode | UI wake p99 (ms) |
|---|---|---|---|---|---|---|
| gemma-4-E4B q4_0 (5.2 GB) | CPU, 8 threads | 221 / 175 | 18.4 / 13.9 | 50–63 / 50 | 107 / 72–100 | 1.7 / 2.8 |
| gemma-4-E4B q4_0 (5.2 GB) | Vulkan, defaults | 285 / 285 | 24.3 / 25.2 | 10 / 26 | 27 / 11 | 0.06 |
| Inkling-2-Mini Q4_K_XL (17.6 GB) | CPU, 8 threads | 27.4 | 12.0 | 107–114 | 116 | 2.0 |
| Inkling-2-Mini Q4_K_XL (17.6 GB) | Vulkan, defaults | 70.8 | 7.8 | 17 | 14–31 | 0.06 |

- **Stock GPU inference takes a 120 FPS desktop to 10–31 FPS**, in both phases, on both models.
  The CPU probes do not move at all. This is your stutter, and it is pure GPU contention.
- During Vulkan prefill the compute probe's worst wait for the GPU was 119–140 ms (p99 114–116 ms).
  llama.cpp submits a 2048-token batch in pieces that long.
- **The GPU is not clearly faster.** On the 5 GB model it wins prefill by 1.3–1.6x and decode by
  1.3–1.8x. On the 17.6 GB model it wins prefill 2.6x and *loses* decode (7.8 vs 12.0 t/s).
- `SCHED_IDLE` on the CPU path did not help (prefill FPS 52–58, speed −13 to −22%).
- Server RSS on the 17.6 GB model: 22 GB on CPU, under 1 GB on Vulkan (weights live in GPU buffers).

For scale, a third-party table reports llama.cpp Metal on the same chip under macOS at about
131 t/s prefill and 12.3 t/s decode for a 27B Q4_K_M
([omarchy-mlx BENCHMARKS](https://github.com/joshuaswarren/omarchy-mlx), research agent, not re-read).

### 4.4 Existing llama.cpp knobs do not fix it

The bundled build has `GGML_VK_MAX_NODES_PER_SUBMIT` (default 100), `GGML_VK_SERIALIZE_SUBMISSIONS`
and `-ub`. Small model; two values = runs at 17:47–17:59 and 18:00–18:03.

| Config | Prefill t/s | Prefill FPS | Decode t/s | Decode FPS |
|---|---|---|---|---|
| defaults | 285 / 285 | 10 / 26 | 24.3 / 25.2 | 27 / 11 |
| NODES=10 | 288 / 289 | n/r | 24.1 / 21.4 | 47 / 19 |
| NODES=1 | 290 / 286 | n/r | 20.6 / 13.4 | 108–118 / 40 |
| NODES=4, `-ub 256` | 254 / 249 | 13–42 / n/r | 22.5 / 16.7 | 114 / 33 |
| NODES=1, `-ub 128` | 221 | n/r | 20.7 | 110 |
| NODES=1, `-ub 32` | 74 | 12 | 20.6 | 110 |
| SERIALIZE, NODES=1 | 275 | 16 | 8.0 | 121 |
| SERIALIZE, NODES=1, `-ub 128` | 198 | 47 | 8.1 | 121 |
| SERIALIZE, NODES=1, `-ub 32` | 65 | 54–78 | 8.2 | 122 |

Mid model, one run: NODES=1 gave prefill 71.1 t/s at 19 FPS, decode 6.1 t/s at 117 FPS.

- **Decode** can be made smooth with NODES=1, at 53–85% of default speed, but only in one of the two
  runs. The only setting at full frame rate was SERIALIZE with NODES=1, at a third of the speed;
  it was run once.
- **Prefill** is unsolved. Nothing exceeded 78 FPS, and that cost 77% of the speed.
- Why: `ggml_vk_graph_compute` flushes after a *fraction of the graph* (total flops / 40, clamped
  to 100 MFLOP–200 GFLOP) or N nodes. Nothing bounds a submission in time, and a single node is
  never split, so one large-batch matmul is one long, unpreemptable job.

### 4.5 How this GPU schedules compute (synthetic load)

`vkprobe load` submits a calibrated compute job back to back, optionally sleeping between jobs.

1. **A running compute job is not preempted.** A second compute client waits out the job in flight:
   probe p99 was 1.4, 2.2, 4.4, 8.3, 16.3, 32.2, 64.2 ms for 1, 2, 4, 8, 16, 32, 64 ms jobs.
2. **The switch point is `vkQueueSubmit`, not the dispatch.** Sixteen 2 ms dispatches in one submit
   stalled the probe 26.6 ms, the length of the whole submit.
3. **Queued jobs do not block other clients.** With four 1 ms jobs in flight the probe still waited
   1.2 ms.
4. **`VK_KHR_global_priority` LOW does nothing measurable.** 30 vs 31 FPS at 1 ms jobs, 17–34 vs 18
   at 2 ms. Honeykrisp does pass LOW to the kernel and rejects HIGH/REALTIME
   ([hk_queue.c](https://gitlab.freedesktop.org/mesa/mesa/-/blob/main/src/asahi/vulkan/hk_queue.c), read today).
5. **A render client is hurt far more than a compute client.** Under continuous 2 ms jobs the
   compute probe kept 120 Hz with p99 2.2 ms while es2gears fell to 17–34 FPS. So a compute probe, or a
   submission-length histogram, understates the damage. Measure with something that presents frames.
6. **Idle gaps between jobs matter more than job length**, see the table.
7. **Vblank phase does not matter** (quiet desktop only). The load was confined to a window inside
   each refresh and the window moved in 1 ms steps. At 61–67% duty all nine offsets gave 117–123 FPS;
   at 41–44% duty eight gave 118–122 and one 88–96; the unsynchronised controls gave 118–119. A 20%
   duty block read 83–102 including its control, while the idle baseline itself was at 110–113.
   Also: `DRM_IOCTL_WAIT_VBLANK` on `apple-drm` returns `EOPNOTSUPP`; `wp_presentation` works.
8. **Extra small render clients do not matter.** 0, 2 or 6 more es2gears: 115–120 FPS throughout.
9. Serial submit-and-wait costs 0.18–0.44 ms per job on top of GPU time; keeping jobs queued removes it.

es2gears FPS by pattern. Same binary, same parameters, two times of day:

| Job + idle gap | GPU duty | FPS, 17:41–17:46 | FPS, 18:14–18:23 |
|---|---|---|---|
| none | 0 | 120 | 117–120 |
| 0.4 ms, no gap | 0.93–0.97 | 80 | 65 (at 18:05) |
| 0.5 ms + 0.15 ms | 0.67 | | 119 |
| 1 ms, no gap | 0.99 | 30 | |
| 1 ms + 0.15 ms | 0.81 | | 120 |
| 1 ms + 1 ms | 0.49 | 80 | 116–117 |
| 1 ms + 3 ms | 0.25 | 96 | |
| 1 ms + 7 ms | 0.13 | 104 | |
| 2 ms, no gap | 0.99 | 17–34 | |
| 2 ms + 0.15 ms | 0.90 | | 81 |
| 2 ms + 0.5 ms | 0.78 | | 116–120 |
| 2 ms + 2 ms | 0.49 | 70 | 118 |
| 2 ms + 6 ms | 0.25 | 91 | |
| 4 ms + 4 ms | 0.50 | 65 | |
| 4, 8, 16 ms, no gap | ~1 | n/r | |

The right-hand column is the case for a project: **2 ms jobs with a 0.5 ms gap kept the desktop at
full frame rate while compute held 78% of the GPU.** The left-hand column is the case against:
at 50% duty, with longer gaps, a third to nearly half of the frames were lost. §4.7 explains the
difference.

### 4.6 The two regimes (resolved in §4.7)

The inference runs split the same way as the synthetic ones. NODES=1 decode: 20.6 t/s at 108–118 FPS
(about 17:50), then 13.4 t/s at 40 FPS (18:01), then 117 FPS on the mid model (18:31).

| Window | Regime | Serial round trip per job |
|---|---|---|
| 17:21–17:46 | bad | 0.44, 0.37, 0.37 ms |
| 17:47–17:59 | good | not sampled |
| 18:00–18:05 | bad, recovering | 0.34 ms |
| 18:07–18:34 | good | 0.18, 0.18 ms |

What is known:

- The per-job round trip tracks the regime, so some system state is slowing *every* GPU hand-off by
  about 0.2 ms in the bad one.
- Chrome was at 33% + 20% CPU at 17:19, 11% + 6% at 18:03, and gone from the top of `top` at 18:23.
- Small extra render clients do not reproduce it (§4.5 item 8).

At the time of the first draft this was the open problem: if gaps only worked on a quiet desktop,
GPU inference could not be made polite from userspace. Gate 0 tested it.

### 4.7 Gate 0: gaps with Chrome busy

`lab/gate0.py`, two runs, 19:29–19:43 and 19:44–19:49, no other Chrome running, load average
0.3–1.0. A separate Chrome 158 (throwaway profile, GPU-accelerated:
`ANGLE (Mesa, AGX G13/G14, OpenGL ES 3.2)`) ran `lab/gate0/page.html` and reported its own frame
pacing. Blocks alternated clean and busy; every block ran identical calibrated jobs for 12 s each.
Cells are es2gears FPS, with Chrome's share of late frames (more than 12.5 ms after the previous
one) in brackets. "⅓ of frame" and "⅔ of frame" are estimates of the WebGL page's GPU cost,
scaled from the shader loop count at which the page alone starts missing frames.

| Job + gap | GPU duty | Clean (4 blocks) | 1080p60 video | Auto-scroll | WebGL, ⅓ of frame |
|---|---|---|---|---|---|
| none | 0 | 115–118 | 120 (0.3%) | 119 (2.7%) | 124 (1.6%) |
| 2 ms, no gap | 0.99 | 50–53 | 61 (4.5%) | 55 (59%) | 24 (97%) |
| 2 ms + 0.5 ms | 0.78 | 105–107 | 110 (1.0%) | 109 (9.3%) | 64 (49%) |
| 2 ms + 1 ms | 0.65 | 112–113 | 115 (0.8%) | 115 (6.6%) | 86 (30%) |
| 2 ms + 2 ms | 0.50 | 115–117 | 116 (0.6%) | 118 (1.9%) | 109 (12%) |
| 1 ms + 1 ms | 0.50 | 116–118 | 120 (0.3%) | 122 (0.7%) | 115 (8.2%) |
| 1 ms + 0.15 ms | 0.81 | 104–107 | 116 (0.9%) | 111 (9.9%) | 75 (41%) |

**Gate: pass in all seven blocks** (a 2 ms gapped pattern at ≥105 FPS and ≥50% duty). In the WebGL
block only the 50% pattern clears it.

A second run varied how heavy the foreground is, and repeats the patterns from the 17:41 run:

| Job + gap | GPU duty | Clean | WebGL, ⅓ of frame | WebGL, ⅔ of frame | 17:41 run (§4.5) |
|---|---|---|---|---|---|
| none | 0 | 118 | 124 (2.4%) | 116 (5.5%) | 120 |
| 2 ms + 2 ms | 0.50 | 116 | 110 (11%) | 75 (41%) | 70 |
| 1 ms + 1 ms | 0.50 | 118 | 114 (8.6%) | 83 (34%) | 80 |
| 1 ms + 3 ms | 0.26–0.33 | 115 | 117 (4.8%) | 103 (17%) | 96 |
| 1 ms + 7 ms | 0.13–0.19 | 117 | 122 (2.3%) | 112 (12%) | 104 |
| Round-trip marker (fit intercept, ms) | | 0.17 | 0.23 | 0.27 | 0.37 |

What this settles:

- **The regimes are one variable: GPU time the foreground needs.** FPS loss and the round-trip
  marker both rise with it, and the 17:41 numbers sit just past the ⅔ column. `[INFERENCE]` At
  17:41 the heavy client was your own Chrome (33% + 20% CPU at 17:19); that was not observed directly.
- **Clean-desktop results are repeatable.** Four clean blocks agreed within 3 FPS on every pattern.
- **Video and scrolling are light.** 65–78% duty holds 109–116 FPS. Video kept presenting 58–60
  frames a second in every case, even with no gap at all. Scrolling shows 7–10% late frames above
  50% duty and is indistinguishable from idle at 50%.
- **A GPU-heavy foreground is not.** At ⅓ of the frame, 50% duty costs 8–12% late frames. At ⅔,
  even 14% duty costs frames (112 FPS and 12% late against 116 and 5.5% with no load).
- **1 ms jobs beat 2 ms jobs at equal duty** in every busy block (video 120 vs 116, scroll 122 vs
  118, WebGL ⅓ 115 vs 109, WebGL ⅔ 83 vs 75).
- **The load cannot feel the contention in its own jobs.** A 2 ms job averaged 2.02 ms clean and
  2.09 ms beside WebGL ⅓. A trivial job's round trip moved only at ⅔ (0.10 to 0.19 ms).
- CPU probes were flat throughout (wake p99 0.06 ms, CPU pressure under 0.5%). The cpufreq sampler
  read maximum frequency in every sample and tells nothing.

So no fixed gap is right. The governor has to measure frame pacing and move the duty: about 78%
with nothing demanding in front, 50% or less beside a GPU-heavy page, near zero when the foreground
wants most of the frame. For that last case CPU decode (§4.3) is the fallback.

Not covered: a native game or emulator in front, a second display, and whether your Chrome at
17:41 was the cause.

### 4.8 Gate 1: the submit patch

`patch/ggml-vulkan-pace.patch` (512 lines added, 19 removed; `patch/README.md`) and `lab/gate1.py`,
21:40–22:12. The patch bounds each submission of a heavy node in time, waits for it and leaves a
gap; a dispatch that is too long is cut along its workgroup grid, and the matrix product and flash
attention also split their inner dimension. Small nodes go two per submission, not waited for.
Budget and gap are read from a shared control file on every dispatch.

Each model was loaded by the stock server and by the patched build. Cells are tokens/s (share of
stock in the same block), then es2gears FPS, then Chrome's own frame rate with its share of late
frames. A pattern is budget + gap; the budget is the wall time of one submission, round trip
included. One run per cell. The small model's stock blocks began 45 s after a test job ended, with
the load average at 4.4 and falling; the mid model's began at 0.6.

gemma-4-E4B q4_0 (5.2 GB), prefill 6,792 tokens, decode 512:

| Server, pattern | Clean prefill | Clean decode | Scroll prefill | Scroll decode |
|---|---|---|---|---|
| stock | 259.1 · n/r | 25.5 · 14–19 | 256.4 · n/r · 1.6 fps (90%) | 25.5 · 18–19 · 22.6 fps (97%) |
| patched, pacing off | 257.9 · n/r | 25.4 · 18–19 | | |
| first request after load, 2 ms + 0.3 ms | 187.2 (72%) · 88–116 | 21.1 (83%) · 117–120 | | |
| 2 ms + 0.3 ms | 172.7 (67%) · 109–118 | 21.1 (82%) · 118–120 | 171.0 (67%) · 118–120 · 119.4 fps (0.8%) | 21.4 (84%) · 119–120 · 119.6 fps (0.4%) |
| 2 ms + 0.5 ms | 155.8 (60%) · 114–117 | 21.1 (83%) · 118–120 | 159.1 (62%) · 120 · 119.9 fps (0.1%) | 21.4 (84%) · 117–120 · 119.0 fps (0.7%) |
| 2 ms + 1 ms | 129.0 (50%) · 114–117 | 21.1 (82%) · 118–120 | 123.7 (48%) · 120 · 119.9 fps (0.2%) | 21.4 (84%) · 120 · 119.8 fps (0.1%) |

Inkling-2-Mini Q4_K_XL (17.6 GB), prefill 3,393 tokens, decode 192:

| Server, pattern | Clean prefill | Clean decode | Scroll prefill | Scroll decode |
|---|---|---|---|---|
| stock | 72.1 · n/r | 7.8 · 40–86 | 72.0 · 16 · 3.0 fps (80%) | 7.8 · 41–67 · 39.8 fps (65%) |
| patched, pacing off | 70.6 · 12–39 | 7.7 · 84–114 | | |
| first request after load, 2 ms + 0.3 ms | 42.8 (59%) · 94–106 | 6.2 (80%) · 112–113 | | |
| 2 ms + 0.3 ms | 41.5 (58%) · 98–110 | 6.2 (80%) · 112–116 | 40.6 (56%) · 97–105 · 101.8 fps (16%) | 6.1 (79%) · 105–114 · 112.9 fps (6.9%) |
| 2 ms + 0.5 ms | 38.5 (53%) · 105–115 | 6.1 (78%) · 118 | 37.7 (52%) · 108–116 · 112.5 fps (6.9%) | 6.1 (79%) · 104–114 · 112.2 fps (8.4%) |
| 2 ms + 1 ms | 32.9 (46%) · 109–116 | 6.1 (79%) · 108–118 | 32.5 (45%) · 109–115 · 113.1 fps (7.9%) | 6.1 (79%) · 105–114 · 112.6 fps (7.8%) |

**Gate: fail, 2 of 8 cells** (prefill ≥60% of stock at ≥105 FPS, decode ≥85% at ≥110 FPS, worst
es2gears window). Small-model prefill passes in both blocks. Small-model decode misses the speed
bar by 1–3 points with FPS to spare. Mid-model prefill reaches 52–53% at the FPS bar (the clean
2 ms + 0.5 ms run dipped to 104.8) and 45–46% with margin. Mid-model decode reaches 78–80%.

What the runs show:

- **The mechanism works.** The compute probe's p99 wait went from 109–142 ms (stock prefill) to
  2.6–3.7 ms once the costs were learned. With pacing off the patched build matches stock (257.9
  vs 259.1 and 70.6 vs 72.1 t/s). `test-backend-ops` under forced cutting, budget 1 µs: 10,703
  MUL_MAT, MUL_MAT_ID and FLASH_ATTN_EXT cases pass and one fails, the same one that fails in the
  unpatched build.
- **A dispatch cannot be cut finer than one workgroup runs.** The GPU runs the workgroups of a
  dispatch in parallel. A q4_0 matmul with m = 4,096, n = 512, k = 14,336 took 30.3 ms whole
  (512 workgroups), and any part of 64 workgroups or fewer took 7 ms. Splitting k in 8 brought a
  64-workgroup part to 1.2 ms and cost nothing in total (29.4 ms in two parts). Small parts waste
  the GPU: with k split in 8, 16 parts of 256 workgroups took 41.5 ms in all and 64 parts of 64
  took 84 ms. These numbers came from a debug build of the patch and have no lab script.
- **Gaps cost what they are.** In prefill the share of stock speed was the share of time spent in
  paced submissions times 0.76–0.83 on the small model and 0.67–0.70 on the mid one. The factor
  is what cutting and the round trip cost.
- **Small dispatches need no gaps, only a fine queue.** The stock knob already shows it for
  decode on the small model, clean desktop: one node per submission 20.9 t/s at 116–119 FPS, two
  21.6 at 118, three 22.1 at 87–90, four 22.6 at 76–83, six 23.2 at 69–71. The patch takes two.
- **Every node paced** (small model, clean desktop, the build before the unwaited path) is worse
  for decode: 2 ms + 0.5 ms gave 60% prefill at 111–118 FPS and 68% decode at 118; 2 ms + 0.15 ms
  gave 70% and 79% at 95–104 FPS; 1 ms + 0.15 ms gave 52% and 65% at 103–117.
- **Why the mid model does worse.** MUL_MAT_ID, 46% of its prefill time, has no k split, so its
  parts stay as long as a workgroup. Its batched small matmuls (m ≤ 5, batch 512) take 3.6–5.5 ms
  each but count for almost no flops, so the patch treats them as small and runs them unpaced:
  the compute probe still saw waits of 8–10 ms. Classifying nodes by measured time would fix the
  second; it would not raise speed.
- **The first request after a load learns the costs.** Its prefill held 88–116 FPS on the small
  model with one submission of 81 ms, against 109–118 and 10 ms afterwards.

Not covered: a GPU-heavy foreground (§4.7's WebGL page), video, long context, several slots.

## 5. Prior art

Marked ✔ where I read the source today; the rest is from a research agent and is not re-verified.

| Work | Relevance |
|---|---|
| ✔ [omarchy-mlx](https://github.com/joshuaswarren/omarchy-mlx/blob/main/docs/install-omarchy.md): MLX on Honeykrisp | Already does per-submission GPU-time caps (2–6 ms), LOW queue priority, heap sizing. States: "frame pacing was not measured on a real logged-in compositor". §4.5 shows caps without gaps are not enough and LOW has no effect. |
| [llama.cpp #10982](https://github.com/ggml-org/llama.cpp/issues/10982) | Thread on Vulkan vs Metal on Apple GPUs. Reported: Asahi prefill dropped a compositor to 2–3 FPS; submit threshold 100→10 gave ~30 FPS. Consistent with §4.4. |
| [omacom/mesa PR #6](https://github.com/omacom/mesa/pull/6) (unmerged) | Reported: cooperative-matrix support for AGX (~1.6–1.9x prefill on M1), heap fixes, and a kernel debug flag enabling compute preemption on M2 Max. |
| ✔ Asahi kernel `drivers/gpu/drm/asahi` | `queue/compute.rs` allocates compute preemption buffers (`CPMT`). `debug.rs` has generic `Debug0`/`Debug1` bits 48/49. The loaded `asahi.ko` takes a `debug_flags` parameter, not exposed in sysfs, so it needs a boot parameter and root. |
| Asahi GPU driver status | Reported: uAPI header upstream, driver not; AGX notes list compute preemption as unresolved. |
| Honeykrisp limits (✔ `vulkaninfo`) | No `VK_KHR_cooperative_matrix`, no `VK_EXT_memory_budget`, no `VK_EXT_external_memory_host`; storage buffer range 2 GiB; fp16/int8 present. GPU heap defaults to half of RAM (31 GiB here). |
| RamaLama `quay.io/ramalama/asahi` | Reported: Vulkan llama.cpp in a container for Fedora Asahi. Same engine, same scheduling. |
| ANE, AMX, SME | Reported: ANE Linux work is single-developer and M1-only; no evidence of AMX or SME use from Linux. Not a basis for a hot path. |

No project was found that targets "background inference that leaves the compositor alone" on Asahi.

## 6. Options

| Option | Effort | Fixes stutter? | Raises throughput? | Main risk |
|---|---|---|---|---|
| A. Ground-up engine | Months. llama.cpp's Vulkan backend alone is ~22k lines of C++ plus ~200 shader files. | Only by reimplementing what option C patches | No: same driver, same limits | Never reaches parity |
| B. Strata fork | Months | No | No | No Vulkan to start from |
| C. Thin a3i: llama.cpp patch + governor | Patch done (§4.8); governor 1 weekend | Yes: 105–120 FPS | No. While you are active: 5 GB model 60–67% prefill, 82–84% decode; 17.6 GB model 45–58% prefill, 78–80% decode | On 13–20 GB models it barely beats the CPU, which costs nothing in smoothness |
| D. Kernel compute preemption | 1 weekend to learn if it works | Yes, at the root, for every GPU compute app | No | Reverse-engineered firmware behaviour; may not work on G13 |
| E. Config only | Hours | Yes for decode: CPU on the 17.6 GB model, two nodes per submission on the 5 GB one (§9). Prefill stutters or runs on the CPU. | No | Leaves the GPU idle during prefill while you work |

C and D are complementary. After gate 1, E is what to run on 13–20 GB models until D is known.

## 7. Shape of a thin a3i

```mermaid
flowchart LR
  clients[Editors, agents, Alpaca] -->|OpenAI and Ollama API| gov[a3i daemon, Rust]
  gov -->|HTTP| srv[llama-server, patched ggml-vulkan]
  gov -->|mode: full or polite| srv
  idle[ext-idle-notify-v1] --> gov
  pace[frame pacing probe] --> gov
  srv --> gpu[Honeykrisp / AGX]
  gov -->|cgroup weight, cpuset| cpu[CPU decode path]
```

1. **Patch to `ggml-vulkan` (C++).** Built for gate 1: `patch/`. It bounds a heavy node's
   submissions by measured time, cuts long dispatches along the workgroup grid, splits k, leaves a
   gap, and reads budget and gap from a shared control block at run time. Open ends: MUL_MAT_ID
   has no k split, and nodes are sorted into heavy and small by flops instead of measured time.
2. **Governor (Rust), closed-loop.** Full speed when `ext-idle-notify-v1` reports no input. On
   input, start near 50% duty and adjust on measured frame pacing (§4.7: the spare duty runs from
   78% to almost nothing depending on the foreground, and the engine cannot sense it from its own
   job times). Pacing source to choose: a small always-visible surface with `wp_presentation`
   feedback (`lab/wlvsync.c` already does this) or a KWin-side hook.
3. **Routing.** For models where the CPU decodes faster (the 17.6 GB model here), prefill on GPU
   and decode on CPU is worth testing; it needs the weights in both places.
4. **API front.** `llama-server` already speaks OpenAI; add the Ollama endpoints Alpaca needs.

Item 1 was the technical risk and gate 1 settled it (§4.8): it can be done, at 512 lines, and it
costs 33–55% of prefill speed and 16–22% of decode speed at 105 FPS or better.

## 8. Spike plan

| Gate | Work | Pass | Fail means |
|---|---|---|---|
| 0. Regimes | **Done 2026-12-06, pass** (§4.7). `lab/gate0.py`: Chrome video, scrolling and WebGL against clean blocks. | 2 ms + 0.5–2 ms gap holds ≥105 FPS at ≥50% duty in *both* | |
| 1. Submit patch | **Done 2026-12-06, fail, 2 of 8 cells** (§4.8). `patch/`, `lab/gate1.py`. | Clean desktop and Chrome scrolling, both models: prefill ≥60% of stock t/s at ≥105 FPS; decode ≥85% at ≥110 FPS | Thin a3i does not pay on 13–20 GB models. |
| 2. Governor (weekend) | Rust daemon: idle detection, closed-loop duty on frame pacing, OpenAI + Ollama front, CPU-decode routing. **On hold**: worth it only if gate 3 fails and you want polite GPU prefill at 1.2–1.4x CPU speed, or for models of 8 GB and less. | Holds ≥105 FPS beside `gate0.py`'s WebGL page by backing off unaided; you work through an agent loop on the 17 GB model without noticing it | |
| 3. Kernel (weekend, **next**) | Find what enabling compute preemption takes (the omacom thread reports a debug-flag route on M2 Max), boot with it, rerun `run.py synthetic` and `gate1.py` with pacing off. Retest LOW priority. | Compute probe p99 and es2gears FPS become independent of job length | Record and move on. |

Gate 1 was the kill condition and it failed on the model size that matters. Time-bounded
submission can be built into `ggml-vulkan`, but not at the stated cost: on the 17.6 GB model polite
GPU prefill runs at 33–38 t/s against 27 on the CPU, and decode belongs on the CPU either way. What
is left for that size is CPU decode, a systemd unit and a `llama-server` command line (§9). Gate 3
would reopen it: with preemption, stock speed and a smooth desktop are not a trade.

Whatever happens, `lab/` is worth publishing: the per-submission, priority and gap results are not
in the public threads above.

## 9. What works tonight

Measured:

- **Decode on the GPU, 5 GB model:** export `GGML_VK_MAX_NODES_PER_SUBMIT=2` before starting the
  stock Vulkan `llama-server`. Clean desktop: 21.6 t/s (85% of default) at 118 FPS, against 25.5 at
  14–19 (§4.8). Three nodes already drop to 87–90 FPS. With a GPU-heavy client in front, one node
  gave 40 FPS and 53% in §4.6. Prefill still stutters. Whether Unsloth Studio passes the variable
  through was not checked.
- **Prefill too, 5 GB model:** the patched build in `lab/llama-paced` with
  `GGML_VK_PACE_BUDGET_US=2000 GGML_VK_PACE_GAP_US=300`: 171–173 t/s at 109–120 FPS, decode 21 t/s
  at 117–120 (§4.8). It is a spike build of the b13019 source, not a maintained one.
- **The 17.6 GB model:** CPU-only `llama-server --device none -ngl 0 -t 8` decoded 12.0 t/s at
  116 FPS against 7.8 t/s at 14–31 FPS on Vulkan. Prefill is the price: 27 vs 71 t/s. The patched
  build's polite prefill is 33–38 t/s; a setup that prefills there and decodes on the CPU needs the
  weights in both places and was not built.
- **Ollama** gains nothing until it ships a Vulkan backend for arm64, and would then stutter like §4.3.

Not reproduced, so untested: the multi-second freezes. `[INFERENCE]` Studio's logged launch
(`-c 124672`, 4 slots, 40 GB resident) is a memory-pressure candidate on a 62 GiB machine.

## 10. Unknowns

- Which frame-pacing signal the governor should use, and how fast it must react.
- What was using the GPU at 17:41 (inferred, not observed: your Chrome).
- Whether G13 firmware preempts compute when asked. This is now the question that decides most.
- The patch beside a GPU-heavy foreground, and on the mid model once nodes are classified by
  measured time and MUL_MAT_ID splits k.
- Frame-time distribution rather than 5 s FPS averages; KWin's own render timing was not instrumented.
- Behaviour at long context (≥32k) and with several slots; all runs used 8,192 and one slot.
- Thermals and battery under sustained load: not measured.
- Qwen4-35B-A3B and other IQ-quant files: not run; IQ quants are reported slow on stock Mesa.
