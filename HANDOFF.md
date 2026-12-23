# Handoff

Overwritten each session; history lives in git, `DECISIONS.md` and `DOSSIER.md`. Updated 2026-12-23.

## Mission

Run local LLMs on an Apple Silicon Mac's GPU under Asahi Linux without freezing the desktop, and make
Asahi competitive with macOS/Metal for real agent work. Next "done": a Qwen4 speed candidate that also
passes the desktop bars (≥118 FPS worst window, ≤1.1% late Chrome frames), and Wingsuit qualified on a live desktop.

## State

- **Deferred memory (§4.190–4.192):** released 12-22 on `main`; the worker is opt-in and
  installed by hand on the Max (`install.sh` does not set it up; lab/README.md "Deferred memory service").
  `~/.omp/agent/extensions/a3i-memory.js` links to `~/.local/share/a3i/memory/extension.js`.
  `a3i-memory.service` drains per-project jobs with Qwen4 low. Reopen older clients. No change to
  dotfiles or global memory settings. Updated governor at the normal release path; updated Plasma
  widget includes `model-scroll`. Backup under `~/.local/share/a3i/pre-memory-20261222-175606/`.
  A governor older than this release lacks `background_supported`, which
  stops worker inference, not retention. First live Qwen4 job passed 12-22: quit in about 1 s, Muse kept
  until 5 min idle, fact recalled. Extraction prompt then fixed for "remember that…" duplicates and
  reinstalled.

- **Muse Glimmer 1.5 30B (12-22):** image check passed (§4.188); live challenge interrupted (§4.189).
  `harnesses/omp/observe.yml` still opts out of extraction entirely for controlled observations.
  No quality verdict or lab run. `~/models/Muse-Glimmer-1.5-30B-GGUF` links to the staged pair.
  Runtime-only `a3i-llama.service.d/90-muse-vision.conf` prepends `~/.local/share/a3i/muse-runtime/bin`
  (private mtmd and llama-common, patches alongside `bin`). The link survives logout but the override does not.
  Rebuild from source with `lab/b7-server --muse` (lab/README.md, “Muse Glimmer 1.5 vision”).
  Keep Qwen4 memory jobs off the single slot. No release change.

- **Widget update and start animations (12-23):** released on `main`; an installation shows them from
  the update after the one that brings them. The same release skips the restart when nothing the
  services run changed (`services_current` in `install.sh`).
  Orange fill = compiling (`progress=` in `~/.local/state/a3i/update`, written by `install.sh`),
  orange rings = installing, plain rings = starting; a built update waiting to restart shows the
  model. Driven offscreen with a fake governor.
- **Widget frame (12-23):** on branch `widget-frame`, not merged: reading = two accent arcs running
  down (concept F4), writing = green, breathing, completed turn = green trace. Rendered offscreen only.

- **Release = `main`** (no tags since `v2026.12.21`; older tags are historical). Newest CHANGELOG entry
  2026-12-23. Installations follow origin's `main` through `a3i-update.timer`.
- **Shipping:** paced llama.cpp `b13019` (5 patches in `patch/`), `a3i-governor` on 8088 in front of the
  router on 8080, systemd user units, Plasma widget (context-map icon, turn animations, GPU line),
  dashboard at `/a3i/dashboard`, opt-in slot cache, optional model downloads, omp/Pi configs in `harnesses/`.
- **Opt-ins, not defaults:** `A3I_MTP`, `A3I_DENSE_SHORT`, `A3I_SLOT_BRANCH` (Qwen3.8 short turns,
  v2026.12.19, shipped under an owner exception to the desktop bar); `A3I_QWEN4_SHORT=1` (128-position
  offload, missed desktop, not fully qualified).
- **Under 12 GB RAM (shipped 12-21):** `A3I_LAZY=1` and 32,768 context.
- **Speeds (M1 Max, v2026.12.19 bench):** Gemma-4-E4B 316.6/19.7 t/s, Inkling-2-Mini 106.6/7.0,
  Qwen4-35B-A3B 201.3/15.9 (prompt/answer); worst FPS 93–114, below the 118 bar. README table.
- **Private, not shipped:** Qwen4 `shortlist` drafting worker, 27.58 tok/s on original code, desktop
  98.9 FPS / 8.1% late (§4.147, §15.5). Evidence under `lab/results/work/asahi-1220/`; raw private
  timelines under `lab/results/.progress-work/` (not in git).
- **Wingsuit** (`wingsuit/`): opt-in voice/vision companion for Plasma on 64 GB Macs. **Not qualified on a
  live desktop.** MiLE-W1–W12 (12-21, §4.173–4.179, §4.183–4.187) ran in a simulator: findings on state
  delivery, choice lists, object memory and revocable single-use authorization, none built into Wingsuit yet.
- **MiLE** (§16): Qwen4 reviews its own environment; MiLE-1–6 and W1–W12 closed.
- **8 GB Air** (§17): L0–L6 closed; L7 first change (assistant head, arm C) inconclusive (§4.182).
- **Calibration skill** C1–C5 built (`skills/a3i-tune/`, `lab/calibrate.py`); first M1 Max and Air runs done.
- No run approval stands. Every past approval (B7, 12-19, 12-20, `asahi-1220`, L0–L7, MiLE) is spent.

## Open problems (ranked)

