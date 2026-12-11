# Asahi–macOS parity benchmark on the M1 Max (issue #2)

Execution spec. One machine, two boots: the M1 Max MacBook Pro 14" (MacBookPro18,4, 64 GB, 120 Hz ProMotion) of DOSSIER.md §1–§4.13, under Fedora Asahi and under its own macOS 27.2.1. Three models, the same files on both boots, the same request, the same desktop load, three rounds each. The result is a side-by-side table with no pass/fail bar. It, together with what already exists for macOS (Splash, below), is the input to deciding whether a3i should do anything on macOS. This plan does not make that decision.

## Context

Issue #2 (https://github.com/mercurious/a3i/issues/2) asks for benchmarks of local LLMs on macOS against Asahi Linux. a3i itself (the Vulkan pace patch, the Wayland governor, the systemd units) has nothing to run on macOS.

**Not the MacBook Air.** Its macOS boot is managed, and a Sentinel agent was seen contending for CPU and GPU (2026-12-11), so its numbers would measure that agent.

**Why a fresh Asahi run.** The recorded gate 2 run (`lab/results/gate2.json`, 12-07) has neither Qwen4 nor a stock row. It is one run per cell, and its `"off"` row is the patched build on a LOW queue, which §4.9 puts at 90–97% of stock prompt speed. Every Asahi number in the table comes from this plan's run. `gate2.json` is used only to cross-check that the setup reproduces.

