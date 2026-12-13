small, prompt: a batch of 512 tokens at a context of 3840

| Op | Nodes | Vulkan0 ms | MTL0 ms | Vulkan / Metal | Share of the difference |
|---|---|---|---|---|---|
| MUL_MAT q4_0 | 342 | 1343.2 (68%) | 404.2 (65%) | 3.3 | 69% |
| FLASH_ATTN_EXT | 42 | 558.6 (28%) | 186.7 (30%) | 3.0 | 27% |
| RMS_NORM | 302 | 23.6 (1%) | 4.3 (1%) | 5.5 | 1% |
| 14 others under 1% | 721 | 47.9 (2%) | 22.2 (4%) | 2.2 | 2% |
| **Sum** | 1407 | 1973.2 (100%) | 617.4 (100%) | 3.2 | 100% |
| Sum as t/s | | 259.5 | 829.3 | | |
| Measured t/s | | 268.3 | 875.0 | | |
| Vulkan0, GET_ROWS q6_K: not supported, runs on the CPU | 1 | – | – | | |

small, generation: a token at a context of 7168

| Op | Nodes | Vulkan0 ms | MTL0 ms | Vulkan / Metal | Share of the difference |
|---|---|---|---|---|---|
| MUL_MAT q4_0 | 342 | 21.9 (44%) | 8.7 (54%) | 2.5 | 39% |
| FLASH_ATTN_EXT | 42 | 12.2 (24%) | 2.0 (13%) | 6.0 | 30% |
| RMS_NORM | 302 | 5.5 (11%) | 1.1 (7%) | 4.8 | 13% |
| MUL_MAT q6_K | 1 | 3.7 (7%) | 2.0 (12%) | 1.8 | 5% |
| MUL | 363 | 3.0 (6%) | 1.0 (6%) | 3.1 | 6% |
| ADD | 127 | 1.1 (2%) | 0.34 (2%) | 3.1 | 2% |
| ROPE | 66 | 0.66 (1%) | 0.23 (1%) | 2.9 | 1% |
| SET_ROWS | 49 | 0.42 (1%) | 0.20 (1%) | 2.1 | 1% |
| 9 others under 1% | 115 | 1.4 (3%) | 0.60 (4%) | 2.3 | 2% |
| **Sum** | 1407 | 49.8 (100%) | 16.2 (100%) | 3.1 | 100% |
| Sum as t/s | | 20.1 | 61.9 | | |
| Measured t/s | | 19.4 | 56.2 | | |
| Vulkan0, GET_ROWS q6_K: not supported, runs on the CPU | 1 | – | – | | |

mid, prompt: a batch of 512 tokens at a context of 2048

| Op | Nodes | Vulkan0 ms | MTL0 ms | Vulkan / Metal | Share of the difference |
|---|---|---|---|---|---|
| MUL_MAT_ID nvfp4 | 88 | 1596.7 (30%) | 728.7 (34%) | 2.2 | 28% |
| MUL_MAT f32 | 624 | 1058.4 (20%) | 539.5 (26%) | 2.0 | 17% |
| FLASH_ATTN_EXT | 48 | 928.4 (18%) | 137.8 (7%) | 6.7 | 25% |
| MUL_MAT q8_0 | 289 | 900.9 (17%) | 222.5 (11%) | 4.0 | 22% |
| CONT | 384 | 152.1 (3%) | 246.7 (12%) | 0.6 | -3% |
| MUL_MAT_ID q8_0 | 8 | 134.3 (3%) | 45.6 (2%) | 2.9 | 3% |
| MUL | 714 | 71.6 (1%) | 34.4 (2%) | 2.1 | 1% |
| MUL_MAT bf16 | 64 | 68.7 (1%) | 8.4 (0%) | 8.2 | 2% |
| 22 others under 1% | 4097 | 332.9 (6%) | 150.9 (7%) | 2.2 | 6% |
| **Sum** | 6316 | 5244.1 (100%) | 2114.4 (100%) | 2.5 | 100% |
| Sum as t/s | | 97.6 | 242.1 | | |
| Measured t/s | | 72.6 | 156.1 | | |
| Vulkan0, not timed: an empty tensor | 48 | – | – | | |
| MTL0, not timed: an empty tensor | 48 | – | – | | |

mid, generation: a token at a context of 3584

