# Changelog

What changed for someone running a3i, newest first. Measurements and their rationale are in
`DOSSIER.md`; `./install.sh` (or the install line in `README.md`) brings an installation up to
the newest release.

## Speed by entry

The M1 Max (64 GB) on a clean 120 Hz desktop, one long prompt and its answer through the
release build (`lab/bench.py run`). Tokens a second for the prompt / for the answer;
in brackets the prompt against the row below. The 12-19 entry uses 65,536 tokens of
context rather than 8,192. It missed the desktop target; earlier entries held 118–120 FPS.

| Entry | Gemma-4-E4B, 5.2 GB | Inkling-2-Mini, 17.6 GB | Qwen4-35B-A3B, 36.2 GB |
|---|---|---|---|
| 2026-12-19 | 316.6 (96%) / 19.7 | 106.6 (96%) / 7.0 | 201.3 (94%) / 15.9 |
| 2026-12-14 | 329.8 (100%) / 20.1 | 111.1 (101%) / 7.6 | 214.4 (100%) / 15.6 |
| 2026-12-12 | 331.2 (141%) / 20.2 | 110.3 (128%) / 7.6 | 213.9 (135%) / 16.0 |
| 2026-12-11 | 234.2 (113%) / 20.2 | 86.0 (159%) / 7.5 | 158.7 (152%) / 16.3 |
| Before | 207.3 / 19.0 | 54.2 / 7.2 | 104.1 / 16.7 |
| Stock llama.cpp Vulkan, for scale | 268.3 / 19.4 at 110 FPS | 72.6 / 7.3 at 72 FPS | 132.0 / 17.1 at 64 FPS |

```mermaid
xychart-beta
    title "M1 Max: reading a prompt, tokens per second, by entry"
    x-axis ["gemma before", "gemma 12-11", "gemma 12-12", "gemma 12-14", "gemma 12-19", "Inkling before", "Inkling 12-11", "Inkling 12-12", "Inkling 12-14", "Inkling 12-19", "Qwen4 before", "Qwen4 12-11", "Qwen4 12-12", "Qwen4 12-14", "Qwen4 12-19"]
    y-axis "tokens per second" 0 --> 350
    bar [207.3, 234.2, 331.2, 329.8, 316.6, 54.2, 86.0, 110.3, 111.1, 106.6, 104.1, 158.7, 213.9, 214.4, 201.3]
```

"Before" and the stock row are `DOSSIER.md` §4.15's `governor` and `stock` rows, taken with the
lab's servers on 12-11 before that day's changes.

The MacBook Air (8 GB, 60 Hz), through the governor on a clean desktop (`lab/air.py`, one run;
§4.14 and §4.19). The desktop held 59–60 FPS in both rows.

| Entry | Gemma-4-E4B, 5.2 GB | Qwen3.5-4B, 3.0 GB |
|---|---|---|
| 2026-12-12 | 109.1 (118%) / 10.4 | 60.1 (105%) / 9.1 |
| Before | 92.8 / 12.0 | 57.4 / 9.5 |

## 2026-12-26

### Changed

- `a3i size` also gives the space on disk, for binaries and files git ignores too, and lists the largest first. It gave only
  the tokens of text files, by name: asked what could be freed in a 5.0 GB folder, a local model named a 710 KB file.
  It gives full paths and the free space, and counts disks mounted inside the folder, such as `/home` in `/`.
- `a3i size` on a path that does not exist says that nothing was checked, and names the same folder further up if there is one:
  a local model had called such a path safe to purge.

## 2026-12-25

### Fixed

- Memories for omp (optional): renaming a project's folder and leaving a link at the old name no longer stops all memory
  jobs with "omp has changed". The memories are saved under the project's new name.

## 2026-12-24

### Changed

- `a3i health` puts what needs a look first, under a line that counts it, and no longer leaves the order to the model.
  It also reads the GPU's temperature, where the kernel publishes it, and says when the model runs slower for heat
  (`DOSSIER.md` §16.25).
- `a3i size` counts JSON at 1.7 bytes a token and source code at 3.0 instead of 2.5 for everything: a JSON file was
  counted a third too small and could be called fitting when it was not (`DOSSIER.md` §16.24).
