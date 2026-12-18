#!/usr/bin/env python3
"""Gate 1: does paced submission in ggml-vulkan keep the desktop smooth at an acceptable speed?

    gate1.py                            full run, both models
    gate1.py <small|mid> ...            those models only; the others keep their earlier results
    gate1.py sweep <small|mid>          clean desktop only, a grid of budget and gap, every node paced
    gate1.py nodes <small|mid>          stock server, decode only, GGML_VK_MAX_NODES_PER_SUBMIT 1..6
    gate1.py gap0 <small|mid>           gap 0 at 2, 3 and 4 ms, patched build on a MEDIUM and on a LOW queue

Each model is loaded twice: by the stock llama-server (Unsloth's b13019 bundle) and by the patched
build in llama-paced/ (../patch/README.md). Each runs a prefill and a decode phase on a clean desktop
and beside a Chrome that auto-scrolls (gate0/page.html). The patched server stays up while its pacing
is switched through the control file: off, a first paced request, then each pattern.

Pass (DOSSIER.md section 8): on the clean desktop and with Chrome scrolling, for both models, prefill
keeps >= 60% of stock tokens/s at >= 105 FPS and decode keeps >= 85% at >= 110 FPS. FPS is the worst
es2gears window of the phase.

The gap0 run is for a kernel with compute preemption on (asahi.debug_flags bit 48): there, back-to-back
jobs of up to 4 ms no longer cost frames, so the gap can go. It has no pass bar.

Results land in results/gate1.json (gate1-sweep-<model>.json, gate1-nodes-<model>.json,
gate1-gap0-<model>.json).
"""
import contextlib
import json
import os
import pathlib
import struct
import subprocess
import sys
import time
import urllib.error

import gate0
import progress
import run

PACED_DIR = run.LAB / "llama-paced"
PACED_SERVER = PACED_DIR / "bin/llama-server"
CTL = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "a3i-gate1-pace"
CTL_FORMAT = "<IIII4Q16Q"  # vk_pace_control in ggml-vulkan-types.h
CTL_MAX_US = 40           # offset of max_us
PACE_ALL = 1              # VK_PACE_ALL: pace every node, not only the heavy ones
PACE_HEAVY_GRAPHS = 2     # VK_PACE_HEAVY_GRAPHS: a graph without a heavy node runs on the stock path
HIST_EDGES_MS = [0.25, 0.5, 0.75, 1, 1.5, 2, 3, 4, 6, 8, 12, 16, 24, 32, 64]
URL = f"http://127.0.0.1:{run.PORT}"

# (budget_us, gap_us, flags); the budget is the wall time of one submission, round trip included
PATTERNS = [(2000, 300, 0), (2000, 500, 0), (2000, 1000, 0)]
SWEEP = [(b, g, PACE_ALL) for b, g in ((1000, 150), (1000, 500), (1000, 1000), (2000, 150), (2000, 500),
                                         (2000, 1000), (2000, 2000), (3000, 1000), (4000, 1000))]
GAP0 = [(2000, 0, 0), (3000, 0, 0), (4000, 0, 0)]
PROMPT_CHARS = {"small": 24000, "mid": 12000}  # ~4 chars/token; long enough for several es2gears windows
DECODE_TOKENS = {"small": 512, "mid": 192}
SERVER_ARGS = {}  # model key -> extra llama-server arguments
BARS = {"prefill": (0.60, 105.0), "decode": (0.85, 110.0)}  # share of stock tokens/s, FPS
SPEED = {"prefill": "prompt_per_second", "decode": "predicted_per_second"}


def label(pattern):
    if pattern[0] == 0:
        return "off"
    return f"{pattern[0] / 1000:g}ms+{pattern[1] / 1000:g}ms" + (" all" if pattern[2] & PACE_ALL else "")


def pace_set(budget_us, gap_us, flags):
    with open(CTL, "r+b") as f:
        f.write(struct.pack("<III", budget_us, gap_us, flags))


def pace_read():
    v = struct.unpack(CTL_FORMAT, CTL.read_bytes())
    return {"light_graphs": v[3], "submits": v[4], "busy_us": v[5], "idle_us": v[6], "hist": list(v[8:])}


def pace_delta(before, wall_s):
    """What the backend submitted during one phase. max_us was zeroed when the phase began."""
    after = pace_read()
    n = after["submits"] - before["submits"]
    busy = after["busy_us"] - before["busy_us"]
    hist = [a - b for a, b in zip(after["hist"], before["hist"])]
    edges = [f"<{e:g}" for e in HIST_EDGES_MS] + [f">={HIST_EDGES_MS[-1]:g}"]
    return {
        "submits": n,
        "mean_ms": round(busy / n / 1e3, 3) if n else None,
        "max_ms": round(struct.unpack_from("<Q", CTL.read_bytes(), CTL_MAX_US)[0] / 1e3, 2),
        "busy_share": round(busy / (wall_s * 1e6), 3),
        "gap_share": round((after["idle_us"] - before["idle_us"]) / (wall_s * 1e6), 3),
        "hist_ms": {e: c for e, c in zip(edges, hist) if c},
    }


