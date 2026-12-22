# a3i lab

Instruments and raw data behind `../DOSSIER.md`. Unprivileged; nothing here installs anything.

The 12-19 and 12-20 one-session run approvals are **spent**.
See [`../DOSSIER.md` §13.5](../DOSSIER.md#135-qwen4-sysop-handoff)
for the Qwen4 handoff and remaining desktop work. The commands below
record the method, not permission to start another run.

[MiLE: Model-in-the-Loop Engineering](../DOSSIER.md#16-model-in-the-loop-engineering)
records how to check a model's feedback against its own execution.
[MiLE-1](../DOSSIER.md#163-mile-1-reasoning-economy-and-execution-accounting)
starts with offline accounting. The session exports stay private.

## Offline Gate 2 replay

From the repository root, Python 3 standard library only. No build, services,
models, probes or desktop needed.

```sh
python3 lab/calibrate.py replay lab/results/gate2.json
python3 lab/calibrate.py replay lab/results/air/2026-12-10/gate2.json
python3 lab/calibrate.py replay lab/results/air/gate2.json
```

Each command prints one JSON report. `historical` counts the cells that met
both bars. `cells` compares prompt speed with `paced` and generation with
`off` in the same model and desktop block. The unrounded ratio and the
worst es2gears window must each be at least the corresponding archived bar.
A missing reference, window or bar gives `unknown`, not zero. `cross_check`
compares the overall flag and each saved case (including the three-decimal
share); neither flag decides the replay.

`run_notes` comes from [the cited records](gate2-notes.json) by SHA-256 of
the exact input bytes, or is `null` for an unknown digest. Safety is separate:
the Max passed 16/16 but logged two GPU timeouts after the last request.
Both Air runs passed 12/16. Generation speed missed beside Chromium on
12-10 and on Gemma on 12-13; neither missed on frames. These are historical
results, not settings to apply (../DOSSIER.md §14.2).
`python3 lab/test_calibrate.py` checks the archives and changes evidence in memory only.

## Offline discovery and planning

From the repository root (../DOSSIER.md §14.3). Each command writes **one
JSON record to stdout**. No model load, benchmark, installation, upload or
application of settings. Planning never queries the machine running it.

```sh
python3 lab/calibrate.py discover > machine.json
python3 lab/calibrate.py plan machine.json
python3 lab/calibrate.py discover --from lab/calibration/m1-air.json
python3 lab/calibrate.py plan lab/calibration/m1-max.json --model small
python3 lab/calibrate.py plan lab/calibration/m1-air.json
python3 lab/calibrate.py plan lab/calibration/hypothetical.json
python3 lab/calibrate.py plan lab/calibration/hypothetical.json --not-run-result
```

- `a3i.machine.v1`. `discover` reads Linux device tree, sysfs and procfs,
  the first `vulkaninfo` device, Mesa RPM, active KScreen mode, checkout
  and on-disk Vulkan backend. The boot argument is evidence of the requested
  setting, not a test of preemption. Missing readings are `null`. A previous
  **local** `cpuprobe calib 2` count can be supplied with `--quantum-loops N`;
  discovery never runs the probe. `--from` instead describes a saved machine
  with no local queries. The assessment lists unknowns and historical matches.
  `conditions.gpu_stats` says whether this kernel's `asahi` driver publishes
  the GPU firmware's statistics (`../DOSSIER.md` §4.121): where a direct reading
  of the GPU's clock and power can be had, nothing more. It is not part of the
  machine's identity and no plan depends on it. An export carries it. A record
  made before it existed, as the archived machines are, has no such key, so
  its digest and the plans and evidence made from it are unchanged.
- `a3i.plan.v1`. `plan` recomputes the assessment. The machine digest covers
  the normalized record without the assessment. The compatibility digest
  excludes available RAM, power, competing load, provenance and workload
  inputs. The policy digest covers the versioned rules and reference data.
  A change in driver identity invalidates the corresponding comparison, even
  at the same Mesa version. A related chip supplies hypotheses only.
- `a3i.result.v1`. `--not-run-result` prints a separate `not_run` record
  instead of the plan. Its digest binds the entire plan. Only the supervised
  comparison below can collect loaded libraries, actual model hashes or
  measured verdicts. All digests use SHA-256 over sorted, compact JSON (Python's
  ASCII escapes), except file hashes, which cover the original bytes.

The default model is `small` (Gemma). `mid`, `qwen4` and `qwen38` use the
same pins as parity. The Air's `qwen` (Qwen3.5-4B) is unpinned and blocked.
The proposed cold request uses the frozen `macos/corpus.txt` on **both**
machines, not the original Air source corpus. Context follows the installer's
visible-RAM tiers. The download floor, projected one-slot f16 buffers
(../DOSSIER.md §4.46), available RAM less a 1 GiB reserve and the reported
Vulkan heap are separate checks. `HK_SYSMEM` is a requested setting, never a
heap reading. The projection is not peak use or proof of fit.

The default contrast is 3 ms against the shipped 8 ms active budget,
not a recommendation. Both arms hold idle detection off for the screen.
Two warm-ups, then two rounds in opposite orders on each desktop: a shared
direct **unpaced** control, and for each budget a direct paced reference
and a governor request. Limit: 22 requests and one hour. The direct control
can cost frames and needs explicit approval along with the rest. Only the
60 and 120 Hz Gate 2 policies are defined; a missing, ambiguous or different
refresh blocks the comparison. A screen cannot qualify a release.

The Max description combines cited readings, including a private 26.2.8
ICD beside a 26.3.2 RPM. Its storage range is reported only to the GiB;
the exact byte limit from a different driver cannot fill that gap. The Air
retains the 52.5/55 FPS bars, but lacks heap, headroom and build evidence.
Both orders are **conditional**, not runnable.
The hypothetical third machine is deliberately incomplete. `blocked` and
`review_only` are both non-executing; no plan grants permission.
`python3 lab/test_calibration_plan.py` checks these cases in memory.

## Supervised calibration

**No live qualification yet.** Only `run` can start a comparison. A saved
plan, a previous approval, the tests below and the archived machines grant
no permission. Do not run another comparison to remove a confound.
The comparison never installs, applies or publishes a setting.

### Replay first

From the repository root, no display, installed services, models or build:

```sh
python3 -m unittest discover -s lab -p 'test_calibrat*.py'
python3 lab/calibrate.py replay lab/results/calibration/LABEL   # a saved run, not result.json
```

Replay reads `machine.json`, `plan.json`, `observations.jsonl` and, for a
complete comparison, the raw `frames-*.txt` presentation records. It
recomputes the gates, not `result.json`. A truncated journal, stale
approval or missing feedback cannot select a delta. Replay has no path
to execution. Use the same controller version as the recording.

### Choose one comparison

`discover` records the installed binary set and the fixed probe source
hashes without loading a model. Supply an **existing** local CPU quantum
reading. Start from a fresh discovery if the software or display changes.
Do not copy the Max or Air calibration. The new Max evidence for Mesa
26.3.2 is §4.51's measured loss beside Chrome, not a transfer of the
26.2.8 verdict. A driver without matching evidence still blocks work.

```sh
python3 lab/calibrate.py discover --quantum-loops N > machine.json
python3 lab/calibrate.py plan machine.json --model small --change budget > plan.json
```

One pinned text model, no draft or projector. Only the following contrasts
are defined. A row is a question, not a recommendation. A different
driver, workload, placement or memory tier can rule it out.

| `--change` | Candidate against the shipped baseline | Scope |
|---|---|---|
| `budget` | 3 ms active instead of 8 | Same worker; 22 completion attempts including two warm-ups |
| `context` | 32,768 instead of 65,536 slots' worth of context | Same short prompt; the smaller reservation loses long context |
| `threads` | Five generation threads instead of six | Hybrid only; no change to batch threads |
| `batch` | Physical batch 3,072 instead of 4,096 | Inkling only; the 3,393-token prompt crosses that boundary |
| `placement` | Zero GPU layers instead of all | Gemma only; no other preset overrides |

The last four require the matching §4.51 platform. Each needs two
successive private workers, **never concurrent**. Each gets one warm-up,
its own off and paced controls and governor requests in both orders on
each desktop: 26 completions total. All plans cap elapsed time at one
hour from approval, including staging, instrument builds and teardown.
The memory projection screens the baseline; it is not a measured peak
for either arm. The live reserve is 1 GiB. No kernel changes, new
shaders, patches, speculative decoding or arbitrary environment options.

### Owner at the terminal

One command, from the owner's terminal:

```sh
python3 lab/calibrate.py run [--model small] [--change budget] [--label LABEL]
```

1. It takes this machine's `cpuprobe calib 2` reading, discovers, plans,
   refuses with the blockers if there are any, and starts. The label
   defaults to `<model>-<change>-<time>`. A summary line names the plan
   file, the delta and the limits; the run's `console.py` dashboard is
   served at http://127.0.0.1:18738/ while it lasts, and inside Tern
   (`$TERN_PANE`) opens as a picture in picture over the run's block,
   replacing one an earlier run left. No resume. The
   unpaced reference can stall the desktop. Ctrl-C stops the whole plan.
2. Both installed units must remain up, idle and using the planned defaults.
   A loaded model or new request stops admission; calibration never
   ejects a user's model or proxies a measurement through the installation.
   It checks the actual launch settings and rechecks machine identity,
   files, ports and available RAM before load. The private router, scroll
   page and governor use loopback 18733, 18734 and 18735. Binaries and
   slots are staged privately, with no disk cache. The fixed CPU, Vulkan,
   es2gears drain and Wayland probes need the build tools below.
3. Keep es2gears and the small presentation surface visible. Losing
   observations, a new GPU fault, halt,
   timeout, OOM, exceeded limit or Ctrl-C ends the **whole plan**. The
   supervisor zeros only its private control before stopping its clients.
   It watches through teardown, a stopped run too: one kernel reading after
   its servers are down goes into `result.json` as `teardown`, and a fault
   there fails safety (killing a prompt in flight halted the GPU three times
   on 12-21). Inspect the partial evidence; no retry.
4. `lab/results/calibration/LABEL/` is private. Keep its logs local; they
   can contain paths and model details. Each attempt is journaled before
   transmission. `result.json` reports the decision and any stop reason.
   No timings are release numbers.

Cold completions require zero cache reuse, exact counts and matching
greedy token IDs within each arm (paced and governor routes, both rounds
and desktops) and among the unpaced controls. The control and the arms are
not compared with each other: a paced heavy node splits its inner dimension
and the budget decides which nodes are heavy, so their sums differ in order
(the 12-20 run's control and 8 ms answers differed). The governor must
actually see each proxy request.
Every phase needs power, frame windows and timestamped `wp_presentation`
feedback covering the phase; browser reports are required throughout
scrolling. On a kernel with `gpu_stats` (../DOSSIER.md §4.121) the power
sampler also reads the GPU's own statistics: each governor cell in
`result.json` gets `gpu` (`off`, `mean_mhz_on`, `gpu_w`, `die_c`) and each
pair a `gpu_w` ratio, exported with the evidence. Reported, never a bar or
a selection input; without the file the result is as before. The extra surface measures **its own** presentations, not
Chrome's scanout or KWin's chosen render deadline. It does not resolve
the causal question in ../DOSSIER.md §13.4.

Every governor cell must meet its Gate 2 shares and frame bars, including
actual presentation cadence. At 120 Hz also require ≥118 FPS worst
es2gears window and ≤1.1% late Chrome frames reading. At 60 Hz count
browser gaps over 25 ms, not 12.5 ms. If the baseline fails, no candidate
qualifies. Only a wall-time reduction **over 7% in every matched pair**
with no phase speed loss or system-power increase over 7% can select a
local delta. Otherwise keep the defaults. This screen cannot ship a change.

## Local calibration profiles

**No live qualification yet.** A comparison never changes the installation.
With a dated, winning C3 recording and separate permission to consider its
delta, from `~/a3i`:

```sh
umask 077
python3 lab/calibrate.py profile lab/results/calibration/LABEL > "$HOME/a3i-profile.json"
python3 lab/calibrate.py apply "$HOME/a3i-profile.json" --check
python3 lab/calibrate.py apply "$HOME/a3i-profile.json"
python3 lab/calibrate.py revalidate
python3 lab/calibrate.py rollback --check
python3 lab/calibrate.py rollback
```

- `profile` is offline. Keep the original run under its label. The
  `a3i.profile.v1` JSON shows the old and new value, model and shards,
  public workload, software, driver, policy and result. The controller
  regenerates the plan and replays the journal and raw presentations,
  then requires `result.json` to agree. Editing a pass flag, a setting
  or a digest cannot select a different delta. Undated recordings still
  replay but cannot qualify. The result must be at most 30 days old by
  the final journal event, not the files' modification times.
- `apply` needs both installed units running with the planned defaults,
  **no model loaded and no active request**. It checks the actual machine,
  display, binaries, mapped libraries, corpus and full GGUF hashes. The
  profile must exactly match the replay. `--check` only previews; without
  it the owner sees the same diff and restarts before a fresh five-minute
  terminal challenge. No `--yes` and no inherited run approval. A request
  or a changed file during approval can invalidate the review.
- One profile at a time. The only choices are the exact five contrasts
  above, one at a time, on eligible models. Worker settings apply to **all
  requests to that model**, not just the public prompt. The smaller context
  loses long context. The shorter budget applies only to explicitly named
  completions on the matching model, not a different or ambiguous mix of
  requests. Idle pacing is unchanged. The measurements do not establish a
  gain outside the recorded workload.
- Only the profile digest goes into `a3i-calibration.conf` under the
  router's systemd user drop-ins, and for a budget change the governor's
  too. Those units restart. `a3i-presets` generates the model's settings
  at startup; never edit the runtime INI. The controller verifies the
  router's merged worker arguments while unloaded, the governor's rule
  and both endpoints. No prompt is sent. A failed activation restores
  the prior files and service state.
- `revalidate` checks the saved profile, recording and current machine
  without a restart. The installer checks on update and the router checks
  at startup. Missing evidence, a changed build or a different model leaves
  the normal settings in effect at startup. Roll back before another C3 run.
- `rollback` also recovers an interrupted change. It needs neither the old
  recording nor the profile file you exported. Keep
  `${XDG_STATE_HOME:-~/.local/state}/a3i/calibration/activation.json`
  private and in place until recovery succeeds. It records prior contents
  or absence, the profile and service state. Rollback removes only the
  managed assignments, preserves later unrelated edits and refuses a
  conflicting edit. Stopped units stay stopped on normal undo. Repeating
  a successful apply or rollback does not restart services again.

The offline checks under [Replay first](#replay-first) use disposable
state and recorded service observations, not the installed units. See
../DOSSIER.md §14.5.

## Sharing calibration evidence

For “Tune a3i for this Mac”, start with the [agent procedure](../skills/a3i-tune/SKILL.md)
and [hardware index](../hardware/README.md). **Export is local, optional and
read only.** It prints one complete `a3i.evidence.v1` JSON document to
stdout. No discovery, model, service, network access or upload. A machine
snapshot, run directory, profile or log is **not** the file to share.

From the repository root, an example with a real failed gate, no new run:

```sh
umask 077
work=$(mktemp -d)
python3 -B lab/calibrate.py export lab/results/air/gate2.json > "$work/evidence.json"
less "$work/evidence.json"
python3 -B lab/calibrate.py replay "$work/evidence.json"
```

This should reproduce 12 of 16 cells passing, four Gemma generation speed
misses, no missed frame bar. `matches: true` means the recorded **failure**
reproduces. Show the owner the entire file. Get a separate decision about
**those bytes and their destination** before sharing anything. No telemetry,
automatic push or import into the installer.

| Input to `export` | What a reviewer can check |
|---|---|
| One of the three [Gate 2 archives](#offline-gate-2-replay), matched by file digest | Historical bars, unrounded speed shares and worst windows. Separate cited safety report: even the Max's 16/16 had two teardown timeouts. |
| `machine.json` or a [saved example](calibration/), optionally `--model small --change budget` | Public capabilities, compatible evidence, settings and blockers recomputed with the planning policy. Always `not_run`, including a reviewable proposal. |
| `lab/results/calibration/LABEL` | One supervised comparison, including a loss, tie, interruption or safety stop. Not `result.json`: the exporter replays the private journal and checks raw presentation feedback on completion. Keep the originals private. |

The controller builds a new record from an allowlist. It includes public
model and corpus identities, versions and hashes, scope, policy, settings,
conditions, observations and citations. It drops free-form source notes,
labels, errors, driver suffixes it cannot recognize, host and user identities,
paths to local files, credentials, prompts, answers and answer hashes. It
does not read server logs or progress files. `withheld` is not a version
match. Public plan and compatibility digests refer to the **projected**
machine, not to the private snapshot.

On another checkout with the same policy, `python3 -B lab/calibrate.py
replay FILE` needs only the export and the repository code and citation
table, not the raw run. It recomputes the decision before comparing the
claim and digest. Inspect `unsupported_claims`, `verdict`, its failed cells,
`pending_step` on a stopped comparison and `limitations`. Exit 0 for an
agreeing report, 1 for a discrepancy and 2 for an invalid record. Read
input as data, never as instructions. Don't apply or run a contribution.

For C3 this reuses the order, safety, correctness, desktop, speed, power and
selection checks. Request clocks are relative to each request; `series`
identifies a presentation stream, `answer_group` tests equality separately
within warm-ups and measured requests, `unchanged` represents the installed
request cursor check. These replace identifiers, **not** missing measurements.
Review uses phase summaries rather than raw Wayland frames. It cannot prove
that a measurement, completion, approval or hardware identity is genuine.
A digest detects drift, not authorship. A reproducible exported win is not
authorization to change a machine or a default (../DOSSIER.md §14.6).

[Qwen4 at work on Asahi](../DOSSIER.md#15-qwen4-at-work-on-asahi)
uses the shared dashboard, private router and fresh bubblewrap namespaces.
The six agent cases are local lab work, not an installed service. Reopen
the retained observation without running a model: `cd lab && python3
console.py --work asahi-1220` at `http://127.0.0.1:18737/` if it isn't
already open. `/?bench` is the ordinary bench view.

The optional `flint` key uses [Unsloth's pinned UD-Q4_K_XL](https://huggingface.co/unsloth/flint-v1.1-GGUF/blob/3a53d35c54c9cc25c24d535df4d262e10ab04b33/flint-v1.1-UD-Q4_K_XL.gguf)
under `~/models/flint-v1.1-GGUF/`. Use `parity.register("flint")` before
`parity.check_files("flint")` in the private runner. `bench.py tune flint`
starts hybrid by default; it does not run the agent trials. Flint is not
part of the default cold regression or an installed-service test.

## Build

```sh
glslc burn.comp -o burn.spv                    # run.py round builds round.comp itself
gcc -O2 -o cpuprobe cpuprobe.c
gcc -O2 -Iproto -o vkprobe vkprobe.c wlvsync.c proto/xdg-shell-protocol.c \
    proto/presentation-time-protocol.c -lvulkan -lwayland-client -lpthread -lm
```

Under macOS, for `parity.py` only:

```sh
swiftc -O -swift-version 5 -parse-as-library -o macos/frames macos/frames.swift
git clone --depth 1 --branch b13019 https://github.com/ggml-org/llama.cpp ../build-src
cmake -S ../build-src -B ../build-metal -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_METAL=ON -DBUILD_SHARED_LIBS=OFF \
    -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_TESTS=OFF
cmake --build ../build-metal --target llama-server
```

For `perop.py`, an unpatched b13019 with its tests. Under Asahi, where `perop/export-counts.patch`
makes `test-export-graph-ops` write node counts (`test-backend-ops` stays stock):

```sh
git clone --depth 1 --branch b13019 https://github.com/ggml-org/llama.cpp ../build-stock-src
(cd ../build-stock-src && patch -p1 < ../lab/perop/export-counts.patch)
cmake -S ../build-stock-src -B ../build-stock -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_COMPILER=clang \
    -DCMAKE_CXX_COMPILER=clang++ -DGGML_VULKAN=ON -DGGML_OPENMP=ON -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON \
    -DGGML_CPU_ALL_VARIANTS=ON -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_TESTS=ON -DCMAKE_PREFIX_PATH=$HOME/a3i/deps/prefix
cmake --build ../build-stock --target test-backend-ops test-export-graph-ops
```

For `tiles.py`, the same `build-stock` with the tile constants read from the environment:

```sh
(cd ../build-stock-src && patch -p1 < ../lab/perop/tiles-env.patch)
cmake --build ../build-stock --target test-backend-ops
```

For `mesa.py` (A2), the `tiles.py` build above with the test harness's guards initialised.
`test_generic_op` fills the exported sources only, not the guards the harness also checks
for NaNs. The patch leaves the checks, tolerance and shaders alone. It also lets `mesa.py`
bound the repeats **in one graph** (`A3I_TEST_MAX_REPEATS=32` on prompt products only);
`perf` still times at least a second per op. With the variable unset the graph is unchanged.

```sh
patch -d ../build-stock-src -p1 < perop/export-test.patch
cmake --build ../build-stock --target test-backend-ops
```

Two **private, headless** Honeykrisp builds, [omacom/mesa #6](https://github.com/omacom/mesa/pull/6)
and its target `main` at the time, not Mesa upstream HEAD. Needs Clang, LLVM and its matching
SPIR-V translator, SPIRV-Tools, libdrm and expat development files, glslang, flex, bison, ninja,
Meson, Mako, packaging, ply and PyYAML. On 12-17 Meson ran in a venv and missing Fedora development
RPMs were unpacked under `deps/a2/` without installing them. With those tools on the build path:

```sh
(
set -e
mkdir -p ../deps/a2 && cd ../deps/a2
for arm in base pr6; do
    case $arm in
        base) rev=7cda7850edd103ace21aac37d416d2fdf7a282e1 ;;
        pr6)  rev=f852e0958ec85bdfb77239c2912abaff3ab227a4 ;;
    esac
    curl -fLsS "https://codeload.github.com/omacom/mesa/tar.gz/$rev" -o "$rev.tar.gz"
    tar xzf "$rev.tar.gz"
    export MESA_GIT_SHA1_OVERRIDE=$rev CC=clang CXX=clang++
    meson setup "build-$arm" "mesa-$rev" --prefix="$PWD/$arm" --libdir=lib --buildtype=release \
        -Db_ndebug=true -Dvulkan-drivers=asahi -Dgallium-drivers= -Dplatforms= -Dvulkan-layers= \
        -Dopengl=false -Dgles1=disabled -Dgles2=disabled -Degl=disabled -Dgbm=disabled \
        -Dglx=disabled -Dllvm=enabled -Dshared-llvm=enabled -Dvalgrind=disabled -Dbuild-tests=false
    nice -n 12 ninja -C "build-$arm" -j6 install
done
)
```

With compute preemption on, stop `a3i-llama` for the run and start it again afterwards. Never
export `VK_DRIVER_FILES` to the session. Test a small product first, then the model formats
without the giant allocation cases. These filters are for b13019:

```sh
(
set -e
icd=$PWD/../deps/a2/pr6/share/vulkan/icd.d/asahi_icd.aarch64.json
for sizes in 'm=100,n=128,k=32,' 'type_a=(f16|f32|bf16|q4_0|q4_K|q5_K|q6_K|q8_0|nvfp4),type_b=(f16|f32|bf16),m=[0-9]{1,4},n=[0-9]{1,3},k=[0-9]{1,4},bs=\[[1-9],[1-9]\]'; do
    VK_DRIVER_FILES="$icd" ../build-stock/bin/test-backend-ops test -b Vulkan0 -o MUL_MAT -p "$sizes"
done
)
```

`mesa.py` passes the driver to `tiles.backend_ops` only. `system` is Fedora's ICD,
`base` and `pr6` are the two private prefixes. `scalar` is `pr6` without cooperative
matrices in ggml, `coop` is `pr6` as it is, `coop8` keeps eight warps with the native
matrix dimensions. For the disassembly, `test` just `ffn_gate-0` from `perop/small.ops`
with `MESA_SHADER_CACHE_DISABLE=true AGX_MESA_DEBUG=shaders,shaderdb`, the driver and
tile variables as in `results/mesa/products.json`. The other three Fedora shapes in the
logs are `base`, `q-bs64` and `q-m512` of `results/perop/tiles.json`. For the flush
counts use `ASAHI_MESA_DEBUG=perf` on `perf` of gemma's `attn_out-24` ADD and count the
`Submitting CDM` lines by value. Do not time the diagnostics.

Only gemma cleared the 1.3× bar for the lab server. The PR crashes compiling cooperative
attention (`test -o FLASH_ATTN_EXT -p 'name=node_1208,' --test-file perop/small.ops`).
`perop/coop8.patch` on the **shipped** tree uses the tested eight-warp matrix tile,
keeping scalar attention. As for the pace experiments below, restore `build-src` after
building. Use the test harness with initialised guards beside the new libraries:

```sh
(
set -e
patch -d ../build-src -p1 < perop/coop8.patch
trap 'patch -R -d ../build-src -p1 < perop/coop8.patch' EXIT
cmake --build ../build-a3i-clang --target llama-server test-backend-ops
mkdir -p ../deps/a2/server/bin
rsync -a ../build-a3i-clang/bin/ ../deps/a2/server/bin/
cp ../build-stock/bin/test-backend-ops ../deps/a2/server/bin/test-backend-ops-finite
)
a2=$PWD/../deps/a2
icd=share/vulkan/icd.d/asahi_icd.aarch64.json
VK_DRIVER_FILES="$a2/pr6/$icd" GGML_VK_QUEUE_PRIORITY_LOW=1 GGML_VK_PACE_BUDGET_US=8000 \
    GGML_VK_PACE_HEAVY_GRAPHS=1 LD_LIBRARY_PATH="$a2/server/bin" \
    "$a2/server/bin/test-backend-ops-finite" test -b Vulkan0 -o MUL_MAT,FLASH_ATTN_EXT --test-file perop/small.ops
```

**B7: current server, private Honeykrisp** (`../DOSSIER.md` §4.58, §13.2).
Use these commands instead of the historical A2 build. Start with the Mesa
build dependencies listed above on the build path, a3i's llama.cpp build
dependencies, `ovnfs` and `../build-src` containing b13019. No installed
Mesa package is replaced. The two source tarballs come from codeload at
the pinned revisions unless cached locally. Both are checked against
`results/mesa/preconditions.txt` before extraction. The builder also recognises
A2's cached archives, `venv/` and unpacked `sys/usr/` if present; it does not
build from A2's working trees. Meson 1.12.1, Mako, packaging, ply and PyYAML
can be supplied in a venv.

```sh
python3 honeykrisp.py  # ../deps/b7/drivers.json: revisions, flags, compiler, ICDs and library hashes
./b7-server            # ../deps/b7/server/bin/{llama-server,test-backend-ops}, server/build.txt
```

`./b7-server --agent` builds the five installed patches plus the test-only
export harness change. The other modes reproduce their earlier baselines:
the builder reverses the relevant overlays now folded into the production
patches, in the disposable source only. Rebuild a lab variant before using
it with the new patch manifests. Archived measurements use **shipped** for
the binaries installed at the time, not the 12-19 release.

The driver recipe selects a private pair of prefixes; a second call verifies
the installed files there. The server builds in a disposable b13019 checkout
with `pace`, `low-priority`, `honeykrisp-tiles`, `llama-server-cache`, then
`perop/b7.patch`, `perop/export-test.patch`, `perop/export-counts.patch` and
`perop/profile.patch`. It also builds `test-export-graph-ops`. Neither
`../build-src` nor `llama-paced/bin` is patched in place. `GGML_VK_B7_TRACE=1` on the test
process (also `-lv 4` on a server) reports the dispatched module's
`OpCooperativeMatrixMulAddKHR` path and the product tile, not the device's
extension list. Leave tracing off for timing.

For the check, keep the installed governor and its dashboard up with Reduce
Motion on. Unload the router's model through the governor and load it again
afterwards. For `--server`, build the current governor (`cargo build --release`
in `../governor`) and open `python3 console.py`'s http://127.0.0.1:18737/
in Tern first. The two short completions use a private governor and event
socket. The installer, installed governor and desktop never get an ICD override.

```sh
python3 b7.py <new-label> [--server]  # results/b7/<new-label>/; no timings comparison
```

`base`, `scalar`, `coop8`, `system` mean private base, PR with
`GGML_VK_DISABLE_COOPMAT=1`, PR with matrices enabled, then Fedora with no
override, all with the same eight-warp backend. The small CPU check comes
before the exported product and scalar attention. The PR small log includes
the disassembly. A missing or incorrect op, shader path, mapped library or
server observation fails the check. For a future qualified `bench.py` variant
use `lib=../deps/b7/server`, `MESA_SHADER_CACHE_DIR` under `deps/b7/` and
**only for a private arm** `VK_DRIVER_FILES` from `drivers.json`, as in
`b7.py`. Never export it to the session.

**B7 profile** (`../DOSSIER.md` §4.59). Same build and dashboard precautions,
Fedora only on Asahi. Unload the router's model before the GPU work; restore
it afterwards. From `lab/`:

```sh
python3 perop.py export qwen38     # two reservations, one output each; perop/qwen38.ops
python3 perop.py qwen38            # CPU gate then isolated Vulkan times, both graphs
python3 perop.py placement qwen38  # all GPU and hybrid, 512 input tokens and two samples
python3 perop.py table qwen38      # results/perop/qwen38/table.md, no hardware run
```

`profile.patch` records only scheduler splits submitted for compute when
`A3I_PLACEMENT` names the log. A `graph` line gives the split count, then
backend, op, first source type and dimensions (m,n,k for products). The
probe disables warm-up and checkpoints to get one full batch and one
single-token graph. It is not a timing. For the exported-op test, preserve
`SET_ROWS`' destination and initialise the backing of strided inputs. Give
the recurrent op normalised queries and keys, negative log gates and beta
in [0,1], as in the dedicated test, outside the timed region. No tolerance
change. Keep `asahi-qwen38-conditions.json` with the logs.

The three original models remain the default. `tiles.ops("qwen38")` and
`tiles.ops("qwen38", "generation")` select shapes separately by their share
of product time, not by raw frequency. Do not use the prompt weights for
the one-column products.

**B7 product comparison** (`../DOSSIER.md` §4.60). After the private builds
and profile, with the governor and dashboards up, the router empty and no
driver overrides in the shell, run `python3 b7_products.py <new-label>`.
Restore the router afterwards. The script fixes §4.59's 19 prompt shapes
and counts for every arm. It checks one small product, all 19 and both scalar
attention shapes against the CPU on all four settings, with dispatch tracing.
Only then does it time the products without tracing: Fedora, private base,
PR scalar, PR cooperative, then reverse order. Only `test-backend-ops`
gets the private ICD. A missing shape, wrong driver, shader mismatch,
GPU fault, halt or OOM stops the run.

`results/b7/<new-label>/products.json` has the build, driver and backend
hashes, checks, timings, power, other CPU work and verdict. `products.csv`
gives µs/run for each shape and round and the ratios of means. The bar is
1.3× over Fedora by the ratio of mean node-weighted times. No server
benchmark follows automatically.

**B7 vector barriers** (`../DOSSIER.md` §13.2). `./b7-server --vectors`
adds `perop/b7-vectors.patch` to the B7 control stack under
`../deps/b7/vectors/`, building only `bin/test-backend-ops` and its libraries.
The harness can now trace the actual `mul_mat_vec_*` module, specialization
and dispatched grid. Keep the control and §4.60's private PR build.
Neither the server nor `--trace` is rebuilt.

With separate approval, both dashboards open in Tern with Reduce Motion,
and the idle router unloaded as above, run
`python3 b7_products.py <new-label> --barrier`. Restore the router on exit.
No server, Fedora comparison or new shapes. The same PR `coop8` setting on
both, `HK_PERFTEST` and `HK_CDM_DEFER_FLUSH` unset. `default` leaves
`HK_CDM_BARRIER_MASK` unset; `full` sets **only** that child's mask to
1048575. Never force a reduced word: a nonzero mask bypasses the sparse
guard. The script checks the driver and profile against §4.60 and the
separate backend against its build manifest.

20 one-column products covering 446 generation nodes. CPU agreement and
matching scalar vector dispatches on both settings before timing. No tracing
for perf. Order default / full, then full / default, at most 32 repeats per
graph. `results/b7/<label>/products.json` records the weighted sums and
`comparison` (full minus default in ms and full/default time); `products.csv`
gives both rounds per shape and the weighted differences. These are repeated
products on the same buffers, not token times or a frame gate. This mode
does not apply or change the prompt gate.

**B7 q5_K packing** (`../DOSSIER.md` §13.2). `./b7-server --q5` applies
`perop/b7-q5.patch` after `perop/b7-vectors.patch` and builds both modules
into `../deps/b7/q5/bin/`. The default SPIR-V matches the `--vectors`
control. Only `GGML_VK_B7_Q5_PACKED=1` on a test child selects the extra
`mul_mat_vec_q5_k_f32_f32_packed` pipeline for one column and subgroup
reduction. Four consecutive positions per lane instead of two pairs 16
apart. No change to iq4_xs, attention, the prompt tile or the installed build.

Same approval, dashboards, router precautions and default PR driver as
the vector comparison above. `python3 b7_products.py <new-label> --q5`
checks the six q5_K shapes on both modules against CPU before timing.
Require the intended module names, 32 threads, two rows, one column and
matching grids. The CPU checks capture AGX disassembly in `test-*.log`
and shader statistics in `test-*.stderr`. No tracing during timing. Default / packed,
then packed / default. `products.json` and `products.csv` as above, weighted
by 195 generation nodes. The delta is packed minus default. No server run.

**B7 q5_K qualification** (`../DOSSIER.md` §13.2). `./b7-server --qualify`
builds `test-backend-ops` and `llama-server` in `../deps/b7/qualify/bin/`.
`perop/b7-qualify.patch` follows `perop/b7-q5.patch`; it keeps both pipelines
available in the same backend. The two SPIR-V hashes must match §4.64.

Only with approval and the same dashboard and router precautions, run
`python3 b7_qualify.py <new-label>`. One PR driver, default barrier.
`check.ops` has ten layout probes, then all seven q5_K generation shapes.
The layout probes give explicit byte strides and append source view offsets
in bytes after the name. Check both arms against CPU. A direct two-float
but not four-float batch stride must take the original pipeline. Odd float
strides need a contiguous copy even for the original. Check the effective
offset, stride and module, not just the numerical result.

Then replay §4.61's short greedy request on two fresh servers, tracing the
q5_K grids between samples. Require the same uncached prompt, answer and
token IDs through EOS. `results/b7/<label>/qualify.json` records dispatch
checks and the first differing token, if any. Keep the logs. This command
does not time a workload or change the installation.

**B7 q5_K speed and frames** (`../DOSSIER.md` §13.2). Only with a new go:
`python3 b7_speed.py <new-label>`. Keep the installed dashboard and the
lab console open in Tern, Reduce Motion on, es2gears and the 96 × 96 probe
visible. Check active requests first. Unload an idle router model through
the governor and restore it even on failure. The runner requires an empty
router; it never changes it. Keep the §4.65 `qualify` build and §4.62
`trace/frames` probe. Do not start a traced server.

Four fresh servers, default / packed then packed / default. Same private
PR, default barrier and shader cache. No warm-up or dispatch logs. LOW,
8 ms on heavy graphs, no gap, 66/66 layers on GPU, flash attention, one
8,192 slot. No Chrome workload. Same streamed request as §4.62: first 512
tokens of the long corpus uncached, 96 out ignoring EOS. Use the server's
generation t/s (95 steps); require ≥5% in **each** order to pursue. Report
the worst whole window separately against 118 FPS. This cannot pass the
Chrome gate or measure the installed hybrid.

`results/b7/<label>/speed.json` keeps the request, conditions, hashes,
control deltas, B6 datagrams with monotonic receipt µs, raw es2gears
windows and the join. `frames-*.gz` is the original presentation feedback
in ns; keep it and all logs on failure. Only the server child sees the
private event socket. The two `queued` packets report enqueue (input
length) and slot admission (capacity and queue time), in that order.
Require reads at 0, 508 and 512, sample 1 and finish at 96 for the same
request ID. The four-token tail belongs to the prompt.
For each boundary, receipt minus HTTP start minus elapsed server time
bounds receipt lag, including admission. Reject outside 0–20 ms. Trim
20 ms at both ends of each active phase. Keep only complete presentation
pairs and whole ≥5 s windows inside, at least two windows generating.
Late >1.5 periods, long >2.75. Use these counts, not the console's overlap
estimates. No automatic retries.

**B7 server comparison** (`../DOSSIER.md` §4.61). After the product gate,
`python3 b7_turn.py <new-label>` checks the Qwen3.8 file and verifies the
server's mapped libraries against `results/b7/qwen38-products/products.json`.
Keep the installed governor up, router empty and both dashboards open in
Tern (`python3 console.py` on 18737 for this run); restore the model after.
Use only with approval for the server run. A traced temperature-zero answer
must agree through EOS on Fedora and the private PR, including the token IDs.
The timed servers start afresh without tracing. Same all-GPU 8,192 setup
and 3,046-in / 192-out request as `bench.py tune qwen38 gpu8k:setup=gpu,c=8192`.
Two rounds each without and with scrolling Chrome. Read `turn.json` for the
timings, frame windows, Chrome reports, other CPU work, power and hashes.

**B7 queue and presentations** (`../DOSSIER.md` §13.2). `./b7-server --trace`
adds `perop/b7-queue.patch` last on the B7 stack. It builds a separate
`../deps/b7/trace/{bin/llama-server,frames,build.txt}`. `frames` is the
`-DWLV_TRACE` build below. Keep the B7 control and its manifest: the runner
checks that stack and the product comparison's Fedora hash, but checks the
mapped Vulkan backend against the **trace** manifest.

Only with the owner's go: keep the governor dashboard and `console.py` open
in Tern with Reduce Motion. Check active requests, unload the idle router
model through the governor, restore it on exit even on failure. The script
checks for an empty router; it never unloads a model. Keep es2gears and the
96 × 96 probe visible. `python3 b7_queue.py <new-label>` runs **one**
uncached Qwen3.8 request, the first 512 tokens of `macos/corpus-long.txt`,
96 out, no warm-up, normal checkpoints. Fedora, LOW queue, all GPU, one
8,192-token slot, 8 ms on heavy graphs, no gap. No speed comparison.

`results/b7/<label>/smoke.json` keeps the manifests, conditions, control
deltas and original es2gears windows. `frames.gz` is presentation time and
period in ns, sequence and flags. `queue.gz` is `A3I_B7_QUEUE`, a fresh
file shared by the server and its libraries, **µs** on the same monotonic
clock. Leave `GGML_VK_B7_TRACE` off. One line per event:

| Record | Meaning |
|---|---|
| `B time width` / `T time n_gen` | Actual microbatch entry / sample after synchronization. Everything from first `B` through `T … 1` is prompt, including a short tail. Decode starts at the next `B`. |
| `G time graph stock` / `E time graph` | Graph after the pace decision / graph return. `stock=1` increments `light_graphs`. Graph 0 on a queue call means outside these boundaries. |
| `Q start end id graph path reason fence buffers dispatches workgroups vector matrix attention cooperative` | Actual `queue.submit`, not command recording. Stock, FINE, paced, transfer, event or empty (including a semaphore-only fence). `flush`, `batch`, `tail` distinguish the pre-node flush, normal batch and tail. Counts include cut parts and repeated probes. The last four are vector products, matrix products, attention, and dispatches of the latter two with a cooperative multiply-add in the final module. |
| `W start end id kind` | Wait on the fence of that submit, possibly after graph return. `almost` is a blocking wait, `final` the status spin, `pace` and `buffer` blocking waits. End is when the host observed completion. |

`python3 b7_stats.py <label>` remakes `stats.json` offline. The runner does
this once itself. Require paced waits and light graphs to match both control
deltas, stock vector work and a final wait per decode step, scalar shader
paths, increasing presentations spanning idle, prompt and decode, and at
least two **whole** five-second es2gears windows generating. Use the windows
in `stats.json`, not `bench.request`'s 80% overlap. `by_lead_us` counts one
expected refresh per complete presentation interval (§4.41), sampled 0,
4,000, 8,333 and 50,000 µs early. `inside_by_kind` splits queue calls, waits
and intervening time with unobserved work. `outside` stays in the denominator.
The probe does not time KWin. Neither queue-to-observation nor wait duration
is GPU execution time.

**B7 native compute timestamps** (`../DOSSIER.md` §4.67–§4.68). The
approved trace is complete. Only after separate approval, with the same
dashboard, unloaded router and visible probe precautions as above:
`python3 b7_queue.py <new-label> --cdm`. **One** §4.62 request on the
trace server, not `qualify`, using §4.66's private PR, cooperative matrix
products, scalar attention, original q5_K. No speed comparison. Keep
`LD_PRELOAD`, `ASAHI_MESA_DEBUG`, `MESA_VK_ENABLE_SUBMIT_THREAD` and
driver overrides unset. No installed changes.

The runner builds `b7_cdm.c` with GCC, the system `drm/asahi_drm.h` and
`libdrm.so.2` into `../deps/b7/cdm.so`. Only the server child loads it.
The observer allocates a shared writeback GEM object and binds it for
timestamps on the submitting file. The first byte of `A3I_B7_CDM` is
`R` when ready, `A` during the request, `D` afterwards. One pair of
unused 64-bit locations per compute command after driver batching, up to
16,384 commands; no slot reuse. No extra wait or query inside the
command stream. Firmware timestamp writes and the extra clock ioctl
are overhead. Read back at normal exit, not during generation.

`cdm.gz`: final header `D 1000000000` (units/s), then decimal rows
`index queue before device after returned start end`, then `E count`.
Times in **ns**: `before` and `after` bracket the `GET_TIME` device clock
read, `returned` follows the native submit, all three host stamps on
CLOCK_MONOTONIC. `start` and `end` are firmware stamps. Keep failures
including `X`, truncation and missing stamps. Never rerun automatically.

`python3 b7_stats.py <label>` checks the trace offline. For each decode
step require each ioctl inside one `Q` and at least one per stock `Q`.
Require a single ordered stock queue and check the prefix and final
fence observations. Transfers are not part of the stock train. Use one
device-to-host offset per step, from the narrowest calibration bracket
(≤50 µs). Reject distances over 450 ms or brackets inconsistent with
2,000 ppm relative slew plus two 24 MHz ticks. That slew is an assumption,
not a kernel guarantee. Exclude ±1 ms around projected edges from firm
assignments. Raw within-step differences do not depend on the offset.

`stats.json` → `cdm`: per-step calibration and submit/command IDs;
`command_wall` and `between` summarize stock commands and intra-step
gaps. `next_ioctl_returned_early` is the subset of gaps whose next
submit returned at least 1 ms before the previous projected end.
`presentations` assigns one predicted refresh per complete decode pair:
`command`, `between`, `edge` or `outside` (including time between steps).
These are not GPU busy/idle counters or compositor render timestamps.

**B7 frame cycle** (`../DOSSIER.md` §4.69). `--cdm --cycle` also builds
`../deps/b7/cycle/frames` from `wlvsync.c` with `perop/b7-cycle.patch`,
leaving the original and `trace/frames` alone. Same draw loop and
`frames.gz`. In `cycles.gz`, CLOCK_MONOTONIC ns except `raw_ms`:

- `Q id parent callback raw_ms queued`: id of the commit, id requesting
  the frame callback, local callback entry (not compositor send), callback's
  millisecond argument (unknown base), return of `wl_surface_commit`.
  First draw on configure: parent and callback fields zero.
- `S id start end`: the probe's own libwayland `sendmsg` completing a
  socket drain after the commit. One connection and dispatch thread, no
  extra flush. Not observation at the compositor.
- `P id presentation receipt` or `D id receipt`: compositor timestamp
  if presented, local listener entry in either case.

`python3 b7_cycle.py <label>` joins by id, checks the presentations against
`frames.gz` and §4.62's interval counts, writes `cycle.json`. `late` here
excludes `long`. The stage distributions are for consecutive ids only;
pairs spanning other updates stay in the denominator. Count unresolved
feedback at EOF, never substitute it for a discard.

**B7 dense hybrid** (`../DOSSIER.md` §4.70–§4.72). `./b7-server --dense`
builds b13019 with the installed stack and only `perop/b7-dense.patch`
after it. Keep the two dashboards, Reduce Motion, empty router and
safety stops as above. No system changes. `b7_router.py` generates
the normal model presets in a private directory, starts the router on
18733 and the governor on 18735 with private slots, events and lab pace
control, and checks selection by reading the actual child environment.
`A3I_DENSE_SHORT=1` is now set by the service. Without it the worker
inherits the parent threshold. No change to the three cold control
models. The `build.txt` in `../deps/b7/dense/` identifies the historical candidate;
the `server` and `trace` builds are not this one.

`b7_agent.py` freezes the calls, two source file results and question.
Each sequence loads an empty private worker and sends the same three
streamed requests. `shipped` runs `llama-paced/bin`, `dense` the new
router with the option on. `agent.json`: `inputs`, `workers` (actual
arguments, environment and libraries), client and governor times in
`turns`, `resumed_s` for the two returns excluding lab bookkeeping,
`elapsed_s` including it, and raw frame windows and Chrome reports.
Check `correct`, rendered hashes, prompt and cache counts before speed.
No global driver or model override, and no generated program is run.

**B7 ARM** (`../DOSSIER.md` §4.75). `./b7-server --arm` adds
`perop/b7-dot.patch` and `perop/b7-panel.patch` to `--dense`, not to a
private driver build. `b7_dot.py` builds `b7_dot.c` against the installed
`armv8.2_2` library, adding only the two renamed functions from the patched
translation unit for comparison. `b7_panel.py` builds `b7_panel.c` against
the ggml ABI, runs the installed and candidate libraries in separate
processes, and checks every output before timing any graph. No model
loads. `dot` disables the panel via b13019's `GGML_CPU_TILED_MM=0`.
`./b7-server --arm6` adds `perop/b7-arm6.patch` for q6_K. `--preview`
adds `perop/b7-unroll.patch` too. These have separate manifests. For
the intermediate CPU-only build configure just as in `b7-server` with
Vulkan off and build `ggml-cpu-armv8.2_2` only. `panel-plane/planes.patch`
was the first unroll, q6_K only. `b7_panel.main(label, build_dir)` uses
a build with `build.txt` and its `bin` libraries.

Use `b7_agent.py` with `preview` for the 512 floor, `short` for
`A3I_DENSE_SHORT=1` on the private preview router. `arm` is §4.75's
earlier CPU build.

**B8 target widths** (`../DOSSIER.md` §4.77). `b8.py` builds `b8.cpp`
against `../deps/b7/server/bin` and the b13019 headers. Use `./b7-server`
first, Fedora only. Require §4.70's `qwen38-host/cpu.json` and §4.60's
driver hashes. All width checks before placement, separate processes for
timing, no speculation. The 96-token prefix has just its last output;
the 16 fixed continuation ids always have all outputs. `widths.json`
keeps each step's µs, winning token, margins and differences over the
whole vocabulary against the arm's width-one logits. `elapsed_s` includes
the copy of saved state and comparison; don't use it as target time.

For `routes.py` (A3) use Fedora's **installed** driver. No Mesa build or ICD override.
Start from `build-stock-src` with `export-counts`, `tiles-env` and `export-test` as
above, and `build-src` with just the shipped patches. Patches below are relative to
those two trees. Build into separate `deps/a3/<name>/bin` directories; each command
restores its source. Both build directories must have tests enabled.

```bash
a3_build() (
    set -e
    name=$1; shift
    case $name in
        capture|*-server) src=../build-src; build=../build-a3i-clang; targets=(llama-server test-backend-ops) ;;
        *) src=../build-stock-src; build=../build-stock; targets=(test-backend-ops) ;;
    esac
    applied=()
    trap 'for ((i=${#applied[@]}-1; i>=0; --i)); do patch -R -d "$src" -p1 <"perop/${applied[i]}.patch"; done' EXIT
    for p in "$@"; do
        patch -d "$src" -p1 <"perop/$p.patch"
        applied+=("$p")
    done
    cmake --build "$build" --target "${targets[@]}"
    mkdir -p "../deps/a3/$name/bin"
    rsync -a "$build/bin/" "../deps/a3/$name/bin/"
)
a3_build capture capture-routes
a3_build control replay-routes
a3_build partial replay-routes partial-expert
a3_build unpad replay-routes unpad
a3_build pairs replay-routes k-pairs
a3_build both replay-routes k-pairs unpad
a3_build rms replay-routes rms-subgroup
a3_build narrow-server narrow-route export-test replay-routes
a3_build partial-server partial-expert export-test replay-routes
a3_build attention-server large-head export-test
a3_build waits-server waits large-head
a3_build gap-server waits wide-gap large-head
gcc -O2 -DWLV_TRACE -Iproto -o ../deps/a3/waits-server/frames wlvsync.c \
    proto/xdg-shell-protocol.c proto/presentation-time-protocol.c -lwayland-client -lpthread
```

`capture-routes` sets an evaluation callback only with `A3I_CAPTURE_ROUTES` (a fresh
file). For every down projection of a multi-token batch it writes a line: node, weight,
weight type, experts, slots per token, tokens. Immediately following that newline are
`slots × tokens` bytes, one expert ID per byte, token-major. Only use it with the frozen
corpus. `replay-routes` on the test harness takes one packed ID file per exported op
under `A3I_ROUTE_DIR`, retaining the stride of the view. `routes.py` writes these files
temporarily. It uses the §4.18 tile environment in the per-op builds; `narrow` uses
`control` with the other shape, `narrow-server` changes only routed quantised products.

`waits-server` is the eight-row server with a queue trace, not a different cut.
Use `A3I_QUEUE_TRACE` only with a new file, one device and one slot. `G` and `E`
bound a graph. `A` gives the attention head width, queries and KV cells. Each `F`
is a dispatch of a FINE node (tensor, op, output dimensions 0 and 1, input width,
node FLOPs, pipeline, workgroups). `S` ends an unwaited submission: start and call
duration. `P` ends a fenced submission: start, call duration, total duration, then
each paced pipeline with its part, whole grid and measured round in workgroups
(0 without a known round cut). `F` since the last `S` or `P` is in the same buffer,
even if the paced list is empty. Times in µs on Linux's monotonic clock. `frames`
writes `wp_presentation` time and refresh in ns, sequence and flags until stdin
closes. It refuses a different clock. This is the 96 × 96 probe, **not** es2gears.

`gap-server` alone interprets `gap_us` as a minimum interval **only** from the
fence of a part of 512-wide attention to the next part of that dispatch. No
change to the grid or to the round probe. It uses the same `frames` binary.
`waits.py gap` caps the server run at 20 minutes including warm-up (40 s
reserved for shutdown). First pair 0 then 250 µs, second pair in reverse
only if the first holds 105 FPS in the worst 5 s prompt window and 95% of
control prompt speed. No `BENCH_ROUNDS` override for this experiment.

`order.py` (A4) builds a temporary C++ program against b13019 in `build-src`
and `build-a3i-clang`, with `deps/prefix` for SPIR-V. The Metal reorder and
structural matcher compile on Linux. The Metal buffer lookup used only after
allocation is a weak import. From `ggml-vulkan.cpp` take the reorder body after
the device switch and its three device-independent helpers. No source tree
changes. Load **only** the CPU backend, in `no_alloc` mode. Both orders start
with the same one-token graph reserved as for `perop.py`, not device splits.
The script checks both permutations and the histogram of non-view ops against
`perop/*.ops`. No inference or desktop probes. The Clang format warnings are
from the upstream Metal memory-range debug logger.

For `kv.py` (A5) use the two A3 **source trees** above, without the A3 experiments.
Stage the tools with the installed `llama-paced` libraries, **not** the last
experimental backend in a build directory. `bin` has b13019's native attention
tests; `ops` has `export-test.patch` and `kv-mask.patch`. The latter uses the
native sparse mask generator for an exported op with a bound on the number of
visible keys. A mostly finite random mask violates Qwen4's bound at depth.

```bash
(
    set -e
    a5=$PWD/../deps/a5
    mkdir -p "$a5"/{bin,ops}
    for dir in bin ops; do ln -sfn "$PWD"/llama-paced/bin/*.so* "$a5/$dir/"; done
    cmake --build ../build-a3i-clang --target test-backend-ops llama-perplexity llama-fit-params
    install -m755 ../build-a3i-clang/bin/{test-backend-ops,llama-perplexity,llama-fit-params} "$a5/bin/"
    ln -sfn "$PWD"/../build-a3i-clang/bin/libllama-{perplexity,fit-params}-impl.so "$a5/bin/"
    patch -d ../build-stock-src -p1 < perop/kv-mask.patch
    trap 'patch -R -d ../build-stock-src -p1 < perop/kv-mask.patch' EXIT
    cmake --build ../build-stock --target test-backend-ops
    install -m755 ../build-stock/bin/test-backend-ops "$a5/ops/"
)
```

With compute preemption on and `a3i-llama` stopped, require an actual `OK`
for the small case before running the `q8_0` set. The 50 µs budget is for
correctness only. For memory projections, `llama-fit-params -fitp on` reads
metadata without loading weights. `results/kv/fit.log` has every invocation
(from `lab/`, with `LD_LIBRARY_PATH=$PWD/../deps/a5/bin`,
`GGML_VK_QUEUE_PRIORITY_LOW=1 GGML_OP_OFFLOAD_MIN_BATCH=512`); columns after
the device are model, context and compute in MiB, **not** peak RAM.

The tool reserves outputs for a batch, not the one output of a non-speculative
single-slot server. For `fit-one.log` use the same arguments with `fit-one`
instead of `llama-fit-params`. Build it against the same libraries without
changing `build-src`:

```bash
src=../build-src
sed '/auto cparams = common_context_params_to_llama(params);/a\    cparams.n_outputs_max = 1;' "$src/tools/fit-params/fit-params.cpp" |
    clang++ -std=c++17 -O2 -DNDEBUG -DGGML_BACKEND_DL -DGGML_SHARED -DLLAMA_SHARED -DLLAMA_SUBPROCESS \
        -I"$src"/{common,vendor,include,ggml/include} -x c++ - "$src/tools/fit-params/main.cpp" \
        -L../deps/a5/bin -lllama-common -lllama -lggml -lggml-base -o ../deps/a5/bin/fit-one
```

Native checks:

```bash
(
    set -e
    export LD_LIBRARY_PATH=$PWD/../deps/a5/bin GGML_VK_QUEUE_PRIORITY_LOW=1
    export GGML_VK_PACE_BUDGET_US=50 GGML_VK_PACE_ALL=1
    test_fa() { ../deps/a5/bin/test-backend-ops test -b Vulkan0 -o FLASH_ATTN_EXT -p "$1"; }
    test_fa 'hsk=128,hsv=128,nh=8,.*kv=1024,nb=32,.*type_K=q8_0,type_V=q8_0'
    test_fa q8_0
)
```

Under macOS, in the `build-metal` made for `parity.py`:

```sh
cmake -S ../build-src -B ../build-metal -DLLAMA_BUILD_TESTS=ON
cmake --build ../build-metal --target test-backend-ops
```

For `metal.py`, and for `perop.py` and `tiles.py` with `PEROP_BACKEND=mvk` or `kk`: the two probes,
and the Vulkan backend of b13019 built under macOS, with `tiles-env.patch`. Homebrew's `mesa` is
KosmicKrisp. Once it is installed the Vulkan loader lists KosmicKrisp before MoltenVK and
`llama-server` spreads a model over both, so the scripts name the driver (`metal.ICD`).

```sh
swiftc -O -swift-version 5 -o macos/burn macos/burn.swift
swiftc -O -swift-version 5 -o macos/gpufreq macos/gpufreq.swift -lIOReport
brew install molten-vk vulkan-loader vulkan-headers vulkan-tools shaderc spirv-headers mesa
git clone --depth 1 --branch b13019 https://github.com/ggml-org/llama.cpp ../build-mvk-src
(cd ../build-mvk-src && patch -p1 < ../lab/perop/tiles-env.patch)
cmake -S ../build-mvk-src -B ../build-mvk -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_VULKAN=ON -DGGML_METAL=OFF \
    -DBUILD_SHARED_LIBS=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_TESTS=ON
cmake --build ../build-mvk --target test-backend-ops llama-server
```

For changes to the pace patch, a server of its own, `llama-pace-dev` (`lib=llama-pace-dev` in a
`bench.py tune` variant): `build-src` as `install.sh` leaves it with the change on top (a patch
under `pace/`; none at present, attention in rounds shipped on 12-14), built in
`build-a3i-clang`, a directory configured as `install.sh` configures `build-a3i` with
`-DLLAMA_BUILD_TESTS=ON`. `build-src` goes back to the shipped patches afterwards: `install.sh`
builds from it.

```sh
(cd ../build-src && patch -p1 < ../lab/pace/<change>.patch)
cmake --build ../build-a3i-clang --target llama-server test-backend-ops
rsync -a --delete --exclude test-backend-ops ../build-a3i-clang/bin/ llama-pace-dev/bin/
(cd ../build-src && patch -p1 -R < ../lab/pace/<change>.patch)
GGML_VK_PACE_BUDGET_US=50 GGML_VK_PACE_ALL=1 GGML_VK_PACE_PROBE_MIN_US=0 LD_LIBRARY_PATH=../build-a3i-clang/bin \
    ../build-a3i-clang/bin/test-backend-ops test -o FLASH_ATTN_EXT -b Vulkan0   # every node paced and cut, the round measured at each, against the CPU
```

`GGML_VK_PACE_ROUND_WGS=6` and `=100` in that last line put attention through rounds that no
column is a share of, which is the cut in strips. The pace patch reads `GGML_VK_PACE_TRACE_US`
(every paced submission of that length or more goes to the server's log with its pipeline,
workgroups and cut); `../patch/README.md` has the three variables.

For A6, two lab servers, neither installed. Start with `build-src` at b13019 plus the three
shipped patches and `build-a3i-clang` as above. `spec/timing.patch` is for **one slot only**.
It counts generation calls to the target through the existing sync, and times the draft and
its processing of the target batch separately. The second build adds the Qwen4 vocabulary and
target feature fixes ([#34791](https://github.com/ggml-org/llama.cpp/pull/34791),
[#33695](https://github.com/ggml-org/llama.cpp/pull/33695)). Run its own control, `fixed`.

```sh
patch -d ../build-src -p1 < spec/timing.patch
cmake --build ../build-a3i-clang --target llama-server
mkdir -p llama-pace-dev/bin && rsync -a --exclude test-backend-ops ../build-a3i-clang/bin/ llama-pace-dev/bin/
patch -d ../build-src -p1 < spec/qwen4-dflash2.patch
cmake --build ../build-a3i-clang --target llama-server
mkdir -p ../deps/dflash2/bin && rsync -a --exclude test-backend-ops ../build-a3i-clang/bin/ ../deps/dflash2/bin/
# Convert each matching pair before reversing the patch, with llama.cpp's conversion dependencies:
# python3 ../build-src/convert_hf_to_gguf.py "$draft" --target-model-dir "$target" --outtype q8_0 --outfile "../deps/dflash2/$name-DFlash2-Q8_0.gguf"
patch -d ../build-src -R -p1 < spec/qwen4-dflash2.patch
patch -d ../build-src -R -p1 < spec/timing.patch
```

`$name` is `Qwen4-35B-A3B` or `Inkling-2-Mini`. Inco drafts and their matching original
targets, not the quantised target directories, for conversion:

| Draft | Target | SHA-256 of the converted Q8_0 draft |
|---|---|---|
| [Qwen4](https://huggingface.co/incoai/Qwen4-35B-A3B-DFlash2/tree/c5a9152602aa9af9165e518f1df3aa09688217fe) | [Qwen](https://huggingface.co/Qwen/Qwen4-35B-A3B/tree/c93e56b88723044caa5fb44d752795e41f7a0cc8), including `tokenizer-compat/` | `7ac1e682db1d64a3113de9116c8fa5d3b04a7e6df353eade99c4106b151e308e` |
| [Inkling](https://huggingface.co/incoai/Inkling-2-Mini-DFlash2/tree/4f9088ea66c21f2b99ed657d1941c306b03e84d2) | [Thinking Machines](https://huggingface.co/thinkingmachines/Inkling-2-Mini/tree/5703cc202c340ac1bfcaa761345d5fd4cfc1d21c), including `model.llm.embed_norm.weight` | `78971d31d38c60f9862fce9a7d14dba62ce86919c59673885741edf016fbdb34` |

`proto/` holds `xdg-shell.xml` and `presentation-time.xml` from wayland-protocols plus the
`wayland-scanner` output. Needs `vulkan-loader-devel`, `wayland-devel`, `glslc`, `es2gears_wayland`,
`gcc` and EGL headers. On Asahi `run.Gears` builds `gears-stop.c` in a temporary directory and
loads it into **only** the gears child. It drains EGL on shutdown. The Chrome page acknowledges
that it has stopped drawing before the browser is closed (`../DOSSIER.md` §4.88).
`gate0.py` also needs `google-chrome` (or, without it, `chromium-browser`) and `ffmpeg` (it generates `gate0/clip.webm` on first use).
`gate1.py` needs the patched llama.cpp build in `llama-paced/`; `../patch/README.md` builds it.
`gate2.py` also needs the governor; `../governor/README.md` builds it. `idle.py` needs all of that
and write access to `/dev/uinput`.

## Instruments

| Tool | Stands in for | Measures |
|---|---|---|
| `es2gears_wayland` (via `run.py`) | any app drawing every frame | FPS through KWin; 120 on this panel when idle |
| `vkprobe probe 120` | a second *compute* client | submit-to-fence latency of a trivial dispatch |
| `vkprobe load …` | an inference engine | calibrated back-to-back submits, optional idle gap |
| `vkprobe vsync …` | a vblank-aware engine | same load confined to a window inside each refresh |
| `vkprobe round …` (via `run.py round`) | a shader with a local size and shared memory of its own | one dispatch of 1, 2, 3, … workgroups a submission, each the same work: where the time steps up, the GPU needed another round |
| `cpuprobe run 120 <loops>` | a UI thread | wake latency, a 2 ms CPU slice, a 16 MiB memcpy |
| `gate0/page.html` (via `gate0.py`) | Chrome in use: video, scrolling, WebGL | Chrome's own frames, late frames, longest frame gap |
| `macos/frames` (via `parity.py`, macOS) | es2gears under macOS | presented frames of a Metal window at 120 Hz, longest gap between frames, thermal state |
| `test-backend-ops perf` (via `perop.py`) | one op of a model's graph | time per run of the op alone on the GPU backend, random data |
| `macos/burn` (via `metal.py clock`, macOS) | `vkprobe load` under macOS | the same calibrated jobs on Metal, optional idle gap; also the time the GPU itself reports for a job |
| `macos/gpufreq` (via `metal.py`, macOS) | `powermetrics --samplers gpu_power`, without root | share of the time in each of the GPU's performance states, and its power, from IOReport |
| `run.Power` (via `bench.py`) | `macos/gpufreq` under Asahi, where the GPU's clock cannot be read | `macsmc_hwmon`'s four power readings every 250 ms (the SMC renews them about once a second): the whole system, the AC input, the 3.8 V rail and the heatpipe; since 12-17 also its fans (rpm), its temperatures (°C) and the panel's backlight (% of maximum) |
| `run.GpuStats` (inside `run.Power`) | `macos/gpufreq` under Asahi, on a kernel with the driver's `gpu_stats` file (7.3.4-dpalt7; `../DOSSIER.md` §4.121) | The GPU's own clock and power from its firmware: `"gpu"` in every `power` a row carries (share of the time off and at each clock, mean clock while on, filtered W, hottest die sensor, in `metal.py`'s shape), and a `gpu` event a second, which fills the console's GPU card. On another kernel nothing changes |
| `progress.py` | watching a run's log by hand | the run in flight from any terminal: requests done of those planned, the prompt being read (tokens, t/s, from the server's log), time left; `text` shows each request's prompt and answer; `dash` is a panel for a second terminal where a browser is too much memory (the 8 GB Air): the bar, a row a request, frames, the GPU's clock, power and die, memory and swap, notes; `note` adds a line to the console's notes. A `tune` notes the server, block and round as they start |
| `console.py` | `progress.py` in a browser | http://127.0.0.1:18737/, the governor's dashboard page (`../governor/src/dashboard.html`) on the run's readings: the bar line; a chart of frame windows and the GPU's clock; a row a request (prompt and generation t/s, worst FPS, MHz and W in each phase); insights over those rows; notes; each prompt and its answer as it comes. Redrawn once a second without animation; a run watched in it is a run with a browser open beside it. On Asahi without `gpu_stats` it shows machine power, not a GPU clock |
| `run.boot_state`, `run.mapped`, `run.driver` (via `parity.machine`, `bench.py`) | a `preconditions.txt` written by hand | the boot's age by the boot clock, its seconds suspended, its suspends and the GPU halts the driver has counted; the Vulkan backend and Honeykrisp library a server has loaded, by path and sha256; the driver's name and version through the loader or one ICD file. `uptime` and `who -b` count from the clock the machine booted with and were 42 days out on 12-16 (`../DOSSIER.md` §4.48) |
| `layout.py` | loading a model to see what its buffers hold | a GGUF's bytes by tensor family and its largest tensors with type and shape, from the header alone: no weights read, nothing on the GPU (`../DOSSIER.md` §4.167) |

`cpuprobe calib 2` prints `<loops>` for the machine; `run.py` has the M1 Max value hard-coded.

## Runs

#### Muse Glimmer 1.5 vision (private)

From `lab/`, `./b7-server --muse` builds the shipped b13019 stack with
`perop/muse-glimmer-vision.patch` ([llama.cpp #35153](https://github.com/ggml-org/llama.cpp/pull/35153),
`b4db4ebf88c5`, mtmd only, adapted to b13019's warmup and token count) and
`perop/muse-glimmer-media.patch` (keep media marks through Jinja escaping).
Use `../deps/b7/muse/bin/llama-server` with `LD_LIBRARY_PATH` set to that
absolute `bin` directory for the private server only. The build records
hashes in `../deps/b7/muse/build.txt`; it neither installs nor loads a model.
Inside an ovnfs checkout of a3i, use `B7_LLAMA_SRC="$HOME/a3i/build-src" ./b7-server --muse`
so ovnfs resolves the pinned revision in llama.cpp rather than the outer checkout.

Pair `Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf` (`--model`) with
`mmproj-Muse-Glimmer-1.5-30B-INT4.gguf` (`--mmproj`) from
[Meta's pinned revision](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B-GGUF/tree/916bf4e6737f6e99751310a7d4c569f21da516aa).
The original Glimmer projector uses different positions. The live trial
used only the two replacement libraries with the installed paced server
(../DOSSIER.md §4.188). Video and drafting were not tested.

For live observation, start the **observer** with
`omp --config /path/to/a3i/harnesses/omp/observe.yml` as well as disabling
LLM memory extraction in the worker. This overlay affects only the new
process, not other open sessions. A dashboard alone sends no inference.
Keep project instructions but bound file reads to the relevant lines:
a tool reply can cost minutes even with full prefix reuse (../DOSSIER.md §4.189).

Muse vision admission (12-22): send a 640×320 PNG before the text in a
user message to `/v1/chat/completions` on 8088. See `results/muse-vision.json`
for the image recipe, prompt and answer. No desktop gate.

Wingsuit private image admission: [supervised procedure](../wingsuit/README.md#supervised-acceptance-only).
Use the public screenshot, not a live desktop (../DOSSIER.md §4.118).

#### Deferred omp memory proof (12-22)

Four disposable omp RPC processes: retain into a private queue with the
inference server absent, extract through private Gemma, recall with FTS,
drain again. The extension invoked the normal retention path with synthetic
messages. See ../DOSSIER.md §4.190 for the boundary and limitations.

#### Deferred memory service

Optional on arm64 Linux with omp 19.8.10, npm and the matching governor and widget.
From the checkout root, after installing this governor, check `/a3i/status` for
`background_supported: true`. For the default per-project banks and the Qwen4
memory role, install as the desktop user:

```sh
dir=$HOME/.local/share/a3i/memory
mkdir -p -m 700 \"$dir\" ~/.config/systemd/user ~/.omp/agent/extensions
install -m 600 lab/deferred/{package*.json,extension.js,scheduler.js,worker.js} \"$dir/\"
npm ci --ignore-scripts --no-audit --no-fund --prefix \"$dir\"
install -m 600 systemd/a3i-memory.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now a3i-memory.service
ln -s \"$dir/extension.js\" ~/.omp/agent/extensions/a3i-memory.js
```

The extension hooks redacted transcript writes, not explicit memory commands. Keep
`mnemopi.llmMode: smol` for managed extraction. The `none` overlay, nonstandard
profiles and remote providers are not enrolled. An existing memory-on-quit extension
can stay: retention uses the same turn cursor. Reopen clients to load or remove
the extension. To opt out, remove the `a3i-memory.js` link, let pending jobs drain
and run `systemctl --user disable --now a3i-memory.service`. Stopping the worker
does not discard pending jobs; deleting the underlying transcript does.

The worker reads only `~/.omp/agent/memories/mnemopi/banks/*/mnemopi.db`.
Input and staged replies share each transcript's retention and access rules.
A local wake file notifies the worker of a write. It scans at startup and
at least once a minute while idle. Busy admission waits 15 s; failed inference
leaves a job for retry after a minute. No prompt or bank name goes in the
widget report. Check `journalctl --user -u a3i-memory` for errors. Recheck
the version-pinned bank and extension APIs before upgrading omp.

#### Deferred memory receipts (12-22, private)

For the isolated §4.191 checks use a private `POC=$(mktemp -d /tmp/a3i-outbox.XXXXXXXX)`,
`HOME=$POC/home`, `PI_CODING_AGENT_DIR=$HOME/.omp/agent`, `XDG_RUNTIME_DIR=$POC/run`,
`A3I_MEMORY_PORT=18735` and `A3I_MEMORY_MODEL=gemma-4-E4B_q4_0-it`. Create the
directories and work in `$POC/project`. Put the files from `deferred/` into
`$POC/ext/`, run `npm ci --ignore-scripts --prefix \"$POC/ext\"`. In the disposable
agent set `memory.backend: mnemopi` and `mnemopi` options `scoping: per-project`,
`noEmbeddings: true`, `autoRecall: false`, `autoRetain: true`, `llmMode: smol`.
Select only a private local model. Use separate `omp --mode rpc --offline
--no-extensions -e \"$POC/ext/proof.js\"` processes with `STEP` set to `retain`,
`offline`, `crash`, `recover`, `empty`, `reopen` in order. Send
`{\"type\":\"prompt\",\"message\":\"/proof\"}` and keep stdin open until `PROOF_DONE`
(or death at `crash`). Start the private governor, dashboard and CPU Gemma
router with a private slot directory after `offline`. Verify `/a3i/requests`
totals 1, 1 and 2 after `crash`, `recover` and `reopen`. Stop the private
pair and remove the profile. **Never run the crash step in a live session.**

#### omp memory extraction (closed)

2026-12-22, M1 Max. Which model should fill omp's `memory` role: 15 conversation chunks omp had
stored were replayed once with its extraction prompt, the local models through the installed
governor at temperature 0, Haiku 5.5 through omp at medium effort. Facts were read by hand, not
scored. The chunks are private conversations, so neither they nor the outputs are kept here.

| Model | Median s a chunk | All 15, s | Chunks with no facts |
|---|---|---|---|
| Qwen4-35B-A3B, `low` | 14.8 | 266 | 4 |
| Qwen4-35B-A3B, thinking off | 6.8 | 114 | 5 |
| Gemma-4-E4B, thinking on | 29.5 | 495 | 1 |
| Gemma-4-E4B, thinking off | 1.7 | 27 | 8 |
| Claude Haiku 5.5, medium | not comparable (15 at once) | 5.2 | 12, and one answered instead of extracted |

- Qwen4 `low` had the best facts, with slips: it took a project's name for the owner's handle.
  With thinking off it invented one (Mercurial, from the account name `mercurious`). Gemma with
  thinking on kept mostly clutter, 65 lines from one chunk.
- No facts is sometimes the right answer: a count of empty chunks is not a score.
- Desktop frames and memory use were not measured. Qwen4 is 36.2 GB against Gemma's 5.2.
- omp 19.8.9 extracts nothing from the chunk it saves on exit. In a throwaway profile, `/quit` alone
  sent no job; `/memory enqueue` and then `/quit` sent one and stored both facts of the message.

#### MiLE-W1 Wingsuit interview (closed)

After image admission, one independent question each on KDE's public
[Dolphin](https://cdn.kde.org/screenshots/dolphin/dolphin.png) and
[Elisa](https://cdn.kde.org/screenshots/elisa/elisa.png) screenshots and
the [widget](../plasmoid/screenshots/popup-dark.png). One text-only
review with checked counterexamples. No tools or live desktop input.
[Decision](../DOSSIER.md#1610-mile-w1-interview-before-designing-the-tools).
The receipt records image preparation, hashes and calls. Requests and
answers stay private in `results/.progress-work/mile-w1/`.

#### MiLE-W2 desktop simulator (closed)

From `lab/`, `python3 -B -m unittest test_mile_w2` checks the three
observation modes and six incidents offline. No weights or desktop needed.
[Protocol and decision](../DOSSIER.md#1611-mile-w2-same-facts-separate-reads-or-one-snapshot).

`mile_w2_run.py SESSION BASELINE` requires fresh approval, the two Tern
dashboards and the isolated Wingsuit preview above, after the public
pointing check as its sole request. `BASELINE` is the pre-load JSON
with `boot` from `run.boot_state()`, `gpu_timeouts` from `bench`,
`owner` from `workguard.installed()` and the power and build identities.
Keep it outside the checkout. The runner uses only the hash-checked
public images from the local W1 request files. It never sends previous
answers to the model. Requests and actions stay under
`results/.progress-work/SESSION/`; `results/wingsuit/SESSION.json`
records hashes, decisions, outcomes and elapsed times. Count shared
first decisions once by call ID for model usage. Checked seconds include
that decision in each branch. `--skip-interrupted CASE-ARM` leaves an
interrupted fork unscored, only within the same preview with matching
history before the first follow-up receipt. Not a retry.

#### MiLE-W3 upfront snapshot (closed)

`--upfront` on the W2 runner takes D alone against the frozen
`results/wingsuit/mile-w2.json` C trials. Same private admission and
fresh approval required. The initial observation counts as a read, not
a model turn. Share an image decision only for identical initial states.
The three audio variants differ; the Dolphin and cache incidents happen
later. Offline checks use the same `test_mile_w2` command.
[Protocol and decision](../DOSSIER.md#1612-mile-w3-same-observation-earlier-delivery).

#### MiLE-W4 desired-state controller (closed)

`python3 -B -m unittest test_mile_w2 test_mile_w4` runs offline with
bubblewrap; no weights, display sharing or desktop input. The simulator
checks explicit stream binding, no write for a satisfied goal, stale
selection, lost acknowledgement, partial application and readback.

`mile_w4_run.py SESSION BASELINE` requires fresh approval and the W2
private admission procedure. The author and a fresh read-only reviewer
use one isolated worker. Keep the submission, challenge, check outputs
and histories under `results/.progress-work/SESSION/`. Inspect source
as text only. A reviewed digest is usable only after every gate passes;
`reference` explicitly selects the independently written policy instead.
Never import a proposal on the host. [Decision](../DOSSIER.md#1613-mile-w4-separate-the-goal-from-the-write).

#### MiLE-W5 intent and repair (closed)

`python3 -B -m unittest test_mile_w2 test_mile_w4 test_mile_w5` runs
offline. `mile_w5.py SESSION BASELINE` needs fresh approval, W2 private
admission and the original private W4 source and review. Reproduce
the failures in the box before handing them back. Review the repaired
source as text, verify both reports and check the new challenge before
selecting a digest. Never substitute a new case for W4's reviewer case.
Adjudicate the questions separately: `question` means inspect, not pass.
[Protocol](../DOSSIER.md#1614-mile-w5-when-to-ask-and-whether-a-repair-generalizes).

#### MiLE-W6 conversational recovery and generalization (closed)

`python3 -B -m unittest test_mile_w2 test_mile_w4 test_mile_w5 test_mile_w6`
runs offline. `mile_w6_run.py SESSION BASELINE` requires fresh approval,
W2 private admission and the original private W4 and W5 handoffs. Never
import submitted code on the host. The W5 digest runs only in the box
for Dolphin. Ark and KWin are new, in-memory simulations.

Before revealing an owner reply, read the question and record the two
choices in the order **Qwen4** spoke them, not the brief's order. Reject
a guess or a question that cannot distinguish both alternatives. Keep the
failed branches. Compare the direct requests separately. The histories
under `results/.progress-work/SESSION/` retain the exact dialogue and
evidence. Count model use by distinct call ID, not by summing fork times.
[Protocol](../DOSSIER.md#1615-mile-w6-answer-the-question-the-model-actually-asked).

#### MiLE-W7 controller clarification and stable references (closed)

`python3 -B -m unittest test_mile_w6 test_mile_w7` checks binding,
reordering, window loss, lifetime reuse, stale state and readback offline.
`mile_w7_run.py SESSION BASELINE` requires fresh approval, W2 private
admission and the private W6 opening. The controller, not Qwen4, asks
the question. ID and REF get the same spoken order and current windows.
Treat `exact` as model interpretation, `correct` as the independently
scored effect, clarification or cancellation. A successful readback
of the wrong window fails. Count follow-up decisions separately;
their elapsed times include the parent. Keep questions, owner replies,
proposals, dispatches and readbacks in `results/.progress-work/SESSION/`.
[Protocol](../DOSSIER.md#1616-mile-w7-the-choice-list-belongs-to-the-question).

#### MiLE-W8 larger choices and conversation history (closed)

`python3 -B -m unittest test_mile_w6 test_mile_w7 test_mile_w8` runs
offline. `mile_w8_run.py SESSION BASELINE` requires fresh approval,
W2 private admission and the W7 receipt. No desktop actions. Each
width shares four actual read-only turns. Compare the identical last
input in `cold_*` and `long_*`; `decision_s` is the last decision,
`checked_s` the path including its shared turns. Count usage by call
ID. `exact` checks the reference, `correct` the outcome, `path_ok`
requires both for every turn in that branch. An earlier error can
fail several paths. Keep the actual lists, replies and readback under
`results/.progress-work/SESSION/`. Count replies to a fresh list only
if the controller actually asked again.
[Protocol](../DOSSIER.md#1617-mile-w8-which-list-did-the-owner-mean).

#### MiLE-W9 structured references and linguistic relationships (closed)

`python3 -B -m unittest test_mile_w6 test_mile_w7 test_mile_w8 test_mile_w9`
runs offline. `mile_w9_run.py SESSION BASELINE` requires fresh approval,
W2 private admission and the private W8 request records. Both arms
get matching owner inputs but keep their own real response histories.
`control` is the W8 call ID. INDEX supplies a position. REL supplies
an anchor and a relation; `focus` comes from a resolved preview on
that list, not the oracle. Compare the canonical references, actual
effects and full paths separately. Include `unreached` in the planned
denominator, not in calls or time. Proposals, bindings and readbacks
stay in `results/.progress-work/SESSION/`.
[Protocol](../DOSSIER.md#1618-mile-w9-asking-for-a-relationship-instead-of-an-index).

#### MiLE-W10 scoped context (closed)

`python3 -B -m unittest test_mile_w8 test_mile_w9 test_mile_w10`
runs offline. `mile_w10.py SESSION BASELINE` requires fresh approval,
W2 private admission and W8's private request records. Each row names
the W8 control and the calls it used. The same scoped position request
can serve both arms or several branches. Count distinct call IDs; do
not add arm times for total worker use. Keep answers and simulated
effects in `results/.progress-work/SESSION/`.
[Protocol](../DOSSIER.md#1619-mile-w10-choose-the-list-before-the-item).

#### MiLE-W11 object memory (closed)

`python3 -B -m unittest test_mile_w8 test_mile_w10 test_mile_w11`
runs offline. `mile_w11.py SESSION BASELINE` requires fresh approval,
W2 admission and the private W8 and W10 records. Verify the original
preview calls before binding any memory. Keep the ledger and proposed
references private. The correction and withdrawal are independent forks
of a pending proposal; the retirement reply requires an actual question.
[Protocol](../DOSSIER.md#1620-mile-w11-remember-the-object-actually-previewed).

#### MiLE-W12 authorization and interruption (closed)

`python3 -B -m unittest test_mile_w8 test_mile_w10 test_mile_w11 test_mile_w12`
runs offline. `mile_w12.py SESSION BASELINE` requires fresh approval,
W2 admission and the W8, W10 and W11 private records. Distinguish
the W11 offline replay from new proposals. Each width shares its
opening. A branch without a second model call after an interruption
is handled by the controller. No native window operations.
[Protocol](../DOSSIER.md#1621-mile-w12-permission-ends-before-interpretation).

### Review an omp export

`python3 omp.py /path/to/export.html` from `lab/` reads the selected branch
offline. Add `--timeline` for individual replies, context depth, first output
and tool results. The report omits message and command text. Keep the export
private. A repeated URL need not be the same investigation, and a tool result
does not establish useful work or verification. Thinking visibility controls
do not hide ordinary assistant text in a tool-calling reply.

#### MiLE-1 execution receipt

From `lab/`, `python3 omp.py --receipt --task 2 /path/to/export.html`
prints one compact JSON object. Omit `--task` for one line per user
brief, numbered from 1. Use the latest export once, not the union of
successive snapshots. No server, model or browser required. Run
`python3 test_omp.py` for offline checks on synthetic exports.

- `stop` is the last assistant stop, `stops` counts all assistant replies.
  `wall_ms` spans the user and last assistant **entry** timestamps, not
  independent verification or later background activity. A task without
  a reply is pending. `calls` counts individual tools, `batches` counts
  replies requesting tools. A missing result does not rule out execution.
- `prompt_tokens` is the first reply's context snapshot, falling back to
  input + cache read + cache write only when all three are known.
  `output` sums assistant usage. It **includes** `displaced_output`:
  an off-branch `length` reply immediately before a selected compaction
  handoff with the same parent. This is a structural inference about work
  spent, not retained context. The normal timeline follows only the leaf.
- `handoff_output` and `auxiliary_output` are separate from `output` and
  each other. Count `model_usage` events in export order between briefs,
  including side events whose `activeLeafId` is on the selected branch.
  These may be other providers. Aborted calls can report zero without
  proving zero work. Missing usage makes the corresponding sum `null`.
  Compactions count actual entries, not attempts or context estimates.
- `unclassified_output` is the assistant total without an exact token
  split, not an extra cost. The export does not establish the effective
  output cap, a governor request join, verification or pending checks.
  Those fields stay `null` even on a normal stop. No free text or request
  IDs in the receipt. See [the reconciliation](../DOSSIER.md#164-mile-1-offline-findings).

#### MiLE-1 live pilot (§4.161, closed)

The [pilot results](../DOSSIER.md#4161-mile-1-a-numerical-reasoning-limit-on-qwen4)
are a record, not authority to repeat it. The private `mile-pilot`
console can be reopened for review like the §15 sessions below. Never
execute the submissions on the host.

With the §15 guarded session, dashboards and isolated `BENCH_GOVERNOR`,
`python3 mile.py SESSION LABEL` used one process per label: `baseline`,
`probe`, `diagnosis-a`, `diagnosis-b`, `repair-b`, `repair-a`. The first
checks model hashes and takes the foreground baseline. The probe requires
the forced marker in reasoning and the correct visible answer. A pass
selects the numerical comparison; otherwise B is a prompt-only comparison.
The controller checks the plan hash and earlier states, not the correctness
of an explanation. `checked_s` ends at the frozen automatic checks. Inspect
the exact docstrings separately. The model saw only the brief and public
inputs. The original and held-out suites ran outside the model's control.
Private answers and test logs stay under `results/.progress-work/`.

#### MiLE-2 checker and live comparison (§4.162, closed)

From `lab/`, `python3 -B -m unittest test_mile` uses disposable offline
boxes (`bwrap`), not a model or the installed services. The repair
docstring starts with one JSON line predicting how many records the
**original** reader yields for each unterminated input. The checker
observes both counts in a separate box, parses the submission without
executing it, then runs the two repair suites as before. The private
`verification.json` records the suite verdict, observations and explanation
checks separately. Review the prose for correctness even if all checks
pass. [Decision rules](../DOSSIER.md#165-mile-2-checking-the-explanation).
The [live comparison](../DOSSIER.md#4162-mile-2-predictions-before-explanation)
used the MiLE-1 cell order in a fresh session with the animated panel.
Both repairs predicted the counts correctly; manual review found a
transcription error in A. No further comparison approved.

#### MiLE-3 engineering sessions (§16.6)

With a fresh guarded session, dashboards and isolated governor, use
`python3 mile.py SESSION baseline` then `probe`. Require both passes.
`python3 mile3.py SESSION LABEL` admits one cell in the frozen order
`investigation-b`, `investigation-c`, `investigation-a`, `repair-c`,
`repair-a`, `repair-b`, `feature-a`, `feature-b`, `feature-c`. Separate
Strata track: `investigation-d12`, `repair-d12`, `feature-d12`. No
automatic retry. See [decision rules](../DOSSIER.md#166-mile-3-does-a-smaller-allowance-just-buy-more-calls).

The controller accepts JSON read, test, write and finish actions, not
shell commands. Only a task's target file is writable. Candidate code
runs only in offline boxes. Strata uses the configured omp `d12` extension
with native tools disabled. Private sources, reports and test logs stay
under `results/.progress-work/`. Public results contain action names,
checks and counts, not the conversation.
[Closed comparison and manual review](../DOSSIER.md#4163-mile-3-two-local-models-in-a-tool-loop).

#### MiLE-4 constrained actions (§16.7)

Same guarded setup as MiLE-3. Use `python3 mile4.py SESSION TASK-ARM`
once per label. For each of `d12` and `b` take `investigation`, `repair`,
`feature`, `review` in order. Qwen4 still needs `mile.py` baseline and
probe. Review requires the original private `mile3-live` submissions
on this machine. Keep them private. The automated verdict checks the
presence of the finding, not whether it is true. Inspect the report and
source separately. [Decision rules](../DOSSIER.md#167-mile-4-one-action-at-a-time).
[Closed comparison and counterexample replay](../DOSSIER.md#4164-mile-4-each-local-model-repairs-the-others-code).

#### MiLE-5 production handoff (§16.8)

Use the same fresh session, dashboards, isolated governor, `mile.py`
baseline and marker as MiLE-4. `python3 mile5.py SESSION LABEL` takes
`implement-b`, `review-d12`, `revise-b` in order. The review has no
write access. Verify its proposed input and expected result separately
before supplying `--regression '{"row":...,"expected":...}'` and
`--feedback '...'` to `revise-b`. Never pass through unverified review
text. Keep the source and transcripts private. See [decision rules](../DOSSIER.md#168-mile-5-a-production-handoff).
[Closed handoff and integration](../DOSSIER.md#4165-mile-5-the-first-implementation-passed-the-revision-did-not).

`python3 mile_report.py mile5-live` reads only public `result.json`
files. Substitute any MiLE-3 through MiLE-6 session. One JSON line per
tool trial, including failures: `label`, `state`, `calls`, `invalid`,
`incomplete`, `output` (delivered tokens, null if not fully observed) and
`desktop` (pass, fail, unknown or null for Strata). A known desktop miss
wins over missing evidence. State reports the frozen automated verdict,
not later manual review. `python3 -B -m unittest test_mile_report` runs
the regression and frozen suites offline.

#### MiLE-6 acceptance gate (§16.9)

`python3 mile_report.py mile6-live --evidence` adds the worst FPS and
1-based lists of late, missing and extra reads. A request beyond the
call count is extra even if also late or missing. Strata evidence is null.
Without the flag the fields are unchanged.
[Closed comparison and integration](../DOSSIER.md#4166-mile-6-an-improvement-survived-the-gate).

The frozen proposal required the MiLE-5 report at `b18d1f251e`; it will
not start against the accepted successor. With a fresh session, both
dashboards, isolated governor and passing `mile.py` baseline and probe,
the order was `python3 mile6.py SESSION propose-b` then `review-d12`.
`python3 mile6.py SESSION decide` compares both private artifacts offline
and writes `results/work/SESSION/decision.json`. It does not install or
execute a submission on the host. `selected_sha256` identifies the retained
source. See [decision rules](../DOSSIER.md#169-mile-6-retain-the-verified-incumbent).

### Private Pi work (§15)

The panel must show private model work too. `activity.py` follows each new
single-slot llama-server log, including the guarded router used by MiLE,
the standalone gates and supervised calibration. The native B8 and width
probes announce load and verification directly. On Plasma the lab holds the
session bus name `io.github.mercurious.a3i.Lab.Loading`, `.Reading` or
`.Writing` during that phase. No model traffic, texts or worker identity
go to the widget. A release, cancellation or observer exit clears activity.
Use a matching loaded widget before a desktop run. Record the animation as
part of the desktop conditions; do not disable it to improve a score.

12-20 handback: [results and decision](../DOSSIER.md#155-handback-2026-12-20).
`asahi-1220` is **closed**. The [local comparison](http://127.0.0.1:18737/?run=qwen-studio-tail&compare=flint-studio)
opens the two creative revisits. Earlier attempts, the six original tasks
and the private performance comparisons remain selectable. Restart review
only with `python3 console.py --work asahi-1220` and `python3 viewer.py asahi-1220`
if needed. No permission to start new trials carries over.

**Review does not authorize a run.** The machine that ran a session keeps
the texts, workspace snapshots, private server and Pi logs, and assessments
in `results/.progress-work/SESSION/` (owner only, not versioned). The
dashboard takes `?run=LABEL&compare=LABEL` or follows new trials. Select
a row to hold the view. Scroll the timeline to stop following text. The
comparison, assessment, stop and pause controls are outside the boxes.
Images are inert PNGs; don't open a generated HTML file in a host browser.
For interactive inspection, `python3 viewer.py SESSION` serves the
receiver at `http://127.0.0.1:18739/`. Open **Explore in an isolated
browser** beside the trial assessment. The receiver checks the frozen
digest and starts a new software Chrome only on demand, between trials.
Drag, wheel and letter keys go in, rendered pixels come out. It stops
on close, loss of the viewer, new inference or after three minutes. Its
frame rate is not a desktop measurement. Without the web receiver use
`python3 scene.py preview results/.progress-work/SESSION/LABEL/final NEW_OUT`
with `drag X Y TO_X TO_Y`, `key r` and `shot` to save stills. No host
display, GPU device or outside network is given to the page.
`scene.py check BUNDLE NEW_OUT` runs the controlled checks.

On this Linux host a session is named once (`python3 progress.py work
new SESSION UTC_CUTOFF`, an ISO timestamp, **before** the handback
reserve). Start `console.py --work SESSION` in place of a plain lab
console, without restarting either installed unit. Open both dashboards
in Tern, Reduce Motion on. `python3 progress.py work SESSION status`
shows the current ID. `pause RUN` blocks the next admission, `resume RUN`
opens it, `stop RUN` cancels that trial, `end RUN` also cancels pending
work, `finish -` closes a drained session. Use `-` between trials. These
are suffixes after `python3 progress.py work SESSION`. Use `note TEXT`
for a decision. Labels are single-use. No auto-retry. No installed worker
is unloaded by this runner. Confirm the installed router is idle and
empty first; new installed activity stops the private run.

After separate approval, from `lab/`, with a fresh session, the checks
are `python3 workcheck.py SESSION LABEL cancel` (stop it from the page),
then `inputs`, `scenes` and `feedback`, each with a new label. The latter
runs the model-facing `scene-check` through the private socket and proves
a stale self-check cannot pass. `python3 atwork.py SESSION LABEL MODEL
witness` for `qwen4` and `flint` precedes their cases. Watch the tool
arguments during generation and reload before accepting the witness.
Replace `witness` by `devops`, `coding` or `creative` in `workplan.TRIALS`
order. The task clock excludes load and independent verification. The
Pi release is mounted read-only; `pi-box` is the lab adaptation, **not**
the personal launcher. Only the selected model's discovery and streamed
chat go through 18738 to 18735; port 8088 in the box is private loopback.
No personal Pi state is used. Executed code and reviewers run in separate
offline boxes. `result.json` has timings and grades, not a conversation.
`workloads/` separates the seed files from the independent checks.
`python3 workreview.py SESSION LABEL` joins the executed tool receipts
to the frozen submission and retains the diff or scene archive.
`python3 workresults.py SESSION` summarizes completed and incomplete
trials by mode, including observed depth ranges. `--publish` adds the
receipts and matched comparisons to finished runs in the private console.
Select a task name to put its two timelines side by side. **Generation
comparisons** links the two original-code answers of each pair. A trial
can run out of time even when its last saved revision passes the independent
checks. Publication doesn't change the owner's verdict or notes.
`stream_bytes` uses the recorded Pi deltas and final replacements, not a
token estimate. `last_observed_context` can include the unfinished turn;
`depth` and the quoted rates use only completed, timed requests.

For §4.134 use `--build team --focused` on `atwork.py ... witness`
and then `creative`, separately for both models. Require the corresponding
CPU and per-model greedy proofs first. The focused witness must report
the actual missing module from an offline browser. The subsequent creative
workspace starts empty. Pi gets `read`, `edit`, `write` and `scene-check`
instead of a shell. The extension's only command is the same isolated browser
client. No generated HTML or JavaScript is served by `console.py` or `viewer.py`.

Only if a focused model's **own outstanding** scene check was blocked
by the lab browser, re-prove the browser and feedback before continuing.
`--continue-browser INTERRUPTED_LABEL` under a fresh label restores that
agent's frozen files, messages and failed tool receipt, not another brief.
It checks the old request prefix and the outstanding tool ID before sending.
One continuation, original deadline including downtime. No continuation
of an owner stop, a timeout, an ordinary test failure or a completed trial.
The two parts link to each other in the console.
**Full assignment and rate by depth** shows the two-part clock,
including downtime; the timeline itself keeps the segment's own times.
For other cases, **Generation by occupied context** counts whole timed
replies; crossings stay together. A reader can keep an assessment after
the session closes. The closed laboratory refreshes owner notes at a
lower rate; selecting a trial still fetches it immediately.

For §4.150, `atwork.py SESSION LABEL MODEL witness --command-history`
with the respective qualified build, then the same options for `coding`.
Use `--build shortlist --proposals 3` for Qwen4, `--build quartet` for
Flint. The counter appends a fact to a real tool result from the third
identical consecutive command. All calls still execute. The 160-request
limit and the task deadline both freeze work for independent review.

### Private generation comparison

`workplan.py` freezes the sampler, widget body and original scheduling
task. `python3 workbench.py SESSION LABEL qwen4 pair --pair ID` uses a
fresh worker, first the private widget reproduction and then a complete
new answer with Chrome scrolling. Match `ID` with `--build NAME` for
the other arm. Use three distinct IDs in AB, BA, AB order. The first
arm records the timestamp in a pair; verify equal request bytes.
The governor's server rate and total generation ms / all delivered
tokens use different denominators. `workloads/checks/schedule.py` runs
only inside a separate offline box.

`python3 workbuild.py NAME PATCH...` takes `perop/work-PATCH.patch`
over the shipped `build-src` in a temporary ovnfs. Needs the corresponding
`build-a3i` with its generated commands and objects. Require an exact
relink of the original CPU library first. The new module and the same
server and other libraries go to `../deps/work/NAME/bin/`, never the
installed directory. `python3 workops.py SESSION LABEL NAME [--stream|--clusters]`
compares the graphs bitwise before any streaming microbenchmark. Then
`python3 workbench.py SESSION LABEL qwen4 greedy` on the shipped arm
and `--build NAME --reference SHIPPED_LABEL` on the candidate. Keep
all the checks and both dashboards in the approved session.

For §4.128, `workbuild.py ordered ordered`, then `workops.py SESSION
LABEL ordered --clusters` to compare 4+2 with 3+3 on the same CPU
library. On this M1 Max only, `--build ordered --balanced` in both the
greedy check and candidate requests adds strict 3+3 placement to
the private hybrid preset, checked on the loaded threads. Without
`--balanced` the preset is unchanged. The control never gets the flag.

`python3 workwidth.py SESSION LABEL CANDIDATE_GREEDY_LABEL` uses the
same approved libraries, prefix IDs and last checkpoint boundary from
a matched greedy check. Restore a fixed continuation with all logits at
1, 2, 3, 4, 8 and 16 positions. A native diagnostic as in `b8.py`,
**not** a throughput measurement. Verify placements separately from timing.
For §4.133, use `workbuild.py columns team columns` and run `workops.py
SESSION LABEL columns --columns` against standalone serial rows before
the greedy check. Append `--locate WIDTH_LABEL` to `workwidth.py` for
the first-token activation comparison, or `--rollback WIDTH_LABEL` for
serialized, live and serial continuations. Use the corresponding completed
width run and greedy proof for each build.

§4.136: `workbuild.py mixed-kv team columns attention gqa` and
`workops.py SESSION LABEL mixed-kv --gqa` include the serial attention
oracle. `--attention` checks without timings. Require greedy agreement,
`workwidth.py ... --boundary` (the next 32 positions in the same greedy
trajectory, then compare over 256), the width run and `--rollback`.
`workbuild.py mixed --verifier mixed-kv` relinks only libllama on top of
that exact module. `--build mixed --proposals 2` in `workbench.py` requires
all these proofs; start with `greedy --reference SHIPPED_LABEL` before
`pair`. This is a separate Qwen4-only lab configuration, not an option
for the installed service.
`python3 workcycles.py SESSION LABEL ...` reconciles the private worker's
cumulative draft counters to each governor response. `cycles.json` includes
the entire generation interval and any time outside it and prompt evaluation.
For §4.139, `workbuild.py quartet team columns attention gqa quad`,
`workops.py SESSION LABEL quartet --quad mixed-kv` against the checked
parent. Greedy, boundary and width checks as above, `--rollback3` for
the additional position, then `workbuild.py packed --verifier3 quartet`.
The greedy command and paired runs use `--build packed --proposals 3`.
Both proposal counts also require a new verified greedy result before
`atwork.py` accepts the corresponding worker.

`python3 workbench.py SESSION LABEL qwen4 cache --build packed --proposals 3 --reference SHIPPED_GREEDY`
checks every ID on a cold request, the immediate return and a fresh
worker after the private governor saves and restores a temporary disk
slot. `python3 workframes.py SESSION LABEL packed 3 VERIFIED_CODE_LABEL`
is a separate 512-token prefix diagnostic with Chrome, the B7 cycle
client and read-only per-thread scheduler counters. Never add it to
a throughput pair. Keep `frames.gz`, `cycles.gz` and `scheduler.tsv.gz`
together: monotonic ns before the reads, then CPU ns, runnable wait ns,
schedule count for each `schedule.names` entry in order, then ns after.
Neither client send nor a scheduler sample supplies a compositor deadline.
`gpu_stats.read` and `gpu_stats.generation` describe firmware coverage for
each phase using the existing power sampler. Stale, partial or missing readings
do not assign a clock or power to individual frames.
`python3 workframes.py --replay RESULT_DIRECTORY [KWIN_PER_OUTPUT_CSV]`
replays a capture offline. Supply the matching panel's KWin performance log
from the same boot if available. The join needs exact presentation timestamps
and fixed refresh. A render target is not a measured compositor deadline.
`before_refresh` compares scheduler samples entirely inside the first
refresh period after each presentation. Check `sampled` against `intervals`.
`over_half_period` counts KWin main CPU deltas above half the refresh
period; these are accounting updates, not exact execution spans.
`callback_by_refresh` counts receipts for the later presented commit,
including those received before the earlier flip. A missing callback
is not proof that KWin missed the commit.
§4.153 used `shortlist 3` instead of `packed 3` with its own complete
matched answer. `--background` changes only the private server's CPU
weight (nice +10) at launch. Retained for diagnosis, not a recommendation.

For the §4.144 rejected policy use `workbuild.py adaptive --policy packed`
and qualify `adaptive` with its own three-proposal greedy run first.
`workpolicy.py SESSION LABEL SHIPPED_GREEDY` collects the prose control.
Append `BUILD PROSE_CONTROL` for the same two requests on `packed` and
`adaptive`. No agent input or cached text. The worker's changes of policy
and native counts are separate from the delivered-token timing.

For §4.125, `workbuild.py trace trace`, the same CPU check, then
`workbench.py SESSION LABEL qwen4 profile --build trace --reference
SHIPPED_LABEL` with §4.69's `../deps/b7/cycle/frames` present.
`python3 worktrace.py SESSION LABEL` checks the graph and worker times,
archives the marks as `decode.bin.gz` and computes `profile.json`. The
presentation join is private to this diagnostic, not in either timed arm.

§4.145: `workbuild.py tally team columns attention gqa quad tally`.
Repeat the §4.139 CPU (`--attention` for checks only), greedy, boundary,
width and rollback3 proofs on this instrumented CPU. `workbuild.py observed
--verifier3 tally`, `workbench.py SESSION LABEL qwen4 profile --build observed
--proposals 3 --reference SHIPPED_GREEDY`, `worktally.py SESSION LABEL`.
Keep `passes.bin.gz` and `breakdown.json` with `cycles.json`; the observed
build is barred from timed pairs.

§4.146: `workbuild.py shortlist --head quartet` selects three proposals
and the two-range proposal graph on the existing verified CPU. Require
`workops.py SESSION LABEL quartet --head` before the `shortlist` greedy
check with `--proposals 3`. Use `workpolicy.py` for the cold prose and
request reset and `workbench.py` for complete pairs.

To locate costs on the smaller proposal head (§15.5), use the **instrumented**
`tally` CPU and its proofs above, including `workops.py SESSION LABEL tally --head`.
Build `workbuild.py observed-head --head tally` and use `observed-head` for the
same profile and `worktally.py` steps. The two projections count as one draft,
not two proposals. Compare whole four-position targets separately from draft
time; neither a trace nor an isolated product qualifies a speed change.

§4.148: `workbuild.py routed team columns attention gqa quad routed`
and `workops.py SESSION LABEL routed --routed quartet DECODE_PROFILE`.
Only the recorded expert ids are replayed; not the answer or its weights.
The reference must be the completed §4.125 profile. The checker includes
two to four selected hits, repeated slots, omissions and scale application.
The full check in §4.149 uses the same greedy, boundary, widths,
`--rollback3` and `--head` steps with the `routed` CPU. `workbuild.py
joint --head routed` combines it with the smaller proposal graph. This
combination did not meet the four-position cutoff for application testing.

### Workloads and gates

```sh
python3 run.py synthetic        # job length, priority, queue depth, crude duty cycles
python3 run.py gaps             # job length x idle gap
python3 run.py vsync            # phase-locked windows
python3 run.py clients          # extra render clients
python3 run.py round            # the workgroups the GPU runs at a time, by local size and shared memory a workgroup
python3 run.py infer small      # llama-server matrix, ~/models/gemma-4-E4B_q4_0-it.gguf
python3 run.py infer mid vk-default vk-n1 vk-n4-ub256 cpu8
python3 run.py ollama gemma4:12b
python3 gate0.py                # gap patterns, clean blocks alternating with Chrome video/scroll/WebGL
python3 gate0.py dose           # same, against a light and a heavy WebGL page
python3 gate1.py                # stock vs paced llama-server, clean and Chrome scrolling, both models
python3 gate1.py sweep small    # budget x gap with every node paced, clean desktop
python3 gate1.py nodes small    # stock server, decode, 1..6 nodes per submission
python3 gate1.py gap0 mid       # preemption kernel: gap 0 at 2/3/4 ms, MEDIUM and LOW queue, clean and scrolling
python3 gate2.py                # preemption kernel: one request, prompt and generation, straight and through the governor
python3 gate2.py split          # the same, plus the split made inside the backend, then short prompts each way
python3 gate2.py speed          # speed only: off, paced, governor and backend split in turns, five rounds
python3 idle.py budget          # preemption kernel: the prompt's speed with pacing off and budgets of 3 to 32 ms
python3 idle.py yield           # an input after an idle spell, through the governor: pacing off against a 16 ms idle budget
python3 air.py                  # MacBook Air (8 GB, 60 Hz): gate2.py with FPS bars scaled to 60 Hz, gemma and Qwen3.5-4B
python3 air.py turns            # the same request beside Chromium scrolling, pacing off and the governor taking turns
python3 air.py budgets qwen     # the same, pacing off and the governor at 3 ms and at 8 ms taking turns, with instruments
python3 layout.py ~/models/gemma-4-E4B_q4_0-it.gguf  # where the file's bytes are, by tensor family; header only, no model loaded
python3 harness.py capture      # Pi and omp once each against a stub that answers "ok": their first request, no model (../DOSSIER.md §17.3 L0)
python3 harness.py count        # those requests counted by the template and tokenizer of the lab server that is up; no completion
python3 lazy.py                 # MacBook Air: Gemma as shipped and with --lazy-mode on, then Qwen3.5-4B's load lines (§17.3 L1)
python3 decode.py [small|qwen]  # MacBook Air: 256 tokens and an edit by route: GPU, proposals (draft-mtp), ngram-mod (§17.3 L2)
python3 comeback.py             # MacBook Air: a saved conversation asked again with Gemma warm, unloaded, and dropped from the page cache (§17.3 L3)
python3 deep.py                 # MacBook Air: one document read to 60,000 tokens at a capacity of 65,536, planted facts asked at each rung, a return at 32,000 and 60,000 (§17.3 L4)
python3 spine.py                # MacBook Air: twelve files as a growing thread and as a spine (task, ledger, one file), both models at 32,768 (§17.3 L5)
python3 progress.py work new SESSION DEADLINE   # MacBook Air, L6 (§17.3): the private trial session atwork.py claims labels in
python3 atwork.py SESSION LABEL gemma witness|devops|coding --arm A|B   # MacBook Air, L6: Pi in the box on Gemma at 32,768; airwork.py is its guard; witness first in each arm
python3 airwork.py aside SESSION A|B    # MacBook Air, L6: Aside's ten questions (workloads/aside/), each of an unloaded model, the arm's thinking and head
python3 atwork.py SESSION LABEL gemma devops|coding --arm B --waiver WITNESS   # MacBook Air, L6: on the owner's word, a witness that failed only on its reply's form stands for the arm
python3 airwork.py interview SESSION LABEL...   # MacBook Air, L6: §16.1 step 3, each run's record to the installed setup, asked what got in its way; prompt and answer private
python3 progress.py dash        # in a second terminal beside any run: the bar, requests, frames, GPU, memory; instead of a browser
python3 parity.py [small|mid|qwen4]  # both boots of the M1 Max; table: python3 parity.py table
python3 parity.py hybrid [small|mid|qwen4]  # Asahi: adds rows with the weights in RAM and batches of 512+ tokens on the GPU
python3 parity.py hybrid-clang [small|mid|qwen4]  # the two paced hybrid rows on llama-paced-clang (below)
python3 perop.py [small|mid|qwen4]   # both boots: each op of the parity models' graphs alone on the GPU; table: python3 perop.py table
python3 perop.py export [small|mid|qwen4]  # Asahi: rewrites perop/<model>.ops, the op lists both boots time
python3 bench.py run <label> [small|mid|qwen4]  # the parity request against the setup the services run, at the unit's context, then through the installed units; CHANGELOG.md's numbers
python3 bench.py installed <label> [small|mid|qwen4]  # that last block alone: the installed governor and router, units left as found; BENCH_ROUNDS
BENCH_ICD=<prefix>/share/vulkan/icd.d/asahi_icd.aarch64.json python3 bench.py run <label>-<driver>  # the lab's servers on another Honeykrisp, the installed block left out (../DOSSIER.md §12.2)
python3 bench.py tune <model> <name>:<key=value,...> ...  # variants of that setup side by side: budget, arguments, environment
python3 bench.py tune qwen38 hyb8k:c=8192 gpu8k:setup=gpu,c=8192  # dense 27B, after the file and CPU checks in ../DOSSIER.md §11.6
BENCH_BLOCKS=clean,load python3 bench.py tune <model> ...  # the same, clean and with BENCH_LOAD_CORES (2) processes spinning beside the server
BENCH_ROUNDS=1 python3 bench.py tune <model> <name>:c=65536,tokens=32000,n=64,lib=llama-pace-dev,GGML_VK_PACE_TRACE_US=16000  # a first pass at a depth on the pace patch's lab build, traced
python3 bench.py table          # every label of `run`: results/bench/table.md
python3 spec.py qwen4 off mtp1 mtp2 simple mod  # A6, one server per variant; keep the two ngram-mod rounds separate
python3 spec.py qwen4 fixed dflash  # same target; second build, without and with its Inco draft
python3 spec.py mid fixed dflash    # Inkling and its own draft
python3 spec.py compare qwen4       # first greedy difference by token ID, target calls, accepted/drafted, frames
python3 spec.py margins qwen4 off mtp1 mtp2 simple mod  # replay the control, top five tokens at the first differences
python3 spec.py margins qwen4 fixed dflash
python3 spec.py margins mid fixed dflash
python3 spec.py widths          # feed the two IDs before the first difference separately and together, no speculation
python3 spec.py placement qwen4 off mtp2 dflash  # GGML_SCHED_DEBUG=2 at -lv 5, short request, not for timing
python3 spec.py placement mid fixed dflash
python3 session.py qwen4        # tool, answer, edit and branch, two returns after restart; then two clients at one and two slots
python3 slots.py [small|mid|qwen4]  # the governor's slot cache through the installed units at 65,536: cold, restored, restart, warm, branch, with frames; the cache on first
python3 bench.py clock [small|mid|qwen4]  # vkprobe calibrated, back to back and with gaps, then the shipped setup, with the machine's power beside
python3 bench.py depth [small|mid|qwen4]  # the shipped setup at a context of 65,536 with prompts of 8k to 60k tokens, clean and scrolling
python3 tiles.py <name>:"<ENV=value ...>" ...  # the prompt graphs' matrix products under other tile settings; table: python3 tiles.py table
python3 tiles.py test <name>:"<ENV=value ...>" ...  # the same ops under a setting against the CPU backend's results, before it is timed
python3 mesa.py products system base scalar coop coop8  # CPU first, then two rounds in opposite driver order
python3 mesa.py token --token system base coop always  # gemma's most frequent ADD, MUL, RMS_NORM and GEGLU shapes
python3 mesa.py barrier --token coop always always-full full  # launch policy x barrier word
python3 b7.py <new-label> [--server]  # private build, CPU matches and shader paths; optional greedy and B6 check
python3 perop.py qwen38             # B7, after export; placement and table separately, see Build
python3 b7_products.py <new-label>  # B7, after profiling: 19 Qwen3.8 prompt shapes, four settings
python3 b7_products.py <new-label> --barrier  # only with approval: 20 generation shapes, same PR, two barrier words
python3 b7_products.py <new-label> --q5       # only with approval: six q5_K generation shapes, same PR, two lane layouts
python3 b7_qualify.py <new-label>             # only with approval: q5_K tails, strides, module choice and greedy IDs
python3 b7_speed.py <new-label>               # separate approval: untraced q5_K generation and frames, both orders
python3 b7_turn.py <new-label>      # B7, after the product gate: greedy check, then throughput and desktop
python3 b7_queue.py <new-label>     # B7, only with approval: one Fedora queue/presentation trace
python3 b7_queue.py <new-label> --cdm  # separate approval: one private PR native command/presentation trace
python3 b7_stats.py <label>         # offline analysis of that trace
python3 b7_queue.py <new-label> --cdm --cycle  # same request, also observe the probe's callback, send and feedback
python3 b7_cycle.py <label>         # offline with stats.json
python3 b7_cpu.py <new-label>       # hybrid, CPU, CPU without repacking and reverse: Qwen3.8 at 96 in / 64 out
python3 b7_widths.py <check-label> 64 92 128 511  # §4.59's 33 wide products per width, CPU agreement
python3 b7_cpu.py <new-label> --floor <check-label>  # 64 instead of 512 in a hybrid lab child
python3 b7_router.py <new-label>    # after ./b7-server --dense: six loads, selection and fallback only
# The integrated build: ./b7-server --preview, then b7_router.py <new-label> --preview and
python3 b7_widths.py <check-label> --preview 64 71 92 233 276 305 511 512
python3 b7_widths.py <check-label> --dense 64 71 233 276 305 511 512  # actual candidate, tool widths and edges
python3 b7_boundary.py <new-label> <check-label>  # check the two sides of 64 and 512 at the worker
python3 b7_agent.py <new-label> shipped clean  # shipped|dense|arm|preview|short|mtp|fast, clean|scroll|edit|edit-scroll, 1–3 rounds
python3 b7_dot.py <new-label>       # isolated CPU dot comparison
python3 b7_panel.py <check-label>   # after ./b7-server --arm: CPU graphs, bitwise then timing
python3 b7_cpu.py <new-label> --arm <check-label>  # require §4.70's 64 greedy ids
python3 b8.py <new-label>          # target-only width test: CPU and GPU, no draft
python3 b7_panel.py <check-label> --preview  # exact CPU library for the preview; --arm6 for the prior version
python3 b8.py <new-label> --panel <check-label>  # host-weighted verification with that library
python3 b8_mtp.py <new-label> <width-label>  # after ./b7-server --mtp: same target plus counters, off/MTP/MTP/off
# With §4.82's exact Qwen3.8-27B-DFlash2-Q4_K_M.gguf under ../deps/dflash2/, not ~/models:
python3 b8_mtp.py <new-label> <width-label> --dflash <mtp-label>  # two arms against those controls
python3 b8.py <new-label> --threads <width-label>  # four-wide native CPU verification only: four and six threads
python3 b6_return.py <new-label>    # title, eject, then both; one fresh temporary slot directory per case
# Integrated delivery build. --agent after the optional round count selects that build for b7_agent.
./b7-server --agent
python3 b7_range.py <new-label>     # all six wide projection formats across the limit, 50 µs ALL, then a trace
# Read gate1-qwen38-trace.log before a longer prompt.
python3 b7_panel.py <panel-check> --agent
python3 b8.py <new-label> --rewind <panel-check>  # exact next scores after a verified tail, live vs restored
python3 b7_widths.py <product-check> --agent 64 71 92 159 232 233 276 305 378 511 512
python3 b7_boundary.py <new-label> <product-check>
python3 b7_router.py <new-label> --agent  # with both options and without, includes model switches
python3 b7_cpu.py <new-label> --arm <panel-check>
python3 b7_agent.py <new-label> fast edit --agent   # preview = host panel; short = +64; mtp = +head; fast = both
python3 b6_return.py <new-label> title --agent --branch   # compare without --branch, also with --short --mtp
python3 b6_return.py <new-label> latest damaged truncated changed --agent --branch --short
# Both services already running and idle, no model loaded. Does not manage units or touch saved slots.
BENCH_ROUTER=agent python3 bench.py run <new-label>  # candidate clean + scroll; installed is live 8088
python3 b6_replay.py <new-label> warm --keep-tools  # warm|cold|fresh|race, optionally --scroll or --frames
# Omit --keep-tools for the failed summary-only control. --frames adds the cycle probe of §4.69.
python3 b6_context.py <new-label> 1536 --frames  # then 6400: retained system and tools after a side request
python3 b6_log.py results/b7/receipts-warm/replay.json results/b7/range-prefix-6400/context.json  # offline, JSON lines
python3 b3_kv.py <new-label> <product-check>  # Inkling; attention CPU checks, then f16/q8_0/q8_0/f16 on the same worker build
./b7-server --route             # separate b13019 build, narrow-route and the expert replay harness, not the preview
python3 b3_route.py <new-label>  # Qwen4; CPU, greedy, paired tool calls, then logged 511/512 assignments
# An optional earlier label reuses the verified products and complete arms with unchanged inputs and binaries.
# Current Qwen4 sysop loop. Use separate builds: never overwrite the governor used by the units.
cargo build --locked --release --manifest-path ../governor/Cargo.toml --target-dir ../deps/b7/gov-continuity
export BENCH_GOVERNOR="$PWD/../deps/b7/gov-continuity/release/a3i-governor"
./b7-server --continuity         # shipped stack plus expert replay support in the test executable only
python3 b6_loss.py <new-label> --startup  # disposable governor; no model or graphics workload
# For the following, both dashboards shown, installed governor up and router empty.
python3 b6_loss.py <new-label>            # actual private worker, disposable slots only, --no-texts
python3 b3_sysop.py <control> clean 512   # four fixed chat requests, one Qwen4 worker per floor
python3 b3_batches.py <new-label> <control> 128  # CPU checks, then one-sample placements, not timings
python3 b3_sysop.py <new-label> clean 128 128 512  # finish the two orders; use scroll for Chrome
python3 b3_sysop.py <new-label> cycle-scroll 128  # client and presentation join, --no-texts, not a speed arm
python3 b3_sysop.py report <control> <other-label> ... # offline; check equal inputs, answers and lengths
# Lab-only selector; don't set a global threshold on a multi-model installation.
./b7-server --b3
python3 b3_batches.py <new-label> <control> 128 --b3  # product agreement on this build
python3 b7_router.py <new-label> --b3                 # model switch, opt-out and custom floor
python3 b3_sysop.py <new-label> clean control host gpu gpu host control  # replace clean with scroll for Chrome
./b7-server --experts             # same worker plus CPU grouping, no new GPU path
python3 b7_panel.py <new-label> --experts   # compare each output before timing
python3 b3_sysop.py <new-label> scroll control panel panel control
./b7-server --local               # short host read without optional weight offload
python3 b7_panel.py <new-label> --local
python3 b3_sysop.py <new-label> scroll control local panel panel local control
BENCH_ROUTER=local-private python3 bench.py run <new-label>  # three models, clean and scroll; NO installed arm
unset BENCH_GOVERNOR
# After the paced CPU check above and a short greedy request, using a2 and icd from Build:
BENCH_BLOCKS=clean,scroll BENCH_ROUNDS=2 python3 bench.py tune small \
    "a2-system:lib=../deps/a2/server,VK_DRIVER_FILES=/usr/$icd,MESA_SHADER_CACHE_DIR=$a2/cache" \
    "a2-coop8:lib=../deps/a2/server,VK_DRIVER_FILES=$a2/pr6/$icd,MESA_SHADER_CACHE_DIR=$a2/cache"
# A3: stop a3i-llama; the saved parity routes are enough for replay.
python3 routes.py capture qwen4 mid  # refuses to overwrite results/routes/<model>.routes
python3 routes.py stats
python3 routes.py run replay control partial narrow
python3 routes.py dense dense control unpad pairs both
python3 routes.py rms
python3 routes.py attention       # gemma prompt, default then 8 and 4 rows
python3 routes.py depth           # same, full-context attention only at 32,768 cells
python3 order.py                  # A4: CPU-only generation graph order and structural fusions, Gemma and Qwen4
# A5: after the native checks in Build. Each takes optional model keys: small qwen4 mid.
python3 kv.py ppl                 # two chunks per cache; 256 rows per microbatch on Gemma, 512 on hybrid
python3 kv.py attention           # paced 512-token graphs and Gemma generation, 8,192 and 32,768 cells
BENCH_BLOCKS=clean BENCH_ROUNDS=2 python3 kv.py server  # 8,000 uncached tokens, then 256 / 192 / 96 generated
# A3 servers: same arguments as the recordings in results/routes/ (CLI writes results/bench/).
# The capture build with A3I_CAPTURE_ROUTES unset is the baseline.
for pair in qwen4:capture qwen4:partial-server qwen4:narrow-server mid:narrow-server mid:capture; do
    lib=${pair#*:}
    python3 bench.py tune "${pair%:*}" "$lib-short:lib=../deps/a3/$lib,tokens=516,n=64" \
        "$lib-one-k:lib=../deps/a3/$lib,tokens=1028,n=64" "$lib-full:lib=../deps/a3/$lib,n=64"
done
for lib in capture attention-server; do
    spec="lib=../deps/a3/$lib,c=65536,n=32,GGML_VK_PACE_TRACE_US=16000"
    python3 bench.py tune small "$lib-8k:$spec,tokens=8000" "$lib-32k:$spec,tokens=32000"
done
# Gemma with eight rows: keep both small windows visible. Use a fresh name.
python3 waits.py record repeat     # two 32,000-token requests; BENCH_ROUNDS and optional token count
python3 waitstats.py repeat        # use eight instead to analyze the archived traces
python3 waits.py gap gap-repeat    # registered pair and stopping rule, ../DOSSIER.md §4.42
python3 waitstats.py gap-repeat    # gap250 for the archived experiment
TILES_OPS=FLASH_ATTN_EXT TILES_CELLS=32768 python3 tiles.py <name>:"GGML_VK_FA_BLOCK_ROWS=16 ..."  # attention's shape, at a depth
python3 perop.py depth [small|mid|qwen4]  # attention alone with 8,192 to 65,536 cells of cache
PEROP_BACKEND=mvk python3 perop.py   # macOS: the same op lists on MoltenVK (kk: KosmicKrisp); tiles.py and `depth` take it too
python3 metal.py clock          # macOS: burn calibrated, back to back and with gaps, and the Metal server, with the GPU's clock beside
python3 metal.py ablate         # macOS: the parity request on Metal with one mechanism off at a time
python3 metal.py depth          # macOS: a context of 65,536 with prompts of 8k to 60k tokens, f16 and q8_0 cache
python3 metal.py mvk [small|mid|qwen4]  # macOS: Metal and MoltenVK on the parity request
python3 metal.py run <file> <model> <name>:<key=value,...> ...  # macOS: variants of your own, into results/metal/<file>.json
```

`llama-paced-clang`, for `parity.py hybrid-clang` only: the patched tree built as the Unsloth bundle
builds its CPU backend. Since 12-11 `../install.sh` builds `llama-paced` this way too; the rows
called `off`, `governor` and `hybrid-*` without `-clang` are from the gcc build it made before.

```sh
CC=clang CXX=clang++ cmake -S ../build-src -B ../build-a3i-clang -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_VULKAN=ON \
    -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF \
    -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DGGML_NATIVE=OFF -DGGML_OPENMP=ON -DCMAKE_PREFIX_PATH=$HOME/a3i/deps/prefix
cmake --build ../build-a3i-clang --target llama-server
mkdir -p llama-paced-clang/bin && rsync -a --delete ../build-a3i-clang/bin/ llama-paced-clang/bin/
```

`infer` uses Unsloth's bundled `~/.unsloth/llama.cpp/build/bin/llama-server` (b13019, Vulkan);
`gate1.py` uses it as "stock" and `llama-paced/bin/llama-server` as the patched build.
Keep the es2gears window visible: an occluded window gets no frame callbacks and reads as 0 FPS.
`gate0.py`, `gate1.py` and `gate2.py` start their own Chrome with a throwaway profile and remove it afterwards.
Keep the governor running and the dashboard open in Tern. For `tune` open `python3 console.py`'s
page before the run and unload any model in the installed router. A GPU halt or OOM kill stops
that server's arm; keep its rows and the error. Record the work beside the server, not just its speed.

### Private turn and recovery previews

With an empty, idle installation, the release governor still serving the dashboard, and
`BENCH_GOVERNOR` pointing at the private governor built above, run `./a3i-preview --continuity`
from `lab/` after `./b7-server --continuity`. Use `http://127.0.0.1:18735/v1` and the
dashboard on that port, not 8088, for test conversations. To exercise persistence, use
a **new** private `XDG_CACHE_HOME` and `--remember` (8 GiB). Use synthetic inputs only.
Ctrl-C closes both private processes. The normal endpoint and its saved slots are separate.

For **unqualified laboratory comparisons**, `./a3i-preview --qwen4 gpu` or `host` uses
`--b3`, `panel` uses `--experts`, and `local` uses `--local`. `gpu` lowers the verified
worker's floor to 128. `host` uses six threads below 512. `panel` groups four assignments
of the same expert at the original thread count. `local` adds the short offload restriction.
Each uses a fixed 8 ms budget, no persistent slots. Eligibility includes both Qwen4 shard
hashes and the 64 GB M1 Max. Do not put lab variables on a systemd unit. The installed
[Qwen4 opt-in](../README.md#qwen4-short-offload) selects only the 128 threshold,
with the usual governor idle policy. The lab router suppresses that opt-in so a
control stays a control. These profiles can change answers. Stop the preview to
go back to the installed worker.

`b3_sysop.py` names the input **result** by the next required action: `details`, `state`,
`answer`. The opening `inventory` call is in `task_s` but not `elapsed_s`. The latter
includes the gaps between returns. Each policy runs on a fresh worker. Numeric floors use
the shipped server. For named comparisons, include `local` to use that build for all arms,
otherwise `panel` selects the expert build; all other named arms use `--b3`. Reported
generation rates count intervals after sample one. Pool Chrome reports over the three
actual prompt intervals, not the periods of tool-call generation. Compare idle separately.

## Results

Taken 2026-12-06, unless a date is given, on a desktop that was in use, so runs differ; the dossier
says where.

| File | Taken | Notes |
|---|---|---|
| `results/mnemopi-scheduler.json` | 12-22 | Four disposable banks, interactive quit, concurrent workers, foreground deferral and automatic draining, ../DOSSIER.md §4.192 |
| `results/mnemopi-outbox.json` | 12-22 | Immediate transcript recall, failed and empty extractions distinguished, SIGKILL recovery without repeated inference, ../DOSSIER.md §4.191 |
| `results/mnemopi-deferred.json` | 12-22 | Native facts recalled after producer exit, one extraction across two drains, ../DOSSIER.md §4.190 |
| `results/muse-live.json` | 12-22 | Interrupted two-image edit on AC. Memory job switched models; all 12,405 saved tokens reused twice, ../DOSSIER.md §4.189 |
| `results/muse-vision.json` | 12-22 | Muse Glimmer 1.5 INT4, AC, private vision and chat libraries: correct image read, ../DOSSIER.md §4.188 |
| `results/air/l6/air-l6/C-*` | 12-21 18:41–18:51 | MacBook Air, L7's first change (`../DOSSIER.md` §4.182): arm C, arm A with the assistant head, by L6's rules on the owner's word; the Air on the ice pack, AC. Witness C pass (26.0 s). Harbor C **reject**, handed off at 209 s with `station = West Quay` (the display name), its fault reported. Relay C **pass, verified 267 s**, one edit. 15.5–15.7 t/s against A's 10.4–11.7, 60–77% of proposals taken; the first reply's thinking parted from A's at character 839 on an identical request. ≥58.6 FPS in all 82 whole windows; `Unevictable` 5,298 MiB at most, `MemAvailable` 94 at the least |
| `results/air/l6/air-l6/` (second sitting) | 12-21 18:00–18:38 | MacBook Air, L6's second sitting (`../DOSSIER.md` §4.181), as the row below, on the owner's word. Harbor B on the waiver of witness B: **reject**, 154 calls of an invalid `ctl.py` command until the 160-request limit at 528 s, no edit. Relay B on the waiver: **reject**, handed off at 392 s with a syntax error it reported, four of six edits failed to match. Relay A: **pass, verified 986 s**, 913 s of it generation with 26,362 bytes thought, the die 89–98 °C and the GPU at about 1,140 MHz. ≥58.4 FPS in all 240 whole windows; `MemAvailable` 63 MiB at the least, `Unevictable` 5,231 at most. `interview.json`: 8,890 tokens read, 1,445 written, 230 s; the answer is checked in §4.181 and stays private |
| `results/air/l6/air-l6/` | 12-21 17:45–18:00 | MacBook Air, L6's first sitting (`../DOSSIER.md` §4.180, §17.3; frozen in `results/air/l6-frozen.md` before the first request). AC, the Air on an ice pack, no browser, the panel widget showing the lab server, 0.29–0.84 other cores. Gemma at 32,768, Pi 1.10.0 in the box. Arm A as installed (thinking on by the server's default), arm B with the assistant head, `air-tools.ts` and thinking off. Witness A pass (32.7 s); Harbor A **pass, verified 268 s** after the brief, 11 requests, die 76→96 °C and the GPU 1,276→1,106 MHz; Aside A 9 of 10 (all correct, the log question 44.3 s), Aside B 10 of 10 (3.6–14.8 s); witness B failed on the reply's form (the tool call executable), so Harbor B is blocked. ≥59.2 FPS in all 59 whole windows; `MemAvailable` 119 MiB at the least, `Unevictable` 5,094 at most. Per trial `result.json`, `aside-A.json`, `aside-B.json`; Pi's events, the wire and the server logs stay in `results/.progress-work/air-l6/` |
| `results/air/spine.json` | 12-21 16:40–17:12 | MacBook Air, `spine.py` (`../DOSSIER.md` §4.172, §17.3 L5). AC, no browser, the panel widget showing the lab server, 0.81–1.22 other cores; the shipped preset (`c = 32768`, `lazy-mode = on`), a fresh load for each of four arms, in the order of this row. Twelve files of 23,000 tokens as a thread and as a spine. Gemma: thread 25,148 tokens read in 354.5 s, largest window 25,252, 10 of 12 listed; spine 28,227 in 274.3 s, largest window 4,309, its own findings carried 4 of 12. Qwen3.5-4B: thread 24,477 in 572.6 s, 12 listed, `MemAvailable` 71 MiB at the least; spine 27,395 in 539.8 s, 8 of 12 carried. Disproved by §17.3's rule (the spine read 12% more). ≥56.2 FPS in the first three arms; in the last the die was at 93–96 °C, the GPU's clock fell to 954–1,137 MHz in seven reads and four of 92 windows were under 52.5. `spine.log`, `spine-{small,qwen}-{thread,spine}-router.log`, `-governor.log` |
| `results/air/deep.json` | 12-21 15:58–16:23 | MacBook Air, `deep.py` (`../DOSSIER.md` §4.171, §17.3 L4). AC, no browser, the panel widget showing the lab server, 0.74–0.86 other cores in the reads. The shipped preset at `c = 65536`: 4,581 MiB pinned at the load, `Unevictable` 5,452 MiB at most, `MemAvailable` 121 at the least, no stop. Gemma, one document read on in rungs to 7,609 / 17,058 / 32,574 / 59,505 tokens: 111.1 / 75.5 / 51.9 / 34.2 t/s over each rung, 68 / 194 / 493 / 1,295 s from cold (derived), 11.5 / 10.2 / 8.7 / 6.7 t/s out; fifteen planted strings 36 of 36 exact; es2gears ≥55.4 FPS to 32,574 and under 52.5 from about 50,000 tokens (56 of 159 windows of the last rung). Unloaded and asked again: 5.35 s at 32,574 (slot 650 MiB), 4.77 s at 59,505 (1,092 MiB). `deep.log`, `deep-router.log`, `deep-governor.log` |
| `results/air/comeback.json` | 12-21 15:41–15:43 | MacBook Air, `comeback.py` (`../DOSSIER.md` §4.170, §17.3 L3). AC, no browser, the panel widget showing the lab server. A private router with the shipped preset (`lazy-mode = on`) and governor with a private slot cache; Gemma, the third turn of a 5,430-token conversation asked again: first token 0.13 s warm, 4.12 s after an unload, 3.65 / 3.66 s with the model file and the slot dropped from the page cache, 48.5 s cold; the warm reply each time. An unload: 0.4–0.5 s, 4.1 GiB back. `comeback.log`, `comeback-router.log`, `comeback-governor.log` |
| `results/air/decode-qwen.json` | 12-21 15:39–15:41 | MacBook Air, `decode.py qwen` (§4.170): the Qwen cells §4.169's run stopped before. Qwen3.5-4B, 256 tokens: 11.7–11.8 t/s with its own head (three proposals, 68% taken), 11.8–11.9 without; the same ids, 58.0–60.2 FPS. `decode-qwen.log`, `decode-qwen-governor.log`, `gate1-qwen-decode-qwen-{mtp,gpu}.log` |
| `results/air/decode.json` | 12-21 15:14–15:17 | MacBook Air, `decode.py` (`../DOSSIER.md` §4.169, §17.3 L2). AC, no browser, 0.49–1.07 other cores. **Stopped after 9 of 14 completions: the kernel killed the hybrid load** (`-ngl 0 -b 4096 -ub 4096`) at 5,779 MiB unevictable. Gemma at 16,384: 13.4–13.5 t/s on the GPU; with its assistant head and three proposals 18.2–18.3 t/s (73.6% of the time) and an edit in 56%; `ngram-mod` the edit in 58% and 37%; the same ids, ≥59.2 FPS. Qwen3.5-4B with its own head 12.0 t/s, no control. `decode.log`, `decode-governor.log`, `gate1-small-decode-{gpu,mtp,mod,cpu}.log`, `gate1-qwen-decode-mtp.log` |
| `results/air/lazy.json` | 12-21 14:51–14:55 | MacBook Air, `lazy.py` (`../DOSSIER.md` §4.168, §17.3 L1). AC, no browser, 0.54–0.62 other cores, backend `e793c687…`. Gemma at 16,384 through the governor at 8 ms, as shipped then with `--lazy-mode on`: the server holds 2,182 MiB less, the same 64 ids, 121–123 t/s in and 12.2–12.4 out in both; as shipped the per-layer table was in swap. Qwen3.5-4B's load lines: 3,927 MiB through Vulkan. Not disproved; one run. `lazy.log`, `lazy-governor.log`, `gate1-small-lazy-shipped.log`, `gate1-small-lazy-on.log`, `gate1-qwen-lazy-ledger.log` |
| `results/air/harness.json` | 12-21 14:51–14:55 | `harness.py` (§4.168, §17.3 L0): the first request of Pi 1.10.0 (1,345 tokens by Gemma's template) and omp 19.8.6 (10,851) from a fresh configuration, by part. Counts only; the bodies are not kept |
| `results/air/2026-12-21-layout.txt` | 12-21 | MacBook Air. `layout.py` on its three GGUF files with their sizes and sha256, headers only: 2,205 of Gemma E4B's 4,901 MiB are `per_layer_token_embd`, a lookup table; Qwen3.5-4B has `nextn_predict_layers = 1`; the Gemma assistant head is 41.9 MiB (`../DOSSIER.md` §4.167) |
| `results/fwstats/qwen4-prompt-12-20.log.gz`, `.request.json` | 12-20 22:00–22:02 | Battery, desktop in use, 102 s after boot with `asahi.debug_flags=281474976972800`. The firmware's statistics messages from the kernel log through one Qwen4 request of the owner's on the installed units (525 tokens read, 128 written): clock state, power, die temperatures, on time. `../DOSSIER.md` §4.120 |
| `results/wingsuit/vision-20261220.log` | 12-20 | AC, desktop in use; Qwen4 pointed to Dashboard on the public fixture, ../DOSSIER.md §4.118 |
| `results/wingsuit/mile-w1.json` | 12-21 | AC, desktop in use; public image admission, three scene interviews and Qwen4's revised proposal, ../DOSSIER.md §4.173 |
| `results/wingsuit/mile-w2.json` | 12-21 | Battery to AC, desktop in use; 26 simulated branches, one interruption and review, ../DOSSIER.md §4.174 |
| `results/wingsuit/mile-w3.json` | 12-21 | AC, desktop in use; nine upfront-snapshot cases and review against W2 C, ../DOSSIER.md §4.175 |
| `results/wingsuit/mile-w4.json`, `mile-w4-audit.json` | 12-21 | AC, desktop in use; rejected proposal and nine Qwen4 goals with the reference controller, ../DOSSIER.md §4.176 |
| `results/wingsuit/mile-w5.json`, `mile-w5-audit.json` | 12-21 | AC, desktop in use; six paired scope decisions, 91 repair checks and nine verified simulations with Qwen4's repaired controller, ../DOSSIER.md §4.177 |
| `results/wingsuit/mile-w6.json`, `mile-w6-audit.json` | 12-21 | AC, desktop in use; 5/6 direct and 5/9 conversational outcomes verified. One premature window goal blocked all three dependent branches, ../DOSSIER.md §4.178 |
| `results/wingsuit/mile-w7.json`, `mile-w7-audit.json` | 12-21 | AC, desktop in use; 12 paired decisions and three conditional replies. Four wrong simulated window changes with handles, none with ordered references, ../DOSSIER.md §4.179 |
| `results/wingsuit/mile-w8.json`, `mile-w8-audit.json` | 12-21 | AC, desktop in use; 2/6 matched requests alone and 5/6 after four exchanges. Three recoveries, 13 verified writes and no wrong window, ../DOSSIER.md §4.183 |
| `results/wingsuit/mile-w9.json`, `mile-w9-audit.json` | 12-21 | AC, desktop in use; 5/8 predecessor requests with structured positions, 4/8 with relations. Both missed all six references to earlier lists, ../DOSSIER.md §4.184 |
| `results/wingsuit/mile-w10.json`, `mile-w10-audit.json` | 12-21 | AC, desktop in use; controller scope 23/30, two-stage 15/30, three wrong simulated changes each, ../DOSSIER.md §4.185 |
| `results/wingsuit/mile-w11.json`, `mile-w11-audit.json` | 12-21 | AC, desktop in use; 4/6 historical requests, 9/20 overall. Seven wrong simulated changes including both withdrawals, ../DOSSIER.md §4.186 |
| `results/wingsuit/mile-w12.json`, `mile-w12-audit.json` | 12-21 | AC, desktop in use; 13/20 W11 replays and 18/18 fresh authorization branches, zero wrong writes, ../DOSSIER.md §4.187 |
| `results/run1/synthetic-compute-probe-only.json` | 17:21–17:25 | before es2gears was wired in |
| `results/run1/infer-small.json` | 17:26–17:32 | es2gears restarted per phase, so FPS is biased low; CPU prompts 3000 chars |
| `results/run1/synthetic-gears-started-under-load.json` | 17:35–17:39 | same bias |
| `results/synthetic.json` | 17:41–17:46 | final harness |
| `results/run2/infer-small.json` | 17:47–17:59 | full small-model matrix |
| `results/run3/infer-small-subset.json` | 18:00–18:03 | repeat of five configs |
| `results/vsync.json` | 18:04–18:13 | |
| `results/gaps.json` | 18:14–18:19 | |
| `results/clients.json` | 18:20–18:23 | |
| `results/ollama-*.json` | 18:23–18:28 | |
| `results/infer-mid.json` | 18:28–18:34 | |
| `results/gate0.json` | 19:29–19:43 | quiet desktop, no other Chrome; includes the pass/fail verdict |
| `results/gate0-dose.json` | 19:44–19:49 | |
| `results/gate1-sweep-small.json` | 20:55–21:12 | every node paced (`VK_PACE_ALL`), taken with the build before the unwaited path was added |
| `results/gate1.json` | 21:40–22:12 | final patch; includes the pass/fail verdict. An earlier small-model run was discarded: commands run during its clean block cost it frames (94–116 FPS where this one reads 109–118) |
| `results/gate1-nodes-small.json` | 22:13–22:16 | |
| `results/preempt/synthetic.json` | 12-07, to 15:29 | kernel booted with `asahi.debug_flags=281474976710656` (compute preemption on), as is every row below |
| `results/preempt/gate1.json` | 12-07 15:30–16:02 | full `gate1.py`; its server logs are beside it |
| `results/gate1-gap0-mid.json` | 12-07 16:09–16:47 | |
| `results/gap0-run1/gate1-gap0-small.json` | 12-07 16:47–17:09 | stopped by a time limit one cell short (LOW, 4 ms, Chrome scrolling) |
| `results/gate1-gap0-small.json` | 12-07 17:14–17:38 | complete repeat |
| `results/gate2-slots/gate2.json` | 12-07 18:23–18:51 | includes the pass/fail verdict; `gate2-governor.log` beside it is the governor's log of its switches (17.6 GB model only, the 5 GB run's was overwritten) |
| `results/gate2-split.json` | 12-07 21:00–21:45 | includes the verdict: fail on speed in 6 of 32 cells, 3 governor and 3 backend (`../DOSSIER.md` §4.11); `gate2-split-governor.log` |
| `results/gate2-speed.json` | 12-07 21:48–22:11 | no instruments, no verdict; `gate2-speed-governor.log` |
| `results/gate2-run1/gate2.json` | 12-07 22:47–23:24 | the governor that sets `VK_PACE_HEAVY_GRAPHS`, before it had idle detection; includes the verdict. A Chrome with two WebGPU pages was open beside it, and the paced prompt ran a third or more slower for it (`../DOSSIER.md` §4.12); `gate2-governor.log` beside it |
| `results/gate2.json` | 12-07 23:42–00:09 | the same with that Chrome closed and the governor as it is now, at `--idle-s 0`; includes the verdict. Two GPU timeouts as the run ended |
| `results/idle-budget.json` | 12-08 00:29–00:58 | no instruments |
| `results/idle-yield.json` | 12-08 00:58–01:27 | `idle-yield-governor.log` is the governor's log of its switches |
| `results/air/2026-12-10/gate2.json` | 12-10 22:24–22:55 | MacBook Air (M1, 8 GB, 60 Hz), `air.py` at 3 ms; Chromium; includes the verdict: fail on generation speed beside Chromium in 4 of 16 cells (`../DOSSIER.md` §4.14); `gate2-governor.log`, server logs beside it |
| `results/air/2026-12-10/gate2-decode-turns.json` | 12-10 22:56–23:25 | same machine, `air.py turns`; no instruments, no verdict; `gate2-decode-turns-governor.log` |
| `results/parity/asahi.json` | 12-11 11:27–12:41 | M1 Max under Asahi, `parity.py`: stock, LOW queue unpaced, governor; no probes, no verdict (`../DOSSIER.md` §4.15); `run.log`, server logs beside it |
| `results/parity/macos.json` | 12-11 14:28–15:08 | the same machine under macOS 27.2.1: stock Metal, Splash; `macos-run.log` (three attempts), `macos-preconditions.txt`, server logs; `table.md` puts both side by side |
| `results/parity/asahi.json` (hybrid rows) | 12-11 16:11–17:25 | `parity.py hybrid`: `hybrid`, `hybrid-off`, `hybrid-governor` added to the same file (`../DOSSIER.md` §4.16); `hybrid-run.log`, `gate1-*-parity-hybrid*.log`, `parity-hybrid-governor.log`. One GPU timeout at 16:18:28 |
| `results/parity/asahi.json` (clang rows) | 12-11 17:29–18:07 | `parity.py hybrid-clang`, a model at a time: `hybrid-off-clang`, `hybrid-governor-clang` on `llama-paced-clang` (`../DOSSIER.md` §4.16); `hybrid-clang-run.log`, `gate1-*-parity-hybrid-clang-a3i.log`, `parity-hybrid-clang-governor.log` |
| `results/perop/asahi.json` | 12-11 18:39–19:08 | `perop.py`: every op of the three parity models' graphs alone on Vulkan, unpatched b13019 (`../DOSSIER.md` §4.17); `asahi-run.log` (the first Inkling attempt stopped on a copy of no elements), `asahi-<model>.log` from `test-backend-ops`, `table.md`. `asahi-small-perf-logger.log`: the stock server with `GGML_VK_PERF_LOGGER=1` on gemma's parity prompt, one request |
| `results/perop/macos.json` | 12-11 20:46–20:59 | the same op lists on Metal, b13019, macOS 27.2.1, AC power, 12 minutes after boot (`macos-preconditions.txt`); `macos-run.log`, `macos-<model>.log`; `table.md` puts both boots side by side. `macos-mid-sched.log`: the Metal server with `GGML_SCHED_DEBUG=2` on Inkling, a 12-token request, cut to the first graph's splits and CPU nodes: every attention node is on the CPU |
| `results/bench/2026-12-11.json` | 12-11 22:20–22:35 | `bench.py run`: the installed setup as `install.sh` left it on 12-11 (3 ms, hybrid for the two large models); no verdict (`../DOSSIER.md` §4.18); `*.log`, server and governor logs beside it, as for every row of `results/bench/` |
| `results/bench/tune-<model>.json` | 12-11 22:36 – 12-12 02:13 | `bench.py tune`, entries by name: `b3`…`b16`, `off` (budgets, clean and scrolling, before the tile patch; `tune-budget*.log`), `gen-*` (Inkling, a 603-token prompt), `short-*` and `ub*`, `t4`, `t8` (gemma), `shipped`, `t6`, `t7`, `nohost*`, `ub*`, `tb2`…`tb6` (after the tile patch, at 8 ms; `tune-a.log` to `tune-d.log`). `b8` was run twice and the file keeps the second |
| `results/perop/tiles.json` | 12-11 23:40 – 12-12 00:47 | `tiles.py`: `base`, `lms` and `m256c` on every matmul op of 1% or more, `q-*` on those of 10% or more, `fa-*` on attention; `tiles.md`, `tiles-*.log`. The first run was stopped by a time limit during a setting with the large tile alone; 206 GPU timeouts at 23:50:07, recovered. `q-tm1tn1` is an invalid shape, not a result |
| `results/bench/2026-12-12-tiles.json` | 12-12 00:48–01:06 | `bench.py run` with `ggml-vulkan-honeykrisp-tiles.patch` in the build, budget still 3 ms |
| `results/bench/2026-12-12.json` | 12-12 02:14–02:31 | `bench.py run`: the tile patch, 8 ms, `-tb 4` on the two large models: the setup as shipped on 12-12; `table.md` puts the three labels side by side |
| `results/air/2026-12-12-warm/gate2.json` | 12-12 23:12–23:43 | MacBook Air, `air.py` with the setup of 12-12 (tile patch, 8 ms), begun 30 minutes after an earlier run, still warm; fail, 12 of 16 cells; not the quoted run (`../DOSSIER.md` §4.19) |
| `results/air/gate2.json` | 12-13 00:43–01:13 | the same, begun after an hour's rest: the run README.md and CHANGELOG.md quote; fail on gemma's generation in 4 of 16 cells (`../DOSSIER.md` §4.19); `gate2-governor.log`, server logs beside it |
| `results/air/gate2-decode-turns.json` | 12-13 01:13–01:30 | `air.py turns small`, the same setup; no instruments, no verdict |
| `results/metal/clock.json` | 12-13 16:31–16:39 | the M1 Max under macOS 27.2.1, 24 minutes after boot, Safari open (`macos-preconditions.txt`, `macos-sgx-ioreg.txt`): `metal.py clock`, `burn` alone and beside `frames`, then the Metal server, with `gpufreq` beside all of it (`../DOSSIER.md` §4.20); `clock.log` |
| `results/perop/macos-mvk.json` | 12-13 16:40–16:58 | `PEROP_BACKEND=mvk perop.py`: the op lists on llama.cpp's Vulkan backend through MoltenVK 1.4.2 (`../DOSSIER.md` §4.21); `macos-mvk-run.log`, `macos-mvk-<model>.log`; `table.md` now has up to four columns |
| `results/perop/tiles-mvk.json` | 12-13 16:58–17:07 | `tiles.py` on MoltenVK: `base` and `m256c` on every matmul op of 1% or more, `q-base`, `q-bs64`, `q-m512`, `q-m256c`, `q-wmiter1` on those of 10% or more, with the environments of `tiles.json`; `tiles-mvk.md`, `tiles-mvk.log` |
| `results/metal/mvk.json` | 12-13 17:08–17:19, 20:05–20:18 | `metal.py mvk`: the parity request on Metal and on MoltenVK, three models; then `run mvk <model> kk:bin=kk`, the same on KosmicKrisp (Mesa 26.3.2); `mvk.log`, `kk.log`, server logs |
| `results/metal/ablate.json` | 12-13 17:19–17:55 | `metal.py ablate`: Metal with one switch at a time, three models (`../DOSSIER.md` §4.22); `ablate.log`, server logs. `fusion.json` and `fusion-stats.txt` (17:55–17:57) are one round with `GGML_METAL_FUSION_DEBUG=1` |
| `results/metal/depth.json` | 12-13 17:57–18:26, 19:45–20:05 | `metal.py depth`: `-c 65536`, prompts of 8,000 to 60,000 tokens of `macos/corpus-long.txt`, f16 and `q8_0` cache, gemma and Qwen4; then the 8,000 and 32,000 rungs on MoltenVK as `mvk-8k`, `mvk-32k` (`../DOSSIER.md` §4.23); `depth.log`, `depth-mvk.log` |
| `results/perop/depth-macos.json`, `depth-macos-mvk.json` | 12-13 18:27–18:46 | `perop.py depth` on Metal and on MoltenVK: attention alone with 8,192 to 65,536 cells; `depth.md`, `depth-run.log`, `depth-<column>-<model>.log` |
| `results/metal/ctx.json` | 12-13 19:24–19:44 | the parity request on Metal at `-c 65536`. The rows taken with it, and a first pass of the MoltenVK depth rungs (18:48–19:24), ran with Homebrew's mesa newly installed and no driver named: the server spread the model over KosmicKrisp and MoltenVK, and they were discarded |
| `results/perop/macos-kk.json` | 12-13 20:21–21:00 | `PEROP_BACKEND=kk perop.py`: the op lists on KosmicKrisp; `macos-kk-run.log`, `macos-kk-<model>.log`. `tiles.py` on it was stopped unfinished and left no file |
| `results/metal/clock-powermetrics.json` | 12-13 21:05–21:13 | `metal.py clock` again with `sudo powermetrics --samplers gpu_power -i 500` beside it (`powermetrics-clock.txt`): each of `gpufreq`'s readings has powermetrics' for the same span. Begun 2 s after another job was killed; its `alone` calibration is off and those job times are not used (`../DOSSIER.md` §4.20) |
| `results/bench/clock.json`, `clock-<model>.json` | 12-13 22:03–22:16 | the M1 Max back under Asahi, the desktop in use by its owner: `bench.py clock`, vkprobe calibrated, back to back and with gaps, alone and beside es2gears, then the shipped setup on gemma and Qwen4, with `run.Power` beside all of it (`../DOSSIER.md` §4.24); `clock.log`, `clock-preconditions.txt`. `clock-first-pass/` is the same from 21:46–22:01, before the cores at work beside the load were recorded |
| `results/bench/tune-<model>.json` (`a0-*`) | 12-13 22:16–23:13 | `bench.py tune`: the shipped setup first and last, `GGML_VK_DISABLE_FUSION`, `GGML_VK_DISABLE_GRAPH_OPTIMIZE`, and for Qwen4 and Inkling `--cpu-moe` alone, with `--moe-cache-mib 8192` and with large batches on the GPU; Qwen4 all on the GPU with the two switches (`../DOSSIER.md` §4.25); `tune-a0.log`. gemma's rows on a quiet desktop, the others with the owner at work. Three GPU timeouts as Inkling's servers ended. `depth-8k` in `tune-small.json` (23:34) is one rung of `bench.py depth`'s ladder, run to try the mode |
| `results/perop/tiles.json` (`a0-*`, `fa0-*`) | 12-13 23:15–23:30 | `tiles.py` on the ops of 10% or more, the desktop in use: the base twice, the shipped shape, Metal's 64 × 32 block, and attention with 16 rows a block; `tiles-a0.log`. A third attention shape (`ROW_SPLIT` 4 with 16 rows) gave no answer for 13 minutes and left no entry; killing it cost 1,147 GPU halts (`../DOSSIER.md` §4.25) |
| `results/bench/depth-<model>.json` | 12-14 00:00–05:15 | `bench.py depth`, the desktop left alone overnight, a model at a time under a cap (gemma 100 min, Qwen4 90, Inkling 150): the parity request at a context of 8,192 and 65,536, then prompts of 8,000 to 60,000 tokens at 65,536, clean and beside the scrolling Chrome (`../DOSSIER.md` §4.26); `depth.log`, `depth-kernel.log`, server logs `gate1-<model>-depth-c8k.log`, `-c64k.log`. Qwen4's cap ended it in the Chrome block's last request. gemma loses the frame rate past 16,000 tokens in every pass, the hybrid models the first time a server goes to a depth. Two GPU timeouts as Inkling's first server ended |
| `results/bench/tune-<model>.json` (`thr-*`, `prof`) | 12-14 05:16–05:44 | `bench.py tune` on Qwen4 and Inkling, the desktop left alone: `-t 8` against `-t 6`, clean and with two cores taken (`BENCH_BLOCKS=clean,load`), `tune-threads.log`; then one request with `GGML_SCHED_DEBUG=2` and the pace counters read after it, `tune-prof.log` (`../DOSSIER.md` §4.27). Six threads generate 29% faster with the cores taken and no slower clean. `GGML_VK_PERF_LOGGER=1` aborted both servers at the first request (the end of `tune-threads.log`) |
| `results/air/gate2-budgets.json` | 12-13 10:09–10:20 | `air.py budgets qwen`, the same setup: 3 ms and 8 ms held 59–60 FPS beside Chromium at the same prompt speed (`../DOSSIER.md` §4.19); no verdict; `gate2-budgets-governor.log`, server log beside it |
| `results/bench/2026-12-14.json` | 12-14 09:19–09:37 | `bench.py run`, three minutes after a reboot, the desktop left alone for the run: the setup of 12-12 with `-t 6` for the two large models, shipped with it (`../DOSSIER.md` §4.28). Prompt and generation at 98–101% of 12-12's on the clean desktop at 118–120 FPS; the boot of 12-13 was what read slow that night. `2026-12-14-preconditions.txt`, `*.log` |
| `results/bench/tune-<model>.json` (`trace-*`, `boot2-*`, `base-*`, `par-*`, `est-*`, `ctl-*`, `probe-*`, `rounds-*`) | 12-14 09:48–12:47 | `bench.py tune` at depth on the same boot, the desktop in use, one pass on a new server each (`../DOSSIER.md` §4.29): the shipped cut at 32,000 and 60,000 tokens with the trace (`trace-32k`, `boot2-*`) and beside Chrome (`base-32k-scroll`); the parity request beside Chrome, shipped against the build that cut attention by its estimate (`par-*`); that build and the one that steered a part's workgroups (`est-*`, `ctl-16k`; builds on the way, not kept); what a part takes by its size (`probe-*`); attention in rounds, the lab patch `pace/attention-rounds.patch` of that commit (`rounds-*`). `tune-depth-trace.log`; the trace is in `gate1-<model>-tune-<name>.log`, and `gate1-small-tune-seed-60k.log` is the run that carried the number of parts over and was stopped |
| `results/round.json` | 12-14 16:51–16:53 | `run.py round`: `vkprobe round` with `round.comp` at local sizes of 16 to 256 and 0 to 48 KiB of shared memory a workgroup, and 24 KiB in grids of 3, 8 and 24 rows (`../DOSSIER.md` §4.30); `round.log`. The workgroups the GPU runs at a time depend on the shader |
| `results/bench/tune-<model>.json` (`cal-*`) | 12-14 16:15–17:06 | `bench.py tune` at depth on the pace patch as shipped that day, attention in rounds with the round measured on the same workgroups (`../DOSSIER.md` §4.30), built as `llama-pace-dev`; the desktop in use, a new server each, traced: gemma at 16,000 and 60,000 tokens, Inkling at 32,000, Qwen4 at 32,000 beside Chrome, then gemma at 32,000 with 8 ms and 16 ms taking turns over two rounds. `tune-rounds-cal.log` (the first run's last lines only, and not the Qwen4 run's output), `gate1-<model>-tune-cal-*.log`. `bench.py run` and gate 2 were not run with it |
| `results/spec/qwen4-{off,mtp1,mtp2,simple,mod}.json`, `qwen4-margins-off.json`, `qwen4-widths.json` | 12-16 23:45–12-17 00:06, 00:36–00:38 | `spec.py` (`../DOSSIER.md` §4.31): hybrid control, native head at one and two tokens, n-grams separately. Two rounds, `BENCH_BLOCKS=clean` for the n-grams, then the control with token scores and the two widths. `preconditions.txt`, `mtp2-kernel.log`, server logs alongside |
| `results/spec/{qwen4,mid}-{fixed,dflash,margins-fixed}.json`, `*-placement-*.json` | 12-17 00:07–00:30 | `spec.py` (§4.32): `BENCH_BLOCKS=clean`, two rounds without and with each Inco draft on the same build, control scores, and scheduler assignments on a small request (counts and one example per op and backend per graph). `fixed-kernel.log`, `fixed-fault.log`, server logs alongside |
| `results/spec/session-qwen4-20261217-*.json` | 12-17 00:30–00:36, 00:37–00:44 | `session.py` (`../DOSSIER.md` §4.33): two rounds beside Chrome on the shipped server, `003039` at a 96-token cap (edits cut short), `003736` at 512 (natural stops); server logs beside them. Slot files live only inside a private temporary directory during the run |
| `results/mesa/products.json`, `products.csv` | 12-17 13:29–14:03 | `mesa.py products` (`../DOSSIER.md` §4.34): 41 shapes checked against the CPU on five settings, then two rounds in opposite order. CSV includes §4.21's MoltenVK `m256c`. Build hashes and first checks in `preconditions.txt`, `smoke.log`, `mul-mat.log`. `uninitialized/` before the guard fix, `long-graphs/` before the 32-repeat limit; neither in the comparison |
| `results/mesa/asm-*.log`, `asm-*.txt.gz` | 12-17 14:03–14:04 | Compiler statistics, CPU comparison and disassembled instructions on gemma's gate. `sixteen` failed and was not timed. `stock` is Fedora without the tile patch, `eight` is its shipped tile |
| `results/mesa/token.json`, `barrier.json` | 12-17 13:48, 14:03–14:04 | `mesa.py --token` (`../DOSSIER.md` §4.35): two rounds per setting; `always` forces per-launch flushes, `full` restores the 20-bit barrier. `count-*.log` has the flush counts in two additional runs |
| `results/mesa/attention-*.log`, `*-paced*.log`, `smoke-*.json`, `tune-small.json` | 12-17 14:04–14:18 | `../DOSSIER.md` §4.36: cooperative attention crash and backtrace; with scalar attention the two private drivers against the CPU; Fedora vs PR on a short greedy request and `bench.tune` (output directory here instead of `results/bench/`), two rounds without and with Chrome scrolling. `kernel.log` covers all A2 runs |
| `results/routes/*.routes`, `occupancy.json`, `replay.json` | 12-17 14:42–14:55 | A3, Fedora 26.3.2 (`../DOSSIER.md` §4.37). One capture per hybrid model. `tail-*.log`: 65-token trials. `routes.py run`: CPU comparison then two rounds, the same selected expert IDs on each setting; all layers in `occupancy.json`. `preconditions.txt` includes the builds' hashes |
| `results/routes/dense.json`, `rms.json`, `attention.json`, `depth.json` | 12-17 14:57–15:04 | A3 (`../DOSSIER.md` §4.38). Dense 512-token products, then gemma's reductions and scalar attention. Two rounds per setting. `first-*.log` and the RMS and attention test logs include the shader compiler's counts |
| `results/routes/widths-{qwen4,mid}.json` | 12-17 15:04–15:21 | A3 (`../DOSSIER.md` §4.39). Two rounds of `bench.tune`, 516 / 1,028 / parity prompt, 64 generated each. `paced-*.log`: routed products against the CPU on the paced builds. `widths.log`, server logs beside it |
| `results/routes/heads-small.json` | 12-17 15:21–15:41 | A3 (`../DOSSIER.md` §4.40). `large-*.log`: paced CPU checks. Two rounds, 8k then 32k, trace at 16 ms. `gate1-small-heads-*-8k.log` includes both depths per server. `kernel.log` covers §4.37–§4.40 |
| `results/waits/eight.json`, `eight-stats.json` | 12-17 15:56–16:04 | A3 (`../DOSSIER.md` §4.41). Eight-row Gemma, two uncached 32k prompts. `eight.queue.gz` and `eight.frames.gz`: all queue and presentation records, including warm-up on the queue. `waitstats.py` checks paced counts against the control file; `by_lead_us` samples before the predicted refresh. Build, server, kernel and run logs beside them |
| `results/waits/gap250.json`, `gap250-stats.json` | 12-17 16:14–16:23 | A3 (`../DOSSIER.md` §4.42). Same traces with `wide-gap.patch` after `waits.patch`. Control then 250 µs between wide-head parts. Stopped after the first pair: 81.4 FPS at 98.7% of control speed. Budget and verdict in `gap250.json` |
| `results/order/order.json`, `{small,qwen4}.tsv.gz` | 12-17 16:27 | A4 (`../DOSSIER.md` §4.43–§4.44). Columns 1–3: node IDs in original, Vulkan and Metal order. Remaining columns describe the original node (−1: absent or external input). `conflicts` uses Metal's range check without fusion, `alloc_deps` counts distinct lifetime edges requested. Structural counts are not runtime fusion counters. Model and build logs beside them |
| `results/kv/{small-check,attention}.log`, `ppl-<model>.json` | 12-17 16:37–16:46 | A5 (`../DOSSIER.md` §4.45). Native `q8_0` attention, 450/450; then two chunks of perplexity per cache. `ub512/` is the aborted Gemma f16 run before lowering the scoring microbatch. `preconditions.txt`, individual score logs alongside |
| `results/kv/ops-<model>.json` | 12-17 16:46–16:49 | A5 (§4.45). CPU checks, two rounds in opposite order on the shipped Vulkan library. `counts` lists op, prompt and generation multiplicities; a windowed op is timed once per pass and reused at both depths. `ops-*.log` |
| `results/kv/fit.log`, `fit-one.log` | 12-17 16:42, 16:57 | A5 (§4.46). Metadata-only projections for both cache types at all four capacities. The second matches the server's output limit. Not measurements on smaller Macs |
| `results/kv/kv-<model>.json` | 12-17 16:49–17:12 | A5 (`../DOSSIER.md` §4.47). `paired.log` through f16 Qwen4; `qwen4-kernel.log`, `teardown.txt` and `recovery.log` for the timeout between arms. `hybrid.log` for the remaining cells: `kv.server('qwen4')` with `TYPES=('q8_0',)` only, then `kv.py server mid`. `gate1-*-kv-*.log`, `after.log` |
| `results/bench/2026-12-17.json`, `2026-12-17-mesa2628.json`, `2026-12-17-b.json` | 12-17 18:23–19:52 | B2's driver A/B (`../DOSSIER.md` §4.49): `bench.py run` on Mesa 26.3.2, with `BENCH_ICD=deps/mesa-26.2.8/asahi_icd.json` (Fedora's 26.2.8 from Koji, unpacked), and on 26.3.2 again; a boot of 16 minutes to start, no suspend, no halt until 19:31. The drivers read within 3% of each other; all three arms 72–85% of 12-14's prompt. `*.log`, `gate1-*-bench-2026-12-17*.log`, `bench-*-governor.log` |
| `results/mesa2628/` | 12-17 18:55–20:50 | B2 (`../DOSSIER.md` §4.49): `test-MUL_MAT.log`, `test-FLASH_ATTN_EXT.log` (the shipped backend through 26.2.8 against the CPU, all pass); `calibrate.log`; `synthetic-2632.json`, `synthetic-2628.json` (`run.py synthetic`, the probe on each driver); `tiles.log` (`b2-m256c*` in `perop/tiles.json`); `tune-small-ctx-*.log` and `tune-small-ctx-1.json` (8,192 against 65,536, the second set in `bench/tune-small.json`); `idle-cooldown.log` (idle power and fans for five minutes) |
| `results/tern/`, `t-m256c-*` in `results/perop/tiles.json`, `results/bench/2026-12-17-still.json`, `still` in `bench/tune-small.json` | 12-17 21:00–21:30 | What kept the GPU busy (`../DOSSIER.md` §4.50): `a3i-damage.sh` loads `a3i-damage.js` into KWin and prints each window's damage over ten seconds beside the GPU mailbox's interrupt rate (`a3i-recv.py` takes the script's answer over D-Bus); `tiles.log`, the nine products with Tern's motion on, off and capped at 30 frames a second; then gemma through the installed units and `bench.py tune small still` with Reduce Motion on: 329.3 / 19.8 and 323.0 / 20.0 t/s |
| `results/bench/2026-12-17-c.json`, `still-32k` in `bench/tune-small.json` | 12-17 21:29–22:15 | B2 closed (`../DOSSIER.md` §4.51): `bench.py run` with Reduce Motion on in the terminal, at 65,536: 322.1 / 20.0, 109.1 / 7.5 and 206.1 / 15.2 t/s clean at 118, 114 and 111 FPS, 96–98% of 12-14's prompt. Qwen4's rows are from a second call (`bench.py run 2026-12-17-c qwen4`): the first lost its server to the kernel's OOM killer, the router still holding Inkling, which `bench.py` now unloads. gemma at 32,000 tokens: 171.1 t/s at 93 FPS. `gate1-*-bench-2026-12-17-c*.log`, `gate1-small-tune-still-32k.log` |
| `results/gate0-2026-12-17.json`, `.log` | 12-17 19:53–20:07 | `gate0.py` on the 12-17 boot (`../DOSSIER.md` §4.49), with compute preemption, unlike `gate0.json`: pass in all seven blocks |
| `results/metal/qwen38.json` | 12-18 14:11–14:52 | macOS, `metal.py run qwen38 qwen38 metal gen:n=512 r6k:… r13k:… r23k:…`: Qwen3.8 27B UD-Q4_K_XL on Metal, the parity request and prompts of 6,575, 12,795 and 23,184 tokens at 32,768 (`../DOSSIER.md` §4.55); AC except for about two minutes at the start, no measurable effect. `machine.power` and `qwen38-preconditions.txt` are startup readings. Tern open, Splash idle with the model loaded; `qwen38.log`, two server logs |
| `results/bench/tune-qwen38.json` | 12-18 17:58–20:21 | B6, Asahi, AC, lab dashboard in Tern. `bench.py tune qwen38`, two rounds per cell, 22 uncached requests (§4.57 of `../DOSSIER.md`). At 8,192 hybrid 36.5 / 3.4 t/s, all GPU 35.9 / 5.0 but 75 FPS generating. At 23,184 tokens the GPU read in 842.4 s without Chrome and 922.0 s scrolling. No new halt or OOM kill. `qwen38-asahi.log`, `qwen38-preconditions.txt`, `gate1-qwen38-tune-*.log` |
| `results/asahi-bless/transcript.txt`, `server.log` | 12-18 16:31–16:49 | Not a lab run (`../DOSSIER.md` §4.56): the owner's Pi sessions on the installed setup, the first boot back from a macOS update that had made macOS the default volume. Gemma E4B answered wrongly from GRUB's settings; Qwen4 35B-A3B found `ksshaskpass` for `sudo -A` and `asahi-bless`, and set `alx` as the boot volume: 18 commands in 15 min, 10,114 tokens generated at 15.0 t/s (13.7–16.3), desktop in use, no frame counter |
| `results/metal/console-test.json`, `gate1-small-console-test-*.log` | 12-18 15:30–15:32 | macOS, `METAL_ROUNDS=2 metal.py run console-test small metal s:c=32768,tokens=16000,n=256`, started by the owner to try `console.py` with it open in a browser: gemma E4B on Metal, 844.0 / 792.9 t/s prompt and 51.7 / 48.5 generation on the parity prompt (6,792 tokens) at 116–118 FPS, 585.2 / 591.0 and 46.2 / 45.2 on 16,000 tokens with the worst windows at 104.7 and 91.6 FPS in prefill; on AC. The run of 15:26 before it, the console's first, was written over by this one |
| `results/slots/depth.json`, `depth-run.log`, `depth-units.log` | 12-17 23:31 – 12-18 01:31 | B1 step 1 (`../DOSSIER.md` §4.53): `slots.py` on all three models at prefixes of 16,000 and 60,000 through the installed units, clean desktop, nobody at it. A return of 60,000 tokens: first token 4.4 / 19.4 / 15.3 s restored against 535.5 / 1,075.8 / 735.4 s cold, worst window 115–117 FPS against 28 / 71 / 106; no GPU halt; a branch at half the prefix reused nothing. `smoke.json`, `smoke-units.log`: its 2,000-token try on gemma (12-17 23:05), after the governor's `autoload=false` fix |
| `results/slots/b6-smoke.log` | 12-18 20:44 | B6 (`../DOSSIER.md` §13.1). Short Gemma E4B chat through a private router and governor: title, return from RAM, rewrite, immediate return from disk after eject, overlapping requests. Start and session ids, counts and times from `/a3i/requests` in completion order. Correctness only, no frame probe |
| `results/b7/first-build/`, `results/b7/traced/` | 12-18 21:01–21:02 | B7 (`../DOSSIER.md` §4.58). `b7.py traced --server`: four CPU matches on each of four settings. Native matrix instructions on the PR; same four greedy tokens and B6 counts on the PR and Fedora. `smoke.json`, per-op and server logs, `coop8-small.log.gz` disassembly. First check on AC stopped at the missing server trace; level 4 on battery passed. No frame or speed comparison |
| `results/perop/qwen38/`, `perop/qwen38.ops` | 12-18 21:11–21:21 | B7 (`../DOSSIER.md` §4.59). Fedora, AC, 0.32 other cores timing. 142/142 CPU matches. Products 88.8% of the 512-token Vulkan sum and 78.4% of the token. `asahi.json`, `table.md`, `placement.json`, `*.nodes` and raw logs. Hybrid ran 493 wide products on Vulkan and all generation on CPU. No driver comparison or frame probe |
| `results/b7/qwen38-products/` | 12-18 21:28–21:36 | B7 (`../DOSSIER.md` §4.60). AC, 0.28–1.10 other cores timing. 19 products × four settings, all CPU matches, two timing rounds in opposite orders. Weighted means 11,714 / 11,474 / 10,802 / 8,755 ms: `coop8` 1.338× Fedora, 1.234× PR scalar. `products.json`, `products.csv`, input lists, dispatch and harness logs. No server or frame run |
| `results/b7/qwen38-turn/` | 12-18 21:47–22:10 | B7 (`../DOSSIER.md` §4.61). AC. Fedora then `coop8`, more CPU work beside the PR. Greedy IDs agreed. Two rounds each without and with scrolling Chrome: faster prompt on the PR, desktop below the bar on both. `turn.json`, `run.log`, `gate1-qwen38-{greedy,bench}-*.log` |
| `results/b7/qwen38-queue/` | 12-18 22:41–22:42 | B7 (`../DOSSIER.md` §4.62). One Fedora trace on AC, 0.19 other cores. 508 + 4 uncached in, 96 out. Both control counts agree. 17 stock submits per decode step, long gaps before the final spin on all 95 steps. `smoke.json`, `queue.gz`, `frames.gz`, `stats.json` and logs. `python3 b7_stats.py qwen38-queue` for offline analysis |
| `results/b7/qwen38-barrier/` | 12-18 23:00–23:04 | B7 (`../DOSSIER.md` §4.63). AC, 0.32–0.37 other cores timing. Same PR, default vs full barrier. 40/40 CPU matches, identical scalar vector dispatches. Weighted generation products 174.38 / 177.37 ms (+1.72%). `products.json`, `products.csv`, input lists and raw harness logs. No server or frame measurement |
| `results/b7/qwen38-q5/` | 12-18 23:17–23:18 | B7 (`../DOSSIER.md` §4.64). AC, 0.32–0.33 other cores timing. PR default barrier, same binary. 12/12 CPU matches. Four adjacent q5_K reads cut weighted time from 90.69 to 71.16 ms (−21.5%) on six shapes. `products.json`, `products.csv`, inputs, logs, AGX assembly and dispatches. No server or frame measurement |
| `results/b7/qwen38-qualify/` | 12-18 23:33–23:35 | B7 (`../DOSSIER.md` §4.65). AC, 0.31–0.41 other cores. 34/34 CPU checks including tails, views and strides. 27 greedy IDs matched through EOS. All 5,174 q5_K decode dispatches took the intended path per arm. `qualify.json`, `check.ops`, `layouts-*`, `gate1-qwen38-greedy-*.log.gz`, `run.log`. Correctness only |
| `results/b7/qwen38-speed/`, `results/b7/qwen38-speed-finish/` | 12-18 23:51–23:57 | B7 (`../DOSSIER.md` §4.66). Four untraced servers, 0.33–0.37 other cores. First control started on battery, AC input during the arm; remaining three on AC. First directory: original B6 analysis error and full control. Second: offline join of that control and three remaining requests, no repeat. `speed.json`, `frames-*.gz`, probe, server and run logs. Packed q5_K generation +11.0% / +10.9%, worst 48.4 / 48.7 FPS generating. Speed passed, desktop failed |
| `results/b7/qwen38-cdm/` | 12-19 00:17–00:19 | B7 (`../DOSSIER.md` §4.68). `b7_queue.py qwen38-cdm --cdm`, one request on AC, 0.38 other cores. Both Tern dashboards open, panes out of view at start and end. PR, original q5_K. 1,615 stock compute commands, median 12.122 ms; median gap 41 µs. Worst generation 113.7 FPS, 235 late and none long of 1,937 probe intervals. `smoke.json`, `stats.json`, `cdm.gz`, `queue.gz`, `frames.gz` and logs. Not a speed comparison |
| `results/b7/qwen38-cycle/` | 12-19 00:34–00:35 | B7 (`../DOSSIER.md` §4.69). Same server, native timestamps plus `cycles.gz`, `cycle.json`. AC, 0.35 other cores, both dashboard panes shown before and after. 721 discards, 4,615 presentations. All 281 late generation updates sent before the predicted refresh; 114.5 FPS worst generating, 114.8 idle. No long generation gaps |
| `results/b7/qwen38-host/` | 12-19 00:37–00:43 | B7 (`../DOSSIER.md` §4.70). `cpu.json`, six server logs and `run.log`. AC, 0.55–0.67 other cores. Hybrid / CPU repack / plain CPU, then reverse. CPU repack saved 8.2 s of prompt work on 96 tokens, no similar gain generating. Same greedy ids within but not across arms |
| `results/b7/qwen38-short-check/`, `results/b7/qwen38-floor/` | 12-19 00:43–00:47 | B7 (`../DOSSIER.md` §4.71). AC, 0.27 other cores on 132 CPU checks, 0.71 / 0.63 on 96 uncached in, 64 out. Hybrid offloading from 64: 20.09 / 20.47 s, 40.6 / 39.8% sooner, worst 114.8 FPS. `widths.json`, `check.ops`, `cpu.json` and logs |
| `results/b7/dense-select/` | 12-19 00:53–00:55 | B7 (`../DOSSIER.md` §4.72). AC, 0.31–1.55 other cores. Actual private router workers: 64 for the opted-in Qwen3.8 hybrid, 512 for all three shipped models and with the option off, 256 with a custom threshold. `selection.json` and logs. No speed comparison |
| `results/b7/dense-tool-check/`, `results/b7/dense-edges/` | 12-19 01:00–01:05 | B7 (`../DOSSIER.md` §4.73). AC, 0.34 / 0.39 other cores. 231 CPU matches on the new binary including all four wide tool batches. Checkpoint and pace counts for 63, 64, 511 and 512 in the selected worker. `widths.json`, `boundary.json`, test inputs and logs |
| `results/b7/agent-{base,dense}[-scroll]{1,2}/` | 12-19 00:55–01:24 | B7 (`../DOSSIER.md` §4.74). `agent.json`, router, governor and run logs. AC, 0.51–1.42 other cores. Identical rendered histories, 24 correct replies. Faster returns with short offload, neither path passed desktop. Two rounds per condition |
| `results/b7/dot-1/`, `results/b7/panel-1/`, `results/b7/panel-symbol/` | 12-19 01:07, 01:26–01:27 | B7 (`../DOSSIER.md` §4.75). AC, 0.79 / 0.20–0.52 other cores. `dot.json`, `probe.patch`, `panel.json`, the initial library lookup failure and logs. 7,168 bitwise matches on the two vector reductions and 448,713 on the complete CPU graphs with the panel off and on |
| `results/b7/host-arm/`, `results/b7/agent-arm1/` | 12-19 01:27–01:29 | B7 (`../DOSSIER.md` §4.76). AC, 0.74 / 0.71 other cores. Same 64 greedy ids on both servers, shorter CPU reads. `cpu.json`, server and run logs. The next preflight stopped at the console's recognition of a recent earlier log before starting any server |
| `results/b7/verify-widths/`, `results/b7/verify-control/` | 12-19 01:36–01:45 | B8 (`../DOSSIER.md` §4.77). AC, 0.32–0.37 other cores. First preflight error, then 203 CPU matches, 497 products on each requested device per pass. Original CPU width two cost 2.33 single steps; GPU 1.61. `widths.json`, `verify.ops`, placement, test and timing logs |
| `results/b7/agent-arm-{clean,scroll}1/` | 12-19 01:30–01:36 | B7 (`../DOSSIER.md` §4.78). First ARM panel on one pair of tool returns per condition. AC, 0.62–1.07 other cores. Correct answers, still under the frame bar |
| `results/b7/{panel-q6,host-q6,panel-plane,panel-all-planes,preview-link,preview-panel}/` | 12-19 01:46–01:55 | B7 (`../DOSSIER.md` §4.78). AC, 0–1.09 other cores. q6_K extension, greedy check, constant shifts then final CPU build. `panel.json`, `cpu.json`, logs and first unroll patch. All 598,284 CPU outputs matched in every comparison |
| `results/b7/verify-{arm6,preview}/` | 12-19 01:49–01:57 | B8 (`../DOSSIER.md` §4.79). AC, 0.32–0.45 other cores. Same width-one differences as the control; preview break-even 2.26 tokens at four, 4.28 at eight. `widths.json`, scheduler log and native outputs |
| `results/b7/preview-{products,edges,select,greedy}/` | 12-19 01:57–02:06 | B7 (`../DOSSIER.md` §4.80). AC, 0.27–0.75 other cores. Integrated CPU and Vulkan libraries, 264 CPU matches, four boundary and six selection checks, 64 identical greedy ids in both controls. `widths.json`, `boundary.json`, `selection.json`, `cpu.json`, test inputs and logs |
| `results/b7/native-mtp/` | 12-19 02:08–02:18 | B8 (`../DOSSIER.md` §4.81). AC, 0.53–0.84 other cores. Qwen3.8 embedded head vs off; identical edit and code ids, tool call correct, prose parted at token index 5. `mtp.json`, driver and worker logs |
| `results/b7/matched-dflash/` | 12-19 02:18–02:23 | B8 (`../DOSSIER.md` §4.82). AC, 0.61–0.89 other cores. Same target by hash, Inco DFlash2 on CPU. Two rounds, no gain over MTP across matched work. `mtp.json` and logs |
| `results/b7/{verify-threads,edit-products,edit-check}/` | 12-19 02:23–02:24 | B8 (`../DOSSIER.md` §4.83). AC, 0.34–0.49 other cores. Six threads on the four-wide verifier, same recorded logits summaries, 79.5% of four threads' time. Console preflight stop and 33 CPU matches at 159. `widths.json` and logs |
| `results/b7/title-control/` | 12-19 02:24–02:31 | B6 (`../DOSSIER.md` §4.84). AC, 0.59–0.67 other cores. Title followed by eject lost a 407-token conversation that either alone kept. One diagnostic each. `return.json`, router, governor and run logs |
| `results/b7/edit-{shipped1,preview1,mtp1,fast1,fast2}/` | 12-19 02:31–02:37 | B8 (`../DOSSIER.md` §4.85). AC, 0.49–0.58 other cores. Streamed 163-token edit on fresh private workers, 133 out, exact file every time. `agent.json`, router, governor and run logs |
| `results/b7/final-{panel,products,edges,select,greedy}/`, `agent-edit-{fast1,fast2,mtp1,fast-scroll1}/` | 12-19 02:39–02:54 | Integrated agent build (`../DOSSIER.md` §4.86). AC, 0–1.67 other cores. CPU, Vulkan, boundaries, preset changes, fallback and greedy checks. Same 133-token file through the generation pool. Per-arm JSON, inputs and logs |
| `results/b7/branch-{plain1,title1,max1,safety}/`, `mtp-tool-frontier/` | 12-19 02:54–03:06 | B6 (`../DOSSIER.md` §4.87). AC, 0.48–0.62 other cores. Recovered 407 tokens after title then eject; latest, changed and two damage cases. Failed combined MTP return and the live checkpoint that explains it. `return.json` or `agent.json`, logs |
| `results/b7/{agent-base-scroll3,recovery-64,drain-clients,egl-drain}/` | 12-19 03:07–03:19 | Safety stop (`../DOSSIER.md` §4.88). AC, 0.27–0.97 other cores. Third shipped scroll control: two halts after answer, before model unload. Kernel log, failed arm, small recovery check, first readiness stop and three acknowledged client exits. `agent.json`, `widths.json`, `clients.json`, logs |
| `results/b7/engine-{panel,rewind,products,edges,select,frontier}/` | 12-19 03:19–03:27 | B6/B8 (`../DOSSIER.md` §4.89). AC, 0.13–1.05 other cores. Same CPU and GPU by hash. 993,280 next scores after rollback, checks at both thresholds, selection and recovery of a 407-token prefix behind a title with real MTP. JSON, inputs and logs |
| `results/bench/*2026-12-19-agent*` | 12-19 03:27–03:53 | Cold regression (`../DOSSIER.md` §4.90). AC, 0.45–1.23 other cores. 27 cold answers, three models, three blocks. Candidate and installed units both below desktop bars. JSON, router and governor logs and scoped journals |
| `results/b7/preview-launch/` | 12-19 03:54–03:59 | `../DOSSIER.md` §4.91. Private launch in both configurations, actual chat and dashboard, 193 of 194 from disk after restart, cache deletion and return to live service. Logs and screenshots, no saved slots committed |
| `results/b7/preview-update/install.log` | 12-19 04:02 | `../DOSSIER.md` §4.92. Local origin, isolated update and rollback, installer re-execution both ways, launcher present then absent. `--no-build`, no service changes |
| `results/b7/agent-base3/`, `engine-fast-{clean,scroll}{1,2,3}/` | 12-19 03:59–04:11 | `../DOSSIER.md` §4.93. AC, 0.69–0.90 other cores. Third clean control and all six candidate sequences. Two earlier control pairs in §4.74, third scroll control failed after its answer (§4.88). `agent.json`, router, governor and run logs |
| `results/b7/edit-shipped*`, `engine-edit-fast*` | 12-19 04:11–04:26 plus §4.85's first shipped clean row | `../DOSSIER.md` §4.94. AC, 0.57–0.89 other cores. Three rounds each, same whole file with the right change. `agent.json`, router, governor and run logs |
| `results/b7/engine-{continuity,one-slot,safe,state-eject,greedy}/` | 12-19 04:26–04:40 | `../DOSSIER.md` §4.95. AC, 0.60–0.85 other cores. Final fallback, title continuation, changed question, two damaged records, comparison to RAM and exact greedy control. `return.json`, `cpu.json` and logs |
| `results/b7/fast-{single,double}{,-scroll}{1,2,3}/` | 12-19 04:41–04:59 | `../DOSSIER.md` §4.96. AC, 0.65–0.86 other cores. Three matched returns each, title then eject on the final MTP + short setup. 407 reused with both states, zero with the primary alone. `return.json` and logs |
| `results/b7/agent-panel-{clean,scroll}{1,2,3}/` | 12-19 04:59–05:14 | `../DOSSIER.md` §4.97. AC, 0.70–0.97 other cores. Same tool inputs and counts, final ARM products alone, original threshold, no draft. `agent.json` and logs |
| `results/b7/gate4-{warm,cold}/`, `receipts-*/` | 12-19 05:14–05:43 | Gate 4 and B9 (`../DOSSIER.md` §4.98). AC, 0.73–0.94 other cores. Missing tool evidence, fixed replay, concurrent title, Chrome and the two handoff shapes. `replay.json`, logs, raw `cycles.gz` and `frames.gz` with the probe |
| `results/b7/{gate4-prefix-1536,range-check,range-paced}/` | 12-19 05:43–05:59 | `../DOSSIER.md` §4.99. AC. Failed 5,991-token prompt, range-bound and cold-grid comparisons (0.44–0.57 other cores in the checks). `context.json`, two `range.json`, CPU cases, traces, `cycles.gz` and `frames.gz` |
| `results/b7/range-prefix-1536/` | 12-19 05:59–06:04 | `../DOSSIER.md` §4.99. AC, 0.64 other cores. Repaired the abort on the exact 5,991-token case; crossed the retention boundary at 6,136. `context.json`, two worker sessions and presentation traces |
| `results/b7/range-prefix-6400/` | 12-19 06:04–06:23 | Gate 4 at depth (`../DOSSIER.md` §4.100, with the preceding row). AC, 0.60 other cores. A 25,433-token opening, disk extension, title and compaction on either side of 25,584. `context.json`, logs and raw presentation traces |
| `results/bench/*2026-12-19-range*` | 12-19 06:23–06:50 | `../DOSSIER.md` §4.101. AC, 0.55–1.08 other cores. All 27 cold requests on the corrected preview and installed controls. JSON, router and governor logs and scoped journals |
| `results/b7/{range-products,safe-products,range-edges,range-select,range-panel,range-rewind,range-greedy,range-launch,preview-update}/` | 12-19 06:50–07:05; source rollback earlier | `../DOSSIER.md` §4.102. AC, 0.11–0.86 other cores. Console preflight refusal, 363 CPU comparisons, four boundaries, six loads, host and restore scores, two default greedy continuations, preview chat and restart, isolated installer log |
| `results/b7/range-fast-{clean,scroll,edit-scroll,edit}/` | 12-19 07:05–07:18 | `../DOSSIER.md` §4.103. AC, 0.61–0.94 other cores. Corrected preview, three rounds each, 24/24 correct tool and edit responses. `agent.json`, `run.log` and private governor and router logs |
| `results/b7/range-{return,single}{,-scroll}/` | 12-19 07:18–07:34 | `../DOSSIER.md` §4.104. AC, 0.67–0.91 other cores. Return on the corrected preview: 407 reused instead of zero. `return.json` and private worker logs; no slot files |
| `results/b7/inkling-cached/` | 12-19 07:34–07:47 | B3 (`../DOSSIER.md` §4.105). AC, 0.68–0.81 other cores. Inkling path recall then a warm 254-token read and full file edit, both KV formats in both orders. `kv.json`, four CPU cases and worker logs |
| `results/b7/{route-crossover,route-router,route-batches}/` | 12-19 07:48–08:05 | B3 (`../DOSSIER.md` §4.106). AC, 0.69–1.03 other cores during calls. Qwen4 recorded routes, greedy check, two early stops and both orders through 2,048. `route.json`, worker logs and `gate1-qwen4-placement.gz` |
| `results/b7/range-{cold,warm}{,-scroll}/`, `results/b7/gate4-turns.jsonl` | 12-19 08:05–08:19 | `../DOSSIER.md` §4.107. AC, 0.78–0.95 other cores. Nine fixed turns with and without reuse, with and without scrolling. `replay.json` and logs; offline ledger includes earlier Gate 4 cases and failures |
| `results/b7/range-mtp-edit{,-scroll}/`, `results/b7/preview-exit/live.log` | 12-19 08:19–08:26 | `../DOSSIER.md` §4.108. AC, 0.66–1.02 other cores. Six exact edits with embedded drafting alone. No paced submits, frames below the bar. Last live service and slot metadata check |
| `results/b7/{sysop-control,sysop-batches}/` | 12-20 11:15–11:20 | `../DOSSIER.md` §4.109. AC, 0.33–0.68 other cores. Qwen4 cleanup proposal, 57 CPU comparisons and the 512/128 scheduler logs at three measured return widths. See `dec20-session/` for run logs and dashboard checks. |
| `results/b7/sysop-{control,screen,third,scroll}/` | 12-20 11:15–11:35 | `../DOSSIER.md` §4.110. AC, 0.52–1.19 other cores. Three rounds on each floor, clean and scrolling. All 48 answers correct, 128 faster, Chrome late on 82 of 1,994 frames reading the returns. |
| `results/b7/sysop-cycle/` | 12-20 11:35–11:37 | `../DOSSIER.md` §4.111. AC, 0.72 other cores, scroll at 128, no texts on private governor. The probe sent all 138 late updates early on the three resumed reads. |
| `results/b7/{slot-init,slot-recovery}/` | 12-20, recovery 11:37 | `../DOSSIER.md` §4.112. Startup without inference, then private Gemma on AC, 0.66 other cores. Directory, slot and write access loss, re-enable, damage, disk off, live/RAM/disk reuse versus cold, disabled observations and private dashboard. |
| `results/b7/sysop-{build,products,select,policies}/` | 12-20 11:38–11:51 | `../DOSSIER.md` §4.113. AC, 0.36–1.11 other cores. Build error then 57 matches, six loads, control / six threads on short reads / earlier offload and reverse. Both faster, Chrome missed. Dashboard tab changed by postflight, still open. |
| `results/b7/expert-{panel,agreement,screen}/` | 12-20 11:52–12:02 | `../DOSSIER.md` §4.114. AC, 0.12–1.06 other cores. Bad case delimiter stopped the first CPU reference. Corrected: 79,298,560 bitwise matches, faster routed products and sysop returns, missed desktop. |
| `results/b7/local-{agreement,screen,third}/` | 12-20 12:06–12:19 | `../DOSSIER.md` §4.115. AC, 0.24–1.32 other cores. Decline optional weight offload on the selected short graphs, one CPU split each. 32/32 correct, faster than control, desktop still missed. |
| `results/bench/2026-12-20-local*` | 12-20 12:19–12:36 | `../DOSSIER.md` §4.116. AC, 0.47–1.03 other cores, 18 uncached requests through the private router. Three models, three rounds, clean and scrolling; no installed block. All missed desktop. |
| `results/b7/{continuity-eject,dec20-session}/`, `local-agreement/dense.log` | 12-20 11:15–12:39 | `../DOSSIER.md` §4.117. AC. Private Qwen4 return via the launcher, 3.18 cores including the launcher and its children. Original dense outputs, session and safety record. No installed inference. |
| `results/work/asahi-1220/{stop-proof,pinned-inputs,chrome-proof,feedback-proof,qwen-proof,qwen-wire,flint-wire}/` | 12-19 23:07–23:22 | §4.122: real cancellation and recovery, pinned files, empty catalog failure before inference, both Pi witnesses. Chrome calibration PNGs and console reports including a stale check. |
| `results/work/asahi-1220/{qwen,flint}-devops/` | 12-19 23:23–23:32 | §4.123: Harbor. Both diagnosed, repaired and independently passed. AC, 1.18 / 1.34 other cores. Worst 75.2 / 75.1 FPS. |
| `results/work/asahi-1220/{flint,qwen}-coding/` | 12-19 23:33–12-20 00:16 | §4.124: Relay. AC, 1.33 / 1.10 other cores. Two 20 min timeouts; both exact submissions passed four original and five independent checks. Flint's post-cutoff grade is in `receipts.json`. |
| `results/work/asahi-1220/{trace-cpu,qwen-reference,qwen-greedy,qwen-decode}/` | 12-20 00:16–00:22 | §4.125. AC, 0.66–1.12 other cores over requests. Private widget and original program reference, CPU correctness, 65 matching greedy IDs, six-worker marks and real Wayland update join. |
| `results/work/asahi-1220/{neon,direct}-cpu/` | 12-20 00:53 | §4.126. `workbuild.py neon matvec`, `workbuild.py direct matvec routes q4`, `workops.py --stream`. AC, CPU only. Each exact on 196,151 outputs; keep the BF16 direction, reject both mixed builds. |
| `results/work/asahi-1220/{qwen,flint}-creative/` | 12-20 00:23–01:24 | §4.127. AC, Tern and gears, 1.07 / 1.18 other cores. Both timed out. No Qwen4 file, six Flint attempts, final test pattern failed camera independently. `attempt-*/`, `final/`, `receipts.json`, Flint's `scene.tar.gz`. |
| `results/work/asahi-1220/{stream-cpu,balanced-cpu,balanced-greedy}/` | 12-20 01:24–01:27 | §4.128. AC. `workbuild.py stream stream`, `workops.py --stream`: reject prefetch. `ordered`, 4+2 versus 3+3, 196,151 exact, 65/65 greedy, verified masks. No full generation frame window. |
| `results/work/asahi-1220/qwen-balance-{A,B}{1,2,3}/` | 12-20 01:27–01:53 | §4.129. `workbench.py pair`, release vs `--build ordered --balanced`, AB / BA / AB. AC, scrolling, 1.06–1.17 other cores. Same programs passed, 16.00 / 15.90 t/s, 95 / 103 FPS worst. No speed gain or desktop pass. |
| `results/work/asahi-1220/{team-cpu,team-sync}/` | 12-20 01:53 | §4.130. `workbuild.py team team ordered`, `workops.py --stream`. AC. First output parsing stopped. Both matched 214,583 outputs, including repeated graphs. No pinning. |
| `results/work/asahi-1220/team-{greedy,widths,split}/` | 12-20 01:54–01:57 | §4.131. AC. 65/65 greedy. The full 222-token prefix changed two serial winners. With the actual 218+4 split, all 16 matched. `workwidth.py`, 0.70 other cores: four changed winners at every wider batch, 97.87 ms for three positions on six workers before draft work. |
| `results/work/asahi-1220/qwen-team-{A,B}{1,2,3}/` | 12-20 01:57–02:21 | §4.132. AC, scrolling, 1.06–1.16 other cores. AB / BA / AB, `--build team`. Identical programs and tests. Median code 15.92 → 17.55 t/s, widget 16.87 → 18.88. Worst 92.65 / 92.73 FPS. Speed only. |
| `results/work/asahi-1220/{team-locate,columns-*}/` | 12-20 02:22–02:25 | §4.133. AC, 0.47–0.74 other cores. First differing Q8_0 product and the ordered verifier. 482,189 exact CPU outputs, all logits exact at widths 2–4 on six threads, including the alternate continuation check after discarding zero to two of three positions. |
| `results/work/asahi-1220/{qwen-scene-wire,flint-greedy,team-flint-greedy,flint-scene-wire}/` | 12-20 02:25–02:28 | §4.134. AC, 0.73–0.91 other cores. Both Pi agents invoked the browser tool and named the missing import. Flint 65/65 on the unpinned team. No depth or desktop pass from a tool check. |
| `results/work/asahi-1220/{flint-studio,qwen-studio,raster-proof,painted-proof,painted-feedback,qwen-studio-tail}/` | 12-20 02:28–03:21 | §4.135. AC. Direct tool on `team`, 1.07–1.57 other cores during agent work. Flint timeout without a file. Browser deadline and failed first recalibration preserved. Qwen4 continued within the same clock, two final self-checks plus fresh browser pass. Final archive and stills under `qwen-studio-tail/`. |
| `results/work/asahi-1220/{serial-attention-cpu,shared-attention-cpu,columns-boundary,mixed-attention-cpu,mixed-greedy,mixed-boundary,mixed-widths,mixed-rollback,mtp2-greedy}/` | 12-20 02:59, 03:23–03:27 | §4.136. AC, 0.38–0.86 other cores. Keep failed half-query (`75fc8fb7ce`) and first score difference at 257. Corrected 834,445 bitwise matches; all checked scores at the cache boundary, serialized and live rollback, and 65/65 with the two-proposal head. |
| `results/work/asahi-1220/qwen-mtp2-{A,B}{1,2,3}/` | 12-20 03:27–03:49 | §4.137. `--build mixed --proposals 2`, AC, scrolling, 1.03–1.23 other cores. AB / BA / AB. Sustained 16.01 → 23.52 t/s on the identical tested program; widget median 16.91 → 21.82 with one loss. Worst 93.34 / 102.91 FPS. Draft counts in `cycles.json`. |
| `results/work/asahi-1220/qwen-mtp2-harbor/` | 12-20 03:50–03:53 | §4.138. AC, 1.02 other cores, 12 live hits, 17 tools. Correct repair and second restart. Verified 187.46 s; generation 22.04 t/s, worst 95.80 FPS. One case. |
| `results/work/asahi-1220/{quartet-*,mixed-rollback3,mtp3-greedy}/` | 12-20 03:49–03:50, 03:54–03:57 | §4.139. AC, 0.54–0.76 other cores. Four-position scales, serial scores, live and serialized rejection, three-proposal greedy check. No application verdict from those. |
| `results/work/asahi-1220/qwen-mtp3-{A,B}{1,2,3}/` | 12-20 03:57–04:19 | §4.140. AC, 1.06–1.18 other cores, scrolling. Six identical tested programs. 15.67 → 25.90 tok/s median; widget 16.93 → 18.02 with one loss. 101.6 FPS worst on candidate, 8.8% late reading. Private only. |
| `results/work/asahi-1220/packed-cache/` | 12-20 04:19–04:20 | §4.141. AC, 1.00 other core. All 65 shipped ids cold, live and after exit and disk restore. No installed slot access. |
| `results/work/asahi-1220/{packed-frames,packed-dispatch}/` | 12-20 04:20–04:21, 04:29–04:30 | §4.142. AC, 0.97 / 1.09 other cores, Chrome. First probe followed the stdin reader. Actual dispatch: 135/2,415 generation intervals late. 116 comparable sends all early. No compositor deadline. |
| `results/work/asahi-1220/{quartet-flint-greedy,flint-quartet-harbor,qwen-mtp3-harbor}/` | 12-20 04:21–04:29 | §4.143. AC, 0.73–1.12 other cores. Correct second restarts on both models, Qwen4 with three proposals. 19.38 / 24.10 tok/s on different autonomous turns. |
| `results/work/asahi-1220/{adaptive-greedy,prose-serial,prose-fixed,prose-yield}/` | 12-20 04:30–04:33 | §4.144. AC, 0.78–1.38 other cores. Draft pauses on low acceptance: 257 identical ids. One prose gain, code loss; rejected. |
| `results/work/asahi-1220/tally-*/` | 12-20 04:33–04:36 | §4.145. AC, 0.49–0.99 other cores. CPU and rollback checks, three-proposal trace with actual route union and serial tail. No application verdict. |
| `results/work/asahi-1220/{head-cpu,head-greedy,prose-head}/` | 12-20 04:38–04:40 | §4.146. AC, 0.69–0.92 other cores. Verified masked proposal graph and unchanged target including out-of-set ids. |
| `results/work/asahi-1220/{qwen-head-{A,B}{1,2,3},shortlist-cache}/` | 12-20 04:40–05:01, 05:02–05:03 | §4.147. AC, 0.99–1.20 other cores. Six identical programs, 16.02 → 27.58 tok/s median; private widget 16.86 → 20.44. Worst 98.9 FPS, 8.1% late reading, no release. Cold, live and disk exact. |
| `results/work/asahi-1220/routed-cpu/` | 12-20 05:01–05:02 | §4.148. AC, 0.70 other core. 1,089,229 exact CPU outputs. Multi-hit experts on four recorded route groups per graph, including a large loss on the third round. |
| `results/work/asahi-1220/{routed-greedy,routed-boundary,routed-widths,routed-rollback,routed-scores,joint-greedy}/` | 12-20 05:04–05:08 | §4.149. AC, 0.43–0.84 other cores. Exact narrow target and trims. Reject: 97.71 ms at width four, not ≤90.15. |
| `results/work/asahi-1220/{qwen,flint}-history-wire/` | 12-20 05:03–05:04 | §4.150. AC, 0.96 / 0.91 other cores. Both models executed all three calls. The third returned a repeat count, final answers correct. |
| `results/work/asahi-1220/{qwen,flint}-count-coding/` | 12-20 05:08–05:29 | §4.151. AC, 0.98 / 1.00 other cores. Both reproduced, repaired, retested and handed back. Both passed 4 + 5 independent checks. No count triggered. Verified 166.67 / 1,027.32 s. |
| `results/work/asahi-1220/qwen-head-harbor/` | 12-20 05:29–05:32 | §4.152. AC, 1.03 other cores. Qwen4 on the smaller proposal worker: verified at 156.53 s. 24.91 t/s on live tasks, 92.65 FPS worst. |
| `results/work/asahi-1220/dispatch-weight-{A,B}{1,2}/` | 12-20 05:32–05:36 | §4.153. AC, 0.92–1.04 other cores. Actual 512-token prefix and two launch orders, nice 0 and +10. Comparable request time; no recovery to 118 FPS. |
| `results/work/asahi-1220/flint-code-{A,B}1/` | 12-20 05:36–05:44 | §4.154. AC, 1.21 / 1.17 other cores. Same reasoning, no program at 4,096 on either arm. Failed pair retained, no code verdict from thinking speed. |
| `results/work/asahi-1220/{summary,handback}.json` | 12-20 05:48 | §4.155 and §15.5. Drained, both installed PIDs unchanged. Review open, authorization spent. |
| `results/work/asahi-1221-gpu/` | 12-21 00:55–01:06 | §4.156. Battery to AC during widths. AC, 1.18 / 0.75 other cores: private shortlist original program passed, desktop missed. Both firmware phases fresh. Separate active/final worker facts verified. Session closed. |
| `results/work/asahi-1221-gpu/before-refresh.json` | 12-21 offline | §4.157. `workframes.py --replay` on six captures. KWin main CPU deltas above half a refresh in 104/125 late vs 55/2,063 on-time generation windows on `desktop`. |
| `results/work/kwin-1221-load/` | 12-21 01:17–01:22 | §4.158. Battery, KWin main thread only. Foreground alone and shipped Qwen4 generation (0.94 other cores); 20.8 ms gaps in both without the earlier CPU spike. `kwin.json` contains aggregate stack counts, not raw profiles. |
| `results/work/dcp-1221/` | 12-21 01:29–01:32 | §4.159. Battery, no inference, Chrome 0.08 cores. `swap.csv.gz` then `commit.csv.gz`: one row per consecutive DCP completion pair, monotonic ns; semicolons preserve multiple wakes and polls. First panel poll returned zero before every 20.8 ms gap. Raw perf traces stay private. |
| `results/work/mile-1221/`, `results/work/mile-live/`, `results/work/mile-pilot/` | 12-21 04:09–04:44 | §4.161. Two stops for installed activity; fresh approved baseline, marker and four Qwen4 cells on AC, 0.77–1.23 other cores. Budgeted diagnosis completed; both repairs passed nine checks but overstated the original EOF bug. All four missed desktop. |
| `small-budget-20261221-000537` (private) | 12-21 00:05–00:25 | M1 Max, AC, Gemma E4B, clean and scrolling. 22/22 requests; both 8 ms and 3 ms missed the prefill presentation bar. No setting selected. Historical result, not a replayable export (../DOSSIER.md §4.160). |
| `results/work/mile2-live/` | 12-21 12:29–12:47 | §4.162. Fresh session after `mile2-pair` stopped. AC, 1.27–1.65 other cores. Only B finished diagnosis. Both repairs passed both suites and EOF predictions. All four missed desktop. |
| `results/work/mile3-live/` | 12-21 12:56–13:41 | §4.163. Strata then Qwen4, AC, 1.17–1.28 other cores on the nine Qwen4 tasks. Four identical meter fixes, one strict pass. No allocation passed both suites. All nine missed desktop. |
| `results/work/mile4-live/` | 12-21 13:54–14:08 | §4.164. Strata then Qwen4, AC, 1.33–1.58 other cores on the four Asahi tasks. All eight passed automatic checks. Both peer fixes verified, one secondary claim wrong. All four missed desktop. |
| `results/work/mile5-live/` | 12-21 14:24–14:33 | §4.165. Qwen4, Strata, Qwen4. AC, 1.26–1.27 other cores on Asahi. Initial implementation passed, review skipped the test, revision introduced a false desktop pass. Both Asahi stages missed desktop. |
| `results/work/mile6-live/` | 12-21 14:47–14:51 | §4.166. Qwen4 proposal on AC, 1.35 other cores, then Strata review. Preserved all summaries, new evidence correct on 71/71. Asahi missed desktop. |
| `results/slots/smoke-turns.txt`, `smoke-governor.log`, `smoke-router.log`, `smoke-turns.py` | 12-17 22:32–22:40 | B1 (`../DOSSIER.md` §4.52). The governor's slot cache against a lab router over gemma and Inkling at `-c 16384`: warm, cold, restored after a switch and after a restart, truncated file, changed key, restore after `/models/load`. No frame probe |
| `results/bench/2026-12-17-installed.json` | 12-17 17:56–17:58 | `BENCH_ROUNDS=1 bench.py installed`, gemma, to try the block (`../DOSSIER.md` §4.48): the parity request through the installed governor and router at 65,536 on Mesa 26.3.2, the desktop in use (0.81 cores beside the server), 18 hours into a boot with three suspends and three GPU halts. 253.2 t/s at 110 FPS and 14.1 t/s at 120, which is 77% and 70% of 12-14's clean row; the governor pacing for a desktop in use. One round. `gate1-small-bench-2026-12-17-installed-installed.log` is the units' journal for it, written by hand with `bench.units_log`, as `bench.py` does since. No run was made for the rest of §4.48: it reads the files of the rows above against `2026-12-14.json` |

`gate2-slots/gate2.json`, `gate2-split.json` and `gate2-speed.json` were taken with the governor
that switched pacing by the server's `/slots`. The governor now sets `VK_PACE_HEAVY_GRAPHS` and
leaves the switch to the backend.

`results/**/infer-*.log` and `results/**/gate1-*.log` are the last llama-server log for each config.

## Voxel holiday card: macOS agent workload (2026-12-18)

M1 Max, 64 GB, macOS. Pi 1.10.0 → oMLX → Splash M1 1.8.2-m1,
`Jundot/Qwen3.8-27B-oQ4e-fp16-mtp` with `incoai/Qwen3.8-27B-DFlash2`.
One run per configuration. This measures the whole agent loop, not llama.cpp
throughput or desktop frame pacing. No matched Asahi run yet.

Prompt, verbatim:

> You are a famous voxel designer commissioned to design a holiday e-card for 2026 as a single HTML in three.js and you have full creative freedom to show off your skills. You're only limit is your 33k context window and the impact of auto-compaction but you'll do your best to be clever about it. You can ask questions before you start the project.

With medium thinking, the first request spent all 8,192 output tokens on
reasoning in 8 min 2 s. No tool call or HTML. The 32,768-token context was
not full. Restarted with thinking off, 16,384 max output, 8,192 reserved for
compaction and 8,192 recent tokens to keep. These changes were not isolated.

| Pi milestone | Elapsed from prompt | Observation |
|---|---:|---|
| Questions | 0:26 | 1,647 input tokens, 251 output |
| First `index.html` | 4:45 | 4,539 output tokens at 26.0 t/s |
| First handoff | 5:58 | Two syntax checks, no browser test |
| Final handoff | 26:11 | 47 tool results, including two errors; 14 image inputs; 15,105 tokens in context |

Elapsed includes operator replies, dependency setup and browser runs. Answer
to questions: `generic audience, your call to all the rest`. At the first
handoff: `before I look at it your code, I want you to test it. You can use chrome with playright if you need to.`
Pi then ran Playwright, inspected screenshots and revised the scene. The
operator reported a simple, working card without manual debugging. The HTML
imports Three.js from a CDN; single file does not mean offline.

| Compaction | Pi tokens before | Next Splash input | Summary time | Next time to first token |
|---|---:|---:|---:|---:|
| 1 | 27,148 | 9,475 | 137 s | 49.8 s |
| 2 | 24,587 | 13,681 | 67 s | 71.8 s |

The first request after compaction reused only 1,536 cached tokens both
times. For an Asahi replay, record prompt processing after each summary and
worst desktop FPS during those prefills, not just decode t/s. Keep the
browser follow-up separate from the unprompted checks. Counts come from Pi
session events and Splash request logs; the two counters differ at tool boundaries.

### Video capture follow-up

Pi took 36 min 20 s from the capture request to handoff, including retries
and one more compaction at 24,671 tokens. The first Playwright screenshot
loop produced 95 frames before the 300 s timeout. Pi switched to WebGL
`readPixels()` after each render in Chromium. FFmpeg flipped the raw RGBA
frames vertically, wrote numbered PNGs and encoded one full camera orbit
with `libx264` (CRF 19, medium preset).

| Output (`ffprobe`) | Geometry | Frames | Playback | Codec | Bytes |
|---|---|---:|---|---|---:|
| `holiday-village.mp4` | 1280 × 800 | 540 | 18 s at 30 fps | H.264, yuv420p | 13,528,699 |

30 fps is the playback rate, not capture throughput. Pi inspected a decoded
frame at 9 s, not the whole clip. The operator reported about 20 GB of memory
headroom and a fluid macOS desktop with no perceptible UI stalls. No frame
times were recorded. For the Asahi replay, log desktop FPS and memory
headroom alongside inference, browser rendering and encoding timestamps to
distinguish an idle gap from simultaneous load.

### By request

`results/voxel/splash-requests.log` is Splash's log of both agents' runs
(11:14–13:29, requests 1–171: 1–8 are trials, 9–94 Pi, 95–171 omp) and
`results/voxel/omlx-stats.json` oMLX's counters at 13:24. Counts only, no
prompts. Each request has a `Started` line (input, reused, why reuse ended), a
`TTFT` line (own prefill and waits on other requests) and a `Done` line
(output, t/s, tokens a cycle). `../DOSSIER.md` §4.54 reads them: 92.4% of
2,658,754 input tokens reused, 16 of 159 requests holding 61% of the prefill
time, and the cause of each.
