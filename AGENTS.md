# Repository Guidelines

## Project Overview

a3i runs local LLMs on the GPU of an Apple Silicon Mac under Asahi Linux without freezing the desktop. The Asahi GPU runs each submission to completion before drawing a frame, so a3i makes llama.cpp's Vulkan backend submit work in time-bounded slices: a few ms while someone is at the machine, ~16 ms when idle. Target machine: M1 Max 64 GB, Fedora Asahi Remix 45, KDE Plasma Wayland, kernel `7.3.4-dpalt8` (16K pages; built in `~/asahi-max-kbuild`, whose `asahi` driver publishes the GPU firmware's statistics at `/sys/class/drm/card*/device/gpu_stats`, DOSSIER §4.121), aarch64 only.

Three parts plus a record:
- `patch/` — three Vulkan patches (paced submission, low priority, Honeykrisp tiles), server cache and selection, and ARM CPU products.
- `governor/` — `a3i-governor`, a single-file Rust HTTP proxy in front of `llama-server` that sets the pace.
- `systemd/` — user units running both with the desktop session.
- `lab/` + `DOSSIER.md` — measurement instruments, raw results, and the rationale for every decision.

## Architecture & Data Flow

```
client ──HTTP──▶ a3i-governor :8088 ──HTTP/1.1──▶ llama-server :8080 (patched ggml-vulkan)
                      │                                    ▲
                      └── writes 12 bytes ──▶ control file ┘  ($XDG_RUNTIME_DIR/a3i-pace, mmap'd)
Wayland ext-idle-notify-v1 ──▶ governor (idle / in use)
```