| Op | Nodes | Vulkan0 ms | MTL0 ms | Vulkan / Metal | Share of the difference |
|---|---|---|---|---|---|
| MUL_MAT_ID nvfp4 | 88 | 45.1 (33%) | 14.0 (29%) | 3.2 | 35% |
| MUL_MAT f32 | 624 | 18.4 (13%) | 4.8 (10%) | 3.8 | 15% |
| MUL_MAT q8_0 | 289 | 15.4 (11%) | 6.9 (14%) | 2.2 | 9% |
| FLASH_ATTN_EXT | 48 | 8.1 (6%) | 1.7 (4%) | 4.7 | 7% |
| RMS_NORM | 400 | 7.1 (5%) | 1.5 (3%) | 4.6 | 6% |
| ADD | 824 | 6.3 (5%) | 2.2 (5%) | 2.8 | 5% |
| SCALE | 629 | 6.0 (4%) | 1.9 (4%) | 3.2 | 5% |
| MUL | 714 | 5.9 (4%) | 2.5 (5%) | 2.4 | 4% |
| CONCAT | 413 | 3.7 (3%) | 1.7 (3%) | 2.2 | 2% |
| CONT | 384 | 3.7 (3%) | 2.0 (4%) | 1.8 | 2% |
| MUL_MAT_ID q8_0 | 8 | 2.3 (2%) | 1.5 (3%) | 1.6 | 1% |
| TANH | 289 | 2.1 (2%) | 1.1 (2%) | 1.8 | 1% |
| MUL_MAT bf16 | 64 | 2.0 (1%) | 0.30 (1%) | 6.6 | 2% |
| CPY | 241 | 1.8 (1%) | 1.3 (3%) | 1.4 | 1% |
| SOFT_MAX | 120 | 1.6 (1%) | 0.46 (1%) | 3.6 | 1% |
| L2_NORM | 144 | 1.5 (1%) | 0.45 (1%) | 3.2 | 1% |
| SSM_CONV | 192 | 1.3 (1%) | 0.76 (2%) | 1.8 | 1% |
| SUB | 144 | 1.2 (1%) | 0.52 (1%) | 2.3 | 1% |
| ARGSORT | 48 | 0.71 (1%) | 0.74 (2%) | 1.0 | -0% |
| 10 others under 1% | 533 | 4.2 (3%) | 2.1 (4%) | 2.1 | 2% |
| **Sum** | 6196 | 138.5 (100%) | 48.5 (100%) | 2.9 | 100% |
| Sum as t/s | | 7.2 | 20.6 | | |
| Measured t/s | | 7.3 | 6.2 | | |
| Vulkan0, not timed: an empty tensor | 48 | – | – | | |
| MTL0, not timed: an empty tensor | 48 | – | – | | |

qwen4, prompt: a batch of 512 tokens at a context of 1792

| Op | Nodes | Vulkan0 ms | MTL0 ms | Vulkan / Metal | Share of the difference |
|---|---|---|---|---|---|
| MUL_MAT q8_0 | 412 | 1341.6 (50%) | 343.9 (37%) | 3.9 | 57% |
| FLASH_ATTN_EXT | 10 | 298.0 (11%) | 174.0 (19%) | 1.7 | 7% |
| MUL_MAT_ID q4_K | 48 | 225.4 (8%) | 94.8 (10%) | 2.4 | 7% |
| MUL_MAT_ID q5_K | 48 | 223.9 (8%) | 101.1 (11%) | 2.2 | 7% |
| GATED_DELTA_NET | 30 | 212.0 (8%) | 62.8 (7%) | 3.4 | 8% |
| MUL_MAT_ID q6_K | 24 | 122.9 (5%) | 47.0 (5%) | 2.6 | 4% |
| RMS_NORM | 214 | 47.9 (2%) | 7.7 (1%) | 6.2 | 2% |
| MUL | 308 | 46.8 (2%) | 16.8 (2%) | 2.8 | 2% |
| MUL_MAT f32 | 80 | 43.4 (2%) | 8.6 (1%) | 5.1 | 2% |
| MUL_MAT bf16 | 22 | 32.3 (1%) | 8.0 (1%) | 4.0 | 1% |
| 34 others under 1% | 1946 | 109.3 (4%) | 75.3 (8%) | 1.5 | 2% |
| **Sum** | 3142 | 2703.6 (100%) | 940.0 (100%) | 2.9 | 100% |
| Sum as t/s | | 189.4 | 544.7 | | |
| Measured t/s | | 132.0 | 495.2 | | |
| Vulkan0, not timed: an empty tensor | 61 | – | – | | |
| Vulkan0, not timed: a source over 4 GiB | 1 | – | – | | |
| MTL0, not timed: an empty tensor | 61 | – | – | | |
| MTL0, not timed: a source over 4 GiB | 1 | – | – | | |

