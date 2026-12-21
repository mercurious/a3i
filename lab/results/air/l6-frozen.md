# L6 on the Air: frozen before the first request

2026-12-21, written and committed before any model request of L6 (DOSSIER §17.3, §17.2 bars,
§16.1 cycle). Nothing below is changed from an answer. Model: Gemma-4-E4B q4_0
(`gemma-4-E4B_q4_0-it.gguf`, 5,154,941,280 bytes). Pi 1.10.0 in the lab's bubblewrap box
(`lab/pi-box`, `workbox.py`, `boundaries.py`, `workbridge.py`; no `~/.local/bin/pi-box` on this
machine). Private router 18733 and governor 18735 (`comeback.services`), started fresh for each
trial and each Aside arm; the installed router must hold no model.

## Arms

| | A: the installed setup as it ships | B: A plus three changes (a win is a lead, not an attribution) |
|---|---|---|
| Engine | `a3i-presets` with this machine's unit: `c = 32768`, `lazy-mode = on`, `ngl = -1`; LOW queue, 8 ms budget, heavy graphs paced, `GGML_OP_OFFLOAD_MIN_BATCH=512`, `--flash-attn on`, governor slot cache 0 GB as installed here | A, and the router's preset gets `[gemma-4-E4B_q4_0-it]` with `spec-type = draft-mtp`, `spec-draft-n-max = 3`, `spec-draft-model = ~/models/mtp-gemma-4-E4B-it-Q4_0.gguf` (sha256 `d19a11e4…`, L2's file). The router hands it to the worker as `--model-draft`; checked at load in the worker's argv and the log's `loading draft model` and `gemma4-assistant` lines |
| Pi's catalog entry | As Pi registers Gemma on a new installation: `reasoning: false`, so Pi sends nothing about thinking and the server's default (`--reasoning auto`, the template supports it) turns Gemma's thinking on | `reasoning: true`, `thinkingFormat: qwen-chat-template`, `--thinking off`: `chat_template_kwargs.enable_thinking = false` on every request, checked by the bridge |
| Tools | `read,bash,edit,write`, Pi's limits (2,000 lines or 50 KB) | `read,bash,edit` with `lab/air-tools.ts`: a read returns at most 120 lines (Pi's own note says where to go on), a command's output keeps its last 80 lines within 6 KiB with a line saying so; no `write`, so a file changes by an edit's hunks |

Both arms, lab constants: greedy (`temperature 0`, `seed 42`, the §15 convention; a new Pi
installation sends no temperature), `max_tokens` 8,192, the §15 system prompt
(`workplan.SYSTEM`), window 32,768, Pi compaction on at 32,768 − 8,192 keeping the last 8,192
tokens (the summary request and the one after it fit the window), no retries, one request at a
time, 160 requests at most, shell commands 90 s each.

Before arm B's first trial: `Unevictable` read after the load with the head (the witness's load).

## Witness: the first request of each arm

`atwork.py SESSION LABEL gemma witness --arm A|B`. The brief asks Pi to run `cat nonce.txt` once
with bash and reply with the word in it and the sum of its two numbers. Pass: one real bash call
of exactly that command, streamed tool-call deltas, the second request carrying one tool result
and the first reply's reasoning back, a normal stop, and the exact answer. A failed witness
blocks that arm's timed trials: the integration is diagnosed and reported as a blocked trial,
with no performance claimed.

## Aside: ten questions, no tools

