qwen38, prompt: a batch of 512 tokens at a context of 1792

| Op | Nodes | Vulkan0 ms |
|---|---|---|
| MUL_MAT q5_K | 199 | 6495.3 (48%) |
| MUL_MAT iq4_xs | 91 | 2972.9 (22%) |
| MUL_MAT q4_K | 36 | 997.6 (7%) |
| FLASH_ATTN_EXT | 16 | 842.1 (6%) |
| MUL_MAT q6_K | 44 | 821.3 (6%) |
| GATED_DELTA_NET | 48 | 436.2 (3%) |
| MUL_MAT iq4_nl | 9 | 329.5 (2%) |
| MUL_MAT q8_0 | 117 | 243.9 (2%) |
| 19 others under 1% | 1737 | 276.4 (2%) |
| **MUL_MAT subtotal** | 497 | 11910.6 (89%) |
| **Sum** | 2297 | 13415.2 (100%) |
| Sum as t/s | | 38.2 |
| Measured t/s | | 35.9 |
| Vulkan0, not timed: an empty tensor | 96 | – |

qwen38, generation: a token at a context of 3328

| Op | Nodes | Vulkan0 ms |
|---|---|---|
| MUL_MAT q5_K | 199 | 78.9 (36%) |
| MUL_MAT iq4_xs | 91 | 52.9 (24%) |
| MUL_MAT q6_K | 44 | 17.0 (8%) |
| MUL_MAT q4_K | 36 | 11.2 (5%) |
| FLASH_ATTN_EXT | 16 | 9.7 (4%) |
| RMS_NORM | 305 | 7.5 (3%) |
| MUL_MAT iq4_nl | 9 | 5.9 (3%) |
| MUL | 321 | 5.1 (2%) |
| CPY | 192 | 5.0 (2%) |
| MUL_MAT q8_0 | 117 | 4.1 (2%) |
| GATED_DELTA_NET | 48 | 3.2 (1%) |
| GET_ROWS f32 | 98 | 3.1 (1%) |
| ADD | 176 | 2.9 (1%) |
| 14 others under 1% | 645 | 11.3 (5%) |
| **MUL_MAT subtotal** | 497 | 170.8 (78%) |
| **Sum** | 2297 | 217.8 (100%) |
| Sum as t/s | | 4.6 |
| Measured t/s | | 5.0 |
| Vulkan0, not timed: an empty tensor | 96 | – |

One isolated op time × its node count, at the padded contexts of the 3,046-in / 192-out request. Measured t/s: medians of the all-GPU gpu8k and Metal controls (DOSSIER.md §4.57, §4.55), not this run. The sums omit empty copies, unsupported ops, fusion, transfers and work outside the graph. See placement.json for actual device splits.