@contextlib.contextmanager
def server(model_key, kind, extra_env=None, paced=None, extra_args=()):
    """`kind` names the log. `paced` picks the patched build; by default that is the kind "paced".
    `extra_args` follow every other argument, so they override them."""
    paced = kind == "paced" if paced is None else paced
    argv = [str(PACED_SERVER if paced else run.LLAMA_SERVER), "-m", str(run.MODELS[model_key]), "-c", "8192",
            "--parallel", "1", "--host", "127.0.0.1", "--port", str(run.PORT), "--flash-attn", "on",
            "--fit", "off", "-ngl", "-1", *SERVER_ARGS.get(model_key, []), *extra_args]
    env = dict(os.environ, **(extra_env or {}))
    if paced:
        CTL.unlink(missing_ok=True)
        env.update(GGML_VK_PACE_CTL=str(CTL), LD_LIBRARY_PATH=str(PACED_DIR / "bin"))
    log = open(run.RES / f"gate1-{model_key}-{kind}.log", "w")
    srv = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, env=env)
    progress.server(log.name)
    try:
        deadline = time.monotonic() + 600
        while True:
            try:
                if run.http_json(f"{URL}/health", timeout=2).get("status") == "ok":
                    break
            except (urllib.error.URLError, OSError, ValueError):
                pass
            if srv.poll() is not None:
                raise RuntimeError(f"llama-server exited {srv.returncode}; see {log.name}")
            if time.monotonic() > deadline:
                raise RuntimeError("llama-server load timeout")
            time.sleep(0.25)
        yield srv
    finally:
        srv.terminate()
        try:
            srv.wait(timeout=30)
        except subprocess.TimeoutExpired:
            srv.kill()
        log.close()
        time.sleep(3)


@contextlib.contextmanager
def desktop(mode):
    """es2gears on top of, if `mode` is given, a Chrome running that workload."""
    chrome = gate0.start_chrome(mode) if mode else None
    run.GEARS = run.Gears()  # after Chrome, so the gears window is on top and keeps getting frames
    try:
        time.sleep(3)
        yield
    finally:
        run.GEARS.proc.terminate()
        if chrome:
            gate0.stop_chrome(chrome)
        time.sleep(2)


def phases(model_key, srv, pattern, only=None):
    """Prefill and decode (or `only` one of them) under one pacing pattern (None: a stock server).
    Returns {phase: result}."""
    bodies = {
        "prefill": {"prompt": run.prompt_text(PROMPT_CHARS[model_key]), "n_predict": 1},
        "decode": {"prompt": "Write a long story about a lighthouse keeper.\n\n",
                   "n_predict": DECODE_TOKENS[model_key], "ignore_eos": True},
    }
    out = {}
    for phase, body in bodies.items():
        if only not in (None, phase):
            continue
        if pattern is not None:
            pace_set(*pattern)
            with open(CTL, "r+b") as f:  # zero max_us
                f.seek(CTL_MAX_US)
                f.write(bytes(8))
            before = pace_read()
        probes = run.Probes()
        c0, t0 = run.cpu_seconds(srv.pid), time.monotonic()
        resp = run.http_json(f"{URL}/completion", {**body, "cache_prompt": False})
        wall = time.monotonic() - t0
        r = probes.stop()
        span = tuple(r["span"])
        r["timings"] = resp["timings"]
        r["tok_s"] = round(resp["timings"][SPEED[phase]], 2)
        r["server_cpu_cores"] = round((run.cpu_seconds(srv.pid) - c0) / wall, 2)
        if pattern is not None:
            r["pace"] = pace_delta(before, wall)
        run.settle(r)
        r.update(gate0.window_stats(*span))
        out[phase] = r
    return out


def show(name, results, stock):
    for phase, r in results.items():
        p, c = r.get("pace"), r.get("chrome")
        share = f"{r['tok_s'] / stock[phase]['tok_s']:4.0%}" if stock else "    "
        print(f"{name:12s} {phase:8s} {r['tok_s']:7.1f} t/s {share} | gears {r['gears_fps_windows']!s:30s} "
              f"| probe p99 {r['gpu_probe']['p99_ms']:6.2f} max {r['gpu_probe']['max_ms']:6.2f} ms"
              + (f" | {p['submits']} jobs mean {p['mean_ms']} max {p['max_ms']} ms busy {p['busy_share']:.0%} "
                 f"gap {p['gap_share']:.0%}" if p else "")
              + (f" | chrome {c['fps']} fps late {c['late_pct']}%" if c else ""), flush=True)