- **The only governor↔backend channel is the control file** at `GGML_VK_PACE_CTL` (`vk_pace_control`, 176 bytes, native endian): `u32 budget_us@0, gap_us@4, flags@8 (1=VK_PACE_ALL, 2=HEAVY_GRAPHS), light_graphs@12`, then backend-written `u64 submits, busy_us, idle_us, max_us, hist[16]`. Layout is pinned by `static_assert` in the patch and mirrored in `governor/src/main.rs` (`CTL_SIZE`, `PATTERN_LEN`, `HEAVY_GRAPHS`) and `lab/` (`CTL_FORMAT "<IIII4Q16Q"`). Change all three together, plus `patch/README.md` "Control".
- **Governor** (`governor/src/main.rs`): `current_thread` tokio runtime; `Arc<Governor>` holds config, hyper client, `user_idle: AtomicBool`, and `requests` (a std `Mutex`, never held across an await): the last 500 completions' `timings`, read by `Watched` from each completion's answer as it passes back unchanged, served at `GET /a3i/requests?since=<id>` for the dashboard (DOSSIER §12.7); `gpu`, absent without the driver's `gpu_stats` file, whose last reading sits behind the same kind of mutex and is renewed only when `GET /a3i/gpu` is asked for (the dashboard's GPU card, the widget's GPU line; DOSSIER §4.121); and `live` (same kind of mutex): the prompt and answer of the completion in flight, reasoning marked `[thinking]`/`[answer]`, at `GET /a3i/live?id=&offset=`, memory only, on unless `--no-texts`. On start it saves the existing pattern, writes the active one, starts the idle watcher; on SIGINT/SIGTERM it restores the saved pattern. Each request: strip hop-by-hop headers + Host, `ctl_set()`, forward, stream the body back; upstream error → 502 `a3i-governor: <upstream>: <err>`. Idle → writes `pattern(idle_budget_us, 0)` (all zeros when `--idle-budget-us 0`); resume → active pattern. Lost compositor → idle cleared, no reconnect.
- **Request observations**: `A3I_EVENTS` is server → governor only, never a pacing control. `disk_restore` is the governor's lookup outcome, `source` the server's selected state. Neither proves reuse. `reread` needs an observed match and reuse, and can include necessary logits. Missing counts and times aren't zero. Tool-result and delta classifications expose no additional text (`governor/README.md`, DOSSIER §4.110–4.112).
- **Slot loss**: both the router and new workers must tolerate an absent `--slot-save-path`. The governor creates a missing private path at enabled startup, enable and save; status and restore do not create it. `README.txt` is a warning, never a slot. Recreating the directory cannot recover deleted conversations. `POST /a3i/slots/save` counts retained files, not attempts. Test with `lab/b6_loss.py` only in its disposable directory, never against the installed cache.
- **Pace patch** (`patch/ggml-vulkan-pace.patch`, adds `ggml/src/ggml-vulkan/ggml-vulkan-pace.cpp`): a node is heavy if `1e-6 * flops > budget_us`; heavy dispatches are cut along the workgroup grid with `vkCmdDispatchBase`, each part submitted, waited, then followed by the gap. Dispatch cost is learned by EMA. Small ("FINE") nodes go two per submission, unwaited. `HEAVY_GRAPHS` paces only graphs containing a heavy node, so prefill is paced and decode is not. Attention (`ggml_vk_pace_dispatch_rounds`) is cut in whole rounds, the workgroups of its pipeline the GPU runs at a time (64 on the M1 Max), with nothing learned by shape; `ggml_vk_pace_probe_round` measures the round once for a pipeline, on the same workgroups run again (DOSSIER §4.29, §4.30).
- **Low-priority patch**: `GGML_VK_QUEUE_PRIORITY_LOW=1` requests `VK_KHR_global_priority` LOW. Only matters with kernel compute preemption enabled.
- **Tiles patch** (`patch/ggml-vulkan-honeykrisp-tiles.patch`): on the Honeykrisp driver the medium matmul warptile is 8 warps of 16×32 instead of 4 of 32×32 (DOSSIER §4.18). No switch. Other shapes are tried with `lab/tiles.py` on `build-stock` (`lab/perop/tiles-env.patch`), not in the shipped patch. An untried shape goes through `tiles.py test` before it is timed, one variable at a time: one that the shader does not support held the GPU for 13 minutes on the desktop in use, and killing it cost 1,147 GPU halts (DOSSIER §4.25).
- **Kernel requirement**: compute preemption needs boot arg `asahi.debug_flags=281474976710656` (bit 48, DOSSIER §4.9). The number is shared with other driver debug bits (bit 18, `…972800`, logs the GPU firmware's statistics; `~/asahi-max-kbuild/gpu-telemetry`), so everything tests the bit and nothing the text: `a3i-llama.service` has `ExecCondition=systemd/a3i-preempt`, `install.sh` has the same reading in `debug_flags()` and writes the flags found with the bit added, the lab has `lab_config.preempts()`. Change them together; never write the argument over another value.

## Key Directories

| Path | Purpose |
|---|---|
| `governor/` | Rust crate `a3i-governor` (edition 2024, `Cargo.lock` committed). One file: `src/main.rs`, plus `src/dashboard.html` (served at `/a3i/dashboard`, and by `lab/console.py` for lab runs) and `src/chat.html` built in with `include_str!` and served at `/a3i/chat`. |
|`patch/`|`ggml-vulkan-pace.patch` (first), `ggml-vulkan-low-priority.patch`, `ggml-vulkan-honeykrisp-tiles.patch`, `llama-server-cache.patch`, `ggml-cpu-arm.patch` (last). Target llama.cpp `b13019`.|
|`systemd/`|`a3i-llama.service`, `a3i-governor.service`, `a3i-update.timer` + `a3i-update.service` (`install.sh --auto`); hardcode `%h/a3i`.|
|`lab/pace/`|Changes to the pace patch that have not shipped, as patches on top of the release stack in `patch/`; none at present. Built from `build-src` in `build-a3i-clang` into `lab/llama-pace-dev/bin/` (both gitignored), which `bench.py tune` takes with `lib=llama-pace-dev`; `build-src` goes back to the shipped patches after a build (`lab/README.md` "Build").|
|`lab/`|Python gate scripts, C/Vulkan probes, `macos/` (`frames.swift`, the macOS frame counter; `burn.swift` and `gpufreq.swift`, the Metal twin of `vkprobe load` and the GPU's clock from IOReport; `corpus.txt`, gate 2's frozen prompt corpus, and `corpus-long.txt` for the context ladder), `results/` (JSON + logs; subdirs are superseded runs, except `air/`: the MacBook Air's, from `air.py`, `parity/`: the M1 Max under Asahi and macOS, from `parity.py`, `metal/`: its second macOS boot, from `metal.py`, and `voxel/`: the engine's request log of the macOS agent runs, DOSSIER §4.54).|
| Gitignored build dirs | `build-src/` (llama.cpp source), `build-a3i/` (cmake), `deps/prefix` (SPIRV-Headers), `lab/llama-paced/bin/` (patched `llama-server`), `governor/target/`, `build-metal/`, `build-mvk-src/` and `build-mvk/` (macOS: b13019 on Metal, and its Vulkan backend with `tiles-env.patch`), `src/` (personal Ollama experiments — not part of the project). |

## Development Commands

```sh
# Full install / rebuild (dnf deps, kernel arg prompt, clone, patch, build, enable units)
./install.sh --check          # dry run; --help lists --no-deps --no-kernel --no-build --no-services --llama-ref --llama-src -y
./uninstall.sh --check

# Governor
cd governor && cargo build --release        # → governor/target/release/a3i-governor
./target/release/a3i-governor --ctl "$XDG_RUNTIME_DIR/a3i-pace" [--budget-us 8000 --gap-us 0 --idle-s 10 --idle-budget-us 16000]

# Patched llama-server (what install.sh does)
git clone --depth 1 --branch b13019 https://github.com/ggml-org/llama.cpp build-src
(cd build-src && for p in ggml-vulkan-{pace,low-priority,honeykrisp-tiles} llama-server-cache ggml-cpu-arm; do patch -p1 -N < ../patch/$p.patch; done)
cmake -S build-src -B build-a3i -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++ \
  -DGGML_VULKAN=ON -DGGML_OPENMP=ON -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON \
  -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF
cmake --build build-a3i --target llama-server   # then rsync bin/ → lab/llama-paced/bin/

# Services
systemctl --user restart a3i-llama a3i-governor
journalctl --user -u a3i-governor -f

# Lab probes (from lab/)
glslc burn.comp -o burn.spv                 # round.comp is built by run.py round
gcc -O2 -o cpuprobe cpuprobe.c
gcc -O2 -Iproto -o vkprobe vkprobe.c wlvsync.c proto/xdg-shell-protocol.c proto/presentation-time-protocol.c \
    -lvulkan -lwayland-client -lpthread -lm

# Static checks (no project-defined lint; use these)
bash -n install.sh uninstall.sh systemd/a3i-presets systemd/a3i-slot-cache systemd/a3i-preempt; shellcheck install.sh uninstall.sh systemd/a3i-presets systemd/a3i-slot-cache systemd/a3i-preempt
cd governor && cargo check && cargo clippy
systemd-analyze --user verify systemd/*.service
```

Note: README "Build" mirrors `install.sh`; change both together. `patch/README.md` "Build" records the original lab build (copy of `~/.unsloth/llama.cpp`, commit `2b6867f`, `deps/prefix`, `test-backend-ops`).

## Code Conventions & Common Patterns

**Rust (governor)**
- No clap: hand-rolled argv parser in `Config::from_args()`; invalid args print `USAGE` and exit 2. New option → `USAGE`, parser, validation, `governor/README.md` Options table, root README "Configure".
- Errors: `BoxError` or `String` via `format!("{path}: {e}")`, lowercase, no trailing period. Top level prints `a3i-governor: {e}`.
- Logging: `eprintln!` through `Governor::log` only (elapsed-seconds prefix `[{:9.3}]`); no log crate.
- Control file is reopened per access (`create`, mode 0600, `set_len(176)`, `read_exact_at`/`write_all_at`); no long-lived mmap in the governor.
- Single-threaded async; shared state via `Arc` + atomics, no mutexes. Wayland socket driven through `AsyncFd` on the same thread.
- `//!` module doc and `///` item docs in rationale prose; inline format args; any `unsafe` needs a `SAFETY:` comment.

**C++ (patch)**: statics prefixed `vk_pace_`, exported `ggml_vk_pace_*`, flags `#define VK_PACE_*`, env knobs `GGML_VK_PACE_*`. Patches are generated against llama.cpp `b13019`; regenerate the `.patch` file rather than hand-editing hunks, and keep it applying with `patch -p1` in the stated order.

**Shell (`install.sh`, `uninstall.sh`)**: `#!/usr/bin/env bash`, `set -euo pipefail`, 4-space indent, `case` option parsing, helpers `say`/`warn`/`die`/`step`/`have`/`ask`/`sudo_run` (all prefix `a3i:`), `${arr[@]+"${arr[@]}"}` for `set -u`. Must stay idempotent (`mkdir -p`, `ln -sfn`, `rsync --delete`, `patch -N` with reverse dry-run check). Every option also has an `A3I_*` env override; state goes to `.a3i-install.env`.

**`install.sh` is also the updater.** It only moves a checkout forward along origin's `main` (`stays()`): another branch, local changes or commits origin's `main` lacks are built as they are and never moved. After it moves the checkout to a new revision it re-executes that revision's `install.sh` (`A3I_REEXEC` = the revision handed to, `A3I_OLD_HEAD`), so a change ships by being on `main`: unit changes arrive through the linked units, a changed patch resets and re-patches `build-src` (only the script's own clone), a changed cmake line changes `build-a3i/.a3i-recipe` and forces a fresh build, and the services are restarted. A change that needs a one-time migration of an existing installation goes into `install.sh` as an idempotent step.

