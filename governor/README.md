# a3i-governor

An HTTP front for `llama-server` that switches the paced `ggml-vulkan` backend (`../patch`) by
phase. While a prompt is processed, submissions are paced and the desktop keeps its frame rate.
While tokens are generated, pacing is off. Results: `../DOSSIER.md` §4.10.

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
start first. Everything is forwarded unchanged, streamed answers included.

| Option | Default | Meaning |
|---|---|---|
| `--ctl FILE` | required | The control block, the server's `GGML_VK_PACE_CTL` |
| `--listen ADDR` | `127.0.0.1:8088` | Where clients connect |
| `--upstream URL` | `http://127.0.0.1:8080` | `llama-server` |
| `--budget-us N` | 3000 | Budget of a paced submission while a prompt is processed |
| `--gap-us N` | 0 | Idle time after each paced submission |
| `--poll-ms N` | 25 | `/slots` poll interval while a prompt is processed |
| `--api-key KEY` | none | The server's API key, for `/slots` |
| `-v` | off | Log every switch |

## How it decides

- A request that arrives, and a request that ends, both switch pacing on at once. A prompt may be
  about to start, and a poll would see it too late.
- While requests are in flight it polls the server's `/slots`. Pacing stays on while a slot is
  processing and has decoded no token, or while a forwarded request has not reached a slot that is
  free for it. Otherwise it goes off.
- With nothing in flight pacing is left on, ready for the next prompt.
- If `/slots` cannot be read (server started with `--no-slots`, wrong API key, server down),
  pacing stays on for the whole request: generation is slower, the desktop is safe. The reason is
  logged once.
- On SIGINT or SIGTERM the control block is put back as it was found.

## Limits

- Pacing is one setting for the whole server. With several slots, a prompt in one slot paces
  generation in the others.
- Only requests that go through the governor are seen. A client that talks to the server
  directly finds pacing on and keeps it through generation.
- The queue priority is the server's (`GGML_VK_QUEUE_PRIORITY_LOW`), not the governor's.
- HTTP/1.1 without TLS, no authentication of its own. It listens on localhost unless told
  otherwise.
- Not here yet: idle detection, a closed loop on frame pacing, Ollama endpoints, CPU routing
  for generation (`../DOSSIER.md` §7, §8).