- **The widget's speed field has a moving surface.** The amber field behind the context map no longer
  stands at one flat level: its top is a trace of the answer rate — one sample every half second,
  newest at the right — so a dip while the engine works is a valley that glides left through the
  field, and bands of gold glide right through the body under it. At the popup's width the trace
  reads about sixteen seconds back (`plasmoid/concepts/speed3.html`, F3; the owner's brief and the
  five interpretations compared there).
- **Check for updates now says what came of it.** The popup shows "Updated a3i from … to …", "a3i … is the
  newest" or why there was no update, with the time, and keeps it there; automatic updates are shown the same
  way. From the icon's menu, the check opens the popup.
- Memories for omp (optional): something you said that turns out to be wrong later in the same transcript is no
  longer kept as a fact (`DOSSIER.md` §16.28).
- Memories for omp (optional): each new memory carries the sentence you typed that it was taken from, so your own words
  find it. In a test on the Air, 9 of 15 later requests found their memory instead of 5; next to the sessions' transcripts,
  7 instead of 5 (`DOSSIER.md` §16.34). Memories already saved stay as they are.

### Fixed

- **Coming back to the earlier conversation in a saved slot no longer reads it all again.** With the slot cache on, a
  model's file keeps the newest conversation and one longer one before it. The earlier one was saved without its
  checkpoints, so Gemma could only continue it word for word; asked its last turn again after an unload, it read 5,395
  tokens in 46 s on the 8 GB Air, and now reads 5 in 2.9 s. The file is larger by those checkpoints, 107 to 208 MiB there
  (`DOSSIER.md` §4.196).

## 2026-12-23

### Added

- **`a3i`, a command for the model itself** (and for you): the loaded model, how full its context window is, why
  its last turn took as long as it did, and the power it runs on. `a3i size PATH` says about how many tokens a
  file or folder is before it is read (`DOSSIER.md` §16.24).
- `a3i health` checks the machine the same way every time: failed services, errors in the log, disk, memory, crashes
  and battery. What it could not check it says so. `a3i` now also shows how much memory the loaded model holds,
  which `ps` does not (`DOSSIER.md` §16.25).
- `a3i boot` says which system the Mac starts by default and, when a macOS update has taken that over, prints the one command
  that gives it back to Asahi Linux. A local model in Pi or omp can do it when you ask; you type your password in a window
  (`DOSSIER.md` §16.27).
- Pi tells a model served by a3i to use that command, and one tool result can no longer fill the model's window:
  it is cut at an eighth of it, with a note on how to read on. Models of other providers are not affected.
  In Pi the model looks at folders with `a3i size` instead of `ls`, and the note on a cut file says how large it is.
- omp tells a model served by a3i to use the `a3i` command too.
  Updating from before this entry: automatic updates bring `a3i`; run `~/a3i/install.sh` once for the Pi and omp part.

- The panel icon has its own animations for a3i itself: rings opening from the centre while it
  starts, orange rings closing on the centre while it updates. While an update compiles, the grid
  fills with orange as the build advances, and the tooltip and popup give the percentage.

- Memory jobs follow the power: on battery they use only a model that is already loaded, for two
  minutes in all, then wait for the charger; under 20% charge they wait until 25%. The panel says so and
  has **Run now** (`DOSSIER.md` §4.194). Your own requests are never held.
- The panel icon now shows **how fast the engine is answering** at a glance, without numbers: the
  cells behind the context map fill with an amber field up to that speed — the top of the grid is the
  fastest model benchmarked on this machine, so the field to the top row means the engine is running
  as fast as anything here does, half way is fast, a row above the map is the loaded model's usual,
  and hidden behind the map is slow. Gold glints pick up speed as the answer flows and fade away
  when the model rests. The popup and tooltip keep the live rate without the benchmark explanation.

### Changed

- Memories for omp (optional): the model also sees the end of what the assistant had just said, so memories name what they are about. Only statements that quote your own words are kept (`DOSSIER.md` §16.23).
- On a Mac with less than 12 GB of RAM the server keeps at most 3 GiB of earlier prompts in memory, not 8. On the
  8 GB Air an evening's conversations had taken 4.8 GB, most of it swap (`DOSSIER.md` §4.195). A conversation dropped
  from there is read again when you return to it.
- The panel icon's frame tells reading from writing at a glance: two arcs of accent colour running
  down its sides while a prompt is read, a slowly breathing green while an answer is written.
- An automatic update that changes nothing the services run, such as a README or widget release, no
  longer restarts them: a loaded model stays loaded.

### Fixed

