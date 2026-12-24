# a3i-governor

An HTTP front for `llama-server` that sets the paced `ggml-vulkan` backend (`../patch`) for a
desktop in use. While a prompt is processed, submissions are paced and the desktop keeps its frame
rate. While tokens are generated, pacing is off. While nobody is at the desktop, the prompt gets
a looser budget, 16 ms, or no pacing at all with `--idle-budget-us 0`.

The backend tells prompt and generation apart: the governor writes a budget with
`VK_PACE_HEAVY_GRAPHS` into the control block, and the backend paces only the graphs that have a
heavy node, which are the prompt batches. Results: `../DOSSIER.md` §4.12. An earlier governor
switched pacing off itself, from the server's `/slots` (§4.10, §4.11); the two measured the same.

The compositor says whether somebody is there (`ext-idle-notify-v1`, §4.12, §4.13).

It is for a kernel with compute preemption on (`asahi.debug_flags=281474976710656`, §4.9). Without
that, generation needs pacing too and this governor would make it stutter.

## Build

```sh
~/.cargo/bin/cargo build --release        # target/release/a3i-governor
```

Rust came from rustup (`rustup-init -y --no-modify-path --profile minimal`), so `cargo` is in
`~/.cargo/bin` and not on `PATH`.

## Run

```sh
CTL=$XDG_RUNTIME_DIR/a3i-pace
GGML_VK_PACE_CTL=$CTL GGML_VK_QUEUE_PRIORITY_LOW=1 LD_LIBRARY_PATH=~/a3i/lab/llama-paced/bin \
    ~/a3i/lab/llama-paced/bin/llama-server -m model.gguf --port 8080 &
target/release/a3i-governor --ctl $CTL
```

Clients then use `http://127.0.0.1:8088` where they used the server's address. Either process can
start first. Answers are forwarded unchanged, streamed answers included. Start it inside the
Wayland session (it needs `WAYLAND_DISPLAY`), or it cannot tell an idle desktop and stays paced.

| Option | Default | Meaning |
|---|---|---|
| `--ctl FILE` | required | The control block, the server's `GGML_VK_PACE_CTL` |
| `--listen ADDR` | `127.0.0.1:8088` | Where clients connect |
| `--upstream URL` | `http://127.0.0.1:8080` | `llama-server` |
| `--budget-us N` | 8000 | Budget of a paced submission |
| `--gap-us N` | 0 | Idle time after each paced submission |
| `--idle-s N` | 10 | Seconds without input until the desktop counts as idle; 0: never |
| `--idle-budget-us N` | 16000 | Budget while it is idle; 0: pacing off |
| `--slot-dir DIR` | none | The server's `--slot-save-path`, where saved slots go |
| `--slot-cache-gb N` | 0 | GiB of saved slots kept in `--slot-dir`, at most 9999; 0: none are saved. `POST /a3i/slots/limit {"gb": N}` changes it while running |
| `--no-texts` | texts kept | Keep no prompt or answer for the dashboard: `GET /a3i/live` answers 404 |
| `--power-supply-dir DIR` | `/sys/class/power_supply` | Where background work reads mains and charge; for tests |
| `--power-profile-file FILE` | `/etc/tuned/active_profile` | The power profile in force; for tests |

## As services

`../systemd/` has two systemd user units, wanted by `graphical-session.target`, so both start
with the desktop login and stop with it:

```sh
systemctl --user enable --now ~/a3i/systemd/a3i-llama.service ~/a3i/systemd/a3i-governor.service
systemctl --user status a3i-llama a3i-governor
journalctl --user -u a3i-governor -f        # the governor's switches
systemctl --user stop a3i-llama             # gives the model's memory back; start brings it back
```

- `a3i-llama` is the paced server in router mode, on port 8080: it lists the models under
  `~/models` (a GGUF file, or a directory holding one and its `mmproj-*.gguf`) and those in the
  Hugging Face cache. A request names one (`"model"`), and the router loads it for that request;
  `--models-max 1` keeps one loaded, so asking for another unloads the first. `GET /v1/models`
  says which. A file added under `~/models` takes `systemctl --user restart a3i-llama` to show.
