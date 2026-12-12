small, prompt: a batch of 512 tokens at a context of 3840

| Op | Nodes | Vulkan0 ms |
|---|---|---|
| MUL_MAT q4_0 | 342 | 1343.2 (68%) |
| FLASH_ATTN_EXT | 42 | 558.6 (28%) |
| RMS_NORM | 302 | 23.6 (1%) |
| 14 others under 1% | 720 | 47.9 (2%) |
| **Sum** | 1406 | 1973.2 (100%) |
| Sum as t/s | | 259.5 |
| Measured t/s (parity.py) | | 268.3 |
| Vulkan0, GET_ROWS q6_K: not supported, runs on the CPU | 1 | – |

small, generation: a token at a context of 7168

| Op | Nodes | Vulkan0 ms |
|---|---|---|
| MUL_MAT q4_0 | 342 | 21.9 (44%) |
| FLASH_ATTN_EXT | 42 | 12.2 (24%) |
| RMS_NORM | 302 | 5.5 (11%) |
| MUL_MAT q6_K | 1 | 3.7 (7%) |
| MUL | 363 | 3.0 (6%) |
| ADD | 127 | 1.1 (2%) |
| ROPE | 66 | 0.66 (1%) |
| 10 others under 1% | 163 | 1.8 (4%) |
| **Sum** | 1406 | 49.8 (100%) |
| Sum as t/s | | 20.1 |
| Measured t/s (parity.py) | | 19.4 |
| Vulkan0, GET_ROWS q6_K: not supported, runs on the CPU | 1 | – |

mid, prompt: a batch of 512 tokens at a context of 2048

| Op | Nodes | Vulkan0 ms |
|---|---|---|
| MUL_MAT_ID nvfp4 | 88 | 1596.7 (30%) |
| MUL_MAT f32 | 624 | 1058.4 (20%) |
| FLASH_ATTN_EXT | 48 | 928.4 (18%) |
| MUL_MAT q8_0 | 289 | 900.9 (17%) |
| CONT | 384 | 152.1 (3%) |
| MUL_MAT_ID q8_0 | 8 | 134.3 (3%) |
| MUL | 714 | 71.6 (1%) |
| MUL_MAT bf16 | 64 | 68.7 (1%) |
| 22 others under 1% | 4097 | 332.9 (6%) |
| **Sum** | 6316 | 5244.1 (100%) |
| Sum as t/s | | 97.6 |
| Measured t/s (parity.py) | | 72.6 |
| Vulkan0, not timed: an empty tensor | 48 | – |

mid, generation: a token at a context of 3584

| Op | Nodes | Vulkan0 ms |
|---|---|---|
| MUL_MAT_ID nvfp4 | 88 | 45.1 (33%) |
| MUL_MAT f32 | 624 | 18.4 (13%) |
| MUL_MAT q8_0 | 289 | 15.4 (11%) |
| FLASH_ATTN_EXT | 48 | 8.1 (6%) |
| RMS_NORM | 400 | 7.1 (5%) |
| ADD | 824 | 6.3 (5%) |
| SCALE | 629 | 6.0 (4%) |
| MUL | 714 | 5.9 (4%) |
| CONCAT | 413 | 3.7 (3%) |
| CONT | 384 | 3.7 (3%) |
| MUL_MAT_ID q8_0 | 8 | 2.3 (2%) |
| TANH | 289 | 2.1 (2%) |
| MUL_MAT bf16 | 64 | 2.0 (1%) |
| CPY | 241 | 1.8 (1%) |
| SOFT_MAX | 120 | 1.6 (1%) |
| L2_NORM | 144 | 1.5 (1%) |
| 13 others under 1% | 917 | 7.5 (5%) |
| **Sum** | 6196 | 138.5 (100%) |
| Sum as t/s | | 7.2 |
| Measured t/s (parity.py) | | 7.3 |
| Vulkan0, not timed: an empty tensor | 48 | – |

qwen4, prompt: a batch of 512 tokens at a context of 1792

| Op | Nodes | Vulkan0 ms |
|---|---|---|
| MUL_MAT q8_0 | 412 | 1341.6 (50%) |
| FLASH_ATTN_EXT | 10 | 298.0 (11%) |
| MUL_MAT_ID q4_K | 48 | 225.4 (8%) |
| MUL_MAT_ID q5_K | 48 | 223.9 (8%) |
| GATED_DELTA_NET | 30 | 212.0 (8%) |
| MUL_MAT_ID q6_K | 24 | 122.9 (5%) |
| RMS_NORM | 214 | 47.9 (2%) |
| MUL | 308 | 46.8 (2%) |
| MUL_MAT f32 | 80 | 43.4 (2%) |
| MUL_MAT bf16 | 22 | 32.3 (1%) |
| 34 others under 1% | 1946 | 109.3 (4%) |
| **Sum** | 3142 | 2703.6 (100%) |
| Sum as t/s | | 189.4 |
| Measured t/s (parity.py) | | 132.0 |
| Vulkan0, not timed: an empty tensor | 61 | – |
| Vulkan0, not timed: a source over 4 GiB | 1 | – |

qwen4, generation: a token at a context of 3328

| Op | Nodes | Vulkan0 ms |
|---|---|---|
| MUL_MAT q8_0 | 412 | 18.5 (28%) |
| MUL_MAT_ID q4_K | 48 | 5.0 (8%) |
| RMS_NORM | 214 | 3.8 (6%) |
| FLASH_ATTN_EXT | 10 | 3.4 (5%) |
| MUL_MAT_ID q5_K | 48 | 3.4 (5%) |
| ADD | 385 | 3.1 (5%) |
| MUL_MAT q6_K | 1 | 2.9 (4%) |
| MUL | 308 | 2.8 (4%) |
| SCALE | 233 | 2.2 (3%) |
| MUL_MAT f32 | 80 | 2.0 (3%) |
| CPY | 122 | 1.8 (3%) |
| MUL_MAT_ID q6_K | 24 | 1.8 (3%) |
| GET_ROWS f32 | 104 | 1.8 (3%) |
| GATED_DELTA_NET | 30 | 1.4 (2%) |
| SIGMOID | 192 | 1.4 (2%) |
| ARGSORT | 40 | 1.0 (2%) |
| SOFT_MAX | 40 | 0.86 (1%) |
| SILU | 112 | 0.83 (1%) |
| FILL | 91 | 0.81 (1%) |
| MUL_MAT bf16 | 22 | 0.76 (1%) |
| DSV4_HC_POST | 80 | 0.74 (1%) |
| 23 others under 1% | 546 | 5.6 (9%) |
| **Sum** | 3142 | 65.8 (100%) |
| Sum as t/s | | 15.2 |
| Measured t/s (parity.py) | | 17.1 |
| Vulkan0, not timed: an empty tensor | 61 | – |
| Vulkan0, not timed: a source over 4 GiB | 1 | – |

ms: an op's time per run alone on the backend, times the nodes of that op in the graph; the share of the column's sum in brackets. Sum as t/s: the tokens of the graph over the sum. Measured: parity.py's clean desktop, median of three rounds, stock and metal rows. Share of the difference: of Vulkan's sum minus Metal's.
