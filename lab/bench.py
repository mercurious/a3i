#!/usr/bin/env python3
"""Bench: the parity request against the setup the services run, and against variants of it.

    bench.py run <label> [small|mid|qwen4 ...]     the shipped setup: results/bench/<label>.json
    bench.py tune <model> <name>[:key=value,...] ...   variants side by side: results/bench/tune-<model>.json
    bench.py table                                 every label of `run`: results/bench/table.md

`run` is the number CHANGELOG.md quotes for an entry. Each model gets SETUP's arguments, which mirror
systemd/a3i-presets and a3i-llama.service (change them together), on lab/llama-paced, the build
install.sh makes, with a LOW queue and behind a3i-governor at BUDGET_US, idle detection off. Request,
rounds, blocks and FPS are parity.py's (DOSSIER.md section 4.15), so a row here stands beside its rows.

`tune` is for finding a setting, not for quoting one: the control block is written directly
(budget, 0, HEAVY_GRAPHS; what the governor writes), BENCH_ROUNDS rounds (2) on the blocks of BENCH_BLOCKS
(clean). Variants that start the same server share it and take turns. Keys of a variant:

    setup=gpu|hybrid     start from that setup instead of the model's own
    budget=<us>          the pace budget; 0 is pacing off
    ngl= b= ub= t= tb=   llama-server's arguments
    device=<name>        its --device; none keeps the GPU out
    args=<a>+<b>...      further arguments as they are, joined by +
    min_batch=<n>        GGML_OP_OFFLOAD_MIN_BATCH
    n=<tokens>           tokens to generate, instead of parity's
    chars=<n>            characters of prompt, instead of parity's (about 4 a token)
    lib=<dir>            a directory under lab/ with bin/llama-server, instead of llama-paced
    UPPER_CASE=<v>       an environment variable for the server

No pass bar. Stop a3i-llama first; leave the desktop alone.
"""
import json
import os
import statistics
import subprocess
import sys

import gate0
import gate1
import gate2
import parity
import run

RES = run.LAB / "results/bench"
BUDGET_US = 8000
GPU = {}
HYBRID = {"ngl": "0", "b": "4096", "ub": "4096", "t": "8", "tb": "4", "min_batch": "512"}
SETUP = {"small": GPU, "mid": HYBRID, "qwen4": HYBRID}
ARGS = ("ngl", "b", "ub", "t", "tb")
LOW = {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}


def gpu_timeouts():
    """Lines of this boot's kernel log that report a GPU timeout or fault."""
    log = subprocess.run(["journalctl", "-k", "-b", "--no-pager", "-o", "cat"], capture_output=True, text=True).stdout
    return sum(1 for line in log.splitlines() if "asahi" in line.lower() and ("timeout" in line.lower() or "fault" in line.lower()))


def variant(model_key, spec):
    name, _, rest = spec.partition(":")
    given = dict(item.split("=", 1) for item in rest.split(",") if item)
    base = {"gpu": GPU, "hybrid": HYBRID}[given.pop("setup")] if "setup" in given else SETUP[model_key]
    v = {"budget": str(BUDGET_US), **base, **given}
    return name, v


def server_key(v):
    return tuple(sorted((k, val) for k, val in v.items() if k not in ("budget", "n", "chars")))


def server(model_key, kind, v):
    env = {**LOW, **{k: val for k, val in v.items() if k.isupper()}}
    if "min_batch" in v:
        env["GGML_OP_OFFLOAD_MIN_BATCH"] = v["min_batch"]
    args = [x for k in ARGS if k in v for x in (f"-{k}", v[k])]
    if "device" in v:
        args += ["--device", v["device"]]
    args += [a for a in v.get("args", "").split("+") if a]
    lib = run.LAB / v.get("lib", "llama-paced")
    gate1.PACED_DIR, gate1.PACED_SERVER = lib, lib / "bin/llama-server"
    return gate1.server(model_key, kind, env, paced=True, extra_args=args)


def summary(rounds):
    out = {}
    for phase in ("prefill", "decode"):
        speeds = [r[phase]["tok_s"] for r in rounds]
        windows = [fps for r in rounds for fps in r[phase]["gears_fps_windows"]]
        late = [r[phase]["chrome"]["late_pct"] for r in rounds if "chrome" in r[phase]]
        out[phase] = {"tok_s": round(statistics.median(speeds), 1), "min": min(speeds), "max": max(speeds),
                      "worst_fps": round(min(windows)) if windows else None,
                      "late_pct": round(statistics.median(late), 1) if late else None}
    return out


def line(name, block, rounds):
    s = summary(rounds)
    p, d = s["prefill"], s["decode"]
    late = f"  late {p['late_pct']}/{d['late_pct']}%" if p["late_pct"] is not None else ""
    return (f"{name:28s} {block:6s} prompt {p['tok_s']:6.1f} ({p['min']:.1f}-{p['max']:.1f}) t/s {p['worst_fps']} FPS"
            f" | gen {d['tok_s']:5.1f} ({d['min']:.1f}-{d['max']:.1f}) t/s {d['worst_fps']} FPS{late}")