- Every model gets one slot. The default context is `A3I_CTX` tokens (65,536; less on a Mac
  with less than 28 GB of RAM, from the drop-in `install.sh` writes: root README "Configure").
  The generated `[*]` preset supplies that default instead of `-c` on the router, so a local
  profile can override it for just one model. Models under 12 GiB use the GPU; larger models under `~/models` use
  hybrid presets by default. See [Short agent turns](../README.md#short-agent-turns)
  for Qwen3.8 drafting and offload, and [Qwen4 short offload](../README.md#qwen4-short-offload)
  for the separate experimental opt-in. The small-memory drop-in raises the GPU heap from half of RAM to
  ¾ (`HK_SYSMEM`), without which no 4B model loads on 8 GB. Under 12 GB it also sets
  `A3I_LAZY=1` (`lazy-mode = on` in `[*]`): a model's lookup tables are read from its file by
  the row, which keeps Gemma's 2.2 GB per-layer table out of swap (`../DOSSIER.md` §4.168).
  After a change there,
  `systemctl --user daemon-reload` and `restart a3i-llama`.
- It carries the 8 ms budget and `GGML_VK_PACE_HEAVY_GRAPHS` in its environment, so the prompt
  is paced with the governor stopped too. The idle and calibrated budgets need the governor.
  A newly loaded worker can reset the block to 8 ms; the governor reapplies its setting at
  the next forwarded request or idle transition, and for calibration also on a change of
  active completions or after slot preparation. It does not poll for resets.
- It counts as started when the router answers, and `a3i-governor` starts after that.
- It does not start on a kernel without bit 48 of `asahi.debug_flags` on its command line
  (`ExecCondition`, `../systemd/a3i-preempt`): `asahi.debug_flags=281474976710656`, or a value
  with other debug bits beside it. Since 12-08 every boot entry and `/etc/kernel/cmdline` have
  the argument (`grubby --update-kernel=ALL --args=…`; `--remove-args=…` takes it out again).
- [omp and Pi](../README.md#harness-configurations) reach them as `llama.cpp/<name>` through port 8088.
  The kit has omp's discovery and thinking settings in `../harnesses/omp/models.yml` and
  Pi's native router login in `../harnesses/pi/auth.json`. Pi discovers the models itself;
  `../harnesses/pi/models.json` supplies Qwen3.8's thinking levels before its first load.

## What it does

- It writes budget, gap and the flag into the control block when it starts, and again before it
  forwards each request: a server started in between has a new block, or has put its
  environment's values into this one.
- After `--idle-s` seconds without input it writes the idle setting: the budget of
  `--idle-budget-us`, or pacing off if that is 0. With the first input it writes the in-use
  budget again. A client that inhibits idle, as a video player does, keeps the desktop in use. Each
  change is a line in its log (stderr).
- On SIGINT or SIGTERM the control block is put back as it was found.
- `GET /a3i/status` is answered by the governor itself, for the panel widget (`../plasmoid`):
  the desktop (`in use`, `idle`, or `unknown` without idle detection), the budgets it was given,
  and what the control block holds now, with the backend's counters of paced submissions and
  `hist`, their histogram of 16 buckets. It reads the block and writes nothing. Other methods on
  that path go upstream.
- `GET /a3i/requests` returns the last 500 completions with `timings` read from the answer on
  its way back unchanged. `?since=<id>` filters these by completion order; `last` is the newest
  id. `instance` changes on restart. `active` lists requests in flight by start order (`request`,
  also used for texts). The response includes the most recent `memory` snapshots by model and
  up to 64 cache `events`. All in memory, including with `--no-texts` (no texts in these records).
- `wall_ms` runs from the governor receiving the request headers to the response body's end.
  `first_ms` is the first nonblank streamed text, reasoning or tool delta; `null` for nonstreamed
  answers or no such delta. Neither HTTP headers, SSE pings nor a role alone count. `first_kind`
  names it (`text`, `reasoning`, `tool`). `first_tool_ms` is the first tool name or argument
  fragment (or Anthropic tool start), **not** time to a complete, validated call. `tool_result`
  says the last input message has role `tool` or is a user message with a `tool_result` block;
  absent without a last message. No tool name or arguments are kept in these records.
  `load_ms`, `queue_ms`, `save_ms`, `restore_ms` and the server's own `timings`
  are separate observations, not an additive breakdown.
  `cache_wait_ms` times entry to the governor's serialized cache operations, not disk I/O.
  `save_ms` times a save attempt (including sync on success); `restore_ms` is the server's
  successful disk restore time, excluding the router's model load.
  `router_queue_ms` is a wait for a model slot, `queue_ms` for admission at the worker, and
  `ram_restore_ms` measures a successful state transfer out of the RAM prompt cache.
- `session` groups requests to one model. The chat page supplies a fresh `X-A3i-Session` on
  New chat; other clients can send that header, `X-Conversation-Id`, `X-Session-Id`, or a
  `conversation_id` or `session_id` in JSON. Otherwise the governor recognises a previous
  message list followed by an assistant turn, with the same system and tools. This uses keyed
  fingerprints in memory, not the messages themselves. Identical histories can be ambiguous;
  use a stable id to keep a session across compaction. Session ids never select model state.
- `GET /a3i/dashboard` is a one-page dashboard (`src/dashboard.html`, built into the binary):
  the desktop and the loaded models; prompt and generation speed with a bar on the best at the
  same prompt size and a curve for each size; pacing, as the share of the time in paced
  submissions, submissions a second, their lengths since the page was opened and the longest
  since the server started; prompt progress, estimated time remaining once the first batch
  finishes and context use; the cache inspector and session history. Select a session or
  order requests by wait or rereads. Times are sums of the retained requests, not elapsed
  session time. It reads `/a3i/requests`, `/a3i/status` and `/a3i/gpu` once a second, `/models` every
  fifth poll, without animation. `../lab/console.py` serves the same page with a lab run's readings, where frames
  have a card too.
- `GET /a3i/gpu` is what the GPU itself did between the governor's last two readings of the
  `asahi` driver's `gpu_stats` file (`../DOSSIER.md` §4.121): `off`, the share of the time it was
  powered off; `mhz`, its mean clock while on (`null` when it was off throughout); `mhz_share`
  by clock; `gpu_w`, the firmware's filtered power; `die_c`, its hottest die sensor; `seconds`,
  the span; `top_mhz`. The file is read only when this is asked for, at most twice a second;
  clients share the readings, and the first answer after a start has no span yet (`off` is
  `null`). 404 on a kernel whose driver has no such file, which is every kernel but the one built
  in `~/asahi-max-kbuild` (7.3.4-dpalt7). The dashboard's GPU card and the panel widget's GPU
  line read it, and neither shows without it.
- With that file, a completion's record in `/a3i/requests` has `gpu`: the same summary for
  `prompt` and for `answer`, the two spans the server's `timings` give (`prompt_ms`, then
  `predicted_ms`, ending when the answer did). The governor reads the file every 250 ms while a
  completion is in flight and not otherwise, keeps ten minutes of readings, and takes each span
  between the readings nearest its ends; a span with no reading within a second of an end is
  `null`. `gpu_w` is the mean of the firmware's filtered power (a second's time constant) at
  those readings, so a prompt of under a second reads low. The dashboard shows both in the
  request's row and in its insights.
- `GET /a3i/live` is the completion in flight, or the last one, for the dashboard's texts: its id,
  path, start and whether it is done, its prompt as `[role] text` lines (the first 200,000 bytes),
  and its answer as it arrives, reasoning included. `?id=<id>&offset=<n>` gives the answer from
  byte `n` on, without the prompt again. One completion at a time, in memory only, never written
  to disk; the governor listens on 127.0.0.1, so only the machine's own users can read it. Off
  with `--no-texts`.
- `GET /a3i/chat` is a one-page chat client (`src/chat.html`, built into the binary): pick a
  model, talk to it, stop an answer. It uses `/models` and `/v1/chat/completions` on the same
  origin, so it works in any browser pointed at the governor. Sending to a model that is not
  loaded loads it.

## Background completions

`GET /a3i/status` advertises `background_supported: true`. For work that can wait, send
`X-A3I-Priority: background` on a completion POST with an explicit `model`. The governor
returns HTTP 429 with `Retry-After` before slot preparation if another background request
or foreground work is in flight, or if it cannot confirm the router's model state. The
caller keeps the job and retries. Foreground requests never wait for this check; work
already admitted is not preempted.

A background completion can use the resident model or load one into an empty router.
Replacing another model requires five minutes since governor startup or the last foreground
request ended, whichever is later. Foreground includes manual loads and unloads, errors,
and streamed responses through completion or cancellation. Dashboard polls do not count.
This is independent of desktop idle detection and covers only requests through this governor.
Background prompts and answers never appear in `/a3i/live`; timings still appear in `/a3i/requests`.

When the memory worker has updated `a3i-memory.json` beside `--ctl` within 120 seconds,
status also reports `memory_queue`: `pending` includes a running job, and `state` is
`waiting`, `running`, `held`, `paused` or `idle`. Missing, stale or invalid reports are omitted.

What the machine runs on limits background completions, never foreground ones:

| `power.mode` | When | Background work |
|---|---|---|
| `mains` | Plugged in for two minutes without a break, or no battery of its own | No limit beyond the above |
| `battery` | Unplugged; or plugged in with power saver on | Only a model that is loaded, for two minutes of model time until the machine has been back on mains |
| `low` | Charge under 20%, plugged in or not, until 25%; or unplugged with power saver on | None |

A request held for power gets the same 429 with `"held": "battery"` or `"low"` in its JSON body.
A request under way is finished. `POST /a3i/memory/run` (the panel's Run now) lets held work load
its model and use the battery until the memory queue is empty, for at most half an hour; 409
outside `battery`. `power` in the status also has `why` (`unplugged`, `charge`, `saver`),
`unplugged`, `run_now` and `allowance_s`, the seconds left. It is read from
`/sys/class/power_supply` and tuned's active profile whenever somebody asks (`../DOSSIER.md` §4.194).

## Local budget calibration

For a budget profile the service drop-ins supply `A3I_CALIBRATION=<sha>` to both the router
and the governor. This is the canonical profile's SHA-256 (64 lowercase hex digits), not a
budget or a path. The router checks the profile, evidence, machine and weights on startup.
The governor requires this exact first line, terminated by a newline, in the generated
`a3i-models.ini` beside `--ctl`:

```text
; a3i-calibration <sha> budget_us=3000 <router_id>
```

Only `gemma-4-E4B_q4_0-it`, `Inkling-2-Mini-GGUF` and `Qwen4-35B-A3B-GGUF` are accepted.
The governor rechecks the receipt when choosing the calibrated budget and reporting the
rule, so a router-only restart can invalidate it. An absent, malformed or mismatched
receipt leaves the ordinary settings in force; it does not prevent startup.

- `GET /a3i/status` includes `calibration` with `model`, `budget_us` (3000) and
  `profile_sha256` only for a verified rule. This indicates eligibility, not use. Top-level
  `budget_us` stays at `--budget-us`; `pace.budget_us` is what the block holds now.
- While the desktop is not idle, the governor writes 3000 µs only when **all** watched
  completions in flight explicitly name that exact `model` in JSON. Another model, an
  alias, a missing name or no active completion means `--budget-us`. The idle setting
  always wins. A queued request counts through the end of its response or cancellation.
  Dashboard and model-list reads do not count as completions.
- This is one shared block. Requests bypassing the governor and routes it does not watch
  cannot participate in the choice but can still see its effect. The rule covers the
  pinned model; the measured benefit is evidence only for the qualified workload.

## Server observations

The installed units set `A3I_EVENTS=%t/a3i-events`. By hand, set `A3I_EVENTS` to the same
socket path in a private runtime directory for the patched `llama-server` and governor.
This is separate from the Vulkan pace block. The governor supplies an internal request number;
the server sends counts, durations and cache decisions back as nonblocking local datagrams.
There are no prompts, answers or client session ids on this socket. It is not a control channel.
Without it, or on a lost observation, the dashboard still has the HTTP timings; missing
observations are not zero. No polling of `/slots` for progress or pacing.

`matched` is the common token prefix on the state selected for this request. `reused` is
what the server could keep after rollback. Even a full match needs logits for the next token.
`input` includes the reused prefix; `read` excludes it. Checkpoints are token positions.
RAM is the server's prompt cache, not process memory or the whole live KV allocation; active
checkpoint bytes are shown separately. These are snapshots, not a continuous memory sampler.
Loading a saved slot does not mean a single token matched. See `../patch/README.md`.

### Which worker settings did my request use?

```sh
curl -fsS http://127.0.0.1:8088/a3i/requests | jq '
  (.active[], .requests[-1]) | select(.) |
  {request,model,final,runtime,capacity}'
```

`runtime` comes from the worker on this request, not the unit file or an opt-in.
`threads` is the generation thread count. `gpu_layers: 0` can still mean hybrid:
`offload_min_batch` is the Vulkan floor for eligible operations, **not** proof
that a particular batch ran on the GPU. `speculative` names the initialized
implementation (`none` for no draft or other speculation), not accepted tokens.
Missing fields are unknown, including before the worker reports or on an older server.
A completed row describes that request, not necessarily the worker loaded now.

### Why was my last tool turn slow?

Use the local API, including with `--no-texts`. Restrict to your model and `session` when
other clients are active. `?since=` filters completions, not the separate rolling event list.
The following selects the last tool-result turn with a recorded completion:

```sh
curl -fsS http://127.0.0.1:8088/a3i/requests | jq '
  [.requests[] | select(.tool_result)] | last | select(.) |
  {request,model,session,final,runtime,first_ms,first_kind,first_tool_ms,wall_ms,
   input,matched,reused:.timings.cache_n,read:.timings.prompt_n,reread,source,reason,disk_restore,
   cache_wait_ms,save_ms,router_queue_ms,load_ms,restore_ms,queue_ms,ram_restore_ms,
   prompt_ms:.timings.prompt_ms,generate_ms:.timings.predicted_ms}'
```

`reread` counts matching positions evaluated again: `max(0, matched − cache_n)`, as on
the dashboard, falling back to observed `reused` without a final `timings.cache_n`.
Unavailable without a measured match and reuse, or if prompt reuse was disabled.
Not all rereads are avoidable: one may be needed for logits on a full match. For the final
counts prefer `timings.prompt_n` and `timings.cache_n` to a partial progress snapshot.
`final` is false in `active` and true in `requests`. It marks a closed record,
not completeness of its worker snapshots. Compare the same `instance` and
`request`, not successive queries for the latest completion.
The query above shows missing observations as `null`, not zero.

| `disk_restore` on this request | What the governor observed |
|---|---|
| `disabled` | No persistent cache enabled. Live or RAM reuse can still work. |
| `skipped` | No lookup needed or allowed, e.g. a warm worker or `autoload=false`. |
| `missing` | No compatible file at lookup. Could be a first visit, changed key, eviction or cleanup. No restore attempted. |
| `unavailable` | Could not check the router, slot or path safely. No restore attempted. |
| `rejected` | Restore attempted; server refused the file (400). The governor tries to remove it. |
| `failed` | Other restore error, including a lost response. No confirmed restore. |
| `restored` | Server accepted the file. Check `source` **and** `reused` before crediting it with saved work. |

`source` describes the server-selected state (`cold`, `live`, `ram`, `disk`), not the
outcome of the governor's file lookup. A disk branch can also pass through RAM. A request
other than the completion can trigger restoration. For a session, sum the final cached
tokens and divide by the sum of cached plus evaluated tokens over **the same** measured
requests. Report sample counts; don't count every warm turn as a disk hit.

To inspect one session's tool-result turns, substitute its numeric `session` from
the current governor instance. Totals only include measured values; `add` on
an empty list yields null.

```sh
curl -fsS http://127.0.0.1:8088/a3i/requests | jq --argjson s 1 '
  [.requests[] | select(.session == $s and .tool_result)] as $turns |
  {turns:($turns|length), wall_ms:([$turns[].wall_ms]|add),
   measured_rereads:([$turns[].reread|numbers]|length),
   tokens_reread:([$turns[].reread|numbers]|add),
   disk:($turns | group_by(.disk_restore) | map({outcome:.[0].disk_restore,n:length}))}'
```

## Slot cache

With `--slot-cache-gb` above 0 (the unit: `A3I_SLOT_CACHE_GB`, root README "Configure") the
governor keeps each model's last conversation on disk, so returning to it after a switch to
another model or a restart reads only what is new (`../DOSSIER.md` §4.52). Off by default.

- It saves the loaded model's slot (the server's `/slots/0?action=save`) before forwarding a
  request that names a model that is not running, before `/models/unload`, on
  `POST /a3i/slots/save` (`a3i-llama`'s `ExecStop`), and when it stops. A save waits for the
  slot's task to end. An empty slot leaves the model's last file.
- The first request for a model that is not running restores its file, which loads the model.
  A model loaded with `/models/load` gets its file on its first request, if its slot has had no
  task yet. A warm conversation never touches the disk.
- The governor creates a missing private directory (0700) on enabled startup, enable or
  save. Removing the directory does not prevent a new model loading. A missing file
  is a miss, not a reason to discard live state. Resend the chat history: only that
  input can rebuild deleted state. An unwritable cache doesn't stop inference.
  Use a private directory you own, without symlink components. The governor creates
  `README.txt` (0600) without replacing an existing entry. It contains no conversation
  and is not counted, evicted or removed by the cache controls.
- `POST /a3i/slots/save` reports `saved` (files actually retained) and `failed` (save
  errors, including failure to list models). Empty slots and immediate eviction do
  not count as retained. Check `GET /a3i/requests` → `events` for `save_failed`,
  `reject`, `restore_failed`, `unavailable`, saves, restores, evictions and clears.
  `GET /a3i/status` → `slot_cache.directory` is `present`, `missing` or `unavailable`.
  Unavailable counts are null. Presence is not a write test.
- A file is good only for the arguments the router starts that model with and the files they
  name (weights, shards, projector, server binary and the libraries beside it), by size, inode
  and modification time. Anything else changed and the file is not found; the model's next save
  drops it. A file the server refuses is removed and the request runs cold.
- The server reuses only what the restored slot shares with the new prompt, as with a slot that
  never left: another client's request gets none of the saved conversation past that prefix.
- Files: `<model>-<hash>.<key>.slot` in `--slot-dir`, one a model, the least recently used going
  first past the limit; written under `.part`, synced and renamed. `DELETE /a3i/slots` removes
  them all, the cache on or off; `GET /a3i/status` has `slot_cache` with the directory, the
  limit (`limit_gb`, 0 when off), the files' number and bytes, and `entries` by model
  (a filename stem if the model is unknown); `null` without `--slot-dir`.
- `POST /a3i/slots/limit` with `{"gb": N}` sets the limit at once, no restart: 0 turns the cache
  off and keeps the files, a lower limit drops the least recently used past it. The setting
  that holds across restarts is the drop-in `../systemd/a3i-slot-cache GB` writes, and that
  script also sends this request; the panel widget's switch and size run it.
- It needs the server's `--slot-save-path` to be the same directory; the unit sets both to
  `~/.cache/a3i/slots`. With one slot (`--parallel 1`) slot 0 is the conversation.

The same setting without the governor: `GGML_VK_PACE_BUDGET_US=8000 GGML_VK_PACE_HEAVY_GRAPHS=1`
on the server (`../patch/README.md`).

## Limits

- A prompt too short to have a heavy node is not paced. Prompts of 48 and 32 tokens had none on
  the two models tried, 64 tokens had one (`../patch/README.md`). That made no difference to the
  frame rate in §4.11.
- The idle budget cost 15–16% of the idle prompt's speed when it was measured against pacing
  off (§4.13); on 12-12, 16 ms read within 3% of pacing off (§4.18). For that, an input has
  a paced backend within 0.06 s on the 5 GB model and 0.12 s on the 17.6 GB one (§4.13).
- With `--idle-budget-us 0`, an input does not pace the batch that is running. The backend has
  queued the whole batch on the GPU, so the budget holds from the next one. That took
  0.2–1.6 s on the 5 GB model and 0.1–7.1 s on the 17.6 GB one (§4.13); until then the desktop
  has the unpaced prompt's frame rate.
- A batch that has no heavy node at the idle budget runs unpaced to its end all the same: the
  short last batch of a prompt, or a short prompt. At 32 ms that is most batches of the 5 GB
  model.
- Idle means what the compositor reports for its first seat. Input it does not see, such as a
  game pad, does not count. If the compositor is missing, has no `ext-idle-notify-v1` or goes
  away, the governor says so in its log and stays paced; it does not reconnect.
- The setting holds for every client of the server, also one that does not go through the
  governor, once the governor has written it.
- The queue priority is the server's (`GGML_VK_QUEUE_PRIORITY_LOW`), not the governor's.
- HTTP/1.1 without TLS, no authentication of its own. It listens on localhost unless told
  otherwise.
- The slot cache keeps one file per model. With `A3I_SLOT_BRANCH=1` in `a3i-llama`,
  the last slot can bring along one preceding longer text conversation from RAM when
  it fits, with its checkpoints (`../DOSSIER.md` §4.196). This can save a reread after a title request (`../DOSSIER.md` §4.104).
  Both contain recoverable text. Set it to 0 to save the live slot alone; switching
  it off does not erase existing files.
- Not here yet: a closed loop on frame pacing or Ollama endpoints
  (`../DOSSIER.md` §7, §8).
