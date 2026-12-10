# a3i panel widget

A Plasma 6 panel widget for a3i: one square icon for the state, a popup with the models and the
services, and a right-click menu of quick actions. `install.sh` installs it (`--no-widget` skips
it), `uninstall.sh` removes it. By hand:

```sh
kpackagetool6 --type Plasma/Applet --install plasmoid/package   # --upgrade after a change
kpackagetool6 --type Plasma/Applet --remove io.github.mercurious.a3i
```

Then right-click the panel, Add Widgets…, and search for a3i.

| Dark | Light |
|---|---|
| ![The popup while a model writes, Breeze Dark](screenshots/popup-dark.png) | ![The same in Breeze Light](screenshots/popup-light.png) |

## The icon

A 4×4 grid in a frame, drawn in the theme's text colour. It moves in steps, four frames a
second, and only while something happens; with animations off each state is one still frame.

| State | Grid |
|---|---|
| No model loaded | empty |
| Loading a model | filling column by column |
| Ready | the bottom row lit: the model is resident |
| Reading the prompt | one full column sweeping across: a time slice |
| Writing | a stepped equaliser |
| Stopped, or not reachable | empty, dimmed |
| Error (a unit failed, the kernel argument is missing, a load failed) | empty, red frame |

## The popup and the menu

- Header: the state, a button that copies the API URL (`<governor>/v1`), and one that opens the
  log of both units in Konsole.
- Activity: tokens read or written and their rate; the desktop's pace (`in use` or `idle`, the
  slice length) and the share of time the GPU spent in paced submissions since the last poll.
- Models: every model the router lists, with Load or Eject. Loading one unloads the loaded one
  (`--models-max 1`). While a request runs, an action that would stop it needs a second click.
- Footer: the state of `a3i-llama` and `a3i-governor`, Restart, and Stop or Start. Stop gives the
  model's memory back.
- Right-click: Eject, Copy API URL, Restart, Stop or Start, Show log.

## Where it looks

Every `--pollSeconds` (2 s) it asks the governor (`http://127.0.0.1:8088`, settable):

| Request | For |
|---|---|
| `GET /a3i/status` | The desktop state and the control block's counters (`../governor/README.md`) |
| `GET /models` | The router's models and their status |
| `GET /slots?model=…&autoload=false` | The loaded model's slot: reading or writing, token counts. Sent only for a loaded model; without `autoload=false` the router would load it |

`systemctl --user show` on both units every 10 s, and when the popup opens. Load and eject are
`POST /models/load` and `/models/unload`.

A governor older than `/a3i/status` still works; the pace line is then missing.