def blocks():
    wanted = os.environ.get("BENCH_BLOCKS", "clean").split(",")
    return [(block, mode) for block, mode in parity.BLOCKS if block in wanted]


def tune(model_key, specs):
    variants = dict(variant(model_key, spec) for spec in specs)
    rounds = int(os.environ.get("BENCH_ROUNDS", "2"))
    path = RES / f"tune-{model_key}.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    for name in variants:
        out[name] = {"spec": variants[name], "blocks": {}}
    groups = {}
    for name, v in variants.items():
        groups.setdefault(server_key(v), []).append(name)
    for names in groups.values():
        before = gpu_timeouts()
        try:
            with server(model_key, f"tune-{names[0]}", variants[names[0]]) as srv:
                gate1.pace_set(BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
                parity.warm_up(model_key)
                for block, mode in blocks():
                    with gate1.desktop(mode):
                        for _ in range(rounds):
                            for name in names:
                                v = variants[name]
                                gate1.pace_set(int(v["budget"]), 0, gate1.PACE_HEAVY_GRAPHS)
                                if "n" in v:
                                    gate1.DECODE_TOKENS[model_key] = int(v["n"])
                                if "chars" in v:
                                    gate1.PROMPT_CHARS[model_key] = int(v["chars"])
                                r = parity.request(model_key, srv.pid, run.PORT)
                                out[name]["blocks"].setdefault(block, []).append(r)
                                run.save(path.stem, out)
                    for name in names:
                        print(line(name, block, out[name]["blocks"][block]), flush=True)
        except Exception as e:  # a variant that does not load is a result too
            for name in names:
                out[name]["error"] = str(e)
                print(f"{name:28s} error: {e}", flush=True)
        timeouts = gpu_timeouts() - before
        for name in names:
            out[name]["gpu_timeouts"] = timeouts
        if timeouts:
            print(f"  {timeouts} GPU timeout line(s) in the kernel log", flush=True)
        run.save(path.stem, out)


def bench(label, models):
    path = RES / f"{label}.json"
    out = json.loads(path.read_text()) if path.exists() else {"models": {}}
    out.update(label=label, machine=parity.machine(), budget_us=BUDGET_US, rounds=parity.ROUNDS,
               llama_server=parity.version([str(gate1.PACED_SERVER), "--version"],
                                           dict(os.environ, LD_LIBRARY_PATH=str(gate1.PACED_DIR / "bin"))))
    gate2.PATTERN = (BUDGET_US, 0, 0)
    for model_key in models:
        out["models"][model_key] = m = {"setup": SETUP[model_key], "blocks": {}}
        before = gpu_timeouts()
        with server(model_key, f"bench-{label}", SETUP[model_key]) as srv:
            gate1.pace_set(BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            parity.warm_up(model_key)
            for block, mode in parity.BLOCKS:
                with gate1.desktop(mode):
                    for _ in range(parity.ROUNDS):
                        with gate2.route(None, f"bench-{label}") as port:
                            r = parity.request(model_key, srv.pid, port)
                        m["blocks"].setdefault(block, []).append(r)
                        run.save(label, out)
                print(line(f"{label} {model_key}", block, m["blocks"][block]), flush=True)
        m["gpu_timeouts"] = gpu_timeouts() - before
        run.save(label, out)


def table():
    files = sorted((p for p in RES.glob("*.json") if not p.name.startswith("tune-")), key=lambda p: p.stat().st_mtime)
    lines = ["| Label | Model | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS "
             "| Chrome late %, prompt / generation |", "|---|---|---|---|---|---|---|"]
    for p in files:
        data = json.loads(p.read_text())
        for model_key, m in data["models"].items():
            s = {block: summary(rounds) for block, rounds in m["blocks"].items()}
            cells = [" / ".join(str(s[block][phase][key]) for block in s)
                     for phase, key in (("prefill", "tok_s"), ("decode", "tok_s"), ("prefill", "worst_fps"), ("decode", "worst_fps"))]
            late = s.get("scroll", {})
            lines.append(f"| {data['label']} | {model_key} | {' | '.join(cells)} | "
                         f"{late['prefill']['late_pct']} / {late['decode']['late_pct']} |" if late else
                         f"| {data['label']} | {model_key} | {' | '.join(cells)} | – |")
    lines += ["", "Cells are clean / beside a scrolling Chrome: median of the rounds, and the lowest 5 s FPS window of them."]
    text = "\n".join(lines) + "\n"
    (RES / "table.md").write_text(text)
    print(text, end="")


def main():
    args = sys.argv[1:]
    run.RES = RES
    RES.mkdir(parents=True, exist_ok=True)
    if args == ["table"]:
        table()
        return
    if len(args) < 2 or args[0] not in ("run", "tune"):
        sys.exit(__doc__)
    parity.prompt_text(max(gate1.PROMPT_CHARS.values()))
    gate0.serve()
    if args[0] == "run":
        models = args[2:] or list(SETUP)
        for model_key in models:
            parity.check_files(model_key)
        bench(args[1], models)
    else:
        tune(args[1], args[2:] or ["shipped"])


if __name__ == "__main__":
    main()
