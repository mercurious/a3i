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

A different driver, refresh, context, model or foreground breaks the comparison.
Check [saved plan gaps](../../../lab/README.md#offline-discovery-and-planning)
first: missing heap, headroom and build evidence block reuse. Historical
`qwen` is unpinned, not `qwen4`. No Max limits or settings transfer.
