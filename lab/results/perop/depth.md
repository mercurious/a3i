| Model | Graph | Column | 8,192 cells, ms | 16,384 cells, ms | 32,768 cells, ms | 65,536 cells, ms |
|---|---|---|---|---|---|---|
| small | a batch of 512 tokens | MTL0 | 349.0 | 670.4 | 1312.6 | 2593.8 |
| small | a batch of 512 tokens | MoltenVK | 577.1 | 1059.7 | 2051.6 | 4034.8 |
| small | a token | MTL0 | 2.2 | 3.7 | 6.4 | 11.8 |
| small | a token | MoltenVK | 4.3 | 6.1 | 9.3 | 15.7 |
| mid | a batch of 512 tokens | MTL0 | 230.0 | 363.3 | 639.6 | 1216.9 |
| mid | a batch of 512 tokens | MoltenVK | 587.6 | 917.7 | 1573.1 | 2947.1 |
| mid | a token | MTL0 | 2.3 | 3.5 | 5.9 | 10.4 |
| mid | a token | MoltenVK | 6.8 | 9.0 | 13.2 | 21.5 |
| qwen4 | a batch of 512 tokens | MTL0 | 217.2 | 226.4 | 228.9 | 242.6 |
| qwen4 | a batch of 512 tokens | MoltenVK | 674.4 | 1378.6 | 2764.5 | 5705.8 |
| qwen4 | a token | MTL0 | 0.92 | 1.1 | 1.4 | 1.9 |
| qwen4 | a token | MoltenVK | 2.3 | 2.4 | 2.5 | 2.7 |

Attention alone: the FLASH_ATTN_EXT ops of lab/perop/*.ops timed with that many cells of cache, times their nodes in the graph. A model's windowed layers keep their window.
