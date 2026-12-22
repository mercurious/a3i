# apple,t8103 · M1 MacBook Air (2020)

[Evidence index](../../README.md) · [Archived description](../../../lab/calibration/m1-air.json).
The identifier names the M1; no device-tree capture. 4P+4E, 8 GB (7.3 GiB
visible), Asahi `7.1.13-dpalt6` (abbreviated), 16 KiB pages, Mesa 26.2.8
Honeykrisp, Plasma 6.8.4 Wayland at **60 Hz**. The preemption argument was
present; no independent preemption or LOW-priority test. GPU stepping,
Vulkan features and limits, loaded ICD hash, a3i and backend revisions unknown.

## Does a shorter budget buy frames on the Air?

**Verified.** On this memory-constrained M1 the [Air adapter](../../../lab/air.py)
requested `HK_SYSMEM` at ¾ of RAM. Both models loaded; this measures neither
heap size nor spare RAM. The patched llama.cpp Vulkan backend paced heavy
graphs, leaving generation unpaced through the governor. Gate 2 used the
b13019 source corpus, context 8,192, Gemma E4B q4_0 and Qwen3.5-4B Q4_K_M,
clean and scrolling Chromium 158. Not the service context or C3 corpus.

**Derived** from the [historical gates](../../../lab/README.md#offline-gate-2-replay):
105 / 110 FPS × 60/120 = 52.5 / 55 FPS prompt / generation. The speed
bars stayed at 90% of paced prompt / unpaced generation. Both runs failed
**on generation speed, not frames**:

| Observation | Result | Four misses |
|---|---|---|
| [2026-12-10 22:24](../../../lab/results/air/2026-12-10/gate2.json), 3 ms, before tile patch | 12/16 | Both models beside Chromium, 79–88% |
| [2026-12-13 00:43](../../../lab/results/air/gate2.json), 8 ms, Honeykrisp tile patch, AC after an hour's rest | 12/16 | Gemma on both desktops, 85–89% |

No logged GPU timeout or OOM in either window ([digest notes](../../../lab/gate2-notes.json);
[DOSSIER.md](../../../DOSSIER.md) §§4.14, 4.19). Not safety qualification.

**Rejected:** 8 ms necessarily caused Qwen's 54–56 FPS lows. In the
[12-13 same-server comparison](../../../lab/results/air/gate2-budgets.json)
beside Chromium, both budgets held ≥59 FPS over three rounds; 8 ms read
at 100–104% of 3 ms. No clear winner. The two gates changed tiles too;
no isolated tile benefit measured here.

**Hypothesis [INFERENCE]:** order drift inflated the Gemma generation loss.
Cheapest check: compare adjacent [12-13 alternating pairs](../../../lab/results/air/gate2-decode-turns.json)
beside Chromium. A persistent ratio below 90% would contradict an order-only
explanation; pairs were within 3%. No SoC temperature reading proves heat.
This does not reverse either failure.

## Where do the 8 GB go?

12-21, `7.3.8-dpalt8`, Mesa 26.3.2 (ICD `9db58d81…`), b13019 `7f6ead1`.
A [header reading](../../../lab/results/air/2026-12-21-layout.txt) and
an archived load log; no model run ([DOSSIER.md](../../../DOSSIER.md) §4.167).

**Verified.** Gemma E4B q4_0 (`676c3507…`) at 16,384 with `-ngl -1`
reserves 5,921 MiB of 7,496 visible: 2,205 a per-layer lookup table
held in RAM, the tied embedding twice (525 + 525), 2,171 products,
296 KV, 199 compute. Device-local heap by `vulkaninfo`: 3.66 GiB;
the service requests 5,622 MiB. Not a reading of resident memory.

**Derived.** 256 MiB of f16 KV for 16,384 cells is 16 KiB a token:
65,536 reserves 768 MiB more than 16,384.

**Verified** ([12-21 14:51](../../../lab/results/air/lazy.json), backend
`e793c687…`, AC, no browser, one run, the lazy arm second; §4.168).
With `--lazy-mode on`, which a3i sets under 12 GB since 12-21 (`A3I_LAZY`), the
server holds 2,182 MiB less (resident plus swapped), gives the same 64
greedy ids and reads and generates at 100.7% and 98.7% of the shipped
arm: 121–123 and 12.2–12.4 t/s at 16,384 through the governor at 8 ms,
es2gears ≥58.8 FPS reading. As shipped the table was in swap, not RAM:
the load wrote 3,095 MiB to the swap file, against 8. `MemAvailable`
was 387–952 MiB in both arms. Qwen3.5-4B Q4_K_M at 16,384 reserves
3,927 MiB, all through Vulkan, 32 KiB a token of window.

**Verified** ([12-21 15:14](../../../lab/results/air/decode.json), §4.169,
one run). What a server reserves through Vulkan is unevictable: the
kernel killed a `-ngl 0 -b 4096 -ub 4096` load of Gemma at 5,779 MiB
unevictable with 5,371 MiB of swap free. Gemma on the GPU reserves
3,716 MiB of that kind. With its assistant head and three proposals
Gemma gave the same 256 greedy ids in 73.6% of the time (18.3 against
13.5 t/s) and an edit in 56%; `--spec-type ngram-mod` the edit in 58%
and 37%; es2gears ≥59.2 FPS.

**Rejected** ([12-21 15:39](../../../lab/results/air/decode-qwen.json),
§4.170, two requests each way): that Qwen3.5-4B's own proposal head
pays on this GPU. The same 256 ids in 101.6% of the time (11.7–11.8
against 11.8–11.9 t/s), and 399 MiB more reserved.

**Verified** ([12-21 15:41](../../../lab/results/air/comeback.json),
§4.170, one conversation of 5,430 tokens). With the governor's slot
cache Gemma answers a saved conversation 3.7 s after being asked with
no model in memory and neither file in the page cache (0.13 s warm,
48.5 s cold), the same reply. Unloading takes 0.5 s and returns 4.1 GiB:
`Unevictable` 4,435 → 454 MiB.

**Verified** ([12-21 15:58](../../../lab/results/air/deep.json), §4.171,
one run of 25 minutes). At a capacity of 65,536 Gemma read one document
to 59,505 tokens with no kill, halt or timeout: 4,581 MiB pinned at the
load, `Unevictable` 5,452 MiB at most, `MemAvailable` 121 at the least.
Fifteen planted strings recalled exactly at every depth asked, 36 of
36. From cold 68 s to 7,609 tokens, 493 s to 32,574, 1,295 s to 59,505
(derived as a sum); 11.5 to 6.7 t/s out. es2gears ≥55.4 FPS to 32,574
tokens and under 52.5 from about 50,000. Back from an unloaded model in
5.4 s at 32,574 and 4.8 s at 59,505, slots of 650 and 1,092 MiB.

**Shipped 12-21** (§4.171): 32,768 tokens of context under 12 GB, in
place of 16,384. Verified through this Air's installed units, one short
request a model: `Unevictable` 4,538 MiB with Gemma loaded, 5,006 with
Qwen3.5-4B, 441–447 with neither.

**Verified** ([12-21 16:40](../../../lab/results/air/spine.json), §4.172,
one run of 32 minutes in a fixed order). At 32,768 a conversation of
twelve files grew to 25,252 tokens on Gemma and 24,541 on Qwen3.5-4B
with es2gears ≥56.2 FPS in all 165 reading windows; `Unevictable`
4,811 and 5,336 MiB at most, `MemAvailable` 142 and 71 at the least.
Gemma listed 10 of 12 planted strings at the end, Qwen3.5-4B 12.

**Rejected** (the same run): that dropping each file from the window
for a line in a ledger reads no more. It read 12% more tokens in 77%
(Gemma) and 94% (Qwen3.5-4B) of the seconds, and the models' own lines
carried 4 and 8 of the 12 strings.

**Verified, a condition** (the same run): the die reached 93–96 °C
after half an hour of work. In seven of the last arm's twelve reads the
GPU's mean clock was 954–1,137 MHz of 1,278; they read at 77% of the
others' rate and es2gears fell to 48.8–53.1 FPS.

**Verified** ([12-21 17:45](../../../lab/results/air/l6/air-l6/), §4.180,
L6's first sitting, one run a cell, the Air on an ice pack). Gemma at
32,768 as installed, in Pi 1.10.0, restored §15's Harbor service:
verified 268 s after the brief, 11 requests, ≥59.4 FPS. Ten short
questions each asked of an unloaded model: all correct in both arms;
with thinking on one took 44.3 s, with thinking off and the assistant
head all ten took 3.6–14.8 s. The assistant head raised `Unevictable`
to 4,952 MiB after the load, 5,094 at most. Harbor's generation heated
the die from 76 to 96 °C and took the GPU's mean clock from 1,276 to
1,106 MHz on the ice pack.

**Verified** (the same session, 18:00–18:38, §4.181): as installed,
thinking on, Gemma also fixed §15's log reader, verified 986 s after the
brief, with the die at 89–98 °C and the GPU near 1,140 MHz.
**Rejected** on this Air, one run each: the assistant head with thinking
off and a capped tool profile for tool work. Harbor looped on an invalid
command to the request limit; Relay handed off a syntax error.

**Verified, one run each** (18:41–18:51, §4.182): the assistant head
added to the installed setup, thinking on, writes 1.3–1.5 times as
fast in Pi with no frame cost and 200–340 MiB more pinned, but its
greedy answers part from the plain setup's: Relay passed in 267 s,
Harbor set the wrong value. Not a recommended setting yet.

Another file, quantization, loader revision or desktop invalidates these.

A different driver, refresh, context, model or foreground breaks the comparison.
Check [saved plan gaps](../../../lab/README.md#offline-discovery-and-planning)
first: missing heap, headroom and build evidence block reuse. Historical
`qwen` is unpinned, not `qwen4`. No Max limits or settings transfer.
