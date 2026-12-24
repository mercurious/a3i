# Patches for llama.cpp

`ggml-vulkan-pace.patch` applies to llama.cpp b13019 as bundled by Unsloth Studio
(`~/.unsloth/llama.cpp`, source commit 2b6867f). It is the gate 1 spike of `../DOSSIER.md`; results
are in §4.8 there.

`ggml-vulkan-low-priority.patch` goes on top of it and adds `GGML_VK_QUEUE_PRIORITY_LOW`: the
backend's queues are created with `VK_KHR_global_priority` LOW. It only has an effect on a kernel
with compute preemption on (`asahi.debug_flags=281474976710656`).

`ggml-vulkan-honeykrisp-tiles.patch` is the last Vulkan patch. It changes one thing, on the Honeykrisp driver
only: the shape of the tile the matrix-product shaders work in. The backend gives this driver its
medium tile, 64 × 64, as four warps of 32 × 32 with 32 sums a thread; the patch makes that eight
warps of 16 × 32 with 16 sums a thread (`BLOCK_SIZE` 256, `WM` 16, `WN` 32, `WMITER` 1, `TM` 4,
`TN` 4). The matrix products of a 512-token batch then take 19–33% less time on the M1 Max, with
the same results (`test-backend-ops test`); `../DOSSIER.md` §4.18 has the other shapes tried. It
has no switch.

## Server observations and cache continuity

`llama-server-cache.patch` applies to `tools/server`, `common`, `src` and `ggml-vulkan`
in upstream b13019 (`7f6ead1`) after the three Vulkan patches. `ggml-cpu-arm.patch`
goes last. Rebuild the server and its libraries together, including the Vulkan backend
(`../README.md`, Build). Neither patch changes the control block layout below.

The governor tags a completion and any slot restore it triggers with `X-A3i-Request`. The
router and its model worker send observations for that number to `A3I_EVENTS`, the path of a
private Unix datagram socket. No prompt content, no server response changes, no wait for the
reader. The governor timestamps the first useful stream delta itself: an SSE ping after 30 s
can precede any answer by minutes (`../DOSSIER.md` §4.57).

The worker's `queued` event with `queue_ms` and `capacity` reports the target slot
at admission. These optional fields describe the loaded worker, not the router's
opt-ins or a prediction of what the request will use:

- `offload_min_batch`: the per-operation floor read from the initialized Vulkan
  device. Omitted if operation offload is disabled, the device or query is unavailable,
  or the threshold is negative. It does not count GPU work.
- `gpu_layers`: model layers assigned to devices, counting the output layer and
  capped at the model's layer count including that layer. Zero still allows
  individual operations to run on the GPU.
- `threads`: the generation thread count in the target context, not batch threads.
- `speculative`: the single initialized implementation (for example `draft-mtp`),
  or `none` without a drafter or draft budget. Omitted for multiple implementations.
  This does not say whether the request drafted or accepted tokens.

Prompt reuse is decided on rendered tokens at the server, not on session ids. The server can
keep a matching prefix only if it has the state needed to resume there. A checkpoint covers
the parts of model memory that cannot simply be rolled back, including recurrent state.
The inspector reports where the server actually resumed, not an estimate from comparing two
clients' message lists. See `../governor/README.md`, Server observations.

The router and each worker parse `--slot-save-path` separately. A missing directory
is allowed: loading a worker is not a disk save, and the governor can recreate
the path on its next enabled save. This does not enable storage or create a
directory in llama.cpp. An empty argument or existing non-directory is still invalid.

Where the model needs checkpoints and the template identifies the first user message, keep
the checkpoint before it (the preceding system and tools) within the existing per-slot limit.
On a branch, compare the tokens actually resumable on each compatible RAM entry against the
live slot. A compaction retaining less than a quarter of the old prompt can still qualify if
it keeps the stable boundary or a reusable block. Protect the incoming entry while saving the
outgoing one; when borrowing less than half of a conversation keep its original state in RAM
subject to the usual limits. `cache_prompt: false` forces a fresh read, not a permanent ban
on a later request using the new state.

## Short reads and generation

- On little-endian ARM with dot product but not i8mm, `ggml-cpu-arm.patch` uses NEON
  reductions and four-column activation panels for eligible q4_K, q5_K, q6_K and IQ4_XS
  matrix products. It does not repack the host weights that the GPU also needs. Reference
  execution and incompatible layouts retain their existing paths (`../DOSSIER.md` §4.75–4.80).