qwen4, generation: a token at a context of 3328

| Op | Nodes | Vulkan0 ms | MTL0 ms | Vulkan / Metal | Share of the difference |
|---|---|---|---|---|---|
| MUL_MAT q8_0 | 412 | 18.5 (28%) | 9.4 (27%) | 2.0 | 29% |
| MUL_MAT_ID q4_K | 48 | 5.0 (8%) | 1.4 (4%) | 3.5 | 11% |
| CPY | 122 | 1.8 (3%) | 4.8 (14%) | 0.4 | -10% |
| RMS_NORM | 214 | 3.8 (6%) | 0.80 (2%) | 4.7 | 9% |
| FLASH_ATTN_EXT | 10 | 3.4 (5%) | 0.82 (2%) | 4.2 | 8% |
| MUL_MAT_ID q5_K | 48 | 3.4 (5%) | 2.9 (8%) | 1.2 | 2% |
| ADD | 385 | 3.1 (5%) | 1.2 (3%) | 2.7 | 6% |
| MUL_MAT q6_K | 1 | 2.9 (4%) | 1.5 (4%) | 1.9 | 4% |
| MUL | 308 | 2.8 (4%) | 1.2 (4%) | 2.3 | 5% |
| SCALE | 233 | 2.2 (3%) | 0.66 (2%) | 3.4 | 5% |
| MUL_MAT f32 | 80 | 2.0 (3%) | 0.47 (1%) | 4.2 | 5% |
| MUL_MAT_ID q6_K | 24 | 1.8 (3%) | 1.3 (4%) | 1.4 | 2% |
| GET_ROWS f32 | 104 | 1.8 (3%) | 1.4 (4%) | 1.2 | 1% |
| GATED_DELTA_NET | 30 | 1.4 (2%) | 0.53 (2%) | 2.6 | 3% |
| SIGMOID | 192 | 1.4 (2%) | 0.52 (2%) | 2.6 | 3% |
| ARGSORT | 40 | 1.0 (2%) | 0.74 (2%) | 1.3 | 1% |
| SOFT_MAX | 40 | 0.86 (1%) | 0.17 (1%) | 5.0 | 2% |
| SILU | 112 | 0.83 (1%) | 0.34 (1%) | 2.5 | 2% |
| FILL | 91 | 0.81 (1%) | 0.50 (1%) | 1.6 | 1% |
| MUL_MAT bf16 | 22 | 0.76 (1%) | 0.22 (1%) | 3.4 | 2% |
| DSV4_HC_POST | 80 | 0.74 (1%) | 0.34 (1%) | 2.2 | 1% |
| GET_ROWS f16 | 20 | 0.51 (1%) | 0.43 (1%) | 1.2 | 0% |
| CONT | 22 | 0.23 (0%) | 0.39 (1%) | 0.6 | -1% |
| 21 others under 1% | 504 | 4.8 (7%) | 2.3 (7%) | 2.1 | 8% |
| **Sum** | 3142 | 65.8 (100%) | 34.3 (100%) | 1.9 | 100% |
| Sum as t/s | | 15.2 | 29.2 | | |
| Measured t/s | | 17.1 | 39.0 | | |
| Vulkan0, not timed: an empty tensor | 61 | – | – | | |
| Vulkan0, not timed: a source over 4 GiB | 1 | – | – | | |
| MTL0, not timed: an empty tensor | 61 | – | – | | |
| MTL0, not timed: a source over 4 GiB | 1 | – | – | | |

ms: an op's time per run alone on the backend, times the nodes of that op in the graph; the share of the column's sum in brackets. Sum as t/s: the tokens of the graph over the sum. Measured: the server on the parity request, clean desktop, median of the rounds: parity.py's stock and metal rows, metal.py's mvk row. Share of the difference: of Vulkan's sum minus Metal's. MoltenVK: llama.cpp's Vulkan backend under macOS, so Asahi's shaders on Apple's compiler and driver.