def run_model(model_key, blocks, patterns, out, save_as):
    m = out["models"].setdefault(model_key, {})
    for paced in (False, True):
        with server(model_key, "paced" if paced else "stock") as srv:
            for block, mode in blocks:
                b = m.setdefault(block, {})
                with desktop(mode):
                    print(f"\n== {model_key} / {block} / {'patched' if paced else 'stock'}", flush=True)
                    runs = [(label(p), p) for p in patterns]
                    if mode is None:
                        # Pacing off is the control for the patch itself. The first paced request after a
                        # load is the one that learns the costs, so it is kept apart from the patterns.
                        runs = [("off", (0, 0, 0)), ("first request", patterns[0]), *runs]
                    for name, pattern in (runs if paced else [("stock", None)]):
                        b[name] = phases(model_key, srv, pattern)
                        show(name, b[name], b.get("stock") if paced else None)
                        run.save(save_as, out)


def run_gap0(model_key, out):
    """Stock, then the patched build on a MEDIUM (default) and on a LOW priority queue. Each patched
    server runs pacing off, one request that learns the costs, and the gap-0 patterns."""
    m = out["models"].setdefault(model_key, {})
    servers = [("stock", False, None), ("medium", True, None), ("low", True, {"GGML_VK_QUEUE_PRIORITY_LOW": "1"})]
    for prio, paced, env in servers:
        with server(model_key, f"gap0-{prio}", env, paced) as srv:
            for block, mode in (("clean", None), ("scroll", "scroll")):
                b = m.setdefault(block, {})
                with desktop(mode):
                    print(f"\n== {model_key} / {block} / {prio}", flush=True)
                    runs = [("stock", None)]
                    if paced:
                        learn = [("first request", GAP0[0])] if mode is None else []
                        runs = [(f"{prio} {name}", p) for name, p in
                                [("off", (0, 0, 0)), *learn, *((label(p), p) for p in GAP0)]]
                    for name, pattern in runs:
                        b[name] = phases(model_key, srv, pattern)
                        show(name, b[name], b.get("stock") if paced else None)
                        run.save(f"gate1-gap0-{model_key}", out)


def nodes_sweep(model_key, out):
    """The knob the stock server already has. Decode is all small dispatches; this is what pacing
    has to match there."""
    m = out["models"].setdefault(model_key, {})
    with desktop(None):
        for n in (1, 2, 3, 4, 6):
            with server(model_key, "nodes", {"GGML_VK_MAX_NODES_PER_SUBMIT": str(n)}) as srv:
                m[f"nodes={n}"] = phases(model_key, srv, None, only="decode")
                show(f"nodes={n}", m[f"nodes={n}"], None)
                run.save(f"gate1-nodes-{model_key}", out)


def verdict(out):
    """Per model, block and phase: the fastest pattern that holds both bars."""
    print("\n== gate 1", flush=True)
    ok_all, table = True, {}
    for model_key, m in out["models"].items():
        for block, b in m.items():
            for phase, (speed_bar, fps_bar) in BARS.items():
                stock, best = b["stock"][phase]["tok_s"], None
                for name, res in b.items():
                    w = res[phase]["gears_fps_windows"]
                    share = res[phase]["tok_s"] / stock
                    if name in ("stock", "off", "first request") or not w or min(w) < fps_bar or share < speed_bar:
                        continue
                    if best is None or share > best[1]:
                        best = (name, share, min(w))
                ok_all &= best is not None
                table[f"{model_key}/{block}/{phase}"] = best and {"pattern": best[0], "share_of_stock": round(best[1], 3),
                                                                  "min_fps": best[2]}
                print(f"{model_key:6s} {block:7s} {phase:8s} {'PASS' if best else 'FAIL'} "
                      + (f"{best[0]} at {best[1]:.0%} of stock, min FPS {best[2]:.0f}" if best else
                         f"no pattern held {speed_bar:.0%} of stock at {fps_bar:.0f} FPS"), flush=True)
    out["verdict"] = {"pass": ok_all, "bars": BARS, "cases": table}
    print(f"GATE 1: {'PASS' if ok_all else 'FAIL'}", flush=True)


def main():
    args = sys.argv[1:]
    gate0.serve()
    out = {"prompt_chars": PROMPT_CHARS, "decode_tokens": DECODE_TOKENS, "models": {}}
    if args[:1] == ["sweep"]:
        run_model(args[1], [("clean", None)], SWEEP, out, f"gate1-sweep-{args[1]}")
        return
    if args[:1] == ["nodes"]:
        nodes_sweep(args[1], out)
        return
    if args[:1] == ["gap0"]:
        run_gap0(args[1], out)
        return
    earlier = run.RES / "gate1.json"
    if args and earlier.exists():
        out["models"] = json.loads(earlier.read_text())["models"]
    for model_key in args or ["small", "mid"]:
        out["models"].pop(model_key, None)
        run_model(model_key, [("clean", None), ("scroll", "scroll")], PATTERNS, out, "gate1")
    verdict(out)
    run.save("gate1", out)


if __name__ == "__main__":
    main()