- `A3I_DENSE_SHORT=1` in the router lowers `GGML_OP_OFFLOAD_MIN_BATCH` from 512
  to 64 only for host-weighted dense `qwen35` with embedding width 5,120, feed-forward
  width 17,408 and Q4_K_M file type. Requires the control file and LOW queue. No change
  to a custom threshold or routed Qwen4. Offload is per operation, not per request.
- `A3I_QWEN4_SHORT=1` is separate and **off by default**. On the 64 GB M1 Max,
  `a3i-presets` verifies both Qwen4 UD-Q4_K_XL shards before writing the
  `a3i-qwen4-short` preset key. The router checks the final model path, zero GPU
  layers, LOW queue, pace control and inherited 512 before setting **only that
  worker** to 128. No new shader or dispatch cut. Faster tool results, more late
  Chrome frames (`../DOSSIER.md` §4.109–4.113).
- `A3I_MTP=1` in `a3i-presets` selects three built-in draft positions on the verified
  27B GGUF on the 64 GB M1 Max. Short target verification uses the generation threads.
  A full pending recurrent window can back up within its bound after restore (§4.89).
  Earlier GPU work and multi-token verification can both change greedy output.
- `A3I_SLOT_BRANCH=1` lets an explicit save append one previous, longer text state
  from RAM, followed by its context checkpoints, the newest that fit under `--cache-ram`:
  without one a model with a sliding window rereads that state for any request but its
  exact continuation (`../DOSSIER.md` §4.196). One slot only, no projector or adapter. A damaged appendix does not
  invalidate the primary state. The governor still decides whether to save anything
  and limits the disk cache. The service sets all four switches; 0 disables each.

## Paced submission for ggml-vulkan

The AGX GPU runs a queue submission to the end before another client gets a turn. With pacing on,
the backend keeps submissions short and leaves the GPU idle between them:

- **Heavy nodes** (the budget or more, estimated from flops) are recorded through
  `ggml_vk_pace_dispatch`. A dispatch estimated to outlast the budget is cut along its workgroup
  grid with `vkCmdDispatchBase`; each part is a submission of its own, waited for and followed by
  the gap. The matrix product and flash attention also split their inner dimension (the existing
  `split_k` paths), because a part cannot get shorter than one workgroup takes.
- **Attention** is cut another way (`../DOSSIER.md` §4.29, §4.30). Its shape changes with every
  batch, as the cache grows, so nothing learned by shape lasts. The GPU runs a number of its
  workgroups at a time, a round, 64 on an M1 Max: a part with fewer is no shorter, and one with a
  round and a half takes as long as two. A long attention dispatch is cut in whole rounds: the
  first part is one, and what a round took says how many the next part has room for in the budget,
  at most twice those of the part before. The round is measured once for each attention pipeline,
  on the first long dispatch whose round takes 1 ms or more: parts of 1, 2, 3, … cells of eight
  workgroups or fewer, the same workgroups run again each time, until one takes half as long
  again. Until then the dispatch is cut in columns, steered the same way.
- **Other nodes** are submitted two at a time and not waited for. `VK_PACE_ALL` paces them too.
- Costs are learned while running: per node shape and dispatch, from the time each submission took.
- Budget, gap and flags are read on every dispatch, so they can change in the middle of a graph.
- With `VK_PACE_HEAVY_GRAPHS`, only a graph that has a heavy node is paced. Any other graph runs as
  with pacing off. On a kernel with compute preemption that paces the prompt and leaves token
  generation alone, with no governor (`../DOSSIER.md` §4.11). The choice is made when a graph starts.

Pacing off (the default) is the stock code path.

## Original gate 1 build

```sh
cp -r ~/.unsloth/llama.cpp ~/a3i/build-src && cd ~/a3i/build-src   # a copy; the install is not touched
patch -p1 < ~/a3i/patch/ggml-vulkan-pace.patch
patch -p1 < ~/a3i/patch/ggml-vulkan-low-priority.patch
cmake -S . -B build-a3i -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_VULKAN=ON -DLLAMA_OPENSSL=OFF \
    -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF \
    -DLLAMA_BUILD_TESTS=ON -DCMAKE_PREFIX_PATH=$HOME/a3i/deps/prefix
cmake --build build-a3i --target llama-server test-backend-ops
rsync -a --exclude test-backend-ops build-a3i/bin/ ~/a3i/lab/llama-paced/bin/
```

