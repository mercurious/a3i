# apple,t6001 · M1 Max

[Evidence index](../../README.md) · [Archived description](../../../lab/calibration/m1-max.json)
(composite, not a single boot). MacBookPro18,4, 8P+2E, 64 GB, Apple M1 Max
(G13C C0), Asahi 7.3.4, 16 KiB pages, Plasma Wayland at **120 Hz**.

## Can shorter compute submissions protect the desktop?

**Verified · 2026-12-06–08.** Rendering and inference shared the GPU.
Honeykrisp 26.2.8 passed LOW priority through, but Asahi `workqueue.rs`
(`fairydust` `59b64a2cbf15`, local non-GPU changes) overrode compute
priority fields unless debug bit 48 was set. LOW alone did not rescue
2 ms jobs (17–18 FPS); with the bit set they reached 113–114 FPS.
This was a debug path, not proof of safety or a reason to change a boot
([DOSSIER.md](../../../DOSSIER.md) §§4.5, 4.9).

The [patched llama.cpp b13019 backend](../../../patch/README.md) requested LOW;
the governor selected 3 ms, no gap, heavy graphs only. In the
[second Gate 2 run](../../../lab/results/gate2.json) (12-07 23:42–12-08
00:09, context 8,192, idle detection off, other WebGPU pages closed), clean Gemma prompt
windows rose from 92–100 to 115–118 FPS, at 180.3 instead of 249.5 t/s;
generation held 14.3 t/s. Exact gate build hashes unknown.

**Derived · §4.12.** Gemma E4B q4_0 and Inkling-2-Mini Q4_K_XL, clean
and scrolling Chrome: 16/16 at ≥90% of paced prompt / unpaced generation
speed and ≥105 / 110 FPS. **Two GPU timeouts** at teardown, server idle;
driver recovered, OOM unknown ([digest notes](../../../lab/gate2-notes.json)).

## What does the GPU itself report?

**Verified · 2026-12-20**, kernel `7.3.4-dpalt7.asahi.fc45.aarch64+16k`
(the owner's private build, as is `dpalt8`; no released kernel has this),
firmware 13.5, on battery, one request, no frame count beside it
([DOSSIER.md](../../../DOSSIER.md) §§4.120, 4.121).
The firmware's statistics channel, which the `asahi` driver otherwise drops,
published as `/sys/class/drm/card*/device/gpu_stats`; six clock states,
388.8–1,296 MHz by the devicetree. Qwen4-35B-A3B (hybrid), 525 tokens read
in 3.59 s, 128 written in 7.41 s:

| Span | Powered on | At 1,296 MHz | Filtered power | Hottest die sensor |
|---|---|---|---|---|
| Prompt on the GPU | 98.1% | 96.8% | 20.2 W | 60.3 °C |
| Answer on the CPU | 6.8% | 0.03% | 3.2 W, the filter falling | 61.7 °C |

An earlier capture of the same messages from the kernel log
([raw](../../../lab/results/fwstats/qwen4-prompt-12-20.log.gz)) agrees: 96%
on, 19.3 W. The power value is filtered over about a second.

**Scope.** One model, one short cold prompt, one machine. It agrees with §4.24
(a prompt already runs at the top clock, so the operating point is not a
tuning lever), by reading rather than by power draw. It measures no frames
and qualifies no setting. Gate 2 and the driver comparison below were taken
on earlier kernels, without these readings; the kernel differs, so they do
not transfer either way without a matching observation. Invalidated by a
firmware or driver whose message layouts differ. Not exposed: per-process
use, energy, the unit of the `Power` message.

## Which driver and workload?

**Verified · 2026-12-17**, kernel `7.3.4-dpalt6.asahi.fc45.aarch64+16k`,
paced server `7f6ead1`, Vulkan backend SHA-256 prefix `342d5694`:

- [§4.49 private worker](../../../lab/results/bench/2026-12-17-mesa2628.json):
  a3i `80af732`, ICD **26.2.8** `f7211d9b`, session RPM **26.3.2**.
  [Device report](../../../lab/results/mesa2628/test-FLASH_ATTN_EXT.log):
  32,077 MiB heap, 32 KiB shared memory. No cooperative matrix or memory
  budget extension (§5). Storage range only rounded to 2 GiB; exact range
  and single-allocation limit unknown. Do not borrow §4.59's other ICD limit.
- [§4.51 system ICD](../../../lab/results/bench/2026-12-17-c.json): a3i
  `8c51a30`, **26.3.2** `9db58d81`, reduced terminal motion, context 65,536.
  At 8 ms, Gemma prompt beside Chrome held 118 FPS but 2.5% of browser
  frames were late. Qwen4 lost an attempt to OOM; one installed-block GPU halt.

**Rejected · §4.49:** a worker ICD rollback as the fix for this slowdown.
Clean Gemma read 245.7 t/s on 26.2.8 vs 247.6 on the 26.3.2 repeat.

**Hypothesis [INFERENCE]:** 3 ms could reduce Gemma's Chrome misses on
the latter stack. First compare saved identities and the [budget plan](../../../lab/README.md#supervised-calibration);
a changed ICD, backend, context or refresh breaks the match. Only an approved
paired comparison could establish benefit. No reduction disproves it;
above 1.1% late still fails even with a reduction. Neither archive selects a delta.
