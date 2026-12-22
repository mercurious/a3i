# a3i

a3i is a desktop-aware local LLM inference engine for Apple Silicon running Fedora Asahi Remix. Run AI agents on your GPU while you keep working.

A GPU runs each job to its end before it draws a frame, so a3i throttles inference in slices of a few milliseconds based on your idle state.

- Installs a patched llama.cpp, a Rust HTTP proxy governor, a plasmoid widget, and router configs for [omp](https://omp.sh) and [Pi](https://pi.dev).
- Use in a harness (`/model`), built-in local chat, or over local API
- Includes lab for model benchmarking and dashboard analytics

## Features 

**Desktop-aware inference**
- Adaptive Vulkan workload pacing based on desktop activity
- Automatic throughput adjustment when the desktop goes idle
- Low-priority GPU scheduling with compute preemption
- Hybrid CPU/GPU inference for larger models

**Apple Silicon optimizations**
- Optimized ARM NEON kernels for quantized inference
- Vulkan matrix multiplication tuned for the Honeykrisp driver
- Earlier GPU offload for short agent turns on compatible dense Qwen models
- Native speculative decoding using Qwen3.8's embedded draft head, without a separate draft model¹

**Conversation continuity**
- Prompt cache reuse across agent turns
- Optional persistent conversation caching across model switches and ejections
- Recovery of a longer conversation after an intervening short request
- Long-context inference with protection against Vulkan storage-buffer limits

**Desktop integration**
- KDE Plasma widget for model management and service control
- Live inference dashboard with token throughput, cache utilization and request progress
- Built-in chat and benchmarking tools
- OpenAI-compatible local API with omp and Pi integration
- Automatic updates and hardware-aware configuration

¹ Embedded speculative decoding is enabled for the verified Qwen3.8-27B model on the 64 GB M1 Max.
  
## Proven Use Cases
With a tool-enabled harness, a local model can diagnose and help maintain the very system it runs on, without sending system information to a cloud inference provider.

- **Sysop: disk cleanup.** Asked to find space to reclaim, Qwen4 running locally on a3i
  quickly identified about **40 GB** of cleanup candidates and started the cleanup.
  The desktop felt responsive throughout the search. That’s one user’s experience,
  not a timed benchmark or a count of bytes freed.
- **Sysop: macOS update recovery.** After a macOS system update the default boot is usually switched back to the factory drive. Once rebooted in Asahi Linux, Qwen4 running locally on a3i responded to a help prompt in Pi by finding `asahi-bless` and using ASKPASS to get `sudo` and fix the default Asahi Linux default boot.
- **Sysop: Agent Operability** Qwen4 running on a3i inspected its own inference stack, identified its services, telemetry endpoints, model routing, cache controls and engineering documentation.
- **Agent memory: better than Haiku at this one.** [omp](https://omp.sh) can hand its long-term
  memory to a3i: every few turns, Qwen4 picks out the facts worth keeping from your messages, in
  the background and with no API bill. On 15 saved conversation chunks with omp's own prompt, Qwen4
  found a project rename, a packaging decision and a dislike of endless test loops. Claude Haiku 5.5
  returned no facts for 12 of the 15, the rename and the packaging decision among them. Qwen4 took a
  median 14.8 s a chunk. That's one run on one user's conversations, judged by reading, not a general
  ranking ([how it was run](lab/README.md#omp-memory-extraction-closed)).
 
## Benchmarks
a3i includes a skill for models to tune the engine to your Apple Silicon.
**“Tune a3i for this Mac.”** Point your agent at the
[a3i-tune skill](skills/a3i-tune/SKILL.md). It compares read-only
discovery with [hardware evidence](hardware/README.md) and proposes
one next check. A run, applying a setting and sharing findings each
need separate permission.

### Long prompts on M1 Max

**M1 Max, 64 GB.** How fast a long prompt is read, with stock llama.cpp on Vulkan under Asahi,
with a3i, and with stock llama.cpp on Metal under macOS on the same machine:

| Model | Setup | Prompt t/s | Generation t/s | Worst FPS while the prompt is read |
|---|---|---|---|---|
| Gemma-4-E4B q4_0, 5.2 GB | Asahi, stock llama.cpp Vulkan | 268.3 | 19.4 | 110 |
| | **Asahi, a3i** | **316.6** | **19.7** | **113.6** |
| | macOS, stock llama.cpp Metal | 875.0 | 56.2 | 119 |
| Inkling-2-Mini UD-Q4_K_XL, 17.6 GB | Asahi, stock llama.cpp Vulkan | 72.6 | 7.3 | 72 |
| | **Asahi, a3i** | **106.6** | **7.0** | **93.4** |
| | macOS, stock llama.cpp Metal | 156.1 | 6.2 | 120 |
| Qwen4-35B-A3B UD-Q4_K_XL, 36.2 GB | Asahi, stock llama.cpp Vulkan | 132.0 | 17.1 | 64 |
| | **Asahi, a3i** | **201.3** | **15.9** | **101.9** |
| | macOS, stock llama.cpp Metal | 495.2 | 39.0 | 120 |

One prompt of 3,000 to 6,400 tokens and then the answer, median of three rounds;
FPS is the lowest eligible 5 s es2gears window. The v2026.12.19 build ran at
65,536 context on AC with 0.55–0.85 other CPU cores busy and no scripted scrolling.
Stock rows are earlier 8,192-context measurements (`DOSSIER.md` §4.15),
not a same-day comparison. See [`CHANGELOG.md`](CHANGELOG.md) for the release history.

**With Chrome scrolling** on the same M1 Max, a3i read Qwen4 at 190.2 tokens/s
versus 201.3 without scrolling. All three models missed Chrome’s 1.1% late-frame
limit during prompt reads (same setup, 0.80–1.08 other cores busy, `DOSSIER.md` §4.101).

| Model | Prompt t/s | Generation t/s | Worst FPS during prompt | Late Chrome frames during prompt |
|---|---:|---:|---:|---:|
| Gemma-4-E4B | 292.2 | 18.3 | 112.9 | 6.5% |
| Inkling-2-Mini | 100.7 | 6.6 | 95.0 | 11.8% |
| Qwen4-35B-A3B | 190.2 | 15.5 | 104.1 | 8.8% |

### Agent work on MacBook Air

**M1 MacBook Air (2020), 8 GB: an agent that finishes the work, beside a desktop that keeps
drawing.** Under Honeykrisp's defaults neither 4B model loads on this Air. As installed, a3i
gives the GPU ¾ of RAM, reads Gemma's 2.2 GB lookup table from the file by the row, and serves a
32,768-token window. With Gemma loaded the machine has 4.5 GiB pinned (`Unevictable`), 0.5 GiB
without it. Gemma-4-E4B q4_0 on the installed setup:

| Work | Result | Worst FPS (60 Hz panel) |
|---|---|---|
| Restore a broken service in Pi (§15's Harbor fixture) | **verified 268 s** after the brief: diagnosis, one-line fix, restart, live probes | 59.4 |
| Fix a streaming log reader in Pi (§15's Relay fixture) | **verified 986 s**: the original and held-out suites pass | 58.4 |
| Ten short questions, each asked of an unloaded model | all ten correct; nine answered in 3.4–12.6 s, load included, the tenth in 44.3 s while it thought | 59.8 |
| Read a 32,574-token document from cold (in a 65,536 window) | 493 s: 111 t/s over the first 7,609 tokens, 44 over the last 512; 11 of 11 planted facts recalled | 55.4 |
| Come back to that document after the model left memory | first token in 5.4 s, with the slot cache on | – |

One run each, 2026-12-21, on AC (`DOSSIER.md` §4.171, §4.180, §4.181). The Pi tasks ran
Pi 1.10.0 in a sandbox with greedy sampling and Gemma's thinking on (the server's
default); the Air rested on an ice pack and its die still reached 96–98 °C, which took the GPU's
clock from 1,278 to about 1,100 MHz during Relay. With thinking off, a capped tool profile and
the assistant head together, both tasks failed (§4.181). The assistant head alone writes 1.3–1.5
times as fast but changes the answers; it is not a recommended setting yet (§4.182). The full
account is in `DOSSIER.md` §17.

### Short agent tasks on Qwen3.8

**v2026.12.19 cut the wait after two file reads by 79% and the time for a file edit
by 68%** on a 64 GB M1 Max without scripted scrolling. These are times to finish
specific tasks, not a speedup for every model or for long prompts.

| Qwen3.8 27B task | Previous | v2026.12.19 | Previous, scrolling | v2026.12.19, scrolling |
|---|---:|---:|---:|---:|
| Process two file results and give the correct answer | 116.82 s | **24.08 s** | 117.39 s | **24.70 s** |
| Change one timeout and return the full file | 62.83 s | **20.24 s** | 65.30 s | **21.30 s** |

Short prompts run faster on ARM. Eligible dense Qwen 27B models can also send work
to the GPU at **64 new tokens instead of 512**. Both file results (280 and 236 new
tokens) now qualify. On the 64 GB M1 Max the verified Qwen3.8 model also drafts up
to three tokens at a time for the model to check together.
[Qwen3.8 setup and opt-out](#short-agent-turns).

### Qwen4 tool results

On a synthetic disk audit, Qwen4 inspected two directories and a configuration
file, then proposed what to remove and what to keep. With Chrome scrolling,
the next call's arguments were ready **7.43 seconds sooner** after the first
tool result. The agent reused the same 7,245 positions and read the same 616
on the three returns. The gain came from reading tool results faster, not
from writing a shorter answer.

| GPU threshold | Next call ready | Three returns through final answer | Worst FPS on returns | Chrome late while reading returns |
|---|---:|---:|---:|---:|
| 512 (default) | 12.38 s | 24.36 s | 119.11 | 0.62% |
| 128 (experimental) | 4.95 s | 12.88 s | 116.21 | 4.11% |

Three rounds per setting on the 64 GB M1 Max, AC, 0.70–1.19 other CPU
cores busy, private router at 65,536 context. Median times after model load,
worst five-second window and pooled Chrome frames. **128 missed both desktop
targets.** [Opt in only if shorter waits matter more than smooth scrolling](#qwen4-short-offload).
See [DOSSIER.md §4.110](DOSSIER.md#4110-qwen4-time-through-the-cleanup-proposal).

## Kit

| Path | What | Details |
|---|---|---|
| `patch/` | Vulkan pacing, priority and tiles; ARM products; server selection, cache and dashboard observations | `patch/README.md` |
| `governor/` | `a3i-governor`, a small Rust proxy in front of `llama-server` that sets the pace | `governor/README.md` |
| `systemd/` | User units that run the server and the governor with the desktop session | `governor/README.md`, "As services" |
| `plasmoid/` | A Plasma 6 panel widget: a3i's state, the models, load and eject, the services | `plasmoid/README.md` |
| `harnesses/` | Router discovery through the governor | [omp models.yml](harnesses/omp/models.yml) · [Pi auth.json](harnesses/pi/auth.json) · [Pi models.json](harnesses/pi/models.json) |
| `lab/` | The instruments and raw results | `lab/README.md` |
 | `DOSSIER.md` | Why it is built this way, and every measurement | [Model-in-the-Loop Engineering (MiLE)](DOSSIER.md#16-model-in-the-loop-engineering) |
| `CHANGELOG.md` | What changed for an installation, and what each change measured | |

Macs running Fedora Asahi Remix 45 and KDE Plasma on Wayland. The paths below assume the
repository is at `~/a3i`; the units do too. a3i does not run on macOS.

*Note*
- On 8 GB, `install.sh` sizes the server to the RAM: 32,768 tokens of context, and a GPU heap of ¾
of RAM (5,623 MiB) instead of Honeykrisp's half (3.66 GiB), under which neither of the Air's
models loads ([Configure](#configure)). 4B models at 4-bit fit. Gemma's per-layer lookup table,
2.2 GB of its 5.2 GB file, is read from the file by the row instead of loaded whole (`A3I_LAZY`).

## Install

One line, in a terminal on the Mac:

```sh
curl -fsSL https://raw.githubusercontent.com/mercurious/a3i/main/install.sh | bash
```

`install.sh` 
1. offers [Wingsuit](#wingsuit) on 64 GB Macs, then [optional models](#model-downloads)
2. installs the build packages with `dnf`
3. clones this repository to `~/a3i`
4. downloads the selected weights
5. asks before it touches the kernel command line
6. patches and builds `llama-server` and the governor,
7. enables the three services
8. installs the panel widget
9. configures detected harnesses.
10. It takes less than 20 minutes on the first run, most of it compiling llama.cpp, plus download time.

`install.sh --help` lists the options (`--check` shows what it would do without doing it),
and `~/a3i/uninstall.sh` removes the kit from your system.

### Wingsuit

**Install Wingsuit? [y/N]** adds experimental push-to-talk screen guidance and confirmed desktop actions. Answer **Y** for the Qt companion, CPU speech servers and weights, and the `Qwen4-Wingsuit` vision model. About 2.2 GB of assets plus 36.2 GB if the Qwen4 shards are missing. The vision entry links to those shards without changing the text entry. Load the vision entry in the widget, then **Open Wingsuit**. Sharing requires a separate choice every session. No microphone at login.

Use `--wingsuit` or `--no-wingsuit` (`A3I_WINGSUIT=1` or `0`) to skip the question. `-y` alone does not opt in. `--check --wingsuit` previews setup. `--no-build` and `--no-models` skip the offer. Automatic updates only rebuild an installed companion and never fetch speech or vision weights. `--local` (`A3I_LOCAL=1`) uses an existing checkout without fetching a different a3i revision. See [Wingsuit setup and limitations](wingsuit/README.md) before sharing a display.

###  Auto Update
The a3i Widget turns orange indicating an update is ready. Turn it off auto-updating in the widget's settings, or with `install.sh --no-auto-update`.

- Two minutes after login and once a day, `a3i-update.timer` looks
whether `main` has moved (every merge into it is a release) and, if it has,
moves `~/a3i` forward to it and runs that revision's installer
- llama.cpp moves if the pinned tag did, changed patches are applied again
- the build starts afresh if the way it is built changed
- The build runs at the lowest priority while the old services keep serving
- the restart, which unloads the model, waits until no model is loaded or nobody has been at the desktop for ten
minutes.
- It only moves `~/a3i` forward. A checkout on another branch, with local changes or with commits
  that `main` on GitHub does not have is never moved; `install.sh` builds it as it is.

### Harness Configurations
If `omp` or `pi` is on `PATH` or its agent directory exists, the installer copies the matching
[router config](#harness-configurations) only if the file is missing (or, for Pi's auth.json,
holds only the `{}` Pi writes on first start).
- For Pi it also copies [models.json](harnesses/pi/models.json) if missing: Qwen3.8's thinking
  levels before the router first loads it. For an existing file, merge just
  `providers["llama.cpp"].modelOverrides["Qwen3.8-27B-GGUF"]`; a sandbox with its own
  `PI_CODING_AGENT_DIR` needs it there too.
- It does not install either harness.
- `--no-harnesses` or `A3I_HARNESSES=0` skips both.
- Uninstall offers to remove only copies a3i created and you have not changed.


### Deferred omp memory (opt-in)

The [memory worker](lab/README.md#deferred-memory-service) lets new omp sessions save searchable
transcripts immediately and extract facts later, even after quitting. The panel shows pending work.
A memory request waits while a foreground request is active. It can use idle Qwen4 immediately,
but replacing a different model requires five minutes without foreground work. This is not the
desktop idle timeout. Inference already admitted runs to completion.

The local setup targets omp 19.8.10 and the default per-project banks. It is not enabled by
`install.sh`. Existing sessions keep their old behavior until reopened. Requests bypassing the
governor are not protected.

### Model downloads

On a first install with no GGUFs under `~/models`, the installer lists the text models it
recommends for this Mac. Type one or more names separated by commas, or **press Enter to skip**.
The router loads one model at a time, so the downloads add up on disk, not in RAM.

| Name | Model and source | Download | Mac RAM | Router ID |
|---|---|---:|---:|---|
| `gemma` | [Gemma-4-E4B q4_0](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf) | 5.2 GB | 8 GB+ | `gemma-4-E4B_q4_0-it` |
| `inkling` | [Inkling-2-Mini UD-Q4_K_XL](https://huggingface.co/unsloth/Inkling-2-Mini-GGUF) | 17.6 GB | 32 GB+ | `Inkling-2-Mini-GGUF` |
| `qwen4` | [Qwen4-35B-A3B UD-Q4_K_XL](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-Q4_K_XL) | 36.2 GB, two shards | 64 GB+ | `Qwen4-35B-A3B-GGUF` |
| `qwen38` | [Qwen3.8-27B UD-Q4_K_XL](https://huggingface.co/unsloth/Qwen3.8-27B-GGUF/blob/4af51b3542f775b0a8e4b310bfb3f17e01c306c9/Qwen3.8-27B-UD-Q4_K_XL.gguf) | 17.7 GB | 64 GB+ | `Qwen3.8-27B-GGUF` |

```sh
# First install, selecting a model without using the menu
curl -fsSL https://raw.githubusercontent.com/mercurious/a3i/main/install.sh | bash -s -- --models gemma

# Check the space needed without downloading, then install on a Mac with enough RAM
~/a3i/install.sh --check --models gemma,inkling
~/a3i/install.sh --models gemma,inkling
```

The installer checks free space for the whole selection before downloading, allowing about
6 GiB for a fresh build on the same disk. It skips files of the expected size, refuses to mix
different models in one router directory and checks the SHA-256 of each download before making
it available. To resume an interrupted download, rerun the same `--models` selection.
The hidden `.part` files and the finished models stay under `~/models` even after uninstall.

## Usage

The governor listens on `http://127.0.0.1:8088` and speaks `llama-server`'s API, OpenAI's
`/v1/chat/completions` included. A request names a model, and the server loads it if it is not
the one loaded. One model is loaded at a time.

```sh
curl -s http://127.0.0.1:8088/v1/models | jq -r '.data[] | "\(.id)  \(.status.value)"'
curl -s http://127.0.0.1:8088/v1/chat/completions -H 'content-type: application/json' \
    -d '{"model": "gemma-4-E4B_q4_0-it", "messages": [{"role": "user", "content": "hi"}]}'
```

What to expect:

- The governor targets 8 ms slices while you are at the desktop. After 10 s without input
  it allows 16 ms, switching back within about 0.1 s of the next input. These are budgets,
  not frame guarantees. Token generation is not paced.
- A model of 12 GiB or more keeps its weights in RAM: the GPU reads the prompt and the CPU
  writes the answer. On the 17.6 GB model that measured 106–110 tokens a second for the prompt
  and 7.1–7.6 for the answer, at 8,192 tokens of context (`DOSSIER.md` §4.16, §4.18).
  Most large matrix products move to the GPU at 512 new positions, or 64 on eligible
  dense Qwen 27B workers. Smaller models are all on the GPU.
- A long first prompt can take minutes. A 25,433-token Qwen3.8 read on the M1 Max
  fell to 78.3 FPS, but the following compacted conversation reused 6,393 of
  6,396 matching tokens (`DOSSIER.md` §4.100). Later turns need not reread everything.
- Asking for another model unloads the loaded one, and its prompt cache with it. With the
  slot cache on (the panel widget's "Keep conversations on disk", or
  `install.sh --slot-cache 32`), the governor saves the model's last
  conversation to `~/.cache/a3i/slots` first. A shorter side request can leave room in
  that file for the preceding longer text conversation too. The files contain recoverable
  text. A 60,000-token conversation answered its next turn after 4.4 s on
  Gemma, 19.4 s on Inkling and 15.3 s on Qwen4, load included, against 9 to 18 minutes without
  the cache, and the desktop kept 115–117 FPS where reading it cold dropped Gemma's to 28
  (`DOSSIER.md` §4.53). A saved conversation takes 0.3–3 GB of disk. An edit can reuse only
  a matching prefix with usable model state. The disk cache is off by default.
- **Don't purge `~/.cache/a3i/slots` as downloadable files.** It holds private,
  recoverable conversation state, not weights. With disk caching on, a3i recreates
  a missing directory on startup or the next save, not its deleted contents.
  Keep the chat history so the model can rebuild. Use the widget to inspect,
  limit or clear saves. `GET /a3i/status` reports the directory and saved bytes.
- [Audit a tool turn](governor/README.md#why-was-my-last-tool-turn-slow) with
  `GET /a3i/requests`: time to first output, first tool delta and finish, disk
  restore outcome, matching tokens reread and the [worker settings](governor/README.md#which-worker-settings-did-my-request-use)
  used for that request. A restored file can supply zero
  tokens. These observations also work with dashboard texts off.

```sh
systemctl --user status a3i-llama a3i-governor
journalctl --user -u a3i-governor -f        # the governor's switches between the two budgets
systemctl --user stop a3i-llama             # gives the model's memory back
```

Use port 8088, not the server's own 8080: the governor is what loosens the pace for an idle
desktop.

## Widget

The installer puts the panel widget at the right end of the panel, after the clock and Peek at
Desktop, the first time it installs it; an update leaves the panels as they are. To add it by
hand, right-click the panel, choose `Add Widgets…` and find a3i.

The widget:
- shows whether a model is loading, reading a prompt or writing
- shows the pace and if idle is detected
- has buttons to load or eject a model,
- buttons to open a chat `http://127.0.0.1:8088/a3i/chat` in the browser
- buttons to open the dashboard `http://127.0.0.1:8088/a3i/dashboard` in the browser
- buttons to quick benchmark the loaded model,
- buttons to stop, start or restart the a3i services
- has a switch to week conversations on disk, with the space they may take, what they take and what the disk has
free, and a button that deletes them (`plasmoid/README.md`)

The dashboard:
- shows what each request is waiting for
- prompt progress and estimated time left
- context used and remaining
- speed
- pacing
- texts in flight

The cache inspector:
- separates tokens that matched from those actually reused
- shows checkpoint positions
- RAM and disk usage
- recent cache activity

![The a3i panel widget's popup with a model loaded, the Chat and Dashboard buttons first, conversations kept on disk](plasmoid/screenshots/popup-dark.png)


### Short agent turns

Use the normal governor on **port 8088**. If you already have the measured GGUF,
the update picks it up at the next server start. Otherwise, on a 64 GB Mac:

```sh
curl -fsSL https://raw.githubusercontent.com/mercurious/a3i/main/install.sh | bash -s -- --models qwen38
```

Choose `Qwen3.8-27B-GGUF` in [chat](http://127.0.0.1:8088/a3i/chat) or your
agent. No separate draft download. The router uses earlier GPU offload for
compatible dense hybrid Qwen 27B models. On a 64 GB M1 Max it also uses the
built-in draft head for up to three proposals at a time after checking the
full SHA-256 at service start. The measured `Qwen3.8-27B-UD-Q4_K_XL.gguf`
must be the only GGUF in `~/models/Qwen3.8-27B-GGUF/`. Other weights, a
projector or a custom offload threshold keep the ordinary generation path.

Both earlier offload and drafting can change answers even with greedy sampling.
See the [short-task benchmarks](#short-agent-tasks-on-qwen38) for timings and frame rates.

To switch off both, run `systemctl --user edit a3i-llama.service` and add:

```ini
[Service]
Environment=A3I_DENSE_SHORT=0
Environment=A3I_MTP=0
```

Then `systemctl --user restart a3i-llama`. To go back to the defaults remove
those two lines and restart. This does not disable the ARM speedup.

### Qwen4 short offload

**Experimental, off by default.** This lowers the GPU threshold from 512 to
128 positions for the Qwen4 worker alone. It helps with medium tool results,
not every turn: the shortest reply in the [audit](#qwen4-tool-results) took
slightly longer. Earlier offload can change answers even with greedy sampling.
Leave it off for smoother scrolling.

Use the 64 GB M1 Max and the two `Qwen4-35B-A3B-UD-Q4_K_XL` shards from
`install.sh --models qwen4` as the only GGUFs in `~/models/Qwen4-35B-A3B-GGUF/`.
Run `systemctl --user edit a3i-llama.service` and add:

```ini
[Service]
Environment=A3I_QWEN4_SHORT=1
```

When no request is running, `systemctl --user restart a3i-llama`.
Opting in adds a SHA-256 check of both shards at service start. A different
model, a custom threshold or a non-hybrid preset keeps its usual setting.
After loading Qwen4, look for `Qwen4 hybrid offload from 128 positions` in
`journalctl --user -u a3i-llama -b`. To undo, remove the line or set it to
`0` and restart. Don't lower `GGML_OP_OFFLOAD_MIN_BATCH` for the whole router.

## Configure

[Local calibration profiles](lab/README.md#local-calibration-profiles)
are experimental. A qualifying comparison can propose one setting for one
verified model. Preview the change and restarts with `calibrate.py apply
PROFILE --check`. Applying it needs separate approval; `calibrate.py rollback`
undoes it. Updates recheck the evidence. No profile is installed by default.

| To change | Where |
|---|---|
| The models on offer | Files under `~/models`, then `systemctl --user restart a3i-llama` |
| Context size per model (65,536; on a Mac with less than 28 GB of RAM, 32,768) | `A3I_CTX` in `systemd/a3i-llama.service` sets the `[*]` preset; `install.sh` writes the smaller sizes to `~/.config/systemd/user/a3i-llama.service.d/a3i-context.conf`, which overrides it |
| GPU memory one model may use (Honeykrisp's default, half of RAM; on a Mac with less than 28 GB of RAM, ¾) | `HK_SYSMEM` (bytes) in that same `a3i-context.conf` |
| Lookup tables read from the model file by the row instead of loaded whole (off; on a Mac with less than 12 GB of RAM, on) | `A3I_LAZY` (0 or 1) in `systemd/a3i-llama.service` puts `lazy-mode = on` in the `[*]` preset; `install.sh` writes 1 to that same `a3i-context.conf` |
| Which models keep their weights in RAM (12 GiB and more; 0 for none, 1 for all) | `A3I_HYBRID_MIN_GB` in `systemd/a3i-llama.service`; `systemd/a3i-presets` writes the router's preset file from it at every start |
| Earlier dense offload and embedded drafting | `A3I_DENSE_SHORT` and `A3I_MTP` in `a3i-llama.service` (1; set either to 0 to disable it). See [Short agent turns](#short-agent-turns) |
| Earlier Qwen4 offload (experimental) | `A3I_QWEN4_SHORT` in `a3i-llama.service` (0; [opt in to 128](#qwen4-short-offload)) |
| Retain a longer text conversation behind a short request when saving to disk | `A3I_SLOT_BRANCH` in `a3i-llama.service` (1; 0 saves only the live slot). Does not turn on disk caching |
| Slots (1), models loaded at once (1) | `ExecStart` of `systemd/a3i-llama.service` |
| Budget while the desktop is in use (8 ms; 3 ms was the default until 2026-12-12) | `--budget-us` on the `ExecStart` of `systemd/a3i-governor.service`; `GGML_VK_PACE_BUDGET_US` in `a3i-llama.service` is what holds with the governor stopped |
| When the desktop counts as idle (10 s), and the budget then (16 ms; 0 is full speed) | `--idle-s` and `--idle-budget-us`, same place |
| Saved conversations on disk (off; GiB to keep) | The panel widget's "Keep conversations on disk" switch and size, or `systemd/a3i-slot-cache GB` (0: off), or `install.sh --slot-cache GB`: all write `A3I_SLOT_CACHE_GB` to `~/.config/systemd/user/a3i-governor.service.d/a3i-slot-cache.conf`, and the first two also set the running governor. The widget's delete button, or `curl -X DELETE http://127.0.0.1:8088/a3i/slots`, empties `~/.cache/a3i/slots` |
| Updating by itself (on) | The panel widget's "Update a3i automatically" switch (in the popup and in its settings), or `install.sh --no-auto-update` / `--auto-update`: all enable or disable `a3i-update.timer`, and an update keeps the setting. What the last update did: `~/.local/state/a3i/update`, `journalctl --user -u a3i-update` |
| The dashboard's texts (on: the prompt and answer in flight, in the governor's memory only, read at `http://127.0.0.1:8088/a3i/dashboard`) | `--no-texts` on the `ExecStart` of `systemd/a3i-governor.service` |
| Ports (8080 the server, 8088 the governor) | `--port` in `a3i-llama.service`; `--listen` and `--upstream` on the governor |
| How omp names a model and asks it to think | `modelOverrides` of the `llama.cpp` provider in `~/.omp/agent/models.yml` |
| Pi router connection | `/login llama.cpp` in Pi; `LLAMA_BASE_URL` under `llama.cpp.env` in `~/.pi/agent/auth.json` |

The units are linked, not copied: edit them here, then
`systemctl --user daemon-reload && systemctl --user restart a3i-llama a3i-governor`. The
governor's options are in `governor/README.md`, the backend's variables in `patch/README.md`.

To take the kernel argument out again:
`sudo grubby --update-kernel=ALL --remove-args='asahi.debug_flags=281474976710656'`.

a3i needs only bit 48 of `asahi.debug_flags`, and reads the bit, not the argument's text
(`systemd/a3i-preempt`). Other driver debug bits can be set beside it: with
`asahi.debug_flags=281474976972800` (bit 18 added) the driver also logs the GPU firmware's
statistics, and `a3i-llama` starts as before. `install.sh` leaves such a value alone, and where
bit 48 is missing offers the value that is there with the bit added.

## Build

`install.sh` does all of this; `install.sh --no-kernel --no-services` leaves the kernel argument
and the units alone. By hand, the same steps, from the repository at `~/a3i`. The patches apply
to llama.cpp tag b13019.

```sh
# build packages: clang and LLVM's OpenMP, the Vulkan headers and loader, glslc, SPIRV-Headers, Rust
sudo dnf install -y git curl tar patch rsync cmake ninja-build gcc-c++ clang libomp-devel glslc \
    vulkan-headers vulkan-loader-devel spirv-headers-devel rust cargo

# llama.cpp b13019, patched, into build-src
cd ~/a3i
git clone --depth 1 --branch b13019 https://github.com/ggml-org/llama.cpp build-src
patch -p1 -N -d build-src -i patch/ggml-vulkan-pace.patch
patch -p1 -N -d build-src -i patch/ggml-vulkan-low-priority.patch
patch -p1 -N -d build-src -i patch/ggml-vulkan-honeykrisp-tiles.patch
patch -p1 -N -d build-src -i patch/llama-server-cache.patch
patch -p1 -N -d build-src -i patch/ggml-cpu-arm.patch

# the patched llama-server, into lab/llama-paced/bin; a build-a3i configured another way has to go first
cmake -S build-src -B build-a3i -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
    -DGGML_VULKAN=ON -DGGML_OPENMP=ON -DGGML_NATIVE=OFF \
    -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON \
    -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF
cmake --build build-a3i --target llama-server
mkdir -p lab/llama-paced/bin
rsync -a --delete build-a3i/bin/ lab/llama-paced/bin/

# the governor, into governor/target/release
(cd governor && cargo build --release)
```

SPIRV-Headers installed under `~/a3i/deps/prefix` instead of from the package also works: add
`-DCMAKE_PREFIX_PATH=$HOME/a3i/deps/prefix` to the first `cmake`. A `cargo` from rustup
(`~/.cargo/bin`) does as well as the package.

After a rebuild, `systemctl --user restart a3i-llama a3i-governor`. The lab's own tools are
built as `lab/README.md` says; the services do not need them.

## Limits

- The kernel argument is a debug flag on a path the driver marks as not fixed yet. Without its
  bit `a3i-llama` does not start.
- The governor needs a Wayland compositor with `ext-idle-notify-v1` to tell an idle desktop;
  without one it stays at the budget for a desktop in use.
- No Ollama endpoints, no TLS and no authentication: it listens on localhost.
- More in `governor/README.md` and `patch/README.md` under "Limits", and in `DOSSIER.md` §10.

## AI Attribution
Coded with Fable 5.2, Opus 5.5, Astra 6.3, Qwen4-35B-A3B-GGUF on a3i, Qwen 3.8 Flash Next iq3_s 256K on Strata
