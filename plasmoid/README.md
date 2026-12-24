# a3i panel widget

A Plasma 6 panel widget for a3i: one square icon for the state, a popup with the models and the
services, and a right-click menu of quick actions. The popup opens with the engine's work drawn
as a map across its whole width. `install.sh` installs it and, the first time, puts it at the
right end of the panel, after Peek at Desktop (`--no-widget` skips both); an update leaves the
panels as they are. `uninstall.sh` removes it. By hand:

```sh
kpackagetool6 --type Plasma/Applet --install plasmoid/package   # --upgrade after a change
kpackagetool6 --type Plasma/Applet --remove io.github.mercurious.a3i
```

Then right-click the panel, Add Widgets…, and search for a3i.

| Dark | Light |
|---|---|
| ![The popup with a model loaded, the Chat and Dashboard buttons first, conversations kept on disk, Breeze Dark](screenshots/popup-dark.png) | ![The same in Breeze Light](screenshots/popup-light.png) |

## The icon

A grid in a frame — 6×6 when the icon is 34 px or more, 4×4 below that — drawn in the theme's
text colour. The frame's wall is a hairline like the panel's other icons: Breeze draws its own
one pixel thick at 22 px, so the wall is √(side)/3.4 and never more than two pixels at any size.
The same drawing fills the whole width of the popup as a map under the header (cells about
15 px wide), so the shape of a long conversation reads there in a way six cells cannot show.
With a model loaded the grid is the model's context: the bottom row is lit while
the model is resident, and the tokens it holds fill the map upward, the ones the prompt cache
already keeps in the theme's accent colour and the rest in the text colour. So at rest the icon
shows how much context the model is holding and how much of the last request was taken from the
cache rather than read; across turns the accent stretch grows as the conversation settles into
the cache, and the map grows with the conversation.

Behind the map, the cells the context has not reached stand as a **speedometer**: a warm amber
field whose height follows how fast the engine is answering, measured against the fastest model
benchmarked on this machine (the best of the saved benchmarks; 30 tokens a second until there is
one). The glance is how far up the amber stands behind the blue and green tiles: the whole grid is
the fastest thing this machine does, half way is fast, a row or two above the map is the model's
usual, and hidden behind the map is slow — a model at its own best with something else using the
GPU, or one much slower than the fastest here. Its top is not a flat line: the edge is a **trace**
of the rate — one sample every half second, newest at the right — so a dip in the answer rate is a
valley that glides left through the field as it ages, while bands of gold glide **right** through
the body under it (concepts round five, F3 Counterflow, 12-24). At the popup's width, 30 columns,
the trace reads about sixteen seconds back.
While a turn is being written the edge rides the
live rate too. Gold glints travel faster as the rate climbs. While reading, the field uses the
last dozen answers or a saved benchmark. At the end of the turn the amber shimmers out, leaving
only the context map. With animations disabled it clears immediately.

While the engine works the grid shimmers:
reading a prompt sends a band of light across it diagonally, writing sets the filled cells
shimmering as one moving field that peaks on the newest token, which breathes brighter and
larger — three together under `A3I_MTP`. Motion is stepped, ten frames a second, with short
fades between frames, and only while something happens; with animations off each state is one
still frame.
The prototypes behind this design and the concepts they compare are in `concepts/`
(`index.html` loops a scripted turn through all of them).

| State | Grid |
|---|---|
| No model loaded | empty |
| Loading a model | filling from the lower left, a band of accent light circling the frame |
| Ready | the model's context: bottom row resident, the rest the map — accent for tokens the last request took from the cache, text colour for the ones read or written |
| Reading the prompt | the map under a band of light crossing the grid one diagonal a frame; the frame in the accent colour, two arcs running down its sides to meet at the bottom, over and over |
| Writing | the filled cells shimmer as one moving field, brightest toward the newest token, which pulses in the theme's positive colour — brighter and a size larger, three together when the slot decodes speculatively (`A3I_MTP`); the frame in the same positive colour, breathing slowly; when the turn completes it redraws itself around in that colour and fades (see `concepts/` F1–F5) |
| a3i starting | rings opening outward from the centre, in the text colour |
| Stopped, or not reachable | empty, dimmed |
| Error (a unit failed, the kernel argument is missing, a load failed, an update failed) | empty, red frame |
| Updating: compiling llama-server | orange cells filling the grid from the lower left, in step with the build, the one being built pulsing; orange frame |
| Updating: anything else, such as restarting the services | orange rings closing on the centre, orange frame |
| Updating beside a model at work | the model's own animation in the orange frame; the headline has the build's percentage |
| An update is built and waits for a quiet moment to restart | as the state underneath; the tooltip and the popup say so |
| An update needs your password | as the state underneath, orange frame, not dimmed |

The map reads `/slots` (`n_ctx`, `n_prompt_tokens`, `n_prompt_tokens_cache`, `speculative`) and
the speedometer's average the request log at `/a3i/requests` (the `timings` the dashboard reads),
asking only for what is new since the last poll; nothing else is asked of the governor.

