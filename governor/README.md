# a3i-governor

An HTTP front for `llama-server` that sets the paced `ggml-vulkan` backend (`../patch`) for a
desktop in use. While a prompt is processed, submissions are paced and the desktop keeps its frame
rate. While tokens are generated, pacing is off. While nobody is at the desktop, pacing is off
for the prompt too.

The backend tells prompt and generation apart: the governor writes a budget with
`VK_PACE_HEAVY_GRAPHS` into the control block, and the backend paces only the graphs that have a
heavy node, which are the prompt batches. Results: `../DOSSIER.md` §4.12. An earlier governor
switched pacing off itself, from the server's `/slots` (§4.10, §4.11); the two measured the same.

The compositor says whether somebody is there (`ext-idle-notify-v1`, §4.12).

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
| `--budget-us N` | 3000 | Budget of a paced submission |
| `--gap-us N` | 0 | Idle time after each paced submission |
| `--idle-s N` | 10 | Seconds without input until pacing goes off; 0: it stays on |

## What it does

- It writes budget, gap and the flag into the control block when it starts, and again before it
  forwards each request: a server started in between has a new block, or has put its
  environment's values into this one.
- After `--idle-s` seconds without input it writes pacing off, and with the first input the
  budget again. A client that inhibits idle, as a video player does, keeps the desktop in use.
  Each change is a line in its log (stderr).
- On SIGINT or SIGTERM the control block is put back as it was found.

The same setting without the governor: `GGML_VK_PACE_BUDGET_US=3000 GGML_VK_PACE_HEAVY_GRAPHS=1`
on the server (`../patch/README.md`).

## Limits

- A prompt too short to have a heavy node is not paced. Prompts of 48 and 32 tokens had none on
  the two models tried, 64 tokens had one (`../patch/README.md`). That made no difference to the
  frame rate in §4.11.
- An input does not pace the batch that is running. Unpaced, the backend queues a whole batch
  on the GPU, so the budget holds from the next one: up to about 2 s later on the 5 GB model
  and 8 s on the 17.6 GB one (512 tokens at the unpaced speed; measured 1.1 s and 0.7 s, once
  each, §4.12). Until then the desktop has the unpaced prompt's frame rate.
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
