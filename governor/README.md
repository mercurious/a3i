# a3i-governor

An HTTP front for `llama-server` that sets the paced `ggml-vulkan` backend (`../patch`) for a
desktop in use. While a prompt is processed, submissions are paced and the desktop keeps its frame
rate. While tokens are generated, pacing is off. While nobody is at the desktop, the prompt gets
a looser budget, 16 ms, or no pacing at all with `--idle-budget-us 0`.

The backend tells prompt and generation apart: the governor writes a budget with
`VK_PACE_HEAVY_GRAPHS` into the control block, and the backend paces only the graphs that have a
heavy node, which are the prompt batches. Results: `../DOSSIER.md` §4.12. An earlier governor
switched pacing off itself, from the server's `/slots` (§4.10, §4.11); the two measured the same.

The compositor says whether somebody is there (`ext-idle-notify-v1`, §4.12, §4.13).

It is for a kernel with compute preemption on (`asahi.debug_flags=281474976710656`, §4.9). Without
that, generation needs pacing too and this governor would make it stutter.

## Build

```sh
~/.cargo/bin/cargo build --release        # target/release/a3i-governor
```

Rust came from rustup (`rustup-init -y --no-modify-path --profile minimal`), so `cargo` is in
`~/.cargo/bin` and not on `PATH`.

## Run

```sh
CTL=$XDG_RUNTIME_DIR/a3i-pace
GGML_VK_PACE_CTL=$CTL GGML_VK_QUEUE_PRIORITY_LOW=1 LD_LIBRARY_PATH=~/a3i/lab/llama-paced/bin \
    ~/a3i/lab/llama-paced/bin/llama-server -m model.gguf --port 8080 &
target/release/a3i-governor --ctl $CTL
```

Clients then use `http://127.0.0.1:8088` where they used the server's address. Either process can
start first. Everything is forwarded unchanged, streamed answers included. Start it inside the
Wayland session (it needs `WAYLAND_DISPLAY`), or it cannot tell an idle desktop and stays paced.

| Option | Default | Meaning |
|---|---|---|
| `--ctl FILE` | required | The control block, the server's `GGML_VK_PACE_CTL` |
| `--listen ADDR` | `127.0.0.1:8088` | Where clients connect |
| `--upstream URL` | `http://127.0.0.1:8080` | `llama-server` |
| `--budget-us N` | 8000 | Budget of a paced submission |
| `--gap-us N` | 0 | Idle time after each paced submission |
| `--idle-s N` | 10 | Seconds without input until the desktop counts as idle; 0: never |
| `--idle-budget-us N` | 16000 | Budget while it is idle; 0: pacing off |

## As services

`../systemd/` has two systemd user units, wanted by `graphical-session.target`, so both start
with the desktop login and stop with it:

```sh
systemctl --user enable --now ~/a3i/systemd/a3i-llama.service ~/a3i/systemd/a3i-governor.service
systemctl --user status a3i-llama a3i-governor
journalctl --user -u a3i-governor -f        # the governor's switches
systemctl --user stop a3i-llama             # gives the model's memory back; start brings it back
```

- `a3i-llama` is the paced server in router mode, on port 8080: it lists the models under
  `~/models` (a GGUF file, or a directory holding one and its `mmproj-*.gguf`) and those in the
  Hugging Face cache. A request names one (`"model"`), and the router loads it for that request;
  `--models-max 1` keeps one loaded, so asking for another unloads the first. `GET /v1/models`
  says which. A file added under `~/models` takes `systemctl --user restart a3i-llama` to show.
- Every model gets the arguments of `ExecStart`: one slot, `A3I_CTX` tokens of context (65,536;
  less on a Mac with less than 28 GB of RAM, from the drop-in `install.sh` writes: root README
  "Configure"), all layers on the GPU. The same drop-in raises the GPU heap from half of RAM to
  ¾ (`HK_SYSMEM`), without which no 4B model loads on 8 GB. After a change there,
  `systemctl --user daemon-reload` and `restart a3i-llama`.