1. **Desktop bars.** Every recent Qwen4 configuration misses ≥118 FPS / ≤1.1% late. §4.157–4.159 found
   KWin CPU bursts on the candidate and 20.8 ms presentation gaps even without inference, split at
   KWin's first readiness poll; cause not located. Unknown whether the custom `dpalt8` kernel matters (§15.6).
2. **Qwen4 speed candidate stays private** until (1) is solved; 30 tok/s needs ~9.8 ms more per
   verification cycle (§15.5 item 2).
3. **Wingsuit**: only simulator evidence plus a few owner trials; latency, reliable authorization
   and object identity across changing desktop state are the hard parts.
4. **`A3I_QWEN4_SHORT`** lacks full cold and installed qualification (§13.5).
5. **Air**: L7's next change is the owner's choice; candidates in §17.4 (proposals, idle unload,
   named slots, small-context Pi profile).
6. **Preemption flag** is a debug path; recovered GPU timeouts and halts still appear (§4.88, §10).

## Next steps (ranked, each needs the owner's go before any run)

1. Stock-kernel check (§15.6): boot Fedora `7.3.4-401.asahi.fc45.aarch64+16k` once, no model loaded,
   repeat only §4.159's 30 s `commit` capture; recurrence shows the custom kernel is not needed for the gap.
2. Owner evaluation of Wingsuit with `Qwen4-Wingsuit` loaded. Five tasks proposed 12-21: point at the
   widget's Dashboard button; read context use from the popup; switch Dolphin to its Downloads tab;
   open one selected Dolphin folder (Confirm once); enable a checkbox on a test page, cancel first.
   Record target/completed/verified/time per task.
3. Then graduate MiLE-W components one at a time into an experimental Wingsuit build, each with supervised
   acceptance: W12 single-use authorization, W7 stable references, W4/W5 desired-state operations,
   W10 controller-scoped observation, W11 object memory without persistent authorization.
4. Desktop first, then speed: join client runnable delays, KWin render start/completion/deadline and
   scanout on the same foreground work before touching GPU pacing (§15.5 item 1).
5. Parked: token-frequency proposal shortlist, only if the drafting build passes the desktop bar (§10).

## Rig and environment

- **Target:** MacBook Pro 14" M1 Max 64 GB (8P+2E), Fedora Asahi Remix 45, KDE Plasma 6.8.4 Wayland, 120 Hz
  eDP-1, Mesa 26.3.2 Honeykrisp, kernel `7.3.4-dpalt8` (custom build publishing `gpu_stats`, §4.121).
  **Second machine:** MacBook Air M1 8 GB, 60 Hz, kernel `7.3.8-dpalt8`, fanless (heat is a condition).
- Boot arg `asahi.debug_flags` must have bit 48 (`281474976710656`; with firmware stats `281474976972800`).
  `a3i-llama` refuses to start without it (`systemd/a3i-preempt`).
- Ports: 8080 llama-server router, 8088 governor (clients use this); lab 18733 server, 18734 gate0,
  18735 governor, 18737 console, 18739 sandboxed scene viewer.
- Services: `systemctl --user restart a3i-llama a3i-governor`; `journalctl --user -u a3i-governor -f`.
  Dashboard `http://127.0.0.1:8088/a3i/dashboard`; per-request facts `GET /a3i/requests`, GPU `GET /a3i/gpu`.
- Models in `~/models`; checkout assumed at `~/a3i`. **That checkout is the installation**: leaving it on
  another branch or with unpushed commits stops auto-update; work in a separate checkout/branch.
- **omp:** provider `llama.cpp` at `http://127.0.0.1:8088` in `~/.omp/agent/models.yml`, mirrored by
  `harnesses/omp/models.yml` (installed only when no config exists, so the live copy can drift). Qwen4
  sessions use the overlay `~/.omp/agent/qwen4-a3i.yml` (+ `qwen4-a3i.md` digest replacing AGENTS.md;
  shell alias `omp-qwen`): no subagents, no async compaction, no browser, `mnemopi.llmMode: none`.
  omp's memory role is `llama.cpp/Qwen4-35B-A3B-GGUF:low` on a3i; the overlay keeps memory extraction off
  so it never takes Qwen4's single slot (`--parallel 1`, `--models-max 1`: a second model evicts the first).
  omp extracts no facts from the chunk it saves on exit; `/memory enqueue` before quitting does (tested 12-22).
- **Run rules:** dashboard open in Tern for every Max run; on the Air `python3 lab/progress.py dash`
  instead, no browser. Terminal working animations cost frames: Reduce Motion on. Never run lab inputs on
  the owner's loaded conversation; private router/governor/slot dir only. The widget must animate for
  any model work, lab included. Don't over-test; record conditions (power, heat, other cores), don't remove them.
- Pushing `main` ships to every installation: only with the owner's word, as `mercurious`.

## Pointers

- `DOSSIER.md`: §1 verdict, §4.x measurements (latest §4.156–4.187), §9 recommended setup, §10 unknowns
  and parked ideas, §13.5 Qwen4 handback, §14 calibration, §15.5–15.6 handbacks, §16 MiLE, §17 the Air.
- `AGENTS.md` (rules, rejected approaches), `CHANGELOG.md` (releases), `README.md` (install/use),
  `lab/README.md` (instruments, run log, results), `governor/README.md`, `patch/README.md`,
  `wingsuit/README.md`, `hardware/README.md`, `skills/a3i-tune/SKILL.md`. Qwen4's own feedback sessions are
  local exports in `transcripts/` (gitignored, owner's machine only).
