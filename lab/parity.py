#!/usr/bin/env python3
"""Parity: the same three models, files and request on both boots of the M1 Max, Asahi and macOS.

    parity.py [small|mid|qwen4 ...]   this boot's rows: results/parity/asahi.json or macos.json
    parity.py hybrid [small|mid|qwen4 ...]   Asahi only: adds the hybrid rows to results/parity/asahi.json
    parity.py hybrid-clang [small|mid|qwen4 ...]   Asahi only: adds the hybrid-*-clang rows to it
    parity.py table                   both files side by side: results/parity/table.md

Each round is gate2.py's request, a long prompt then the answer, on a clean desktop and beside a Chrome
that auto-scrolls; three rounds a block. FPS is the worst 5 s window of a phase: es2gears_wayland under
Asahi, macos/frames under macOS (presented frames at 120 Hz). The rows:

    asahi  stock      ~/.unsloth/llama.cpp's llama-server: b13019 on Vulkan, unpatched, default queue
    asahi  off        llama-paced on a LOW queue, pacing off
    asahi  governor   the same server through a3i-governor (3 ms budget, HEAVY_GRAPHS, idle detection off)
    asahi  hybrid     the stock server with the weights in RAM (-ngl 0 -b 4096 -ub 4096 -t 8) and
                      GGML_OP_OFFLOAD_MIN_BATCH=512: batches of 512 tokens or more go to the GPU, single
                      tokens stay on the CPU
    asahi  hybrid-off, hybrid-governor   off and governor with the same arguments and variable
    asahi  hybrid-off-clang, hybrid-governor-clang   the same two on llama-paced-clang: the patched
                      b13019 built as the Unsloth bundle builds its CPU backend (clang, libomp,
                      GGML_BACKEND_DL with GGML_CPU_ALL_VARIANTS), in ../build-a3i-clang
    macos  metal      ../build-metal: llama.cpp b13019 on Metal, stock
    macos  splash     splash-m1 serve (github.com/paperniuk/splash) with its defaults; mid and qwen4 only.
                      Its chat request differs (template, a round line against its prefix cache,
                      speculative decoding, answers that may end early), so its rows are a reference,
                      not parity. It serves the local file with --model-dir; its DFlash2 draft must be
                      in the Hugging Face cache first (hf download incoai/<model>-DFlash2), since a
                      local file asks no Hub. PARITY_SPLASH_<KEY>=<hub id> serves --model <hub id>
                      from the Hub instead.

Set here, the same on both boots: the prompt is macos/corpus.txt, gate 2's corpus frozen under Asahi;
"qwen4" is Qwen4-35B-A3B UD-Q4_K_XL with the mid model's lengths and its n-gram table on the CPU
(-ot per_layer_token_embd=CPU), so it fits Honeykrisp's heap of half of RAM; no vkprobe, cpuprobe or
PSI, which macOS does not have. Every model file is checked against its sha256 first.

No pass bar: a side-by-side, DOSSIER.md section 4.15. Stop a3i-llama, Ollama and Unsloth Studio first.
"""
import contextlib
import http.client
import itertools
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.error

import gate0
import gate1
import gate2
import progress
import run

CORPUS = run.LAB / "macos/corpus.txt"
ROUNDS = 3
SIDE = "macos" if sys.platform == "darwin" else "asahi"
BLOCKS = [("clean", None), ("scroll", "scroll")]
PREEMPTION = "asahi.debug_flags=281474976710656"
MODELS_DIR = run.MODELS["small"].parent
# model key -> [(file under ~/models, bytes, sha256)]
FILES = {
    "small": [("gemma-4-E4B_q4_0-it.gguf", 5154941280,
               "676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee")],
    "mid": [("Inkling-2-Mini-GGUF/Inkling-2-Mini-UD-Q4_K_XL.gguf", 17629760736,
             "e64276656f072e9b2197a61723667cbdb71da66a716ffd966e572c21088f3cd3")],
    "qwen4": [("Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf", 24719106144,
               "df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6"),
              ("Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf", 11520258240,
               "419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4")],
}
# Opt-in models outside the parity table. Register before checking the files or starting a worker.
EXTRA = {
    "qwen38": [("Qwen3.8-27B-GGUF/Qwen3.8-27B-UD-Q4_K_XL.gguf", 17659407264,
                "2a5f3565f39cf885103da591182c1266da64745737b42b452fd3e675369f1211")],
    "flint": [("flint-v1.1-GGUF/flint-v1.1-UD-Q4_K_XL.gguf", 25105479424,
               "22053cd4ac82aeb5b2cef4254e0d729635e0e9741796633788fbb9a06e577d59")],
}
HYBRID_ROWS = ["hybrid", "hybrid-off", "hybrid-governor"]
HYBRID_CLANG_ROWS = ["hybrid-off-clang", "hybrid-governor-clang"]
ROWS = {"asahi": ["stock", "off", "governor", *HYBRID_ROWS, *HYBRID_CLANG_ROWS], "macos": ["metal", "splash"]}
PACED_CLANG_DIR = run.LAB / "llama-paced-clang"
HYBRID_ARGS = ["-ngl", "0", "-b", "4096", "-ub", "4096", "-t", "8"]
HYBRID_ENV = {"GGML_OP_OFFLOAD_MIN_BATCH": "512"}
# model key -> the hub id splash-m1 requires as --model, also with --model-dir; Splash serves no Gemma
SPLASH_MODELS = {"mid": "unsloth/Inkling-2-Mini-GGUF:UD-Q4_K_XL",
                 "qwen4": "unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_XL"}
