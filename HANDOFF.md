# Handoff

Overwritten each session; history lives in git, `DECISIONS.md` and `DOSSIER.md`. Updated 2026-12-28.

## Mission

Run local LLMs on an Apple Silicon Mac's GPU under Asahi Linux without freezing the desktop, and make
Asahi competitive with macOS/Metal for real agent work. Next "done": a Qwen4 speed candidate that also
passes the desktop bars (≥118 FPS worst window, ≤1.1% late Chrome frames), and Wingsuit qualified on a live desktop.

## Start here: next session (a3i memory, MiLE)

The practice under test: ask the resident model what its job needs, check its answer against evidence,
let the owner decide, and turn that into something visible or usable (`MILE.md`; DOSSIER §16.1, §16.22).

**Latest memory result: MiLE-M11, 12-28 (§16.36).** The owner's three-way comparison is done; its go is
spent. On one fresh project, original sentences / Gemma editor / Gemma writer kept evidence for 21 / 19 /
18 of 23 real later requests. With transcripts, the memory was among eight for 4 / 4 / 3 as typed and
18 / 13 / 14 by hand-picked words. No advantage established for generation. omp shows 500 characters of a
transcript, not the whole hit. Next proposal, not approved: form short queries without knowing the answer
and judge what comes back. No installed changes, Air worker off. Private: `~/.local/share/a3i/mile-m11/`.

1. **Owner's page first.** He is revising the eight "Working with Dave" lines by hand in
   `~/checkouts/page-draft/AGENTS.md` (dotfiles branch `working-with-dave`), with new lines on lanes, precedence and machines. Do not edit, merge
   or push it until he says "live". Then: land it on dotfiles `main`, push (`061ef4b`, the installer fix,
   goes with it), pull and run `install.sh` on `etk-cloud` and `sld-cloud`. `~/AGENTS.md` and
   `~/.omp/agent/AGENTS.md` link to the checkout `~/dotfiles`: an edit there is live at once.
2. **Next experiment, his go first: several sessions side by side.** MiLE-M2 (§16.23) is live and released on
   his word: Qwen4 sees the assistant's last message, and a memory must quote words he typed. One
   conversation at a time showed nothing about working with him. Show the model several sessions at once
   and let it suggest lines for his page, suggestions only. Charge first: an arm of 20 transcripts took
   20 minutes and about 30% of the battery. Private: `~/.local/share/a3i/mile-m1/` (`m2.py`, `m2-quotes.json`).
   **Beside it, from the Air: the `a3i` command for the resident model** (§16.24) is released on `main` (`b1c7066`):
   `bin/a3i`, and `harnesses/pi/a3i.js` for Pi, which other machines get by running `install.sh` once. Pi's
   compaction is set for Gemma and Qwen3.5-4B in the Air's own `~/.pi/agent/settings.json` (tried with Gemma
   only). The extension serves omp too, and gets Gemma to use `a3i size` in Pi. No run was made with Qwen4 on the Max.
   Its first sysop chore (§16.25), a health check, reported a check it had not made; with `a3i health` it got the facts right.
   Open: it ranks an ok disk first.
   **Owner's order on the Air (12-24), each only when the one before is done and recorded:**
   a. Done: the server's RAM prompt cache, 3,072 MiB under 12 GB (§4.195).
   b. Done: can Gemma-4-E4B write his omp automemories, Qwen4's job on the Max? §16.26 said not well enough; the owner's own
      sorting (§16.29) keeps all 18 of its statements and wants most of what the worker drops as orders and ideas. One message
      a request is much better than a whole transcript. The Air's worker stays off until an arm is scored against his key.
   c. Done against stand-ins: Gemma re-blesses Asahi with `a3i boot` (§16.27), in Pi and omp. Not yet done on the real
      setting: the default is `alx` since 12-23, so there is nothing to fix until the next macOS update. The boot default
      is the owner's: changing it needs his word at the time.
   **Released 12-24 on the owner's word (`671017f`):** `a3i health` puts what needs a look first and reads the GPU's heat,
   `a3i size` counts JSON at 1.7 and code at 3.0 bytes a token (not yet tried with Gemma); the earlier conversation in a slot
   file is saved with its checkpoints (§4.196: 46 s to 2.9 s on the Air; not tried on the Max, with a draft context or a real client).
   **Released 12-26 on the owner's word:** `a3i size` gives disk space beside tokens, largest first, and `a3i.js`
   says so. Tried once with Gemma in Pi, asked what could be freed on the disk: it answered in GiB from the right column, but
   missed `/home` (170 GiB, then without a size in `/`), lost two calls to bare names (`var/`) and made up `/var/log/cache`.
   Mounted disks and full paths came from that. Asked again in a new session (one run, other words), it ran `a3i size /home/dave`
   and named the four largest folders with their right sizes, in one call; in a third session it went on into `.local/share`.
   It never started at `/`, so the count of mounted disks is not yet tried with it.
   Asked whether `/var/log/cache`, the path it had made up, is safe to purge, it got "not there" and still told the owner
   it is generally safe, without saying that the check had failed (§16.25's fault again). `a3i size` now says that nothing was
   checked and names `/var/cache`; asked again in the third session (one run), it said the folder does not exist, did not call it
   safe and named `/var/cache`, which it did not look at. Open: it recommends `~/sketchgen-backups` and podman's
   `containers/` for purging without having looked inside, and runs `rm -rf` itself once the owner approves.
   **The owner's interest now: what makes a memory worker good at its core.** His key exists (§16.29, 52 lines): he keeps what
   outlives a session (ideas, open questions, judgments, unsolved problems, direction) and drops steps carried out. The worker's
   seven kinds drop most of that. **MiLE-M6 (§16.30), run on his go:** Gemma asked "thread or step" a message, day and project
   written by code: 27 of the 42 lines he keeps and 2 of the 10 he drops, 28 minutes for 49 messages; he kept 20 of 20 of its
   other threads drawn at random. Open in it: a fact inside an order is still a step; the past tense makes him the doer of what
   he asked for. Gemma thinks with a JSON schema whatever is set: refuse the `<|channel>` token (`logit_bias`).
   **M7 (§16.31):** orders worded as asked of the assistant holds (20 doer sentences to 6); a separate list of facts is not
   kept (2 more of his lines for 4 more he drops and 29 more lines). **M8 (§16.32):** code finds the orders that say
   "write this down", 5 of 80 messages, and one question to Gemma gets the Air's banjar2 line, with 3 faulty lines of 8: a
   narrow gain, not adopted. The fact inside an order of another kind is still open.
   **M9 (§16.33), recall in a throwaway omp:** of 15 later requests the answering line is among eight results for 5 as
   typed and 9 by key words; with the sessions' text in the bank a transcript comes first in 11–12. Lines that lost their
   subject word are never found. To check on the Max: are the worker's rows embedded (it saves with a print-mode omp, which
   ends before omp embeds)? The owner has put that check off until he is on the Max.
   **M10 (§16.34):** code appends the sentence of his message that holds the quote: found among eight goes from 5 to 9 as typed
   and 9 to 12 by key words; beside the sessions' text 5 to 7 and 7 to 10, and a transcript still comes first. In
   `memory/worker.py` on his word (`sourced`), for new memories only; not yet seen in a real job on the Max. On the Air keep throwaway omp homes few and small: `/tmp` is memory and embedding was OOM-killed.
   Nothing was
   saved to omp; the Air's worker is still off. Waiting for him: `question_or_idea` kept on the Max (read a day of Qwen4's
   output first), and whether the Air's worker gets this question. Private: `~/.local/share/a3i/mile-m6/`.
   **MiLE-M4 (12-24, §16.28), released on the owner's word:** the worker drops a memory the assistant's later messages
   contradict. On the Max `~/.omp/agent/.env` sets two recall weights that put memories ahead of old transcripts;
   omp does not document them, so look there first if old transcripts lead again. Not yet seen: a real job dropping one.
