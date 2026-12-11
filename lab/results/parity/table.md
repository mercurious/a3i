| Model | Boot | Setup | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS | Chrome late %, prompt / generation |
|---|---|---|---|---|---|---|---|
| small | asahi | stock | 268.3 (267.9–268.5) / 265.5 (264.1–265.6) | 19.4 (19.4–19.4) / 19.3 (19.3–19.4) | 110 / 105 | 118 / 118 | 8.6 / 1.6 |
| small | asahi | off | 266.8 (266.6–266.9) / 265.6 (265.4–265.7) | 19.1 (19.1–19.1) / 19.0 (18.9–19.0) | 111 / 106 | 118 / 117 | 3.0 / 1.1 |
| small | asahi | governor | 207.3 (206.0–208.8) / 195.5 (194.3–195.5) | 19.0 (19.0–19.1) / 18.9 (18.9–18.9) | 119 / 117 | 118 / 117 | 0.9 / 1.3 |
| mid | asahi | stock | 72.6 (72.4–72.7) / 71.9 (70.8–71.9) | 7.3 (7.3–7.4) / 7.3 (7.3–7.3) | 72 / 66 | 118 / 117 | 22.1 / 1.0 |
| mid | asahi | off | 72.5 (72.4–72.5) / 71.7 (71.3–72.1) | 7.2 (7.2–7.2) / 7.1 (7.1–7.1) | 116 / 116 | 119 / 115 | 2.8 / 0.9 |
| mid | asahi | governor | 54.2 (54.2–54.5) / 52.2 (51.7–52.2) | 7.2 (7.2–7.2) / 7.1 (7.1–7.1) | 119 / 116 | 118 / 118 | 1.5 / 0.8 |
| qwen4 | asahi | stock | 132.0 (131.9–132.2) / 130.7 (130.7–130.8) | 17.1 (16.9–17.1) / 16.9 (16.9–16.9) | 64 / 68 | 117 / 116 | 12.8 / 1.8 |
| qwen4 | asahi | off | 132.2 (132.0–132.3) / 130.7 (130.4–130.9) | 16.8 (16.7–16.8) / 16.6 (16.5–16.6) | 114 / 112 | 119 / 118 | 2.9 / 0.8 |
| qwen4 | asahi | governor | 104.1 (102.9–104.3) / 99.6 (99.5–99.6) | 16.7 (16.7–16.7) / 16.5 (16.5–16.5) | 118 / 118 | 118 / 117 | 1.7 / 0.9 |

Cells are clean / beside a scrolling Chrome. t/s: median of the rounds (range). Worst FPS: the lowest 5 s window of every round, n/r without a window. Chrome late: median share of its frames over 12.5 ms, scroll only.
† Splash: a different engine and a chat request with speculative decoding; a reference, not parity.
