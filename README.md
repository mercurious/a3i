# a3i

Local LLMs on the GPU of an Apple Silicon Mac under Asahi Linux, without freezing the desktop.
The GPU runs each job to its end before it draws a frame, so a3i throttles inference in
slices of a few milliseconds while somebody is using the machine for light-to-medium tasks, and lets it rip when the desktop is idle.

- Installs a patched llama.cpp, a Rust HTTP proxy governor, a plasmoid widget, and router configs for [omp](https://omp.sh) and [Pi](https://pi.dev).
- Use in a harness (`/model`), built-in local chat, or over local API
- Built-in benchmark tool for read/write speeds in tok/sec
- Dashboard server for rendering model analytics

## Local models at work

- **Sysop: disk cleanup.** Asked to find space to reclaim, Qwen4 running locally on a3i
  quickly identified about **50 GB** of cleanup candidates and started the cleanup.
  The desktop felt responsive throughout the search. That’s one user’s experience,
  not a timed benchmark or a count of bytes freed.
- **Onboard Tech Support**: After a macOS software update, Asahi Linux loses its default boot. Once booted back into Asahi Linux, Qwen4 on a3i in Pi figured out how to use ASKPASS to get `sudo` after it found the `asahi-bless` package to restore the desired default boot, all in about 15 minutes. The user only had to enter the prompt for help in `pi` and their `sudo` password at the prompt.

## Benchmarks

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
to three tokens at a time for the model to check together. Qwen4 uses neither of
these Qwen3.8 test settings. [Setup and opt-out](#short-agent-turns).

Median of three rounds after model load, previous installed binaries and release
build on private ports, AC, 65,536-token context, 0.58–1.00 other CPU cores busy.
The file results exclude the opening tool call. Both builds produced the requested
answers. The previous build had two GPU halts after its last scrolling tool answer
during teardown (`DOSSIER.md` §4.88, §4.93–4.94, §4.103).

**The release missed the desktop targets.** With Chrome scrolling, the worst
5 s windows were 113.2 FPS for the file results and 113.0 FPS for the edit
(target 118). Chrome was late on 3.4–5.3% and 4.9–7.3% of frames respectively
while reading (limit 1.1%). You may notice dropped frames even on short tasks.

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

### Long prompts on MacBook Air

**M1 MacBook Air (2020), 8 GB.** The same on the 60 Hz Air, with the two models that fit it:

| Model | Setup | Prompt t/s | Generation t/s | Worst FPS while the prompt is read |
|---|---|---|---|---|
| Gemma-4-E4B q4_0, 5.2 GB | a3i's server, pacing off | 132.7 | 12.0 | 57 |
| | **a3i** | **109.1** | **10.4** | **59** |
| Qwen3.5-4B Q4_K_M, 3.0 GB | a3i's server, pacing off | 70.8 | 8.6 | 57 |
| | **a3i** | **60.1** | **9.1** | **59** |

One run of the same request on a clean desktop, with the setup of 2026-12-12 (`DOSSIER.md`
§4.19). Against 12-10 (§4.14) the a3i prompt is 118% on Gemma and 105% on Qwen3.5. Generation
through a3i is level with unpaced when the two take turns (98%); in the table the unpaced run went
first, on a cooler machine. The Air has no fan, and a run begun warm reads up to a third slower.
Beside a scrolling Chromium the unpaced prompt fell to 55–56 FPS; a3i held 59 on Gemma and 56 on
Qwen3.5 in that run; with 8 ms and the 3 ms budget before 12-12 taking turns on a cool machine,
Qwen3.5 held 59–60 at either (§4.19). With a model loaded, about 260 MiB of the
Air's RAM stays available and about 4 GiB of the rest of the desktop goes to swap.

## Kit

| Path | What | Details |
|---|---|---|
| `patch/` | Vulkan pacing, priority and tiles; ARM products; server selection, cache and dashboard observations | `patch/README.md` |
| `governor/` | `a3i-governor`, a small Rust proxy in front of `llama-server` that sets the pace | `governor/README.md` |
| `systemd/` | User units that run the server and the governor with the desktop session | `governor/README.md`, "As services" |
| `plasmoid/` | A Plasma 6 panel widget: a3i's state, the models, load and eject, the services | `plasmoid/README.md` |
| `harnesses/` | Router discovery through the governor | [omp models.yml](harnesses/omp/models.yml) · [Pi auth.json](harnesses/pi/auth.json) |
| `lab/` | The instruments and raw results | `lab/README.md` |
| `DOSSIER.md` | Why it is built this way, and every measurement | |
| `CHANGELOG.md` | What changed for an installation, and what each change measured | |

Both Macs run Fedora Asahi Remix 45 and KDE Plasma on Wayland. The paths below assume the
repository is at `~/a3i`; the units do too. a3i does not run on macOS.

On 8 GB, `install.sh` sizes the server to the RAM: 16,384 tokens of context, and a GPU heap of ¾
of RAM (5,623 MiB) instead of Honeykrisp's half (3.66 GiB), under which neither of the Air's
models loads ([Configure](#configure)). 4B models at 4-bit fit.

## Install

One line, in a terminal on the Mac:

```sh
curl -fsSL https://raw.githubusercontent.com/mercurious/a3i/main/install.sh | bash
```

`install.sh` offers [optional models](#model-downloads), installs the build packages with `dnf`,
clones this repository to `~/a3i`, downloads the selected weights, asks before it touches the
kernel command line, patches and builds `llama-server` and the governor,
enables the two services, installs the panel widget and configures detected harnesses. It takes
about 20 minutes on the first run, most of it compiling llama.cpp, plus download time.

**Updates come by themselves.** Two minutes after login and once a day, `a3i-update.timer` looks
for a newer release (a tag `vYYYY.MM.DD`, one per `CHANGELOG.md` entry) and, if there is one,
moves `~/a3i` to it and goes on with that release's installer: llama.cpp moves if the pinned tag
did, changed patches are applied again, the build starts afresh if the way it is built changed.
The build runs at the lowest priority while the old services keep serving; the restart, which
unloads the model, waits until no model is loaded or nobody has been at the desktop for ten
minutes. The panel widget's frame is orange meanwhile. A release that needs new packages or the
kernel argument needs your password: the update stops before changing anything, the frame stays
orange, and the widget's Apply update runs the installer in a terminal. A checkout with local
changes, or ahead of the newest release, is left alone. Turn it off in the widget's settings,
or with `install.sh --no-auto-update`.

**To update by hand, run the same line again**, or `~/a3i/install.sh`: the same steps, asking
for the password where needed, and restarting both services at once. `--ref main` installs the
newest commit instead of the newest release.

`install.sh --help` lists the options (`--check` shows what it would do without doing it),
and `~/a3i/uninstall.sh` takes it out again.

If `omp` or `pi` is on `PATH` or its agent directory exists, the installer copies the matching
[router config](#omp-and-pi) only if the file is missing. It does not install either harness.
`--no-harnesses` or `A3I_HARNESSES=0` skips both. Uninstall offers to remove only copies a3i
created and you have not changed.

1. **Kernel argument.** Compute preemption in the Asahi GPU driver is behind a debug flag
   (`DOSSIER.md` §4.9). Set it on every boot entry, reboot, and check:

   ```sh
   sudo grubby --update-kernel=ALL --args='asahi.debug_flags=281474976710656'
   grep -o 'asahi.debug_flags=[0-9]*' /proc/cmdline        # after the reboot
   ```

2. **Build** the patched `llama-server` and the governor ([Build](#build)).

3. **Models.** Choose a download below or put your own GGUF files under `~/models`: a single file,
   or a directory holding the shards and any `mmproj-*.gguf`. The router also lists models
   already in the Hugging Face cache.

4. **Services.** Both start with the desktop login from then on:

   ```sh
   systemctl --user enable --now ~/a3i/systemd/a3i-llama.service ~/a3i/systemd/a3i-governor.service
   ```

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

The cutoffs use Linux's visible RAM (7 GiB for Gemma, 28 for Inkling, 56 for both Qwens),
not current free memory. They are selection limits, not guarantees: the 8 GB Air used swap
with Gemma. The larger models were measured on a 64 GB M1 Max. **Inkling on 32 GB:** at the default context
its projected buffers alone take about 31 GiB, before the desktop and other applications
(`DOSSIER.md` §4.46). These are the benchmark weights only, without vision projectors or
separate drafts.

Updates, `--yes` and runs without a terminal skip the question. Use `--models` or `A3I_MODELS`
to opt in explicitly, including on an existing installation. `--no-models` or `A3I_MODELS=none`
skips both the question and downloads.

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

```sh
systemctl --user status a3i-llama a3i-governor
journalctl --user -u a3i-governor -f        # the governor's switches between the two budgets
systemctl --user stop a3i-llama             # gives the model's memory back
```

Use port 8088, not the server's own 8080: the governor is what loosens the pace for an idle
desktop.

The panel widget (right-click the panel, Add Widgets…, a3i) shows the same from the desktop:
whether a model is loading, reading a prompt or writing, the pace, and buttons to load or eject
a model, open a chat with it or the dashboard, benchmark it, and stop, start or restart the services. A switch
keeps conversations on disk, with the space they may take, what they take and what the disk has
free, and a button that deletes them (`plasmoid/README.md`). The chat page is also at
`http://127.0.0.1:8088/a3i/chat` in any browser. At `http://127.0.0.1:8088/a3i/dashboard`:
what each request is waiting for, prompt progress and estimated time left, context used and
remaining, speed, pacing and the texts in flight. The cache inspector separates tokens that
matched from those actually reused, shows checkpoint positions, RAM and disk usage, and recent
cache activity. Pick a session to see the time and tokens its turns cost. The governor keeps
this history in memory only. `--no-texts` hides the texts without turning off the counters.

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

For less GPU work, set `A3I_DENSE_SHORT=0` and keep drafting. The same edit took
30.09 s clean and 29.25 s scrolling. Chrome was 1.3–1.8% late reading it, down
from 4.9–7.3% with both options, still above target (AC, three rounds,
0.66–1.02 other cores, `DOSSIER.md` §4.108).

To switch off both, run `systemctl --user edit a3i-llama.service` and add:

```ini
[Service]
Environment=A3I_DENSE_SHORT=0
Environment=A3I_MTP=0
```

Then `systemctl --user restart a3i-llama`. To go back to the defaults remove
those two lines and restart. This does not disable the ARM speedup.

If your agent shortens a conversation, keep the tool call IDs, names, arguments
and the result lines the next turn needs. In the fixed file task a summary alone
made the model ask to read a file again, with or without cache reuse. Keeping
those records let it answer directly (`DOSSIER.md` §4.98).

With disk caching enabled, send the same history plus new input to resume.
After a title request and an eject, keeping the earlier conversation took the next
tool call from 31.38 to 20.81 seconds including reload, versus saving just the title.
The extra state cost 190 MiB for that conversation (same setup, AC, three clean rounds,
0.67–0.75 other cores, `DOSSIER.md` §4.104).

The optional lab launcher and its cache under `$XDG_CACHE_HOME/a3i-preview`
are separate. The installation never imports those files.

### omp and Pi

Both use the `llama.cpp` provider at `http://127.0.0.1:8088` (no `/v1` suffix and no key).
Pick a model with `/model`, or start with `omp --model llama.cpp/Inkling-2-Mini-GGUF` or
`pi --model llama.cpp/Qwen4-35B-A3B-GGUF`. Pi's `/llama` lists, loads and unloads router models.

If you already have a config, or install the harness later:

- **omp:** merge the `llama.cpp` entry from [models.yml](harnesses/omp/models.yml) under
  `providers` in `~/.omp/agent/models.yml`. The installer also leaves an existing `models.yaml`
  or legacy `models.json` in place. The overrides set thinking levels for Inkling, Gemma and
  Qwen4 and allow a long wait for the first token. Other models are discovered automatically.
- **Pi:** use `/login llama.cpp`, enter the governor URL above and leave the API key blank.
  This is the entry in [auth.json](harnesses/pi/auth.json). A previous login to `:8080` goes
  straight to the server; log in again to use the governor. Never link `~/.pi/agent/auth.json`
  into the checkout or replace it with the example: it can hold other providers' credentials.

## Configure

| To change | Where |
|---|---|
| The models on offer | Files under `~/models`, then `systemctl --user restart a3i-llama` |
| Context size per model (65,536; on a Mac with less than 28 GB of RAM, 32,768, and under 12 GB 16,384) | `A3I_CTX` in `systemd/a3i-llama.service`; `install.sh` writes the smaller sizes to `~/.config/systemd/user/a3i-llama.service.d/a3i-context.conf`, which overrides it |
| GPU memory one model may use (Honeykrisp's default, half of RAM; on a Mac with less than 28 GB of RAM, ¾) | `HK_SYSMEM` (bytes) in that same `a3i-context.conf` |
| Which models keep their weights in RAM (12 GiB and more; 0 for none, 1 for all) | `A3I_HYBRID_MIN_GB` in `systemd/a3i-llama.service`; `systemd/a3i-presets` writes the router's preset file from it at every start |
| Earlier dense offload and embedded drafting | `A3I_DENSE_SHORT` and `A3I_MTP` in `a3i-llama.service` (1; set either to 0 to disable it). See [Short agent turns](#short-agent-turns) |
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

- The kernel argument is a debug flag on a path the driver marks as not fixed yet. Without it
  `a3i-llama` does not start.
- The governor needs a Wayland compositor with `ext-idle-notify-v1` to tell an idle desktop;
  without one it stays at the budget for a desktop in use.
- No Ollama endpoints, no TLS and no authentication: it listens on localhost.
- More in `governor/README.md` and `patch/README.md` under "Limits", and in `DOSSIER.md` §10.

## AI Attribution
Coded with Fable 5.2, Opus 5.5, Astra 6.3