3. **After that, one at a time:** a date and project in what the model sees; whether a memory was ever
   recalled, fed back to it; suggested lines for his page, which he approves one by one. Never let the
   model add a rule itself: it turned one approved push into a standing permission.
4. **Make it visible.** The owner wants a3i to be expressive: what the memory worker kept, dropped or
   suggests has no face yet beyond a count in the widget. Offer pictures to choose from; the icon studies
   in `plasmoid/concepts/` are the model. He rates the D12 Qwen's animation work highly: a small,
   well-scoped visual task is worth delegating to it.

Still unseen in real use: a real update's build-progress fill.

**12-25, released on the owner's word:** the widget's "memory jobs paused: omp has changed" was not omp. `~/nokia` became a link to
`~/lumia-linux`, omp saved under the new name and the worker looked under the old one. It now accepts the new name's bank.

## State

- **Auto-update (12-23):** the timer ran before Plasma and reported `glslc` missing; the retry
  succeeded without sudo. The installer now searches `~/.local/bin` even before login finishes.

- **Login (12-23):** systemd dropped the governor start job to break a cycle with the memory worker.
  The worker now starts after the graphical session and governor. Owner will test the release on cold boot.

- **Memory for omp (§4.190–4.194):** `memory/worker.py`, no code inside omp, opt-in by
  `memory/README.md` "Set up"; installed on the Max 12-23 (`mnemopi.llmMode: none`, unit linked from the
  checkout). The governor holds it back on battery. 77 stale facts of the first worker were deleted on the
  owner's word; the banks as they were are in `~/.local/share/a3i/pre-cleanup-20261223`. 167 older facts are
  unreviewed. Not yet seen: a real unplug, a suspend during a job. `memory-on-quit.js` in the
  dotfiles stays for `/new`.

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
- **Widget update result (12-24):** a line under the update switch says how the last run ended, read from the
  update state file, so it survives the Plasma restart; `checkForUpdates` in `main.qml` waits for the service.
- **Widget frame (12-23):** reading = two accent arcs running
  down (concept F4), writing = green, breathing, completed turn = green trace.
- **Widget speedometer (12-23):** `widget-sparkle` refines W1. The actual height in `main.qml`
  is linear, not the exponent described in the earlier study. Amber glints while working, then
  clears to the context map. `plasmoid/concepts/speed2.html` opens with the native `Sparkle.qml`
  replay. Approved for release on `main` and panel use on 12-23.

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
- **MiLE** (§16, short page `MILE.md`): Qwen4 reviews its own environment; MiLE-1–6 and W1–W12 closed.
  Gemma reviewed the page itself on 12-26 and was told the outcome (§16.35). For its next brief: its point on
  context was taken after all (`MILE.md` steps 1 and 3).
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