Private lab work uses the same animations, labelled **Private lab** in the
tooltip and popup. The session bus carries only the phase. The grid shows
activity without borrowing the installed model's context. Installed work
and errors take precedence. Nothing in the widget connects to a private
server; all actions still address the configured governor.

## The popup and the menu

- Header: the state, and six buttons. Chat opens the governor's chat page (`/a3i/chat`) for the
  loaded model in the default browser. Dashboard opens the governor's dashboard
  (`/a3i/dashboard`): speed, pacing, requests and the texts in flight; it needs only the
  governor, so a load can be watched. Benchmark measures the loaded model (below). Then Copy API
  URL (`<governor>/v1`), Show log (both units, in Konsole), and About (the repository). Chat and
  Benchmark need a loaded model; Benchmark also waits for a running request to end.
- The map: under the header, the icon's context map at ~15 px cells across the popup's whole
  width — resident row, context upward, cached tokens in accent, the reading sweep and the
  writing field while the engine works. Hidden with no model loaded.
- Activity: tokens read or written and their rate; the desktop's pace (`in use` or `idle`, the
  slice length) and the share of time the GPU spent in paced submissions since the last poll.
  While memory jobs are pending, the popup and tooltip show how many and whether the worker
  is waiting, running a job, waiting for power or paused because omp has changed. The count
  includes the running job. **Run now** beside a job that waits for power does it on battery; it is
  not offered under 20% charge. The icon stays as it is.
- **Open Wingsuit**: the microphone button below Activity appears only with Wingsuit installed.
  Load a vision model on the default governor and wait for it to be idle. The button opens
  the consent strip; closing the popup does not end sharing.
- Models: every model the router lists, with Load or Eject and its last benchmark. Loading one
  unloads the loaded one (`--models-max 1`). While a request runs, an action that would stop it
  needs a second click.
- Conversations on disk: a switch for the governor's slot cache (`../governor/README.md` "Slot
  cache"), the GiB it may take (32 unless set), and a button that deletes what it holds. Below
  them, what it holds and what the disk has free, in red when the limit is more than that. The
  switch and the size run `~/a3i/systemd/a3i-slot-cache`, which takes effect at once, without a
  restart, and holds across restarts. Hidden with a governor that has no slot cache.
- Update: a switch, "Update a3i automatically", which enables or disables `a3i-update.timer` at
  once, and Check for updates. A line under them says how the last run ended, and when: updated from
  one commit to another, already the newest, or why there was no update; it survives the restart of
  Plasma Shell a new widget brings. While an update is building or restarting a3i, the headline says
  so, with the percentage of the build done. One that is built and waits to restart shows a line here; ejecting the model lets it finish
  within half a minute. One that needs your password (new packages, the kernel argument) or failed
  shows a line with why, and Apply update, which runs `~/a3i/install.sh` in Konsole, where sudo can
  ask.
- Footer: the state of `a3i-llama` and `a3i-governor`, Restart, and Stop or Start. Stop gives the
  model's memory back.
- Right-click: Eject, Chat, Open Wingsuit (if installed), Open dashboard, Benchmark, Copy API URL, Restart, Stop or Start, Show log, Update
  a3i… (the installer in Konsole), Check for updates (starts `a3i-update.service` and opens the popup,
  which shows the result).
- Settings: the governor's address, the refresh interval, and "Update a3i automatically", which
  enables or disables `a3i-update.timer` at once.

## Benchmark

One request, `POST /completion`: a fixed prompt of about 500 tokens with the prompt cache off,
then 128 tokens with end-of-sequence ignored. The row shows what llama-server timed: tokens a
second read (the prompt) and written (the answer). It runs under the pace in force, which with
you at the desktop is the 8 ms one, so the read figure is the paced one; the written figure is
not paced. The last result for each model is kept in the widget's settings.

## Where it looks

Every `--pollSeconds` (2 s) it asks the governor (`http://127.0.0.1:8088`, settable):

| Request | For |
|---|---|
| `GET /a3i/status` | The desktop state, pacing counters and memory queue when available (`../governor/README.md`) |
| `GET /models` | The router's models and their status |
| `GET /slots?model=…&autoload=false` | The loaded model's slot: reading or writing, token counts. Sent only for a loaded model; without `autoload=false` the router would load it |
| `GET /a3i/requests?since=<id>` | The answer rates the icon's speedometer averages, from the `timings` of the loaded model's recent completions. Sent only for a loaded model; `since=` asks for what the last poll has not seen |

`systemctl --user show` on both units and `a3i-update.timer` every 10 s (2 s while a3i starts or
updates), when the governor or the router does not answer, and when the popup opens, with `~/.local/state/a3i/update`, which `install.sh` writes (`state`, `release`, `from`,
`reason`, `pid`, `progress`); `df` on the slot cache's directory then too, while the popup is open. Load and
eject are `POST /models/load` and `/models/unload`; deleting saved conversations is
`DELETE /a3i/slots`.

A governor older than `/a3i/status` still works; the pace line is then missing.