SPLASH_PORT = 18736  # 18733 llama-server, 18734 gate0's page, 18735 the governor

run.HZ = 120
run.RES = run.LAB / "results/parity"
run.MODELS["qwen4"] = MODELS_DIR / FILES["qwen4"][0][0]
gate1.PROMPT_CHARS["qwen4"] = gate1.PROMPT_CHARS["mid"]
gate1.DECODE_TOKENS["qwen4"] = gate1.DECODE_TOKENS["mid"]
gate1.SERVER_ARGS["qwen4"] = ["-ot", "per_layer_token_embd=CPU"]


def register(model_key):
    """Makes a model of EXTRA known to this process, with the mid model's lengths as qwen4 has them."""
    if model_key in EXTRA:
        FILES[model_key] = EXTRA[model_key]
        run.MODELS[model_key] = MODELS_DIR / EXTRA[model_key][0][0]
        gate1.PROMPT_CHARS[model_key] = gate1.PROMPT_CHARS["mid"]
        gate1.DECODE_TOKENS[model_key] = gate1.DECODE_TOKENS["mid"]


def prompt_text(chars):
    if not CORPUS.exists():
        sys.exit("parity.py: lab/macos/corpus.txt missing; export it under Asahi (step 2 of the plan)")
    text = CORPUS.read_text()
    assert len(text) >= chars, f"prompt corpus too small: {len(text)}"
    return text[:chars]


run.prompt_text = prompt_text


class Frames(run.Gears):
    """macos/frames in place of es2gears_wayland: the same report line, plus the largest gap between
    presented frames and the thermal state."""

    def __init__(self):
        self.proc = subprocess.Popen([str(run.LAB / "macos/frames")], stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL, text=True)
        self.windows = []  # (end time, seconds, fps)
        self.extra = []    # (end time, seconds, max gap ms, thermal state)
        threading.Thread(target=self._read, daemon=True).start()
        time.sleep(2)

    def _read(self):
        for line in self.proc.stdout:
            m = re.search(r"frames in ([\d.]+) seconds = ([\d.]+) FPS max_gap_ms ([\d.]+) thermal (\d)", line)
            if m:
                end = time.monotonic()
                self.windows.append((end, float(m[1]), float(m[2])))
                self.extra.append((end, float(m[1]), float(m[3]), int(m[4])))
                progress.event("fps", seconds=float(m[1]), fps=float(m[2]), max_gap_ms=float(m[3]), thermal=int(m[4]))

    def details(self, t0, t1):
        inside = [(gap, thermal) for end, secs, gap, thermal in list(self.extra)
                  if secs > 0 and (min(end, t1) - max(end - secs, t0)) / secs >= 0.8]
        if not inside:
            return {}
        return {"frames_max_gap_ms": max(g for g, _ in inside), "thermal_max": max(t for _, t in inside)}


def cpu_seconds(pid):
    """`ps` CPU time, as 0:36.22 or 1:02:03.45."""
    total = 0.0
    for part in subprocess.run(["ps", "-o", "time=", "-p", str(pid)], capture_output=True,
                               text=True).stdout.strip().split(":"):
        total = total * 60 + float(part)
    return total


