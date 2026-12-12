# a3i

Local LLMs on the GPU of an Apple Silicon Mac under Asahi Linux, without freezing the desktop.
The GPU runs each job to its end before it draws a frame, so a3i makes inference take the GPU in
slices of a few milliseconds while somebody is at the machine, and in longer ones when nobody is.

It is a kit of parts and a record of how they were arrived at:

| Path | What | Details |
|---|---|---|
| `patch/` | Two patches to llama.cpp's Vulkan backend: paced submission, and a low-priority queue | `patch/README.md` |
| `governor/` | `a3i-governor`, a small Rust proxy in front of `llama-server` that sets the pace | `governor/README.md` |
| `systemd/` | User units that run the server and the governor with the desktop session | `governor/README.md`, "As services" |
| `plasmoid/` | A Plasma 6 panel widget: a3i's state, the models, load and eject, the services | `plasmoid/README.md` |
| `lab/` | The instruments and raw results | `lab/README.md` |
| `DOSSIER.md` | Why it is built this way, and every measurement | |

## Macs

| Mac | RAM | Measured |
|---|---|---|
| M1 Max | 64 GB | Every gate: desktop frame rate and throughput, stock against paced (`DOSSIER.md` §4, §8), and under macOS: the same models against stock Metal and Splash (`DOSSIER.md` §4.15) |
| M1 MacBook Air (2020) | 8 GB | Install, model load, the widget's benchmark, and gate 2 at 60 Hz: frame rate and throughput through the governor (`DOSSIER.md` §4.14) |

Both run Fedora Asahi Remix 45 and KDE Plasma on Wayland. The paths below assume the repository
is at `~/a3i`; the units do too.

On 8 GB, `install.sh` sizes the server to the RAM: 16,384 tokens of context, and a GPU heap of ¾
of RAM (5,623 MiB) instead of Honeykrisp's half (3.66 GiB), under which neither model below loads
([Configure](#configure)). 4B models at 4-bit fit. The widget's benchmark, about 530 tokens read
without the prompt cache and 128 written at the desktop's 3 ms pace, widget / the same request
by `curl`:

| Model | File | Reads (tok/s) | Writes (tok/s) |
|---|---|---|---|
| Gemma-4-E4B q4_0 | 5.2 GB | 107 / 108 | 13.8 / 13.0 |
| Qwen3.5-4B Q4_K_M | 3.0 GB | 61 / 63 | 12.5 / 11.8 |

With a model loaded, about 260 MiB of RAM stays available and about 4 GiB of the rest of the
desktop goes to swap.

The desktop keeps its frame rate while a prompt is read (gate 2, `DOSSIER.md` §4.14). One request,
a long prompt then the answer, on a clean desktop / beside a scrolling Chromium; FPS is the worst
5 s of es2gears on the 60 Hz panel:

| Model | Prompt t/s, unpaced | Through the governor | Prompt FPS, unpaced | Through the governor |
|---|---|---|---|---|
| Gemma-4-E4B q4_0 | 111.0 / 78.1 | 92.8 / 80.9 | 58 / 54 | 60 / 60 |
| Qwen3.5-4B Q4_K_M | 71.2 / 57.3 | 57.4 / 47.3 | 58 / 56 | 60 / 60 |

The answer is left unpaced and held 60 FPS either way. The gate failed 4 of 16 cells, all of them
the answer's speed beside Chromium (79–88% of unpaced against a 90% bar). Sent again with the two
taking turns, unpaced answers on Gemma slowed by a third within half an hour (9.3 to 6.0 t/s) and
the governor's lay inside that spread; on Qwen the governor's were the faster.

## macOS

a3i does not run on macOS. This is how the M1 Max compares when the same model files get the same
request under Asahi and under its own macOS (`DOSSIER.md` §4.15). Clean desktop, median of three
rounds; worst FPS is the lowest 5 s window while the prompt is read, n/r where generation took less
than one window:

| Model | Setup | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS |
|---|---|---|---|---|---|
| Gemma-4-E4B q4_0, 5.2 GB | Asahi, stock llama.cpp Vulkan | 268.3 | 19.4 | 110 | 118 |
| | Asahi, a3i governor | 207.3 | 19.0 | 119 | 118 |
| | macOS, stock llama.cpp Metal | 875.0 | 56.2 | 119 | 120 |
| Inkling-2-Mini UD-Q4_K_XL, 17.6 GB | Asahi, stock llama.cpp Vulkan | 72.6 | 7.3 | 72 | 118 |
| | Asahi, a3i governor | 54.2 | 7.2 | 119 | 118 |
| | macOS, stock llama.cpp Metal | 156.1 | 6.2 | 120 | 120 |
| | macOS, Splash † | 428.1 | 50.7 | 120 | n/r |
| Qwen4-35B-A3B UD-Q4_K_XL, 36.2 GB | Asahi, stock llama.cpp Vulkan | 132.0 | 17.1 | 64 | 117 |
| | Asahi, a3i governor | 104.1 | 16.7 | 118 | 118 |
| | macOS, stock llama.cpp Metal | 495.2 | 39.0 | 120 | n/r |
| | macOS, Splash † | 670.0 | 74.5 | 119 | n/r |

† A different engine and a chat request with speculative decoding: a reference, not parity.

- **Speed.** Stock llama.cpp on Metal reads prompts 2.2–3.8× as fast as stock Vulkan under Asahi.
  It generates 2.3–2.9× as fast on Gemma and Qwen4, but slower on Inkling (6.2 against 7.3 t/s),
  whose attention llama.cpp's Metal backend leaves to the CPU. Op by op, Vulkan takes 2–4× Metal's
  time in the matrix products and attention that carry the difference (`DOSSIER.md` §4.17).
- **Frames.** Without pacing, the macOS desktop held 112–120 FPS while a prompt was read, and Chrome
  missed no frames. Under Asahi, stock prefill drops it to 64–110 FPS. a3i brings that back to
  116–119 FPS at 75–79% of stock speed, which leaves it at 21–35% of Metal's prompt speed.
- **Splash.** On macOS, M1 and M2 Macs have [Splash](https://github.com/paperniuk/splash). It bounds
  its own prefill to stay under the display's GPU limit, and it was the fastest setup on both models
  it serves. It does not run Gemma.

The macOS boot was busy during the run (load 5.2). `DOSSIER.md` §4.15 has the setup, both blocks
(clean and beside a scrolling Chrome) and the caveats.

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

- While you are at the desktop the prompt is processed at about 70% of the unpaced speed and the
  desktop keeps its frame rate. After 10 s without input it runs at about 85%, and is back at
  the desktop's pace within about 0.1 s of the next input. Token generation is not paced.
- A model of 12 GiB or more keeps its weights in RAM: the GPU reads the prompt and the CPU
  writes the answer. On the 17.6 GB model that measured 82–85 tokens a second for the prompt and
  7.3–7.6 for the answer, at 8,192 tokens of context (`DOSSIER.md` §4.16); a prompt under 512
  tokens is read by the CPU. Smaller models are all on the GPU. A long first prompt, such as an
  agent's system prompt, takes minutes; later turns reuse it.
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
| Budget while the desktop is in use (3 ms) | `--budget-us` on the `ExecStart` of `systemd/a3i-governor.service`; `GGML_VK_PACE_BUDGET_US` in `a3i-llama.service` is what holds with the governor stopped |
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
