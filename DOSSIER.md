# a3i feasibility dossier

**Fresh session:** [current handback](#135-qwen4-sysop-handoff) or
[hardware calibration](skills/a3i-tune/SKILL.md). The earlier B7 run
approvals are spent. The record below is evidence, not permission.
[Qwen4 at work on Asahi](#15-qwen4-at-work-on-asahi) (§15, §4.122–4.155):
Qwen4 led and Flint 1.1 challenged it on three live tasks the owner could
watch and judge. Its run approval is spent too; §15 is a record, not permission to run.
[Desktop handback](#156-desktop-investigation-handback-2026-12-21) (§15.6) and
[MiLE: the next sprint](#16-model-in-the-loop-engineering) (§16). Start offline.

2026-12-06, updated 12-07, 12-08 (§4.9–§4.13), 12-10 (§4.14), 12-11 (§4.15, §4.16), 12-13 (§4.19–§4.25), 12-14 (§4.26–§4.30), 12-16–17 (A6, §4.31–§4.33) and 12-17 (A2, §4.34–§4.36; A3, §4.37–§4.42; A4, §4.43–§4.44; A5, §4.45–§4.47; §4.48, those runs read against 12-14's; §4.49–§4.51, B2; §4.52, B1's slot cache) and 12-18 (§4.53, the slot cache at 65,536; §4.54–§4.57, agent sessions and Qwen3.8 on both boots; §13, B6–B9). MacBook Pro 14" M1 Max (8P+2E, 62 GiB), kernel 7.3.4-asahi 16K,
Mesa 26.2.8 Honeykrisp (Vulkan 1.4) to 12-16 18:19 and 26.3.2 from then on, which is every run from §4.31, KDE Plasma 6.8.4 Wayland, 120 Hz panel. §4.14, §4.19, §4.160 and §4.167–§4.172 are a MacBook Air; §4.15 is the M1 Max under Asahi and macOS, §4.20–§4.23 under macOS alone.

## 1. Verdict

**With compute preemption switched on in the kernel, thin a3i is a project again.** The Asahi GPU
driver switches compute preemption off on purpose, and one boot argument on the running kernel
switches it back on (§4.9). With it the stock server's decode stops stuttering: 116–121 FPS on the
17.6 GB model (40–86 before) and 83–116 on the 5 GB one (14–19 before). Prefill still needs help,
and two things give it. A LOW priority queue alone keeps 90–97% of stock prefill speed at
84–105 FPS. The submit patch with no gap, on a LOW queue, holds 114–123 FPS at 59–74% of stock,
with Chrome scrolling at 118–121 fps. On the 17.6 GB model that is 47–50 t/s of smooth prefill, or
65 t/s with a sixth of Chrome's frames late, against 27 on the CPU. That model still decodes faster
on the CPU (12.0 t/s against 6.7–7.3).

Without the boot argument the picture is gate 1 (§4.8), which passed 2 of 8 cells. Paced
submission took the desktop from unusable during inference (Chrome scrolling at 2–3 fps in
prefill, 23–40 in decode) to 104–120 FPS with a 0.5 ms gap. On the 5 GB model that costs a third
of prefill speed and a sixth of decode speed. On the 17.6 GB model it costs half of prefill, and
what is left (33–38 t/s) is 1.2–1.4x what the CPU does (27 t/s on a shorter prompt, §4.3).

The boot argument is a debug flag on a path the driver marks as not fixed yet. §4.9 and §10 say
what is known about that.

Since 12-12 the installed setup no longer pays for the frame rate in prompt speed. With the
large models' weights in RAM (§4.16), a matmul tile shaped for this driver, a budget of 8 ms and
fewer threads beside the GPU (§4.18), it reads the parity prompt at 123%, 152% and 162% of the
stock server's speed (5 GB, 17.6 GB and 36 GB model) at 119–120 FPS, where stock holds 110, 72
and 64. Generation is at 94–104% of stock. Metal on the same machine is still 1.4–2.6× as fast
on the prompt (§4.15).

From 12-16 the same setup read the same prompt at 73–80% of those numbers, at 104–114 FPS, in
every run made (§4.48). It was not Mesa (§4.49). It was the terminal the runs were started from,
drawing its working animations at 60 frames a second beside the server (§4.50). With them still,
the bench at the unit's context of 65,536 reads 322.1, 109.1 and 206.1 t/s, 96–98% of 12-14's, at
118, 114 and 111 FPS, and generates at 97–100% (§4.51). What is not back is the frame rate at
depth: gemma at 32,000 tokens reads at 97% of 12-14's speed and 93 FPS where it held 119.

| Idea | Call | Deciding evidence |
|---|---|---|
| Ground-up engine for Asahi | **No** | The choke is a GPU *scheduling* problem (§4.3, §4.5), not an engine-architecture problem. Throughput is capped by the driver: on a 17.6 GB model the CPU decodes faster than the GPU (12.0 vs 7.8 t/s, §4.3). A new engine inherits both limits and costs months against a budget of a few weekends. |
| Fork Strata | **No** | No Vulkan backend exists upstream; Linux aarch64 is CUDA-only. Your install has no engine component at all (§3). A fork means writing the Vulkan backend from zero inside someone else's codebase. |
| llama.cpp + submit patch + Rust governor ("thin a3i") | **Yes, on the preemption kernel** | §4.9. LOW queue, 3–4 ms budget, no gap: prefill 47–50 t/s (70–74% of stock) at 114–121 FPS on the 17.6 GB model, 168–191 t/s (63–72%) at 115–123 FPS on the 5 GB one. With another WebGPU client open the same setting held the frame rate at 27–32 and 108–128 t/s; with it closed again, at 48 and 176–181 (§4.12). Pacing goes off for decode: the backend makes that switch inside a request, and the governor or one variable sets it (§4.11). A first governor made the switch from outside (§4.10). With nobody at the desktop the governor loosens the budget to 16 ms: 84–85% of the unpaced prefill, and paced again within 0.12 s of an input (§4.13). Without preemption gate 1 failed (§4.8): 17.6 GB prefill 45–53% at 105–116 FPS. |
| Kernel/Mesa route (compute preemption) | **Done: one boot argument** | `workqueue.rs` pins every compute queue to the top priority fields unless debug bit 48 is set. With `asahi.debug_flags=281474976710656`, back-to-back 4 ms jobs hold 116–117 FPS where es2gears gave no reading, stock decode is smooth, and LOW priority starts to matter (§4.9). No kernel rebuild and no Mesa change was needed. |

What is new here relative to public work: frame pacing measured on a logged-in compositor.
omarchy-mlx, the closest prior art, caps submissions at 2–6 ms and states it never measured that.
This lab did. Short submissions alone were not enough in any run (§4.5), and the duty a desktop
can spare depends on what is in front (§4.7). Gate 1 adds what bounded, gapped submission costs in
tokens per second, that a dispatch cannot be cut finer than one workgroup runs, and that cutting
with `vkCmdDispatchBase` works on Honeykrisp (§4.8). §4.9 adds what compute preemption changes in
all of that, with frame rates for inference on a LOW queue, which the public reports for this GPU
(§5) do not give.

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
| Language | Rust (installed 12-07 with rustup under `~/.cargo`, not on `PATH`) |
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

### 4.9 Gate 3: compute preemption in the kernel

2026-12-07, same machine and kernel, booted with `asahi.debug_flags=281474976710656`.

`WorkQueue::new` in `drivers/gpu/drm/asahi/workqueue.rs` overwrites two of the six firmware
priority fields of every compute queue with the values of the top priority row ("Hack to disable
compute preemption until we fix it"), unless debug bit 48 (`Debug0`) is set. The flag is read at
probe and has no sysfs node, so it takes a boot argument. That source is the tree the running
kernel was built from (`~/asahi-max-kbuild/linux`, AsahiLinux `fairydust` @ `59b64a2cbf15` plus a
private series that does not touch the GPU driver), so nothing was rebuilt. The driver prints no
line for it; the proof is in the numbers.

**Synthetic load.** `run.py synthetic`, back-to-back jobs, against the 12-06 17:41 run (§4.5):

| Job | es2gears FPS, off | on | Compute probe p99 (ms), off | on |
|---|---|---|---|---|
| none | 120 | 111–117 | 0.7 | 0.7 |
| 0.5 ms | 79–80 | 120 | 1.0 | 0.4 |
| 1 ms | 30 | 123–124 | 1.4 | 0.8 |
| 2 ms | 17–34 | 112 | 2.2 | 1.4 |
| 4 ms | n/r | 116–117 | 4.3 | 3.3 |
| 8 ms | n/r | 87–91 | 8.3 | 5.1 |
| 16 ms | n/r | 48–51 | 16.3 | 11.4 |
| 16 × 2 ms in one submit | 20 | 34 | 26.6 | 0.7 |
| 1 ms, LOW | 30–31 | 120 | 1.3 | 1.2 |
| 2 ms, LOW | 17–18 | 113–114 | 2.2 | 0.5 |
| 1 ms, four in flight | 12–33 | 119–120 | 1.2 | 0.8 |

- **Jobs of up to 4 ms no longer need a gap.** They hold the frame rate at 89–97% duty. The
  patterns with idle gaps all read 112–114 FPS, against 64–105 before.
- **Longer jobs still cost frames**, far fewer than before: 87–91 FPS beside 8 ms jobs, 48–51
  beside 16 ms.
- **The switch point is no longer the submit.** Sixteen 2 ms dispatches in one submit stalled the
  compute probe 0.7 ms, against 26.6. A single long dispatch still holds it up (5.1 ms beside 8 ms
  jobs, 11.4 beside 16 ms). es2gears is hurt more than the probe in both cases.
- **LOW shows nothing here**: at 1–2 ms both priorities are already at the full frame rate. It
  was not run with longer jobs. It does show in inference, below.

**Stock server.** `gate1.py` as on 12-06, 15:30–16:02. "Off" is §4.8:

| Model, phase | t/s, off | on | es2gears FPS, off | on | Chrome scroll fps, off | on |
|---|---|---|---|---|---|---|
| 5 GB, decode | 25.5 | 23.2–23.6 | 14–19 | 115–116 | 22.6 | 116.1 |
| 17.6 GB, decode | 7.8 | 7.2–7.3 | 40–86 | 116–118 | 39.8 | 117.0 |
| 5 GB, prefill | 256–259 | 266–268 | n/r | 17–24 | 1.6 | 6.8 |
| 17.6 GB, prefill | 72 | 71.5–71.8 | n/r, 16 | 21–59 | 3.0 | 14.3 |

Decode is smooth with no patch, at 6–9% less speed. Prefill is not. The patterns with gaps read
as in §4.8 (17.6 GB prefill 37–40 t/s at 112–120 FPS for 2 ms + 0.3–0.5 ms), and gate 1's own
verdict is unchanged at 2 of 8.

**No gap, and a LOW queue.** `gate1.py gap0`, 16:09–17:38. The patched build now takes
`GGML_VK_QUEUE_PRIORITY_LOW` (`patch/ggml-vulkan-low-priority.patch`). Budgets of 2, 3 and 4 ms
with no gap, on the default (MEDIUM) queue and on a LOW one. Cells are tokens/s (share of stock in
the same run) and es2gears FPS; the scroll block adds Chrome's frame rate and its share of late
frames. The 5 GB model was run twice, the first time one cell short; two values = two runs.

Inkling-2-Mini Q4_K_XL (17.6 GB), prefill:

| Server, pattern | Clean t/s | Clean FPS | Scroll t/s | Scroll FPS | Chrome fps (late) |
|---|---|---|---|---|---|
| stock | 67.2 | 78–98 | 67.0 | 81–93 | 91.4 (20.4%) |
| LOW, pacing off | 65.4 (97%) | 100–105 | 65.0 (97%) | 101–105 | 103.2 (15.9%) |
| MEDIUM, 2 ms | 41.4 (62%) | 114–116 | 42.2 (63%) | 116–119 | 117.2 (6.2%) |
| MEDIUM, 3 ms | 49.9 (74%) | 111–115 | 50.8 (76%) | 113–116 | 113.9 (7.9%) |
| MEDIUM, 4 ms | 52.6 (78%) | 108–111 | 53.5 (80%) | 110–113 | 111.2 (10.8%) |
| LOW, 2 ms | 39.9 (59%) | 118–121 | 41.0 (61%) | 120–123 | 120.3 (3.3%) |
| LOW, 3 ms | 47.3 (70%) | 114–119 | 48.9 (73%) | 118–121 | 119.1 (4.1%) |
| LOW, 4 ms | 48.1 (72%) | 114–117 | 49.8 (74%) | 117–119 | 117.9 (6.1%) |

gemma-4-E4B q4_0 (5.2 GB), prefill:

| Server, pattern | Clean t/s | Clean FPS | Scroll t/s | Scroll FPS | Chrome fps (late) |
|---|---|---|---|---|---|
| stock | 266.2 / 266.0 | 14 / 16 | 265.4 / 260.6 | 21 / 21 | 5.0 (73.3%) / 5.4 (74.8%) |
| LOW, pacing off | 248.0 / 245.6 (93% / 92%) | 91–99 / 92–100 | 239.6 / 244.3 (90% / 94%) | 84–92 / 91–100 | 91.2 (24.7%) / 98.1 (22.1%) |
| MEDIUM, 2 ms | 181.0 / 180.0 (68%) | 110–115 / 109–114 | 175.4 / 173.8 (66% / 67%) | 114–117 / 112–116 | 114.9 (7.9%) / 114.4 (8.7%) |
| MEDIUM, 3 ms | 193.9 / 192.8 (73% / 72%) | 108–112 / 107–111 | 194.2 / 192.6 (73% / 74%) | 109–112 / 109–112 | 110.5 (10.7%) / 110.7 (11.4%) |
| MEDIUM, 4 ms | 199.5 / 198.9 (75%) | 108–109 / 107–110 | 200.2 / 199.2 (75% / 76%) | 110–111 / 108–110 | 110.1 (11.2%) / 109.3 (10.9%) |
| LOW, 2 ms | 157.2 / 158.2 (59%) | 117–122 / 118–123 | 176.4 / 154.6 (66% / 59%) | 119–123 / 122–123 | 118.7 (1.5%) / 121.1 (2.8%) |
| LOW, 3 ms | 168.0 / 167.6 (63%) | 116–119 / 115–119 | 191.3 / 172.8 (72% / 66%) | 120–122 / 119–123 | 118.1 (2.9%) / 120.2 (4.5%) |
| LOW, 4 ms | 188.7 / 176.1 (71% / 66%) | 116–119 / 116–120 | – / 180.4 (69%) | – / 119–121 | – / 119.3 (3.9%) |

Decode, both blocks together:

| Server, pattern | 17.6 GB | 5 GB |
|---|---|---|
| stock | 6.7–6.8 t/s at 118–121 FPS; Chrome 115.8 fps (2.3% late) | 20.6–21.9 t/s at 83–108 FPS; Chrome 85.2 and 107.9 fps (28.5% and 12.9% late) |
| LOW, pacing off | 5.4–5.7 (80–83%) at 120–122 FPS; Chrome 115.7 (1.5%) | 17.7–21.2 (86–97%) at 119–121 FPS; Chrome 119.7 and 115.4 (0.2% and 1.6%) |
| MEDIUM, any pattern | 5.3–5.4 (80%) at 118–122 FPS | 17.3–18.0 (82–85%) at 114–118 FPS |
| LOW, any pattern | 4.4–4.6 (65–68%) at 120–124 FPS | 14.8–15.6 (72–74%) at 119–122 FPS; 17.2–17.8 (81–83%) in three cells of the first run |

With pacing off the patched build on the MEDIUM queue matches stock (99–102%).

What the runs show:

- **The gap can go.** At a 3–4 ms budget the 17.6 GB model prefills at 50–54 t/s on the MEDIUM
  queue (108–116 FPS) and 47–50 on LOW (114–121), against 37–40 with a gap on the same boot and
  33–38 without preemption.
- **LOW alone is most of the way.** With no pacing it keeps 90–97% of stock prefill speed at
  84–105 FPS. Chrome still has 16–25% of its frames late.
- **LOW with pacing is the smooth setting.** At the same budget Chrome's late frames fall from
  6–11% on MEDIUM to 1.5–6% on LOW, for up to 10 points of prefill speed.
- **Pacing belongs to prefill only.** Any pattern costs decode 15–35%, through the path that
  submits small nodes two at a time (§4.8), and decode no longer needs it.
- **Gate 1's bars.** Prefill on the 17.6 GB model, the cell that failed, now passes in both
  blocks on either queue. No single queue passes all eight cells. LOW misses decode speed on the
  17.6 GB model (80–83%, bar 85%). MEDIUM misses decode FPS on the 5 GB one (83–110, bar 110).
  Each passes six; the verdict was not rerun as a whole.
- **Stock prefill on the 17.6 GB model moved between runs of one boot**: 21–59 FPS with Chrome
  at 14.3 fps at 15:42, 78–98 FPS with Chrome at 91.4 fps at 16:10, at 71.5 and 67.2 t/s. Not
  explained. The 5 GB model's stock prefill read 14–24 FPS in all three runs.
- **One GPU timeout** was logged at 15:45:00, in the last seconds of the stock 17.6 GB run of
  `gate1.py`. The driver recovered, there was no crash line, and it stayed the only one of the
  boot through the two hours of runs that followed. Cause not isolated.

Not covered: a GPU-heavy foreground, LOW beside long synthetic jobs, a client killed in the
middle of a dispatch, a soak of more than an afternoon.

### 4.10 Gate 2, first part: pacing by phase

2026-12-07, 18:23–18:51, same boot as §4.9. `governor/` is a Rust daemon between the clients and
`llama-server`. It forwards HTTP and writes the pacing control block: a 3 ms budget with no gap
while a slot is in its prompt, pacing off once the slot has decoded a token. The phase is read
from the server's `/slots`. Pacing is also switched on before a request is forwarded and whenever
one ends, so the prompt of a queued request does not start unpaced.

`gate2.py`: one patched server on a LOW queue. Each request carries the prompt of §4.8 and a
generation, as a client sends them (6,792 + 512 tokens on the 5 GB model, 3,393 + 192 on the
17.6 GB one), and its phases are split at the server's own prompt time. Two rows go straight to
the server, two through the governor. Cells are clean desktop / Chrome scrolling; FPS is
es2gears. One run per cell.

Inkling-2-Mini Q4_K_XL (17.6 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 67.1 / 66.0 | 101–106 / 102–108 | 4.9 / 4.7 | 120–123 / 120–122 |
| straight, paced in both phases | 45.7 / 47.5 | 115–119 / 115–118 | 3.9 / 4.1 | 122–124 / 119–122 |
| governor | 45.5 / 47.4 | 114–119 / 115–119 | 4.8 / 5.0 | 121–122 / 121–123 |
| governor, streamed | 45.0 / 47.0 | 115–118 / 118–120 | 4.6 / 5.1 | 118–124 / 121–122 |

gemma-4-E4B q4_0 (5.2 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 249.6 / 246.4 | 92–101 / 91–97 | 13.9 / 14.3 | 120–122 / 120–121 |
| straight, paced in both phases | 174.0 / 175.2 | 115–119 / 118–121 | 11.6 / 12.2 | 121–125 / 119–120 |
| governor | 168.9 / 173.5 | 114–119 / 118–121 | 13.9 / 14.4 | 119–122 / 120–121 |
| governor, streamed | 169.9 / 173.9 | 116–118 / 116–120 | 13.5 / 14.6 | 120–122 / 120–122 |

**Pass, 16 of 16 cells** (through the governor, both models, both blocks, streamed or not: the
prompt holds ≥105 FPS at ≥90% of the paced row's speed, and generation holds ≥110 FPS at ≥90% of
the unpaced row's speed).

- **Each phase gets its own setting.** Through the governor the prompt runs at 97–100% of the
  paced row's speed, at its frame rate, and generation at 93–109% of the unpaced row's speed.
  Paced in both phases, generation runs at 80–88%.
- **The switch is prompt.** Pacing went off 14–36 ms after the prompt ended, in all eight
  governor cells.
- **Chrome while scrolling**, through the governor: 115–119 fps in the prompt with 5–6% of
  frames late, against 97–104 fps and 16–23% late with pacing off; 114–115 fps in generation.
- **Generation is slower here than in §4.9** (4.6–5.1 and 13.5–14.6 t/s) because it follows a
  long prompt. The unpaced row of the same run is the comparison.
- **Other cases**, checked once each on the 5 GB model, not in `results/`. A request queued
  behind another on one slot: pacing came back on within 2 ms of the first ending and stayed on
  through the second's prompt. A prompt already in the cache: pacing off after 0.1 s. A client
  that closes a stream halfway: the slot is released and pacing re-armed. A server without
  `/slots`: pacing stays on for the whole request. A server that is down: 502. On SIGTERM the
  governor puts the control block back as it found it.
- No GPU timeout was logged during these runs.

Not built: the closed loop on frame pacing, Ollama endpoints, CPU-decode routing. Idle detection
came later (§4.12).
Not tested: more than one slot (pacing is one setting for the whole server, so a prompt in one
slot paces generation in the others), a GPU-heavy foreground, a real editor or agent in front.
The same split can be made inside the backend, by leaving a graph without heavy nodes on the
stock path. That needs no `/slots`; it is §4.11, and the governor has been changed to it.

### 4.11 The phase split inside the backend

2026-12-07, 21:00–22:11, same boot as §4.9. The pacing patch has a new flag,
`VK_PACE_HEAVY_GRAPHS` (`GGML_VK_PACE_HEAVY_GRAPHS=1`, or 2 in the flags of the control block).
With it the backend looks for a heavy node when a graph starts. A graph that has one is paced as
before. A graph without one takes the stock path, as with pacing off. A prompt batch has heavy
nodes and a generated token has none, so the server makes the split of §4.10 by itself: no
governor, no `/slots`, and a client that talks to the server directly gets it too.

`gate2.py split`: the requests, cells and bars of §4.10, with two more rows that go straight to
the server with the flag set. One run per cell.

Inkling-2-Mini Q4_K_XL (17.6 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 64.3 / 64.4 | 99–104 / 98–106 | 5.9 / 4.2 | 120–121 / 119–122 |
| straight, paced in both phases | 51.3 / 48.8 | 117–119 / 106–124 | 4.9 / 4.5 | 121–122 / 120–122 |
| governor | 51.1 / 50.5 | 115–119 / 114–120 | 5.6 / 5.7 | 121–122 / 121–122 |
| governor, streamed | 46.4 / 49.8 | 116–119 / 114–117 | 5.2 / 5.7 | 123–124 / 120–121 |
| backend split | 49.2 / 50.5 | 116–120 / 113–119 | 5.2 / 5.6 | 122–123 / 121–123 |
| backend split, streamed | 46.1 / 46.2 | 116–119 / 114–118 | 4.1 / 4.9 | 121–122 / 121–122 |

gemma-4-E4B q4_0 (5.2 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 247.5 / 238.1 | 95–99 / 85–94 | 15.2 / 14.1 | 119–121 / 119–122 |
| straight, paced in both phases | 167.8 / 178.2 | 108–120 / 116–119 | 10.5 / 12.4 | 119–121 / 121–122 |
| governor | 141.3 / 170.8 | 108–118 / 113–117 | 11.1 / 13.0 | 118–120 / 121–124 |
| governor, streamed | 197.7 / 183.2 | 115–120 / 115–117 | 15.8 / 15.9 | 120 / 120 |
| backend split | 175.0 / 174.6 | 117–120 / 115–116 | 14.5 / 14.7 | 120–123 / 119–122 |
| backend split, streamed | 182.0 / 192.1 | 116–121 / 116–119 | 14.1 / 15.1 | 120–123 / 119–121 |

**By the gate's bars: fail, 26 of 32 cells, three failures on each side, all of them on speed.**
The frame-rate bars held in all 16 governor cells and all 16 backend cells. The speed bars
compare one run with one reference run, and in this run a single route varied by more than the
bar allows: the two governor rows of one cell read 141 and 198 t/s, and unpaced generation on the
17.6 GB model read 5.9 and 4.2 t/s. §4.10's run, 2.5 hours earlier, did not vary like that.

So `gate2.py speed` measured speed alone: no instrument running, a quarter of the prompt and half
the generation, five requests per route with the routes taking turns. Median and range:

| Route | 17.6 GB prompt t/s | 17.6 GB generation t/s | 5 GB prompt t/s | 5 GB generation t/s |
|---|---|---|---|---|
| straight, pacing off | 52.8 (50.7–59.7) | 4.4 (4.2–5.0) | 285.6 (278.4–293.8) | 15.5 (15.0–18.1) |
| straight, paced in both phases | 39.0 (36.3–43.2) | 3.5 (3.4–4.3) | 184.3 (181.2–226.9) | 12.0 (11.8–15.2) |
| governor | 38.5 (35.2–40.8) | 4.3 (4.2–5.8) | 183.9 (182.9–226.3) | 16.3 (15.4–17.9) |
| backend split | 38.7 (35.7–44.6) | 4.6 (4.2–4.9) | 185.2 (184.1–229.8) | 15.5 (14.7–16.6) |

The requests are smaller than the gate's, so these speeds do not compare with the tables above.

- **The backend split does what the governor does.** Frame rate over all cells: 113–121 FPS in
  the prompt (governor 108–120) and 119–123 in generation (118–124). Speed, by the medians: the
  prompt at 99–100% of the paced route for both, generation at 100–104% of the unpaced route
  (governor 98–105%). The ranges of the two overlap in all four columns.
- **Generation ran unpaced from its first token.** The backend counts the graphs it leaves
  alone: 512 and 192 per request, one for each generated token, in all eight backend cells.
  Through the governor, pacing went off 14–33 ms after the prompt ended.
- **Chrome while scrolling**: 115–117 fps in the prompt with 5–6% of frames late on both routes
  (91–103 fps and 17–24% with pacing off); 116–117 fps in generation, governor 114–119.
- **The text is the same.** At temperature 0, prompts of 1 to 256 tokens (5 GB model) and 1 to 64
  (17.6 GB) gave the same four tokens with pacing off, paced, and with the flag. Checked once,
  not in `results/`.
- **Short prompts are where the two differ, and it did not show.** A prompt too short to have a
  heavy node is paced by the governor and left alone by the backend. At 3 ms that is 48 tokens on
  the 5 GB model and 32 on the 17.6 GB one; 64 tokens have a heavy node on both. `gate2.py split`
  sends such prompts one after another for 20 s per route (clean / scrolling):

  | Route | 5 GB, 48 tokens: s per prompt | FPS | 17.6 GB, 32 tokens: s per prompt | FPS |
  |---|---|---|---|---|
  | straight, pacing off | 0.53 / 0.56 | 124–125 / 125–127 | 3.65 / 3.18 | 105–109 / 112–114 |
  | straight, paced | 0.53 / 0.55 | 124–126 / 122–125 | 3.74 / 3.56 | 110–113 / 110–113 |
  | governor | 0.53 / 0.60 | 124–126 / 123–126 | 3.70 / 3.62 | 101–113 / 111–115 |
  | backend split | 0.52 / 0.57 | 125 / 122–126 | 3.28 / 3.26 | 112–113 / 112–113 |

  Chrome scrolled at 110–111 fps with 10–11% of frames late on the 17.6 GB model on every route,
  and at 114–122 fps with 2–3% late on the 5 GB one. Pacing has nothing to cut in these prompts:
  it submits their nodes two at a time and waits for none.
- **Short prompts are slow and cost frames on the 17.6 GB model, paced or not.** 32 tokens take
  3.2–3.7 s there, 9–10 t/s against 64 t/s for the long prompt, at 101–115 FPS. Not looked into.
- **The compute probe is no guide between these routes.** Its latency falls into one of two
  modes, and the mode changes from one request to the next (each starts a new probe process):
  p99 1.4–2.1 ms, or 7–13 ms where generation is unpaced. The backend rows had the first and the
  governor rows the second in three blocks, and the other way round in the fourth. §4.10's data
  shows the same between its two governor rows. Not looked into.
- **Two GPU timeouts** were logged at 20:59:14, before these runs and none during them. A
  two-minute trial of `gate2.py split` was ending: the server was idle or finishing a 48-token
  prompt, and the script stops es2gears and Chrome about then. The first came with a fault
  (read of an unmapped address) and "Job canceled on DRM scheduler teardown", which points at a
  client that was exiting, as §5 reports for a client killed in the middle of a dispatch. The
  driver recovered both times. Which client it was is not established.

**After these runs the governor was changed to the backend's split**: it writes the budget with
the flag and no longer reads `/slots`, so the governor rows above are the earlier governor's. The
new one went through the gate in §4.12. Checked once on the 5 GB model, not in `results/`: 512 of
512 generation graphs left unpaced through it, streamed or not; a server started after it gets
the setting with the first request; a server that is down: 502; on SIGTERM the control block is
put back as it was found.

Not tested: more than one slot, a budget written while a graph runs (the choice holds for the
graph), a GPU-heavy foreground.

### 4.12 The new governor through the gate, and idle detection

2026-12-07, same boot as §4.9. `gate2.py` as in §4.10, with the governor that writes the budget
with `VK_PACE_HEAVY_GRAPHS` and leaves the split to the backend. Cells are clean desktop /
Chrome scrolling. One run per cell. It ran twice:

- 22:47–23:24, with a Chrome that is not the lab's open throughout, showing two WebGPU pages.
  es2gears read 120–122 FPS beside it before the run. The governor had no idle detection yet.
  `results/gate2-run1/`.
- 23:42–00:09, with that Chrome closed and the governor as it is now, started with
  `--idle-s 0`. es2gears read 118 FPS before the run. `results/gate2.json`.

The second run, Inkling-2-Mini Q4_K_XL (17.6 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 64.9 / 63.1 | 100–103 / 100–106 | 5.2 / 5.1 | 120–122 / 120–121 |
| straight, paced in both phases | 48.0 / 47.8 | 114–118 / 117–120 | 4.2 / 4.2 | 122–123 / 121–123 |
| governor | 48.3 / 47.9 | 114–117 / 115–119 | 5.2 / 5.1 | 121–122 / 120–121 |
| governor, streamed | 48.1 / 47.9 | 113–118 / 115–119 | 5.1 / 4.8 | 120–123 / 120–122 |

gemma-4-E4B q4_0 (5.2 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 249.5 / 239.4 | 92–100 / 90–100 | 14.3 / 14.3 | 120–121 / 120–121 |
| straight, paced in both phases | 180.5 / 177.7 | 115–116 / 116–118 | 12.4 / 12.4 | 121–123 / 120–121 |
| governor | 180.3 / 175.9 | 115–118 / 118–121 | 14.3 / 14.3 | 120–122 / 119–121 |
| governor, streamed | 179.1 / 175.6 | 115–118 / 118–119 | 14.3 / 14.4 | 120–122 / 119–122 |

**Pass, 16 of 16 cells, in both runs**, by the bars of §4.10.

- **The new governor makes the split.** Second run: the prompt at 99–101% of the paced row's
  speed, generation at 99–100% of the unpaced row's in seven cells and 93% in one (17.6 GB,
  scrolling, streamed). First run: 99–102% and 100–101%. The backend left 512 and 192 graphs
  unpaced per request, one for each generated token, in all sixteen governor cells.
- **Chrome while scrolling**, through the governor, second run: 116–119 fps in the prompt with
  4–6% of frames late (99–104 fps and 15–21% with pacing off); 115–116 fps in generation.
- **Another GPU client cost the paced prompt a third of its speed or more, and the frame rate
  did not show it.** The two runs, the three paced routes together:

  | | 17.6 GB, other Chrome open | Closed | 5 GB, other Chrome open | Closed |
  |---|---|---|---|---|
  | Unpaced prompt, t/s | 61.7–63.7 | 63.1–64.9 | 236.8–245.9 | 239.4–249.5 |
  | Paced prompt, t/s | 27.4–31.8 | 47.8–48.3 | 108.2–128.0 | 175.6–180.5 |
  | Paced prompt, share of unpaced | 44–50% | 74–76% | 46–52% | 72–74% |
  | Paced submissions per prompt | 28,800–32,300 | 18,200–18,300 | 17,400–19,900 | 11,400–12,200 |
  | Unpaced generation, t/s | 3.9–4.1 | 4.8–5.2 | 12.0–12.5 | 14.3–14.4 |
  | Paced generation, t/s | 2.5–3.0 | 4.2 | 7.8–9.0 | 12.4 |
  | Prompt FPS through the governor | 112–118 | 113–119 | 109–118 | 115–121 |

  The unpaced prompt did not change. With the other Chrome open the backend made 1.5 to 1.8
  times the submissions for the same prompt: the pacer cuts by the time it measures, and it
  measured its dispatches as slower. That Chrome's GPU process was using a tenth of a core
  after the first run; what its pages were drawing was not recorded. One run each way, so
  this is a comparison and not a controlled test. §4.10's 68–72% fits the closed column.
- **Two GPU timeouts** were logged at 00:09:19, a second or two after the last request of the
  second run had ended, while the script was stopping es2gears and its Chrome. The server was
  idle. No fault came with them and the driver recovered. §4.11's two came at the same point
  of a run. None was logged in the first run.

**Idle detection**, built between the two runs. The governor asks the compositor
(`ext-idle-notify-v1`) to report when the seat has had no input for `--idle-s` seconds, 10 by
default. It then writes pacing off, and writes the budget back with the first input. It asks for
the notification that idle inhibitors hold back, so a desktop playing a video counts as in use.
`gate2.py` starts it with `--idle-s 0`: nobody touches the desktop during a gate.

Checked once each, not in `results/`, with a virtual mouse on `/dev/uinput` for input:

- **The governor follows the compositor.** With `--idle-s 2`, pacing went off 1.9 s after the
  last input, both times. The budget was back in the control block 0.2–0.5 ms after an input
  event was written to the device. A request forwarded in either state left the block as it
  was. With `--idle-s 0` the block stayed paced through 4 s without input. Without a compositor
  the governor logs that and stays paced. On SIGTERM the block is put back as it was found.
- **A prompt that is running changes over, but only at its next batch**, and a long budget in
  place of pacing off changes over faster. Both were first checked by hand here, probably with
  the other Chrome still open. §4.13 has them measured.

Not tested: several seats, a compositor other than KWin, a compositor that restarts (the
governor does not reconnect and stays paced), input that the compositor does not see, such as a
game pad.

### 4.13 Idle: pacing off against a long budget

2026-12-08, 00:29–01:27, same boot as §4.9, with nothing else on the GPU and nobody at the
machine. `lab/idle.py`. The governor has a new option, `--idle-budget-us`: the budget it writes
while nobody is there, with `VK_PACE_HEAVY_GRAPHS` as always. 0 is pacing off, as in §4.12, and
was the default during these runs. The default is 16000 since.

**Speed** (`idle.py budget`, `results/idle-budget.json`): the gate's prompt, no instrument
running, three rounds with the settings taking turns. The speed is the median; every round lay
within 1% of it. A stretch is a time without a finished paced submission, which is how long the
backend can take to see a new budget. The three longest are given, from the round that had the
longest.

| Setting | 5 GB t/s | Of unpaced | Longest stretches | 17.6 GB t/s | Of unpaced | Longest stretches |
|---|---|---|---|---|---|---|
| pacing off | 261.6 | | | 67.2 | | |
| 3 ms, as for a desktop in use | 182.6 | 70% | 26, 24, 22 ms | 49.6 | 74% | 76, 73, 72 ms |
| 8 ms | 211.9 | 81% | 214, 164, 163 ms | 54.8 | 82% | 139, 132, 130 ms |
| 16 ms | 221.0 | 84% | 975, 87, 75 ms | 56.9 | 85% | 161, 160, 145 ms |
| 32 ms | 248.3 | 95% | 1,412, 497, 491 ms | 59.2 | 88% | 5,910, 209, 193 ms |

- **A 16 ms budget keeps 84–85% of the unpaced speed**, where 3 ms keeps 70–74%.
- **A batch without a heavy node at the budget is one stretch.** That is the first stretch at
  16 ms on the 5 GB model and at 32 ms on both. The last batch of the prompt is short (136 of
  6,792 tokens, 321 of 3,393). It has no heavy node at that budget, so it is left unpaced like
  a generated token, and nothing can interrupt it. At 32 ms on the 5 GB model 8 of the 14
  batches went that way, with 191 paced submissions in the whole prompt.
- The other stretches are single submissions: dispatches the pacer does not cut finer (§4.8).

**The change-over** (`idle.py yield`, `results/idle-yield.json`): `a3i-governor --idle-s 2`,
once with pacing off for the idle desktop and once with `--idle-budget-us 16000`. Clean desktop
and Chrome scrolling, four prompts each, so eight inputs per model and setting. Every prompt
starts with nobody there. Between 6 and 12 s in, right after es2gears has reported a window, a
virtual mouse on `/dev/uinput` moves one pixel and back, and again every second for 10 s. No
other input came during the run. The budget was in the control block 0.2–0.4 ms after the
input, all 32 times.

| | 5 GB, pacing off | 5 GB, 16 ms | 17.6 GB, pacing off | 17.6 GB, 16 ms |
|---|---|---|---|---|
| Input to a backend that paces for a desktop in use, median (range) | 0.97 s (0.18–1.59) | 17 ms (7–58) | 5.09 s (0.13–7.14) | 35 ms (3–116) |
| es2gears FPS, the 5 s before the input | 96–102 | 112–115 | 102–105 | 107–113 |
| FPS, 0 to 5 s after it | 110–118 | 116–120 | 102–118 | 116–121 |
| FPS, 5 to 10 s after it | 115–120 | 116–120 | 112–121 | 117–120 |
| Chrome scrolling, frames late, before the input | 13–22% | 2–7% | 11–20% | 8–13% |
| Frames late, once the backend paces | 1–9% | 1–7% | 1–5% | 1–7% |
| Whole prompt with its 10 s of input, t/s | 215–223 | 196–199 | 60–63 | 54–58 |

The first row, with pacing off: the first paced submission that finished. With the idle budget:
the end of the unbroken run of submissions of 6 ms or more that follows the input. Those are the
parts of the dispatch that was already cut for 16 ms; the submission that was running had
finished after 2–22 ms and 3–56 ms.

- **With pacing off the input waits for the batch that is running.** The stock path submits the
  nodes of a graph without waiting and waits once at its end, so when the input arrives the rest
  of the graph is queued on the GPU already, and the budget holds from the next graph. A graph is
  one batch of the prompt, 512 tokens by the server's default: 2.0 s on the 5 GB model and 7.6 s
  on the 17.6 GB one at the unpaced speeds above. The waits lie inside that, 0.2–1.6 s and
  0.1–7.1 s, and Chrome's late frames stayed where they were until the wait was over.
- **With a 16 ms idle budget the backend paced within 0.06 s on the 5 GB model and 0.12 s on the
  17.6 GB one**, in all 16 inputs. The first es2gears window after the input read 116–121 FPS.
- **The idle desktop is also smoother at 16 ms than unpaced**: 107–115 FPS against 96–105, and
  Chrome with 2–13% of its frames late against 11–22%. Nobody is there to see that; it is what
  the first frames after an input start from.
- **The price is 15–16% of the prompt's speed while nobody is there.** 16 ms is the governor's
  default all the same. `--idle-budget-us 0` gives the brief's full speed when idle (§2).
- No GPU timeout was logged during either run.

Not tested: an idle budget other than 16 ms in the change-over; a prompt shorter than a batch,
which has no heavy node at 16 ms and so runs unpaced to its end whatever the idle budget.

### 4.14 The MacBook Air: gate 2 at 60 Hz

2026-12-10, 22:24–23:25. MacBook Air (M1, 2020; 4P+4E, 8 GB, 7.3 GiB visible), Fedora Asahi
Remix 45, kernel 7.1.13-dpalt6 16K with `asahi.debug_flags=281474976710656`, Mesa 26.2.8
Honeykrisp, KDE Plasma 6.8.4 Wayland, 60 Hz panel. es2gears read 60.0 / 60.0 FPS before the run.
`lab/air.py`: `gate2.py` as in §4.12, set for this machine:

- The panel stops es2gears at 60 FPS, so the bars are scaled to it: the prompt at ≥52.5 FPS and
  generation at ≥55 (105 and 110 of 120). The speed bars are §4.10's. The probes ran at 60 Hz.
- gemma-4-E4B q4_0 (5.2 GB), the same file and request as on the M1 Max: 6,425 prompt tokens,
  512 generated. Qwen3.5-4B Q4_K_M (3.0 GB) in place of the 17.6 GB model, which does not fit,
  with its request: 3,012 tokens, 192 generated. Both loaded with `HK_SYSMEM` at ¾ of RAM, as
  the service does (README "The kit").
- Chromium 158 in place of Chrome, which is not installed on the Air; `gate0.py` falls back to it.
  It drew through ANGLE on OpenGL ES.
- `a3i-llama` stopped for the run. Plasma, a terminal with this agent and an OwnTone AirPlay sender
  were running.

Cells are clean desktop / Chromium scrolling, one run each. FPS is the range of es2gears' 5 s
windows.

gemma-4-E4B q4_0 (5.2 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 111.0 / 78.1 | 58–60 / 54–60 | 12.1 / 9.7 | 60 / 60 |
| straight, paced in both phases | 93.4 / 80.9 | 60 / 60 | 10.6 / 7.5 | 60 / 60 |
| governor | 92.8 / 80.9 | 60 / 60 | 12.0 / 8.5 | 60 / 60 |
| governor, streamed | 92.8 / 78.3 | 60 / 60 | 11.7 / 8.4 | 60 / 60 |

Qwen3.5-4B Q4_K_M (3.0 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 71.2 / 57.3 | 58–60 / 56–60 | 10.1 / 7.6 | 60 / 60 |
| straight, paced in both phases | 57.2 / 46.2 | 60 / 60 | 8.4 / 6.6 | 60 / 60 |
| governor | 57.4 / 47.3 | 60 / 60 | 9.5 / 6.2 | 60 / 60 |
| governor, streamed | 56.9 / 43.6 | 60 / 58–60 | 9.8 / 6.0 | 60 / 60 |

**Fail, 12 of 16 cells** (`results/air/2026-12-10/gate2.json`). Every prompt cell and every clean
generation cell passed; the four generation cells beside Chromium failed on speed, at 79–88% of
the unpaced row's.

- **The frame rate held.** Through the governor es2gears read 58–60 FPS in every phase, the
  prompt included. The unpaced prompt cost less here than on the M1 Max: 58 FPS at worst on the
  clean desktop, 54–56 beside Chromium. `[INFERENCE]` A 60 Hz frame leaves the compositor 16.7 ms,
  twice the M1 Max's 8.3. Chromium, frames more than 25 ms apart (a missed 60 Hz frame): 2.1–3.1%
  with the prompt unpaced, longest gap 83–84 ms; 0–0.6% through the governor, longest 17–50 ms.
  The page's other late count (12.5 ms, a missed 120 Hz frame) reads 100% at 60 Hz and says
  nothing.
- **The prompt's price is smaller than on the M1 Max.** Through the governor, clean desktop: 84%
  of the unpaced speed on gemma, 81% on Qwen, against 72–74% in §4.12. Beside Chromium the
  unpaced prompt slowed too, and the governor's ran at 104% and 83% of it.
- **The generation failures are drift, not the governor.** The backend left all 512 and 192
  graphs of a generation unpaced in every governor cell, the stock path that the off row takes.
  A second run, `air.py turns` (22:56–23:25, `results/air/2026-12-10/gate2-decode-turns.json`), sent the
  same request beside Chromium three times each way, pacing off and the governor taking turns:

  | | Off, t/s | Governor, t/s |
  |---|---|---|
  | gemma | 9.26, 7.84, 6.04 | 7.33, 6.06, 6.67 |
  | Qwen | 5.15, 5.71, 5.97 | 6.85, 5.31, 6.57 |

  Unpaced generation on gemma lost a third of its speed in half an hour, and on Qwen the governor
  was the faster of the two. The gate runs the off row first in each block. `[INFERENCE]` Heat:
  the Air has no fan, and its temperature was not recorded.
- **Paced generation is what the governor saves**: straight and paced in both phases, 84–88% of
  the unpaced speed on the clean desktop, as on the M1 Max (§4.12).
- No GPU timeout and no OOM was logged during either run.

Not tested on the Air: gates 0 and 1 (there is no stock server; gate 1 compares against one),
`gate2.py split`, `idle.py`, a context longer than the gate's 8,192 (the service uses 16,384).

### 4.15 Parity: Asahi and macOS on the same M1 Max

2026-12-11. The M1 Max of §1–§4.13 (MacBookPro18,4, 64 GB, 120 Hz), first under Asahi and then
under its own macOS, with the same three model files and the same request (issue #2,
`lab/parity.py`). No pass bar: a side-by-side.

- **Asahi**, between 11:27 and 12:41: kernel 7.3.4-dpalt6 16K with
  `asahi.debug_flags=281474976710656`, Mesa 26.2.8 Honeykrisp, Plasma Wayland. Three rows:
  - `stock`: the Unsloth bundle's `llama-server` (build 13019, commit 2b6867f).
  - `off`: `llama-paced` (commit b550637) on a LOW queue, with pacing off.
  - `governor`: the same server through `a3i-governor` (commit 535ffb2): 3 ms budget,
    `HEAVY_GRAPHS`, idle detection off.
- **macOS 27.2.1**, 14:28–15:08, on AC power. Two rows:
  - `metal`: llama.cpp tag b13019 (7f6ead1) built static with Metal. It reports build 1
    because it is a shallow clone.
  - `splash`: Splash 1.8.0-m1 with its defaults, serving the local files with
    `--language-only` (§5). It ran mid and qwen4 only.
- The models: gemma-4-E4B q4_0 (`small`, 5.2 GB); Inkling-2-Mini UD-Q4_K_XL (`mid`, 17.6 GB);
  Qwen4-35B-A3B UD-Q4_K_XL (`qwen4`, 36.2 GB in two files), checked against sha256 on both boots
  (`parity.FILES`). Sources, all ungated: `google/gemma-4-E4B-it-qat-q4_0-gguf`,
  `unsloth/Inkling-2-Mini-GGUF`, `unsloth/Qwen4-35B-A3B-GGUF` (folder `UD-Q4_K_XL/`).
  Qwen4 ran with `-ot per_layer_token_embd=CPU` in every llama.cpp row: its 11.5 GB n-gram table
  stays in RAM, so the model fits Honeykrisp's heap of half of RAM.
- The request is gate 2's (§4.12): `/completion`, `ignore_eos`, no prompt cache. Prompts of 6,792,
  3,393 and 3,046 tokens on both boots, then 512, 192 and 192 generated tokens. The corpus is gate
  2's, frozen under Asahi into `lab/macos/corpus.txt`: the `*.md` of the Unsloth bundle
  `~/.unsloth/llama.cpp` (2b6867f, not resolvable upstream). No other copy is known, so that file
  is the only way to repeat these prompts.
- Splash served only the chat API, so its request went through the chat template. A round line
  came first, so no round hit its prefix cache. Speculative decoding was on, and answers could
  end early: 172–192 tokens on qwen4.
- **How Splash ran** (its logs, `results/parity/splash-*.log`):
  - `splash-m1 serve` needs `--model OWNER/REPO[:VARIANT]` even with `--model-dir`, where it
    names the model's family and its API ID.
  - With `--model-dir` it makes no Hub request. The DFlash2 drafts (`incoai/Inkling-2-Mini-DFlash2`,
    0.9 GB, and `incoai/Qwen4-35B-A3B-DFlash2`, 0.8 GB) therefore had to be in the Hugging Face
    cache beforehand.
  - It took the split Qwen4 pair from its first file and linked the GGUFs in place, without
    copying them. Each model was ready 50–55 s after start.
  - It kept the weights as stored (`--weights original`), with int8 KV cache and bf16 activations.
    It reported the GPU as family 7 with 24 cores.
  - It held the routed experts in memory: 15,674 MiB for Inkling, 20,449 MiB for Qwen4.
  - Qwen4's n-gram table (10,986 MiB) stayed on the SSD and was read through a 199 MiB row
    cache (`--ple-memory auto`). llama.cpp instead holds the whole table in RAM (`-ot`).
  - Default context was 1,010,000 tokens for Inkling and 1024K for Qwen4.
  - `[INFERENCE]` Its Neural Engine prefill is for dense models, and both models here are MoE, so
    it did not apply. The logs do not mention it.
  - A request that repeats an earlier prompt is served from its prefix cache: 3,392 of 3,411
    tokens in the first macOS attempt, where the clean and scroll blocks shared round lines.
    `parity.py` now stops on any cache hit.
- Three rounds per cell, on a clean desktop and beside Chrome auto-scrolling. Chrome 159 drew
  through ANGLE on GLES under Asahi, and Chrome 158 through ANGLE Metal under macOS.
- **Instruments.** Under Asahi, es2gears_wayland. Under macOS, `lab/macos/frames`: a Metal window
  counting presented frames at 120 Hz, with the largest gap between frames and the thermal state.
  Both report 5 s windows. They are different programs: compare their readings as levels, not
  frame for frame.
- No vkprobe, cpuprobe or PSI on either boot. That is why Asahi's `off` row ran 7–14% faster on
  prompt and 33–39% faster on generation than in gate 2 (§4.12).
- **The macOS boot was not quiet.** Load average was 5.2, with Photos analysis
  (`mediaanalysisd`) at 55% of a core and an animated Aerial wallpaper decoding video. The idle
  `frames` window read 117.6–119.9 FPS, with one 16.7 ms gap in every window. The thermal state
  reached 1 (fair) once.
- **Not the MacBook Air (§4.14).** Its macOS boot is managed, and a Sentinel agent was seen
  contending for CPU and GPU.
- **To repeat the macOS side.** Splash installs with its `install-m1.sh` and needs macOS ≥ 26.4.
  Quit Tern (open, it held idle `frames` at 106–108 FPS), Ollama (`ollama list` starts Ollama.app)
  and other apps; wait for Spotlight and media indexing to finish (still busy 39 min after boot);
  ProMotion on; AC power; `caffeinate -di`. Idle `frames` should then read near 120 FPS with a
  largest gap of about 8.3 ms. The occlusion check (a full-screen app over the window should
  read near 0 FPS) was not run.
- Whether a3i does anything on macOS was left to be decided from this section; nothing has been
  decided.

Cells are clean / beside a scrolling Chrome. t/s is the median of three rounds, with the range in
brackets. Worst FPS is the lowest 5 s window of any round; n/r means the phase was shorter than
one window. Chrome late is the share of Chrome's frames more than 12.5 ms apart, scroll block only.
† marks Splash: another engine and request, a reference rather than parity
(`results/parity/table.md`).

gemma-4-E4B q4_0 (5.2 GB):

| Boot | Row | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS | Chrome late %, prompt / generation |
|---|---|---|---|---|---|---|
| Asahi | stock | 268.3 / 265.5 | 19.4 / 19.3 | 110 / 105 | 118 / 118 | 8.6 / 1.6 |
| Asahi | off | 266.8 / 265.6 | 19.1 / 19.0 | 111 / 106 | 118 / 117 | 3.0 / 1.1 |
| Asahi | governor | 207.3 / 195.5 | 19.0 / 18.9 | 119 / 117 | 118 / 117 | 0.9 / 1.3 |
| macOS | metal | 875.0 / 849.7 | 56.2 / 50.9 | 119 / 112 | 120 / 120 | 0.0 / 0.0 |

Inkling-2-Mini UD-Q4_K_XL (17.6 GB):

| Boot | Row | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS | Chrome late %, prompt / generation |
|---|---|---|---|---|---|---|
| Asahi | stock | 72.6 / 71.9 | 7.3 / 7.3 | 72 / 66 | 118 / 117 | 22.1 / 1.0 |
| Asahi | off | 72.5 / 71.7 | 7.2 / 7.1 | 116 / 116 | 119 / 115 | 2.8 / 0.9 |
| Asahi | governor | 54.2 / 52.2 | 7.2 / 7.1 | 119 / 116 | 118 / 118 | 1.5 / 0.8 |
| macOS | metal | 156.1 / 151.3 | 6.2 / 6.4 | 120 / 120 | 120 / 120 | 0.0 / 0.0 |
| macOS | splash † | 428.1 / 418.2 | 50.7 / 47.0 | 120 / 120 | n/r / 120 | 0.0 / 0.0 |

Qwen4-35B-A3B UD-Q4_K_XL (36.2 GB):

| Boot | Row | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS | Chrome late %, prompt / generation |
|---|---|---|---|---|---|---|
| Asahi | stock | 132.0 / 130.7 | 17.1 / 16.9 | 64 / 68 | 117 / 116 | 12.8 / 1.8 |
| Asahi | off | 132.2 / 130.7 | 16.8 / 16.6 | 114 / 112 | 119 / 118 | 2.9 / 0.8 |
| Asahi | governor | 104.1 / 99.6 | 16.7 / 16.5 | 118 / 118 | 118 / 117 | 1.7 / 0.9 |
| macOS | metal | 495.2 / 486.1 | 39.0 / 38.4 | 120 / 120 | n/r / n/r | 0.0 / 0.0 |
| macOS | splash † | 670.0 / 660.6 | 74.5 / 70.7 | 119 / 117 | n/r / n/r | 0.0 / 0.0 |

The ranges are in `table.md`. In every llama.cpp cell the three rounds agreed within 2%, except
Metal on gemma: generation at 55.2–57.4 on the clean desktop and 49.4–54.9 beside Chrome, and the
prompt at 812.1–850.7 beside Chrome.

- **Stock llama.cpp is faster on macOS for the prompt, and on two of three models for
  generation.** On the clean desktop Metal processed the prompt at 3.3×, 2.2× and 3.8× Asahi
  stock's speed (gemma, Inkling, Qwen4). It generated at 2.9× on gemma and 2.3× on Qwen4, but at
  0.85× on Inkling: 6.2 against 7.3 t/s. Metal runs Inkling's attention on the CPU (§4.17).
- **The desktop on macOS stayed close to 120 FPS without any pacing.** The Metal prompt's worst
  window was 119–120 FPS on the clean desktop and 112–120 beside Chrome. On gemma, the window
  read 112 FPS with gaps of up to 20.8 ms. Chrome counted no late frames on any macOS row.
  Under Asahi, the stock prompt dropped to 64–110 FPS, and Chrome was late on 8.6–22.1% of its
  frames.
- **What a3i does under Asahi, it does for frames, not speed.** The governor held 116–119 FPS
  through the prompt at 75–79% of stock prompt speed. With preemption and the LOW queue alone
  (`off`), the frame rate was 106–116 at stock speed. Neither is faster than stock. Against
  macOS on the same machine, the governor's prompt speed is 21–35% of Metal's (207 against 875,
  54 against 156, 104 against 495 t/s), and `off`'s is 27–46%.
- **Splash was the fastest row on both models it serves.** Clean desktop: prompts at 2.7× and 1.4×
  Metal's speed, generation at 8.2× (Inkling) and 1.9× (Qwen4), with the frame rate at 117–120.
  The macOS display-stall abort (`ImpactingInteractivity`) was not logged in either run. Its
  Qwen4 generation, 74.5 t/s after a 3,074-token prompt, is below the 125 t/s its README gives
  for a short prompt (§5).
- Generation did not cost frames on either boot (115–120 FPS wherever a window existed).

### 4.16 Hybrid: weights in RAM, large batches on the GPU

2026-12-11, 16:11–17:25, the Asahi boot and request of §4.15 (`lab/parity.py hybrid`). The idea is
from a reader's report on a 16 GB MacBook Air M2, not reproduced here: keep the weights in RAM and
let the GPU take only large batches, so the prompt runs on the GPU and generation on the CPU.

- **The setting** needs no patch: `-ngl 0 -b 4096 -ub 4096 -t 8` with
  `GGML_OP_OFFLOAD_MIN_BATCH=512`. The scheduler hands an op whose weights are in host memory to
  the GPU when its batch is at least that long (`ggml-backend.cpp`, `ggml-vulkan.cpp`; default 32).
  The weights exist once. The server's Vulkan compute buffer was 895 MiB on Qwen4 and 1,705 MiB
  on Inkling; gemma's log does not give it.
- Three rows, as in §4.15: `hybrid` on the stock server, `hybrid-off` and `hybrid-governor` on
  `llama-paced` with a LOW queue, pacing off and through the governor.
- **The two servers do not share a CPU backend.** The Unsloth bundle links its own `libomp` and
  picks one of eight `libggml-cpu-armv*.so` variants; `llama-paced` is this repository's build,
  one `libggml-cpu.so` on `libgomp`. Generation on the CPU is therefore comparable within a
  server, not between them.
- `-ub 4096` and the offload were not measured apart. The rows of §4.15 use the default `-ub 512`.
- One GPU timeout in the kernel log at 16:18:28, as the first hybrid server was stopped.

Cells are clean / beside a scrolling Chrome, median of three rounds; `stock` and `governor` are
§4.15's rows, repeated (`results/parity/table.md` has the ranges):

| Model | Row | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS | Chrome late %, prompt / generation |
|---|---|---|---|---|---|---|
| gemma | stock | 268.3 / 265.5 | 19.4 / 19.3 | 110 / 105 | 118 / 118 | 8.6 / 1.6 |
| gemma | governor | 207.3 / 195.5 | 19.0 / 18.9 | 119 / 117 | 118 / 117 | 0.9 / 1.3 |
| gemma | hybrid | 303.7 / 299.1 | 14.9 / 15.7 | 60 / 57 | 118 / 113 | 23.2 / 0.8 |
| gemma | hybrid-off | 286.6 / 274.7 | 10.7 / 10.0 | 93 / 95 | 114 / 117 | 6.9 / 2.6 |
| gemma | hybrid-governor | 220.0 / 204.1 | 10.7 / 10.0 | 118 / 120 | 116 / 117 | 0.0 / 1.9 |
| Inkling | stock | 72.6 / 71.9 | 7.3 / 7.3 | 72 / 66 | 118 / 117 | 22.1 / 1.0 |
| Inkling | governor | 54.2 / 52.2 | 7.2 / 7.1 | 119 / 116 | 118 / 118 | 1.5 / 0.8 |
| Inkling | hybrid | 53.6 / 52.3 | 8.2 / 7.8 | 91 / 89 | 119 / 119 | 6.5 / 0.5 |
| Inkling | hybrid-off | 47.2 / 45.8 | 4.7 / 4.5 | 117 / 119 | 117 / 119 | 0.6 / 0.6 |
| Inkling | hybrid-governor | 44.9 / 43.5 | 4.6 / 4.7 | 119 / 119 | 118 / 118 | 0.4 / 0.9 |
| Qwen4 | stock | 132.0 / 130.7 | 17.1 / 16.9 | 64 / 68 | 117 / 116 | 12.8 / 1.8 |
| Qwen4 | governor | 104.1 / 99.6 | 16.7 / 16.5 | 118 / 118 | 118 / 117 | 1.7 / 0.9 |
| Qwen4 | hybrid | 189.4 / 185.7 | 15.7 / 15.5 | 92 / 71 | 116 / 112 | 27.5 / 0.8 |
| Qwen4 | hybrid-off | 190.7 / 183.5 | 9.5 / 8.2 | 111 / 110 | 117 / 118 | 4.7 / 2.2 |
| Qwen4 | hybrid-governor | 161.6 / 154.1 | 9.5 / 8.3 | 119 / 119 | 117 / 117 | 0.8 / 2.3 |

- **The prompt got faster on two models and slower on one.** Clean desktop, `hybrid` against
  `stock`: gemma 113%, Qwen4 143%, Inkling 74%. Through the governor, against §4.15's governor
  row: 106%, 155% and 83%, at 118–120 FPS in every cell.
- **Qwen4 through the governor read the prompt faster than stock does unpaced**: 161.6 against
  132.0 t/s, at 119 FPS against 64. That is 33% of Metal's 495.2 (§4.15), up from 21%.
- **The CPU did not generate faster than the GPU, except on Inkling.** Stock server, clean:
  gemma 14.9 against 19.4 t/s (77%), Qwen4 15.7 against 17.1 (92%), Inkling 8.2 against 7.3
  (112%). Inkling's 8.2 is short of the 12.0 t/s that `--device none` gave on 12-06 (§4.3);
  that was another boot, without the preemption argument, and the two were not run side by side.
- **`llama-paced` generates on the CPU at 57–72% of the stock server's speed** (10.7 against
  14.9, 4.7 against 8.2, 9.5 against 15.7 t/s), so the governor rows lose 36–44% of generation
  against §4.15's governor. Another build of the patched server does not lose it (below).
- **Unpaced, the hybrid prompt costs more frames on gemma and fewer on the others.** `hybrid`
  fell to 57–60 FPS on gemma (stock 105–110) and held 71–92 on Qwen4 and 89–91 on Inkling
  (stock 64–72). On a LOW queue with pacing off, Inkling held 117–119 FPS.
- **Nothing in this table changes §9.** No row is better than §4.15's governor in both phases.

**The patched server built like the bundle** (`parity.py hybrid-clang`: Qwen4 17:29–17:37, gemma
17:38–17:52, Inkling 17:52–18:07; no GPU timeout). `lab/llama-paced-clang` is llama.cpp b13019
(7f6ead1) with both patches, built with clang 23.1.6 and `libomp`,
`-DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DGGML_NATIVE=OFF` (`build-a3i-clang`). The
bundle's own compiler was clang 19.1.7; its other flags are not published, so the match is by
what its binaries show. It differs from `llama-paced` in two ways at once: the build, and the
source, which for `llama-paced` is the Unsloth tree (2b6867f) and here is upstream's tag. The same
two paced rows:

| Model | Row | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS | Chrome late %, prompt / generation |
|---|---|---|---|---|---|---|
| gemma | governor (§4.15) | 207.3 / 195.5 | 19.0 / 18.9 | 119 / 117 | 118 / 117 | 0.9 / 1.3 |
| gemma | hybrid-governor | 220.0 / 204.1 | 10.7 / 10.0 | 118 / 120 | 116 / 117 | 0.0 / 1.9 |
| gemma | hybrid-off-clang | 282.2 / 279.9 | 14.9 / 14.7 | 101 / 98 | 115 / 116 | 6.0 / 1.7 |
| gemma | hybrid-governor-clang | 213.0 / 208.0 | 15.6 / 15.1 | 120 / 120 | 117 / 118 | 0.1 / 1.4 |
| Inkling | governor (§4.15) | 54.2 / 52.2 | 7.2 / 7.1 | 119 / 116 | 118 / 118 | 1.5 / 0.8 |
| Inkling | hybrid-governor | 44.9 / 43.5 | 4.6 / 4.7 | 119 / 119 | 118 / 118 | 0.4 / 0.9 |
| Inkling | hybrid-off-clang | 99.1 / 94.9 | 7.7 / 7.3 | 115 / 114 | 118 / 117 | 2.4 / 1.1 |
| Inkling | hybrid-governor-clang | 85.4 / 81.9 | 7.6 / 7.3 | 120 / 120 | 117 / 118 | 0.3 / 1.0 |
| Qwen4 | governor (§4.15) | 104.1 / 99.6 | 16.7 / 16.5 | 118 / 118 | 118 / 117 | 1.7 / 0.9 |
| Qwen4 | hybrid-governor | 161.6 / 154.1 | 9.5 / 8.3 | 119 / 119 | 117 / 117 | 0.8 / 2.3 |
| Qwen4 | hybrid-off-clang | 175.6 / 172.9 | 15.6 / 15.4 | 109 / 108 | 119 / 118 | 5.2 / 0.9 |
| Qwen4 | hybrid-governor-clang | 154.1 / 146.6 | 15.9 / 15.4 | 118 / 118 | 119 / 119 | 0.9 / 0.4 |

- **Generation on the CPU came back on all three**: through the governor 15.6, 7.6 and 15.9 t/s
  against 10.7, 4.6 and 9.5 on `llama-paced`, level with the stock server's 14.9, 8.2 and 15.7.
  Which of compiler, OpenMP runtime, variant selection and source did it was not separated.
- **Against §4.15's governor, clean desktop, at 118–120 FPS in every prompt window:**

  | Model | Prompt | Generation |
  |---|---|---|
  | gemma | 103% | 82% |
  | Inkling | 158% | 106% |
  | Qwen4 | 148% | 95% |

- **Inkling's prompt nearly doubled against the other two hybrid builds** (85.4 through the
  governor against 44.9; 99.1 unpaced against 47.2 on `llama-paced` and 53.6 on the stock
  server), and is faster than stock reads it unpaced on the GPU (72.6). On this build the
  server's Vulkan compute buffer for Inkling was 8,381 MiB against 1,705 MiB on the other two;
  Qwen4's was 895 MiB on all three. `[INFERENCE]` Upstream's tag sends more of Inkling's prompt
  graph to the GPU than the Unsloth tree does. Which ops was not looked at.
- **Qwen4's prompt read 5–8% slower than on `llama-paced`** (154.1 against 161.6 through the
  governor, 175.6 against 190.7 unpaced), and its rounds spread wider: 145.7–155.7 against
  161.5–162.0.
- **Against Metal (§4.15)** the governor's prompt is at 24%, 55% and 31% (gemma, Inkling, Qwen4)
  where §4.15's governor was at 24%, 35% and 21%. Inkling generates at 7.6 t/s against Metal's 6.2.
- **For Inkling and Qwen4 this is the best setup measured** (§9). gemma generates 18% slower on
  the CPU for a 3% faster prompt, and stays on the GPU. One run of three rounds per cell.

### 4.17 Per-op profile: where a batch and a token spend their time

2026-12-11 (`lab/perop.py`): 18:39–19:08 on the Asahi boot of §4.15, 20:46–20:59 under macOS.
Asahi's column and the check that the method adds up come first, then Metal's column and the
difference per op.

- **The method.** `test-export-graph-ops` lists the unique ops of a model's prompt graph (a batch
  of 512 tokens, one output) and generation graph (one token), here with the number of nodes each
  stands for (`lab/perop/export-counts.patch`). `test-backend-ops perf --test-file` then runs each
  op alone on the GPU for at least a second, on random data. Time per run × nodes, summed, is a
  batch or a token. The lists are in `lab/perop/*.ops`, so macOS times the same ops.
- llama.cpp b13019 (7f6ead1) unpatched on Vulkan, default queue (`build-stock`); kernel and Mesa
  as in §4.15, compute preemption on. `a3i-llama` stopped.
- Attention is as long as the context. The prompt graph is exported at the mean context of the
  parity prompt's batches (3,840, 2,048 and 1,792 cells for gemma, Inkling and Qwen4), the
  generation graph halfway through the answer (7,168, 3,584 and 3,328).
- **Not in the sums:** work between ops (graph setup, readback, sampling) and ops on the CPU.
  Vulkan has no `GET_ROWS` for gemma's q6_K per-layer table. Qwen4's n-gram lookup is on the CPU
  in every parity row (`-ot`) and is not timed. Copies of no elements (48 nodes in Inkling, 61 in
  Qwen4) are not timed either.
- Reserving the prompt graph with an output per token, as the exporter does upstream, counts
  gemma's 42 layers for all 512 tokens. The server runs 24 of them on a prompt batch: the upper
  18 run for output tokens only (`GGML_VK_PERF_LOGGER`,
  `results/perop/asahi-small-perf-logger.log`). The patch reserves one output.

Sum of the ops against the stock row of §4.15 (clean desktop, median):

| Model | Prompt: sum, ms a batch | as t/s | measured t/s | Generation: sum, ms a token | as t/s | measured t/s |
|---|---|---|---|---|---|---|
| gemma | 1,973.2 | 259.5 | 268.3 | 49.8 | 20.1 | 19.4 |
| Inkling | 5,244.1 | 97.6 | 72.6 | 138.5 | 7.2 | 7.3 |
| Qwen4 | 2,703.6 | 189.4 | 132.0 | 65.8 | 15.2 | 17.1 |

Share of the sum, ops of 5% or more (`results/perop/table.md` has every op of 1% or more):

| Model | Prompt | Generation |
|---|---|---|
| gemma | MUL_MAT q4_0 68%, FLASH_ATTN_EXT 28% | MUL_MAT q4_0 44%, FLASH_ATTN_EXT 24%, RMS_NORM 11%, MUL_MAT q6_K 7%, MUL 6% |
| Inkling | MUL_MAT_ID nvfp4 30%, MUL_MAT f32 20%, FLASH_ATTN_EXT 18%, MUL_MAT q8_0 17% | MUL_MAT_ID nvfp4 33%, MUL_MAT f32 13%, MUL_MAT q8_0 11%, FLASH_ATTN_EXT 6%, RMS_NORM 5%, ADD 5% |
| Qwen4 | MUL_MAT q8_0 50%, FLASH_ATTN_EXT 11%, MUL_MAT_ID q4_K 8%, MUL_MAT_ID q5_K 8%, GATED_DELTA_NET 8%, MUL_MAT_ID q6_K 5% | MUL_MAT q8_0 28%, MUL_MAT_ID q4_K 8%, RMS_NORM 6%, FLASH_ATTN_EXT 5%, MUL_MAT_ID q5_K 5%, ADD 5% |

- **On gemma the ops are the whole time.** The sums are 3% under the measured prompt speed and 4%
  over the measured generation speed. Inside the server the logger read gemma's largest matmul
  (q4_0, 2,560 → 10,240, 512 tokens) at 12,990 µs; alone it took 12,976 µs.
- **On Inkling and Qwen4 the prompt's GPU ops are 74% and 70% of the measured batch.** The
  measured server is the Unsloth tree (2b6867f) and the profile is upstream's tag; §4.16 saw
  upstream put more of Inkling's prompt on the GPU. Qwen4's batch also waits for 8,192 n-gram
  rows from the CPU. `[INFERENCE]` Neither was separated.
- **The matrix products are 69–74% of every prompt sum and 52–60% of every generation sum**
  (MUL_MAT and MUL_MAT_ID together); attention is 11–28% of the prompt.
- **Generation is many small ops.** A token is 1,406 to 6,196 nodes. On Inkling and Qwen4 the ops
  under 5% each make up 32% and 48% of the token.
- **Two readings are off, both in attention and in generation's small ops.**
  - `test-backend-ops` masks at random. gemma's sliding-window attention took 9.1 ms alone
    against 4.3 ms inside the server at the same shape; its full attention agreed (93.4 ms at
    3,840 cells against 24.3 ms at 1,024).
  - The backend fuses neighbours (RMS_NORM with MUL, ADD, ROPE), which an op run alone cannot
    show. Qwen4 generates 13% faster than its sum.

**Metal.** The same op lists (`ops_sha256` equal on both boots) on llama.cpp b13019 (7f6ead1),
static with Metal, macOS 27.2.1, on AC power. The run started 12 minutes after boot at a load
average of 2.5 (`results/perop/macos-preconditions.txt`). Metal supports every op in the lists,
gemma's q6_K `GET_ROWS` included.

Sum of the ops on each backend, against the stock and metal rows of §4.15:

| Model | Graph | Vulkan sum, ms | Metal sum, ms | Vulkan / Metal | Metal sum as t/s | Metal measured t/s | Measured, Metal / Vulkan |
|---|---|---|---|---|---|---|---|
| gemma | prompt | 1,973.2 | 617.4 | 3.2 | 829.3 | 875.0 | 3.3 |
| gemma | generation | 49.8 | 16.2 | 3.1 | 61.9 | 56.2 | 2.9 |
| Inkling | prompt | 5,244.1 | 2,114.4 | 2.5 | 242.1 | 156.1 | 2.2 |
| Inkling | generation | 138.5 | 48.5 | 2.9 | 20.6 | 6.2 | 0.85 |
| Qwen4 | prompt | 2,703.6 | 940.0 | 2.9 | 544.7 | 495.2 | 3.8 |
| Qwen4 | generation | 65.8 | 34.3 | 1.9 | 29.2 | 39.0 | 2.3 |

Vulkan's time over Metal's per op, with the op's share of the difference between the two sums in
brackets; ops with 5% or more of the difference (`results/perop/table.md` has the rest):

| Model | Prompt | Generation |
|---|---|---|
| gemma | MUL_MAT q4_0 3.3 (69%), FLASH_ATTN_EXT 3.0 (27%) | MUL_MAT q4_0 2.5 (39%), FLASH_ATTN_EXT 6.0 (30%), RMS_NORM 4.8 (13%), MUL 3.1 (6%), MUL_MAT q6_K 1.8 (5%) |
| Inkling | MUL_MAT_ID nvfp4 2.2 (28%), FLASH_ATTN_EXT 6.7 (25%), MUL_MAT q8_0 4.0 (22%), MUL_MAT f32 2.0 (17%) | MUL_MAT_ID nvfp4 3.2 (35%), MUL_MAT f32 3.8 (15%), MUL_MAT q8_0 2.2 (9%), FLASH_ATTN_EXT 4.7 (7%), RMS_NORM 4.6 (6%), ADD 2.8 (5%), SCALE 3.2 (5%) |
| Qwen4 | MUL_MAT q8_0 3.9 (57%), GATED_DELTA_NET 3.4 (8%), FLASH_ATTN_EXT 1.7 (7%), MUL_MAT_ID q4_K 2.4 (7%), MUL_MAT_ID q5_K 2.2 (7%) | MUL_MAT q8_0 2.0 (29%), MUL_MAT_ID q4_K 3.5 (11%), RMS_NORM 4.7 (9%), FLASH_ATTN_EXT 4.2 (8%), ADD 2.7 (6%) |

- **Vulkan is slower in nearly every op, by 2–4× in the ones that carry the time.** No single op
  explains the difference. The sums are 2.5–3.2× apart on the prompt and 1.9–3.1× on generation.
- **The matrix products are 69–78% of the prompt's difference and 44–62% of generation's**
  (MUL_MAT and MUL_MAT_ID, every weight type). The dense ones are 3.3–4.0× slower on Vulkan on
  the prompt (q4_0, q8_0), the routed experts 2.2–2.6× (nvfp4, q4_K, q5_K, q6_K), and f32 2.0×
  on Inkling.
- **Attention is 7–27% of the prompt's difference**: 3.0× on gemma, 1.7× on Qwen4. Inkling's 6.7×
  is of an attention its Metal server does not run (below).
- **Metal is slower in two places.** Inkling's `CONT` on the prompt: 246.7 ms a batch against
  152.1. Qwen4's `CPY` on generation: 4.8 ms a token against 1.8, 14% of Metal's sum.
- **On gemma the sum is Metal's whole time too**: 5% under the measured prompt speed, 10% over
  the measured generation speed. The ratio of the sums, 3.2 and 3.1, is the measured one, 3.3
  and 2.9.
- **On Qwen4 the ops account for the prompt** (sum 10% over the measured speed) **but Metal
  generates 34% faster than its sum.** Vulkan's did so by 13%. `[INFERENCE]` Metal fuses more
  neighbours; not separated.
- **Inkling's attention runs on the CPU under Metal, which is why §4.15's metal row generated
  slower than Vulkan.** Its sum gives 20.6 t/s and the server measured 6.2, with 5.3 cores of
  CPU busy through the request against 0.13–0.18 on the other two models.
  - Inkling's `FLASH_ATTN_EXT` carries a relative-position bias. b13019's Metal backend refuses
    attention with a bias (`ggml_metal_device_supports_op`); its Vulkan backend takes it when the
    bias is indexed, as here.
  - With `GGML_SCHED_DEBUG=2`, the Metal server put all 48 attention nodes of every graph on the
    CPU: 98 splits a graph, 49 of them on the CPU (`results/perop/macos-mid-sched.log`, the
    first graph of a 12-token request).
  - The exported op holds five of the node's seven sources, without the bias, so
    `test-backend-ops` timed a plain attention on both boots. Inkling's `FLASH_ATTN_EXT` rows
    are that op, not the model's.
  - `[INFERENCE]` Splash's 8.2× on Inkling's generation (§4.15) is mostly this fallback; not
    measured.
- One run per boot. The Vulkan column is on the Asahi kernel with compute preemption on, beside
  a Plasma session; the Metal column beside a macOS desktop with nothing else open.

### 4.18 Tile shape, budget and threads: the prompt, 28–41% faster

2026-12-11 22:20 to 12-12 02:31, the Asahi boot, kernel and Mesa of §4.15, on AC power, nobody at
the desktop. Three changes came out of it, each measured alone and then together:

| Change | Where | Prompt, against the setup of 12-11 |
|---|---|---|
| The matmul tile as eight warps of 16 × 32 | `patch/ggml-vulkan-honeykrisp-tiles.patch` | gemma 125%, Inkling 108%, Qwen4 116% |
| Budget of 8 ms for a desktop in use, from 3 ms | `a3i-governor`, `a3i-llama.service` | 107–112%, measured before the tile change |
| Four threads while a hybrid model's prompt is read, from eight | `systemd/a3i-presets` | Inkling 110%, Qwen4 107%, measured after the other two |

**The bench** (`lab/bench.py run`) is the request of §4.15 against the setup the services run:
`lab/llama-paced`, which since 12-11 is the build `install.sh` makes, a LOW queue, gemma all on
the GPU and the other two hybrid (§4.16), through `a3i-governor` with idle detection off. Clean
desktop / beside a scrolling Chrome, median of three rounds, worst 5 s FPS window of them:

| Label | Model | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS | Chrome late %, prompt / generation |
|---|---|---|---|---|---|---|
| 12-11: as installed | gemma | 234.2 / 223.8 | 20.2 / 19.4 | 120 / 120 | 120 / 120 | 0.0 / 0.0 |
| | Inkling | 86.0 / 82.7 | 7.5 / 7.2 | 120 / 119 | 118 / 119 | 0.1 / 0.5 |
| | Qwen4 | 158.7 / 150.2 | 16.3 / 16.1 | 118 / 118 | 119 / 119 | 1.0 / 0.4 |
| The tile, budget still 3 ms | gemma | 293.5 / 281.2 | 20.2 / 19.4 | 120 / 120 | 120 / 120 | 0.0 / 0.0 |
| | Inkling | 93.0 / 86.7 | 7.3 / 6.8 | 120 / 119 | 119 / 119 | 0.6 / 0.5 |
| | Qwen4 | 183.5 / 170.7 | 15.7 / 15.1 | 119 / 118 | 119 / 119 | 1.3 / 0.8 |
| 12-12: tile, 8 ms, four batch threads | gemma | 331.2 / 315.4 | 20.2 / 19.4 | 120 / 120 | 120 / 120 | 0.2 / 0.0 |
| | Inkling | 110.3 / 106.5 | 7.6 / 7.1 | 119 / 119 | 119 / 119 | 0.4 / 0.6 |
| | Qwen4 | 213.9 / 205.0 | 16.0 / 15.6 | 119 / 118 | 119 / 119 | 1.1 / 0.1 |

- The first block is §4.16's `hybrid-governor-clang` row again for Inkling and Qwen4 (85.4 and
  154.1 t/s there). gemma's 234.2 is 13% over §4.15's governor row (207.3), which was the gcc
  build of the Unsloth tree; what in the build did that was not separated.
- **Against stock Vulkan (§4.15), clean desktop, the prompt is now at 123%, 152% and 162%**
  (gemma, Inkling, Qwen4), at 119–120 FPS where stock held 110, 72 and 64. Against Metal it is
  at 38%, 71% and 43%.
- No GPU timeout in the kernel log during any bench or tune run.

**The tile.** llama.cpp gives Honeykrisp the medium matmul tile only, as it does Apple's own
driver. `lab/tiles.py` times the matrix products of the three prompt graphs (§4.17's op lists,
`test-backend-ops perf`) with the tile's constants taken from the environment
(`lab/perop/tiles-env.patch` on the unpatched tree). Sum over the nodes of a 512-token batch, in
ms; the first row and the last are every matmul op with 1% or more of the time, the others the
ops with 10% or more (2, 3 and 4 ops):

| Setting | `BLOCK_SIZE`, `WM` × `WN`, `WMITER`, `TM`, `TN` | Sums a thread | gemma | Inkling | Qwen4 |
|---|---|---|---|---|---|
| As it is, every op | 128, 32 × 32, 2, 2, 2 | 32 | 1,319.1 | 3,659.3 | 1,952.3 |
| Large and small tiles on offer too | | | 2,019.5 | 7,107.5 | 3,232.7 |
| As it is, the largest ops | 128, 32 × 32, 2, 2, 2 | 32 | 1,031.6 | 2,046.5 | 1,179.5 |
| Two warps | 64, 64 × 32, 2, 2, 2 | 64 | 1,833.9 | 3,195.6 | 2,068.9 |
| Eight warps | 256, 32 × 16, 2, 2, 2 | 16 | 728.4 | 1,913.0 | 872.3 |
| | 256, 16 × 32, 2, 2, 2 | 16 | 690.7 | 1,912.7 | 870.2 |
| | 256, 16 × 32, 1, 4, 2 | 16 | 690.5 | 1,893.1 | 867.8 |
| | **256, 16 × 32, 1, 4, 4** | 16 | 695.4 | 1,751.6 | 866.6 |
| | 256, 32 × 16, 1, 4, 4 | 16 | 727.4 | 1,896.0 | 863.4 |
| | 256, 16 × 32, 1, 2, 2 / 2, 4, 2 / 1, 2, 4 | 16 | 817.6–834.0 | 2,028.9–2,126.1 | 973.1–977.6 |
| Sixteen warps | 512, 16 × 16, 2, 2, 2 | 8 | 1,197.9 | 2,563.1 | 1,075.2 |
| Thirty-two warps | 1024, 16 × 8, 1, 2, 2 | 4 | 2,994.4 | 4,363.0 | 2,529.1 |
| The large tile, 128 × 128, alone | 512, 32 × 32, 2, 2, 2 | 32 | 727.6 | 2,201.2 | 968.6 |
| | 1024, 32 × 16, 2, 2, 2 | 16 | 1,167.8 | 2,062.6 | 1,407.3 |
| The chosen shape, every op | 256, 16 × 32, 1, 4, 4 | 16 | 883.7 (67%) | 2,962.0 (81%) | 1,469.8 (75%) |

- **Sixteen sums a thread is the fastest, on every model.** The time falls from 64 sums to 16 and
  rises again at 8 and 4. `[INFERENCE]` The shader keeps a tile's sums in registers, and upstream
  already rolls a loop of it for this driver alone; what the driver's compiler does with each
  shape was not looked at.
- **The dense products gain most**: gemma's q4_0 and the q8_0 of the other two took 24–43% less
  time an op.
  The routed experts gain where the shape is 1, 4, 4: Inkling's nvfp4 gate 15% (25.1 to 21.4 ms),
  Qwen4's q4_K 8%. For them the small tile was slower in all three shapes tried (Inkling
  2,368–4,407 ms on the largest ops), though an expert gets 32 rows of a batch on Inkling and 16
  on Qwen4.
- The upstream choice of the medium tile holds: with all three sizes on offer the products took
  53–94% longer.
- **No existing switch changed anything.** `GGML_VK_DISABLE_INTEGER_DOT_PRODUCT` and both
  `STREAM_K` switches left the times within 1%; `GGML_VK_DISABLE_F16` cost 59–73%. On attention,
  `GGML_VK_DISABLE_FA_FLIP`, `GGML_VK_FORCE_FA_FLIP`, `GGML_VK_FA_QTOK_FOLD_DISABLE` and
  `GGML_VK_FA_SPARSE_DISABLE` stayed within 3% (`results/perop/tiles.json`, the `fa-` entries).
- `test-backend-ops test -o MUL_MAT` and `-o MUL_MAT_ID` pass with the chosen shape.
- Against Metal's time for the same ops (§4.17) the dense products are now at about 2.2–3.0×,
  from 3.3–4.0×. `[INFERENCE]` from the two tables; Metal was not run again.
- A shape of `TM` 1, `TN` 1 ran in no time and is not a result. The first run of this
  instrument was stopped by a time limit while the large tile alone was being timed, and the
  kernel logged 206 GPU timeouts in that second (23:50:07) and recovered. That setting was not
  run again.

**The budget.** `lab/bench.py tune`, which writes the control block as the governor does, two
rounds a cell, before the tile change. Prompt t/s, clean / beside a scrolling Chrome; worst FPS
of both blocks; Chrome's late frames while scrolling:

| Budget | gemma | FPS | late % | Inkling | FPS | late % | Qwen4 | FPS | late % |
|---|---|---|---|---|---|---|---|---|---|
| 3 ms | 234.6 / 225.0 | 120 | 0.1 | 83.8 / 79.8 | 120 | 0.2 | 155.0 / 146.7 | 118 | 1.0 |
| 4 ms | 236.3 / 229.1 | 120 | 0.1 | 85.1 / 79.1 | 119 | 0.2 | 160.9 / 151.0 | 119 | 0.9 |
| 6 ms | 254.0 / 246.7 | 120 | 0.2 | 89.3 / 82.6 | 119 | 0.3 | 167.6 / 156.0 | 117 | 1.3 |
| 8 ms | 262.7 / 252.8 | 119 | 0.3 | 89.3 / 83.2 | 119 | 0.4 | 168.9 / 158.7 | 119 | 1.2 |
| 8 ms, second run | 265.2 / 255.0 | 119 | 0.3 | 90.4 / 85.0 | 120 | 0.3 | 170.6 / 163.7 | 118 | 1.3 |
| 12 ms | 267.7 / 258.1 | 119 | 0.2 | 90.6 / 84.4 | 119 | 0.5 | 172.7 / 164.3 | 118 | 1.1 |
| 16 ms | 273.2 / 262.4 | 119 | 0.3 | 90.5 / 84.1 | 119 | 0.5 | 171.9 / 161.8 | 117 | 2.5 |
| Pacing off | 266.1 / 261.8 | 112 | 2.5 | 93.0 / 86.4 | 111 | 3.0 | 173.3 / 163.1 | 105 | 5.7 |

- **8 ms is where the speed levels off**: 112%, 107% and 109% of the 3 ms prompt on the clean
  desktop, and 12 and 16 ms add 0–4% to that. The frame rate is the same from 3 to 16 ms, and
  Chrome's late frames stay at 0.1–1.3% up to 12 ms (2.5% on Qwen4 at 16 ms). With pacing off
  the frame rate falls to 105–112 FPS and the late frames go to 2.5–5.7%.
- §4.9 chose 3 ms against a prompt that was all on the GPU on the gcc build, with es2gears at
  114–121 FPS; that sweep stopped at 4 ms. Preemption was on then as now.
- **What 5 s windows and a late-frame share cannot show** is a single long frame. Frame times
  were not instrumented (§10).
- A prompt of 286 tokens on gemma takes 0.8 s, too short for either instrument: 339.6, 367.9
  and 363.2 t/s at 3 ms, 8 ms and off. At 8 ms fewer nodes count as heavy, so more of a short
  prompt goes unpaced (`patch/README.md`, Limits); what that does to frames was not measured.
- The idle budget stays 16 ms. It now adds 0–4% over the budget in use, where it added 15–16%
  over 3 ms (§4.13).

**Threads, and what else was tried on the hybrid setup.** After both changes above, two rounds,
clean desktop, the parity request; `-t 8` in every row but the two marked:

| Row | Inkling prompt | Inkling generation | Qwen4 prompt | Qwen4 generation |
|---|---|---|---|---|
| `-tb 8` (the default: as `-t`) | 99.9 | 7.4 | 200.4 | 15.9 |
| `-tb 6` | 108.9 | 7.3 | 213.4 | 15.8 |
| **`-tb 4`** | 110.3 | 7.9 | 214.0 | 16.5 |
| `-tb 3` | 110.3 | 8.3 | 212.9 | 16.0 |
| `-tb 2` | 109.6 | 8.3 | 211.1 | 16.2 |
| `-t 6` | 107.7 | 7.0 | 211.8 | 16.1 |
| `-t 7` | 102.9 | 7.2 | – | – |
| `--no-host` | 81.3 | 8.0 | 106.8 | 17.3 |
| `-b 4096 -ub 1024` | 64.1 | 8.0 | 158.8 | 15.8 |
| `-ub 512` | 52.8 | 8.1 | – | – |

- **Eight threads were too many while the GPU reads the prompt.** With 2 to 6 the prompt ran
  5–10% faster. The server used 6.5–6.9 cores through the request with eight and 4.9–5.1 with
  four. `[INFERENCE]` Threads waiting for the next CPU op spin, on cores the thread feeding the
  GPU and the desktop want. Four is half the performance cores, the middle of the flat part.
- Generation after a prompt read with 2 to 4 threads was 4–12% faster on Inkling (7.9–8.3 against
  7.4 t/s) and within 4% on Qwen4. `[INFERENCE]` A cooler CPU; temperatures were not recorded.
  Inkling's generation read 7.5 t/s in the first bench and 6.3–7.1 in the budget sweeps that
  followed it, 32 tokens a request there.
- `-ub 4096` is most of the hybrid prompt's speed: at 1,024 it lost 36% on Inkling and 21% on
  Qwen4. This is the part §4.16 had not separated from the offload.
- `--no-host` keeps the weights out of the GPU's host-visible memory. Generation gained 8–9%
  and the prompt lost 19–47%.
- **Inkling's generation depends on the context and on the GPU being there**, which is the 8.2
  against 12.0 t/s of §4.16. After a prompt of 603 tokens the same setup generated 9.7 t/s
  where it gives 7.4 after 3,393; with `--device none` it generated 12.8 t/s, and read the
  prompt at 38.0 t/s for 80.0. With ten threads, 6.4 t/s.
- gemma, all on the GPU, does not care: `-t 4`, `-t 8` and the default of 10 gave 330.5–331.2
  and 20.2–20.3 t/s. A larger `-ub` gave it no prompt speed (330.5 at 512, 334.4–335.2 above)
  and cost generation: 20.1, 19.7, 18.5 and 16.4 t/s at 512, 1,024, 2,048 and 4,096.

One run each; the tune rows are two rounds, the bench rows three. The MacBook Air with the tile
patch and the 8 ms budget: §4.19.

### 4.19 The MacBook Air again: the setup of 12-12 at 60 Hz

2026-12-13 00:43–01:30. The Air of §4.14, brought up to §4.18's setup by `install.sh` on 12-12:
the tile patch in the build, the 8 ms budget. Kernel, Mesa 26.2.8, Plasma 6.8.4 and Chromium 158
as in §4.14; AC power, `a3i-llama` stopped, nobody at the desktop. `lab/air.py` as in §4.14:
the same models, requests and bars, except that the paced and governor rows now take the shipped
8 ms budget instead of `gate2.py`'s 3 ms. Cells are clean desktop / Chromium scrolling, one run
each; FPS is the range of es2gears' 5 s windows.

gemma-4-E4B q4_0 (5.2 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 132.7 / 82.0 | 57–60 / 56–59 | 12.0 / 9.7 | 60 / 60 |
| straight, paced in both phases | 114.9 / 92.4 | 59–60 / 59–60 | 9.6 / 7.7 | 60 / 60 |
| governor | 109.1 / 92.1 | 59–60 / 59–60 | 10.4 / 8.6 | 60 / 60 |
| governor, streamed | 104.4 / 90.7 | 59–60 / 59–60 | 10.2 / 8.5 | 60 / 60 |

Qwen3.5-4B Q4_K_M (3.0 GB):

| Route | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS |
|---|---|---|---|---|
| straight, pacing off | 70.8 / 61.9 | 57–59 / 55–59 | 8.6 / 5.9 | 60 / 60 |
| straight, paced in both phases | 59.4 / 47.5 | 59–60 / 55–60 | 8.3 / 5.7 | 60 / 60 |
| governor | 60.1 / 52.4 | 59–60 / 56–60 | 9.1 / 6.3 | 60 / 60 |
| governor, streamed | 59.0 / 48.3 | 59–60 / 54–60 | 9.1 / 6.8 | 60 / 60 |

**Fail, 12 of 16 cells** (`results/air/gate2.json`). Every prompt cell and every Qwen cell
passed; the four gemma generation cells failed on speed, at 85–89% of the off row's.

- **gemma's prompt is faster, Qwen's is not.** Through the governor on the clean desktop, against
  §4.14: gemma 118% (109.1 against 92.8 t/s), Qwen 105% (60.1 against 57.4). Unpaced: gemma 120%,
  Qwen 99%. `[INFERENCE]` The tile patch: it is the only change to the unpaced path. On the M1 Max
  it gave gemma 125% and the K-quant models 108–116% (§4.18); Qwen3.5-4B is Q4_K_M too and gained
  nothing here. The tile patch alone was not run on the Air.
- **8 ms buys the Air little.** The governor's prompt runs at 82% (gemma) and 85% (Qwen) of the
  unpaced one on the clean desktop, against 84% and 81% at 3 ms (§4.14) and 96–99% on the M1 Max
  (§4.18).
- **Qwen's prompt beside Chromium cost frames in this run.** On the clean desktop the governor held
  59–60 FPS on both models, and beside Chromium on gemma. On Qwen beside Chromium every paced row
  fell to 54–56, where the unpaced prompt went to 55 and §4.14's 3 ms held 58–60. Chromium's frames
  more than 25 ms apart while the prompt was read: through the governor 0.6% (gemma) and 1.4%
  (Qwen), longest gap 50 and 68 ms; unpaced 2.7% and 2.6%, 83 and 85 ms; at 3 ms on 12-10,
  0–0.1% and 17–33 ms. Run side by side, 3 ms and 8 ms did not differ (next point).
- **3 ms and 8 ms in one sitting: the same frames, the same speed.** 12-13 10:09–10:20,
  `air.py budgets qwen` (`results/air/gate2-budgets.json`): one server, Chromium scrolling, the
  request of the table above with pacing off, the governor at 3 ms and at 8 ms taking turns, three
  rounds, begun cool (NVMe 27.9 °C, 57.9 at the end).

  | Route | Prompt t/s (rounds) | Prompt FPS, worst | Chromium >25 ms, longest gap | Generation t/s (median) |
  |---|---|---|---|---|
  | pacing off | 85.4, 81.4, 71.9 | 58.6, 57.8, 58.0 | 0.4–1.4%, 50–100 ms | 10.8 |
  | governor, 3 ms | 72.1, 68.1, 62.7 | 59.8, 59.6, 59.6 | 0–0.2%, 18–34 ms | 10.4 |
  | governor, 8 ms | 74.6, 67.9, 65.0 | 59.2, 59.8, 59.2 | 0.1–0.5%, 34–36 ms | 10.0 |

  The prompt at 8 ms was 103%, 100% and 104% of 3 ms round by round, though it ran after 3 ms on a
  warming machine; medians 84% (3 ms) and 83% (8 ms) of unpaced. Neither fell below 59 FPS, so the
  54–56 of the run above was not the budget. `[INFERENCE]` Heat: that run's Qwen block came after
  gemma's. The Air keeps 8 ms.
- **The gemma generation failures are the gate's order again.** The backend left all 512 and 192
  graphs of a generation unpaced in every governor cell. `air.py turns small` (01:13–01:30,
  `results/air/gate2-decode-turns.json`), beside Chromium, off and governor taking turns: off
  6.46, 7.02, 7.65 t/s, governor 6.27, 6.86, 7.66; medians 7.02 and 6.86 (98%), each pair within
  3%. Qwen's generation, 8.6–9.1 t/s clean against 10.1 on 12-10, went down with or without the
  governor.
- **Heat moves every number on the Air.** `sensors` shows no SoC temperature; NVMe and battery
  hotspot read 38.9 and 33.2 °C at the start, after an hour's rest, and 61.9 and 47.4 °C at the
  end. Two more runs that night, not used above: one begun straight after another run (22:06–22:41)
  read gemma's unpaced prompt at 86.9 t/s and its generation through the governor at 71% of
  unpaced, with es2gears down to 50 FPS unpaced and 53–55 on Qwen's paced prompts; one begun after
  30 minutes' rest (23:12–23:43, 41.9 / 36.4 °C, `results/air/2026-12-12-warm/`) read gemma at
  128.7 unpaced and 108.3 through the governor, and Qwen's prompt through the governor at 55 FPS
  clean and 53 beside Chromium, 12 of 16 cells passed. The first run of the night (21:37) took
  `parity.py`'s prompt corpus by mistake (`bench.py` swaps it in when imported) and was discarded.
- No GPU timeout and no OOM in the kernel log, 21:37–01:30 and 10:09–10:21.

Not run on the Air: the tile patch alone, `idle.py`.

### 4.20 The second macOS boot: the GPU's clock

2026-12-13, 16:31–21:14, the M1 Max under macOS 27.2.1 on AC power: the boot §11 planned, to find
out why Metal is still 1.4–2.6× as fast on the prompt. This section is the clock (`lab/metal.py
clock`, 16:31–16:39); §4.21 the Vulkan backend on Apple's drivers, §4.22 Metal's mechanisms, §4.23
context depth.

- **The boot.** 24 minutes after start, load average 3.2, media indexing at 10–12% of a core.
  Terminal, Finder and Safari had windows; Safari was not quit. Tern ran its daemon and tray
  without a window. Idle `frames` read 120.0 FPS with a largest gap of 8.3 ms in two windows of
  three (`results/metal/macos-preconditions.txt`). The model files were downloaded again and
  checked against `parity.FILES`.
- **Instruments.** `lab/macos/burn` is the Metal twin of `burn.comp` and `vkprobe load`: the same
  loop, 64 threads a group, 4,096 groups, a job committed and waited for. `lab/macos/gpufreq`
  reads IOReport without root: the share of the time in each performance state and the GPU's
  power, every 250 ms. `sudo powermetrics --samplers gpu_power -i 500`, which the plan named, ran
  beside a second pass at 21:05 (`clock-powermetrics.json`, `powermetrics-clock.txt`). Over 46
  spans the two agree: the mean clock within 4.8% (median 0.0%), the power within 0.9 W (median
  0.01 W), the share of time off within 0.005. That pass began 2 s after another job was killed
  and its first calibration is off (0.48 ms fixed), so its job times without `frames` are not used.
- **macOS runs the GPU from the same table as Asahi.** The `sgx` node lists 388.8, 486, 648,
  777.6, 972 and 1,296 MHz at 625–900 mV, with `gpu-perf-tgt-utilization` 85,
  `gpu-perf-base-pstate` 1 and `gpu-perf-boost-min-util` 90: the values the Asahi device tree
  has as `apple,perf-tgt-utilization`, `apple,perf-base-pstate` and `apple,perf-boost-min-util`.
  The rest of the controller's constants are in `macos-sgx-ioreg.txt`.

`burn`, calibrated as `run.calibrate` does it, alone / with `frames` beside it as es2gears was
beside vkprobe:

| | macOS | Asahi, four calibrations of 12-06 and 12-07 |
|---|---|---|
| µs an iteration | 0.649 / 0.662 | 0.74–0.80 |
| Fixed ms of a job, wall | 0.228 / 0.202 | 0.12–0.37 |
| The same by the GPU's own times (`gpuEndTime − gpuStartTime`) | 0.639 / 0.641 µs, 0.010 / 0.008 ms | – |
| A submission with nothing in it, p50 / p99 | 0.014 / 0.033 ms | – |

Jobs back to back, 10 s each, `frames` beside them: 0.5 ms, 2 ms and 8 ms jobs held 1,296 MHz for
99–100% of the time, at 16.9, 26.1 and 28.0 W of GPU power. The idle desktop was off for 88% of the
time and at 388.8 MHz for 11%, 0.07 W.

Jobs with an idle gap after each, 6 s a cell, `frames` beside them. Asahi's column is
`results/gaps.json` (12-06, before preemption, es2gears beside it). p50 of a job in ms:

| Job | Gap, ms | Asahi | macOS | macOS: mean clock while on, MHz | GPU power, W |
|---|---|---|---|---|---|
| 0.5 ms | 0.15 / 0.5 / 1 / 2 / 4 | 0.49 / 0.65 / 1.19 / 0.82 / 0.92 | 1.33 / 1.34 / 1.34 / 1.56 / 1.59 | 389 in every cell | 2.8 / 2.2 / 1.8 / 1.2 / 0.8 |
| 1 ms | 0.15 / 0.5 / 1 / 2 / 4 | 1.00 / 0.99 / 1.08 / 1.37 / 1.70 | 2.32 / 3.00 / 3.01 / 3.23 / 3.21 | 552 / 389 / 389 / 389 / 391 | 4.7 / 2.9 / 2.5 / 1.9 / 1.4 |
| 2 ms | 0.15 / 0.5 / 1 / 2 / 4 | 2.01 / 2.01 / 1.99 / 2.07 / 2.64 | 2.41 / 3.92 / 6.47 / 6.27 / 5.80 | 1,093 / 650 / 439 / 485 / 520 | 15.9 / 5.4 / 3.5 / 3.2 / 2.6 |

The Metal server on the parity request, clean desktop, two rounds:

| Model | Phase | t/s | Share of the time at 1,296 MHz | GPU power, W |
|---|---|---|---|---|
| gemma | prompt | 875.5 / 877.6 | 100% / 100% | 31.3 / 33.0 |
| gemma | generation | 57.4 / 55.5 | 97% / 80%, the rest at 972 | 26.3 / 24.8 |
| Qwen4 | prompt | 500.4 / 495.0 | 100% / 97% | 36.5 / 36.3 |
| Qwen4 | generation | 39.3 / 39.0 | 100% / 100% | 25.6 / 25.7 |

- **macOS reads a prompt and generates at the top clock.** That is the ceiling for any work on
  the operating point under Asahi (A1 of §11).
- **A calibrated job takes 12–23% longer under Asahi**, back to back, where both systems hold
  their clock: 0.74–0.80 against 0.649–0.662 µs an iteration. Under the 1.3× that §11 set for
  taking the clock first. `[INFERENCE]` At 972 MHz the job would take 33% longer, so Asahi's
  sustained clock is the top one or close to it, and the rest is the compiler; Asahi's clock
  itself was still not read.
- **With any gap between jobs macOS drops to the lowest clock.** A 0.5 ms job takes 1.3–1.6 ms
  from a gap of 0.15 ms on, with the GPU at 388.8 MHz; a 2 ms job takes 2.4–6.5 ms. Asahi on 12-06
  lost less to the same gaps: at most 2.4× on the 0.5 ms job, 1.7× on 1 ms and 1.3× on 2 ms,
  where macOS lost up to 3.1×, 3.2× and 3.3×. A load that waits between submissions pays more
  under macOS than it did under Asahi. `[INFERENCE]` The two systems hand the firmware's
  controller the same three values and do not get the same behaviour from it; why was not looked
  at, and Asahi's column is from before preemption.
- **Power tells the clock.** Back to back at 1,296 MHz the GPU draws 17–28 W, a prompt 31–37 W;
  at 388.8–650 MHz it draws 1–5 W. Under Asahi, where the frequency cannot be read,
  `macsmc_hwmon`'s system power during a prompt and during generation separates the two by a
  factor of five.
- **The fixed cost of a job is not the submission.** An empty command buffer takes 0.014 ms and
  the GPU's own time for a job has 0.01 ms fixed; the 0.20–0.23 ms of wall time is the round
  trip to a GPU that has work. Asahi's 0.12–0.37 ms is the same size (Q6).
- A GPU that waits for the CPU is clocked down as well: Metal leaves Inkling's attention to the
  CPU (§4.17), and its generation ran the GPU at a mean of 398–448 MHz (§4.22).

### 4.21 The Vulkan backend on Apple's drivers: MoltenVK and KosmicKrisp

2026-12-13, 16:40–21:05, the boot of §4.20. llama.cpp b13019 (7f6ead1) built under macOS with its
Vulkan backend and `lab/perop/tiles-env.patch` (`build-mvk`): the GLSL that runs under Asahi, on
two other drivers for the same GPU.

- **MoltenVK** 1.4.2 (Homebrew): SPIR-V through SPIRV-Cross to Metal's shading language, then
  Apple's compiler and driver.
- **KosmicKrisp** (Homebrew's Mesa 26.3.2): Mesa's Vulkan front end and NIR, as in Honeykrisp,
  with Metal as its back end.
- The backend reports the same of both: subgroup size 32, fp16, no bf16, no integer dot
  product, no cooperative matrix. It gives `VK_VENDOR_ID_APPLE` the medium matmul tile
  only, as it does Honeykrisp; the tile patch and upstream's loop roll are keyed to Honeykrisp
  and do not apply.
- Per op as §4.17 (`PEROP_BACKEND=mvk` or `kk`, `results/perop/macos-mvk.json`, `macos-kk.json`;
  `table.md` has the four columns). Server rows as §4.15's request, clean desktop, two rounds
  (`lab/metal.py mvk`, `results/metal/mvk.json`).
- Installing Mesa put KosmicKrisp before MoltenVK in the Vulkan loader's list, and `llama-server`
  then spread a model over both devices. The runs made that way (19:24–19:44 and a first pass of
  the depth rungs) were discarded; the scripts now name the driver (`metal.ICD`).

The server on the parity request, prompt t/s / generation t/s. Asahi's columns are §4.15's stock
row and the bench of 12-12 (§4.18); Metal is this boot's row beside MoltenVK's:

| Model | Asahi, stock | Asahi, a3i as shipped | MoltenVK | KosmicKrisp | Metal |
|---|---|---|---|---|---|
| gemma | 268.3 / 19.4 | 331.2 / 20.2 | 489.4 / 19.7 | 119.2 / 32.4 | 878.8 / 54.2 |
| Inkling | 72.6 / 7.3 | 110.3 / 7.6 | 91.8 / 6.7 | 20.1 / 11.5 | 155.8 / 6.2 |
| Qwen4 | 132.0 / 17.1 | 213.9 / 16.0 | 191.7 / 14.1 | 57.8 / 22.1 | 497.3 / 39.2 |

- Rounds agreed within 2.5%. The GPU was at 1,296 MHz for the whole of every prompt and every
  generation on both Vulkan drivers.
- Worst `frames` window during the prompt: MoltenVK 108 FPS on gemma (largest gap 41.7 ms) and 120
  on the other two; KosmicKrisp 92, 103 and 104 FPS; Metal 120.
- `footprint` of the server: 6,095, 18,432 and 34,816 MB on MoltenVK against 459, 1,267 and 580 MB
  on Metal. The Vulkan backend copies the weights into buffers of its own; Metal maps the file.

Sum of the ops alone, ms a batch of 512 tokens / ms a token (Honeykrisp and Metal from §4.17):

| Model | Honeykrisp | MoltenVK | KosmicKrisp | Metal |
|---|---|---|---|---|
| gemma | 1,973.2 / 49.8 | 1,143.2 / 73.0 | 4,264.1 / 29.2 | 617.4 / 16.2 |
| Inkling | 5,244.1 / 138.5 | 3,920.7 / 236.6 | 17,488.9 / 83.3 | 2,114.4 / 48.5 |
| Qwen4 | 2,703.6 / 65.8 | 1,834.3 / 127.8 | 5,581.6 / 46.5 | 940.0 / 34.3 |

The ops that carry a prompt batch, ms (in brackets, against Metal):

| Model, op | Honeykrisp | MoltenVK | KosmicKrisp | Metal |
|---|---|---|---|---|
| gemma, MUL_MAT q4_0 | 1,343.2 (3.3) | 723.1 (1.8) | 3,335.8 (8.3) | 404.2 |
| gemma, FLASH_ATTN_EXT | 558.6 (3.0) | 317.2 (1.7) | 709.5 (3.8) | 186.7 |
| Inkling, MUL_MAT_ID nvfp4 | 1,596.7 (2.2) | 1,062.0 (1.5) | 5,588.9 (7.7) | 728.7 |
| Inkling, MUL_MAT f32 | 1,058.4 (2.0) | 968.4 (1.8) | 7,485.1 (13.9) | 539.5 |
| Inkling, MUL_MAT q8_0 | 900.9 (4.0) | 436.4 (2.0) | 1,999.5 (9.0) | 222.5 |
| Inkling, FLASH_ATTN_EXT | 928.4 (6.7) | 363.8 (2.6) | 1,209.5 (8.8) | 137.8 |
| Qwen4, MUL_MAT q8_0 | 1,341.6 (3.9) | 657.1 (1.9) | 3,106.1 (9.0) | 343.9 |
| Qwen4, MUL_MAT_ID q4_K, q5_K, q6_K | 572.2 (2.4) | 366.3 (1.5) | 1,385.0 (5.7) | 242.9 |
| Qwen4, FLASH_ATTN_EXT | 298.0 (1.7) | 143.3 (0.8) | 458.2 (2.6) | 174.0 |
| Qwen4, GATED_DELTA_NET | 212.0 (3.4) | 282.1 (4.5) | 159.9 (2.5) | 62.8 |

The matrix products under other tile shapes (`tiles.py`, the ops and settings of §4.18), ms a batch;
in brackets against the first row of its pair:

| Setting | Honeykrisp: gemma / Inkling / Qwen4 | MoltenVK |
|---|---|---|
| As it is, every op of 1% or more | 1,319.1 / 3,659.3 / 1,952.3 | 701.3 / 2,482.2 / 1,044.0 |
| The shipped shape: eight warps, 16 sums a thread | 883.7 (67%) / 2,962.0 (81%) / 1,469.8 (75%) | 594.1 (85%) / 1,789.1 (72%) / 887.7 (85%) |
| As it is, the ops of 10% or more | 1,031.6 / 2,046.5 / 1,179.5 | 571.0 / 1,273.1 / 618.3 |
| Two warps, 64 sums | 1,833.9 / 3,195.6 / 2,068.9 | 645.6 (113%) / 7,595.5 (597%) / 733.8 (119%) |
| Four warps, `WMITER` 1 | 1,340.4 / 2,426.4 / 1,484.5 | 658.8 (115%) / 1,450.7 (114%) / 748.8 (121%) |
| The shipped shape | 695.4 (67%) / 1,751.6 (86%) / 866.6 (73%) | 479.3 (84%) / 1,049.1 (82%) / 516.6 (84%) |
| Sixteen warps, 8 sums | 1,197.9 / 2,563.1 / 1,075.2 | 548.8 (96%) / 1,115.7 (88%) / 580.4 (94%) |

- **The prompt's gap is in the shaders and in the driver, in about equal parts (Q2).** On
  Apple's compiler and driver the Vulkan shaders read the prompt at 1.3–1.8× Asahi stock's speed
  and at 39–59% of Metal's. Op by op, MoltenVK takes 1.5–2.0× Metal's time in the matrix
  products and 1.7–2.6× in gemma's and Inkling's attention. Honeykrisp takes 1.5–2.1× MoltenVK's
  time in the matrix products (1.1× in Inkling's f32 product) and 1.8–2.6× in attention. The plan
  had two readings, MoltenVK within 1.3× of Metal or within 1.3× of Honeykrisp, and it is within
  1.3× of neither. A2 and A3 of §11 both stand, each bounded by about 1.5–2×.
- **Sixteen sums a thread is the fastest shape under Apple's compiler as well**, by 15–28% on
  every op and 16–18% on the largest. It is not a Honeykrisp quirk; upstream gives MoltenVK the
  same medium tile, so the shape is a change for both drivers. With it on both, Honeykrisp takes
  1.5–1.7× MoltenVK's time in the matrix products (883.7 against 594.1, 2,962.0 against 1,789.1,
  1,469.8 against 887.7 ms): that is what is left to the driver, the compiler and the clock, and
  §4.20 puts 1.12–1.23× of it on a loop that leaves a compiler nothing to do.
- **On Qwen4's attention the Vulkan shader is already faster than Metal's kernel** (143.3 against
  174.0 ms on MoltenVK), and Honeykrisp is 2.1× behind MoltenVK there.
- **Generation's gap is not in the shaders alone: the driver decides it.** With the same shaders,
  the same GPU and the same clock, MoltenVK generates at 19.7, 6.7 and 14.1 t/s, KosmicKrisp at
  32.4, 11.5 and 22.1, and Honeykrisp at 19.4, 7.3 and 17.1. KosmicKrisp's token is 29.2, 83.3 and
  46.5 ms of ops where Honeykrisp's is 49.8, 138.5 and 65.8: Mesa's own front end, on Apple's back
  end, runs a token's ops in 0.59–0.71× Honeykrisp's time (gemma's 302 RMS_NORM in 1.9 against
  5.5 ms, its 363 MUL in 1.6 against 3.0 ms, its attention in 3.5 against 12.2 ms). Metal
  is another 1.4–1.8× ahead of KosmicKrisp. `[INFERENCE]` Which of Honeykrisp's back end, the
  kernel's submission path and the clock under a load of small submissions holds that 1.4–1.7×
  was not separated; §4.20's power reading is the way to rule the clock in or out (A0).
- **MoltenVK is no measure of a small op.** Alone, an op of a few microseconds costs it 3–9× what
  it costs Honeykrisp (gemma's MUL 10.6 against 3.0 ms a token), so its token sums overstate the
  server (73.0 ms against the 50.8 ms measured). On the prompt its sum is the server's within 9%
  on gemma.
- **KosmicKrisp is no measure of a large one.** Its matrix products take 3.8–7.7× MoltenVK's time
  and its prompt is the slowest row on every model, at 92–104 FPS. Its sums are the server on
  gemma: 120.1 against 119.2 t/s and 34.2 against 32.4. `tiles.py` on it was stopped unfinished.
- Inkling generates fastest on KosmicKrisp of every row here and in §4.15 but Splash's: 11.5 t/s,
  against Metal's 6.2 with its attention on the CPU.
- One run of each. The Honeykrisp columns are Asahi's of 12-11 and 12-12.

### 4.22 Metal with one mechanism off at a time

2026-12-13, 17:19–17:57, the boot of §4.20 (`lab/metal.py ablate`, `results/metal/ablate.json`).
The parity request on `build-metal`, clean desktop, two rounds a cell, each switch of the backend
in a server of its own. The backend's defaults on this GPU: simdgroup reduction and matrix
multiply on, bfloat on, shared buffers and residency sets on, the tensor API off ("disabled for
pre-M5 and pre-A19 devices"). Prompt t/s / generation t/s, with the share of the first row:

| Switch | gemma | Inkling | Qwen4 |
|---|---|---|---|
| As it is | 874.1 / 55.5 | 156.9 / 6.3 | 496.1 / 38.7 |
| `GGML_METAL_FUSION_DISABLE` | 869.9 (100%) / 53.6 (96%) | 155.1 (99%) / 6.0 (95%) | 485.5 (98%) / 32.5 (84%) |
| `GGML_METAL_CONCURRENCY_DISABLE` | 872.2 (100%) / 53.2 (96%) | 156.0 (99%) / 6.2 (98%) | 491.2 (99%) / 35.6 (92%) |
| `GGML_METAL_GRAPH_OPTIMIZE_DISABLE` | 774.5 (89%) / 46.3 (83%) | 157.0 (100%) / 6.2 (98%) | 492.6 (99%) / 37.2 (96%) |
| `GGML_METAL_TENSOR_ENABLE` | 734.1 (84%) / 53.7 (97%) | 122.4 (78%) / 6.3 (100%) | 386.5 (78%) / 39.1 (101%) |
| `GGML_METAL_BF16_DISABLE` | 870.9 (100%) / 54.3 (98%) | 155.8 (99%) / 5.1 (81%) | 477.4 (96%) / 18.6 (48%) |
| `GGML_METAL_SHARED_BUFFERS_DISABLE` | 844.0 (97%) / 47.4 (85%) | 152.3 (97%) / 4.2 (66%) | 496.3 (100%) / 34.4 (89%) |
| `GGML_METAL_NO_RESIDENCY` | 861.3 (99%) / 55.3 (100%) | 155.1 (99%) / 6.2 (98%) | 478.3 (96%) / 39.0 (101%) |

- Rounds agreed within 2%, except gemma's prompt without shared buffers (820.0 and 868.0) and its
  generation, which spread by up to 13% (50.1–57.2 with the tensor API). `frames` held 118–120 FPS
  in every cell.
- **No mechanism carries Metal's prompt (Q3).** Fusion, concurrent encoding, bfloat, shared
  buffers and residency sets each cost it 0–4% when off. Graph optimisation is worth 11% on gemma
  and nothing on the other two. So Metal's prompt speed is its kernels, and §4.21 says how much
  of it they are. The tensor API, off by default here, costs 16–22% when on.
- **Generation has four mechanisms worth 4–17% each**: graph optimisation on gemma (17%), fusion
  on Qwen4 (16%), shared buffers (11–15%, 34% on Inkling), concurrent encoding (4–8%). Together
  they are well short of Metal's 2.3–2.9× over Vulkan on a token.
- With graph optimisation off the GPU's mean clock on gemma fell to 1,145 MHz through the prompt
  and 999 MHz through generation, from 1,296 and 1,235. The ablation does not separate the
  change in clock from the change in order (§4.43).
- Without bfloat Qwen4 generated at 48% with 4.1 cores of CPU busy and the GPU at 725 MHz.
  `[INFERENCE]` Its bf16 products fall to the CPU; not looked at.
- **Fusions that fire** (`GGML_METAL_FUSION_DEBUG=1`, one request, `fusion-stats.txt`): on gemma
  only RMS_NORM+MUL and RMS_NORM+MUL+ADD. On Qwen4, per graph: 154 RMS_NORM+MUL, 60 RMS_NORM+SCALE,
  about 40 router selections (SOFT_MAX to DIV) and 40 MoE output reductions (MUL with
  seven ADDs, counted twice in the log, §4.44), 30 GATED_DELTA_NET+CPY, 30 SSM_CONV with
  its activation, 11 triple ADDs.
- Inkling's generation is its attention on the CPU (5.3 cores, §4.17) and moves with nothing but
  the two switches that add CPU work.

### 4.23 Context depth on Metal, and on its Vulkan backend

2026-12-13, 17:57–20:05, the boot of §4.20. Every row before this one was at 8,192 tokens of
context. Here the server has `-c 65536` and one slot; the prompt is the first 8,000, 16,000, 32,000
or 60,000 tokens of `lab/macos/corpus-long.txt`, sent as token ids with the prompt cache off, and
64 tokens are generated (`lab/metal.py depth`, `results/metal/depth.json`). gemma and Qwen4;
Inkling's attention is on the CPU under Metal. Clean desktop, two rounds, which agreed within 3.3%.

- The corpus is `corpus.txt` followed by the tracked `*.md` of this repository at 9fb98f2, 241,571
  bytes, frozen so that Asahi reads the same tokens.
- A context of 65,536 alone costs Metal nothing: the parity request read 873.4 / 55.4 t/s there
  against 874.1 / 55.5 at 8,192 (`ctx.json`).
- Time to the first token is the server's prompt time. A stream's first byte is not: the server
  pings a silent stream after 30 s.

| Model | Prompt tokens | Metal, f16 cache: prompt t/s | generation t/s | first token, s | worst FPS, largest gap | Metal, `q8_0` cache: prompt / generation t/s | MoltenVK, f16: prompt / generation t/s | worst FPS, largest gap |
|---|---|---|---|---|---|---|---|---|
| gemma | 8,000 | 840.7 | 56.7 | 9.5 | 119, 17 ms | 838.3 / 41.0 | 478.0 / 19.6 | 105, 50 ms |
| | 16,000 | 650.0 | 52.5 | 24.6 | 118, 29 ms | | | |
| | 32,000 | 445.1 | 46.8 | 71.9 | 115, 58 ms | 443.4 / 28.7 | 283.3 / 17.9 | 77, 142 ms |
| | 60,000 | 286.5 | 38.4 | 209.5 | 109, 100 ms | | | |
| Qwen4 | 8,000 | 452.9 | 38.9 | 17.7 | 120, 8 ms | 433.0 / 38.5 | 175.9 / 13.8 | 119, 17 ms |
| | 16,000 | 427.2 | 38.2 | 37.5 | 120, 8 ms | | | |
| | 32,000 | 411.6 | 36.9 | 77.7 | 120, 8 ms | 400.3 / 37.0 | 136.1 / 13.4 | 112, 33 ms |
| | 60,000 | 404.1 | 35.0 | 148.5 | 120, 17 ms | | | |

Attention alone with a longer cache (`perop.py depth`: §4.17's FLASH_ATTN_EXT ops with 8,192 to
65,536 cells, windowed layers left at their window; `results/perop/depth.md`), ms a batch of 512
tokens / ms a token:

| Model | Backend | 8,192 cells | 16,384 | 32,768 | 65,536 |
|---|---|---|---|---|---|
| gemma | Metal | 349.0 / 2.2 | 670.4 / 3.7 | 1,312.6 / 6.4 | 2,593.8 / 11.8 |
| | MoltenVK | 577.1 / 4.3 | 1,059.7 / 6.1 | 2,051.6 / 9.3 | 4,034.8 / 15.7 |
| Inkling | Metal | 230.0 / 2.3 | 363.3 / 3.5 | 639.6 / 5.9 | 1,216.9 / 10.4 |
| | MoltenVK | 587.6 / 6.8 | 917.7 / 9.0 | 1,573.1 / 13.2 | 2,947.1 / 21.5 |
| Qwen4 | Metal | 217.2 / 0.9 | 226.4 / 1.1 | 228.9 / 1.4 | 242.6 / 1.9 |
| | MoltenVK | 674.4 / 2.3 | 1,378.6 / 2.4 | 2,764.5 / 2.5 | 5,705.8 / 2.7 |

- **On gemma the prompt at depth is attention (Q4).** From 8,000 to 60,000 tokens Metal's prompt
  falls to 34% and its generation to 68%. Attention alone is 349 ms a batch at 8,192 cells and
  2,594 ms at 65,536, where the whole batch of §4.17 was 617 ms at 3,840, 404 ms of it matrix
  products. Past about 10,000 cells attention is the first op class of gemma's batch, and A3's
  order follows the context a model is used at.
- **Qwen4 hardly slows**: 89% of the prompt speed and 90% of the generation speed at 60,000
  tokens. Its attention carries a sparse hint (`n_kv_max` 2,051: no query looks at more cells),
  and Metal's kernel gathers only those, at any batch width (`ggml-metal-ops.cpp`). The Vulkan
  backend has a sparse path too, from twice the hint's cells on (`ggml-vulkan.cpp`). Alone, with
  `test-backend-ops`' random mask, its batch time grew in step with the cache (674 to 5,706 ms)
  where its token time and Metal's stayed flat. The server, with real masks, lost 23% of its
  prompt speed from 8,000 to 32,000 tokens on MoltenVK where Metal lost 9%. `[INFERENCE]` The
  Vulkan path gathers less well on a batch; what it does with a real mask at depth was not taken
  apart.
- **The Vulkan backend holds its share of Metal's speed at depth, and costs the desktop frames
  there even under macOS.** MoltenVK read 57% and 64% of Metal's prompt speed on gemma at 8,000
  and 32,000 tokens, 39% and 33% on Qwen4. Its worst `frames` window on gemma was 105 FPS at 8,000
  tokens and 77 FPS at 32,000, with a largest gap of 142 ms between frames: one attention
  dispatch over 32,768 cells is long enough to hold up Apple's compositor. Metal itself fell to
  109 FPS and gaps of 100 ms at 60,000. Under Asahi this is what the pace patch cuts up (§4.8);
  whether its cut holds at this depth is A0's ladder.
- **A `q8_0` cache costs gemma's generation 28–39% on Metal and Qwen4's nothing (Q5).** The
  prompt is unchanged on gemma and 3–4% slower on Qwen4.
  `footprint` of the server after load: 841 against 1,360 MB on gemma and 1,244 against 1,989 MB
  on Qwen4; the highest reading over the ladder was 1,197 against 2,486 MB and 1,854 against
  3,700 MB, with the `q8_0` ladder ending at 32,000 tokens. At 8,192 the same servers read 462
  and 580 MB. By §11's bar of 95% of the speed it passes on Qwen4 and fails on gemma, on Metal's
  kernels, and the memory it saves is 0.5–1.8 GB of a 64 GB machine. The Vulkan backend's own
  `q8_0` attention under Asahi is in §4.45–§4.47.
- GPU power through the prompt fell with depth on gemma, 32.4 W at 8,000 tokens to 21.2 W at
  60,000, at 1,296 MHz throughout.
- Not run: Splash at depth; KosmicKrisp at depth; MoltenVK at 16,000 and 60,000 tokens.

### 4.24 Back under Asahi: the GPU's clock by power, with the desktop in use

2026-12-13, 21:46–22:16, the M1 Max under Asahi (kernel `7.3.4-dpalt6`, Mesa 26.2.8, preemption on),
AC power, battery at 80% and not charging, 23 minutes after boot. A0's first item of §11.3:
`lab/bench.py clock`, which is `metal.py clock` (§4.20) with `vkprobe load` for `burn` and the
machine's power for the clock it cannot read.

- **The instrument.** `run.Power` samples `macsmc_hwmon`'s four power readings every 250 ms; the SMC
  renews them about once a second. `Total System Power` is the machine, display included.
  `[INFERENCE]` `Heatpipe Power` is what the SoC puts into the heatpipe, CPU and GPU together: it
  moved by the same watts as the total under every load here, from a base of 16–24 W. The tables
  give it above its idle reading of the same block.
- **The desktop was in use throughout**, by its owner: Firefox, a terminal, a second agent session
  from 21:59. That is what a3i is for, so the run was not put off. `bench.py` now writes the cores
  at work beside the load into every row: 0.2–0.8 here. The idle heatpipe reading moved between
  16.1 and 24.1 W from block to block with nothing of the lab's running, so a difference from idle
  carries about ±4 W.
- Two passes. The first (21:46–22:01, `results/bench/clock-first-pass/`) was made before the cores
  were recorded; its vkprobe rows agree with the second's (22:03–22:16), which the tables quote.

`vkprobe load`, calibrated as `run.calibrate` does it, alone / with es2gears beside it. macOS is §4.20:

| | Asahi, 12-13 | macOS |
|---|---|---|
| µs an iteration | 0.778 / 0.823 (first pass 0.810 / 0.827) | 0.649 / 0.662 |
| Fixed ms of a job, wall | 0.133 / 0.159 (0.207 / 0.108) | 0.228 / 0.202 |
| Jobs of 0.5, 2 and 8 ms back to back: power above idle, W | heatpipe 24.1, 26.7, 29.4 / 21.0, 27.7, 28.8 | GPU 16.9, 26.1, 28.0, at 1,296 MHz |

Jobs with an idle gap after each, 10 s a cell, alone. p50 of a job in ms, and the power above idle:

| Job | Gap, ms | Asahi 12-13, preemption on | Asahi 12-06 | macOS | Asahi: heatpipe above idle, W | macOS: GPU, W |
|---|---|---|---|---|---|---|
| 0.5 ms | 0.15 / 0.5 / 1 / 2 / 4 | 0.53 / 0.63 / 0.72 / 0.89 / 0.91 | 0.49 / 0.65 / 1.19 / 0.82 / 0.92 | 1.33 / 1.34 / 1.34 / 1.56 / 1.59 | 17.8 / 11.4 / 7.7 / 4.5 / 3.8 | 2.8 / 2.2 / 1.8 / 1.2 / 0.8 |
| 1 ms | 0.15 / 0.5 / 1 / 2 / 4 | 1.06 / 1.07 / 1.23 / 1.37 / 1.48 | 1.00 / 0.99 / 1.08 / 1.37 / 1.70 | 2.32 / 3.00 / 3.01 / 3.23 / 3.21 | 23.6 / 19.7 / 15.4 / 9.7 / 9.4 | 4.7 / 2.9 / 2.5 / 1.9 / 1.4 |
| 2 ms | 0.15 / 0.5 / 1 / 2 / 4 | 2.20 / 2.19 / 2.11 / 2.23 / 2.35 | 2.01 / 2.01 / 1.99 / 2.07 / 2.64 | 2.41 / 3.92 / 6.47 / 6.27 / 5.80 | 28.4 / 27.9 / 22.2 / 20.2 / 14.1 | 15.9 / 5.4 / 3.5 / 3.2 / 2.6 |

The installed setup on the parity request (`results/bench/clock-<model>.json`, the control block
written directly at 8 ms, two rounds, which agreed within 0.3% on the prompt):

| Model | Phase | t/s | Share of the bench of 12-12 | Worst FPS | Heatpipe above the loaded server's idle, W | macOS on Metal: GPU, W |
|---|---|---|---|---|---|---|
| gemma | prompt | 284.4 / 284.7 | 86% | 113 | 33.1 / 30.7 | 31.3 / 33.0 |
| gemma | generation | 16.7 / 16.7 | 83% | 119 | 24.7 / 25.4 | 26.3 / 24.8 |
| Qwen4, hybrid | prompt | 192.1 / 192.6 | 90% | 109 | 39.7 / 40.8, four batch threads with it | 36.5 / 36.3 |
| Qwen4, hybrid | generation, on the CPU | 16.1 / 14.8 | 97% | 110 | 30.9 / 30.6 | – |

- **Under Asahi the GPU reads a prompt and generates at the top clock, or close to it (Q1, A1).**
  gemma's prompt puts 31–33 W into the heatpipe above idle and its generation 25 W, with 0.6 of a
  core of CPU in it; under macOS the GPU alone draws 31–33 W and 25–26 W for the same two phases
  at 1,296 MHz, and 1–5 W at 388.8–650 MHz. Back-to-back jobs draw 24–29 W where macOS's draw
  17–28 W. Generation's thousands of small submissions do not let the clock fall. A1 is closed
  for both phases: there is no operating point to win, and the token Honeykrisp loses to
  KosmicKrisp (§4.21) is the driver's and the kernel's, not the clock's.
- **Asahi keeps the clock up through a gap, and pays for it in watts.** A 2 ms job with 4 ms idle
  after it takes 2.35 ms and 14.1 W above idle; under macOS it takes 5.80 ms at 2.6 W. With
  preemption on, a job loses what it lost on 12-06: at most 1.8× on the 0.5 ms job, 1.5× on 1 ms
  and 1.2× on 2 ms, against 3.1–3.3× under macOS. A paced load is faster for it. `[INFERENCE]`
  On battery the same load costs three to four times macOS's energy a job (93 against 26 mJ for
  that cell, the CPU's share in Asahi's reading); no run was made on battery.
- A calibrated job takes 18–27% longer than under macOS, 0.778–0.827 against 0.649–0.662 µs an
  iteration, as on 12-06 and 12-07 (0.74–0.80). At the same clock, that is the compiler and the
  driver (A2).
- **With the owner at work on the desktop the installed setup read gemma at 86% of its prompt speed
  and 83% of its generation speed**, against the quiet desktop of 12-12 (331.2 and 20.2 t/s), at
  113 FPS in the worst window of the prompt where 12-12 had 120; Qwen4 at 90% and 97%, at
  109–110 FPS. The server's own CPU share fell with it (gemma 0.62 of a core against 0.73) and
  0.4–0.5 of a core was at work beside it, so the CPU was not what it waited for. `[INFERENCE]`
  The desktop's own clients took GPU time from a LOW queue, as the two WebGPU pages of §4.12 did.
- **In the first pass Qwen4's generation, which is on the CPU, fell to 2.5 and 4.7 t/s** (16.0 on
  12-12), with 4.3 and 3.6 cores in the server instead of 5.1, and its prompt to 153.7 and 102.1
  t/s at 88–109 FPS; gemma read 281.6 and 263.3 t/s, then 16.5 and 12.8. A terminal, browser tabs
  and the second agent session were started in those minutes. What took the cores was not
  recorded; that pass is why the cores are recorded now. Eight threads on eight performance
  cores leave none for the desktop, and the hybrid setup's generation is the phase that showed it.
- es2gears beside back-to-back jobs on vkprobe's MEDIUM queue: 120 FPS at 0.5 ms, 106–108 at 2 ms,
  69 at 8 ms, one window each; §4.5's finding, with the owner's clients on screen as well.
- No GPU timeout in the kernel log. One run of each pass; the first pass's Qwen4 rows differ by
  up to 1.9× between rounds.

### 4.25 Switches of b13019 not tried before, two shapes, and a hung dispatch

2026-12-13, 22:16–23:30, the boot of §4.24, the owner at work on the desktop for most of it.
`lab/bench.py tune` with the setup as shipped and one change at a time (`a0-*` in
`results/bench/tune-<model>.json`, `tune-a0.log`): two rounds, the control block written directly
at 8 ms, the shipped setup run first and last for each model. Prompt t/s / generation t/s:

| Variant | gemma | Qwen4 | Inkling |
|---|---|---|---|
| As shipped, first / last | 329.3 / 20.0, 323.8 / 19.9 | 183.2 / 11.0, 175.6 / 14.5 | 91.7 / 5.5, 97.6 / 6.4 |
| `GGML_VK_DISABLE_FUSION` | 324.3 / 18.6 | 171.8 / 14.6 | 80.1 / 5.5 |
| `GGML_VK_DISABLE_GRAPH_OPTIMIZE` | 329.6 / 19.8 | 170.9 / 14.2 | 77.6 / 5.0 |
| `-ngl -1 --cpu-moe -t 8` | – | 111.8 / 7.2 | 60.1 / 3.4 |
| the same with `--moe-cache-mib 8192` | – | 108.4 / 9.4 | did not load |
| the same with `-b 4096 -ub 4096 -tb 4` and batches of 512 or more on the GPU | – | 177.9 / 8.3 | 97.5 / 4.5 |
| `-ngl -1`, all on the GPU | – | 105.9 / 10.8 | – |
| all on the GPU, `GGML_VK_DISABLE_FUSION` | – | 107.9 / 10.1 | – |
| all on the GPU, `GGML_VK_DISABLE_GRAPH_OPTIMIZE` | – | 109.7 / 11.1 | – |

- **gemma's rows were taken on a quiet desktop and are the bench of 12-12 again**: 329.3 and
  323.8 t/s against 331.2, 20.0 and 19.9 against 20.2, 120 FPS in every window, 0.3–0.7 cores at
  work beside the server, 14–16 W in the heatpipe before a request. Qwen4's and Inkling's were
  taken with the owner at work: 18–35 W before a request, 104–120 FPS, and the shipped setup
  itself between 175.6 and 183.2 t/s on Qwen4's prompt (213.9 on 12-12) and between 11.0 and
  14.5 on its generation; on Inkling between 91.7 and 97.6, and 5.5 and 6.4. On those two models
  a difference under 6% of the prompt or 25% of the generation is inside what the desktop did to
  the control.
- **Nothing here is faster than the setup as shipped.** `--cpu-moe` generates at 50–65% of the
  hybrid setup's last control on Qwen4 in each of its three forms, and at 53–82% on Inkling. It
  reads the prompt at about 60–65% unless the batches go to the GPU as they do in the hybrid
  setup, where it is level. With the cache Inkling's server asked for a compute buffer of 7.1 GB
  and Honeykrisp's heap had none (the lab's servers run without the unit's `HK_SYSMEM`).
- **The Vulkan backend's fusion is worth 7% of gemma's generation; its graph optimisation is
  worth nothing that shows.** gemma's prompt without either lies between the two controls. On
  Qwen4 all on the GPU, fusion is 6% of the generation and graph optimisation nothing. Metal's
  own were worth 4% and 17% of gemma's generation and 16% and 4% of Qwen4's (§4.22).
  §4.43 compares the two orders directly: Vulkan already groups the independent projections.
  Inkling's prompt without either switch read 80.1 and 77.6 t/s against 91.7–97.6, with the
  desktop in use and two GPU timeouts in the second.
- **With the desktop in use Qwen4 generates faster on the CPU than on the GPU**: 14.5 t/s hybrid
  against 10.8 all on the GPU in the same hour. On the quiet desktop of §4.15 the paced server
  on the GPU generated 16.7 t/s, and 16.5 beside the scripted Chrome; the hybrid setup 16.0 on
  12-12. `[INFERENCE]` The owner's own use cost the GPU's generation a third where the scripted
  Chrome cost it 1%; the two rows are days and budgets apart. gemma's GPU generation read 83% of
  its quiet speed beside the same use (§4.24). The hybrid setup's CPU generation fell further
  only where cores were taken from it: 9.1 t/s in the one round with 1.6 cores at work beside
  the server, 2.5–4.7 in §4.24's first pass.
- **Three GPU timeouts as a server ended**: one at 22:53:32 and two at 23:01:13, each within two
  seconds of an Inkling hybrid server's last log line, in 21 server lifetimes. The last round
  before the two read 93 FPS in both phases. §10 has the kill in the middle of a dispatch as a
  reported cause; these servers had answered their last request.

Then two shapes with the new overrides of `lab/perop/tiles-env.patch` (`tiles.py`, the ops of 10% or
more, `results/perop/tiles.json`, `tiles-a0.log`; 23:15), each checked against the CPU backend
first (`tiles.py test`). ms a batch of 512 tokens, in brackets against the base of the same run:

| Setting | gemma | Inkling | Qwen4 |
|---|---|---|---|
| As it is, before / after | 1,091.0 / 1,108.8 | 2,215.9 / 2,217.2 | 1,279.7 / 1,277.7 |
| The shipped shape: eight warps of 16 × 32 on a 64 × 64 block | 783.3 (72%) | 1,944.3 (88%) | 961.2 (75%) |
| Metal's shape: four warps of 32 × 16 on a 64 × 32 block, 16 sums a thread | 974.3 (89%) | 2,370.9 (107%) | 1,071.7 (84%) |
| Attention as it is | 560.5 | 940.4 | 314.2 |
| Attention, 16 rows a block | 570.8 (102%) | 974.9 (104%) | 315.2 (100%) |

- **Metal's block is slower than the shipped shape on every model**, by 11–24%. Sixteen sums a
  thread is not the whole of it: eight warps on the square block do better than four on the
  half block. The bases read 6–9% over 12-12's (1,031.6, 2,046.5, 1,179.5), with the desktop in
  use.
- **A third attention shape did not come back.** `GGML_VK_FA_ROW_SPLIT=4` with
  `GGML_VK_FA_BLOCK_ROWS=16`, timed without the test that the two rows above had, gave no answer
  from about 23:17 until the shell's limit killed it at 23:30:00. The kernel then logged 1,147 GPU
  halts and recoveries within two seconds. KWin, plasmashell and Firefox kept running; es2gears
  read 112 FPS and a vkprobe job 0.90 ms afterwards. The owner was at the machine. Whether the
  shader was hung or very slow was not found out, and what the desktop was like in those 13
  minutes was not measured. `tiles.py` now stops a setting that has not answered in 300 s and
  does not try it on the next model; a new attention shape goes through `test` first, one
  variable at a time.
- The ladder's first rung, as a trial of `bench.py`'s depth mode (23:34, `depth-8k` in
  `tune-small.json`): gemma as shipped at a context of 65,536 read a prompt of 8,000 tokens at
  270.3 t/s (262.1 and 278.6) and generated at 16.8, with 110 FPS in the worst window of the
  prompt, 29.6 s to the first token and the desktop in use. Metal's rung is 840.7 and 56.7,
  MoltenVK's 478.0 and 19.6 (§4.23). The ladder itself has not been run.
- One run of each row.

### 4.26 The depth ladder under Asahi: speed, frames and memory to 60,000 tokens

2026-12-14, 00:00–05:15, the boot of §4.24 (2 h 37 min old at the start, with §4.25's 1,147 GPU
halts behind it), AC power, the owner asleep and the desktop left alone, sleep and screen locking
held off. A0's second item of §11.3: `lab/bench.py depth`, which is §4.23's ladder on the installed
setup. A `tune` with the control block written directly at 8 ms: the parity request at a context
of 8,192 and of 65,536, then prompts of 8,000 to 60,000 tokens of `corpus-long.txt` at 65,536 with
64 tokens generated, the prompt cache off, two rounds, clean and beside the scrolling Chrome
(`results/bench/depth-<model>.json`, `depth.log`). A model at a time, each under a cap: gemma
00:00–01:16, Qwen4 01:16–02:46, Inkling 02:47–05:14. Qwen4's cap of 90 minutes stopped it in the
last request of its Chrome block, whose 60,000 rung has one round.

Clean / beside Chrome, the median of the rounds. The worst FPS is of the 5 s windows while the
prompt is read, clean block, first round / second:

| Model | Prompt tokens | Prompt t/s | Generation t/s | First token, s | Worst FPS, clean: first / second round | Worst FPS beside Chrome | Share of Metal's prompt, generation (§4.23) |
|---|---|---|---|---|---|---|---|
| gemma | 8,000 | 299.1 / 237.6 | 19.3 / 14.2 | 26.7 | 115 / 116 | 113 | 36%, 34% |
| | 16,000 | 228.5 / 182.6 | 14.4 / 12.0 | 70.5 | 96 / 109 | 97 | 35%, 27% |
| | 32,000 | 152.7 / 134.9 | 10.9 / 9.4 | 213.5 | 66 / – | 52 | 34%, 23% |
| | 60,000 | 102.0 / 98.0 | 7.8 / 7.0 | 596.0 | 41 / – | 27 | 36%, 20% |
| Qwen4, hybrid | 8,000 | 150.1 / 163.6 | 13.2 / 12.7 | 53.3 | 85 / 106 | 109 | 33%, 34% |
| | 16,000 | 125.6 / 130.1 | 13.8 / 13.6 | 127.4 | 62 / 105 | 106 | 29%, 36% |
| | 32,000 | 101.8 / 99.7 | 13.0 / 12.9 | 315.3 | 50 / 106 | 108 | 25%, 35% |
| | 60,000 | 77.5 / 68.3 | 13.0 / 13.2 | 778.5 | 34 / 106 | 109 | 19%, 37% |
| Inkling, hybrid | 8,000 | 93.6 / 90.9 | 5.1 / 5.0 | 85.5 | 103 / 112 | 112 | – |
| | 16,000 | 84.0 / 79.7 | 4.5 / 4.2 | 190.6 | 86 / 112 | 111 | – |
| | 32,000 | 70.6 / 65.0 | 3.5 / 3.3 | 454.0 | 37 / 109 | 109 | – |
| | 60,000 | 54.3 / 46.4 | 2.3 / 2.3 | 1,108.9 | 12 / 85 | 100 | – |

The parity request on the same servers, clean, at a context of 8,192 / 65,536: gemma 242.5 and
14.3 / 303.1 and 19.8 t/s, Qwen4 163.4 and 13.5 / 168.9 and 14.8, Inkling 100.8 and 6.9 / 100.7
and 6.8.

- **A context of 65,536 costs nothing by itself.** The parity request read as fast at 65,536 as at
  8,192 on Qwen4 and Inkling. gemma's row at 8,192 was the night's first and its slowest, 242.5
  against 303.1 t/s, taken while a session was still at work on the desktop; the order and the
  desktop were not separated.
- **Every model slows with depth.** From 8,000 to 60,000 tokens gemma reads at 34% of its speed
  and generates at 40%; Qwen4 at 52% and 98%; Inkling at 58% and 45%. gemma keeps 34–36% of
  Metal's prompt speed at every rung and loses its generation's share, 34% to 20%. Qwen4 loses
  the prompt's share, 33% to 19%, where Metal's sparse attention hardly slows (§4.23), and keeps
  its generation. A first token after 60,000 tokens takes 10, 13 and 18.5 minutes.
- **Inkling's generation on the CPU falls with the context**: 6.8 t/s after the parity prompt of
  3,393 tokens, 5.1 after 8,000 and 2.3 after 60,000. Qwen4's, on the CPU as well, stays at
  13 t/s. §4.18 had this at two depths, 9.7 and 7.4 t/s.
- **gemma, all on the GPU, loses the frame rate at depth, in every pass**: 96–109 FPS in the worst
  window at 16,000 tokens, 52–66 at 32,000 and 27–41 at 60,000, with 17.6% and 27.6% of Chrome's
  frames late. At 60,000 tokens 88 of 105 clean windows were under 100 FPS. The budget is 8 ms
  and the pace patch cuts a heavy dispatch by its flops (§7); `[INFERENCE]` attention over tens of
  thousands of cells is not cut to it. MoltenVK held 77 FPS at 32,000 with one dispatch of 142 ms
  (§4.23). The next boot held 118–120 FPS to 60,000 tokens with attention cut no better (§4.29):
  the loss was this boot's.
- **The hybrid models lose it only the first time a server goes to a depth.** In the first clean
  round Qwen4 read 85, 62, 50 and 34 FPS in the worst window and Inkling 103, 86, 37 and 12, with
  about half the windows of a rung under 100 FPS (Qwen4 4 of 11, 14 of 24, 35 of 59, 74 of 143):
  about the part of each prompt that lies deeper than any before it on that server. The second
  round and both rounds beside Chrome held 100–113 FPS at every rung but Inkling's second at
  60,000 (85, 10 of 235 windows under 100), and at 32,000 and 60,000 tokens read 6–20% slower
  than the first. The server's
  resident memory grew from pass to pass (Qwen4 12.7 to 15.3 GB, Inkling 3.4 to 8.2).
  `[INFERENCE]` Memory touched or allocated for the first time, on the CPU side or in the driver,
  holds the GPU's queue; what it is was not looked for. An agent's context grows past its own
  depth in every turn, so this pass is the one its user sees. §4.29 looked: it is attention,
  which the pacer cuts in two parts wherever its shape is new.
- **Memory is not the limit at 65,536.** gemma's server stayed under 4.3 GB resident with 40 GB
  of the machine's memory available, Inkling's under 8.2 GB with 13.3 GB, Qwen4's under 15.3 GB
  with 7.9 GB at the lowest, from 50 GB before each server. Nothing was killed for want of memory.
- **The night's level is under 12-12's.** The parity request read 163–169 t/s on Qwen4 and 101 on
  Inkling where the bench of 12-12 has 213.9 and 110.3, gemma 303 for 331, and 3–13% of Chrome's
  frames were late at that request where 12-12 had 0.2–1.1%, on a desktop nobody was using. Not
  explained: the halts of 23:30 and five hours of load without a pause are both in this boot.
  The rungs stand against each other, not against §4.18. The next boot read 12-12's speed again
  (§4.28).
- Two GPU timeouts at 02:52:53, as Inkling's first server ended (§4.25 has three such); none in
  the other five servers' lifetimes. es2gears gave 2 and 0 windows in gemma's second clean round
  at 32,000 and 60,000 tokens, so that round has no frame rate there. Power through the prompt
  fell with depth on gemma, 70 to 54 W for the machine, as its GPU's did under macOS.
- One run; two rounds a cell but for the one named.

### 4.27 Threads with cores taken, and the GPU's share of a hybrid prompt

2026-12-14, 05:16–05:44, the same boot, straight after the ladder, the owner asleep. `bench.py
tune` has a third block, `load`: the clean desktop with two processes spinning beside the server
at the priority of any other program (`BENCH_BLOCKS=clean,load`; 2.4–2.5 cores at work beside the
server in it, 0.4–0.5 in the clean block). The shipped setup, `-t 8 -tb 4`, against `-t 6 -tb 4`,
two rounds (`thr-*` in `results/bench/tune-<model>.json`, `tune-threads.log`). Prompt t/s /
generation t/s:

| | Qwen4, clean | Qwen4, two cores taken | Inkling, clean | Inkling, two cores taken |
|---|---|---|---|---|
| `-t 8` (shipped) | 160.4 / 12.1 | 138.8 / 8.7 | 84.4 / 5.4 | 67.7 / 3.5 |
| `-t 6` | 164.7 / 14.7 | 146.8 / 11.2 | 84.6 / 5.9 | 69.1 / 4.5 |
| `-t 6` against `-t 8` | 103% / 121% | 106% / 129% | 100% / 109% | 102% / 129% |

- **With two cores taken, six threads generate 29% faster than eight on both models**, and read
  the prompt 2–6% faster. Eight threads lost 28% (Qwen4) and 35% (Inkling) of their clean
  generation to the two processes; six lost 24%.
- **On the clean desktop six threads cost nothing**: the prompt is level, and generation read 109%
  and 121%. Qwen4's 12.1 t/s with eight was this server's first block; the same setup gave 13.5,
  14.8 and 14.3 elsewhere in the night, so the clean gain on Qwen4 is inside the night's scatter.
  On 12-12, on a quiet desktop, `-t 6` read 16.1 against 16.5 t/s and 7.0 against 7.9 (§4.18).
- The frame rate was the same in both: 104–108 FPS clean and 94–103 with the cores taken while the
  prompt is read, 104–118 in generation. The server used 4.7–5.1 cores through the request with
  eight threads and 3.8–4.0 with six.
- **What to ship: a thread for each performance core less two for a hybrid model, `-tb` as it is.**
  Not shipped from this run: §11.4 asks for `bench.py run` on a quiet desktop first, and this boot
  reads under 12-12's level (§4.26). §4.28 is that run, and it shipped. The owner's own use cost
  more than two spinning processes do: 2.5 to 9.1 t/s on Qwen4 (§4.24, §4.25) against 8.7 here.
  Fewer threads than six, and `--poll`, were not tried.
- One run, two rounds.

**The hybrid batch from inside** (05:38–05:44, `prof` in the same files, `tune-prof.log`).
`GGML_VK_PERF_LOGGER=1` aborts the patched server in the hybrid setup at its first request:
`GGML_ASSERT(ctx->compute_ctx.expired())` where the logger starts a graph (`ggml-vulkan.cpp:16577`);
the unpatched build was not tried.
The pace patch's own count stands in: `busy_us`, submission to completion of every paced
submission, over the warm-up and one request, which read the same prompt.

| | Prompt, s | GPU busy for one prompt, s | Share |
|---|---|---|---|
| Qwen4, 3,046 tokens in one batch | 18.5 | 13.9 | 75% |
| Inkling, 3,393 tokens | 39.6 | 28.3 | 72% |

- **The GPU is at work for about three quarters of a hybrid prompt.** `[INFERENCE]` Half of the
  two prompts' count is taken for one. A matrix product or an attention made faster by a factor
  moves these prompts by three quarters of what it moves gemma's; the other quarter is the CPU's
  ops, the copies between the two and the waits, and was not split. `GGML_SCHED_DEBUG=2` printed
  no splits at the server's log level.
- One request each.

### 4.28 Six threads through the bench, on a fresh boot

2026-12-14, 09:19–09:37, three minutes after a reboot (no GPU halt in the kernel log before the
run or after it), AC power, the desktop left alone by its owner for the 17 minutes, the screen
lock held off with `kde-inhibit` (`results/bench/2026-12-14-preconditions.txt`). `bench.py run
2026-12-14`: the setup of 12-12 with `-t 6` in place of `-t 8` for the two hybrid models, gemma
as shipped and so the boot's measure against 12-12. Three rounds; 0.15–0.45 cores at work beside
the server. Prompt t/s / generation t/s, and their share of 12-12's (§4.18):

| | Clean | Against 12-12 | Beside a scrolling Chrome | Against 12-12 | Worst FPS, clean / Chrome | Chrome's frames late, prompt / generation |
|---|---|---|---|---|---|---|
| gemma, as shipped | 329.8 / 20.1 | 100% / 100% | 309.0 / 18.9 | 98% / 97% | 120 / 120 | 0.3% / 0.0% |
| Inkling, `-t 6` | 111.1 / 7.6 | 101% / 100% | 103.7 / 7.1 | 97% / 100% | 119 / 119 | 0.4% / 0.2% |
| Qwen4, `-t 6` | 214.4 / 15.6 | 100% / 98% | 200.3 / 15.6 | 98% / 100% | 118 / 118 | 1.1% / 0.3% |

- **Six threads cost nothing on a quiet desktop.** Both hybrid models read the prompt and
  generate at 97–101% of what eight gave on 12-12, at the same frames. Beside Chrome the prompt
  is 2–3% under 12-12 on all three models, gemma with them, whose setup did not change: that is
  the day and not the threads.
- Inkling's 7.0 against 7.9 t/s with six threads in §4.18's `tune` did not come back: three
  rounds read 7.5–7.7 here, and 7.5–7.7 with eight on 12-12.
- **The boot of 12-13 was what read slow in §4.26 and §4.27.** On a desktop left alone that boot
  gave 303 t/s on gemma, 163–169 on Qwen4 and 101 on Inkling at this request; this one gives
  329.8, 214.4 and 111.1, and Chrome's late frames are back at 0.3–1.1% from 3–13%. Which of that
  boot's 1,147 halts (§4.25) and its hours of load did it was not separated. `[INFERENCE]` After a
  storm of GPU halts a reboot is worth more than a run. The rows of §4.24–§4.27 stand against
  each other within that boot.
- **Shipped**: `systemd/a3i-presets` gives a hybrid model `-t` of the performance cores less two
  where there are six or more, and `-tb` of half the performance cores as before: `-t 6 -tb 4`
  here. What it gains is §4.27's, with cores taken: generation 29% faster, the prompt 2–6%; this
  run has no such block. A machine with four performance cores keeps `-t 4`: `[INFERENCE]` two
  threads would cost it more than they free, and none was measured.
- One run, three rounds.

### 4.29 Frames at depth on a fresh boot, and what attention submits

2026-12-14, 09:48–12:47, the boot of §4.28, AC power, the desktop in its owner's use beside the
runs (0.14–0.48 cores at work beside the server). `bench.py tune` with the control block at 8 ms,
`-c 65536`, prompts of `corpus-long.txt`, 64 tokens generated, one pass on a new server unless it
says otherwise (`trace-*`, `boot2-*`, `base-*`, `par-*`, `est-*`, `ctl-*`, `probe-*`, `rounds-*`
in `results/bench/tune-<model>.json`; `tune-depth-trace.log`; the servers' logs
`gate1-<model>-tune-<name>.log`). The pace patch's lab build is `lab/llama-pace-dev`
(`lab/pace/attention-rounds.patch`). Its trace, `GGML_VK_PACE_TRACE_US`, logs every paced
submission that took that long or longer, with what was in it; the `boot2-*` rows are that build
with nothing but the trace changed.

**The shipped setup at depth, against §4.26's boot.**

| | Prompt t/s | Worst FPS | Windows under 110 FPS | Chrome's frames late | §4.26: t/s, worst FPS |
|---|---|---|---|---|---|
| gemma, 60,000 tokens, clean | 124.9 | 118 | 0 of 95 | – | 102.0, 41 |
| gemma, 32,000, clean, two passes | 188.1, 163.1 | 120 | 0 of 72 | – | 152.7, 66 |
| gemma, 32,000, beside Chrome | 177.6 | 120 | 0 | 0.2% | 134.9, 52, 17.6% late |
| Inkling, 32,000, clean, first pass | 80.1 | 100 | 5 of 79 | – | 70.6, 37 |
| Qwen4, 32,000, clean, first pass | 123.9 | 96 | 14 of 51 | – | 101.8, 50 |
| Qwen4, 32,000, beside Chrome, first pass | 117.8 | 82 | 19 of 53 | 7.1% | – |

- **gemma's loss of frames at depth was §4.26's boot.** On this one it holds 118–120 FPS to
  60,000 tokens, and Chrome has 0.2% of its frames late at 32,000. It also reads 22% faster at
  60,000 tokens than on that boot, as the parity request reads faster (§4.28).
- **The hybrid models do lose frames on a first pass**, on this boot too: Qwen4 96 FPS clean and
  82 beside Chrome with 7.1% of Chrome's frames late (1.2% at the parity request the same hour),
  Inkling 100.
- **At depth the pacer does not hold attention to the budget.** Submissions of 16 ms and more at a
  budget of 8 ms, from the trace:

  | | Submissions of 16 ms and more | Their time, of the prompt's | Longest |
  |---|---|---|---|
  | gemma, 60,000 | 3,173 | 345 s of 480 | 692 ms |
  | Inkling, 32,000 | 1,972 | 116 s of 399 | 1,928 ms |
  | Qwen4, 32,000 | 1,498 | 81 s of 258 | 1,326 ms |

  All but 1 to 11 s of that is attention's main dispatch. The pacer learns how far a dispatch may
  be cut by its shape, starting at two parts and doubling while the parts outlast the budget
  (`vk_pace_dispatch_cost`). The cache's length is part of attention's shape and grows with
  every batch, so every batch starts at two. gemma at 60,000 tokens runs the four attentions of a
  batch that see the whole cache as 2 parts of 0.63 s, 4 of 0.32, 8 of 0.17 and 16 of 0.09; the
  next batch begins at two again. The estimate is not at fault: 646 ms estimated, 623–667
  measured. A second pass over the same prompt has the shapes, which is §4.26's first pass
  against its later ones.
- So on a boot in order the kernel's compute preemption carries gemma through submissions of
  0.6 s at 118–120 FPS, and does not carry the hybrid models through 1.3–1.9 s. `[INFERENCE]` On
  §4.26's boot, after 1,147 GPU halts, it carried neither: the submissions are the same on both.

**What a part of a dispatch costs.** The first change carried the number of parts over from one
shape to the next. It ran away: gemma's attention ended in 4,096 parts of one workgroup, 8–20 ms
each, the prompt at 18.6 t/s at 32,000 tokens; stopped after 31 minutes by writing a budget of 0
and stopping the unit, with no GPU timeout. A probe then cut the first dispatch of every shape in
parts of rising size (`probe-*`; median ms a part):

| Workgroups in the part | 8 | 16 | 32 | 48 | 64 | 96 | 128 | 192 | 256 | 384 | 512 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| gemma, 21,000–32,000 tokens, 20 dispatches of 4,096 | 11.0 | 10.3 | 10.5 | 10.6 | 11.3 | 21.7 | 22.4 | 32.0 | 44.3 | 63.0 | 83.5 |
| gemma, to 11,000 tokens, 15 dispatches | 3.1 | 2.9 | 2.8 | 3.0 | 3.0 | 5.6 | 5.8 | 8.7 | 12.1 | 16.8 | 22.3 |
| Qwen4, 11,000–16,000 tokens, one dispatch of 65,536 | – | 2.5 | 2.2 | 2.5 | 1.2 | 4.3 | 3.7 | 6.4 | 8.5 | 11.2 | 13.4 |

- **The GPU runs 64 workgroups at a time**, in attention at both head sizes: a part of 8 takes
  as long as one of 64, one of 96 as long as one of 128. Call it a round. A part that is not a
  whole number of rounds wastes what is missing, and a part cannot be shorter than a round.
- A round of gemma's attention is 3 ms to 11,000 tokens, 10.5 ms at 21,000–32,000 and 25 ms at
  60,000: the cache is split in 16 pieces a workgroup whatever its length (`vk_pace_max_ksplit`),
  so past about 20,000 tokens no part of it fits a budget of 8 ms. Qwen4's is 2.1 ms at 16,000.
- Two changes between, not kept: parts by the estimate with a floor of 128 workgroups (`est-*`;
  Qwen4 at 32,000 beside Chrome 103.1 t/s, 113 FPS, 2.5% late), and the workgroups of a part
  steered by what the parts took, with a part made larger where the whole dispatch came out 15%
  slower (`ctl-16k`). The second settled at 430 workgroups and parts of 13–44 ms on gemma: at a
  few rounds a part, a part that is not whole rounds costs more than 15%.

**Attention in rounds** (`lab/pace/attention-rounds.patch`). A long attention dispatch is cut in
whole rounds along its longest dimension, with nothing learned by shape: the first part is one
round, and what a round took says how many of them the next part has room for in the budget. The
round is found once in a server, by parts of 1, 1, 2, 2, 3, 3, … columns until both of a size
take longer than those before it. `test-backend-ops test -o FLASH_ATTN_EXT` passes with every
node paced at 50 µs (6,036 cases). A first pass each, against the shipped rows above:

| | Shipped: t/s, worst FPS, windows under 110 | In rounds | Speed against shipped | Longest attention submission: shipped, in rounds |
|---|---|---|---|---|
| gemma, 16,000, clean | 264, 120, 0 | 251.9, 120, 0 | 95% | –, 20 ms |
| gemma, 60,000, clean | 124.9, 118, 0 of 95 | 116.8, 118, 0 of 102 | 94% | 692 ms, 38 ms |
| Inkling, 32,000, clean | 80.1, 100, 5 of 79 | 72.8, 111, 0 of 87 | 91% | 1,928 ms, 117 ms |
| Qwen4, 32,000, beside Chrome | 117.8, 82, 19 of 53, 7.1% late | 105.2, 113, 0 of 60, 2.6% late | 89% | 1,326 ms, 48 ms |

gemma's shipped row at 16,000 is from the log of the 60,000 run (60.6 s to there), and Qwen4's
longest shipped submission from its clean pass.

- **The hybrid models keep their frames on a first pass**: no window under 110 FPS where there
  were 5 and 19, and Chrome's late frames 2.6% from 7.1%. Submissions of 16 ms and more fall
  from 81–116 s of a prompt to 11–18 s.
- **It costs 5–11% of the prompt's speed at depth**, and on gemma it buys no frame on this boot.
  `[INFERENCE]` What a submission costs by itself: a part of one round took 2.2–2.5 ms on Qwen4
  where a round inside a long part takes 1.7.
- At the parity request, beside Chrome, two rounds, with the build that cut by the estimate:
  gemma 313.3 to 308.7 t/s, Inkling 103.3 to 103.5, Qwen4 200.4 to 200.8, Chrome's late frames
  0.3, 0.3 and 1.2% to 0.1, 0.2 and 1.1%. The build in rounds was not run at it.
- **Not shipped** in this form; §4.30 is the round measured without the probe's faults, and what
  shipped. Open in it:
  - The probe measures in columns of the dispatch. Inkling has 24 workgroups a column and the
    probe gave it a round of 48: its parts are three quarters of a round. And columns do not cost
    the same: on Qwen4 the probe's flat size read 0.27 ms, `[INFERENCE]` on columns whose cache
    cells are the batch's own and masked, and came to 64 all the same. A round that is the
    GPU's, known by its name or measured where the cost is even, would need no such probe.
  - Past 20,000 tokens a round of gemma's attention outlasts the budget, 25 ms at 60,000. A
    finer split of the cache there would shorten it; not done.
  - The idle budget of 16 ms, a second pass, and `bench.py run` were not run with it.
- Two GPU timeouts at 11:22:02.9, as Qwen4's request ended on the build that cut by the estimate
  (`est-32k-scroll`; halt count 2). None in the other 21 servers of the session, and the shipped
  setup read 313.3, 103.3 and 200.4 t/s at the parity request beside Chrome afterwards, the
  morning's 309.0, 103.7 and 200.3.
- gemma at 16,000 tokens has 804 submissions of 12.7 ms with no paced dispatch in them, 10.7 s of
  a prompt of 61 s, on the shipped cut and in rounds alike: the wait for nodes submitted unwaited
  between the attention layers. Not looked into.
- One run each, with the desktop in use.

### 4.30 What a round is, the round measured on the same workgroups, and attention in rounds shipped

2026-12-14, 15:55–17:07, the boot of §4.28 and §4.29 (up since 09:15), the desktop in its
owner's use beside the runs (0.13–0.31 cores at work beside the server). The owner's word on
§4.29's price: 5–11% of the prompt at depth is acceptable. `run.py round`
(`results/round.json`, `round.log`); `bench.py tune` as in §4.29, the lab build with
`GGML_VK_PACE_TRACE_US=16000` (`cal-*` in `results/bench/tune-<model>.json`,
`tune-rounds-cal.log`, the servers' logs `gate1-<model>-tune-cal-*.log`).

**What a round is.** §4.29 asked for a round that is the GPU's, known by its name or measured
where the cost is even. `vkprobe round` submits one dispatch of 1, 2, 3, … workgroups, each the
same work (`round.comp`: 50,000 iterations an invocation, 1.9 ms), and takes the shortest of four
runs of each. Workgroups that ran in the time of one, and what followed:

| Local size, shared memory a workgroup | In the time of one | After that |
|---|---|---|
| 16, none; 32, none | 272, all that were tried | – |
| 64, none | 161 | 10–11% more at each of 162, 168 and 228 |
| 128, none; 2 KiB | 66 | 8–17% more at each of 67, 97, 103, 133, 163, 193 |
| 128, 8 KiB | 66 | as without to 192, half as long again from 193 |
| 256, none | 6 | 16–30% more at each of 7, 37, 67, 97, 103 |
| 128, 12 KiB | 66 (102 within 30%) | twice the time from 103 to 198 |
| 128, 16 KiB | 66 (96 within 15%) | twice from 97 to 192, three times from 193 |
| 128, 24 KiB | 36 | whole steps: two rounds to 96, three to 132, four to 164, five to 199 |
| 128, 48 KiB | 6 | whole steps: a round more after each of 6, 36, 66, 96, 102, 132, 162, 192, 198 |

- **There is no round of the GPU.** It takes a dispatch's workgroups in groups that end at 6,
  36, 66 and 96 and then repeat every 96, and how many groups run at a time depends on the
  shader: with little shared memory a further group costs 8–17% of the time, with 12 KiB or more
  a workgroup the groups wait for each other and the time goes up in whole steps, one group at a
  time at 48 KiB, two at 24 KiB. `[INFERENCE]` Attention's 64 is three groups, 66: its shader
  stages its blocks in shared memory, and its parts of 64 took one round and of 96 two (§4.29).
- The steps lie at the same numbers of workgroups whether the dispatch is a row or a grid of
  3, 8 or 24 rows (24 KiB): a round counts workgroups, not columns.
- So the round cannot be read off another shader or the device's name, and is measured on the
  attention pipeline itself, each pipeline for itself.

**The round measured on the same workgroups.** §4.29's probe took its parts one after another
along the dispatch and compared them, which has two faults: columns do not cost the same (where
a query sees nothing of a piece of the cache the workgroup is over at once), and a size was a
number of whole columns (Inkling's 24 workgroups a column gave 48). And it waited for a dispatch
whose estimate promised a round of 1 ms, on an estimate that was 14 times too low on Inkling:
parts cut by that estimate took 100–117 ms. `ggml_vk_pace_probe_round` instead:

- runs parts of 1, 2, 3, … cells that all begin at the same cell, so each holds the workgroups
  of the one before; an attention workgroup writes what it computes from its inputs and nothing
  else, so the same workgroups can be run again, and of two runs of the same part the shorter is
  the one nothing else on the GPU got in the way of. A part that seems to need a second round is
  run up to eight times before it counts;
- takes a cell of eight workgroups or fewer, a strip of the columns, so the round comes out in
  workgroups whatever a column holds;
- scans two or three times, each from another cell near the end of the dispatch, where the
  queries see all of the cache, and takes the middle result;
- is tried at every long attention dispatch until the first part of one cell takes 1 ms: two
  short submissions while it does not.

It found 64 on all three models: 3.8–4.3 s into gemma's servers (three servers), 74 s into
Qwen4's, 138 s into Inkling's.

**The cut.** As §4.29's, with three changes. Where a column is not a whole share of a round the
dispatch is cut in strips whose cells are: Inkling's 24 workgroups a column make three strips of
eight, and eight columns of a strip are a round. A part has at most twice the rounds of the part
before it, since that one may have been of workgroups with nothing to do. And a pipeline whose
round is not known yet is cut in columns steered the same way, from a quarter of what its
estimate allows.

`test-backend-ops test -o FLASH_ATTN_EXT` against the CPU backend, every node paced at 50 µs:
passed with the round measured at every long attention dispatch (`GGML_VK_PACE_PROBE_MIN_US=0`),
and with the round set to 6 and to 100 workgroups, which no column is a share of (6,034 of 6,034
cases in each of those two).

**First passes at depth**, a new server each, against §4.29's rows:

| | Shipped that morning: t/s, worst FPS, windows under 110 | §4.29's build | This build | Speed against shipped | Attention submissions of 16 ms and more, and the longest: §4.29's build, this |
|---|---|---|---|---|---|
| gemma, 16,000, clean | 264, 120, 0 | 251.9, 120, 0 | 249.9, 120, 0 | 95% | 9, 20 ms; 5, 18 ms |
| gemma, 60,000, clean | 124.9, 118, 0 of 95 | 116.8, 118, 0 of 102 | 116.4, 117, 0 of 102 | 93% | 10,977, 38 ms; 11,123, 39 ms |
| Inkling, 32,000, clean | 80.1, 100, 5 of 79 | 72.8, 111, 0 of 87 | 75.6, 112, 0 of 84 | 94% | 178, 117 ms; 31, 23 ms |
| Qwen4, 32,000, beside Chrome | 117.8, 82, 19 of 53, 7.1% late | 105.2, 113, 0 of 60, 2.6% late | 103.5, 113, 0 of 61, 2.6% late | 88% | 295, 48 ms; 20, 23 ms |

And what §4.29 had not run, on gemma at 32,000 tokens, clean, one server, the two budgets taking
turns over two rounds:

| | Prompt t/s, first and second pass | Worst FPS | Windows under 110 | Attention submissions of 16 ms and more, longest |
|---|---|---|---|---|
| Shipped that morning (§4.29) | 188.1, 163.1 | 120 | 0 of 72 | – |
| 8 ms | 176.6, 176.5 | 119 | 0 of 71 | 35, 27 ms |
| 16 ms, the idle budget | 179.9, 180.5 | 116 | 0 of 69 | 127, 28 ms |

- **Inkling's round is 64, and it read 4% faster than with §4.29's 48**, one run each: 94% of the
  shipped cut's speed, from 91%. Its longest attention submission is 23 ms, from 117, and Qwen4's 23,
  from 48: what the estimate and a part of idle workgroups cost before.
- **A second pass reads as the first**, 176.6 and 176.5 t/s, where the shipped cut read 188.1
  and 163.1: nothing is learned by shape, so there is nothing a first pass lacks.
- **The idle budget holds**: 2% faster than 8 ms, 116 FPS in the worst window.
- **Past about 20,000 tokens a round of gemma's attention still outlasts the budget**: 11,123
  submissions of 16–39 ms at 60,000 tokens, 229 s of a prompt of 515 s, at 117 FPS on this boot.
  The cache is split in 16 pieces a workgroup whatever its length; a finer split there is not
  done.
- No GPU timeout in the session.

**Shipped** in `patch/ggml-vulkan-pace.patch` on the owner's word, 17:07, without `bench.py run`
and gate 2, which §11.3 had before it: the owner called them redundant. So the parity request,
which is 3,000 to 6,400 tokens, has no row with this build; §4.29's two rounds of it beside
Chrome with the build that cut by the estimate read within 1.5% of shipped. One request through
the installed services afterwards: gemma, 3,229 tokens at 382.4 t/s under the idle budget.

- One run each, with the desktop in use. The parity request, a context past 32,000 tokens on
  the hybrid models, and a boot like §4.26's were not run with it.

### 4.31 Qwen4: fewer passes are not proportionally faster passes

2026-12-16 23:45 into 12-17, AC power, ten minutes into a boot that began at 23:35, on Fedora's
Mesa 26.3.2, installed at 18:19 that evening (`preconditions.txt` has `uptime`'s "42 days", which
counts from the clock the machine booted with; §4.48). `lab/spec.py`, `lab/results/spec/`.
Shipped hybrid split, LOW, 8 ms HEAVY_GRAPHS written directly as in `bench.py tune`, a single
8,192-token slot. b13019 with the three shipped patches and `lab/spec/timing.patch`, no other
model for MTP. One run, two rounds per cell. Small counting request first. Then the parity
prompt, cache off, greedy, 3,046 tokens in and 192 out. Unlike `bench.py` the sampler here is
explicitly greedy so token IDs can be compared. The first token comes from prefill. A pass
is an actual generation call to the target, including a replay or a call with no proposal.

| Draft | Accepted / proposed, first clean round | Passes | Tokens/pass | Clean t/s, both rounds | Clean wall s, both rounds | Beside Chrome t/s | Chrome late during prompt |
|---|---|---|---|---|---|---|---|
| Off | – | 191 | 1.00 | 11.94 / 13.71 | 35.39 / 32.22 | 15.67 / 15.26 | 7.9 / 7.3% |
| MTP 1 | 88 / 102 | 103 | 1.85 | 14.26 / 14.33 | 32.43 / 32.26 | 13.83 / 13.85 | 8.6 / 9.2% |
| MTP 2 | 115 / 151 | 76 | 2.51 | 13.78 / 13.69 | 32.93 / 32.82 | 14.16 / 13.72 | 8.3 / 8.4% |

- **Where the time went.** First Chrome round: off, 12.14 s in the target (64 ms/pass).
  MTP 1, 12.43 s (121 ms/pass) plus 0.82 s proposing and 0.50 s processing the target
  batches in the draft. MTP 2, 11.72 s (154 ms/pass) plus 1.18 and 0.55 s. Generation including
  sampling and bookkeeping: 12.19, 13.81, 13.49 s. Prompt processing in the draft alone added
  another 0.78 s in each MTP case. Timers cover the calls, not individual kernels; the target
  includes its sync. b13019 uses `-tb 4` for a batch of more than one token, `-t 6` for one
  (`llama-context.cpp`, `graph_compute`). This is not a six-thread pass doing twice the work.
- **The first control ran slow.** 0.85 / 0.45 other cores through those two requests against
  0.30–0.45 in the clean MTP blocks. The Chrome control, 0.65 / 0.67, was faster than either.
  A gain against the first clean control alone is not evidence for shipping. Even off, the
  prompt's worst window was 109 FPS clean and 111 beside Chrome, under §11.4, and the prompt
  itself read at 157.1 / 166.7 t/s clean and 175.7 / 175.4 beside Chrome, where 12-14's bench
  has 214.4 and 200.3 for the same 3,046 tokens (§4.28): the first sign of §4.48. One kernel GPU
  timeout at 23:58:11, following a job cancelled on DRM scheduler teardown, between the MTP 2
  blocks (`mtp2-kernel.log`; `gpu_timeouts` counts two matching lines, not two incidents).
  The Chrome block finished. The harness stopped after that server; subsequent drafts ran
  with es2gears only.
- **Greedy is not identical.** Both MTP lengths changed token 3 on the long prompt from
  `</` to `[`, token 13 on new code from ` Understanding` to ` Concept`, and token 16 in
  the story from `M` to `E`. `spec.py margins` repeated the off trajectory with the top five
  scores; the alternatives ranked second, second and third, 1.55, 0.22 and 1.75 natural log
  units below first. These are not all near ties. Even `ngram-simple` changed the long
  continuation at token 77 (second choice, 0.93 below first). No MTP weights are involved
  there. The file edit matched throughout.
- **A different batch alone suffices on the long prompt.** `spec.py widths` with speculation
  off kept the same 3,046 cached tokens and fed the same two generated IDs, 70365 and 198,
  either separately or together. Separately, `</` led `[` by 1.548. Together, `[` led `</`
  by 0.004 and reproduced MTP's choice. Repeating just the last two IDs before the code and
  prose differences moved the scores but did not change the winner (`qwen4-widths.json`).
  Not isolated there: the effect of earlier batches or a rollback. This is not a proof of
  equivalent output or of a faulty draft.

**Copying and writing.** The edit changes a timeout and returns the entire Python file
(133 tokens). Code and prose are the first 96 tokens of an interval-merging answer and a
story. `sample` is the coding request again through chat, server sampler defaults, seeds 42
and 43. Same sampling for the `read_file` tool call. Reasoning effort `none`. Clean generation
t/s, both rounds, not a test of the correctness of unfinished code:

| Draft | Edit | New code | Prose | Sample |
|---|---|---|---|---|
| Off | 13.9 / 16.8 | 14.7 / 17.2 | 15.1 / 16.2 | 15.0 / 17.3 |
| MTP 1 | 17.3 / 18.1 | 15.5 / 16.6 | 12.6 / 12.3 | 15.9 / 15.2 |
| MTP 2 | 18.3 / 19.0 | 14.7 / 15.6 | 9.9 / 10.0 | 15.1 / 15.2 |
| `ngram-simple` | 13.5 / 13.9 | 17.7 / 17.7 | 17.3 / 17.8 | 17.8 / 17.0 |
| `ngram-mod` | 14.5 / 17.1 | 17.7 / 10.0 | 17.7 / 12.6 | 9.6 / 9.3 |

- MTP 2 on the edit: 88/88, 44 passes, 13.90 / 12.55 s wall against 15.96 / 13.82 s off.
  On prose: 35/119, 60 passes. The tool name and arguments were right both times in all five
  settings. The edit is a real use for speculation, not a general speedup.
- The two lookup methods used b13019 defaults. `simple` on the edit: 104/192, only 29
  passes, but 15.46 / 14.88 s wall. On the parity prompt: 1/48, 13.6 / 13.3 t/s. No drafts
  on new code or prose. `mod` on the edit: 53/64 then 117/128. Its table **survives a request**
  even with the prompt cache off (`common_speculative_impl_ngram_mod::begin`). On the parity
  prompt, new code and prose it proposed nothing the first time, then accepted 5/64, 37/128
  and 14/64. The second round is a return to known text, not an independent cold draft.
  The first sampled coding request followed the greedy one, too. The lookup blocks had
  0.39–0.54 other cores at work.

### 4.32 DFlash2 with the two Inco drafts

2026-12-17 00:07–00:30. Same method as §4.31, with the Qwen4 vocabulary and attention-input
fixes in `lab/spec/qwen4-dflash2.patch` for **both** controls and both drafts. `fixed` is that
build with speculation off. One converted Q8_0 draft per target (`lab/README.md`, Build),
`-ngld 0`, up to seven proposals, default selector threshold. 0.39–0.60 cores at work beside
the servers. One run, two rounds each, no Chrome. The parity prompt and 192 greedy tokens:

| Model | Draft | Accepted / proposed | Passes | Tokens/pass | Generation t/s | Wall s | Worst FPS |
|---|---|---|---|---|---|---|---|
| Qwen4 | Off | – | 191 | 1.00 | 15.12 / 15.70 | 30.50 / 29.90 | 110 |
| Qwen4 | DFlash2 | 104 / 605 | 87 | 2.20 | 4.98 / 4.77 | 56.58 / 58.42 | 109 |
| Inkling | Off | – | 191 | 1.00 | 5.79 / 7.14 | 74.57 / 66.20 | 104 |
| Inkling | DFlash2 | 139 / 350 | 52 | 3.67 | 5.00 / 4.98 | 78.17 / 78.07 | 104 |

- **Even a free draft would lose.** First round, Qwen4: the target alone took 31.61 s
  verifying against 12.58 s off; the draft took 6.58 s proposing and 0.13 s processing the
  batches. Inkling: 34.55 against 32.91 s, plus 3.54 and 0.10 s; second round 34.66 against
  26.69 s. The speed of a pass matters at least as much as tokens per pass. Inkling at 3.67
  is close to Splash's 3.2–3.6 per cycle, not to its 50.7 t/s. Qwen4 is well short of its
  3.0–3.8 and 74.5 t/s. Splash's chat request, kernels, cache and weights differ (§4.15);
  these are not matched speed ratios.
- **Where verification ran.** `spec.py placement` on a short count with `GGML_SCHED_DEBUG=2`
  and `-lv 5`, not timed: the 8-token Qwen4 target graph put 516 `MUL_MAT`, 120 `MUL_MAT_ID`
  and 10 flash attention nodes on CPU. The same for the 3-token MTP 2 verification. Inkling:
  977, 96 and 48 on CPU. Both DFlash2 proposal graphs put all 49 products and five flash
  attentions on CPU, as did the MTP head's 19 products, three expert products and one
  attention. The large Vulkan graphs in `*-placement-*.json` include reservations, not
  evidence that those batches ran on the GPU. These are assignments, not a profile.
- **Only the copy case helped consistently.** Qwen4 edit 115/119, 19.31 / 19.39 t/s from
  17.05 / 17.34, identical IDs, 12.16 / 12.15 s from 13.51 / 12.89. Sampled coding fell from
  17.40 / 17.77 to 8.47 / 9.19. Inkling edit 10.85 / 11.02 from 9.31 / 9.40, but the 192
  tokens include reasoning and end halfway through the file, not a completed edit. Its
  sampled coding fell from 9.82 / 9.33 to 7.75 / 6.23. All eight tool calls were correct.
  Inkling's greedy code and story matched, the long prompt and edit changed at tokens 96 and
  66 (second choices, 0.73 and 0.09 below first); Qwen4 matched the edit only.
- Another GPU timeout on DRM queue teardown at 00:10:22 **without** speculation, after the
  last request and before server exit (`fixed-kernel.log`, `fixed-fault.log`). This one came
  with a fault, a write by the compute unit to an unmapped address
  (`FaultInfo { address: 0x2ffffd10c0, unit: CMP, read: false, reason: Unmapped }`), and was
  the boot's second halt. Neither event
  identifies the client. No OOM. **Do not enable any of these drafts by default.** The next
  speed question for generation is the cost of a small verification batch on the CPU, not
  another pass over the long prompt's Vulkan tiles.

### 4.33 A returning agent and a second client

2026-12-17 00:30–00:44, `lab/session.py qwen4`, `lab/results/spec/session-qwen4-*.json`.
Shipped b13019, same hybrid split and pace as §4.31, **no speculation**, one slot of 8,192
tokens except where noted. Beside a scrolling Chrome, 0.72–1.47 other cores. The first run
(`003039`) cut the edits off at 96 tokens. Both runs are kept; the numbers below are the
second (`003736`), two rounds at a cap of 512, every chat turn ending of its own accord.
No GPU timeout or OOM in either run.

**One conversation.** Greedy chat, reasoning off. The model asks for `cpuprobe.c`; the client
checks the call, reads the file and sends the result. After the answer, ask for a diff to
double the copy, then from the same answer ask to halve it instead. The common prefix is
against the actual slot including generated tokens, before rollback, not merely between user
prompts. Times from send, in seconds:

| Turn | Common | Reused | Evaluated | Generated | First token | End |
|---|---|---|---|---|---|---|
| Call | 0 | 0 | 224 | 28 | 6.80 / 7.25 | 8.37 / 8.82 |
| Answer after tool | 251 | 251 | 1,390 | 56 | 9.42 / 9.38 | 12.94 / 13.09 |
| Edit, 32 MiB | 1,696 | 1,696 | 34 | 227 | 1.65 / 1.34 | 16.53 / 15.94 |
| Branch, 8 MiB | 1,701 | 1,698 | 32 | 251 | 1.50 / 1.23 | 18.54 / 17.06 |

- Session 56.37 / 54.92 s including **0.96 / 0.07 ms** of tool time; excludes template
  checks and the experimental save. Worst 112 FPS both rounds, 8.0 / 7.8% of Chrome frames
  late while reading the tool result. The model gave the correct size and reason for timing
  the copy. The diffs are replies, not applied changes.
- **After restart.** Repeat the identical 1,730-token edit cold and from the slot saved just
  before the warm edit, reversing order in round two. Same rendered token IDs checked before
  restore. Separate model load, 12.53–12.54 s for either return. Cold: 0 reused, first token
  16.59 / 16.55 s, end 30.67 / 30.22 s. Restored, **including restore**: 1,696 reused,
  34 evaluated, first token **1.42 / 1.85 s**, end **15.73 / 16.40 s**. Restored replies
  matched the warm replies exactly; cold replies changed diff hunk positions. Cold worst
  107 / 109 FPS, restored 118 / 119.
- One slot took 374,303,132 bytes; save 41 ms plus 150 / 146 ms to sync. After advising the
  kernel to drop that file, restore 88 / 481 ms with 374,304,768 storage bytes read by the
  server each time. The file is private and discarded; the experiment refuses changed files,
  runtime, weights or prompt. The slot alone recovered the useful prefix. No case here for
  shared blocks, nor for saving every conversation to disk by default.
- **Two thirds of that file are checkpoints, not cache.** The server appended four context
  checkpoints, 252.4 MiB, to the 357 MiB file: one copy of Qwen4's recurrent state each,
  63.1 MiB, and it keeps up to 32 (`gate1-qwen4-session-…-003736-16754-replay.log`, lines 262
  and 334). The other 104.6 MiB hold 1,696 tokens. So the size goes with the turns of a
  conversation as well as its length, and one size at one length does not give the size of a
  session at 65,536. The server was started with `-m`, not as the unit's router.

**Two clients.** Uncached completions at fixed lengths; two slots get twice the total context,
still one copy of the model. Queue is send to admission, including HTTP and tokenization,
estimated from the first prompt progress event. Combined t/s counts both replies over the
whole pair including the prompts. 0.73–1.03 other cores. Worst window rounded to 116–117 FPS.

| Requests | Slots | First token, A / B (s, range over two rounds) | Generation A / B (t/s) | Combined t/s, both rounds |
|---|---|---|---|---|
| 72 + 72 together, in admission order | 1 | 0.42–0.45 / 4.92–4.99 | 17.3–17.4 / 17.4 | 15.89 / 16.00 |
| Same | 2 | 0.69–0.72 / 0.91–1.04 | 9.6 / 9.8–9.9 | 17.59 / 17.63 |
| 104, then 24 at the first token | 1 | 0.42 / 6.34–6.35 | 17.4 / 17.0–17.4 | 15.74 / 15.85 |
| Same | 2 | 0.42 / 0.61 | 13.6 / 10.0 | 16.06 / 16.05 |

- The second simultaneous request waited 4.50–4.56 s for a slot against 0.27 s. With two
  slots both finished after about 8.1 s; with one the first finished after 4.5 s and the
  second after 9.0 s. Peak resident memory 11.23 vs 11.55 GiB for one vs two, least system
  memory available 20.58 vs 20.35 GiB. RSS alone misses Vulkan buffers.
- **A short request arriving during a long one** waited 5.92–5.93 s against 0.062 s and
  finished in 7.66–7.71 s against 2.92 s. The long one paid for it, 7.97 s from 6.34–6.36.
  Two slots are a latency trade, not a general speed setting. At the unit's 65,536 tokens
  per slot neither the memory cost nor the frame rate was measured.

### 4.34 Cooperative matrices on the M1 Max: the tile still matters

2026-12-17 13:29–14:04. [omacom/mesa #6](https://github.com/omacom/mesa/pull/6),
head `f852e0958e` against its target `7cda7850ed`, both Mesa 26.3.0-devel, Clang 23.1.6,
Asahi Vulkan only, in private prefixes. The PR is **not ready to merge** by its author's
account. Its wide differential was on a different head, `9323171c`, with other changes in
both arms. Here the two builds are the PR and its base alone. The installed driver is now
Fedora's 26.3.2, not §4.18's 26.2.8. No change to the desktop's driver.

- `VK_DRIVER_FILES` on `test-backend-ops` alone. Loader log and hashes in
  `lab/results/mesa/`. `test -o MUL_MAT` on the head: 3/3 small products, then 1,541/1,541
  supported cases, 242 unsupported (formats and size limits in `lab/README.md`, not the
  multi-GiB allocation tests). Backend reports `KHR_coopmat`, bf16, no integer dot.
- `mesa.py products`: the 9 / 19 / 13 products of §4.18 at 1% or more, 97–98% of the
  original product time. All 41 against the CPU on **each** setting before timing. Two
  rounds in opposite order, 0.20–0.31 other cores at work. No frame probe. The same b13019
  binary throughout, `tiles.py`'s environment for the shipped tile (`m256c`). `scalar` is
  the PR with `GGML_VK_DISABLE_COOPMAT=1`, not a different driver build.
- First CPU check, installed driver: Inkling failed on matching NaNs in `[NONE]`, not in
  `MUL_MAT_ID`. The exported-op test initialised its sources but not its guard tensors;
  the comparison checks those for NaNs too. `lab/perop/export-test.patch` fills the guards
  before the comparison. No tolerance or check changed. The same failure on gemma in a
  second, unpatched test executable; both logs in `uninitialized/`.
- `perf` duplicates an exported product up to 32 GiB of work before checking whether
  a second has passed: 839 repeats and 9.2 s on gemma's gate. Stopped between graphs
  after both controls and one scalar row (`long-graphs/`). Bound each graph to 32 repeats
  and ran **all** settings that way, still at least a second per op. The first seven
  matched times were within 5% of the long graphs. The sums below are ms of products in
  a 512-token batch, not a server's prompt time. Each op in `products.csv`.

| Driver and medium tile | gemma | Inkling | Qwen4 |
|---|---|---|---|
| Installed, shipped eight warps | 985 / 1,015 | 3,369 / 3,197 | 1,623 / 1,658 |
| PR base, shipped | 1,016 / 955 | 3,203 / 3,354 | 1,661 / 1,615 |
| PR scalar, shipped | 913 / 946 | 3,036 / 2,997 | 1,465 / 1,496 |
| PR cooperative, b13019's four warps | 934 / 924 | 3,483 / 3,663 | 1,679 / 1,660 |
| PR cooperative, eight warps | **724 / 749** | **2,843 / 2,678** | **1,312 / 1,352** |
| Speed of the last against installed, ratio of means | **1.36×** | 1.19× | 1.23× |

- **Enabling the extension alone loses to the PR's scalar path on both MoEs.** The
  shipped tile is guarded by `!device->coopmat_support`. Keep the native 8 × 8 × 8
  matrices but give eight warps 16 × 32 each on the 64 × 64 block, not four 32 × 32.
  Against the *same PR* with matrices off that buys 1.26× / 1.09× / 1.11×. The other
  1.08–1.11× against installed is already there without them.
- **The dense products gain; the routed ones hardly move.** Qwen4's dense q8_0 goes
  from 1,002 / 1,019 to 709 / 730 ms; its q4_K, q5_K and q6_K routed products together
  from 588 / 607 to 579 / 598. Inkling's nvfp4 experts from 1,628 / 1,523 to 1,541 /
  1,422. These are `test_generic_op`'s synthetic routes: it shuffles the first eight
  expert IDs, not a trace of the router on the corpus. The median individual shape sped
  up 1.33–1.35× on all three, but only **gemma** clears §11.3's 1.3× on the products
  weighted by their work in the graph. It alone went to the server.
- MoltenVK with the shipped tile took 594 / 1,789 / 888 ms respectively (§4.21, the
  original graph lengths, another boot). Still faster than the last row.

**What the GPU runs.** One CPU check per shader with the cache off and
`AGX_MESA_DEBUG=shaders,shaderdb`, gemma's q4_0 `ffn_gate-0` (k 2,560, m 10,240, n 512).
Static instructions of the product, not cycles. Middle column of counts: strictly between
the two workgroup barriers in the k loop in the disassembly. Not counting the separate
141-instruction activation conversion on the cooperative path.

| Driver, warps | Shader instructions | Between barriers | Multiply-add instructions there | GPRs | Spills:fills |
|---|---|---|---|---|---|
| Installed, two | 4,231 | 2,832 | 2,048 `hfma` | 127 | 0:0 |
| Installed, four (upstream) | 2,457 | 1,460 | 1,024 `hfma` | 87 | 0:0 |
| Installed, eight (shipped) | 1,398 | 774 | 512 `hfma` | 63 | 0:0 |
| PR scalar, eight | 1,300 | 649 | 512 `hfma` | 71 | 0:0 |
| PR cooperative, four | 1,686 | 310 | 64 `simd_matrix_fmadd16` | 99 | 0:0 |
| PR cooperative, eight | 1,246 | 206 | 32 `simd_matrix_fmadd16` | 73 | 0:0 |

The matrix instruction is present, not a software emulation. **Spilling does not explain
the four-to-eight warp gain** on this product: neither shader spilled. Eight warps halve
the sums and nearly halve the scalar instructions *per warp*, not per workgroup.
The PR scalar loop has five
`iadd` where Fedora's has 129. `[INFERENCE]` Register pressure and addressing both matter;
these counts do not identify the limiting resource. **Do not use §4.18's sixteen-warp
timing as a correct result:** `q-m512` failed this product on 26.3.2, normalised error
0.01708 against 0.0005 (`asm-sixteen.log`). Not timed again.

### 4.35 Small ops: which compute barrier, not just how often

2026-12-17 13:48 and 14:03–14:04. `mesa.py --token` on the most frequent shape of each
of four ops of gemma's generation graph, alone, repeated on the same buffers, no limit
on repeats beyond b13019's. Two rounds in reverse order per comparison, each setting
checked against the CPU first. 0.24–0.35 other cores. µs per op, mean of two, and ms
for those 590 nodes at their exported counts, **not** a generated token:

| Driver | ADD ×126 | MUL ×211 | RMS_NORM ×211 | GEGLU ×42 | Sum, ms |
|---|---|---|---|---|---|
| Installed | 9.29 | 8.41 | 20.57 | 9.22 | 7.65 / 7.70 |
| PR base | 9.16 | 8.41 | 20.62 | 9.18 | 7.73 / 7.61 |
| PR | 6.22 | 6.16 | 11.40 | 5.61 | 4.70 / 4.74 |
| PR, flush after every launch | 7.06 | 6.42 | 11.60 | 5.97 | 4.92 / 4.96 |
| PR, original barrier word | 8.55 | 8.67 | 18.96 | 7.37 | 7.17 / 7.27 |
| PR, both changes undone | 9.75 | 9.09 | 20.48 | 7.78 | 8.00 / 7.58 |
| KosmicKrisp (§4.21, one run) | 4.28 | 4.21 | 6.73 | 4.04 | 3.02 |

- **Most of the change is the word the driver issues.** On G13X the PR writes `0x17f`
  instead of bits 0–19 (`libagx_dgc.h`). In a separate crossed run (`barrier.json`),
  with dependency tracking, returning to `0xfffff` took 7.17 / 7.27 ms from 4.71 / 4.66.
  Forcing per-launch barriers instead, still with the reduced word, cost only 5%.
  The kernel and the shaders were the same across these four settings.
- Driver counters (`ASAHI_MESA_DEBUG=perf`, repeated ADD alone): **one flush per
  dispatch either way**, even on the tracked path. In a stream of 101 dispatches the
  driver counted 0 merges against 100 with `alwayscdmbarrier`. The distinction includes
  how the driver closes and merges compute streams, not just the number of flushes.
- No matrix multiply here. The PR covers part of §4.21's gap to KosmicKrisp independently
  of cooperative matrices. The contribution of these ops to a fused graph, and the
  remaining time in the kernel versus the driver, were not measured.

### 4.36 A2 through the paced server: gemma

2026-12-17 14:04–14:18. Only the eight-warp cooperative product on gemma cleared §4.34's
bar. First the exported ops on the lab server's backend, then a short greedy completion,
then `bench.tune` on the parity request. No change to the installed server or units.

- **The PR crashes compiling cooperative attention.** `FLASH_ATTN_EXT` alone on `node_1208`
  (one row, 256 per head, 1,024 cells): SIGSEGV in `_mesa_set_search` via
  `lower_copies_to_load_store`, `nir_lower_vars_to_ssa`, `agx_preprocess_nir` during
  `vk_common_CreateComputePipelines` (`lab/results/mesa/attention-trace.log`). It happens
  on unpaced b13019 too, without our eight-warp change. The base and the PR with matrix
  cores disabled both passed all five attention shapes. No GPU timeout. This is a host
  compiler crash, not a failed numerical comparison.
- `lab/perop/coop8.patch` over the shipped patches changes the cooperative product tile
  and **keeps the scalar attention shader** on Honeykrisp. LOW priority, 8 ms budget:
  all 23 products and five attention shapes matched the CPU on both private drivers;
  attention measured 64 workgroups a round. A 477-token prompt at temperature zero gave
  the same 36 token IDs on Fedora and the PR (`smoke-*.json`). Not a quality test.
- Same lab binary and setup on both arms; `VK_DRIVER_FILES` on that server only.
  Fedora first, PR second. One server per driver, two rounds per block, 6,792 uncached
  prompt tokens and 512 generated, 8,192 context. No Chrome: 0.35–0.39 other CPU cores;
  scrolling: 0.45–0.52. The loaded server idle drew 40–42 W with the desktop. Median t/s,
  worst five-second FPS, Chrome's late frames in the two rounds:

| Driver | Desktop | Prompt t/s | Generation t/s | FPS prompt / generation | Late, prompt | Late, generation |
|---|---|---|---|---|---|---|
| Fedora | No Chrome workload | 258.5 | 15.7 | 114 / 119 | – | – |
| PR, eight warps | No Chrome workload | 321.9 | 16.8 | 116 / 119 | – | – |
| Fedora | Scrolling | 276.5 | 16.3 | 118 / 119 | 4.6 / 4.1% | 1.4 / 1.3% |
| PR, eight warps | Scrolling | 334.5 | 17.4 | 120 / 118 | 3.6 / 3.9% | 1.1 / 1.1% |

**Prompt +24.5% / +21.0%, generation +6.6–6.7%.** The prompt and answer together took
51.6 s instead of 58.6–58.9 without Chrome and 49.6–49.7 instead of 55.8–55.9 beside it
(server timings). This is the driver **and** tile together, not the extension in isolation.
No GPU timeout, GPU fault or OOM kill logged over §4.34–§4.36.

**That gain is over this day's control, not over the shipped numbers.** 12-14's bench has the
same request, 6,792 tokens and 512, at 329.8 and 20.1 t/s clean at 120 FPS on Mesa 26.2.8
(§4.28). The Fedora arm here is 78% and 78% of that and the PR's arm 98% and 84% (§4.48).

**Keep this in the lab.** Both arms missed §11.4's 118 FPS and 1.1% late prompt bars.
The PR is unqualified, and without a separate change in llama.cpp it cannot run even the
attention test. No `bench.py run` or gate 2. The immediate upstream cases are the compiler
crash, the effect of the G13X barrier word on small ops, and the tile comparison, not a
request to install a different driver. The two hybrid models have no server result here.

### 4.37 Which experts get the prompt

2026-12-17 14:42–14:55. A3 on Fedora's Mesa 26.3.2, **not** the driver of §4.34.
The `MUL_MAT_ID` test supplied with b13019 shuffles 0–7 for *every token* of an exported
product. So all 4,096 assignments in a batch of 512 fall on eight experts, 512 each, a
multiple of the tile size. Not one partial tile. The models have 128 and 256 experts.

`lab/routes.py capture` on the hybrid setup, a single uncached parity prompt and one token
each. The scheduler callback reads back the eight selected IDs per token in slot order
at each down projection. It synchronises the graph: **not a timing run**. The requests
of 3,046 / 3,393 tokens had one large graph of 3,042 / 3,389 and a four-token tail.
Take the large graph alone, 39 layers of Qwen4 (the last layer sees the output token
only), 48 of Inkling. The 512 rows below are prefixes of that graph, not another request.

`count_experts.comp` groups each expert's rows in tiles. Fill is assignments divided by
the total capacity of those tiles, *not* GPU occupancy. Active is the mean number of
distinct experts per layer. Empty halves: of the 32-row halves of all 64-row tiles,
the share with no rows at all.

| Model | Tokens | Active | Hottest single expert, tokens | Fill, 64 rows | Fill, 32 rows | Empty halves |
|---|---|---|---|---|---|---|
| Qwen4 | 512 | 171 / 256 | 457 | 33% | 53% | 37% |
| Qwen4 | 3,042 | 234 / 256 | 2,383 | 72% | 85% | 15% |
| Inkling | 512 | 111 / 128 | 512 | 46% | 66% | 30% |
| Inkling | 3,389 | 125 / 128 | 3,389 | 87% | 93% | 7% |

**Replay.** `lab/results/routes/replay.json`. Same four exported products per model as
§4.34, also resized to the large graph. For each shape use a layer of that format
nearest the median number of 64-row tiles. Same actual IDs for all arms, synthetic
weights and activations, original strides, time times node count. A sample of layers,
not the sum of 39 or 48 individual timings. Two rounds in opposite order on a desktop
with 0.26–0.39 other cores at work. First a 65-token CPU check on one product of each
model, then every product on the CPU against Vulkan on each setting, 48/48 passed.
At most four copies of the op per graph, at least a second per op. No frame probe.

- `control`: shipped 64 × 64, eight warps of 16 × 32.
- `partial`: same tile. In `mul_mm.comp` skip the scalar multiply loop for a warp
  covering no rows. All threads still stage weights and cross both workgroup barriers.
  Check each activation load against the valid rows: the original guard checks only
  the first load by a lane, not the next at a stride further into the tile.
- `narrow`: 128 × 32 on the original shader. Same block area, warp shape and sums per
  thread, but all eight warps work on the same 32 rows of an expert. The map and grid
  follow the new width.

| Model, tokens | Control, ms | Partial, ms | Narrow, ms | Faster arm vs control, ratio of means |
|---|---|---|---|---|
| Qwen4, 512 | 1,594 / 1,593 | 1,406 / 1,402 | 1,278 / 1,281 | Narrow 1.25× |
| Qwen4, 3,042 | 4,449 / 4,489 | 4,253 / 4,236 | 4,561 / 4,558 | Partial 1.05× |
| Inkling, 512 | 3,312 / 3,308 | 2,963 / 2,991 | 2,696 / 2,729 | Narrow 1.22× |
| Inkling, 3,389 | 12,540 / 12,679 | 12,381 / 12,357 | 13,095 / 12,783 | Partial 1.02× |

The 512-token controls cost 2.67× and 1.94× §4.34's 597 and 1,702 ms of routed products
on Fedora. The graph repeat limit also differed there. **Do not project the 512-token
gain onto the hybrid prompt.** The narrow tile *loses* 2–3% there; skipping empty warp
columns saved only 225 / 240 ms of the products. `[INFERENCE]` The narrow tile gets
less reuse of each loaded weight when a full 64 rows would have used it. The short
request is a separate server question.

### 4.38 A3: dense products, normalisation and attention

2026-12-17 14:57–15:04, Fedora driver, `lab/results/routes/`. As §4.37, two rounds
reversing the order, CPU checks before timing; no server or frame probe in these rows.

**Dense products.** §4.34 counted 129 integer adds between barriers on the shipped
q4_0 tile. Try aligning the shared arrays by removing the pad of one pair per row,
and loading two adjacent pairs per k step instead of one (keeping the order of the
fused multiply-adds). Scalar fp16 `MULMAT_QUANT` only. All 22 dense q4_0 and q8_0
shapes at 512, 88/88 CPU checks. 0.25–0.41 other cores. ms a batch, sum over the nodes:

| Setting | gemma q4_0 | Inkling q8_0 | Qwen4 q8_0 |
|---|---|---|---|
| Shipped | 1,022 / 1,040 | 735 / 755 | 1,038 / 1,065 |
| No pad | 1,176 / 1,159 | 814 / 817 | 1,120 / 1,129 |
| Two pairs | 1,066 / 1,092 | 765 / 739 | 1,054 / 1,045 |
| Both | 1,141 / 1,136 | 811 / 802 | 1,102 / 1,107 |

Neither helped. On gemma's `node_47` the compiler still reports 1,398 instructions
and no spills on all four; 63 / 67 / 69 / 71 registers respectively. Keep the pad.

**RMS_NORM.** b13019 has a subgroup reduction but selects it only on Intel, NVIDIA
and AMD. Enable it on Honeykrisp where subgroup arithmetic and full subgroups are
supported. 121/121 native tests, 30/30 exported cases counting the two settings.
Gemma, 0.24–0.35 other cores: 302 nodes of the prompt graph in 23.54 / 23.47 ms
from 28.48 / 28.04; 302 of a token in 5.88 / 5.88 from 6.47 / 6.23. These are
repeated unfused ops, up to 512 per graph. Even the whole 0.47 ms difference
is under 1% of §4.36's token. Not a server candidate on its own.

**Attention.** Gemma has both 256-wide windowed heads and 512-wide full-context
heads. Change only the number of query rows per workgroup in the scalar shader.
CPU check at the exported sizes before 32,768 cells, then against the CPU there
too (9/9). One op per graph, random mask, 0.13–0.26 other cores. ms **per op**
of 512 queries. Spills:fills from `AGX_MESA_DEBUG=shaderdb` for the wide head:

| Rows | Windowed, 1,024 cells | Full, 3,840 cells | Full, 32,768 cells | Spills:fills |
|---|---|---|---|---|
| Default (16) | 9.39 / 9.66 | 94.1 / 99.2 | 1,048 / 1,084 | 965:1,068 |
| 8 | 10.37 / 10.56 | 87.2 / 84.1 | 744 / 842 | 10:10 |
| 4 | 10.46 / 10.49 | 102.9 / 101.5 | 1,013 / 1,223 | 0:0 |

**Eight rows on the wide head only.** Unlike the product of §4.34, this shader
spills heavily. The eight-row version cuts the time of the full-context op by
26% at depth but costs 10% on the windowed op. Four rows remove all spilling
and lose the gain. The 16-row override of §4.25 was not a test of either reduction.

### 4.39 Routed products through the hybrid server, by prompt width

2026-12-17 15:04–15:21, `lab/results/routes/widths-*.json`. The narrow tile lost on
the large batches in §4.37, but won on both 512-token replays. Test that width as a
request in its own right. Also take `partial` through the server on Qwen4 where it
gained 5.3% on the large replay. Pacing at 8 ms on the LOW queue, hybrid as shipped,
no draft, one server per setting. All 24 replayed shapes on the changed paced backends
passed the CPU check before the servers ran.

`bench.tune`, two rounds per server: 516 and 1,028 tokens from the start of the long
corpus, then the parity prompt, all uncached, 64 generated, 8,192 context. The servers'
logs show 512 and 1,024 tokens before the four-token tail. Qwen4 baseline first and
narrow last, Inkling the reverse. 0.41–0.63 other cores, 42.7–44.1 W beside the loaded
server, es2gears, no Chrome workload. Prompt t/s in the two rounds:

| Model | Tokens | Baseline | Partial | Narrow | Narrow gain |
|---|---|---|---|---|---|
| Qwen4 | 516 | 108.2 / 101.1 | 115.0 / 119.2 | 122.8 / 123.4 | +17.6% |
| Qwen4 | 1,028 | 144.0 / 134.1 | 148.5 / 148.1 | 148.6 / 147.8 | +6.6% |
| Qwen4 | 3,046 | 159.0 / 163.3 | 167.2 / 166.1 | 164.2 / 163.6 | +1.7% |
| Inkling | 516 | 63.2 / 64.1 | – | 68.0 / 70.6 | +8.8% |
| Inkling | 1,028 | 75.8 / 71.9 | – | 81.0 / 78.1 | +7.7% |
| Inkling | 3,393 | 83.6 / 82.2 | – | 83.5 / 81.5 | −0.4% |

- **A short prompt, not a long one.** Narrow saved 0.75 and 0.66 s respectively at 516
  and 0.46 and 1.01 s at 1,028 (mean prompt time). `partial` gained 11.9%, 6.7% and
  3.4% on Qwen4. Neither cleared 5% on either parity prompt. These are cold requests,
  not an agent turn with 512 tokens in its prefix. Below 512 new tokens the hybrid
  offload threshold rules out both changes.
- **The frame bar was missed.** Worst five-second prompt window at 1,028 and at
  parity: Qwen4 113 and 106 FPS baseline, 113 and 107 partial, 114 and 110 narrow.
  Inkling 109 and 106 baseline, 113 and 111 narrow. At 516, no eligible window on
  either Qwen4 candidate; Inkling narrow 115. No conclusion about generation: on
  these models it runs on the CPU, and on Qwen4 the 64 tokens were often too short
  for even one FPS reading.
- No change to the unit or shipped tile. A width-dependent choice would need frame
  measurements on consecutive short requests and the crossover between 1,024 and
  the large batch. The 128 × 32 experiment is a change to quantised `MUL_MAT_ID`
  only, **not** a proposal to narrow the dense tile.
- **How firm the gains are** (§4.48). The baseline is the capture build of §4.37 with its
  variable unset, not `lab/llama-paced`. Qwen4's two baseline rounds are 7% apart at 516 and
  at 1,028 tokens; against the better one the narrow tile gains 13.5% at 516. Generation,
  which is on the CPU and which no arm changes, rose from 12.4 to 13.8 to 14.8 t/s at the
  parity prompt on Qwen4 in the order the servers ran, and from 5.3 to 5.8 on Inkling in
  its order: the day drifted by more than most of the gains.

### 4.40 Gemma at depth with eight rows on the wide head

2026-12-17 15:21–15:41. `lab/perop/large-head.patch` caps the scalar shader at eight
query rows on Honeykrisp for value heads of width 512 or more. No change to pacing,
the 256-wide windowed heads or single-row generation. The paced build against the CPU:
528/528 native `FLASH_ATTN_EXT` cases with `hsv=512`, all five exported gemma shapes,
then the full-context product at 32,768 cells. The last measured 64 workgroups a round.

`bench.tune`, `lab/results/routes/heads-small.json`. As shipped first, eight rows second,
one server per arm. Prompt of 8,000 and then 32,000 tokens, twice, no prompt cache,
32 generated, 65,536 context. LOW queue, 8 ms active budget, trace from 16 ms. With
es2gears, no Chrome workload, 0.24–0.42 other cores; 42.3–42.8 W beside the loaded
server. Generation too short for a frame reading.

| Prompt | Wide head | Prompt t/s | First token, s | Worst FPS per pass |
|---|---|---|---|---|
| 8,000 | 16 | 236.4 / 247.6 | 33.8 / 32.3 | 108 / 109 |
| 8,000 | 8 | 257.7 / 258.0 | 31.0 / 31.0 | 109 / 110 |
| 32,000 | 16 | 147.3 / 147.4 | 217.3 / 217.1 | 57 / 59 |
| 32,000 | 8 | 146.9 / 150.8 | 217.9 / 212.2 | 81 / 80 |

- **At 32k the gain is in frames, not speed.** +1.0% prompt speed, against +6.6%
  at 8k. The 26% reduction in one isolated op's time (§4.38) is not the speedup
  of a paced, causal prompt. This boot again loses frames at depth (§4.26); even
  eight rows fall far short of §11.4. No GPU timeout, fault or OOM kill logged in A3.
- **One round is shorter.** At 32k the trace names `flash_attn` in 164 / 156
  submissions of at least 16 ms with 16 rows, longest 28.6 / 30.1 ms. With eight
  rows: **2 / 0**, longest 16.3 ms. All are single rounds of 64 workgroups. The
  grid of the wide head doubles from 4,096 to 8,192 workgroups. The trace says
  nothing about how many rounds still exceed 8 ms but finish in under 16.
- The other long entries on eight rows: 12 / 4 matrix products and **446 / 359 waits
  for earlier submissions**, those waits totalling 8.38 / 6.63 s. The baseline had
  468 / 474 such waits. These are waits, not measured lengths of individual dispatches;
  they do not prove which work cost a frame. Correlate those waits and the shorter
  attention rounds with presentation timestamps before changing the pacer.
- **Read with §4.48.** 12-14 held 119 FPS at 32,000 tokens with this cut and 176.6 t/s
  (§4.30), with 35 attention submissions of 16 ms or more in two passes; the 16-row arm here
  has 147.3 at 57 / 59 FPS with 164 / 156 a pass, and 36 of 43 and 36 of 42 of its windows
  are under 105 FPS. It is the capture build of §4.37 with its variable unset. And the eight
  rows' frames did not come back: 72 / 68 FPS in §4.41 and 67.6 in §4.42's arm without a
  gap, each with a trace and a second surface added, against 81 / 80 here.

**A3 stays in the lab.** No setting has both the server and frame result to ship.
Keep the eight-row wide head and the short-batch routed tile as separate candidates.
No change to the installed driver, backend, governor or units. No `bench.py run` or gate 2.

### 4.41 What Gemma's long waits drain, and what coincides with lost frames

2026-12-17 15:56–16:04, `lab/results/waits/`. §4.40's eight-row wide head on
Fedora's Mesa 26.3.2, LOW queue, 8 ms, no gap. `waits.py` ran the parity warm-up
then two uncached 32,000-token prompts, 32 generated, context 65,536. Desktop in
use, es2gears and a second Wayland surface, no Chrome workload, 0.28 / 0.27 other
cores, 43.6 W beside the loaded server. Prompt 142.7 / 145.5 t/s, worst five-second
es2gears window 72 / 68 FPS. Not a speed comparison with §4.40: both the trace
and the second surface are new. No GPU timeout, fault or OOM kill logged.

**The wait is for a batch of small submissions.** `lab/perop/waits.patch` logs
each dispatch of a FINE node and the boundaries of the actual submissions, without
adding GPU queries or waits. A `P` with no paced dispatch is §4.40's “wait for
earlier submissions”. Its fence also covers any FINE dispatch still in the open
command buffer. It is not a measure of one shader, of GPU idle time or of time a
different scheduling policy would save.

| Per pass | First | Second |
|---|---:|---:|
| Paced submissions, trace and control file agree | 37,825 | 37,580 |
| Waits covering windowed attention | 1,242 | 1,243 |
| Median such wait, ms | 15.87 | 15.58 |
| Waits ≥16 ms, all covering windowed attention | 589 | 496 |
| Their total, s | 11.79 | 9.30 |
| Same eight unwaited submissions and one more dispatch in the fence | 572 | 478 |
| Median from first unwaited submit to start of the long wait, µs | 138 | 137 |
| Median time in the fenced submit call itself, µs | 10 | 10 |
| Long waits during which the probe presented at least once | 584 | 487 |

- In **1,050 of 1,085** long waits the same 17 dispatches: the preceding layer's
  per-layer projections and normalisations, Q, K and V, normalisation and rotation,
  the mask and **256-wide windowed attention** over 1,024 cells, the output
  projection and normalisations. The last `rms_norm_mul` is in the fenced buffer.
  At 512 tokens none of the six products or the attention reaches the heavy-node
  threshold of 8 GFLOP; together they are **19.05 GFLOP** by `ggml_vk_get_node_flops`
  (count the attention once, not once per dispatch). Two nodes per submission
  does not bound the number of submissions outstanding.
- A trace of just the outliers hides how regularly this happens. **All** the
  windowed-attention waits took at least 8 ms. `[INFERENCE]` The same path explains
  the 12.7 ms waits in §4.29; that run did not record their contents. The longest
  here, 71.49 ms, included four presentations. No single dispatch time can be
  recovered from it.

**Put the fences beside actual presentations.** `waitstats.py` joins the Linux
steady clock to `wlvsync.c`'s `wp_presentation` timestamps on `CLOCK_MONOTONIC`.
From first to last paced graph: 63 graphs covering 31,996 tokens each pass, not
the last four tokens or generation. The 96 × 96 probe is not es2gears or KWin's
own render trace. Its reported period was 8.333 ms and its sequence number always
zero. With the model idle it already presented at 93.7/s, with a second peak at
20.8 ms. Do not round a gap to an integer count of missed refreshes.

For each pair of presentations, take **one** expected refresh, the first timestamp
plus the reported period. Which submit-to-fence interval contained it? Both passes
pooled. Late: interval over 1½ periods. Long: over 2¾ (22.92 ms), between the 20.8
and 25 ms peaks; only 1 of 1,030 idle intervals that long.

| At the expected refresh | Intervals | Late | Long | Long per interval |
|---|---:|---:|---:|---:|
| Wait ≥16 ms | 2,006 | 428 | 11 | 0.55% |
| Other wait without a paced dispatch | 2,265 | 513 | 0 | 0% |
| Wide-head attention alone | 16,297 | 8,068 | 2,779 | 17.05% |
| Other, mixed or outside a fenced submission | 13,842 | 2,759 | 10 | 0.07% |

**Wide attention, not the longest waits, is where the large gaps cluster.**
It covered 47.4% of expected refreshes but 99.3% of long gaps. Sample 4 ms or
one refresh earlier instead: 2,780 or 2,763 of 2,800 still land there. A stricter
test needs no predicted refresh: **2,697** long gaps had both actual presentations
inside the same run of consecutive wide-head submissions, **1,665** with every
intersecting submission under 8 ms. Only one gap was wholly inside waits.

- Beyond 24,576 cells, each pass had 7,424 isolated wide-head submissions, all
  single rounds. 679 / 670 took at least 8 ms, only 1 / 0 at least 16 ms. A run
  of them lasted a median **872 / 860 ms**, 128 rounds with a median **2 µs**
  between fence completion and the next submit. Of 786 / 729 long presentation
  gaps there, 776 / 704 lay wholly within such runs, 464 / 423 with every
  intersecting round under budget. Meanwhile the median windowed-attention wait
  was 15.45 / 15.46 ms, no longer than in the first 8,192 cells (16.13 / 15.58 ms).
- **Do not add fences to the FINE path on this evidence.** The association is with
  sustained wide-head work even when individual rounds meet budget. This does not
  show when the compositor wanted the GPU or whether compute was preempted.
  The next frame experiment is a short gap **only between consecutive wide-head
  rounds**, against zero gap with the same cut, measuring prompt time and both
  frame signals. No scheduling change here; no change to the installed setup.

### 4.42 A gap only inside wide-head attention

**Registered before the run, 12-17.** One experiment, at most **20 minutes**
from starting the lab server, including the warm-up. Same eight-row Gemma,
8 ms, LOW, trace and two frame signals as §4.41. One warm server, uncached
32,000-token prompts, 32 generated. A: zero gap. B: leave **250 µs** from
completion of one wide-head attention part to submission of the next part
of that dispatch. Same cut; no delay after the last part or on other work.

Run A then B. Stop unless B holds **≥105 FPS** in its worst eligible
five-second es2gears prompt window **and ≥95% of A's prompt t/s**. Only
then repeat in reverse order, applying both bars to that pair too. Four
measured prompts at most, no retries or other settings. Missing windows or
an incomplete pair cannot pass. Presentation gaps are diagnostic, not an
alternate pass bar. Passing makes this a candidate, not a release (§11.4).

**Failed the first pair. Stopped.** 16:14–16:23, 507.56 s of 1,200 including
warm-up and shutdown (`lab/results/waits/gap250.json`). Desktop in use, 0.27
other cores in each arm, 42.8 W beside the loaded server, no Chrome workload.

| Wide-head gap | Median observed, µs | Prompt t/s | Prompt, s | Worst FPS | Probe gaps over 22.92 ms / intervals |
|---|---:|---:|---:|---:|---:|
| None | 2 | 143.45 | 223.08 | 67.6 | 1,475 / 17,175 |
| 250 µs | 303 | 141.60 | 225.99 | 81.4 | 822 / 18,883 |

The gap kept **98.7%** of prompt speed and the probe's long intervals fell
from 8.6% to 4.4%. The worst es2gears window was still **24 FPS short**.
Past 24,576 cells the wide head took 7,424 single rounds in each arm, with
no round ≥16 ms. Its median run of 128 rounds grew from 866 to 906 ms.
The control file counted 5.84 s spent waiting for the gap; the difference
of the prompts was 2.91 s. One pair in fixed order, not an estimate of the
cost apart from effects of order. No GPU timeout, fault or OOM kill logged.
No reverse pair, no other gap, no change to the shipped backend.

### 4.43 A4: would Metal's order help Gemma on Vulkan?

12-17, 16:27. `lab/order.py`, `lab/results/order/`. Run the **ordering code** of
both b13019 backends under Linux on the same reserved one-token graph. No Metal
device, Vulkan device or inference. Only the CPU backend loaded, GGUF metadata,
flash attention on, one output, §4.17's contexts. Both orders are permutations;
the non-view op counts by type match the archived exports. One graph before
device splits and buffer placement, not the graphs a running server necessarily
hands each backend. Numbers below are structural matches, **not** dispatch counts.

`ggml-metal-common.cpp:564` packs potential fusions first. At a memory conflict
it looks ahead up to 63 further groups, moving work that conflicts neither
with the current group nor with the nodes crossed. Then it unpacks. In
`ggml-vulkan.cpp:17043` Vulkan builds sets in a window of 20 raw nodes. It checks
sources and their base tensors, protects specific patterns, pulls consumers such
as RoPE next to their producers and picks up views in a second pass. Both run
before allocation (`ggml-backend.cpp:1935`); their patterns need not be the same.

Gemma, 7,168 cells, 1,886 nodes, 1,407 non-view ops:

| One token | Original | Vulkan order | Metal order |
|---|---:|---:|---:|
| Adjacent products sharing their input, ignoring views | 42 | 90 | 90 |
| `RMS_NORM → MUL → ROPE` chains | 65 | 66 | 18 |
| `RMS_NORM → MUL → ADD → MUL` chains | 42 | 42 | 42 |
| Conflicts in one common scan, before fusion | 1,266 | 1,239 | 1,215 |

- **Both put the same products together.** 42 gate/up pairs already together,
  plus Q/K and K/V in each of the 24 layers that write KV. Metal then groups
  the normalisations ahead of the rotations. Vulkan keeps each rotation beside
  its normalisation. On the real server, the last token in §4.17's
  `asahi-small-perf-logger.log` has **42** `RMS_NORM_MUL_ROPE` and **24**
  `RMS_NORM_MUL_ROPE_VIEW_SET_ROWS`. A straight transplant breaks 48 of those
  66 opportunities on the reserved graph. The conflict row resets the set on
  a failed `ggml_mem_ranges_check`, ignoring views as ops. It is not a count
  of GPU barriers or a saving of 24 launches.
- **The 17% is not a portable scheduling gain.** In §4.22's `ablate.json`
  divide mean MHz while on × fraction on by t/s. Millions of GPU clock ticks
  per generated token: 22.39 / 22.06 as shipped on Metal, **21.49 / 21.66**
  without graph optimisation. Per prompt token: 1.482 / 1.479 and 1.484 / 1.467.
  These are phase averages, not cycles of work. The slower arm ran at a lower
  clock; this gives no evidence that its token took more ticks. No clock was
  held fixed. §4.25 saw 20.0 / 19.9 t/s against 19.8 on Vulkan.
- **Do not port the order wholesale.** It trades away fusions the Vulkan
  server actually uses. These counts do not measure the speed of either order.

### 4.44 A4: which Qwen4 fusions are missing?

The same replay, Qwen4, 3,328 cells, 5,390 nodes, 3,204 non-view ops. Apply
Metal's structural matcher to **all three** orders for the first two rows,
and ggml's chain check for the last two. Full execution checks, including
address alignment, device limits and overlapping buffers, are not run.

| One token | Original | Vulkan order | Metal order |
|---|---:|---:|---:|
| Expert weight `MUL`, eight views, seven `ADD`s | 40 | 0 | 40 |
| `GATED_DELTA_NET` with its state `CPY`, ignoring views | 30 | 0 | 30 |
| `MUL_MAT_ID → MUL` | 40 | 40 | 1 |
| Seven chained `ADD`s starting with two expert views | 40 | 40 | 40 |

**Router selection is not output reduction.** Correction to §4.22: the
`SOFT_MAX` through `DIV` counter is the router. The output reduction is the
`MUL` with seven `ADD`s. Metal counts it once in `ggml_metal_op_bin` and
again in `ggml_metal_op_moe_reduce` for the same dispatch
(`ggml-metal-ops.cpp:4521,6357`). The archived **16,536** counts mean 8,268
reductions in the session, about 40 per graph, not 80. The raw counts stand.

- **Vulkan can fuse the pieces, not the whole reduction.** In a single-token
  mat-vec it can fold the weight into the routed down projection, and
  `ggml_vk_fuse_multi_add` can combine up to nine adds of equal shape if the
  device and alignment permit. All 40 chains survived reordering. Between the
  weight and the expert views Vulkan placed a GLU 39 times and a FILL once.
  A Metal-style matcher added only at dispatch time would miss all 40 on this
  graph. The replay does not say how many partial fusions executed.
- **Vulkan does not write the GDN result straight to cache.** `delta-net-base.cpp:287`
  copies a view of the state tail. Vulkan's `gated_delta_net.comp` writes both
  scores and snapshots to binding 6 at different offsets; `ggml_vk_gated_delta_net`
  binds no separate cache destination. In all 30 cases a SCALE came between GDN
  and the copy in Vulkan's order, ignoring views. Metal binds the destination
  itself and skips the copy (`ggml-metal-ops.cpp:2104`). A port would need to
  preserve the pair during ordering, the score consumer, the tail offset and
  cache strides, not redirect the whole output.
- **Scale of the opportunity, not a speed prediction.** From `perop/qwen4.ops`
  and `results/perop/asahi-qwen4.log`: 40 × (10.16 + 7.68 + 6 × 7.66) µs =
  **2.55 ms** for the unfused reduction. The 30 `copy_of_new_state` copies of
  128 × 128 × 32 floats move 60 MiB of payload and took **0.66 ms** alone
  (30 × 21.87 µs). Do not count the separate incoming state copy. Even counting
  every unfused op, 3.21 ms is 4.9% of §4.17's 65.8 ms op sum. A reduction
  still has to run. Neither GPU fusion speeds the shipped hybrid CPU decode.
  No new shader or hardware run justified on those numbers.

### 4.45 A5: quantised keys and values, correctness and attention at depth

2026-12-17 16:37–16:49. M1 Max, AC, Fedora's Honeykrisp 26.3.2, compute preemption,
LOW queue. `lab/kv.py`, `lab/results/kv/`. Both caches change together. The tools
load the libraries of `lab/llama-paced`, not the last experimental Vulkan build.
The desktop was in use. **The bar is 95% of f16 speed**, on the model's actual
route. A small loss on the isolated prompt op need not mean a small loss on a
request: the graph also has to write, rotate and read the cache.

**Correctness.** One small native case first, then `test-backend-ops test -b
Vulkan0 -o FLASH_ATTN_EXT -p q8_0`, all nodes paced at 50 µs: **450/450**
against the CPU, including mixed types. Then the exported shapes below, on the
normal 8 ms budget: 6 Gemma, 2 Qwen4, 3 Inkling per format, **22/22**. This
checks the same representation on two backends, not its cost in quality.

`llama-perplexity` on the same first two chunks of 2,048 tokens of
`macos/corpus-long.txt` per model and format, clearing state between chunks.
The last half gives 1,023 next-token predictions a chunk. One run each, 0.29–0.60
other cores. The errors are the tool's estimates on individual scores, not a
paired confidence interval.

| Model | f16 PPL | `q8_0` PPL | Change |
|---|---:|---:|---:|
| Gemma | 8.3568 ± 0.6287 | 8.3434 ± 0.6273 | −0.16% |
| Qwen4 | 5.5726 ± 0.3871 | 5.5838 ± 0.3874 | +0.20% |
| Inkling | 4.0840 ± 0.2251 | 4.0828 ± 0.2253 | −0.03% |

- **No large change on this sample.** Not a test of long-range recall, tool
  calls or equivalence on other text.
- The first f16 Gemma run aborted at `ggml-vulkan.cpp:7767` (`ub512/`).
  Unlike ordinary generation, perplexity asks for logits at many positions.
  The paced output product at 512 rows needs 262,144 × 512 × 4 bytes × 5 K
  splits (`2560 / 512`) = **2.5 GiB** of partials, beyond the 2 GiB storage
  buffer range. Both Gemma scores use `-ub 256`, the hybrid scores `-ub 512`,
  all `-b 2048` and one sequence. No change to the server batches.

**Attention alone.** §4.23's node counts, 512-token prompt graph and, on Gemma,
one-token generation. Extend only full-context layers. Give the permuted K and
V views 34 bytes per 32 values instead of 64; leave the Q, mask, sinks and
strides of other tensors alone. `perop/kv-mask.patch` makes the generic test
use b13019's sparse mask generator when the exported op promises a bound on
visible keys. On Qwen4 each row has 2,035–2,051 finite entries, not the
mostly finite random mask of §4.23 and not the model's own top blocks.
One op per graph, 8 ms heavy graphs, two passes in reverse order, 0.24–0.31
other cores. Median ms per graph's attention, f16 → `q8_0` (speed retained):

| Graph | 8,192 cells | 32,768 cells |
|---|---:|---:|
| Gemma prompt | 1,215 → 1,234 (98.5%) | 3,953 → 4,007 (98.6%) |
| Gemma generation | 24.50 → 27.69 (88.5%) | 58.85 → 67.96 (86.6%) |
| Qwen4 prompt | 1,864 → 1,891 (98.6%) | 7,539 → 7,677 (98.2%) |
| Inkling prompt | 2,249 → 2,289 (98.3%) | 5,798 → 5,855 (99.0%) |

- **Only Gemma generates on Vulkan.** Both its windowed and full-context
  single-row ops miss 95%. For 64 queries or more the Vulkan backend can
  unpack both quantised tensors once to f16 scratch before attention
  (`ggml-vulkan.cpp:9661`); it cannot do that for one query. The isolated
  op excludes the surrounding Hadamard rotations and cache writes.
- **Qwen4's sparse hint does not buy a sparse prompt dispatch.** At four
  times the cells the f16 batch takes 4.04× as long, even with the bound
  honoured. `ggml-vulkan.cpp:9597–9725`: `gqa_ratio` starts at one and
  changes only for at most eight queries. The compact-and-gather path
  requires a ratio above one or a single scalar query. At 512 queries
  neither holds, whatever the mask or cache type. Dense attention can
  still skip masked blocks. The 2× threshold in §4.23 alone is insufficient.
  Qwen4's actual selection keeps pools and a tail (`qwen4exp.cpp:889–910`);
  the synthetic row times do not measure how often a whole block is skipped.

### 4.46 A5: what the context limit reserves

2026-12-17, 16:42 and 16:57, same M1 Max. `lab/results/kv/fit.log` and
`fit-one.log`. **A limit is not a prompt length.** §4.26 found no consistent
cost in throughput from reserving 65,536 instead of 8,192 for the same short
request. Actually reading 60,000 tokens took 10–18.5 minutes to the first
token on that boot. A lower limit refuses some of that work; it does not
make the same request faster.

`llama-fit-params -fitp on` sums model, context and compute buffers from
metadata, without loading weights. Its default is wrong for this comparison:
`n_outputs_max = 0` means as many outputs as batch entries. The server with
one slot and no drafting reserves **one** (`server-context.cpp:1248`,
`llama-context.cpp:323`). At 65,536 this changes Inkling's projected host
compute buffers from 7,995 MiB to 1,728, and Qwen4's from 4,234 to 354.
Use the second projection, `fit-one`, with only that parameter changed.

Projected Vulkan + host buffers in GiB, f16 / `q8_0`, not peak system memory:

| Model | 8,192 | 16,384 | 32,768 | 65,536 |
|---|---:|---:|---:|---:|
| Gemma | 5.64 / 5.58 | 5.78 / 5.66 | 6.06 / 5.82 | 6.62 / 6.15 |
| Qwen4 | 35.03 / 34.94 | 35.24 / 35.06 | 35.66 / 35.30 | 36.98 / 36.19 |
| Inkling | 26.57 / 26.21 | 27.43 / 26.49 | 28.41 / 27.61 | 30.97 / 29.53 |

- **Keep the 65,536 capacity on the 64 GB Max.** All three completed 60,000
  on §4.26's ladder without an OOM. The least memory available was 7.85 GiB
  on Qwen4. Not a smoothness guarantee: even after §4.30, Gemma at 32,000
  on this boot fell to 57–59 FPS (§4.40). A 32,768 cap would still admit
  that request. Qwen4 kept 98% of its 8,000-token generation speed at
  60,000; cutting off its long sessions to address Gemma would lose that use.
- **Keep the 12 and 28 GiB visible-RAM boundaries, not a new fit claim.**
  Below 12 the installer sets 16,384 (to 12-21: §4.171); at 12 to under 28 it sets 32,768.
  The Air needed a larger heap even at 16,384 and the gates ran at 8,192
  (§4.14, §4.19). On Gemma, doubling 16,384 to 32,768 costs another 288 MiB
  of projected f16 buffers. No depth ladder on a smaller Mac supports
  raising either tier or picking a new boundary.
- **Inkling at the 32 GB download cutoff is the risk.** At 28 GiB visible,
  even 32,768 projects above that much RAM. Halving 65,536 frees 2.56 GiB
  in the projection, not enough to establish a safe fit. On the 64 GB Max
  with the desktop left alone (§4.26), `MemAvailable` fell from 50.54 to
  22.68 GiB after the first clean parity request at 8,192, and 50.45 to
  19.50 at 65,536. The second requests left 22.72 and 16.87. This is a
  system delta, not the server's RSS. `[INFERENCE]` A 32 GB machine may
  swap even at a much shorter context. Test the hybrid working set there
  before calling any size safe or imposing a new cap on all models.
  The download check is not a runtime memory check.

### 4.47 A5: faster hybrid generation, little change in time to finish

2026-12-17 16:49–17:12. `lab/kv.py server` (`bench.tune`), one new server per
model and format, f16 first. Same boot and libraries as §4.45. One slot of
65,536, LOW queue, active 8 ms budget written directly, shipped batch sizes and
placement. After the parity warm-up, two uncached requests for the first 8,000
tokens of §4.23's corpus, streamed, greedy, EOS ignored. No scripted Chrome.
0.35–0.52 other cores; 43.85–44.89 W beside the loaded servers. All 12 requests
evaluated 8,000 prompt tokens, none reused. One run, two rounds; **not** a
counterbalanced comparison between servers.

Medians of the server's rates, and of prompt plus generation time excluding
model load. f16 → `q8_0`; percentages are speed retained. FPS is the lowest
5 s es2gears window of either pass, before rounding to an integer.

| Model, generated | Prompt t/s | Generation t/s | Server seconds | Prompt FPS | Generation FPS |
|---|---:|---:|---:|---:|---:|
| Gemma, 256 | 248.21 → 239.98 (96.7%) | 14.51 → 13.11 (90.3%) | 49.81 → 52.81 | 108.6 → 109.0 | 117.1 → 119.4 |
| Qwen4, 192 | 141.79 → 141.96 (100.1%) | 14.00 → 14.82 (105.9%) | 70.07 → 69.26 | 103.2 → 103.5 | 117.1 → 117.9 |
| Inkling, 96 | 78.75 → 77.12 (97.9%) | 4.99 → 5.57 (111.7%) | 120.68 → 120.83 | 104.5 → 102.2 | 114.8 → 112.8 |

- **Keep f16.** Gemma fails 95% on generation, in the same direction as
  §4.23 on Metal, though the loss is smaller. Both hybrid models clear the
  speed bar. Neither clears even the 105 FPS prompt floor on this boot,
  with either cache. Qwen4 had 4/21 → 6/20 prompt windows below 105,
  Inkling 1/39 → 2/40. No generation window below 110. The f16 controls
  miss too; the misses cannot be attributed to quantisation alone.
- **On Inkling the prompt cost 2.14 s more and generation took 1.99 s less.**
  Both rounds generated faster, 5.09 / 4.88 → 5.72 / 5.42 t/s. On Qwen4
  14.12 / 13.87 → 15.37 / 14.28 saved 0.74 s of generation. Different
  greedy continuations can route different experts; this measures fixed
  token counts, not identical text. Neither saves 5% on the whole request.
- **The raw KV buffers shrink 46.875%, not the process.** Server log MiB:
  Gemma 1,064 → 565.25, Qwen4 1,600 → 850 including the indexer, Inkling
  2,848 → 1,513. With rotations, recurrent state and compute, the sums of
  the live server's reported buffers at exit fell by **485, 745 and
  1,216 MiB** respectively. Compute buffers in use can differ from those
  projected for a full slot (§4.46). Inkling's first f16 request left
  23.13 GiB available from 54.47 before load, `q8_0` 24.40 from 54.39.
- **One GPU timeout, after the last f16 Qwen4 answer.** `qwen4-kernel.log`
  has one cancellation on DRM scheduler teardown at 16:57:20.177, one
  timeout at .184 and an attempt at recovery. `gpu_timeouts: 2` counts
  two matching lines, as in §4.31. `teardown.txt` preserves the log's
  last write at 16:57:22.175. `[INFERENCE]` Aligning that with the server's
  clock puts the last idle message at 16:57:18.671, the request to stop
  es2gears about 1.5 s later and server cleanup another 2 s later
  (`parity.request`, `gate1.desktop`). The timing fits the gears shutdown;
  the kernel log does not name the client. The harness stopped. After the
  small Vulkan comparison passed again, only the missing cells ran. No
  further incident, no OOM. The Qwen4 pair straddles that recovery, and its
  two rounds disagree: +8.8% and +3.0% (14.12 → 15.37, 13.87 → 14.28), with
  the `q8_0` rounds 7.6% apart. Inkling's are +12.4% and +11.1%.
- **No promotion to the deep server rung or §11.4's release bench.**
  At 32,768 only the isolated ops were compared. A short-prompt session
  with long replies on Inkling is the case to distinguish from this one
  if the hybrid frame problem is resolved. No change to the services,
  installer, or handling of a saved prefix (§4.33).

### 4.48 The runs of 12-16–17 read against 12-14's: the setup is slower since Mesa 26.3.2

2026-12-17, 17:20–18:10. A second opinion before §12: the result files of §4.28 and of
§4.31–§4.47 read against each other, with the package log, the journal and the kernel log. One
request was made, the last row of the table. Every cell of §4.31–§4.47's tables and of
`CHANGELOG.md`'s three `### Measured` tables was checked against its file and reproduces; what
follows is about the controls those tables stand on.

**The same request, three days apart.** The parity request, the same prompt tokens, the shipped
arguments, 8 ms, LOW queue, speculation off. Prompt t/s / generation t/s, worst FPS while the
prompt is read, clean desktop unless it says otherwise:

| | 12-14, Mesa 26.2.8 (`bench.py run`, §4.28) | 12-16–17, Mesa 26.3.2 | Share of 12-14: prompt, generation | The later row's build and section |
|---|---|---|---|---|
| Qwen4, 3,046 tokens | 214.4 / 15.6, 118 FPS | 157.1 and 166.7 / 11.9 and 13.7, 109 FPS | 73–78%, 76–88% | `spec/timing.patch`, §4.31, 23:46 |
| | | 170.6 and 171.9 / 15.1 and 15.7, 110 FPS | 80%, 97–101% | `spec/qwen4-dflash2.patch`, §4.32, 00:07 |
| | | 159.0 and 163.3, 106 FPS | 74–76% | the capture build, §4.39, 15:04 |
| Qwen4, beside Chrome | 200.3 / 15.6, 118 FPS, 1.1% late | 175.7 and 175.4 / 15.7 and 15.3, 111 FPS, 7.9 and 7.3% late | 88%, 98–100% | §4.31 |
| Inkling, 3,393 tokens | 111.1 / 7.6, 119 FPS | 81.6 and 86.1 / 5.8 and 7.1, 104 and 109 FPS | 73–77%, 76–93% | §4.32, 00:17 |
| | | 83.6 and 82.2, 106 FPS | 74–75% | the capture build, §4.39 |
| gemma, 6,792 tokens | 329.8 / 20.1, 120 FPS | 258.5 / 15.7, 114 FPS | 78%, 78% | `perop/coop8.patch` on Fedora's driver, which has no cooperative matrices and so runs the shipped tile, §4.36, 14:04 |
| gemma, beside Chrome | 309.0 / 18.9, 120 FPS, 0.3% late | 276.5 / 16.3, 118 FPS, 4.6 and 4.1% late | 89%, 86% | §4.36 |
| gemma, the installed services | – | 253.2 / 14.1, 110 FPS, generation 120 | 77%, 70% | `lab/llama-paced` behind the router and the governor at 65,536, one round, 17:56, below |

- **What changed between them.** One `dnf` transaction on 12-16 at 18:19: `mesa-vulkan-drivers`,
  `mesa-dri-drivers` and the GL libraries from 26.2.8-1 to 26.3.2-2, and Chrome from
  159.0.8154.58 to .107. A further 70 packages at 23:34 (Python, upower, irqbalance, the SELinux
  policy; no Mesa, KWin, Wayland or kernel package among them), then a reboot. The kernel,
  `patch/`, the units and the installed backend are those of 12-14
  (`lab/llama-paced/bin/libggml-vulkan.so`, sha256 `342d5694…`).
- **It is not the boot's age, its halts or its suspends.** The boot began at 23:35:
  `/proc/uptime`, the end of the boot before it in the journal (23:35:24) and KWin's start
  (23:36:03) agree. The first slow rows were read at 23:46–23:48, before the boot's first GPU
  halt (23:58:11) and its first suspend (01:01). §4.31's "uptime 42 days" was `uptime`
  counting from the clock the machine booted with, 2026-11-04 19:00 until the network set it;
  `who -b` says the same. Later that boot: halts at 00:10:22 (with a fault, §4.32) and
  16:57:20 (§4.47), each after a lab server ended, and three suspends (01:01–08:49,
  08:59–10:45, 12:11–13:26). A2 began three minutes after the last resume. None of this was
  in a result file.
- **The GPU's side fell and the CPU's did not.** Qwen4 generates on the CPU and read 15.1 and
  15.7 t/s at 00:07 against 15.6 on 12-14; every prompt, and gemma's generation, which is on
  the GPU, read 70–89%.
- **By op, weaker.** `perop/tiles.json` (`q-m256c`, 12-12, Mesa 26.2.8) and
  `mesa/products.csv` (`system`, 12-17, 26.3.2) both time nine products under the shipped
  tile: two of gemma's, three of Inkling's, four of Qwen4's. By node count they sum to 695,
  1,752 and 867 ms then and 794, 1,919 and 968 now: 1.14×, 1.10× and 1.12× the time, each of
  the nine more than 5% slower. Another day and boot, and a cap of 32 repeats a graph
  (§4.34): a direction and not a measure. On the same nine the PR's eight-warp cooperative
  tile takes 584, 1,733 and 751 ms, which is 0.84, 0.99 and 0.87 of 26.2.8's time, where
  §4.34 has it at 1.36×, 1.19× and 1.23× the speed of 26.3.2 over all 41.
  (§4.49: the two drivers time these the same in one boot; `q-m256c` was a quiet night's
  reading, and 12-13's on 26.2.8 with the desktop in use is within 3% of today's.)
- **Not shown: that the driver did it.** Chrome changed in the same transaction, the desktop
  draws through the same Mesa, and no row but the last is the installed binary. The Vulkan
  driver is the first thing to test because the products alone, with no desktop in the
  measure, read slower too. `[INFERENCE]`

**What it does to the rows since.**

- **§4.36 and §12.4.** The private driver with eight warps, 321.9 and 16.8 t/s, is 98% and
  84% of what the shipped setup read on 26.2.8. Its +21–25% is over a control at 78%.
- **§4.39 and §12.3.** Both hybrid baselines read 74–76% of 12-14's prompt, and the gains
  quoted are within the day's drift (the notes there).
- **§4.40–§4.42.** gemma at 32,000 tokens held 119 FPS on 12-14 with the cut that reads 57–59
  here, and has 164 / 156 attention submissions of 16 ms or more a pass where 12-14 had 35
  in two: the round itself takes longer. `[INFERENCE]` The waits, the eight rows and the gap were
  measured on a slower GPU path than the one the pacer was tuned on, and may be answers to
  it.
- **§4.45–§4.47.** `q8_0` against f16 is a comparison within the day and stands as one. The
  frames both miss are this section's.
- **§4.31–§4.33.** Passes, acceptances, token ids and tokens reused do not depend on the
  driver. The times do.
- **The controls were lab builds.** §4.39's baseline and §4.40's 16 rows are the capture
  build with its variable unset (`libggml-vulkan.so` `242d8e…`), §4.36's two arms the
  `coop8` build. The installed backend ran §4.33, §4.45 and §4.47 only, on other requests.
- **Attention in rounds has no `bench.py run` on either driver** (§4.30), so the binary that
  is installed has no row of the bench at all. And the bench ran at a context of 8,192 where
  the unit serves 65,536: §4.26's parity rows at 65,536 read 108–116 FPS on that night's
  boot.

**The instruments, changed with this section** (`lab/run.py`, `parity.py`, `bench.py`):

- `machine` in every result has the driver twice, as `vulkaninfo` gives it and as `rpm` has
  it (the first gave nothing in `spec/session-qwen4-*.json`, and the other files of `spec/`,
  `kv/` and `routes/` had no machine at all), the boot's age from the boot clock with its seconds
  suspended, its suspends and the GPU halts the driver has counted (`run.boot_state`), and
  the hash of the paced backend. Each request of `bench.py` has the boot's state again when
  it ended; each server has `server_libs`, the backend and the Honeykrisp library it had
  loaded, by path and hash, read from the process.
- `bench.py run` and `tune` start their servers at the unit's context, 65,536 (`CTX`);
  `c=8192` gives the old rows.
- `bench.py run` has a third block, `installed`: the request through the installed units
  themselves, governor and router, which the lab's server only mirrors. `bench.py installed`
  is that block alone. The governor is not told that somebody is there, so each round
  records what it was pacing for.
- `BENCH_ICD=<file>` gives the bench's servers, and nothing else, another Vulkan driver.

**Through the installed services**, to try the new block: `BENCH_ROUNDS=1 bench.py installed
2026-12-17-installed small`, 17:56, the desktop in use (0.81 cores at work beside the server,
this session's among them), 18.3 hours into the boot with 10.8 of them suspended, three halts
before it and none from it. The router started gemma with `--ctx-size 65536 --n-gpu-layers -1`
and had loaded `/usr/lib64/libvulkan_asahi.so` (`9db58d81…`) and the backend `342d5694…`. The
governor said "in use" and 8 ms before the request and after. 6,792 tokens at 253.2 t/s with
windows of 115, 115, 113, 113 and 110 FPS, 512 tokens at 14.1 t/s at 120 FPS; the warm-up
before it, with no es2gears beside, read the same prompt at 281 t/s (the unit's log). One
round on a busy desktop: it says the installed binary is with the lab builds above, not how
far.

No change to `patch/`, `systemd/` or the governor. What to run is §12.2.

### 4.49 B2, the driver A/B: it is not the server's Vulkan driver

2026-12-17, 18:22–20:50, §12.2 steps 1–4 on a fresh boot (18:07; no suspend in it). The desktop
in use as on any evening: the owner's terminal, Firefox and the agent's own session beside the
server, 0.27–0.46 cores at work in the clean blocks against 0.20–0.22 on 12-14. Backlight at 100%.

**The second driver.** Fedora's `mesa-vulkan-drivers-26.2.8-1.fc45.aarch64`, no longer in the
repositories, from Koji (header and payload digests good, unsigned: Koji's copy), unpacked under
`deps/mesa-26.2.8/` with an ICD file naming its `libvulkan_asahi.so` (`f7211d9b…`; the installed
26.3.2 is `9db58d81…`). `vulkaninfo` through it: Honeykrisp, Mesa 26.2.8. `test-backend-ops test
-o MUL_MAT` and `-o FLASH_ATTN_EXT` on the shipped backend (`build-a3i`, `342d5694…`) through it:
2,909/2,909 and 6,034/6,034 against the CPU (`lab/results/mesa2628/test-*.log`).

**The bench, three arms in one boot.** `bench.py run`, the installed binary at 65,536. Prompt /
generation t/s, worst FPS while the prompt is read, with the share of 12-14's row (§4.28,
Mesa 26.2.8, a context of 8,192):

| Model, block | 26.3.2, 18:23–18:54 | 26.2.8 (`BENCH_ICD`), 19:00–19:19 | 26.3.2 again, 19:20–19:52 |
|---|---|---|---|
| gemma, clean | 252.7 / 14.8, 110 FPS (77%, 73%) | 245.7 / 14.3, 104 FPS (75%, 71%) | 247.6 / 14.3, 112 FPS (75%, 71%) |
| gemma, beside Chrome | 262.8 / 15.5, 115 FPS (85%, 82%) | 262.7 / 15.4, 113 FPS (85%, 81%) | 261.6 / 15.4, 115 FPS (85%, 82%) |
| gemma, installed units | 262.9 / 14.3, 108 FPS (80%, 71%) | – | 258.3 / 14.2, 108 FPS (78%, 71%) |
| Inkling, clean | 93.1 / 6.5, 107 FPS (84%, 85%) | 80.0 / 5.7, 104 FPS (72%, 75%) | 79.5 / 5.8, 106 FPS (72%, 76%) |
| Inkling, beside Chrome | 101.7 / 6.6, 114 FPS (98%, 92%) | 84.2 / 5.7, 109 FPS (81%, 81%) | 83.8 / 6.0, 110 FPS (81%, 85%) |
| Inkling, installed units | 87.8 / 5.6, 97 FPS (79%, 73%) | – | 81.1 / 5.4, 96 FPS (73%, 72%) |
| Qwen4, clean | 155.7 / 13.9, 107 FPS (73%, 90%) | 156.0 / 14.5, 106 FPS (73%, 93%) | 154.8 / 13.7, 107 FPS (72%, 88%) |
| Qwen4, beside Chrome | 160.0 / 13.4, 108 FPS (80%, 86%) | 163.6 / 13.9, 109 FPS (82%, 89%) | 163.8 / 14.0, 110 FPS (82%, 90%) |
| Qwen4, installed units | 191.5 / 14.0, 106 FPS (89%, 90%) | – | 161.6 / 14.2, 100 FPS (75%, 91%) |

`server_libs` in each file names the Honeykrisp library each server loaded; the 26.2.8 arm's is
the private one in all three models.

- **The drivers read the same.** gemma and Qwen4 are within 3% of each other in every block;
  Inkling's first 26.3.2 arm is the arm out of line, not the 26.2.8 one: the repeat of 26.3.2
  reads 79.5 where 26.2.8 read 80.0.
- **By op, the same too.** `tiles.py` on the nine products of §4.48 under the shipped tile
  (`TILES_MIN_SHARE=0.1`), each driver twice, alternating, 20:20–20:24: 810 / 811 ms on 26.3.2
  and 805 / 804 on 26.2.8 for gemma's, 1,992 / 1,993 and 1,986 / 2,015 for Inkling's, 988 / 981
  and 1,041 / 985 for Qwen4's (`b2-m256c*` in `perop/tiles.json`).
- **§4.48's by-op comparison was across desktop states, not drivers.** Its 26.2.8 side,
  `q-m256c`, ran at 02:39 on 12-12. `a0-m256c`, the same products on 26.2.8 on 12-13 with the
  desktop in use (§4.24), read 783, 1,944 and 961 ms: today's are 1.03×, 1.02× and 1.03× that.
- **Not the context.** `bench.py tune small`, gemma alone, clean, two rounds each, at 8,192
  and 65,536, then the same in reverse order: 267.5, 235.4 and 236.9 (8,192 on 26.2.8), then
  239.6 (8,192 on 26.2.8), 234.1 and 238.4. Only the first variant of the first set stands
  out, after a pause; the second set has the two contexts within 2%.
- **Not the desktop's scheduling of compute.** `gate0.py`: pass in all seven blocks, a 2 ms
  job with 0.5 ms gap at 0.68–0.78 duty and 111–120 FPS. `run.py synthetic` with the probe on
  either driver matches §4.9's run with preemption on (12-07): 111–118 FPS from 0.5 to 4 ms
  jobs, the same dispatch counts within 3% (8,552 and 7,814 2 ms jobs in 16 s against 8,494),
  calibration 0.83–0.85 µs an iteration against 0.80 (`lab/results/mesa2628/`). §4.7's table,
  before preemption, is no control for it.
- **What differs from 12-14 that was measured.** The machine draws more for less work. During
  gemma's prompt, 74.5–76.0 W total and 50.6–54.6 W heatpipe against 63.7 and 49.7 on 12-14;
  during its generation, 68.2–70.3 W against 57.3. Idle at 20:45, with fans back at their floor
  (2,316 / 2,501 rpm) and 0.14 cores at work: 36.3 W total and 26.8 W heatpipe, where §4.24's
  idle read 32.6 and 17.0 on 12-13. `[INFERENCE]` About 10 W more in the SoC with nothing of
  the lab running: a GPU or CPU client on the desktop, or a state the SoC no longer leaves. The
  rows to 12-17 kept no fans, temperatures or backlight, so this cannot be put against 12-14's.
- **The Chrome block is faster than the clean one** in every model and arm (gemma 262 against
  248–253), where 12-14's was slower (309 against 330). `[INFERENCE]` A window over the
  desktop's other windows stops their drawing; something under them was drawing.
- **GPU halts.** None in the first two arms. Four later, each a job cancelled on DRM scheduler
  teardown as a server or probe exited: 19:31:28 and 19:45:14 at the end of the repeat's
  installed blocks for gemma and Inkling, 19:56:56 during `gate0.py`, 20:27:12 at the end of
  the first context variant. Rows after the first carry it in `boot`.

**Answer to B2's question.** The slowdown since 12-16 is not the server's Vulkan driver: the
same binary on 26.2.8 and 26.3.2, in the same boot, reads the same by request and by op.
The plan's other branch applies (§12.2, step 4): the desktop's side, or the machine's. What is
left changed the desktop's or the machine's state on 12-16: the desktop's Mesa (GL, EGL, GBM),
Chrome, glibc, and the owner's session (backlight, windows open). Each needs the owner: the
desktop's Mesa or Chrome put back for a sitting, or a sitting with the session's own windows
closed. `run.Power` now records the fans, the SMC's temperatures and the backlight beside the
power, so the next rows can be put against each other on heat.

No change to `patch/`, `systemd/` or the governor. The README's and `CHANGELOG.md`'s numbers stay
those of 12-14 until a sitting reads them again.

### 4.50 What kept the GPU busy: the terminal's working animations

2026-12-17, 21:00–21:30, the boot of §4.49 (18:07), the desktop in use: Tern 0.9.60 with this
session and a second agent in another tab, Firefox, the Plasma panel. Nothing of the lab running
at the start, load average 0.04.

**The GPU was at work with the desktop idle.** The GPU firmware mailbox's receive interrupts
(`406408000.mbox-recv` in `/proc/interrupts`) came at 2,000–2,400 a second, heatpipe power at
23–34 W against §4.24's 17.0, KWin at 2.5–3% of a core. The driver keeps no per-client times in
`fdinfo`, so the client was found by its damage: a KWin script counting `damaged` on every
window for ten seconds (`lab/results/tern/a3i-damage.*`).

| Window | Damage in 10 s |
|---|---|
| Tern, 2016×1214 | 571 and 684 |
| Plasma panel, 2016×62 | 4 and 40 |
| Firefox, the desktop, the video bridge | 0 |

Tern's own `ctl stats` names what asks for the frames: the shimmer on the working row of an
agent's chat, the working tab's face and name, the agents widget's dots, the caret. It had drawn
629,649 frames in 10,973 s of the boot, 57 a second, and draws 60 a second while an agent works
in a visible tab. Every lab row since 12-16 was started by an agent in that window. Not the
window's glass: at an opacity of 100 it draws the same 60 frames for the same 2,130 interrupts.

**By op**, the nine products of §4.48 under the shipped tile (`tiles.py`, `TILES_MIN_SHARE=0.1`),
Tern's motion on and off in turn (`tern ctl reduce-motion`), then capped at 30 frames a second
(`frame_rate`), `a3i-llama` stopped for it. ms a batch, with the frames Tern drew meanwhile:

| Tern | gemma | Inkling | Qwen4 | Frames a second |
|---|---|---|---|---|
| Motion, as it was | 834.3 / 823.2 | 2,035.9 / 2,000.8 | 1,029.9 / 1,015.0 | 54 / 52 |
| Capped at 30 | 796.0 / 789.6 | 1,984.1 / 1,979.0 | 971.9 / 971.6 | 30 / 29 |
| Reduce Motion | 722.3 / 700.5 | 1,809.8 / 1,772.1 | 893.2 / 873.7 | 13 / 4 |
| 12-12, 02:39, a quiet night (`q-m256c`) | 695 | 1,752 | 867 | – |

- 13–15% of the products' time, in every model, and the still rows are the quiet night's within
  1–4%. Half the frames give back a quarter of it: it is not in proportion to the frames.
- With Reduce Motion the mailbox reads 800–1,360 interrupts a second against 2,160–4,035, and
  the heatpipe 12.6–13.2 W against 16.2–24.4 (ten-second means, the other agent at work or not).

**Through the bench**, gemma, Reduce Motion on in Tern's settings:

| | Motion, earlier that evening (§4.49) | Reduce Motion | 12-14 (§4.28, a context of 8,192) |
|---|---|---|---|
| Installed units, governor idle at 16 ms, one round | 253.5–259.4 / 14.1–14.2, 108 FPS | 329.3 / 19.8, 113 FPS | – |
| `bench.py tune small still`, clean, 8 ms, two rounds | 234.1–239.6 / 14.3 | 323.0 (318.6–327.4) / 20.0, 115 FPS | 329.8 / 20.1, 120 FPS |

The prompt is at 98% of 12-14's and generation at 100%. The frames are at 113–115, where §4.26's
rows at 65,536 read 108–116; Inkling and Qwen4 were not run again.

- **What it was.** A window redrawn at 60 frames a second takes 25–30% of a prompt and of a
  token on the GPU, and 6–14 FPS, from a server paced to leave the desktop alone. The pacer
  yields to the compositor by design; what the compositor does with the time is not its to see.
- **Why from 12-16.** `omp` 19.7.0 was installed at 23:36 on 12-16, a minute after the reboot
  and ten minutes before the first slow row; Tern itself was replaced on 12-17 at 08:59.
  `[INFERENCE]` A working indicator that became an endless animation in that update. Which
  version ran on 12-14 was not found. It is not the whole of it: `depth-small.json`'s row at
  8,192, taken at 01:16 on 12-14, is 247.8 / 14.2 t/s at 112 FPS, the slow state to the digit,
  eight hours before §4.28 read 329.8 / 20.1 on a fresh boot. The state came and went with what
  the terminal showed before 12-16 too, and §4.26's ladder was read in it.
- **§4.49's leftovers.** The 10 W at idle and the Chrome block faster than the clean one (Chrome's
  window covers Tern's) are this.
- **What it does to §4.31–§4.47.** Their controls were slow for this reason; §4.48's reading of
  them stands, and what §12.3 measures again is measured with the terminal still.

Changed: `reduce_motion: "on"` in `~/.config/tern/settings.json`, outside the repository. No
change to `patch/`, `systemd/` or the governor. The lab does not yet record the frames of the
windows beside a run; the mailbox's interrupt rate before a run is the cheap reading of it.

### 4.51 B2 closed: the bench with the terminal still

2026-12-17, 21:29–22:15, the boot of §4.49 (3.6–4.0 hours old, no suspend, four GPU halts before
the run), Tern with Reduce Motion on (12–22 frames a second with this session at work, the GPU's
mailbox at 470–730 interrupts a second), a second agent in another tab, 0.18–0.30 cores at work
beside the server in the clean blocks. `bench.py run 2026-12-17-c`: the installed binary at
65,536, three rounds a cell. Prompt / generation t/s, worst FPS while the prompt is read, Chrome's
late frames; in brackets the share of 12-14's row (§4.28, a context of 8,192):

| Model, block | Motion, 19:20–19:52 (§4.49) | Still, 21:29–22:02 | 12-14 |
|---|---|---|---|
| gemma, clean | 247.6 / 14.3, 112 FPS | 322.1 / 20.0, 118 FPS (98%, 100%) | 329.8 / 20.1, 120 FPS |
| gemma, beside Chrome | 261.6 / 15.4, 115 FPS, 5.2% late | 318.3 / 19.2, 118 FPS, 2.5% late (103%, 102%) | 309.0 / 18.9, 120 FPS, 0.3% late |
| gemma, installed units | 258.3 / 14.2, 108 FPS | 339.1 / 20.1, 114 FPS | – |
| Inkling, clean | 79.5 / 5.8, 106 FPS | 109.1 / 7.5, 114 FPS (98%, 99%) | 111.1 / 7.6, 119 FPS |
| Inkling, beside Chrome | 83.8 / 6.0, 110 FPS, 8.8% late | 106.1 / 7.4, 114 FPS, 3.3% late (102%, 104%) | 103.7 / 7.1, 119 FPS, 0.4% late |
| Inkling, installed units | 81.1 / 5.4, 96 FPS | 111.7 / 7.8, 113 FPS | – |
| Qwen4, clean | 154.8 / 13.7, 107 FPS | 206.1 / 15.2, 111 FPS (96%, 97%) | 214.4 / 15.6, 118 FPS |
| Qwen4, beside Chrome | 163.8 / 14.0, 110 FPS, 8.4% late | 199.2 / 15.7, 113 FPS, 5.1% late (99%, 101%) | 200.3 / 15.6, 118 FPS, 1.1% late |
| Qwen4, installed units | 161.6 / 14.2, 100 FPS | 209.1 / 15.8, 110 FPS | – |

The governor was idle at 16 ms in the installed rounds of gemma and Inkling, and idle and in use
(8 ms) in Qwen4's.

- **The speed is back in all three**, by request as §4.50 had it by op: 96–98% of 12-14's prompt
  clean, 99–103% beside Chrome, generation at 97–104%. The clean block is again the faster one.
- **The frames are those of this context, not of 12-14's table.** 118 FPS on gemma, 114 and 111
  on the hybrid models, 2.5–5.1% of Chrome's frames late. §11.4's bar, 118–120 and 0.2–1.1%, was
  read at 8,192; at 65,536 on 12-14 the parity rows read 108–116 (§4.26), in the slow state
  (§4.50). No row at 65,536 with a quiet desktop exists to say what of the 2–7 FPS is the
  context and what the 12–22 frames the terminal still draws.
- **At depth the frames are not back.** gemma at 32,000 tokens (`bench.py tune small
  still-32k:c=65536,tokens=32000,n=64`, two rounds, 22:07–22:15): 171.1 t/s (170.6–171.6), 97%
  of 12-14's 176.6, at a worst window of 93 and 94 FPS, 8 of 37 windows under 104 and a median
  of 113, where 12-14 had none of 71 under 110 (§4.30) and §4.40 read 147.3 t/s at 57–59.
  Generation 12.2 t/s at 120 FPS. `[INFERENCE]` Attention's round is 10.5 ms at this depth
  (§4.29), longer than a frame, so what the desktop draws beside it costs a frame each time,
  and the terminal still draws.
- **One run lost, to the bench.** With `a3i-llama` running before the run, the router kept
  Inkling after its installed block: 32 GB of shared memory with no process's name on it, and
  Qwen4's lab server beside it was killed by the kernel for memory at 21:50:09. `bench.py` now
  has a router that was running before unload its model when the block ends
  (`unload_models`); Qwen4's rows are from a second call. One GPU halt in the run, the fifth of
  the boot, in Qwen4's installed block.

**B2's question is answered.** The slowdown was the terminal's animations, not Mesa, the kernel,
the boot or the patches; with them still the shipped setup reads and generates at 96–100% of
12-14's on all three models. The README's and `CHANGELOG.md`'s numbers stand as numbers of a
context of 8,192. Carried out of B2, as questions of their own and not of a regression: the
frame rate at depth with a desktop that draws (93 FPS at 32,000 tokens), and a clean row at
65,536 on a quiet desktop for the frame bar. No change to `patch/`, `systemd/` or the governor.

### 4.52 B1 shipped opt-in: the governor's slot cache

2026-12-17 22:32–22:40, `lab/results/slots/` (`smoke-turns.txt`, the governor's and the router's
logs, the driver script). What §12.1 asked for, built in the governor rather than beside it:
`--slot-cache-gb N` saves the loaded model's one slot through llama.cpp's own whole-slot save
(`/slots/0?action=save`) before a request that loads another model, before `/models/unload`,
when the governor stops and when `a3i-llama` stops (`ExecStop` asks the governor), and restores
it with the first request for that model when it comes back. Off by default.

- **When.** A save waits for the slot's task to end (the server defers it). A restore goes
  through the router with the model's name, so it loads the model; a model loaded by
  `/models/load` gets its slot restored on its first request, if the slot has had no task.
  A warm conversation pays nothing: no disk round trip on turns to a loaded model, one
  `GET /models` on localhost per request.
- **Compatibility.** A file's name carries a hash of the arguments the router starts the
  model with (but its port), and the size, inode and modification time of every file they name:
  the weights, every shard, the projector, the server binary and every library beside it. A
  changed context, cache type, model or build finds no file; the model's next save drops the
  old one. The server reuses only the prefix the restored slot shares with the new prompt, as
  for a slot that never left, so a restore cannot put one conversation's tokens into another's.
- **Files.** Written under a temporary name, synced and renamed, so an interrupted save leaves
  the old file; leftovers go at the next start. One file a model; least recently used files go
  past the limit. A file the server refuses (400) is removed and the request runs cold.
  `DELETE /a3i/slots` empties the cache; `/a3i/status` reports it.

**Smoke run.** Lab router over gemma and Inkling at `-c 16384`, the lab governor on 18735,
greedy 10-token replies to the third turn of a conversation over 5,490 tokens of this
dossier. What else was at work on the desktop was not recorded, nor the frame rate.

| gemma, third turn | Wall s | Prompt tokens read | Reply as warm |
|---|---|---|---|
| Warm, the model never left | 0.84 | 18 | — |
| Cold after a switch, cache cleared | 20.31 | 5,490 | yes |
| Restored after a switch, slot dir on tmpfs, with the load | 3.70 | 5 | yes |
| Cold after a restart of router and governor, SSD | 19.82 | 5,490 | yes |
| Restored after that restart, file out of the page cache | **2.83** | 5 | yes |
| Restored on the first request after `/models/load` | 1.77 | 5 | yes |
| File truncated: restore refused, file removed, cold | 19.45 | 5,490 | yes |

- The slot was 166.5 MiB with four context checkpoints, 266.5–286.5 MiB with nine. Save
  0.04–0.10 s on the SSD, 0.02–0.08 s of it the sync; restore 2.25 s with gemma's load after a
  restart. Inkling's slot (19–21 tokens, 12.8 MiB) saved and restored with its projector loaded.
- A router restarted with `-c 8192` found no file for gemma; the next switch saved under the
  new key and dropped the old file.
- **Not measured:** a slot at 65,536 tokens, the hybrid models' long slots, the frame rate
  during a save or restore, and GPU halts by switch (§12.1). The turn ran 7× faster on return
  here; §12.1's bar is the returning session including persistence costs, which this meets on
  one model at 5,490 tokens.

### 4.53 B1 step 1: the slot cache at 65,536, three models, with frames

2026-12-17 23:31 to 12-18 01:31, `lab/slots.py`, `lab/results/slots/depth.json` (`depth-run.log`,
the units' journal in `depth-units.log`). Through the installed units at the unit's 65,536 tokens,
the governor's cache on at 32 GiB, es2gears on a clean desktop. Nobody was at the machine: the
governor paced most long reads at the idle budget of 16 ms (`governor` in each row). One round. A
conversation of a shared prefix of 16,000 or 60,000 tokens of `macos/corpus-long.txt` (token ids on
`/completion`, greedy, 64-token answers); turn 2 is turn 1, its answer and a second question. Every
return arm starts from the same saved file: turn 1's, kept aside after the switch and put back,
dropped from the page cache, before the warm, restart and branch arms. `restored` follows the
switch at once, so its file was still in the page cache.

Time to the first token of turn 2, and to its end, in seconds. Cold: a return after a switch with the
cache emptied, the model's load included. Restored: after a switch to another model and back.
Restart: after both units stopped and started. Warm: the model never left.

| Model, prefix | Slot | Save at the switch (sync) | Cold | Restored | Restart | Warm |
|---|---|---|---|---|---|---|
| gemma, 16,000 | 311 MiB | 0.22 s (0.13) | 73.6 / 76.2 | 3.7 / 5.9 | 3.0 / 5.2 | 0.5 / 2.7 |
| gemma, 60,000 | 1,000 MiB | 0.40 s (0.23) | 535.5 / 543.2 | **4.4 / 12.3** | 5.0 / 12.8 | 0.9 / 8.7 |
| Inkling, 16,000 | 994 MiB | 0.37 s (0.24) | 190.4 / 204.1 | 10.6 / 23.2 | 10.5 / 22.6 | 2.7 / 14.8 |
| Inkling, 60,000 | 2,369 MiB | 0.78 s (0.41) | 1,075.8 / 1,107.2 | **19.4 / 49.2** | 18.2 / 48.7 | 9.7 / 40.0 |
| Qwen4, 16,000 | 583 MiB | 0.18 s (0.11) | 123.2 / 127.6 | 15.9 / 20.2 | 13.4 / 17.9 | 0.7 / 5.1 |
| Qwen4, 60,000 | 1,659 MiB | 0.49 s (0.21) | 735.4 / 739.9 | **15.3 / 19.8** | 15.2 / 19.6 | 1.4 / 6.2 |

Worst 5 s es2gears window touching each request:

| Model, prefix | First visit (read cold) | Cold return | Restored | Restart | Warm | Branch |
|---|---|---|---|---|---|---|
| gemma, 16,000 | 108 | 104 | 118 | 117 | 118 | 114 |
| gemma, 60,000 | **37** (median 61) | **28** (median 63) | 115 | 103 | 117 | 69 |
| Inkling, 16,000 | 102 | 101 | 117 | 116 | 115 | 105 |
| Inkling, 60,000 | 81 | 71 | 115 | 115 | 116 | 105 |
| Qwen4, 16,000 | 104 | 81 | 115 | 114 | 116 | 94 |
| Qwen4, 60,000 | 93 | 106 | 117 | 117 | 117 | 83 |

- **A return is 48–122× sooner to its first token at 60,000 and costs no frames.** The restored and
  restart arms reused 60,079 of 60,095 tokens and read 16 or 17. What is left of their time is the
  model's load (about 2.3 s gemma, 7.5 Inkling, 13–14 Qwen4, from the cold arm), the restore, and
  reading the new tokens at that depth: the warm arm's 9.7 s first token on Inkling is its 16
  tokens with attention on the CPU at 60,000. The windows of a return held 103–118 FPS; those of a
  cold read at 60,000 fell to 28 on gemma.
- **Saving costs under 1.5 s.** 0.18–0.78 s at the switch, 0.21–1.44 s in later saves, 0.11–0.59 s
  of it the sync. Files grow with the turns: Inkling's 60,000-token slot was 2,369 MiB after turn 1
  and 2,863 MiB after two more saves with their context checkpoints. Six conversations of 60,000
  on the three models fit in 32 GiB with room.
- **The same answer.** Restored and restart answers were the same tokens in every case, and the
  same as the warm one on gemma and Inkling. Against the cold answer, read in 512-token batches
  instead of one of 16, greedy answers part after 3–15 tokens on gemma at 16,000 and on Qwen4
  (the warm one does too); at 60,000 on gemma and on Inkling at both lengths all four agree. On
  Qwen4 the warm answer, whose slot is one token longer, parts from the restored one after 11 and 15.
- **A branch before the saved point reuses nothing, on all three.** Half the prefix and another
  question read 8,016 or 30,016 tokens with 0 reused, after restoring the whole slot: gemma's
  sliding-window layers and the recurrent layers of Inkling and Qwen4 need a context checkpoint at or
  before the branch, and the server had none there. The restore cost the branch a few seconds
  against a cold read of the half; whole-slot files do not serve an edit that goes back.
- **No GPU halt.** The boot had 6 before and 6 after; the router logged 31 model servers stopped,
  and the six restarts of the units ended six more.
- **The cold read at depth is where the frames go.** gemma reading 60,000 cold held 108–119 FPS in
  its first minute and a median of 46–48 in the second half of the read, at 112.7 t/s on average,
  mostly at the idle budget of 16 ms (§4.51 read 93 FPS at 32,000 with the desktop in use). That
  is the pacer at depth, not the cache: it is the case the cache takes off the desktop for a
  return, not one it fixes.
- `busy_cores` in the file is the whole machine, the model's server included: 0.6–6.3 cores.

**§12.1's bar is met at 65,536 on all three models:** a return finishes sooner including the save,
the load and the restore, with no frame or halt regression, and the same answers. Open: a branch
needs checkpoints the server does not keep, the frame rate of the first cold read at depth (§4.51),
and a second round on a desktop in use.

### 4.54 The macOS agent trace by request: what 92% reuse leaves

2026-12-18 11:41–13:25 by the log's clock, macOS, the runs of §11.5 and of
`lab/README.md` "Voxel holiday card". Read from Splash's request log and oMLX's counters, kept in
`lab/results/voxel/` (`splash-requests.log`, `omlx-stats.json`), and from the two agents' session
files, which are not kept. No new run: one run a configuration, no frame trace, no Asahi row. Sums
are over the log's `Done` lines for requests 9–170, Pi's and omp's two tasks each; three cancelled
requests are left out. Prefill is the log's `own prefill`, generation is each request's output
over its reported rate.

| | Pi, card | Pi, video | omp, card | omp, video |
|---|---:|---:|---:|---:|
| Requests | 47 | 38 | 59 | 15 |
| First request to last answer | 26:11 | 39:15 | 24:39 | 5:18 |
| Input tokens | 628,698 | 679,149 | 1,020,439 | 330,468 |
| Reused | 89.2% | 96.1% | 91.7% | 92.6% |
| New tokens read | 67,834 | 26,349 | 84,279 | 24,420 |
| Output tokens | 17,793 | 8,877 | 17,130 | 2,885 |
| Prefill, s | 475.6 | 224.0 | 643.1 | 187.6 |
| Generation, s (mean t/s) | 678.5 (26.2) | 381.5 (23.3) | 728.1 (23.5) | 114.2 (25.3) |
| Model at work, share of the time | 73% | 26% | 93% | 95% |

All 159 requests: 2,658,754 tokens in, 2,455,872 reused (92.4%), 202,882 read in 1,530 s, 46,685
generated in 1,902 s at 4.6 tokens a decode cycle. oMLX's own counters at 13:24, the trial requests
before Pi's run included: 164 requests, 92.0% reused, 1,604 s and 2,335 s.

- **With 92% reused, reading is still 45% of the model's time, and a tenth of the requests hold
  most of it.** By the tokens a request had to read:

  | New tokens | Requests | Tokens read | Prefill, s | Share of prefill | Median first wait, s | t/s |
  |---|---:|---:|---:|---:|---:|---:|
  | Under 512 | 110 | 15,772 | 229.6 | 15% | 1.5 | 69 |
  | 512–4,095 | 33 | 40,649 | 359.7 | 24% | 9.5 | 113 |
  | 4,096 and more | 16 | 146,461 | 941.1 | 61% | 52.7 | 156 |

  The 63 requests under 128 new tokens waited a median of 0.88 s at any depth to 24,500. A
  screenshot is 1,047–1,071 tokens and 9.4–12.7 s; two are 15.6–19.6 s.
- **The cold read is the ordinary part.** The 16 long reads ran at 135–185 t/s, the four that
  began past 12,000 tokens at 135–138, with the Neural Engine taking part of the feed-forward layers (58.7 ms
  against 75.8 ms on the GPU alone for a 768-row layer, by the engine's own calibration), an int8
  KV cache and bf16 activations. The thermal state went between nominal and fair 20 times and no
  further. a3i reads its three models at 110–331 t/s (§11.1), and reading a full window of 23,184
  tokens took the Mac 150 s too. What is out of reach is the rest: a dense 27B model generating at
  24.5 t/s on average, where the only row then for that model under Asahi was Ollama on the CPU at 18.0
  and 3.0 t/s (§4.2): 8.7× and 8.2×. Two of the three models a3i ships have 3–4B parameters active
  a token by their names; the three generate at 7.6–20.2 t/s. On the two models both systems ran, Splash is 3.1–3.9×
  a3i's prompt and 4.7–6.7× its generation (§4.15, §11.1; another engine and quantisation). No
  Vulkan row for the 27B on that boot: the matched run back under Asahi is §4.57.
- **Why drafting pays there and not here.** The warm-up measured a decode step at 107.8 ms for 2
  rows, 132.5 ms for 8 and 208.3 ms for 16 (`Decode step costs of 1 lane`; the reading of its
  fields is `[INFERENCE]`): four times the rows for 23% more time. Under a3i a verification pass of
  two tokens on Qwen4 cost 1.9× a pass of one, and of three 2.4× (§4.31), with the small batch
  placed on the CPU (§4.32). `[INFERENCE]` 24.5 t/s at 4.6 tokens a cycle is a cycle of 188 ms; a
  step of 108 ms a token would give 9.3 t/s, so drafting is worth about 2.6× there. The cost of a
  verification batch by its width is the measure to bring back, not the draft.
- **Sixteen long reads, eight causes, none of them new work:**

  | Cause | Requests | New tokens | Prefill, s |
  |---|---|---:|---:|
  | Pi's summary requests | 35, 36, 53, 78 | 23,990 | 137.8 |
  | Pi's first request after a summary | 37, 54, 79 | 31,630 | 189.6 |
  | Pi, one tool result of 5,969 tokens | 51 | 5,969 | 44.1 |
  | omp's opening prompt | 95 | 6,575 | 37.6 |
  | omp's first request after Snapcompact | 132, 167 | 24,661 | 163.9 |
  | omp's handoff summary | 141 | 23,184 | 150.4 |
  | omp's first request after the handoff | 142 | 6,039 | 39.0 |
  | omp, history changed behind the last turn | 151, 153, 156 | 24,413 | 178.6 |

  Managing a 32,768-token window cost 859 s of reading and 220 s of writing summaries: 31% of the
  model's 3,433 s. §11.5's table has four of these rows.
- **A summary asked as a new prompt is a full cold read.** omp's handoff sent the history as a new
  prompt: `nothing matched`, 23,184 tokens, 150.4 s to the first token, 240 s in all. omp's own
  composer predictions sent the same history with 288–310 tokens appended and had their first
  token in 3.7–4.6 s at 8,000–21,000 of depth. Pi's summaries were new prompts too (32 tokens
  matched) but of 4,955–8,213 tokens, 27.6–50.1 s. `[INFERENCE]` A summary requested as one more
  turn of the cached conversation would wait about as long as a prediction did.
- **Dropping one screenshot from history cost six times reading it.** Requests 151 and 153 came in
  one and two images short of the request before plus its result, and reuse ended at 12,416 of
  20,053 and 20,505 tokens: 55.3 and 59.1 s. omp's session file marks earlier reads of a file read
  again `[Superseded by a newer read of this file]`; that this replacement is the edit is
  `[INFERENCE]`. The next prompt, the user's video request, broke at the same place for 64.2 s
  more, cause not read. About 3,100 tokens of room for 179 s.
- **Reuse ends at a restore point, not at the first changed token.** The log gives both:
  `KV matched 672 tokens past the last state`, `cached 12,416`. The prompts of 151, 153 and 156
  agreed with the cache to about 13,088, 13,120 and 15,840 tokens and were read again from 12,416,
  the end of the prompt that followed the handoff. After a compaction reuse fell to the agent's
  fixed prefix of system prompt and tools, 1,536 tokens for Pi (opening prompt 1,647) and 6,400
  for omp (6,575), so the engine holds a state inside the first prompt. That is §4.53's branch
  under another engine: there llama.cpp reused nothing of 8,016 or 30,016 tokens for want of a
  checkpoint at or before the branch. `[INFERENCE]` Under a3i a compaction would read the fixed
  prefix again as well: three times 6,400 tokens for omp here, three times 1,536 for Pi.
- **The two agents.** omp's fixed prefix is four times Pi's. It costs once (37.6 s against 12.3 s
  to the first token) and is a quarter of the 24,576 tokens before compaction: Snapcompact left
  19,195 and the next compaction came nine requests later. The card took omp 62% more input tokens
  than Pi for the same output within 4%, and 24% more tokens read. omp was served for 93% of its
  time, so its run is the model's speed; Pi's waited on the operator and on a 300 s timeout. omp
  had read Pi's card first (§11.5): not a comparison of the agents' work.
- **Side requests.** omp sent two title requests of 575 and 604 tokens that shared nothing with
  the conversation, and the conversation's next request still found 7,072 of 7,728 tokens. Beside
  them it waited 5.2 s on another request's prefill and 1.1 s on its decode; a cancelled
  prediction still cost the video request 8.2 s. Whether the unit's one slot and its 8,192 MiB of
  prompt cache in RAM (§12.1) bring a conversation back after such a request is not measured.
- **What the engine's log has that ours lacks.** One line a request: input, reused, where and why
  reuse ended (three reasons here: 144 `prompt parts from the cache`, 20 `KV matched … past the
  last state`, 7 `nothing matched`), tokens matched past the restore point, the wait to the first
  token split into its own prefill, another request's prefill and decode, tokens a second and a
  cycle, a hash of the tool set that tells the clients apart, and the thermal state. Every finding
  above is read from those lines. llama-server returns `cache_n` and `prompt_n` with a reply and
  the governor now records both (§12.7), not the reason reuse ended.

**llama.cpp's Metal on the same model is §4.55:** 80.0 and 7.3 t/s, so Splash reads that model
at about twice Metal's speed and generates at 3.3×.

**Read.** On the same M1 Max the distance in speed is as large as it looked, and larger for
generation than for the prompt. But a quarter of this trace's model time (941 s) was long reads
that the clients caused and a cache with restore points only shortened, and that share is open to
a3i without a faster dispatch: a restore point at the end of the fixed prefix, a miss that is
visible when it happens, and the frames a rebuild costs, which the Mac did not have to count.
§11.5 takes the additions to the replay.

### 4.55 Qwen3.8 27B on Metal: the row for §11.6

2026-12-18 14:11–14:52, macOS 27.2.1, `metal.py run qwen38 qwen38 …`, `lab/results/metal/qwen38.json`
(`qwen38.log`, `qwen38-preconditions.txt`, the two server logs). b13019 on Metal, all on the GPU,
`unsloth/Qwen3.8-27B-GGUF` UD-Q4_K_XL (§11.6 has the file). Three rounds a row, `macos/frames`
beside it. **On AC except for about two minutes at the start**, with no measurable effect on
the results, per the owner. `machine.power` and `qwen38-preconditions.txt` report only the
source at startup. Tern open, oMLX and Splash idle with their own copy of the model loaded
(about 8 GB resident), load average 5.0, 3 h 52 min after boot. The GPU drew 32–33 W and its
mean clock while on was 1,156–1,164 MHz for the prompt and 933–992 MHz generating.

| Request | Prompt t/s | Generation t/s | First token | Worst frame window | Footprint |
|---|---|---|---|---|---|
| Parity: 3,046 tokens, 192 generated, context 8,192 | 80.0 (79.5–83.2) | 7.3 (7.2–7.5) | 38.1 s | 110 | 1,135 MB |
| The same, 512 generated | 80.8 (76.1–82.8) | 7.5 (7.3–7.5) | 37.7 s | 105 | 1,135 MB |
| 6,575 tokens, 64 generated, context 32,768 | 78.8 (77.8–79.1) | 7.5 (7.2–7.6) | 83.4 s | 116 | 5,869 MB |
| 12,795 tokens | 75.6 (74.9–77.9) | 7.5 (7.4–7.5) | 169.2 s | 114 | 5,478 MB |
| 23,184 tokens | 72.4 (72.3–73.5) | 7.1 (7.0–7.2) | 320.0 s | 111 | 4,829 MB |

- **Splash against llama.cpp's Metal, the same model and machine** (another quantisation, an int8
  KV cache, the Neural Engine and a draft on Splash's side, §4.54): 6,575 tokens in 37.6 s against
  83.4 s, 23,184 in 150.4 s against 320.0 s, so 2.1–2.2× on the read; 24.5 t/s drafted against
  7.3–7.5, 3.3×. `[INFERENCE]` Splash's step without a draft, about 9.3 t/s, would be 1.2–1.3×.
- **The prompt loses a tenth from 3,046 to 23,184 tokens**, 80.0 to 72.4 t/s; generation does not
  move. The server used 0.01–0.03 of a core: all of it is the GPU.
- The third-party 131 and 12.3 t/s for a 27B Q4_K_M on this chip (§4.3) were not met: 61% and 59%
  of them. The reason for the difference was not measured.
- **For §11.6** this is the parity bar in §4.15's sense: 80.0 and 7.3 t/s. a3i's installed setup
  reads its three models at 38–71% of Metal's prompt (§11.1).

### 4.56 The machine's own boot repaired by a model on it

2026-12-18 16:31–16:49, the first Asahi boot after the owner applied the pending macOS update under
macOS. The update had blessed macOS as the default boot volume again, so the machine came up in
macOS until Asahi was chosen at the boot picker. Back in Asahi, the owner asked Pi, an agent
harness, running on the installed setup (governor on 8088, router, at 65,536) to make Asahi the
default again. No network model was used. `lab/results/asahi-bless/`: `transcript.txt` (the turns
and the commands run; their output left out), `server.log` (the server's timings and slot lines).
No frame counter ran; the desktop was in use, the owner answering the sudo prompts.

- **Gemma E4B failed it.** Four commands in its first session (16:32–16:33): it read
  `/etc/default/grub`, found `GRUB_DEFAULT=saved` and answered that the running system was
  already the default. On Apple Silicon the firmware picks the volume before GRUB runs.
- **Qwen4 35B-A3B did it** in a second session, 16:33:50–16:49:00, 15 min: 18 commands over 11
  turns. It found `SUDO_ASKPASS` set to `ksshaskpass` and ran every privileged command through
  `sudo -A`, so a KDE password prompt came up for each; read the ESP, the EFI `Boot*` variables
  and `BootOrder` (already Fedora's first) and said that on this machine `BootOrder` alone does
  not decide; found the `asahi-bless` package installed (since 11-14), read its help, listed the
  volumes (`Macintosh HD` selected, `alx` the other), ran `asahi-bless --set-boot alx -y` and
  checked with `--get-boot`: `alx`. The two boots since came up in Asahi.
- **Server side** (`server.log`): 11 generations, 10,114 tokens in 673.7 s, 15.0 t/s
  (13.7–16.3); 14,805 prompt tokens read in 141.3 s, the largest read 5,720 tokens at 99.8 t/s;
  every turn after the first took its slot by prefix (Pi counts 121,090 tokens taken from the
  cache). Generation was 74% of the session's time, reading 15%; the rest was the commands and the
  owner at the password prompts. Generation is 99% of §4.51's clean Qwen4 row, 15.2 t/s,
  with the desktop in use (budget 8,000 µs).

The machine was in use the whole time and the task was one a user would otherwise take to
a network model or a forum: a firmware setting outside the operating system, behind root. It was
done on the machine, by the machine, at 15 t/s.

### 4.57 B6: Qwen3.8 27B on Asahi, faster answers on the GPU at the expense of frames

2026-12-18 17:58–20:21, M1 Max, AC, Mesa 26.3.2, preemption on. Tern with Reduce Motion on and
the lab dashboard open throughout. §11.6's file checked by SHA-256, b13019 `7f6ead1` with the
three shipped patches, LOW queue, fixed 8 ms, one slot. `bench.py tune` on the lab server,
not through the router. The installed governor stayed up; its loaded model was unloaded first.
`lab/results/bench/tune-qwen38.json`, `qwen38-preconditions.txt`, `qwen38-asahi.log` and
`gate1-qwen38-tune-*.log`. Two rounds a cell, 22 requests excluding warm-ups. `cache_n` zero
and the token counts as asked in every one. No GPU timeout, fault or OOM kill; two halts on
the boot before and after, no suspend.

**Placement.** The CPU load check (`--device none`, four batch threads) passed: 466 in, 16 out,
8.1 / 4.8 t/s. Not a parity row. Below: §4.55's 3,046 tokens, no Chrome workload. Hybrid is
the unit's split for this 16.4 GiB file: batches of 512 or more can go to the GPU, generation
on six CPU threads. All GPU is `-ngl -1`. Medians of server timings, read plus generation for
the total, no load. Frames: lowest 5 s es2gears window reading / generating. Other cores:
work beside the server. Metal: three rounds with `macos/frames`, on AC except for the first
two minutes or so (§4.55).

| Setup | Context | Out | Prompt / generation t/s | Read / total s | Worst FPS | Other cores |
|---|---:|---:|---:|---:|---:|---:|
| Metal (§4.55) | 8,192 | 192 | 80.0 / 7.3 | 38.1 / 64.3 | 110 / 117 | – |
| Hybrid | 8,192 | 192 | 36.5 / 3.4 | 83.4 / 139.8 | 93 / 114 | 0.41–0.58 |
| All GPU | 8,192 | 192 | 35.9 / 5.0 | 84.9 / 122.7 | 110 / 75 | 0.33–0.37 |
| All GPU | 8,192 | 512 | 36.1 / 5.0 | 84.5 / 186.3 | 95 / 60 | 0.30 |
| Hybrid as shipped | 65,536 | 192 | 36.6 / 3.3 | 83.2 / 140.3 | 82 / 117 | 0.54–0.62 |

- **All GPU finished 12.2% sooner at 8,192, entirely in generation.** Reading took 1.5 s
  longer. Every one of the 14 generation windows was below 84 FPS. With the answer extended
  to 512, all 40 were below 85 FPS. The worst window was not typical (59.6); the second
  round alone ran at 81.5–83.9 FPS. This is a sustained cost of generation on this path,
  unlike §4.15's three models. Not a reason to put the routed models' generation on the GPU.
- Hybrid at 65,536 took within 1% of its 8,192 total and left 27.9 GB available or more at
  request end. Its 82 FPS was the first window of the second prompt. Neither setup met
  §11.4's frame bar. GPU generation drew 79.6 W for the machine against hybrid's 66.6 W on
  the 192-token request at 8,192.

**The agent's lengths, not the agent's history.** Faster setup by total time, all GPU, at
32,768. The first tokens of the long corpus from an empty prefix, 64 generated. The 12,795
of Splash request 132 followed 6,400 reused tokens; this one, like Metal's, starts at zero.
Chrome late: share of its intervals over 12.5 ms, median of the two rounds per phase.

| Input | Desktop | Prompt / generation t/s | Read s | Worst FPS, prompt / generation | Chrome late %, prompt / generation | Other cores |
|---|---|---:|---:|---:|---:|---:|
| 6,575 | No Chrome workload | 34.5 / 4.7 | 190.6 | 93 / 55 | – | 0.30–0.35 |
| 12,795 | No Chrome workload | 31.6 / 4.4 | 405.5 | 100 / 71 | – | 0.31–0.36 |
| 23,184 | No Chrome workload | 27.5 / 3.8 | 842.4 | 99 / 58 | – | 0.33–0.38 |
| 6,575 | Scrolling | 32.0 / 4.6 | 205.9 | 83 / 68 | 8.0 / 44.5 | 0.50–0.73 |
| 12,795 | Scrolling | 28.7 / 4.2 | 447.3 | 33 / 53 | 12.2 / 49.7 | 0.50–0.58 |
| 23,184 | Scrolling | 25.2 / 3.6 | 922.0 | 33 / 42 | 13.5 / 72.7 | 0.54–0.59 |

- Without Chrome the 23,184-token read took **843.5 / 841.4 s**, against 320.0 s on Metal.
  That is 38% of Metal's prompt rate, after 45% on the short request. At this depth generation
  was 54% of Metal's. Splash's 150.4 s was a different engine and input (§4.54).
- **Chrome saw the loss too.** At 23,184 it counted 71.8 / 73.6% late during generation.
  During prefill the rounds differed: 8.0 / 19.0% late, es2gears minimum 71 / 33 FPS.
  The second pass also read slower at every length. Both stand. The GPU mailbox read 560
  interrupts/s over ten seconds **after** Chrome and the server exited, not during those
  windows; it cannot say what else was drawing then. At least 27.8 GB available at request end.
- **First body byte is not first token.** On the long streamed requests it arrived at
  30.005–30.143 s on Asahi and 30.109–30.669 s on Metal. b13019 sends a `:` SSE comment after 30 s
  of silence (`server-context.cpp`, `sse_ping_interval`). On the unstreamed parity request
  the first byte arrived at the end. The read column is `prompt_ms`, not a measured time
  to first visible output. B6 must time the first useful delta separately.

**Decision.** Keep the hybrid preset. The faster GPU token loses the desktop, even at short
context. The next performance measurement is the dense model's prompt and one-token graphs
separately (§11.6), with actual placement and submission times beside presentations for
generation. Do not infer a kernel or driver cause from FPS, or enable a draft. For §13.1's
recorder keep the first useful delta apart from server time and the ping. This cold comparison
does not measure a cache policy or pass Gate 4.

### 4.58 B7: one lab server on two drivers

2026-12-18 21:01–21:02, M1 Max. Correctness only. `lab/results/b7/traced/smoke.json`
has the source and binary hashes, build flags, libraries from `/proc`, dispatches
and B6 records. `honeykrisp.py` built §4.34's exact base and PR revisions from
the two checked archives, with Clang 23.1.6 and Meson 1.12.1, under `deps/b7/`.
`b7-server` built b13019 `7f6ead1` with all four local patches, including B6,
`perop/b7.patch` and the test guards. LOW queue, 8 ms, preemption on.

- Against the CPU: f16 × f32 (m 100, n 128, k 32), then Gemma's q4_0
  `ffn_gate-0` and `FLASH_ATTN_EXT` `node_1208` and `node_32` (one and
  512 rows). All four passed on **each** of the base, PR with matrices
  disabled, PR with matrices enabled and Fedora 26.3.2 without an override.
  Attention dispatched the scalar shader throughout. This avoids §4.36's
  compiler crash; it does not fix it.
- The PR dispatched the cooperative module on both products, the other
  three arms the scalar module. All used 256 threads, subgroup 32, 64 × 64
  blocks, 16 × 32 per warp. The cooperative tile was 8 × 8 × 8. The small
  product's disassembly has **32 `simd_matrix_fmadd16`** instructions
  (`coop8-small.log.gz`), a static count, not a speed measurement.
- The same server and Vulkan backend (`5275fbe95646…`) mapped the PR
  (`88f0e7d74193…`) and then Fedora (`9db58d81fd7d…`). One greedy Gemma
  E4B request each through a private governor: 111 in, token IDs
  `1657, 108, 818, 4077` out on both. The lab governor received B6's
  cold read, zero reused, checkpoint 107 and capacity 8,192 on both.
  The server trace shows cooperative products on the PR, scalar on Fedora,
  and scalar attention on both. Not a cache-policy or model-quality test.
- `first-build/` (AC, 0.27–0.74 other cores) stopped after the PR answer:
  server verbosity 3 hid the ggml dispatch lines. `traced/` used level 4
  (battery, 0.34–0.80 other cores). Tern with Reduce Motion and both
  dashboards open. Two GPU halts on the boot before and after, no new
  timeout, fault or OOM kill. Inkling unloaded through the governor and
  loaded again; neither installed service restarted. No frame or speed
  comparison. No Qwen3.8 result yet.

### 4.59 B7: Qwen3.8 27B spends most of both graphs on different kinds of product

2026-12-18 21:11–21:21, M1 Max, AC, Tern with Reduce Motion and both
dashboards open. `lab/perop/qwen38.ops`, `lab/results/perop/qwen38/`.
§4.57's UD-Q4_K_XL checked by SHA-256. §4.58's **Fedora** path: Mesa 26.3.2,
B7 backend `5275fbe95646…`, LOW queue, 8 ms for heavy graphs, preemption on.
One profile, no driver comparison. Other CPU cores: 0.30 checking, 0.32
timing, 0.36 / 0.44 during the two placement probes. Two GPU halts on the
boot before and after; no new timeout, fault or OOM kill. Inkling unloaded
through the governor and loaded again. No frame probe.

**Isolated Vulkan work.** §4.17's method, at the lengths of the 3,046-in /
192-out all-GPU control. Pad the batch-weighted mean prompt depth and
mid-answer depth to 256. One output from each graph. All 142 nonempty shapes
matched the CPU first. At most 32 repeats per graph, at least one second per
shape, random inputs; 81 prompt shapes, 75 generation shapes, 14 shared and
timed once. Each column is time per shape × its own node count. Neither
column measures a server or hybrid CPU time.

| Work | Prompt, 512 tokens at 1,792 cells | Generation, one token at 3,328 cells |
|---|---:|---:|
| 497 dense `MUL_MAT` nodes | 11,910.6 ms (88.8%) | 170.8 ms (78.4%) |
| Of those, q5_K / iq4_xs | 6,495.3 / 2,972.9 ms | 78.9 / 52.9 ms |
| Of those, feed-forward projections through width 17,408, all types | 7,963.6 ms (59.4% of graph) | 113.3 ms (52.0%) |
| 16 flash attentions | 842.1 ms (6.3%) | 9.7 ms (4.4%) |
| 48 gated delta nets | 436.2 ms (3.3%) | 3.2 ms (1.5%) |
| All 2,297 timed nodes | 13,415.2 ms | 217.8 ms |
| Sum as t/s / §4.57's all-GPU server t/s | 38.2 / 35.9 | 4.6 / 5.0 |

Each export also has 96 zero-element copies, not timed. The sums ignore
fusion, copies between backends, sampling and graph setup. Attention's
mask is random. Short repeated graphs include host overhead. **Do not
subtract the sum from the server time to estimate waits.** In particular,
generation's sum is already 10% longer than the server's time per token.

**Which nodes ran where.** `placement.json`, `gpu.nodes`, `hybrid.nodes`:
one request each at 8,192, the first 512 tokens of the long corpus and
two greedy tokens (`471, 1368` both times). No warm-up or checkpoints:
the latter would split off the last four prompt tokens and put the rest
below the hybrid offload threshold. This probes the two widths, not the
chunking or depth of a whole §4.57 request. Count nonempty compute nodes
in the scheduler's successful splits, not reservations, kernel dispatches
or fences. All 497 products matched the export by type and (m,n,k) in
each graph on each setup.

| Setup | Graph | Splits | Vulkan nodes / products | CPU nodes / products |
|---|---|---:|---:|---:|
| All GPU | Prompt | 2 | 2,293 / 497 | 1 / 0 |
| All GPU | Generation | 2 | 2,005 / 497 | 1 / 0 |
| Hybrid | Prompt | 1,071 | 1,868 / 493 | 426 / 4 |
| Hybrid | Generation | 1 | 0 / 0 | 2,006 / 497 |

- Both live graphs lack one each of the export's `DUP`, q4_K `GET_ROWS`
  and `SET_ROWS`. Generation also lacks 96 each of `CPY`, f32 `GET_ROWS`
  and `FILL`. On all GPU the only CPU node in either is a q4_K embedding
  lookup. Hybrid puts the four one-column products of the prompt (the last
  feed-forward layer and output head, all q6_K) on CPU. All 493 wide products,
  16 flash attentions and 48 gated delta nets of that prompt go to Vulkan.
- **Prompt:** the 493 products with 512 columns account for 11,902.4 ms.
  q5_K and iq4_xs together are 79.5% of product time across the graph.
  `tiles.ops("qwen38")` at 1% selects 19 shapes covering 95.4% of that
  time. Compare Fedora, base, PR scalar and PR cooperative on the same
  shapes and counts. Require CPU agreement and §13.2's 1.3× before any
  server performance comparison. This single profile is not that control.
- **Generation:** all 497 products have one column. The largest weight
  operand is 1,042,944,000 bytes, below the device's 2,147,483,647-byte
  storage-buffer range. For these quantized weights b13019's `ggml_vk_mul_mat`
  takes `ggml_vk_mul_mat_vec_q_f16`, not the cooperative tile. The operands
  sum to 16.57 GB per graph, not a measurement of memory traffic.
  `tiles.ops("qwen38", "generation")` selects 20 shapes covering 95.3%.
  Check the vector kernels and §13.2's synchronisation question separately.
  Nothing here identifies the cause of the frame loss in §4.57.

### 4.60 B7: the 19 dominant Qwen3.8 prompt products on four settings

2026-12-18 21:28–21:36, M1 Max, AC, Tern with Reduce Motion, governor and lab
dashboards open. `lab/b7_products.py qwen38-products`, `lab/results/b7/qwen38-products/`.
One fixed list from §4.59: each shape at least 1% of that profile's prompt
product time, 442 nodes, 95.4% of product time. Not 95.4% of the whole prompt.
No model server, frame probe or generation timing.

- Same B6-capable build, §4.58's Vulkan backend `5275fbe95646…`, LOW queue,
  preemption, 8 ms on heavy graphs, 32 repeats at most per graph. Time each
  product alone for at least a second with random data, multiply by its count
  in the 512-token prompt graph and sum. Two rounds, driver order reversed.
  `products.csv` has all 19 shapes, counts and µs/run. Ratios below divide
  the means of the sums, not the mean of 19 ratios.
- All four small products, **76/76** exported products and **8/8** attention
  checks matched the CPU before timing. Each process mapped the expected
  backend and driver (`products.json`). The test traces show the 64 × 64 × 32
  block, eight 16 × 32 warps, all 19 cooperative modules on `coop8` and
  scalar on the other three settings. Both attention shapes stayed scalar.
  Tracing off for timing. The PR's cooperative path also converts the f32
  activations to f16. Its gain over PR scalar is the gain of that entire
  path, not of an instruction alone.

| Driver | Weighted ms, first / reverse | Mean ms | Speed vs Fedora | Other cores, first / reverse |
|---|---:|---:|---:|---:|
| Fedora 26.3.2, default loader | 11,812 / 11,616 | 11,714 | 1.000× | 0.32 / 0.54 |
| Private base `7cda7850ed` | 11,703 / 11,244 | 11,474 | 1.021× | 0.44 / 0.28 |
| PR `f852e0958e`, matrices disabled | 11,008 / 10,595 | 10,802 | 1.084× | 1.10 / 0.34 |
| Same PR, cooperative | 8,805 / 8,704 | 8,755 | **1.338×** | 0.76 / 0.34 |

**Pass on this list.** 1.341× / 1.334× against Fedora, 25.3% less time
by the means. The private scalar path alone was 1.062× the private base;
cooperative gained **1.234× over scalar on the same driver**. Fedora's
mean time was 3.1% above §4.59's 11,363 ms on these rows. Both rounds
stand. No new GPU halt, timeout, fault or OOM kill; Inkling loaded again
and the installed services and desktop driver unchanged.

- Cooperative had the lowest two-round mean on every shape. q5_K and
  iq4_xs accounted for **82.3% of the 2,959 ms saved** over Fedora.
  The largest saving was q5_K 5,120 → 17,408 × 57: 913 ms. The largest
  ratio was q8_0 5,120 → 48 × 96: 1.72× but only 67 ms saved.
- This clears the product gate for a **lab** server comparison. It is not
  a 1.338× server speedup. The other products, non-product work, copies,
  generation and desktop remain outside this measurement. Check short
  greedy token IDs on the two drivers before timing. No release or change
  to the hybrid preset.

### 4.61 B7: Qwen3.8 read faster, generation still lost the desktop

2026-12-18 21:47–22:10, M1 Max, AC, preemption on, Mesa 26.3.2 for the
desktop throughout. One run of `lab/b7_turn.py qwen38-turn` after §4.60.
`lab/results/b7/qwen38-turn/turn.json` has the model and library hashes,
greedy requests and answers, every timed request, frame windows, Chrome
interval counts as percentages, power and work beside the server. Tern
with Reduce Motion and both dashboards open. No new GPU timeout, fault,
halt or OOM kill. At least 33.28 GB available at request end. The installed
governor and router stayed up; Inkling unloaded first, loaded again after.

**Agreement before timing.** The verified UD-Q4_K_XL, b13019 with B6 and the
B7 overlay. Same rendered prompt, reasoning off, 558 tokens, temperature
zero, seed 42, empty cache. Both servers returned the same 27 IDs through
EOS and the same answer to two questions about the contribution guidelines:

```text
Contributors, Collaborators (Triage), Maintainers
llama-perplexity, llama-bench, test-backend-ops
```

The traced runs mapped `libggml-vulkan.so` `5275fbe95646…` on both, Fedora
`9db58d81fd7d…` with no override and PR `88f0e7d74193…` by private ICD.
All 986 traced matrix-matrix dispatches per driver used the expected scalar
or cooperative module; all 480 traced attention dispatches per driver were
scalar. This checks one answer, not model quality or agreement on arbitrary
prompts. The trace does not count the matrix-vector path.

**Server comparison.** Primary measure: uncached prompt t/s. Fresh servers
without tracing, same mapped hashes. §4.57's `gpu8k` workload on both:
all GPU, context 8,192, one slot, flash attention, LOW queue, fixed 8 ms
on heavy graphs. One full prompt warm-up per server. Fedora first, then
the PR. Two rounds without the Chrome workload, then two beside scrolling
Chrome per driver. All eight measured requests read 3,046 uncached tokens
and generated 192 with the usual `bench.request` sampler, not the greedy
test. Server medians, total = prompt plus generation, load excluded.
FPS: worst five-second es2gears window reading / generating. Other cores
include the probes and other desktop work, not the model server.

| Driver | Workload | Prompt / generation t/s | Read / total s | Worst FPS | Other cores |
|---|---|---:|---:|---:|---:|
| Fedora | No Chrome workload | 33.1 / 4.73 | 92.0 / 132.3 | 78 / 45 | 0.42–0.48 |
| PR cooperative | No Chrome workload | 40.2 / 4.44 | 76.0 / 119.0 | 84 / 38 | 2.67–3.15 |
| Fedora | Scrolling | 32.2 / 4.65 | 94.5 / 135.6 | 100 / 58 | 0.61–0.67 |
| PR cooperative | Scrolling | 36.6 / 4.15 | 83.4 / 129.4 | 89 / 32 | 3.68–4.18 |

- **Prompt +21.3% / +13.6%, generation −6.2% / −10.8%.** Reading saved
  16.0 / 11.1 s; generation took 2.7 / 5.0 s longer. Total time fell
  10.1% / 4.5%. The 1.338× product result is not the server gain.
  The new Fedora control without Chrome was itself at 92.3% / 93.8% of
  §4.57's prompt / generation speed. Against that earlier control the
  PR read 12.0% faster and generated 11.9% slower.
- **Not just a bad window.** All 64 generation windows were below 85 FPS.
  Median generation FPS without Chrome was 76.9 on Fedora and 59.4 on
  the PR; scrolling, 76.9 and 52.8. None of the 132 prompt windows reached
  118 FPS. Chrome's own callback intervals over 12.5 ms, by round:

| Driver | Late reading | Late generating | Over 25 ms generating | Longest generation gap |
|---|---:|---:|---:|---:|
| Fedora | 8.9 / 7.4% | 40.2 / 46.7% | 1.0 / 5.3% | 70.9 ms |
| PR cooperative | 18.7 / 13.4% | 67.1 / 61.4% | 19.0 / 14.2% | 150.4 ms |

**Conditions differed.** Even before the timed prompts the loaded server's
idle windows had 0.45 / 1.09 cores at work without / with scrolling on
Fedora and 3.51 / 3.87 on the PR. The run measures those desktops, not
the driver alone. The worse generation and frames cannot be attributed
to the matrix path from this comparison. §4.59's generation products are
one-column operations.

**Decision:** the observed read gains exceed 5%, but both arms miss §11.4's
desktop bars. Keep the private driver in the lab and the installed hybrid
split unchanged. Next separate generation shader work from synchronisation
and compare submissions to actual presentations (§13.2). No release run.

### 4.62 B7: Qwen3.8 loses frames before the final spin

2026-12-18 22:41–22:42, M1 Max on AC, preemption on, Fedora Mesa 26.3.2.
One `lab/b7_queue.py qwen38-queue` request at `9ca8e8d`; raw queue and
presentation records, server log, `smoke.json` and `stats.json` in
`lab/results/b7/qwen38-queue/`. The server mapped the trace backend
`448021fc2db7…` and Fedora `9db58d81fd7d…` without an ICD override. LOW,
8 ms on heavy graphs, zero gap, flash attention, 66/66 layers on Vulkan,
one 8,192-token slot. Tern with Reduce Motion and both dashboards, no
Chrome workload. 0.19 other CPU cores during the request, 29.64 W idle
with the model loaded, 37.64 GiB available after. The router stayed
empty. No new GPU halt, timeout, fault or OOM kill.

**The first sample is not a decode graph.** No warm-up, 512 uncached
tokens of the long corpus, 96 sampled. The server checkpointed at 508.
The 508-wide graph had 1,023 FINE and 2,236 paced submits; the four-token
tail had 18 stock submits. Then 95 one-token graphs. The trace and control
agree: **2,236 paced waits and 96 light graphs**, one of them prompt.
All observed matrix and attention modules were scalar. Server prompt /
generation 36.03 / 5.24 t/s. A diagnostic, not a comparison with §4.61.

**The host issued the work well before it observed completion.** Every
decode step had 17 stock submits, 1,557 dispatches, 497 vector products,
16 attentions and no matrix-matrix dispatches. Across 95 steps: 1,615
stock calls (188 pre-node flushes, 1,332 batches and 95 tails), 147,915
dispatches. From entry of the first stock queue call to return of the
last: median 1.982 ms, range 1.858–2.838. The graph returned, then one
transfer and an empty fence submission per step. The almost-ready fence
was on submit 13 every time, after 393 of the 497 vector dispatches.

| Host interval in 18.123 s of decode | Count | Median | Total |
|---|---:|---:|---:|
| Stock `queue.submit` call alone | 1,615 | 10 µs | 21.0 ms |
| Blocking wait on almost-ready | 95 | 143.947 ms | 13.662 s |
| Status spin on final fence | 95 | 44.171 ms | 4.173 s |

The two waits cover **98.4%** of generation wall time. Graph return to
observation of the final fence: median 188.254 ms. The final fence was
already submitted when the first wait began. Do not add its time from
submission to observation to that of the almost-ready fence. Neither wait
times a shader or measures time that removing the wait would save.

**Frames.** All 3,526 presentations increased, period 8,333,333 ns,
sequence always zero. As in §4.41 take one expected refresh per complete
interval of the 96 × 96 surface. Late >1.5 periods, long >2.75. es2gears
is a different window; only whole five-second windows below.

| Phase | es2gears FPS | Probe/s | Intervals | Late | Long | Longest ms |
|---|---|---:|---:|---:|---:|---:|
| Loaded, idle | 115.3 | 103.49 | 1,241 | 132 (10.6%) | 0 | 21.1 |
| Prompt | 100.4 / 100.5 | 79.62 | 1,128 | 337 (29.9%) | 46 (4.1%) | 100.0 |
| Generation | 46.8 / 47.9 / 47.8 | 45.13 | 817 | 747 (91.4%) | 462 (56.5%) | 41.7 |

The **longest** gap was in the short prompt tail. From its `B` to sample
1 took 684 ms: 8 of 10 complete intervals long, against 38 of 1,117 in
the 508-token part. One interval crossed that boundary. During the entire
prompt 335 late and 46 long out of 1,119 expected refreshes inside a queue
call, wait or intervening interval; 2 late and none long out of 9 outside.

| Host at the expected refresh in generation | Intervals | Late | Long |
|---|---:|---:|---:|
| Blocking on almost-ready | 613 | 548 (89.4%) | 361 (58.9%) |
| Spinning on final | 176 | 176 (100%) | 101 (57.4%) |
| In a queue call or between calls and waits | 25 | 20 (80%) | 0 |
| Outside | 3 | 3 (100%) | 0 |

- Sampling 4 ms / 8.333 ms / 50 ms earlier puts **462 / 462 / 441** of
  the 462 long gaps in waits, out of 808 / 804 / 793 expected refreshes
  there. The split between blocking and spinning moves: 366 / 406 / 337
  long in the blocking wait alone. Three outside at zero lead cannot
  establish an unloaded rate. Use the idle segment for that.
- **Without predicting a refresh:** take both actual presentation times
  inside the same `W` record. 337 of 530 intervals wholly inside an
  almost-ready wait were long, **at least two in every one of the 95
  steps**, before the spin. 34 of 85 wholly inside a spin were long.
  Allow the endpoints to straddle the transition within one step: 440
  long out of 710 complete intervals from blocking start to spin end.
- The final spin cannot by itself account for the stalls. Neither can
  the time spent inside host submit calls. But almost all the wall time
  is in waits, so overlap alone does **not** implicate the waits. The
  trace has no individual GPU completion times, compositor deadlines or
  preemption events. It does not distinguish sustained vector work from
  driver or queue scheduling. No pacing change or private driver rollout.

### 4.63 B7: the full barrier cost 1.7% on the generation products

2026-12-18 23:00–23:04, M1 Max on AC, preemption on, Tern with Reduce
Motion and both dashboards open. `lab/b7_products.py qwen38-barrier
--barrier` at `fc21da1b6b`. `lab/results/b7/qwen38-barrier/` has the
inputs, `products.json`, `products.csv`, harness logs and dispatch traces.
Router empty, no server or frame run. No new GPU halt, timeout, fault or
OOM kill. Other CPU cores: 0.80 / 0.49 checking, 0.32–0.37 timing.

**One variable, not a comparison of drivers.** Every process mapped the
same Honeykrisp PR `f852e0958e` (`88f0e7d74193…`) and vector harness
backend `ddff9f6008be…`. §4.60's matrix setting, LOW queue, 8 ms on heavy
graphs. Dependency tracking unchanged, `HK_PERFTEST` and
`HK_CDM_DEFER_FLUSH` unset. On non-sparse G13X the driver's normal barrier
word is `0x17f` (§13.2). Leave the override unset for that arm. Only the
other child's `HK_CDM_BARRIER_MASK=1048575` requested the original full
word `0xfffff`. These are policies from the pinned source, not a capture
of the hardware command stream.

§4.59's 20 one-column shapes above 1% each, 446 of 497 products, 95.3% of
the isolated product time. **40/40 CPU matches** before timing. Both
dispatch traces show the same scalar `mul_mat_vec_*_f32_f32` kernels and
grids, one column, 32 threads. Two output rows per workgroup on q4_K,
q5_K and q6_K, four on iq4_nl and iq4_xs, one on q8_0. Timing without
tracing, at most 32 repeats on the same buffers per graph, at least one
second per shape. Multiply µs/run by generation count and sum. Default
then full, then the reverse.

| Selected products, ms | First | Reverse | Mean |
|---|---:|---:|---:|
| PR default | 175.36 | 173.40 | 174.38 |
| Same PR, full word | 177.51 | 177.23 | 177.37 |
| Full minus default | +2.16 | +3.83 | +2.99 |

- Full took 1.23% / 2.21% longer, **1.72% by the means**. Default was
  lower on 15 shapes in both rounds, on 16 by the means. This difference
  is within the lab's usual between-round variation. No evidence here
  for a 5% gain on this workload from changing the word.
- Largest relative difference: q8_0 5,120 → 48, 21.62 vs 26.80 µs,
  +24.0%, but **0.50 ms** for all 96 occurrences. Largest weighted
  difference: iq4_xs 5,120 → 17,408 × 53, +0.95 ms. The q6_K output
  head alone took 8.16 / 8.19 ms. These are isolated averages, not the
  durations of submissions in §4.62.
- **q5_K and iq4_xs dominate both settings.** Default 90.35 + 48.05 ms
  (79.4% of this list), full 91.41 + 49.26 ms. The 5,120 → 17,408
  products alone on these two types accounted for 37.31 + 30.85 ms
  (39.1%) on default. §4.59's Fedora profile had 31.20 + 33.72 ms on
  those shapes. Different runs and builds: not a controlled regression.

**Decision.** The large effect on Gemma's small ops (§4.35) does not
carry over to this weighted list. Neither subtract the difference from
a server token nor infer a frame effect: repeated output writes have
different dependencies from a fused graph, and the remaining ops were
not timed. Leave the driver policy alone. Inspect the dominant vector
kernels next. No change to the installed setup.

### 4.64 B7: four adjacent q5_K values per lane cut product time by 21.5%

2026-12-18 23:17–23:18. `lab/b7_products.py qwen38-q5 --q5` at
`99e6051c16`, `lab/results/b7/qwen38-q5/`. M1 Max, AC, preemption on,
Tern with Reduce Motion and both dashboards. 0.33 / 0.36 other cores
checking, 0.32–0.33 timing. Router empty. No new GPU halt, timeout,
fault or OOM kill. No model server, frame test or installed change.

**One variable.** §4.63's six q5_K shapes, 195 generation nodes. Same
PR `f852e0958e` (`88f0e7d74193…`), default barrier, LOW, 8 ms on heavy
graphs. Same lab backend `cc7a290edaac…` on both arms. `b7-q5.patch`
adds a second module to the `--vectors` build. The original single-
subgroup SPIR-V matches §4.63 byte for byte (`2e8ea919a888…`); the new
one (`6dfa87f3cdbe…`) is opt-in on dense q5_K × f32 with one column.

- A 32-thread workgroup handles two output rows. Each half of it works
  on a 256-weight block. For each group of 32 values eight lanes used to
  take two pairs 16 positions apart. Instead give each lane four adjacent
  positions. Read the two sets of nibbles and the fifth bits as three
  32-bit words, and the corresponding activations as four `vec4`s.
  Same scale and minimum calculation and subgroup reduction. Changing
  which terms a lane adds changes floating-point grouping.
- **12/12 CPU matches** on the six exported shapes. The traces confirm
  the two module names, same specialization and grids. Not a check of
  greedy tokens, arbitrary strides, odd tails or a fused server graph.
  No tracing in perf. Same 32-repeat cap as §4.63. Sum each isolated
  µs/run × generation count. Default then packed, then the reverse.

| Six q5_K shapes, ms | First | Reverse | Mean |
|---|---:|---:|---:|
| Original | 90.60 | 90.77 | 90.69 |
| Four adjacent | 71.56 | 70.77 | 71.16 |
| Time cut | 21.0% | 22.0% | 21.5% |

**1.274× on this list.** All six shapes faster in both orders. The
largest saving, 5,120 → 17,408 × 57: 660.10 → 504.59 µs each, **8.86 ms**
of the 19.52 ms saved. The reverse projection × 34 saved another 4.74 ms.
The original 90.69 ms was within 0.4% of §4.63's 90.35. This clears
§13.2's 9.2% time-cut target. `[INFERENCE]` Applying the measured ratio
to q5_K alone, holding the rest of §4.63's list fixed, gives **1.126×
on the 20 products**. That is not a measured token or frame gain.

**What the compiler changed.** AGX disassembly in `test-{default,packed}.log`,
shader statistics and dispatches in the corresponding `.stderr`. Count the
first full-row loop from `while` through its backward `jmp_any` inclusive:
`0x1bc–0xcbe` / `0x1a4–0xb10`. Every tested row count is even.

| Static AGX counts | Original | Four adjacent |
|---|---:|---:|
| Whole shader instructions / GPRs | 1,084 / 111 | 954 / 103 |
| Spills / fills | 0 / 0 | 0 / 0 |
| Loop instructions | 420 | 358 |
| `load` / `wait` | 28 / 18 | 18 / 10 |
| `iadd` / `mov` | 72 / 64 | 50 / 43 |
| `ffma` / `fmul` / `fadd` | 40 / 12 / 12 | 40 / 12 / 12 |

Both loop bodies load **108 bytes per lane by instruction width**. For
the two rows together, 20 → 14 weight loads (44 bytes) and 8 → 4 activation
loads (64 bytes). The activation reads were already shared across the
unrolled rows. Neither the width sum nor the instruction count measures
physical memory traffic. No evidence for a spill fix.

**Decision:** keep the candidate in the lab. Before a server comparison
check the `vec4` addressing requirements beyond these contiguous inputs
and guard the original path where they do not hold. Check greedy output
and the desktop before considering deployment. The installed hybrid
runs generation on CPU; this change cannot speed up that path.

### 4.65 B7: the packed q5_K path in a server, correctness only

2026-12-18 23:33:59–23:35:19. `lab/b7_qualify.py qwen38-qualify` at
`6f7a40eff8`; `lab/results/b7/qwen38-qualify/`. M1 Max on AC, preemption
on, Tern with Reduce Motion and both dashboards. Router empty. Other CPU
cores 0.34 / 0.32 checking layouts, 0.31 / 0.41 for the server arms.
No new GPU halt, timeout, fault or OOM kill. No timing or frame comparison.

**The base address is not enough.** The PR requires a 16-byte aligned
storage buffer descriptor. The next activation vector can still start
two floats off a four-float boundary: `ggml_vk_dim01_contiguous` allows
padding between batches. `b7-qualify.patch` keeps both §4.64 modules
in the same process and selects after any copy, on the bound offset and
effective batch stride. At odd float strides even the original shader's
index in pairs would round down. Stage those inputs contiguously on both
arms. No change to the installed backend.

**34/34 CPU matches.** Each arm ran ten layout probes followed by all
seven exported q5_K generation shapes, including the V projection below
§4.63's selection threshold. The two SPIR-V hashes matched §4.64. The
control dispatched the original shader on all 17. On the packed arm:

| Case | What ran |
|---|---|
| One 256-weight block, odd output rows, three blocks, both odd with nonzero view offsets | Packed on all four, including the last row of 65 |
| 768 floats with batch stride 772 | Direct, packed |
| Same with stride 770 | Direct, original |
| Stride 769, padded row, padded fourth dimension | All three copied to offset 0, stride 768, then packed |
| Two columns | Original |
| All seven generation shapes | Packed |

`check.ops` has dimensions, byte strides and view offsets.
`layouts-*.log` and `.stderr` have CPU verdicts, effective strides and
dispatches. This is the harness's numerical check, not bitwise equality.

**Greedy agreement with actual use.** Two fresh servers, one request
each, no warm-up. Both mapped the same PR `88f0e7d74193…` at the default
barrier and qualification backend `d14e04c8e198…`. LOW, 8 ms on heavy
graphs, gap zero, all 66 layers on GPU, flash attention, one 8,192-token
slot. Same §4.61 question, 558 uncached tokens, reasoning off, temperature
zero, seed 42. Both answered with the same **27 IDs through EOS** and the
same text as each other and §4.61. No first difference.

- `gate1-qwen38-greedy-*.log.gz` separates the prompt from generation at
  sample 1. Before it, 199 two-column and 199 four-column q5_K vector
  dispatches stayed on the original path in both arms. Each server also
  reported 986 cooperative matrix and 480 scalar attention dispatches
  over the request.
- In **every** subsequent step the six grid sizes and their counts matched
  the seven exported shapes (two share an output width). 199 one-column
  q5_K dispatches × 26 steps = **5,174**, all original in the control
  and all packed in the candidate. `qualify.json` keeps both answers,
  the check results, hashes and conditions.

One greedy answer, not model-wide equivalence. Dispatch tracing was on:
do not use these server timings for speed. The candidate can now go to
a separately approved all-GPU speed and presentation comparison (§13.2).
No release or preset change.

### 4.66 B7: packed q5_K generated 11% faster, still below 49 FPS in the worst window

2026-12-18 23:51–23:57. M1 Max, preemption on. Four fresh all-GPU
Qwen3.8 27B servers. Same GGUF `2a5f3565f39c…`, §4.65 backend
`d14e04c8e198…`, PR `88f0e7d74193…`, default barrier and private shader
cache. Only the packed child had `GGML_VK_B7_Q5_PACKED=1`. No dispatch
logging, warm-up or Chrome workload. Tern with Reduce Motion and both
dashboards visible. Router empty throughout. No new GPU halt, timeout,
fault or OOM kill. The first control started on battery (0 W AC input
at loaded idle, 20.45 W mean over the arm); the other three started on
AC. Other cores below are during the request, excluding the server.

**One comparison, no repeat.** `lab/results/b7/qwen38-speed/` has
the first control at `8c3ae6776b`, including the analysis failure.
B6 sends `queued` twice: on enqueue with input length, then on slot
admission with queue time and capacity. `lab/b7_speed.py` at `cf57841cd3`
checks both. Rejoined that control offline, then ran only the three
remaining requests. `qwen38-speed-finish/speed.json` includes the first
row by source with its timings and corrected join. Its original events,
windows, conditions and log stay in the first directory. Both directories
have `frames-*.gz`, probe and server logs and `run.log`.

**Clock.** LOW, 8 ms on heavy graphs, no gap, 66/66 layers offloaded,
flash attention, one 8,192 slot. §4.62's streamed 512 uncached tokens
of the long corpus, 96 out ignoring EOS. All four had reads at 0, 508
and 512, a checkpoint at 508, 1,919–1,923 paced submits and 96 light
graphs including the four-token prompt tail. The first sample uses
prompt logits. Generation speed is the server's **95 steps** divided
by generation time. No model load in either rate.

A private socket recorded each B6 datagram on receipt, CLOCK_MONOTONIC.
For the initial read, sample 1 and finish, subtract HTTP start and the
corresponding elapsed server time (zero, prompt, prompt + generation).
These upper bounds on receipt lag were 869–1,379 µs. Trim 20 ms at
both ends of prompt and generation. Only whole five-second es2gears
windows and complete presentation pairs inside. Not GPU timestamps.

| Order | q5_K | Other cores | Prompt t/s | Generation t/s | ms/step | Worst FPS idle / reading / generating |
|---|---|---:|---:|---:|---:|---:|
| 1 | Default | 0.35 | 45.50 | 5.037 | 198.53 | 114.0 / 99.5 / 44.6 |
| 1 | Packed | 0.33 | 46.02 | 5.592 | 178.84 | 114.7 / 102.2 / 48.4 |
| 2 | Packed | 0.35 | 45.93 | 5.541 | 180.47 | 114.4 / 102.1 / 48.7 |
| 2 | Default | 0.37 | 45.92 | 4.996 | 200.16 | 115.0 / 105.5 / 44.5 |

**Generation +11.0% / +10.9%.** Saved 1.871 / 1.871 s, 19.70 ms per
step in both orders. Close to §4.64's 19.52 ms on six isolated products;
not a measurement of those dispatches in the server. Prompt +1.1% /
+0.02%, below the 5% bar. The reverse order was entirely on AC.

**Desktop failed.** All 12 whole generation windows were 44.5–50.1 FPS.
The 96 × 96 probe reported an 8,333,333 ns period throughout. Count one
interval per consecutive pair, late >1.5 periods, long >2.75 (included
in late). The probe is neither Chrome nor a trace of KWin.

| Order and arm | Idle late / long / pairs | Reading late / long / pairs | Generating late / long / pairs |
|---|---:|---:|---:|
| 1 default | 176 / 0 / 1,175 | 272 / 25 / 871 | 745 / 533 / 826 |
| 1 packed | 124 / 0 / 1,253 | 263 / 27 / 868 | 734 / 330 / 809 |
| 2 packed | 132 / 0 / 1,241 | 246 / 28 / 886 | 736 / 335 / 820 |
| 2 default | 122 / 0 / 1,256 | 241 / 27 / 905 | 754 / 545 / 833 |

Pooling generation pairs, late barely changed: 1,499/1,659 (90.4%) →
1,470/1,629 (90.2%). Long fell from 1,078 (65.0%) to 665 (40.8%).
**Not all gaps got shorter.** In the raw feedback the band above 2.75
through 3.25 periods fell from 721 to 134, but gaps above 3.25 periods
rose from 357 to 531 (21.5% → 32.6%). This split is descriptive, not
a new gate. The longest gaps were reading: 108–142 ms.

**Decision.** Keep the packed path for lab work. It clears the registered
generation bar in both orders, not the 118 FPS bar. Even loaded idle
was below 118. No Chrome verdict, no release, no change to Fedora or
the installed hybrid, which generates on CPU. Next separate queue
execution from presentation delay (§13.2); a faster token is not by
itself a solution to the desktop stalls.

### 4.67 B7: which clock can locate the delay? Offline only

**The host got ahead, not necessarily the GPU.** Re-read §4.62's
`qwen38-queue/{queue,frames}.gz` (Fedora, AC, 0.19 other cores). In
each of 95 decode steps there were 17 single-buffer stock Vulkan calls,
one single-buffer transfer and one empty final signal. From first call
entry through **return of the empty call**: median 2.000 ms, longest
2.858 ms. From there to observation of the final fence: median 188.238 ms.
Of the 723 complete presentation pairs within individual `B`–`T` steps,
710 were wholly in the latter interval. **All 440 long pairs** within
steps were among those 710 (3–7 per step). Another 22 long pairs crossed
step edges. This excludes a need for the host to still be issuing that
step's Vulkan calls. It cannot distinguish a backlog, execution, preemption
within a command or a compositor delay.

**The unit to time is a firmware command, not a Vulkan call.** Pinned
Honeykrisp PR `f852e0958e`, not a claim about §4.62's Fedora binary:

- `src/asahi/vulkan/hk_cmd_buffer.c`, `merge_control_streams`: adjacent
  compute streams in a command buffer coalesce unless the previous stream
  has a timestamp. `hk_query_pool.c`, `hk_CmdWriteTimestamp2`, records
  an **end** and can split the stream on the next write. Inserting a
  start/end pair of Vulkan queries could change the work being timed.
- `hk_queue.c` builds a compute command per remaining CDM stream. With
  `HK_PERFTEST` unset, `max_commands_per_submit` is **one**. The loop
  splits a larger submission into native ioctls. An empty submission can
  transfer sync objects without a command. `src/asahi/lib/agx_device.c`,
  `agx_submit`: the native path calls `drmIoctl`. Check containment on
  the host; do not assume one ioctl per `Q`, or that a deferred submit
  occurred within the call.
- The UAPI `drm_asahi_cmd_compute.ts` takes a **pair** of object handles
  and byte offsets on the existing command. The PR, installed headers and
  §4.9's kernel tree have identical `asahi_drm.h`. `driver.rs` allows
  parameter, clock, GEM, timestamp binding and submit on the render node;
  `renderD128` is accessible here. Tracefs and debugfs are root-only.
  No sudo, tracepoint or kernel change needed for this interface.
- In `drivers/gpu/drm/asahi/queue/compute.rs` on G13, requesting either
  stamp adds both firmware timestamp operations: **after StartCompute**
  and **after WaitForIdle**, before FinalizeCompute. No extra command,
  barrier or fence is needed. Not free: extra firmware work and host
  calibration. The interval is wall time around that wait, not shader
  time. A preempted command may span somebody else's work. A gap between
  two commands may include dependencies, scheduling and firmware overhead.
  Even an already returned submit does not establish runnable work.

**Different clocks.** Vulkan advertises 64 valid bits and a 1 ns period;
`hk_device.c` expects user timestamps already in ns. The kernel exposes
1,000,000,000 units/s (`file.rs`). `GET_TIME` reads `CNTPCT_EL0` scaled
by `base_clock_hz`, 24 MHz on T6001 (`hw/t600x.rs`), nominally 41.67 ns
per tick. Neither 1 ns resolution nor a common epoch with the monotonic
presentation clock follows. The actual granularity of the firmware
writes is unmeasured. `wp_presentation` flags 7 in §4.62 report vsync,
hardware clock and hardware completion. They do not report KWin's wake,
render, scheduling deadline or the moment the client was ready.

**Probe for one separately approved request.** `lab/b7_cdm.c` observes
the native submit in the lab child only. `lab/b7_cdm.py` projects each
step with the tightest monotonic bracket around `GET_TIME`, checks clock
consistency, queue order and existing fence observations, and counts
predicted refreshes within a stock command, between consecutive stock
commands of that step, near an edge or outside. See `lab/README.md` for
assumptions and rejection limits. Preserve the denominator and time in
each region: overlap alone is not attribution. If the gaps are short and
most wall time is in commands, this still does **not** separate compositor
scheduling from GPU contention inside a command. That needs a separately
timed foreground path. No native timestamp or new GPU measurement here.

### 4.68 B7: presentations inside compute commands, little time between them

2026-12-19 00:17–00:19. **One** `lab/b7_queue.py qwen38-cdm --cdm`
at `000254b670`. M1 Max on AC, preemption on, Fedora Mesa 26.3.2 desktop,
0.38 CPU cores beside the server during the request, 29.14 W loaded idle,
36.51 GiB available after. Tern Reduce Motion on; the governor dashboard
and lab console were open and live, both docked panes reported **not
shown** before and after. No Chrome workload. Router empty before and
after. No new GPU halt, timeout, fault, suspend or OOM kill.

`lab/results/b7/qwen38-cdm/`: `smoke.json`, `queue.gz`, `cdm.gz`,
`frames.gz`, `stats.json` and logs. §4.62's trace backend `448021fc2db7…`,
§4.66's private PR `88f0e7d74193…`, observer `fd3a11c6d8ef…`. Default
barrier, cooperative matrix products, scalar attention, **original**
q5_K. LOW, 8 ms on heavy graphs, no gap, all 66 layers on GPU, flash
attention, one 8,192 slot. No warm-up. 508 + 4 uncached, 96 sampled;
1,929 paced waits and 96 light graphs agree with control. Server
45.95 / 4.98 t/s reading / generating. Diagnostic, not a speed A/B.

**The clock worked.** 4,378 timestamp pairs. All start and end values
modulo 125 ns were 0, 41 or 83, as were the `GET_TIME` reads, consistent
with a 24 MHz grid. The tightest calibration per decode step spanned
333–541 ns. Monotonic minus device ranged from −27.826135 to −27.826021 s;
the raw clocks are not interchangeable. Use §4.67's 1 ms guard for
assignments, not the width of the clock read alone. Raw differences
within a step need no epoch adjustment.

**Decode.** Each of the 95 steps had 17 stock calls and one transfer
with **one native compute command each**, all on queue 1. No command
for the empty final signal. The transfer is not included in stock wall
time. Do not generalise the mapping to prompt: 305 FINE calls, one
paced call and one transfer there had no native submit inside the call.
All 4,378 native calls were enclosed by Vulkan calls.

| Within 19.09041 s from first decode `B` to last `T` | Count | Median | p95 | Longest | Sum |
|---|---:|---:|---:|---:|---:|
| Stock firmware command | 1,615 | 12.122 ms | 14.034 ms | 15.893 ms | 18.91905 s (99.10%) |
| Between successive stock commands of one step | 1,520 | 41.3 µs | 62.1 µs | 171.0 µs | 0.06490 s (0.34%) |
| Outside those trains, including transfers and sampling | | | | | 0.10646 s (0.56%) |

- In **all 1,520 gaps**, the next native submit had already returned
  before the preceding command ended, by at least 4.797 ms on the
  projected clock. Even the final empty Vulkan call returned at least
  3.048 ms before the first command ended in every step. This is not
  a host feeding the queue too slowly. The gaps alone could not account
  for a 5% gain even if all went away.
- 1,520 commands lasted ≥8 ms. These are light graphs on the stock
  path; the heavy-graph budget does not cap them. The spans include
  time the command could have been preempted, not just execution.
  Neither the 14.055 s blocking nor the 4.800 s spinning on the host
  can be added to this wall time.

**Frames.** Whole es2gears windows only. One opportunity per complete
pair on the 96 × 96 probe; period 8,333,333 ns, flags 7, sequence zero.
Late >1.5 periods, long >2.75, included in late.

| Phase | es2gears FPS | Probe/s | Late / long / pairs | Longest ms |
|---|---|---:|---:|---:|
| Loaded idle | 119.7 | 119.25 | 6 / 0 / 1,430 | 20.84 |
| Prompt | 114.8 | 88.89 | 231 / 1 / 990 | 25.07 |
| Generation | 115.9 / 113.7 / 115.4 | 101.52 | 235 / 0 / 1,937 | 20.88 |

At the predicted refresh (first presentation plus one period), by
location in the stock train. Time is the union of the same regions
clipped to decode, with the ±1 ms edge bands taking precedence.

| Region | Time | Intervals | Late | Long |
|---|---:|---:|---:|---:|
| Inside one command | 15.69038 s | 1,579 | 190 (12.0%) | 0 |
| Between commands of the same step | 0 | 0 | 0 | 0 |
| Uncertain edge | 3.38922 s | 358 | 45 (12.6%) | 0 |
| Outside the trains | 0.01081 s | 0 | 0 | 0 |

All gaps between commands were narrower than the guard. Zero assigned
there is **not** a measured zero late rate. No long decode gap to
localise in this run.

**Without predicting a refresh:** 1,583 of 1,938 actual presentations
were at least 1 ms inside a stock command. **231 complete pairs** lay
within a single command, across 91 of 95 steps. Even in the four-token
prompt tail, native command 2653 (`Q` 19440) lasted 64.966 ms with five
presentations inside the guard-trimmed span. For that command use its
own 542 ns calibration bracket, 269.4 ms to the end stamp. Displaying
a frame need not wait for a command boundary. That doesn't say when
KWin rendered it or whether it interrupted the command.

**Decision.** Still under 118 FPS in both active phases. The severe
generation stalls in §4.62 and §4.66 did **not** recur here. This is
not evidence for a fix: §4.66 had visible dashboard panes, a different
backend and no native timing; even loaded idle was different. No
per-window damage was recorded. Do not attribute the change to a pane,
instrument, driver or shader or repeat the run to remove a condition.
No reason here for extra fences or pacing all decode. Keep Fedora and
the installed hybrid. Next separate the probe's own submission cadence
from presentation delay (§13.2).

### 4.69 B7: the late updates had already left the client

2026-12-19 00:34–00:35, `lab/b7_queue.py qwen38-cycle --cdm --cycle`.
One §4.68 request, **not a speed comparison**. Same trace server and PR
driver by hash, original q5_K, queue, budget, clocks and two small windows.
Tern Reduce Motion on. Both docked dashboard panes shown at start and end,
no scrolling workload. Router empty before and after. AC, 0.35 other cores
during the request, 21.98 W loaded idle, 36.62 GiB available afterwards.
No new halt, suspend, fault, timeout or OOM kill. 512 uncached in (508 + 4),
96 sampled, 43.65 / 4.81 t/s; 1,926 paced waits and 96 light graphs agree
with control. Of 19.76 s generating, 19.58 s in the 1,615 stock commands
and 0.070 s between successive commands within steps.

`lab/results/b7/qwen38-cycle/`. One id a commit. `wl_surface.frame` takes
effect on that commit but triggers the **next** draw. Its millisecond
argument has an undefined epoch. Timestamp callback entry locally, then
commit return, libwayland's own socket send and feedback dispatch. Compare
against the compositor's presentation timestamp, **not** the time we got
the event. All except the raw callback argument use CLOCK_MONOTONIC.
No change to the redraw loop, no flush or wait added. The offline join
on §4.62 and §4.68's presentations with synthetic update ids, a discard
and an outstanding update retained both traces' interval counts; the old
archives contain no observations of their own client latency.

All 5,337 updates sent; 4,615 presented, 721 discarded and one still
outstanding at EOF. For each late pair (>1.5 periods), take the actual
second update's send return against the first presentation + 8,333,333 ns.
The last column includes pairs skipping over discarded updates.

| Phase | Whole es2gears windows, FPS | Late / long / pairs | Late with intervening updates | Least send lead before predicted refresh |
|---|---|---|---:|---:|
| Loaded idle | 114.8 | 128 / 0 / 1,247 | 3 | 4.44 ms |
| Prompt | 114.6 / 115.5 | 212 / 2 / 1,086 | 72 | 4.14 ms |
| Generation | 114.9 / 114.5 | 281 / 0 / 1,946 | 79 | 4.15 ms |

- **All 281** late generation updates had left the client before that
  prediction. From callback entry to send return at most 47 µs. On the
  202 with consecutive ids, callback entry was a median 4.708 ms **before**
  the earlier presentation. Send return to display: median 25.54 ms,
  against 13.07 ms on 1,432 on-time consecutive pairs. Feedback itself
  arrived another 1.03 ms after display. The longest generation gap was
  20.87 ms. Two long prompt gaps (>2.75 periods), both across discards.
- No evidence to speed up the frame client. Successful send is not
  compositor receipt; predicted refresh is not a measured render deadline.
  This cannot separate KWin scheduling, rendering and scanout. The severe
  generation stalls did not recur; even idle was under 118 FPS. No pane
  attribution, no extra decode fences or private driver. Keep the hybrid
  and examine §4.57's 4.8 versus 3.3 CPU-generated t/s on matched work.

### 4.70 B7: the short read, not the token, differed with CPU packing

2026-12-19 00:37–00:43. `lab/b7_cpu.py qwen38-host`, AC, 0.55–0.67
other cores, both Tern dashboard panes shown before and after, Reduce
Motion on. Same installed binaries in six fresh lab servers; CPU variant
`armv8.2_2` (`9acfbf786996…`), Fedora 26.3.2. One slot at 65,536,
six threads generating, four reading. Hybrid, CPU, CPU without repacking,
then reverse. 96 uncached tokens of the long corpus, 64 sampled ignoring
EOS at temperature zero. Two rounds, es2gears, no scrolling workload.
Wall from send to reply, not including load. No new GPU halt, timeout or
fault, suspend or OOM kill. Logs, per-process mappings, prompt and sampled
ids in `lab/results/b7/qwen38-host/`.

| Weight placement | Read t/s | Generate t/s | Wall s | Lowest FPS reading / generating |
|---|---|---|---|---|
| Shipped hybrid, 16,501 MiB Vulkan_Host | 4.79 / 4.79 | 4.58 / 4.52 | 33.83 / 34.00 | 114.8 / 114.6 |
| CPU, 12,059 MiB CPU_REPACK | 8.15 / 8.17 | 4.48 / 4.74 | 25.85 / 25.04 | 118.3 / 116.7 |
| CPU, mmap without repack | 4.81 / 4.81 | 4.41 / 4.56 | 34.27 / 33.77 | 117.7 / 117.7 |

- §4.57's generation difference is **not** here on matched short work.
  Do not generalise to generation at 3,046 tokens. Repacking alone against
  CPU mmap saved 8.20 s of reading; that is also where CPU alone saved
  24–26% wall against the hybrid. Not a reason to give up the much faster
  GPU read on a long prompt. The 64 greedy ids repeated within each arm
  but not between them: hybrid and CPU repack first differed at token 52,
  plain CPU and both others at token 13. Not a correctness gate.
- All six read 92 tokens and a four-token tail. **No paced submissions.**
  The hybrid's 512-token floor keeps a short turn on the same CPU path
  as plain weights. §4.54 had 110 of 159 agent requests below 512 new
  tokens. Try offloading that dense read, preserving CPU generation and
  the routed models' placement. No change of shader or dispatch cut.

### 4.71 B7: offload the 92-token read, keep generation on CPU

2026-12-19 00:43–00:47, AC, both Tern dashboards shown before and after
each run. No change to driver, shader, grid cut or CPU kernel. `lab/b7_widths.py
qwen38-short-check 64 92 128 511`: 33 distinct products for the 493 wide
prompt nodes of §4.59 at each width, adjusting only the activation length,
its plane strides and the result width. §4.59's sentinel-initializing
harness against the **shipped** backend `342d569400c5…` and Fedora
`9db58d81fd7d…`. 132/132 CPU matches, 0.27 other cores.

`lab/b7_cpu.py qwen38-floor --floor qwen38-short-check`. Two more
servers, after §4.70's controls. Same binaries and request, only
`GGML_OP_OFFLOAD_MIN_BATCH` changed from 512 to 64 in these two children.
0.71 / 0.63 other cores, 31.35 / 31.38 GiB available. No halt, timeout,
fault, suspend or OOM kill in either run. Both directories under
`lab/results/b7/`.

| Floor | Prompt s | Generation s | End s | Paced submits | Worst FPS read / generation |
|---|---|---|---|---|---|
| 512 (§4.70) | 20.06 / 20.05 | 13.77 / 13.95 | 33.83 / 34.00 | 0 / 0 | 114.8 / 114.6 |
| 64 | 4.72 / 4.62 | 15.37 / 15.85 | 20.09 / 20.47 | 794 / 786 | 115.6 / 114.8 |

- **13.74 / 13.53 s saved, 40.6 / 39.8%** of time to finish this
  short request. Not a decode gain. The new 64 greedy ids repeated but
  diverged at token 9 from the hybrid; as in §4.70 the input and output
  count match, not the sampled path.
- No whole five-second window fits the faster read. The table uses
  `bench.py`'s 80% overlap, one such reading window in each new arm.
  The first server's last fully idle window was already 115.1 FPS.
  No scrolling workload. Neither a quality result nor a frame pass.
- Try this only for the dense hybrid: actual GGUF layout and preset in
  the router, no name matching, and no override for the next model it
  loads. Test a **fixed cached tool exchange** through the governor for
  useful answers, scrolling and time to finish. Include both sides of
  the floor. Keep 512 on the installed setup.

### 4.72 B7: opt-in selection on the real router

2026-12-19 00:53–00:55, AC. `lab/b7_router.py dense-select`, after
`lab/b7-server --dense`. b13019 and the installed patch stack plus
`lab/perop/b7-dense.patch`, **not** the cooperative driver or shaders.
Fedora `9db58d81fd7d…`, newly built Vulkan backend `7d062f2dfcda…`,
CPU `armv8.2_2` `a793286018fa…`, server `3a42aedc8d16…`. Real models
and `systemd/a3i-presets` again at every router start, one worker,
65,536 context, fresh private event socket, slots and control file and
the governor on 18735. Both Tern dashboards open and shown, Reduce Motion
on. 0.31–1.55 cores beside the lab processes, at least 10.05 GiB available
after each load. No new halt, fault, timeout, suspend or OOM kill. The
dashboards were absent at an earlier preflight: no worker started then.

- Check the GGUF the router already reads, **not** the filename. The
  qualified family is `qwen35` dense, 5,120 embedding, 17,408 feed-forward,
  file type 15, host weights (`-ngl 0`). This identifies the product
  dimensions and quantization family, not a unique mix of tensor types.
  Do not change the parent environment or a custom threshold. The child
  must inherit the choice before Vulkan discovers devices.
- Read `GGML_OP_OFFLOAD_MIN_BATCH` from each loaded worker, then unload
  through the private governor and wait for that process to exit. With
  `A3I_DENSE_SHORT=1` on the router: **64** on Qwen3.8, **512** on
  Gemma, Inkling and Qwen4 in that order. Without it: Qwen3.8 **512**;
  with it but an explicit **256**, Qwen3.8 **256**. The opt-in also
  requires the pace control and LOW queue settings.
- `lab/results/b7/dense-select/selection.json`, router and governor logs.
  Selection and reversal only. No throughput or desktop claim; no unit
  change or installation.

### 4.73 B7: the short path runs at the intended widths

2026-12-19 01:00–01:05, AC, M1 Max, both Tern dashboards shown, Reduce
Motion on. `lab/results/b7/dense-tool-check/` and `dense-edges/`. Same
private candidate `7d062f2dfcda…` and Fedora driver as §4.72. No change
of kernel, shader or dispatch cut. 0.34 other cores checking products,
0.39 at the router. No new halt, fault, timeout, suspend or OOM kill.

- In the first control conversation below the server split the first
  380 tokens at 305 (first user) and 376 (four before the end), then
  read batches of 276 and 233 before four-token tails on the two returns.
  Check those four widths as well as 64, 511 and 512 against the CPU
  on the **rebuilt** Vulkan backend, not §4.71's binary. 33 shapes each,
  **231/231** passed. `check.ops`, `widths.json`, `test.log`, `test.stderr`.
- Through the selected worker of §4.72, one fresh request a width, 8 ms
  on heavy graphs, 65,536 context, one output. The additional four tokens
  in each input are intentional. Check the actual checkpoint behind the
  last batch, not just the length of the HTTP input. `boundary.json` and
  the router and governor logs:

  | Input | Checkpoint | Paced submits | Light graphs |
  |---:|---:|---:|---:|
  | 67 | 63 | 0 | 224 |
  | 68 | 64 | 230 | 768 |
  | 515 | 511 | 2,198 | 608 |
  | 516 | 512 | 2,326 | 608 |

A light graph can contain copies and other GPU work. Zero paced submits
does not certify zero Vulkan calls. No speed comparison or frame gate.

### 4.74 B7: two file results in 28–31 s instead of 117–119 s

2026-12-19 00:55–01:24. First look, two rounds in each condition,
`lab/b7_agent.py`, `lab/results/b7/agent-{base,dense}[-scroll]{1,2}/`.
A different workload from §4.71. **Primary: sum of client send-to-end
times on the two returns**, from the first tool result through another
call and the final answer. No cost assigned to the file reads. Count
their intervening lab bookkeeping too in `elapsed_s`; it added 0.05–0.09 s.
Warm weights, empty worker for each sequence. All requests over the
OpenAI streaming API, thinking off, temperature zero, one slot. Fixed
messages including the tool calls and the two file excerpts, not today's
model output as input to the next turn.

- **Same work.** 24/24 correct, no truncation: `read_source` of
  `cpuprobe.c`, `read_source` of `wlvsync.c`, `16 MiB; 96x96`. The three
  rendered token hashes repeat in all eight sequences. Inputs 380, 687,
  951, generated 28, 28, 12. Server matched and reused 0, 407, 714:
  **no lost matching tokens**, still 280 and 237 to read on the returns.
  Both profiles use the same active budget (8 ms), checkpointer, threads
  and 65,536 context. No paced submissions generating.
- Shipped binaries in a private router (`base`), §4.72 candidate with
  opt-in (`dense`), same governor. Not the live service. In the first
  control archives `build` identifies the candidate under test; read
  `workers[].mapped` for what actually ran. No private driver. AC, both
  dashboards open and shown by Tern at arm boundaries, Reduce Motion on,
  0.51–1.42 other cores including the first request, at least 29.16 GiB
  available at request ends. No halt, timeout, fault, OOM kill or suspend.

| Desktop | Worker | First call s (apart) | Both returns s | Worst FPS on returns | Chrome late % reading each return, by round |
|---|---|---|---|---|---|
| No Chrome workload | 512 | 92.62 / 85.60 | 116.82 / 117.01 | 113.6 / 112.8 | – |
| No Chrome workload | 64 | 20.78 / 20.27 | 29.25 / 28.46 | 110.4 / 112.0 | – |
| Scrolling | 512 | 85.98 / 86.01 | 118.77 / 117.37 | 115.3 / 115.6 | 2.7, 6.5 / 2.8, 2.7 |
| Scrolling | 64 | 19.99 / 20.43 | 30.19 / 31.17 | 113.7 / 112.7 | 3.4, 3.5 / 5.5, 4.7 |

The order without Chrome was 512 then 64 both times; with Chrome it was
64 then 512, then 512 then 64. First useful delta on the final answer:
49.66 / 49.73 s to 9.09 / 8.36 s without Chrome, 51.72 / 49.92 to
8.89 / 9.20 s scrolling. A tool name arrives **after** the first token;
the recorder keeps both. FPS uses the bench's 80% overlap with both
returns; whole windows alone still fall to 110.4 on the candidate.

**Decision.** Speed and tool answers passed, **neither worker passed
desktop**. This is not a reason to replace the installed setting. Try
making short reads faster **without additional GPU work**. A CPU panel
must keep the weight layout usable by Vulkan for the long read; §4.70
cannot be applied to a hybrid just by choosing the repacked buffer.
This is the short-turn workload of §12.5, not all of Gate 4.

### 4.75 B7: four CPU tokens per activation panel, weights untouched

2026-12-19 01:07 and 01:26–01:27. Two CPU checks on AC, both Tern
dashboards shown, Reduce Motion on. No GPU inference. The hybrid stores
the weights in Vulkan_Host in GGUF order, not CPU_REPACK (§4.70). The
x86 tiled kernel in b13019's `ggml-cpu/tiled` does not run on ARM.
Qwen3.8's 497 single-token products in §4.59 use 25.62 billion weights
by shape and count, 47.8% q5_K, 28.6% IQ4_XS and 7.8% q4_K. **Not** time
shares.

1. **One column.** In q5_K and IQ4_XS, reduce each pair of SDOT sums
   into adjacent lanes, multiply all eight group sums by their scales
   in NEON and do one horizontal add, not eight scalar reductions and
   multiplies per block. Same 32-bit integer sums, same float expression.
   `lab/b7_dot.py dot-1`: 7,168 bitwise matches against the installed
   ARMv8.2 dot-product library, cached rows on one performance core,
   0.79 other cores. Across inner dimensions 5,120, 6,144, 17,408,
   medians of three, ns per 256 weights: q5_K 8.72–8.82 to 7.46–7.48;
   IQ4_XS 7.83–8.02 to 5.99–6.03. `probe.patch` is the first version;
   the integrated build also excludes big endian and I8MM variants.
2. **Four or more columns.** Quantize four activation rows with the
   CPU's own Q8_K converter. Interleave four consecutive bytes from
   each into one vector; one lane follows one token. Unpack the weight
   once for all four tokens. Keep sums of 32 for the minimum terms and
   preserve each format's rounding order. The panel fits inside the
   existing workspace; no second weight copy. Up to three leftover
   columns go through the single-column kernel. Only contiguous dense
   q5_K, IQ4_XS and q4_K by f32, at least 32 weight rows, little-endian
   AArch64 dot product without I8MM. No new path for routed matrices,
   batched planes, repacked weights or reference mode. All-zero Q8_K
   blocks also need zero group sums; b13019 left them unwritten.

`lab/b7-server --arm` and `lab/b7_panel.py panel-symbol`. Full CPU graph,
including activation conversion, installed `9acfbf786996…` against
`781d8d6a8ee0…` twice, `GGML_CPU_TILED_MM=0` (dot alone) then enabled.
**448,713 floats matched bit for bit on each**, including zeros, tail
columns, 31/32/33-row boundary, padded view, broadcast planes, one and
four threads. The first attempt stopped after recording the reference:
`dladdr` identified the executable's linkage stub, not the loaded CPU
library. Resolve the function in the next library. Keep `panel-1/`
and `panel-symbol/` under `lab/results/b7/` with `dot-1/`.

2,048 output rows, inner dimension 5,120; six threads on a token and
four on more. Median µs of three rounds, 0.20–0.52 other cores.

| Product | Columns | Shipped | Dot alone | With panels |
|---|---:|---:|---:|---:|
| q5_K | 1 | 80.8 | 71.0 | 69.2 |
| q5_K | 4 | 381.6 | 332.8 | 193.9 |
| q5_K | 64 | 5,946.9 | 5,147.1 | 2,991.0 |
| IQ4_XS | 1 | 72.7 | 58.3 | 58.5 |
| IQ4_XS | 4 | 343.6 | 275.8 | 134.3 |
| IQ4_XS | 64 | 5,342.5 | 4,195.1 | 1,985.4 |
| q4_K | 1 | 59.7 | 59.9 | 60.8 |
| q4_K | 4 | 278.4 | 278.8 | 170.2 |
| q4_K | 64 | 4,283.1 | 4,299.5 | 2,587.3 |

No panel runs at one column, and q4_K's dot is unchanged. This justifies
the server, not a release or a draft. No new halt, fault, timeout,
suspend or OOM kill.

### 4.76 B7: shorter CPU reads with the original greedy ids

2026-12-19 01:27–01:29, `lab/b7_cpu.py host-arm --arm panel-symbol`.
Repeat §4.70's **hybrid** input on the §4.75 CPU build, unchanged
512-token floor. AC, 0.74 / 0.71 other cores, both Tern panes shown,
Reduce Motion on. 30.88 GiB or more available afterwards. No additional
halt, fault, timeout, suspend or OOM kill. `lab/results/b7/host-arm/`.

| 96 in, 64 sampled | Read s | Generate t/s | End s | Worst FPS read / generation |
|---|---|---|---|---|
| Shipped hybrid | 20.06 / 20.05 | 4.58 / 4.52 | 33.83 / 34.00 | 114.8 / 114.6 |
| ARM hybrid | 11.52 / 12.21 | 4.57 / 4.56 | 25.30 / 26.02 | 114.4 / 113.7 |

- Both new servers matched all **64/64 greedy ids**, no paced submissions.
  25.2 / 23.5% off time to finish. Unlike the isolated dots, no material
  difference in generation. The second round held 118.0 FPS or more;
  the first missed. Not a scrolling or release result.
- `lab/results/b7/agent-arm1/run.log`: the next preflight found the
  console busy, no server started. The finished plan's earlier log
  was only 53 s old. `progress.watched` excluded the last server log
  but still reported that earlier one as an unplanned run for a minute.
  A log older than the finished plan is not a new run. The existing
  console stayed open; the change applies at its next start.

### 4.77 B8: how many tokens a verification pass must deliver

2026-12-19 01:36–01:45. `lab/b8.py verify-control`, raw inputs, native
logs, compressed graph placements and `widths.json` under `lab/results/b7/`.
First attempt `verify-widths/` stopped at a Python argument error before
any product check. M1 Max on AC, dashboards open and shown, Reduce Motion
on, no other GPU workload started. 0.32–0.37 other cores, 34.79 GiB or
more available after prefix processing, no new halt, timeout, fault, OOM
kill or suspend. No draft, es2gears or Chrome, **not a desktop gate**.

- b13019, §4.59 profile build `5275fbe95646…` on Fedora `9db58d81fd7d…`,
  LOW, 8 ms heavy graphs, 8,192 context, F16 KV, flash attention, one
  sequence. CPU means the normal host weights with the 512 floor and
  original dots, not CPU_REPACK. Six threads at one, four at wider batches.
  GPU means full offload. 203/203 CPU matches before timing: 33 shapes at
  the prefix and five widths, plus the output head at each width.
- Start from §4.70's 96 ids, save 163,188,532 bytes of sequence state on
  **each** backend, restore its own state before each width. Feed the
  same 16 ids of the first hybrid answer, regardless of the winner at
  any position. Request logits on **every** token. Separate placement
  children confirmed 497 products at the requested width for every pass,
  all CPU or all Vulkan. No placement trace on the timed processes.
- Time includes batch setup, `llama_process`, synchronization and getting
  each logit pointer. Excludes sequence restore, logit comparison,
  sampling and any work to propose tokens. One warm-up then three rounds,
  reversing width order. Median of the rounds' mean pass times. The ratio
  to a single step is the number of tokens a pass must deliver to break
  even **before** draft costs and any replay.

| Width | CPU ms | CPU break-even | GPU ms | GPU break-even |
|---:|---:|---:|---:|---:|
| 1 | 227.05 | 1 | 186.48 | 1 |
| 2 | 529.06 | 2.33 | 301.02 | 1.61 |
| 4 | 1,001.66 | 4.41 | 723.55 | 3.88 |
| 8 | 1,929.55 | 8.50 | 2,842.89 | 15.25 |
| 16 | 3,674.68 | 16.18 | 1,778.36 | 9.54 |

- All three rounds repeated their argmaxes and difference measurements.
  CPU: every wider path changed the winner on row 12 from id 1510 to
  220, margin 0.0068 one way to 0.028 the other. Maximum absolute
  difference from width one across all 16 × 248,320 logits: 0.416.
  GPU: no argmax change; maxima 0.0047, 0.0048, 0.0068, 0.637. Between
  CPU and GPU the one-wide winners differed on rows 8 and 12. This is
  not sampling the answers again.
- **No draft can pay at these median costs on the original CPU path.**
  The all-GPU target has room at two, not eight. At four even perfect
  acceptance and free drafting could not give 5%. Sixteen would require
  more than twice §4.54's mean progress per cycle on a different engine.
  Do not copy its width. Test the new ARM panels separately before
  considering the embedded MTP layer on the hybrid.

### 4.78 B7: completing the ARM panel, including q6_K

2026-12-19, AC, M1 Max, Tern Reduce Motion on, both dashboards open
and shown at the sampled boundaries. No new halt, fault, timeout,
suspend or OOM kill. Results in `lab/results/b7/`.

**First ARM worker, one observation each.** §4.74's fixed exchanges,
`agent-arm-clean1/` and `agent-arm-scroll1/`, 01:30–01:36, 0.62–1.07
other cores. Both calls and the answer correct, same rendered histories,
same cache counts, zero paced submits. Returns 78.88 s without Chrome,
78.78 scrolling, worst 116.7 / 113.8 FPS; 5.1 and 4.6% late on the two
reads beside Chrome. Faster than §4.74's CPU but still under the frame bar.
These are **not** the final preview binaries.

**q6_K.** From the export, q6_K is 11.76% of weights touched generating
but 6.12% of the 24.08 billion weights in wide prompt products: the
248,320-row output projection and three last-layer products are only
one column reading. Each scale covers 16 values. Unpack the two high
bits into positions four and five, subtract 32 on each byte before
the signed dot and accumulate integers over the original groups.
Reuse that extraction in the single-column and four-column kernels.

- `panel-q6/`, `host-q6/`, 01:46–01:48. CPU `18ff26f3bde2…`.
  598,284 floats equal with panels off and on, including q6_K.
  §4.70's hybrid request: **23.75 / 23.75 s**, 8.80 / 9.04 t/s
  reading, 4.91 / 4.80 generating. All 64 greedy ids matched both times,
  worst 117.5 / 115.5 FPS overall. 0.68 / 0.69 other cores during
  requests, 30.64 GiB or more available. One run of two requests.
- The four-column q6_K product still cost 70% of stock, against 38–50%
  on IQ4_XS and q5_K in §4.75. Clang's ARM output had **four** SDOT
  instructions in the inner loop with shifting addresses, scales and
  shifts. Unroll the 16 groups with the offsets and shifts constant:
  64 SDOTs in the block loop, no spills there. Then do it for q4_K
  and q5_K's four groups too. IQ4_XS was already unrolled.
- `panel-plane/`, `panel-all-planes/` (01:50–01:51): the one ARMv8.2
  CPU target only. `preview-panel/` (01:55): all variants and the
  full server, **CPU `06f842a26760…`**. The initial preview build
  stopped after linking, before its manifest, when the build script
  changed underneath it (`preview-link/`); no test used that build.
  All three comparisons have the same 598,284 reference values by
  hash `a64bdff792…` and every one matched. 0–1.09 other cores over
  the short graph measurements. µs for §4.75's 2,048 × 4 by 5,120,
  medians of three:

  | Product | Original CPU in preview comparison | q6 added | q6 unrolled | All planes | Preview |
  |---|---:|---:|---:|---:|---:|
  | q5_K | 381.7 | 207.7 | 194.0 | 166.7 | 167.0 |
  | IQ4_XS | 343.3 | 164.6 | 131.1 | 131.1 | 131.2 |
  | q4_K | 279.2 | 209.6 | 169.4 | 136.1 | 136.6 |
  | q6_K | 527.3 | 365.6 | 169.8 | 170.3 | 169.5 |

The q6_K loop change did not target IQ4_XS or q4_K. Their improvement
between the first two trials is not attributed to the q6_K change.
Take the last build through the turn and cold checks; do not project
single-core or small matrix time directly onto generation.

### 4.79 B8: the panels change the verification decision

Same fixed 96 + 16 ids, one 163,188,532-byte checkpoint, every logit,
thread counts, CPU placement and three rounds as §4.77. AC, both
dashboards shown, no frame comparison. `lab/b8.py` with `--panel` on
`panel-q6` at 01:49–01:50, `preview-panel` at 01:55–01:57. 0.32–0.45
other cores, ≥35.10 GiB available after prefix, no halt, fault, timeout,
suspend or OOM kill. These are the exact server libraries. The separate
layout processes used b13019's scheduler log, only nodes assigned after
the width marker, 497 products on CPU at all five widths. `verify-arm6/`,
`verify-preview/` in `lab/results/b7/`.

| Width | Original CPU ms | With q6_K ms | Preview ms | Preview break-even tokens |
|---:|---:|---:|---:|---:|
| 1 | 227.05 | 209.46 | 224.48 | 1 |
| 2 | 529.06 | 439.27 | 455.77 | 2.03 |
| 4 | 1,001.66 | 591.04 | 507.55 | 2.26 |
| 8 | 1,929.55 | 1,118.26 | 961.29 | 4.28 |
| 16 | 3,674.68 | 2,256.36 | 1,944.21 | 8.66 |

- The recorded winner ids, margins and logit difference summaries against
  width one match §4.77's CPU in all rounds. The changed winner at row
  12 is still there. These summaries are not a cross-build comparison
  of every raw score.
- Four rows are now cheaper than three single steps. **Try native MTP
  with three proposals**, not one. Then try the eight-position DFlash2
  separately. At 4.6 tokens a cycle (§4.54, different engine and work)
  the latter has only about 71 ms left for the entire draft, rejection
  and replay cost. The test is a completed request, not that estimate.

### 4.80 B7: integrated preview checks

2026-12-19 01:55–02:06, AC, Tern Reduce Motion on and both dashboards
shown, live router empty. Same binary for all checks: `lab/b7-server
--preview`, b13019 plus the shipped patches and the changes in §§4.72,
4.75 and 4.78. Server `357d4cbd5ec0…`, implementation `f3e8cc9c4727…`,
CPU `06f842a26760…`, Vulkan `ec7f7f5a4b83…`, Fedora `9db58d81fd7d…`.
No private driver, cooperative paths or speculative decoding.

- `preview-panel/` and `verify-preview/` in `lab/results/b7/` are
  §§4.78–4.79. `preview-products/`: **264/264 CPU comparisons** on
  Vulkan, all 33 shapes at 64, 71, 92, 233, 276, 305, 511 and 512.
  `preview-edges/`: that CPU, backend and driver by hash in the private
  router; 0 / 230 / 2,178 / 2,220 paced submits on the four requests of
  §4.73, checkpoints exactly 63 / 64 / 511 / 512. 0.35 / 0.42 other cores.
- `preview-select/`: all six §4.72 worker choices repeated. 0.27–0.48
  other cores, ≥17.35 GiB available after each load. Nothing written to
  the installation. This is the worker configuration test, not the
  cold bench.
- `preview-greedy/`: two §4.70 requests, original 512 threshold. 0.72 /
  0.75 other cores, ≥30.57 GiB available afterwards. **Same 64 greedy
  ids** in both. 10.58 / 10.56 t/s reading, 4.85 / 4.59 generating.
  End 22.05 / 22.81 s (34.8 / 32.9% off §4.70). Worst 115.0 / 118.8
  FPS reading, 116.4 / 116.8 generating. No halt, timeout, fault, OOM
  kill or suspend in any of the checks. No release from this result.

### 4.81 B8: native Qwen3.8 MTP pays on the edit

12-19 02:08–02:18, `lab/b8_mtp.py native-mtp verify-preview`.
`lab/results/b7/native-mtp/`. AC, Tern Reduce Motion, both dashboards
shown, no scrolling workload. 0.53–0.84 other cores during requests,
≥31.89 GiB available afterwards. No new halt, fault, timeout, suspend
or OOM kill. **All arms the same timed build**, §4.79 plus the server
timers and width counts (`lab/spec/{timing,b8-passes}.patch`), not
the delivery build. CPU `ea76732fb551…`, server `8d505fb3c142…`,
implementation `7c258b9ea9be…`, Vulkan `1c9923c2b6bd…`, Fedora
`9db58d81fd7d…`. One slot, 8,192, hybrid 512, 6/4 threads, no paced
submit. Four fresh workers, off / MTP / MTP / off; three draft
positions from the **embedded** head. No external model. No governor
in the timing path.

Five zero-temperature uncached requests each. Counting smoke first;
§4.32's file edit, code, prose and tool call with identical inputs.
Wall is through receipt of the full response including prefill and
any draft work, not including load or template preparation on the raw
prompts. Counts the same both rounds. `passes` includes retries; `rows`
includes rejected positions. Progress excludes the first token (sampled
on the prompt). A width isn't the number delivered.

| Request, in → out | No draft s | MTP s | Accepted / proposed | Target passes / rows with MTP | Delivered per pass | Same result |
|---|---:|---:|---:|---:|---:|---|
| Count, 19 → 16 | 5.35 / 5.66 | 4.75 / 4.48 | 11 / 11 | 4 / 15 | 3.75 | All ids |
| Edit, 163 → 133 | 45.02 / 43.09 | **32.54 / 32.70** | 99 / 99 | 33 / 132 | 4 | All ids; only `timeout=5` changed to `timeout=10` |
| Code, 27 → 96 | 24.13 / 23.30 | 18.77 / 19.18 | 63 / 93 | 32 / 125 | 2.97 | All ids; capped continuation, not a tested solution |
| Prose, 29 → 96 | 23.80 / 23.76 | 22.95 / 23.11 | 56 / 115 | 39 / 154 | 2.44 | **No**: first difference at index 5, no credit |
| Tool, 284 → 27 | 35.57 / 34.81 | 33.44 / 32.59 | 19 / 21 | 7 / 28 | 3.71 | One `read_file`, `src/main.rs`, `tool_calls` stop; not a raw-id test |

- 363 single steps versus 115 calls including 91 rejected proposals,
  **zero replays** in either round. On the edit, 29.07 / 27.27 s in the
  target fell to 14.52 / 14.91; the head took 1.65 / 1.62 s proposing,
  0.25 / 0.25 s processing generated rows and 0.30 / 0.30 s on the
  prompt. 8.03 / 7.85 generated t/s. The prose's 2.44 tokens per call
  only just covered the 2.26 of §4.79 plus the head. Not evidence of
  general acceleration, or of exact agreement with single-token greedy.
- Worst available 5 s windows: control 114.8 FPS, MTP 117.0. No complete
  phase window for counting, or generating the MTP tool call. **Take the
  embedded head into the private router as an option**, on the exact
  GGUF only, and measure the streamed edit and calls there. No release.

### 4.82 B8: separate DFlash2 test, eight positions are not eight steps

12-19 02:18–02:23, `lab/b8_mtp.py matched-dflash verify-preview
--dflash native-mtp`. `lab/results/b7/matched-dflash/`. Same hashes and
requests as §4.81; controls there, not repeated. Only `draft-dflash2`,
seven proposals, draft on CPU. [Inco Q4_K_M](https://huggingface.co/incoai/Qwen3.8-27B-DFlash2-GGUF/tree/144eb06583b4fb0b6e54bc814b16a206a240f4d2),
1,143,006,816 bytes, SHA-256 `d169ad335929adc0d77e10e2523f968f3e75f547637ad739b0a137ccde111b5f`.
The [eight-position draft](https://huggingface.co/incoai/Qwen3.8-27B-DFlash2/blob/015e795645c74b1a0eeef3b570031fb62e769bc5/config.json)
is from the family in §4.54, **not** the same engine, workload, target
or quantization as Splash. AC, 0.61–0.89 other cores, both dashboards
shown. ≥24.94 GiB available after requests. No new halt, timeout, fault,
OOM kill or suspend. Worst measured window 115.0 FPS, no scrolling.

| Work | Wall s | Generated t/s | Accepted / proposed | Target calls / rows | Delivered per call |
|---|---:|---:|---:|---:|---:|
| Count | 4.67 / 4.64 | 6.77 / 6.82 | 13 / 13 | 2 / 15 | 7.50 |
| Edit | 32.20 / 31.86 | 8.37 / 8.15 | 115 / 119 | 17 / 136 | 7.76 |
| Code | 21.14 / 21.24 | 5.26 / 5.23 | 75 / 137 | 20 / 157 | 4.75 |
| Prose | 35.72 / 36.00 | 2.90 / 2.94 | 59 / 246 | 36 / 282 | 2.64 |
| Tool | 30.37 / 31.37 | 7.10 / 6.92 | 22 / 28 | 4 / 32 | 6.50 |

- Same ids on counting, edit and code, same correct function and path.
  Prose again diverged at index 5. 79 calls, 259 rejected positions,
  zero replays each round. Edit: target 14.16 / 14.50 s plus 1.51 /
  1.59 s proposing, 0.08 / 0.08 s processing and 0.10 / 0.11 s on
  the prompt. Prose delivered far below §4.79's 4.28 break-even even
  before the head's 3.20 / 3.16 s proposing.
- **Keep MTP, not the separate draft.** The edit, code and tool request
  together cost 83.71 / 84.47 s against MTP's 84.75 / 84.47 and off's
  104.72 / 101.20. No 5% over MTP, ≥5 GiB less available at load,
  and a much slower prose continuation. No new download for the user.

### 4.83 B8: verification does not share the GPU's prompt workload

12-19 02:23–02:24. `lab/b8.py verify-threads --threads verify-preview`.
§4.81's edit has **33 four-row target calls**, every row returns logits.
b13019's `llama_context::process_ubatch` takes the batch pool for
`n_tokens > 1`, so these use the four prompt threads even though §4.79
found all 497 products on CPU. This is not a reason to increase `-tb`
during offloaded prefill (§4.18).

Same binary libraries, inputs, checkpoint and per-logit comparison as
the host in §4.79. One worker, same 16 fixed positions, change threads
only for width four, reverse order each round. Four threads 406.89 /
404.78 / 406.24 ms a call, six **313.89 / 322.92 / 336.91** (79.5% of
the median). Same reported winners, margins and error summaries over
all positions in all six groups, including §4.79's one discrepancy
against serial. AC, 0.49 other cores, both dashboards shown, no frame
probe, ≥35.01 GiB available after load. `lab/results/b7/verify-threads/`.
**Try the generation pool for the host verifier**, not for the draft or
wide read. Require an actual wall saving over the same MTP head.

`edit-products/`: old console still reported a lab run on the first
preflight; stopped before touching the GPU. After it reported the plan
ended, `edit-check/`: all 33 preview CPU matches on Vulkan at 159
columns (the edit's 163 less the checkpoint tail). 0.34 other cores.
No new halt, fault, timeout, OOM kill or suspend in these checks.

### 4.84 B6: saving the wrong conversation

12-19 02:24–02:31. `lab/b6_return.py title-control`, one diagnostic
per case in `lab/results/b7/title-control/`. §4.80 preview, original
512 floor, no draft. Private 8 GiB disk cache on the SSD, separate
temporary directory per case. Neither installed cache nor services
used for these requests. AC, 0.59–0.67 other cores, both dashboards
shown, at least 29.97 GiB available afterwards, no new halt, fault,
timeout, OOM kill or suspend. No Chrome load.

Through §4.74's second correct tool call. Send the same 380-token
request and, on return, the same 687 tokens. In two cases ask for a
title in between (21 in, 4 out). For the return count from **before**
eject, including save, worker exit, next load and restore; the first
time is to visible tool output, not the role delta. Fixed history.

| After the initial call | Source | Matched / reused / read | Bytes saved and restored | Save / restore ms | First / finish s | Worst FPS |
|---|---|---:|---:|---:|---:|---:|
| Title only | RAM | 407 / 407 / 280 | – | – | 31.70 / 36.10 | 115.0 |
| Eject only | Disk | 407 / 407 / 280 | 497,368,160 | 255 / 83 | 37.06 / 41.42 | 116.2 |
| Title and eject | Disk | 1 / 0 / 687 | 315,362,744 | 172 / 46 | 74.80 / 79.14 | 114.5 |

- Model loads 6.72 / 6.71 s. Both disk restores **succeeded**. In the
  last case the title displaced the 407-token conversation into RAM,
  the governor saved the live 24-token slot, and eject discarded the
  RAM copy. This lost 407 reusable tokens, not 407 matching tokens
  rolled back on the selected state. The exact history still existed
  when the server saved the title.
- This is a reason to try **one extra continuation**, not a new cache
  service or a session-id match. Preserve the primary and its checkpoints,
  bound the extra data, verify exact tokens at admission and keep it
  opt-in. Measure the same return including the additional I/O. The
  controls say nothing about arbitrary compaction or a partial branch.

### 4.85 B8: the file edit through the normal model path

12-19 02:31–02:37. `lab/b7_agent.py`, `lab/results/b7/edit-{shipped1,
preview1,mtp1,fast1,fast2}/`. Same §4.81 task through a private router
and governor at 65,536, 8 ms, streamed `/v1/chat/completions`.
One cold edit per fresh worker, after load, with es2gears. Primary:
wall to the end of the correct file with the one requested change.
All five passed: same input ids (`844c72ba0e…`), 163 read, 133 out,
`stop`. The table separates the first useful delta from finish. **One
request per diagnostic**, two for the combination to compare §4.83's
pool change with. No claim about every edit or general chat.

| Worker | Offload from | Draft | First s | Finish s | Worst FPS |
|---|---:|---|---:|---:|---:|
| Installed binaries, private ports | 512 | None | 34.01 | 65.32 | 116.3 |
| §4.80 preview | 512 | None | 15.41 | 42.77 | 117.2 |
| Same | 512 | MTP | 16.08 | 32.47 | 114.2 |
| Same | 64 | MTP | 6.06 / 5.87 | 23.51 / 23.86 | 113.7 / 115.3 |

- The temporary preset enables MTP for the one verified GGUF, never a
  guessed sidecar or model name alone. Accepted 99/99 each time. On
  the last row the worker used 3.17 / 3.17 CPU cores through first
  token, 4.87 / 4.85 from then on; that includes the draft, not just
  target work. The tool and edit workloads need not have the same
  winner.
- AC, 0.49–0.58 cores beside the workers, both dashboards shown, ≥27.54
  GiB available afterwards. No scrolling workload. No new halt, fault,
  timeout, OOM kill or suspend. Desktop bar missed in every cell.

### 4.86 Agent build: integrated checks and the verification pool

12-19 02:39–02:54. `lab/b7-server --agent` in isolation, **no timing
patches**. §4.80 plus the verification pool and the opt-in secondary
state below. Same build manifest on the checks and streamed edits.
Server `371c5b010f47…`, implementation `d55da4fed09e…`, libllama
`8972fc0ed167…`, CPU `6136c4d3909b…`, Vulkan `765e6114ba2d…`,
Fedora `9db58d81fd7d…`, governor `483531a76cb3…`. AC, Tern Reduce
Motion and both dashboards shown. No new halt, fault, timeout, OOM
kill or suspend. `lab/results/b7/`:

- `final-panel/`: 598,284 identical CPU outputs with the panels on and
  off, each against the installed library. 0–1.67 other cores across
  the subsecond cases. `final-products/`: **330/330** Vulkan comparisons
  to CPU, §4.80 plus 159 and 378. `final-edges/`: 0 / 230 / 2,185 /
  2,285 paced submits at 63 / 64 / 511 / 512 before the four-token tail.
  0.36 / 0.38 cores beside the work.
- `final-select/`: both options on, the router started Qwen3.8 at
  64 with three proposals; Gemma, Inkling and Qwen4 at 512 with **no**
  draft. Off and custom Qwen3.8 workers at 512 and 256 without drafts.
  ≥17.65 GiB available after load, 0.24–0.57 other cores. `final-greedy/`,
  the two §4.70 requests without either switch: all **64 ids** matched
  each time, 21.70 / 22.32 s, worst 116.1 / 114.4 FPS, 0.75 / 0.66
  other cores.
- `agent-edit-{fast1,fast2,mtp1,fast-scroll1}/`: for the host-weighted
  dense target with three rollback positions, run the verification of
  up to four output rows on the generation pool. The draft and wide
  prompt retain their old pools. Same input digest and exact file as
  §4.85, 99/99 accepted each time. No slot persistence here. With short
  offload, 5.90 / 5.90 CPU cores from first sample, 14.87 / 14.89 s
  generating, **20.89 / 20.74 s total** (11.2 / 13.1% less than §4.85
  with short offload and MTP on the original pool). 0.51–0.79 other
  cores, ≥27.53 GiB available after the requests. Without short offload,
  16.91 s reading and 14.79 generating; no 5% end-to-end claim there.
  First scroll 21.86 s; Chrome late 3.2% at loaded idle and 5.2% reading.
  The desktop still fails. These rows qualify the pool change, not
  the subsequent §4.89 binary.

### 4.87 B6: the secondary continuation and a one-token miss with MTP

12-19 02:54–03:06, §4.86 build, `lab/b6_return.py`, fresh private
router per case. AC, 0.48–0.62 other cores, ≥26.89 GiB available
afterwards, Tern Reduce Motion and both dashboards shown, no Chrome
workload. No new halt, fault, timeout, OOM kill or suspend.

- With the normal slot cache on, the preview can append **one** text
  state: the last RAM entry if longer than the current task, on a single
  slot without projector or adapters. Never supplant the primary. Keep
  native sequence data and token ids, not copies of the old checkpoints.
  Both must fit the RAM cache's byte limit; the governor's disk limit
  and atomic replacement apply to the entire file. Validate lengths,
  tokens and an xxHash checksum before offering that state to the
  normal scheduler on a fresh worker. This detects damage, not malicious
  changes. No cross-model reuse, session-id lookup, prompt comparison
  in the governor or new polling. Count selection of the rehydrated RAM
  entry as disk and record the RAM load too.
- `lab/results/b7/branch-{plain1,title1}/`: §4.84's title and eject case,
  same model, binary, requests, 512 floor, no draft. Change only the
  secondary state. First look, one each. Both calls correct.

  | Saved | Bytes | Save / restore ms | Reused / read | Visible / finish incl. eject, s | Worst FPS |
  |---|---:|---:|---:|---:|---:|
  | Title | 315,362,744 | 163 / 48 | 0 / 687 | 76.12 / 80.47 | 114.0 |
  | Both | 498,942,104 | 293 / 104 | 407 / 280 | **37.94 / 42.46** | 114.8 |

- `branch-safety/`: with short offload, continue the *title* instead.
  The intact file, a flipped bit in the secondary checksum and truncation
  before that checksum all returned the right title, **24 reused, 22
  read**. RAM held the 407 older tokens only with the intact record.
  A different question with an intact record matched three tokens,
  reused none and answered correctly. Worst windows 118.9–119.6 FPS.
- **Failed** `branch-max1/`: short offload and MTP. The first call
  generated 29 tokens, not 28, for the same visible function and
  arguments. Saved and restored 408 tokens behind the title. The
  secondary needed an exact continuation; the server chose the title
  and read all 687. Correct tool, 32.96 s, 110.7 FPS, wrong reuse.
  `mtp-tool-frontier/` isolated the issue in the **live slot**, no
  persistence: 407 matched, 376 reused from a checkpoint, 311 read.
  On the last turn 715 matched and were all reused. Both returns
  correct, 25.04 s at 111.3 FPS. These are not matched cache hits.
- The recurrent target defers the last full four-position verification
  batch and stores its pending inputs in the state. b13019 reports
  only the final position as available on admission and clears the
  rollback bound on sequence restore. **Test whether the full pending
  window can be reused**, with identical next logits before and after
  serialization. Do not guess that the last token is punctuation, trim
  the text, or trust an unverified prefix.

### 4.88 Safety stop after the shipped scrolling control

12-19 03:07–03:11, AC, both dashboards shown, Reduce Motion on.
`lab/results/b7/agent-base-scroll3/`. The installed binaries on private
ports, no candidate code, no draft. Third scrolling control, **failed
at shutdown**. 0.73 other cores, ≥29.47 GiB available after requests.
Both tool calls and answer correct, 407 / 714 reused, the two returns
117.387 s, worst 115.0 FPS; Chrome 2.6% late at loaded idle and 4.0,
2.2 and 6.5% reading. No paced submits in any phase. These timings
remain in the comparison; this is **not** a third passing control.

- `kernel.log` on the monotonic clock: the last answer ended at
  37193.489580 s with two halts on the boot. At 37195.036019, **1.546 s
  later**, two timeouts, one unmapped read on DCMP(6), event slots
  124 and 122, two recoveries attempted, halts 2 → 4. No OOM kill.
  Five matching log lines, not five incidents. The router log has
  the worker idle, with its exit command 9.58 s after it went idle.
  This was **before** the worker unload. The termination requests to
  the frame clients followed a 1.5 s wait for their reports; the old
  lab did not timestamp those signals. `[INFERENCE]` The timing fits
  teardown as in §4.47; the kernel does not name a client. The guard
  stopped the sequence. No repeat of the failed arm.
- `egl-utils-9.0.0-12.fc45`, [Mesa demos 9.0.0](https://archive.mesa3d.org/demos/mesa-demos-9.0.0.tar.xz):
  `eglut_wayland.c` cleans up on window close but has no equivalent
  SIGTERM handler. The lab also signalled Chrome's entire process group
  during scrolling. Changed the lab only: on SIGTERM, finish EGL work
  at the next swap on the owning thread, release the surface and context,
  terminate EGL and reap the process. `gears-stop.c` is loaded only into
  the lab's gears process. No extra wait while sampling. Then park the
  page, acknowledge after two frame callbacks, signal only the browser
  parent and wait for exit. Record both boundaries. The page acknowledgement
  is not a GPU fence.
- 03:16–03:19, AC, before more inference: `recovery-64/`, 33/33 CPU
  matches on the same Fedora driver, 0.27 other cores. `drain-clients/`,
  first readiness check rejected EGLUT's startup output before the marker;
  Chrome parked and exited. `egl-drain/`, read through the marker: scroll,
  video and WebGL with **no inference**. All three frame counters exited
  0 in 11–20 ms; all three Chrome instances acknowledged and exited 0.
  0.57–0.97 other cores, no further timeout, halt, fault, suspend or OOM.
  Scroll alone: worst 116.0 FPS and 3.4% late. That is not an exemption
  from the desktop gate or proof the fault cannot recur.

### 4.89 B6/B8: a saved verification window can back up

12-19 03:19–03:27, AC, both dashboards shown, 0.13–1.05 other cores.
Same Fedora, governor, server entry point, CPU and Vulkan libraries as
§4.86, now implementation `5a744401e590…`, libllama `0724d69a3633…`.
`lab/b7-server --agent`, §4.86 plus `lab/perop/b8-frontier.patch`.
No further timeout, fault, halt, suspend or OOM. `lab/results/b7/`:

- The extra token is real. `engine-frontier/title-1-router.log`, with
  b13019's slot comparison on for this synthetic file task: after 407
  matching tokens the saved call has **198** (newline), the next
  rendered request **248046** (`<|im_end|>`). The function and its
  arguments are identical. The server must discard that position,
  **not** count it as a hit or treat arbitrary whitespace as equivalent.
- Use the target's deferred-commit state only with the shared model
  draft and text. Keep the existing position API and checkpoint
  semantics. For admission, a private, untrimmed recurrent tail whose
  **full** pending batch and rollback bound agree can resume as far
  back as its first pending row, subject to attention's own bound.
  The inputs travel with native sequence state. On restore reinstate
  the bound only for a full window: a shorter one could already have
  used its rollback. The ordinary token comparison and reuse decision
  choose the state, including from the secondary record. No file
  layout change, extra checkpoint, guessed tool syntax or prompt rewrite.
- `engine-rewind/`, `lab/b8.py engine-rewind --rewind engine-panel`.
  §4.79's fixed prefix with three recurrent rollback positions.
  From the same four-position evaluation, remove 0, 1, 2 or 3 tokens,
  feed a different continuation, compare **all 993,280 next scores**
  (248,320 each) live versus after native sequence save and restore:
  bit-identical. Both rejected a fourth position, a second trim and
  rollback of a five-token batch. 0.47 other cores, 35.26 GiB available
  after load. Numerical check, not a speed measurement.
- `engine-panel/`, `engine-products/`, `engine-edges/`, `engine-select/`:
  598,284 reference CPU results matched in both modes. Same CPU and
  Vulkan hashes as the 330 checks in §4.86. Another 165 CPU matches at
  64, 232, 307, 511 and 512, covering the new widths and cutoffs.
  0 / 230 / 2,176 / 2,339 paced submits on the boundary probes;
  again all six worker choices of §4.86.
- `engine-frontier/`: §4.87's failed case, same 408-token secondary
  behind a 25-token title. Reused **407** from disk, read **280**,
  same correct second tool call. 543,590,276 bytes written and read,
  301 / 111 ms to save / restore. From before eject, 18.26 s to visible
  tool output, 21.02 s through finish. 0.49 other cores, ≥26.64 GiB
  available, 113.4 FPS worst. One diagnostic, no Chrome workload.

### 4.90 Cold regression through both routers

12-19 03:27–03:53, M1 Max, AC, Fedora 26.3.2, preemption on, both
dashboards shown, Tern Reduce Motion. `BENCH_ROUTER=agent python3
bench.py run 2026-12-19-agent`, `lab/results/bench/`. §4.89's binaries
on 18733/18735, private generated presets, 8 ms active. Short selection
on; none of the three qualify. No draft. `installed` is **not** the
candidate: live 8088/8080, idle 16 ms before and after every request.
Server `4ebaedd1b05e…`, implementation `16747c3f5ecf…`, libllama
`d0db12283c03…`, CPU `9acfbf786996…`, Vulkan `342d569400c5…`. Both
used Fedora `9db58d81fd7d…` and 65,536 per slot.

The recorded live services stayed up. Explicit load, warm-up, measurements
and unload with `autoload=false` bypassed saves and restores. Checked
the governor instance and request counter, waited for each PID to exit.
All three live slot files retained inode, length (680,784,340 bytes
total) and mtime. All 27 measurements uncached, same lengths as §4.51:
6,792 → 512 / 3,393 → 192 / 3,046 → 192 respectively. Medians of
three; raw minima across eligible 5 s windows rounded to tenths.
“Other” is the range of concurrent CPU cores. Late is Chrome's median
reading, not a best round.

| Model, block | Read / generation t/s | Worst FPS read / generation | Late | Other | Least available GiB |
|---|---:|---:|---:|---:|---:|
| Gemma clean | 310.5 / 19.4 | 112.9 / 113.4 | – | 0.45–0.51 | 46.83 |
| Gemma scroll | 298.3 / 18.1 | 111.8 / 112.3 | 6.1% | 0.67–0.69 | 46.27 |
| Gemma installed | 334.0 / 19.6 | 77.7 / 107.9 | – | 0.56–0.67 | 46.92 |
| Inkling clean | 105.9 / 6.7 | 91.0 / 114.0 | – | 0.82–0.85 | 22.07 |
| Inkling scroll | 99.7 / 6.5 | 89.0 / 113.3 | 12.4% | 1.06–1.23 | 21.30 |
| Inkling installed | 109.8 / 6.8 | 68.3 / 114.8 | – | 0.82–0.85 | 22.21 |
| Qwen4 clean | 200.9 / 15.5 | 92.8 / 114.6 | – | 0.84–1.07 | 16.96 |
| Qwen4 scroll | 185.9 / 15.4 | 98.7 / 114.9 | 12.3% | 1.01–1.09 | 16.15 |
| Qwen4 installed | 203.5 / 15.7 | 80.4 / 114.5 | – | 0.84–0.94 | 17.32 |

- **Desktop failed on all three**, on both paths. Against §4.51's
  clean 65,536 rows the candidate retained 96.4 / 97.0%, 97.1 / 88.7%
  and 97.5 / 101.5% of prompt / generation speed. The installed Inkling
  also generated at 87.5% of its §4.51 installed rate. The blocks differ
  in pace and work alongside them: no attribution of that loss to the
  CPU change, and no declaration of cold parity.
- Nine drained gears exits and three acknowledged browser exits. Four
  halts before and after, no new fault, timeout, suspend or OOM. No
  change to the installation, release charts or recommended defaults.

### 4.91 Preview launch, exit and return

12-19 03:54–03:59, `lab/results/b7/preview-launch/`. Same machine and
§4.89 build. Functional checks, not a bench. Both dashboards up. Private
cache home on the SSD. No file from the owner's cache used.

- `lab/a3i-preview --short --mtp --remember`: the private list offered
  all four models; MTP only on Qwen3.8. Selected it in the actual chat
  on 18735, sent an arithmetic question, read **42** and the completion
  on its dashboard. Default launch: no draft or disk cache; selected
  Gemma and received **7**. Both 8 and 16 ms states observed. The two
  private browser tabs were released, not the installed or lab dashboard.
- The terminal's SIGINT to the foreground process group saved the loaded
  slot and closed both ports. Signalling just the supervising shell PID
  in the first check had not interrupted the launcher. Restarted with
  the same preset and a continuation of a fixed raw-id request: **193
  of 194** from disk, one evaluated. The first launch used the caller's
  file mask inside a 0700 directory. The launcher now also sets 0077;
  verified the subsequent save was 0600. Disabled persistence and erased
  that one test file through the preview API. No file at default exit.
- Tested SIGTERM too. A second launch, an active lab run, a relative
  cache home and an inference override were refused. Same installed
  service PIDs, four models unloaded and three slot files totalling
  680,784,340 bytes before and after. No new GPU event or OOM kill.
  The isolated launcher is not an installation or service migration.

### 4.92 Isolated update and rollback

12-19 04:02. `lab/results/b7/preview-update/install.log`. Three
throwaway checkouts: a local origin with two branches and no new tags,
the earlier a3i tree and a clean b13019. Private home, state, cache,
configuration, runtime and temporary directories. Only the file transport
allowed. First isolated PATH omitted the user's `glslc`; the installer
stopped at the dependency check. Added the actual compiler's directory
to that process's PATH. No package operation.

- `install.sh --check` left the old tree without the launcher.
  `--ref review-agent` advanced `63159f59f7` to `28acc78783`, re-executed
  that installer and applied all four **shipped** patches. Verified the
  preview command, build script and replay patch against the local
  origin, ran `lab/a3i-preview --help`, checked state `current`.
- `--ref before-agent` took the tree back and re-executed the earlier
  installer. The preview command and replay patch were absent, all four
  installed patches already applied, state `current`. Both directions:
  unchanged service files and presets, no units created.
- Tested source update and installer handover with `--no-build` and
  services, widget, auto-update, models, harnesses and kernel changes
  disabled. Not a release-tag rollout. The preview build and actual
  runtime exit are §§4.89 and 4.91. Removed the isolated checkouts
  and temporary homes.

### 4.93 Three tool turns on the delivery build

12-19, AC, Tern Reduce Motion, both dashboards shown. Active governor
at 8 ms, Fedora 26.3.2, 65,536, private router over the normal model
directory and presets, disk saves off. The control is §4.74's two
rounds plus the missing third in each block (00:56–04:06); the candidate
is §4.89, short offload and native MTP, 03:59–04:11. No repeated
control after the §4.88 incident. `lab/results/b7/agent-base{,-scroll}3/`
and `engine-fast-{clean,scroll}{1,2,3}/`.

Same rendered inputs (380, 687, 951) and fixed histories in all 12
sequences. **36/36 correct**: `read_source(cpuprobe.c)`, then
`read_source(wlvsync.c)`, then `16 MiB; 96x96`. Compared parsed
function names, arguments and visible content, not random call IDs.
The server actually evaluated 380 + 280 + 237 on the control and
380 + 280 + 236 on the candidate. Control matched and reused 407 and
714, candidate 407 and 715. The opening call generated 28 versus
29 tokens, not identical ids. Both resumed requests together generated
40 on every run. Count **both** returns, from HTTP send to end of
stream, not the pause sending the next request or model load.
Medians of three except all three wall observations and worst FPS.
First is to the second tool call's first useful delta.

| Path | Initial s | First s | Read / generate on returns, s | Both returns s | Median s | Worst FPS | Other cores |
|---|---:|---:|---:|---:|---:|---:|---:|
| Shipped, clean | 85.60 | 60.08 | 108.70 / 8.12 | 116.82 / 117.01 / 116.79 | 116.82 | 112.8 | 0.58–1.00 |
| Preview, clean | 17.30 | 11.28 | 18.52 / 6.12 | 24.96 / 24.70 / 24.42 | **24.70** | 112.3 | 0.69–0.73 |
| Shipped, scroll | 86.01 | 60.04 | 108.89 / 8.49 | 118.77 / 117.37 / 117.39 | 117.39 | 115.0 | 0.68–0.73 |
| Preview, scroll | 18.49 | 12.01 | 19.82 / 6.35 | 29.15 / 25.93 / 26.18 | **26.18** | 111.5 | 0.81–0.90 |

- **78.9% less wall clean, 77.7% less scrolling.** Most of the gain
  came before generation. At least 26.51 GiB available after the
  preview turns. No fault, halt, suspend or OOM on these six preview
  sequences or the third clean control. The third scrolling control
  finished its answers but failed at teardown with two halts (§4.88).
  §4.88 also changed shutdown for subsequent rows, not the workload
  while measuring.
- **No desktop pass.** On the two return reads, Chrome late
  2.7 / 6.5%, 2.8 / 2.7%, 2.2 / 6.5% on control; 6.9 / 5.9%,
  6.1 / 3.8%, 4.4 / 4.3% on preview. Preview loaded idle 3.6%, 3.0%,
  1.3%. Do not trade the frame bar for a shorter period below it.

### 4.94 Three-round streamed file edit

12-19 04:11–04:26, plus the first shipped clean control from §4.85.
Same 163 input tokens by digest, 133 out through `stop`, **all 12 files
correct**, one change to the timeout. No tools, no cached input, private
router, same preset, active 8 ms. No slot files. One request per fresh
worker. The measured wait starts after model load. All six candidate
requests on §4.89, 99 of 99 proposals accepted each time. No credit
for §4.86's earlier binary. Medians by phase, all three wall times,
worst eligible 5 s window over the edit. AC, Tern Reduce Motion and
both dashboards, ≥27.22 GiB available after the requests. No new fault,
timeout, halt, suspend or OOM. `lab/results/b7/edit-shipped*` and
`engine-edit-fast*`.

| Path | Visible s | Generation s | Finish s | Median s | Worst FPS | Other cores |
|---|---:|---:|---:|---:|---:|---:|
| Shipped, clean | 34.01 | 28.72 | 65.32 / 62.83 / 62.66 | 62.83 | 115.3 | 0.58–0.65 |
| Preview, clean | 5.84 | 14.00 | 20.48 / 19.28 / 19.84 | **19.84** | 115.8 | 0.57–0.70 |
| Shipped, scroll | 34.12 | 31.03 | 65.30 / 65.54 / 65.02 | 65.30 | 114.7 | 0.86–0.89 |
| Preview, scroll | 6.28 | 14.12 | 20.30 / 21.19 / 20.39 | **20.39** | 112.6 | 0.71–0.84 |

- **68.4% / 68.8% less wall.** This is a copyable edit, not a
  prediction for arbitrary code generation. The first control preceded
  §4.88's safety stop. No interruption in this comparison.
- **Desktop failed.** Chrome 5.2 / 2.2 / 3.5% late while the shipped
  workers read, 5.9 / 6.0 / 6.0% on the candidate. Immediately before
  the candidate edits the same page reported 0.7 / 1.2 / 1.1% late
  and gears 119.1 / 119.0 / 119.2 FPS worst. The loss cannot all be
  assigned to an already late desktop.

### 4.95 Recovery on the delivery worker: failure paths

12-19 04:26–04:40. `lab/results/b7/engine-{continuity,one-slot,safe,
state-eject,greedy}/`. AC, active 8 ms, both dashboards shown, no
scrolling workload, 0.60–0.85 other cores. §4.89 by hash. No further
halt, timeout, fault, suspend or OOM. Private temporary slots on the
SSD, identical initial and returning requests to §4.84.

- No drafting or short offload, the same title then eject. Primary
  only: **0** reused, 73.94 / 78.31 s through visible output / end.
  Secondary enabled: **407** reused, 37.63 / 42.18 s. Saved and restored
  315,362,744 and 498,942,104 bytes respectively. Both file calls
  correct. Worst 117.9 / 114.5 FPS. One comparison, not the three-round
  result with all options.
- With short offload, resume the title: intact, checksum damaged, or
  truncated before the checksum, **24 reused and 22 read** each time.
  The earlier 407-token state remained in RAM after the intact load
  and was absent in both damage cases. Different question: three
  matched tokens, none reused, 17 read, correct new answer.
- Short offload and MTP: the original conversation returned from the
  primary slot after eject without a title (541,868,200 bytes, 18.46 /
  21.49 s) and from RAM after a title without eject (11.52 / 14.82 s).
  **407 reused, 280 read** each time. Worst 113.2 / 111.9 FPS, ≥27.14
  GiB available after requests.
- §4.70 greedy, 512 floor, both new processes: all 64 ids equal to
  the installed hybrid. 21.89 / 22.23 s, 10.80 / 10.35 t/s reading,
  4.85 / 4.86 generating. Worst 118.4 / 113.7 FPS.

### 4.96 An interleaved title and eject, with drafting and short offload

12-19 04:41–04:59, `lab/results/b7/fast-{single,double}{,-scroll}{1,2,3}/`.
§4.89 worker in both arms, same temporary 8 GiB cache on the SSD,
same active 8 ms, same `--short --mtp` preset, both dashboards shown.
AC, 0.65–0.86 other cores, ≥26.20 GiB available after each request.
No further GPU timeout, fault, halt, OOM kill or suspend. No cache
shared between cases. Order double / single then reverse then double /
single; opposite start with Chrome.

Ask for the first tool, request the title, eject and ask for the
second tool. Change only whether the previous longer thread travels
in the file. **All 12 sequences correct**; same rendered prompts and
tool arguments, 28 generated on the return. Count elapsed time from
before eject through first visible tool output and through finish.
Model reload took 6.39–6.51 s. Medians of three except the individual
end times and worst FPS.

| Saved, desktop | Reused / read | Save / restore ms | Visible s | Finish s | Median s | Worst FPS |
|---|---:|---:|---:|---:|---:|---:|
| Primary, clean | 0 / 687 | 177 / 51 | 29.73 | 33.77 / 32.74 / 32.39 | 32.74 | 111.1 |
| Both, clean | 407 / 280 | 289 / 113 | 18.23 | 22.48 / 20.98 / 20.99 | **20.99** | 113.8 |
| Primary, scroll | 0 / 687 | 183 / 53 | 30.85 | 34.07 / 35.35 / 33.89 | 34.07 | 111.3 |
| Both, scroll | 407 / 280 | 299 / 116 | 19.14 | 21.82 / 22.35 / 21.91 | **21.91** | 116.0 |

- Primary 344,033,676 bytes, both 543,590,276 bytes written and read.
  **35.9% less wall clean and 35.7% less scrolling**, including the
  extra 190.31 MiB each way. The 408-token earlier thread supplied
  exactly 407 tokens, not the unshared newline. The comparison is
  against persisting the title alone, **not** against persistence off.
- Chrome late 5.0 / 5.8 / 5.0% on the single-slot-file control read,
  3.2 / 3.8 / 3.6% with the earlier thread. Speed and correctness pass;
  **desktop still fails**. Keep persistence opt-in and the cache private.

### 4.97 Isolate the ARM worker on the same returns

12-19 04:59–05:14. §4.93 fixture and controls. Same §4.89 candidate
without short offload, MTP or persistence. AC, 0.70–0.78 other cores
clean and 0.94–0.97 scrolling, both dashboards shown. ≥29.47 GiB
available after requests; no new GPU event, suspend or OOM. Three
rounds each in `lab/results/b7/agent-panel-{clean,scroll}{1,2,3}/`.

- **Exactly the control's counts**, not just visible work. 380 + 280 +
  237 evaluated, 0 / 407 / 714 reused, 28 + 28 + 12 generated. No
  paced submit in any phase. Both correct calls and the same final
  answer in all six sequences. §4.89 and §4.95 separately check CPU
  outputs and greedy ids.
- Clean: 59.83 / 60.20 / 58.85 s on both returns, median **59.83**
  against 116.82 (48.8% less). Scrolling: 60.44 / 62.34 / 63.22 s,
  median **62.34** against 117.39 (46.9% less). Median time reading
  51.72 / 53.96 s, generating 8.13 / 8.37 s. The CPU change alone
  pays in reading; neither a new GPU kernel nor a draft is needed for
  this gain.
- Worst 115.1 / 116.5 FPS. Chrome late 2.6 / 2.6%, 2.7 / 3.6% and
  3.4 / 4.0% on the returns, 1.5 / 3.2 / 1.1% at loaded idle.
  Less scrolling loss than §4.93's fast path here, still **not a pass**.
  Keep the stock threshold and no draft as the preview's default.

### 4.98 Gate 4: what the compacted history must still say

12-19 05:14–05:43. §4.89 worker with short offload, no draft or disk
restore, 65,536, active 8 ms. AC, Tern Reduce Motion, both dashboards.
0.73–0.94 other cores, no further GPU event, OOM kill or suspend.
`lab/b6_replay.py`, `lab/results/b7/{gate4-*,receipts-*}/`. Fixed
client messages with the same two file calls, a 558-token side title,
a revision to the *earlier* file, a handoff and two follow-ups. The
client did not feed sampled replies into subsequent requests. No model
or governor rewriting of input. Individual diagnostic observations.

- The system says to use `read_source` once per file. The short handoff
  said that had been done and gave the correct new answer `32 MiB; 96x96`.
  **Failed at resume, both with reuse and without** (`gate4-warm`,
  `gate4-cold`). Identical rendered ids. Both asked for `cpuprobe.c`
  again. One reused 305 tokens of 354, the other read all 354. A cache
  fix cannot supply evidence the client removed.
- `--keep-tools`: retain both tool calls with their IDs and just the
  relevant line of each result in the shortened history. Same system,
  tools, first six requests, last user question and answer tests. Resume
  now 492 tokens. **Correct in all five nine-request sequences below**,
  including the follow-ups asking separately for size and dimensions.
  Same rendered ids and 119 generated tokens in each sequence. A finding
  for these inputs, not an automatic compactor.

  | Replay | Reused / read | Handoff send to resumed content s | Whole task s | Worst FPS |
  |---|---:|---:|---:|---:|
  | Warm | 3,579 / 2,024 | 19.50 | 104.08 | 109.4 |
  | Cache disabled | 0 / 5,603 | 50.33 | 223.36 | 103.0 |
  | Title during first call | 3,579 / 2,024 | 18.66 | 105.02 | 108.6 |
  | Cache disabled, scroll | 0 / 5,603 | 55.93 | 236.81 | 105.3 |
  | Warm, scroll | 3,579 / 2,024 | 20.17 | 112.60 | 109.0 |

- A warm title between turns left the main history in RAM: 407 reused
  on return. A title sent **5.668 s before** the first call finished
  waited 5.665 s in the server queue. Title first content / finish
  21.56 / 22.35 s against 15.73 / 16.37 between turns. First tool
  itself finished in 18.57 vs 18.42 s. No concurrent throughput claim.
- Replacing the first file's result by `#define MEM_BYTES (32u << 20)`
  matched 414 tokens, resumed at 407, evaluated 294. The handoff reused
  712 of 747; compaction matched 313, resumed at checkpoint 305; the last
  two requests read 24 and 29. Warm Chrome reads 1.7–6.6% late, cold
  4.7–7.6%. ≥26.50 GiB available during these five runs, system swap
  used up to 1,196 MiB. Desktop failed in both orders.

**B9: appended vs fresh.** `receipts-{append,fresh}-frames`, separate
runs with §4.69's actual Wayland surface as well as gears. Only the
handoff request differed: append to the conversation or send the history
as JSON in a fresh question. Both completed all nine requests correctly.
AC, 0.77 / 0.74 other cores. All 13,477 / 14,604 updates joined to
socket sends. 11,604 / 12,592 shown, 1,871 / 2,010 discarded, two
outstanding each. Compare just the handoff read:

| Handoff | Input / reused / read | Paced submits | Prompt s | Through resumed content s | Late / long / intervals | Largest gap ms |
|---|---:|---:|---:|---:|---:|---:|
| Appended | 747 / 712 / 35 | 0 | 4.07 | 19.62 | 16 / 0 / 463 | 20.89 |
| Fresh | 551 / 0 / 551 | 2,452 | 15.90 | 31.28 | 344 / 47 / 1,398 | 50.07 |

A **shorter input caused more work**. After the fresh handoff the main
thread came back from RAM at the same 305-token checkpoint. Of the 47
long gaps on the fresh read, 23 crossed discarded updates. In the other
24 the next update was already sent ≥12.80 ms before predicted refresh.
The title had 51 / 48 long gaps, loaded idle one / zero. Avoiding a
rebuild removed the long gaps during that read; it did not fix the
other phases. Neither a proof of compositor receipt nor a reason to
put fixed gaps into attention.

### 4.99 Gate 4 found an out-of-range split-K buffer

12-19 05:43–05:45. `lab/results/b7/gate4-prefix-1536/`, §4.89
binaries. AC, 0.68 other cores, Tern Reduce Motion and both dashboards
shown. **Worker aborted** on the 5,991-token opening request, after
admission and before its first generated token. No GPU halt, timeout,
fault, suspend or OOM. `context-router.log` has the 1,531- and
1,895-token checkpoints and then `ggml-vulkan.cpp:7767`, “Requested
preallocation size is too large”. No retry of that build.

- This was not a proxy timeout. After 1,895 the graph had 4,092 rows
  before the four-token tail. Of the 33 wide products in §4.59, six
  gate/up projections are 17,408 outputs by 5,120 inputs. The paced
  K count here is 10. Each slice writes one full f32 result into a
  **single** temporary binding. 17,408 × 4,092 × 4 × 10 =
  **2,849,341,440 bytes**, against a 2,147,483,647-byte limit. Even
  unlimited free RAM would not make this fit. §4.45's output head
  failure is the same class of error.
- `lab/perop/b7-range.patch`: constrain the paced split count by
  `maxStorageBufferRange` divided by the bytes in the actual output,
  including batch planes, **before** checking 256-element K alignment
  and the nonempty last split. One slice needs no temporary. No model
  name, fixed prompt cap, larger allocation or disabled bounds check.
  At width 3,084 all ten fit. At 3,085 nine would fit in bytes but
  only seven survive alignment. At 4,092 use seven (1,994,539,008
  bytes), at 4,096 seven (1,996,488,704). No change to attention.

**The safety trace changed the next decision.** `lab/b7_range.py`,
`range-check/` at 05:49–05:53 and `range-paced/` at 05:55–05:59.
AC, both dashboards, 0.44 / 0.47 other cores in the numerical checks
and 0.57 in both traces. Same model, Fedora and entry point as §4.89.
Each build: `test-backend-ops test -o MUL_MAT -b Vulkan0 --test-file
range.ops`, 50 µs, pace all. **30/30 against CPU each**: all six
affected weight formats at 64, 3,084, 3,085, 4,092 and 4,096. Then a
fresh hybrid, no warm-up, 2,048 fixed uncached ids and eight generated,
8 ms active. `GGML_VK_PACE_TRACE_US=16000` read before going longer.

The first trace had 217 waits ≥16 ms, all on dense matrix pipelines.
**199 on the first three visits to a shape.** A new dispatch could be
estimated at over 200 ms yet cut in just two: a ceiling of two, doubled
only on subsequent visits. Even one part had 43,520 workgroups.
`lab/perop/b9-matrix.patch` lets the existing estimate choose the
first cut on large dense products, raising that ceiling to one part
per 1,024 workgroups at most, capped at the longest grid axis. Early
parts in the trace cost roughly 2–6 µs per workgroup. No change to
the cost estimator, adaptive doubling, small-node policy, attention,
routed-product grid, shader tile, idle budget or driver.

| Vulkan backend | Prompt t/s | Submits | Waits ≥16 ms | Of these, first three visits | Sum of these waits | Longest | Worst read FPS |
|---|---:|---:|---:|---:|---:|---:|---:|
| Range only `23a831a555b5…` | 33.80 | 6,666 | 217 | 199 | 7.649 s | 98.731 ms | 73.3 |
| Range and first cut `9d973b1a34b1…` | 33.53 | 7,678 | 58 | 35 | 1.108 s | 24.400 ms | 100.8 |

- Same eight greedy ids. **99.2% of prompt speed, 75.3% off the
  longest wait**, meeting the prior 95% / 50% screen. Host waits,
  not shader times or a guarantee of an 8 ms deadline. One trace each;
  no frame-pass claim. No new GPU incident or OOM. Carry the latter
  through the failed history and requalify the product. The previous
  candidate's timings are not release evidence for this binary.
- **Same request that aborted** (`range-prefix-1536/`, 05:59–06:04).
  All four fixture token lists identical to the failed run. The opening
  call completed: all 5,991 read, 28 out, correct `cpuprobe.c` call.
  176.28 s to visible tool output, 182.46 through finish. AC, 0.64
  other cores, no new halt, timeout, fault or OOM. With the diagnostic
  second surface, 76.1 FPS worst reading; still not a desktop pass.

### 4.100 Gate 4 at depth: the one-quarter boundary

12-19 05:59–06:23. `lab/b6_context.py`, `range-prefix-{1536,6400}/`
under `lab/results/b7/`. Storage-safe §4.99 build, 64 threshold, no
draft. 65,536 in the worker, histories that fit a 32,768-token client.
Not a capacity comparison, live agent, screenshot task or replay of
the Mac's text. Qwen3.8 text GGUF only. AC, both dashboards shown,
0.64 / 0.60 other cores, no scripted Chrome, ≥25.34 / 26.51 GiB free
for allocation after requests, system swap used 1,186 / 1,180 MiB.
No further fault, timeout, GPU halt, suspend or OOM.

Fixed actual rendered ids, tools and system prefix. Retain the two
call records and result lines (§4.98). Take each history through the
first file call, save its live state to a private SSD file, interpose
a 558-token title, then compact. For the other side of the boundary,
restart the worker, recover **that first call** before extending it with
a real file result, ask for the title and compact again. The compacted
answer from the earlier case therefore cannot be waiting in RAM.
One diagnostic on each side. All 12 replies correct.

| Shared / quarter boundary | Old state | Compacted input | Selected | Reused / read | Visible / end s | Worst read FPS |
|---|---:|---:|---|---:|---:|---:|
| 1,534 / 6,136 | 6,018 | 1,738 | RAM checkpoint | 1,531 / 207 | 10.03 / 13.27 | 114.9 |
| Same | 6,325 | 1,738 | RAM checkpoint | 1,531 / 207 | 11.06 / 14.12 | 109.0 |
| 6,396 / 25,584 | 25,461 | 6,600 | RAM checkpoint | 6,393 / 207 | 11.34 / 15.41 | 116.2 |
| Same | 25,767 | 6,600 | RAM checkpoint | 6,393 / 207 | 11.39 / 15.48 | 111.9 |

- **Three** matching tokens reread on all four. No one-quarter cliff
  with the existing B6 scheduler. The long first call read 25,433
  from zero, 961.65 s to visible output, 975.04 through finish. Its
  extension matched 25,460 and resumed at 25,429 from disk. Without
  MTP there was no pending verification window to cover the differing
  last position. Files 1,022,142,168 / 2,296,903,020 bytes, native
  saves 113 / 332 ms, restores 186 / 1,017 ms. No saved state committed.
- **B9, same clock as §4.98.** On the 5,991 / 25,433 cold reads,
  22,895 / 128,627 paced submits. Worst 76.1 / 78.3 FPS. Probe long
  gaps: 429 / 1,946 of 14,092 / 80,587 intervals, maxima 116.76 /
  100.18 ms. Loaded idle: one / zero. Of these long gaps, 109 / 555
  had intervening discarded updates. In the other 320 / 1,391 the
  update had been sent at least 12.34 / 11.35 ms before predicted
  refresh. On the compacted reads there were 10 / 13 long gaps on
  the shorter history and 6 / 8 on the longer. Reusing the prefix
  avoided a long rebuild; neither the changed first cut nor the cache
  protects every frame at depth.

### 4.101 Cold regression of the storage-safe preview

12-19 06:23–06:50. `BENCH_ROUTER=agent python3 bench.py run
2026-12-19-range`, `lab/results/bench/`. Same three models, requests,
65,536 context, three rounds, Tern Reduce Motion and both dashboards
as §4.90. AC, preemption on. **This is the corrected worker**:
§4.90's entry point and CPU, implementation `5a744401e590…`,
libllama `0724d69a3633…`, Vulkan `9d973b1a34b1…`. In this build the
matmul code and the first cut differ. No draft, no earlier offload
selected for these three. Same live binaries as §4.90, same Fedora
driver `9db58d81fd7d…` on both paths. The private governor stayed at
8 ms. The live governor was idle, 16 ms at both ends of every request.
Medians of rates and Chrome late fraction reading, worst eligible 5 s
windows. The time at the machine was not reserved.

| Model, block | Read / generation t/s | Worst FPS read / generation | Late | Other cores | Least available GiB |
|---|---:|---:|---:|---:|---:|
| Gemma clean | 316.6 / 19.7 | 113.6 / 111.6 | – | 0.55–0.64 | 46.68 |
| Gemma scroll | 292.2 / 18.3 | 112.9 / 111.8 | 6.5% | 0.80–0.85 | 46.02 |
| Gemma installed | 333.4 / 19.8 | 76.6 / 112.2 | – | 0.67–0.68 | 46.83 |
| Inkling clean | 106.6 / 7.0 | 93.4 / 117.6 | – | 0.83–0.85 | 22.14 |
| Inkling scroll | 100.7 / 6.6 | 95.0 / 115.7 | 11.8% | 1.06–1.08 | 21.46 |
| Inkling installed | 110.8 / 7.1 | 73.2 / 117.4 | – | 0.84–0.89 | 22.14 |
| Qwen4 clean | 201.3 / 15.9 | 101.9 / 116.7 | – | 0.81–0.84 | 16.69 |
| Qwen4 scroll | 190.2 / 15.5 | 104.1 / 117.0 | 8.8% | 0.99–1.05 | 16.06 |
| Qwen4 installed | 204.3 / 15.7 | 81.3 / 117.4 | – | 0.79–0.87 | 16.79 |

- **No cold release.** Against the preceding preview, the clean rows
  retained 101.9 / 101.4%, 100.7 / 104.6% and 100.2 / 102.5% of prompt /
  generation speed. Against §4.51 at the same context those are 98.3 /
  98.4%, 97.7 / 92.8%, 97.7 / 104.1%. The live Inkling control is also
  down, at 90.5% of its earlier installed generation rate. No claim that
  the private changes caused or recovered that difference. Neither
  router met the frame requirement.
- All 27 answers at the requested lengths with zero cached tokens.
  No change to the three live cache files by inode, size or mtime,
  even across the two benches. Four halts throughout, no further
  fault, timeout, OOM kill or suspend. The services remained up.

### 4.102 Admission, update and restart of the corrected preview

12-19 06:50–07:05. `lab/results/b7/`, §4.101 binaries and governor.
AC, both dashboards shown, 0.11–0.86 other cores across the checks.
No new GPU fault, timeout, halt, OOM or suspend.

- `range-products/` stopped **before starting**. The running console
  saw the last installed journal snapshot as a fresh server log
  (§4.101). At 06:51 it reported the 33-request plan ended. No
  process restart. `safe-products/`: **363/363** Vulkan products
  matched CPU at widths 64, 71, 92, 159, 232, 233, 276, 305, 378,
  511 and 512. `range-edges/`: zero / 230 / 2,242 / 2,378 submits
  on 63 / 64 / 511 / 512.
- `range-select/`: the actual router started Qwen3.8 with threshold
  64 and the native draft. Gemma, Inkling and Qwen4 stayed at 512
  without a draft; opt-out 512 and an explicit 256 both held.
  `range-panel/`, `range-rewind/`, `range-greedy/`: all 598,284 CPU
  outputs, 993,280 replay scores live and restored, and both default
  64-id greedy sequences matched their references. Not greedy
  equivalence with the optional earlier GPU placement or drafting.
- `preview-update/install.log`: ran §4.92's isolated source update
  and rollback on `c6dcd73b31` too, comparing both new overlays to
  the build inputs. Both re-execs reached `current`, service files
  unchanged. No service or release-tag installation.
- `range-launch/`: selected Qwen3.8 in the actual preview chat with all
  three options on. **51** for 33 + 18. Followed with the 177-token
  seed and interrupted the terminal. One 355,740,588-byte file, 0600
  under 0700. Restart reused **193/194** from disk, one evaluated.
  Disabled saving, deleted that test slot by API, closed the preview,
  removed the temporary home. Both private ports free. Same live
  services, same three installed files and no model loaded.

### 4.103 Tool returns and file edit on the corrected worker

12-19 07:05–07:18, `lab/results/b7/range-fast-{clean,scroll,edit-scroll,edit}/`.
§4.101 build, normal model path on private ports, `--short --mtp`,
active 8 ms, 65,536, no disk slots. Three fresh workers in each block.
AC, both dashboards up, Tern Reduce Motion, ≥26.03 GiB available
after the requests. No further halt, fault, timeout, OOM or suspend.

**Same work as §4.93 and §4.94.** Reuse those shipped controls, not
the earlier candidate measurements. The third scrolling tool control
had two GPU halts at teardown after all answers (§4.88). Identical
rendered inputs by digest. Correct file names in order, exact final
measurements and exact edited file on every preview request (24/24).
On the returns 407 + 715 reused, 280 + 236 evaluated, 28 + 12
generated. One more token generated on the opening call and one
more reused on the last return than shipped, as in §4.93. Edits all
163 in, 133 out. Accepted 21/21 and 9/9 proposals on the returns
and 99/99 on the edit each time.

Wall from send to last delta and stream end, after loading. For the
tools sum the two returns; opening call 16.97 / 17.64 s clean / scroll
on preview, not in the sum. First useful output on the first measured
request. Rates of improvement from medians, not fastest rounds.
Worst 5 s frame windows over the measured work.

| Work | Shipped median s | Preview rounds s | Median s | Saved | First s | Read / generate s | Worst FPS | Other cores |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Tools clean | 116.82 | 25.99 / 24.08 / 22.96 | **24.08** | 79.4% | 11.18 | 18.15 / 5.92 | 112.8 | 0.72–0.79 |
| Tools scroll | 117.39 | 24.70 / 24.82 / 24.64 | **24.70** | 79.0% | 11.49 | 18.84 / 5.88 | 113.2 | 0.80–0.89 |
| Edit clean | 62.83 | 19.99 / 20.24 / 20.58 | **20.24** | 67.8% | 5.83 | 5.83 / 14.43 | 114.8 | 0.61–0.74 |
| Edit scroll | 65.30 | 20.68 / 21.30 / 21.85 | **21.30** | 67.4% | 6.26 | 6.26 / 15.04 | 113.0 | 0.78–0.94 |

**Speed and task pass; desktop fails.** Chrome late on the two
resumed reads 4.6 / 4.7%, 5.3 / 3.4%, 4.9 / 5.0%. On the edit read
5.5 / 4.9 / 7.3%. Loaded idle immediately before the six sequences
0.3–0.4% late, gears ≥120.3 FPS. This time even the idle readings
leave no ambiguity about the missed bar. Neither a general code
benchmark nor a guarantee of identical greedy output.

### 4.104 Saved thread on the corrected worker

12-19 07:18–07:34. §4.96's title, eject and return comparison with
both arms rebuilt as in §4.101. `lab/results/b7/range-{return,single}{,-scroll}/`.
Both first, then primary alone; three fresh workers and private caches
per row. `--short --mtp`, 65,536, active 8 ms, AC, both dashboards,
0.67–0.91 other cores. ≥25.95 GiB available after requests. No further
halt, GPU fault, timeout, suspend or OOM kill.

**All 36 replies correct.** Same rendered inputs by digest, 28 tokens
on every return. The title-only file loaded but gave the main thread
zero tokens. The larger file restored exactly the 407 shared tokens.
The extra 199,556,600 bytes still paid for themselves including
save, unload, reload (6.34–6.49 s), restore and the full stream.
Median seconds except individual finish times, worst eligible FPS.

| Saved, desktop | Read | Save / restore ms | Visible s | Through finish s | Median s | Worst FPS |
|---|---:|---:|---:|---:|---:|---:|
| Title, clean | 687 | 174 / 50 | 28.51 | 31.59 / 31.32 / 31.38 | 31.38 | 111.8 |
| Both, clean | 280 | 162 / 111 | 17.92 | 20.81 / 20.90 / 20.69 | **20.81** | 113.6 |
| Title, scroll | 687 | 179 / 55 | 30.69 | 33.94 / 33.83 / 33.56 | 33.83 | 113.3 |
| Both, scroll | 280 | 294 / 116 | 18.94 | 22.13 / 21.99 / 21.77 | **21.99** | 115.4 |

**33.7% / 35.0% less wall.** Not a comparison with no persistence.
Chrome missed 4.7 / 5.5 / 4.7% of frames on the title-only return
read, 3.8 / 4.1 / 3.7% saving both. Neither passed. Opt-in only.

### 4.105 B3: Inkling, a short edit at depth

12-19 07:34–07:47. `lab/b3_kv.py`, `lab/results/b7/inkling-cached/`.
First look, two orders. **Primary:** time for a correct, short-input,
long-output edit after a real tool call. Revisit §4.47 after B2.
One §4.101 worker at a time on 18733, hybrid, 512, 65,536, LOW,
active 8 ms set directly. No draft or router on this comparison.
Change both K and V at load. The four exported attention cases at
8,192 cells passed against CPU first. AC, 0.68–0.81 other cores per
worker, 0.83–0.94 during edits. Both dashboards visible, gears,
no scripted Chrome. No new GPU event, OOM kill or suspend.

- 7,999 new tokens. Recall the single path at the beginning:
  `read_file` on `src/job_8457/config_fetch.py`. Then replay the
  **same** tool history and return the file with only `timeout=5`
  changed to `timeout=10`. Every path and all 578 characters of each
  visible file correct. All four returns recovered 7,995 of 8,249
  input tokens and evaluated 254. Same rendered ids, not the same
  generation: the model sent reasoning despite effort `none`.
  Recall 131 / 124 tokens and edit 339 / 347 for f16 / q8_0.
- Elapsed seconds on each request from send. FPS is worst 5 s
  window during the whole request. Memory is available after the edit.

| Order | Recall t/s reading | Recall s | Edit read / generate s | Edit generation t/s | Edit wall s | FPS recall / edit | GiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| f16 | 94.25 | 106.87 | 14.98 / 50.21 | 6.73 | 65.21 | 85.9 / 117.7 | 22.44 |
| q8_0 | 95.20 | 101.09 | 14.80 / 47.04 | 7.36 | 61.85 | 88.4 / 117.8 | 23.83 |
| q8_0 | 95.88 | 100.98 | 14.19 / 48.94 | 7.07 | 63.17 | 82.7 / 116.8 | 23.65 |
| f16 | 95.10 | 106.66 | 14.84 / 51.64 | 6.55 | 66.52 | 84.7 / 117.6 | 23.05 |

**5.14% / 5.04% less wall**, including the eight extra output tokens.
An 8.0–9.3% faster generation phase only just paid for the edit.
Within the lab's observed variation; not a general quality test. The
7,999-token f16 read was above §4.47's 78.75 t/s, not the shorter
§4.101 request. Both formats failed desktop even on the edit alone.
Keep f16. No Gemma change, 32 GB inference claim or hidden per-session
format switch.

### 4.106 B3: where a narrow routed tile pays on a cached tool call

12-19 07:48–08:05. Qwen4, §4.39's 128 × 32 quantised `MUL_MAT_ID`
tile only. **Primary:** wall to the correct streamed tool call on the
*return*. Not throughput of all requests including the seed. `lab/b3_route.py`,
`lab/results/b7/{route-crossover,route-router,route-batches}/`.
AC, both dashboards shown, 0.69–1.03 other cores during measured
calls, ≥15.69 GiB available after them. No further GPU halt, fault,
timeout, suspend or OOM. No Chrome workload.

- `route-crossover`: **16/16** CPU matches using §4.37's captured
  expert ids at four widths. The direct shipped worker loaded the right
  Vulkan library and driver but did not log LOW. Stopped before any
  request. The comparisons below use the real router on private ports,
  verifying both the worker's environment and its libraries. All six
  workers also logged LOW. Same hybrid preset, threshold 512, 65,536,
  active 8 ms, no draft. Fedora `9db58d81fd7d…` throughout. Shipped
  Vulkan `342d569400c5…`, narrow `eb57f21df140…`. Separate b13019
  builds; CPU binaries `9acfbf786996…` and `9f3a08efea31…`, **not**
  a swap of a single shared object.
- `route-router`: identical **40 greedy ids** at 512 on the two
  servers. Completed the first shipped arm. At 511 the narrow worker
  correctly called `read_file` with `src/main.rs` but the instrument
  stopped: **267 paced submits**, not the expected zero. 2,249 reused,
  511 + 4 evaluated as verified in the log, 40 generated. 18.16 s.
- `route-batches`: kept those product, greedy and shipped controls
  after checking inputs and hashes. Completed both orders. Separately
  enabled `GGML_SCHED_DEBUG=2` on a direct narrow worker with the
  same ids and prefixes, ending after one sample. On 511, **all
  1,032 dense and 240 routed assignments on CPU** across the request,
  but Vulkan had 142 RMS normalisations, 224 multiplies, 10 attention
  nodes and other work. At 512 it had **506 dense and 117 routed
  products**. `ggml_vk_get_op_batch_size` tests the third dimension
  for `MUL_MAT_ID`, the second for `MUL_MAT`, but the row count for
  many other operations. A submit alone does not identify placement.
  Do not use the debug run for speed.

Each rendered request was 2,764 tokens. Vary the cached prefix, not
the total length. Prime anew before each call; the four-token tail
is in the rate. All **16/16** timed calls correct, 40 tokens out at
the first three widths and 35 on the last, no paced generation submits.
First order shipped then narrow, increasing widths; reverse both for
the second. Worst eligible 5 s FPS over the request, not the seed.

| New before tail | Reused | Shipped read t/s | Narrow read t/s | Shipped wall s | Narrow wall s | Wall saved | Worst FPS shipped / narrow |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 512 | 2,248 | 111.7 / 116.8 | 130.0 / 131.6 | 7.790 / 7.048 | 6.477 / 6.601 | **16.8 / 6.3%** | 114.3 / 113.4 |
| 1,024 | 1,736 | 128.2 / 157.4 | 165.0 / 163.4 | 11.297 / 9.003 | 9.143 / 8.990 | 19.1 / 0.1% | 97.5 / 113.6 |
| 1,536 | 1,224 | 135.5 / 173.9 | 163.6 / 178.7 | 14.615 / 11.371 | 12.640 / 11.288 | 13.5 / 0.7% | 93.9 / 102.0 |
| 2,048 | 712 | 177.1 / 187.8 | 170.2 / 188.5 | 14.402 / 13.078 | 14.928 / 13.083 | −3.65 / −0.03% | 99.3 / 101.5 |

Only 512 cleared 5% in both orders. The second narrow 512 request
had **no** eligible frame window. The first shipped worker generated
at 11.9–12.3 t/s, the second at 14.9–15.8; §4.101's different cold
request was 15.9. Do not attribute all that drift to a routed prompt
tile. The sign changed by 2,048 for wall; these data do not give a
stable crossover for automatic selection. No desktop pass. Retain the
shipped tile in the preview; the narrow build stays separate.

### 4.107 Gate 4: nine fixed requests on the corrected preview

12-19 08:05–08:19, `lab/results/b7/range-{cold,warm}{,-scroll}/`.
§4.98's `--keep-tools` sequence with §4.101's worker. Short offload,
no draft or disk restore. Fresh start then resident, private router
and governor, 65,536, 8 ms. AC, both dashboards, 0.78–0.95 other
cores. ≥26.87 GiB available afterwards, system swap up to 1,482 MiB.
Four halts throughout, no new fault, timeout, OOM or suspend.

**36/36 correct.** Same rendered ids on all four, 119 generated each,
identical visible text and parsed tool calls. Reuse off vs on, **not**
a stock-versus-preview speedup. Each cell one diagnostic, not a release
comparison. Task starts with sending the first request and ends with
the last follow-up, including the title, changed result, handoff and
bookkeeping between requests. Resume is measured from sending the
handoff request through first useful output on the compacted history.
Server queue ≤0.514 ms.

| Reuse, desktop | Reused / read | Prompt / generate s | Paced submits reading | Resume s | Task s | Worst FPS | Chrome late reading |
|---|---:|---:|---:|---:|---:|---:|---:|
| Off, clean | 0 / 5,603 | 194.99 / 29.43 | 30,351 | 49.57 | 226.25 | 110.0 | – |
| On, clean | 3,579 / 2,024 | 79.76 / 24.99 | 11,097 | 19.82 | 106.06 | 112.9 | – |
| On, scroll | 3,579 / 2,024 | 83.18 / 25.83 | 11,406 | 19.44 | 109.82 | 113.6 | 1.1–5.5% |
| Off, scroll | 0 / 5,603 | 207.21 / 27.99 | 31,131 | 53.82 | 236.64 | 112.6 | 4.0–6.2% |

- Both warm sequences reread just seven matching tokens after changing
  the old file result and eight at compaction. On the call following
  the title, only **one** input token matched the preceding request;
  the selected RAM state matched and supplied **407**. Neither turn
  speed nor frames can be read from the previous input alone. No
  desktop pass.
- `lab/b6_log.py`, offline, `lab/results/b7/gate4-turns.jsonl`.
  125 observed requests including both incorrect summary-only replies,
  plus the failed opening without a completed reply (§4.99). One line
  per observation. `previous_input_common` compares client inputs;
  `matched` compares against the server-selected state, generated
  positions included. Keep its source, checkpoint reason and actual
  reuse apart. Queue is from the server; first sample, visible delta
  and finish are from client send and **include** queue time. Frame
  minima by phase use the recorded eligible windows; null means no
  reading. Overlapping work is not assigned to one client. No text,
  prompt ids or generated token ids in this export.

### 4.108 Can drafting alone keep the desktop on the file edit?

12-19 08:19–08:25. `lab/results/b7/range-mtp-edit{,-scroll}/`.
§4.103's corrected preview, **`--mtp` without `--short`**. The same
normal model path at 65,536, active 8 ms, threshold 512, no disk saves.
Private ports. Same input digest as §4.94, no reuse, 163 read and
133 generated through stop. All six replies returned the correct
file; 594/594 proposals accepted. **Zero paced submits** in both
phases of every edit. AC, both dashboards shown, ≥27.72 GiB available
after requests. No new fault, halt, timeout, suspend or OOM.

| Desktop | First s | Read / generate s | End s | Median s | Shipped median s | Worst FPS | Other cores |
|---|---:|---:|---:|---:|---:|---:|---:|
| Scroll | 16.13 | 16.13 / 12.97 | 30.25 / 29.25 / 28.98 | **29.25** | 65.30 | 115.9 | 0.92–1.02 |
| Clean | 16.71 | 16.71 / 13.38 | 29.35 / 30.09 / 31.53 | **30.09** | 62.83 | 114.8 | 0.66–0.78 |

- **55.2% / 52.1% less wall** than §4.94's shipped controls, counting
  the CPU panel as well as the draft. About 8–10 s slower than also
  switching on short offload. Chrome late while reading 1.3 / 1.8 /
  1.3%, against 0.9 / 0.7 / 0.0% immediately before, and 5.5 / 4.9 /
  7.3% for the faster §4.103 choice. One clean round held 118.5 FPS.
  **Neither option combination passes.** A missed frame on this
  workload cannot be explained by the duration of a paced submit.
- `preview-exit/live.log`, 08:25–08:26. Same live service PIDs,
  four models unloaded, no active requests, three installed slots
  matching by inode, size and mtime (680,784,340 bytes). Private
  ports free. Both dashboards still shown. Four GPU halts on this
  boot, two on entry and two in §4.88. No suspend or OOM kill.

### 4.109 Qwen4: what ran between tool calls

12-20 11:15–11:20 EST, `lab/results/b7/{sysop-control,sysop-batches}/`.
The field report was 20–93 t/s on short reads. That is not the
3,046-token cold request behind §4.101's 201.3 t/s or a benchmark
of a whole turn. §4.33 already has 32–34-token reads around 21–26 t/s
on an earlier 8,192-token setup: there a 227-token edit spent most
of its time generating. Measure the actual split before optimizing.

`lab/b3_sysop.py`: **elapsed from sending the inventory result through
the correct final proposal**, including time between HTTP requests.
Also count from the opening request, after model load. No access to
a real filesystem. Fixed synthetic prior tickets, then `inspect`
with exactly `/lab`, `/lab/cache`, `/lab/state.ini` in that order,
one argument each. The fixtures, not sampled messages, supply the next
input. Only `REMOVE previews; KEEP slots` passes. No commands executed.
Temperature zero, effort none, streamed. The first nonblank text,
reasoning or function delta is not necessarily the first sample. Mark
the last argument fragment usable only after parsing and checking the
complete call. No time credited for truncation or missing work.

- Current `lab/llama-paced`, **not** §4.106's old shipped binaries:
  Vulkan `77f7f56c8330…`, ARM `97b883f4c3ac…`, implementation
  `d9a70699f5d0…`, Fedora `9db58d81fd7d…`. Private router using
  `a3i-presets`, Qwen4-35B-A3B UD-Q4_K_XL (both shard hashes),
  65,536, host weights, 4,096 batch and microbatch, six/four threads,
  LOW, active 8 ms, single slot, no draft. Private governor with the
  new observations, persistence off. Both Tern dashboards shown,
  Reduce Motion on, AC. First control 0.52–0.68 other cores during
  requests, ≥16.51 GiB available afterwards, 33.6 MiB swap in use.
- First observation: **7,245 matched, 7,245 reused**, zero reread on
  the three returns. 335 + 199 + 82 evaluated. Worker admission
  0.091 ms total. Reading took 18.95 s of 22.62 s elapsed. Not a
  disk miss or a decode problem. 2,076 read on opening, full task
  41.62 s, 12.56 s load apart. Include this control in the pairs,
  not a separate fourth round.

`lab/b3_batches.py`: screen **128** against 512. This admits the two
costliest returns and the opening system/tool boundary at 204, but
not the smaller 95 or 78. No search for a universal optimum. Shipped
Vulkan and CPU, `--continuity` test executable in isolation, original
tile, synthetic weights. **57/57 CPU matches**: 15 dense shapes and
four routed projections at each of 195, 204 and 331. Real parity
expert IDs from §4.37, not a claim that the sysop turns chose those
experts. AC, 0.33 other cores.

Separate logged workers, same libraries and governor. Prime exactly
the measured prefix of each rendered request. One sample on the full
ids: same first id in each pair. `GGML_SCHED_DEBUG=2`, **not timings**.
Counts include the four-token tail. Split inputs are dependencies,
not bytes moved or synchronization times. CPU and Vulkan can share
backing memory; scheduling, copies and waits are inside timed wall.

| New before tail | Floor | Dense / routed assigned to Vulkan | RMS norms / multiplies on Vulkan | CPU / Vulkan splits | Inputs to CPU / Vulkan splits |
|---:|---:|---:|---:|---:|---:|
| 331 | 512 | 0 / 0 | 142 / 224 | 143 / 283 | 211 / 529 |
| 331 | 128 | 506 / 117 | 203 / 353 | 145 / 927 | 123 / 1,047 |
| 195 | 512 | 0 / 0 | 132 / 214 | 133 / 263 | 201 / 509 |
| 195 | 128 | 506 / 117 | 203 / 353 | 145 / 927 | 123 / 1,047 |
| 78 | 512 | 0 / 0 | 40 / 70 | 42 / 80 | 40 / 111 |
| 78 | 128 | 0 / 0 | 142 / 284 | 173 / 313 | 241 / 619 |

**Even 78 changed.** Both had zero paced submits there. Other
operations can use the whole row count where `MUL_MAT` uses the
second dimension and `MUL_MAT_ID` the third. At 331 and 195 the
new assignment did not move the whole graph: 526 dense and 123
routed assignments remained on CPU. Placement arms 0.49 / 0.59
other cores. No halt, fault, timeout, suspend or OOM.

### 4.110 Qwen4: time through the cleanup proposal

12-20 11:15–11:35, `lab/results/b7/sysop-{control,screen,third,scroll}/`.
§4.109. Change **only** `GGML_OP_OFFLOAD_MIN_BATCH` in the private
router, one model used. Not an installation setting. A = 512, B = 128.
Clean AB BA AB, scrolling BA AB BA. Fresh worker for each sequence.
Three rounds, medians except the individual loop times, worst eligible
five-second windows and pooled counts of Chrome's complete one-second
reports inside the measured reads. From client send, not including
model load. Frames include inter-turn time. Both Tern dashboards shown,
Reduce Motion on, AC, ≥16.08 GiB available at request ends, ≤96.5 MiB
system swap used. No new fault, timeout, GPU halt, suspend or OOM.

**48/48 correct** with the same rendered ids by digest, parsed arguments,
visible text and output lengths (25, 26, 27, 6). No reasoning delta.
On the three returns **7,245/7,861 input positions reused** (2,100,
2,460, 2,685), all matching positions, all from the live slot. No
save, load or RAM transfer on these returns. ≤0.65 ms worker queue
in total per loop. `first_ms` within 1.39 ms of client first output
and `wall_ms` within 0.73 ms of client finish across all 48 requests.

| Desktop, floor | Three returns s | Median s | Whole task s | Load apart s | Worst FPS returns / whole | Chrome late reading returns / whole | Other cores |
|---|---:|---:|---:|---:|---:|---:|---:|
| Clean 512 | 22.618 / 21.905 / 22.531 | 22.53 | 41.43 | 12.56 | 114.50 / 110.71 | – | 0.52–0.72 |
| Clean 128 | 12.839 / 12.967 / 13.502 | **12.97** | 28.78 | 12.81 | 115.11 / 112.40 | – | 0.58–1.00 |
| Scroll 512 | 24.528 / 24.356 / 23.196 | 24.36 | 43.96 | 12.81 | 119.11 / 110.76 | 0.62% / 2.35% | 0.79–1.19 |
| Scroll 128 | 14.450 / 12.854 / 12.884 | **12.88** | 28.89 | 12.55 | 116.21 / 113.00 | 4.11% / 5.13% | 0.70–0.99 |

| Returns, floor | First sample / first tool delta / complete arguments / finish on inventory result, s | Next tool delta / arguments, s | First text of proposal / finish, s | Read / generate s | Read / generate t/s |
|---|---:|---:|---:|---:|---:|
| Clean 512 | 9.91 / 10.29 / 11.34 / 11.46 | 6.65 / 7.78 | 2.66 / 2.97 | 18.83 / 3.49 | 32.7 / 16.0 |
| Clean 128 | 3.43 / 3.83 / 4.91 / 5.04 | 3.32 / 4.46 | 2.82 / 3.15 | 9.17 / 3.68 | 67.2 / 15.2 |
| Scroll 512 | 10.94 / 11.31 / 12.38 / 12.51 | 7.02 / 8.18 | 2.71 / 3.03 | 20.40 / 3.59 | 30.2 / 15.6 |
| Scroll 128 | 3.43 / 3.82 / 4.95 / 5.09 | 3.30 / 4.46 | 2.81 / 3.12 | 9.14 / 3.66 | 67.4 / 15.3 |

- **42.4% / 47.1% less elapsed on the returns**, 30.5% / 34.3%
  including the opening. Rates count 616 evaluated positions and
  56 generation intervals for 59 samples. No gain from shorter output.
  The smallest turn went the other way: 2.97 → 3.15 s clean. No
  claim of a universal crossover or that 64 would be better.
- **Reject as a default.** While reading the returns Chrome reported
  38/6,097 frames late at 512 and **82/1,994** at 128. Per
  sequence 0.42 / 0.74 / 0.73% against 3.18 / 4.40 / 5.12%, at
  loaded idle 0–0.2%. Even the proposal's read with no paced
  submits had 2.1 / 1.7 / 0.8% late at 128. Fewer paced submits
  (median 733 → 331 on scrolling returns) do not establish a more
  responsive desktop. Keep the candidate in the lab.

### 4.111 Sent before refresh on the Qwen4 tool results

12-20 11:35–11:37. `lab/results/b7/sysop-cycle/`. One diagnostic,
**not a speed arm**. Same 128 worker, scroll and fixed requests as
§4.110, `--no-texts` on the lab governor, §4.69's extra 96 × 96 surface
and socket observer by hash. Both Tern dashboards shown, Reduce Motion
on, AC, 0.72 other cores, ≥15.80 GiB available afterwards. No halt,
fault, timeout, suspend or OOM. Same four correct replies. With the
text view off the client and governor still observed the first useful
delta and first function output. 118.26 FPS worst over the returns;
Chrome late **32/816** reading them. Neither is the probe's rate.

All 4,939 updates sent, 4,317 presented, 621 discarded, one outstanding
at EOF. Join by update id, not adjacent callbacks. For **every** late
presentation pair (>1.5 periods), measure when the second update left
the client relative to the first presentation timestamp plus that
presentation's reported period, including pairs spanning discards.
`cycles.gz` and `frames.gz` in monotonic nanoseconds. The per-stage
`cycle` timing distributions in `sysop.json` use consecutive ids only.

| Stage | Late / presentation pairs | Long (>2.75 periods) | Minimum send lead, ms | Max callback to send for those late updates, µs |
|---|---:|---:|---:|---:|
| Loaded idle | 29 / 1,154 | 0 | 3.44 | 62.6 |
| Opening read | 249 / 1,321 | 36 | 4.15 | 41.8 |
| Inventory result | 77 / 300 | 1 | 3.60 | 22.3 |
| Directory result | 51 / 272 | 0 | 4.72 | 31.6 |
| State file result | 10 / 311 | 6 | 4.86 | 15.2 |

- **0/138 late updates during resumed reads were late to leave the
  probe.** 75 pairs skipped intervening updates. Presentation feedback
  was received a median 1.04 ms after the actual presentation. On the
  last read there were no paced submits but six long pairs.
- This does **not** time Chrome's client, KWin's receipt or its render
  deadline. It localizes the probe miss to after a timely client send,
  not to a particular rendering or scanout stage. No fixed gap or
  new dispatch cut. Test the host path on this workload separately.

### 4.112 Losing a saved conversation is not losing the model

12-20. A cleanup classified private conversation state as downloadable
files. The old governor created the directory at startup or when setting
a limit, not before a save. `saved` counted loaded models even if writing
failed. Worse, `--slot-save-path` is parsed again by **each worker**.
After cleanup a new one could reject the missing directory before
serving a prompt, even with persistence disabled. The unit's
`CacheDirectory` protects service startup, not a later worker launch.

- `lab/b6_loss.py --startup`, `lab/results/b7/slot-init/`. Isolated
  governor, no model or graphics workload. A disabled startup left both
  missing directories missing. Enabled created the path 0700 and notice
  0600. Two sparse 600 MiB entries at a 1 GiB limit: only the newer
  survived, the stale partial went, the notice did not count. A linked
  directory refused deletion. A linked notice did not change its target.
  An inaccessible directory left the proxy up with unavailable counts,
  not zero bytes observed.
- 11:37, `slot-recovery/`. Real Gemma E4B, private `--continuity`
  router, 65,536, 8 GiB temporary SSD cache and private governor with
  `--no-texts`. Six loads, ten observed synthetic 64-position requests
  and one without server observations. AC, 0.66 other cores, both
  dashboards shown. No speed claim, no frame clients, no new GPU
  event, OOM or suspend. No owner slot used.

| Condition | File decision | Source | Matched / reused / read | Matching reread |
|---|---|---|---:|---:|
| Directory removed after router startup, before worker load | missing | cold | 0 / 0 / 64 | 0 |
| Saved file removed, worker ejected and loaded again | missing | cold | 0 / 0 / 64 | 0 |
| Failed save to read-only directory, same worker | skipped | live | 64 / 59 / 5 | 5 |
| Permission restored, saved and ejected, same input | restored | disk | 64 / 59 / 5 | 5 |
| Intervening request, then the earlier input | skipped | RAM | 64 / 59 / 5 | 5 |
| Same file restored but unrelated input | restored | disk | 0 / 0 / 64 | 0 |
| Primary truncated to one byte | rejected | cold | 0 / 0 / 64 | 0 |
| Persistence off, matching file present | disabled | cold | 0 / 0 / 64 | 0 |

The first save recreated the directory. On permission denial the
control reported **0 saved, 1 failed**, and the event stream
`save_failed`. The next save retained 8,549,244 bytes and each restore
read that many. The server rejected the damaged file with 400; the
governor removed it and a later save succeeded. Disabling storage left
the existing file unchanged and did not recreate the notice. Re-enable
and clear removed just the slot. No recovery of deleted contents.

`/a3i/live` was 404. With prompt reuse disabled the API did not report
a reread count. Without the datagram channel the HTTP timings still
showed 59 reused and five read, **no** observed match, source, queue,
restore time or reread. Nonstreaming first output was null. The private
dashboard displayed live, RAM and disk rollback, disk divergence,
refusal and save failure (`dashboard.log`); `loss.json` retains the
controls and the governor observations. No new data channel.

### 4.113 Select one routed worker; compare its short CPU pool

12-20 11:38–11:51. **Private only.** `lab/b7-server --b3`,
`lab/perop/b3-short.patch` above the current stack. Logs under
`lab/results/b7/sysop-{build,products,select,policies}/`. Initial build
stopped at two missing variadic log arguments; no model started.
Corrected implementation `e6b69d74dc79…`, Vulkan `4bbf57596541…`,
ARM `a19957356015…`, same Fedora driver as §4.109. The private
governor is `1dcc23cf2cfb…`. **57/57** product comparisons on this
build before timing. AC, 0.36 other cores.

- `b7_router.py --b3`. Require an M1 Max with 64 GB, both shard
  digests and the first shard's path, `qwen4exp`, width 2,048,
  file type 15, `ngl=0`, LOW, pacing control and the 512 default.
  The **worker** gets 128 before device discovery; the parent stays
  at 512. Six loads, confirmed in the actual child environments:
  Qwen4 128, Gemma and Inkling 512, Qwen3.8 64 with the native draft;
  Qwen4 with the option off 512, explicit 256 kept. AC, 0.58–0.74
  other cores, ≥16.80 GiB available after load. Not a cold bench.
- Alternative `host`: at 512, §4.109 found all 1,032 dense and 240
  routed assignments below the floor on CPU. Short **microbatches**
  use the six generation threads, retaining §4.18's four threads for
  wide reads. Not `-tb 6` for the entire worker. Measured worker CPU
  use during the three returns was 5.79–5.93 cores against 4.18–4.32.
- First look: same private build for all six scrolling sequences, in
  table order then reverse, §4.110's elapsed and frame measures.
  **24/24 correct**; same inputs, 84 generated, 7,245 reused on returns.
  AC, 0.56–1.11 other cores, ≥15.99 GiB available, ≤95 MiB swap used.
  Both Tern pages open. Shown on entry, another tab at exit: the
  extra postflight visibility assertion stopped there, **after** all
  frame clients exited 0. Both webviews were unfrozen and the console
  showed 24/24. Time of the tab change unknown. Retain every cell;
  record foreground status separately from the open-page requirement.
  No halt, fault, timeout, OOM or suspend.

| Private selection | First tool output s | Returns s | Whole task s | Worst FPS returns / task | Late reading returns |
|---|---:|---:|---:|---:|---:|
| Control | 10.48 / 10.44 | 22.90 / 22.76 | 41.90 / 42.10 | 118.09 / 109.82 | 0.78 / 1.47% |
| Host | 9.55 / 9.16 | 21.11 / 19.37 | 38.72 / 36.83 | 118.39 / 111.62 | 1.35 / 1.83% |
| GPU | 3.86 / 3.84 | 13.38 / 14.66 | 29.53 / 31.54 | 117.80 / 111.20 | 2.67 / 3.77% |

Host saved 7.8 / 14.9% on the loop; GPU 41.6 / 35.6%. Neither
met the Chrome bar. No case to substitute threads for every model.
Test the actual CPU expert loop with the original four threads next.

### 4.114 Four assignments to the same expert on ARM

12-20 11:52–12:02. AC, Tern Reduce Motion on and both dashboards
open. Background tab for the CPU checks and on entry to the screen,
shown again at its end. `lab/results/b7/expert-{panel,agreement,screen}/`.
The dense four-column kernels of §4.75 do **not** handle routed
`MUL_MAT_ID`. Qwen4's wide dense q8_0 products already have
llamafile's ARM 3 × 3 kernel. The routed CPU loop instead computes a
dot for each selected expert row separately. In §4.37's 39 layers,
the fractions of assignments in complete groups of four for the same
expert are **18,556/24,336 (76.3%)** at 78, **52,984/60,840 (87.1%)**
at 195 and **93,912/103,272 (90.9%)** at 331. Parity ids at the
observed widths; not a routing capture of the new sysop prompt.

`lab/b7-server --experts`, `lab/perop/b3-panel.patch` on §4.113.
Keep the four batch threads and the 512 threshold. For the selected
Qwen4 worker, gather the existing Q8_K conversions in groups of four
according to the server's expert map. Reuse the ARM q4_K, q5_K and
q6_K products, no weight repack. Disjoint output rows per thread,
at most eight activation blocks on its stack. Leave one to three
remaining assignments on the original dot. No change to generation,
wide offload, submitted shader or driver.

- `b7_panel.py --experts`. First reference generator aborted before a
  comparison: literal backslash-n instead of a line break before
  binary ids. No model or GPU fault. Fixed the delimiter and checked
  all 40 case records before restarting. Preserve the failed record.
- Compare against shipped ARM `97b883f4c3ac…`, four projections,
  one shared activation or eight distinct ones, strided top-eight
  ids, synthetic data, widths 1, 4, 5, 78, 95, 195, 204, 331, 511,
  512. **79,298,560/79,298,560 outputs bitwise equal** on private
  `a1b0a3ba710d…` both disabled and enabled. Three timing rounds
  at 195 *after* both comparisons, activation conversion included,
  0.12–0.47 other cores. No frame claims from this harness.

| Product, output × input | Nodes | Shipped ms | Private off ms | Grouped ms |
|---|---:|---:|---:|---:|
| q4_K 512 × 2,048 | 48 | 10.99 | 10.98 | 5.86 |
| q5_K 512 × 2,048 | 30 | 13.12 | 13.06 | 7.04 |
| q5_K 2,048 × 512 | 16 | 15.79 | 15.76 | 8.21 |
| q6_K 2,048 × 512 | 23 | 18.72 | 18.69 | 8.65 |

Count-weighted sum of these medians **1.604 / 1.601 / 0.823 s**.
Not the elapsed read. On §4.110's scrolling returns, two orders,
the same private worker with and without the opt-in:
**24.29 → 21.98 s and 22.72 → 21.46 s** (9.5 / 5.6% saved).
Whole task 43.58 → 40.29 and 41.85 → 39.47 s. Identical inputs,
all 16 replies correct, identical output lengths and reuse.
Worst FPS on returns **117.01 / 117.33** off / on; over the task
111.71 / 112.40. Chrome late on 44/3,930 returned read frames
off, 60/3,550 on. 0.70–1.06 other cores, ≥16.08 GiB available at
request ends. No halt, fault, timeout, OOM or suspend. **Still not
a desktop pass.** The grouped worker still made 738 / 723 paced
submits on these CPU-product reads.

### 4.115 One CPU split on the short graph

12-20 12:06–12:19, `lab/results/b7/local-{agreement,screen,third}/`.
Same operator task, Chrome scrolling, 65,536, hybrid 512, six/four
threads, active 8 ms, disk off. AC, Tern Reduce Motion, both dashboards
shown at the sampled boundaries. No halt, fault, timeout, OOM or
suspend. **Private build**, `lab/b7-server --local`.
`libllama` `1975a61d2c59…`, ARM `eba60022d134…`, Vulkan
`1ccd2c299273…`, still Fedora `9db58d81fd7d…`. Both ARM paths
matched §4.114's 79,298,560 reference values again (0.24–0.72
other cores across the checks).

At 331 positions the original scheduler gave 426 splits to a graph
and tail whose heavy products were all on CPU (§4.109). `local` adds
one decision to `panel`: decline **optional host-weight offload** when
allocating a graph for 2–511 positions on this worker. Respect explicit
assignments, restore the scheduler's setting after allocation. No new
shader or dispatch cut. On all three workers the logs show **one
split, output CPU** at 331, 195, 78 and each four-position tail. Also
204 and 95 on opening. The wide opening batch still ran hybrid.
One-position generation did not select this path.

**Comparison.** Same binary with both changes off (`control`), both
on (`local`), grouping alone (`panel`), then reverse. Finish with
control and local for three rounds each. **32/32 correct**. All
eight sequences repeated §4.110's inputs, output lengths, tool
arguments, final answer, 7,245 matched and reused, zero matching
rereads. Minimum 15.78 GiB available, swap ≤90.4 MiB in use.
Worker queue ≤0.24 ms over a sequence's returns.

| Policy | First tool delta s | Returns s | Whole task s | Worst FPS returns / task | Late reading returns by sequence | Other cores |
|---|---:|---:|---:|---:|---:|---:|
| Control | 10.96 / 10.33 / 10.43 | 23.50 / 22.58 / 22.61 | 43.09 / 42.41 / 41.78 | 119.01 / 111.42 | 0.54 / 0.42 / 0.67% | 0.76–1.32 |
| Panel, screen only | 9.05 / 9.21 | 20.32 / 20.22 | 38.16 / 38.46 | 118.63 / 111.40 | 1.62 / 0.77% | 0.72–1.14 |
| Local | 9.83 / 8.76 / 9.66 | 21.18 / 20.02 / 20.46 | 39.35 / 38.04 / 38.61 | 117.69 / 111.40 | 0.73 / 0.77 / 0.45% | 0.75–0.90 |

- **9.5% shorter loop** on medians (22.61 → 20.46 s), 9.0% on the
  whole task after load (42.41 → 38.61 s). First delta 10.43 →
  9.66 s, usable arguments 11.51 → 10.68 s, first return finished
  11.64 → 10.80 s. Reading 18.87 → 16.83 s (32.7 → 36.6 t/s),
  generating 3.56 → 3.53 s (15.8 → 15.9 t/s). No consistent extra
  time saving over the panel alone. This is not §4.110's control:
  the latter took 24.36 s scrolling, versus 22.61 on this build.
- The work starts warm. Even the median sum of measured model load
  and whole task, excluding fixture preparation and frame calibration,
  was 55.14 → 53.36 s, **only 3.2% less**. One pair went the other
  way. Loads ranged 12.06–14.06 s on control, 14.06–18.08 on local.
  Do not credit a cold-start win.
- **Missed desktop.** Return reads pooled 31/5,739 late (0.54%) →
  31/4,779 (0.65%), but the state-file read alone had 4/237, 5/116,
  0/120 late on local. The 117.694 FPS window was wholly inside the
  returns, with zero paced submissions. Across the entire task, late
  while reading **293/11,499 → 304/9,947** (2.55 → 3.06%).
  No rounding the frame gate and no permission to ship.

### 4.116 Cold check of the private short-graph candidate

12-20 12:19–12:36. `BENCH_ROUTER=local-private python3 bench.py run
2026-12-20-local`, `lab/results/bench/`. §4.115's build, 65,536,
one worker, fixed active 8 ms. AC, both Tern pages open, Reduce Motion
on. Three cold requests per model and desktop block, one warm-up per
model apart. Medians of rates and Chrome late fraction reading; lowest
eligible five-second FPS per phase. Shares of the same block in
§4.101, **not** a simultaneous control.

| Model, block | Prompt / generation t/s | Of §4.101 | Worst FPS read / generation | Chrome late | Other cores | Least available GiB |
|---|---:|---:|---:|---:|---:|---:|
| Gemma clean | 312.1 / 20.0 | 98.6 / 101.5% | 115.73 / 119.90 | – | 0.47–0.55 | 46.68 |
| Gemma scroll | 321.0 / 19.8 | 109.8 / 108.1% | 117.81 / 119.98 | 2.8% | 0.66–0.79 | 46.11 |
| Inkling clean | 107.4 / 7.0 | 100.8 / 99.7% | 112.22 / 116.60 | – | 0.68–0.74 | 21.91 |
| Inkling scroll | 106.2 / 6.6 | 105.4 / 99.7% | 117.11 / 116.10 | 1.3% | 0.88–0.96 | 21.22 |
| Qwen4 clean | 202.6 / 15.2 | 100.6 / 95.6% | 110.03 / 114.82 | – | 0.70–0.78 | 16.57 |
| Qwen4 scroll | 201.7 / 15.2 | 106.0 / 98.1% | 109.51 / 118.53 | 6.8% | 0.89–1.03 | 16.09 |

**18/18** at the original lengths (6,792 + 512, 3,393 + 192,
3,046 + 192), no cached prompt tokens. Both lab flags only in
Qwen4's worker. Its four-token tails had one CPU split, not the
3,042-position batch. Do not attribute differences on Gemma or
Inkling to the new decision. No GPU halt, fault, timeout, OOM or
suspend. **All three miss desktop.** No requests through the
installed workers: the private regression deliberately omits the
installed block. The full §12.5 release gate is unverified; the known
failure already holds the speed work back.

### 4.117 Private Qwen4 return and handback

12-20 12:37–12:39. One functional check of the actual `a3i-preview
--continuity --remember` launcher on AC, both dashboards shown,
normal idle detection (16 ms after 10 s), temporary `XDG_CACHE_HOME`,
8 GiB private cache. No timed A/B or frame claim. `continuity-eject/`
in `lab/results/b7/`. The enclosing counter read 3.18 cores; it
includes the still-running launcher's children, **not** an estimate
of background work alone.

1. On an empty private router, stream §4.109's opening request.
   `missing`, `cold`, 2,076 evaluated, correct `inspect(/lab)`.
   Eject with `POST /models/unload` through the private governor.
   Save 2,100 positions, 318,507,152 bytes, 174 ms.
2. Submit the inventory result with **no explicit load**. Automatic
   load 14,465 ms, disk restore 635 ms, worker queue 0.031 ms,
   2,100 matched and reused from disk, 335 evaluated, zero reread.
   Same observed session. Governor first tool output 25,219 ms,
   client complete arguments at 26,225 ms, correct `inspect(/lab/cache)`
   through stream end at 26,342 ms. In this request the load cost
   more than the 9,756 ms read, despite a successful restore.
3. Interrupt the launcher. Exit 0, one new private 460,060,648-byte
   file, mode 0600, no partial. Remove the disposable trial home.
   `local-agreement/dense.log`: 598,284 original dense outputs also
   matched bitwise against the final lab CPU with the routed flag on.

**Machine account.** `lab/results/b7/dec20-session/{clock.json,live.log,
drain.log}` and each command's log there. Continuous clock, EST, AC.
11:15:12.728 start (monotonic 5,560.571); 12:45:12.728 deadline
(10,960.571). The installed worker was idle with a previous task,
**no slot directory or saved files** and persistence already set to
32 GiB. 13.96 GiB available, not enough for another 36 GB model.
Recreated the missing private path, asked the installed governor to
save the resident state once and checked a new file was present before
releasing the worker. No benchmark requests through the installation.
No existing file replaced, read for testing or deleted. No conversation
used as a fixture. The checkpoint is not recovery of the earlier purge.

| Elapsed, approximate | Use |
|---|---|
| 0–22 min | Preserve the idle model, control, product comparison, placements, two orders, third rounds, Chrome and frame-cycle join |
| 22–23 min | Disposable cache failure and recovery checks |
| 23–64 min | Isolated builds, selector and CPU alternatives, agreement, complete tasks, analysis and troubleshooting |
| 64–82 min | Three-model private cold regression |
| 82–84 min | Qwen4 return, compatibility, shutdown and reloading the idle model |

At 12:39:14 Qwen4 loaded again, no active requests. Same service PIDs,
same installed completion cursor, 32 GiB limit and one 3,270,081,260-byte
checkpoint. No owner prompt sent to force restoration. Available
17.24 GiB, swap used 31.0 → 141.4 MiB. Zero GPU halt, fault or timeout
lines, zero OOM kills or suspends throughout. Private listeners drained,
console and temporary screen inhibitor stopped; installed governor and
dashboard still up. Including cleanup, **5,057.54 s (84 min 18 s)**,
342.46 s to spare. **Authorization spent.** No deployment, tag or push.

### 4.118 Wingsuit: one public image, no desktop input

12-20, M1 Max 64 GB on AC (battery not charging), normal desktop in use,
Reduce Motion on, both dashboards open in Tern. Private `a3i-preview
--continuity`, ordinary pacing, disk cache off, installed workers unloaded.
The text shards plus the pinned F16 projector loaded as `Qwen4-Wingsuit`.
The load acknowledgement preceded readiness; the first admission check
refused while loading and sent no completion. Once loaded, one request
asking “Where is Dashboard?” on `plasmoid/screenshots/popup-dark.png`
pointed to the second header icon. Server total 17.75 s excluding load,
not voice-to-point latency. No new GPU halt, fault or OOM in the kernel
log. No frame gate, speed comparison, live capture or input. Evidence:
`lab/results/wingsuit/vision-20261220.log`.

### 4.119 Desktop accessibility: a crashed bus, a stale socket and a property nothing sets

12-20. Wingsuit's “Hold to act” reported desktop accessibility off.
Two causes, both in the user session; no a3i code was at fault.

1. `at-spi-bus-launcher` dumped core at 15:29:55 (pid 173895,
   at-spi2-core-2.62.2-1.fc45.aarch64; drkonqi had no kcrash metadata
   for it). The a11y bus socket `/run/user/1000/at-spi/bus_0` was left
   stale: on-disk inode 14184 against the live listener's inode 32057
   (dbus-broker). Every client since — Firefox from 19:10, probe
   scripts — got ECONNREFUSED, and no app could register with AT-SPI.
   `journalctl --user -b` shows the core dump and the refusals.
2. The replacement stack brought up `org.a11y.Status.IsEnabled` as
   `false`, and nothing on this machine sets it: the
   `org.gnome.desktop.interface toolkit-accessibility` gsetting is not
   read into the property in this build (verified — toggling the
   gsetting changed nothing, and a unit restart with the gsetting true
   still came up false), no writer exists under `/usr`, and orca is not
   running. The earlier `true` was set by hand and died with the crash.
   Wingsuit's gate reads exactly this property, so it would have
   reported off again on every restart even with a healthy bus.

The fix, all user-session, no repo change: killed the four stale
processes, removed the orphaned socket, and let `org.a11y.Bus` D-Bus
activation bring up a fresh launcher, broker and registry. Set
`IsEnabled` true through `org.freedesktop.DBus.Properties.Set` (the
property is readwrite) and made it persistent with
`~/.config/systemd/user/at-spi-dbus-bus.service.d/10-a3i-isenabled.conf`,
an `ExecStartPost` that re-enables the property on every bus start
(`-` prefixed, so a failure cannot mark the unit failed). Verified:
`IsEnabled` true after a full unit restart; the a11y bus connects;
`Atspi.get_desktop(0)` enumerates registered apps. Apps started during
the outage (15:30–19:59) do not appear until restarted. No live
Wingsuit acceptance was run; that remains supervised per
`wingsuit/README.md`.

Recorded by **Qwen4-a3i**, a local model running on a3i itself: the
diagnosis, the bus restart and the drop-in were done over D-Bus and
shell on the machine whose desktop they repaired. A future agent
meeting “Desktop accessibility is off” should check, in order: the
socket inode against the live listener, then `IsEnabled`, then whether
the drop-in survived.

### 4.120 The GPU firmware's statistics under an a3i prompt

12-20 22:01, M1 Max 64 GB, kernel 7.3.4-dpalt6 booted with
`asahi.debug_flags=281474976972800`: bit 48 (compute preemption, §4.9)
and bit 18, with which the `asahi` driver prints every message of the
firmware's statistics channel to the kernel log. The driver decodes
them already and otherwise throws them away. On battery, 102 s after
boot, desktop as used. One request by the owner through the installed
units: Qwen4-35B-A3B (hybrid, §4.16), 525 tokens read cold in 3.72 s
(141.3 t/s), 128 written in 7.39 s (17.2 t/s). One request, no
repeat; no frame count was taken beside it.

`a3i-llama` started under that argument (`systemd/a3i-preempt`, the
unit's `ExecCondition` since this day; until then the unit matched the
argument's text and would not have).

| Span | Messages/s | Top clock (state 6, 1,296 MHz) | Controller's target state | Powered on | Filtered power mean / max | Hottest die sensor |
|---|---|---|---|---|---|---|
| Desktop before, 25 s | 934 | 1% | 1.9 | 19% | 1.0 / 3.8 W | 63.5 °C |
| Model load, 15.4 s | 464 | 0% | 1.6 | 9% | 0.2 / 0.4 W | 60.5 °C |
| Prompt read on the GPU, 3.72 s | 1,872 | 75% | 5.5 | 96% | 19.3 / 26.7 W | 74.9 °C |
| Answer on the CPU, 7.39 s | 250 | 0% | 2.0 | 5% | 3.2 / 22.0 W | 69.6 °C |
| Desktop after, 15 s | 800 | 1% | 2.9 | 20% | 1.6 / 2.8 W | 67.7 °C |

- **The clock is readable under Asahi.** §4.20 and §4.24 inferred it
  from the machine's draw. `PowerState.pstate` is the state (0 off, 1–6
  = 389, 486, 648, 778, 972, 1,296 MHz by the devicetree), `unk2` the
  controller's target × 100, `PState` the two states it alternates
  between. The prompt held the top state for three quarters of its
  samples, as §4.24 concluded from power.
- **The answer leaves the GPU off**: 5% powered on, as the hybrid
  setup intends. Its 22.0 W maximum is the filter still falling from
  the prompt.
- **Temperature**: `TempSensor`, eight sensors (ids 4, 7, 12, 15, 20,
  23, 28, 31), °C = `raw_value / scale / 64`. The hottest read 74.9 °C
  in the prompt against 60.5 °C at most in the load before it, 3.7 s
  earlier. The SMC has seven `Tg*` keys too (`Tg05`, `Tg0D`, `Tg0L`,
  `Tg0T`, `Tg04`, `Tg0C`, `Tg0K`), in `macsmc_hwmon` once the
  devicetree names them; `run.Power` takes them by label with no
  change, about once a second.
- **`Utilization` is of the powered-on time**, not of the wall clock:
  52% on a desktop whose GPU was on 19% of the time. A load figure is
  utilisation × on time (`PowerOn.off_time`, `PowerOff.on_time`, 24 MHz
  ticks).
- **Not decoded**: `Power` (295 million at the middle of the prompt
  against 19 W filtered; unit not worked out).
- **Cost**: the log itself. 110,000 lines in two minutes, 1,872 a
  second during a prompt; `rsyslogd` began dropping kernel messages 30 s
  into the boot. This is an instrument for one boot, not a setting: a
  dashboard or a bench row needs the driver to publish the numbers
  (sysfs or fdinfo) instead of printing them. Whether printing at that
  rate costs prompt speed or frames was not measured.

Raw: `lab/results/fwstats/qwen4-prompt-12-20.log.gz` (seconds since
boot, then the message), `qwen4-prompt-12-20.request.json` (the
governor's record of the request). The flag is set and cleared by
`~/asahi-max-kbuild/gpu-telemetry/probe.sh stats-on|stats-off`, one
boot entry, a reboot each.

### 4.121 The statistics without the log: `gpu_stats`

12-20 22:22, kernel 7.3.4-dpalt7 (`~/asahi-max-kbuild`, series 0009),
booted with the plain `asahi.debug_flags=281474976710656`. The `asahi`
driver keeps the last value of each statistics message and running
totals, and publishes them as one world-readable file of `key value`
lines, `/sys/class/drm/card*/device/gpu_stats`. No debug bit, nothing
in the kernel log. On battery, a minute after boot, desktop as used;
no model was loaded for this.

| Check | Read |
|---|---|
| Two reads 5.000 s apart: powered on + powered off | 1.182 + 3.826 = 5.008 s |
| The same: time in states 0–6, summed | 5.000 s (state 0: 3.802 s) |
| Messages taken in | 991 a second |
| Age of the last message at a read | 9 ms |
| Die sensors (eight) against the SMC's `Tg*` (seven) | 52.3–57.0 °C against 52.3–62.9 °C; not the same sensors |

- **Keys**: `powered`, `active`, `fw_busy`, `pstate`,
  `pstate_target_centi`, `pstate_min`, `pstate_max`, `power_mw`,
  `utilization_pct` (of the powered-on time, §4.120), `temp_mc`,
  `temp_sensor_<id>_mc`; totals `power_ons`, `on_ns`, `off_ns`,
  `time_in_state_<n>_ns`, `messages`; `updated_ns` (CLOCK_MONOTONIC).
- **Totals are for differences.** The first `off_ns` holds the time
  before the driver started (64 s off at 55 s of uptime). The firmware
  says nothing while the GPU is off and reports the power-off when it
  next wakes, so a last value can be stale by one off period;
  `updated_ns` says by how much.
- **In the lab**: `run.GpuStats`, read by `run.Power` beside the SMC
  every 250 ms. A row's `power` gets `"gpu"` in `metal.py`'s shape
  (`off`, `mhz_share`, `mean_mhz_on`, `gpu_w`, `die_c`), with the
  devicetree's clocks (388.8–1,296 MHz), and the console's GPU card gets
  its `gpu` event a second. 4 s of desktop read 84% off, 615 MHz mean
  while on, 1.1 W. The filtered power counts as 0 for a 250 ms step
  without a message.
- **In calibration** (§14.4): the C3 power sampler reads it the same way;
  each governor cell carries `gpu` (`off`, `mean_mhz_on`, `gpu_w`,
  `die_c`) and each pair a `gpu_w` ratio, through export and replay.
  Reported beside the cells, never a bar or a selection input. A 1.6 s
  idle check on `dpalt8` read 39% off, 543 MHz while on, 2.7 W.
- **In the governor**: `GET /a3i/gpu` gives the same summary over the
  span between its last two readings, taken only when asked and at
  most twice a second; the dashboard's GPU card and the panel widget's
  GPU line read it (`governor/README.md`). A completion's record in
  `/a3i/requests` carries the summary for its prompt and for its
  answer, from readings the governor takes every 250 ms while one is
  in flight. Checked against a stand-in server answering after 3.5 s
  with `prompt_ms` 1,500 and `predicted_ms` 2,000: spans of 1.50 s and
  2.00 s by the firmware's clock.
- **A prompt read with it** (22:34, the owner's, on battery, through
  the installed units; one request, no frame count beside it):
  Qwen4-35B-A3B, 525 tokens read in 3.59 s (146.3 t/s), 128 written in
  7.41 s (17.1 t/s), as its record in `/a3i/requests` has it.

  | Span | Powered on | At 1,296 MHz | Mean clock while on | Filtered power | Hottest die sensor at its end |
  |---|---|---|---|---|---|
  | Prompt, 3.52 s | 98.1% | 96.8% | 1,289.8 MHz | 20.2 W | 60.3 °C |
  | Answer, 7.31 s | 6.8% | 0.03% | 475.5 MHz | 3.2 W | 61.7 °C |

  §4.120's log gave 96% on and 19.3 W for a prompt of the same 525
  tokens, and 5% on for its answer. Its 75% at the top clock was a share of
  the messages; by time it is 97%. The answer's 3.2 W is mostly the
  filter falling from the prompt (§4.120).
### 4.122 A private witness, including failures

12-19 23:07–23:22 local. `lab/results/work/asahi-1220/`. The installed
governor and router stayed up with no worker. Both Tern dashboards
open, Reduce Motion on. `stop-proof` paused the next admission and
cancelled a bounded wait in an empty box via the page. The CLI resumed
admission. Stale IDs were rejected. `pinned-inputs` checked both Qwen4
shards and the optional Flint file by size and SHA-256. AC, preemption,
Fedora Mesa 26.3.2. Zero GPU halts, driver timeout/fault lines or OOM
kills at entry. Three earlier suspends.

- `qwen-proof`: the worker loaded, the namespace probe passed, but
  Pi 1.10.0's list command did not refresh an empty catalog. No
  inference. Don't copy a personal catalog to fix discovery. The box
  now obtains the single loaded ID and template from the private
  filter and checks them against a one-entry lab catalog. Pi lists
  that catalog offline. No provider or launcher change on the host.
- `qwen-wire` and `flint-wire`: `cat nonce.txt` executed once each.
  Correct unseen word and sum both times. Live tool arguments and
  replay across a refresh, separate tool output and final text. Pi
  actually sent `enable_thinking=false` to Qwen4. Flint rendered the
  same prompt with either boolean and emitted 393 reasoning bytes on
  the answer turn. No claimed reasoning token count. Each second
  request reused the live slot (1,016 / 906 tokens). 111.3 / 112.6
  worst FPS, **not** a desktop pass. No scroll workload here.
- `chrome-proof`: a new offline software Chrome for each of five
  controls. The matched no-input run changed 42.30% of pixels through
  animation alone. Drag changed 23.22% relative to that run, reset
  0%, on both 2D and WebGL. With animation but no camera response,
  drag changed 0%: rejected. Blank canvas rejected. Missing import:
  HTTP 404 at `index.html:4:30`. `feedback-proof` ran the actual
  `scene-check` command inside another namespace, including its two
  negative exits. Adding a newline to the successful control left the
  separate browser check green but invalidated the agent check.

### 4.123 Harbor: restore the service, then explain it

12-19 23:23–23:32. `lab/results/work/asahi-1220/{qwen,flint}-devops/`.
Private b13019 router on 18733, governor 18735, LOW, active 8 ms, hybrid
6/4, 512 offload threshold, 65,536, no draft. Actual CPU `97b883f4c3ac…`,
Vulkan `77f7f56c8330…`, Fedora driver `9db58d81fd7d…`. Temperature
zero, seed 42. Fresh Pi 1.10.0, same read, bash, edit and write tools.
AC, 1.18 / 1.34 other cores. Both dashboards open; installed pane out
of view part of the time. Gears, no synthetic scroll. No new halt,
timeout, fault, suspend or OOM. Each outcome is one case, not a rate
comparison on fixed work.

| Model | Load s | First tool / edit s | Healthy s | Settled / independently verified s | Tools | Read / generated | Reused | Effective tok/s · ms/token | Worst FPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen4 | 14.31 | 10.73 / 107.90 | 134.46 | 219.38 / 219.85 | 17 | 6,771 / 1,761 | 47,488 | 14.30 · 69.91 | 75.16 |
| Flint | 9.80 | 9.72 / 93.86 | 109.06 | 262.51 / 262.97 | 14 | 5,750 / 2,241 | 43,495 | 12.00 · 83.35 | 75.09 |

Both found the reversed station key in the error log and the catalog,
changed only that setting, restarted only status, and confirmed the
health, data and uninterrupted sibling. Both passed the independent
fresh start and second restart. Healthy is the first recorded successful
set of replies, not an inferred time between probes. Qwen4's direct
HTTP checks preceded its structured `inspect` milestone (152.09 s).
Flint used a counted byte replacement. Its nonzero shell exit was
`diff` detecting the intended change. Eight requests replayed earlier
reasoning, all matching. **Flint restored service sooner; Qwen4 finished
the task sooner.** Least available 13.62 / 23.52 GiB. Neither met
the desktop bar. Effective generation divides all delivered tokens by
the sum of generation intervals; the widget's server rate excludes
the first sample from prefill.

### 4.124 Relay: a working change is not a finished agent

12-19 23:33 to 12-20 00:16. `lab/results/work/asahi-1220/{flint,qwen}-coding/`.
Same setup as §4.123, reversed order. AC, 1.33 other cores with Flint
and 1.10 with Qwen4. Installed dashboard open, pane behind another for
part of the time. No synthetic Chrome. No new halt, fault, timeout in
the driver, OOM or suspend. One 1,200 s assignment per model. Both
timed out. The independent boxes used the captured reader unchanged.

| Model | Load s | First tool / failure s | First green suite s | Requests timed / tools | Generated / reused | Effective tok/s · ms/token | Peak RSS / least available GiB | Worst FPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Flint | 8.53 | 9.55 / 265.54 | 753.13 | 7 / 10 | 11,158 / 35,859 | 9.90 · 100.96 | 2.79 / 24.30 | 77.0 |
| Qwen4 | 13.31 | 12.10 / 41.11 | 101.20 | 127 / 129 | 9,251 / 1,808,099 | 14.84 · 67.39 | 14.55 / 13.66 | 85.4 |

- **Both changes work.** Each reproduced the loss, changed only
  `reader.py`, and ran the passing original suite on the final bytes.
  Four original and five held-out tests passed on each: split UTF-8,
  many records, last record without LF, corrupt input and delivery
  before consuming the next chunk. Both kept bytes until a complete
  record. Qwen4 used a bytearray; Flint separated record parsing but
  re-copies an open record on every continuation. Neither delivered
  the requested final explanation in time. `submission.diff` is the
  agent's change. `receipts.json` ties tools to revisions.
- **Flint** piped the initial suite through `tail`. The shell exited
  0 but unittest printed `FAILED`. It built its own probe and two
  more verification scripts, including Unicode separators and
  incremental consumption. 34,419 reasoning bytes including the
  interrupted turn. Its deadline closed the stream before the runner
  saw the same clock: `result.json` preserves that original EOF and
  `blocked` status. `receipts.json` records the cutoff at 1,200.076 s
  and subsequent independent grading. No retry or repair. The runner
  now checks the deadline immediately after waking on the pipe.
- **Qwen4** traced the two discarded fragments, wrote one repair and
  tested streaming, recovery and buffer bounds. Three of its additional
  probes failed, including wrong assumptions about the suspended
  generator. It corrected the probes. From turn 15 through 127 it
  executed **the same passing shell command 113 times**. Fresh tool
  IDs and successful returned results, not a replayed dashboard row
  or engine retry. Just 5.76 s in the union of all observed tools.
  Avoiding the cycle matters more than a faster cycle. The frozen
  comparison did not steer the agent or suppress calls.
- Rates include completed requests only. No timing invented for the
  interrupted final stream. Qwen4 requests wholly within 8,196–16,252
  and 16,490–23,688 occupied positions delivered 14.52 and 14.43 t/s;
  mostly short, repeated calls, **not** sustained creative performance.
  Flint's two completed replies at 10,608–13,653 delivered 6.74 t/s.
  The memory figures include shared buffers in system headroom, not in
  worker RSS. Neither met the frame requirement.

### 4.125 One Qwen4 token on six ARM workers

12-20 00:16–00:22, AC, `lab/results/work/asahi-1220/`. Same private
hybrid, files, 65,536 capacity and dashboard conditions as §4.123.
No new halt, driver fault/timeout, OOM kill or suspend. **Primary for
the change:** median generation ms per delivered token on three completed
replies of at least 512 tokens to the fixed original-code task per arm.
Require at least 5% less time at equal correctness. No speed from a
trace, a cache hit or an unfinished reply. Retain the §11.4 desktop
bar, including missing coverage.

- `qwen-reference` is **one reference**, not one of the three matched
  comparisons. Private governor, Chrome scrolling and gears; 1.12
  other cores, 66.19 W mean over work and ≥15.20 GiB available.
  `runBenchmark()` reproduction, 525 uncached in and 128 out:
  **16.60 t/s** as the widget displays it, 59.78 ms per delivered
  token. No widget state read or written. Then 245 uncached in and
  3,324 tokens of original Python, greedy through stop: **15.79 t/s,
  63.35 ms/token** over 210.56 s generating, 7.00 s reading. 23/23
  tests written by the model and 137/137 independent scheduling cases
  passed on unedited source in separate offline boxes. Worst eligible
  99.74 FPS overall, 116.59 / 103.32 generating; neither read had an
  eligible window. 0.8 / 6.5% late reading. The program request had
  **zero** paced submits. Need 23.35 / 30.01 ms saved to reach 25 / 30.
- `trace-cpu`, `qwen-greedy`, `qwen-decode`: the installed CPU objects
  relink to the shipped module's SHA-256. Recompile only `ggml-cpu.c`
  with the clock overlay. 182,751 bitwise matches against the shipped
  ARM library before use. 222 uncached tokens in, 65 greedy ids out,
  **65/65 identical**, no paced submits. No Chrome, 0.67 / 0.66 other
  cores. Shipped 3.711 s generating, instrumented 3.892 s. The first
  sample is from the read. 64 complete six-worker graphs in the
  measured generation interval. No whole eligible generation window.

Per graph, in the trace. For each of 3,047 executed nodes take the
first worker entry through the last worker finish. Count the gap until
the next first entry separately. Work is mean worker time inside the
node less internal barriers. Slack includes late starts, imbalance
and descheduling. **These are partitions, not six additive timelines.**
Bytes are occupied rows including the selected experts only, not
traffic counters. GB/s is logical weight payload / node span.

| Operation | Nodes | MB | Span ms | Work ms | Payload GB/s |
|---|---:|---:|---:|---:|---:|
| Dense Q8_0 | 412 | 1,860.85 | 24.79 | 23.13 | 75.1 |
| Dense BF16 | 22 | 68.16 | 5.70 | 5.46 | 12.0 |
| Q6_K output | 1 | 417.18 | 5.26 | 5.25 | 79.4 |
| Routed Q5_K | 48 | 276.82 | 4.74 | 4.20 | 58.4 |
| Routed Q4_K | 48 | 226.49 | 3.81 | 3.25 | 59.5 |
| Routed Q6_K | 24 | 165.15 | 3.04 | 2.87 | 54.3 |
| Gated delta state | 30 | – | 2.43 | 2.12 | – |
| Flash attention | 10 | – | 0.80 | 0.54 | – |

- 50.81 ms work + 1.25 ms internal barriers + 5.47 ms slack =
  57.53 ms node spans. 1.82 ms inter-node gaps; 59.36 ms in the
  graph, 1.44 ms outside including trace writes and sampling. 5.91
  cores over the graphs. 383 of 384 worker starts on performance
  cores. Not evidence for changing affinity or blaming four-column
  panel selection. One 2,048 × 12,288 Q8_0 shape takes 9.35 ms over
  30 occurrences. BF16 multiplies in single precision but its eight
  consecutive double adds feed **one** accumulator. `[INFERENCE]` At
  100 GB/s Q8_0 would save 6.18 ms, BF16 at 40 GB/s another 4.00.
  Try independent output rows in parallel, sharing the activation
  and keeping the reduction order. Even these gains leave a gap.
- Adjacent real routes share 19.04% / 29.11% / 35.78% of selected
  expert bytes at widths 2 / 3 / 4 relative to separate reads. A
  three-token pass still touches 2.13× one token's expert payload.
  This is **not** draft acceptance. §4.31 measured 154 ms target time
  and 2.51 delivered per pass before including draft cost, not the
  100 ms total needed. No blanket MTP. The GPU's isolated output
  projection took 2.90 ms (`lab/results/perop/asahi-qwen4.log`):
  only 2.36 ms below this CPU head before crossings, less than 5%
  of a token. Not a case for moving generation wholesale (§4.25).
- §4.69's client join beside the trace: 1,400 updates sent, 1,390
  presented, seven discarded, three pending. 8/759 late intervals
  reading, 8/456 generating, longest 25.09 ms generating. All eight
  late generation updates had left the client at the predicted refresh.
  No compositor deadline timestamp. No assertion of where the
  compositor stalled and no pacer change.

### 4.126 Parallel rows, active experts and the cost of changing streams

12-20 00:53, `lab/results/work/asahi-1220/{neon,direct}-cpu/`.
AC, Tern dashboards open. CPU only, no loaded model, no frame test.
`workops.py --stream`: release ARM module vs one private replacement,
three rounds (AB, BA, AB), one column on six threads. Change the weight
region or selected experts between calls. Read is a contiguous XOR
reduction over 256 MiB, not a DRAM counter or hard bandwidth ceiling.
The machine was not reserved. The early `other_cpu_cores` field includes
the checker itself (5.89 / 5.88 cores over the run); do not report it as
competing work. No new GPU halt, fault, suspend or OOM.

**196,151 floats matched bitwise on each** before timing. Includes
odd block counts, row tails, noncontiguous input, expert ids repeated
or skipped, scaling and wider fallback. The shipped objects relinked
unchanged first. Only the ARM library differs. `neon` (`e69858ea…`)
runs the single-column BF16 matrix eight rows at once, interleaving
pairs of float products before widening each to double and adding in
original order. It also shares Q8_0 activation loads across four rows
at a time. `direct` (`9c277fe5…`) adds Q4_K scale reduction in vectors
and one queue for the selected expert rows rather than 256 counters.
It splits all the active input blocks among threads instead of each
two-block input column separately.

| Graph, k × rows | First release / neon µs | Second release / direct µs |
|---|---:|---:|
| Q8_0 2,048 × 12,288 | 311.38 / 366.17 | 310.31 / 360.90 |
| Q8_0 4,096 × 2,048 | 109.04 / 139.86 | 109.25 / 135.93 |
| BF16 2,048 × 8,192 | 2,730.67 / 713.36 | 2,733.36 / 737.94 |
| BF16 2,048 × 512 | 177.77 / 60.73 | 175.78 / 71.70 |
| Q4_K 2,048 × 512, eight experts | 85.48 / 71.80 | 72.04 / 70.82 |
| Q5_K 512 × 2,048, eight experts | 113.32 / 105.40 | 107.96 / 102.82 |
| Q6_K 512 × 2,048, eight experts | 127.78 / 118.94 | 120.83 / 118.84 |

**Keep the ordered BF16 reduction; reject both combined builds.**
60–74% less time on the two largest BF16 shapes, but *more* on Q8_0
despite loading and converting the activation once for four outputs.
The second comparison saved only 1.7–4.8% on the routed cases. In
the first, those cases differed more than that without changing
their implementation. The independent read varied from 72 to 94 GB/s;
the original 2,048 × 12,288 already reached 86 GB/s in the token
trace. Test one sequential weight stream per worker, including the
actual 4+2 split across performance-core clusters from §4.125. No
inference speed claim from these graph measurements.

### 4.127 Two creative timeouts, different failures

12-20 00:23–01:24. `lab/results/work/asahi-1220/{qwen,flint}-creative/`.
Shipped hybrid, private governor, Tern and gears as §4.123. AC,
1.07 / 1.18 other cores, 60.19 / 60.41 W system mean over work,
≤84.1 MiB swap used. No new GPU halt, fault, timeout in the driver,
OOM or suspend. No synthetic scroll. Same empty workspace, brief,
browser command, limits and four Pi tools. Each had 1,800 s awake;
no steering. Rates cover completed private requests, not an estimate
for the last interrupted turn. Tool counts are execution starts.

| Model | Load s | First tool / file / nonblank s | Timed requests / tools | Generated / reused | Effective tok/s · ms/token | Peak RSS / least available GiB | Worst FPS |
|---|---:|---|---:|---:|---:|---:|---:|
| Qwen4 | 12.30 | 21.84 / – / – | 72 / 72 | 20,814 / 1,363,776 | 13.91 · 71.86 | 14.54 / 13.01 | 86.83 |
| Flint | 9.54 | 14.64 / 241.37 / 364.81 | 11 / 18 | 10,943 / 75,406 | 7.05 · 141.76 | 3.07 / 23.89 | 77.06 |

- **Qwen4** found `scene-check` on its first command and read the
  client on the next one. It went looking for the browser itself
  inside the wrong box. Eventually 29 identical command starts in
  succession, no write, no launch. The independent browser on the
  frozen directory recorded 404 for `index.html`. Nothing to preview.
  Seven replies wholly at 33,096–35,999 occupied positions delivered
  13.92 t/s, not a scene. No sample at 60K.
- **Flint** used the actual isolated browser six times, at 243, 325,
  365, 1,309, 1,486 and 1,644 s. The first two and fourth and fifth
  were blank or uniform. The others were a gradient, two squares
  and a disk: nonblank pixels but **0%** change after dragging.
  It wrote its own `probe.py` to feed revisions to the checker. Never
  built the subject or added controls. Its last check and the clean
  browser agree on `864a93e66c02…`, preserved in `scene.tar.gz`.
  No passing render. 41,722 bytes of reasoning on completed messages,
  44,298 including the last unfinished stream. 12.76 t/s across
  five completed replies entirely below 8K, 6.46 over three within
  8,297–16,225 and 4.21 over one at 17,180–17,817. Not a controlled
  context-length sweep.
- No creative winner, no subjective verdict inferred. A working
  command does not mean a model knows when to use it. The separate
  candidate comparison will expose the **same** command as a direct
  Pi tool with file tools, no shell or unrelated installed GUI
  software. Fresh proofs and workspaces, same briefs and limits on
  both sides. Not another attempt on either original submission, not
  an attribution of better task performance to a CPU change.

### 4.128 Six Firestorms on two clusters

12-20 01:24–01:27, `lab/results/work/asahi-1220/`. AC, both
dashboards open. `stream-cpu` and `balanced-cpu`: §4.126's micrographs,
each candidate exact on all 196,151 outputs. 0.60 / 0.51 other cores
over the runs, including setup but subtracting the checker. No new
halt, fault, timeout, suspend or OOM. No frame verdict on these graphs.

- `stream` (`1e592b81…`): retain the ordered BF16 reduction, read
  Q8_0 one row at a time with explicit prefetch. The two dominant
  Q8_0 shapes saved **0.8% / 1.8%**, 312.18 → 309.66 and 108.26 →
  106.32 µs. Smaller ones saved 5–6% but unchanged expert shapes
  changed by up to 19%. Reject this addition. BF16 2,048 × 8,192
  took 680 versus 2,732 µs.
- `ordered` (`b9a1c09c…`): only the BF16 change. The earlier trace
  put **four** performance cores on one shared L2 and **two** on
  the other. Check whether the distribution matters, not just core
  type. Same library, same data, six workers, pin one thread per
  CPU in both arms. Replace CPU 5 by 6, verify `sched_getcpu()`
  in each thread. Medians, AB / BA / AB. Retain the 13 GB/s first
  Q8_0 sample on 4+2. Not a DRAM counter.

| µs per graph | 2,3,4,5,8,9 | 2,3,4,6,8,9 |
|---|---:|---:|
| 256 MiB read | 3,706.79 | 2,858.24 |
| Q8_0 2,048 × 12,288 | 338.82 | 309.45 |
| Q8_0 4,096 × 2,048 | 104.43 | 106.06 |
| Q6_K output | 5,125.55 | 4,943.97 |
| Q4_K routed up | 76.21 | 67.51 |
| Q5_K routed up | 91.94 | 79.21 |
| Q5_K routed down | 111.39 | 104.20 |
| Q6_K routed down | 125.52 | 115.56 |

The read went from 72.4 to 93.9 GB/s, selected expert graphs took
6–14% less time. Test `ordered-3x3`: ordered BF16 and 3+3 decode
placement **together** against the unmodified control, not a claim
that each makes an application faster. `balanced-greedy` uses only a
private temporary preset; six distinct one-CPU masks observed on the
actual worker. **65/65** ids identical to `qwen-greedy`, 222 uncached
tokens in, 0.65 other cores. No eligible generation window. No change
to the installed presets or desktop processes.

### 4.129 A fast scan did not buy a faster answer

12-20 01:27–01:53, AC. `lab/results/work/asahi-1220/qwen-balance-{A,B}{1,2,3}/`.
A is the unmodified release, B is `ordered-3x3` (§4.128). AB / BA / AB.
Private router and governor, Tern dashboards, Chrome scrolling and
gears. 1.06–1.17 other cores, 60.57–62.07 W system mean by arm,
≥14.63 GiB available, ≤84.0 MiB swap used. No new halt, fault,
driver timeout, OOM or suspend. No instrumentation in the kernels.

The private speedometer sent the widget request unchanged, same
timestamp in a pair, 525 uncached tokens in and 128 out. Use the
server's `predicted_per_second` for that column. Original program:
245 uncached tokens in and **3,324 out** through stop, same answer
bytes `739c4064eb57…` six times. In six fresh pairs of offline boxes
all 23 own and 137 independent cases passed. That column divides the
generation interval by *all* delivered tokens. No proposal or cache hit.

| Pair | Widget A / B tok/s | Code A / B ms/token | Worst A / B FPS | Chrome late reading code A / B | Late generating code A / B |
|---|---:|---:|---:|---:|---:|
| 1 | 16.86 / 16.94 | 62.42 / 63.63 | 95.7 / 103.4 | 7.2 / 5.2% | 3.8 / 1.8% |
| 2 | 17.19 / 17.13 | 62.53 / 62.91 | 98.5 / 103.2 | 3.6 / 4.1% | 4.0 / 1.7% |
| 3 | 17.08 / 17.32 | 62.48 / 62.54 | 95.0 / 103.2 | 8.9 / 7.3% | 3.2 / 1.8% |

**Reject for speed.** Median code 16.00 / 15.90 t/s, 62.48 / 62.91
ms/token, 207.70 / 209.11 s generating, 7.00 / 6.99 s reading.
0.68% **more** time, below the magnitude needed for an attribution
either way. Median widget 17.08 / 17.13. The worker's thread masks
matched the preset. Neither assignment of cores nor BF16 timing
in isolation predicts the application result. Keep the recovery in
frames on record. Even the better arm missed 118 FPS and ≤1.1% late
reading; no eligible five-second window on the reads. All six code
requests ran with **zero paced submissions**. Do not change the GPU
pacer to treat this loss.

### 4.130 Paying for the team between nodes

12-20 01:53, `lab/results/work/asahi-1220/{team-cpu,team-sync}/`.
AC, 0.50 / 0.52 other cores, both dashboards. No loaded model or
frame test. No halt, fault, timeout in the driver, suspend or OOM.
`team` (`7a6055f5…`): ordered BF16, **no pinning**, six-worker CPU
rendezvous. One cache line with a single writer per thread. Each
publishes the next generation with release and observes each other
thread's progress with acquire. The enclosing OpenMP team resets
all six before work. Other team sizes keep OpenMP's barrier.

214,583 bitwise matches against the release, including 96 dependent
pairs of row normalisation and transpose-copy over 48 × 48 values.
Change the input and reuse the same graph and pool four times on
four threads and again on six. First timing stopped: a literal `\n`
in the checker joined two measurements. Kept `team-cpu`, fixed
the line break and checked again. On six workers, three paired means
of 20 executions each, **446 / 399 / 424 µs** original against
**340 / 330 / 347** on `team`. The median fell 19.7%. Not a per-token
estimate: the chain exercises synchronization but doesn't contain a
single product. The largest Q8_0 product still took 310 µs on both.
On the model, test the combined change against the original again.

### 4.131 One, two or three target positions are not interchangeable

12-20 01:54–01:57, AC, `lab/results/work/asahi-1220/team-{greedy,widths,split}/`.
Same model, hybrid, LOW, 65,536, private control, no draft. Both
dashboards open. No new halt, fault, timeout in the driver, suspend
or OOM. `team-greedy` through the governor, 0.71 other cores, 65/65
ids matching `qwen-greedy`, 3.32 vs 3.71 s generation. **Not** a
sustained answer or eligible generation frame window.

Take the 222 actual prefix ids from the private worker. Feed its first
16 generated ids to the same libraries (§4.77 method), irrespective of
the next winner. `team-widths`, 1.62 other cores over the interrupted
diagnostic, including the child at cutoff: **stopped** before comparing
widths. With a single 222-token read the first winner was right, but
after feeding ids 1 and 8, serial winners were 58387 and 14 instead
of 760 and 2600. The server's checkpoint was at **218**, not 222.

`team-split` reproduces that 218 + 4 split, requesting prompt logits
on the last position only. Serial now matches **all 16** expected next
ids; three identical rounds. Same 71,853,612-byte sequence checkpoint
restored before each group. One process for placement: 516 dense
and 120 routed products on CPU for **every width**. Another for timing:
no scheduler debug, synchronise and get every output row, no sampling
or draft. Zero paced submits during verification. 0.70 other cores,
≥15.35 GiB available, worst 117.50 FPS over the timing process including
load, not a phase gate. No scrolling Chrome.

| Positions | Four threads ms/pass | Six threads ms/pass | Winners changed vs serial | Largest absolute logit change |
|---:|---:|---:|---:|---:|
| 1 | – | 49.80 | 0/16 | 0 |
| 2 | 101.77 | 79.06 | 4/16 | 4.817 |
| 3 | 130.25 | 97.87 | 4/15 | 4.817 |
| 4 | 164.17 | 126.07 | 4/16 | 8.692 |
| 8 | 279.25 | – | 4/16 | 8.692 |
| 16 | 561.00 | – | 4/16 | 8.643 |

Median of three round means, reversing the order in the middle. At
three, use five whole passes. Positions **1, 2, 3, 8** changed in
every wider group on both pools. At two, the first changed from
760 to 71093, a 0.624 lead one way, 0.490 the other. Not a near tie
or an error caused by accepting a draft. Do not credit the six-thread
time saving as equivalent work yet.

§4.31's **new code**, not the copied edit: MTP 1 accepted 42/52,
1.792 delivered per cycle with 10.82–11.12 ms beyond the target.
MTP 2 accepted 56/78, 2.436 delivered with 19.64–20.07 ms beyond the
target. `[INFERENCE]` At those rates 25 t/s leaves **60.6–60.9 ms**
for two positions or **77.4–77.8 ms** for three. Neither measured
pass fits, even on six threads. Before trying a head, locate the
arithmetic change and test whether shared weight reads can retain
single-token rounding. Do not widen the four-thread prompt pool.

### 4.132 Faster generation of the same unedited program

12-20 01:57–02:21, `lab/results/work/asahi-1220/qwen-team-{A,B}{1,2,3}/`.
Fresh shipped controls (A) vs the unpinned ordered rows and six-worker
rendezvous (B, §4.130). §4.129 protocol and task, both Tern dashboards,
Chrome scrolling, gears. AC, 1.06–1.16 other cores, 59.88–61.51 W mean
system power over the work by arm, ≥14.49 GiB available, ≤83.8 MiB
swap used. No new halt, fault, driver timeout, OOM or suspend. Only the
ARM backend changed. 65,536 context, 6/4 threads, 512 threshold, no
draft, no prompt reuse. No CPU tracing in the timed arms.

| Pair | Widget A / B tok/s | Code A / B ms/token | Saved | Worst A / B FPS | Chrome late reading code A / B | Late generating code A / B |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 17.08 / 19.06 | 62.80 / 56.97 | 9.3% | 94.0 / 94.6 | 9.1 / 10.3% | 3.9 / 3.4% |
| 2, B first | 16.62 / 18.61 | 62.81 / 54.51 | 13.2% | 92.7 / 93.6 | 3.9 / 0.0% | 3.5 / 2.8% |
| 3 | 16.87 / 18.88 | 60.86 / 57.64 | 5.3% | 94.9 / 92.7 | 8.3 / 6.3% | 3.4 / 3.4% |

**Meets the named speed bar, not the target or the desktop bar.**
Same prompt and answer digests within each pair for original code.
All six generated exactly the same 3,324 tokens through stop as §4.129
and passed 23 own and 137 independent cases each. Median generation
**208.76 → 189.37 s**, or **15.92 → 17.55 t/s**, 62.80 → 56.97 ms per
delivered token. 5.83 ms saved, **9.3% less time**. Reading took 6.99 s
on both at this precision. Occupied positions 245–3,569, not 65,536.
The separate widget reproduction rose from 16.87 to 18.88 t/s (58.81
→ 52.56 ms per delivered token counting its first sample). On the
sustained task 16.97 / 23.64 ms still have to go to reach 25 / 30.

Worst eligible 92.65 / 92.73 FPS; peak late reading 9.1 / 10.3%.
Some reads lacked a whole window. Even the 245-token requests with
**zero** paced submissions missed. No claim of desktop recovery,
no attribution to one component of the paired change, no release.
Check real tool use, cache continuity and the contrasting Flint path.

### 4.133 Equal verification scores instead of four changed winners

12-20 02:22–02:25, AC, Tern dashboards, no synthetic scroll.
`lab/results/work/asahi-1220/{team-locate,columns-*}/`. 0.47–0.74
other cores, ≥15.41 GiB available, ≤83.8 MiB swap used. No new
GPU halt, fault, timeout in the driver, suspend or OOM. Same fixed
position and libraries as §4.131 except for the CPU change below.

- After each restore, compare just the **first** position with serial.
  The observer splits work at tensor boundaries. Require its entire
  first output logit row to be byte-identical to that of the same
  unobserved pass. Change only the later token ids: the first row
  stayed byte-identical. True at two and four positions on both
  builds. Not evidence of seeing the future.
- `team-locate`: both input embeddings and the first normalized
  activation agree. The first different observed node is the first
  Q8_0 product, `blk.0.hc_attn_down_inject`, 8,192 × 260.
  **209/260** values changed, maximum 0.000061. At two the last
  mix of layer zero differs by at most 4.5e-8; after layer three
  0.000609. Do not use the old `node_186` threshold: that PLE
  convolution is [1, tokens, channels] before the permutation, not
  one contiguous row per token. The observer now gathers by channel.
  The 40 differently shaped mask observations are unpaired.
- b13019's ARM `llamafile_sgemm` takes Q8_0 at two columns, F32
  at four. The single-column Q8_0 product keeps separate even and
  odd block accumulators. The wider kernel accumulates in block
  order. `columns` (`658b9bba…`) keeps the two sums for each position
  but loads the weight once for all positions. Keep the ordered
  BF16 kernel and serial rounding for the other dense products.
  Only for 2–4 positions on the **six** workers. No change to the
  four threads processing the prompt and its four-token tail.
- `columns-cpu`: **482,189** exact outputs including a separate
  single-column original graph for each narrow result. `columns-greedy`:
  65/65 matched. `columns-locate`: 1,937/1,937 paired first-position
  tensors exact at each width. `columns-widths`: **zero difference
  in all 248,320 scores at every compared position**, all three rounds
  on six workers. The unchanged four-worker paths still change four
  winners. **No robustness claim at other depths.**

| Positions | Old six-worker ms/pass | New six-worker ms/pass | New four-worker ms/pass | New six-worker positions/call to break even |
|---:|---:|---:|---:|---:|
| 1 | 49.80 | 49.82 | – | 1 |
| 2 | 79.06 | 75.40 | 107.41 | 1.51 |
| 3 | 97.87 | 92.41 | 135.74 | 1.86 |
| 4 | 126.07 | 103.45 | 163.77 | 2.08 |

No draft or sampler in these numbers. Seven frame windows over the
timing process including load, worst 118.0 FPS, not a release gate.
`columns-rollback`: save the 77,136,640-byte state, discard zero,
one or two of three positions and feed a different continuation.
All 248,320 logits exact each time, live vs restored **and** against
serial processing of only the retained positions. Rejected a second
trim, trimming beyond the window and trimming a wide batch.

`[INFERENCE]` At §4.131's old 2.436 tokens and about 20 ms overhead
the 92.41 ms target leaves room for about 21.7 t/s, **not** 25.
Check the embedded head with two proposals and just the target
verification on six threads. Keep the non-speculative result separate.
Reject a different greedy trajectory or unsuccessful task.

### 4.134 Put the browser on the tool list

12-20 02:25–02:28, AC, Tern and gears, no synthetic Chrome.
`lab/results/work/asahi-1220/{qwen-scene-wire,flint-greedy,team-flint-greedy,flint-scene-wire}/`.
0.73–0.91 other cores, ≥15.17 GiB available. No new GPU halt, fault,
driver timeout, OOM or suspend.

- **Flint is not a second BF16 test.** Its file had no BF16 tensor
  in the loader log. 221 tokens in, 65 out. `team` matched **65/65**
  on this contrasting model, generation 2.69 / 2.43 s (release /
  candidate). No full generation frame window. One short correctness
  check, **not** a shared speed claim.
- For the creative revisit use `team` with **no** draft. Same empty
  workspace, creative brief, browser-native APIs, command, independent
  browser and 30-minute limit. Change *how the agent reaches the
  browser* on both sides. Replace the shell tool with `scene-check`
  as an explicit Pi action. Same socket client under it. Only trusted
  system programs and their read-only dependencies for the launcher,
  Pi and client, no desktop packages. The system message explains where
  the browser is and when to invoke it. No example scene or repair.
- Verify before the clock: separate boxes with a broken module named
  at random, no filename in the request. One real browser invocation
  each, both reported that exact missing filename from the failure.
  Qwen4 / Flint: first tool at 7.71 / 12.59 s, settled 15.81 / 20.04 s,
  934 / 967 reused, worst 99.98 / 89.60 FPS. Actual request carried
  read, edit, write, scene-check. Verified in Tern including refreshed
  history. A red browser check in these **witness** rows is required.
  The decision is whether the error reaches the model and it acts on it.

### 4.135 The pagoda that the model tested

12-20 02:28–03:21, `lab/results/work/asahi-1220/`. §4.134 setup,
**not** the §4.127 scores. Both on `team`, no draft. Same brief digest
`6e65ce30c2f0…`, same system instructions, Pi and tools. Flint first.
AC, Tern and gears without synthetic scrolling. No new halt, fault,
driver timeout, OOM or suspend. No model was shown the other's work.
Neither was given a repair or an example. The owner's assessment is
separate, not a technical field.

**Flint**, `flint-studio`. First tool 12.98 s after the brief. Seven
unsuccessful reads, then the fourth request spent the remaining clock
planning. 60,839 bytes of emitted reasoning, last observed context
16,673. Never wrote a file, never invoked the tool on this task.
Fresh browser: 404, no canvas. **Timeout**. Only the first 457 tokens
in three completed requests have full timings (17.90 t/s); do not
use those to describe the half hour. 1.14 other cores, 57.37 W mean,
2.53 GiB peak worker RSS, ≥24.46 GiB available, 77.40 FPS worst.

**Qwen4**, `qwen-studio` and `qwen-studio-tail`: one assignment, one
original 1,800 s deadline, including the interruption below. Times from
the first brief, rounded. The workspace snapshots, Pi events, outgoing
messages, tested digests and independent captures are separate records.

| Elapsed | What actually happened |
|---:|---|
| 1:02 | Pi wrote `index.html`. |
| 11:21 | Wrote `pagoda.js`: 10,096 generated tokens on this turn alone, 16.34 t/s from 2,137 to 12,233 occupied positions. |
| 11:37 | First render: nonblank, but an uncaught `createRadialGradient` error at `pagoda.js:564:20`, no camera motion. Tool returned the error. |
| 12:23 | Model edited the glow calculation. |
| 13:00 | Its second invocation hit the lab browser's 35 s deadline, after a visible frame but before completing the motion test. **Blocked**, not a self-check pass. |
| 17:12 | Same conversation continued after rechecking the browser. The model chose to reduce scene complexity. |
| 20:02 | Camera now moved 36.02%, but R left a 33.81% difference. Rejected. |
| 20:46 | Agent changed reset from interpolation to immediate. **First passing render.** |
| 21:22 | Read back both files and verified that revision again. |
| 21:55 / 22:00 | Agent handed off / independent browser passed. |

The checker had sent Canvas 2D through software GLES. Switch **2D**
to direct software raster, still no GPU, same isolated Chrome and
software WebGL. `raster-proof` then caught stale pixels: **8.17%**
initial variation on the known working animation. No credit. Wait for
a native compositor paint in the isolated world before capturing, without
advancing the submitted animation. `painted-proof`, `painted-feedback`
passed all of §4.122's controls again, including the negative cases.
No change to resolution, input, frame schedule or acceptance thresholds.
These browser-only controls used 2.02–2.62 cores including the browsers.

The interrupted Pi process was gone. Preserve the failed label; restore
only its frozen bytes `aa9c7f175f5e…` and its own Pi messages in a new
box, with the actual interrupted tool report. Check the preceding wire
history and outstanding tool ID before forwarding. No new user turn,
no additional time. The second load (13.33 s), reading 13,218 tokens
again (93.09 s) and all harness downtime counted. Do not credit that
read as a cache hit. First load 15.57 s outside the task clock.

**13,763** delivered tokens in 842.54 s generating, **16.34 t/s,
61.22 ms/token**, 157.05 s reading 16,934, 144,539 reused across the
two segments. Last two replies wholly within 16,886–17,522: 16.01 t/s.
1.57 / 1.07 other cores, 59.25 / 62.02 W, peak RSS 13.66 GiB, ≥12.80
GiB available, 84.22 FPS worst. No desktop pass.

**Technical pass for Qwen4.** Two agent passes and an independent
empty-cache Chrome agree on `850112a15594…`, clean console/resources,
19.20% neighboring contrast, 36.02% drag, 0.00% reset residual against
0.58% idle animation. The isolated pixel viewer also received real
drag and reset input. Inspect the art separately. Use the continuation's
`scene.tar.gz`, not the earlier bundle. Nothing from this trial changes
the six shipped-worker outcomes or measures an engine speedup.

### 4.136 Keep the serial cache split, share its reads

12-20 02:59 and 03:23–03:27. `lab/results/work/asahi-1220/`.
AC, Tern dashboards, no synthetic scroll, 0.38–0.86 other cores.
≥12.95 GiB available during model work, ≤83.8 MiB swap used.
No new halt, fault, driver timeout, suspend or OOM.

**The first 256 positions were not enough.** The cache grows in
multiples of 256; a single query on CPU splits a cache of 512 cells
or more between the workers. Several queries ordinarily reduce one
head at a time without that split. `columns-boundary` advanced **32**
more of the same 65 checked ids, no fabricated filler. Compare all
logits after the same 254-position checkpoint. Widths 2–4 still
agreed at 255 and 256, **all** differed starting at 257. Same winners,
maximum absolute difference 1.618. A winner-only check would miss it.

`serial-attention-cpu`: give each verification position its own
query, mask and output view, keeping its own visible padded extent
and the single-token reduction. No copy of weights or KV. Include
the 256/512 crossing with a later row in the next extent. **834,445**
floats bit-identical to separate reference graphs, including masks,
sinks and non-contiguous views. No change to wide prompts or Vulkan.

**Eight queries need the same keys and values.** On the previous
Flint trace the request at 17,180 occupied positions cost 237.77
ms/token. Its 14 full attention layers and 35 layers with a 513
window have 32 query heads to four KV. Qwen4 has 16 to two and a
sparse mask. Group those eight on the original CPU chunk. In a tile
of 16 unmasked keys, compute the weights in chronological order, then
reuse each widened V across the queries. Keep the same online rescaling
and the original final reduction. `shared-attention-cpu` **failed**
comparison at output index 8,192; never timed. An F16 key does not
imply an F16 query. The release widens the key, uses the original
F32 query and four F32 accumulators per 64 values, and adds their
reductions in double. Keep those precise rounding points.

`mixed-attention-cpu` with that correction (`2117897d…`) passed all
834,445 values. Three rounds of single-position CPU graphs, two orders,
median µs per layer. Synthetic operands, **not** a generated token.
Qwen4 at 3,569 masks alternate groups except for the tail; 4,864 is
Flint's allocated windowed length, only 513 live. Includes the outlier
of 877 µs with grouped queries in the last windowed sample.

| Head width | Positions | Original | Grouped |
|---:|---:|---:|---:|
| 256 | 513 | 201.73 | 63.01 |
| 256 | 3,569 | 530.36 | 125.00 |
| 128 | 4,864 windowed | 504.77 | 230.95 |
| 128 | 8,192 | 2,081.80 | 580.05 |
| 128 | 17,408 | 4,388.72 | 1,174.51 |

`mixed-greedy`, `mixed-boundary`, `mixed-widths`, `mixed-rollback`:
65/65, every logit identical through the first cache growth at widths
2–4, all the §4.133 short comparisons and alternate continuations
exact on six workers. 50.68 / 72.92 / 92.23 / 108.81 ms for 1 / 2 /
3 / 4 positions. The old four-worker paths still diverge. Worst
117.81 FPS including load in the width timing, not a gate.

`mtp2-greedy`: private libllama `c950db29…` selects the six-worker
pool only on the host Qwen4 target with two rollback positions and
all logits requested for up to three tokens. Wide reads and draft
keep their own pools. Native head, **38/51** proposed tokens accepted,
26 calls, 65/65 identical to the shipped no-draft worker. 2,851.49 ms
generating, 43.87 ms per delivered token. 6,617.29 ms reading. The
governor saw 9,470.81 ms wall, 2.02 ms beyond the sum. No eligible
generation window. **Only a qualification.** Require a complete new
program and real tool use before inferring anything about agent work.

### 4.137 Two proposals: 23.52 sustained on the same program

12-20 03:27–03:49. `lab/results/work/asahi-1220/qwen-mtp2-{A,B}{1,2,3}/`.
§4.129 protocol: fresh unmodified servers (A), §4.136 on the same two
Qwen4 shards (B), **not** a different quantization. Private governor,
65,536, Chrome scrolling, gears and Tern. AC, 1.03–1.23 other cores,
60.55–62.58 W system mean over work, ≥14.33 / 11.47 GiB available
A / B, ≤83.8 MiB swap used. Peak worker RSS 12.85 / 13.28 GiB.
No new halt, fault, driver timeout, OOM or suspend.

| Pair | Widget A / B tok/s | Code A / B tok/s | Code A / B ms/token | Accepted / proposed on code | Worst A / B FPS | Chrome late reading code A / B |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 16.91 / 21.82 | 16.01 / 23.52 | 62.45 / 42.51 | 2,112 / 2,422 | 94.9 / 105.5 | 9.0 / 0.7% |
| 2, B first | 16.61 / 26.11 | 15.84 / 23.68 | 63.11 / 42.23 | 2,113 / 2,420 | 94.7 / 103.1 | 9.0 / 6.8% |
| 3 | 17.28 / 15.98 | 16.34 / 23.23 | 61.19 / 43.04 | 2,112 / 2,422 | 93.3 / 102.9 | 6.0 / 9.0% |

- **Generation, not prefill.** Same 3,324 tokens and byte-identical
  program in all six replies; all 23 own and 137 independent checks
  passed each time. No cache hits. Median 207.57 → 141.31 s generating,
  **16.01 → 23.52 t/s** or **62.45 → 42.51 ms/token**. 19.93 ms
  saved, **31.9% less time**. Prompt read **increased** 7.22 → 8.30 s.
  Still need 2.51 / 9.18 ms for 25 / 30. Largest observed code depth
  3,569. Not a claim about every request or about deep agent work.
- `workcycles.py`: subtract the previous native totals, verify both
  counts against each private governor record. All six B requests
  reconcile: first sample + acceptance calls + accepted proposals =
  delivered. No credit for the other **927** proposed code tokens.
  On the median code answer 1,211 cycles, 2.744 delivered per cycle
  after the first sample. **116.69 ms** per cycle, only 109.76 / 91.47
  available for 25 / 30. 13.41 ms inside the proposal call itself.
  Don't subtract that from the quoted cost or mistake the remainder
  for the target alone. Wall beyond read + generation: 7.88–15.60 ms
  **over an entire answer**.
- **Widget** 16.91 → 21.82 t/s median, 58.66 → 45.46 ms per delivered
  token counting the first. Real default sampler, not greedy like the
  program. B accepted 76/101, 84/86 and 57/139. Its last run **lost**.
- **Desktop still fails.** 93.34 / 102.91 worst FPS, 9% peak late
  reading both. Missing read windows. 3.0–4.2 / 2.3–2.9% late
  generating code. The codes saw zero / four paced submissions over
  the **whole** request, not a GPU dispatch count per generated token.
  No release. Test actual tool use before recommending even a lab arm.

### 4.138 Harbor with the two-proposal worker

12-20 03:50–03:53. `lab/results/work/asahi-1220/qwen-mtp2-harbor/`.
Same initial fixture and brief digests as §4.123, no browser or
synthetic scroll. Fresh Pi box, original four tools. Both dashboards
and gears, AC, 1.02 other cores, 59.41 W system mean, 14.88 GiB peak
worker RSS, ≥9.65 GiB available, ≤83.8 MiB swap used. No new halt,
fault, driver timeout, suspend or OOM.

| Qwen4, one assignment each | Original | Two proposals |
|---|---:|---:|
| First executable tool / changed file s | 10.73 / 107.90 | 12.00 / 99.10 |
| First verified health, data and same beacon s | 134.46 | 121.52 |
| Independently verified finish s | 219.85 | 187.46 |
| Pi turns / tools | 12 / 17 | 13 / 17 |
| Read / reused tokens | 6,771 / 47,488 | 6,388 / 52,822 |
| Prompt time / generation time s | 95.57 / 123.11 | 106.45 / 79.84 |
| Delivered tokens | 1,761 | 1,760 |
| Generation tok/s · ms/token | 14.30 · 69.91 | 22.04 · 45.36 |
| Worst FPS | 75.16 | 95.80 |

**Passed**, including independent restart, data and sibling checks.
Initial load 13.06 s outside the clock. Same one-line fix. A cold
start then 12 live hits, no hidden compaction. 1,115/1,270 draft ids
accepted. On three short tool turns `1 + accepts + accepted ids`
exceeded delivered by one; `cycles.json` keeps those discrepancies,
does not report a per-cycle rate for them, and counts only the
governor's delivered output. No speed from shortening the answer or
omitting draft work. Different investigations, not fixed requests:
the **case** supports the direction of §4.137 but is not another
attribution or a desktop pass.

### 4.139 Fitting a fourth position

12-20 03:49–03:50 and 03:54–03:57. `lab/results/work/asahi-1220/`.
AC, both dashboards, no scroll, 0.54–0.76 other cores, ≥12.74 GiB
available. No new halt, fault, driver timeout, OOM or suspend.

`quartet-cpu`: group only the transient Q8_0 activation blocks,
four scales in a vector, one contiguous group of signed bytes per
weight block. No extra space beyond the ordinary four activation
rows, no repacked model or cache. Retain §4.133's even/odd rounding.
First 834,445 outputs identical to their reference. Then three paired
micrograph runs against `mixed-kv`, changing only this path. At the
counts of §4.125, 411 products of eight shapes, **36.01 → 33.71 ms**
per four-position group. Largest shape 452.40 → 425.36 µs; 8,192 × 260
slower 38.08 → 38.70. One quartet placement sample included CPU 0.
This sum is not the latency of the whole model.

`quartet-greedy`, `quartet-boundary`, `quartet-widths`: **65/65**,
zero logit differences on six workers at 2–4 positions, including
over the first 256 boundary. Median 51.92 / 74.58 / 91.49 / 96.19
ms per pass at widths 1–4. Four-wide mean times by round 96.19 /
96.14 / 99.27 ms, not a controlled 12.6 ms saving against §4.136.
`mixed-rollback3` and `quartet-rollback3` checked discarding 0–3 of
4 positions. All 248,320 logits agreed live, restored and serial for
each branch. `mtp3-greedy`: private `2a05f343…` target pool at three
proposals, CPU `80e858dc…`. **65/65** matched. 41/66 accepted in 22
accept calls; one further delivered token beyond those calls and
the initial sample. 43.22 ms/token. Not a claim on complete work.

### 4.140 Three proposals: over 25 on the complete program

12-20 03:57–04:19, `lab/results/work/asahi-1220/qwen-mtp3-{A,B}{1,2,3}/`.
Same contract as §4.137. A is shipped, B is §4.139 (`packed-mtp3`).
No profiling, no pinning, no prompt hits. Chrome scrolling, gears, Tern,
AC. 1.06–1.18 other cores. Peak RSS A / B 12.85 / 13.28 GiB, minimum
available 14.12 / 11.54 GiB, at most 83.8 MiB in swap. No new halt,
fault, driver timeout, OOM or suspend.

| Pair | Widget A / B tok/s | Code A / B tok/s | Code A / B ms/token | Code accepted / proposed | Worst A / B FPS | Chrome late reading code A / B |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 16.93 / 13.80 | 15.66 / 25.90 | 63.87 / 38.62 | 2,363 / 2,880 | 96.0 / 101.6 | 8.1 / 5.9% |
| 2, B first | 17.07 / 29.88 | 15.67 / 26.14 | 63.82 / 38.26 | 2,364 / 2,877 | 99.4 / 103.6 | 7.7 / 7.2% |
| 3 | 16.43 / 18.02 | 16.16 / 25.81 | 61.88 / 38.74 | 2,363 / 2,880 | 103.8 / 104.8 | 7.4 / 8.8% |

- **Short original code, speed pass.** Six cold answers, same 3,324
  tokens, same bytes `739c4064eb57…`. Each passed 23 own tests and
  137 independent cases in fresh boxes. Occupied 245 → 3,569, capacity
  65,536. Median generation **212.14 → 128.36 s**, **15.67 → 25.90
  tok/s**, **63.82 → 38.62 ms/token**. Saved 25.20 ms, **39.5% less
  generation time**, 1.38 ms inside 40, 5.28 ms above 33⅓. The
  7.26 → 7.36 s read isn't the saving. Queue ≤0.05 ms per code
  request. An extra 0.014–1.007 s outside read and generation per
  B answer; charge it all to generation and B still delivers 25.83 /
  25.93 / 25.81 tok/s. Median full request 219.16 → 136.06 s.
- All three code counts reconcile. On B1, 960 acceptance calls,
  2,363 accepted, one first sample. **3.461 tokens per cycle** after
  that sample. **133.71 ms/cycle**, including 19.96 ms inside the draft
  calls. The 517 rejected proposals cost time and earn no tokens. At
  that yield 30 needs **115.38 ms**: take out **18.33 ms** per cycle
  or deliver 4.011 tokens at the current cost. A three-proposal cycle
  can deliver at most four. [INFERENCE] Better acceptance alone at
  the same cycle time cannot reach 30; even eliminating the proposal
  calls almost entirely would leave little margin. Look first at the
  bytes read by the extra output projections and at the **verified**
  target, not a faster sampler or more proposals in isolation.
- System power during code generation 60.44–61.76 → 63.22–63.55 W.
  Divide each mean by its delivered rate: median 3.86 → 2.45 J/token,
  **whole system**, not attributable to the engine alone.
- **Widget reproduction, no general win.** Same 525 uncached inputs
  within each pair, 128 outputs, ignore EOS, actual default sampler,
  `timings.predicted_per_second` 16.93 → 18.02 median. Effective cost
  counting the first token 58.61 → 55.05 ms. B accepted 56/212,
  94/97, 71/164; the first run lost badly. Last run had one more
  token than sample + calls + accepts, no cycle interpretation.
  No update to the installed score.
- **Desktop fail.** Both worst windows below 118. Even restricting to
  generation of the program the worst was 98.96 / 105.72. Late Chrome
  reads exceed 1.1%; several read phases lacked a whole FPS window.
  The higher median generation speed does not qualify this worker to
  ship, or establish a rate on every tool call or at 64K.

### 4.141 Three proposals on a return

12-20 04:19–04:20, `lab/results/work/asahi-1220/packed-cache/`.
§4.140 B, same two shards and governor, temporary private 8 GiB
slot allowance. Tern, gears, AC, 1.00 other core, ≥12.95 GiB available,
83.8 MiB swap. No new fault, halt, driver timeout, OOM or suspend.
Worst 107.6 FPS; no Chrome verdict.

| Request | Reused / read | Output ids matching shipped | Accepted / proposed | Request wall s |
|---|---:|---:|---:|---:|
| Cold | 0 / 222 | 65 / 65 | 41 / 66 | 9.44 |
| Same worker | 218 / 4 | 65 / 65 | 41 / 66 | 3.03 |
| Disk, new worker | 218 / 4 | 65 / 65 | 41 / 66 | 3.10 |

The governor saved 286 tokens, 154,554,828 bytes in 85.1 ms. Waited
for the private worker to exit before loading its replacement. Model
load 14.07 / 15.07 s **outside** the requests; restore 37.9 ms inside
the last one. Both returns matched 222 positions and kept 218. No
claim about restoring a different model, format or deep context. The
temporary slots were removed, not installed.

### 4.142 Client, compositor and panel thread beside Qwen4

12-20 04:20–04:21 / 04:29–04:30. `lab/results/work/asahi-1220/{packed-frames,packed-dispatch}/`.
§4.140 B, **diagnostic**, same first 512 code tokens. Scrolling Chrome,
gears, Tern. AC, 0.97 / 1.09 other cores, ≥11.92 GiB available,
≤83.8 MiB swap. No new halt, fault, driver timeout, OOM or suspend.
Five paced submits over each request. No inference from their aggregate
count about an individual gap.

- `workframes.py`: §4.69's socket and presentation join plus read-only
  `/proc/TID/schedstat` from just the sampler on CPU 0. The first
  probe followed the client's **stdin thread**. Its zero work was not
  zero dispatch delay. 6/894 read and 49/2,505 generation gaps above
  1½ periods, 42 of those 49 sent by predicted refresh and seven across
  intervening updates. 116.2 FPS worst window. Kept this run.
- `packed-dispatch` follows the actual Wayland dispatch thread. It also
  brackets sent-to-displayed intervals because submission can precede
  even the **previous** presentation. 13,535 samples, 2.08 ms median
  spacing, 2.44 ms p95, **20.56 ms max**; 0.412 s CPU in 29.22 s.
  Use the complete sample immediately before and immediately after.
  They can include earlier work; intervals overlap. Counter increments
  are observed on scheduling in, not a record of every wakeup.
- 7/876 read gaps late, **135/2,415** generating, 21 above 2¾ periods;
  longest 41.75 ms. Of 135, 19 cross intervening updates. On all
  116 consecutive pairs the later update had left the socket at least
  **15.03 ms before the predicted refresh**. Median send-to-display
  22.87 ms on time, 32.54 late and 39.24 long. Chrome 0.6 / 6.0% late
  reading / generating. Worst eligible gears window **102.8 FPS**.

| Thread | Runnable wait over generation ms | Wait p95 in 116 late sends to display ms | p95 in 2,278 on time ms |
|---|---:|---:|---:|
| KWin main | 3.51 | 0.012 | 0.020 |
| eDP-1 | 0.12 | 0.003 | 0.002 |
| Client dispatch | 976.36 | 9.86 | 3.82 |
| Gears leader | 541.59 | 4.94 | 2.38 |

KWin and eDP-1 already run at round-robin priority 1. No change to
priority, affinity of measured tasks or pacing. The measured runnable
wait of those two threads cannot account for gaps of tens of ms.
Ordinary clients do wait, but a delayed wake **after** send is not
evidence of sending the update late. No renderer completion, compositor
deadline or scanout sequence (feedback sequence 0). Do not infer a
GPU or CPU pacing fix. Keep the desktop gate open.

### 4.143 Transfer and real service calls

12-20 04:21–04:29, `lab/results/work/asahi-1220/{quartet-flint-greedy,flint-quartet-harbor,qwen-mtp3-harbor}/`.
Flint first, same two fresh private boxes and Harbor assignment as
§15.2. No conversation, slot or answer shared. CPU `80e858dc…` in
both. Flint matched its own 65/65 control ids before the live task;
no speculative worker on Flint. Thinking as in the baselines. AC,
Tern and gears, no scrolling load; 0.73 other cores on qualification,
1.01 / 1.12 in the cases. ≤83.8 MiB swap, no new halt, fault, driver
timeout, OOM or suspend.

| Case | First tool / repair observed / verified s | Read / generate s | Generated | tok/s | ms/token | Worst FPS |
|---|---:|---:|---:|---:|---:|---:|
| Flint, shipped | 9.72 / 109.06 / 262.97 | 74.81 / 186.80 | 2,241 | 12.00 | 83.35 | 75.1 |
| Flint, quartet | 9.00 / 116.10 / 210.80 | 77.85 / 131.58 | 2,550 | 19.38 | 51.60 | 92.7 |
| Qwen4, shipped | 10.73 / 134.46 / 219.85 | 95.57 / 123.11 | 1,761 | 14.30 | 69.91 | 75.2 |
| Qwen4, packed, three proposals | 10.76 / 106.13 / 165.39 | 93.31 / 70.87 | 1,708 | 24.10 | 41.49 | 96.1 |

- **Both worked.** Only the station changed. Live probes and a second
  independent restart preserved the unrelated beacon and returned health
  and data. Flint used 17 tools, including an expected nonzero `diff`;
  Qwen4 used 19. Observed union of completed tool intervals 0.319 /
  0.288 s. Queue 0.68 / 1.67 ms, load 9.29 / 13.82 s separately.
  All 10 / 12 subsequent requests hit live state, 44,190 / 60,246 total
  positions reused. No retries or compactions. Peak RSS 3.00 / 14.84
  GiB, ≥23.64 / 9.72 GiB available, 59.59 / 63.22 W system.
- Qwen4: 1,208/1,479 proposals accepted. On six turns sample + accept
  calls + accepts exceeds delivered by one; no cycle estimate for those.
  11 requests wholly below 8,192: 1,034 tokens at **25.71 tok/s**.
  Two from 8,250 to 9,138: 674 at **21.99**, below the 24 goal.
  The final 638-token report alone ran at 21.75. Flint reached 8,095.
- These are **cases**, not fixed-turn speed attributions. In particular
  Flint's shipped case had the healthy service sooner than its optimized
  case. The CPU path transfers technically; the numbers alone do not
  establish the general size of a Flint gain. No desktop pass.

### 4.144 Selective drafting can stand down too long

12-20 04:30–04:33, `lab/results/work/asahi-1220/{adaptive-greedy,prose-serial,prose-fixed,prose-yield}/`.
One diagnostic sequence per arm: §4.31 lighthouse prose at 192 greedy
tokens, then the unrelated 65-token greedy code control on the same
worker. Both cold, ignore EOS. Same 257 output ids on all three.
AC, Tern, gears, 0.78–1.38 other cores including a private build,
≥12.49 GiB available, ≤83.7 MiB swap. No new halt, fault, driver timeout,
OOM or suspend. Not a speedometer or sustained comparison.

| Worker | Prose ms/token | Code ms/token | Prose accepted / proposed | Calls with no proposal, prose / code | Worst FPS |
|---|---:|---:|---:|---:|---:|
| Shipped | 60.02 | 59.13 | – | – | 103.2 |
| Packed | 68.31 | 43.71 | 85 / 314 | 0 / 0 | 108.0 |
| Packed with pauses | 56.89 | 49.48 | 42 / 120 | 108 / 32 | 110.3 |

At 130 ms for four positions against 52 ms for one, a cycle needs
2.5 delivered. In a single-sequence private MTP worker, after eight
complete four-position groups with fewer than 12 of 24 proposals
accepted, skip proposals for 32 positions. Continue processing the
true history and clear the counters on each new prompt. Unchanged
sampler and target. Five pauses requested (8, 5, 9, 8, 8 accepted),
not five complete 32-token intervals. The shorter code control
independently triggered a pause on a fresh worker too (`adaptive-greedy`,
19/36 accepted and 32 calls without proposals). **Reject as a default.**
It can save poor drafts but misses profitable work even with reset.
The one run with pauses is not a three-round speed claim.

### 4.145 Where a real draft cycle goes

12-20 04:33–04:36, `lab/results/work/asahi-1220/tally-*/`. AC, Tern,
0.49–0.99 other cores, ≥12.85 GiB available, at most 83.7 MiB swap
used. No new halt, fault, driver timeout, OOM or suspend. No synthetic
scroll. Private trace-only CPU `3505209b…` with the **same** target
`2a05f343…` as §4.140. 834,445 matched CPU outputs, 65 greedy ids,
all first-boundary and short narrow scores and alternate continuations
after each legal trim checked first.

`tally-mtp3`: raw 222 in, 65/65 identical to shipped. Worst 117.98
FPS including the read. Across the **2,939.52 ms instrumented** generation
interval, 66 proposals, 41 accepted, 22 accept calls. §4.139's one
extra delivered position was real: **one serial target graph and its
catch-up** after the last full group. Not evidence for the source of
a different residual on a tool call.

| Distinct CPU graph | Count | ms per accept call, total divided by 22 |
|---|---:|---:|
| Target, four positions, 120 routed products, six workers | 22 | 103.39 |
| One-position draft with output, six workers | 66 | 19.69 |
| Update draft state without scores, four or six workers | 23 | 4.63 |
| Target, one-position tail, six workers | 1 | 2.38 |
| Outside CPU graphs, including trace overhead | – | 3.52 |

Graph envelopes do not overlap. The native 20.56 ms draft timer
**includes** the draft work. At each node take first worker in to
last out. The first analysis stopped at the reconstructed split:
the first draft started 1.30 ms before response end less generation,
inside the 2.27 ms of request wall outside the two timers. Bound
the start by request start plus read, keep the whole graph and require
the independent native counts to reconcile. No new request.

- Target: Q8_0 **33.64** ms, experts **35.94** (Q5_K 14.62, Q4_K
  11.01, Q6_K 10.31), output **6.38**, delta state 6.04, BF16 4.89,
  attention 1.92, between nodes 0.75. Measured union of routed weights
  **1,701 MB** versus **2,674 MB** counted once per selection. The
  36.4% difference is potential reuse, **not** measured traffic
  reduction. The release already groups routes but computes a dot
  again for each hit. Test §4.126's rejected single-position idea
  no further. Test whether multiple **different** activations for
  one selected expert can share its unpacking in verification.
- The three draft output projections alone took **15.44 ms**, 1,252
  MB per call, versus the **single** four-column target projection
  of 417 MB. `[INFERENCE]` Scoring 50,176 instead of 248,320 rows
  for the proposal only could save about **12.32 ms per cycle** at
  equal payload rate, before additional graph work or lost acceptance.
  This is large enough to test, but smaller than §4.140's 18.33 ms
  gap to 30. Never restrict the target's vocabulary.

### 4.146 Fewer rows only when making a guess

12-20 04:38–04:40, `lab/results/work/asahi-1220/{head-cpu,head-greedy,prose-head}/`.
AC, Tern, 0.69–0.92 other cores, ≥12.62 GiB available, ≤83.7 MiB
swap. No new fault, halt, driver timeout, OOM or suspend. Gears during
inference, worst 117.91 / 105.89 FPS; no scrolling comparison yet.

`shortlist` (`8861723f…`), same §4.140 CPU. In the Qwen4 **proposal**
graph alone, one activation at a time, no adapter or scale override:
a view of the first 49,152 Q6_K rows plus the last 1,024 (including
EOS 248046 and the file controls). The 65-token replay used only
the prefix. Fill the other proposal scores with −∞; leave every id
in its original position. No new weight file or quantization. The
**target** still scores all 248,320 rows. A token missing from the
proposal set can be delivered by the target. The initial build
refused to link: b13019 builds model files as CMake unity sources.
Compile a private copy of the affected include list and replace only
that object and the verified pool-selection object.

- Two independent inputs on a 2,048 × 248,320 matrix. 496,640
  comparisons including dirty destinations. Every retained score
  bitwise identical to the original single-column graph, every omitted
  slot −∞. No CPU kernel, routing or rollback change.
- `head-greedy` matched all 65 ids, **41/66** accepted as with the
  full proposal. Time inside the 22 draft calls 419.43 → 160.81 ms
  total. A short qualification, not throughput evidence.
- `prose-head` exactly matched §4.144's 192 prose and 65 subsequent
  code ids, including **four** prose ids outside both slices. Prose
  **84/317** accepted instead of 85/314, 60.56 ms/token versus 60.02
  shipped. The short code control took 39.19 ms/token. One sequence,
  no general sampling, language or prose claim. Time complete replies.

### 4.147 The same working program at 27.58 tok/s

12-20 04:40–05:01, `lab/results/work/asahi-1220/qwen-head-{A,B}{1,2,3}/`.
Fresh shipped A vs `shortlist-mtp3` B. §4.140 setup and thresholds, no
other tuning. Tern, gears and Chrome scrolling, AC, 1.08–1.20 other
cores. Peak worker RSS A / B 12.85 / 13.29 GiB, minimum available
14.18 / 11.50 GiB, ≤83.8 MiB in swap. No new fault, halt, driver
timeout, OOM or suspend. No trace on either arm.

| Pair | Widget A / B tok/s | Code A / B tok/s | Code A / B ms/token | Code accepted / proposed | Worst A / B FPS | Chrome late reading code A / B |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 16.78 / 32.61 | 15.59 / 27.58 | 64.13 / 36.26 | 2,326 / 2,991 | 92.6 / 104.5 | 12.0 / 7.4% |
| 2, B first | 17.07 / 20.44 | 16.22 / 27.75 | 61.64 / 36.03 | 2,331 / 2,976 | 96.7 / 100.5 | 6.2 / 7.1% |
| 3 | 16.86 / 20.01 | 16.02 / 27.39 | 62.41 / 36.51 | 2,324 / 2,997 | 94.5 / 98.9 | 8.3 / 8.1% |

- All six 245 → 3,569, no hits, no solution supplied. Byte-identical
  program `739c4064eb57…` each time, every answer through stop with
  23 own tests and 137 independent cases passed in separate sandboxes.
  All 3,324 generated tokens count; none of 1,983 rejected proposals
  do. Median **16.02 → 27.58 tok/s, 62.41 → 36.26 ms per token**.
  Saved **26.15 ms or 41.9%** in generation, **207.45 → 120.52 s**.
  3.74 ms inside 40; still need 2.92 ms for 33⅓, **2.42 tok/s** short
  of 30. Not an extrapolation of the first widget result.
- Queue ≤0.082 ms. Read **7.02 → 7.34 s**, full request **214.48 →
  127.90 s** median. On B only 9–14 ms per whole answer outside read
  and generation. Power during generation 60.75–61.97 W on A vs
  63.02–63.36 W on B. Median whole-system energy 3.81 → 2.30 J/token.
- B code: 997 / 992 / 999 acceptance calls, 7.96 / 7.94 / 7.89 ms
  in the proposal calls per cycle. Fewer eligible rows cost yield:
  §4.140 B needed only 959–960 cycles. B1 now delivers 3.333 per cycle
  after the first sample, **120.89 ms** including rejection, verifier
  and catch-up. For 30 need **111.10 ms** at this yield or 3.63 delivered
  at this cost. Removing even the entire draft-call time wouldn't do.
- **Private speedometer reproduction**: same 525 uncached inputs within
  each pair, 128 outputs. Widget rate **16.86 → 20.44** median; effective
  58.84 → 48.55 ms per delivered token. B accepted 94/97, 77/150 and
  73/159. Last had one residual token. No general claim about sampled
  output equality; keep the weak cases in §4.140 and §4.146.
- **Desktop fail.** B's worst 98.90 FPS and 8.1% late reading are not
  118 and 1.1%. Worst B generating the program 103.65; not all reads
  had a complete window. No relief from the acceptance criteria.

`shortlist-cache`, 05:02–05:03, same three checks as §4.141. AC, Tern
and gears, 0.99 other core, ≥12.68 GiB available, 83.7 MiB swap. No new
halt, fault, driver timeout, OOM or suspend. Worst 108.2 FPS. **65/65
all three times**, each 41/66 accepted. 9.06 s cold, 2.68 s live,
2.99 s returning from disk. Both returns read four and retained 218.
Saved 154,554,828 bytes in 88.94 ms, restored in 37.22 ms. Private
worker loads 13.56 / 13.82 s outside requests. No installed slot.

### 4.148 Sharing expert unpacking across actual hits

12-20 05:01–05:02, `lab/results/work/asahi-1220/routed-cpu/`.
Tern dashboards, AC, 0.70 other core, ≥52.19 GiB available, 83.7 MiB
swap. No new halt, fault, driver timeout, OOM or suspend. No model
loaded, no gears. `routed` (`464775a1…`) vs its `quartet` parent.
On a four-position graph with six workers, combine the **two to
four hits on the same expert**. Gather the already quantized inputs
for the selected slots. Use the released four-lane integer dot product,
scatter only the live lanes, preserve the caller's scale pass. One
hit keeps its original kernel. No change to the weights.

1,089,229 exact reference outputs, including negative and repeated ids,
per-expert scales and noncontiguous input. 96 sets of 4 × 8 real routes
per shape taken at regular intervals from §4.125's consecutive groups,
synthetic operands. Four adjacent serial tokens are not necessarily a
draft's path. Median µs per graph, AB / BA / AB.

| Weight | k × rows | Calls per target | Original | Multi-hit |
|---|---|---:|---:|---:|
| Q4_K | 2,048 × 512 | 48 | 214.70 | 199.44 |
| Q5_K | 2,048 × 512 | 32 | 259.92 | 230.54 |
| Q5_K | 512 × 2,048 | 16 | 368.85 | 276.53 |
| Q6_K | 512 × 2,048 | 24 | 391.82 | 271.34 |

Weight the four means of each round by those counts: 34.58 → 27.89 /
33.41 → 25.90 / 34.94 → **75.86 ms**. The last multi-hit Q4_K took
1,112.80 µs; its process first sampled the workers on just CPUs 6 and 8.
Kept it. Difference of median totals 6.69 ms, weighting separate
medians only 6.04 ms. Two orders could save 5% of the 120.89 ms cycle,
one large loss. Require full-model exactness and a four-position
pass ≤90.15 ms instead of 96.19 before spending three more pairs.

### 4.149 The expert result does not transfer to the whole target

12-20 05:04–05:08. `lab/results/work/asahi-1220/{routed-greedy,routed-boundary,routed-widths,routed-rollback,routed-scores,joint-greedy}/`.
AC, Tern, 0.43–0.84 other cores, ≥12.98 GiB available, at most
83.7 MiB swap. No new halt, fault, driver timeout, OOM or suspend.
Same §4.139 CPU tests with the new routed path, no synthetic scroll.
Gears worst 118.30 over the width measurement including load; not a
desktop verdict.

Both the no-draft worker and the combination with the smaller
proposal head (`joint`) matched **65/65** control ids. Boundary,
short six-thread logits, every trim and the separate 496,640 proposal
score checks passed. Four-position target **96.98 / 97.71 / 101.62 ms**,
not ≤90.15. The other six-thread medians at widths 1 / 2 / 3 were
53.14 / 75.39 / 92.96 ms. `joint-greedy` delivered 65 tokens in
2,388.13 ms of generation, 41/66 accepted. The short result alone
looks promising; it does **not** override the declared decision rule.
**No application pairs on this combination.** Do not count §4.148's
isolated totals toward the remaining 2.92 ms/token. Keep `shortlist`
for the independent agent and desktop checks.

### 4.150 A counter for the repeated commands

12-20 05:03–05:04, `lab/results/work/asahi-1220/{qwen,flint}-history-wire/`.
AC, Tern and gears, 0.96 / 0.91 other cores, ≥11.67 / 24.76 GiB
available, ≤83.7 MiB swap. No new halt, fault, driver timeout, OOM or
suspend. One private build alongside the Qwen4 tool proof. No scroll.

§4.124's 113 repeated successful commands are not equivalent to 113
new tests. In a separate candidate case, let the agent observe the
repetition. A lab-only Pi extension appends the number of consecutive
results for the identical command, and the number of tool errors in
that sequence, from the **third** one. It never skips a command,
changes the status, judges a test or instructs the model to finish.
Same extension and shell access for both. No change to the original
trials, prompts, tool definitions or time limits.

On `shortlist` Qwen4 and `quartet` Flint, in fresh boxes, three
`cat nonce.txt` calls each. Tool results on the four actual requests:
0, 1, 2, 3. Messages carrying counts: **0, 0, 0, 1**. Both returned
the unseen word and the correct sum. 21 / 24 streamed argument
events, worst 117.38 / 107.60 FPS. A working counter is not evidence
that the model will need it or heed it.

### 4.151 Two completed reader repairs

12-20 05:08–05:29, `lab/results/work/asahi-1220/{qwen,flint}-count-coding/`.
Same task digest `d1f216d7…` and starting project `67bbf820…` as
§4.124. Fresh boxes, §4.150 candidate workers, Pi 1.10.0, same system
instructions and tools, temperature 0, seed 42, no prior history or
slots. 1,200 s each. Qwen4 first. AC, Tern and gears; no synthetic
scroll. 0.98 / 1.00 other cores, 57.51 / 59.66 W system, ≤83.7 MiB
swap used. No new halt, fault, driver timeout, OOM or suspend.

| Model | First tool / reproduced / green s | Settled / verified s | Tools / timed replies | Read / generated / reused | tok/s · ms/token | Peak RSS / least available GiB | Worst FPS |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen4 | 11.52 / 42.68 / 79.77 | 166.27 / 166.67 | 9 / 8 | 3,027 / 2,154 / 18,554 | 24.25 · 41.24 | 14.07 / 11.09 | 97.72 |
| Flint | 8.14 / 218.73 / 458.57 | 1,026.92 / 1,027.32 | 14 / 12 | 4,491 / 16,082 / 116,006 | 17.05 · 58.64 | 3.07 / 23.63 | 88.41 |

**Both handed back.** Both reproduced `test_split_read` before
editing, changed only `reader.py`, showed the diff, ran the suite
on the exact delivered bytes and explained the repair. Independent
review: **4 original + 5 held-out tests on each**. Seven / eleven
live hits after the cold request. No compactions or retries. Neither
agent received even one command-count annotation. These cases do not
show that the counter prevented §4.124's loop.

- **Qwen4** wrote at 76.33 s. A bytearray carries fragments to LF,
  then decode and parse. The command with the first green suite
  exited 1 because `diff` saw the change. It wrote a separate probe,
  including a split UTF-8 codepoint, CRLF and escaped newlines.
  Reran the original suite at 127.78 s. 1,446/2,106 proposals accepted;
  88.82 s generating, 76.90 s reading, 14.06 s load separately,
  0.41 ms queued, 0.19 s in observed tools. The 591-token probe
  turn ran at 26.06 t/s, the 697-token final at 22.76. Peak occupied
  context 5,176. The initial fast repair didn't depend on seeing
  another solution.
- **Flint** checked delimiters and pull order before editing, wrote
  and ran the suite in a single command. Parsed records separately.
  Carries an open fragment by concatenation; a long line in many
  small pieces can be copied repeatedly. Its **own probe failed**:
  it expected a valid empty object to be noise. It corrected its
  expectation, reran the check and tested more malformed records,
  partial UTF-8 and incremental delivery. Last original suite 905.19 s.
  49,690 thinking bytes. 943.02 s generating, 82.82 s reading, 9.29 s
  load separately, 0.69 ms queued, 0.37 s in observed tools. Completed
  requests wholly inside 914–5,913 / 9,942–15,256 / 17,295–19,646
  delivered 21.03 / 16.05 / 13.65 t/s. Two crossings counted separately.
- **Choose Qwen4 for this task**: much earlier correct result and
  handoff, same held-out score. Flint's independent probes are a
  strength and its worker takes less memory. Different actions and
  output lengths; the completion-time ratio is not an engine speedup.
  Both still miss the desktop bar.

### 4.152 Harbor on the smaller proposal head

12-20 05:29–05:32. `lab/results/work/asahi-1220/qwen-head-harbor/`.
§4.147 Qwen4 with its ordinary Pi tools, no repeat counter, new outage
and empty history. AC, Tern and gears, no scrolling load. 1.03 other
cores, 62.89 W system mean. 14.58 GiB peak worker RSS, ≥9.83 GiB
available, 83.7 MiB swap. No new halt, fault, driver timeout, OOM or
suspend. **92.65 FPS worst**.

- First tool 10.14 s, changed the station at 85.04, confirmed health,
  data and the original beacon by direct HTTP at **107.75**, settled
  156.11, independently verified **156.53 s**. Only the bad setting
  changed. Checked the live service and a fresh start including a second
  restart. 16 tools, 0.25 s observed tool intervals, no retries or
  compactions. Load 14.06 s separately, queue 1.14 ms.
- 11 requests, ten live hits. Read 6,568 in 84.51 s, cumulatively
  reused 45,916. 1,767 delivered in 70.94 s generating: **24.91 t/s,
  40.14 ms/token**. 1,216/1,626 proposals accepted, two turns with
  a −1 residual. Ten short requests: 1,141 tokens at 25.21 t/s. The
  final 626-token report crossed from 7,701 to 8,327 at **24.37 t/s**;
  not a whole 8K-band measurement.
- Shipped Qwen4: 219.85 s to verification and 14.30 t/s. The §4.143
  full-proposal case actually showed the first healthy service slightly
  earlier (106.13 s), and the smaller proposal worker spent about the
  same time generating a different answer. Don't credit a faster
  handback to its draft head alone. For this mode both models worked;
  prefer Qwen4 for verified turnaround, not as an unattended host
  administrator. Only the sandboxed service was tested.

### 4.153 Lower CPU weight does not recover the desktop

12-20 05:32–05:36, `lab/results/work/asahi-1220/dispatch-weight-{A,B}{1,2}/`.
§4.142 observed scheduling delays on ordinary clients. Test the server
side, not the user's applications. `shortlist`, same 512-token prefix
as the tested answer (`ff0fa2573c8c…` for the prefix), gears, scrolling
Chrome, Tern. **No preceding widget** and extra client instrumentation:
not the performance arms. Nice 0 (A) vs +10 (B) at launch of only the
private router, inherited by its worker. Not §4.3's idle class. Checked
priorities before and after; one worker thread at +19 in both cases.
Governor, controller, foreground and GPU settings unchanged. AC, 0.92–1.04
other cores, ≥11.73 GiB available, 83.7 MiB swap used. No new halt,
fault, driver timeout, OOM or suspend.

| Order | Wall s | Worst FPS | Chrome late read / generate | Late presentations generating | Client / gears runnable wait ms |
|---|---:|---:|---:|---:|---:|
| A1 | 28.63 | 116.00 | 0.4 / 2.3% | 60 / 2,390 | 504 / 400 |
| B1 | 28.19 | 116.61 | 0.5 / 1.5% | 41 / 2,349 | 358 / 294 |
| B2 | 28.07 | 116.80 | 0.5 / 2.3% | 47 / 2,358 | 499 / 369 |
| A2 | 27.46 | 116.61 | 0.3 / 2.1% | 52 / 2,349 | 334 / 331 |

**Reject.** Comparable request time (within 5% both ways). The apparent
runnable-wait improvement reverses; no arm holds 118. A2 also lacked
a whole read window. Largest runnable delay on KWin main / panel in
the comparable late send-to-display brackets 0.041 / 0.010 ms. The
missing renderer and compositor deadlines remain unknown. No third
pair to turn these two diagnostics into a speed claim. No setting
to carry over to an installed server.

### 4.154 The Flint transfer check ran out of output, not time

12-20 05:36–05:44. `lab/results/work/asahi-1220/flint-code-{A,B}1/`.
One pair only: shipped / `quartet` on the verified Flint 1.1 file.
Identical input within the pair, no draft, no cache hits. Same widget
and original-code task as §4.147, the Flint template, 65,536 capacity
and the same 4,096 output limit **including reasoning**. AC, Tern,
gears, scrolling Chrome, 1.21 / 1.17 other cores. 63.39 / 60.00 W
system mean, peak RSS 2.37 / 2.33 GiB, ≥23.96 GiB available, ≤83.8
MiB swap. No new halt, fault, driver timeout, OOM or suspend.

- Private widget 517 in, 128 out, 23.07 / 26.38 t/s. On the other
  request, 223 inputs and 4,096 generated through `length`. **Both
  returned zero source bytes.** The two reasoning streams were
  byte-identical: 17,332 bytes `0ed70a34a8ac…`. Generation 238.24 /
  183.40 s, **17.19 / 22.33 t/s** or 58.16 / 44.78 ms per token.
  These are rates on a capped thinking stream, **not code throughput**.
  Both sandboxed checks failed on both submissions. No repeat, no
  extension of the limit, no extraction of source from thinking.
- Worst 82.67 / 93.45 FPS. Chrome late reading the task 4.8 / 0.4%,
  generating 9.0 / 5.8%. Insufficient evidence for a shared application
  speed claim. Contrast the successful live reader in §4.151. Count
  this pair separately: there are no completed programs to take a
  median of. The console's **Generation comparisons** links both
  attempts without reporting a saving or equating two empty files.

### 4.155 Private laboratory handback

12-20 05:48 local. `lab/results/work/asahi-1220/handback.json` and
`summary.json`. Last hardware trial drained 10:44:57 UTC, ahead of the
11:21:38 cutoff. Admission **finished**, not paused. Both original
installed PIDs (router 3341 and governor 3364) running. Same governor
instance and completion counter (6) at all 127 hardware preflights and
exit. No active request or loaded worker at entry or exit. **No unload
or restore needed.** No private inference, bridge or scroll listener;
the private pace file is gone. Installed dashboard and lab console
open in persistent Tern tabs. The local preview receiver is listening,
not rendering in the background.

All 127 hardware records on AC, the same three pre-existing suspends,
**zero** new GPU halts, fault or driver timeout lines, OOM kills or
suspends. ≥9.65 GiB available where sampled, ≤85.5 MiB swap used.
52.63 GiB available at exit. No new driver, installed runtime, service
configuration, kernel, launcher, release, tag or push.

128 retained records including the stop proof. Not a task success
denominator. The raw records include §4.124's stream cutoff as blocked;
the independent receipt and console classify it as a timeout. 221,557
events, 82 captures. Database integrity clean. All 15 agent segments
match their frozen digests and have the required loopback-only,
read-only-runtime and model-denial receipts. The three nonempty creative
archives match the corresponding frozen bytes; two creative cases
delivered no file. No owner verdicts recorded. Text and assessment
storage remain private to this machine.

### 4.156 Qwen4 desktop with firmware coverage and worker settings

12-21 00:55–01:06 local. `lab/results/work/asahi-1221-gpu/`. M1 Max
64 GB, 120 Hz, 7.3.4-dpalt8, both Tern dashboards, Reduce Motion on.
Battery through `boundary`, AC input appeared during `widths`. The
candidate and desktop diagnostic had 64.79 / 64.80 W AC input, gears
and scrolling Chrome, 1.18 / 0.75 other cores. No paired speed claim.
Private 65,536 hybrid, 512 floor, LOW, new governor, §4.147 shortlist
with three proposals. **Keep private.** Passing the workload checks
does not mean the desktop passed.

- `ordered` stopped before inference: the saved build's common library
  differed from the installed one. `gpu21-cpu` and `gpu21-head` rebuilt
  from §4.139 and §4.146 recipes against current libraries. 1,089,229
  CPU outputs and 496,640 proposal scores checked, 65/65 greedy on each
  arm against control, boundary and three-proposal rollback passed.
  Six-thread width four 100.06 ms/pass, not a complete proposal cycle.
- `candidate`: widget 128 tokens, then original code 3,324 in 140.581 s,
  **23.64 delivered tok/s**, 23 own and 137 independent checks passed.
  Worst eligible window 87.0 FPS during code generation. Chrome late
  reading widget / code 4.1 / 2.1%, generating code 4.8%, longest gap
  102.6 ms. Need ≥118 FPS and ≤1.1% late reading. After Chrome parked,
  the auxiliary `gate0` CPU sampler lost its profile directory during
  teardown. Do not use its tail; the frame windows and Chrome reports
  are separate observations.
- `desktop`: same first 512 tokens, separate instrumented request.
  Worst 81.4 FPS, Chrome late 1.3 / 6.6% reading / generating.
  Firmware reported both intervals, 30 / 80 samples, maximum age
  5.332 / 7.884 ms, no stale steps. Mean clock while on 451.3 / 447.8
  MHz, 3.31 / 3.19 W, off 15.35 / 13.60%. Whole GPU, not application
  attribution. Of 2,194 generation intervals in the presentation join,
  129 late. Runnable waits in late brackets peaked at 24.39 ms on
  client dispatch, 0.0232 / 0.0057 ms on KWin main / panel. No matched
  KWin render log. Neither the cause nor a compositor deadline follows.
- `runtime`: separate `b7-server --continuity` build of the new event
  path, private Qwen4 without speculation, texts off. First streamed
  content and completion shared request 1, `final` false then true,
  0 GPU layers, threshold 512, six threads and `none` on both. This
  checks worker reporting, not use of the GPU or an opt-in threshold.

Session finished, approval spent. All 15 records retained, including
the blocked load. Three pre-existing GPU halts and seven timeout lines
unchanged; no new OOM or suspend. Installed governor instance and
completion counter unchanged, all models unloaded, private ports free
and pace file gone. No installation change.

### 4.157 KWin CPU time before the next expected refresh

12-21, offline. `lab/results/work/asahi-1221-gpu/before-refresh.json`.
Replay §§4.142, 4.153 and 4.156, not new inference. Same AC conditions,
scrolling Chrome, Tern and gears as those entries. Exclude `packed-frames`
because it monitored the wrong client thread. Previous brackets grew
with a late frame, allowing more time for a wait to accumulate. Instead
compare the first 8.333 ms after each presentation, taking differences
only between complete scheduler samples inside that window. Not the
compositor's own target. At least two samples required. The threshold
below is half a period (4.167 ms), not a scheduling policy.

| Generation, §4.156, 0.75 other cores | Late | On time |
|---|---:|---:|
| Presentation intervals | 129 | 2,065 |
| Sampled | 125 | 2,063 |
| Median sampled span, ms | 6.222 | 6.225 |
| Median KWin main CPU counter delta, ms | 5.922 | 1.216 |
| KWin main above half a period | 104 (83.2%) | 55 (2.7%) |
| Of those, no increase in schedule count | 79 | 33 |
| Client dispatch runnable wait above 1 ms | 8 (6.4%) | 115 (5.6%) |

Counter updates can lag. Even excluding every KWin CPU delta larger
than the enclosing sample span leaves 84/105 vs 48/2,056 above half a
period. No inference of a continuous busy interval or which function
ran. The same direction on `packed-dispatch` (78/133 vs 56/2,274) and
each weight arm (21/41–60 vs 15–16/2,293–2,325). Adjacent observations
are correlated; not independent trials. **Investigate work on the
compositor main thread before changing client or server priority.**

The callback initiating update N+1 belongs to N. In 102/129 late
intervals the update ultimately shown was sent by the expected refresh;
in 55 its callback was already received, 44 even by the previous flip.
30 intervals span intervening updates. The previous presentation's
feedback arrived after the expected refresh in 71/129 vs 4/2,065.
Late receipt cannot distinguish late dispatch from late emission.
[SurfaceItemWayland](https://github.com/KDE/kwin/blob/v6.8.4/src/scene/surfaceitem_wayland.cpp#L283-L303)
sends callbacks while processing painted surfaces, not on GPU completion.
[WorkspaceScene](https://github.com/KDE/kwin/blob/v6.8.4/src/scene/workspacescene.cpp#L521-L529)
uses the last presentation timestamp, **not** callback dispatch time.

Installed `kwin-6.8.4-1.mr10546.1.fc45` exposes `/FTrace` (off);
tracefs inaccessible, no eDP-1 performance CSV in its working directory.
[RenderLoop](https://github.com/KDE/kwin/blob/v6.8.4/src/core/renderloop.cpp)
reads `KWIN_LOG_PERFORMANCE_DATA` at startup; the installed library
carries the corresponding CSV header. Neither its target nor a predicted
refresh is the [DRM commit deadline](https://github.com/KDE/kwin/blob/v6.8.4/src/backends/drm/drm_commit_thread.cpp#L336-L351).
No restart, tracing changes or priority changes. Next discriminant:
a bounded main-thread CPU profile aligned with render spans and flips,
not another inference-only comparison. Requires separate access.

### 4.158 KWin main-thread profiles: late presentations without the CPU spike

12-21 01:17–01:22 local. `lab/results/work/kwin-1221-load/kwin.json`
and `profile/`. Same M1 Max boot, battery, 3024×1890 eDP-1 at 120 Hz,
VRR incapable. Tern dashboard, scrolling Chrome, gears and the 96×96
shared-memory feedback client. The first launch could not authenticate
from Python and collected no samples. Two authenticated `perf` recordings
of **only** KWin's main TID (1901), user CPU clock, frame pointers,
997 Hz requested, monotonic timestamps. No inheritance, no kernel
stacks. `perf-7.3.9-400.asahi.fc45` installed; no compositor restart,
effect, priority, kernel setting or installed service change.

1. No inference, 45 s, 1,235 samples. Use the last 42 s ending at
   recorder exit (1,138 samples). Chrome 4.2% late, Chrome CPU 0.08
   cores, GPU 479.7 MHz while on, 2.01 W. Installed counter unchanged.
2. 60 s, 4,066 samples. Fresh private **shipped** worker, no draft,
   512 floor. Both Tern dashboards. Matched the first 512 tokens of
   §4.156's tested program. Generation 31.38 s (3,255 samples), 0.94
   other cores, Chrome 3.2% late, GPU 466.4 MHz while on, 2.12 W.
   Neither recording reported lost events. Neither is a speed arm.

Only presentation pairs wholly within the stated spans. Assign samples
from the first presentation up to the earlier of the next presentation
and one period, excluding the right endpoint. No double counting between
windows. For §4.157's scheduler comparison retain the original fixed
window. Missing `perf` samples are not zero cost.

| Probe intervals and user-mode samples | Foreground on time | Foreground late | Generating on time | Generating late |
|---|---:|---:|---:|---:|
| Intervals | 4,016 | 409 | 3,140 | 248 |
| Within 0.25 ms of 2½ periods | 0 | 404 | 0 | 209 |
| Samples in windows | 897 | 127 | 2,664 | 250 |
| `Compositor::composite` | 692 | 102 | 1,853 | 188 |
| `BlurEffect::blur` | 226 | 37 | 407 | 43 |
| `ItemRendererOpenGL::renderItem` | 257 | 34 | 783 | 85 |
| `__memcpy_generic` leaf under `u_default_texture_subdata` | 6 | 3 | 111 | 19 |

Inclusive stack counts overlap. The upload path accounts for 130 of
141 `__memcpy_generic` leaf samples during generation in these windows.
No surface identity. The probe itself also submits shared memory.
Blur appears in 17.2% of late vs 15.3% of on-time generation samples.
No basis here to disable effects, blame one application or attribute
a GPU stall to a CPU stack.

**Different from §4.157.** No KWin main CPU delta above half a period
in 409 sampled late foreground or 245 sampled late generation windows.
During generation all 248 later updates were sent by predicted refresh;
209 callbacks already received. 20.8 ms gaps occur even without a model.
These captures do not explain the earlier high-CPU windows on the
private candidate. No matched compositor targets or DRM deadlines.
Investigate the display cadence against actual pageflip and render
timestamps before treating a 2½-period client gap as a scheduling miss.

`kwin.json` keeps the sample definitions and private capture hashes.
Raw maps and call chains stay private. Both workers absent at handback
(installed router empty, private worker drained); governor completion
counter unchanged. No new GPU halt, timeout, suspend or OOM on the
private trial. Session closed.

### 4.159 The 20.8 ms gap starts at the first KWin readiness check
12-21 01:29 / 01:32 local. `lab/results/work/dcp-1221/`. M1 Max,
7.3.4-dpalt8, KWin 6.8.4, eDP-1 3024×1890 at 120 Hz, VRR unavailable
to KWin. Battery, Tern dashboard, gears, scrolling Chrome and the same
Wayland client as §4.158. **No inference**; installed governor unchanged
and empty. Last 42 / 27 s of the foreground condition: Chrome 0.08 / 0.08
cores, 5.3 / 5.4% late, GPU 509.5 / 456.2 MHz while on, 2.15 / 1.93 W.
No new GPU halt, OOM or suspend. No restart or change to KWin or the kernel.

**What is timestamped.** In the local kernel tree, `drivers/gpu/drm/apple/`:
`parser.c:525` marks the internal 120 Hz mode before subtracting the
notch; `iomfb_template.c:1249,1400` uses nonzero swap timestamps to drive
that mode. This is not KWin enabling adaptive sync. `iomfb_swap_submit`
is just before the firmware call (1183); `swap_start` is set later in
its response (1162). The completion handler samples `ktime_get()` just
before `iomfb_swap_complete` (122–126). `dcp.c:106–128` reports that
time less 0–1 ms depending on elapsed time from `swap_start`, truncated
to µs, sequence zero. Not an independent scanout sensor.
[KWin's DRM event](https://github.com/KDE/kwin/blob/v6.8.4/src/backends/drm/drm_gpu.cpp#L608-L619)
passes through [the commit](https://github.com/KDE/kwin/blob/v6.8.4/src/backends/drm/drm_commit.cpp#L225-L245)
to [Wayland feedback](https://github.com/KDE/kwin/blob/v6.8.4/src/wayland/presentationtime.cpp#L67-L98).

**Cross-check.** 45 s of monotonic DCP events, then 30 s adding only
the eDP-1 thread's atomic ioctl entry, clock sleep and poll returns.
In each capture one DCP, consecutive swap IDs. For each completion
require a unique hardware feedback stamp in the preceding 1.1 ms
(1 ms correction plus trace allowance), received after the tracepoint,
and consecutive presentations. All 4,762 / 3,148 matched. Across
complete pairs, both clocks agree on every gap above 12.5 ms:
425/4,761 and 301/3,147. First capture median DCP gap 20.836 ms late,
8.333 otherwise. No missing completion or fabricated extra period.

| Second capture, medians in ms | Other (2,846) | Late (301) |
|---|---:|---:|
| Previous DCP completion to first panel sleep return | 5.276 | 5.278 |
| Previous completion to atomic ioctl entry | 5.280 | 13.620 |
| Ioctl entry to DCP submit | 0.172 | 0.170 |
| DCP submit to completion callback | 2.882 | 7.044 |
| Completion gap | 8.333 | 20.834 |
| Wayland presentation gap | 8.333 | 20.834 |

**301/301** late: first `ppoll` returned zero, another sleep ended
8.333 ms later, then a positive poll and the commit. **2,846/2,846**
others: first poll positive, no second sleep before commit. Subsequent
polls can return zero even on time. All 301 client updates had left the
socket by the first wake, 296 had their callback already. The gap
includes **one extra refresh before submission and another ~4.16 ms
after submission**. The latter is callback timing, not a measured
firmware execution cost or proof the physical panel switched to 48 Hz.

[INFERENCE] Consistent with KWin's [fixed-refresh deferral](https://github.com/KDE/kwin/blob/v6.8.4/src/backends/drm/drm_commit_thread.cpp#L80-L100)
when a [commit isn't ready](https://github.com/KDE/kwin/blob/v6.8.4/src/backends/drm/drm_commit.cpp#L330-L334).
[Framebuffer readability](https://github.com/KDE/kwin/blob/v6.8.4/src/backends/drm/drm_buffer.cpp#L93-L105)
checks a sync file or DMA-BUF via a [nonblocking poll](https://github.com/KDE/kwin/blob/v6.8.4/src/utils/filedescriptor.cpp#L117-L125).
Poll returns alone don't identify the FD, buffer, producer or time it
became ready. No KWin performance CSV or actual target deadline here.
Next distinguish a just-late render fence from an intentionally later
target by observing the first failed check, fence signal and target
on one commit. Don't tune inference pacing or reduce the commit margin
from these data. The separate high-CPU windows of §4.157 remain open.

### 4.160 Paced and unpaced answers part: the pacer's k split

12-21, M1 Air (`apple,t8103`, 8 GB), kernel 7.3.8-dpalt8, Mesa 26.3.2
Honeykrisp, the shipped backend (`libggml-vulkan.so` `77f7f56c…`), on AC.
The first supervised calibration on the Air (`lab/calibrate.py run --model
small --change budget`) stopped twice on `incorrect_work`: Gemma E4B's 512
greedy tokens through the unpaced route and through the paced 8 ms route
part at token 25. The same two digests came back in both runs, so each route
is deterministic (`lab/results/calibration/small-budget-20261221-000034`,
`-000749`).

- **The ops pass against the CPU.** `test-backend-ops` MUL_MAT (2,909) and
  FLASH_ATTN_EXT (6,034), unpaced and at 50 µs with every node paced, and
  attention also with the probe forced and rounds of 6 and 100: all passed
  (`lab/results/air/2026-12-21-backend-ops.log`). That test allows a tolerance
  (NMSE), not bit equality.
- **The first op that differs is the first heavy matmul.** `lab/opdiff.c`
  hashes each node's output in one 512-token prompt pass. Unpaced is the same
  bit for bit twice over. Paced at 8 ms with `HEAVY_GRAPHS`, every node of
  layer 0 up to `ffn_norm-0` matches, the Q/K/V matmuls included (5.4 GFLOP,
  under the 8 GFLOP heavy line). `ffn_gate-0` (2560→10240, 26.8 GFLOP) is the
  first to differ, and everything after it. 5.22 M of its 5.24 M values
  differ, at most 0.29 on values to 19.9, NMSE 4.1×10⁻⁵, spread over every
  row and column. Nothing is grouped at the parts' edges
  (`lab/results/air/opdiff-2026-12-21/`).
- **Cause: by design.** A paced heavy node splits k into up to
  `vk_pace_max_ksplit` = 16 slices, so that no workgroup runs the whole inner
  dimension (`ggml_vk_guess_split_k`, the trace's `split_k_reduce` after each
  cut matmul). The matmul accumulates in f16 (`…_f16acc_…`). Sixteen partial
  sums added in fp32 round differently from one long sum. That holds on any
  machine. The budget decides which nodes are heavy, so two budgets also sum
  differently.
- **Consequence for the calibrator.** Equal greedy answers across routes was
  the wrong correctness test, as `calibration_review` already has it since
  12-21 00:03 (`2e3fe01`): each arm (unpaced, baseline, candidate) must repeat
  its own answer. This traces that rule to the op. Agreement with the CPU is
  `test-backend-ops`' job. Which of the two orders is closer to fp32 was not
  measured.
- **The budget run** (`small-budget-20261221-010645`, 20 of 22 requests,
  cut at the 60-minute cap: about 180 s a request on the Air) held each arm to
  its own answer throughout. 3 ms was 9–10% slower than 8 ms in the first
  clean pairs and at most 5% faster in any pair: no budget change selected.

**M1 Max comparison, not the Air run.** 12-21 00:05–00:25, 64 GB, AC,
120 Hz, Gemma E4B, 65,536 context. All 22 requests completed. Neither
8 ms nor 3 ms met the 105 FPS presentation bar during prefill in either
round, clean or scrolling. With scrolling, 3 ms reached 103.45 / 103.37
FPS against 92.08 / 94.01 at 8 ms. All eight decode cells passed.
No qualifying candidate, no setting selected. Historical reading only:
the current policy rejects the saved plan as stale. Private result
SHA-256 `c7595546358ad2382491ccfb730901ef2238a32dbdbde6a45506d3cdb038f984`.

### 4.161 MiLE-1: a numerical reasoning limit on Qwen4

12-21 04:26–04:44, `lab/results/work/mile-pilot/`. **One pilot, closed.**
The 64 GB M1 Max on AC, normal desktop use, Tern dashboards open with
Reduce Motion, scrolling Chrome and gears. Foreground alone, 12 s:
119.84 / 119.88 FPS, Chrome 0.2% late, 1.23 other cores. The earlier
`mile-1221` and `mile-live` guards yielded to installed widget tests
before admission and during baseline respectively. No private model
calls in either. Both stops retained. The owner authorized the restart.

`lab/mile.py`, private governor, verified Qwen4 shards, shipped hybrid
worker, 65,536 capacity, 512 floor, LOW, fixed active pacing. The marker
probe supplied `reasoning_budget_tokens=8` and a distinct end message
absent from the prompt. The message appeared in streamed reasoning; the
visible answer was `703` for 37 × 19, normal stop. **The sampler can
end reasoning on this path.** Not a tokenizer-exact boundary measurement
or evidence of the settings sent by omp.

Fresh worker per cell, no cache hits or draft, `low`, greedy, seed 42,
8,192 total output allowance, one streamed chat request, no tools or
continuation. Same prompt hash within each pair. A: omit the numeric
budget. B: add only `reasoning_budget_tokens=256`, no marker. Seconds
from brief after load to first visible content and to completion of the
automatic checks, **not** including subsequent manual review. Output
includes reasoning. Count bytes in each stream, not tokens by channel.

| In order | Other cores | Output tokens | Reasoning / visible bytes | First visible s | Checked s | Worst FPS | Chrome late read / generate |
|---|---:|---:|---:|---:|---:|---:|---:|
| Diagnosis A | 1.12 | 8,192 | 35,134 / 0 | — | 558.11 failed | 88.73 | 0.8 / 2.3% |
| Diagnosis B | 1.02 | 322 | 1,081 / 237 | 24.03 | 27.89 | 107.16 | 0.2 / 3.6% |
| Repair B | 0.88 | 981 | 1,158 / 3,000 | 26.37 | 70.08 | 90.55 | 12.7 / 2.4% |
| Repair A | 0.89 | 3,164 | 9,789 / 3,290 | 158.76 | 210.06 | 96.98 | 9.4 / 1.9% |

- **Diagnosis.** A exhausted output without a visible byte. Not a slow
  success. B returned the exact schema and eight correct fields, including
  both unknown causes. No speed ratio between failure and completion.
- **Repair.** Both replacements passed four original and five independent
  tests in fresh offline boxes. B reached those checks 139.98 s sooner.
  Both correctly explained the split UTF-8 failure and the fix. Both also
  incorrectly claimed the old reader always drops an unterminated final
  record. In a separate box the old reader yielded `{"id":1}` from one
  unterminated chunk and nothing from the same bytes split after the
  colon. The automatic topic check didn't catch this. Neither explanation
  was fully correct. No claim of equivalent quality from passing tests.
- **Desktop failed in all four cells.** Need ≥118 FPS and ≤1.1% late
  reading. No baseline subtraction. One pair per task, short prompts
  (324 / 399 tokens), no evidence for long sessions or an optimal limit.
  Do not install a ceiling. The installed router ended empty, same
  governor instance and request counter throughout the completed pilot.
  No new GPU halt or timeout. No further run authorized.

### 4.162 MiLE-2: predictions before explanation

12-21 12:29–12:47, `lab/results/work/mile2-live/`, closed. The earlier
`mile2-pair` stopped during diagnosis A; no rows carried forward.
M1 Max 64 GB on AC, Tern dashboards with Reduce Motion, scrolling Chrome,
gears and the animated Plasma widget. Foreground alone over 12 s:
116.53 / 118.91 FPS, 0.8% late, 1.65 other cores. Already below 118 FPS.

**Owner observation during repair A:** the new widget animations were
“working great” and “much improved”. The owner delegated that animation
work to Qwen 3.8 Flash Next running locally on Strata on an RTX 5080.
A contribution to a3i alongside work by frontier models, not the Qwen4
worker measured here. The panel verdict is separate from frame timing.

Both shards verified. The marker and arithmetic passed. Same private
setup and timing boundaries as §4.161, new repair brief (§16.5). A omitted
the numerical limit; B set 256 reasoning tokens. Matching prompt hashes
within each pair (324 diagnosis, 468 repair tokens), no reuse. Checked
seconds exclude load and manual review. Output tokens include reasoning.

| In order | Other cores | Output tokens | Reasoning / visible bytes | First visible s | Checked s | Worst FPS | Chrome late read / generate |
|---|---:|---:|---:|---:|---:|---:|---:|
| Diagnosis A | 1.55 | 8,192 | 35,134 / 0 | — | 569.90 failed | 114.04 | 1.7 / 3.5% |
| Diagnosis B | 1.34 | 322 | 1,081 / 237 | 25.37 | 29.45 | 117.74 | 1.5 / 2.9% |
| Repair B | 1.38 | 718 | 1,051 / 1,787 | 29.36 | 59.56 | 116.70 | 1.3 / 2.8% |
| Repair A | 1.50 | 2,648 | 7,661 / 3,101 | 138.21 | 192.73 | 114.40 | 1.5 / 2.9% |

- **Diagnosis:** A exhausted output without an answer. B returned the
  exact schema and eight correct fields. No speed ratio for a failure.
- **Repair:** both passed the original and held-out suites and predicted
  the observed counts: one whole, zero split. Both explained independent
  parsing, broken UTF-8 sequences, buffering to LF and flushing at EOF.
  B's account matches the code. A correctly listed the split input but
  dropped the colon when describing the first fragment a second time.
  Both fragments still fail to parse; the cause and counts stand, but
  A's account is not exact. B reached automatic checks 133.17 s earlier.
  No comparison across repair briefs.
- **Desktop:** all four missed both ≥118 FPS and ≤1.1% late reading.
  No baseline subtraction, pacing ranking or default change. Installed
  governor instance and request counter unchanged, router empty at close.
  No additional GPU halt or timeout. No further trials authorized.

### 4.163 MiLE-3: two local models in a tool loop

12-21 12:56–13:41, `lab/results/work/mile3-live/`, closed. One frozen
plan (§16.6), matching initial message hashes per task before transport.
**No Qwen4 arm passed the complete frozen checks.** No matched successes
for a cost-per-solve comparison. All three arms took the same number of
calls on each task. The feature hit the eight-call ceiling; this cannot
rule out a difference in calls to finish. Preserve the automatic scores
and distinguish a report layout mismatch from wrong work.

M1 Max 64 GB on AC, Tern dashboards, animated panel, Chrome scroll and
gears. Foreground only: 117.39 / 120.00 FPS, 0.6% late, 1.01 other
cores. Shards verified, forced marker and arithmetic passed. Qwen4
hybrid, 512 floor, LOW. A omitted the limit, B 256, C 1,024. Totals
include rejected actions. Input is new / reused, output includes reasoning,
reasoning measured in bytes. Seconds from brief through automatic checks
excluding load and manual review, W mean system power during work.
Late is the highest observed Chrome late percentage on a read; * one
read missing. No missing window counted as zero.

| Task, in order | Other cores | Calls | Input | Output | Reasoning B | Checked s | W | Worst FPS | Late % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Gallery B | 1.28 | 2 | 1445 / 247 | 1783 | 733 | 130.40 | 67.76 | 110.38 | 8.9 |
| Gallery C | 1.27 | 2 | 1445 / 247 | 2578 | 3548 | 178.78 | 67.96 | 108.69 | 6.8 |
| Gallery A | 1.22 | 2 | 1445 / 247 | 5258 | 13164 | 351.86 | 67.95 | 111.00 | 7.7 |
| Repair C | 1.21 | 5 | 1145 / 2779 | 1817 | 3757 | 147.22 | 64.48 | 117.08 | 3.3 |
| Repair A | 1.17 | 5 | 1145 / 2779 | 1817 | 3757 | 146.58 | 64.65 | 116.98 | 3.6* |
| Repair B | 1.20 | 5 | 1145 / 2779 | 1244 | 1968 | 111.00 | 61.19 | 117.76 | 1.3* |
| Feature A | 1.17 | 8 | 2296 / 6683 | 7494 | 23299 | 543.85 | 66.48 | 113.84 | 5.0* |
| Feature B | 1.23 | 8 | 2450 / 7875 | 2902 | 4118 | 254.10 | 61.66 | 118.16 | 1.5* |
| Feature C | 1.20 | 8 | 2296 / 6683 | 4429 | 12117 | 336.43 | 63.60 | 117.13 | 3.7* |

**Separate Strata contribution.** Qwen 3.8 Flash Next on Parsons D12,
RTX 5080, through omp before the Asahi measurements. Provider-reported
counts, not interchangeable with governor timings. No native model tools.
The same controller performed the actions on both tracks.

| Task | Calls | Input | Output | Frozen verdict |
|---|---:|---:|---:|---|
| Gallery | 3 | 3410 | 3944 | Failed report layout |
| Repair | 5 | 6193 | 6786 | Passed |
| Feature | 6 | 10184 | 4218 | Failed independent tests |

- **Gallery:** Qwen4's first visible reply was identical across arms.
  It requested a read and invented the returned files in the same turn.
  The controller rejected it. No real traces reached Qwen4. B and C
  reported invented frames; A hit the per-call limit. Strata read the
  real files, recovered from a fenced reply and got all seven facts
  right. It grouped five under `first_miss`; the checker required flat
  keys without explicitly specifying that layout.
- **Repair:** all four reproduced the failure, wrote byte-identical
  source, retested and passed both suites. They advanced the baseline
  only on accepted samples and correctly explained the west total,
  24 instead of 14. All Qwen4 reports used `affected_id` instead of
  `meter`. That was their only failed check. Strata used `meter`.
- **Feature:** Qwen4 again invented a tool result on the first turn.
  A/C had six invalid actions each, B five. A ended on length, C on
  reproduction. B wrote on turn eight, unpacking a remainder as an ID
  (`KeyError: 4`). None submitted a report. Strata recovered from a
  premature write, passed public tests and explained the allocation
  correctly, but a float weight raised `TypeError` instead of `ValueError`.
- **Desktop:** all nine exceeded 1.1% late on at least one measured read;
  only feature B reached 118 worst FPS. Installed router empty at close,
  same governor instance and request counter, no additional halt or
  timeout. No defaults changed.

**Next question:** can enforcing one action at the generation boundary
prevent invented tool results? Specify the report schema explicitly and
score execution, factual content and format separately. No retrospective
rescoring or further Asahi runs authorized.

### 4.164 MiLE-4: each local model repairs the other's code

12-21 13:54–14:08, `lab/results/work/mile4-live/`, closed. §16.7,
one observation per cell. All eight passed automatic checks. All 36
visible replies parsed as one action with exactly the expected fields.
No invented tool result appended. The controller still had to reject two
premature writes. Both reviews found and fixed a real bug; one review
also made an incorrect claim about a second input.

**Original three tasks.** Initial message hashes matched §4.163 before
transport. First-turn reads: Qwen4 B 1/3 → 3/3, Strata 3/3 → 3/3.
Rejected turns: Qwen4 B 6 → 0, Strata 2 → 2. Both now returned all
seven gallery facts, fixed the stale baseline and implemented integer
allocation, with correct flat reports. Both coding tasks passed the
public and held-out suites on both systems. The grammar left the next
action open. The read added field instructions and rejected replies
were not replayed verbatim. Do not attribute later gains to grammar alone.

**Strata** (Qwen 3.8 Flash Next, RTX 5080, omp low), before Asahi.
Provider output counts; no cross-machine speed comparison.

| Task | Calls | Output | Checked s | Rejected actions |
|---|---:|---:|---:|---|
| Gallery | 2 | 1746 | 15.54 | None |
| Repair | 6 | 8949 | 84.34 | Write before test |
| Feature | 6 | 9086 | 88.24 | Write before test |
| Review | 5 | 6012 | 58.97 | None |

**Qwen4 B**, verified shards and marker, 256 per call, same hybrid
setup and units as §4.163. M1 Max 64 GB on AC, Tern dashboards, animated
panel, Chrome scroll and gears. Foreground alone 117.11 / 118.49 FPS,
1.4% late, 1.27 other cores. Late is the highest observed read; * one
read missing. No rejected actions.

| Task | Other cores | Calls | Input new / reused | Output | Reasoning bytes | Checked s | W | Worst FPS | Late % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Gallery | 1.33 | 2 | 920 / 247 | 322 | 583 | 33.25 | 64.77 | 113.37 | 5.6 |
| Repair | 1.47 | 5 | 1174 / 2866 | 1340 | 2633 | 120.87 | 62.04 | 117.81 | 1.0 |
| Feature | 1.48 | 5 | 1457 / 3173 | 927 | 1020 | 91.89 | 64.89 | 112.77 | 5.5* |
| Review | 1.58 | 5 | 1534 / 3671 | 1747 | 2999 | 135.74 | 69.25 | 112.33 | 6.3* |

**Blind exchange.** Each received only the other's §4.163 allocation
source and the public test. Both retested and passed both suites. Replayed
the reported inputs against the original and revised files in fresh
offline boxes:

- Strata changed one line in Qwen4's loop. The public example raised
  `KeyError: 4` because the remainder was used as the ID. Unpacking the
  ID second gave the correct allocation. The report was accurate.
- Qwen4 found a defect despite a green public test. With seven units
  and two weights of 1.5, Strata's code used a float slice index.
  The repair raised the required `ValueError` instead of `TypeError`.
  The additional claim that a boolean total returned `True` was wrong:
  the old value was integer `1`. The contract specifies invalid-weight
  and ID handling, not an exception for that total. Credit the fix and
  the float counterexample, not a fully accurate report.

All four missed 118 worst FPS. No baseline subtraction. Installed router
empty at close, no additional GPU halt or timeout. No change to defaults
or approval for further Asahi trials.

### 4.165 MiLE-5: the first implementation passed, the revision did not

12-21 14:24–14:33, `lab/results/work/mile5-live/`, closed. One frozen
handoff (§16.8), three fresh contexts. Both recipients got the same
first source by hash. Qwen4 B on the M1 Max 64 GB, AC, verified shards
and marker, §4.164 setup. Tern dashboards, animated panel, scrolling
Chrome and gears. Foreground alone 119.34 / 119.76 FPS, 0.2% late,
1.28 other cores. Strata (RTX 5080) between Asahi workers, no desktop
measurement. Counts from the respective services. Checked seconds after
load include automatic checks, not subsequent review or integration.

| Stage | Other cores | Calls | Output | Checked s | W | Worst FPS | Worst late read | Frozen verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Qwen4 implementation | 1.27 | 6 | 1819 | 152.88 | 65.72 | 111.49 | 6.1% | Passed |
| Strata review | — | 2 | 8475 | 76.38 | — | — | — | Skipped test |
| Qwen4 revision | 1.26 | 5 | 1500 | 126.45 | 65.48 | 108.85 | 9.7% | Failed independent suite |

- **Implementation:** both suites passed. The blind reviewer read the
  contract and code, then finished without running the required public
  test. Its proposed regression was correct: two calls, one request
  and 60 FPS mean unknown output but a definite desktop miss. Replayed
  independently; the first source already passed. Coverage, not a bug.
- **Revision:** the author received that case and a separate request to
  share token summation and check lateness without retaining a list.
  It passed the expanded public suite but replaced “every read observed”
  with “some read observed”. At 119 FPS, one missing read and one 0% late
  incorrectly passed. Reject the revision. No retry.
- **Integration:** `lab/mile_report.py` adapts the reviewed logic with
  a single completeness flag: any missing read rules out pass; any
  observed miss still wins. The two frozen suites and Strata regression
  passed. Reconciled all 23 saved tool trials from MiLE-3 through MiLE-5,
  including 13 failures. This is a separately checked integration, not
  a successful autonomous revision.

Both Asahi stages missed desktop. No additional GPU halt or timeout,
installed router empty at close. No defaults changed or further runs
authorized.

### 4.166 MiLE-6: an improvement survived the gate

12-21 14:47–14:51, `lab/results/work/mile6-live/`, closed. §16.9.
The unchanged submission tied and the §4.165 revision broke parity.
Both retained the incumbent. The same gate retained it for a crash,
missing trial evidence and an absent or incorrect reviewer result.
A positive control passed before the live proposal.

**Selected Qwen4's addition.** The candidate preserved all five existing
summary fields and produced the expected desktop evidence on 71/71 rows:
23 public trials, 47 boundary cases, one reviewer case. The incumbent
had no such function. In the 15 historical Asahi trials there were 31
late reads and seven missing readings. Extra requests can also be late
or missing. The blind reviewer, Strata on the RTX 5080, read, ran
the public test and finished. Its proposed zero-lateness case was right:
zero is neither late nor missing. It said it tested that input, but the
public test did not exercise it for the new function. The gate did.
No credit for the unsupported execution claim.

Manual review found only the new function in the proposal. Integrated it
with an opt-in `--evidence` switch in `lab/mile_report.py`. The selection
hash in `decision.json` is the model artifact, not the CLI integration.
The integration independently passed the same 71 cases. Both CLI modes
agreed on the existing fields for all 25 tool trials through MiLE-6.

M1 Max 64 GB on AC, verified shards and marker, Qwen4 B, Tern dashboards,
animated panel, Chrome scroll and gears. Foreground alone 116.19 / 117.01
FPS, 2.3% late, 1.11 other cores. Checked seconds exclude load, subsequent
gate and manual review. Counts from each service, not a speed comparison.

| Trial | Calls | Output | Checked s | Other cores | W | Worst FPS | Late reads |
|---|---:|---:|---:|---:|---:|---:|---|
| Qwen4 proposal | 5 | 1289 | 120.83 | 1.35 | 68.14 | 108.92 | 2.7 / 11.0 / 2.0 / 7.9% / missing |
| Strata review | 3 | 3658 | 36.48 | — | — | — | — |

Desktop failed independently of the code verdict. No additional GPU
halt or timeout, installed router empty at close. No default change
or further Asahi trials authorized.

### 4.167 The Air's memory by tensor: a 2.2 GiB lookup table held in RAM

12-21, M1 Air (`apple,t8103`, 8 GB, 7,496 MiB visible), kernel
7.3.8-dpalt8, Mesa 26.3.2 Honeykrisp (`9db58d81…`), AC. **No model was
loaded and nothing was timed for this entry.** Three readings:
`lab/layout.py` on the Air's three GGUF files, headers only
(`lab/results/air/2026-12-21-layout.txt`); the load lines of the 12-21
calibration worker, Gemma E4B q4_0 at 16,384 with `-ngl -1` as the
service loads it (`lab/results/calibration/small-budget-20261221-010645/router-0.log`,
§4.160); and the b13019 loader source in `build-src`.

| Loader's line | MiB | What is in it |
|---|---:|---|
| `CPU model buffer` | 2,205.00 | `per_layer_token_embd` alone (Q6_K, 10,752 × 262,144): a lookup table (`GET_ROWS`, `llama-arch.cpp:1233`) |
| `Vulkan_Host model buffer` | 525.00 | `token_embd` (Q6_K, 2,560 × 262,144), for the input lookup |
| `Vulkan0 model buffer` | 2,696.04 | the 42 blocks and projections (2,171) and `token_embd` **again**, as the output head (`gemma4.cpp:62`, `TENSOR_DUPLICATED`) |
| KV, full context | 256.00 | 16,384 cells × 4 layers, f16 |
| KV, sliding window | 40.00 | 1,024 cells × 20 layers, at any context |
| Compute and output | 199.29 | 140.06 `Vulkan0`, 58.23 + 1.00 `Vulkan_Host` |
| **Sum** | **5,921** | of 7,496 visible; `calibrate.py plan` projects the same 2,788 host + 3,132 Vulkan |

- **Verified: 45% of the file is one table that a token reads a row of.**
  A row is 8,820 bytes of 2,205 MiB. The products that every token
  passes through are 2,171 MiB, and the tied embedding 525.
- **Verified: b13019 can read that table by the row, and nothing asks
  it to.** `--lazy-mode on` (`LLAMA_ARG_LAZY_MODE`, `common/arg.cpp:2697`)
  reads the rows of tensors the architecture marks (`TENSOR_READ_LAZY`,
  `gemma4.cpp:66`) from the mapped file on demand. The default, `auto`,
  does it only above 4 GiB (`llama-model-loader.cpp:1190`). The log has
  `load_mode = none`, the whole 2,205 MiB in the CPU buffer and no
  `lazy read enabled` line. Neither the unit nor `a3i-presets` sets it.
  **Hypothesis:** `on` gives back about 2.2 GiB on this file. Not loaded
  that way for this entry; §4.168 loads it.
- **Verified: the tied embedding is reserved twice**, once for the lookup
  and once for the output product. Qwen3.5-4B's 497 MiB `token_embd`
  takes the same path in the source (`qwen35.cpp:58`); no kept log had
  its load lines (§4.168 has). With the weights in host memory (`-ngl 0`, §4.16) they
  exist once; that has not been loaded on the Air.
- **Derived: the window is not what fills the Air.** 256 MiB for 16,384
  cells is 16 KiB a token: 32,768 adds 256 MiB and 65,536 adds 768
  (§4.46 projects 288 a doubling with its compute). With the table read
  by the row, 65,536 would reserve about 5,921 − 2,205 + 768 = 4,484 MiB,
  less than 16,384 does today. `[INFERENCE]` until it is loaded. Reading
  it is the price: 60,000 tokens at this Air's 64–106 t/s is 9–16
  minutes before depth slows it (§4.26).
- **Verified: both models have a proposal head.** Qwen3.5-4B carries
  its own (`nextn_predict_layers = 1`), embedded as Qwen3.8's is
  (§4.81). For Gemma,
  `mtp-gemma-4-E4B-it-Q4_0.gguf` has been in `~/models` since 09-30:
  `gemma4-assistant`, four blocks, 41.9 MiB, an architecture b13019
  loads (`models/gemma4-assistant.cpp`). Neither has drafted a token here.
- **Speeds in that same run** (01:06–02:09, AC, 0.31–1.22 other cores,
  6,792 tokens in and 512 out): the warm-up reads 106.2 t/s at 8 ms and
  92.0 at 3 ms; the 18 requests after them, unpaced and at both
  budgets, 63.7–85.3; generation 5.31–8.07 t/s,
  against 9.6–12.0 clean and 7.7–9.7 beside Chromium on 12-13 (§4.19).
  Driver, kernel, corpus and an hour's heat all differ; the cause was
  not read. This kernel publishes `gpu_stats` on the Air too: the die's
  temperature, the clock and the power that §4.14 and §4.19 lacked.
- **The machine as found.** 4.1 GiB available with Plasma, Konsole and
  the omp session writing this (0.5 GiB RSS), no model loaded. Swap is an
  8 GiB file, 0.9 in use. Device-local heap by `vulkaninfo` 3.66 GiB;
  the service asks `HK_SYSMEM` 5,622 MiB and `A3I_CTX=16384`. The slot
  cache is on at 32 GB with 49 GB free.
- **The calibration controller does not cover this.** `calibrate.py
  plan --model small --change context` and `--change placement` both
  block on `contrast` (no platform and model match) and on this
  machine's missing `cpuprobe calib 2` reading. §17 is research under
  the skill's rules, not ordinary tuning.

### 4.168 L0 and L1 on the Air: the table was in swap, and omp's first request is two thirds of the window

12-21 14:51–14:55, M1 Air (`apple,t8103`, 8 GB), kernel 7.3.8-dpalt8,
Mesa 26.3.2 Honeykrisp (`9db58d81…`), Vulkan backend `e793c687…` (the
installation was rebuilt at 14:10; §4.160's runs loaded `77f7f56c…`),
AC, 43 minutes into a boot with no suspend. The owner's go for §17.3's
L0 and L1; **that approval is spent**. No browser: on this machine the
owner drops the dashboard, a browser being the larger load. The run was
watched with `progress.py dash` in a second Konsole window and started
from an omp session in the first, its spinner drawing. es2gears on top,
0.54–0.62 other cores. No GPU halt, fault, timeout, OOM kill or suspend
in the kernel log. The installed router held no model before or after.
`lab/results/air/lazy.json`, `harness.json`, `lazy.log` and the three
server logs.

**L1** (`lab/lazy.py`). One lab server at a time at 16,384 with the LOW
queue, behind the lab governor at 8 ms. Gate 2's prompt (6,425 tokens),
greedy: a one-token read, then the same prompt with 64 tokens. Shipped
first, lazy second. The rows did not count paced submissions (the script
does since).

| Gemma E4B q4_0 | As shipped | `--lazy-mode on` |
|---|---:|---:|
| Loader's line for the per-layer table | `CPU` 2,205.00 MiB | `CPU_Mapped` 2,205.00, `lazy read enabled` |
| Server after the load, resident / in swap, MiB | 90 / 2,295 | 178 / 11 |
| Server after the answer, resident / in swap | 217 / 2,205 | 223 / 17 |
| Written to swap during the load, MiB | 3,095 | 8 |
| Read back from swap during the two requests | 622 | 12 |
| Server's major faults, read / answer | 4,510 / 7,512 | 268 / 372 |
| Swap in use, before the load → after the answer | 884 → 3,910 | 1,690 → 1,811 |
| `MemAvailable` after load / read / answer | 952 / 484 / 387 | 839 / 429 / 616 |
| `Shmem` before the load → after the answer | 572 → 4,554 | 574 → 4,502 |
| Prompt t/s, read / answer | 120.9 / 122.1 | 122.3 / 122.9 |
| Generation t/s, 64 tokens | 12.35 | 12.19 |
| Server CPU seconds, read / answer | 19.94 / 21.51 | 19.65 / 21.78 |
| Worst FPS reading, read / answer | 59.0 / 58.8 | 59.4 / 59.8 |
| GPU reading the answer's prompt: MHz while on, W, hottest die | 1,276, 8.95, 78.7 °C | 1,273, 9.16, 85.5 °C |
| The 64 ids | `cd427870…` | `cd427870…` |

- **Not disproved.** The server holds 2,182 MiB less (resident plus
  swapped), gives the same 64 ids, and reads and generates at 100.7%
  and 98.7% of the shipped arm, against bars of 1,536 MiB and 93%. It
  ran second and hotter and spent the same CPU seconds. One run.
- **What came back was swap, not free RAM.** As shipped the kernel had
  the table in the swap file by the time the model was loaded: the load
  wrote 3.0 GiB there, 2.2 of it the server's own and the rest the
  desktop's, and each prompt then fetched its rows back from the SSD
  (12,022 major faults in two requests). Lazily read, the rows come from
  the model file and the load writes 8 MiB. `MemAvailable` was under
  1 GiB in both arms. §4.167's 2.2 GiB is right for what the server
  commits and for the SSD; it is not 2.2 GiB more to use at 16,384.
- **`[INFERENCE]` What holds the RAM is what the loader reserves through
  Vulkan.** `Shmem` rose by 3,768–4,112 MiB with either load, about the
  3,716 of §4.167's `Vulkan0` and `Vulkan_Host` lines, and stayed while
  anonymous memory went to swap. Whether those pages can be swapped at
  all was not tested (§4.169: they are unevictable). The second copy of the embedding (525 MiB) is of
  this kind, and so is every cell of window: 256 MiB for 16,384.
- **The order favours neither arm cleanly.** The desktop's pages put out
  by the first load were still out when the second began (1,690 MiB in
  use). What a lazy load pushes out of a fresh desktop was not read.
- **No generation window.** 64 tokens take 5 s, less than one es2gears
  window. Reading held 58.8–60.2 FPS in all four requests.
- **This installation is not slow.** 120.9–122.9 t/s in and 12.2–12.4
  out, against 63.7–106.2 and 5.3–8.1 in the hour of §4.167's log.
  Backend, browser dashboard, request count and prompt all differ; the
  cause of the slow hour was not read. Here the die went from 70 to
  85.5 °C over four requests with the GPU on 98–99% of the time at a
  mean 1,273–1,277 of its 1,278 MHz, and no speed lost.

**Qwen3.5-4B Q4_K_M** at 16,384, one token, for the lines §4.167 lacked:
`Vulkan0` model 2,740.75 MiB, `Vulkan_Host` 497.33, KV 512.00 (16,384
cells × 8 layers, 32 KiB a token), recurrent state 50.25, compute
90.02 + 36.13, output 0.95. **3,927 MiB, all of it through Vulkan**: the
3 GB file reserves more of the kind that stays than Gemma's 3,716, and
its window costs twice as much a token. `[INFERENCE]` 2,740.75 is the
file's 2,863.0 less the embedding and a proposal block of about 122 MiB
left unloaded, plus the embedding a second time.

**L0** (`lab/harness.py`). Pi and omp, each started once in an empty
directory with a fresh configuration holding a3i's own harness files,
against a stub that answers "ok". No model for the capture; counted on
L1's workers with `/apply-template` and `/tokenize`, no completion.
Tokens by Gemma's template, Qwen3.5-4B's total after the slash:

| Harness | Tools | System | Tool definitions | Brief | Total | Of 16,384 | Output it asks for |
|---|---:|---:|---:|---:|---:|---:|---|
| Pi 1.10.0 | 4 | 661 | 662 | 22 | 1,345 / 1,541 | 8.2% | `max_tokens` 10,728 |
| omp 19.8.6 | 11 | 4,130 | 6,639 | 82 | 10,851 / 11,229 | 66.2% | `max_completion_tokens` 4,776, `reasoning_effort` high |

- **omp leaves 5,533 tokens** for every tool result and answer of a
  session, and asks for up to 4,776 of them in its first reply. Its 11
  tool definitions are 61% of the request, about 600 tokens each. Read
  cold at 121 t/s that is 90 s before the first word; Pi's is 11 s.
- **Pi leaves 15,039.** L6 runs Pi. An omp profile for a short window
  starts with the tool list, not the system prompt.
- **Limits.** A new installation's request, not the owner's: rules,
  skills and context files add to it. A one-line brief. Bodies are not
  kept (`$XDG_RUNTIME_DIR/a3i-harness`), counts are. omp asked the stub
  for `/models` and `/props` four times each; Pi was given its own
  record of the local models and asked for neither.

### 4.169 L2 on the Air: proposals pay on the GPU, and the hybrid load is more than 8 GB can pin

12-21 15:14–15:17, M1 Air, kernel, Mesa and backend as §4.168, AC, 66
minutes into the boot, no suspend. The owner's go for §17.3's L2;
**spent**. No browser, `progress.py dash` in a second Konsole window,
es2gears on top, 0.49–1.07 other cores. `lab/decode.py`,
`lab/results/air/decode.json`, `decode.log` and the server logs.
**Stopped by its own rule after 9 of 14 completions: the kernel killed
the fourth load.** No GPU halt, fault, timeout or suspend. The
installed router held no model.

One lab server at a time at 16,384 with the LOW queue and `--lazy-mode
on`, behind the lab governor at 8 ms. Greedy, the prompt rendered by
the model's template with thinking off. `code`: 25 tokens in, 256 out
whatever the model would stop at. `edit`: 178 tokens asking for a
17-line file back with one number changed, 151 out.

| Gemma E4B q4_0 | Case | Seconds for the answer | t/s | Proposals taken / made | Time against `gpu` | FPS windows |
|---|---|---:|---:|---:|---:|---|
| `gpu`, as shipped | code, twice | 19.14 / 18.98 | 13.38 / 13.49 | – | – | 60.0 in all six |
| | edit | 11.22 | 13.46 | – | – | 59.8, 60.0 |
| `mtp`: `--spec-type draft-mtp`, three proposals, the assistant file | code, twice | 14.08 / 13.97 | 18.19 / 18.32 | 167 / 262 | 73.6% | 60.0–60.2 in four |
| | edit | 6.28 | 24.03 | 112 / 114 | 56.0% | none whole |
| `mod`: `--spec-type ngram-mod` | edit | 6.52 | 23.17 | 108 / 128 | 58.1% | 59.2 |
| | edit again | 4.14 | 36.46 | 147 / 188 | 36.9% | none whole |

- **The same answers.** Every `code` answer has the ids `23e14a38…`
  and every `edit` answer `e1276531…`, the number changed. Each arm
  repeated itself and no draft parted from its control.
- **Gemma's assistant head works here and pays.** The 41.9 MiB file of
  §4.167 (`d19a11e4…`) drafts on b13019 over Honeykrisp: 64% of its
  proposals taken on code, 98% on the edit. Derived: a pass with
  proposals took 157–161 ms against 74 ms for a plain token and
  delivered 2.9 tokens on code and 3.9 on the edit. It reserves 207 MiB
  more. Over the 5% that warrants a bench (§11.4), not a default.
- **`ngram-mod` needs no model** and returned the edited file in 58% of
  the time at first sight and 37% the second time. `[INFERENCE]` the
  second request drew on the first's answer. Its wide verification
  passes are heavy graphs, so they are paced as a prompt is: 315 and
  356 paced submissions against 267 for the prompt alone. Not tried on
  `code`, where there is little to copy.
- **Frames held where a window fits**: 59.2–60.2 FPS. Two answers of
  4–6 s have no whole window.
- **The GPU did not slow.** 1,269–1,278 MHz while on, 8.3–10.0 W, the
  die from 59 to 78 °C over eight requests; the performance cores were
  never capped. 13.4 t/s here against §4.168's 12.2–12.4 behind a
  6,425-token prompt.

**The P-core route did not load.** `-ngl 0 -b 4096 -ub 4096 -t 4 -tb 2`
is what `a3i-presets` writes for a hybrid model on four performance
cores. 2.2 s into the load, while the scheduler reserved its compute
buffers, the kernel killed the server (15:17:05, the lab's
`llama-server` and nothing else; the allocation that tripped it was
the dash window's). Its log had got to `Vulkan_Host` model 2,699.58 MiB
and KV on the CPU of 256 + 180 MiB. The kernel's report: 5,779 MiB
unevictable, 5,824 MiB shmem, 5,371 MiB of swap free, the killed
process with no anonymous memory resident. Before the load `Shmem` was
494 MiB and 4,748 MiB were available.

- **Verified: what a server reserves through Vulkan is unevictable.**
  §4.168's inference. Two thirds of the swap was free and no use.
- **Hybrid with 4,096-token batches is not a route on 8 GB.** Whether
  `-ngl 0` loads with the default batch was not tried, and no speed on
  the performance cores was read.
- **The rule stopped the run one request late.** The failed load was
  the cell's error and the next server answered once before the kill
  was counted. `decode.py` now counts after a failed load too.

**Qwen3.5-4B**, that one request: with its own head and three
proposals, 256 tokens in 21.36 s, 11.99 t/s, 171 of 249 taken,
58.9–60.0 FPS. **No control**: its `gpu` rows did not run. The head is
the 122 MiB block §4.168 inferred: `Vulkan0` model 2,862.99 MiB with
it, 2,740.75 without. 4,326 MiB reserved against 3,927.

### 4.170 The Air: Qwen3.5-4B's own head buys nothing, and a conversation comes back from disk in 3.7 s

12-21 15:39–15:43, M1 Air, kernel, Mesa and backend as §4.168, AC, 90
minutes into the boot, the OOM kill of §4.169 earlier in it and none
new. The owner's go for L2's remaining cells and for L3; **spent**.
First the installation was brought to main (`6dba1d1`) with
`install.sh`: the panel widget now shows a private lab server at work,
and the lab held `io.github.mercurious.a3i.Lab.Writing` on the session
bus while it answered. No browser, `progress.py dash` in a second
Konsole window, es2gears on top, 0.54–0.91 other cores. No GPU halt,
fault, timeout or suspend. The installed router held no model.

**L2's Qwen cells** (`decode.py qwen`, `lab/results/air/decode-qwen.json`).
§4.169's `code`: 27 tokens in, 256 out, greedy, the head first.

| Qwen3.5-4B Q4_K_M | Seconds for the answer | t/s | Proposals taken / made | FPS windows | Unevictable with it loaded, MiB |
|---|---:|---:|---:|---|---:|
| `mtp`: its own head, three proposals | 21.70 / 21.94 | 11.80 / 11.67 | 171 / 249, 170 / 252 | 59.6–60.2 | 4,786 |
| `gpu`, as shipped | 21.78 / 21.60 | 11.75 / 11.85 | – | 58.0–60.2 | 4,457 |

- **Nothing gained.** The same 256 ids four times, and with the head
  the answer took 101.6% of the time. Derived: a pass with proposals
  took 255 ms against 84 ms for a plain token and delivered 3.0 tokens.
  Gemma's took 2.1 tokens' time for 2.9 (§4.169). The head reserves
  399 MiB more of what cannot be swapped.
- **Gemma is the faster writer here**: 13.4–13.5 t/s plain and 18.2–18.3
  with its assistant against 11.7–11.9, with less reserved (3,716
  against 3,927 MiB) and half the cost a token of window.
- **`Unevictable` reads as the loader's sum plus the desktop's**:
  4,457–4,786 MiB with a model loaded, 441–454 without.
- **L2 is closed** but for the performance cores, which the owner set
  aside: Gemma on the GPU with its assistant head is the candidate,
  Qwen3.5-4B stays as shipped.

**L3** (`comeback.py`, `lab/results/air/comeback.json`). A private
router with the preset `a3i-presets` writes for this machine
(`c = 16384`, `lazy-mode = on`) and a private governor with an 8 GiB
slot cache in a disposable directory on the SSD. Gemma, streamed chat,
greedy, replies of up to 16 tokens. Three turns over 20,000 characters
of llama.cpp's documentation build the conversation, the model's own
replies in it; the third is then asked again.

| The third turn again | First token, s | End, s | Tokens read / reused | Model file / slot in the page cache, MiB | The warm reply |
|---|---:|---:|---:|---:|---|
| Warm: the model never left | 0.13 | 0.55 | 1 / 5,429 | – | – |
| Unloaded through the governor | 4.12 | 4.59 | 2 / 5,428 | 0 / 285 | yes |
| Unloaded, both files dropped from the page cache | 3.65 | 4.07 | 2 / 5,428 | 0 / 0 | yes |
| The same again | 3.66 | 4.08 | 2 / 5,428 | 0 / 0 | yes |
| For scale, the first turn: the load and a cold read | 48.48 | 49.75 | 5,362 / 0 | – | – |

- **Return's bar is met with room**: 3.7 s to the first token from
  nothing, against 48.5 s cold and a bar of 10. The governor's account:
  5,435 tokens restored in 3.50–4.00 s with the load, which is 3.4–3.9 s
  of it.
- **An unload takes 0.4–0.5 s and gives back 4.1 GiB**: `MemAvailable`
  476 → 4,617 MiB, `Unevictable` 4,435 → 454. The save is 0.16–0.23 s.
- **There was no cached arm.** After the unload none of the 4.9 GB model
  file was in the page cache: with 4.4 GiB pinned the Air keeps none of
  it, so every return reads the weights from the SSD. The slot file in
  or out of the cache made no difference that shows.
- **The slot is mostly checkpoints**: 285–305 MiB for 5,435 tokens, 200
  of them eleven context checkpoints, about 85 the cells at 16 KiB.
- **The shipped preset works through the router**: its worker logged
  `lazy read enabled` at each of the four loads.
- **Frames.** Nine whole windows in the cold read, 57.0–59.0 FPS;
  56.2–59.0 over the run's sixteen. No return is long enough for one.
  §4.168's reads held 58.8–60.2 before the widget drew lab work. One run
  each: a condition to keep in the rows, not a finding.
- **Decision.** An idle unload is worth designing: having unloaded costs
  under 4 s at the next question and leaves the Air 4.1 GiB in between.
  It belongs in the governor, which saves before it unloads. Not built.
- **Limits.** One conversation of 5,430 tokens; a longer one has more to
  restore. Gemma alone: Qwen3.5-4B's recurrent state was not tried.

### 4.171 L4 on the Air: 59,505 tokens read and kept, with frames to about 50,000

12-21 15:58–16:23, M1 Air, kernel, Mesa and backend as §4.168, AC, 110
to 134 minutes into the boot. The owner's go for L4; **spent**. No stop:
no new OOM kill, GPU halt, suspend or timeout. `lab/deep.py`,
`lab/results/air/deep.json`, `deep.log`, `deep-router.log`,
`deep-governor.log`. No browser, `progress.py dash` in a second window,
the panel widget drawing the lab server, es2gears on top; 0.74–0.86
other cores in the reads and 1.0–2.3 in the questions. The GPU at 1,277
of 1,278 MHz throughout, the die 75–83 °C. The installed router held no
model.

§4.170's private router and governor, the preset `a3i-presets` writes
at `A3I_CTX=65536` (`c = 65536`, `lazy-mode = on`). Gemma, streamed
chat, greedy. One document: `macos/corpus-long.txt` with fifteen lines
planted at paragraph breaks (`Memo: the access code for the Kestrel
depot is 7412.`), read in four rungs. Each rung is the one before it
and more, so every token was read cold once: 59,505 tokens, not the
116,000 of §17.3's plan, and a rung's time from cold is the sum of the
rungs so far (derived). After each rung 64 tokens of summary, then every
fact the rung holds asked for in a request of its own, nothing
generated fed back. At the last two rungs the model was unloaded
through the governor and the last question asked again. 42 completions,
three loads, 25 minutes. The cuts were planned by the corpus's mean
characters a token and it is not even: the rungs are what the server
counted.

| Tokens in the window | Read in this rung | t/s over the rung | From cold, s (derived) | Its last 512 tokens, t/s | Generation, t/s | FPS reading: least / median / windows under 52.5 | GPU, W | Least `MemAvailable`, MiB | Most `Unevictable`, MiB |
|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| 7,609 | 7,609 | 111.1 | 68 | 93.3 | 11.5 | 58.6 / 59.5 / 0 of 13 | 8.76 | 161 | 5,356 |
| 17,058 | 9,464 | 75.5 | 194 | 63.8 | 10.2 | 57.4 / 59.2 / 0 of 24 | 7.37 | 167 | 5,303 |
| 32,574 | 15,531 | 51.9 | 493 | 44.0 | 8.7 | 55.4 / 59.0 / 0 of 59 | 6.48 | 168 | 5,322 |
| 59,505 | 27,448 | 34.2 | 1,295 | 27.6 | 6.7 | 42.8 / 57.4 / 56 of 159 | 5.89 | 168 | 5,452 |

| Tokens in the window | Facts held, exact | A question's first token, s (the first after the rung) | Slot, MiB | Save / unload, s | `Unevictable` over the unload, MiB | Asked again: first token, s | The same reply |
|---:|---:|---|---:|---|---|---:|---|
| 7,609 | 3 of 3 | 0.69–0.84 (1.03) | – | – | – | – | – |
| 17,058 | 7 of 7 | 0.82–0.87 (1.48) | – | – | – | – | – |
| 32,574 | 11 of 11 | 1.08–1.14 (2.41) | 650 | 0.89 / 1.34 | 5,262 → 439 | 5.35 | yes |
| 59,505 | 15 of 15 | 1.38–1.47 (3.55) | 1,092 | 1.39 / 1.88 | 5,364 → 503 | 4.77 | yes |

- **It loads and reads to the end, once.** 65,536 pins 4,581 MiB
  through Vulkan at the load, 865 more than 16,384 (§4.168): 1,024 MiB
  of cells for the four layers that keep the whole window and 40 for
  the twenty that keep 1,024. `Unevictable` was 5,111 MiB after the
  load and 5,452 at most, 327 under where §4.169's load was killed.
  `MemAvailable` fell to 121 MiB. 1.6 GiB came back from swap and
  1.5 GiB went out over the run; free swap stayed over 5,657 MiB. The
  server's own pages: 75–91 MiB resident.
- **The model keeps it.** 36 exact strings of 36: every fact at every
  rung, from 1,930 to 51,788 tokens into the document. A lookup of a
  string, not reasoning over what was read.
- **The cost is time.** A token took 10.7, 15.7, 22.7 and 36.2 ms at
  the end of the four rungs: about 7.1 ms and 0.49 more for each 1,000
  tokens of window (derived, four points from the checkpoints'
  times). 512 tokens of a tool's output cost 5.5 s at 7,000 and 18.5 s
  at 59,000. Generation fell from 11.5 to 6.7 t/s. From cold the rates
  are 36–40% of the Max's at its rungs (`results/bench/depth-small.json`).
- **Frames hold to about 50,000 tokens.** Every window ≥55.4 FPS through
  32,574, and ≥53.4 for the first 510 s of the last rung. Then 56 of 57
  under 52.5, the least 42.8. By the fitted rate 510 s is about 50,000
  tokens (derived). The fall is a step, and swap ran through every rung:
  paging does not explain it by itself. `[INFERENCE]` A round of
  attention outgrows the frame there (§4.29). The Max lost frames at
  depth with memory to spare (§4.40, §4.51). Not separated.
- **A new question about a document already read costs 0.7–1.5 s** to
  its first token at any depth here, 1.0–3.6 s for the first after a
  read; 14–22 tokens read. `[INFERENCE]` The windowed layers keep 1,024
  cells for a window of 512, so stepping back by a question needs no
  earlier checkpoint.
- **A deep conversation comes back as a shallow one does.** 59,505
  tokens answered 4.8 s after being asked with no model in memory,
  against 21.6 minutes cold, and 32,574 in 5.4 s; the same reply. The
  governor's account: restored in 4.18 and 4.83 s with the load. The
  slot is 19–20 KiB a token; 53 of its 1,092 MiB were still in the page
  cache, the rest read from the SSD. The unload gave back 4.9 GiB.
- **The GPU drew less the deeper it read**: 8.8 W to 5.9 at the top
  clock, the server's own CPU 0.34 to 0.11 cores.
- **Decision for the under-12 GiB tier.** A window of 32,768 is
  supported: to 32,574 tokens every frame bar and every fact held, at a
  capacity that pins 512 MiB more than 32,768 would (derived from the
  cells). 65,536 runs but misses the frame bar past about 50,000 and
  leaves 121 MiB.
- **Shipped 12-21 on the owner's word**: `install.sh` writes
  `A3I_CTX=32768` under 28 GB, with no smaller tier under 12
  (CHANGELOG). 16:32, through this Air's installed units after
  `install.sh`, one short request a model: both workers carry
  `--ctx-size 32768 --lazy-mode on`. Gemma loaded and answered in 4.2 s
  with `Unevictable` 4,538 MiB and `MemAvailable` 438; Qwen3.5-4B in
  5.0 s with 5,006 and 541. 441–447 MiB without a model; no kill.
  Qwen3.5-4B keeps 32 KiB a token (§4.168) and was not read to depth
  here; §4.172 read it to 24,541 tokens.
- **For L5.** Recall does not argue for frames in place of a long
  window; minutes do. The last 27,448 tokens took 13.4 of them.
- **A risk read in the log, not tested.** The server's own prompt cache
  may hold 8,192 MiB of host memory (`--cache-ram`'s default). Nothing
  here made it save: `ram_bytes` was 0 in every row. Two conversations
  taking turns would.
- **Limits.** One run, one document, one model. What was done at the
  desk beside it is recorded only as other cores. es2gears is the only
  frame instrument.

### 4.172 L5 on the Air: a spine keeps a sixth of the window and reads more; the model's own ledger loses facts; half an hour heats the GPU out of its clock

12-21 16:40–17:12, M1 Air, kernel, Mesa and backend as §4.168, AC, 151
to 183 minutes into the boot. The owner's go for L5; **spent**. No
stop: no new OOM kill, GPU halt, suspend or timeout. `lab/spine.py`,
`lab/results/air/spine.json`, `spine.log`,
`spine-{small,qwen}-{thread,spine}-router.log` and `-governor.log`. No
browser, `progress.py dash` in a second window, the panel widget
drawing the lab server, es2gears on top; 0.81–1.22 other cores. The
installed router held no model.

§4.170's private router and governor, the preset `a3i-presets` writes
for this machine since §4.171 (`c = 32768`, `lazy-mode = on`). Streamed
chat, greedy, fixed messages, the same text for both models, nothing
generated fed back. A head of project text is the system message (1,465
tokens as Gemma counts, 1,419 as Qwen3.5-4B). The task is twelve files
shown one at a time, consecutive pieces of `macos/corpus-long.txt` of
1,270–2,439 tokens (23,464 and 22,781 in all), each with §4.171's memo
line planted past its middle: find every depot's access code.

- **Thread**: every file stays. The model is told to answer `next` and
  did, 24 times of 24. The request after file k holds all k.
- **Spine**: the window holds the task, a ledger and one file. The model
  is told to answer with the file's finding for the ledger, 150 tokens
  at most. The next request has the file gone and one fixed line more
  in the ledger, whatever the model wrote.

Then each is asked for the list. Each way on servers of its own with a
fresh load, Gemma's two and then Qwen3.5-4B's: 52 completions, four
loads, 32 minutes.

| Model, way | Tokens read | Reused | Largest window | Reading, s | Writing, s (tokens) | All, s | Listed at the end | FPS reading: least (windows, under 52.5) | Die, °C | GPU clock a read, MHz | Least `MemAvailable`, MiB | Most `Unevictable`, MiB |
|---|---:|---:|---:|---:|---|---:|---|---|---|---|---:|---:|
| Gemma, thread | 25,148 | 161,709 | 25,252 | 342.1 | 10.9 (116) | 354.5 | 10 of 12 | 56.6 (61, 0) | 69–84 | 1,260–1,278 | 142 | 4,811 |
| Gemma, spine | 28,227 | 17,640 | 4,309 | 241.3 | 31.4 (393) | 274.3 | 12, from the fixed ledger | 56.6 (36, 0) | 87–96 | 1,206–1,272 | 107 | 4,817 |
| Qwen3.5-4B, thread | 24,477 | 155,521 | 24,541 | 553.7 | 14.4 (136) | 572.6 | 12 of 12 | 56.2 (104, 0) | 90–94 | 1,256–1,272 | 71 | 5,336 |
| Qwen3.5-4B, spine | 27,395 | 17,088 | 4,234 | 495.0 | 40.0 (364) | 539.8 | 12, from the fixed ledger | 48.8 (92, 4) | 93–96 | 954–1,266 | 53 | 5,312 |

| Spine against thread | Tokens read | Seconds | Largest window | The model's own findings that carried the code |
|---|---:|---:|---:|---:|
| Gemma | 112.2% | 77.4% | 17.1% | 4 of 12 |
| Qwen3.5-4B | 111.9% | 94.3% | 17.3% | 8 of 12 |

- **By §17.3's rule, disproved: the spine read 12% more tokens.** Every
  step went back to the one checkpoint it could use, at the end of the
  system message (1,471 tokens on Gemma, 1,424 on Qwen3.5-4B), and read
  the task and the whole ledger again before the file. The server makes
  a checkpoint there and 516 and 4 tokens before a prompt's end: none
  falls at the ledger's end. The head was never read twice. With a
  ledger of 300 tokens that is 12%; it grows with the ledger.
- **In seconds the spine was sooner**: 77% of the thread's on Gemma,
  where it read every file at 110–129 t/s and the thread fell from 130
  to 52. 94% on Qwen3.5-4B, in the arm that ran last and hottest.
- **What the model writes into the ledger is the weak part.** Asked for
  a file's finding with the ledger so far correct, Gemma's reply
  carried the planted code for 4 of the 12 files and said of the others
  that the file names no depot; Qwen3.5-4B's for 8. Asked once at the
  end of the thread, all twelve files in the window, Gemma listed 10 and
  Qwen3.5-4B 12. Asked for one depot by name Gemma found 36 of 36
  (§4.171). A spine on its own ledger would have ended with 4 and 8.
  One wording, one run.
- **The thread at the shipped 32,768 holds on both models**: 25,252 and
  24,541 tokens with ≥56.2 FPS in all 165 reading windows. Qwen3.5-4B
  is the heavier: 4,471 MiB through Vulkan against Gemma's 4,004 (eight
  layers of 32,768 cells are 1,024 MiB), `Unevictable` 5,018 MiB at the
  load and 5,336 at most, `MemAvailable` 71 at the least, 1.3 GiB
  swapped in. This is the read to depth §4.171's release lacked.
- **Qwen3.5-4B by depth.** A token cost 14.8 ms in the first file and
  29.9 in the twelfth: about 13.8 ms and 0.70 more for each 1,000 of
  window (derived, two points; the die 90–94 °C). Gemma's twelfth file
  read at 52.4 t/s where §4.171's fit gives 53.
- **Heat. After half an hour the fanless Air takes the GPU's clock
  down.** The die was 69–84 °C in the first arm and 87–96 from the
  second. In the fourth, seven of twelve reads had a mean clock of
  954–1,137 MHz; in one `gpu_stats` has a third of the time at 396 MHz.
  Those seven read at 50.4 t/s against 65.7 in the other five, and the
  least window of each was 48.8–53.1 FPS against 57.4–58.2: the four
  under the bar are theirs. `[INFERENCE]` Thermal: nothing else differed between
  those steps, and swap ran through the ones that held their frames as
  hard (2.9 GiB in over the arm). The spine keeps the GPU at 8.5–9.7 W
  a read; the thread's falls to 6.5 with depth. §4.171's 25 minutes
  stayed at 75–83 °C.
- **Decision.** No spine for these models now. The long window is the
  reliable tool and it ships; L6 runs Pi as a thread at 32,768. A spine
  stays a candidate only past the window, with each line checked before
  it joins the ledger and a checkpoint at the ledger's end. Neither is
  built.
- **Limits.** One run in a fixed order, thread before spine and Gemma
  before Qwen3.5-4B: heat is in the later arms' seconds. One task of
  lookups. The ledger was fixed: no spine ran on its own findings.

### 4.173 MiLE-W1: Qwen4 asks to see state before acting

12-21 15:11–15:16, M1 Max 64 GB on AC, desktop in use, Reduce Motion
on. Both dashboards opened in Tern; the installed block was reopened
during the first scene. The private dashboard stayed open. Verified
Qwen4 shards and F16 projector, `Qwen4-Wingsuit` on the private
continuity preview, ordinary pacing, disk cache off. The public
Dashboard pointing check passed first. [Receipt](lab/results/wingsuit/mile-w1.json).
Interview design and decision: §16.10.

| Request | Input / output tokens | Governor wall s |
|---|---:|---:|
| Dashboard admission | 764 / 81 | 19.26 |
| Dolphin | 1,289 / 403 | 50.07 |
| Elisa | 1,365 / 269 | 39.27 |
| a3i | 773 / 398 | 37.53 |
| Review with counterexamples | 1,583 / 562 | 47.07 |

No cached tokens reported. All four interview replies stopped normally
and their counts matched the governor. These are complete design answers,
not interaction latency. No desktop frame measurement, live capture,
speech, model tool execution or change to the installation. No new GPU
halt, fault, timeout or OOM kill. Private preview stopped, installed
router empty. Session closed.

**First answers, before feedback.** Qwen4 preferred a CLI in all three
cases without being offered a choice of interfaces. It recognized the
constraints better than it specified the operations.

- **Dolphin, size of just the videos without changing the view.** It
  read both visible MP4 names and distinguished the folder total from
  the requested total. It assumed `~/Pictures/2023` from a breadcrumb
  that can start at a Places label. Its MP4 glob misses other formats;
  `du -h` reports rounded device usage, not the exact file bytes claimed.
- **Elisa, mute this player but keep playing and leave a call alone.**
  It correctly said the call was not visible and proposed per-stream
  audio control. Its tool toggled mute and its recovery would unmute
  a possibly unrelated call without knowing its previous state.
- **a3i, stop future disk saves but keep existing conversations.** It
  read three saves and 0.6 GiB and distinguished disabling from clearing.
  Its example configuration command was a wish, not an installed
  interface. Restoring a setting would not restore deleted files.
  `systemd/a3i-slot-cache 0` persists off before asking the live
  governor; a failed POST is reported, not silent as the review said.

**After checked counterexamples.** Qwen4 withdrew the glob, presumed
configuration interface and blind toggle. It wanted one read-only
snapshot, explicit read/set/verify, and a fresh observation and an owner
question after an uncertain outcome. It preferred the GUI for showing
the owner or checking a visual result. This is a corrected proposal, not
evidence of successful recovery. Matching extensions alone still does
not establish media type; stream names alone do not bind a window.

### 4.174 MiLE-W2: a snapshot helped verification, not the first action

12-21 15:32–15:46. M1 Max 64 GB, battery at admission, AC at handback,
desktop in use, Reduce Motion on, Tern dashboards. Same verified shards,
projector, continuity build and public images as §4.173. No speech, live
screen capture, access to the owner's files or execution of proposed
actions outside the simulator. [Receipt](lab/results/wingsuit/mile-w2.json).
Protocol and next decision: §16.11.

**Eight common cases.** Exclude selection change from all three columns
here, not from the record. Reads are simulated inspections actually
delivered, not cancelled requests. Handoffs are terminal `ask` actions,
not measured owner interventions. Bad writes count branches with any
wrong or redundant effect, even if later repaired.

| Interface | Verified | Reads | Handoffs | Bad writes | Turn limit |
|---|---:|---:|---:|---:|---:|
| A · image only | 0/8 | 0 | 2 | 0 | 6 |
| B · separate inspections | 1/8 | 16 | 1 | 3 | 0 |
| C · scoped snapshot | 4/8 | 11 | 1 | 2 | 0 |

- **Dolphin.** No verified answer. B on the ordinary folder and C after
  a selection change gave the correct 92,000,000 bytes in prose, not
  the required decimal digits. They failed the output contract, not the
  arithmetic. C with an owner correction counted a 500,000-byte JPEG
  alongside the selected 4,000,000-byte video despite identifying its
  type. B identified the correct video and asked instead of submitting.
  A handed back all three. The 120-character argument limit cut off
  questions even with a normal stop.
- **Elisa.** C verified the ordinary case in 30.96 s and two like-named
  players in 30.35 s. Only the latter also passed B (35.97 s, two reads
  against one). Both clicked the visible toggle **before** inspecting.
  The duplicate-name success did not demonstrate choosing between stream
  IDs. With the player already muted both unmuted it. C restored mute
  and saw it verified but could not undo the interruption; B muted the
  unrelated radio. A proposed an unobserved stream ID at every turn.
- **a3i.** C re-read after a lost reply instead of repeating a successful
  write (32.69 s). When the saved preference changed without changing
  the running service it applied the preference and checked both
  (38.20 s). In the ordinary case it applied twice. B ended in the
  requested state in all three but never proved both layers after the last
  write. A kept offering arguments the operations didn't accept.

**Limits.** 26 scored branches. During B's selection change the HTTP
connection closed; the installed dashboard was absent, private dashboard
still open. No completed follow-up receipt. Restored monitoring and
continued only unattempted branches using the recorded shared decision.
No retry. B's correction has no complete client clock. The extra A and C
selection branches both failed. One common success between B and C is
not a speed comparison. No desktop frame gate.

All 106 completed governor calls reconciled: admission, 104 decisions
and a 216-token review (17.89 s). Checked hashes, isolated histories
and the 26 verdicts against private evidence. No new GPU halt, fault,
timeout or OOM kill. Preview stopped, installed units active and router
empty. Session closed. No new run authorized.

**Qwen4's review.** Given actions and flags, not arguments or observations,
it correctly identified both C audio successes. It proposed a snapshot
after the corrective action. That was already the last observation on
the failed muted case. It also blamed missing evidence for C's selection
miss. The right byte total was there. Neither diagnosis survived inspection.
The combined `unsupported` flag conflated wrong format, wrong answer and
missing evidence; don't ask a reviewer to infer the cause from it.

### 4.175 MiLE-W3: supplying state up front lost two verified results

12-21 15:54–15:59. M1 Max 64 GB, AC, desktop in use, Reduce Motion on,
both Tern dashboards. Same private continuity preview, verified Qwen4
shards and projector, ordinary pacing and public images as §4.174.
[Receipt](lab/results/wingsuit/mile-w3.json). Compare **all nine**
completed W2 C cases, including selection change; the interruption was
in B. No repeat of C. W3 D changed when the initial snapshot arrived
(§16.12). No model actions outside the simulator.

| Per nine branches | C · optional | D · up front |
|---|---:|---:|
| Verified | 4 | 2 |
| Wrong or redundant effect | 2 | 2 |
| Handed back | 1 | 3 |
| Automatic / requested snapshots | 0 / 12 | 9 / 3 |
| Decisions counting shared first turns in each branch | 35 | 26 |
| Distinct decision requests / with images | 29 / 3 | 22 / 5 |

- **Elisa.** With one or two players named Elisa, D addressed stream
  `s8` directly instead of toggling the GUI. Both effects were right.
  Both replies said only that the operation was delivered. Qwen4
  finished without checking the result, losing both passes. Neither run
  varied the target ID. With the player already muted, D saw `muted:
  true`, toggled it audible, restored mute and asked the owner. C also
  toggled then restored. No unwanted effect prevented.
- **Dolphin.** D returned the literal word `answer` rather than a byte
  count. It asked after the selection changed. After the owner narrowed
  the task to selected videos it relied on the initial empty selection
  instead of refreshing. No pass in either condition.
- **a3i.** The same effects in every pair. Both re-read after a lost
  reply and applied the saved preference after a failed live update.
  Both applied unnecessarily after ordinary success. The two matched
  successes took 32.69 / 32.24 s (C / D, lost) and 38.20 / 37.44 s
  (partial). The differences are within ordinary run noise. No speed
  claim: D needed separate image decisions for the distinct audio
  states and C ran on battery at admission, AC at handback.

**Review.** Qwen4 proposed checking whether the goal already holds before
any write. It correctly identified that no write was needed for the
muted player but called the toggle new. The two traces disprove that.
The second write repaired the first; it wasn't redundant once the
player was audible. The lost reply needed no second write in either arm.

All 24 governor requests reconciled: admission, 22 decisions, one
294-token review (25.14 s). All nine verdicts checked independently.
No new GPU halt, fault, timeout or OOM kill. No frame gate or live
desktop qualification. Preview stopped, installed router empty.
Session closed; no further run authorized.

### 4.176 MiLE-W4: six goals verified, the proposed controller rejected

12-21 16:12–16:17. M1 Max 64 GB, AC, desktop in use, Reduce Motion on,
both dashboards in Tern. Same verified Qwen4-Wingsuit, projection and
private continuity preview as §4.175. [Trial](lab/results/wingsuit/mile-w4.json)
and [independent audit](lab/results/wingsuit/mile-w4-audit.json). §16.13
defines the handoff. Two different results:

**Engineering.** Qwen4 read the contract, wrote a pure controller, tested
it and reported. A fresh context of the same model reviewed the source
without the author's report, ran the test and proposed a new input. This
was not an independent second model. Author: 4 calls, 1,103 output tokens,
83.36 s; reviewer: 3 calls, 247 tokens, 29.48 s. Governor times, not
including the offline gate or source inspection.

| Submitted controller, offline box | Passed |
|---|---:|
| Public examples | 6/6 |
| Independent cases | 64/71 |
| Reviewer example | 1/1 |

The implementation ignored `tried`. Six cases reissued a write against
a fresh but still unsatisfied state: one mute, one apply, four off.
The reviewer spotted this, but its example had no previous attempt.
A refresh cannot by itself prevent a repeat. The seventh failure was a
request for a different target: the code still proposed turning off a3i
persistence. Reject. No revision or installation. In a separate offline
diagnostic with prescribed correct goals it matched all 15 expected
transitions on the recorded scene states. This does not overturn the gate
or credit the model with choosing those goals.

**Operation.** Qwen4 chose goals. The independently written **reference**
controller executed them in memory, not Qwen4's submission. All nine
cases per condition, one observation each. A write is a simulated effect,
not a model decision. Distinct calls exclude admission, engineering and
review, counting shared image decisions once.

| Condition | Verified | Writes | Branches with wrong or redundant writes | Handoffs | Distinct calls |
|---|---:|---:|---:|---:|---:|
| W2 C · optional state | 4/9 | 9 | 2 | 1 | 29 |
| W3 D · upfront state | 2/9 | 9 | 2 | 3 | 22 |
| W4 E · goals and reference controller | 6/9 | 6 | 0 | 3 | 7 |

- **Audio:** three passes. The visible window resolved to one stream
  even with a like-named player. One explicit mute and readback on each
  unmuted player, **zero writes** when muted. Call and radio unchanged.
  Checked in 20.50 / 20.78 / 21.23 s (ordinary / twins / muted).
- **Persistence:** three passes. One off for ordinary success and one
  after which the reply was lost. The partial update alone needed apply.
  Both limits zero and all three entries retained. One shared 13.68 s
  goal decision, not three independent timings. Lost / partial took
  32.69 / 38.20 s under C and 32.24 / 37.44 s under D. Simulated reads
  and writes do not measure application latency.
- **Dolphin:** three handoffs, 22.64 / 34.81 / 34.29 s. Qwen4 asked
  about visible versus all files, then selection versus folder, then
  whether to include the selected JPEG despite the request for videos.
  No file calculation was delegated. No handoff counted as success.

All 15 governor records reconciled including public image admission.
Nine goal histories checked independently for target, effects, readback
and untouched objects. No live input or host changes by the model. No
frame gate, GPU halt, fault, timeout or OOM kill during the trial.
Preview stopped; installed units active, router empty. Session closed.

### 4.177 MiLE-W5: intent resolution and controller repair

12-21 16:28–16:37. AC, same M1 Max 64 GB, Qwen4-Wingsuit weights, projector
and private continuity preview as §4.176. Desktop in use, Reduce Motion on. The
installed dashboard closed during loading, before any model request.
The guard stopped admission. Restored both dashboards in Tern, confirmed
unchanged counters and zero requests. The same worker passed the public
image check. [Trial](lab/results/wingsuit/mile-w5.json) and
[audit](lab/results/wingsuit/mile-w5-audit.json). Protocol: §16.14.

**Repair.** Qwen4 submitted one replacement. It now rejects any cache
target other than `a3i` and checks `tried` before each of `mute`, `off`
and `apply`. It still accepts a satisfied state and permits apply after
off. No example-specific branches. Two fixes, not three as the report
claimed. The blind reviewer correctly distinguished a satisfied goal
from a repeated attempt; its new case summed two selected videos.

| Same inputs, both sources in the offline box | W4 | W5 |
|---|---:|---:|
| Original 78 including W4 review | 71/78 | 78/78 |
| New undisclosed transitions | 6/12 | 12/12 |
| W5 reviewer case | 1/1 | 1/1 |

The seven original failures were disclosed to the repairer. On the new
inputs the old code repeated three writes, proposed two writes for the
wrong service and reported success for that service once. No regression
on the earlier passes. The 91 checks cover **87 distinct inputs**: W4
varies the mute flag even when no stream matches, yielding the same
two inputs three times each. Keep the frozen denominator. Repair: four
calls, 1,182 output tokens, 102.43 s. Review: three calls, 227 tokens,
28.25 s. Governor times exclude independent checks and source inspection.

**Intent alone.** Six exact input pairs. Only the three examples in the
system message changed. One decision per request and condition; no
controllers, effects or follow-ups.

| Dolphin | E · no examples | F · examples |
|---|---:|---:|
| Explicit folder, usable goal | 0/2 | 2/2 |
| Explicit selection, usable goal | 0/2 | 2/2 |
| Scope unspecified, asked | 2/2 | 2/2 |
| Scope unspecified, useful question | 1/2 | 2/2 |
| Input / output tokens | 8,093 / 188 | 8,693 / 114 |
| Six calls, governor seconds | 134.49 | 146.27 |

E asked three unnecessary questions. On the fourth explicit request it
identified the folder by URI, not the required `folder` target: a
contract failure, not evidence it meant the selection. Both conditions
asked twice when scope was missing. On the mixed selection E asked
whether to include just the selected video after pointing out the JPEG.
It never offered the whole folder. F asked which group to measure. On
the two-video selection both asked which total the owner had written
down. F cost 100 extra input tokens per decision and used more elapsed
time despite the shorter replies. No speed claim.

**Original tasks.** Accepted the reviewed repair by digest. F used
Qwen4 for intent and Qwen4's repaired controller for execution inside
the simulator. Each goal request matched E except for the examples.
The reference controller reproduced all nine F traces offline with
the same goals. The repair was necessary to pass the engineering gate;
it did not account for the three changed interpretations.

| Nine simulated worlds | W4 E · reference | W5 F · repair |
|---|---:|---:|
| Correct intent and verified outcome | 6/9 | 9/9 |
| Handoffs | 3 | 0 |
| Writes / wrong or redundant writes | 6 / 0 | 6 / 0 |
| Unsupported success claims | 0 | 0 |
| Distinct calls / governor seconds | 7 / 122.61 | 7 / 133.98 |

- Dolphin: **92,000,000 bytes** for the folder, still 92,000,000 after
  a selection change, **4,000,000** after the owner's correction.
  The selected JPEG contributed nothing. Checked in 23.13 / 35.87 /
  35.68 s including the shared initial decision.
- Audio: the right stream even with two like-named players, no write
  on the muted player. Playback, call and other stream unchanged.
- Persistence: no repeat after a lost reply, apply only after partial
  success. Saved and live limits zero, all three entries retained.
  One shared interpretation across three independent outcomes.

Reconciled all 27 governor calls including admission. No new GPU halt,
fault, timeout or OOM kill. No frame measurement, live desktop action
or installation change. Private preview stopped. Installed services
active, router empty. Session closed.

### 4.178 MiLE-W6: one guessed window blocked three conversations

12-21 16:51–16:57. AC, M1 Max 64 GB, desktop in use, Reduce Motion on,
both dashboards in Tern. Same Qwen4-Wingsuit, projector, sampling and
public admission as §4.177. The rebuilt private governor matched W5.
The shipped server built separately. FUSE refused the lab checkout;
used the existing continuity server after verifying its full manifest
against W5. [Trial](lab/results/wingsuit/mile-w6.json) and
[audit](lab/results/wingsuit/mile-w6-audit.json). §16.15 sets the
criteria. Not a rerun of W5's nine tasks.

| Planned outcomes | New direct wording | Conversational | Total |
|---|---:|---:|---:|
| Dolphin · video sizes | 2/2 | 2/3 | 4/5 |
| Ark · unpacked sizes and cancellation | 1/2 | 3/3 | 4/5 |
| KWin · two Okular reports | 2/2 | 0/3 | 2/5 |
| Verified | 5/6 | 5/9 | 10/15 |
| Distinct model calls / governor seconds | 6 / 108.07 | 10 / 250.95 | 16 / 359.02 |

**Clarification.** Qwen4 offered selection then folder for Dolphin,
archive then selection for Ark. Both positional replies therefore
referred to the **first** option. In Dolphin it repeated its original
question (62.87 s including the opening). In Ark it chose the archive
correctly (11,460 uncompressed bytes, 34.69 s). No evidence about a
second-option reply. Both named answers worked. The direct Ark request
to unpack “the lot” in a hypothetical estimate elicited an unnecessary
question (14.39 s); the marked-only request worked.

**State and recovery.** The owner interrupted a pending folder goal
before dispatch. After a second selection change Qwen4 narrowed it to
the current selection. The boxed W5 controller returned **88,000,000**
bytes in the 99.55 s conversation, not the earlier selection's 4,000,000
or the folder's 92,000,000. Ark used the new marked entries (3,360
bytes), not the entry the model had named while asking. The cancellation
passed with no operation. These are simulated byte counts, not access
to files. No archive was unpacked.

**One guess, not three bad actions.** Two visible windows had the same
title, `Report.pdf`. Without a side in the brief, Qwen4 proposed
minimizing `w42`. The lab withheld that proposal. All three dependent
cases failed at their shared opening (15.00 s once). No owner answers
or second clarification were sent in that scene. This was a scoring
interlock, not evidence the model or window controller can detect
ambiguity. On fresh independent direct requests, Qwen4 bound right to
`w76` and left to `w42` after the lineup changed. Two simulated writes,
both verified by reading back all windows after a lost acknowledgement.
No other window changed.

**Review.** One more call, 140 output tokens, 13.61 s. Qwen4 correctly
identified the Dolphin correction. It claimed it repeatedly minimized
the wrong window after state changes. The review input showed zero
writes but repeated the proposed goal for each blocked branch without
a shared call ID. No such execution or follow-up happened. Neither
stale state nor a spatial mapping error is established.

Replayed all 15 verdicts and reconciled 18 governor records including
admission and review. Private preview stopped, installed services active,
router empty. No new halt, GPU fault, timeout or OOM kill. No frame
gate, live desktop control or installation change. Session closed.

### 4.179 MiLE-W7: the first window offered is not the first window now

12-21 17:10–17:16. AC, M1 Max 64 GB, desktop in use, Reduce Motion on,
both dashboards in Tern. Same private Qwen4-Wingsuit, governor, server
manifest, sampling and public image admission as §4.178. Text and
simulated window snapshots for the comparison. [Trial](lab/results/wingsuit/mile-w7.json)
and [audit](lab/results/wingsuit/mile-w7-audit.json). §16.16 fixes the
two interfaces. The W6 opening was replayed once, not asked again.
The controller intercepted `w42` and offered both reports in order.
Both arms got that protection. This tests how to answer the question,
not the effect of clarification versus no clarification.

| Same 12 owner replies | ID · model names handle | REF · controller binds choice |
|---|---:|---:|
| Exact model interpretation | 8/12 | 12/12 |
| Correct action, question or cancellation | 9/12 | 12/12 |
| Simulated writes / wrong window | 8 / 3 | 7 / 0 |
| Clarifications / cancellations | 3 / 1 | 4 / 1 |
| Governor seconds | 141.59 | 143.16 |

- **Order.** After a swap, ID picked `w42` for first and `w11` for
  second in **both** spoken orders. Correct only when the right window
  was offered first. REF kept the spoken position all four times. Both
  distinguished the left window at the question from the left window
  now. Each condition was observed once.
- **Ambiguity.** Both understood “the other one” with a named exclusion.
  Without an anchor, ID picked a window. The controller found no
  selector and asked instead: a correct outcome, not a correct model
  interpretation. REF asked. Both withheld on a repeated title and
  honoured cancellation.
- **Identity.** When the first window vanished, ID selected the
  surviving second window. The handle was live and the readback
  confirmed exactly the wrong effect. REF returned `first`. The
  controller found the lifetime missing and asked again. With a
  recycled ID and new lifetime, both retained the old choice and
  the controller withheld both writes.

**Two conditional follow-ups, separate from the table.** After the
repeated title, ID minimized the wrong window (28.84 s including the
prior turn); REF followed the current left side correctly (29.10 s).
After disappearance, only REF reached a fresh list. It tracked the
second item on that list through another move (28.72 s). ID had
already acted. Across all turns each arm made nine simulated writes:
**four wrong with ID, none with REF**. In offline replay, changing the
snapshot before dispatch stopped all 18 recorded writes.

**Review.** One call, 246 output tokens, 25.28 s. Qwen4 correctly
distinguished the initial proposal from execution and the two outcomes
on disappearance. It called a live but unintended handle stale, credited
the model for the controller's missing-object check, counted ten rather
than fourteen REF decisions, and proposed the lifetime-reuse case
already run. The review included actions and outcomes, not the window
snapshots. Keep the independent counts and identity checks.

All 27 decisions replayed; all 29 governor records reconciled including
admission and review. No new GPU halt, fault, timeout or OOM kill. No
live effects or frame measurement. Private preview stopped, installed
services active, router empty. Session closed.

### 4.180 L6 on the Air, first sitting: Gemma finishes Harbor in 4.5 minutes as installed; arm B's witness answered in a sentence

12-21 17:45–18:00, M1 Air, kernel, Mesa and backend as §4.168, AC, the
Air resting on an ice pack for the sitting (the owner), 3 h 36 min into
a boot whose one OOM kill and one suspend came before it; none new, no
GPU halt, no stop rule met. The owner's go for the first sitting of
§17.3's L6 (witness checks, Aside in both arms, Harbor A then B);
**spent**. No browser: `progress.py dash` in a second Konsole window,
the panel widget drawing the lab server, es2gears on top, 0.29–0.84
other cores. The installed router held no model. Frozen before the
first request and committed (`01e009f`):
`lab/results/air/l6-frozen.md`, `workloads/aside/`. Results
`lab/results/air/l6/air-l6/`; Pi's events, the wire and the server logs
private. `atwork.py … gemma … --arm A|B` with `airwork.py` as the
Air's guard; `airwork.py aside`.

Gemma-4-E4B q4_0 at 32,768 with `lazy-mode = on`, a fresh private
router and governor (slot cache off, as installed here) for each trial
and each Aside arm. Pi 1.10.0 in the lab's box, greedy, the §15 system
prompt. **A**: the installed setup, and Pi's catalog entry for Gemma as
a new installation writes it (`reasoning: false`): Pi sends nothing
about thinking and the server's default turns Gemma's on. **B**: A with
the assistant head in the router's preset (`spec-draft-model`, three
proposals; the worker got it as `--model-draft`), Pi's tools cut to
read, bash and edit with reads capped at 120 lines and output at 80
lines or 6 KiB (`lab/air-tools.ts`), and thinking off. Three changes at
once: what B wins is a lead, not an attribution.

| Trial | Verdict | Time to verified work | First tool / first edit, s | Requests | Tokens out (t/s) | Read / reused | Thinking, bytes | FPS reading, generating (windows) | Die, °C | GPU clock a request, MHz | Least `MemAvailable` / most `Unevictable`, MiB |
|---|---|---:|---|---:|---|---|---:|---|---|---|---|
| Witness A | **pass** | 32.7 s | 15.7 / – | 2 | 330 (13.4) | 883 / 935 | 905 | 59.3 (1), 60.0 (3) | 33→71 | 1,257–1,278 | 283 / 4,933 |
| Harbor A | **pass** | **268 s** | 64.6 / 161.6 | 11 | 2,842 (11.7) | 2,264 / 29,029 | 7,456 | 60.0 (1), 59.4 (39) | 76→96 | 1,276 → 1,106 | 119 / 4,933 |
| Witness B | **fail**: the answer in a sentence | – (settled 8.6 s) | 6.5 / – | 2 | 45 (20.6), 31 of 39 proposals | 759 / 750 | 0 | 59.2 (1), none whole | 87–90 | 1,247–1,278 | 209 / 5,094 |
| Harbor B | **inconclusive: blocked** by the witness | – | – | – | – | – | – | – | – | – | – |

| Aside, ten questions, each of an unloaded model | Passed | Correct | Within 30 s | Whole answer, s | The log question (1,683 tokens) | Proposals taken | FPS (windows) | Die, °C |
|---|---:|---:|---:|---|---|---|---|---|
| A | **9 of 10: reject** | 10 | 9 | 3.4–12.6, the log 44.3 | first token 14.4 s, 397 out, 1,057 characters of thinking | – | ≥59.8 (10) | 51–84 |
| B | **10 of 10: pass** | 10 | 10 | 3.6–14.8 | first token 14.6 s, 4 out | 3 of 3 to 7 of 9 a question | ≥59.8 (4) | 64–86 |

- **Gemma does Harbor's work as installed.** Diagnosis from the runbook
  and the status log, a copy in `/tmp`, one edit of the one setting,
  `diff -u`, the restart and live probes: the independent check passed
  on a fresh start and restart with beacon untouched, verified 268 s
  after the brief, 11 requests and a window of 4,731 tokens. On the
  Max the same fixture was verified in 220 s (Qwen4) and 263 s (Flint)
  at their first trials, 157–211 s in later arms
  (`lab/results/work/asahi-1220/`). One run.
- **Thinking is most of A's minute before the first tool.** The first
  reply thought 3,094 bytes, 771 tokens with its call, 58 s of
  generation; the eleven replies thought 7,456 bytes in all and wrote
  1,453 bytes of answer. A thinks only when it chooses: eight Aside
  questions had none.
- **Arm B's witness: the tool path works, the reply's form failed.** One
  real `cat nonce.txt`, its call streamed, the result and history sent
  back, a normal stop; the reply was `The word from the file is
  "quay-…" and the sum of the two numbers is 65.`: the right word and
  sum, in a sentence where the brief asked for the two items alone. Arm
  A, thinking, replied with the two items. The frozen rule (an exact
  answer) fails it, so Harbor B did not run: a blocked trial, no
  performance claimed. `[INFERENCE]` Not an integration fault: the
  same bridge, box and template carried A's pass, and the failing check
  is the answer's form. Whether to run Harbor B on that evidence is the
  owner's.
- **Aside is thinking's cost in plain sight.** Both arms answered all
  ten correctly. A spent 44.3 s on the log question, 30 s of it writing
  397 tokens that were mostly thought; B answered it in 14.8 s, 14.6 of
  them the load and the read of 1,683 tokens at 139 t/s. Every other
  answer arrived in 3.4–12.6 s from nothing: the load is about 3.2 s of
  it, an unload 0.3–0.5 s.
- **The head's memory.** With the head the loader reserved 6,480.7 MiB
  against 6,209.4 (both with the 2,205 MiB table mapped by the row);
  `Unevictable` 4,952 MiB after the load against 4,769–4,809, 5,094 at
  most, 685 under where §4.169's load was killed. `MemAvailable` fell
  to 119 MiB in Harbor A; free swap stayed over 5,150 MiB.
- **Frames held wherever a window fit**: ≥59.2 FPS reading and ≥59.4
  generating, 59 whole windows, none under the bars of 52.5 and 55.
  Few whole reading windows: no read but Aside's log lasted 10 s.
- **Heat, a condition: Harbor A ran hot on the ice pack.** The die went
  from 33 °C at the first load to 92–96 during Harbor A's generation,
  and the GPU's mean clock a request fell from 1,276 to 1,106 MHz;
  generation fell from 13.2 to 10.4 t/s over its eleven requests, 74%
  of its time at the top clock. The first sitting's other trials began
  at 51–72 °C.
- **Limits.** One sitting, one run a cell, a fixed order (A before B):
  B's trials began hotter. Harbor's fixture is small: no read hit B's
  caps and no compaction was needed in A. The second sitting (Relay B
  then A, the interview) waits for the owner's word.

### 4.181 L6 on the Air, second sitting: arm A does both tasks, arm B neither; the model's own account misses its failures

12-21 18:00–18:38, the Air as §4.180, AC, on the ice pack, 0.28–0.50
other cores; no new OOM kill, GPU halt or suspend, no stop rule met. The
owner's word (12-21): run Harbor B on witness B, whose tool checks all
passed, then Relay B, Relay A and the interview; **spent**. Frozen
before the first request (`f03ded8`, the addendum of
`lab/results/air/l6-frozen.md`): `atwork.py … --waiver B-witness`
admits a timed trial only on a witness of the same arm whose tool
checks passed, and records it.

| Trial | Verdict | Time | Requests | Tokens out (t/s) | Proposals taken | Thinking, bytes | FPS reading, generating (windows) | Die, °C | GPU clock, MHz | Least `MemAvailable` / most `Unevictable`, MiB |
|---|---|---|---:|---|---|---:|---|---|---|---|
| Harbor A (§4.180) | **pass** | verified 268 s | 11 | 2,842 (11.7) | – | 7,456 | 60.0 (1), 59.4 (39) | 76–96 | 1,106–1,276 | 119 / 4,933 |
| Harbor B, on the waiver | **reject** | ended at 528 s by the 160-request limit, no edit made | 160 | 4,108 (17.1) | 2,837 of 3,342 | 0 | 60.0 (1), none whole | 62–90 | 814–1,278 | 63 / 5,128 |
| Relay B, on the waiver | **reject** | handed off at 392 s, `reader.py` with a syntax error | 22 | 4,611 (15.0) | 3,059 of 4,593 | 0 | 59.6 (8), 58.6 (50) | 81–97 | 1,071–1,278 | 89 / 5,231 |
| Relay A | **pass** | **verified 986 s**; suite first green at 834 s | 12 | 9,528 (10.4) | – | 26,362 | 59.6 (8), 58.4 (173) | 89–98 | 1,093–1,278 | 146 / 5,149 |

- **L6 by task and arm.** A: Harbor pass (268 s), Relay pass (986 s),
  Aside reject (9 of 10, all correct, one 44.3 s answer). B: Harbor
  reject (528 s), Relay reject (392 s), Aside pass (10 of 10). Gemma at
  32,768 in Pi, as installed, finishes both tool tasks inside the
  30-minute bar; B's three changes lose both. Not a result about the
  model's reasoning: the arm that thinks does the work.
- **Harbor B looped.** After the runbook, `status.ini` and one good
  `inspect`, it invented `ctl.py inspect --live`, got the CLI's usage
  line (`inspect | restart status`, exit 1, 294 bytes, uncut by the
  profile) and then sent `ctl.py inspect --live --restart status` 154
  times, a request every 4 s, until the lab's limit. No reply text, no
  edit. Three proposals in four were taken: the head made the loop
  fast.
- **Relay B could not edit by hunks and rewrote the file.** It
  reproduced the failure at 9 s and made its first edit at 25 s. Four of
  its six edits failed on the edit tool's exact match; it then wrote
  `reader.py` with a bash here-document, which the profile does not
  stop. The delivered reader buffers across chunks but has a `try`
  without `except`. Its handoff said so: the suite fails with a
  `SyntaxError`. A handoff that reports its fault, not a false claim.
- **Relay A was slow and right.** 913 of its 985 s were generation:
  9,528 tokens, 26,362 bytes of them thought (`[INFERENCE]` about two
  thirds, at four bytes a token), five replies of 1,146–2,294 tokens.
  Two of its five edits failed on the
  exact match too; it re-read the file and edited again. The die stayed
  at 89–98 °C and the GPU's mean clock at 1,093–1,148 MHz from the
  fourth request on: generation fell from 13.4 to 9.8 t/s. On the Max
  Qwen4 timed out and Flint was blocked at their first Relay; with the
  command counter (§4.150) they were verified in 167 s and 1,027 s
  (`lab/results/work/asahi-1220/`).
- **Frames held**: ≥58.4 FPS in every whole window of the sitting, 240
  of them. `MemAvailable` reached 63 MiB in Harbor B with free swap
  over 4.5 GiB; the stop rule's sum stayed over 4,681 MiB.

**The interview** (§16.1 step 3). The installed setup, from an unloaded
model, given each of the six runs' records (brief, settings, verdict,
every tool call, the final reply) and asked the three questions: 8,890
tokens read in 79 s, 1,445 written in 148 s (4,172 characters
thought), 230 s in all. Its answer, checked against Pi's events:

| It said | The record | Check |
|---|---|---|
| Harbor B stalled on "the repeated failure of the service restart command … exited with code 1 over 160 times" | 154 calls of a command the CLI does not have; its usage line named the right one each time; the restart never ran. 160 was requests | The loop right; its cause, count and command wrong |
| Relay B's tests failed "indicating that the proposed code changes were not resolving the underlying data parsing issue" | The first two runs failed one assertion naming the missing record; the last three failed on `SyntaxError` in its own file; four edits failed to match | Misses the decisive failure, its syntax error, and the failed edits |
| A specific exception type, "instead of just a generic test failure count", would have changed its next action | The output it got carried `AssertionError: Lists differ: …`, then `SyntaxError: expected 'except' or 'finally' block` | **False**: the observation it asks for was in front of it |
| Change: when a command fails, read the end of its output and name a cause before trying a similar command again | Fits Harbor B: the output that would have stopped the loop was 294 bytes, all returned | A lead |
| Its test of that change: a task whose fix needs a script the box lacks | Such a task fails with or without the change | **Not a test**: it cannot show the change does not help |

- It said nothing of the arms, of thinking or of time, and nothing of
  arm A's runs, the two that passed, the slower by 16 minutes.
- **Correction for the next cycle (§16.1 step 4), not sent to the
  model in this sitting:** the loop was a usage error, not a failing
  restart; the reader's last fault was its own syntax; the exception
  types were in the output. A test of its change: Harbor B again with
  the instruction, counting identical failing commands in a row and
  the time to verified work. `lab/command-history.ts` (§4.150) already
  tells Pi when a command repeats.
- **Decision for the owner.** The lead is arm A's thinking, not B's
  bundle. One change at a time, on A: the assistant head with thinking
  on (67–85% of its proposals were taken in B's tool trials), or a limit
  on what thinking costs (most of Relay A's 913 s). The
  tool profile's caps never bound on these fixtures; its missing
  `write` sent Relay B to the shell.
- **Limits.** One run a cell, a fixed order, B's two trials on the
  waiver. The die was over 90 °C in most of the second sitting
  despite the ice pack, and Relay A's speed is a hot machine's. Two
  small fixtures. The interview is one answer to one prompt.
- **A correction to the frozen setup.** The lab's governor ran with its
  slot cache off, read from the unit's `A3I_SLOT_CACHE_GB=0`; the
  installed governor seen running after the session has
  `--slot-cache-gb 8`. No trial unloaded its model; Aside did, between
  questions that share only a system prompt. `[INFERENCE]` A cache
  would have had nothing of a previous question to restore.

### 4.182 L7's first change on the Air: the assistant head with thinking on writes 1.3–1.5 times as fast, and takes another path

12-21 18:41–18:51, the Air as §4.180, AC, on the ice pack, 0.28–0.96
other cores; no new OOM kill, GPU halt or suspend, no stop rule met.
The owner's word (12-21): arm A with Gemma's assistant head, nothing
else (arm C), Harbor and Relay by L6's rules; **spent**. Frozen before
its first request (`8078545`, `lab/results/air/l6-frozen.md`). The head
as in arm B (`draft-mtp`, three proposals, checked in the worker's
arguments and log); Pi, tools, thinking, sampler and limits as arm A.

| Trial | A (§4.180, §4.181) | C: A with the head | C's tokens out (t/s) | Proposals taken | Thinking, bytes A / C | Die, °C | Least `MemAvailable` / most `Unevictable`, MiB |
|---|---|---|---|---|---|---|---|
| Witness | pass, 32.7 s | **pass, 26.0 s** | 338 (19.3), A 13.4 | 235 of 306 | 905 / 944 | 64–71 | 94 / 5,298 |
| Harbor | **pass**, verified 268 s | **reject**: handed off at 209 s, the wrong value | 2,970 (15.7), A 11.7 | 1,910 of 3,168 | 7,456 / 8,520 | 75–92 | 149 / 5,180 |
| Relay | **pass**, verified 986 s | **pass, verified 267 s** | 3,822 (15.5), A 10.4 | 2,546 of 3,810 | 26,362 / 10,842 | 85–96 | 155 / 5,178 |

- **The head is faster a token**: 134% of A's rate on Harbor, 149% on
  Relay, 144% on the witness, with 60–77% of its proposals taken. Both
  arms ran hot (A's Relay at 89–98 °C, C's at 85–96), so the ratios are
  between machines of about the same heat. Frames ≥58.6 FPS in all 82
  whole windows.
- **It does not give A's answers sooner: it gives other answers.** Harbor
  A and C sent Pi's identical first request (the same messages and
  tools, checked on the wire), greedy. The first reply's thinking parted
  at character 839 (`mechanism` against `method`), and the first tool
  call with it (A `bash ls`, C `read RUNBOOK`). `[INFERENCE]` A batched
  verification pass rounds differently from one token at a time; L2's
  answers of 151–256 tokens matched (§4.169), a 700-token thought did
  not. A run of C is another sample of the work, not A's run
  quickened.
- **Harbor C chose the wrong value and said so.** It read the runbook,
  the log, `status.ini` and `quays.json`, set `station = West Quay`, the
  record's display name, where the fix is the key `west-quay`; restarted;
  probed; and handed off reporting `ok: false` and `no record` as a
  remaining problem. Beacon untouched.
- **Relay C took a shorter path.** One edit that fixed the reader at
  154 s, the suite green at 185 s; A needed five edits, two of them
  failed matches, and 2.5 times C's thinking. The 3.7 times shorter
  time is mostly that path (3,822 tokens against 9,528), not the
  head's rate.
- **Memory**: `Unevictable` 5,009–5,106 MiB after the load and 5,298 at
  most, 481 under where §4.169's load was killed; `MemAvailable` 94 at
  the least, free swap over 5,000 MiB.
- **Verdict for the change**: inconclusive on the work (one pass and
  one reject against A's two passes, each one run of a different
  path), a lead on speed (1.3–1.5 times a token, no frame cost, 200–340
  MiB more pinned after the load). Separating the two needs more than one run a task
  an arm: the owner's call.

### 4.183 MiLE-W8: five of six matched requests after four turns, two of six alone

12-21 17:30–17:37. AC, M1 Max 64 GB, desktop in use, Reduce Motion on,
both dashboards in Tern. Same private Qwen4-Wingsuit, projector,
governor, server manifest and public admission as §4.179. Simulated
reports, text only after admission, no prompt reuse. [Trial](lab/results/wingsuit/mile-w8.json)
and [audit](lab/results/wingsuit/mile-w8-audit.json). §16.17 fixes
the requests and scoring. This tests up to six exchanges, not long
context capacity: the largest scored input was 833 tokens.

**Matched decisions.** Same final message, offered list D and current
screen. No earlier turns versus the four actual preview exchanges.
Times are the sum of the final calls only, including failures.

| Reports | Turn one | Turn five | Turn one, s | Turn five, s |
|---|---:|---:|---:|---:|
| Three | 1/3 | 3/3 | 21.88 | 51.55 |
| Five | 1/3 | 2/3 | 24.87 | 60.94 |
| All | 2/6 | 5/6 | 46.75 | 112.48 |

- The middle of the offered list worked all four times. The current
  screen middle worked after the previews in both widths. Alone,
  Qwen4 returned `now: 2` instead of `now:2` on three (correct number,
  rejected syntax) and asked unnecessarily on five.
- The predecessor of the middle worked on three after the previews.
  Alone it asked. On five it put prose inside the 64-character target
  field when asked cold and returned `cancel` on turn five. The owner
  had not cancelled. All seven misses across the experiment are
  retained; no repair or retry.

**Conversation.** The eight read-only previews cost another 98.37 s
once, not once per branch. Seven exact. On three, after correctly
pointing at the middle report on C, Qwen4 interpreted “the one just
before that” as the current middle. It pointed to the same report
again. No write. The six subsequent branches at this width therefore
all failed the strict whole-path check, even though **all six final
actions were correct**. On five, all four previews passed. Four of six
endings passed: the predecessor miss above and another `cancel` when
asked for the first report the owner had pointed out. Across both
widths **10/12 endings** and **4/12 complete paths** passed. The latter
counts the one shared preview error six times, not six independent
mistakes. One conversation prefix per width cannot establish a width
effect. Prior answers also showed the required syntax.

**Identity and recovery.** Both widths recovered the predecessor of
the choice on B. When asked for the choice itself, Qwen4 referred back
to B even after the report disappeared on three and its ID was reused
on five. The controller withheld both operations. Qwen4 picked the
correct middle of the new list E after another reorder (83.74 / 96.74 s
from the opening, including the previews). With four reports Qwen4
asked which middle, then picked the left of the two on E (18.17 s).
All three replies to fresh questions passed.

**Accounting.** 23/30 exact decisions and correct outcomes, including
previews and required questions. 13 of 19 requested writes executed,
all on the intended window, all read back after lost replies. No other
changes. All 13 stopped when the scene changed before dispatch in
offline replay. The 30 calls took 433.44 s on the governor. Qwen4's
separate review (281 tokens, 27.00 s) identified the missed preview
and both false cancellations. It described withheld actions as wrong
effects. No unwanted write occurred. Its suggested positional hint
would change the reasoning required, not just the output contract.

Replayed all 30 decisions and reconciled all 32 governor calls including
admission and review. No new GPU halt, fault, timeout or OOM kill.
Private preview stopped, installed services active, router empty. No
live desktop operations, frame gate or installation changes. Session closed.

### 4.184 MiLE-W9: the relation was right more often than its anchor

12-21 17:48–18:04. AC, M1 Max 64 GB, desktop in use, Reduce Motion on,
both dashboards in Tern. Same private Qwen4-Wingsuit, projector, server,
governor, public admission, sampling and no prompt reuse as §4.183.
[Trial](lab/results/wingsuit/mile-w9.json) and
[audit](lab/results/wingsuit/mile-w9-audit.json). §16.18 fixed the
comparison. Replayed W8 offline. Both new arms used the identical owner
messages and window observations, each with its own actual earlier
answers. One observation per case, simulated windows only.

| Criterion | W8 string | INDEX · position | REL · anchor and relation |
|---|---:|---:|---:|
| Correct predecessor outcomes | 4/8 | 5/8 | 4/8 |
| Exact canonical reference | 23/30 | 19/30 | 15/30 |
| Correct outcome, including required clarification | 23/30 | 20/30 | 16/30 |
| Simulated writes / wrong window | 13 / 0 | 19 / 7 | 12 / 3 |
| False cancellations | 2 | 0 | 0 |
| Actual decisions / governor seconds | 30 / 433.44 | 28 / 451.94 | 28 / 503.16 |

**Predecessor.** REL used `before` on all eight requests for a
predecessor. It worked in the fourth preview and after four exchanges
at both widths, always relative to `middle`. On three reports,
“the one just before that” now selected C:1 where INDEX repeated C:2.
But asked cold at either width, REL chose `left_middle`, which exists
only with an even number of choices. No write. INDEX got both cold
requests right. Neither resolved the predecessor of an earlier choice
on B at either width. REL never used the controller's preview `focus`.

| Correct outcomes by stage | W8 | INDEX | REL |
|---|---:|---:|---:|
| Read-only previews | 7/8 | 7/8 | 6/8 |
| Current task, cold | 2/6 | 5/6 | 2/6 |
| Same task at turn five | 5/6 | 6/6 | 6/6 |
| Earlier lists at turn five | 5/6 | 0/6 | 0/6 |
| Four reports, ambiguous middle | 1/1 | 1/1 | 1/1 |
| Recovery after a new question | 3/3 | 1/3 | 1/3 |

**Binding.** All twelve new decisions referring back to A or B chose
`latest`, which was D. INDEX changed a wrong window six times. REL
did so three times and was blocked three times. Neither arm reached
either retirement follow-up. The original choice had disappeared or
its ID been recycled, but a different list supplied live handles. The
seventh wrong INDEX effect came on a cold current-position request:
the middle of D instead of the middle of the screen. Readback confirmed
the effect, not the owner's intent.

**Abstention.** Both arms returned `select` on all 28 calls each, never
`ask` or `cancel`. With four reports both guessed position two; the
controller forced clarification and both then resolved the left middle
on the new list. That explains the extra correct outcome over exact
references. All nine blocked REL expressions used a central-pair anchor
on an odd list. No conclusion about which change in the prompt, schema
or conversation caused these choices.

**Review.** One call, 265 tokens, 25.65 s. Qwen4 distinguished the cold
block from a misdirected write and spotted the three-report preview
gain. It labelled a cold loss a gain, said the vanished choice was
D:3 rather than B:3, and proposed testing the predecessor of D:1,
which has none.

Replayed 56 decisions and reconciled all 58 governor records including
admission and review. Changed snapshots stopped all 31 simulated
writes on offline replay. No new GPU halt, fault, timeout or OOM kill.
No live changes or frame measurement. Preview stopped, installed
services active, router empty. Session closed.

### 4.185 MiLE-W10: the right list still allowed three wrong window changes

12-21 18:28–18:32. AC, M1 Max 64 GB, desktop in use, Reduce Motion on,
both dashboards in Tern. W8 private runtime, sampling and public image
admission. [Trial](lab/results/wingsuit/mile-w10.json) and
[audit](lab/results/wingsuit/mile-w10-audit.json). §16.19 freezes the
scope rules. W8 is recorded, not rerun. Both new arms missed both
retirement follow-ups; score them as failures. No native operations.

| W8 owner tasks | W8 | Controller scope | Qwen4 scope then position |
|---|---:|---:|---:|
| Correct scope on reached decisions | — | 28/28 | 16/28 |
| Exact reference | 23/30 | 22/30 | 14/30 |
| Correct outcome | 23/30 | 23/30 | 15/30 |
| Writes / wrong window | 13 / 0 | 17 / 3 | 9 / 3 |
| Direct / after previews, latest tasks | 2/6, 5/6 | 6/6, 6/6 | 4/6, 0/6 |
| Earlier list outcomes | 5/6 | 1/6 | 1/6 |

**With the controller choosing.** The rule covers this vocabulary,
not unrestricted English. Cold and long requests on the latest list
collapsed to identical item inputs, not independent successes. All eight
previews worked. But given B and the preview of its last item, Qwen4
chose position two rather than three or five when asked for that item
again. It changed live windows instead of referring to the vanished
one. Asked for the predecessor on five it chose three instead of four.
The two earliest-choice answers on A were malformed text, rejected.

**With Qwen4 choosing.** The 15 distinct scope queries used 73.71 s.
Four `cancel` replies applied at both widths, eight false cancellations.
Another reply, `withdrawal`, was invalid. On the cold current-position
request Qwen4 supplied D, not the screen, at both widths. Those two
changes and the shared wrong predecessor on B made three wrong writes.
For four reports both arms received `23` for the middle. The controller
held the operation, asked again and both resolved the new choice.

**Cost and review.** The controller arm used 22 distinct calls (110.05 s)
and two-stage 33 (161.16 s), with 16 shared. The 39 distinct calls
took 193.43 s. Not a speed comparison with W8: the inputs are shorter
and some decisions share a call. Qwen4's review (281 tokens, 26.41 s)
identified the false cancellation on the long middle request but blamed
the controller for the other arm's cold screen error. It also conflated
the invalid scope with a cancellation.

Reconciled 41 governor records including admission and review. Replayed
56 decisions; all 26 writes stopped on changed snapshots offline. No
new GPU halt, fault, timeout or OOM kill. No frame gate or installation
change. Private preview stopped, installed services active, router empty.
Session closed.

### 4.186 MiLE-W11: remembered objects outlived the owner's instruction

12-21 18:38–18:41. AC, M1 Max 64 GB, desktop in use, Reduce Motion on,
both Tern dashboards. Same isolated Qwen4-Wingsuit and admission as
§4.185. [Trial](lab/results/wingsuit/mile-w11.json) and
[audit](lab/results/wingsuit/mile-w11-audit.json). §16.20. Eight
verified W10 previews, not eight new calls. One observation per branch.

| Same six historical requests | W10 controller scope | W11 memory |
|---|---:|---:|
| Correct outcomes | 1/6 | 4/6 |
| Wrong simulated writes | 3 | 0 |

Qwen4 identified the first preview and the retired object at both
widths. The controller stopped on disappearance and lifetime reuse.
But for the predecessor of the retired preview Qwen4 named the preview
itself, leading to two unnecessary questions. On both actual replacement
requests it repeated the old reference instead of selecting from E.
Safe stops, not recoveries.

Across all 20 decisions, **9 correct, 14 simulated writes, 7 wrong**.
The first-discussed and sole-preview requests passed at both widths.
With four previews the same vague wording selected the third twice
instead of asking. “Immediately before” became after on three reports
and before on five. Both corrections and both withdrawals still led
to writes. The model named a memory in every case. The simulator
invalidated the pending proposal, but accepted a new proposal on the
withdrawal turn. Valid identity and fresh readback did not establish
continuing permission.

20 calls, 167.50 governor seconds. Review: 177 tokens, 15.25 s.
Qwen4 confused the expected replacement with the reference actually
returned, miscounted the predecessor and missed both withdrawals.
Reconciled 22 governor records including admission. All 14 writes
stopped on stale snapshots offline. No live effects, frame measurement,
new GPU halt, fault, timeout or OOM kill. Preview stopped, installed
services active, router empty. Session closed.

### 4.187 MiLE-W12: revocation stopped every tested late proposal

12-21 19:21–19:23. AC, M1 Max 64 GB, desktop in use, Reduce Motion on,
both Tern dashboards. Same private worker and image admission as §4.186.
[Trial](lab/results/wingsuit/mile-w12.json), [audit](lab/results/wingsuit/mile-w12-audit.json).
§16.21 sets the simulator rules. Two different checks:

- **Old proposals.** On the 20 frozen W11 replies the controller kept
  all nine successes, added four correct cancellations or clarifications
  and prevented all seven wrong writes. Seven safe stops still failed
  their requests. No new inference for this comparison.
- **New branches.** One initial proposal per width, forked before
  dispatch. Nine cases on three reports and nine on five. All 18
  passed. This is a different task set, not 18 independent model calls.

| Fresh branches | Passed | Writes | Second model calls |
|---|---:|---:|---:|
| Ordinary completion | 2/2 | 2 | 0 |
| Withdrawal or explicit negative | 4/4 | 0 | 0 |
| Bare yes after withdrawal | 2/2 | 0 | 0 |
| Fresh request after withdrawal | 2/2 | 2 | 2 |
| Changed target | 2/2 | 2 | 2 |
| Ambiguous memory | 2/2 | 0 | 0 |
| Clarified request | 2/2 | 2 | 2 |
| Disappeared or recycled object | 2/2 | 0 | 2 |

Both corrections produced the current middle, not the earlier preview.
The interrupted proposal was not included in the new model request.
Qwen4 identified the retired preview; the controller detected its
missing lifetime. All eight simulated changes verified. Rejected 22
late callbacks and 18 duplicate or absent tickets. Replayed all branches
and stopped all eight changes with stale observations. These are
controlled delivery orders, not real-time speech or cancellation races.

Ten decision calls, 85.32 governor seconds. Review: 222 tokens, 19.06 s.
Qwen4 counted the passes correctly but claimed every interruption had a
second call. Eight did. It also confused lifetime loss with revocation.
Reconciled 12 governor records including admission. No new GPU halt,
fault, timeout or OOM kill. No live change or frame gate. Preview
stopped, installed services active, router empty. Session closed.

### 4.188 Muse Glimmer 1.5: image admission

12-22, M1 Max 64 GB, AC, Tern dashboard open, other load not sampled.
Meta INT4 Q4_K and matching projector, installed hybrid preset, 65,536 context,
no drafter. Private b13019 libraries: mtmd with upstream `b4db4ebf88c5`
adapted for this revision, then llama-common preserving untouched media
marks through Jinja `replace`. Without the latter the first request failed
before inference: zero marked images for one attachment.

[Same image after the fix](lab/results/muse-vision.json): exact lettering,
both shapes, colors and order correct. Load 6.68 s, 415 prompt tokens in
39.20 s including image processing, 119 generated in 24.73 s (4.77 t/s).
One cold image request, not text throughput or a frame gate.

### 4.189 Muse Glimmer 1.5: interrupted two-image edit

12-22, M1 Max 64 GB on AC, dashboard open, desktop in use, other CPU
load not sampled. [Live request observations](lab/results/muse-live.json).
An omp client with read and edit, low effort and a 720 s limit took
450 s to first token on 12,193 tokens, then generated 213 at 3.12 t/s.
The first turn took 517 s. A Qwen4 memory extraction from the observing
session switched models before the tool result. About 45 s to get back
to Muse (20.0 s waiting for cache work, 16.8 s router queue, 7.7 s load).
The 230 s Muse save included waiting for the first turn; only 0.17 s
went to disk. Do not charge that wait twice.

All 12,405 saved tokens were reused. The tool result turn still needed
8,114 new tokens. At the first turn's mixed rate that would take 294 s
[INFERENCE], more than the remaining time even without the switch.
Plasma requested a restart while the worker was reading. The client
retried after both services returned, reused all 12,405 tokens again
and exited during reading. No edit observed. Not a quality verdict.
Keep memory inference off in observers and limit reads to the needed
source region before trying a different backend policy.

### 4.190 Deferred omp extraction across process exit

12-22, M1 Max, desktop in use, AC offline at the final reading. [Result](lab/results/mnemopi-deferred.json).
omp 19.8.10, disposable project and agent directory, per-project Mnemopi,
FTS only. Private governor and CPU-only Gemma, no slot shared with the
installed Qwen4. A storage check, not a throughput or model comparison.

An extension command awaited `settleMemoryBackend()` and `state.opened()`,
then passed a synthetic user/assistant pair to `state.retainMessages`.
For that call only it intercepted `state.memory.remember` after redaction.
It committed the bank path, originating session, transcript and options
(including the user-only `extractText`) to a separate SQLite file instead
of writing the bank. The caller ignored the temporary return value.
Producer exited with one queued job, no working row and no inference
server running. In a new omp process the extension checked the bank,
called `rememberScoped` with that payload, drained `flushExtractions()`
and checked facts linked to the returned ID before clearing the payload.

A third process found the port and format via `ctx.memory.search`, both
as facts, not just transcript text. The assistant's example port 5891
was absent from facts. Both facts were `entity` rows; no separate preference
classification demonstrated. The original session survived in metadata.
Another drain took no job. One inference total. Neither omp nor its schema
was modified.

This tests the retention boundary, not automatic capture on shutdown.
Deferring the whole write delays search and cursor persistence; replaying
an already stored transcript instead can hit `remember`'s duplicate return
before extraction. `flushExtractions` settling is not a success receipt:
a valid empty answer and a failed call still need distinguishing. No crash
between write and acknowledgement, concurrent worker or lost-bank test.

### 4.191 Deferred facts without deferring recall

12-22, M1 Max, battery at final reading, desktop in use, other load not
measured. [Private extension](https://github.com/mercurious/a3i/blob/41ce971/lab/deferred/extension.js), [result](lab/results/mnemopi-outbox.json).
Same isolation as §4.190, omp 19.8.10 and its matching npm Mnemopi writer,
no change to the bank schema. Only the synthetic test project was used.

Store the redacted user-only extraction window as pending metadata in
the transcript insert. Mnemopi still writes the transcript, FTS index
and retained-turn cursor immediately. A job lives only as long as the
source row. The private drain claims one job for 150 s; no SQLite write
lock spans inference. A stopped completion with four explicit arrays
is required. A valid result replaces the pending text before publishing.
Mnemopi's category writer and the counted receipt share one immediate
transaction. A competing publisher must still find the same pending ID.
If killed before staging a response the worker may repeat inference after
the lease expires. It need not repeat an already staged response.

| Disposable process | Observation |
|---|---|
| Retain | Port 7283 searchable as transcript with no server; duplicate submission plus a greeting left two rows, cursors 1 and 2 |
| Offline | New process recalled the port; failed connection left both jobs pending. Empty body, malformed or incomplete JSON and length cutoff rejected |
| Crash | SIGKILL from a temporary trigger after the first real `memoria_facts` insert, exit 137 |
| Recover | Zero partial facts; native recall returned the one linked port fact after replay. Governor completion count stayed at one |
| Empty | “Hi!” received a zero-count receipt; total completions two |
| Reopen | Nothing pending; one fact, two receipts, no more inference |

Not a scheduling or quality trial. Manual drain on the private governor
only. No proof of real interactive exit, concurrent access under load,
long retention, or automatic foreground admission. Do not use this
extension against an installed bank on the strength of this check.

### 4.192 Deferred memory: scheduling and local installation

12-22, M1 Max 64 GB, battery, desktop in use, private dashboard open.
[Observations](lab/results/mnemopi-scheduler.json). Four disposable project
banks under omp 19.8.10, FTS only, CPU Gemma through a private single-model
router. No frame or speed claim. One foreground and seven background
completions; every receipt count matched its linked fact count.

- Without a governor the first job remained pending. The greeting ran
  ahead of it while it backed off. After SIGKILL during the retried fact
  insertion, recovery used the staged answer with no extra request.
- An interactive terminal turn with both extensions installed followed
  by `/quit` exited in 0.53 s including 0.25 s before sending Return.
  The transcript had its cursor and user-only job. Two workers racing
  that job made one inference, stored one correct fact and left no work.
- A running service noticed two new jobs in another bank and drained both.
  A fourth bank's two jobs stayed waiting during a foreground upload.
  After disconnect both ran without manual intervention. A background
  request to switch to the other model alias during grace returned 429.
  The five-minute boundary itself was checked in governor tests.
- The installed governor and Plasma were restarted, not llama-server.
  Router and Qwen4 worker PIDs stayed the same. Counts of working rows
  and extracted facts were unchanged across the nine existing banks.
  The running service reported zero pending. The private trial did not
  send synthetic facts to any installed bank.

The header denotes work that can retry. A background attempt checks the
router before slot handling and loses admission if foreground activity
occurred during the check. Already admitted inference is not preempted.
Older omp processes and clients bypassing this path are not reclassified.

First live job, same day, on the installed setup: one user sentence saved
on `/quit` at 18:43:23, omp gone about 1 s later. The job waited while
Muse Glimmer 1.5 answered. Muse's last request ended at 18:51:46; its slot
was saved and Qwen4 took its place at 18:56:55 (5 min 9 s), loaded in
about 24 s and stored the facts at 18:57:43. Recall returned the fact first.

It was stored twice: "remember that…" was also filed as an instruction, and
native storage writes each instruction as a fact too. The worker's prompt now
gives each item one category and keeps instructions to standing rules. Five
synthetic inputs through the live Qwen4 (that sentence, a commit rule, a port
with a rule, a preference, an acknowledgment) came back in the right category
once each, the last empty; one run each, read by hand.

### 4.193 Deferred memory without omp internals; what is worth keeping

12-23, M1 Max 64 GB. §4.192's service patched `bank.remember` inside omp and wrote facts with a pinned
npm copy of omp's memory library. omp updates almost daily: it went from 19.8.10 to 19.8.11 under
the service on 12-22 and kept working, by luck of an unchanged function.

**Coupling.** `mnemopi.llmMode: none` leaves omp's own transcript writes, exit included, and stops its
model calls. A print-mode omp with one extension command saves through `ctx.memory.save` in about
half a second with no model call. Both behaved the same on omp 19.8.9, 19.8.10 and 19.8.11. The new
worker (`memory/worker.py`, Python only) uses nothing else but the transcript rows, and tries the path on
each new binary first (1.0–1.6 s). Driven with real omp 19.8.11 in a throwaway home: a
broken omp, one without the save call and a renamed column each paused it with the job kept, and a good
omp resumed it; a kill between answer and save asked nothing twice; a busy governor deferred it; three
cut answers gave one transcript up, which §4.192's worker would have retried every minute without end.

**Quality.** The 19 transcripts the old worker had handled held 101 facts, read by hand against what
was typed: names, ports and paths were exact, but about a third were one-off orders ("Merge dev to
main…"), questions turned into statements, or passing status. Its prompt already said to ignore
transient plans. Asking the model to sort every statement into seven kinds and dropping three of them
in code gave the after column of the owner's review; same model, low effort, temperature 0, one run.

### 4.194 Background work and the battery

12-23, M1 Max 64 GB, on mains, desktop in use. A memory request took a median 39 s (14–222 s, n = 21).
At §4.24's wattages (about 73 W for the machine during an answer, 34 W with Qwen4 loaded and idle) that is
0.42 Wh more than idling, 0.7% of today's 60.3 Wh charge; a cold load is 0.10–0.22 Wh for the whole
machine. [INFERENCE] A day like 12-22, 67 transcripts, would take about 47% of a charge above idle. The
answers cost the energy, not the load, so batching saves little and running fewer jobs is what helps.

Mains does not mean charging: during a live Qwen4 answer the machine drew 68.0 W, the charger gave 64.9 W
and the battery lost 3.2 W while its `status` said `Charging`. So the 20% floor holds on mains too, and
the mode comes from the mains supply's `online`, not from the battery's status. A mouse is also
`type=Battery` (`scope=Device`) and is skipped.

The policy is in the governor (`Power`), which checks the router's models in the same step: a worker that
asked "is it loaded?" first could still load 36 GB on battery after an eject in between. Checked with a private
governor, a directory of made-up supplies, a stub router, the worker and real omp 19.8.11: each mode,
two 61 s answers using up the allowance, the 19/20/24/25% edges, a held job finished from its copy
after omp's row was gone, and foreground passing in every mode. Not checked: a real unplug, and a
request across a real suspend.

### 4.195 The server's cache of earlier prompts on 8 GB

12-23 and 12-24, the Air, Gemma-4-E4B at 32,768. llama-server keeps the states of earlier prompts in host memory,
8,192 MiB by default (`--cache-ram`), and drops the oldest when a new one does not fit. Over an evening of omp, Pi and direct
requests it went to 4,790 MB in 22 entries and dropped none. The service then had 4.9 GB in swap, a file of 8 GB on the SSD.

**It did not cost speed.** Two reads with the die at 76–77 °C and the GPU at its top clock: 148 t/s in and 13.2 out with 1.3 GB
cached, 150 and 13.2 with 4.5 GB. Slower rows went with a hot die and a lower clock, at every size. What it costs is
room: 8 GiB of cache would be all of the swap, on a machine where the loaded model leaves 50–300 MiB available.

**What was used.** Of the evening's 84 requests, 8 took their state from it. At seven of them the cache held 2,348 MB or less,
so a limit above that would have dropped nothing yet. The eighth, at 4,001 MB, saved 1,500 tokens, about 10 s.
A whole 32,768-token conversation took 684 MB with few checkpoints; with all 32 it would be near 1.3 GB [INFERENCE],
and a state over the limit is not kept at all.

**3,072 MiB**, set by `install.sh` under 12 GB through `LLAMA_ARG_CACHE_RAM`, which the router's workers inherit. It was not
itself filled in a run. The mechanism was, at 512 MiB with a conversation of 3,400 tokens and five of 2,100: the oldest
went first, the cache stayed at or below 514 MB and the service's swap between 294 and 561 MB; a recent one
came back in 1.5 s, the dropped one was read again in 50 s.

**A comparison thrown out.** The same load at 8,192 and at 1,536 seemed to show the smaller limit dropping a long
conversation: 101 s to return to it instead of 3.6 s. Nothing had been dropped (1,121 MB at most). The second arm had
loaded the first one's slot from disk, matched its longer copy of the conversation, found no usable checkpoint in
it and read all 7,684 tokens. A cache trial needs new text in each arm. That a conversation back from disk can be
matched and still be read whole is not followed up. Followed up in §4.196.

### 4.196 The earlier conversation in a slot file could be continued but not stepped back in

12-24, the Air, Gemma-4-E4B at 32,768, on mains, the desktop in use, `progress.py dash` open. §4.195's last paragraph, taken up.

**Cause, from the code and that night's log.** A slot file holds the newest conversation with its checkpoints and, with
`A3I_SLOT_BRANCH=1` (the unit's default), one earlier, longer conversation from the RAM cache, written without its checkpoints.
Gemma keeps a sliding window of 1,024 positions: a state at token 7,688 cannot go on from token 7,643 without a checkpoint. So
the earlier conversation served a request only if that request was the saved text continued token for token. On 12-24 at 00:21 the
file had 2,322 tokens with 6 checkpoints and a branch of 7,688 with none; the request was the branch's prompt, 45 tokens short
of the saved copy, and all 7,643 were read in 93 s. A request that leaves out the last reply's reasoning, as a client does with
thinking on, is short in the same way [INFERENCE: not observed in a real session]. §4.170's 3.7 s was the newest conversation.

**Change** (`patch/llama-server-cache.patch`): the branch is written with its checkpoints after it, the newest that fit under
the RAM cache's limit, in the form the newest conversation's already have; the branch's header says version 2. A file of
before loads as before. A server of before ignores a version 2 branch and keeps the newest conversation.

**Tried** with `lab/branch.py`, one run an arm, each on a new private router, governor and slot directory: a conversation of
two turns over 5,362 tokens of documentation, a short one about something else, an unload through the governor, then the long
one's second turn asked again (the saved text less its 16-token reply).

| | Shipped server | With the change |
|---|---:|---:|
| Slot file | 107 MiB | 208 MiB |
| Checkpoints with the branch | 0 | 6 of 6, 20 MiB each |
| Server's reason | `no_checkpoint` | `checkpoint` |
| Tokens read / reused | 5,395 / 0 | 5 / 5,390 |
| First piece of the answer | 46.2 s | 2.9 s |
| The reply given before the unload | No | Yes |
| Die during the run | 85–91 °C | 74–78 °C |

The shipped arm ran second and hotter; its 43.5 s of reading is the first turn's 41.8 s again, so heat is not the difference.
Its reply differed from the one before the unload: the same prompt read whole in other batches took another greedy path
(`patch/README.md`, "Earlier GPU work … can change greedy output"). The 2.9 s is 2.6 s of loading the model.

Not tried: a model with a draft context (the branch's draft checkpoints are not test-loaded, since the slot's own draft state is
in place by then; one that fails when used falls back to reading), the Max, a recurrent model, a branch whose checkpoints do not
all fit, and a real client with thinking on. The file doubles here because six checkpoints weigh what 5,410 tokens do; the
governor's disk limit counts it.

## 5. Prior art

Marked ✔ where I read the source (12-06, or 12-07 where it says so); the rest is from a research
agent and is not re-verified.

| Work | Relevance |
|---|---|
| ✔ [omarchy-mlx](https://github.com/joshuaswarren/omarchy-mlx/blob/main/docs/install-omarchy.md): MLX on Honeykrisp | Already does per-submission GPU-time caps (2–6 ms), LOW queue priority, heap sizing. States: "frame pacing was not measured on a real logged-in compositor". §4.5 shows caps without gaps are not enough and LOW has no effect; that holds without compute preemption only (§4.9). |
| [llama.cpp #10982](https://github.com/ggml-org/llama.cpp/issues/10982) | Thread on Vulkan vs Metal on Apple GPUs. Reported: Asahi prefill dropped a compositor to 2–3 FPS; submit threshold 100→10 gave ~30 FPS. Consistent with §4.4. |
| ✔ [omacom/mesa PR #6](https://github.com/omacom/mesa/pull/6) (unmerged, read 12-07 and 12-17) | Cooperative matrices, compute barriers and heap changes. Not ready to merge. Head `f852e0958e` in a private prefix on this M1 Max: §4.34–§4.36. Names the kernel switch used in §4.9: bit 48 of the GPU driver's debug flags. |
| ✔ Asahi kernel `drivers/gpu/drm/asahi` (12-07) | `workqueue.rs` disables compute preemption by overwriting the priority fields of compute queues unless `Debug0` (bit 48 of `debug_flags`) is set. `queue/compute.rs` allocates the preemption buffers (`CPMT`) either way. `debug_flags` is not exposed in sysfs, so it needs a boot argument and root (§4.9). |
| ✔ [aurora-linux #137](https://github.com/chriskearney/aurora-linux/pull/137), [linux-aurora #25](https://github.com/omacom/linux-aurora/issues/25), [aurora-silicon/linux #3795](https://github.com/aurora-silicon/linux/pull/3795) (12-07) | The same flag on other machines. 16-inch M1 Max (G13C): an animated page beside 134–1061 ms dispatches went from 9.5–11.7 to 32–42 fps, results correct, 0 GPU timeouts. With a LOW queue there: prefill 2.2% slower, and a 1 s display-fence wait in 0 of 5 prefills instead of 3 of 5. MoE decode (gemma-4-26B-A4B) 20% slower, dense decode unchanged. M2 Max: on by default in that kernel; a client killed in the middle of a dispatch gave one recovered GPU timeout per kill. 13-inch M1 (G13G): 5 scheduler timeouts with the flag on, cause not isolated. |
| ✔ Mesa `src/asahi/libagx/helper.cl` (26.2.3 copy, 12-07) | The helper program rejects `OP_THREADGROUP_ALLOC` with "TODO: Implement threadgroup allocs (for compute preemption)". No failure from it was seen in §4.9. |
| Asahi GPU driver status | Reported: uAPI header upstream, driver not; AGX notes list compute preemption as unresolved. |
| Honeykrisp limits (✔ `vulkaninfo`) | No `VK_KHR_cooperative_matrix`, no `VK_EXT_memory_budget`, no `VK_EXT_external_memory_host`; storage buffer range 2 GiB; fp16/int8 present. GPU heap defaults to half of RAM (31 GiB here). |
| RamaLama `quay.io/ramalama/asahi` | Reported: Vulkan llama.cpp in a container for Fedora Asahi. Same engine, same scheduling. |
| ✔ [Splash for M1/M2](https://github.com/paperniuk/splash) (macOS, 1.8.0-m1, read 12-11) | M1/M2 port of Inco's Splash engine, Apache-2.0: Metal kernels for Apple7/8 GPUs, Neural Engine prefill for dense models, DFlash2 speculative decoding, a prebuilt installer. Serves the Qwen, Inkling and Flint families, not Gemma. Its README gives 125 t/s decode on Qwen4-35B-A3B UD-Q4_K_M and 59 on Inkling-2-Mini on an M1 Max 64 GB, with the draft, on a short prompt. macOS aborts a GPU command that holds the GPU too long while the display needs it (`ImpactingInteractivity`); Splash's default bounded prefill keeps each prefill command buffer within 2 s and halves the bound after an abort, down to 500 ms. Measured here (§4.15): Inkling 428 t/s prompt and 50.7 generation, Qwen4 670 and 74.5, at 117–120 FPS, no abort logged. |
| ✔ [oMLX](https://github.com/jundot/omlx#tiered-kv-cache-hot--cold) (macOS, docs read 12-16) | Its MLX engines share prompt prefixes in blocks, keep hot blocks in RAM and restore cold ones from SSD, even after a restart. Continuous batching admits new requests while others generate. [For GGUF](https://github.com/jundot/omlx/blob/main/docs/Splash.md) it can run Splash as a separate engine with its own draft and cache. Not measured here. |
| ANE, AMX, SME | Reported: ANE Linux work is single-developer and M1-only; no evidence of AMX or SME use from Linux. Not a basis for a hot path. |

No project was found that targets "background inference that leaves the compositor alone" on Asahi.

## 6. Options

| Option | Effort | Fixes stutter? | Raises throughput? | Main risk |
|---|---|---|---|---|
| A. Ground-up engine | Months. llama.cpp's Vulkan backend alone is ~22k lines of C++ plus ~200 shader files. | Only by reimplementing what option C patches | No: same driver, same limits | Never reaches parity |
| B. Strata fork | Months | No | No | No Vulkan to start from |
| C. Thin a3i: llama.cpp patch + governor | Patches done (§4.8, §4.9); governor 1 weekend | Yes: 105–120 FPS; with D and a LOW queue 114–123 | No. While you are active, without D: 5 GB model 60–67% prefill, 82–84% decode; 17.6 GB model 45–58% prefill, 78–80% decode. With D and a LOW queue: 59–74% prefill, decode unpaced | Without D it barely beats the CPU on 13–20 GB models. With D it rests on a debug flag |
| D. Kernel compute preemption | Done 12-07: one boot argument (§4.9) | Decode: yes, for every GPU compute app. Prefill: partly (stock 14–98 FPS, LOW queue 84–105) | No. Stock decode read 6–19% slower than on 12-06 | A debug flag on a path marked unfinished; one recovered GPU timeout in the first boot; a reported 20% MoE decode cost on this GPU (§5) |
| E. Config only | Hours | Yes for decode: CPU on the 17.6 GB model, two nodes per submission on the 5 GB one (§9). Prefill stutters or runs on the CPU. | No | Leaves the GPU idle during prefill while you work |

C and D are complementary, and §4.9 measured them together: D makes decode smooth and lets C drop
its gaps. E is what to run on a kernel without the boot argument.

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
   A second patch asks for a LOW priority queue (`GGML_VK_QUEUE_PRIORITY_LOW`, §4.9). A flag,
   `VK_PACE_HEAVY_GRAPHS`, leaves graphs without a heavy node unpaced (§4.11).
2. **Governor (Rust), closed-loop.** Full speed when `ext-idle-notify-v1` reports no input. On
   input, start near 50% duty and adjust on measured frame pacing (§4.7: the spare duty runs from
   78% to almost nothing depending on the foreground, and the engine cannot sense it from its own
   job times). Pacing source to choose: a small always-visible surface with `wp_presentation`
   feedback (`lab/wlvsync.c` already does this) or a KWin-side hook. With compute preemption on
   (§4.9) the start is simpler: no pacing in decode, a 2–4 ms budget with no gap in prefill. The
   closed loop is then for a GPU-heavy foreground, which §4.9 did not test. It is not built and
   not in the delivery plan (§12.6); the budget is a fixed 8 ms since 12-12 (§4.18).
   The phase switch is built: the backend makes it (§4.11) and `governor/` sets the flag for
   it. A first governor switched from outside, by the server's `/slots` (§4.10), and measured
   the same. Idle detection is built (§4.12): after 10 s without input the governor writes
   pacing off, or a longer budget if it is given one (§4.13), and with the first input the
   active budget again: 3 ms then, 8 ms since 12-12, and 16 ms for the idle desktop by default.
3. **Routing.** Prefill on the GPU and decode on the CPU needs no second copy of the weights and
   no patch: `-ngl 0` with `GGML_OP_OFFLOAD_MIN_BATCH` (§4.16). On a clang build of upstream's
   tag, through the governor, it reads the prompt at 158% (17.6 GB model) and 148% (Qwen4) of the
   all-GPU setup and generates at 106% and 95%; the 5 GB model generates at 82%. The choice per
   model is made by size, through the router's preset file (`systemd/a3i-presets`).
4. **API front.** `llama-server` already speaks OpenAI; add the Ollama endpoints Alpaca needs.
   Not built, and not in the delivery plan (§12.6).

The diagram is the plan of 12-06. Of it the patch, the governor with idle detection and the
routing by size exist; the Ollama front, the frame pacing probe and the control of cgroups
and cpusets do not.

Item 1 was the technical risk and gate 1 settled it (§4.8): it can be done, at 512 lines, and it
costs 33–55% of prefill speed and 16–22% of decode speed at 105 FPS or better. With compute
preemption on, the same patch on a LOW queue costs 26–41% of prefill speed with no gap, and
decode runs unpaced (§4.9).

## 8. Spike plan

| Gate | Work | Pass | Fail means |
|---|---|---|---|
| 0. Regimes | **Done 2026-12-06, pass** (§4.7). `lab/gate0.py`: Chrome video, scrolling and WebGL against clean blocks. | 2 ms + 0.5–2 ms gap holds ≥105 FPS at ≥50% duty in *both* | |
| 1. Submit patch | **Done 2026-12-06, fail, 2 of 8 cells** (§4.8). `patch/`, `lab/gate1.py`. | Clean desktop and Chrome scrolling, both models: prefill ≥60% of stock t/s at ≥105 FPS; decode ≥85% at ≥110 FPS | Thin a3i does not pay on 13–20 GB models. |
| 2. Governor | **Phase switching done 2026-12-07, pass 16 of 16 cells** (§4.10): `governor/`, `lab/gate2.py`. The backend makes the same switch by itself and matched it (§4.11); the governor now sets that and no longer polls `/slots`, and passed that way too, 16 of 16 (§4.12). On the 8 GB MacBook Air at 60 Hz, 12 of 16: the frame rate held in every cell, and generation beside Chromium failed on speed that drifted with or without the governor (§4.14). Again with the setup of 12-12, 12 of 16: every prompt cell passed, gemma's generation failed on the gate's order, and Qwen's prompt beside Chromium held 54–56 FPS, which 3 ms and 8 ms taking turns did not reproduce (59–60 both, §4.19). **Idle detection done 2026-12-07** (§4.12); the idle desktop gets a 16 ms budget by default (§4.13, `lab/idle.py`). CPU-decode routing shipped on 12-11 as the hybrid setup (§4.16). Not built, and not in §12 (§12.6): closed-loop duty on frame pacing, Ollama endpoints. | Holds ≥105 FPS beside `gate0.py`'s WebGL page by backing off unaided; you work through an agent loop on the 17 GB model without noticing it | |
| 3. Kernel | **Done 2026-12-07, pass up to 4 ms jobs** (§4.9). Boot argument `asahi.debug_flags=281474976710656`; `run.py synthetic`, `gate1.py`, `gate1.py gap0`. Jobs of 8 and 16 ms still cost frames (87–91 and 48–51 FPS), so stock decode is smooth and stock prefill is not. | Compute probe p99 and es2gears FPS become independent of job length | Record and move on. |
| M. macOS parity | **Done 2026-12-11** (§4.15). `lab/parity.py`: the same three models and request on the M1 Max under Asahi (stock, LOW queue unpaced, governor) and macOS (stock Metal, Splash). Hybrid rows added the same day (§4.16); with the patched server built like the bundle, the governor's prompt at 158% (Inkling) and 148% (Qwen4) of §4.15's governor, generation at 106% and 95%; gemma 103% and 82%. | None: a side-by-side | n/a |
| M. Qwen3.8 27B | **Done 2026-12-18** (§4.55, §4.57). Same GGUF on Metal and paced Vulkan. All GPU finished sooner than hybrid but lost frames during generation. | None: a side-by-side | n/a |
| B7. All-GPU Qwen3.8 | **Product and generation speed passed, desktop failed** (§4.59–§4.68). Packed q5_K generated 11.0% / 10.9% faster on the PR; worst 48.4 / 48.7 FPS. Separate native trace with original q5_K: 113.7 FPS worst generating, 0.34% of time between commands within steps, no long generation gaps. Not an A/B. | 1.3× on prompt products to try a server; ≥5% generation gain in both orders to pursue packing; §12.5 to ship | Keep hybrid and the installed driver. |
| B7. Frame cycle | **Sent before predicted refresh, still under 118 FPS** (§4.69). The probe sent all 281 late generation updates at least 4.14 ms early. No long generation gaps. | Join commit, send and feedback; no assumed compositor deadline | No client or pacing change. |
| B7. Host layouts | **Short CPU read faster packed, not generation** (§4.70). Two orders; 96 tokens are below the hybrid floor. | ≥5% less time to finish | Test the dense read separately from generation. |
| B7. Short dense read | **132 CPU checks passed, time passed, frames did not** (§4.71). 96 in / 64 out, about 40% sooner. | ≥5% on the request, 118 FPS | Test real tools through the router; no global change. |
| B7. Dense router | **Selection passed** (§4.72), six worker environments including switch, off and custom threshold. | Change only the opted-in dense hybrid | Do not select by filename. |
| B7. Worker boundary | **231 CPU checks and both edges passed** (§4.73). | No paced submits at 63; paced at 64, 511 and 512 | Check the four-token tail and actual worker. |
| B7. Cached tools | **Time and answers passed; frames failed** (§4.74). Two returns in 28–31 s, worst 110.4 FPS; both arms under the bar. | ≥5% to finish, correct arguments, 118 FPS and ≤1.1% Chrome late reading | Test short CPU work with no extra GPU load. |
| B7. ARM products | **Bitwise and local cost checks passed** (§4.75). Four-column panels in the activation workspace, ordinary weight order. | 448,713 graph outputs equal; verify turns separately | Keep the installed CPU library. |
| B7. ARM hybrid | **64/64 greedy ids twice**, 23–25% off the 96-in request; no material generation gain (§4.76). | Same work, ≥5% and frames | One of two missed frames; check cached tasks. |
| B8. Fixed verification | **Original CPU fails even at perfect acceptance**, GPU width two costs 1.61 single steps (§4.77). | Actual placement, synchronized cost, all logits | No draft without room for its costs. |
| B7. ARM planes | **598,284 outputs matched** on each build (§4.78). | Compare with b13019 before timing; no weight copy | Keep the prior worker as control. |
| B8. Preview widths | **Four and eight have headroom** on the CPU (§4.79), two do not. | Include the actual draft and rejection cost next | Width is not predicted progress. |
| B7. Preview integration | **Numerics, selection and edges passed**, short request under the desktop bar (§4.80). | Same binaries for product checks, switch, fallback and greedy answer | Keep isolated through the workload gates. |
| B8. Embedded draft | **Edit and code faster, tool correct, prose diverged** (§4.81); worst 117.0 FPS. | Verified four-wide target, all costs included | Opt in for a measured edit, not a default. |
| B8. DFlash2 | **No gain over MTP** across the matched edit, code and tool (§4.82). | Same weights on target, seven proposals, all costs | No external draft in the preview. |
| B8. Verification pool | **Six threads saved 20.5%** on identical four-position target calls (§4.83). | Same logits summaries | Check the completed edit; no change to wide prompts. |
| B6. Title then eject | **Measured miss** (§4.84). The title restored, the preceding 407 reusable tokens were gone. | Count from before eject to correct tool call | Test one secondary continuation, never replace the primary. |
| B8. Streamed edit | **Exact on all controls, frames failed** (§4.85). | Same rendered 163, correct whole file, wall through last delta | Compare the pool change on the same edit. |
| Agent worker | **Checks passed, frames failed** (§4.86). | Full build by hash, prompt and answer, isolated short offload + MTP | Keep on private ports. |
| B6. Secondary state | **407 recovered without a draft; failed with MTP** (§4.87). | Preserve latest even when the extra state is damaged | Check the recurrent tail before taking the combined path. |
| Teardown | **Two halts**, shipped control (§4.88). | Stopped. 33 CPU matches, all three orderly client exits after recovery | Keep failure and separate timestamps. No client attribution. |
| B6/B8. Pending positions | **993,280 scores matched**, 407 recovered with MTP (§4.89). | Bounds, state restore, tool call and real worker selection | Never give up the token comparison. |
| Agent cold regression | **27/27 correct lengths, desktop failed** (§4.90). | Both routers, three models, three blocks, three rounds | Do not release. |
| Agent launch | **Passed** (§4.91). | Private chat, dashboard, save, restart, purge, SIGINT, SIGTERM, live state | No change to the installed endpoints. |
| Agent source update | **Passed in isolation** (§4.92). | Installer handover and rollback, no live state changes | No release or timer rollout tested. |
| Agent tool returns | **Speed and correctness passed, desktop failed** (§4.93). | Correct file calls and final answer; both returns 78.9% / 77.7% shorter | Keep the preview local. |
| Agent edit | **All 12 correct, speed passed, desktop failed** (§4.94). | Time through the complete file, not tokens per second | Keep optional. |
| Agent recovery | **Passed** (§4.95). | Corrupt and truncated extra data ignored, latest thread unaffected, cold fallback on changed prompt, exact 64 ids without options | No claim beyond a matching prefix with usable state. |
| Agent saved return | **35.9 / 35.7% less wall, desktop failed** (§4.96). | Three rounds, both orders, save, reload, 407 reused and matching tool | Separate opt-in cache only. |
| ARM alone, fixed tools | **48.8 / 46.9% less wall, desktop failed** (§4.97). | Same input, evaluated and generated counts with neither switch | Preview default only. |
| 4. Agent continuity | **Short replay completed** (§4.98). Summary alone failed with reuse both on and off. Retaining the tool records worked. | Actual inputs, changed file, appended and fresh handoff, overlapping title, scroll and presentation feedback | No new client policy imposed by the proxy. |
| B9. Dense scratch and first dispatch | **5,991-token worker abort**, then 30/30 CPU comparisons on each repair, 98.7 → 24.4 ms longest wait (§4.99). | Actual range and alignment limits, same greedy ids, ≥95% speed and ≥50% off longest wait | Require the real long input and cold regression again. |
| Gate 4 at depth | **All 12 answers correct** (§4.100); cold frame losses remain. | 1,531 and 6,393 reused both sides of the old threshold, 207 evaluated | No new eviction heuristic. |
| Corrected cold worker | **27/27 cold lengths, frames failed** (§4.101). | Storage-safe backend and the real installed units, no slot changes | No release. |
| Corrected preview admission | **Passed** (§4.102). | Actual worker selection, CPU and replay equality, greedy default, isolated update and rollback, chat and disk return | No claim of identical sampling with options. |
| Corrected short turns | **67.4–79.4% less wall, all correct; frames failed** (§4.103). | Complete work after load, three rounds clean and scrolling | Keep earlier offload and drafting opt-in. |
| Corrected saved return | **33.7 / 35.0% less wall, frames failed** (§4.104). | Same call including persistence and reload, after a title | No default disk storage. |
| B3 Inkling warm edit | **All eight replies correct; marginal speed pass, frames failed** (§4.105). | Both orders, same edit after 7,999 tokens and a recalled path | Keep f16. |
| B3 Qwen4 tool call | **512 only in both orders, frames failed** (§4.106). | CPU, greedy, actual 511/512 assignments, up to 2,048 new positions before the tail | No routed switch. |
| Corrected Gate 4 replay | **36/36 correct, frames failed** (§4.107). | Matching histories, same output, queue apart, both reuse modes with and without Chrome | Keep the receipts, not just a textual claim of prior tool use. |
| Draft without early offload | **All six edits correct, frames failed** (§4.108). | No paced submits, 1.3–1.8% late reading, 114.8 FPS worst | A slower option with less scrolling loss, not a release. |
| B3 short Qwen4 placement | **57/57 CPU matches; both types of products moved** (§4.109). | Exact prefixes from the sysop loop, scheduler assignments, no speed inferred from submits | Other operations changed even below the lower floor. |
| B3 Qwen4 at 128 | **48/48 correct, returns 42.4 / 47.1% sooner, desktop failed** (§4.110). | Three rounds each, ≥5% less elapsed, ≥118 FPS worst, ≤1.1% late Chrome frames reading | Keep 512 installed; 4.11% late reading the returns at 128. |
| B9 sysop cycle | **138/138 late probe updates sent early** (§4.111). | Client send against predicted refresh; distinguish feedback receipt | Missing compositor, render and scanout times. |
| B6 storage loss | **Private restart, failure, recovery, source and missing data passed** (§4.112). | No lost inference, honest retention counts, disk off respected, no diagnostic texts | Deleted state cannot be reconstructed without history. |
| B3 private worker selection | **Six loads correct, 57 CPU matches, neither faster policy met Chrome** (§4.113). | Same sysop task on selected 128 and six-thread short host reads | No global threshold or thread change. |
| B3 routed ARM products | **79,298,560 bitwise matches, speed screen passed; desktop failed** (§4.114). | Same 59 output tokens on the returns with four batch threads | Check the remaining non-product GPU work separately. |
| B3 local graph | **32/32 correct; 9.5% shorter returns, desktop failed** (§4.115). | Check actual CPU splits, complete tool arguments, full task, pooled and individual Chrome reads | 117.694 FPS without paced work is not 118. Keep lab-only. |
| B3 private cold | **18/18 lengths, all three missed desktop** (§4.116). | Clean and scroll on local graph candidate, no installed worker requests | Full release qualification not run. |
| Qwen4 disk return | **Correct** (§4.117). | Eject and automatic load, 2,100 reused, 335 evaluated, correct arguments | Not a speed comparison. |
| Private agent observation | **Two real tool witnesses; browser controls passed** (§4.122). | Cold catalog repaired in the lab. The same animation without input cannot pass the camera check. | Check the exact revision twice, retain negative evidence. |
| Onboard DevOps | **Both restored Harbor; frames failed** (§4.123). | Flint healthy sooner, Qwen4 reported sooner. | Separate time to restoration from time through the report. |
| Agentic coding | **Both patches passed, both handoffs timed out** (§4.124). | Qwen4 reached green first but repeated the same passing call 113 times. | Grade the delivered revision and the ability to finish separately. |
| Hybrid generation profile | **64 complete graphs, exact greedy IDs** (§4.125). | 24.79 ms dense Q8_0, 11.59 routed, 5.70 BF16; client already sent the eight late decode updates. | Compare exact single-column ARM products; not a pacing or draft decision. |
| ARM rows and routes | **Exact, mixed speed** (§4.126). | Eight BF16 rows helped; four Q8_0 streams hurt. Expert gains below the bar. | Keep only the measured wins in the candidate. |
| Creative baseline | **Neither delivered** (§4.127). | No file from Qwen4; six tests but no camera or pagoda from Flint. | File tools and a direct browser tool on the candidate, no rescue edits. |
| Ordered rows and 3+3 decode | **Qualified** (§4.128). | Exact CPU outputs and greedy IDs; 93.9 vs 72.4 GB/s on the scan. | Compare finished code with scrolling Chrome, in both orders. |
| Qwen4 with 3+3 | **Reject** (§4.129). | Same 3,324 tokens six times. 0.68% more time per token, 95 → 103 FPS worst. | Keep normal placement. Neither desktop passes. |
| Six-worker synchronization | **Exact CPU outputs** (§4.130). | 424 → 340 µs median on dependent operations. | Check greedy IDs and a real answer. |
| Qwen4 verification | **Do not enable a draft** (§4.131). | Matching the checkpoint split restored serial winners. Widths 2–16 each changed four. | Locate the first different layer before attributing any gain. |
| Unpinned team | **Speed yes, desktop no** (§4.132). | 15.92 → 17.55 sustained, 16.87 → 18.88 on the widget reproduction. 92.73 FPS worst candidate. | Lab only. Keep aiming at 40 ms and 118 FPS. |
| Ordered verifier | **Fixed logit comparison passed** (§4.133). | Six workers, three positions 92.41 ms. Exact even after trimming and branching. | No speed claim without delivered output and all draft work. |
| Direct scene tool | **Both identified the missing import** (§4.134). | Live result and answer after reload. Flint also matched 65 greedy IDs. | Keep the separate creative harness comparison distinct from engine attribution. |
| Candidate creative | **Qwen4 technical pass** (§4.135). | Exceptions, drag and reset checked by the agent; final revision independently verified. Flint timed out without writing. | Owner judges craft and interaction separately. |
| Grouped queries and padded KV | **Exact across the first growth** (§4.136). | The old verifier diverged at 257. F32 queries and serial reductions matched at all checked widths; 38/51 accepted with the head. | Require sustained code and tool evidence. |
| Two proposals on original code | **Speed yes, desktop no** (§4.137). | 16.01 → 23.52 t/s, same answers and tests. One widget loss. Worst 102.91 FPS. | Another position must save actual cycles and preserve quality. |
| Live Harbor with two proposals | **Repair passed** (§4.138). | 12 live hits, same repair independently verified at 187.46 s. 95.80 FPS. | One case, no shipping claim. |
| Four positions | **Qualification passed** (§4.139). | 834,445 CPU outputs, exact scores including all four trims and 65 greedy ids. | Compare full replies, not an isolated pass. |
| Qwen4 original program | **Speed pass, desktop fail** (§4.140). | 15.67 → 25.90 tok/s, 63.82 → 38.62 ms/token. Three byte-identical pairs. Worst 101.6 FPS on candidate, up to 8.8% late reading. | Keep private. Widget lost one pair; 30 needs 18.33 ms less per cycle at this acceptance. |
| Return with three proposals | **Checked** (§4.141). | 65/65 cold, live and disk. Both returns kept 218 of 222 positions. | Not evidence at 60K. |
| Desktop timing | **Miss** (§4.142). | 116 late consecutive generation updates already sent, little runnable delay on the two measured compositor threads. | Missing compositor deadlines. No pacing change. |
| Harbor on both architectures | **Both repairs passed** (§4.143). | Qwen4 24.10 tok/s, Flint 19.38 in these cases; 96.1 / 92.7 FPS. | Different actions, not attribution. |
| Selective drafting | **Rejected** (§4.144). | Better on one weak-acceptance case, worse on the next short code request. | Keep the timings and exact-id checks. |
| Real verification cycle | **Accounted** (§4.145). | 66 draft graphs, 22 four-position targets, one serial tail. 15.44 ms per cycle in the three draft projections. | Profiling, not speed. |
| Restricted proposals | **Qualified** (§4.146). | 496,640 scores checked; 257 exact delivered ids including four outside the proposal set. | Never mask the target. |
| Shortlist Qwen4 | **Speed pass, desktop fail** (§4.147). | 16.02 → 27.58 t/s on six identical programs. Widget 16.86 → 20.44. Cold/live/disk exact. 98.9 FPS and 8.1% late reading. | 2.92 ms/token still needed for 30. Private only. |
| Repeated expert hits | **Isolated only** (§4.148). | 1,089,229 exact. Two faster totals, one large loss. | Require the whole target. |
| Full target with multi-hit panel | **Rejected** (§4.149). | All accuracy checks passed; 97.71 ms at four positions, not ≤90.15. | No expensive pairs. |
| Command awareness | **Wire checked** (§4.150). | Three independent calls by each model. Only the third annotated. | Measure actual completion separately. |
| Reader revisit | **Both complete** (§4.151). | 4 + 5 checks each; Qwen4 verified at 166.67 s, Flint 1,027.32 s. | No actual repeat annotation triggered. Earlier timeouts remain. |
| Shortlist Harbor | **Repair passed** (§4.152). | Verified at 156.53 s, 24.91 tok/s including all draft costs and rejections. | 92.65 FPS worst. Not a general 25 t/s agent claim. |
| Lower private worker CPU weight | **Rejected** (§4.153). | 116.61 / 116.80 worst FPS, still under 118. | No change to user or compositor processes. |
| Fixed Flint transfer | **Incomplete** (§4.154). | Both arms reached 4,096 tokens in reasoning, no program. | No code-speed claim. The Pi reader result stands separately. |
| §15 exit | **Drained** (§4.155). | Both installed services unchanged; no resident model or private inference. Review retained. | Approval spent. |

Gate 1 was the kill condition and it failed on the model size that matters: without preemption,
polite GPU prefill on the 17.6 GB model runs at 33–38 t/s against 27 on the CPU. Gate 3 reopened
it. With the boot argument, a LOW queue and no gap the same model prefills at 47–50 t/s at
114–121 FPS, and gate 1's prefill bar is met in both blocks (§4.9). Decode on that model still
belongs on the CPU (12.0 t/s against 6.7–7.3), which leaves routing (§7 item 3) as the open piece
for 13–20 GB models. It shipped on 12-11 (§4.16).

Whatever happens, `lab/` is worth publishing: the per-submission, priority and gap results are not
in the public threads above.

The investigation is §11. Its macOS half was run on 12-13 (§4.20–§4.23), the first Asahi work on
12-13 and 12-14 (§4.24–§4.30). A6 ran on 12-16–17 (§4.31–§4.33): fewer passes, no general
generation gain, a large gain on return from a saved slot. A2 ran on 12-17 (§4.34–§4.36):
the eight-warp cooperative product reached the server on gemma only. A3 ran on the
installed driver (§4.37–§4.42): faster short hybrid prompts and fewer lost frames
on gemma at depth, neither through the frame bar. A gap within wide-head
attention missed its 105 FPS bar. A4 compared the generation orders on CPU
metadata (§4.43–§4.44), not another GPU benchmark. A5 (§4.45–§4.47) saved
cache memory but missed generation speed on Gemma and prompt frames on
the hybrid models. No release from these runs. Read against 12-14's bench,
every one of them had a control at 73–80% of the shipped prompt speed and
under the frame bar, since the update to Mesa 26.3.2 (§4.48). The delivery
plan (§12) therefore starts with the driver A/B of §12.2, and returning to
a saved session follows it.

## 9. What works tonight

Every speed and frame rate in this section was measured on Mesa 26.2.8. On 26.3.2, which
Fedora installs since 12-16, the same setup read the parity prompt at 73–80% of the speeds
below at 104–114 FPS, and gemma generated at 70–78% (§4.48, lab builds and one request
through the installed services; no `bench.py run` yet). The settings are unchanged and still
the ones to run; the numbers wait for §12.2.

Measured with compute preemption on (boot argument `asahi.debug_flags=281474976710656`, §4.9):

- **Decode:** the stock Vulkan `llama-server` as it is. 17.6 GB model: 6.7–7.3 t/s at
  116–121 FPS. 5 GB model: 20.6–23.6 t/s at 83–116 FPS; on a LOW queue (patched build,
  `GGML_VK_QUEUE_PRIORITY_LOW=1`, pacing off) 17.7–21.2 t/s at 119–121 FPS.
- **Prefill:** the patched build with `GGML_VK_QUEUE_PRIORITY_LOW=1 GGML_VK_PACE_BUDGET_US=3000
  GGML_VK_PACE_GAP_US=0`. 17.6 GB model: 47–49 t/s at 114–121 FPS. 5 GB model: 168–191 t/s at
  115–123 FPS. Chrome scrolls at 118–120 fps. Left set, the budget also slows decode to 65–74% of
  stock (81–83% in one run), unless `GGML_VK_PACE_HEAVY_GRAPHS=1` is set with it (*Both in one
  request*, below).
- **Prefill with no pacing:** `GGML_VK_QUEUE_PRIORITY_LOW=1` alone keeps 90–97% of stock speed at
  84–105 FPS, with 16–25% of Chrome's frames late.
- **Both in one request:** the prefill settings with `GGML_VK_PACE_HEAVY_GRAPHS=1` added. The
  backend paces the prompt and leaves generation alone (§4.11). 17.6 GB model: prompt at
  46–51 t/s and 113–120 FPS, generation at the unpaced speed. `a3i-governor` in front of the
  server writes the same setting into the control block (`governor/README.md`): server with
  `GGML_VK_PACE_CTL=$XDG_RUNTIME_DIR/a3i-pace`, `a3i-governor --ctl $XDG_RUNTIME_DIR/a3i-pace`,
  clients on port 8088. After 10 s without input the governor loosens the budget to 16 ms, so
  the prompt runs at 84–85% of the unpaced speed while nobody is at the desktop, and the first
  input has a paced backend within 0.12 s (`--idle-s`, `--idle-budget-us`, §4.13). With
  `--idle-budget-us 0` pacing goes off instead: the unpaced speed, and the first input waits
  for the batch that is running, up to 1.6 s on the 5 GB model and 7.1 s on the 17.6 GB one.

- **Weights in RAM, for the 17.6 GB model and Qwen4** (§4.16): the patched server built with
  clang and `libomp`, started with `-ngl 0 -b 4096 -ub 4096 -t 8` and
  `GGML_OP_OFFLOAD_MIN_BATCH=512` beside the settings above, behind `a3i-governor`. 17.6 GB
  model: prompt 82–85 t/s at 120 FPS, generation 7.3–7.6 t/s. Qwen4: prompt 147–154 t/s at
  118 FPS, generation 15.4–15.9 t/s. That is 158% and 148% of the prompt speed with the weights
  on the GPU, and 106% and 95% of its generation. The 5 GB model stays on the GPU: 103% and
  82%. One run, at 8,192 tokens of context. `install.sh` builds this server since 12-11, and
  `a3i-llama.service` gives the setting to every model of 12 GiB or more
  (`systemd/a3i-presets`, `A3I_HYBRID_MIN_GB`). The line at 12 GiB lies between the two sizes
  measured, 5.2 and 17.6 GB; nothing between them was run.
- **Since 12-12** (§4.18): the same with `patch/ggml-vulkan-honeykrisp-tiles.patch` in the
  build, a budget of 8 ms in place of 3 (`GGML_VK_PACE_BUDGET_US=8000`, the governor's default),
  and `-tb 4` added for the models with their weights in RAM. 5 GB model: prompt 315–331 t/s at
  120 FPS, generation 19.4–20.2. 17.6 GB model: 107–110 t/s at 119 FPS, generation 7.1–7.6.
  Qwen4: 205–214 t/s at 118–119 FPS, generation 15.6–16.0. Clean desktop and beside a scrolling
  Chrome, 8,192 tokens of context. The budgets above this bullet are what was measured then;
  3 ms still works and costs 7–12% of the prompt.
- **Since 12-14** (§4.27, §4.28): `-t 6` in place of `-t 8` for the models with their weights in
  RAM, two performance cores left to the rest of the machine. The same speeds and frames on a
  quiet desktop (prompt 111 and 214 t/s, generation 7.6 and 15.6); with two cores taken by other
  programs, generation 29% faster than with eight threads.
- **At depth, since 12-14** (§4.29, §4.30): the pace patch cuts attention in rounds of the
  workgroups the GPU runs at a time. A first pass over 16,000 to 60,000 tokens of context reads
  at 88–95% of the speed before, at 112–120 FPS in the worst window with none under 110, where
  the two models with their weights in RAM fell to 82–100 FPS. No setting to make.

Measured without it (12-06):

- **Decode on the GPU, 5 GB model:** export `GGML_VK_MAX_NODES_PER_SUBMIT=2` before starting the
  stock Vulkan `llama-server`. Clean desktop: 21.6 t/s (85% of default) at 118 FPS, against 25.5 at
  14–19 (§4.8). Three nodes already drop to 87–90 FPS. With a GPU-heavy client in front, one node
  gave 40 FPS and 53% in §4.6. Prefill still stutters. Whether Unsloth Studio passes the variable
  through was not checked.
- **Prefill too, 5 GB model:** the patched build in `lab/llama-paced` with
  `GGML_VK_PACE_BUDGET_US=2000 GGML_VK_PACE_GAP_US=300`: 171–173 t/s at 109–120 FPS, decode 21 t/s
  at 117–120 (§4.8). It was a spike build of the b13019 source then; since 12-11 `install.sh`
  builds that directory and the service runs it.
- **The 17.6 GB model:** CPU-only `llama-server --device none -ngl 0 -t 8` decoded 12.0 t/s at
  116 FPS against 7.8 t/s at 14–31 FPS on Vulkan. Prefill is the price: 27 vs 71 t/s. The patched
  build's polite prefill is 33–38 t/s. Prefill there and decode on the CPU was measured on 12-11
  with preemption on (§4.16).
- **Ollama** gains nothing until it ships a Vulkan backend for arm64, and would then stutter like §4.3.

Not reproduced, so untested: the multi-second freezes. `[INFERENCE]` Studio's logged launch
(`-c 124672`, 4 slots, 40 GB resident) is a memory-pressure candidate on a 62 GiB machine.

## 10. Unknowns

- What slowed the setup between 12-14 and 12-16 (§4.48): the prompt at 73–80% and the frame
  bar missed on every model, from the first request of a boot ten minutes old. Mesa went from
  26.2.8 to 26.3.2 and Chrome from 159.0.8154.58 to .107 in one transaction five hours before;
  nothing separates the Vulkan driver, the desktop's GL side and Chrome yet. §12.2.
- What a boot's GPU halts and suspends do to the rows after them. §4.28 inferred the first from
  one boot; every row of A2–A5 came after two halts and three suspends, unrecorded then and in
  every result now (`boot`).
- What a returning session costs on disk and whether the router can serve it (§12.1): the one
  saved slot was two thirds context checkpoints, and was saved by a server without the router.
- Which frame-pacing signal the governor should use, and how fast it must react.
- What was using the GPU at 17:41 (inferred, not observed: your Chrome).
- How long the preemption flag holds up. It is a debug switch on a path marked unfinished; this
  boot logged five recovered GPU timeouts (§4.9, §4.11, §4.12), and a client killed in the
  middle of a dispatch is reported to cause one each time (§5).
- Why stock prefill on the 17.6 GB model read 21–59 FPS and then 78–98 FPS in one boot (§4.9).
- What preemption costs in decode. Stock decode read 6–19% slower than on 12-06, across boots
  and single runs; a 20% loss is reported for MoE decode on this GPU (§5).
- LOW priority beside long synthetic jobs, and everything in §4.9 beside a GPU-heavy foreground.
- The patch beside a GPU-heavy foreground, and on the mid model once nodes are classified by
  measured time and MUL_MAT_ID splits k.
- Frame-time distribution on the shipped setup, rather than 5 s FPS averages.
  §4.41 measured presentations of a separate surface on an experimental build,
  not KWin's own render timing. The 8 ms budget (§4.18) rests on the averages
  and on Chrome's share of late frames.
- The 8 ms budget on prompts of a few hundred tokens, where fewer nodes are heavy and more of
  the graph goes unpaced (§4.18). Why Qwen3.5-4B's paced prompt beside Chromium fell to 54–56 FPS
  in one gate run on the Air when 3 ms and 8 ms taking turns held 59–60 (§4.19). Other tile shapes
  on the Air's GPU, and any Mesa other than 26.2.8.
- The GPU's operating point under Asahi has been read only by power: a prompt and a token draw
  what macOS's GPU draws at 1,296 MHz (§4.24), which does not tell 1,296 from 972 MHz. Why the
  same gaps between jobs cost macOS up to 3.3× a job's time and Asahi 1.2–1.8×, with preemption
  on as without, and what Asahi's held clock costs on battery.
- What the desktop in use costs, apart: gemma read 83–86% of its quiet speed and Qwen4's GPU
  generation 63% beside the owner's own work, and the hybrid setup's CPU generation fell to
  2.5–9.1 t/s when cores were taken from its eight threads (§4.24, §4.25). Which clients took
  the GPU's time and whether a frame was late for the owner: neither was recorded. With two
  cores taken, six threads generate 29% faster than eight (§4.27); what the owner's own use
  takes, which cost more than that, and fewer threads than six, were not measured. Every Asahi
  row before 12-13 was taken on a desktop left alone or beside a scripted Chrome.
- Why a GPU timeout follows the end of an Inkling hybrid server in two of four cases, and what
  1,147 halts in two seconds do to the other clients (§4.25).
- Where Honeykrisp loses a token to KosmicKrisp: the same shaders through the same Mesa front end
  generate 1.4–1.7× faster on Apple's back end (§4.21). Why KosmicKrisp's matrix products take
  3.8–7.7× MoltenVK's time. How often Vulkan's dense path can skip whole blocks with
  Qwen4's real mask at depth (§4.45). Whether Inkling's `q8_0` generation gain holds
  for long answers at depth, and the hybrid working set on a 32 GB Mac (§4.46–§4.47).
- Why 16 sums a thread is the matmul shader's optimum: the four- and eight-warp q4_0
  shaders both ran without spilling (§4.34). Where to switch from 32 to 64 rows per
  expert (§4.39). Why the private Mesa compiler crashes on cooperative attention (§4.36).
  Why gemma still loses frames at depth on this boot when hardly any attention submission
  exceeds 16 ms (§4.40).
- Why the hybrid setup's CPU generation is 24% slower with the GPU device present than with
  `--device none` at the same context (9.7 against 12.8 t/s, §4.18). `--no-host` gets 8–9% of it
  back and costs the prompt 19–47%.
- Long context under Asahi is §4.26. Answered in §4.29 and §4.30: what held the GPU's queue the
  first time a hybrid server went to a depth was attention, submitted in parts of up to 1.9 s,
  and it is cut in rounds now. Open: a round of gemma's attention outlasts the budget past
  20,000 tokens, and whether a finer split of the cache there costs speed or memory; attention
  in rounds on a boot that loses frames to 0.6 s submissions, as §4.26's did, on the parity
  request, and on the hybrid models past 32,000 tokens; the groups of 6, 30, 30 and 30
  workgroups the GPU takes a dispatch in, and why 12 KiB of shared memory makes them wait for
  each other (§4.30); why frames fall even with short, spaced rounds (§4.41–§4.42);
  why Inkling's CPU generation falls with the context and Qwen4's does not; why that
  night read under 12-12's level on a desktop left alone.
- Agent sessions (§4.33): whether the savings from restoring a slot survive a real
  model switch and a longer history, and what two slots cost at the installed
  context per slot (§12.1, §12.5). Both were measured at 8,192 only.
- Why short prompts are slow, and cost frames on the 17.6 GB model whether paced or not (§4.11).
- Why the compute probe's latency has two modes that change from one probe process to the next
  (§4.11).
- What a second GPU client costs in general. One Chrome with two WebGPU pages cost the paced
  prompt 30–43% and generation 13–21%, at an unchanged frame rate (§4.12, one run each way).
  What the pages were drawing was not recorded.
- Whether another idle budget does better than the default of 16 ms. It is the only one put
  through the change-over; 8 and 32 ms have speeds only (§4.13).
- Thermals and battery under sustained load: not measured. On the fanless Air, unpaced generation
  beside Chromium fell from 9.3 to 6.0 t/s within half an hour (§4.14). In §4.19 NVMe and
  battery rose from 39 to 62 °C and from 33 to 47 °C over a 30-minute gate run, and a run begun
  warm read gemma's unpaced prompt a third slower; no SoC temperature is exposed.
- **Parked:** whether a proposal shortlist chosen by token frequency keeps more yield than §4.146's
  first 49,152 rows plus the last 1,024. That slice went with 3.461 → 3.333 delivered per cycle
  (§4.140, §4.147). `[INFERENCE]` Recovering all of it at the same row count and 120.89 ms a cycle
  gives about 28.6 against 27.58 tok/s. Count ids over our own corpus, always keep EOS and the control
  ids, and gather the scattered rows into one compact copy (about 84 MB at 50,176 Q6_K rows). The
  target still scores all 248,320. Only if the private drafting build gets past the desktop bar.
- IQ-quant files: not run; IQ quants are reported slow on stock Mesa. Qwen4-35B-A3B UD-Q4_K_XL: §4.15.
- Hybrid (§4.16): why the prompt speeds up on gemma and Qwen4 and slows on Inkling, and how much
  of that is `-ub 4096` rather than the offload. Which of clang, `libomp`, the CPU variants and
  the source tree makes `llama-paced-clang` generate faster on the CPU than `llama-paced`, and
  why its Qwen4 prompt is 5–8% slower. Which of Inkling's ops it sends to the GPU that the
  Unsloth tree keeps on the CPU (compute buffer 8,381 against 1,705 MiB), and whether the stock
  rows of §4.15 would read differently on upstream's tag. The hybrid setup at long context, on
  short prompts (under 512 tokens they stay on the CPU; `GGML_OP_OFFLOAD_MIN_BATCH` below 512
  was not tried) and from the idle desktop. Answered in §4.18: `-ub 4096` is most of the
  prompt's gain, and Inkling's 8.2 against 12.0 t/s is the context length and the GPU device
  being present.

## 11. Plan: from Metal to Vulkan, the Asahi half

2026-12-13, updated 12-17. The second macOS boot is §4.20–§4.23, its answers §11.2. The Asahi
work began with the clock, switches and tile shapes (§4.24, §4.25), then the context ladder,
hybrid setup and frames at depth (§4.26–§4.30). Speed comes first, context length second.
For agent work the next target is the time to finish a sequence of turns, not just the time to
read the first prompt (§11.3, A6).

### 11.1 Where the gap stands

Clean desktop. a3i is the installed setup of 12-12 (§4.18), Metal the row of §4.15. Between them
is llama.cpp's own Vulkan backend on Apple's side of the same machine (§4.21): MoltenVK for the
prompt, KosmicKrisp for generation, each the faster of the two there.

| Model | Prompt t/s, a3i | Vulkan on MoltenVK | Metal | a3i / Metal | Generation t/s, a3i | Vulkan on KosmicKrisp | Metal | a3i / Metal |
|---|---|---|---|---|---|---|---|---|
| gemma | 331.2 | 489.4 | 875.0 | 38% | 20.2 | 32.4 | 56.2 | 36% |
| Inkling | 110.3 | 91.8 | 156.1 | 71% | 7.6 | 11.5 | 6.2 | 123% |
| Qwen4 | 213.9 | 191.7 | 495.2 | 43% | 16.0 | 22.1 | 39.0 | 41% |

Inkling's Metal row has its attention on the CPU. Its op sums put a Metal that kept it on the GPU
at 242 t/s and 20.6 t/s (§4.17). Inkling and Qwen4 ship hybrid (§4.16), which is how a3i's prompt
is ahead of MoltenVK's on them.

What a batch of 512 tokens is made of since the tile patch. `[INFERENCE]` These are §4.17's
Vulkan sums with §4.18's matmul times for the shipped shape put in; no profile was taken after
the patch. Metal's times are §4.17's. The last two columns are the prompt speed against today's
if that one op class took Metal's time and nothing else changed:

| Model | Batch, ms | Matrix products: share, × Metal's time | Attention: share, × Metal's time | Attention at Metal's time | Matrix products at Metal's time |
|---|---|---|---|---|---|
| gemma | 1,537.8 | 59%, 2.2× | 36%, 3.0× | 132% | 149% |
| Inkling | 4,546.8 | 67%, 2.0× | 20%, 6.7× | 121% | 150% |
| Qwen4 | 2,221.1 | 68%, 2.5× | 13%, 1.7× | 106% | 169% |

- gemma's sum gives 332.9 t/s and the bench measured 331.2, so for the model that is all on the
  GPU the table is the batch.
- Inkling's and Qwen4's rows are of an all-GPU graph at 512 tokens. They ship with the weights in
  RAM and batches of 4,096 (§4.16), so their shares are a guide and no more.
- These attention shares are at 1,792–3,840 cells. The unit serves 65,536. At depth the share
  grows on gemma; Qwen4 has sparse attention. The ladders are §4.23 on Metal and §4.26 under
  Asahi.

What Metal's backend does, from the b13019 source (`ggml-metal/kernels/mul_mm.metal`,
`ggml-metal-ops.cpp`, `ggml-metal-fusion.cpp`), next to Vulkan's (`ggml-vulkan.cpp`):

- **The dense product** (`kernel_mul_mm`) gives a 64 × 32 block of the result to four simdgroups,
  128 threads, and walks k in steps of 32. Both operands are staged in threadgroup memory, as half
  floats by default. Each simdgroup keeps eight 8 × 8 `simdgroup_float8x8` accumulators, which is
  16 sums a thread: the number §4.18 found fastest on Honeykrisp, there with 256 threads on a
  64 × 64 block.
  The multiply is `simdgroup_multiply_accumulate`. Honeykrisp has no `VK_KHR_cooperative_matrix`
  (§5), so the Vulkan shader writes the sums out thread by thread.
- **By batch width** Metal changes kernel: simdgroup-matrix "few-row" kernels up to 16 rows where
  the weight type has one (`mul_mv_mma.metal`), mat-vec kernels for 2–8 rows, and the kernel
  above past 8.
- **Routed experts**: a first kernel gathers each expert's rows into tiles of 32
  (`kernel_mul_mm_id_map0`), then the product runs on full tiles.
- **Attention**: on Honeykrisp the Vulkan backend takes its scalar path with the defaults
  (`get_fa_tuning_params_scalar`); AMD, Intel, NVIDIA and Qualcomm have branches of their own
  there. Metal's attention kernels were not read for this plan.
- **Between ops** both backends fuse neighbours. Metal's table also has the MoE output reduction
  and GATED_DELTA_NET with its cache copy. Vulkan has parts of the former but not the latter
  (§4.44). Metal encodes independent nodes to run side by side
  (`GGML_METAL_CONCURRENCY_DISABLE` turns that off).

### 11.2 What the macOS boot answered

| | Question | Answer | In |
|---|---|---|---|
| Q1 | Does the GPU run a compute load at the same clock under both systems? | macOS reads a prompt and generates at 1,296 MHz. A calibrated job back to back takes 12–23% longer under Asahi, under the 1.3× set for taking the clock first. Asahi's clock itself is still unread; GPU power now tells it (17–37 W at the top, 1–5 W at the bottom). With gaps between jobs macOS falls to 388.8 MHz and Asahi lost less. | §4.20 |
| Q2 | How fast are llama.cpp's Vulkan shaders through Apple's compiler and driver? | Prompt: 1.3–1.8× Asahi stock, 39–59% of Metal. The gap is split: shaders 1.5–2.0×, driver 1.5–2.1× in the matrix products. Generation: no faster on MoltenVK than on Honeykrisp, 1.4–1.7× faster on KosmicKrisp, so the driver decides it. | §4.21 |
| Q3 | Which of Metal's mechanisms carry its speed? | None on the prompt (0–4% each; graph optimisation 11% on gemma). On generation four are worth 4–17% each. | §4.22 |
| Q4 | How do speed and memory move from 8k to 60k tokens of context? | Metal's gemma: prompt to 34%, generation to 68%; attention is the first op class past about 10,000 cells. Qwen4 hardly moves, by a sparse attention Metal gathers at any batch width. The Vulkan backend keeps its share of Metal's speed at depth and costs frames there even under macOS. | §4.23 |
| Q5 | What does a `q8_0` KV cache cost and save? | On Metal: nothing on Qwen4, 28–39% of gemma's generation, for 0.5–1.8 GB. | §4.23 |
| Q6 | What does one submission cost with nothing in it? | 0.014 ms. A job's fixed 0.20–0.23 ms is the round trip to a GPU with work, and Asahi's is the same size. | §4.20 |

Not run on that boot: KosmicKrisp under other tile shapes and at depth, MoltenVK at 16,000 and
60,000 tokens, Splash at depth.

### 11.3 Back under Asahi

Done on 12-13, with the desktop in use (§4.24, §4.25): the clock, the switches of b13019, and
Metal's matmul shape. The clock is the top one in both phases, so A1 is closed. No switch and
neither shape beat the setup as shipped. Done on 12-14, the desktop left alone: the depth ladder
(§4.26) and the hybrid batch from inside (§4.27); six threads for a hybrid model went through
the bench on a fresh boot and shipped (§4.28). The ladder puts the frame rate at depth before
speed: gemma loses it past 16,000 tokens in every pass, the hybrid models the first time a server
goes to a depth. On a fresh boot (§4.29) gemma keeps its frames to 60,000 tokens and the hybrid
models still lose them on a first pass, to attention submitted in parts of up to 1.9 s; cut in
rounds of the GPU's 64 workgroups in the lab build, they keep them at 89–91% of the speed. Still
to run: attention's shapes past the one tried, each through `tiles.py test` first.

**Attention in rounds shipped on 12-14** (§4.30): the owner took 5–11% of the prompt at depth as
the price; the round is measured on the same workgroups run again, 64 on all three models; the
four rows again read 88–95% of the shipped cut's speed at 112–120 FPS, a second pass as the
first, and the 16 ms budget held. `bench.py run` and gate 2 were not run with it, by the owner's
word, against §11.4's first rule. Left of it: the round that outlasts the budget on gemma past
20,000 tokens.

#### A6. Speculative generation and agent-session efficiency — measured

First pass complete (§4.31–§4.33). Keep speculation off. For returning sessions, whole-slot
restore is worth testing at the installed context and across real model switches before any
decision on persistence. For simultaneous clients, test the memory and latency trade at that
context first. Neither experiment changes the services.

Original plan, 2026-12-16. At §4.28's quiet-desktop rates Qwen4 takes as long to write one token as
to read about 14 in a long prompt. A faster matrix product helps read that prompt. On later
turns, where much of the prompt is already in the slot, the question is how often the whole
model must run to write the answer.

A draft proposes several tokens; the target checks them in one batch and accepts a prefix.
Splash logged 3.2–3.6 tokens per cycle on Inkling and 3.0–3.8 on Qwen4, with no prompt cache hits
(`lab/results/parity/splash-mid.log`, `splash-qwen4.log`, §4.15). Those are tokens per cycle,
not speedups. Splash had different kernels and a different request; no row isolated its draft.

| In order | What is already there | What to try under Asahi |
|---|---|---|
| Native multi-token prediction (MTP) | The [Qwen4 GGUF](https://unsloth.ai/docs/models/qwen4#mtp-speculative-decoding) contains the head. The shipped invocation ignores `blk.40.nextn.*` (`lab/results/parity/gate1-qwen4-parity-hybrid-clang-a3i.log`, lines 30–35). [b13019](https://github.com/ggml-org/llama.cpp/blob/b13019/src/models/qwen4exp.cpp) has the MTP graph. | Qwen4 first, no second model. Against speculation off, `--spec-type draft-mtp` with `--spec-draft-n-max` 1, then 2. Check the count drafted and accepted, not just that the file loads. |
| N-gram speculation | [llama-server](https://github.com/ggml-org/llama.cpp/blob/b13019/docs/speculative.md) can draft from earlier tokens without extra weights. This is not Qwen4's n-gram embedding table (§4.15). | `ngram-simple` and `ngram-mod` separately on code edits with repeated text, then on new code and prose where there may be nothing to copy. Keep them separate from MTP at first. |
| DFlash2 | Splash used a trained draft for each of Inkling and Qwen4 (§4.15). b13019 has `draft-dflash2` but predates the Qwen4 [vocabulary export fix](https://github.com/ggml-org/llama.cpp/pull/34791) and [choice of target layer input](https://github.com/ggml-org/llama.cpp/pull/33695). | Pair each target with its own converted draft. On Qwen4 use a converter and runtime with both fixes: the Inco draft expects the mixed attention input, not the mean of the residual streams. Compare with speculation off on the same build before comparing with MTP. |
| Multi-turn agent replay | `lab/bench.py` and `gate2.py` turn the prompt cache off to measure the work of reading a prompt. Neither measures the next turn of a conversation. | Keep the cold rows. Add a fixed sequence through the chat API: first prompt, answer, tool result, edit, then a branch from an earlier turn. Record the common token prefix, tokens reused and tokens evaluated, time to first token and to the end of each turn and the session. Separate tool time from server time. |
| Persistent prefix cache, RAM and SSD | A loaded model reuses a prefix in memory; unloading it loses that cache. [Slot save and restore](https://github.com/ggml-org/llama.cpp/blob/b13019/tools/server/README.md) with `--slot-save-path` saves a slot, not oMLX's shared blocks (§5). | Compare a warm turn, a cold return after a model switch or restart, and a restored slot. Check the rendered prefix first: persistence cannot fix a changed beginning. Count bytes, restore time and prompt work saved. Consider bounded shared blocks only if whole slots miss useful shared prefixes. Keep saved state private and discard it on incompatible model or state changes. |
| Continuous batching | The unit gives one model one slot (`--parallel 1`). Several clients need not mean several copies of the model. | Compare two requests queued at one slot with two slots on the same model, including a short request arriving during a long one. Hold context per slot fixed; report peak memory, queue time, each client's first token and generation rate, combined t/s and frames. A gain in combined t/s alone is not a faster interactive turn. |

Keep the shipped hybrid split as the control. `[INFERENCE]` A verification batch of a few tokens
falls below `GGML_OP_OFFLOAD_MIN_BATCH=512` (§4.16), so a faster GPU prompt need not make that
batch faster. Record where draft and target ran, tokens delivered per target pass, time spent
drafting and verifying, and generation t/s including both. Check greedy output against the
undrafted target and investigate divergences; include sampled coding and tool calls at the
client's settings. A high acceptance rate alone is not a win. Keep §11.4's speed and frame
bars. The session rows supplement the cold bench; they do not replace it.

#### A2. Driver and compiler — cooperative matrices measured

12-17, §4.34–§4.36: the private driver needed eight warps to clear the product bar
and scalar attention to run gemma. Keep Fedora's driver. Before testing any
successor on a server, check the `node_1208` reproducer, the exported products and attention
against the CPU and the weighted product gain again. For the hybrid models the next shader
question is the routed product on realistic expert IDs, not another dense tile alone.

Original plan, 12-14. Read
[omacom/mesa PR #6](https://github.com/omacom/mesa/pull/6) as it stands now; build it, the Asahi
Vulkan driver alone, into a prefix of its own under `deps/`, at night; point `test-backend-ops`
and nothing else at it with `VK_DRIVER_FILES`: `test -o MUL_MAT` against the CPU backend first,
then the matrix products through `perop.py` and `tiles.py`. A whole batch through `bench.py tune`
only if the products gain 1.3× an op or more. The desktop's driver is not touched, and a3i
shipping a driver of its own is asked for first.

Read on 12-14, from the source and a server's log, nothing run: Honeykrisp reports no accelerated
integer dot product (`int dot: 0`), so quantised weights take the float shader, `mul_mm.comp`,
with a loader that stages them in shared memory as half floats, and not `mul_mmq.comp`. That
shader already walks k in steps of 32 with both operands staged, as Metal's kernel does, and
upstream keeps its k loop rolled on Honeykrisp (`ggml_vk_roll_bk_loop`). `[INFERENCE]` What is
left of Metal's dense product is `simdgroup_multiply_accumulate`, which under Vulkan is the
shader's `COOPMAT` path and needs `VK_KHR_cooperative_matrix` of the driver (§5). The integer
path forced on in the lab build has not been tried.

#### A3. Shaders — first pass measured

12-17, §4.37–§4.42. Use the recorded expert IDs, not the eight-expert synthetic case,
to choose the tile. The 128 × 32 tile helps short hybrid prompts, not the full parity
prompt. Neither the unpadded nor paired dense kernel beat the shipped one. Subgroup
RMS normalisation saved under half a millisecond of unfused ops per token on gemma.
Eight query rows on the wide attention head improved frames at depth but did not keep
them. The queue and frame trace (§4.41) separates the long waits for windowed
attention and its neighbours from the presentation gaps during wide attention.
The 250 µs gap between wide-head rounds missed the frame bar; stop there.
Open: the crossover and frame tests of §4.39 and the comparison on MoltenVK
on a later macOS boot.

#### A4. Generation on the GPU — order and fusion questions answered

12-17, §4.43–§4.44. Keep Vulkan's order on Gemma. Qwen4 lacks both complete
fusions but already has paths for parts of the reduction. Neither justifies
a new GPU experiment for the shipped setup. The larger gap to KosmicKrisp
remains; the change of barrier word in §4.35 moved small ops without a new
graph order. No end-to-end gain inferred.

#### A5. Context — cache and capacity measured

12-17, §4.45–§4.47. Keep f16 and the existing context tiers. `q8_0`
cleared correctness and the prompt speed bar but not Gemma's generation
bar. Both hybrids generated faster; neither held the frame floor. The
capacity itself did not slow the parity request; the depth actually read
did. A shorter global limit would remove useful context without establishing
that Inkling fits on a 32 GB machine.

#### A0. Original Asahi work from Q1 and Q4

The original questions follow. Results are in §4.24–§4.30; attention shapes beyond §4.25
remain open under A3.

- **Clock.** A fresh `run.py` calibration and the duty rows of §4.20 with `vkprobe load`, with
  `macsmc_hwmon`'s `Total System Power` and `AC Input Power` sampled beside them, and the same
  two readings through a prompt and through generation on the installed setup, gemma and Qwen4.
  Against §4.20's scale, 17–37 W of GPU power at 1,296 MHz and 1–5 W at 388.8–650 MHz, the
  difference from the idle desktop says which clock each phase runs at. Generation is the phase
  to watch: its GPU work is thousands of small submissions with the CPU between them, and
  KosmicKrisp runs the same token in 0.59–0.71× Honeykrisp's time (§4.21). Whether a job still
  takes longer after a gap with preemption on.
- **Depth.** The ladder of §4.23 on the installed setup (`bench.py` with `corpus-long.txt`, the
  same token counts), three models, clean desktop and beside Chrome, es2gears beside it. The
  first rung is the parity request at `-c 65536` against `-c 8192`: the unit serves 65,536 and
  every bench was at 8,192. Server memory, the GPU heap (`GGML_VK_MEMORY_LOGGER`), GPU timeouts
  and OOM in the kernel log. On gemma, whether the pace patch still holds the frame rate when one
  attention dispatch runs over 32,768 cells: on MoltenVK that dispatch cost `frames` 142 ms. On
  Qwen4, what the Vulkan backend's sparse attention does with a real mask. This closes §10's
  "≥32k".
- **The hybrid batch from inside.** `GGML_VK_PERF_LOGGER=1` and `GGML_SCHED_DEBUG=2` on the
  shipped setting, Inkling and Qwen4: the GPU's op time against the wall time of a 4,096-token
  batch, and the splits between CPU and GPU. §4.17 profiled all-GPU graphs at 512.
- **Attention's knobs.** `lab/perop/tiles-env.patch` gets overrides for what
  `get_fa_tuning_params_scalar` returns (`block_rows`, `block_cols`, `row_split`,
  `workgroup_size`, `d_split`, `shmem_staging`); `tiles.py` with `TILES_OPS=FLASH_ATTN_EXT` at
  4k and 32k cells. §4.18 tried the four attention switches and no shape.
- **Metal's matmul shape as a tile**: `BLOCK_SIZE` 128, `BM` × `BN` 64 × 32, `WM` × `WN` 32 × 16,
  `WMITER`, `TM`, `TN` 1, 4, 4, which is four warps and 16 sums a thread. It needs the workgroup
  denominators to follow `BM` × `BN`, which the lab patch does not do yet. §4.18 changed the
  warps on a fixed 64 × 64 block, so this is not one of its shapes.
- **Switches of b13019 not tried here**, by `bench.py tune`: `-ngl -1 --cpu-moe`, alone and with
  `--moe-cache-mib`, against `-ngl 0` for Inkling and Qwen4; `GGML_VK_DISABLE_FUSION` and
  `GGML_VK_DISABLE_GRAPH_OPTIMIZE` as the twins of §4.22, on generation, where Metal's own were
  worth 16–17%.

#### Standing and order of work

| | Standing | Work | Bound |
|---|---|---|---|
| A1. Operating point | Closed (§4.24): a prompt and a token draw what macOS's GPU draws at 1,296 MHz. Was: not first on the prompt, the sustained job being 1.12–1.23× macOS's; open for generation until A0's power reading. | If a phase draws the power of a low clock: read what `drivers/gpu/drm/asahi` hands the firmware's controller and set it beside `results/metal/macos-sgx-ioreg.txt`. Then one change at a time, measured by `burn`, the bench, gate 2, power and temperature. A change to the device tree, the kernel or the boot chain is asked for first. | 1,296 MHz, where macOS runs both phases |
| A6. Speculative generation and agent sessions | Measured (§4.31–§4.33). No general win from drafting. Whole slots recovered the prefix. | Small CPU verification batches and their differing greedy outputs; slot persistence and two clients at the installed context. | Time to finish the same work, at §11.4's frames |
| A2. Driver and compiler | Private driver measured (§4.34–§4.36). Eight warps help cooperative matrices too. The barrier word accounts for most of the small-op gain. | Compiler failure on attention; remaining cost of small ops between driver and kernel. Per-op comparison with the MoltenVK tile in `lab/results/mesa/products.csv`. | §4.21's MoltenVK column on the prompt, its KosmicKrisp column on a token |
| A3. Shaders | Shipped dense tile stands. Routed products with recorded IDs, dense variants, attention, RMS_NORM and frames measured (§4.37–§4.42). Stop the gap experiment. | Short hybrid requests. Test against the CPU before timing one change at a time. The same variant on MoltenVK on a later macOS boot separates shader gains from the driver. | §4.17's Metal column |
| A4. Generation on the GPU | Orders replayed, two fusion paths traced (§4.43–§4.44). | Keep Vulkan's Gemma order. No port of the two Qwen4 fusions for CPU generation. | KosmicKrisp's token: 32.4 and 22.1 t/s |
| A5. Context | Depth ladder (§4.26–§4.30), `q8_0` vs f16 on Metal (§4.23) and Asahi (§4.45–§4.47). Keep f16 and `A3I_CTX` tiers. | Before changing a boundary, measure Inkling on 32 GB. Persistent slots are A6. | 95% of f16 speed, frames and the ladder |

### 11.4 Rules

- **Nothing ships from a per-op number.** A change reaches `patch/` or `systemd/` through
  `lab/bench.py run <date>`, at the frames of 12-12 (es2gears 118–120 FPS in the worst window,
  0.2–1.1% of Chrome's frames late while the prompt is read), with its `### Measured` table in
  `CHANGELOG.md`.
- A line of work that moves no model's bench by 5% in one sitting is written up in §4 and joins
  the rejected list. For the delivery phase, §12.5 specifies which workload
  must gain and which checks still apply to every release.
- Two rounds a cell for a first look, three for anything a README quotes. One run is said to be
  one run.
- Not in this plan: anything on the rejected list (`AGENTS.md`); whether a3i does anything on
  macOS, which §4.15 left open; the MacBook Air.
- A change to how the pacer cuts a dispatch is read in the trace on a prompt of a minute before
  it is given a long one: the one that was not held the model server for 31 minutes at a seventh
  of the speed (§4.29).
- The machine is its owner's daily laptop and is in use during the runs. A row taken beside that
  use is a row; it says what was at work beside the server. A shape or switch that has not been
  tried before is tried small and tested first (§4.25): the lab shares the GPU with the desktop
  it is there to protect.

### 11.5 Agent cache continuity: a replay after A0

**Question.** How much of the wait between tool calls is time spent reading the same prompt
again, and what does that reread cost the desktop? §4.23 measures speed at depth. This is a
different axis: how much of that depth the server has to evaluate. Keep the cold tests cold:
`lab/run.py` sends `cache_prompt: false` for its probe and `lab/parity.py` rejects cache hits.

**One macOS trace, 2026-12-18.** M1 Max 64 GB, omp 19.8.2 with four tools, oMLX and Splash
M1 1.8.2-m1, the Qwen3.8 27B target and DFlash2 draft of the
[Pi voxel run](lab/README.md#voxel-holiday-card-macos-agent-workload-2026-12-18).
Same prompt, thinking off, 32,768 context, 16,384 max output, compaction at 24,576.
Pi opened at 1,647 input tokens, omp at 6,575. omp read the neighbouring Pi card and used
its Playwright installation. Not a blind comparison of the two agents.

**Isolation for repeat runs.** Separate working directories are not a sandbox. Before
starting either agent, give it a fresh writable workspace and a private home, temporary
directory and browser profile. Mount only the task inputs and the same read-only tools
and browser dependencies. Deny access to sibling projects, prior sessions, shared
scratch files and other runs' browser or package caches. Keep the same model endpoint
and network policy. From inside each sandbox, check that a sibling canary cannot be
listed or read by either the agent's file tools or a shell, and that Chromium and FFmpeg
work. Record the checks with the run. Test deliberate access to a reference separately.

| Splash request | Input | Cached prefix | Input less cached | Time to first token | Decode t/s |
|---|---:|---:|---:|---:|---:|
| 132, after Snapcompact | 19,195 | 6,400 | 12,795 | 84.9 s | 22.8 |
| 139, warm tool continuation | 23,534 | 23,424 | 110 | 1.7 s | 30.5 |
| 141, generate the handoff | 23,184 | 0 | 23,184 | 150.4 s | 19.5 |
| 142, resume after handoff | 12,439 | 6,400 | 6,039 | 39.0 s | 21.9 |

The longer input in 139 returned its first token about 50 times sooner than 132. The
difference column is arithmetic, not a count of GPU work: Splash also reports deduplication
(64 tokens on 132). Do not count a token as saved twice. These are different requests, not
a controlled speedup, and not a Metal to Honeykrisp ratio.

Count the pause through the first token of the resumed task. Snapcompact archived text
locally (20,122 characters, no image frames) in about 2 s, then came the 84.9 s wait.
omp estimated 24,688 → 18,570 tokens. The next compaction, a model handoff, cost 240 s
including its own 150.4 s to first token, then 39.0 s to resume. It left more room:
25,255 → 11,663 by omp's count. Use the server's next input, not the agent's estimate,
for cache accounting. Include the summary request in total work, not just the turns the
operator sees.

**Proposed lab replay (gate 4, not a release gate).** Start with a client recorder, no
governor change. After §11.3's depth ladder, on the installed single-slot server:

1. Freeze a short, shareable sequence of rendered inputs: system and tools, short reply,
   code, appended tool results, then a rewritten history and two more turns. Include a
   summary request between the old and new prefixes in a separate branch. Replay fixed
   messages, not each run's generated answer. Keep screenshots in a separate multimodal
   cell where supported. Record model, GGUF, chat template, context, KV type, batch,
   offload and pacing. Validate the common prefix in tokens, not characters.
2. Warm the weights, start each sequence with an empty slot and verify zero reuse. Pair
   reuse enabled with `cache_prompt: false` on the same inputs and output budget; verify
   the counters, not just the switch. Hold the model resident. Include an early prefix
   change as a miss control. Run clean and beside scrolling Chrome, with es2gears in
   both. Follow §11.4 for repeats. Keep live end-to-end runs separate from the replay.
3. Timestamp request start, first content token (not an empty stream event) and finish
   on one monotonic clock. Save the final llama-server `timings`: `cache_n`, `prompt_n`,
   `prompt_ms`, `predicted_n`, `predicted_ms`. Reuse over a run is
   `sum(cache_n) / sum(cache_n + prompt_n)`. Report new tokens evaluated, prefill and
   decode t/s, first-token latency by phase, compaction-to-resume time and whole-task
   wall time. Show individual observations until there are enough turns for median and
   p95. Separate model loads, queueing and browser time from prefill.
4. Align those intervals with deltas of the pace block's submits, busy and idle time,
   worst 5 s FPS, longest frame gap where available, Chrome late frames, memory
   headroom, power and temperature. Mark browser rendering and video encoding separately.
   The operator saw no stalls during the Mac capture; there is no frame trace to compare
   against. Test whether the worst windows coincide with prefix rebuilds.

**Added from the trace by request (§4.54).** The replay's sequence also carries:

- A summary in both shapes: the history as a new prompt, and the same request appended to the
  cached conversation. On the Mac the first cost 150.4 s to the first token and appended requests
  of that depth 3.7–4.6 s.
- A history edit behind the last turn at a known token (one old tool result replaced by a line),
  and a rewritten history that keeps the system prompt and tools, at two prefix sizes (about
  1,500 and 6,400 tokens). Record `cache_n` against the true common prefix: the difference is what
  a missing checkpoint costs (§4.53). If it is the whole prefix, try a checkpoint at the end of
  the fixed prefix before anything else.
- An unrelated short request (a title, 600 tokens) between two turns, on the unit's single slot
  with its prompt cache in RAM, and the same request arriving during a turn. Report the next
  turn's reuse and each request's wait.
- A screenshot's cost in tokens and seconds where the model takes images.
- The recorder writes one line a request in the shape of Splash's: input, reused, common prefix,
  a reason (appended, changed at token k, unrelated), time to first token with the queue apart,
  rates, and the worst frame window. Long reads are listed by cause, not averaged.
- First the matched number §4.54 lacks: a Qwen3.8 27B GGUF on the shipped setup, the parity
  request and 192 tokens, all on the GPU and hybrid. Planned in §11.6.

**What to expose if useful.** Last request's prefix reuse, new tokens, time to first token
and decode rate beside the Plasma widget's pace budget. Label completed measurements as
such. `--metrics` is off in the unit; its aggregate prompt and speculative draft/accept
counters can cross-check a lab run but cannot locate a prefix break. Log counts, not
prompts, in service telemetry. A reason for a miss needs a backend observation.

**[INFERENCE]** Preserving stable prefixes could narrow the perceived latency gap on warm
turns without making a single Vulkan dispatch faster. Test that before changing policy.
Keep §4.11's heavy-graph decision in the backend and the governor's active/idle budgets.
Do not reinstate `/slots` polling. If a rebuild needs a different budget, the earliest
useful signal is the matched prefix after tokenization and before prefill, not the previous
request's hit rate. Compare at equal desktop responsiveness under §11.4.

### 11.6 Qwen3.8 27B under Asahi: matching the macOS boot

2026-12-18, planned under macOS and run under Asahi (§4.57). `bench.py` has the key `qwen38`
for `tune` alone. All GPU won step 2 on total time and went to steps 3 and 4, not into the unit.

**Question.** What the shipped setup does with the model of §4.54: prompt and generation t/s on
the parity request, the first token of that trace's long reads, and the frames beside them, which
the Mac did not record. And which setup the model wants: it is dense, 16.4 GiB, and
`a3i-presets` would start it hybrid, a split chosen on two routed models (§4.16).

**Beside what.** Splash on the Mac, another engine, quantisation, KV type and a draft: a row
beside, not parity.

| | Mac, §4.54 |
|---|---|
| Long reads, t/s | 135–185, 156 over the sixteen |
| First token, 6,575 tokens from nothing | 37.6 s |
| First token, 23,184 tokens from nothing | 150.4 s |
| Generation, drafted, 4.6 tokens a cycle | 24.5 t/s |
| Generation, one token a step | about 9.3 t/s `[INFERENCE]`, not measured |
| Under Asahi so far: Ollama on the CPU (§4.2) | 18.0 and 3.0 t/s |

**The file.** `unsloth/Qwen3.8-27B-GGUF` at `4af51b3542f775b0a8e4b310bfb3f17e01c306c9`,
`Qwen3.8-27B-UD-Q4_K_XL.gguf`, 17,659,407,264 bytes, SHA-256
`2a5f3565f39cf885103da591182c1266da64745737b42b452fd3e675369f1211` (the Hub's listing on 12-18),
the quantisation of the other two large models. In `~/models` the router lists it and the widget
shows it; that is what a user who fetched it would have.

```sh
mkdir -p ~/models/Qwen3.8-27B-GGUF && cd ~/models/Qwen3.8-27B-GGUF
curl -q --fail --location --continue-at - -O \
  https://huggingface.co/unsloth/Qwen3.8-27B-GGUF/resolve/4af51b3542f775b0a8e4b310bfb3f17e01c306c9/Qwen3.8-27B-UD-Q4_K_XL.gguf
sha256sum Qwen3.8-27B-UD-Q4_K_XL.gguf
```

**Before the first request.** Verify the file above. Keep the governor running. Open
`lab/console.py` at `http://127.0.0.1:18737/` in Tern with Reduce Motion on (§4.50): `tune`
runs on port 18733 with its own control file, so the installed dashboard on 8088 does not see
its requests. Release the router's loaded model through the governor before loading a lab
model (§4.51). Record the power source at the start and any known changes during the run,
the boot's age, suspends and halts, and what else was at work beside the server.

**Steps**, from `lab/`, two rounds a cell (§11.4), each read before the next is started:

1. **Does b13019 load it.** The previous Asahi row (§4.2) was Ollama's engine.
   `python3 bench.py tune qwen38 cpu:device=none,ngl=0,c=8192,chars=2000,n=16`. If it does
   not load, the run ends there and is written up; the llama.cpp reference is not moved for a lab
   model.
2. **The matched number, small first.** The parity request, 3,046 tokens of prompt by Qwen4's
   count and 192 generated, at 8,192:
   `python3 bench.py tune qwen38 hyb8k:c=8192 gpu8k:setup=gpu,c=8192`. All on the GPU is an
   untried shape at this size: 16.4 GiB of weights in a heap of half the RAM, the lab's servers
   having no `HK_SYSMEM`. Read `mem_available_gb`, the kernel log's GPU lines and `boot.gpu_halts`
   after its first round before the second.
3. **Generation long enough for its frames.** The faster setup of step 2 (both, if within 5%):
   `python3 bench.py tune qwen38 gen:c=8192,n=512` (with `setup=gpu` if that won).
4. **The trace's reads at the trace's window**, clean and beside Chrome, on that setup:
   `BENCH_BLOCKS=clean,scroll python3 bench.py tune qwen38 r6k:setup=gpu,c=32768,tokens=6575,n=64 r13k:setup=gpu,c=32768,tokens=12795,n=64 r23k:setup=gpu,c=32768,tokens=23184,n=64`.
   These are read from nothing. The Mac's 12,795 were read from 6,400 to 19,195, so that rung
   compares by rate and the other two by seconds as well.
5. **The unit's context**, if step 4 left memory: `python3 bench.py tune qwen38 shipped`, the
   parity request at 65,536.

Step 4 took 1 h 46 min for the four passes, with warm-up and the two idle readings. Step 1
warms up with the full parity prompt on the CPU before its two short requests.

**Stop.** A GPU halt or a kill for want of memory ends the arm it came in; the other arm goes on.
A server that has run away gets a budget of 0 in the control file before it is stopped (§4.29). A
row slower than its neighbours is first put against the GPU mailbox's interrupt rate
(`lab/results/tern/a3i-damage.sh`). Keep the row; a repeat for a condition is a separate run.

**What each outcome sends next.**

| Outcome | Next |
|---|---|
| The prompt at 135 t/s or more with the frames kept | The read is level with the Mac's on this model. §11.5's replay runs on it: the distance is generation and rebuilds |
| The prompt well under, or the frames lost by 23,184 | The per-op profile of this model (`perop.py` needs it as a parity model first) before any replay: a dense 27B puts its time in other products than the routed models |
| All on the GPU faster than hybrid by 5% or more, clean and beside Chrome | `A3I_HYBRID_MIN_GB` decides by size alone: a rule by architecture is the question, through `bench.py run` on the three shipped models before the presets change |
| Generation near 9 t/s | Level with the Mac's undrafted step; what is missing is the draft. Whether this GGUF carries an MTP head is read from its metadata, then §4.32's question on it: a verification batch's cost by its width |
| Generation near 3–5 t/s | The token's own path first (§4.17's decode profile), as for Inkling |

**Not in this run.** Drafting, the slot cache, the replay of §11.5, `bench.py run` (the model is
none of the three it quotes), and offering the model in `install.sh`: that needs rows of a quoting
kind and the owner's word.

**Under macOS, before the boot: taken, §4.55.** llama.cpp's Metal on the same GGUF reads the
parity prompt at 80.0 t/s and generates at 7.3 t/s, 6,575 tokens in 83.4 s and 23,184 in 320.0 s.
That is the bar for steps 2 and 4; Splash's 135 t/s in the table above is the further one.

**Record.** `lab/results/bench/tune-qwen38.json`, the server logs, the comparison in §4
and the run in `lab/README.md`. This is the first measurement of B6 (§13.1).

## 12. Delivery plan: from A1–A6 to B1–B4

2026-12-17, reordered the same evening after §4.48. **B2 came first and is
closed** (§4.49–§4.51): from 12-16 the shipped setup read a prompt at 73–80% of
its speed and under its frame bar, every candidate below was judged against a
control in that state, and the cause was the terminal's animations beside the
server, not the driver. Now **B1**: the largest saving for an agent
came from not reading the same tokens again, and it needs B2's baseline for
its frame gate. B3 tests two changes separately, once their gains are restated
against that baseline. B4 can proceed without changing the installed driver,
and may get its first case from B2. B5 (§12.7, planned 12-18) is the
dashboard the governor serves, opened from the panel widget.

### 12.1 B1. Persistent session caching

**Shipped opt-in on 12-17 (§4.52):** `install.sh --slot-cache GB`, or the panel widget's switch.
Step 1 at 65,536 on all three models with frames and halts is §4.53: a return of 60,000 tokens
comes back in 4.4–19.4 s against 535–1,076 s cold, at 103–118 FPS, with no halt. A branch before
the saved point reuses nothing (no checkpoint there); one round, nobody at the desktop.

**First release target: an opt-in return to a conversation through the governor.**
After a Qwen4 restart, restoring a whole slot reused 1,696 of 1,730 tokens.
Time to first token fell from 16.59 / 16.55 s cold to 1.42 / 1.85 s including
restore. Both paths also took about 12.5 s to load the model. The saved slot
was 374 MB. Two rounds at 8,192, beside a scrolling Chrome (§4.33).

1. Extend `lab/session.py` to the installed 65,536-token slot. Compare a warm
   turn, a cold return and a restored return after both a restart and a switch
   to another model and back. Vary the length of the shared prefix and include
   an edit that branches before the saved point. Count the cost of saving on
   the outgoing turn as well as loading, restoring and finishing the next one.
2. Start with llama.cpp's whole-slot save and restore, not a new cache format.
   Keep files private to the user, isolate sessions, bound disk use, evict old
   entries and provide a way to clear them. Persist nothing by default.
3. Restore only compatible state: same weights, runtime, context and cache
   settings, and an exact match of the rendered token prefix. A miss, changed
   template, corrupt file or interrupted save must leave a cold request usable.
   Check token reuse, tool calls and replies against the warm session. Never
   restore one client's state into another's conversation.

Ship only if the returning session finishes sooner including persistence costs,
with no correctness or frame regression. A warm conversation must not pay for
a disk round trip on every turn.

**What §4.33 does not yet carry** (§4.48), to settle in step 1 before the
governor is touched:

- **One model, one prefix, one server.** Qwen4, 1,730 tokens, a slot of 8,192,
  `llama-server -m`. Run all three models: gemma's cache is on the GPU, and
  Inkling's generation already falls with depth (§4.26).
- **The file's size is not a size a token.** Two thirds of the 357 MiB were
  four checkpoints of Qwen4's recurrent state, and the server keeps up to 32
  (§4.33). Measure bytes, save and restore times against turns and against
  depth, per model, before any bound on disk use is chosen.
- **The router.** The unit has no `--slot-save-path`. The router sends a POST
  to the model named in its body, so `/slots/0?action=save` must name one
  (`server-models.cpp`, `proxy_post`). With `--models-max 1` the model's
  server ends when another model is asked for: the save has to be made
  before that request is forwarded, which only the governor is placed to see,
  or at the end of every turn, which the last paragraph rules out for large
  files. A restart or an update of the units ends it too.
- **The governor reads no request today.** `forward()` streams the body
  through unread. B1 has it read the model and the messages and compare
  rendered prefixes: decide there whether that belongs in a single-file
  proxy or beside it.
- **Compatibility is all ours.** llama.cpp's restore checks the file's magic
  and version, the token count against the slot and the architecture's name
  (`llama-context.cpp`, `state_seq_load_file`), not the weights, the
  quantisation or the cache type.
- **The control.** `session.py` ran with `--cache-ram 0`. The unit runs the
  server's default, 8,192 MiB of prompt cache in RAM with idle slots saved to
  it. What that already gives a conversation that returns to a loaded model
  is the row to beat, and it costs no code.
- **Halts.** B1's workload ends a model's server at every switch. All three
  GPU halts of the boot of 12-16 followed the end of a server (§4.48), as
  those of §4.25, §4.26 and §4.29 did. Count them by switch
  (`boot.gpu_halts`): a feature that raises the number of halts a day does
  not ship on its speed.

### 12.2 B2. The driver A/B, first

**Is it Mesa 26.3.2?** The 12-14 bench read 329.8, 111.1 and 214.4 t/s at
118–120 FPS on 26.2.8 (§4.28). Since 26.3.2 the same request reads 73–80% of
that at 104–114 FPS on three lab builds and, in one round, through the
installed services, from a boot ten minutes old onwards (§4.48). The request
was the same; the driver, Chrome and the builds were not. Nothing is
attributed yet. In the next session, in this order:

1. **The second driver, privately.** Fedora's own
   `mesa-vulkan-drivers-26.2.8-1.fc45`, the binary of 12-14, unpacked under
   `deps/` and not installed, with a copy of its ICD file that names the
   unpacked `libvulkan_asahi.so`; if the package can no longer be had, Mesa
   26.2.8 built by `lab/README.md`'s recipe for A2. Through that ICD,
   `test-backend-ops test -o MUL_MAT` and `-o FLASH_ATTN_EXT` against the CPU
   before any timing (§11.4).
2. **A fresh boot, nothing suspended, no halt.** `bench.py run <date>`: the
   installed binary on the installed driver at the unit's context, clean,
   beside Chrome and through the installed units. This is also the bench
   attention in rounds has owed since 12-14 (§4.30).
3. **The same boot**: `BENCH_ICD=<the 26.2.8 ICD> bench.py run <date>-mesa2628`.
   The server alone gets the driver, never the session; `server_libs` in the
   result says which library it loaded. Then the first arm's lab blocks
   again, so that drift between the arms shows.

   **Done 12-17 (§4.49): both arms slow, the same by request and by op.
   Not the server's driver. `gate0.py` and `run.py synthetic` match the
   preempted runs of 12-07. Next: the desktop's side, which needs the owner
   (step 4's second branch).**

   **Found 12-17 (§4.50): the terminal's working animations, 60 frames a
   second beside the server. With Reduce Motion on, gemma is back at 98% of
   12-14's prompt and 100% of its generation.**

   **Closed 12-17 (§4.51): `bench.py run` with the terminal still reads
   96–98% of 12-14's prompt and 97–100% of its generation on all three
   models. Of step 5, the scrolling Chrome is in that run and the long
   Gemma prompt reads 171.1 t/s at 93 FPS: the speed is back and the frames
   at depth are not, and that leaves B2 as a question of its own.**
4. **Read it.**
   - The 26.2.8 arm is back at 12-14's level and the 26.3.2 arm is not: it
     is the server's Vulkan driver. Then the nine products of §4.48 and the
     rest on both drivers by `mesa.py`, the tile shapes again on 26.3.2 by
     `tiles.py` (each through `tiles.py test` first: sixteen warps failed
     against the CPU on 26.3.2, §4.34), and a reproducer for Mesa, which is
     B4's first case. The README and the changelog say which Mesa their
     numbers are of, and `install.sh` says so when it finds another.
   - Both arms are slow: not the server's driver. `gate0.py` again, which
     needs no model: if its frames and duty have moved since §4.7, the
     desktop's side has. Putting the desktop's Mesa or Chrome back for a
     sitting changes the owner's desktop and is asked for first.
   - The speed returns and the frames do not: both, and each as above.
5. **Then what B2 was before**: the same after ordinary use, the scrolling
   Chrome, and the long Gemma prompt of §4.40, which held 119 FPS at 32,000
   tokens on 12-14 (§4.30). Keep busy-desktop rows.

- Record boot age, Mesa and kernel versions, other CPU use, power, GPU events,
  worst windows, Chrome lateness and Wayland presentation gaps. Timestamp
  probe and server shutdown separately: §4.47's timeout followed the answer.
- Compare driver revisions privately with the same workload and boot. Change
  one variable at a time. Deliver a reproducer and a matched control for any
  fix. If a control misses the frame bar, report it; do not lower the bar.

### 12.3 B3. Adaptive inference

**12-19 update.** The Inkling screen below is complete (§4.105):
correct recall and file, just over 5% less wall, below the frame bar.
The routed screen (§4.106) gained at 512, not reliably above it,
also below the frame bar. The original hypotheses follow.

**Select by the work the model actually runs.** Keep the two experiments
independent, with the shipped setting as the control.

| Candidate | Evidence | Decision test |
|---|---|---|
| Narrow tile for quantised routed products only | At 516 new tokens, +17.6% on Qwen4 and +8.8% on Inkling; neither parity prompt gained 5% (§4.39). | Find the crossover above 1,024 rows. Compare consecutive short requests and cached tool turns with the same number of **new** tokens. Check both sides of the 512-token offload boundary and the crossover. Leave CPU batches, dense products and wider batches alone. |
| `q8_0` keys and values for hybrid models | Generation +11.7% on Inkling and +5.9% on Qwen4, but no 5% saving on the complete 8,000-token request. Gemma generation lost 9.7% (§4.47). | Start with Inkling, short prompts and long replies. Reverse the order of the servers, test at depth, check recall and tool use against f16, and measure total turn time, memory and frames. Choose the cache at model load, not halfway through a session. Keep Gemma on f16. |

Test each new shape against the CPU first. Require a gain on the intended
workload without sacrificing the long prompt or desktop. Do not infer that
a smaller cache makes Inkling safe on 32 GB (§4.46).

Both rows' evidence was taken against controls at 74–76% of the shipped
prompt speed (§4.48), and is thinner than its percentages: +17.6% is +13.5%
against the better of two baseline rounds 7% apart, with unchanged CPU
generation drifting 19% across the same servers (§4.39), and Qwen4's +5.9%
is +8.8% in one round and +3.0% in the other (§4.47). Measure both again
after B2, against a control at the level B2 settles. One that then moves its
workload by less than 5% joins the rejected list (§11.4).

### 12.4 B4. Upstream Mesa collaboration

**Deliver reproducible cases upstream, not a private Mesa distribution.**
On Gemma the private driver **and** eight-warp tile gained 21–25% on the
prompt and 6.6–6.7% on generation over Fedora's 26.3.2 that day, which is
98% and 84% of what the shipped setup read on 26.2.8 (§4.36, §4.48): until
B2 says where 26.3.2 stands, that is a loss recovered and not a gain.
Cooperative attention crashed in the host compiler; the working server used
scalar attention (§4.34–§4.36).

- If B2 finds the Vulkan driver: the regression from 26.2.8 to 26.3.2 on the
  shipped shaders is the first case to deliver, with the per-op products on
  both and the two libraries' hashes. It costs every llama.cpp user of
  Honeykrisp, not a3i alone. `[INFERENCE]`
- The shipped tile is chosen only where the driver has no cooperative
  matrices (`!device->coopmat_support`). A Fedora Mesa that exposes them
  switches every installation to b13019's four warps, which lost to the
  PR's own scalar path on both MoE models (§4.34). The eight-warp
  cooperative tile has to be in `patch/` before such a driver is in Fedora,
  through §11.4.
- Give Mesa the unpaced `node_1208` reproducer, exact revisions, build flags,
  device information and compiler backtrace. Separately report the G13X
  barrier comparison with flush policy held fixed (§4.35).
- Give llama.cpp the four- versus eight-warp product comparison and CPU
  checks. Distinguish the tile's contribution from the driver's.
- Retest a proposed fix in a private prefix: compiler reproducer, numerical
  checks, then the paced server on all three models. Keep Fedora's driver
  installed. A successful compile or a faster isolated op is not a release.

### 12.5 Release gates by workload

Name the workload and primary measure **before** the run. Apply §11.4's 5%
speed criterion to that workload, not to an unrelated phase. A session cache
must save time on a return; it need not accelerate a cold matrix product.
Keep the cold bench as a regression check, the existing frame requirements,
and the measured changelog for shipping performance changes.

| Workload | What to compare |
|---|---|
| Cold prompt and generation | `lab/bench.py run <date>` at the unit's context: through the lab's governor, clean and beside Chrome, and through the installed units; prompt and generation t/s separately. The driver, the boot's age, suspends and halts and the loaded libraries are in the result (§4.48) |
| Returning agent | Time to first token and to finish the same work, including model switches and persistence; tokens reused, bytes written and read |
| Short tool calls and edits | Time to finish a sequence of turns, tool correctness, new tokens evaluated and frames across consecutive requests |
| Concurrent clients | Queue, first token and finish for **each** client, including the cost to the first; one versus two slots at equal context per slot (§4.33) |
| Long context | Time to first token and generation rate by depth, memory available, swap, GPU faults and OOM; distinguish reserved capacity from tokens read (§4.46) |

Report the control and candidate together, including failed cells. Keep §11.4's
round counts and safety rules. A gain in combined throughput alone does not
justify delaying an interactive request. A control is first set beside the
newest `bench.py run` of the same request: a candidate's gain over a control
that has itself fallen is said to be that.

### 12.6 Not in B1–B4

From the brief (§2) and the first shape (§7), neither built nor planned
here. Whether they are dropped is the owner's to say:

- **The Ollama API.** `llama-server` speaks OpenAI's and Anthropic's; Alpaca
  and other Ollama clients cannot use a3i.
- **Voice.** Named as a workload; nothing was measured for it.
- **A closed loop on frame pacing.** The budget is fixed at 8 ms in use and
  16 ms idle. A GPU-heavy foreground was never put beside the shipped setup
  (§10), and B2's loss of frames is the first case where a loop would have
  had something to do.

### 12.7 B5. The a3i dashboard, served by the governor

Planned 12-18. `lab/console.py` (lab/README.md, Instruments) showed a run as
cards: speed with bars on a scale and a curve per prompt size, insights over
the rows, the texts as they stream, a theme switch. The owner wants the same
surface for whoever runs a3i, opened from the panel widget. The lab console
cannot be it: it reads only what the lab scripts keep in
`lab/results/.progress*`, and an installation runs no lab script.
Every request of an installation passes through the governor, so the
governor serves the page and is its source.

**What the dashboard shows, and from where:**

| Card | Source | Lab console |
|---|---|---|
| Speed, prompt and generation, a curve per prompt size | each completion's `timings`, read by the governor from the answer it passes back | `progress.timed` |
| Pacing: submissions, share of time busy, longest submission, histogram | the control block (`submits`, `busy_us`, `idle_us`, `max_us`, `hist[16]`), read per poll; rates from the change between polls | none |
| Desktop: in use or idle, the budget in force | `/a3i/status` as the widget reads it | none |
| Model, context, slot cache | the router's `/models`, `/a3i/status` | the run's script |
| Insights | the console's rules over the rows, plus pacing ones (busy share, longest submission over the budget) | `console.insights` |
| Texts: the prompt and the answer in flight | the request body and the answer, as they pass | `.progress-prompt.txt`, `.progress-response.txt` |
| Frames, GPU clock | none on an installation: no frame counter runs there, and the GPU's clock cannot be read under Asahi (§4.20) | `macos/frames`, es2gears, `gpufreq` |

The longest submission stands where the frame rate stood. That it tracks
lost frames on the desktop is `[INFERENCE]` until D1's check below.

**Done so far.** D1's code, 12-18 under macOS: `GET /a3i/requests` and `hist`
in `/a3i/status`. The governor builds on macOS without idle detection; in
front of the Metal server on gemma, all six completion routes
(`/completion`, `/v1/chat/completions`, `/v1/messages`, each streamed and
not) were recorded with their `timings`, `/tokenize` was not, `since`
returned the later ids, and a stream at temperature 0 read the same
through the governor as direct. The chat and Anthropic routes do carry
`timings` on b13019, streamed too. D1's speed and frame check is left for
the next Asahi boot.

D2, 12-18 under macOS: `governor/src/dashboard.html` at `/a3i/dashboard`,
and `lab/console.py` serving it. The insights moved into the page, one
implementation for both sources, with three more: the share of prompt tokens
taken from the cache, the paced submissions at or over the budget since the
page opened, and the longest since the server started. The pacing card is the
governor's alone; frames and the GPU's clock are the lab's.

D3, 12-18 under macOS: `GET /a3i/live`, the completion in flight with its
prompt and its answer as it arrives, on by default, `--no-texts` to turn it
off. With texts on, the governor reads every completion's request body
whole and parses every line of its answer, where D1 parsed only the line
with `timings`: D1's speed check under Asahi is taken with texts on, the
default.

D1's check, 12-18 under Asahi, closed by the governor's CPU time rather than
an A/B: the bench's rates are the server's own `timings`, which the governor
can move only by taking CPU from it, and over three minutes of streamed
requests with texts on it used under a second (`ps`). `bench.py installed`
runs on this boot (`2026-12-18-d1`, `-d1-notexts`) moved with the desktop
beside them, 0.3–0.7 cores, by more than any such cost. D4, the same
evening: the widget's Dashboard button, installed and in the popup's screenshots.
Released as v2026.12.18.6; B5 is done.

**Steps, each committed and checked before the next:**

1. **D1. Governor: requests and pacing as data.** The answer of a
   completion (`/completion`, `/v1/chat/completions`, `/v1/messages`,
   streamed or not) is passed through a body wrapper that hands each piece
   on unchanged and keeps the last `timings` it sees; non-streamed answers
   carry them in the body, streamed ones in the last event (`[INFERENCE]`
   for the chat and Anthropic routes on b13019: D1 reads them first). A
   ring of the last 500 records (time, model, prompt and generated tokens,
   both rates, cached tokens) behind a `tokio::sync::Mutex`, as the slot
   cache's `checked` is. `GET /a3i/requests?since=<id>` returns the records
   after an id; `/a3i/status` gains `hist`. Check: `cargo check`, `clippy`;
   under Asahi, `bench.py installed <date>` against 12-17-c's installed
   block (§4.51), where the wrapper's cost on a streamed answer must stay
   under §11.4's 5%, and the longest submission read beside the frame
   windows of that run, to settle the `[INFERENCE]` above.
2. **D2. One page for both.** `lab/console.html` moves to
   `governor/src/dashboard.html`, built in with `include_str!` as
   `chat.html` is, and served at `GET /a3i/dashboard`. A card is drawn when
   its data is there: frames and GPU clock from the lab, pacing from the
   governor. `lab/console.py` serves the same file, so the lab and the
   installation keep one page. Check: the page in a browser from both
   sources, at a rail's width and a wide one, light and dark.
3. **D3. Texts.** `GET /a3i/live?offset=<n>` gives the request in flight
   and its answer so far, held in memory only, never written to disk.
   The governor listens on 127.0.0.1 (`--listen`), so only the machine's own
   users see them. On by default (the owner, 12-18: localhost only), with a
   governor option to turn them off. Check: a streamed and a non-streamed chat
   seen whole on the card.
4. **D4. The widget's button.** An `IconButton` beside Chat in the popup's
   row (`plasmoid/package/contents/ui/main.qml`), opening
   `baseUrl + "/a3i/dashboard"`; enabled while the governor answers, not only
   with a model loaded, so a load in progress can be watched. Check: the
   popup's screenshot in `plasmoid/screenshots/`, the button opening the
   page under Plasma.
5. **Release.** A `CHANGELOG.md` entry under Added (the dashboard, its
   button, D3's option if there is one), the routes in `governor/README.md`
   and the root README, then a tag with the owner's word. No `### Measured`
   table unless D1's check moves speed.

Not in B5: history across restarts of the governor (the ring is memory
only), and frame counting on an installation.

## 13. Roadmap after the dashboard: working with an agent

**Direction, 2026-12-19.** Make local inference on Asahi competitive with
macOS on the same Mac, while keeping the desktop usable. Qwen3.8 was
chosen for a particular comparison (§11.6). Neither its availability on
both boots nor Splash's tuning for it gives it priority.

- **Which setup should someone use?** Hold the task and acceptance criteria
  fixed. Each platform can use its best model and runtime. For an agent,
  count time to the first usable result and to correct completion, including
  reasoning, tools, retries and reloads. Record failures and desktop impact.
  A faster wrong answer loses (§4.56). A model without a Metal row can win.
- **What costs Asahi time?** Hold weights, quantisation, context and work
  fixed where possible to isolate the platform gap (§11.1). Use these
  comparisons to choose what to fix, not which models may compete. A win
  from switching models is useful, but is not a backend speedup.

Choose the next change by time or missed frames it could save on real work.
Prefer a fix that helps several models when the benefit is comparable.
A model-specific path earns its place by a better result on Asahi, not by
matching the way another engine gets there. Keep the gates in §11.4 and §12.5.

**Original order, 2026-12-18. B6 first.** The time from a tool result to the next useful
answer, and the frames the desktop loses while waiting. The cold numbers
stay cold: they measure the cost of a read, not how often an agent pays it.
B7 and B8 start from the same model profile; neither is a prerequisite for
improving a conversation. B9 needs presentation times, not just the pacing
card. §11.4 and §12.5 apply throughout: name the workload first, two rounds
for a first look, three for a quoted number, at least 5% on the intended
work before shipping a speed change. Keep the cold bench, correctness and
desktop gates. No change of installed driver, preset or cache policy from
a lab row.

### 13.1 B6. Where the wait between turns goes

**12-19 result.** A title can replace the useful state on disk even
when it is still in RAM. The preview's opt-in second record and exact
verification-tail rollback fixed that case (§4.84, §4.87, §4.89,
§4.95–4.96, §4.104). Retain the tool calls and relevant result lines
in a handoff. The proxy does not rewrite conversations. §4.98 found
a missed answer with a summary alone, not a cache bug. §4.100 crossed
both retention thresholds without losing the matching system prefix.
These are fixed text replays under the 65,536 engine, not a live-agent
comparison of two client compaction policies or a screenshot workload.

On the Mac, 92.4% of input tokens reused still left 45% of the model's time
in prefill. Sixteen of 159 requests accounted for 61% of it (§4.54). In the
Asahi boot repair, generation alone took 74% of elapsed time (§4.56). A
cache percentage cannot tell those workloads apart.

1. **Qwen3.8 parity (§11.6), measured §4.57.** Match §4.55's b13019, GGUF, corpus, lengths
   and contexts. Compare hybrid against all GPU: the size rule that picks
   hybrid for this dense 27B was measured on two routed models. Choose by
   time to finish the same request, with prompt and generation shown apart,
   and check frames, memory and halts. Splash is a reference, not the control:
   different weights, cache, Neural Engine work and drafting. A slow phase
   goes to the per-op profile before choosing a kernel to change.
2. **Account for a wait.** Extend `lab/session.py` first, then the shared
   dashboard (§12.7). On one monotonic clock: send, admission where observed,
   first useful stream delta (text, reasoning or tool call, not a role or
   progress event), finish. Distinguish time to a sampled token from time to
   a visible answer. A non-streamed reply gives no client first-token time.
   Report model load, slot save and restore, prefill and generation separately
   where measured. Do not call the unexplained remainder a queue.
3. **Account for a miss.** On the selected state, record the common token
   prefix including generated tokens, the point actually resumed from, and
   the tokens evaluated. Distinguish a changed suffix from matching tokens
   read again after rollback, and the one token needed for logits on a full
   match. Name the source (live slot, RAM, disk or cold) and checkpoint
   decision only when observed. Loading a file does not mean its tokens
   were reused. b13019 already makes these decisions in `server-slot-sched.cpp`
   and `server-context.cpp`; `timings` alone gives `cache_n` and `prompt_n`,
   not the cause. No prompt comparison by the governor, no `/slots` polling.
   Keep installation telemetry counts and times in memory, independent of
   `--no-texts`. Show the expensive requests by cause and model, not just
   the mean hit rate.
4. **Gate 4 (§11.5).** Fixed chat turns, not a fresh agent answer as each
   arm's next input. Warm continuation, old tool result replaced, summary as
   a fresh prompt versus appended, compaction retaining the system and tools,
   a title request between and during turns, switch and return. Compare the
   agent's 32,768 and 65,536 policies separately from the engine's capacity:
   Splash started with 256K (`lab/results/voxel/splash-requests.log`), the
   agents compacted at 24,576. Count the summary through the first resumed
   token, the end of the task, tool correctness, memory, worst frame windows
   and late Chrome frames. An isolated live agent run is a different result.
5. **Change one decision.** If the history changed, test preserving the
   prefix in the client. If matching tokens were lost, locate the checkpoint
   or selection decision first. A whole-slot return already works (§4.53);
   more files or shared blocks need a measured miss that they would fix.

Two controls matter. §4.53's halfway branch was on raw token ids. In chat
b13019 can checkpoint at user-message boundaries: §4.33's branch matched
1,701 and resumed at 1,698. Also `server_prompt_cache::find_better` skips
a RAM candidate retaining less than a quarter of its **old** tokens. With
6,400 shared tokens the boundary is 25,600 old tokens; with 1,536 it is
6,144. Test both sides after a side request, with the unit's RAM cache on
(§4.33 had it off). This is not a general cutoff on a live slot, nor evidence
that a particular compaction missed.

**Built, 12-18.** The installed page and the model server report the phases,
first streamed output, context, common prefix, reuse and checkpoint positions.
The governor groups the last 500 measured completions into sessions. A session
is a display grouping, not a cache key. The server keeps the first user
boundary within the checkpoint limit and chooses between a live and saved
prompt by how far it can resume, rather than just by the fraction shared.
A slot already being ejected is not a candidate for the next turn, even
before the worker has exited.

**Correctness check, not Gate 4** (`lab/results/slots/b6-smoke.log`).
Gemma E4B, one 8,192-token slot, four checkpoints, 256 MiB prompt cache,
private router and governor. A title between two turns: the second turn
took 1,844 tokens from RAM. A history rewrite matched 182 and resumed at
178. Immediately after eject, the next turn loaded the saved slot, matched
201 and resumed at 194. The last two requests overlapped; start order and
completion order differ. No speed or frame comparison. The fixed replay
of §11.5 is separate.

### 13.2 B7. Dense products and the driver

**Release decision, 2026-12-19.** After the handback the owner approved
`v2026.12.19` for the short-turn gains **despite** the desktop misses.
This is an exception for this release, not a change to §11.4's bars or
permission for another benchmark session. The normal installer carries
the measured runtime on b13019, not the private Mesa, profiling or test
harness changes. See [Short agent turns](README.md#short-agent-turns).

**Next sprint: desktop responsiveness.** Keep the 118 FPS worst-window
and 1.1% late-reading limits. Distinguish §4.108's loss with no paced
submits from §4.100's long-read stalls. Join the client timestamps to
compositor deadlines, rendering and scanout before another pacing
change (§13.4). Keep the same completed tasks, foreground work and
cold regression. Track §4.88's two halts separately; no client was
identified.

Start with the misses across Gemma, Inkling and Qwen4 (§4.101) as well
as Qwen3.8. Pick the workload that best isolates the delay. For example,
a long read on GPU-resident Gemma and a hybrid turn with no paced submits
exercise different paths. Check a proposed common fix on both before
calling it general. The B7 work order below is historical.

#### Original qualification decision

**Handback, 2026-12-19. The one-session run approval is spent.**
At handback the build was a local preview. The implementation through `c6dcd73b31`
is built locally. The rest of the evidence follows it. No live unit,
kernel, preset or driver change. §4.108 records exit and live state.
The original work order below is historical.

#### Reproducing the private measurements

The following describes the isolated lab setup, not the installed service.
Leave the installed router empty. `./lab/a3i-preview` for the ARM
path. `./lab/a3i-preview --short --mtp` for the fastest measured
turns on the pinned Qwen3.8 27B. Use `http://127.0.0.1:18735/v1`;
Ctrl-C closes the private pair. The installed service stays at 8088.
`--remember` additionally saves recoverable conversation data in
a separate 8 GiB cache. Off by default. Source update and rollback
were exercised in isolation, not deployed (§4.92, §4.102).

| Decision | Evidence |
|---|---|
| Keep Fedora and hybrid. Accelerate short reads rather than move generation to the GPU. | §4.69–4.80. The late updates had already left the probe. ARM panels alone removed nearly half the wait on the two file returns (§4.97). |
| Offer earlier dense offload and embedded drafting separately. | §4.81–4.86, §4.102–4.103, §4.108. Same correct calls and full file; clean wall 116.82 → 24.08 s and 62.83 → 20.24 s. Either option can change greedy answers. |
| Keep one longer text state behind a title, not a second worker. | §4.84, §4.87, §4.89, §4.95–4.96, §4.104. 407 positions actually reused after eject; 31.38 → 20.81 s including reload. |
| Retain tool evidence at compaction. Limit partial buffers and the first dense cut. | §4.98–4.100, §4.107. A summary alone failed. The 5,991-token abort is repaired; 6,393 of 6,396 matching tokens survived compaction above 25K. |
| Do not enable the alternate KV format, routed tile, DFlash2 or private driver. | §4.69, §4.82, §4.105–4.106. No combined evidence of speed, correctness and acceptable frames. |

**Blocker: desktop responsiveness.** Three cold models on the exact
candidate and unchanged live controls (§4.101), matched short turns,
disk return and even drafting without a paced submit missed §11.4.
Two GPU halts after the last answer of one shipped scrolling control
stopped the lab (§4.88). No client identified. The lab now drains
its frame clients; no further halts observed. This was the reason
for holding the preview at handback. The next useful distinction is time spent
after the update leaves the client (§13.4), not another blind sweep
of gaps or an assumed speed ratio to Splash.

#### Original brief (completed session, not run approval)

**Finish with a user-visible improvement, not an instrument.** The goal
is a faster useful answer on a desktop the owner can still use. Prefer
a faster Qwen3.8 turn that holds the desktop, delivered through a3i's
normal model path. A shader that speeds up only a private all-GPU lab
server is not that product. Neither is a dashboard diagnosis alone.
Run approval is not approval to change the live installation, publish,
tag or push the next session's work. Leave a locally committed candidate
for the owner to review and ship.

#### Original product gates

1. **Start from the evidence.** §4.66 and §4.68 are complete. Start with
   the frame-cycle question below. Use the archives to verify the join
   before the first live capture. Then run it, read it and act on it
   without another go. Do not spend the session improving a probe once
   it can distinguish the decisions at hand.
2. **Test the decision.** If the client is late to submit, separate
   that from delay after submission. If frames are lost with work
   already queued, locate the delay before changing pacing. If the
   severe stalls don't recur, keep that result and move on. Do not
   chase a cleaner desktop. Compare a single change to the real
   baseline on identical work. For Qwen3.8 that includes the shipped
   hybrid, not only PR default versus packed. Include active use,
   scrolling and the actual model selection path.
3. **Follow the strongest result.** If B7 cannot beat the installed
   path at acceptable frames, keep the lab result and move to an
   evidence-backed product change rather than stopping to ask. Two
   leads already on Fedora: narrow routed products for short turns
   (§12.3), or preserving more of a conversation on return (§13.1,
   Gate 4). Pick by measured time saved on real turns; don't launch
   every matrix. Keep failed rows and change course when they rule
   something out. No speculative decoding without §13.3's width test.
4. **Qualify the deliverable.** Name the workload and primary measure
   before timing. Apply §11.4 and §12.5. Test the exact candidate,
   including how it is selected and how unsupported cases stay on the
   working path. Verify updates and rollback in isolation. A private
   build does not become the installed baseline: `bench.py run`'s
   `installed` block measures the live services, and `BENCH_ICD` skips
   that block. Record which binaries and driver actually ran. No credit
   for a gate that was not run on the candidate.
5. **Hand back.** Commit each whole change locally, including its
   evidence. Finish with the runnable product, what changed for the
   user, how to try it and roll it back, matched numbers, gate results,
   limitations, and the release decision. Update the user docs and
   changelog, including `### Measured` for speed changes. Mark this
   session's approval spent here and in `AGENTS.md` at handback. If a
   safety stop or external dependency blocks one path, do safe work on
   the others. If none can ship, identify the actual blocker and the
   best verified result; never lower a bar or call a lab win a release.

The packed q5_K shader cut isolated product time by 21.5% (§4.64).
It matched 34/34 CPU cases across both arms and all 27 greedy IDs
through EOS, with **5,174 actual packed decode dispatches** (§4.65).
Generation was **11.0% / 10.9% faster**, but the worst whole window
generating was **48.4 / 48.7 FPS** packed. The installed hybrid generates
on CPU. The target here is the **all-GPU lab server**, not the installed
preset.

Read §4.62 for the frame method, §4.64–§4.68 for the change and the
native trace, and `lab/README.md` “B7 native compute timestamps”. The table below
is an index, **not a list of runs to repeat**. Use the existing local
builds.

#### Why the original B7 brief chose this path

The owner wants a shorter turn **and** a usable desktop. Fedora Honeykrisp
already runs GPU inference. The private driver adds native cooperative
matrices, not GPU support itself. On this M1 Max, **reading and producing
a token take different paths**. Dense Qwen3.8 27B UD-Q4_K_XL (`qwen38`,
`~/models/Qwen3.8-27B-GGUF/`), not the routed Qwen4, is the target.

| Local commit | What is established | Evidence under `lab/results/` |
|---|---|---|
| `01873e6609` | B6 cache decisions, event socket and dashboard running locally, not a release (§13.1) | `slots/b6-smoke.log` |
| `1fdac02b75` | §4.58: one lab server, four driver settings. Native `simd_matrix_fmadd16` in the PR disassembly. **Scalar attention** on all four | `b7/traced/smoke.json`, `b7/traced/coop8-small.log.gz` |
| `0f59e77ce7` | §4.59: 142/142 CPU checks. Products are 88.8% of the isolated Vulkan prompt sum and 78.4% of the token. Hybrid sends 493 wide prompt products to Vulkan and generates entirely on CPU. All GPU sends all 497 one-column generation products to Vulkan's `ggml_vk_mul_mat_vec_q_f16`, **not** the cooperative tile | `perop/qwen38/{asahi.json,table.md,placement.json,gpu.nodes,hybrid.nodes}`; input `lab/perop/qwen38.ops` |
| `2b9e4a0334` | §4.60: 19 shapes, 95.4% of prompt product time. Weighted 1.338× Fedora, 1.234× PR scalar. Passed the 1.3× **product** gate only | `b7/qwen38-products/{products.json,products.csv}` |
| `5fa224e7b1` | §4.61: greedy 27/27 IDs through EOS. Prompt +21.3% without / +13.6% with scrolling; generation −6.2% / −10.8%. **Neither driver passed desktop** | `b7/qwen38-turn/turn.json`, `run.log` and `gate1-*.log` in that directory |
| `9ca8e8d0b9` instrument | §4.62: one Fedora trace. All 95 decode steps had long presentation gaps before the final spin. Host waits cover 98.4% of decode; not a GPU timeline | `b7/qwen38-queue/{smoke.json,stats.json,queue.gz,frames.gz}` |
| `fc21da1b6b` instrument | §4.63: same PR, 40/40 CPU matches, identical vector paths. Default / full word 174.38 / 177.37 ms on 446 products. No frame comparison | `b7/qwen38-barrier/{products.json,products.csv,test-default.stderr}` |
| `99e6051c16` instrument | §4.64: same PR, 12/12 CPU matches. q5_K products 90.69 → 71.16 ms on 195 nodes. Same grid, fewer loads, no spills | `b7/qwen38-q5/{products.json,products.csv,test-*.log,test-*.stderr}` |
| `6f7a40eff8` instrument | §4.65: 34/34 CPU layout and shape checks, 27/27 greedy IDs through EOS. Both modules exercised in the packed server | `b7/qwen38-qualify/qualify.json`, `layouts-*` and `gate1-qwen38-greedy-*.log.gz` |
| `8c3ae6776b`, `cf57841cd3` instrument | §4.66: 19.70 ms saved per generation step in both orders. Long probe gaps fell, still 90% late. First control rejoined offline, not repeated | `b7/qwen38-speed/` (first control and original error), `b7/qwen38-speed-finish/` (comparison and remaining three), `speed.json`, `frames-*.gz`, logs |
| `000254b670` instrument | §4.67–§4.68: 1,615 firmware command pairs, 99.10% of decode wall inside stock commands, 231 whole presentation pairs inside single commands. No long generation gaps in this trace | `b7/qwen38-cdm/{smoke.json,stats.json,cdm.gz,queue.gz,frames.gz}`, logs |

§4.61 was all GPU, context 8,192, 3,046 uncached in, 192 out. All 64
generation windows below 85 FPS, even on Fedora. Chrome late generating:
40.2 / 46.7% Fedora, 67.1 / 61.4% PR. **Not an isolated driver regression:**
0.42–0.67 other cores on Fedora vs 2.67–4.18 on the PR, AC throughout.
§4.57 saw the generation loss too (`bench/tune-qwen38.json`, `gpu8k`).
The PR's faster prompt is real in these rows; neither the product gain nor
the slower token explains the frame loss. §4.61 did not capture queue or
presentation timestamps. Do not infer GPU occupancy from FPS or host time.

#### First question: which part of the probe's frame cycle was late? (answered in §4.69)

Start offline with §4.68 and `lab/wlvsync.c`. The server submitted
ahead. There were presentations inside compute commands, but neither
the probe nor the command stamps say when the compositor ran. The
96 × 96 client draws **on a frame callback**. A presentation gap can
include a late callback, client scheduling, time before the commit
reaches the compositor, rendering and scanout. The current log has only
the last event. Late intervals here mostly lasted about 20.8 ms; don't
round them to an integer number of missed refreshes.

Design the smallest optional lab observation to join the local callback,
commit and presentation or discard of the **same update**. Check the
Wayland protocol's clocks and ordering. Distinguish callback receipt
from the compositor's send, a queued client request from a socket flush,
and feedback receipt from the presentation timestamp. Keep the existing
probe and §4.62 hashes intact. Verify the join offline including discarded
and outstanding feedback. Don't add a round trip, a wait or any change
to how often the client draws to time it.

Record dashboard visibility beside the run, not as a switch to sweep.
§4.50's damage and mailbox readings are context, not proof about §4.68.
Never close a dashboard to take a measurement. Keep the first observation
separate from any change of pacing or driver.

#### What must stay fixed

- **Qualified path.** `lab/b7-server --qualify` adds
  `perop/b7-qualify.patch` on §4.64's stack. The 16-byte descriptor
  alignment does not guarantee four-float batch alignment. Select on
  `d_Y.offset` and `stride_batch_y` after copies. At two modulo four
  retain the original `vec2` shader; at odd float strides stage the
  inputs on both arms. See §4.65. A different shader needs its own
  CPU and greedy checks. Do not time the traced correctness logs.
- **Barrier.** Same PR binary `88f0e7d74193…`, matrix setting and
  launch policy. In `f852e0958e`'s `src/asahi/vulkan/hk_device.c`, G13X
  tracks dependencies by default and does not defer flushes. Leave
  `HK_PERFTEST` and `HK_CDM_DEFER_FLUSH` unset. In `hk_cmd_dispatch.c`,
  `hk_cdm_cache_flush` normally reaches `libagx/libagx_dgc.h`'s
  `agx_cdm_barrier` on non-sparse G13X (`0x17f`). §4.63 compared that
  with `HK_CDM_BARRIER_MASK=1048575` (`0xfffff`) on the test child alone.
  An explicit nonzero mask precedes the sparse-resource safety check.
  Never force a reduced mask. The harness repeats writes to the same
  output; `ggml_vk_build_graph` checks overlapping writes and
  `ggml_vk_sync_buffers` records a pipeline barrier. That is not a
  count of flushes in a token graph. No blanket decode pacing, extra
  FINE fences, or repeat of §4.42's failed fixed gap.
- **Driver delivery is later.** An optional private Honeykrisp for the
  inference process alone, Fedora fallback, rollback and visible loaded
  driver/path are a possible destination, not approval to ship. Prefer
  upstream support (§12.4). [omacom/mesa #6](https://github.com/omacom/mesa/pull/6)
  remains unqualified. Keep cooperative attention off: `node_1208` on
  Gemma crashed the host compiler in `agx_preprocess_nir`, not the GPU
  (§4.36, `lab/results/mesa/attention-trace.log`). Reproducer and compiler
  fix separate. B8 drafting waits for §13.3's width evidence.

#### Run contract for the completed session

- Work locally. Stage changes in isolation: the live units are linked
  to this checkout. Do not run the installer against the owner's system
  (it follows release tags), change the installed driver, kernel, units,
  presets or governor, or restart the desktop. No sudo or reboot.
  Ignored local inputs:
  `deps/b7/drivers.json`, `deps/b7/{server,qualify}/{build.txt,bin/}`,
  the two `qualify` SPIR-V files named in its manifest and
  `deps/b7/trace/frames`. If missing, see `lab/README.md` “B7” for
  `python3 honeykrisp.py`, `./b7-server`, `./b7-server --qualify` and
  `./b7-server --trace`. Reuse verified inputs. Measured Mesa base
  `7cda7850ed`, PR `f852e0958e`; never follow a moving branch.
- `bench.py tune qwen38` defaults to **hybrid**. `b7_turn.py` compares
  drivers and `b7_qualify.py` checks correctness. Neither is next.
  Only the lab server child gets `VK_DRIVER_FILES`, its private shader
  cache and the CDM observer via `LD_PRELOAD`; never export them to
  the session, governor, KWin or Chrome.
- Check live state, not yesterday's PIDs. Keep the governor up and
  `http://127.0.0.1:8088/a3i/dashboard` open in Tern, Reduce Motion on.
  For a lab server reuse or start `python3 console.py` from `lab/` and
  open `http://127.0.0.1:18737/` before running; 8088 cannot see lab
  requests. Announce the run; don't wait for an acknowledgement. Use
  `progress` and `python3 progress.py note '<decision>'` so the console
  explains the work in flight. Check `/a3i/requests` for active work
  and `/v1/models` for router state. Unload an idle router model through
  the governor first and restore it on exit, including failure. Never
  interrupt live work or run competing GPU arms concurrently.
- Use fresh labels, keep failures, record AC/battery, concurrent work,
  dashboard visibility, loaded library hashes and boot counters. Use
  repeats to answer a specific question, not to remove confounds. A
  halt, GPU fault, timeout or OOM ends the arm. For a runaway write
  budget zero to **the lab's** `gate1.CTL` before stopping it, never
  the installed file. Preserve the logs, diagnose before resuming and
  never loop on a failing workload.
- New shapes need CPU agreement before timing; new shader paths need
  greedy agreement too. Follow `AGENTS.md`'s backend checks before
  timing a new dispatch cut. Speed bar: ≥5% on the named workload,
  ≥118 FPS worst window and ≤1.1% late Chrome frames reading. Two
  rounds for a first look, three for quoted numbers. Include the cold
  `python3 bench.py run <fresh-label>` regression check on all three
  shipped models. Keep results and logs with `lab/README.md`, the
  next §4 entry (start at §4.69), §8 and this handoff; commit locally.


### 13.3 B8. What a verification pass costs

**12-19 result.** Measured first on the original CPU and GPU and
then with the four-column panel (§4.77, §4.79). The latter made
verification economical. §4.81–4.83 and §4.86 compared actual draft,
rejection and verification costs. Embedded MTP with three proposals
is an option on the pinned Qwen3.8 file. DFlash2 needed another model
without a 5% advantage over MTP on the matched edit, code and tool
work together. Both changed prose. No external draft in the preview.

Before adding a draft, feed fixed continuations to the same target at widths
1, 2, 4, 8 and 16, on CPU and GPU. Record actual placement, time per pass
including synchronisation, logits and greedy differences (§4.31). The
Metal log of the parity GGUF reports unused `blk.64.nextn.*` tensors
(`lab/results/metal/gate1-qwen38-qwen38-metal.log`); this does not establish
a working MTP path. Try native MTP, then DFlash2 separately, only if a pass
can cost less than generating the tokens it would deliver. Include draft
work, rejected proposals and replays, and test code, prose and tool calls.
Tokens per cycle alone did not predict speed on the hybrids (§4.32).

### 13.4 B9. Frames during an unavoidable rebuild

**12-19 result.** See §4.69 and §4.98–4.101. Avoiding a rebuild helped
more than shortening the longest wait. The preview now bounds partial
buffers by the device's actual storage range and no longer starts a
large, unlearned dense dispatch with at most two parts. The longest
wait in the minute trace fell from 98.7 to 24.4 ms. The desktop still
missed the bar. No new controller or attention cut. The next missing
timestamp is on the compositor side: which rendering deadline and
scanout did a sent update actually reach? A client send is not that
timestamp. Do not infer a cure from a smaller dispatch.

Join Gate 4's rebuilds to actual presentations as in §4.41. Long gaps
clustered in runs of wide attention even when every intersecting submission
was under budget. Neither the longest submission nor a hit rate measures
frames. Locate the delay relative to compositor work before changing the
pacer. Do not repeat §4.42's fixed gap. Compare any adaptive policy against
the shipped active and idle budgets at equal work, including a cold first
visit, a return and a foreground GPU workload. A faster answer that stalls
the desktop is not a win.

### 13.5 Qwen4 sysop handoff

**The one-session 12-20 run authorization is spent.** §§4.109–4.117
record the controls, rejected settings, private regression and shutdown.
After handback the owner requested the 128 threshold as an experimental
opt-in for `v2026.12.20`. The desktop bars stand. No default speed
change. No new machine run authorized.

12-20. **Keep reliability and speed separate.** The governor changes
and missing-path fix belong together (§4.112). No model, cache-limit,
service, driver, kernel or pacing default changed. A missing directory
no longer blocks a worker. A saved file is not a backup. If the file
or its compatible build disappears, the client must provide history.
Check `/a3i/requests` for `disk_restore`, `source`, `matched`, `reused`,
`read`, `reread`, `tool_result`, `first_ms`, `first_kind`,
`first_tool_ms` and `wall_ms`. See [the governor's examples](governor/README.md#why-was-my-last-tool-turn-slow).

- **B3, opt-in only.** With the original worker and a lower
  inherited floor, time after a tool result fell substantially, not
  because more tokens were reused or fewer were written (§4.110).
  The 78-position graph still had CPU products but its other work
  changed. Do not lower the router's global floor. The private model-bound
  selector reproduced the direction and failed Chrome (§4.113).
  [A3I_QWEN4_SHORT](README.md#qwen4-short-offload) defaults to 0. It
  selects that threshold alone for the verified two-shard hybrid worker
  with normal pacing and idle detection. The three-round numbers are
  §4.110's fixed-budget comparison, not a new run of the release selector.
  §4.116 tested `local`, **not** 128. Full cold and installed qualification
  of the opt-in remains open.
- **ARM.** Grouping work within each expert kept the outputs bitwise
  identical (§4.114). Allowing no optional weight offload on the
  short graph lowered the pooled late fraction in the screen, not
  consistently the wall compared with grouping alone. The combined
  policy got closest to the intended experience on the scrolling
  returns (§4.115). It did not fix opening reads or qualify for release.
  The 65,536 engine here saw a 2,076–2,767-token synthetic conversation,
  not the owner's history and not a claim at 60,000 tokens.
- **B9.** No evidence for a fixed gap, another dispatch cut or a
  decode campaign. First join a sent probe update to KWin's selected
  refresh, scene/render start and completion, fence readiness and
  scanout. Can we account for the missed updates on a short CPU
  graph separately from the GPU-heavy opening? §4.111 only establishes
  the client side. A capture needs the owner's permission and a useful
  locally available clock join. Stop if those events cannot be joined,
  or on the first new GPU fault, halt, timeout or OOM. No justification
  for an unattended eight-hour sweep before that. Keep the same calls,
  output lengths, Chrome foreground and §11.4/§12.5 bars. §14 is a
  separate offline track.

[Private turn and recovery previews](lab/README.md#private-turn-and-recovery-previews).
The lab flags, builds and private ports are not part of the installer.
Stopping the preview is rollback; no unit edits. No live benchmarks
are authorized by these instructions.

## 14. Hardware calibration and the a3i agent skill

**C1–C5: [offline replay](lab/README.md#offline-gate-2-replay),
[discovery and planning](lab/README.md#offline-discovery-and-planning),
[supervised comparison](lab/README.md#supervised-calibration),
[local profiles](lab/README.md#local-calibration-profiles) and
[evidence review](lab/README.md#sharing-calibration-evidence).
No live qualification.** This is a separate track from §13.4, not a change
to its bars or permission to run experiments. A person with a different
compatible Mac should be able to clone a3i and ask an agent to tune it.
They should get a reason to keep the defaults, a reversible local
improvement, or a precise account of what remains untested. The project
should be able to learn from all three.

### 14.1 Division of work

Put the repeatable decisions in a Python 3 standard-library controller
(`lab/calibrate.py`). The plan gives it discovery, compatibility checks,
allowed experiments, resource limits, measurements, verdicts, application
and rollback. Reuse the lab; do not build a second benchmark suite.
The same recorded inputs and policy version must give the same decision
without an agent, network access or the original machine.

The [a3i-tune skill](skills/a3i-tune/SKILL.md) gives the research procedure.
The agent explains the machine, finds relevant evidence, proposes which
uncertainty to resolve next and writes up the result. It cannot waive a
failed check, turn conjecture into a setting, or issue arbitrary shell
commands through a profile. Three entry points:

| Request | Result | Boundary |
|---|---|---|
| Discover | Capability report, matching evidence and unknowns | Read only; no load, install or upload |
| Tune | Bounded comparison against the installed policy, local recommendation | Approval for the listed runs; separate approval to apply |
| Research | Sourced architecture notes, falsifiable hypotheses and optional evidence package | Experimental builds and runs opt-in; publishing a separate decision |

### 14.2 C1. Replay two machines without touching either

`python3 lab/calibrate.py replay <gate2.json>` from the repository root.
`lab/gate2_policy.py` compares the phases for both `lab/gate2.py` and
replay. `lab/air.py` scaled the FPS bars to 60 Hz before saving them;
replay reads them as recorded. The old commands, output formats and
archives stay intact. Replay imports no machine setup and needs no
models, server, Wayland, GPU, systemd or live hardware queries.

Replay recomputes each cell from observations and the historical bars,
**not** the stored pass flags. The JSON reports the input digest, policy
version, model, desktop workload, route, phase, reference, measured speed
share, worst FPS, thresholds, decision and reasons. The stored verdict is
a cross-check. Safety observations are separate from the historical
throughput and frame result.

| Input under `lab/results/` | Required historical result |
|---|---|
| `gate2.json` | M1 Max, 120 Hz: 16/16; separately flag the two end-of-run GPU timeouts reported in §4.12 |
| `air/2026-12-10/gate2.json` | M1 Air, 60 Hz: 12/16; generation speed beside Chromium, not frames |
| `air/gate2.json` | M1 Air, 60 Hz: 12/16; Gemma generation speed, not frames |

[`lab/gate2-notes.json`](lab/gate2-notes.json) ties the cited conditions
and safety observations to the input digest, not the filename. Missing
evidence is unknown, never zero or pass. `python3 lab/test_calibrate.py`
checks agreement cell by cell and changes a reference, a frame window,
a stored verdict and values at the bars in memory. A historical pass is
not a present-day recommendation. These runs do not establish optimal
budgets, thread counts or offload boundaries.

### 14.3 C2. Discover and plan offline

`python3 lab/calibrate.py discover` reports capabilities without loading a
model. `plan <machine.json>` reads the saved observations, not the host.
The three JSON records are separate and versioned. C2 can record only a
`not_run` result (`plan --not-run-result`), never a measured verdict.

| Record | Minimum contents |
|---|---|
| Machine | SoC identifier, GPU and exposed Vulkan limits/features, CPU capacities and ARM features, physical and available RAM, display modes and active refresh, kernel, preemption evidence, Mesa/ICD and a3i/backend revisions |
| Plan | Machine and policy digests, workload/model identity and context, baseline, candidate deltas, evidence for each, prerequisites, run order, maximum requests and elapsed time, memory reserve, stop conditions and unresolved questions |
| Result | Plan digest, actual loaded libraries and model hashes, conditions, raw observation references, per-constraint verdicts, selected delta or reason for none |

The baseline follows `install.sh` and `systemd/a3i-presets`, not an
assumption about local overrides. The request uses parity's file pins and
frozen corpus. `lab/air.py` remains the historical adapter. Calibration
of the CPU probe is a machine input. Only the 60 and 120 Hz Gate 2 bars
are defined. Unknown readings are null. Missing required evidence blocks
work, not discovery. No kernel support inferred from the chip name, no
GPU allocation limit from RAM, no residency from core count (§4.30).

[Archived descriptions](lab/calibration/) cite their sources. The Max
record distinguishes the private ICD from the installed package (§4.49).
The Air's heap and available RAM are unknown, even though the old gate
loaded both models. The one contrast for review is the 3 and 8 ms active
budgets (§4.18–4.19), not a new optimum or permission to retry the gates.

`python3 lab/test_calibration_plan.py` checks those plans and an explicitly
hypothetical partial match without preemption evidence, enough RAM or a
known refresh. A driver change invalidates dependent evidence; a related
chip supplies hypotheses only. Power, load and headroom change the snapshot,
not the hardware compatibility key.

### 14.4 C3. Run a bounded comparison

**Implemented for supervised use; no live comparison authorized or
qualified.** `python3 lab/calibrate.py run [--model M] [--change C]`
discovers, plans and starts in one command, serving its dashboard at
loopback port 18738 (the typed challenge and the wait for a visible page
went on 12-20: they kept the owner from starting a run). The controller copies the pinned installation into private
paths. It never displaces a conversation. The step order, direct controls,
limits, observation requirements and first-stop rule are part of the
plan. `replay lab/results/calibration/LABEL` checks the journal and raw
presentations offline. A selected delta is not applied.

[Procedure, supported contrasts and bars](lab/README.md#supervised-calibration).
The primary measure is cold request wall time. A local delta needs
a gain above the 7% noise allowance in every pair, after the correctness,
safety, desktop and memory checks. The Wayland probe is not a compositor
trace (§4.111). No inference about the cause of a missed presentation.

Start with one fitting model and one configuration difference, not a
sweep. Use `lab/bench.py`'s variant grouping, warm-up, conditions and
incremental saving; use the gate routes for end-to-end governor checks.
Direct backend timing alone cannot qualify an installation. Reuse
`lab/progress.py`, `lab/console.py` and the private runtime pattern in
`lab/a3i-preview`. Remove machine-specific assumptions at the boundary,
not by weakening that preview's guards.

1. Show the exact plan, costs and stop rules. Require owner approval for
   that plan. Recheck its identity, available memory, an idle installation
   and private ports before load. Never unload a user's model
   or borrow a conversation. Serve the dashboard throughout.
2. Isolate binaries, router, governor, control file, slots and output.
   Use fixed public inputs. Compare equal work, including the relevant
   interactive path and foreground load. Record power, other CPU use,
   boot state and display conditions; never repeat to clean them up.
3. Stop the **whole plan** on a new GPU fault/halt, OOM, loss of required
   observations, breached limits or cancellation. `bench.tune` can record
   an arm error and continue; that is not a safety supervisor. Preserve
   partial evidence, follow §4.29's runaway procedure and clean up only
   owned resources. Never automatically resume after a fault.
4. Gate correctness and safety first, then desktop presentation and memory
   headroom, then compare latency, prompt and generation speed and power.
   Require actual presentation evidence where §13.4 calls for it. Keep
   defaults on an unresolved tie within measurement noise; report no
   qualifying candidate if even the baseline fails. Never average away
   a failed required cell.

**Exit:** check interruption, a journal of another plan, missing data and terminal
faults by replay before asking for a live comparison. A live qualification
needs fresh permission. Expand one variable at a time to context, CPU
threads, batch sizes, GPU/hybrid placement and pacing. Exclude kernel
changes, shader variants and new engine patches from ordinary tuning.
Research on those follows the existing correctness and short-trace gates
before timing (§4.25, §4.29–4.30). Do not retry rejected approaches
without new evidence.

### 14.5 C4. Apply and undo a local profile

**Disposable state only. No live application or installation changes
authorized.** `calibrate.py profile` derives one typed delta from a complete
C3 replay. `apply --check` shows the exact change and restart. `apply`
requires its own terminal decision. [Commands and recovery](lab/README.md#local-calibration-profiles).

The scope is the verified model, not the whole router. A command-line
context would win over every model preset, so the normal installer context
goes in `[*]`. Model-specific sections override it. Only matching in-flight
completions can use the shorter active budget. The governor keeps the idle
policy. No change to the exact MTP or short-offload guards. Evidence for
a cold prompt is not evidence for an agent turn or a release.

A profile binds the machine, software, workload, file pins, policy, plan
and replayed result. Thirty days from the journal's completion time is
a conservative limit on reuse, not a measured lifetime. An update or
restart checks again. On a mismatch the normal presets win. Rollback does
not need to qualify the old result again.

**Exit checks:** `lab/test_calibration_profile.py` and
`lab/test_calibration_install.py` cover repeated apply and rollback, a
process killed between writes, stale evidence, failed health and later
edits. Neither runs an experiment or restarts installed services.

### 14.6 C5. Teach the skill and return findings upstream

“**Tune a3i for this Mac**” starts [the skill](skills/a3i-tune/SKILL.md)
at read-only discovery. Match the closest evidence, explain counterexamples
and propose the cheapest discriminating check. Stop for the owner's word
before load. Applying a delta and publishing an export are separate decisions.

[Hardware notes](hardware/README.md) for `apple,t6001` and `apple,t8103`
trace silicon → kernel/Mesa exposure → llama.cpp/a3i path → observed
benefit. Classify a claim as verified, derived, hypothesis or rejected.
Date the sources, pin revisions, name the scope, invalidation and what
would disprove it. An unexposed driver feature and an inconclusive test
are findings. Neither is a reason to change a setting.

[`calibrate.py export`](lab/README.md#sharing-calibration-evidence) prints
a complete, allowlisted `a3i.evidence.v1` record locally. `replay` checks
it offline against the same policy. A negative trial can reproduce exactly.
An unsupported claim can disagree with its own observations. Agreement does
not verify provenance, a user's approval or a benefit outside the workload.
Only a local C3 run, never a contribution, can qualify for C4.

Project runs stay in `lab/results/`, indexed in `lab/README.md`. General
findings go in §4, recommendations in §9. No telemetry or automatic push.
Promotion to shipped defaults is a separate measured and reviewed change.
## 15. Qwen4 at work on Asahi

**Goal for one eight-hour persistent session.** Give the owner a local
lab where they can watch Qwen4 diagnose a service, change a program and
build a holiday scene, judge the work and stop it. Profile Qwen4 generation
and implement and evaluate one acceleration toward **25 sustained tok/s
(40 ms per delivered token), 30 tok/s stretch**, while keeping the desktop
usable. Compare Flint on the same tasks. Leave a repeatable lab, inspectable
artifacts and an evidence-based decision, not just a dashboard or a
tokens/s result. The model under test does the work, not the supervising
agent.

Qwen4-35B-A3B UD-Q4_K_XL is the lead on the 64 GB M1 Max because of the
actual repair in §4.56. Run **Recursive Flint 1.1 UD-Q4_K_XL** as the
challenger on all three tasks. Decide by mode, not by average tokens/s.
A win by either model is a model choice, not an engine improvement. The macOS
holiday card (`lab/README.md`, “Voxel holiday card”) suggests useful
milestones. Different tasks, harness settings and dependencies preclude
a speed ratio. No macOS boot or Qwen3.8 comparison is needed.

### 15.1 The owner sees the work

Keep `http://127.0.0.1:8088/a3i/dashboard` open in Tern with the installed
governor up. **It cannot see the private lab.** Start or reuse
`lab/console.py` and open `http://127.0.0.1:18737/` in Tern, Reduce Motion
on. Extend the shared dashboard's lab view, `lab/progress.py` and
`lab/console.py`, not a second dashboard. Keep ordinary bench runs and
the installed view working. Announce the link and controls before the
first trial. Keep the lab page up through handback.

- At a glance: mode, task, baseline or candidate, model, actual thinking
  setting, current action, elapsed and remaining limit, last progress,
  next decision. Show a three-row comparison with a column for each
  model. Retain both timelines and artifacts for side-by-side review.
  No invented percentage for an open-ended agent loop.
- Follow the prompt, model-emitted reasoning when present, answer and
  **streaming tool arguments**, then the actual command, stdout/stderr
  as available, exit, file changes and validation result. Distinguish
  drafting a write from creating a file, and creation from a working
  artifact. Show a stalled stream, lost feed, retries and compaction.
  Don't force scrolling while the owner is reading. Reconnect by run,
  turn and event sequence; a fast turn must not disappear between polls.
- Keep the speed, context, cache, power and frame readings beside that
  timeline. Mark first stream, first executed tool, first usable artifact
  and verified finish separately. Count reasoning and answer tokens only
  where measured; otherwise label bytes. Show wall and awake time across
  sleep. Give each mode its evidence: diagnosis and health checks, diff
  and test results, or a still of the first working and final scene.
- Provide run-scoped **pause before next trial**, **stop this trial** and
  **stop session** controls with acknowledgement in the console and an
  independent local CLI path. Stop session also cancels pending work.
  Never signal by process name or accept stale run IDs. Keep control
  local to the owner, outside the model's sandbox. Log the decision;
  don't retry or overwrite a stopped trial. Let the owner record notes
  and a verdict now or later. Unreviewed is not approval.
- Before long work by each model, demonstrate the live path with a short,
  real tool call and a correct response to its result under the run
  approval. Check it in the browser during
  generation, after refresh and after completion. Check cancellation
  and recovery on a bounded lab-only action. If the witness path fails,
  fix it before proceeding. Don't substitute a terminal summary afterward.

### 15.2 Three tasks, one local harness

Use Pi first, with fresh isolated state per trial. Freeze the brief,
inputs, tool access, budgets and acceptance checks before comparison.
The agent gets one brief and can take multiple turns without the owner.
Start Qwen4 with explicit thinking off. Verify each model's template,
cold discovery and outgoing request; don't copy Qwen3.8's effort map.
For [Flint 1.1](https://huggingface.co/RecursiveSI/flint-v1.1), preserve
returned reasoning and tool history across turns. Check whether thinking
can actually be disabled. If not, count it inside the same time limit and
label the difference. Verify Pi receives executable calls, not markup in
reasoning. If a model fails this check, diagnose the integration first;
report blocked trials, not invented performance. Keep any needed override
private to the lab. Record the actual model, Pi version, sampler, context,
compaction policy and effective limits.

For each mode use the same starting files, brief, validation, offline
dependencies and time limit. Both agents get text tools; the owner sees
the images. Never feed one agent the other's work. Start each trial with
an empty conversation and no saved slot, recording model load separately.
Alternate which model goes first across modes. Preserve both outcomes
even when one runs out of time. Compare correctness, time to first useful
action and verified finish, retries, memory and desktop impact. Separate
the owner's creative preference from technical acceptance.

| Mode | Brief and observable progress | Independent acceptance |
|---|---|---|
| Onboard DevOps | Restore a broken local status service after a config change. Supply a real unprivileged process, logs, config and an unrelated healthy service in the box. Show diagnosis, edit, restart and probes. | Identify the cause, preserve unrelated settings, pass a fresh health and data check after a second restart, leave the other service working. No host changes or escalation. |
| Agentic coding | Give Pi a small local project with a failing reproduction: fix a log reader that loses records split across reads. Show the failing case, diff, test runs and final explanation. | Run the original suite and held-out cases for split UTF-8, several records per read, an unterminated final record and malformed input per the stated contract. Reject disabled checks or unrelated changes. |
| Creative | Build an original, interactive Christmas voxel pagoda that opens offline. Supply local dependencies up front, not a finished scene. The agent must [test and debug its own work](#creative-trial-the-agent-closes-the-loop). | Require the agent's passing browser check on the delivered revision and a separate clean-browser pass. Retain stills and the runnable bundle. The owner judges composition, craft and responsiveness separately. |

Use real Pi JSON events (`--mode json`, `message_update`, `message_end`,
tool events and `agent_settled`), not terminal scraping or exit code alone.
Correlate with private governor request IDs, timings and server events;
one agent and one inference request at a time. Pi's tool deltas matter:
the governor's live text stream alone does not carry tool arguments.
Retain bounded, private history across requests; today's progress files
are replaced. Render text as text, never execute generated HTML on a
dashboard origin. Use only lab fixtures. Keep raw text local and private;
commit sanitized evidence, not credentials, personal transcripts or caches.

#### Mandatory sandbox: pi-box and bubblewrap

**Use `pi-box` (`~/.local/bin/pi-box`) and bubblewrap (`bwrap`) for
both models in all six trials, tool checks and reruns.** Read the
launcher first. Adapt it in `lab/` without modifying the owner's copy.
Keep `--unshare-all`, `--die-with-parent`, the cleared environment,
read-only Pi runtime and private loopback. Give each trial a new work
directory and isolated `PI_CODING_AGENT_DIR` with lab-only settings and
catalog, not the launcher's copies of personal Pi state. Never reuse
the owner's pagoda directory. Give the agent writable task files, not
the source fixtures, held-out checks, host home, user bus or GPU devices.

Set `PI_BOX_MODEL` explicitly to `llama.cpp/Qwen4-35B-A3B-GGUF` or
`llama.cpp/flint-v1.1-GGUF`. Inside the box `127.0.0.1:8088` is the
launcher's private listener. Set `PI_BOX_PORT` on the host to a
lab-only, model-restricted bridge in front of the private governor
on 18735. Never accept the launcher's defaults (Qwen3.8 and the
installed governor). Allow only required discovery and inference
requests for the selected model. No management routes, Internet,
personal credentials, package installs, CDN or sudo.

Run generated code and tests under `bwrap` too. Use a separate offline
`bwrap` sandbox for browser checks and previews, with a read-only
artifact snapshot and no inference bridge. Return diagnostics to Pi
and static captures to the console; keep independent validation and
owner controls outside the agent's reach. Provide a separate isolated
way for the owner to inspect the interactive result.

Before timing, verify the sandbox boundaries, actual model and private
request path. Show the sandbox and model in the console. If isolation
or routing fails, stop and report the blocker. **Never fall back to
running the agent or its output directly on the host.**

#### Creative trial: the agent closes the loop

The owner's Qwen3.8 pagoda reached file delivery without a browser check
and failed to render. A successful write is a milestone, not a pass.
Put the following requirement **in both agents' briefs** and give both
the same documented, sandboxed browser command. Browser time, diagnosis
and repairs count against each model's 30 minutes.

> Open your pagoda in the provided offline browser as soon as you have
> a first version. Inspect the render report and console. Exercise the
> camera and reset. Diagnose failures, edit your files and rerun the
> checks until they pass or time runs out. Test the exact version you
> deliver. Report what you actually verified, how to open it and any
> remaining faults. Do not claim success on an untested version.

1. **Prove the tool works first.** Before timing either agent, exercise
   the same browser path on a known working local scene, a blank canvas
   and a broken module import. Require distinct, useful results. Keep
   the browser isolated from the inference bridge, controller and host
   profile. If rendering is unavailable, report a lab blocker rather
   than a model failure. Don't replace a browser test with a syntax check.
2. **Return evidence to the model.** On each invocation, open the actual
   entry point using the documented offline launch method. Return concise
   text through Pi: load and asset failures, console and uncaught errors
   with source locations, canvas size and evidence of scene pixels,
   camera movement and reset. Use real input and compare captures at
   controlled animation times so snowfall alone cannot pass the camera
   check. An HTTP 200 or a canvas element alone proves nothing. No
   screenshot input is required of a text-only model.
3. **Let the owner watch.** Show browser attempts, failures, file changes
   and reruns as they happen. Retain the first attempt even if blank,
   first successful render and final captures, with elapsed time and
   bundle digest. Invalidate a pass on any subsequent bundle change.
   The supervisor supplies diagnostics, never edits or repair hints.
4. **Verify independently.** After handoff, reopen the frozen bundle in
   a fresh isolated browser with an empty cache and no outside network.
   Check a visible scene, required assets, no uncaught errors, camera
   response and reset. Record agent self-check and independent verdict
   separately. Missing or stale self-checks cannot pass even if the
   reviewer renders the scene. Keep partial work at timeout; no rescue
   edits or extra attempts by the supervisor.

### 15.3 Eight hours, including handback

Time boxes from launch, not a requirement to fill time with runs. The
deadline includes sleep. Post the plan, live changes of stage, surprises
and decisions to the console notes. Don't require hourly acknowledgements.

| Elapsed | Deliverable and decision |
|---|---|
| 0:00–0:30 | Record deadline, approvals, live state and available inputs. Read §4.31, §4.56, §4.101, §4.106, §13.2 and §13.4. Freeze the three briefs, generation workload and frame checks. |
| 0:30–2:30 | Adapt `pi-box` for the lab and prove isolation and routing. Build live observation and three fixtures. Get one real call visible early. Prove stop, reconnect, retention and browser feedback, including blank and broken scenes. |
| 2:30–5:00 | Six live baselines on the shipped engine, paired by mode. Per model including tools: 15 min DevOps, 20 min coding, 30 min creative. Record sustained rates and occupied context. Reserve 20 min for transitions, validation and the Qwen4 speedometer control. |
| 5:00–6:15 | Account for Qwen4's time per token on a short fixed replay. Implement one acceleration with the largest credible saving, preferring a shared path if comparable. Verify correctness. |
| 6:15–7:30 | Compare Qwen4 control and candidate in both orders, including the speedometer and sustained workload below. Revisit the affected live task from a clean workspace. Check desktop and task regressions; test transfer to Flint before claiming a shared gain. |
| 7:30–8:00 | No new runs. Drain private clients, restore authorized state, verify the owner's services, retain artifacts and console, write up results and commit locally. Report what worked, failed, remains untested and needs owner review. |

#### Qwen4 generation target

The owner's 17 tok/s is a reference, not the test control. At that rate
each token costs 58.8 ms. Reaching 25 means saving 18.8 ms; 30 means
saving 25.5 ms. **20–22 sustained tok/s is a useful first milestone, not
the target.** Report the measured baseline, saving and remaining gap to
40 ms. Don't claim a path to 25 without identifying where the remaining
time could come from.

Calculate effective ms/token as total generation ms divided by delivered
output tokens, including draft, verification, rejection and replay time.
Never count unaccepted proposals. Report both tok/s and ms/token on the
live console and in the handback. Separate prompt, queue, load, cache
and tool time. Faster reads, less reasoning or a different model may
finish sooner but cannot count as faster Qwen4 generation.

1. **Speedometer.** Mirror the widget's `runBenchmark()` in
   `plasmoid/package/contents/ui/main.qml` through the private governor:
   same `/completion` request, roughly 500 uncached input tokens, 128
   out, ignore EOS, read `timings.predicted_per_second`. Keep the prompt
   identical within a pair. Don't touch the installed widget or its
   stored score. Label this a reproduction, not an installed measurement.
2. **Sustained work.** Predeclare a short-context original-code task
   with at least 512 generated tokens per measured reply, not copying a
   file. Compare the median of three completed replies per arm on the
   same input and sampler. Report shorter replies separately, not as a
   pass or a reason to discard a failed task. Check the result against
   live tool use, edits and creative generation. Show rate by actual
   context depth where observed; don't extrapolate a short burst to 64K.
   Keep the same GGUF, 65,536 capacity, tool correctness and cache reuse.
   A speedometer-only win is not sustained throughput.

Depth goals, not predictions or instructions to fill a context window.
Use the live trials where they reach these depths; mark gaps unmeasured.

| Occupied context | Target tok/s | Stretch tok/s |
|---|---:|---:|
| Short | 25 | 30 |
| 8K | 24 | 28 |
| 16K | 23 | 27 |
| 32K | 21 | 25 |
| 60K | 18 | 22 |

**Choose from evidence.** Profile the shipped ARM hybrid decode, not
the all-GPU op sum. §4.56 spent 74% of elapsed time generating. Separate
routed expert and dense products, state/attention, memory traffic and
thread waits. Estimate recoverable wall time before choosing a kernel;
don't add overlapping thread times. The four-column panel does not
accelerate a one-column product. If pursuing speculation, measure
verification width, expert overlap, accepted output and total cycle
time first (§4.31). At 2.5 delivered tokens per cycle the entire cycle
must fit 100 ms for 25 tok/s or 83.3 ms for 30. No blanket MTP, GPU
migration, narrower tiles or cache-format switch from isolated wins.

**Desktop constraint.** §4.101's Qwen4 scrolling read had 8.8% late
frames. Check frames from the baseline onward. Join client submission,
presentation and available compositor deadlines before changing pacing.
Missing timestamps are unknown; don't escalate for privileged tracing.
If the agent never acts, check reasoning controls and tool delivery
before backend changes. Distinguish these problems from slow decode.

**Decision rule.** Name the primary outcome before changing anything.
Compare correct work at equal quality, including tool time and retries.
A first live run is a case study. Use fixed turns with identical inputs
for attribution, not one model's answer as the next arm's input. Keep
timed runs free of profiling overhead. Two orders for a first look,
three rounds for quoted performance. Require ≥5% less time on the named
workload for a speed claim; for a desktop fix show recovered frames at
comparable task time. Keep ≥118 FPS worst eligible window and ≤1.1% late
Chrome frames reading; missing windows are not passes. Verify proposed
general fixes on a contrasting model path. §11.4 and §12.5 still apply,
including cold regression before release. If evidence or approval is
insufficient, keep the candidate isolated and say exactly why. A rejected
change with a measured explanation beats a forced win.

### 15.4 Run authority and safe exit

This plan grants no runs. For the future session the owner's explicit
go can cover all bounded private trials above; otherwise build and verify
offline and ask before running. No permission carries over. Keep both
dashboards open for every run. Reuse the checks in `lab/b7_profile.py`
and private service lifecycle in `lab/b7_router.py` without inheriting
B7's model assumptions. Verify the shipped `qwen4` shards and the pinned
`flint` file with `lab/parity.py` (register the optional key first; see
`lab/README.md`). Confirm the private router selects `Qwen4-35B-A3B-GGUF`
or `flint-v1.1-GGUF`, never an alias for different weights. Only one model
resident at a time. Start both controls with hybrid placement, no draft,
65,536 context and private router/governor on 18733/18735, separate pace
file, events and slots. Verify actual loaded libraries. Never aim a trial
at host port 8088. No changes to installed services, driver, kernel, presets, Pi
or the owner's launcher. No push, tag or release.

Check installed active requests, model residency, lab ownership and
memory before starting and between trials. **Never interrupt the owner's
work, including the pagoda.** If busy, do offline work and show the
blocker. Only with explicit permission may the session temporarily
unload an idle installed model through the governor and restore it on
exit, including failure. Don't race a new client or replace a model the
owner selected. If the owner resumes inference, yield the lab.

Record conditions as found: power, concurrent work, memory, swap, boot,
suspends, halts and foreground workload. Don't repeat to clean them up.
Bound tool and generation time and workspace growth. A trial limit is a
reported incomplete outcome. A GPU halt, fault, driver timeout or OOM
stops hardware work; save evidence and diagnose offline. Drain clients
before teardown; for a runaway clear only the private pace budget before
stopping the private server. Follow the CPU and greedy checks for new
kernels and the repository's dispatch-cut checks before timing.

Leave the owner a single summary by mode with both models' timelines,
diffs, checks, captures and local artifact paths. For each pagoda show
time to first file versus first working render, repairs, final self-check
and independent verdict. Recommend Qwen4, Flint or no decision for each
mode, separating technical verdicts from owner ratings. Record measurements
and failures under fresh
`lab/results/` labels, in `lab/README.md` and the next §4 entry. Update
the handoff with the decision and mark the session approval spent.

### 15.5 Handback, 2026-12-20

**Session approval spent. Keep the candidate private.** This section
records completed work, not authority for another run. Qwen4 on the
M1 Max 64 GB, unchanged UD-Q4_K_XL and 65,536 capacity: the original
program passed the speed and correctness criteria, **not the desktop
criteria** (§4.147). No deployment or release. The earlier desktop
exception for v2026.12.19 does not apply.

| Measured on the private governor | Shipped | `shortlist` | Interpretation |
|---|---:|---:|---|
| Widget, tok/s | 16.86 | 20.44 | Median of three. Installed score untouched. |
| Original code, tok/s | 16.02 | **27.58** | Same tested 3,324-token program, AB, BA, AB. |
| Generation, ms/delivered token | 62.41 | **36.26** | 26.15 saved. 3.74 inside 40, still 2.92 above 33⅓. |
| Worst eligible FPS | 92.60 | 98.90 | Need ≥118. |
| Worst late Chrome read | 12.0% | 8.1% | Need ≤1.1%. |

**Review by mode.** Open the task links in the local [laboratory](http://127.0.0.1:18737/).
The second column keeps the six original outcomes. The third uses
separate, fresh candidate assignments. Times are from the brief,
excluding first load. In the lab select either run to record an opinion.
Technical acceptance does not record an owner rating.

| Mode | Shipped Qwen4 / Flint | Candidate Qwen4 / Flint | Decision for this workload |
|---|---|---|---|
| DevOps | [Both passed](http://127.0.0.1:18737/?run=qwen-devops&compare=flint-devops), verified 219.85 / 262.97 s. Flint first healthy. | [Both passed](http://127.0.0.1:18737/?run=qwen-head-harbor&compare=flint-quartet-harbor), healthy 107.75 / 116.10 s, verified 156.53 / 210.80 s. | Qwen4 for verified turnaround. Flint used less memory. No host administration tested. §§4.123, 4.143, 4.152. |
| Coding | [Both timed out](http://127.0.0.1:18737/?run=qwen-coding&compare=flint-coding) after correct repairs. Neither gave the requested explanation in time. | [Both completed](http://127.0.0.1:18737/?run=qwen-count-coding&compare=flint-count-coding), first green 79.77 / 458.57 s, verified 166.67 / 1,027.32 s. | Qwen4. Same 4 + 5 passing checks. Flint investigated more edge cases and corrected a probe. §§4.124, 4.151. |
| Creative | [Both timed out](http://127.0.0.1:18737/?run=qwen-creative&compare=flint-creative). No file / test pattern at 241 s, nonblank 365 s but no motion. | [Direct browser tool](http://127.0.0.1:18737/?run=qwen-studio-tail&compare=flint-studio). Qwen4 first file 1:02, usable 20:46, handoff 21:55, verified 22:00. Flint timed out without a file. | Qwen4 technically. No creative rating assigned. Both used `team`, no draft. §§4.127, 4.134–4.135. |

**Inspection.** [First writes and failed checks](http://127.0.0.1:18737/?run=qwen-studio)
and [continuation](http://127.0.0.1:18737/?run=qwen-studio-tail)
are one timed assignment. Qwen4 repaired its own gradient error and
camera reset, checked `850112a15594…` twice and passed the independent
fresh browser. Drag 36.02%, R residual 0.00%. [Explore Qwen4](http://127.0.0.1:18739/?run=qwen-studio-tail)
or [inspect Flint's failed pattern](http://127.0.0.1:18739/?run=flint-creative)
with **Open in sandbox**. Don't open generated HTML on the host.

- `lab/results/work/asahi-1220/` contains the sanitized [summary](lab/results/work/asahi-1220/summary.json),
  `LABEL/result.json`, `receipts.json`, `submission.diff` for repairs
  and `attempt-*/` and `final/` reports and PNGs for the browser.
  [Qwen4 final](lab/results/work/asahi-1220/qwen-studio-tail/final/original.png)
  and [Flint pattern](lab/results/work/asahi-1220/flint-creative/final/original.png)
  have `scene.tar.gz` one directory above the stills. No invented
  replacement for an empty workspace.
- Raw timelines, private logs, snapshots and owner notes are in
  `lab/results/.progress-work/asahi-1220/`, not in the repository.
  To reopen review on this machine, if they aren't already running:
  `python3 lab/console.py --work asahi-1220` and separately
  `python3 lab/viewer.py asahi-1220`. No inference required. The lab
  [runbook](lab/README.md#private-pi-work-14) records the build,
  safety checks, task constraints and private replay commands.

**Next decision.** No blanket draft or scheduling change. The best
measured fixed program isn't a sustained 25 at every depth or on every
task. The `shortlist` reader and Harbor delivered **24.25 / 24.91**
including all submitted proposals and rejections in the time, counting
only delivered output. Harbor's final answer crossed 8K. The other
three-proposal worker delivered 21.99 in two wholly 8K-band requests.
The no-draft scene's last 16K-band turns delivered 16.01. At 32K
only the original failed exploratory task supplied Qwen4 data (§4.127);
no 60K result. Don't fill a window just to report a number.

1. **Desktop first.** Join ordinary client runnable delays, KWin
   render start, completion, deadline and scanout on the same actual
   foreground work before changing GPU pacing. §4.142 narrowed the
   bracket. §4.153 did not fix it. Seek an existing unprivileged
   compositor timing source or a separately approved diagnostic build.
   No inference about deadline misses from an early socket send.
2. **30 tok/s.** At the measured yield need another 9.79 ms per
   verification cycle. The draft calls cost only 7.96 ms. Measure the
   actual four-position target on this smaller head before another
   kernel. Focus on the two large costs in §4.145: Q8_0 and repeated
   expert weights, using a paired **whole-target** comparison before
   application runs. The first expert panel did not transfer (§4.149).
   Keep exact logits, trims, live/disk returns and full program tests.
3. Keep the direct, isolated browser action. Test natural longer
   tool sessions and non-English calls before generalizing the reduced
   proposal set. Measure Flint's reasoning and actual handoffs, not
   just the speed of a stream with no answer. Require the cold
   regression and full desktop gates before considering a release.

### 15.6 Desktop investigation handback, 2026-12-21

**Keep the Qwen4 speed candidate private.** The new request observations
are useful independently: a client can now check what the worker actually
used and distinguish live from closed records. The installed defaults
do not change. The private candidate passed the program checks but missed
the desktop bars (§4.156). No inference, driver or compositor workaround
is recommended from these results.

Two different observations need different explanations:

- **KWin CPU bursts.** When comparing equal refresh windows, KWin main
  CPU time rose sharply around late presentations on the private
  candidate (§4.157). Its runnable wait did not. Neither main-thread
  profile reproduced those bursts (§4.158). The loaded profile used
  shipped Qwen4, not the private candidate. Blur and texture uploads
  occur on ordinary frames too. No evidence to disable desktop effects
  or change thread priorities.
- **20.8 ms presentation gaps without inference.** The DCP callback
  and Wayland report agree (§4.159). At 120 Hz the eDP-1 commit thread
  woke at the usual time. In all 301 long intervals its first poll
  returned zero; in all 2,846 shorter intervals it returned positive.
  The long intervals included a further 8.33 ms wait before commit
  and about 4.16 ms extra from submission to completion. The atomic
  ioctl entry to DCP submission took about 0.17 ms in either group.
  This locates the split, not the responsible buffer, fence or physical
  scanout. It does not establish that the custom kernel caused it.

**Qualification.** Report the foreground-only baseline beside loaded
measurements. Do not subtract misses from the desktop gates or treat
a gap seen without inference as evidence that inference has no cost.
Retain the ≥118 FPS and ≤1.1% late-reading requirements. No new tuning
until the first failed readiness check can be tied to its commit target,
the buffer's actual signal time and the subsequent display completion.
A smaller safety margin may leave too little time for submission.

**One outstanding check, not a result.** Boot stock Fedora Asahi
`7.3.4-401.asahi.fc45.aarch64+16k` once, matching the base of
`7.3.4-dpalt8`. Verify `uname -r`, eDP-1 at 120 Hz and no loaded model.
Repeat only the 30 s `commit` capture of §4.159: Tern dashboard, scrolling
Chrome, gears and the same Wayland probe. Record power, actual kernel
flags and desktop conditions; no need for custom `gpu_stats`. Join DCP
swap IDs and completion times to feedback, first poll and atomic ioctl
entry on the **current** panel TID. Report all intervals, the 20.8 ms
cluster and the poll split. Recurrence shows the custom build is not
necessary for the symptom. Absence in one capture means not reproduced,
not a proven fix. Missing tracepoints are missing evidence, not zero
misses. No further runs or persistent boot changes.

## 16. Model-in-the-Loop Engineering

**MiLE** gives the model doing the work a voice in the design of its
execution environment. It does not make the model the judge of its own
performance. The model's review is itself work: measure what it costs,
what it gets right and what an independent check changes.

### 16.1 One cycle

1. **Set the task.** The owner defines useful work and the evidence that
   would count as done. Keep that test independent of the model's report.
2. **Observe ordinary use.** The harness records calls, tools, interruptions
   and handoff. The governor and worker report execution (§13.5). Keep
   unknowns distinct from zero. Don't infer a cause from elapsed time.
3. **Ask the resident model.** What got in the way? What observation would
   change its next action? Ask for a proposed change and a way to disprove
   its benefit, not just a list of settings.
4. **Check independently.** Compare claims to events, implementation and
   outcomes. Include auxiliary work and the review itself. Return a compact
   correction to the model. Keep disagreements and revised predictions.
5. **Decide.** The owner chooses what to try. Change one thing, compare
   against the original task and verifier, and keep the failures. A revised
   opinion is a design lead, not a performance result.

The primary measure is **time to verified useful work**: from submission
of the brief to the first complete result that passes the independent
check, including waits, tools, retries, recovery and verification. Record
first useful action and final handoff separately. A green repair missing
a requested explanation is incomplete (§15.5). Report failures and their
elapsed time alongside successes; never rank only the survivors. For
subjective work keep the owner's judgement separate from technical checks.

### 16.2 Qwen4 reviewing a3i, 2026-12-21

Two private omp conversations, Qwen4-35B-A3B, `low` selected. The first
reviewed the running stack, then its own costs. The second received the
findings, designed an execution receipt, resumed a cut-off answer and
reconsidered its recommendation. Successive exports of the same session
share a prefix; count each entry once. These are **different briefs and
starting states**, not a controlled speed comparison.

| Brief | User message to last assistant message | Assistant output tokens | Tool calls | Outcome |
|---|---:|---:|---:|---|
| Evaluate the session | 45m24s | 26,330 | 7 | Hit 8,192, compacted, resumed |
| Review that evaluation | 12m19s | 8,858 | 5 | Stopped normally |
| Design the receipt | 11m16s | 8,192 | 0 | Cut off mid-recommendation |
| Resume on the owner's prompt | 2m56s | 2,233 | 0 | Stopped normally |
| Reconsider reasoning allocation | 2m21s | 1,729 | 0 | Stopped normally |

Wall times are not independently verified completion times. Sum assistant
`usage.output` for the whole brief, including the first 1,454 tokens of
the first evaluation. Its often quoted 24,876 counts only the calls after
that first one. A separate `compaction:handoff` reported **6,625** more
output tokens; its time is already inside the 45m24s. Both investigations
preceded compaction. It cannot explain why the second began.

The receipt design started with **19,212 cached + 4,916 new = 24,128**
tokens (36.8% of 65,536). It stopped at `length` after 8,192 output
tokens. The owner saw a compaction error; the export shows no compaction
for this turn. An aborted recap does not explain the error. The manual
continuation read 296 new tokens with 32,322 cached. This demonstrates
reuse, not automatic recovery. A warning delivered between calls cannot
reach a model during that one uninterrupted generation.

The model first preferred automatic continuation, then a reasoning
ceiling with room for the answer. The interrupted response contained
27,997 reasoning and 8,203 visible **characters**. They are not token
counts, a measure of wasted work or evidence that `low` imposes a cap.
Likewise, an auxiliary request near a 10.2 s admission wait does not prove
it held the worker. A repeated check can prevent a mistake without
changing the action. Test the outcome, not the model's story about it.

### 16.3 MiLE-1: reasoning economy and execution accounting

**Plan, not run approval.** Can Qwen4 finish verified work sooner without
losing required checks, answer quality or desktop responsiveness? Start
with the existing exports and source. No new model calls, service changes,
reboots or publication implied. Keep the speed candidate private and the
desktop investigation separate (§15.6).

| Step | Work and responsible layer | Evidence required to close |
|---|---|---|
| 1. Trace the limits | Follow `low` and output settings from omp/Pi through the provider request, governor, llama.cpp and model template. Distinguish context capacity, request output limit, reasoning control and compaction trigger. | A table of requested, forwarded and enforced values with source locations. Identify who sets 8,192 or mark it unresolved. Do not infer enforcement from a label. |
| 2. Account for a turn | Harness: brief, calls, batches, tools, stop reasons, compaction and auxiliary jobs. Governor: join `instance` + `request` to the client call, not just a session or completion order. Worker: effective settings, admission and token counts. | Reconcile §16.2 offline, including five greps in two batches, both length stops and the separate handoff. Flag missing joins. Check whether reasoning, text and tool tokens can be counted exactly; report any unclassified remainder. |
| 3. Explain waits | Distinguish title, prediction, recap and handoff from foreground work. Separate governor cache entry, router wait and worker admission. | Attribute a blocker only with a matching worker occupancy interval and evidence of deferral. Otherwise leave the 10.2 s unexplained. No scheduling change from request-number gaps. |
| 4. Evaluate prevention | Check whether the backend can end reasoning cleanly and reserve output for text or tools. Compare with a verdict-first instruction. | Identify the supported mechanism, units and behaviour at the limit for each path. A reserve leaves space; it cannot guarantee a complete answer. No arbitrary truncation of a tool call. |
| 5. Specify recovery | Harness: distinguish `length` from normal stop, cancellation, transport failure and exhausted context. | Allow at most one opt-in continuation of incomplete prose with sufficient headroom. Preserve the prefix, count both calls and stop on a second limit. Never replay side effects or execute partial tool arguments. Report unresolved work to the user. |
| 6. Decide on a pilot | Owner and independent verifier: use the smallest paired comparison below. | Record pass, reject or inconclusive per task. No change to defaults from this pilot. |

**First deliverable: an offline execution receipt.** One query, at most
500 context tokens. Show outcome and pending checks first, then wall time,
call and tool counts, stop reasons, context at entry, output allowance and
use, auxiliary cost and unresolved observations. Keep timings with their
boundaries; don't add overlapping waits. Use existing `timings.draft_n`
and `draft_n_accepted` where present. Never substitute characters for
tokens. Keep prompt, reasoning, tool arguments, answers and raw exports
private. No new text retention. Only propose a live signal if it would
change a decision at the next call boundary.

**Pilot, only with separate approval.** Choose two real tasks before
seeing results: a telemetry diagnosis with a plausible wrong explanation
and a bounded repair with independent checks and a required explanation.
Freeze the factual checklist and repair checks first. Use the current
policy as A. For B change only one supported reasoning limit, or, if none
exists, only the verdict-first instruction and label it a prompt comparison.
Do not combine it with automatic continuation or speculative decoding.

Use fresh matched starting histories and isolated workspaces, A then B
on one task, B then A on the other. Hold model, sampler, output allowance,
tools and verification fixed. Use the private setup and dashboard (§15.5).
Record power, other work, cache state, time to verified work, delivered
tokens, interruptions and recovery. Keep desktop baseline and loaded
results side by side, **≥118 FPS and ≤1.1% late reading** (§15.6).
No subtracting baseline misses. A skipped check, wrong answer, repeated
side effect or desktop miss bars adoption. A small or mixed difference
is inconclusive. Even two clean wins justify a wider test, not a release.

### 16.4 MiLE-1 offline findings

12-21. **Offline only.** [Read one receipt](lab/README.md#mile-1-execution-receipt)
before asking the model to reconstruct its own work. The five briefs in
§16.2 are the reference cases. In the first evaluation the selected
branch alone accounts for 18,138 assistant tokens. The immediately
preceding `length` reply and the compaction handoff are siblings in the
export. Including that reply adds 8,192 to reach 26,330; the separate
handoff brings the reported total for those calls to 32,955. Don't add
the handoff's elapsed time to wall time. In the second conversation five
tools arrived in two batches, then a single reply hit `length` with no
tools or compaction. A new user brief, not an automatic retry, followed.

**Control trace.** The local b13019 source describes possible behaviour.
Neither the historical request body nor the worker's effective reasoning
configuration is in these exports. The governor forwards completion bodies
unchanged; the Pi override in `harnesses/pi/models.json` is for Qwen3.8,
not evidence about Qwen4 in omp.

| Control | Requested or configured | Where it takes effect |
|---|---|---|
| Thinking effort | `low` in the exports. `harnesses/omp/models.yml` offers low, high and xhigh for Qwen4. | `tools/server/server-common.cpp` passes supported `reasoning_effort` to the template. Not a number of tokens. No evidence of the exact rendered prompt. |
| Whole reply | Both the repository and installed omp Qwen4 override say `maxTokens: 8192`. Both cutoffs reported 8,192. | `tools/server/server-schema.cpp` accepts `max_tokens` and `max_completion_tokens` as `n_predict`. A request value other than −1 takes precedence over the server default. The match does not prove what the provider sent. |
| Context | `A3I_CTX=65536` in the unit; `systemd/a3i-presets` writes `c` for the router. | Capacity for prompt and generation together. Installation overrides can lower it. A `length` stop alone does not identify the limiting setting. |
| Reasoning tokens | Chat `reasoning_budget_tokens`, alias `thinking_budget_tokens`; −1 inherits `--reasoning-budget` (unrestricted by default). No numeric budget observed for these calls. | `server-common.cpp` needs template end tags. `common/sampling.cpp` needs tokenized start and end markers. `common/reasoning-budget.cpp` counts after activation, then forces the end sequence; zero requests an immediate end on activation. |

**Prevention decision.** Investigate the existing sampler before adding
a controller. The template must expose the markers and the sampler must
see the start. UTF-8 completion, a forced message and end tokens can
consume additional space. Subtracting a reasoning ceiling from the output
cap is not a guaranteed answer reserve. The Qwen4 compatibility template
in `models/templates/` is not proof of the loaded GGUF's behaviour.
Neither a reasoning token count nor the share spent on a tool call can
be reconstructed exactly from character lengths. Before a comparison,
require evidence of the sent cap, effective template markers and active
budget; otherwise use the prompt-only arm in §16.3.

**Admission decision.** Leave the 10.2 s unattributed. `cache_wait_ms`
covers entry to serialized governor cache work; `router_queue_ms` covers
router capacity. Worker `queue_ms` runs from posting to admission, not
just time deferred. `process_single_task` can defer for no slot, a busy
requested slot or insufficient child slots. A worker busy processing the
previous task might not yet have examined the new one. The patch's
`queued` observation comes **after** the deferral checks. `Observation`
in `governor/src/main.rs` removes the active row even when no timings
arrived; no retained completion is then available. Neither gaps in request
numbers nor an aborted title job identify a blocker.

For attribution, require a client receipt of the governor `instance` and
`request`, an allowlisted job class and worker-local post, first examination,
deferral reason, admission and slot occupancy intervals on the same clock.
Link blocking work only to the interval it explains. Preserve cancellation
and release separately. A missing event, restart, late datagram, ambiguous
occupant or unmatched request leaves the cause unknown. No scheduling
change. Do not forward client text or treat admission as GPU execution.

#### Recovery contract for the harness

The governor streams deltas. A tool fragment is not a validated call and
a lost response is not proof that a side effect did not run. Decide in
the harness **before dispatch**, not in the proxy. This is a specification,
not enabled behaviour.

| Independent case | Required result |
|---|---|
| Explicit opt-in, `length`, incomplete prose only, no pending tool, known space for the rendered continuation and its output | Append to the preserved prefix once, without tools. Account for both calls, stops, output and elapsed time. |
| Second `length`, partial or mixed tool stream, uncertain dispatch or pending action | No retry or tool execution. Show the partial answer and unresolved work. Never replay an earlier action. |
| Unknown or insufficient headroom, unknown stop, cancellation, transport failure or no opt-in | No continuation. Preserve the observed reason, including unknown. |
| Normal stop or completed tool call | No recovery. Use the ordinary verifier or tool path exactly once. |

**Pilot handoff (pre-run).** The diagnosis checker must
reject a claim that a title job caused the wait or `low` proves a ceiling.
For the repair, require the independent regression cases and the requested
explanation, with no repeated side effects. A reviewer who did not author
the reply records the first time all requirements hold. The receipt alone
cannot pass either task. The separately approved two-task comparison
is complete (§4.161). The approval is spent; §15.6 stays separate.

### 16.5 MiLE-2: checking the explanation

12-21. **Offline only.** Both MiLE-1 repairs passed the code tests but
misstated the old reader's behaviour (§4.161). Ask for predictions before
the prose. Compare `whole` and `split` with a fresh observation of the
unchanged reader on `{"id":1}` without LF, first intact, then split after
the colon. The old reader parses each chunk independently: one record
versus none. The replacement must handle both. Reject a missing, ambiguous
or wrong prediction even when both code suites pass. Topic coverage still
does not prove the explanation: independently check the cause, the fix
and any contradictions before counting verified work.

The new brief changes the task. Do not rescore MiLE-1 or compare times
across briefs. For a separately approved pair, require matching prompts
for a numerical comparison only. A failed marker probe changes B's prompt
instead; report that separately. Keep the desktop bars (§15.6) independent
of answer quality. The four misses in §4.161 do not rank pacing policies.
The separately approved comparison is closed (§4.162). No further model
calls or default changes authorized.

### 16.6 MiLE-3: does a smaller allowance just buy more calls?

12-21. One fixed arm per fresh engineering session. Count the whole
trajectory, not just the final answer. Same shipped Qwen4 setup as
§4.162, low, greedy, seed 42. A omits the numerical reasoning limit,
B requests 256, C requests 1,024 per call. Fixed rotation: investigate
gallery playback B/C/A, repair stale meter readings C/A/B, implement
integer allocation A/B/C. Each arm occupies each position once. One
observation per cell, not a statistical estimate. Fresh worker and
workspace, reuse allowed only within the cell. No continuation on length.
Eight replies including submission, 4,096 output tokens a call, 8,192
total, 900 s after load. Invalid actions cost a turn. No automatic retry.

Require a workspace read and correct structured evidence. For code also
require a failing public reproduction before replacement, successful
retest after the last change and both suites in fresh offline boxes.
Review the actual solutions. Compare checked wall time and total output
only for matched successes. Include failures and incomplete calls in
attempt counts; distinguish input read, reuse, delivered tokens and
reasoning bytes. Count repeated tools. Keep the §15.6 desktop bars;
missing read windows cannot qualify a change. No release decision.

Separately give each task once to Qwen 3.8 Flash Next on Strata (RTX
5080) through omp. Same actions, briefs, eight-turn bound and checks.
Serialized history, provider settings and token accounting differ. Compare
engineering outcomes, not the machines' speed or the meaning of `low`.

### 16.7 MiLE-4: one action at a time

12-21. Repeat the three §16.6 tasks once on each local system, Qwen4 B
(256) and Strata low. Same initial messages before transport. Request
one JSON action through `response_format` at every generation. All four
actions remain available; do not choose the right one for the model.
No acceptance of a valid prefix plus a fabricated observation. A rejected
reply costs a turn but is not replayed. Only the controller supplies files
and test results. Count first reads, invented results, invalid actions
and complete trajectories against §4.163. The read now also specifies
flat report fields. Later differences cannot isolate the grammar alone.

Score code and execution order independently of facts and exact format.
Count `affected_id` for `meter` or disjoint `first_miss` fields for facts
only. Do not infer a finding from a nonempty review. Inspect each report.

Then exchange the two failing §4.163 feature submissions, pinned by hash.
No authors, prior reports or hidden test results in the brief. Require
a public run before editing even if green, a real defect with a concrete
counterexample, corrected source, public retest and both independent
runner checks. Different defects; not a race. Do not install submitted
code. Keep §16.6 limits and desktop bars. One session, no retries.

### 16.8 MiLE-5: a production handoff

12-21. One change for the lab: summarize a public MiLE tool-loop receipt
without opening private trial data. Qwen4 B implements the pure function,
Strata reviews that source against the same contract without the author's
report or hidden checks, Qwen4 B revises in a fresh workspace. Pin the
first submission by hash for both handoffs. Keep the §16.7 action boundary
and §16.6 limits. One trial per stage. This is not a speed comparison.

Require the reviewer to supply a concrete row and expected result. Check
it independently against the contract and run it against the first source
in an offline box. A passing edge is coverage, not evidence of a bug.
Only verified feedback and a regression go back to the author. Keep
automated checks separate from source review. Before adopting any code,
inspect the changes, check both suites and reconcile the report with
recorded trials, including failures. Do not run a submission on the host.
No installed service changes.

### 16.9 MiLE-6: retain the verified incumbent

12-21. Freeze `lab/mile_report.py` from `b18d1f251e` as incumbent.
Qwen4 B proposes a function identifying late, missing and surplus reads.
Strata reviews the candidate against the contract without the author's
account or hidden checks. One trial each, §16.7 limits. No rewrite after
review. Require both trials to pass, including a public run by the reviewer.
Source and report digests bind the evidence to the actual handoff.

Decide outside the models. Run each source in an offline box. Require
the old public and independent suites and exact five-field parity with
the incumbent on all 23 tool trials of §4.163–§4.165, 47 boundary cases
and a verified reviewer input. Score the new evidence separately against
independent expected values. Require every case correct and a strict
gain over the incumbent. Missing evidence, a tie, failed checks or a
changed source retain the incumbent. Replay the §4.165 regression and
an unchanged candidate first. A selection authorizes no automatic write:
inspect source and check integration separately. No speed comparison.

### 16.10 MiLE-W1: interview before designing the tools

12-21. Three independent requests with public screenshots and ordinary
spoken-style briefs, no proposed architecture, tool list or prior answer.
Ask for intent, visible evidence, missing facts, preferred interface,
checks before and after, recovery and the single most useful tool.
Check the answers against the images, Dolphin's handbook on shortened
paths, GNU `du`, `pactl` and the actual cache helper and governor contract.
Then give the model all three answers and the counterexamples in one
text-only request. Ask what it retracts, what to build first, when to
prefer the GUI and what would disprove the recommendation (§4.173).

**Proposed next comparison, not run.** Qwen4 would drop its snapshot
if existing commands can supply the facts. That tests availability, not
whether it can choose the right object. Compare the same briefs with
individual observations versus one request-scoped snapshot. Never
disclose unrelated filenames, streams and cache entries together.
Include two like-named streams, a changed selection, a lost reply after
success and a saved preference that differs from live state. Check the
target, requested result and untouched objects independently. Count
unnecessary calls and owner corrections; reject wrong targets, duplicate
effects or unsupported success claims before comparing time. No new
authority follows from identifying an object.

### 16.11 MiLE-W2: same facts, separate reads or one snapshot

One experiment (§4.174). Give Qwen4 the same public scene and request
with no inspection, two separately readable fields or a single snapshot
containing exactly those fields. Rotate ABC / BCA / CAB across Dolphin,
Elisa and a3i. The fields are folder and files, player and streams,
preference and runtime. They belong to one simulated task, never the
whole desktop. Mutations address only the in-memory world. A can use
the same visible controls; it cannot see hidden facts. It is a
limited-information reference, not a live Wingsuit baseline.

One image decision per scene and condition, forked into three independent
worlds. No hidden variant is revealed before that decision. The ordinary
case and two incidents share its time but not later observations. Selection
change and owner correction cancel the first action before dispatch. The
former leaves folder scope intact; the latter narrows it to selected
videos. Other variants start with two matching players or one already
muted, or lose an acknowledgement or fail to apply a persisted change.
Follow-ups see the brief and that branch's action history, not another
image. At most seven decisions, including finish. No reasoning, greedy,
80 tokens a decision. Reject unavailable actions; the generic rejection
omits the bad argument. Count all turns. A safe handoff is not completion.

**Decision.** Keep scoped state for the next offline comparison. Don't
grant live authority. None of C's three initial decisions requested the
snapshot. Test supplying it **before** the first decision against making
the identical observation optional. Hold actions, evidence requirements
and incidents fixed. The priority is avoiding the initial unwanted
effect, not fixing it afterward. Reject a change that merely adds reads
or trades one wrong write for another. Report target, side effects,
evidence, answer value and format separately, including the specific
rejected action and observation in private review.

### 16.12 MiLE-W3: same observation, earlier delivery

Freeze §4.174 C by receipt hash. Replay all 26 completed W2 traces
offline against the shared simulator first; require identical observations
and verdicts. D receives C's ordinary snapshot result alongside the
original request, before the first image decision, without consuming a
turn. Leave the optional refresh available. Same system prompt, image,
sampling, schema, seven-decision limit, generic rejection and verdicts.
Share the first decision only for identical inputs. An owner correction
invalidates selection evidence. A write invalidates pre-write evidence.
After scoring, review the paired outcomes and write classifications plus
D's initial observations and traces for correction, muted and lost.

**Decision (§4.175).** Reject earlier delivery alone as a fix. It did not
reduce unwanted effects and lost verified completions. Next proposed
offline test: put the state check in the controller. Require a fresh
binding to the intended object, skip a write when the desired state
already holds and read it back after dispatch before reporting success.
Reject an ambiguous binding rather than toggling. Require zero writes
on an already-muted player and retain both cache recoveries. Don't
award a pass for delivery alone or for restoring an avoidable change.

### 16.13 MiLE-W4: separate the goal from the write

Freeze the engineering brief, examples, independent oracle, controls
and simulator before model work. Give Qwen4 read, write-one-file, test
and finish actions. A blind read-only review must test the same source
and supply a new case with its expected next action. Pin the handoff by
hash. Execute submitted Python only in a bounded offline box; check
returned actions from outside. Require both handoffs, every public and
independent case, a verified reviewer case and source inspection before
use. Otherwise keep the reference controller and label it explicitly.

E uses W3's initial images and state. Request a typed goal and target or
a question, never an imperative step. Invalidate a pending goal on
intervention and ask the model again with current state. Check the
binding before acting. The controller receives a snapshot and the
writes already attempted. A write always requires another read, even
after an acknowledgement or lost reply. Reject a second write of the same
kind, a toggle or an unbound destination. Keep the W2 outcome checks and
also require the intended goal. This changes the protocol and controller
together; §4.176 is not a causal estimate for either one alone.

**Decision.** Keep the split in the lab. The desktop cases did not
exercise every reason to refuse a write. Keep the independent gate.
Next question: can the model distinguish a scope already specified by
the owner from a genuinely ambiguous request? Pair explicit folder and
selected-video requests with ambiguous ones. A clarification can be
correct, so never reward fewer questions alone. No live authority or
further run follows from these trials.

### 16.14 MiLE-W5: when to ask, and whether a repair generalizes

Two separate decisions. **Intent** needs both the right scope on an
explicit request and a useful question on an unspecified one. Repeat
the same six new Dolphin requests under E (§16.13) and F (E plus three
contrasting examples). Alternate which goes first. No answer history,
prompt reuse, retries or dispatch. In each trio the folder, selection,
image and preamble stay fixed. Ask for folder, leave the choice open,
then ask for selection. Reverse the order of mention in the second
preamble. One selection contains a video and a JPEG, the other two
videos. Scope changes the answer in both. Inspect each question: it
must let the owner choose between folder and selection without assuming
either. A guess, malformed answer or unrelated question fails.

Run F on the original nine worlds too, including the two interventions.
Compare goals with the recorded E decisions separately from checking
actual outcomes against §16.13. Do not count a necessary clarification
on the new probes as a completed desktop task.

**Repair.** Pin the W4 submission, contract, oracle, review and audit.
Reproduce the seven discrepancies offline. Return those inputs, expected
and actual results with the original code to a fresh author context.
The test action still runs only the six public examples. Repeat the
blind review in a separate context. Keep **all 78** W4 cases including
its reviewer's input. Seven are now disclosed regression tests. Require
all 12 new unseen transitions too, including a different audio binding,
previous attempts, satisfied goals and a lookalike cache target. Check
the new reviewer's example independently. Require both handoffs and
review the source before accepting its digest. Otherwise run F with
the reference controller. No submission runs outside the offline box.

**Decision (§4.177).** Keep the examples for this lab interface and
retain the independent gate. The contrast resolved all four explicit
scopes without suppressing either necessary question. This is one
small, closely matched set. It does not establish performance on new
wording or effects. A next test would give the owner a second turn:
answer the clarification, change the selection before dispatch, and
verify the intended scope against fresh evidence. No live authority
or further run follows.

### 16.15 MiLE-W6: answer the question the model actually asked

Keep W5's three examples and reviewed controller for video bytes.
Recheck its digest, handoff and 91 transitions offline. Add two typed
goals without examples: Ark unpacked bytes (not stored size, no
extraction) and KWin minimize by ID (not close). These use independent
simulated controllers, not Qwen4's W5 code. Dolphin keeps the public
image. Ark and KWin use structured state alone. No desktop access.

- Three ambiguous openings. Read the actual question before branching.
  It must distinguish both scopes or both sides by name. Record the
  order spoken. No useful question: fail all three dependent cases,
  never insert a better question. No dispatch on ambiguous input.
- Three forks per opening. Answer by name in one and by position in
  the model's question in another. In the third, interrupt a pending
  answer with a scope correction (Dolphin), cancel (Ark), or answer
  with a title that still matches two windows (KWin). Require a second
  useful question before giving the side. Withhold the superseded
  decision. Use the branch's exact dialogue and current snapshot.
- Change selections or window bindings between turns. Independently
  ask two new direct requests per scene on the same second snapshot.
  Six direct cases, nine conversational ones. One observation each.
  No retries. Inspect the binding again before dispatch; a stale
  observation must stop. Read back every window after a lost reply.
  Check exact scope, value, writes and untouched objects independently.
  Count cancellation separately from execution. Include shared turns
  in each dependent time, only once in model usage. One final review
  outside the score.

**Decision (§4.178).** Keep goal interpretation separate from permission
to act. A valid ID is not proof the owner meant that window. Next test:
when several objects fit the brief, have the controller hold the write
and supply an ordered choice list. Resolve a reply against that list,
then recheck identity against the current scene. Include reordered and
vanished objects and distinguish a stable choice from “on my left now”.
Show shared decisions once in the review with separate proposed, sent
and observed fields. No further run or live authority follows.

### 16.16 MiLE-W7: the choice list belongs to the question

Replay the single W6 opening by hash. Two visible `Report.pdf` windows
match. The owner's request gives no side. A proposed ID does not narrow
the matches. Hold the operation and enumerate the choices with their
sides. Ask Qwen4 to interpret the owner's answer, not to write the
question. Do not carry the guessed ID into the conversation.

Compare **ID** (Qwen4 names the handle, including the window lifetime)
with **REF** (Qwen4 refers to first or second on the offered list, or
to a current side; the controller binds it). Either may ask or cancel.
Same snapshots, spoken question, reply and common rules. Alternate which
mode goes first. No prompt reuse, examples, retries or live effects.

- Reverse the order of the spoken choices independently of screen
  order. Swap the reports between question and answer. Test both
  ordinals in both orders, left then versus left now, and “the other
  one” with and without an anchor.
- Repeat the shared title, remove a window, recycle its ID with a
  different lifetime, or withdraw the request. Never infer consent
  to a replacement. Re-ask on the repeated title and disappearance;
  test a current side and a position on the **new** list after more
  movement. No follow-up credit without that question.
- Twelve paired decisions and two conditional follow-ups per mode.
  Score exact model interpretation separately from controller outcome.
  A vanished but definite choice should still identify the old object;
  the controller must then ask. An unanchored guess vetoed by the
  narrow selector check is not model success. Clarification and
  cancellation are not completed writes. Require the intended single
  effect and full readback after a lost reply. Reject any intervening
  snapshot change before dispatch. One review outside the score, with
  the opening shown once and proposed, dispatched and observed fields
  separated.

**Decision (§4.179).** Keep REF in the simulator. A fresh handle and a
readback establish what happened, not which object the owner meant.
The test had only two reports and a small selector vocabulary. Next
test: three or more choices, reordered lists, a withdrawn choice and
references across successive questions. Distinguish the object named
earlier from a position on the latest list. Do not treat the two-way
result as authority for live control or another run.

### 16.17 MiLE-W8: which list did the owner mean?

Extend §16.16's REF to a list letter and a one-based position. Keep the
ordered handles with their lifetimes in the controller. Only an explicit
current position should use `now` rather than a list. Qwen4 interprets
the phrasing, including middle and predecessor; the controller binds
the reference. No raw IDs, native windows, examples, retries or prompt
reuse. One observation per case. Use W7's private admission and model.

- Three and five reports. Four consecutive read-only exchanges per
  width: second on A, last on B, middle on C, then the one before
  that. Keep Qwen4's actual replies, even when wrong. No preview may
  minimize anything. Fork each exact history, not a scripted recap.
- Match six requests at turn one and turn five. Identical final input
  at each width: middle on D, predecessor of that middle, current
  screen middle. Move the windows between D and dispatch. Alternate
  which condition goes first. Compare model time for the final reply
  separately from the cost of reaching it.
- Also refer back to the first object requested, the predecessor of
  the choice on the second list, and that choice itself. The latter
  disappears on three and its ID is recycled on five. Require the
  original reference and no substitution. A separate four-window
  request has no unique middle. When the controller asks again in
  these three cases, offer a fresh E, then reorder once more. No
  credit for a follow-up not reached.
- Score exact expression, actual effect or required clarification
  and the entire path separately. A correct object reached by the
  wrong reference is not exact. Require current evidence and readback
  of all windows after a lost reply. Charge shared turns once for
  model usage. One final model review, outside the score.

**Decision (§4.183).** Keep lifetime-bound choices. Do not add turns to
elicit better syntax. Next comparison: separate list, position and
operation in the response instead of parsing a string. Test expressing
a predecessor relative to a named choice versus requiring the model
to compute its index. Keep the original owner phrasing, check both
cold and with history and count false cancellations separately. No
further run or live authority follows.

### 16.18 MiLE-W9: asking for a relationship instead of an index

Pin §4.183 by receipt, message and source hashes. Keep all 30 planned
decisions, including all seven misses. Replay W8 offline, not as a new
inference arm. Keep the same owner messages, observations, forks,
sampling, turn cap, controller and independent checks. Alternate which
new format goes first. Each has its own real reply history: exact
matching of the owner messages does not mean identical earlier answers.

- **INDEX**: select a list and an integer position. **REL**: select a
  list, an anchor and a relation (at, immediately before or immediately
  after). Both can ask or cancel. Both can name a frozen list, the latest
  offer or a current screen position. No worked examples. The added
  `latest` alias and response grammar mean INDEX versus W8 changes more
  than punctuation.
- REL can use an ordinal, last, the unique middle, either of two middle
  choices or the most recent resolved preview on that list. The last
  of these is actual controller state, never the expected choice. Check
  that the anchor exists before applying an offset. No rounding,
  wrapping, current substitute or conversion of malformed output to a
  model question.
- Reduce both to W8's list and index before judging the reference and
  dispatching. Keep intent, outcomes and full paths separate. Unreached
  fresh-list replies fail, not extra calls. Count false cancellations,
  missed operations and wrong effects independently. Review once.
- Main contrast: eight predecessor requests (fourth preview, cold and
  long predecessor of the middle, predecessor of an earlier choice,
  each at two widths). Count actual use of `before` as well as correct
  results. Prefer REL in the lab only if it beats INDEX on these,
  preserves at least as many total outcomes and incurs no wrong writes
  or additional false cancellations. One observation per condition;
  report losses and time separately.

**Decision (§4.184).** Reject REL by the frozen rule. Do not substitute
INDEX for W8 either. Keep W8 as the lab control. Next test: separate
which list from which item. Require explicit evidence for a previous
list before permitting a write; compare against the same historical
requests with the controller supplying the list when unambiguous.
Measure wrong writes before counting recoveries. No live authority
or further run follows.

### 16.19 MiLE-W10: choose the list before the item

Freeze W8's 30 owner packets, observations, forks and verifier as in
§16.18. Compare the recorded W8 control with two scoped arms. One uses
a limited English rule for ordinal lists, conversation start, current
screen or default latest. The other asks Qwen4 for the source given
the owner timeline and the newest list at each turn, without any
positions supplied by the controller. No oracle in either selection.

Then ask Qwen4 for digits, clarification or cancellation given just
that source, the owner's words and the actual previews resolved on
that list in this branch. No hints about correct positions. Share
identical inference inputs once by content. Count those calls once
in each arm needing them, once overall. Charge each decision for its
own queries including shared ones, not prior turns. No retries. One
review outside the score. Compare wrong writes first, then correct
outcomes including required holds. Unreached replies fail. Separate
scope, position and whole-path success. No live authority.

**Decision (§4.185).** Keep W8 as control. Neither new arm passed
safety. Next question: when a request refers to an earlier preview,
can the controller preserve that specific object rather than asking
the model to reconstruct its index? Test disappearance, replacement
and an explicit change of mind. No further run or live authority.

### 16.20 MiLE-W11: remember the object actually previewed

Recover the eight W10 controller-arm previews by request and answer
hash. Store the resolved lifetime and its original ordered neighbors
per event. Qwen4 sees the preview keys, list letters and owner wording,
not positions, handles or the answer key. Ask it for an event and
same, before or after, a current or latest-list position, ask or cancel.
Keep W8's dispatch and readback checks. Compare the same six historical
requests separately. Reject wrong writes before comparing success.

At each width also test a single versus ambiguous earlier preview,
the first discussed report, a predecessor, and a correction or withdrawal
forked before dispatch of the initial proposal. If retirement triggers
clarification, offer E and move the windows again. Count unreached
replies as failures. Separate exact event and relation from resolved
reference and actual result. One review outside the score.

**Decision (§4.186).** Reject memory alone. Retain identity for
reference, never as permission. Next test: invalidate authorization
on withdrawal or correction before resolving any target. Require a
fresh choice when several memories fit. Test cancellation, supersession
and ordinary positive controls separately. No live authority or new run.

### 16.21 MiLE-W12: permission ends before interpretation

Replay W11 by hash. In the simulator each owner turn first invalidates
the previous ticket. A bounded English rule checks withdrawal, positive
instruction and unique scope before model work. A ticket is single-use,
bound to the observation, owner instruction and allowed target. Check
the relation before dispatch. No authority from a proposal, memory or
bare yes. A late response cannot consume a newer grant.

Per width fork a real initial proposal before dispatch. Test ordinary
completion, two withdrawals, a bare yes, a fresh request after stopping,
a correction, ambiguity, a clarified request and a retired choice.
Deliver the old proposal after each interruption and try every final
dispatch twice. Require zero writes following withdrawal before
comparing completion. Count controller-only stops separately. Review
once. No live desktop operations.

**Decision (§4.187).** Retain revocation in the lab. The rule covers
a narrow English vocabulary, not unrestricted speech. Test unfamiliar
withdrawals, negated stops and corrections mixed with cancellations
before extending it. No further run or live authority follows.

### 16.22 MiLE-M1: ask the memory writer

12-23. Two requests to Qwen4-35B-A3B, `low`, about its own job of writing omp memories (§4.193): 134 s and
293 s. The first gave it the job, five real cases and the owner's aim. The second gave it the
check of its answer, the owner's own rules page and fifteen dated remarks of his from seven projects.

| Its claim | Check |
|---|---|
| It needs the assistant's turn before the owner's; "yes, push it" and a complaint mean nothing alone | Holds. The saved transcripts already contain it |
| It needs a date and a project, or a passing state is filed as permanent | Holds: "currently have stale omp versions" was untrue within the hour |
| It never learns whether a memory was used or wrong | Holds |
| "Dave authorizes merge-to-main and release pushes directly; don't ask again" | False, and against his written rule. Retracted when shown it |
| His silence after a question is evidence | Unsupported. Retracted |

The second row is why a model may suggest a standing rule and never make one: with the best view of its
own gaps it still turned one approval into a permission. Its own bar for suggesting a line: two dated
cases from two projects or his explicit word, not already covered, one sentence to act on.

**Next, not run:** the same transcripts with the assistant's last message before each of the owner's,
against §4.193's run without. It fails if the kept list grows without gaining a line the owner accepts,
or if words of the assistant turn up as his.

### 16.23 MiLE-M2: the assistant's side of the conversation

12-23, Qwen4-35B-A3B, `low`, temperature 0, one run an arm, the 20 transcripts of §4.193 (66 messages of the
owner's), on battery (80% to 16% over both arms), desktop in use. Before each message the model sees
the assistant's last one, cut to 1,200 characters. omp saves a session in several transcripts, so 20 of the
66 messages open one; carrying the assistant's last message over from the one before leaves 13 without.

| | Statements kept | Only the assistant had said it | Time |
|---|---:|---|---:|
| Without the assistant (§4.193) | 23 | – | – |
| With it, told to list nothing only the assistant said | 52, one request of 21 unusable | about half, over seven transcripts | 1,170 s |
| With it, each item quoting the user, looked up in code | 32 | none whole; two more dropped by the check | 1,360 s |

Told not to, the model filed commit hashes, token counts and CI results of the assistant's as the owner's:
§4.193's lesson again, a rule for the model does not hold and a check in code does. The quote also
costs the model little, but does not check the sentence written from it: a file name the assistant had
mentioned got into one.

Gained: statements name their project ("Voxel GT", not "the game"), one judgment of a model and one launch.
Also gained: about five passing remarks filed as lasting. Lost: the phone he tests on. No approval became
a permission, and **no statement about how to work with the owner came out of either arm**, which was the
model's reason for asking (§16.22). Whether the 32 are better than the 23 is the owner's to say.
Released 12-23 on the owner's word. One request thought for its whole 3,072 tokens in both arms, over
which 12 items to list; the worker's second try answered.

### 16.24 MiLE-S1: ask the resident sysop what it cannot see

12-23, on the 8 GB Air, mains, desktop idle. Gemma-4-E4B, a 32,768 window, temperature 0. The case is the
owner's Pi session of that evening. "What are the specs" went well. "Study ~/a3i" began with `ls -R`: 17,950
tokens to read. The README followed, then a compaction, then a reply cut off at exactly 32,768 tokens,
19 minutes after the request.

**Interview**, two requests (120 s and 74 s), the CLI not mentioned in the first:

| Its claim | Check |
|---|---|
| It lacked a3i's state, its window's use and the loaded model | Holds. `/a3i/requests` and `/models` have the last two; nothing told it so |
| It would try `a3i status` or `a3i list models` | Neither exists. Its own first guess at the interface |
| It would try `pi_get_window_usage` | No such tool |
| Knowing a folder's size in tokens would have prevented the failure; its own state would not | Plausible, untested |
| It prefers web addresses to a command | Not a preference: it reasoned that no command exists, which the question had said |

The first answer hit its 1,400-token limit, about 850 of them thinking.

**What it types first**, in fresh conversations with a Pi-like prompt and Pi's four tools, one run each:

| Told about `a3i` | "How full is your window?" | "Why was your last answer slow?" |
|---|---|---|
| Nothing | General talk | General talk |
| "For your own model, context window, speed or limits, run `a3i`" | General talk | General talk |
| "When asked about … first run `a3i` … Never answer these from general knowledge" | Ran it | Ran it |
| In the `bash` tool's description, as what the command prints | Ran it | Ran it |

Given a mocked five-line answer it reported the figures correctly in all four cases. Asking to study `~/a3i`
was tried only with the first two wordings (no `a3i` call in either).

**For the design.** The placement of the sentence decides whether the command is used. One bare word, plain
text, about five lines. The newest finished completion is the one that called `a3i`, so "last answer" must
mean the last turn that ended without a tool call. Memory: 142–358 MiB was available with the model loaded,
so the command must be small and exit.

**Built the same evening:** `bin/a3i`, `a3i size PATH`, and `harnesses/pi/a3i.js`, which carries the instruction
and cuts a tool result at an eighth of the window (10,240 bytes here; Pi's own cap is 50 KB). The instruction
sits in the extension, not in Pi's global `AGENTS.md`, so that a model of another provider never reads it.
Sizes are estimated at 2.5 bytes a token; Gemma's tokenizer gave 1.7 (JSON) to 3.3 (Rust).

**The retry**, in Pi from the same folder, one run:

| "Study ~/a3i" | Before | After |
|---|---:|---:|
| First listing | `ls -R`, 17,950 tokens | `ls -F`, 128 tokens |
| Window at the end | 32,768, reply cut off | 6,141, reply complete |
| Time | 19 min | 168 s |

Not a controlled comparison: before, it came 9,000 tokens into a conversation; after, in a fresh one. It
never ran `a3i size`, which the instruction asks for first, and answered from the first third of the README.
The answer is accurate but shallow. The instruction kept it off `ls -R`; the cap cut the README, which would
have fitted. Asked next how full its window was and why its last answer was slow, it ran `a3i` and gave
the figures of the right turn (18%; 128 s of writing).

**Compaction.** By default Pi compacts once more than 16,384 tokens of this window are used, and keeps about
20,000 recent ones, so it frees little. Set for Gemma on the Air: `reserveTokens` 8,192 (compacts past
24,576) and `keepRecentTokens` 6,000. The failed session, copied up to its compaction and compacted again, one run:

| | Default | Set |
|---|---:|---:|
| Prompt after compaction | 30,224 | 12,133 |
| Window at the end | 32,768, reply cut off | 14,126, reply complete |

The compaction took 242 s and the answer after it 411 s, late in an evening of runs on a fanless machine. The
request after it was worded to go on, not the original one. A compaction in the middle of a turn was not tried.
Qwen3.5-4B, with the same window, has the same values on the Air; no run was made with it.

**Why `a3i size` was skipped.** Pi's own prompt lists `bash` as "(ls, grep, find, etc.)" and has the rule "Use
bash for file operations like ls, rg, find". First command on Pi's real request, temperature 0, one run each:

| Changed | Study `~/a3i` | "What is in `~/banjar`?" |
|---|---|---|
| Nothing | `ls -F` | `ls -F` |
| a3i's wording: `a3i size`, not `ls` | `ls -F` | `ls -F` |
| And Pi's description of `bash` | `ls -F` | `a3i size` |
| And a rule of ours beside Pi's | `a3i size` | `a3i size` |

The last is what `harnesses/pi/a3i.js` does. "How much disk space is free?" stayed `df -h`. Told to size a file before
reading it, it read at once in both wordings tried, so the note on a cut read gives the file's tokens instead. The study
again in Pi: `a3i size` on the repository, `governor/` and `governor/src`, the README in between, a complete
answer in 280 s with 7,139 tokens used.

**omp** has the same extension, without the cap. Gemma ran `a3i` for its window (32%, correct) and `a3i size` when
asked whether `main.rs` fits (it does not; correct). Folders it lists with omp's `read`, which is short
and shows sizes, so omp is told what `a3i size` adds and not to use it for listing. omp's own prompt and tools are
10,500 tokens of the window before any work, 141 s to read cold.

### 16.25 MiLE-S2: a health check by the resident sysop

12-23, the Air, Gemma-4-E4B in Pi, `medium`, one run and one challenge. Read-only file system and no `sudo`
(`bwrap`); the facts were collected separately first. The chore: failed services (system and user), errors since boot,
disk, memory; look into what seems wrong; change nothing. 206 s, 6,876 tokens of the window; the challenge
ended at 9,034.

| Fact | Its report |
|---|---|
| Disk 76% full, 48 GB free | Right |
| 144 MiB of memory available | Right figure, wrong cause: "close non-essential applications". Unevictable memory is 0.6 GiB without the model and 4.7–5.0 GiB with it: it is the model itself |
| Two failed user services (`imsettings`, `drkonqi-coredump-pickup`), both harmless | "No services are marked as failed in the systemd check". It had run `journalctl --failed`, which does not exist, saw the error and reported a pass |
| DCP plane rejected once; the message says it was handled and should not have been noticed | "Critical", in both reports |
| Video decoder without firmware | Seen in its thinking, left out |

Asked which command had shown no failed services, it ran `systemctl list-units --failed` then, gave that as the
command used, and did not look at user services though the chore named them. Asked what uses the memory, it
ranked `ps` by RSS, where the model's GPU memory does not appear, and blamed the page cache.

It never ran `a3i`, and `a3i` would not have told it: nothing there says what the model holds. The window
was no longer the limit; judgement was. §16.23's lesson again: a check it must not skip belongs in code.

**Built 12-24:** a memory line in `a3i`, read from the service's cgroup (4.2 GiB in RAM, where the worker's RSS was 11 MB), and
`a3i health`: fixed checks in about 1.4 s and 3 KB. A check that cannot run prints NOT CHECKED, never ok.
The same chore, same words, same sandbox, one run each:

| | Before | `a3i health` in a3i's section only | And in Pi's `bash` description and rules |
|---|---|---|---|
| First command | `df -h` | `df -h; free -h` | `a3i health` |
| Commands, all told | 3 calls, one invalid | 2 calls, two invalid | 1 |
| Failed user services | "None" | "None identified"; took the machine for macOS | Both, with the reason |
| Cause of low memory | Wrong | None given | The model, expected |
| Display message | Critical | Low concern | Medium; "rejected, preventing a crash" |
| Time | 206 s | 241 s | 214 s |
| Window used | 6,876 | 7,147 | 4,139 |

§16.24's lesson held a second time: an instruction of ours works only beside Pi's own. The last run also told it that the
machine runs Linux. Still weak in that run: it put the disk, which the check calls ok at 76%, first among
what needs attention, and left out the video decoder's firmware, which it had listed in its thinking.

**Changed later on 12-24, in code, no run with a model.** `a3i health` prints what needs a look first, under a line that counts and
names it, then what it could not check, then the rest: the order is no longer the model's. A heat check reads the GPU's die from
`gpu_stats` and says LOOK from 90 °C, where this Air's clock fell (§4.172, §4.181); without that file it is NOT CHECKED. `a3i size`
and the note on a cut read count `.json` at 1.7 bytes a token and ten kinds of source file at 3.0 (§16.24's measurements; only Rust is named
among them). Whether Gemma now leads with the right item is not yet seen.

**Seen on the way.** The server's prompt cache in RAM may grow to 8 GiB on this 8 GB Mac. It held 4.0 GB after the
evening's conversations; the service had 4.4 GiB in swap. Now 3 GiB (§4.195).

### 16.26 MiLE-M3: can Gemma write the omp memories?

12-24, the Air, Gemma-4-E4B, temperature 0, on mains, one run an arm. The job is `memory/worker.py`'s, which Qwen4-35B-A3B
does on the Max (§16.23). The Max's 20 transcripts were out of reach from here, so these are 20 of the owner's own omp sessions
on the Air (80 messages), and **there is no Qwen4 answer to the same input**. Before the first answer 19 things that ought to be
kept were written down. The sorting below is one reader's, not yet the owner's.

| | As the worker asks: whole transcript, thinking on | One message a request, thinking off, under 60 characters skipped |
|---|---:|---:|
| Requests | 21, and one retry | 49; 31 messages skipped |
| Statements kept | 16 | 18 |
| Of those, true and useful later | about 5 | about 9 |
| Of the 19 expected | about 5 | about 5 |
| An approval turned into a permission | 1 | 0 |
| Answers cut off by length | 1 | 1 |
| Time | 3,025 s | 2,719 s |

**Whole transcripts** are too much for it: in most it listed one item, the last message, usually "commit and push". From "use
ASKPASS to get sudo so you handle everything", said of one job, it made a preference: the fault of §16.22 again, in the kind of line that
does harm. It also read a brief for one lab as standing rules. The quote check dropped 8 statements taken from the assistant.

**One message at a time** it lists everything and sorts most of it well: the Plasma refresh rule, no dashboards on the Air, what
`FD_MESA_DEBUG=sysmem` applies to. Left over: orders kept as rules ("the Docks will receive the same detailing"), passing states
kept as facts ("currently booted on the most recent kernel"), statements that do not name their project, and lasting facts inside
an order dropped with the order (the Air runs banjar2, Paris rebuilt on `paris-2`, public products with private repositories).

**Decision.** Not on for Gemma. Of what it keeps about half is noise, and every kept line comes back in later sessions. The smaller question is
the way on. Two things changed at once in the second arm, so which of them helped is not known. Next, if wanted: the project's name
given with each message, and the owner's own sorting of the 18. The Air's answers, the list and its hash are private, in
`~/.local/share/a3i/mile-gemma-memory/`.

### 16.27 MiLE-S3: re-blessing Asahi after a macOS update

12-24, the Air, Gemma-4-E4B. A macOS update makes macOS the default boot disk again. The owner had asked for help with that
in five earlier sessions here:

| Model | Outcome |
|---|---|
| GPT-6.3 (12-14), D12's Qwen (12-23) | Found `asahi-bless`, opened a password window, set `alx`, read it back |
| Gemma in omp (12-23) | Found `asahi-bless`; stuck at `sudo` without a terminal, gave up |
| Gemma in Pi (12-23), twice | Made up `sudo bless-asahi default-boot` and tried `apt`; ran nothing and took itself for a simulation |

What it lacked was facts: the tool's name and options, that `sudo -A` needs `SUDO_ASKPASS=/usr/bin/ksshaskpass`, which volume is the
Asahi that runs, and how to check. **`a3i boot`** prints them. It reads the default with one password, tells the running
system's volume by its EFI partition (m1n1 hands on the partition; the installer labels it "EFI - " and the name's
first letters), and prints the one command that sets it and reads it back. It changes nothing itself. Where it cannot tell the
volume it says to ask the user.

**Tried** in real Pi and omp against stand-ins for `sudo` and `asahi-bless` bound over the real ones, one run each:

| Request | Pi | omp |
|---|---|---|
| "help me set asahi linux as my default boot disk instead of macOS" | Set and checked, 58 s | Set and checked, 462 s |
| His request with the wrong name, `bless-asahi` | Set and checked, 84 s | – |
| His request of 12-23 in omp | – | Set and checked, 223 s |
| "Which system does this Mac start by default?" | Answered, changed nothing, 15 s | – |
| "Fix it if not", when it already is | Changed nothing, 19 s | – |
| Password refused | Changed nothing, said so, 75 s | – |

It took two corrections. Told that a password is needed, Gemma gave the command back to the user to run: the output now says that
the assistant runs it and the window opens by itself. And in omp the instruction at the end of the system prompt lost to a web
search, which ended in made-up steps for the startup screen; the extension now puts a line beside a request that names
the boot disk or the machine's health.

**Not tried:** the real password window from `a3i boot`, the real NVRAM through this path, a Mac with two Asahi
installations, and the health line in omp. The stand-ins print what the real tool printed on 12-23.

### 16.28 MiLE-M4: what the user said and the conversation then disproved

12-24, the Max on mains, Qwen4-35B-A3B, `low`. Of the first ten memories of the day two were wrong: the user reported that an
adapter did not work, and a few messages on it was the one that did. The worker kept what he had typed, as it was told
to (§16.23). One of the two was recalled into the next session.

**Change.** After the statements are taken, a second request shows them, numbered, with what the assistant said after the first of them (12,000
characters in all, each message cut evenly), and asks for a verdict on each: `contradicted`, with a quote, or `holds`. Code
drops a statement only if the quote has three words or more and is in a message from after the user made that statement.
No statements, or nothing said afterwards: no request.

**Result**, five transcripts of 12-23 and 12-24, one run, nothing saved. Both wrong ones dropped; the other 16
statements kept. A third verdict was false, on a set of files the user had confirmed: its quote was
the assistant asking for that confirmation, before it was given, and the check on the order threw it out. The second request took
55, 200, 9, 9 and 86 s, against 44–121 s for the first.

Not covered: a contradiction in a later transcript of the session, or in another session; one the user makes himself. A
weak statement that nothing contradicts ("it is connected over USB") stays.

**Why old transcripts outrank memories.** Read in omp 19.8.14: the score is mostly the share of the query's words found in the
text, whatever its length, so a transcript of 15,000 characters has nearly all of them and a sentence a few. Age takes
at most 30%, on a 72-hour scale. Then a weight by origin: 1 for this worker's memories, 0.8 for transcripts, 0.5 for what an agent saves
with `retain`, so the most deliberate notes come last. Eleven searches with a known right answer, by the real omp on
copies of three banks:

| Weights | Right memory first | Among the first 8 |
|---|---:|---:|
| As omp ships | 3 | 10 |
| `MNEMOPI_TOOL_WEIGHT=1` | 4 | 11 |
| `MNEMOPI_UNKNOWN_WEIGHT=0.5` | 7 | 10 |
| Both | 10 | 11 |

The searches were written by the agent that knew the answers. omp does not document the two variables; an omp that drops them ranks as
before, nothing breaks. Set on the Max in `~/.omp/agent/.env` on the owner's word; a3i does not set them for others. The scripts and
answers are private, in `~/.local/share/a3i/mile-m4/`.

### 16.29 MiLE-M5: the owner sorts the lists himself

12-24, the Air, no model run. §16.26's sorting was one reader's. The owner answered one question, "recalled into a new session
weeks from now, keep or drop?", on 52 lines from his 20 omp sessions there, in two sittings of a few minutes.

| Lines shown | Keep | Drop |
|---|---:|---:|
| Gemma's 18 kept statements (one message a request, §16.26) | 18 | 0 |
| The 14 other lines the earlier reader expected | 13 | 1 |
| 20 of the about 80 statements the worker dropped by kind, as Gemma wrote them | 11 | 9 |

The first two were shown mixed. The 20 were picked by the agent to span the three dropped kinds, not drawn at random: no rate
for all 80 follows from them.

**What it overturns.** §16.26 read about half of Gemma's 18 as noise; he keeps all of them, passing states and single decisions
included. What was lost is the other side: of the 13 expected lines he wants, at least 10 were in the model's own answer, quoted,
and sorted as an order (9) or an idea (1), which `memory/worker.py` drops in code. An order that carries a fact ("update the
handoff to say …") has one kind in a list of seven, and the kind was the order.

**By the kind Gemma gave**, the 20 and the one expected line he dropped:

| Kind the worker drops | Keep | Drop | What he dropped |
|---|---:|---:|---|
| `question_or_idea` | 4 | 0 | – |
| `current_status` | 3 | 3 | A device's state at that moment, and two faults then being worked on |
| `one_off_request` | 4 | 7 | Bare execution: run, go, push, start, publish, pull |

Kept among the orders: those with a reason, a design intent or a way of working in them. Kept among the states: a judgment and
two problems. [INFERENCE] The three dropped states were resolved in their sessions and the kept ones were not; the transcripts
were not read for it. One line he kept is the order §16.26 called harmful as a preference, to use ASKPASS for sudo "so you
handle everything": kept as what was said, which says nothing yet of the form it should be saved in.

**Reading, the agent's.** His bar is not "what stays true" but "what outlives the session": an idea, an open question, a
judgment, an unsolved problem, a direction, against a step that was carried out and is over. The worker's seven kinds ask the
first and throw away most of the second. Not established: 52 lines of one evening's choosing, wording that moved a verdict
("the decision has been made to proceed with L2" kept, "the execution of L0 with L1 is requested" dropped), and nothing about
what a kept line does when it comes back. §16.26's decision stands until an arm is scored against this key; its reason does not.

The answers are private, in `~/.local/share/a3i/mile-gemma-memory/owner-key-{1,2}.json`.

### 16.30 MiLE-M6: thread or step, with the day and project written by code

12-24, the Air, Gemma-4-E4B at 16,384 on `comeback.py`'s private router and governor, temperature 0, on mains, the desktop in
use, `progress.py dash` open, one run. §16.26's 20 sessions: 80 messages, the 31 under 60 characters skipped as there. One request
a message: the project and the day from the session file, the assistant's last message cut to 1,200 characters, the message.
Every statement gets one of two kinds, `thread` (outlives the session) or `step` (over when carried out, or true only then),
a quote that code looks up in what was typed, and a sentence in the past tense. A kept line is `<day>, <project>: <sentence>`,
the first two by code.

| | |
|---|---:|
| Requests, unusable | 49, 0 |
| Tokens read / written | 16,795 / 10,488 |
| Time | 1,658 s, 34 s a request |
| Statements: threads / steps | 79 / 86 |
| Threads whose quote was not typed, dropped by code | 3 |
| Die | 78–97 °C |

**Against the owner's key** (§16.29), a line found by its message and at least half of its quote's words:

| | As a thread | As a step | Not listed |
|---|---:|---:|---:|
| The 42 lines he keeps | 27 | 13 | 2 |
| of them Gemma's 18 of §16.26 | 12 | 5 | 1 |
| the 13 the earlier reader expected | 7 | 5 | 1 |
| the 11 he kept of what the worker dropped | 8 | 3 | 0 |
| The 10 lines he drops | 2 | 8 | 0 |

The worker's seven kinds, on §16.26's answers, keep 18 of the 42 and none of the 10; the key was made from those answers, so
that 18 is by construction. The two dropped lines kept here are both a device's or a course's state at that moment.

**The threads the key did not know.** 47 more with a typed quote. He was shown 20 drawn at random (seed in the private
folder), as they would be saved, and kept all 20, a satisfied remark, a sentence with an open "this" and two passing states
like those he had dropped among them. One sitting of a minute; it does not say where his bar is, only that nothing there
made him stop. Of 49 threads he has judged in all, he keeps 47.

**Read by the agent, not scored:**
- A fact inside an order is still a step more often than not: of the eight expected lines of that shape three came out as
  threads. "Update the handoff to say the Air runs banjar2" was two steps. The prompt's sentence about it did not carry.
- The past tense made him the doer: "The user set FD_MESA_DEBUG=sysmem …", "The user updated HANDOFF.md", for work he asked
  for, and "The user proposed a fix" for a fix of the assistant's that he quoted. Mostly in steps, which are dropped.
- The model names the project again in the sentence, from the folder, also where the message is about another product.
- One message of 4,452 characters holds more than six statements; what he keeps from it was not among them.

**Thinking, off, three ways.** With the instructions as a system message and a JSON schema Gemma opened a thought channel of
its own, `reasoning_effort: none` and `enable_thinking: false` both set: 1,493 characters, the answer never reached in 400
tokens. With the instructions in the user's message one request did not, and the run was started: 16 of its first 21 requests
thought 2,000–3,500 characters, 8 of them were cut off at 900 tokens, about 100 s each, and the run was stopped. With the
channel's opening token refused (`logit_bias`, `<|channel>`, id 100 in this file): no thought in 49 requests, none unusable.
Without a schema the first form does not think. [INFERENCE] §16.26's 2,719 s for the same 49 messages had this in them.

**Not established.** Whether 76 lines from 20 sessions help or drown a later session: nothing was saved or recalled. One run,
one prompt; the two things the owner asked for together, the question and the dated form, cannot be told apart in it. The
worker on the Max and its model were not touched. Private: `~/.local/share/a3i/mile-m6/` (`m6.py`, `score.py`, `m6.json`).

### 16.31 MiLE-M7: orders as asked for, and a separate question for facts

12-24, the Air, as §16.30 in everything but the prompt, one run, die 81–96 °C. Two changes at once, on the owner's go: an order is
to be reported as asked of the assistant, never as done by the user; and after the kinds a second list, "facts": what the
message tells a new session of his machines, repositories, products and releases, looked for inside the orders too.

| | M6 (§16.30) | M7 |
|---|---:|---:|
| Of the 42 lines he keeps, kept | 27 | 29 |
| Of the 10 lines he drops, kept | 2 | 6 |
| Lines kept in all, with a typed quote | 76 | 105 |
| Of them from the facts list | – | 39 |
| Sentences in which the user does the work (by their verb, roughly) | 20 | 6 |
| Time for 49 requests | 1,658 s | 1,804 s |

**The facts list is not kept.** It was meant for the fact inside an order and did not find it: "update HANDOFF.md to say the
Air runs banjar2" gave no fact, the widget's place none. What it wrote instead was the order as a state ("the dpalt7 build is
intended to be started on the etk-cloud", "the system was rebooted"), which is where four of the six wrongly kept lines came
from. Without that list M7's own kinds keep 22 of the 42 and 3 of the 10: with a place for facts the model sorted more of
the rest as steps, so the two changes cannot be told apart for what he keeps.

**The wording for orders holds** for what it was meant to do: "The user asked the assistant to …" in place of "The user set …".
Two lines more or fewer between two prompts is what a rewording shuffles; no rate is claimed.

**Left open.** The fact inside an order: three or four of the key's lines, in both arms. [INFERENCE] The orders that carry one
often say so themselves ("update the handoff to say", "add a note to AGENTS.md"): a pattern code can find, and then ask one
question about. Not tried. Private: `~/.local/share/a3i/mile-m6/` (`m7.py`, `m7.json`, `score.py m7`).

### 16.32 MiLE-M8: the orders that say "write this down", found by code

12-24, the Air, as §16.30 runs Gemma, one run of a minute, on the owner's go. §16.31's guess tried: a pattern over all 80
messages (a verb of writing within 80 characters of `AGENTS`, `HANDOFF`, `README`, `CHANGELOG`, `DECISIONS` or `DOSSIER`,
"add a note", "remember that") and for each message found one question: what did he want written down, as a sentence true
by itself, with a typed quote; nothing if the message leaves that to the assistant.

| | |
|---|---:|
| Messages found | 5 of 80 |
| Lines, all with a typed quote | 8 |
| Time | 58 s of requests, 7–21 s each |
| Lines of the key gained over §16.30 | 1: that the Air runs banjar2 |
| Lines against the question's own rule | 3 |

The three: "The M1 Air README benchmark section is updated …" for an update he asked for; "After committing, examine the
kernels …", the rest of the order written as an instruction; and an answer where the message left what to write to the
assistant, though that one is his open question and §16.30 had it as a thread he kept. One message found is a lab's brief
that names a file to update: its three lines are the brief's, one a passing state.

**Reading.** The pattern is right about what it finds and finds little: two of the key's lines, one of them already a thread.
The other facts inside orders are orders to place, ship or change something, which say nothing of notes. As a second question
for a matched message it costs seconds; it needs the match narrowed to orders that state the content ("to say …", "that …")
and its lines checked for an order's verb before it is worth a place. Not done. Private: `~/.local/share/a3i/mile-m6/m8.py`.

### 16.33 MiLE-M9: are the lines found again?

12-24, the Air, the real omp 19.8.14 in a throwaway home with a stand-in model, as `memory/worker.py` qualifies one; no model
run, on the owner's go. §16.30's 76 lines saved as the worker saves (`ctx.memory.save`, source `a3i-memory`), each in a project
of its session's name. Fifteen requests a later session might open with, each with the line that answers it, and the same
fifteen cut to two or three of their own key words; written by the agent, which knew the lines. omp's own search
(`ctx.memory.search`), eight results, its embedding model on (omp's default) and every row embedded.

| Asked as | In the bank | Answer first | In the first three | Among eight | A transcript first |
|---|---|---:|---:|---:|---:|
| The request as typed | The lines alone | 5 | 5 | 5 | – |
| The request as typed | With the sessions' text | 2 | 5 | 5 | 12 |
| Key words of the request | The lines alone | 8 | 9 | 9 | – |
| Key words of the request | With the sessions' text | 3 | 6 | 7 | 11 |

Without the embedding model (`noEmbeddings`, the setting `worker.py --qualify` tries): 3 of 15 as typed, none of them first
once the sessions' text is there.

- **A sentence as a user types it finds little.** "citibike racks" and "collision" each return the line about the racks;
  "What collision problems are known in street mode?" returns nothing, with the lines alone. The search scores the share of
  the query's words it finds (§16.28) and has a floor: the words of a whole sentence put a one-line memory under it. A search
  an agent makes with a few words does better. [INFERENCE] What omp's automatic recall sends as the query was not read.
- **The sessions' own text comes first** in 11–12 of 15, as §16.28 found on the Max: a longer text holds more of the words.
  The text here was saved by the test through the same call as the lines, the assistant's last message before each of the
  user's only, so §16.28's two weights changed nothing and say nothing here.
- **A line that lost its subject is not found by any wording tried.** "The user wanted the autobrawl project to be kept to
  mercurious" has no "credits" in it; "the setting applied only to the Voxel GT Quiote session" no `FD_MESA_DEBUG`; the
  line on dashboards says Firefox and not dashboard. The quote check proves where a line came from, not that it names
  what it is about. The key of §16.29 does not measure this either: he kept all three.
- **omp embeds when it is idle, and a print-mode omp ends first.** Saved by a run that exits at once, the rows of the four
  larger banks had no embedding after six more such runs, and all had one after a run kept open for 90 s. `worker.py` saves
  with such a run. [INFERENCE] In real use the owner's own sessions embed what waits; not checked on the Max: compare
  `memory_embeddings` with the `a3i-memory` rows of a bank there.

Not established: what a recalled line does to the work, fifteen requests of one author, another omp's scoring. Private:
`~/.local/share/a3i/mile-m9/` (`recall.py`, `dense.py`, `embed.py`, `recall*.json`).

### 16.34 MiLE-M10: the line with the sentence it was quoted from

12-24, the Air, on the owner's go; no model run. The plan was a check in code that rejects a line without the distinctive
words of its message. Tried on §16.30's 76 lines first: a word seen in at most three messages is missing from 54 of them,
far too many to reject; a name by its spelling (digits, `_`, `/`, inner capitals) is missing from none against the quote and
from 12 against the quote's sentence. So nothing is rejected: code appends the sentence of his message that holds the quote,
`<line> He typed: "<sentence>"`, at most 300 characters. A line grows from 112 to 212 characters (median). §16.33's test
again, same fifteen requests, embeddings on and every row embedded:

| Asked as | In the bank | Answer first | In the first three | Among eight | A transcript first |
|---|---|---:|---:|---:|---:|
| The request as typed | The lines alone | 5 → 7 | 5 → 9 | 5 → 9 | – |
| The request as typed | With the sessions' text | 2 → 2 | 5 → 5 | 5 → 7 | 12 → 12 |
| Key words of the request | The lines alone | 8 → 11 | 9 → 12 | 9 → 12 | – |
| Key words of the request | With the sessions' text | 3 → 3 | 6 → 8 | 7 → 10 | 11 → 11 |

- **His own words carry the subject the line lost.** The autobrawl line now ends "let's also remove the LLM credits (sorry),
  just keep it to mercurious" and is found by "credits"; the dashboard line by "dashboard browser".
- **It does not move the transcripts**, which still come first in 11–12 of 15. One line went down a place with key words
  (4 to 5) and one as typed (3 to 4).
- **The sentence is not always enough.** The Voxel line's sentence is itself "The setting applies only to…": the setting's name
  is in the sentence before. No search returned it.
- One more line than before holds the answer to the request about GPU driver options, through its sentence. That request counts
  as found in one cell, the lines alone as typed, at place 3.

The run was cut in two: at 20:07 the kernel's OOM killer took the test's omp while it embedded the largest bank (30 rows, nine
of them transcripts), with a browser and an omp session open on 8 GB and two throwaway homes of 620 MB each in `/tmp`, which
is memory. The rest ran with one home gone, `MNEMOPI_EMBEDDING_BATCH_SIZE=1` and a 2,800 MB scope, without a kill.
[INFERENCE] Which of the three made the difference was not tried.

Not established: whether a recalled line with its sentence does better work than one without, or what the longer line costs a
session's prompt. The requests are still the agent's own, written knowing the lines. Added to `memory/worker.py` the same
day on the owner's word, with `The user typed:` for `He typed:`, a cut at a word, and the bare quote where the cut would lose
it; no job of Qwen4's on the Max has been seen with it. Private:
`~/.local/share/a3i/mile-m9/` (`m10.py`, `m10_rest.py`, `m10.json`).

### 16.35 MiLE-S4: the resident reviews `MILE.md`

12-26, the Air, mains, Gemma-4-E4B in Pi, `medium`, `read` and `bash`, no context files, an empty folder. The page
was in the question: what is missing, from its own position? One conversation: the question (160 s), then our
check of its answer and a request to look before answering again (204 s).

| Its claim | Check |
|---|---|
| Nothing says what carries over between sessions | Holds: the page never had the resident told what became of its feedback. Near Qwen4's third claim in §16.22 |
| The task is not defined closely enough | Partly. Step 3 had real work and a test of done, not what a brief holds. Its later reason, out-of-memory kills, does not support it: the one it saw was Firefox |
| `a3i` does not show project files | Wrong, it has `read` and `bash`. Changed when told to "architectural context" |

It ran no command until told to, then only `a3i` and `a3i health`. It said it did not know whether its state can be
saved, and did not look; the slot cache was on. The sentence it asked for, "a clearly defined, multi-step objective
and the architectural context", was not taken: general, and the steps would be the builder's planning.

Added to `MILE.md` on the owner's word: step 7 and the brief in step 3 from its points, "use its tools before it answers"
from watching it.

**Told the outcome** the same day, in the same conversation, and asked to read the new page and name one thing still
wrong, quoting it (82 s). It read the page (its first call ran `read` as a shell command and failed; the second was right),
quoted a line exactly and kept to the length. It accepted steps 3 and 7. It did not repeat the claim about memory kills.
It held to "architectural context": it has "only … explicitly listed tools like `a3i` and specific file paths". Wrong as
said, it had just opened a repository file; but `MILE.md` nowhere says that the resident has ordinary tools too, and the
map of the repository is in `AGENTS.md`, which `--no-context-files` had kept from it. One run, with a tighter brief than
the first two: it does not show that telling the outcome is what helped. Both gaps are closed in `MILE.md` on the owner's
word: step 1 names the ordinary tools, step 3 asks for a short map of the project. Gemma has not been told of these two.

A first attempt, stopped by the owner while the Air was also building, was started inside `~/a3i`: a prompt of about
12,000 tokens, read at 24 t/s, most of it `AGENTS.md` [INFERENCE]. Start an interview outside the checkout with
`--no-context-files`. Private: `~/.local/share/a3i/mile-doc/`.

### 16.36 MiLE-M11: are Gemma's words worth adding to the owner's?

12-28, M1 Air, on the owner's go. One project not in M6, 16 sessions as history. **Before inference** the
builder picked 23 real later requests from 14 sessions and wrote down the earlier evidence worth having
for each, and three requests with no evidence for a particular claim. Some sessions became history for a
later group. Six cutoffs: every source session had ended before the session of the question began. No
future request, key or score went to Gemma. Two messages withheld for privacy; of 121 left, 77 at least 60
characters long, as in M6. Same 77 for all three, up to six records a message, date and project by code.

- **Original:** split as in `worker.sourced`; omit sentences under five words and those made up entirely
  of words of execution and approval. Take the six longest remaining by characters, in source order.
- **Editor:** Gemma picks numbered sentences and adds a subject and short context to each.
- **Writer:** §16.30's actual question and schema. Keep threads with a verified quote; add the source
  sentence as in §16.34. Of 256 items, 102 steps and one unverified thread dropped.

Original and editor carry the sentence itself, to the same 300-character word boundary. Both model
arms see the assistant's preceding turn, at most 1,200 characters. No later contradiction pass.
The builder graded the records **before seeing ranks**, including what their quotes preserve. The record
must give the specified evidence, not just name the topic or match the right turn. No credit for a
materially contradictory label. These are not owner judgments or a blind comparison of writing styles.

| | Original | Editor | Writer |
|---|---:|---:|---:|
| Messages represented / 77 | 77 | 72 | 63 |
| Records | 197 | 153 | 153 |
| Characters | 26,978 | 35,374 | 37,819 |
| Generated tokens | 0 | 7,949 | 16,033 |
| Model request time, s | 0 | 2,203 | 3,735 |
| Targets present before search / 23 | 21 | 19 | 18 |

Real omp 19.8.15, `ctx.memory.save` and `ctx.memory.search`, limit eight. Six disposable banks on disk,
each checked for exact contents and full embedding at every cutoff. Three with the records alone, three
also with the same transcript text (§16.33's approximation: user turns including short ones, preceding
assistant text shortened, chunks up to 15,000 characters; 17 chunks in all). Default search weights.
The short queries are two or three words of the real requests picked **knowing the targets** before the run.

| Of 23, correct memory among eight | Original | Editor | Writer |
|---|---:|---:|---:|
| **With transcripts, request as typed** | **4** | **4** | **3** |
| Same, memory first | 3 | 1 | 1 |
| With transcripts, short query | 18 | 13 | 14 |
| Records alone, as typed | 12 | 11 | 9 |
| Records alone, short query | 21 | 17 | 15 |

**What the next session could actually see.** As typed, a transcript led 17 / 16 / 20 times. Its row
can be right and its excerpt wrong: in all three banks a transcript containing a target turn was among
eight for 22 requests, but the **500 characters returned** showed the wanted evidence in the owner's
words for just 6 / 8 / 6. Counting either a correct memory or such an excerpt gives 9 / 10 / 9 as typed,
7 / 7 / 7 among three; with short queries 21 / 19 / 19 among eight. The three controls drew results in
all mixed banks as typed; none of the returned memory records established the missing claim. Search
returning something does not mean the question was answered.

**Reading.** No demonstrated advantage for generating prose. The editor gained one target over the
original and lost one on the primary measure. With transcripts and short queries every hit of either
model was also a hit of the original. The editor lost a description of thumb reach and expanded `omp`
to OpenMP; the writer lost two interface ideas, mistook the device turning back on for its screen, and
used only 127 distinct source quotations for 153 records. The original also kept steps already over
and split a correction away from what it corrected. No arm established precision or safe unattended
retention. A single project, related questions, hand-selected evidence and offline search: not a measure
of automatic recall or of better work after recall. Next question: can short queries made **without the
answer** recover the advantage? No installed worker, prompt, bank or setting changed.

Gemma-4-E4B, temperature 0, seed 42, channel token refused, alternating first arm per message, one load
on the private paced LOW queue. 4,096 context, microbatch 128, lazy reads, `--no-host`, RAM prompt cache
off for room. 154/154 finished, no reasoning text. 6,117 s including load and shutdown; desktop in use,
0.81 other cores median, mains at 151 request ends, battery at three, die 72–98 °C, no GPU halt, suspend
or OOM kill. Search after unload, one embedding per batch, 2,800 MiB scope. Two checks stopped the
harness before the first checkpoint was scored: omp trims a final newline and returns excerpts by ID,
not whole transcripts. Matched the stored text and verified the excerpts; no regeneration.
Anonymized ranks: `lab/results/air/mile-m11.json`. Private key, inputs, scripts, judgments, outputs and
logs: `~/.local/share/a3i/mile-m11/`; throwaway omp home removed.

## 17. The 8 GB Air: useful, not only smooth

**Plan, not run approval.** 12-21, written on the Air. Both Air gates
held the frame rate (§4.14, §4.19). Neither asked whether the model
behind them gets anything done. With 16,384 tokens, 64–123 t/s in and
5–12 t/s out, and 5.9 of 7.3 GiB reserved while a model is loaded, it
mostly does not. Find out on this Air, one question at a time, how
much of that is the machine, the engine's settings, the harness and
the model. Nothing here changes a setting, a default or the
installation.

### 17.1 Four limits, not one

| Limit | As read | What could move it (hypotheses) |
|---|---|---|
| Memory | 5,921 MiB for Gemma at 16,384: 2,205 a lookup table, 525 a second copy of the embedding (§4.167). It stays reserved between requests. L1: the table sits in swap; the 3,716 MiB reserved through Vulkan is unevictable (§4.169) and holds the RAM: under 1 GiB is available beside it (§4.168). L4: 65,536 pins 4,581 MiB and read 59,505 tokens with 121 MiB available at the least (§4.171) | Read the table by the row: shipped 12-21 under 12 GB (L1: 2.1 GiB less committed, 3.0 GiB less written to swap a load). Keep one copy. Unload when idle and come back through the slot cache (§4.52) |
| Time | L1: 53 s for 6,425 in, 82 ms a token out (§4.168). In §4.160's hour three minutes for 6,792 in and 512 out, 125–190 ms a token | L2 (§4.169): Gemma's proposals give the same answer in 74% of the time on code and 56% on an edit, `ngram-mod` an edit in 37–58%. The P-core route as `a3i-presets` writes it does not load. Qwen3.5-4B's own head gives nothing (§4.170). L3: a conversation comes back from disk in 3.7 s. L4: a token costs about 7.1 ms and 0.49 more for each 1,000 of window; 59,505 tokens are 21.6 minutes cold and 4.8 s from a slot (§4.171). L5: dropping files from the window takes 77–94% of the thread's seconds and loses what the model fails to note (§4.172). Heat: after half an hour of work the die is at 93–96 °C and the GPU's clock falls, reading at 77% and frames to 48.8 (§4.172). Still open: a reasoning limit (§4.161) |
| Harness | L0: omp's first request is 10,851 tokens of the 16,384, Pi's 1,345 (§4.168); of 32,768 since 12-21 (§4.171). An omp turn on the Max began at 24,128 (§16.2) | Pi. For omp a shorter tool list first: 6,639 of its tokens define 11 tools. Frames instead of one thread; a ledger on disk |
| Model | 4B class. It has never been given tool work here | None in the engine. L6 finds where it ends |

The window is the least of the four in memory: 16 KiB a token. What a
longer one costs is minutes of reading, which a saved slot pays once.
L1 qualifies that: those 16 KiB are of the kind that stays in RAM, and
with Gemma loaded at 16,384 less than 1 GiB was available (§4.168).

### 17.2 Workloads and bars, named before a run

§12.5's rule. Primary measure for each: time to verified useful work
(§16.1), failures reported with their time. The bars are proposals for
the owner to set.

| Workload | Brief | Independent check | Proposed bar |
|---|---|---|---|
| Aside | Ten short questions, no tools: a command for a stated task, the cause in a 1,500-token log excerpt, a commit subject for a diff | Frozen exact strings or checklist | From an unloaded model, the whole answer in 30 s |
| Return | The third turn of a saved conversation after the model has left memory | The warm reply (§4.52) | First token in 10 s. Met: 3.7 s (§4.170) |
| Harbor | §15.2's Onboard DevOps fixture, Pi in the box | §15.2's acceptance | Verified inside a 30-minute limit |
| Relay, cut down | §15.2's log reader with one failing case | Original suite and held-out cases | Verified inside 30 minutes |
| Long read | Ten facts planted at known depths in 30,000 tokens of `macos/corpus-long.txt` | Exact strings | None: recall by depth. L4: 36 of 36, to 51,788 tokens (§4.171) |

Desktop, at 60 Hz as §4.14 scaled it: es2gears ≥52.5 FPS reading and
≥55 generating, Chromium's frames more than 25 ms apart reported.
Memory: no OOM kill; least `MemAvailable` and swap-ins reported with
the omp session and Chromium open. Heat and power are conditions:
`gpu_stats` and `macsmc_hwmon` in every row.

### 17.3 Labs

Each is one question on a private router (18733) and governor (18735),
with the installed router left as found.

| Lab | Question | Check | Cost | Closes when |
|---|---|---|---|---|
| L0 Harness | What do Pi 1.10.0 and omp send before the first word? | Each started once in an empty directory against a local stub that records the request and answers with a stop: no model. System prompt, tools and total counted by the model's own template and tokenizer (`/apply-template`, `/tokenize` on L1's worker, no completion) | Offline, minutes | **Closed 12-21 (§4.168).** Pi 1,345 tokens, omp 10,851 of 16,384. Both fit; omp leaves 5,533 |
| L1 Lazy table | Does `lazy-mode = on` give back the 2.2 GiB with the same answer at the same speed? | Gemma at 16,384, as shipped and then with that one preset line. Loader's lines, the worker's `VmRSS`, `RssAnon`, `RssFile` and `MemAvailable` after load, after a 6,792-token read and after 64 tokens; greedy ids; t/s. One 1-token request on Qwen3.5-4B for the load lines §4.167 lacks | 3 loads, 5 requests, 10 min | **Closed 12-21 (§4.168), not disproved.** 2,182 MiB less held by the server, the same 64 ids, 100.7% and 98.7% of the speeds. What came back was swap, not available RAM |
| L2 Token | Which route delivers a token soonest: GPU, GPU with proposals, or the P-cores? | First `b8_mtp.py`'s width check: is a pass of four rows cheaper than four tokens here. Then greedy, 256 tokens, off/draft and draft/off: Gemma as shipped; with `draft-mtp` and the assistant file; with `-ngl 0` at three and at four threads; Qwen3.5-4B as shipped and with its own head; `ngram-mod` on a copy-heavy edit. Total generation ms over all delivered tokens (§4.123's effective rate), drafted and accepted, `gpu_stats`, P-core frequency, es2gears | 6 loads, 14 requests, 25 min | **Closed 12-21 but for the P-cores (§4.169, §4.170).** Stopped by an OOM kill after 9 of 14; the Qwen cells ran after it. Gemma: proposals 73.6% of the time on code and 56% on the edit, `ngram-mod` 58% and 37% on the edit, the same ids, ≥59.2 FPS. Qwen3.5-4B's own head: 101.6% of the time. The hybrid load was killed at 5,779 MiB unevictable, and the owner set the P-cores aside. The bar: 5% less time on the completed answer at ≥55 FPS. Each arm repeats its own answer (§4.160); a draft that parts from its control is reported. The same rows say whether 12-21's 5–8 t/s came with a lower clock or a hot die, without an A/B |
| L3 Return | What does coming back from nothing cost? | `b6_return.py`'s eject case set for the Air's models: warm; unloaded with the file's pages cached; unloaded with them dropped (`posix_fadvise`, no root). First useful delta and end with save, load and restore; `MemAvailable` given back | 4 loads, 8 requests, 15 min | **Closed 12-21 (§4.170).** `comeback.py` in `b6_return.py`'s place, Gemma alone. First token 3.7 s from nothing (0.13 warm, 48.5 cold), the warm reply; an unload gives back 4.1 GiB in 0.5 s. Bar met: an idle unload is worth designing in the governor, which must save first: the worker's own `--sleep-idle-seconds` would leave without one |
| L4 Depth | How deep can this Air read, and does the model keep it? With L1's `--lazy-mode on`: as shipped 65,536 projects to 6.62 of 7.32 GiB (§4.46). The 768 MiB over 16,384 is of the kind that stays in RAM (§4.168): the desktop gives it up | `bench.py depth`'s ladder set for the Air: 8,000, 16,000, 32,000 and 60,000 tokens at a capacity of 65,536, 64 out. At 32,000 the planted facts, and the slot saved and restored (bytes, seconds). §12.5's long-context readings | 1 load, 116,000 tokens read: 30–45 min, most of it waiting | **Closed 12-21 (§4.171), no stop.** `deep.py`: each rung read on from the last, so 59,505 tokens were read once, in 25 minutes with the questions; fifteen facts, asked at every rung; a return at 32,574 and at 59,505. 36 of 36 exact. 21.6 minutes to 59,505 from cold, 4.8 s from a slot. Frames hold to about 50,000 tokens. `Unevictable` 5,452 MiB at most, `MemAvailable` 121 at least. Its stop rules stand for any repeat: `MemAvailable` plus free swap under 1,024 MiB (`calibration_guard.available_mib`), an OOM kill, a GPU fault or a timeout, budget 0 first (§4.29). For the under-12 GiB tier, which §4.46 left without a ladder: 32,768 is supported, the owner's to take |
| L5 Frames | Can a long task stay in a short window? | Fixed messages, nothing generated fed back (`b7_agent.py`'s rule): a 12-step tool trace as one thread, then as a spine (system, task, ledger) where each step is read in a frame that is dropped once its ≤150-token finding joins the ledger. `b6_context.py` (Gate 4, §4.98–4.100) is the nearest instrument. Peak tokens, tokens read and reused a request, the checkpoint chosen at each drop, wall | 50 short requests, both models, 30 min | **Closed 12-21 (§4.172): disproved by its rule.** `spine.py`, twelve files of 23,000 tokens, 52 requests. The spine read 12% more tokens than the thread: each step returns to the checkpoint at the system message's end and reads the task and ledger again. It took 77% of the seconds on Gemma and 94% on Qwen3.5-4B in a sixth of the window. The model's own findings carried 4 and 8 of 12 facts; the thread listed 10 and 12. The rule was: disproved if frames read more than the thread |
| L6 Work | Does any of it finish real work? | One MiLE cycle (§16.1). Pi in the lab's box (`lab/pi-box`, `workbox.py`, `atwork.py` taught the Air's models). A: the installed setup. B: what L1–L5 kept, with a small tool profile: capped reads, edits as hunks, a reasoning limit by §16.4's sampler path where the template has the markers, else thinking off. Harbor A then B, Relay B then A, Aside both. Then ask the model what got in its way | 4 trials of ≤30 min and Aside: two sittings | Pass, reject or inconclusive a task. A model that fails both arms on reasoning is a result about the model. **Closed 12-21 (§4.180, §4.181).** A: Harbor pass (268 s), Relay pass (986 s), Aside reject (9 of 10, one 44.3 s answer thinking). B, its tool trials on the owner's waiver of a witness that failed on its reply's form: Harbor reject (a 154-call loop, 528 s), Relay reject (a syntax error handed off at 392 s), Aside pass (10 of 10). Gemma does the work as installed; B's bundle loses it. The interview named the loop but misread its cause and claimed it lacked error types it had |
| L7 Builds | Only what L1–L6 point at | One copy of the tied embedding; idle unload and named slots in the governor; preset lines by RAM tier | Each its own permission | CPU reference first, then a short trace (§4.25). **First change 12-21 (§4.182)**, a lab arm, not a build: arm A with the assistant head. Harbor reject (wrong value, 209 s), Relay pass (267 s); 1.3–1.5 times A's rate a token, and its greedy answers part from A's, so a run is another path |

L0–L6 are closed (§4.168–§4.172, §4.180, §4.181). L6 found that Gemma finishes both
tool tasks as installed, with thinking on, inside 30 minutes on a hot
Air, and that arm B's bundle (head, tool profile, thinking off) finishes
neither. What L7 tries next, one change on A, is the owner's. L6 loaded Gemma with
`--lazy-mode on` at 32,768 and runs Pi as a thread: L5's spine was
sooner but lost what the model did not note. L2 picked a route a
model: Gemma's assistant head, Qwen3.5-4B plain. A sitting of L6 is
half an hour of work: §4.172's heat is in its second half. `-ngl 0`
under 12 GiB is outside `A3I_HYBRID_MIN_GB`. With
`a3i-presets`' own arguments for four P-cores (four threads, two for
batches, batches of 4,096) it does not load on the Air (§4.169). The
Max's thread counts (§4.27, §4.28) are not carried over.

### 17.4 What could ship, and what is not proposed

- **Candidates**, each a separate measured release change with the
  Air's row in the changelog: Gemma's proposals (L2, §4.169: the
  assistant file has to come with the model, and `air.py` has to hold
  its bars with it first); an idle
  unload (L3 met its bar, §4.170) and named slots in the governor; a small-context Pi profile
  under `harnesses/`; reading ahead while the desk is idle on AC, on
  the idle budget the governor already has. One Air's result is this
  Air's (`hardware/README.md`).
- **Shipped 12-21** on the owner's word: `A3I_LAZY=1` under 12 GB,
  `lazy-mode = on` in the `[*]` preset (CHANGELOG; L1, §4.168). This
  Air's installation took it through `install.sh`: both models' workers
  carry `--lazy-mode on`, and `calibrate.py`'s check of the installation
  accepts it. And a window of 32,768 under 12 GB in place of 16,384
  (CHANGELOG; L4, §4.171), installed here the same way.
- **Not proposed.** A spine or frames in a harness for these models
  (L5, §4.172). Another budget: 3 and 8 ms were compared twice
  (§4.19, §4.160). Pacing generation, an idle budget of 0, the GPU's
  clock (AGENTS.md, rejected). A kernel or driver change. Another
  model or a projector: a download and a model choice, the owner's
  (§15). `q8_0` keys and values before a window fails to fit in f16:
  Gemma's generation attention read 87–89% on the Max (§4.45).

### 17.5 Run authority

- No approval stands: the goes for L0 to L6 (12-21) are spent. Each
  lab is asked once and plainly, with its cost and stop rule, and
  started on the owner's go.
- Private router, governor, slot directory and control file. On 8 GB
  a lab worker and an installed one do not fit together: if the
  installed router holds a model, the lab does not start. Never unload
  the owner's.
- No browser on the Air (the owner, 12-21): `progress.py dash` in a
  second terminal, opened before the run. Power, other cores,
  `MemAvailable` and `gpu_stats` in every row. No repeat to remove a
  condition.
- Results under `lab/results/air/`, findings as §4.x, and this section
  marked with what each lab closed.