if SIDE == "macos":
    run.LLAMA_SERVER = run.LAB.parent / "build-metal/bin/llama-server"
    gate0.CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    gate0.sampler = lambda: None  # reads /sys cpufreq and /proc; serve() looks the name up at call time
    run.Gears = Frames            # gate1.desktop calls run.Gears() at call time
    run.cpu_seconds = cpu_seconds
SPLASH = shutil.which("splash-m1")


def output(argv, env=None):
    try:
        return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                              timeout=60).stdout.strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"error: {e}"


def version(argv, env=None):
    lines = output(argv, env).splitlines()
    return next((line for line in lines if "version" in line.lower()), lines[0] if lines else "")


def machine():
    out = {"chrome_version": version([gate0.CHROME, "--version"])}
    if SIDE == "asahi":
        paced_env = dict(os.environ, LD_LIBRARY_PATH=str(gate1.PACED_DIR / "bin"))
        paced_lib = gate1.PACED_DIR / "bin/libggml-vulkan.so"
        # The driver twice: as the loader finds it now, and as the package database has it, which answers
        # when vulkaninfo does not (it gave nothing in results/spec/session-qwen4-*.json). The paced
        # server's version line is the same across changes of patch/, so its backend is named by hash.
        out.update(kernel=output(["uname", "-r"]),
                   preemption=PREEMPTION in open("/proc/cmdline").read(),
                   mesa=run.driver().get("driverInfo"),
                   mesa_rpm=output(["rpm", "-q", "mesa-vulkan-drivers"]),
                   boot=run.boot_state(),
                   llama_server_stock=version([str(run.LLAMA_SERVER), "--version"]),
                   llama_server_paced=version([str(gate1.PACED_SERVER), "--version"], paced_env),
                   paced_vulkan_sha256=run.sha256(paced_lib) if paced_lib.is_file() else None,
                   a3i_commit=output(["git", "-C", str(run.LAB.parent), "log", "-1", "--format=%h"]),
                   governor_commit=output(["git", "-C", str(run.LAB.parent), "log", "-1", "--format=%h",
                                           "--", "governor"]))
    else:
        batt = output(["pmset", "-g", "batt"]).splitlines()
        power = re.search(r"'([^']*)'", batt[0]) if batt else None
        out.update(os=output(["sw_vers", "-productVersion"]), hw_model=output(["sysctl", "-n", "hw.model"]),
                   power=power[1] if power else None,
                   llama_server_metal=version([str(run.LLAMA_SERVER), "--version"]),
                   splash_version=version([SPLASH, "--version"]) if SPLASH else None)
    return out


def check_files(model_key):
    """{file: sha256} for the model's files; exits on a missing file or a mismatch."""
    out = {}
    for name, size, sha in FILES[model_key]:
        path = MODELS_DIR / name
        if not path.exists() or path.stat().st_size != size:
            sys.exit(f"parity.py: {path}: missing or not {size} bytes")
        found = run.sha256(path)
        if found != sha:
            sys.exit(f"parity.py: {path}: sha256 {found}, expected {sha}")
        out[name] = sha
        print(f"{name}: sha256 ok", flush=True)
    return out


def phases(t0, split, t1, prefill_tok_s, decode_tok_s):
    details = getattr(run.GEARS, "details", lambda a, b: {})
    out = {}
    for phase, tok_s, span in (("prefill", prefill_tok_s, (t0, split)), ("decode", decode_tok_s, (split, t1))):
        out[phase] = {"tok_s": round(tok_s, 2), "seconds": round(span[1] - span[0], 2),
                      "gears_fps_windows": run.GEARS.within(*span), **details(*span),
                      **gate0.window_stats(*span)}
        if run.POWER:
            out[phase]["power"] = run.POWER.within(*span)
    return out


def request(model_key, pid, port, body=None, stream=False, *, autoload=True):
    """gate2.request without the probes and pace counts. `body` replaces the parity prompt and length."""
    body = body or {"prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key]),
                    "n_predict": gate1.DECODE_TOKENS[model_key], "ignore_eos": True, "cache_prompt": False}
    c0, t0 = run.cpu_seconds(pid), time.monotonic()
    timings, first = gate2.complete(port, body, stream, autoload=autoload)
    t1 = time.monotonic()
    out = {"server_cpu_cores": round((run.cpu_seconds(pid) - c0) / (t1 - t0), 2),
           "first_body_byte_s": round(first - t0, 3), "timings": timings}
    time.sleep(1.5)  # the last FPS window
    out.update(phases(t0, t0 + timings["prompt_ms"] / 1e3, t1,
                      timings["prompt_per_second"], timings["predicted_per_second"]))
    return out