**What already exists on macOS: Splash.** [paperniuk/splash](https://github.com/paperniuk/splash) (Apache-2.0, 1.8.0-m1, released 2026-12-09) is an M1/M2 port of Inco's Splash engine. It has Metal kernels written for Apple7/8 GPUs, Neural Engine prefill for dense models, DFlash2 speculative decoding, and a prebuilt installer. Its README reports for an M1 Max with 64 GB:
- Qwen4-35B-A3B UD-Q4_K_M at 125 tok/s decode and Inkling-2-Mini UD-Q4_K_M at 59 tok/s, both with the draft, on a short prompt.
- "macOS aborts a GPU command that holds the GPU for too long while the display needs it (`ImpactingInteractivity`)". Splash's default `--prefill-mode bounded` keeps every prefill command buffer within 2 s (`--prefill-bound-ms`), and halves the bound after an abort, down to 500 ms.

So macOS already enforces a GPU-time limit for the display's sake, and the leading M1 engine already slices prefill to stay under it. The limit is in seconds, not in frames. Whether that keeps a 120 Hz desktop smooth is exactly what this benchmark measures. Splash does not run Gemma. DOSSIER.md does not mention Splash yet; step 7 adds it.

## Models

The same three files on both boots, in `~/models`:

| Key | Model | File(s) | Bytes | sha256 |
|---|---|---|---|---|
| `small` | gemma-4-E4B q4_0 | `gemma-4-E4B_q4_0-it.gguf` | 5,154,941,280 | `676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee` |
| `mid` | Inkling-2-Mini UD-Q4_K_XL | `Inkling-2-Mini-GGUF/Inkling-2-Mini-UD-Q4_K_XL.gguf` | 17,629,760,736 | `e64276656f072e9b2197a61723667cbdb71da66a716ffd966e572c21088f3cd3` |
| `qwen4` | Qwen4-35B-A3B UD-Q4_K_XL, 2 files | `Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf` | 24,719,106,144 | `df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6` |
| | | `Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf` | 11,520,258,240 | `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` |

The sources are `google/gemma-4-E4B-it-qat-q4_0-gguf`, `unsloth/Inkling-2-Mini-GGUF` and `unsloth/Qwen4-35B-A3B-GGUF` (folder `UD-Q4_K_XL/`), all ungated. Qwen4 facts from the model repo's `engram/README.md`:
- The second file holds only the per-layer n-gram table `per_layer_token_embd.weight` (IQ4_NL, 11.5 GB).
- llama.cpp loads both files when given the first.
- Unsloth's own command keeps the table in system RAM with `-ot per_layer_token_embd=CPU`.

Without that flag the model needs about 34 GiB of GPU memory, more than Honeykrisp's default heap of half of RAM (31 GiB, DOSSIER.md §5). Qwen4 therefore runs with `-ot per_layer_token_embd=CPU` on both boots and in every row, so the argv is identical.

Qwen4 support (ggml-org/llama.cpp#33626, merged 2026-12-03) is in tag b13019, which is 50 commits ahead of it. The Unsloth bundle on Asahi ran Qwen4-35B-A3B under Unsloth Studio (DOSSIER.md §3). The patched build is that bundle's source plus `patch/` [INFERENCE: it loads Qwen4; step 2 checks it].

Request size per model (`gate1.PROMPT_CHARS`, `gate1.DECODE_TOKENS`): small 24,000 characters / 512 tokens, mid and qwen4 12,000 / 192. Qwen4 takes mid's size, the way `air.py` sized Qwen3.5-4B.

## Rows

| Boot | Row | Server | What it shows |
|---|---|---|---|
| Asahi | `stock` | `~/.unsloth/llama.cpp/build/bin/llama-server` (b13019, Vulkan, unpatched, default queue) | What a user gets from llama.cpp |
| Asahi | `off` | `lab/llama-paced/bin/llama-server`, LOW queue, pacing 0/0/0 | a3i's build with pacing off |
| Asahi | `governor` | the same server through `a3i-governor` (3 ms budget, `HEAVY_GRAPHS`, idle detection off) | a3i as installed |
| macOS | `metal` | stock llama.cpp b13019, Metal, static build | What a user gets from llama.cpp |
| macOS | `splash` | `splash-m1 serve`, 1.8.0-m1, defaults (bounded prefill, DFlash2 draft) | What already exists on macOS; mid and qwen4 only |

The Asahi kernel has `asahi.debug_flags=281474976710656` (compute preemption, §4.9) for all three Asahi rows, as installed. `stock`, `off`, `governor` and `metal` send the identical `/completion` request. `splash` serves only the chat API, so its request differs (step 5). Splash is a reference row, not part of the parity comparison.

## Approach

Step 1 can run now under macOS. Step 2 is under Asahi, and steps 3–6 under macOS again. Step 7 runs after both.

### 1. Code (under macOS, now): instrument, driver, two shared-code edits

**1a. `lab/gate0.py`.** Add the module constant `CHROME = shutil.which("google-chrome") or "chromium-browser"` next to `PORT`, and use it in `start_chrome()` in place of the inline expression. Linux behavior is unchanged.

**1b. `lab/gate1.py`.** Add the module dict `SERVER_ARGS = {}  # model key -> extra llama-server arguments` next to `PROMPT_CHARS`, and append `*SERVER_ARGS.get(model_key, [])` to `argv` in `server()`. Existing gates leave it empty, so their behavior is unchanged.

**1c. `lab/macos/frames.swift` (new): the macOS counterpart of `es2gears_wayland`.** Follow the lab's C convention: a header comment with what it does, usage and the build line. Build with:

```sh
swiftc -O -swift-version 5 -parse-as-library -o lab/macos/frames lab/macos/frames.swift
```

- `@main enum Frames { static func main() }`. Start with `setvbuf(stdout, nil, _IOLBF, 0)`, then `NSApplication.shared` with the `.regular` activation policy.
- The window is an `NSWindow` of 300×300 at (40, 40), `styleMask: [.titled]`, titled `a3i frames`. Set `level = .floating` so it stays above Chrome, as es2gears did on KWin. Call `makeKeyAndOrderFront(nil)` and `NSApp.activate(ignoringOtherApps: true)`.
- Keep `ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .latencyCritical], reason: "a3i frames")` for the process lifetime, so App Nap stays off.
- The content view is an `NSView` subclass with `wantsLayer = true` and `layer = CAMetalLayer`: `device = MTLCreateSystemDefaultDevice()`, `pixelFormat = .bgra8Unorm`, `contentsScale = 2`, `drawableSize = 600×600`.
  - In `viewDidMoveToWindow`, create `displayLink(target:selector:)`.
  - Set `preferredFrameRateRange = CAFrameRateRange(minimum: 120, maximum: 120, preferred: 120)`, or ProMotion may run the window slower.
  - Add the link to `.main` in `.common` mode.
- Each tick:
  - Get `nextDrawable()`, and return on nil.
  - Build one command buffer whose render pass clears the drawable to a color cycling with the tick. The content changes every frame, so the window server must composite it.
  - In `addPresentedHandler`, if `presentedTime > 0`, append it to an array under an `NSLock`. A drawable with presentedTime 0 was dropped and is not counted.
  - `present`, then `commit`.
- A `Timer` repeats every 5.0 s on the main run loop. It swaps out and sorts the presented times. It computes `n`, the elapsed seconds since the last report (`CACurrentMediaTime`), and the max gap between consecutive presented times, carrying the previous window's last time over. It prints exactly `"%d frames in %.3f seconds = %.3f FPS max_gap_ms %.1f thermal %d"`, with `ProcessInfo.processInfo.thermalState.rawValue` (0 nominal … 3 critical). The prefix matches `run.Gears`' regex.
- The default SIGTERM handling ends it.

**1d. `lab/parity.py` (new): one driver for both boots.** It uses `air.py`'s pattern: import `gate0, gate1, gate2, run` and set module attributes at import. Do not import `air.py`, which reads `/proc/meminfo`. Stdlib only, no type hints, and it must run on the system Python 3.9.6 of macOS.

Module docstring:
- Usage: `parity.py [small|mid|qwen4 ...]` runs this boot's rows into `results/parity/asahi.json` or `results/parity/macos.json`. `parity.py table` prints and writes the side-by-side table.
- The rows table above, and that there is no pass bar.
- DOSSIER.md §4.15.

At import, for both boots:
```python
CORPUS = run.LAB / "macos/corpus.txt"
ROUNDS = 3
SIDE = "macos" if sys.platform == "darwin" else "asahi"
run.HZ = 120
run.RES = run.LAB / "results/parity"
run.MODELS["qwen4"] = run.MODELS["small"].parent / "Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf"
gate1.PROMPT_CHARS["qwen4"] = gate1.PROMPT_CHARS["mid"]
gate1.DECODE_TOKENS["qwen4"] = gate1.DECODE_TOKENS["mid"]
gate1.SERVER_ARGS["qwen4"] = ["-ot", "per_layer_token_embd=CPU"]
```
`prompt_text(chars)` reads `CORPUS`, asserts `len(text) >= chars` and returns `text[:chars]`. If the file is missing, it exits with `"parity.py: lab/macos/corpus.txt missing; export it under Asahi (step 2)"`. Assign it as `run.prompt_text = prompt_text` on both boots, so both read the identical bytes.

macOS only, at import:
```python
run.LLAMA_SERVER = run.LAB.parent / "build-metal/bin/llama-server"
gate0.CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
gate0.sampler = lambda: None   # reads /sys cpufreq and /proc; serve() looks the name up at call time
run.Gears = Frames             # gate1.desktop calls run.Gears() at call time
run.cpu_seconds = cpu_seconds
SPLASH_PORT = 18736
```
- `class Frames(run.Gears)`:
  - `__init__` starts `[str(run.LAB / "macos/frames")]` with `stdout=PIPE, stderr=DEVNULL, text=True` as `self.proc` (no `stdbuf`). It sets `self.windows = []` and `self.extra = []`, starts a daemon reader thread, and sleeps 2 s.
  - `_read` matches `r"frames in ([\d.]+) seconds = ([\d.]+) FPS max_gap_ms ([\d.]+) thermal (\d)"`. It appends `(time.monotonic(), secs, fps)` to `windows` and `(end, secs, max_gap_ms, thermal)` to `extra`.
  - `details(t0, t1)` applies `within`'s ≥80% overlap rule to `extra`. It returns `{"frames_max_gap_ms", "thermal_max"}`, or `{}`.
- `cpu_seconds(pid)` parses `ps -o time= -p <pid>` (`0:36.22`, `1:02:03.45`): split on `:` and fold `total = total * 60 + float(part)`.

Pieces:
- `machine()`. Both boots record `chrome_version` (`<CHROME> --version`) and the `--version` line of each server used.
  - Asahi adds `kernel` (`uname -r`), `preemption` (whether `/proc/cmdline` contains `asahi.debug_flags=281474976710656`), `mesa` (the `driverInfo` line of `vulkaninfo --summary`), `llama_server_stock`, `llama_server_paced`, and `governor_commit` (the last commit touching `governor/`).
  - macOS adds `os` (`sw_vers -productVersion`), `hw_model` (`sysctl -n hw.model`), `power` (the quoted source in the first line of `pmset -g batt`), `llama_server_metal`, and `splash_version` (`splash-m1 --version`, or None).
- `check_files(m)` checks size and sha256 (`hashlib`, the same code on both boots) of every model file in use, including the second Qwen4 file. A mismatch with the Models table exits before any server starts.
- `request(model_key, srv, port, row)` is `gate2.request` without `run.Probes` and pace counts. Asahi's probes (vkprobe at 120 Hz, cpuprobe, PSI) add GPU and CPU load that macOS would not have, so they are left out on both boots.
  - The body is `{"prompt": run.prompt_text(gate1.PROMPT_CHARS[m]), "n_predict": gate1.DECODE_TOKENS[m], "ignore_eos": True, "cache_prompt": False}`, sent with `gate2.complete(port, body, False)`.
  - Record `server_cpu_cores`, `first_body_byte_s` and `timings`, sleep 1.5 s, and split at `t0 + prompt_ms/1e3`.
  - Per phase, record `{"tok_s", "seconds", "gears_fps_windows": run.GEARS.within(*span), **getattr(run.GEARS, "details", lambda *a: {})(*span), **gate0.window_stats(*span)}`.
- `splash_request(model_key)` (macOS) is a streamed `POST /v1/chat/completions` to `127.0.0.1:SPLASH_PORT`.
  - The body is `{"model": <served name>, "messages": [{"role": "user", "content": f"Round {i}.\n\n" + prompt}], "max_tokens": DECODE_TOKENS[m], "temperature": 0, "stream": True, "stream_options": {"include_usage": True}, "reasoning_effort": "none"}`. The round line comes first so each round misses Splash's prefix cache.
  - `t_first` is the first chunk with non-empty `content` or `reasoning_content`.
  - Record `prompt_tokens` and `completion_tokens` from `usage`. Prefill t/s is `prompt_tokens / (t_first - t0)` (includes HTTP and template overhead). Decode t/s is `(completion_tokens - 1) / (t_end - t_first)`.
  - Phase windows split at `t_first`. Splash cannot be held to `ignore_eos`, so `completion_tokens` may be short of 192; it is recorded as is.
- `rows(model_key, out)` yields `(row, block, round, result)` per boot.
  - Asahi:
    - `with gate1.server(m, "parity-stock", paced=False)`: one warm-up `/completion` (the full prompt, `n_predict` 1), then, for each block in `("clean", None), ("scroll", "scroll")`, `with gate1.desktop(mode):` `ROUNDS` × `request(..., "stock")`.
    - Then `with gate1.server(m, "parity-a3i", {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}, paced=True)`: `gate1.pace_set(*gate2.PATTERN)` and the same warm-up, which learns node costs as gate2 does. Per block, `ROUNDS` × (`off` via `gate2.route((0, 0, 0), "parity")`, then `governor` via `gate2.route(None, "parity")`), alternating so drift falls on both.
  - macOS:
    - `metal` through `gate1.server(m, "parity-metal", paced=False)` as Asahi's stock.
    - Then, for mid and qwen4, `splash`. Start `splash-m1 serve --model-dir <run.MODELS[m]> --port 18736 --language-only`, logging to `results/parity/splash-<m>.log`. Poll `GET /v1/models` until 200 (600 s timeout); the served name comes from that response. Send one warm-up chat request (`max_tokens` 1), then run the blocks as above. Terminate the server afterwards.
- Store `out["models"][m][block][row]` as a list of rounds. Call `show()` and `run.save(SIDE, out)` after each request. `show()` prints one line per phase: row, round, t/s, the FPS windows, and for scroll Chrome's `fps`, `late_pct` and `max_frame_gap_ms`, plus on macOS the max gap and thermal state.
- Checks that stop the run: within a boot, `timings.prompt_n` must be equal across rows for a model, and `predicted_n` must equal `DECODE_TOKENS`. On macOS, `prompt_n` must also equal the value in `asahi.json` when that file is present.
- `table()` reads both JSON files and writes `results/parity/table.md`, which it also prints. Each row is model × boot-row. Its columns are `Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS | Chrome late % (scroll, prompt / generation)`.
  - Cells are `clean / scroll`. t/s is the median of rounds with the range in parentheses. Worst FPS is the minimum over every window of every round, or `n/r` when there is none.
  - Splash rows carry a `†`, footnoted as a different engine, chat request and speculative decoding, so they are not parity.
- `main()`:
  - Create `run.RES` and call `gate0.serve()`.
  - Set `out = {"side", "machine", "hashes", "rounds", "prompt_chars", "decode_tokens", "server_args", "models": {}}`. If models were given on the command line and `<SIDE>.json` exists, keep its `"models"` (gate2's merge pattern).
  - Run each model (default: all three), then call `run.save`.

**1e. `.gitignore`.** Add `/build-metal/` and `/lab/macos/frames`.

**Checks, under macOS now:**
- `/usr/bin/python3 -m py_compile lab/parity.py lab/gate0.py lab/gate1.py`.
- Build `frames`, then `cd lab && (./macos/frames & p=$!; sleep 16; kill $p)`. Expect two or three lines near 120 FPS with `max_gap_ms` about 8.3–17 and `thermal 0`. A full-screen app over the window should read near 0 FPS, which proves it counts presented frames, not callbacks.

Commit with the eval `commit` namespace (`d.only` on the files above) and push. On Asahi, `python3 lab/gate0.py smoke` is the regression check for 1a and 1b (step 2).

**Status: done 2026-12-11 under macOS** (commits 58c2a92, f0cc72f).
- Compile: ok.
- `frames` with Tern open: 106–108 FPS. With Tern quit: 116.9 / 119.8 / 119.2 FPS, max gap 16.7 ms, thermal 0.
- `parity.py` on macOS: overrides, `machine()`, `Frames.within`/`details`, the error exits and `table` (on made-up data) all checked.
- Not done: the full-screen occlusion check (it needs a person at the screen).

### 2. Under Asahi: corpus, files, the Asahi rows (about 2–2.5 h [INFERENCE], machine left alone)

**Next step.** Run in this order, from a terminal in the Plasma session. Steps 2.1–2.3 are short. From 2.6 on, leave the machine alone: no agent session working, no Chrome or other GPU apps of your own open.

**2.1 Pull and check the bundle.**
```sh
cd ~/a3i && git pull                       # expect f0cc72f or later: lab/parity.py present
ls ~/.unsloth/llama.cpp/*.md >/dev/null    # the corpus source; if this fails, STOP and ask the user
```

**2.2 Freeze the corpus and push it at once**, so it is safe whatever happens to the run.
```sh
cd ~/a3i/lab
python3 -c 'import run; open("macos/corpus.txt", "w").write(run.prompt_text(24000))'
wc -c macos/corpus.txt                     # at least 24000
git add macos/corpus.txt
git commit -m "lab/macos: the M1 Max's gate 2 prompt corpus, frozen for the parity run"
git push
```
`run.prompt_text` here is gate 2's original: the `*.md` of the Unsloth bundle `~/.unsloth/llama.cpp` (commit 2b6867f, not resolvable upstream). No other copy of that corpus is known; the choice of a new corpus belongs to the user.

**2.3 Download Qwen4** (36.2 GB, the two files):
```sh
mkdir -p ~/models/Qwen4-35B-A3B-GGUF
for n in 1 2; do f=Qwen4-35B-A3B-UD-Q4_K_XL-0000$n-of-00002.gguf
  curl -fL -C - -o ~/models/Qwen4-35B-A3B-GGUF/$f https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/UD-Q4_K_XL/$f; done
```
Gemma and Inkling are already in `~/models`. `parity.py` checks size and sha256 of every file before it starts. On a mismatch for gemma or Inkling, download that file again from its repository (Models table); this plan uses those files, not whatever is on disk.

**2.4 Preconditions.**
```sh
systemctl --user stop a3i-llama a3i-governor     # a loaded model there holds GPU memory
pgrep -fl -i 'ollama|unsloth' || echo clear      # neither may run
grep -o 'asahi.debug_flags=281474976710656' /proc/cmdline
ls ~/a3i/lab/llama-paced/bin/llama-server ~/a3i/governor/target/release/a3i-governor ~/.unsloth/llama.cpp/build/bin/llama-server
command -v es2gears_wayland google-chrome
uptime                                           # load average under 2 before 2.6
```
- AC power.
- If the paced server or the governor is missing, build it per AGENTS.md.

**2.5 Regression check for 1a and 1b:** `cd ~/a3i/lab && python3 gate0.py smoke` still starts Chrome and prints its blocks.

**2.6 The run.** Three invocations, so a failure costs one model; each merges into `results/parity/asahi.json`:
```sh
cd ~/a3i/lab
python3 parity.py small && python3 parity.py mid && python3 parity.py qwen4
```
Each invocation first hashes its own model's files (5.2, 17.6 and 36.2 GB) before the server starts.

**2.7 Cross-check before committing.**
- `small`/`mid` `prompt_n` must be 6792 and 3393, gate 2's. `parity.py` stops on any mismatch between rows by itself.
- The `off` speeds should land near gate2.json's `off` row (249.5 / 239.4 and 64.9 / 63.1 prompt t/s). A large gap means the setup changed and goes into §4.15.
- If Qwen4 fails to load (an out-of-device-memory error in `results/parity/gate1-qwen4-parity-*.log`), record it and stop; do not change the flags without the user.

**2.8 Commit, push, restore.**
```sh
cd ~/a3i
python3 lab/parity.py table
git add lab/results/parity
git commit -m "lab/results/parity: the Asahi rows of the parity benchmark (stock, off, governor)"
git push
systemctl --user start a3i-llama a3i-governor
```
Then reboot into macOS for step 3.

**Status: done 2026-12-11 under Asahi** (commits 9e7a520, 679e780).
- All three models × clean/scroll × 3 rounds; `prompt_n` 6792 / 3393 / 3046, `predicted_n` complete; hashes match the Models table.
- `off` runs 7–14% faster on prompt and 33–39% faster on generation than gate2.json's `off` row. Gate 2 ran vkprobe and cpuprobe; parity does not. This goes into §4.15.

### 3. Under macOS: tools, llama.cpp, models

Already present on this machine (checked 12-11): macOS 27.2.1, Xcode, Homebrew, Google Chrome, `swiftc`, Python 3.9.6.

```sh
brew install cmake ninja ffmpeg      # ffmpeg: gate0.serve() builds the gitignored clip.webm
cd ~/a3i && git pull
git clone --depth 1 --branch b13019 https://github.com/ggml-org/llama.cpp build-src   # tag b13019 = 7f6ead10de4f
cmake -S build-src -B build-metal -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_METAL=ON -DBUILD_SHARED_LIBS=OFF \
    -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_TESTS=OFF
cmake --build build-metal --target llama-server
build-metal/bin/llama-server --version          # must name build 13019 / 7f6ead1
```
- `GGML_METAL_EMBED_LIBRARY` defaults to ON with Metal, so Command Line Tools suffice. `BUILD_SHARED_LIBS=OFF` makes one binary, run in place.
- Asahi's stock row is the Unsloth bundle of b13019 (2b6867f), not the tag. Only the backend differs by design; both `--version` lines go into the results.
- Models: the three downloads into `~/models` at the Models table's paths. The macOS copies under `~/.ollama` (qwen3.8:27b, qwen3.5:4b, gemma4:12b) are not used.
- Splash: `curl -fsSL https://github.com/paperniuk/splash/releases/latest/download/install-m1.sh | sh` installs `splash-m1` (it needs macOS ≥ 26.4). Record `splash-m1 --version`, which must be 1.8.0-m1.
  - `splash-m1 serve` requires `--model OWNER/REPO[:VARIANT]` even with `--model-dir`; there it names the API's model ID and the family. `parity.py` passes `unsloth/Inkling-2-Mini-GGUF:UD-Q4_K_XL` and `unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL` (`SPLASH_MODELS`).
  - `--model-dir` asks no Hub, so the DFlash2 drafts must be in the Hugging Face cache first: `incoai/Inkling-2-Mini-DFlash2` and `incoai/Qwen4-35B-A3B-DFlash2` (`snapshot_download` with Splash's own Python, which has `huggingface_hub`). Start each model once before the run.

**Status: done 2026-12-11 under macOS.**
- `~/.ollama` models deleted, with the user's approval: the three models (59 GB) did not fit in the 37 GB free. 14 GB are left with everything in place.
- `build-metal/bin/llama-server --version`: `build 1, commit 7f6ead1`. The shallow clone counts one commit, so the build number reads 1; the commit is tag b13019's.
- Hashes match the Models table (`parity.check_files`).
- Splash 1.8.0-m1 serves the local files with no contingency (step 4 not needed): mid was ready in 55 s, qwen4 (the split pair) in 50 s, and both answered a short chat.

### 4. Splash file contingency

`splash-m1 serve --model-dir` takes a GGUF file. If it rejects Q4_K_XL or the two-file Qwen4 set, set `PARITY_SPLASH_MID` / `PARITY_SPLASH_QWEN4=unsloth/<repo>:UD-Q4_K_XL`, which serves `--model <id>` instead. If it rejects that as well, use the `UD-Q4_K_M` its README lists. `macos.json` records the source per model in `splash_source`. Splash's numbers are a reference either way.

### 5. Under macOS: run (about 1–1.5 h [INFERENCE], machine left alone)

Preconditions:
- AC power.
- Tern quit; run omp, if needed, in Terminal. On 12-11 with Tern open, idle `frames` read 106–108 FPS. With Tern quit, at the same load average (about 12), it read 116.9–119.8 FPS.
- The machine has settled after boot: load average under 2, with Spotlight/media indexing done (`media-indexer`, `duetexpertd`, `contactsd` were still busy 39 min after boot). Even with Tern quit, each 5 s window still had a 16.7 ms gap, one missed refresh. Rerun step 1's frames check first; it should read near 120 with a max gap of about 8.3 ms.
- Ollama quit: `pgrep -fl -i ollama` prints nothing. `ollama list` starts Ollama.app, so don't run it.
- Other apps quit.
- Displays → Refresh Rate: ProMotion.
- The frames window stays visible.

From `~/a3i/lab`:
```sh
caffeinate -di python3 parity.py small
caffeinate -di python3 parity.py mid
caffeinate -di python3 parity.py qwen4
python3 parity.py table
```
Stop and fix if:
- `prompt_n` differs from `asahi.json`.
- Chrome's reported renderer names SwiftShader instead of ANGLE Metal.
- Idle frames read well below 120. In that case set the panel to a fixed 120 Hz, record it, and rerun step 1's frames check.

Commit `results/parity/macos.json`, `table.md` and the logs.

**Status: done 2026-12-11 under macOS.**
- Preconditions not met, and the user chose to run anyway: load average 5.2, with `mediaanalysisd` (Photos analysis) at 55% CPU and an Aerial wallpaper decoding video (`results/parity/macos-preconditions.txt`). Idle `frames` read 117.6–119.9 FPS, and each window had one 16.7 ms gap.
- The first Splash attempt stopped at the 1-token warm-up, because its one token streamed no content. The warm-up no longer needs a token; a real round still does.
- In the second attempt the scroll block repeated the clean block's round lines, so Splash served those prompts from its prefix cache (3392 of 3411 tokens cached). Round lines now run on across blocks, and a round that hits the cache stops the run. Mid and qwen4 were rerun in full; `macos-run.log` keeps all three attempts.
- `prompt_n` matches `asahi.json`. Splash answered 172–192 tokens for qwen4, short of 192 (no `ignore_eos`).
- Chrome 158.0.8127.37 under macOS, 159.0.8154.58 under Asahi.

### 6. If a phase gives no FPS window

A phase shorter than one 5 s window shows `n/r`. Do not lengthen the request: it must stay identical across rows.

### 7. Record

- `DOSSIER.md`:
  - New `### 4.15 Parity: Asahi and macOS on the same M1 Max` after §4.14, in §4.14's format.
    - Setup bullets: the date and time span of each boot; kernel, boot flag and Mesa; macOS version and power; every `--version`; Chrome versions and renderers; Splash version and flags; the `-ot` for Qwen4; and the instruments. es2gears under Asahi and `frames` under macOS are different instruments, both counting 5 s windows at 120 Hz. Compare the FPS columns as levels, not frame for frame.
    - The Air line: managed macOS boot, a Sentinel agent contending.
    - `results/parity/table.md` as one table per model.
    - Caveats:
      - Three rounds per cell, with drift seen in §4.6 and §4.14.
      - Thermal state is recorded on macOS only.
      - Splash's request differs (chat template, round line, speculative decoding, possibly short answers), so its t/s are not parity.
      - Asahi's stock is the Unsloth bundle and macOS's the tag.
    - What the numbers say, in prose, with no verdict line.
  - `## 5. Prior art`: a ✔ row for Splash with its link, what it is (M1/M2 port of Inco's engine, Apache-2.0, 1.8.0-m1), the models it serves and its README's M1 Max numbers, the `ImpactingInteractivity` abort, and bounded prefill (2 s, down to 500 ms). Add its measured row from §4.15.
  - Header line 3: "§4.14 is a MacBook Air." becomes "§4.14 is a MacBook Air; §4.15 is the M1 Max under Asahi and macOS."
  - §8 table: row `M. macOS parity`. Work: `lab/parity.py`. Pass: none, a side-by-side. Fail means: n/a. Status: done, with the date and a pointer to §4.15.
  - §10: the Qwen4 line becomes "IQ-quant files: not run; IQ quants are reported slow on stock Mesa. Qwen4-35B-A3B UD-Q4_K_XL: §4.15."
- `README.md`:
  - "Macs" table: change the M1 Max row's "Measured" to also name "and under macOS: the same models against stock Metal and Splash (`DOSSIER.md` §4.15)".
  - New `## macOS` section before `## Install`: two sentences (a3i does not run on macOS; this is how the two compare), the clean-desktop columns of `table.md`, and one line naming Splash as the M1/M2 macOS engine, with its link.
- `lab/README.md`:
  - Build: the `swiftc` line and the `build-metal` lines (macOS only).
  - Runs: `python3 parity.py [small|mid|qwen4]  # both boots of the M1 Max; table: python3 parity.py table`.
  - Results: rows for `results/parity/asahi.json` and `macos.json`.
- `AGENTS.md`:
  - The `lab/` row of Key Directories: add `` `parity/`: the M1 Max under Asahi and macOS, from `parity.py` `` beside `air/`, and the `lab/macos/` instrument and corpus.
  - Testing & QA: add `python3 parity.py [small|mid|qwen4] | table` (no verdict).
  - Rejected Approaches is unchanged unless the user decides on a macOS port.

**Status: done 2026-12-11.** DOSSIER.md §4.15, §5 (Splash), header, §8 row M and §10; the README `## macOS` section and Macs row; lab/README.md; AGENTS.md.

### 8. Draft reply to issue #2

Write it into the final message without posting it. 4–8 sentences plus the clean-desktop table:
- Same M1 Max and the same three files and request on both boots. Only the OS and GPU backend differ.
- Prompt and generation speeds, stock Vulkan, a3i and stock Metal.
- What the desktop frame rate did on each.
- That Splash exists for M1/M2 under macOS, and what it measured here.
- Link: `https://github.com/mercurious/a3i/blob/main/DOSSIER.md#415-parity-asahi-and-macos-on-the-same-m1-max`.

## Critical files & anchors

- `lab/gate0.py` `start_chrome` (1a), `serve`, `window_stats`.
- `lab/gate1.py` `server` (1b), `desktop`, `pace_set`.
- `lab/gate2.py` `PATTERN`, `route`, `governor`, `complete`, `request` (the template for `parity.request`).
- `lab/air.py`: the override pattern.
- `lab/results/gate2.json`: cross-check only.

## Verification

1. Step 1's checks pass under macOS, and `gate0.py smoke` passes under Asahi.
2. `build-metal/bin/llama-server --version` names 13019 (7f6ead1).
3. `asahi.json` holds 3 models × 2 blocks × 3 rows × 3 rounds. `macos.json` holds 3 × 2 × 3 for `metal` and 2 × 2 × 3 for `splash`. `prompt_n` is equal across all llama.cpp rows per model, and `hashes` match the Models table on both boots.
4. `table.md` has every model × row, and no cell is empty except an honest `n/r`.

## Out of scope

No macOS port, installer path, governor or launchd change, MoltenVK or Vulkan build on macOS, and no change to Splash. Whether a3i does anything on macOS is decided after §4.15, by the user.
