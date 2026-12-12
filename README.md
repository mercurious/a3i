# a3i

Local LLMs on the GPU of an Apple Silicon Mac under Asahi Linux, without freezing the desktop.
The GPU runs each job to its end before it draws a frame, so a3i makes inference take the GPU in
slices of a few milliseconds while somebody is at the machine, and in longer ones when nobody is.

## What it does

**M1 Max, 64 GB.** How fast a long prompt is read, with stock llama.cpp on Vulkan under Asahi,
with a3i, and with stock llama.cpp on Metal under macOS on the same machine:

```mermaid
xychart-beta
    title "M1 Max: reading a prompt, tokens per second"
    x-axis ["gemma Vulkan", "gemma a3i", "gemma Metal", "Inkling Vulkan", "Inkling a3i", "Inkling Metal", "Qwen4 Vulkan", "Qwen4 a3i", "Qwen4 Metal"]
    y-axis "tokens per second" 0 --> 900
    bar [268.3, 331.2, 875.0, 72.6, 110.3, 156.1, 132.0, 213.9, 495.2]
```

| Model | Setup | Prompt t/s | Generation t/s | Worst FPS while the prompt is read |
|---|---|---|---|---|
| Gemma-4-E4B q4_0, 5.2 GB | Asahi, stock llama.cpp Vulkan | 268.3 | 19.4 | 110 |
| | **Asahi, a3i** | **331.2** | **20.2** | **120** |
| | macOS, stock llama.cpp Metal | 875.0 | 56.2 | 119 |
| Inkling-2-Mini UD-Q4_K_XL, 17.6 GB | Asahi, stock llama.cpp Vulkan | 72.6 | 7.3 | 72 |
| | **Asahi, a3i** | **110.3** | **7.6** | **119** |
| | macOS, stock llama.cpp Metal | 156.1 | 6.2 | 120 |
| Qwen4-35B-A3B UD-Q4_K_XL, 36.2 GB | Asahi, stock llama.cpp Vulkan | 132.0 | 17.1 | 64 |
| | **Asahi, a3i** | **213.9** | **16.0** | **119** |
| | macOS, stock llama.cpp Metal | 495.2 | 39.0 | 120 |

- **The desktop keeps its frames.** Stock Vulkan drops a 120 Hz desktop to 64–110 FPS while it
  reads a prompt. a3i holds 119–120, and 118–120 beside a scrolling Chrome.
- **The prompt is read faster than stock reads it**: 123%, 152% and 162% of stock Vulkan.
  Generation is level with it, at 94–104%.
- **Metal is still ahead**: a3i reads at 38%, 71% and 43% of its speed, and generates at 36–41%
  on Gemma and Qwen4. Inkling generates faster under a3i than on Metal.

