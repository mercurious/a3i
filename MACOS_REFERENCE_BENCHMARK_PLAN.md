# Commit the macOS reference-benchmark plan (issue #2)

## Now, in this session

The user chose not to bench the MacBook Air under macOS: that boot is managed, and a Sentinel agent contends for CPU and GPU. The benchmark will run later on the M1 Max (private machine) under macOS. This session only commits the plan for that run.

1. Create `lab/macos/PLAN.md` holding exactly the text between `<!-- BEGIN PLAN.md -->` and `<!-- END PLAN.md -->` below, markers excluded.
2. Commit only that file with the eval `commit` namespace:
   ```py
   d = await commit.draft()
   await d.only("lab/macos/PLAN.md")
   await d.commit("lab/macos: plan the macOS reference benchmark on the M1 Max (issue #2)",
                  ["- Stock llama.cpp b13019 on Metal against the recorded Asahi gate 2 run, same request and bars",
                   "- Decides whether a macOS port is justified; the managed MacBook Air boot is excluded (agent contention)"])
   ```
3. Push so the M1 Max can pull it: `git push origin main` (branch `main` tracks `origin/main`, https://github.com/mercurious/a3i). If the push is rejected as non-fast-forward, run `git pull --rebase origin main` and push again; on any other failure (auth), report the error and leave the commit local.
4. Verify: `git show --stat HEAD` lists one file, `lab/macos/PLAN.md`; `git status -sb` shows `## main...origin/main` with no ahead count. `MACOS_REFERENCE_BENCHMARK_PLAN.md` at the repo root is an untracked copy of this file saved by the user: do not commit or delete it; mention it in the final message. Nothing is built or run.

<!-- BEGIN PLAN.md -->
# macOS reference benchmark on the M1 Max (issue #2)

Execution spec. Run top to bottom on the M1 Max: step 1 under Asahi, the rest under macOS.

## Context

Issue #2 (https://github.com/mercurious/a3i/issues/2) asks whether there are benchmarks of local LLMs on macOS against Asahi Linux. a3i itself (the Vulkan pace patch, the Wayland governor, the systemd units) has nothing to run on macOS. This plan measures whether a macOS port is justified, and packages only that measurement.

**Machine.** The M1 Max MacBook Pro 14" (64 GB, 120 Hz) of DOSSIER.md §1–§4.13, booted into its own macOS. Not the MacBook Air: its macOS boot is managed, and a Sentinel agent was seen contending for CPU and GPU (2026-12-11), so its numbers would measure that agent.

**Asahi baseline, already on record.** `lab/results/gate2.json` (12-07 23:42–00:09), row `"off"`. That is the patched build with pacing off, on a LOW queue, kernel with `asahi.debug_flags=281474976710656`, Google Chrome, one run per cell. Cells are clean / Chrome scrolling:

| Model | prompt_n / predicted_n | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS |
|---|---|---|---|---|---|
| `small` gemma-4-E4B q4_0 (5.2 GB) | 6792 / 512 | 249.5 / 239.4 | 14.33 / 14.34 | 91.9 / 90.4 | 119.6 / 120.2 |
| `mid` Inkling-2-Mini UD-Q4_K_XL (17.6 GB) | 3393 / 192 | 64.9 / 63.1 | 5.16 / 5.14 | 99.8 / 100.1 | 120.0 / 120.0 |

**Decision rule.** Run stock llama.cpp b13019 on Metal under macOS with the same request, and measure the desktop with a macOS stand-in for es2gears. The bars are gate 2's, at 120 Hz: the prompt at ≥105 FPS and generation at ≥110, worst 5 s window.
- **Pass:** macOS keeps the desktop smooth with inference unpaced. There is no macOS port; macOS goes on record as the reference a3i is trying to reach on Asahi.
- **Fail:** a Metal pacing port is justified. It gets its own plan and is not built here.

Either way the deliverables are the same: the lab harness, the results, DOSSIER §4.15, a README table, and a draft reply to the issue. Out of scope: no installer path, governor or launchd change, and no MoltenVK or Vulkan build on macOS.

## Approach

### 1. Under Asahi on the M1 Max: export the prompt corpus

The M1 Max's gate 2 prompts come from `run.prompt_text()` over the Unsloth bundle `~/.unsloth/llama.cpp`. That is commit 2b6867f, which GitHub's API does not resolve upstream. Its `*.md` differ from tag b13019's: the same 24,000 characters gave 6,792 tokens there and 6,425 from `build-src` on the Air. macOS has no copy of the bundle, so freeze the exact text in the repo:

```sh
cd ~/a3i/lab && python3 -c 'import run; open("macos/corpus.txt", "w").write(run.prompt_text(24000))'
git add macos/corpus.txt && git commit -m "lab/macos: the M1 Max's gate 2 prompt corpus, frozen for macOS" && git push
```

24,000 characters covers both requests, since `prompt_text(chars)` is a prefix (mid uses 12,000). If `~/.unsloth/llama.cpp` is gone, stop: no other copy of that corpus is known, and the comparison would need a fresh Asahi baseline on a new corpus. That is a separate decision for the user.

### 2. Under macOS: prerequisites, source, build, models

Not yet checked on the M1 Max's macOS boot: the macOS version (≥14 needed for `NSView.displayLink`), Command Line Tools, Homebrew, Chrome. Install what is missing:

```sh
sw_vers -productVersion
xcode-select --install                       # if `xcode-select -p` fails
brew install cmake ninja ffmpeg python@3.13 git
# Google Chrome from google.com/chrome if /Applications/Google Chrome.app is missing
git clone https://github.com/mercurious/a3i ~/a3i     # or git -C ~/a3i pull
```

Build stock llama.cpp b13019 with Metal, from `~/a3i`:

```sh
git clone --depth 1 --branch b13019 https://github.com/ggml-org/llama.cpp build-src   # tag b13019 = 7f6ead10de4f
cmake -S build-src -B build-metal -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_METAL=ON -DBUILD_SHARED_LIBS=OFF \
    -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF \
    -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_TESTS=OFF
cmake --build build-metal --target llama-server
build-metal/bin/llama-server --version          # must name build 13019 / 7f6ead1
```

- `GGML_METAL_EMBED_LIBRARY` defaults to ON with Metal (b13019 `ggml/CMakeLists.txt:244`). The Metal source is compiled at run time, so Command Line Tools are enough and no `xcrun metal` is needed.
- `BUILD_SHARED_LIBS=OFF` makes one static binary, run in place.
- The server is tag b13019 and the Asahi side was the Unsloth bundle's b13019. Only the backend source matters for speed; `--version` goes into the results.

Models, the files named in `run.MODELS` (both repositories are ungated):

```sh
mkdir -p ~/models/Inkling-2-Mini-GGUF
curl -fL -o ~/models/gemma-4-E4B_q4_0-it.gguf \
  https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/main/gemma-4-E4B_q4_0-it.gguf
curl -fL -o ~/models/Inkling-2-Mini-GGUF/Inkling-2-Mini-UD-Q4_K_XL.gguf \
  https://huggingface.co/unsloth/Inkling-2-Mini-GGUF/resolve/main/Inkling-2-Mini-UD-Q4_K_XL.gguf
shasum -a 256 ~/models/gemma-4-E4B_q4_0-it.gguf ~/models/Inkling-2-Mini-GGUF/Inkling-2-Mini-UD-Q4_K_XL.gguf
# expect 676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee  (5154941280 bytes)
#        e64276656f072e9b2197a61723667cbdb71da66a716ffd966e572c21088f3cd3  (17629760736 bytes)
```

To confirm the Asahi copies are the same files, run `sha256sum` on them under Asahi in step 1 and compare. If a hash differs, download that file from the repository above under Asahi as well, and say in §4.15 which revision each side used.

### 3. Frame-rate instrument: `lab/macos/frames.swift` (new)

This is the macOS counterpart of `es2gears_wayland`; nothing equivalent exists for macOS in the repo. Follow the lab's C convention: a header comment with what it does, usage and the build line. Build with:

```sh
swiftc -O -swift-version 5 -parse-as-library -o lab/macos/frames lab/macos/frames.swift
```

Swift 5 mode avoids Swift 6 strict-concurrency errors in the presented-handler closure.

Behavior:
- `@main enum Frames { static func main() }`. Start with `setvbuf(stdout, nil, _IOLBF, 0)`, then `NSApplication.shared` with `.regular` activation policy.
- The window: an `NSWindow` of 300×300 at (40, 40), `styleMask: [.titled]`, title `a3i frames`, `level = .floating` so it stays above Chrome as es2gears did on KWin. Call `makeKeyAndOrderFront(nil)` and `NSApp.activate(ignoringOtherApps: true)`.
- Keep `ProcessInfo.processInfo.beginActivity(options: [.userInitiated, .latencyCritical], reason: "a3i frames")` alive for the process lifetime (no App Nap).
- The content view is an `NSView` subclass. It sets `wantsLayer = true` and `layer = CAMetalLayer`, with `device = MTLCreateSystemDefaultDevice()`, `pixelFormat = .bgra8Unorm`, `contentsScale = 2` and `drawableSize = 600×600`.
  - In `viewDidMoveToWindow` it creates `displayLink(target:selector:)`.
  - It sets `preferredFrameRateRange = CAFrameRateRange(minimum: 120, maximum: 120, preferred: 120)`. Without it, ProMotion may run the window below 120 Hz.
  - It adds the link to `.main` in `.common` mode.
- Each display-link tick:
  - Get `nextDrawable()`; on nil, return.
  - Make one command buffer with a render pass that only clears the drawable to a color cycling with the tick, so the content changes every frame and the window server must composite it.
  - `addPresentedHandler` on the drawable: if `presentedTime > 0`, append it to an array under an `NSLock`. A drawable with presentedTime 0 was dropped and is not counted.
  - `present`, then `commit`.
- A `Timer` repeats every 5.0 s on the main run loop. It swaps out the presented times and sorts them. It computes `n`, the elapsed seconds since the previous report (`CACurrentMediaTime`), and the max gap between consecutive presented times, carrying the previous window's last time over. Then it prints exactly:
  `"%d frames in %.3f seconds = %.3f FPS max_gap_ms %.1f thermal %d"` with `ProcessInfo.processInfo.thermalState.rawValue` (0 nominal … 3 critical).
  The prefix matches `run.Gears`' regex `frames in ([\d.]+) seconds = ([\d.]+) FPS`.
- Default SIGTERM handling ends it; `gate1.desktop` calls `run.GEARS.proc.terminate()`.

### 4. Shared-code change: Chrome path as a constant in `lab/gate0.py`

- Add the module constant `CHROME = shutil.which("google-chrome") or "chromium-browser"` next to `PORT`, and replace the inline expression in `start_chrome()` (`lab/gate0.py:116`) with `CHROME`. Linux behavior is unchanged.
- This is the only edit to shared gate code; everything else is overridden from `macos.py`, the way `air.py` does it.

### 5. Driver: `lab/macos.py` (new)

Use the `air.py` pattern: import `gate0, gate1, gate2, run`, then set module attributes at import. Do NOT import `air.py`, which reads `/proc/meminfo` at import. Stdlib only, no type hints.

Module docstring:
- Usage: `macos.py [small|mid ...]` → `results/macos/metal.json`.
- What is set and why:
  - frames for es2gears;
  - no vkprobe, cpuprobe, PSI or cpufreq, which are Linux-only;
  - the Metal server;
  - the frozen corpus;
  - three rounds per block, because single runs drift (§4.6, §4.14).
- The pass bar and its meaning: pass = no port, fail = Metal pacing justified, DOSSIER.md §8.

At import:
```python
if sys.platform != "darwin":
    sys.exit("macos.py: macOS only")
CORPUS = run.LAB / "macos/corpus.txt"
FRAMES = run.LAB / "macos/frames"
ASAHI = run.LAB / "results/gate2.json"
SAVE_AS = "metal"
ROUNDS = 3
run.HZ = 120
run.LLAMA_SERVER = run.LAB.parent / "build-metal/bin/llama-server"
run.RES = run.LAB / "results/macos"
gate0.CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
gate0.sampler = lambda: None   # reads /sys cpufreq and /proc; serve() looks the name up at call time
BARS = {phase: fps for phase, (_, _, fps) in gate2.BARS.items()}   # prefill 105.0, decode 110.0
```
`run.MODELS`, `gate1.PROMPT_CHARS` (small 24000, mid 12000) and `gate1.DECODE_TOKENS` (512, 192) stay as they are: they are the M1 Max's.

Pieces:
- `prompt_text(chars)` reads `CORPUS`. If the file is missing, it exits with `"macos.py: lab/macos/corpus.txt missing; export it under Asahi (lab/macos/PLAN.md step 1)"`. It asserts `len(text) >= chars` and returns `text[:chars]`. Assign `run.prompt_text = prompt_text`.
- `class Frames(run.Gears)`, then `run.Gears = Frames`. `gate1.desktop` calls `run.Gears()` at call time.
  - `__init__` starts `subprocess.Popen([str(FRAMES)], stdout=PIPE, stderr=DEVNULL, text=True)` as `self.proc`, sets `self.windows = []` and `self.extra = []`, starts a daemon reader thread, and sleeps 2 s. No `stdbuf`.
  - `_read` matches `r"frames in ([\d.]+) seconds = ([\d.]+) FPS max_gap_ms ([\d.]+) thermal (\d)"`. It appends `(time.monotonic(), secs, fps)` to `windows` and `(end, secs, max_gap_ms, thermal)` to `extra`.
  - `details(t0, t1)` applies the same ≥80% overlap rule as `run.Gears.within`. It returns `{"frames_max_gap_ms": max(...), "thermal_max": max(...)}`, or `{}` when no window fits.
- `cpu_seconds(pid)` runs `ps -o time= -p <pid>` (output like `  0:36.22` or `1:02:03.45`). Split on `:` and fold `total = total * 60 + float(part)`. This replaces `run.cpu_seconds`, which reads `/proc`.
- `machine()` returns `{"os": sw_vers -productVersion, "hw_model": sysctl -n hw.model, "power": the quoted source in pmset -g batt's first line, "llama_server_version": first line of llama-server --version}`.
- `asahi()` loads `ASAHI`. For each model and block it returns the `"off"` row's `{phase: {"tok_s": r[phase]["tok_s"], "min_fps": min(r[phase]["gears_fps_windows"])}}`, plus `"prompt_n"` and `"predicted_n"` from `r["timings"]`.
- `request(model_key, srv)` is `gate2.request` without probes or pace counts.
  - The body is the same as gate2's: `run.prompt_text(gate1.PROMPT_CHARS[m])`, `n_predict = gate1.DECODE_TOKENS[m]`, `ignore_eos: True`, `cache_prompt: False`. Send it with `gate2.complete(run.PORT, body, False)`.
  - Record `server_cpu_cores`, `first_body_byte_s` and `timings`. Sleep 1.5 s, then split at `t0 + prompt_ms/1e3`.
  - Per phase, record `{"tok_s", "seconds", "gears_fps_windows": run.GEARS.within(*span), **run.GEARS.details(*span), **gate0.window_stats(*span)}`.
- `run_model(model_key, out)`:
  - Start `with gate1.server(model_key, SAVE_AS) as srv:`. Kind `"metal"` means not paced, so it runs `run.LLAMA_SERVER` with `-c 8192 --parallel 1 --flash-attn on --fit off -ngl -1` and logs to `results/macos/gate1-<model>-metal.log`.
  - Send one warm-up `/completion` with the full prompt, `n_predict` 1 and `cache_prompt` False, as gate2 does.
  - For blocks `("clean", None), ("scroll", "scroll")`: `with gate1.desktop(mode):` run `ROUNDS` requests into the list `out["models"][m][block]`. Call `show()` and `run.save(SAVE_AS, out)` after each.
- `show(model_key, block, i, r)` prints one line per phase: t/s, the share of the Asahi off row, the frames windows, max gap, thermal max, and for scroll Chrome's `fps`, `late_pct` (12.5 ms, a missed 120 Hz frame), `late25_pct` and `max_frame_gap_ms`.
- `verdict(out)` checks every model/block/round/phase.
  - Each case is `{"pass": None if no window else min(w) >= BARS[phase], "min_fps": min(w, default=None), "tok_s", "of_asahi": round(tok_s / asahi tok_s, 3)}`, keyed `f"{m}/{block}/{i}/{phase}"`.
  - Overall pass: no case is `False`, and every model × phase has at least one `True`.
  - Store `out["verdict"] = {"pass", "bars": BARS, "cases"}`. Print `MACOS REFERENCE: PASS (desktop holds unpaced; no port)` or `MACOS REFERENCE: FAIL (Metal pacing justified)`.
- `main()`:
  - Set `models = sys.argv[1:] or ["small", "mid"]`, run `run.RES.mkdir(exist_ok=True)` before any server log is opened, and call `gate0.serve()`.
  - Start `out = {"machine", "rounds", "prompt_chars", "decode_tokens", "asahi", "models": {}}`.
  - If models were given and `metal.json` exists, keep its `"models"`; this is gate2's merge pattern. Then run each model, run `verdict(out)`, and `run.save(SAVE_AS, out)`.

### 6. Run it (about an hour; the machine left alone)

Preconditions:
- On AC power, other apps quit.
- System Settings → Displays → Refresh Rate: ProMotion.
- The frames window stays visible.

From `~/a3i/lab`:

```sh
caffeinate -di python3 macos.py small
caffeinate -di python3 macos.py mid      # merges into results/macos/metal.json, verdict over both
```

Stop and fix before continuing if any of these fail:
- `timings.prompt_n` is 6792 for small and 3393 for mid, and `predicted_n` is 512 and 192. These are the Asahi values; a mismatch means the corpus or file differs (steps 1–2).
- The Chrome `renderer` names Apple/Metal, not SwiftShader.

### 7. Record the results and the decision

- `.gitignore`: add `/build-metal/` and `/lab/macos/frames`.
- `DOSSIER.md`:
  - New `### 4.15 macOS on the same M1 Max` after §4.14, in §4.14's format.
    - The date and time span. The setup bullets: macOS version, llama.cpp b13019 Metal static build with its `--version`, the Chrome version and reported renderer, the frames instrument and how it differs from es2gears (presented frames, 5 s windows, max gap), and the power source.
    - A line on why the Air was not used: managed macOS boot, a Sentinel agent contending for CPU and GPU.
    - One table per model with columns `Run | Prompt t/s | Prompt FPS | Generation t/s | Generation FPS | Chrome late`. The first row is `Asahi, pacing off (§4.12)` from `results/gate2.json`; then `macOS Metal, round 1/2/3`. Cells are clean / scroll, `a / b` notation, FPS as the range of windows.
    - The verdict line, with the decision rule and its outcome.
    - Caveats stated in the text:
      - The Asahi row is the patched build with pacing off on a LOW queue, with the preemption boot flag, one run, 12-07. §4.9 puts LOW at 90–97% of stock prefill.
      - macOS is three rounds, with the thermal states seen.
      - The frames instrument is not es2gears, so FPS compares against the bars, not frame for frame.
  - Header line 3: change "§4.14 is a MacBook Air." to "§4.14 is a MacBook Air; §4.15 is the M1 Max under macOS."
  - §8 table: add a row `M. macOS reference` with the work (`lab/macos.py`), pass (gate 2's FPS bars on stock Metal), and what fail means (a Metal pacing port is justified). Its status is the outcome.
- `README.md`:
  - "Macs" table: add the row `M1 Max, macOS | 64 GB | Stock llama.cpp b13019 on Metal against the Asahi run: same request, frame rate and throughput (DOSSIER.md §4.15)`.
  - Add a short `## macOS` section before `## Install` with the table `Model | Prompt t/s, Asahi / macOS | Generation t/s, Asahi / macOS | Prompt worst FPS, Asahi / macOS`. Use clean-desktop values: Asahi's off row and the macOS round medians.
- `lab/README.md`:
  - Build: add the `swiftc` line, plus the `build-metal` cmake lines (macOS only).
  - Runs: add `python3 macos.py   # M1 Max under macOS: stock Metal, gate 2's request, against results/gate2.json`.
  - Results: add a `results/macos/metal.json` row with date, time span and the verdict.
- `AGENTS.md`:
  - The `lab/` row of Key Directories: add `` `macos/`: the M1 Max under macOS, from `macos.py` `` beside `air/`.
  - Testing & QA gates list: add `python3 macos.py [small|mid]` (macOS only; pass = no port needed).

### 8. Draft reply to issue #2

Write the draft into the final message and do not post it. It should be 4–8 sentences plus the README table.
- Same M1 Max, same llama.cpp b13019 request and files; only the OS and GPU backend differ.
- The prompt and generation speeds on both systems.
- What the desktop frame rate did on each.
- The decision.
- A link to `https://github.com/mercurious/a3i/blob/main/DOSSIER.md#415-macos-on-the-same-m1-max`.

## Critical files & anchors

- `lab/gate0.py:111-130` `start_chrome`: the only shared-code edit. `window_stats` and `serve` are reused as they are.
- `lab/gate2.py:102-141` `complete` / `request`: `complete` is reused; `request` is the template for `macos.request`.
- `lab/gate1.py:92-141` `server` / `desktop`: reused; `server(kind="metal")` picks `run.LLAMA_SERVER`.
- `lab/air.py`: the override pattern to copy.
- `lab/results/gate2.json`: the Asahi baseline, row `"off"`.

## Verification

1. `build-metal/bin/llama-server --version` reports build 13019 (7f6ead1).
2. `cd lab && (./macos/frames & p=$!; sleep 16; kill $p)`: two or three lines of `… = 11x–120.xxx FPS max_gap_ms ~8.3–17 thermal 0` with the window visible. A full-screen app over it should read near 0 FPS; this shows it counts presented frames, not callbacks.
3. `python3 -m py_compile lab/macos.py lab/gate0.py`.
4. Step 6's runs end with a `MACOS REFERENCE:` line. `results/macos/metal.json` holds 2 models × 2 blocks × 3 rounds, with `prompt_n`/`predicted_n` equal to the Asahi values, `asahi` filled, and the scroll cells carrying `chrome` stats.
5. On Asahi, `python3 lab/gate0.py smoke` still starts Chrome after the `CHROME` constant change.

## Contingencies

- If macOS is older than 14 (no `NSView.displayLink`), use `CVDisplayLinkCreateWithActiveCGDisplays` with a callback that dispatches the tick to the main queue. The output contract is unchanged.
- If a phase is shorter than one 5 s window, its case is `pass: None` (n/r) and is reported as such. Do not lengthen the request: it must stay identical to the Asahi one.
- If idle frames read well below 120 with ProMotion on, set the panel to a fixed 120 Hz, record it in §4.15 and rerun step 2 of Verification.
- If the verdict is FAIL, do not start a Metal port. Record it in §4.15 and §8 as justifying a separate plan, and say so in the issue draft.
<!-- END PLAN.md -->