`airwork.py aside SESSION A|B`; `lab/workloads/aside/questions.json` (questions, accepted strings,
the commit-subject checklist, the normalisation), `queue.log` (the log excerpt, 33 lines, the
server's token count recorded) and `timeout.diff`. Straight to the private governor, not
through Pi: a question with no tools does not need Pi's 1,345 tokens of tools and prompt. System
`You are a terse assistant.`, the arm's thinking and head, greedy, `max_tokens` 1,024. Before each
question the model is unloaded through the governor, so each is asked of an unloaded model and
the load is in its time. Bar (§17.2): the whole answer within 30 s of asking and correct. An
answer still going at 90 s is cut there and fails. Arm pass: ten of ten.

## Harbor and Relay

`atwork.py SESSION LABEL gemma devops|coding --arm A|B`: §15.2's Onboard DevOps and the log reader
(`workloads.py`), the same briefs and checks as the Max ran. Limit 30 minutes from the brief.
Primary measure: time to verified useful work (§16.1); first tool, first file change, first
working state and handoff recorded apart. Verdicts a task and arm:

- **pass**: the independent check (`workloads.verify`, and for Harbor the live before/after
  observations) passes on the delivered files, inside 30 minutes;
- **reject**: Pi handed off and the check failed, or 30 minutes ran out;
- **inconclusive**: a stop rule ended it, or the lab blocked it (not the model).

Frames: es2gears ≥52.5 FPS reading and ≥55 generating, every whole window reported. No OOM kill.

## Sittings

First (the owner's go, 12-21): witness A, Aside A, Harbor A, witness B (its load gives B's
`Unevictable`), Aside B, Harbor B. Then stop and report. Second, on the owner's word: Relay B,
Relay A, then the interview (§16.1 step 3) and its check.

## Stops

A budget of 0 written first, then the trial ends and keeps its files; no retry: MemAvailable plus
free swap under 1,024 MiB, a new OOM kill, GPU halt or suspend, the installed router loading a
model, a trial over its limit. Heat and power are conditions: the die and the GPU's clock in
every row, not removed by waits or repeats. The Air rests on an ice pack for this sitting (the
owner); recorded as a condition.

## Evidence

Pi's JSON events, the wire requests, the work and the server logs stay private under
`lab/results/.progress-work/SESSION/` (gitignored). Committed: `lab/results/air/l6/SESSION/`
(each trial's `result.json`: counts, timings, tool names and commands on the lab's fixtures,
verdicts; `aside-A.json`, `aside-B.json` without the answers' text).

## Addendum before the second sitting (12-21 18:00, before its first request)

- **Harbor B runs on the owner's word** (12-21): witness B's tool checks all passed and only its
  reply's form failed. `atwork.py … --waiver B-witness` admits a timed trial only on such a
  witness of the same arm and records it in the trial's `result.json` (`witness_waiver`).
  Harbor B's verdict is read by the same rules; the waiver is said beside it.
- **Order**: Harbor B, Relay B, Relay A, the interview. Relay B also runs on the waiver: arm B
  has no witness pass of its own.
- **Interview** (§16.1 step 3): `airwork.py interview air-l6` over the sitting's runs. Each run's
  record as the lab has it (brief, arm and settings, verdict and failed checks, every tool call
  with its command or path, status and bytes returned, the final reply, at most 1,500
  characters) and the three questions of `airwork.INTERVIEW_ASK`: what got in the way, what
  observation would have changed the next action, one change and a test that could show it
  does not help. Asked once of the installed setup (arm A) from an unloaded model, greedy, 2,048
  tokens at most. Its claims are then checked against Pi's events and the results, by hand, and
  the disagreements kept (§16.1 step 4). The prompt and answer stay private; the findings and
  quotes go into DOSSIER §4.173.

## L7, first change: arm C (12-21, before its first request)

The owner's word (12-21), after §4.174: **arm C = arm A with Gemma's assistant head**, one change.
The router's preset gets the same `[gemma-4-E4B_q4_0-it]` section as arm B (draft-mtp, three
proposals, `~/models/mtp-gemma-4-E4B-it-Q4_0.gguf`); Pi's catalog entry, tools, thinking (the
server's default, on), sampler, limits and compaction are arm A's. Same rules: witness C first (a
failed witness blocks C's trials, no waiver unless the owner gives one), then Harbor C, then
Relay C, 30 minutes each, the same verdicts and stops. Compared against A's single runs of
§4.173–4.174: a difference is one run against one run on a machine whose heat differs between them.