- It carries the 8 ms budget and `GGML_VK_PACE_HEAVY_GRAPHS` in its environment, so the prompt
  is paced with the governor stopped too. Only the looser idle budget needs the governor. A
  model that has just been loaded starts at 8 ms; the governor's setting is back with the next
  request.
- It counts as started when the router answers, and `a3i-governor` starts after that.
- It does not start on a kernel without `asahi.debug_flags=281474976710656` on its command line
  (`ConditionKernelCommandLine`). Since 12-08 every boot entry and `/etc/kernel/cmdline` have
  the argument (`grubby --update-kernel=ALL --args=…`; `--remove-args=…` takes it out again).
- omp reaches them as `llama.cpp/<name>`: `~/.omp/agent/models.yml` points the `llama.cpp`
  provider at port 8088 and has the thinking settings of `Inkling-2-Mini-GGUF` and
  `gemma-4-E4B_q4_0-it` under `modelOverrides`. Another model runs with omp's defaults for
  llama.cpp until it has an entry there.

## What it does

- It writes budget, gap and the flag into the control block when it starts, and again before it
  forwards each request: a server started in between has a new block, or has put its
  environment's values into this one.
- After `--idle-s` seconds without input it writes the idle setting: the budget of
  `--idle-budget-us`, or pacing off if that is 0. With the first input it writes `--budget-us`
  again. A client that inhibits idle, as a video player does, keeps the desktop in use. Each
  change is a line in its log (stderr).
- On SIGINT or SIGTERM the control block is put back as it was found.
- `GET /a3i/status` is answered by the governor itself, for the panel widget (`../plasmoid`):
  the desktop (`in use`, `idle`, or `unknown` without idle detection), the budgets it was given,
  and what the control block holds now, with the backend's counters of paced submissions. It
  reads the block and writes nothing. Other methods on that path go upstream.
- `GET /a3i/chat` is a one-page chat client (`src/chat.html`, built into the binary): pick a
  model, talk to it, stop an answer. It uses `/models` and `/v1/chat/completions` on the same
  origin, so it works in any browser pointed at the governor. Sending to a model that is not
  loaded loads it.

The same setting without the governor: `GGML_VK_PACE_BUDGET_US=8000 GGML_VK_PACE_HEAVY_GRAPHS=1`
on the server (`../patch/README.md`).

## Limits

- A prompt too short to have a heavy node is not paced. Prompts of 48 and 32 tokens had none on
  the two models tried, 64 tokens had one (`../patch/README.md`). That made no difference to the
  frame rate in §4.11.
- The idle budget cost 15–16% of the idle prompt's speed when it was measured against pacing
  off (§4.13); on 12-12, 16 ms read within 3% of pacing off (§4.18). For that, an input has
  a paced backend within 0.06 s on the 5 GB model and 0.12 s on the 17.6 GB one (§4.13).
- With `--idle-budget-us 0`, an input does not pace the batch that is running. The backend has
  queued the whole batch on the GPU, so the budget holds from the next one. That took
  0.2–1.6 s on the 5 GB model and 0.1–7.1 s on the 17.6 GB one (§4.13); until then the desktop
  has the unpaced prompt's frame rate.
- A batch that has no heavy node at the idle budget runs unpaced to its end all the same: the
  short last batch of a prompt, or a short prompt. At 32 ms that is most batches of the 5 GB
  model.
- Idle means what the compositor reports for its first seat. Input it does not see, such as a
  game pad, does not count. If the compositor is missing, has no `ext-idle-notify-v1` or goes
  away, the governor says so in its log and stays paced; it does not reconnect.
- The setting holds for every client of the server, also one that does not go through the
  governor, once the governor has written it.
- The queue priority is the server's (`GGML_VK_QUEUE_PRIORITY_LOW`), not the governor's.
- HTTP/1.1 without TLS, no authentication of its own. It listens on localhost unless told
  otherwise.
- Not here yet: a closed loop on frame pacing, Ollama endpoints, CPU routing for generation
  (`../DOSSIER.md` §7, §8).