- Automatic updates at login no longer ask for a password to install tools such as `glslc`
  already available in `~/.local/bin`.
- Enabling memories for omp no longer prevents the governor from starting at login.
- The panel icon no longer stays orange for as long as a built update waits for a quiet moment to
  restart. It goes back to showing the model, and the tooltip and popup say what the update waits for.
- Memories for omp (optional, `memory/README.md`) no longer depend on omp's version: nothing of a3i runs
  inside omp, each new omp is tried before it is used, and a change that does not fit pauses the service
  instead of breaking it. One-off requests, questions and passing status are no longer kept as facts
  (`DOSSIER.md` §4.193). An installation of the earlier service has to be set up again.

## 2026-12-22

### Added

- Optional deferred omp memory extraction keeps transcripts searchable while foreground work has priority. The panel shows pending jobs. A memory job can switch models after five minutes without foreground requests.

### Fixed

- The panel keeps Load and Eject visible when the model list scrolls.

## 2026-12-21

### Added

- The panel icon and popup now animate while a private lab server loads a model,
  reads a prompt or generates an answer. The popup identifies private work;
  model controls still address only the configured governor.
- `GET /a3i/requests` distinguishes active from final records and reports the worker's
  offload threshold, GPU layers, generation threads and speculative decoding mode when known.
- The panel widget's icon is now the loaded model's context: the grid fills from its resident
  row upward as tokens come and go, the tokens the prompt cache already holds in the theme's
  accent colour. At rest it shows how much of the next request is already cached; while the
  engine works the grid shimmers — a band of light crosses it while a prompt is read, and the
  filled cells shimmer as one moving field while an answer is written, the newest token
  pulsing brighter and larger, three together under `A3I_MTP`. The frame joins in for the
  turn: it circles an accent light while a model loads, pulses once as a request arrives, and
  redraws itself around and fades when the answer completes. The grid is 6×6 on a tall panel
  and 4×4 on a small one, and the icon now moves at ten frames a second with short fades
  (`plasmoid/README.md` "The icon").
- The popup now shows the same map across its whole width, under the header: the context as a
  field of cells about 15 px wide, so a wide answer or a restored conversation reads as a
  shape rather than a six-by-six summary.

### Changed

- On a Mac with less than 12 GB of RAM a model gets 32,768 tokens of context instead of 16,384,
  as one with less than 28 GB already did (`A3I_CTX` in the drop-in `install.sh` writes). On the
  8 GB MacBook Air Gemma-4-E4B read a document to 32,574 tokens with the desktop at 55 FPS or
  more of 60 and found all eleven facts planted in it; that run was at 65,536, which holds 512
  MiB more (`DOSSIER.md` §4.171). Reading slows with depth: 111 t/s over the first 7,600 tokens,
  52 between 17,000 and 32,574, 8.2 minutes in all from cold, and 5.4 s when the slot cache had
  saved the conversation. Loaded at 32,768, Gemma holds 4,097 MiB that cannot be swapped out and
  Qwen3.5-4B 4,559, about 0.3 and 0.5 GiB more than at 16,384. Qwen3.5-4B is the tighter fit: it
  read a conversation to 24,541 tokens at 56 FPS or more with as little as 71 MiB of memory
  available (§4.172). A conversation the slot cache saved before the update is read once more.