**Releases.** Agents work on a branch (`git switch -c <topic>`), never on `main`. A merge into `main` is the release: there are no tags. `install.sh` installs origin's `main`, and `a3i-update.timer` runs `install.sh --auto` after login and daily, which moves every installation with auto-update on to it. `--auto` never asks or runs sudo: a release that needs packages or the kernel argument puts the checkout back and writes `needs-permission` to `~/.local/state/a3i/update`, which the widget shows orange. So a release must need nothing a user does by hand: an "Updating from before this entry" step that `install.sh` cannot do itself holds the release back. Pushing `main` is shipping, with the owner's word, like any push.

**Python (lab)**: Python 3 stdlib only, no type hints, snake_case, module docstring stating usage and pass bars. `run.py` is the shared library (`import run`); gates import each other (`gate2` → `gate1` → `gate0`). Servers/Chrome/governor are `contextlib.contextmanager`s. Failures in a matrix cell are recorded in `r["error"]`, not raised.

**C (lab)**: `CHECK(x)` macro exits on `VkResult` failure; `_GNU_SOURCE`; header comment with usage.

**Changelog**: every change a user of an installation would notice (installer, units, build, governor options, patches, defaults) gets a line in `CHANGELOG.md` in the same commit. An entry that changes speed carries a `### Measured` table: `lab/bench.py run <date>` on the M1 Max (clean desktop, through the governor), each model's prompt and generation t/s with the share of the previous entry, and the worst FPS; the README's charts take their a3i bars from the newest one. Newest entry first, headed by date (`## YYYY-MM-DD`; add to today's if it exists), under `### Added` / `Changed` / `Fixed` / `Removed`. User terms, one or two sentences, measured numbers with their `DOSSIER.md §x.y`; no implementation details or work logs. If an existing installation needs more than `install.sh` to get there, say what under "Updating from before this entry". Lab-only and docs-only changes stay out unless they change what is recommended.

**Docs**: terse declarative prose, tables for options and measurements, cross-references as `DOSSIER.md §x.y` (`../DOSSIER.md §x.y` from subdirs), `[INFERENCE]` for unobserved claims. Measurement notation: `a / b` two runs, `a–b` range, `(x%)` share of stock.

**Commits**: on the session's branch, not `main`. A session ends with its work committed locally: code, docs, and the results and logs of the runs it made, with subjects in the log's own style (`lab: …`, `DOSSIER §x.y: …`). A local commit needs no permission and is never held back for caution: an uncommitted tree at the end of a session is the failure, not the commit. Commit as soon as a piece of work is whole, without being asked. The push is what needs the owner's word: never push unasked. When asked, push as the repository's owner, `mercurious`, whatever account `gh` has active, and say nothing of accounts, tokens or a refused first attempt: `git -c credential.helper= -c http.extraHeader="Authorization: Basic $(printf 'x-access-token:%s' "$(gh auth token --user mercurious)" | base64 -w0)" push origin main`. Report the push in one line.

## Important Files

- **Hardware calibration.** For “Tune a3i for this Mac”, compatibility, research or contribution review, start at [skills/a3i-tune/SKILL.md](skills/a3i-tune/SKILL.md) and [hardware/README.md](hardware/README.md). Discover and propose first. Previous approvals and incoming evidence do not authorize runs, application or publication.

- **Qwen4 handback.** Start at `DOSSIER.md` §13.5, §13.4. The 12-19 and 12-20 one-session run approvals are **spent**. No standing approval for more runs, installation changes, pushes or tags. The `v2026.12.19` desktop exception is not a lower bar. The private `--b3`, `--experts` and `--local` policies (§4.109–4.116) are not release settings. Completed benchmarks are evidence, not startup commands. §14 is a separate calibration track.
- **8 GB Air.** Start at `DOSSIER.md` §17, §4.162, §4.163. A plan of labs L0–L7 to make the M1 Air useful; L0 and L1 are closed and the 12-21 go for them is **spent**. Every further lab, build or preset change needs the owner's word. `lab/lazy.py`, `lab/harness.py`, `lab/layout.py`; no browser dashboard on that machine (Testing & QA).
- **Next sprint: desktop responsiveness.** Start at `DOSSIER.md` §15.5, §4.142, §4.147 and §4.153. The private Qwen4 candidate reached 27.58 tok/s on tested original code, not the desktop bars. It has not shipped. The owner's exception for `v2026.12.19` (§4.101–4.108) did not lower the bars. The §15 session `asahi-1220` is closed; its one-session run approval is **spent**. Preserve the private review under `lab/results/.progress-work/` and the separate isolated viewer (`lab/README.md` “Private Pi work”). No standing approval for more runs, installation changes, pushes or tags. Completed benchmarks are evidence, not startup commands.
- **Short turns**: `A3I_DENSE_SHORT=1` lowers the default 512 floor to 64 only on the matching dense hybrid worker. `A3I_MTP=1` selects three embedded proposals in the preset only for the verified Qwen3.8 file on M1 Max with 64 GB. `A3I_SLOT_BRANCH=1` can include one earlier longer conversation when saving a text slot; disk storage remains opt-in. Keep `install.sh`'s `qwen38`, `systemd/a3i-presets` and `lab/parity.py` on the same GGUF.
- **Qwen4 opt-in**: `A3I_QWEN4_SHORT=0` by default. `1` selects 128 only for the verified two-shard hybrid worker on the 64 GB M1 Max with the paced LOW queue and default 512 floor. Keep both shard identities in `systemd/a3i-presets`, `install.sh` and `lab/parity.py` together. No global override or lab flags in the unit. This option missed desktop (§4.110); the private cold check (§4.116) was a different policy.

- `governor/src/main.rs` — the whole governor (`Config`, `pattern()`, `ctl_*`, `Governor`, `idle_watch`, `forward`, `run`).
- `patch/README.md` — env knobs (`GGML_VK_PACE_CTL`, `_BUDGET_US`, `_GAP_US`, `_ALL`, `_HEAVY_GRAPHS`, `_TRACE_US`, `_ROUND_WGS`, `_PROBE_MIN_US`, `GGML_VK_QUEUE_PRIORITY_LOW`) and control-block table.
- `systemd/a3i-presets` — run by the unit before each start; writes `$XDG_RUNTIME_DIR/a3i-models.ini`, the router's preset file: `-ngl -1` for all, and `-ngl 0 -b 4096 -ub 4096 -t <performance cores less two> -tb <half of the performance cores>` for each model under `~/models` of `A3I_HYBRID_MIN_GB` GiB or more (hybrid, DOSSIER §4.16, §4.28; `HYBRID` in `lab/bench.py` mirrors it).
- `systemd/a3i-slot-cache GB` — the governor's slot cache (DOSSIER §4.52): writes `a3i-governor.service.d/a3i-slot-cache.conf` (`A3I_SLOT_CACHE_GB`; 0 removes it) and sets the running governor through `POST /a3i/slots/limit`. The panel widget's switch and `install.sh --slot-cache` (`--write-only`) run it.
- `systemd/a3i-llama.service` — router mode: `--models-dir %h/models --models-preset %t/a3i-models.ini --models-max 1 --parallel 1 --flash-attn on --port 8080`, pace env vars, `GGML_OP_OFFLOAD_MIN_BATCH=512`, `A3I_HYBRID_MIN_GB=12`. No `-ngl` or `-c` on the command line: either would overrule the model preset. `A3I_CTX=65536` in the unit sets the `[*]` preset; `install.sh` writes `~/.config/systemd/user/a3i-llama.service.d/a3i-context.conf` (32768 under 28 GB RAM, 16384 under 12 GB, plus `HK_SYSMEM` = ¾ of RAM: Honeykrisp caps a process's GPU allocations at a half-of-RAM heap), `uninstall.sh` removes it.
- `systemd/a3i-governor.service` — passes `--ctl %t/a3i-pace --slot-dir %C/a3i/slots --slot-cache-gb ${A3I_SLOT_CACHE_GB}` (0, off, unless `a3i-slot-cache.conf`); otherwise defaults apply. `a3i-llama.service` has the same `--slot-save-path` and asks the governor to save on stop (`ExecStop`).
- `install.sh` / `uninstall.sh` — canonical build and install path.
- `DOSSIER.md` — design rationale; §4 measurements, §8 gate plan, §9 recommended setup, §10 unknowns, §11 the plan from Metal to Vulkan: what the second macOS boot answered (§4.20–§4.23) and the Asahi work left; §12 the delivery plan, B1–B5 (B5, §12.7: the dashboard the governor serves at `/a3i/dashboard`, `governor/src/dashboard.html`, with a widget button last), which begins with B2 as a driver A/B: the shipped numbers are Mesa 26.2.8's, and since 12-16 the setup has read slower and under its frame bar (§4.48); the A/B found the server's Vulkan driver is not the cause (§4.49); it was the terminal the runs were started from, drawing working animations at 60 frames a second (§4.50), and B2 is closed: with them still the bench reads 96–98% of 12-14's prompt at 65,536, with the frame rate at depth left open (93 FPS on gemma at 32,000 tokens, §4.51). A lab run is started from a terminal with Reduce Motion on (`reduce_motion: "on"` in Tern's settings), and a slow row is first put against the GPU mailbox's interrupt rate (`lab/results/tern/a3i-damage.sh`).
- `lab/README.md` — instruments, run log, Results table.

## Runtime/Tooling Preferences

- Fedora Asahi on aarch64 with the Honeykrisp Vulkan driver; `install.sh` refuses other machines. Packages via `dnf`.
- Rust stable new enough for edition 2024; deps: hyper 1, hyper-util, http-body-util, tokio (`current_thread`), wayland-client 0.31, wayland-protocols 0.32 (`staging`). Don't add heavy crates (clap, log, serde) to a single-file proxy without reason.
- Governor needs `WAYLAND_DISPLAY` for idle detection; without it, idle detection is off.
- Ports: 8080 llama-server, 8088 governor; lab uses 18733 (server), 18734 (gate0 page), 18735 (governor).
- Repo assumed at `~/a3i`; models in `~/models`.

## Testing & QA

- **Do not over-test.** Before a run, ask whether the effect could exceed the run's own noise (1–7% between rounds). If it cannot, bound it with a direct reading instead (the process's CPU time, a counter, the code path) and say so; never A/B a confound to rule it out. The owner has called this out repeatedly (12-18).
- **No run without the dashboard.** Every bench or gate run is made with the dashboard open in Tern (`http://127.0.0.1:8088/a3i/dashboard`, or `lab/console.py`'s page), and the governor serving it stays up: never close the page or swap the governor for a binary without it to take a measurement. A comparison that would need that is not run (the owner, 12-18). **Not on the 8 GB Air:** a browser there costs more memory than the run has. Open `python3 lab/progress.py dash` in a second terminal before the run instead and tell the owner it is up (the owner, 12-21).
- **Isolate a governor build.** The installed unit runs `governor/target/release/a3i-governor` in this checkout. Use `cargo build --release --locked --manifest-path governor/Cargo.toml --target-dir deps/b7/gov-continuity` and point `BENCH_GOVERNOR` at the absolute private binary. `lab/b7-server --continuity` builds the current stack in isolation. Never run experimental inputs on the owner's loaded conversation, or benchmark in competition with its worker.
- **No unit tests, CI, or lint config.** QA is hardware gates on the real desktop: es2gears FPS (worst window) under load, with token throughput relative to stock. Nothing is mocked; gates need a Wayland session, `es2gears_wayland`, `google-chrome`, `ffmpeg`, models in `~/models`, the stock `~/.unsloth/llama.cpp/build/bin/llama-server`, and the patched build.
- **The machine is a daily-driver laptop and is in use while most runs are made. That is the test, not a disturbance.** a3i exists so the computer stays usable with a model running behind it; a run with the owner working beside it is data about that, and what it shows (speed lost, frames lost) is a finding to design for. Never ask the owner to stop using the machine, and never discard a run because the desktop was busy. Record what was at work beside the server (`bench.py` writes `other_cpu_cores`, the idle power and the FPS into every row) and say so where the number is quoted. A quiet desktop is one condition among others: the one a `CHANGELOG.md` table is compared across entries on, so say which a row had.
- **Battery or AC, warm or cool, what else is open: conditions, not faults.** This is tuning for a laptop as it is used. A run is taken on the power the machine is on, said in one line with the result (`machine.power`, the GPU's clock where it is read), and that is the end of it. Never ask the owner to plug in, never stop or restart a run for it, and never repeat one to take the confound out: a repeat for a condition is a new run and needs the owner's word like any other, asked once and plainly, not started. The same holds for every other confound a careful benchmark would chase (thermal state, another app's memory, a model left loaded in another engine): record it, do not spend the owner's time removing it. The owner's time at the machine is the scarce thing; a row with a known condition beside it is worth more than a cleaner row that took five times as long. What the owner asks for (a progress bar, a result, a push) comes before what the method would like.
- Gates (`cd lab`):
  - `python3 gate0.py [smoke|dose]` — synthetic 2 ms jobs vs Chrome; pass: min FPS ≥105, duty ≥0.5.
  - `python3 gate1.py [small|mid]` (`sweep|nodes|gap0 <m>`) — stock vs paced; pass: prefill ≥60% stock at ≥105 FPS, decode ≥85% at ≥110 FPS.
  - `python3 gate2.py [small|mid]` (`split|speed`) — governor; pass: prefill ≥90% of paced at ≥105 FPS, decode ≥90% of unpaced at ≥110 FPS.
  - `python3 idle.py budget|yield` — no verdict; `yield` needs write access to `/dev/uinput`.
  - `python3 run.py synthetic|vsync|gaps|clients|infer <m>|ollama <model>|round`. `round` is `vkprobe round` over local sizes and shared memory: the workgroups of a shader the GPU runs at a time; no stand-in, about a minute.
  - `python3 parity.py [small|mid|qwen4] | table` — the same models under Asahi and macOS; no verdict.
  - `python3 bench.py run <label> | installed <label> | tune <model> <variant>… | clock | depth | table` — the parity request against the shipped setup (`SETUP`, `BUDGET_US`, `CTX` mirror `systemd/`; change together), and against variants of it; no verdict. `run` has three blocks: clean, beside a scrolling Chrome, and `installed`, the request through the installed units themselves (governor on 8088, router), which `run` starts and leaves as it found them; `installed` is that block alone. `BENCH_ICD=<ICD file>` gives the bench's servers, never the session, another Vulkan driver (DOSSIER §12.2). Every result says what it ran on: `machine` (the driver by `vulkaninfo` and by `rpm`, the boot's age, suspends and GPU halts from `run.boot_state`, the paced backend's hash), `server_libs` (the libraries the server had loaded, by hash), `boot` in each request. Boot age is never taken from `uptime`: it counts from the clock the machine booted with (DOSSIER §4.48). `clock` is `metal.py clock` under Asahi, with the machine's power (`run.Power`, `macsmc_hwmon`) for the GPU's clock; `depth` is `metal.py depth`'s ladder on the shipped setup. `BENCH_BLOCKS=clean,load` gives a `tune` a block with two cores taken from the server. Results in `lab/results/bench/`.
  - `python3 tiles.py <name>[:ENV=v …] | test <name>[:ENV=v …] | table` — matmul ops of the parity prompt graphs under other tile settings, and attention under other shapes with `TILES_OPS=FLASH_ATTN_EXT` (`build-stock` with `perop/tiles-env.patch`: `GGML_VK_WT_*`, `GGML_VK_FA_*`); seconds to minutes per setting. `test` checks a setting against the CPU backend before it is timed.
  - `python3 perop.py [depth] [small|mid|qwen4] | table` — every op of the parity graphs alone on the GPU backend, and attention with a longer cache; under macOS `PEROP_BACKEND=mvk|kk` takes the Vulkan backend on MoltenVK or KosmicKrisp (`build-mvk`), for `tiles.py` too.
  - `python3 progress.py [once | text [full] | dash]` — the run in flight from any terminal: a bar with the requests done and the one being read (from `results/.progress.json`, which `gate1.server`, `bench.py` and `metal.py` keep, and the server's log), or each request's prompt and answer as text. `dash` is a panel for a terminal beside the run: the bar, a row a request, frames, the GPU, memory and swap, notes. A run started in a terminal draws the bar itself. Written under macOS on 12-18; the bar's own drawing and `text` have not yet been watched through a run. `progress.py note <text>` puts a line in the console's notes.
  - `python3 console.py` — the same run in a browser at http://127.0.0.1:18737/ (the owner's console), on the governor's dashboard page (`governor/src/dashboard.html`, which computes the insights for both): run card, speed cards with a curve per prompt size, frames, GPU clock, a row a request, insights, notes, and the texts as they stream. It reads only what `progress` keeps (`results/.progress-events.jsonl`: requests, timings, frame windows, `gpufreq`, `run.Power`). Start it before a run the owner is to watch, and tell the owner it is up; a run is not started for the owner's evaluation until they say go.
  - `python3 metal.py clock | ablate | depth | mvk | run <file> <model> <variant>…` — macOS only: the parity request against the Metal, MoltenVK and KosmicKrisp servers, with `macos/frames` and the GPU's performance states (`macos/gpufreq`) beside it; no verdict. Results in `lab/results/metal/`. A second Vulkan driver installed under macOS changes the loader's first device, so the driver is always named (`perop.ICD`).
- Results: `lab/results/<name>.json` (`indent=1`, top level `{"models": …, "verdict": {"pass","bars","cases"}}`) plus `*.log`. Every new measurement goes into `lab/README.md` (Runs/Results) and the matching `DOSSIER.md` §4.x / §8; update §9 if the recommended setup changes.
- A change to how the pacer cuts a dispatch: `test-backend-ops test -o <op>` with `GGML_VK_PACE_BUDGET_US=50 GGML_VK_PACE_ALL=1` first (for attention with `GGML_VK_PACE_PROBE_MIN_US=0` too, and with `GGML_VK_PACE_ROUND_WGS=6` and `=100`), then a prompt of a minute with `GGML_VK_PACE_TRACE_US` read before any long run. Write a budget of 0 into the control file before stopping a server that has run away (DOSSIER §4.29).
- For code changes without hardware: `cargo check`/`clippy`, `bash -n`/`shellcheck`, `install.sh --check`. State clearly that hardware gates were not run.

## Rejected Approaches (don't re-propose without new evidence)

For the pacer's cut of attention (§4.29, §4.30): carrying a dispatch's number of parts over from one shape to the next; parts of fewer workgroups than the GPU runs at a time (64 on the M1 Max) or of a number that is not a multiple of it; steering the size of a part by a threshold on the whole dispatch's time; a round taken from the GPU's name or from another shader (it depends on the shader's shared memory a workgroup); measuring it on parts taken one after another along the dispatch, or in whole columns.

Knob-only tuning (`GGML_VK_MAX_NODES_PER_SUBMIT`, `GGML_VK_SERIALIZE_SUBMISSIONS`, `-ub`; §4.4); the GPU's operating point (a prompt and a token already draw the top clock's power, §4.24); `--cpu-moe`, alone, with `--moe-cache-mib` or with large batches on the GPU, in place of the hybrid setup, and Metal's 64×32 matmul block on Honeykrisp (§4.25); the large or small matmul tile on Honeykrisp, other warp counts than eight, `GGML_VK_DISABLE_INTEGER_DOT_PRODUCT`/`STREAM_K`/`FA_*` switches, `--no-host`, a larger `-ub` for models on the GPU, `-tb` equal to `-t` for hybrid models (§4.18); `SCHED_IDLE` on CPU (§4.3); LOW queue without preemption (§4.5); pacing decode / every node (§4.8–4.9); gaps without preemption for large prefill; `DRM_IOCTL_WAIT_VBLANK` (EOPNOTSUPP on `apple-drm`); governor polling `/slots` (replaced by `HEAVY_GRAPHS`); idle budget 0 (input waits up to 7 s, §4.13); Ollama Vulkan on arm64; a ground-up engine.