def warm_up(model_key):
    run.http_json(f"{gate1.URL}/completion", {"prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key]),
                                              "n_predict": 1, "cache_prompt": False})


def splash_chat(served, content, max_tokens):
    """One streamed chat request. Returns (start, first token or None, end, usage). A 1-token warm-up
    may stream no content: its one token can be a template token."""
    body = {"model": served, "messages": [{"role": "user", "content": content}], "max_tokens": max_tokens,
            "temperature": 0, "stream": True, "stream_options": {"include_usage": True},
            "reasoning_effort": "none"}
    conn = http.client.HTTPConnection("127.0.0.1", SPLASH_PORT, timeout=1800)
    t0 = time.monotonic()
    conn.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
    resp = conn.getresponse()
    if resp.status != 200:
        raise RuntimeError(f"splash answered {resp.status}: {resp.read()[:200]!r}")
    first, usage = None, None
    for raw in resp:
        line = raw.decode().strip()
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        chunk = json.loads(line[6:])
        usage = chunk.get("usage") or usage
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            if first is None and (delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning")):
                first = time.monotonic()
    t1 = time.monotonic()
    conn.close()
    if usage is None:
        raise RuntimeError("splash: no usage in the stream")
    return t0, first, t1, usage


def splash_request(model_key, served, pid, i):
    content = f"Round {i}.\n\n" + run.prompt_text(gate1.PROMPT_CHARS[model_key])  # misses the prefix cache
    c0 = run.cpu_seconds(pid)
    t0, first, t1, usage = splash_chat(served, content, gate1.DECODE_TOKENS[model_key])
    if first is None:
        raise RuntimeError("splash: no token in the stream")
    if (usage.get("prompt_tokens_details") or {}).get("cached_tokens"):
        raise RuntimeError(f"splash: round {i} hit the prefix cache, so its prefill is not measured")
    out = {"server_cpu_cores": round((run.cpu_seconds(pid) - c0) / (t1 - t0), 2),
           "first_token_s": round(first - t0, 3), "usage": usage}
    time.sleep(1.5)
    out.update(phases(t0, first, t1, usage["prompt_tokens"] / (first - t0),
                      (usage["completion_tokens"] - 1) / (t1 - first)))
    return out


@contextlib.contextmanager
def splash(model_key):
    """splash-m1 serving the model; yields (process, served model name, the --model or --model-dir argv)."""
    hub = os.environ.get(f"PARITY_SPLASH_{model_key.upper()}")
    source = ["--model", hub] if hub else ["--model", SPLASH_MODELS[model_key],
                                           "--model-dir", str(run.MODELS[model_key])]
    log = open(run.RES / f"splash-{model_key}.log", "w")
    proc = subprocess.Popen([SPLASH, "serve", *source, "--port", str(SPLASH_PORT), "--language-only"],
                            stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        deadline = time.monotonic() + 1800  # a first start digests the files and prepares the weights
        while True:
            try:
                served = run.http_json(f"http://127.0.0.1:{SPLASH_PORT}/v1/models", timeout=2)["data"][0]["id"]
                break
            except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError):
                pass
            if proc.poll() is not None:
                raise RuntimeError(f"splash-m1 exited {proc.returncode}; see {log.name}")
            if time.monotonic() > deadline:
                raise RuntimeError("splash-m1 load timeout")
            time.sleep(1)
        yield proc, served, source
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        time.sleep(3)


def check(model_key, row, r, out):
    """Every llama.cpp row reads the same prompt tokens and writes the whole answer."""
    if row == "splash":
        return
    t = r["timings"]
    if t["predicted_n"] != gate1.DECODE_TOKENS[model_key]:
        sys.exit(f"parity.py: {model_key} {row}: predicted_n {t['predicted_n']}, "
                 f"expected {gate1.DECODE_TOKENS[model_key]}")
    want = out["prompt_n"].setdefault(model_key, t["prompt_n"])
    if t["prompt_n"] != want:
        sys.exit(f"parity.py: {model_key} {row}: prompt_n {t['prompt_n']}, expected {want}")


def show(row, i, r):
    for phase in ("prefill", "decode"):
        p, c = r[phase], r[phase].get("chrome")
        print(f"{row:21s} {i} {phase:8s} {p['tok_s']:7.1f} t/s | FPS {p['gears_fps_windows']!s:36s}"
              + (f" | gap {p['frames_max_gap_ms']} ms thermal {p['thermal_max']}" if "thermal_max" in p else "")
              + (f" | chrome {c['fps']} fps late {c['late_pct']}% >25ms {c['late25_pct']}% "
                 f"max {c['max_frame_gap_ms']} ms" if c else ""), flush=True)


def blocks(model_key, rows, one, out):
    m = out["models"].setdefault(model_key, {})
    for block, mode in BLOCKS:
        b = m.setdefault(block, {})
        with gate1.desktop(mode):
            print(f"\n== {model_key} / {block}", flush=True)
            for i in range(1, ROUNDS + 1):
                for row in rows:  # rows on one server take turns, so drift falls on them alike
                    r = one(row, i)
                    check(model_key, row, r, out)
                    b.setdefault(row, []).append(r)
                    show(row, i, r)
                    run.save(SIDE, out)


def run_hybrid(model_key, out, clang):
    """The hybrid rows, or for `clang` the two paced ones on llama-paced-clang."""
    rows = HYBRID_CLANG_ROWS if clang else HYBRID_ROWS
    for b in out["models"].get(model_key, {}).values():
        for row in rows:
            b.pop(row, None)
    if clang:
        gate1.PACED_DIR, gate1.PACED_SERVER = PACED_CLANG_DIR, PACED_CLANG_DIR / "bin/llama-server"
    else:
        with gate1.server(model_key, "parity-hybrid", HYBRID_ENV, paced=False, extra_args=HYBRID_ARGS) as srv:
            warm_up(model_key)
            blocks(model_key, ["hybrid"], lambda row, i: request(model_key, srv.pid, run.PORT), out)
    kind = "parity-hybrid-clang" if clang else "parity-hybrid"
    with gate1.server(model_key, f"{kind}-a3i", {"GGML_VK_QUEUE_PRIORITY_LOW": "1", **HYBRID_ENV},
                      paced=True, extra_args=HYBRID_ARGS) as srv:
        gate1.pace_set(*gate2.PATTERN)
        warm_up(model_key)

        def one(row, i):
            with gate2.route((0, 0, 0) if "-off" in row else None, kind) as port:
                return request(model_key, srv.pid, port)

        blocks(model_key, rows[-2:], one, out)


def run_model(model_key, out):
    if SIDE == "asahi":
        with gate1.server(model_key, "parity-stock", paced=False) as srv:
            warm_up(model_key)
            blocks(model_key, ["stock"], lambda row, i: request(model_key, srv.pid, run.PORT), out)
        with gate1.server(model_key, "parity-a3i", {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}, paced=True) as srv:
            gate1.pace_set(*gate2.PATTERN)
            warm_up(model_key)  # learns the costs of each node (section 4.8)

            def one(row, i):
                with gate2.route((0, 0, 0) if row == "off" else None, "parity") as port:
                    return request(model_key, srv.pid, port)

            blocks(model_key, ["off", "governor"], one, out)
        return
    with gate1.server(model_key, "parity-metal", paced=False) as srv:
        warm_up(model_key)
        blocks(model_key, ["metal"], lambda row, i: request(model_key, srv.pid, run.PORT), out)
    if model_key in SPLASH_MODELS:
        with splash(model_key) as (proc, served, source):
            out["splash_source"][model_key] = source
            splash_chat(served, "Round 0.\n\n" + run.prompt_text(gate1.PROMPT_CHARS[model_key]), 1)
            n = itertools.count(1)  # one round line per request across blocks, or scroll hits clean's cache
            blocks(model_key, ["splash"], lambda row, i: splash_request(model_key, served, proc.pid, next(n)), out)


# ---------------------------------------------------------------- table

def cell(rounds, block, fn):
    return fn(rounds[block]) if block in rounds else "–"


def pair(rounds, fn):
    return " / ".join(cell(rounds, block, fn) for block, _ in BLOCKS)


def speed(rs, phase):
    v = [r[phase]["tok_s"] for r in rs]
    return f"{statistics.median(v):.1f} ({min(v):.1f}–{max(v):.1f})"


def worst_fps(rs, phase):
    w = [fps for r in rs for fps in r[phase]["gears_fps_windows"]]
    return f"{min(w):.0f}" if w else "n/r"


def late(rs):
    v = [[r[phase]["chrome"]["late_pct"] for r in rs if "chrome" in r[phase]] for phase in ("prefill", "decode")]
    return " / ".join(f"{statistics.median(x):.1f}" if x else "n/r" for x in v)


def table():
    sides = {side: json.loads((run.RES / f"{side}.json").read_text())
             for side in ROWS if (run.RES / f"{side}.json").exists()}
    if not sides:
        sys.exit("parity.py: no results/parity/asahi.json or macos.json yet")
    lines = ["| Model | Boot | Setup | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS "
             "| Chrome late %, prompt / generation |", "|---|---|---|---|---|---|---|---|"]
    for model_key in FILES:
        for side, rows in ROWS.items():
            m = sides.get(side, {}).get("models", {}).get(model_key, {})
            for row in rows:
                rounds = {block: m[block][row] for block, _ in BLOCKS if row in m.get(block, {})}
                if not rounds:
                    continue
                lines.append(f"| {model_key} | {side} | {row}{' †' if row == 'splash' else ''} "
                             f"| {pair(rounds, lambda rs: speed(rs, 'prefill'))} "
                             f"| {pair(rounds, lambda rs: speed(rs, 'decode'))} "
                             f"| {pair(rounds, lambda rs: worst_fps(rs, 'prefill'))} "
                             f"| {pair(rounds, lambda rs: worst_fps(rs, 'decode'))} | {cell(rounds, 'scroll', late)} |")
    lines += ["", "Cells are clean / beside a scrolling Chrome. t/s: median of the rounds (range). Worst FPS: the "
              "lowest 5 s window of every round, n/r without a window. Chrome late: median share of its frames "
              "over 12.5 ms, scroll only.",
              "† Splash: a different engine and a chat request with speculative decoding; a reference, not parity."]
    text = "\n".join(lines) + "\n"
    (run.RES / "table.md").write_text(text)
    print(text, end="")


def main():
    args = sys.argv[1:]
    if args == ["table"]:
        table()
        return
    clang = args[:1] == ["hybrid-clang"]
    hybrid = clang or args[:1] == ["hybrid"]
    if hybrid and SIDE != "asahi":
        sys.exit("parity.py: the hybrid rows are Asahi's")
    models = args[hybrid:] or list(FILES)
    unknown = [m for m in models if m not in FILES]
    if unknown:
        sys.exit(f"parity.py: unknown model {', '.join(unknown)}; one of {', '.join(FILES)}")
    prompt_text(max(gate1.PROMPT_CHARS[m] for m in models))
    if SIDE == "macos" and SPLASH is None and any(m in SPLASH_MODELS for m in models):
        sys.exit("parity.py: splash-m1 not found; install Splash (step 3 of the plan)")
    run.RES.mkdir(parents=True, exist_ok=True)
    path = run.RES / f"{SIDE}.json"
    out = {"side": SIDE, "machine": machine(), "hashes": {}, "rounds": ROUNDS, "prompt_chars": gate1.PROMPT_CHARS,
           "decode_tokens": gate1.DECODE_TOKENS, "server_args": gate1.SERVER_ARGS, "prompt_n": {},
           "splash_source": {}, "models": {}}
    if hybrid:
        out["hybrid"] = {"args": HYBRID_ARGS, "env": HYBRID_ENV}
    if args and path.exists():
        kept = json.loads(path.read_text())
        out.update({key: kept[key] for key in ("hashes", "prompt_n", "splash_source", "models",
                                               "llama_server_paced_clang") if key in kept})
    if clang:
        out["llama_server_paced_clang"] = version(
            [str(PACED_CLANG_DIR / "bin/llama-server"), "--version"],
            dict(os.environ, LD_LIBRARY_PATH=str(PACED_CLANG_DIR / "bin")))
    asahi = run.RES / "asahi.json"
    if SIDE == "macos" and asahi.exists():
        # macOS must read the very prompt tokens Asahi read
        out["prompt_n"].update(json.loads(asahi.read_text()).get("prompt_n", {}))
    for model_key in models:
        out["hashes"].update(check_files(model_key))
    gate0.serve()
    for model_key in models:
        if hybrid:  # keeps the other rows, and must read their prompt tokens
            run_hybrid(model_key, out, clang)
            continue
        out["models"].pop(model_key, None)
        if SIDE == "asahi":
            out["prompt_n"].pop(model_key, None)
        run_model(model_key, out)
    run.save(SIDE, out)


if __name__ == "__main__":
    main()