One request each, a prompt of 3,000 to 6,400 tokens and then the answer, on a clean desktop,
median of three rounds; FPS is the lowest 5 s of es2gears. The a3i rows are the installed setup
of 2026-12-12 (`DOSSIER.md` §4.18), the others were taken on 12-11 (§4.15, where the same request
is also run beside Chrome, and against [Splash](https://github.com/paperniuk/splash) on macOS).
[`CHANGELOG.md`](CHANGELOG.md) has what each release gained.

**M1 MacBook Air (2020), 8 GB.** The same on the 60 Hz Air, with the two models that fit it:

```mermaid
xychart-beta
    title "M1 Air: reading a prompt, tokens per second"
    x-axis ["gemma unpaced", "gemma a3i", "Qwen3.5 unpaced", "Qwen3.5 a3i"]
    y-axis "tokens per second" 0 --> 120
    bar [111.0, 92.8, 71.2, 57.4]
```

| Model | Setup | Prompt t/s | Generation t/s | Worst FPS while the prompt is read |
|---|---|---|---|---|
| Gemma-4-E4B q4_0, 5.2 GB | a3i's server, pacing off | 111.0 | 12.1 | 58 |
| | **a3i** | **92.8** | **12.0** | **60** |
| Qwen3.5-4B Q4_K_M, 3.0 GB | a3i's server, pacing off | 71.2 | 10.1 | 58 |
| | **a3i** | **57.4** | **9.5** | **60** |

These are from 2026-12-10 (`DOSSIER.md` §4.14), before the changes of 12-11 and 12-12 that
made the M1 Max's prompt 28–41% faster; the Air has not been measured since. Beside a scrolling
Chromium the unpaced prompt fell to 54 FPS and a3i held 60. With a model loaded, about 260 MiB of
the Air's RAM stays available and about 4 GiB of the rest of the desktop goes to swap.

## The kit

| Path | What | Details |
|---|---|---|
| `patch/` | Three patches to llama.cpp's Vulkan backend: paced submission, a low-priority queue, and a faster matrix-product tile for this GPU's driver | `patch/README.md` |
| `governor/` | `a3i-governor`, a small Rust proxy in front of `llama-server` that sets the pace | `governor/README.md` |
| `systemd/` | User units that run the server and the governor with the desktop session | `governor/README.md`, "As services" |
| `plasmoid/` | A Plasma 6 panel widget: a3i's state, the models, load and eject, the services | `plasmoid/README.md` |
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

`install.sh` does the four steps below: it installs the build packages with `dnf`, clones this
repository to `~/a3i`, asks before it touches the kernel command line, patches and builds
`llama-server` and the governor, enables the two services, and installs the panel widget. It
takes about 20 minutes on the first run, most of it compiling llama.cpp.

**To update, run the same line again**, or `~/a3i/install.sh`. It moves `~/a3i` to the newest
revision and goes on with that revision's installer: llama.cpp moves if the pinned tag did,
changed patches are applied again, the build starts afresh if the way it is built changed, and
both services are restarted, which unloads the loaded model. A checkout with local changes is
built as it is.

`install.sh --help` lists the options (`--check` shows what it would do without doing it),
and `~/a3i/uninstall.sh` takes it out again.


1. **Kernel argument.** Compute preemption in the Asahi GPU driver is behind a debug flag
   (`DOSSIER.md` §4.9). Set it on every boot entry, reboot, and check:

   ```sh
   sudo grubby --update-kernel=ALL --args='asahi.debug_flags=281474976710656'
   grep -o 'asahi.debug_flags=[0-9]*' /proc/cmdline        # after the reboot
   ```

2. **Build** the patched `llama-server` and the governor ([Build](#build)).

3. **Models.** Put GGUF files under `~/models`: a file, or a directory holding the model and its
   `mmproj-*.gguf`. Models in the Hugging Face cache are offered too.

4. **Services.** Both start with the desktop login from then on:

   ```sh
   systemctl --user enable --now ~/a3i/systemd/a3i-llama.service ~/a3i/systemd/a3i-governor.service
   ```

## Use

The governor listens on `http://127.0.0.1:8088` and speaks `llama-server`'s API, OpenAI's
`/v1/chat/completions` included. A request names a model, and the server loads it if it is not
the one loaded. One model is loaded at a time.

```sh
curl -s http://127.0.0.1:8088/v1/models | jq -r '.data[] | "\(.id)  \(.status.value)"'
curl -s http://127.0.0.1:8088/v1/chat/completions -H 'content-type: application/json' \
    -d '{"model": "gemma-4-E4B_q4_0-it", "messages": [{"role": "user", "content": "hi"}]}'
```

In omp the models are `llama.cpp/<name>`: pick one with `/model`, or start with
`omp --model llama.cpp/Inkling-2-Mini-GGUF`.

What to expect:

- While you are at the desktop the prompt is processed at 96–99% of the unpaced speed and the
  desktop keeps its frame rate (`DOSSIER.md` §4.18). After 10 s without input the slices get
  longer still, and are back at the desktop's pace within about 0.1 s of the next input. Token
  generation is not paced.
- A model of 12 GiB or more keeps its weights in RAM: the GPU reads the prompt and the CPU
  writes the answer. On the 17.6 GB model that measured 106–110 tokens a second for the prompt
  and 7.1–7.6 for the answer, at 8,192 tokens of context (`DOSSIER.md` §4.16, §4.18); a prompt
  under 512 tokens is read by the CPU. Smaller models are all on the GPU. A long first prompt,
  such as an agent's system prompt, takes minutes; later turns reuse it.
- Asking for another model unloads the loaded one, and its prompt cache with it.

```sh
systemctl --user status a3i-llama a3i-governor
journalctl --user -u a3i-governor -f        # the governor's switches between the two budgets
systemctl --user stop a3i-llama             # gives the model's memory back
```

Use port 8088, not the server's own 8080: the governor is what loosens the pace for an idle
desktop.

The panel widget (right-click the panel, Add Widgets…, a3i) shows the same from the desktop:
whether a model is loading, reading a prompt or writing, the pace, and buttons to load or eject
a model, open a chat with it, benchmark it, and stop, start or restart the services
(`plasmoid/README.md`). The chat page is also at `http://127.0.0.1:8088/a3i/chat` in any browser.

![The a3i panel widget's popup while a model writes](plasmoid/screenshots/popup-dark.png)

## Configure

| To change | Where |
|---|---|
| The models on offer | Files under `~/models`, then `systemctl --user restart a3i-llama` |
| Context size per model (65,536; on a Mac with less than 28 GB of RAM, 32,768, and under 12 GB 16,384) | `A3I_CTX` in `systemd/a3i-llama.service`; `install.sh` writes the smaller sizes to `~/.config/systemd/user/a3i-llama.service.d/a3i-context.conf`, which overrides it |
| GPU memory one model may use (Honeykrisp's default, half of RAM; on a Mac with less than 28 GB of RAM, ¾) | `HK_SYSMEM` (bytes) in that same `a3i-context.conf` |
| Which models keep their weights in RAM (12 GiB and more; 0 for none, 1 for all) | `A3I_HYBRID_MIN_GB` in `systemd/a3i-llama.service`; `systemd/a3i-presets` writes the router's preset file from it at every start |
| Slots (1), models loaded at once (1) | `ExecStart` of `systemd/a3i-llama.service` |
| Budget while the desktop is in use (8 ms; 3 ms was the default until 2026-12-12) | `--budget-us` on the `ExecStart` of `systemd/a3i-governor.service`; `GGML_VK_PACE_BUDGET_US` in `a3i-llama.service` is what holds with the governor stopped |
| When the desktop counts as idle (10 s), and the budget then (16 ms; 0 is full speed) | `--idle-s` and `--idle-budget-us`, same place |
| Ports (8080 the server, 8088 the governor) | `--port` in `a3i-llama.service`; `--listen` and `--upstream` on the governor |
| How omp names a model and asks it to think | `modelOverrides` of the `llama.cpp` provider in `~/.omp/agent/models.yml` |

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
Coded with Fable 5.2