`deps/prefix` holds SPIRV-Headers, which the backend needs and this machine has no package for
installed. It was made with `git clone https://github.com/KhronosGroup/SPIRV-Headers`,
`cmake -S SPIRV-Headers -B b -DCMAKE_INSTALL_PREFIX=$HOME/a3i/deps/prefix` and `cmake --install b`.
The binaries carry the build directory as RUNPATH; run the copy with
`LD_LIBRARY_PATH=~/a3i/lab/llama-paced/bin`.

## Control

| Variable | Meaning |
|---|---|
| `GGML_VK_PACE_BUDGET_US` | Wall time one paced submission may take, round trip included. 0 or unset: off. |
| `GGML_VK_PACE_GAP_US` | Idle time after each paced submission. |
| `GGML_VK_PACE_ALL` | Pace every node, not only the heavy ones. |
| `GGML_VK_PACE_HEAVY_GRAPHS` | Pace only the graphs that have a heavy node; the others run as with pacing off. |
| `GGML_VK_PACE_CTL` | File mapped shared as the control block below; created if missing. |
| `GGML_VK_PACE_TRACE_US` | Log every paced submission that took this many µs or more, with its pipeline, workgroups and cut, and each round as it is measured. |
| `GGML_VK_PACE_ROUND_WGS` | The workgroups of attention the GPU runs at a time, in place of the measurement. |
| `GGML_VK_PACE_PROBE_MIN_US` | What a round has to take to be measured (1000). 0 measures at every long attention dispatch: for `test-backend-ops`. |
| `GGML_VK_QUEUE_PRIORITY_LOW` | Set (any value) before the server starts: LOW priority queues. |

Control block (`vk_pace_control` in `ggml-vulkan-types.h`), native byte order:

| Offset | Type | Field | Written by |
|---|---|---|---|
| 0 | u32 | `budget_us` | governor |
| 4 | u32 | `gap_us` | governor |
| 8 | u32 | `flags` (1 = `VK_PACE_ALL`, 2 = `VK_PACE_HEAVY_GRAPHS`) | governor |
| 12 | u32 | `light_graphs`, graphs that `VK_PACE_HEAVY_GRAPHS` left unpaced | backend |
| 16 | u64 | `submits` (paced ones) | backend |
| 24 | u64 | `busy_us`, submit to completion | backend |
| 32 | u64 | `idle_us`, slept in gaps | backend |
| 40 | u64 | `max_us`, longest submission; write 0 to restart | backend |
| 48 | u64 × 16 | submissions by wall time; edges 0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 6, 8, 12, 16, 24, 32, 64 ms | backend |

`lab/gate1.py` drives it this way (`pace_set`, `pace_read`).

## Limits

- Only shaders whose SPIR-V does not read `gl_NumWorkGroups` are cut freely. `matmul_id*` and
  `mul_mat_vec*` read it in one term and are cut along the dimensions that term does not involve.
  Any other shader that reads it runs whole.
- `MUL_MAT_ID` has no `split_k`, so its parts stay as long as one workgroup takes.
- Nodes are sorted into heavy and small by flops, not by measured time. A node with few flops and
  a long run time (the 17.6 GB model has some of 3.6–5.5 ms) goes unpaced.
- A new shape has no measured cost. Large dense products can start with more than two parts,
  bounded by the grid. Split-K scratch must fit one storage binding including all batch planes
  (`../DOSSIER.md` §4.99). Attention is cut in rounds from its first run.
- A part of attention cannot be shorter than a round. On the 5 GB model a round outlasts a budget
  of 8 ms past about 20,000 tokens of context, 25–39 ms at 60,000: the cache is split in 16 pieces
  a workgroup whatever its length (`../DOSSIER.md` §4.29).
- The control block is POSIX only (`mmap`).
- The unwaited nodes have no gap, so `gap_us` does not slow decode down. `VK_PACE_ALL` does.
- `VK_PACE_HEAVY_GRAPHS` also leaves a prompt unpaced if it is too short to have a heavy node. At a
  3 ms budget, prompts of 48 tokens (5 GB model) and 32 tokens (17.6 GB model) had none; 64 tokens
  had one on both.