- On a Mac with less than 12 GB of RAM a model's lookup tables are read from its file a row at
  a time instead of being loaded whole (`A3I_LAZY=1` in the drop-in `install.sh` writes;
  llama.cpp's `--lazy-mode on`). For Gemma-4-E4B that is a 2.2 GB table of its 5.2 GB. On the
  8 GB MacBook Air the table had been going to swap: a load now writes 8 MB there instead of
  3.0 GB and the server commits 2.1 GB less, with the same answer at the same speed (121–123
  t/s for the prompt, 12.2–12.4 for the answer, 59–60 FPS; `DOSSIER.md` §4.168). The memory left
  to the desktop while a model is loaded does not change. A conversation the slot cache saved
  before the update is read once more.
- The icon's rounded border is a hairline like the panel's other icons: Breeze draws its own
  walls one pixel thick at 22 px, and the frame now matches — never more than two pixels at
  any size, where before it grew with the icon (`plasmoid/README.md` "The icon").
- A first install puts the panel widget at the right end of the panel, in the lower right corner
  after the clock and Peek at Desktop, instead of before the system tray. An installed widget
  stays where it is.

### Fixed

- Pi started once before installing a3i now gets the local router: the installer replaces the
  empty `~/.pi/agent/auth.json` Pi writes on first start instead of leaving it alone.
- An update of the panel widget, by hand or by auto-update, now restarts Plasma Shell so the
  panel runs the new widget at once; before, the old one stayed until the next login. The panel
  blinks for a second. A widget an earlier update left waiting is picked up the same way.

### Updating from before this entry

- If `pi --list-models` shows no `llama.cpp` models and `~/.pi/agent/auth.json` holds only `{}`,
  run `./install.sh` again, then start `pi` once so it loads the router's model list.

## 2026-12-20

### Added

- The installer offers [Wingsuit](wingsuit/README.md) on 64 GB Macs. Opt in for local
  speech, a separate Qwen4 vision entry and experimental Plasma guidance and confirmed actions.
- `install.sh --local` uses the current a3i checkout without updating it.
- `main` is the release: installations follow it, and the daily update moves them forward when
  it moves. A checkout on another branch, with local changes or with commits `main` does not
  have is installed as it is and never moved.
- [Local calibration profiles](lab/README.md#local-calibration-profiles) can apply one
  qualifying model setting after review and undo it later. Updates recheck the profile.
  No new default or live qualification.
- **Open Wingsuit** below Activity in the panel widget launches the installed companion.
- Plasma can identify Wingsuit for the global Stop shortcut. **Share and control** keeps the consent panel visible and explains a refused request.
- Wingsuit recognizes the default MacBook microphone on PipeWire while rejecting speaker monitors.
- Wingsuit explains when desktop accessibility is off and can verify a tab selection that changes the same window’s title.
- The installer asks whether to turn on desktop accessibility for Wingsuit’s Hold to act, which Plasma leaves off. `wingsuit/accessibility.sh on|off|status` changes it later; it lasts across logins.
- The omp model list from the installer includes Qwen4-Wingsuit, with the same output limit and thinking levels as Qwen4.
- Hold to act can identify Dolphin when a hidden application still reports itself as active.
- “Switch to the Downloads tab” now distinguishes the tab from other controls named Downloads. Two matching tabs still stop the action.
- Wingsuit reports a verified tab switch immediately instead of asking the model for another step.
- **Confirm once** checks the target and 160 logical pixels around it instead of the whole display. Distant changes no longer cancel approval.
- Wingsuit waits for its outline to clear before checking a confirmed action and distinguishes changes on the target from changes nearby.
- **Open the selected folder** in Dolphin offers a confirmed double-click for a single verified folder and checks the resulting location.
- Hold to ask can point to an unchanged control even if the clock or another part of the screen changed while the model answered.

- [Experimental Qwen4 short offload](README.md#qwen4-short-offload) on the 64 GB
  M1 Max. `A3I_QWEN4_SHORT=1` lets the verified hybrid worker offload from 128
  positions. The default stays 512: the faster setting missed both desktop targets.

- The dashboard has a GPU card and the panel widget a GPU line: the GPU's clock, the share
  of the time it is powered on, its power and its die temperature, from `GET /a3i/gpu`
  (`DOSSIER.md` §4.121). Each request in the dashboard and in `GET /a3i/requests` also says
  what the GPU did while its prompt was read and its answer written. They appear only on a kernel whose `asahi` driver publishes
  `gpu_stats`, which no released kernel does yet; elsewhere nothing changes.

- Other `asahi.debug_flags` bits can be set beside a3i's. `a3i-llama` starts whenever bit 48
  is on, for instance with `asahi.debug_flags=281474976972800`, which also logs the GPU
  firmware's statistics. `install.sh` no longer writes its own value over such an argument:
  where bit 48 is missing it offers the value that is there with the bit added, and
  `uninstall.sh` leaves a value with other bits alone.

- Agents can identify tool-result turns, first tool output, matching tokens reread
  and disk restore outcomes in [the local request history](governor/README.md#why-was-my-last-tool-turn-slow),
  even with dashboard texts off.
- The installer opens with an a3i logo when run from a terminal.
- A first install puts the panel widget on the panel, before the system tray, instead of
  leaving it to Add Widgets…. Updates leave the panels as they are.

### Fixed

- Updating an existing installation offers Wingsuit again; the previous installer's handover
  had read as `--no-models` and skipped the question. Macs under 64 GB say why it is not offered.
- Pi can turn Qwen3.8 thinking off or select low, medium or xhigh even on the
  first request after a cold start. [Existing Pi configs and sandboxes](README.md#harness-configurations)
  need the model override in their own `models.json`.
- Clearing the slot directory no longer prevents a model loading. With persistence
  enabled, a3i recreates the private directory and leaves a cleanup warning. Deleted
  conversations are not recovered. Failed saves are reported, not counted as saved.

As with other server rebuilds, old slot files do not match the new build.
Keep your chat history: the first turn after updating can require a full read.

### Measured

Qwen4 synthetic disk audit, from the first tool result through the correct
proposal. M1 Max 64 GB, AC, 0.52–1.19 other cores, private router, 65,536
context, active 8 ms budget. Three rounds per cell, median times, worst
eligible FPS and pooled late frames on the returns. All 48 replies correct
with identical output lengths (`DOSSIER.md` §4.109–4.110).

| Desktop | Threshold | Next call ready | Three returns | Worst FPS | Chrome late reading |
|---|---:|---:|---:|---:|---:|
| Clean | 512 | 11.34 s | 22.53 s | 114.50 | – |
| Clean | 128 | 4.91 s | 12.97 s | 115.11 | – |
| Scrolling | 512 | 12.38 s | 24.36 s | 119.11 | 0.62% |
| Scrolling | 128 | 4.95 s | 12.88 s | 116.21 | 4.11% |

These are threshold comparisons, not a new long-prompt baseline. The
three-model cold check in §4.116 was for a different CPU experiment, not
this option. The 128 setting has not passed full release qualification.

## 2026-12-19

### Added

- `install.sh --models qwen38` offers the measured Qwen3.8 27B text model on
  64 GB Macs. Updates do not download it.
- With disk caching enabled, a saved model can retain the previous longer text
  conversation when a short request such as a title intervenes. The cache is
  still off by default. Files contain recoverable conversation data.

### Changed

- Faster short reads on ARM. Eligible dense Qwen 27B workers start GPU work
  earlier, and the measured Qwen3.8 file uses its built-in draft head on the
  64 GB M1 Max. Both can change even greedy answers. [Settings and opt-out](README.md#short-agent-turns).
- **Known limitation:** desktop responsiveness missed the target. This release
  accepts that tradeoff for the shorter turns. Desktop responsiveness is the
  next sprint's priority.

### Fixed

- Long prompts no longer stop the Qwen3.8 worker when a wide
  product would exceed the GPU's buffer limit. The same 5,991-token prompt
  that stopped the previous build completed (`DOSSIER.md` §4.99).
- The daily update now builds a release that is already checked out but was never installed
  (a checkout moved by hand). Before, it reported the release as current and kept serving the
  previous build, which still stopped on the long prompts fixed above.
- Restarting the services during a long answer no longer leaves a crash report for the governor.
  Saving the conversation on the way out now gives up after 30 s instead of outlasting the
  desktop's 45 s stop limit.

### Measured

On the M1 Max with early offload and drafting, two Qwen3.8 file-tool returns took 24.08 s
instead of 116.82 s; a complete file edit took 20.24 s instead of 62.83 s.
Medians of three, AC, after load, no scripted scrolling, 0.58–1.00 other CPU
cores. The scrolling control for the file tools had two GPU halts after its
last answer (`DOSSIER.md` §4.88, §4.93–4.94, §4.103).
After a title and an eject, saving the longer thread cut the next tool call
from 31.38 to 20.81 s including reload, against saving just the title
(`DOSSIER.md` §4.104, AC, three rounds, 0.67–0.75 other cores).

M1 Max 64 GB on AC, no scripted foreground load, 0.55–0.85 CPU cores busy alongside
the worker. Three cold requests per model through the candidate on private
ports at 65,536 tokens, compared with 12-14 at 8,192. `DOSSIER.md` §4.101
includes the scrolling and unchanged installed-service controls and the earlier
65,536 comparison. The desktop missed 118 FPS; Chrome was 6.5–11.8% late
reading, above 1.1%.

| Model | Prompt t/s | Of 12-14 | Generation t/s | Of 12-14 | Worst FPS prompt / generation |
|---|---:|---:|---:|---:|---:|
| Gemma-4-E4B q4_0 | 316.6 | 96% | 19.7 | 98% | 113.6 / 111.6 |
| Inkling-2-Mini UD-Q4_K_XL | 106.6 | 96% | 7.0 | 92% | 93.4 / 117.6 |
| Qwen4-35B-A3B UD-Q4_K_XL | 201.3 | 94% | 15.9 | 102% | 101.9 / 116.7 |

## 2026-12-18

### Added

- a3i updates itself: after login and once a day it looks for a new release, builds it behind
  the desktop, and restarts once no model is loaded or nobody has been at the desktop for ten
  minutes. The panel widget's frame is orange while it does, and stays orange when a release
  needs your password (new packages, the kernel argument), with Apply update to run the
  installer in a terminal. Off with the widget's "Update a3i automatically" switch (in its popup
  and its settings), or with `install.sh --no-auto-update`.
- A dashboard at `http://127.0.0.1:8088/a3i/dashboard`, opened from the panel widget's new
  Dashboard button: each request's prompt and generation speed, the pacing (share of time the
  GPU is busy, longest slice, slices by length), the model and context, insights over these, and
  the prompt and answer in flight. The texts are held in the governor's memory only, never
  written to disk; `--no-texts` on the governor turns them off.
- The dashboard shows what a request is waiting for, progress through the prompt, time to
  first streamed output and remaining context. Inspect prompt reuse, checkpoints and cache
  activity by model, or pick a session to see what its turns cost. Counts remain available
  with texts off.

### Changed

- Chats can resume from a shared system prompt and tools after a history rewrite, or return
  to a conversation after an unrelated request, when a matching checkpoint or RAM entry fits.
- `install.sh` installs the newest release, a tag per changelog entry, instead of the newest
  commit; `--ref main` gives the newest commit.
- The slot cache, measured at the full 65,536 tokens on all three models: a 60,000-token
  conversation answers its next turn after 4.4 s (Gemma), 19.4 s (Inkling) and 15.3 s (Qwen4)
  instead of 9–18 minutes, with no lost frames or GPU halts (`DOSSIER.md` §4.53). It saves only the
  latest conversation per model, using 0.3–3 GB of disk for each.

### Fixed

- Reopening a conversation immediately after ejecting its model could skip the disk cache
  while the old model was still closing.
- With the slot cache on, ejecting a model from the panel widget could load it again a moment
  later: the widget's next poll restored the model's saved conversation, which loads the model.
- At login the panel widget showed a red frame and "Kernel argument missing" for the few seconds
  before the services started; it now shows them as not started yet.
- Run in a full clone of the repository rather than the one it made itself, `install.sh` cut the
  clone's history down to the newest commit; it now leaves it whole.
- `uninstall.sh` takes the panel widget off the panels and the desktop as well as removing it,
  instead of leaving an error box where it was.
- After `uninstall.sh` had left something in place (the kernel argument, the packages), the next
  `install.sh` took itself for an update and did not offer the model downloads; it offers them.

### Updating from before this entry

Run `~/a3i/install.sh` once: it installs the update timer, and from then on updates come by
themselves. The widget shows the new settings switch and menu entries after the next login, or
after `systemctl --user restart plasma-plasmashell`.

## 2026-12-17

### Added

- An optional slot cache: `install.sh --slot-cache GB` keeps each model's last conversation on
  disk, up to that many GiB, so returning to it after switching models or restarting reads only
  what is new. On the 5 GB model, a 5,490-token conversation answered in 2.8 s after a restart
  instead of 19.8 s, with the same reply (`DOSSIER.md` §4.52). Off unless asked for;
  `--slot-cache 0` turns it off and `curl -X DELETE http://127.0.0.1:8088/a3i/slots` empties it.
- The panel widget turns the slot cache on and off, sets how many GiB it may take, shows what it
  holds and the disk's free space, and deletes the saved conversations. A change takes effect at
  once, without restarting anything, and holds across restarts.

### Updating from before this entry

An installer from before this entry does not know `--slot-cache`: run
`A3I_SLOT_CACHE_GB=32 ./install.sh`, or `./install.sh` and then `./install.sh --slot-cache 32`.
The panel widget shows its new switch after the next login, or after
`systemctl --user restart plasma-plasmashell`.

## 2026-12-16

### Added

- [Optional model downloads](README.md#model-downloads) on first install: Gemma from 8 GB of
  RAM, Inkling from 32 GB and Qwen4 from 64 GB. Choose one or more, press Enter to skip, or
  use `--no-models`; updates and unattended installs download only with an explicit selection.
- `--models gemma,inkling` selects models by name and resumes interrupted downloads. The
  installer shows download sizes, checks free space for the whole selection, preserves existing
  weights and verifies every new file, including both Qwen4 shards, before offering it to the router.
- Pi's native `llama.cpp` login points to the governor on port 8088. Use `/llama` to manage
  router models and `/model` to select one.

### Fixed

- The installer now supplies the advertised omp config, including discovery and thinking levels
  for Gemma, Inkling and Qwen4. Both harnesses keep existing configs; `--no-harnesses` skips
  setup and uninstall removes only unchanged copies created by a3i.

### Updating from before this entry

If Pi already connects directly to port 8080, use `/login llama.cpp`, enter
`http://127.0.0.1:8088` and leave the key blank. For an existing omp config, see
[omp and Pi](README.md#omp-and-pi).

## 2026-12-14

### Measured

| Model | Prompt t/s | Against 12-12 | Generation t/s | Against 12-12 | Worst FPS, prompt / generation |
|---|---|---|---|---|---|
| Gemma-4-E4B q4_0 | 329.8 | 100% | 20.1 | 100% | 120 / 120 |
| Inkling-2-Mini UD-Q4_K_XL | 111.1 | 101% | 7.6 | 100% | 119 / 120 |
| Qwen4-35B-A3B UD-Q4_K_XL | 214.4 | 100% | 15.6 | 98% | 118 / 120 |

A quiet desktop, three minutes after a reboot. Beside a scrolling Chrome: 309.0, 103.7 and 200.3
t/s at 118–120 FPS, with 0.3–1.1% of Chrome's frames late while the prompt is read. On a quiet
desktop this entry changes nothing; what it gains shows when other programs are at work
(`DOSSIER.md` §4.28).

That table is the morning's, with six threads and before the change to long contexts below,
which has no row of `lab/bench.py run`: the owner shipped it on these, a first pass over a long
context on a new server each, the desktop in use (`lab/bench.py tune`, `DOSSIER.md` §4.29,
§4.30):

| Model, tokens of context | Prompt t/s, before | Prompt t/s | Against before | Worst FPS, before | Worst FPS |
|---|---|---|---|---|---|
| Gemma-4-E4B, 16,000 | 264 | 249.9 | 95% | 120 | 120 |
| Gemma-4-E4B, 32,000 | 188.1 | 176.6 | 94% | 120 | 119 |
| Gemma-4-E4B, 60,000 | 124.9 | 116.4 | 93% | 118 | 117 |
| Inkling-2-Mini, 32,000 | 80.1 | 75.6 | 94% | 100 | 112 |
| Qwen4-35B-A3B, 32,000, beside a scrolling Chrome | 117.8 | 103.5 | 88% | 82 | 113 |

One run each. On Qwen4 7.1% of Chrome's frames were late before and 2.6% are now.

### Changed

- **The desktop keeps its frames while a model reads a long context.** The first time a server
  read 32,000 tokens, the two large models held the GPU for up to 1.3–1.9 s at a time and the
  desktop fell to 82–100 FPS. Attention is now submitted in the units the GPU runs it in, which
  the server measures for itself: no hold by it longer than 23 ms on those models, 112–113 FPS
  in the worst window and none under 110. The price is 5–12% of the prompt's speed at
  16,000 to 60,000 tokens; a second pass over the same context no longer differs from the first.
  Gemma kept its frames before and keeps them; past about 20,000 tokens its attention still
  holds the GPU for longer than the 8 ms budget, up to 39 ms (`DOSSIER.md` §4.29, §4.30).
  `install.sh` rebuilds with it.
- **A model with its weights in RAM leaves two performance cores to the rest of the machine**:
  it writes with six threads on the M1 Max, from eight. With two cores taken by other programs
  the answer came 29% faster on both large models (Qwen4 8.7 to 11.2 t/s, Inkling 3.5 to 4.5)
  and the prompt was read 2–6% faster (`DOSSIER.md` §4.27). A machine with fewer than six
  performance cores keeps a thread for each, as before.

## 2026-12-12

### Measured

| Model | Prompt t/s | Against 12-11 | Generation t/s | Against 12-11 | Worst FPS, prompt / generation |
|---|---|---|---|---|---|
| Gemma-4-E4B q4_0 | 331.2 | 141% | 20.2 | 100% | 120 / 120 |
| Inkling-2-Mini UD-Q4_K_XL | 110.3 | 128% | 7.6 | 101% | 119 / 119 |
| Qwen4-35B-A3B UD-Q4_K_XL | 213.9 | 135% | 16.0 | 98% | 119 / 119 |

Beside a scrolling Chrome: 315.4, 106.5 and 205.0 t/s at 118–120 FPS, with 0.2–1.1% of Chrome's
frames late while the prompt is read (`DOSSIER.md` §4.18).

### Changed

- **Faster matrix products on the GPU.** A third patch to llama.cpp,
  `patch/ggml-vulkan-honeykrisp-tiles.patch`, reshapes the tile its matrix-product shaders work
  in on the Asahi driver. Alone it read the prompt at 125% (Gemma), 108% (Inkling) and 116%
  (Qwen4) of the 12-11 speed, with the same results and frame rate. `install.sh` applies it and
  rebuilds.
- **The budget for a desktop in use is 8 ms, from 3 ms.** The prompt gains 7–12% and now runs
  at 96–99% of the unpaced speed; es2gears stayed at 117–120 FPS and Chrome's late frames at
  0.1–1.3% from 3 to 12 ms. Single long frames were not measured. `--budget-us 3000` on the
  `ExecStart` of `systemd/a3i-governor.service` and `GGML_VK_PACE_BUDGET_US=3000` in
  `a3i-llama.service` put the old pace back. On the MacBook Air (60 Hz) the prompt is 118%
  (Gemma) and 105% (Qwen3.5-4B) of 12-10's. Beside a scrolling Chromium, 8 ms and 3 ms taking
  turns on Qwen3.5 both held 59–60 FPS at the same prompt speed (`DOSSIER.md` §4.19).
- **A model with its weights in RAM reads the prompt with half as many threads**, four on the
  M1 Max, and still writes with all performance cores: 110% (Inkling) and 107% (Qwen4) of the
  prompt speed with eight, with generation level or faster.

### Added

- `lab/bench.py`: the bench behind the tables here, and `lab/tiles.py`, which found the tile
  shape.

## 2026-12-11

### Measured

| Model | Prompt t/s | Against before | Generation t/s | Against before | Worst FPS, prompt / generation |
|---|---|---|---|---|---|
| Gemma-4-E4B q4_0 | 234.2 | 113% | 20.2 | 106% | 120 / 120 |
| Inkling-2-Mini UD-Q4_K_XL | 86.0 | 159% | 7.5 | 104% | 120 / 118 |
| Qwen4-35B-A3B UD-Q4_K_XL | 158.7 | 152% | 16.3 | 98% | 118 / 119 |

Taken on 12-11 at 22:20 with the installed setup. The lab's run behind the entry below read
85.4 and 154.1 t/s on the two large models.

### Added

- **Updating.** Running `install.sh` again updates an installation: it moves `~/a3i` to the
  newest revision, goes on with that revision's installer, re-applies patches that changed,
  rebuilds from scratch when the way `llama-server` is built changed, and restarts both
  services. A checkout with local changes is built as it is.
- **Large models keep their weights in RAM.** For a model of 12 GiB or more the GPU reads the
  prompt and the CPU writes the answer; smaller models stay all on the GPU. On the M1 Max this
  read the prompt at 158% (Inkling-2-Mini, 17.6 GB) and 148% (Qwen4-35B-A3B, 36 GB) of the
  earlier speed, with generation at 106% and 95%, at the same frame rate (`DOSSIER.md` §4.16).
  `A3I_HYBRID_MIN_GB` in `systemd/a3i-llama.service` moves the line; 0 turns it off. Such a
  model does not have to fit the GPU's heap of half of RAM: Qwen4-35B-A3B runs under the
  service on 64 GB.
- `lab/parity.py hybrid` and `hybrid-clang`: the measurements behind that, beside the macOS
  comparison of §4.15.

### Changed

- `llama-server` is built with clang and LLVM's OpenMP, with a CPU backend per ARM feature
  level. The installer adds the packages `clang` and `libomp-devel`.
- The services are restarted at the end of every `install.sh` run, which unloads the loaded
  model.
- `install.sh` clones the repository before it asks about the kernel argument.

### Fixed

- A second `install.sh` run no longer forgets which packages the first one installed, so
  `uninstall.sh` still removes them.

### Updating from before this entry

Use the install line from `README.md`, or run `~/a3i/install.sh` twice: the copy on disk
finishes its first run with the old steps.
