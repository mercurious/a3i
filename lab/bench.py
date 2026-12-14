#!/usr/bin/env python3
"""Bench: the parity request against the setup the services run, and against variants of it.

    bench.py run <label> [small|mid|qwen4 ...]     the shipped setup: results/bench/<label>.json
    bench.py tune <model> <name>[:key=value,...] ...   variants side by side: results/bench/tune-<model>.json
    bench.py clock [small|mid|qwen4 ...]           the GPU's clock by power: results/bench/clock.json, clock-<model>.json
    bench.py depth [small|mid|qwen4 ...]           the context ladder: results/bench/depth-<model>.json
    bench.py table                                 every label of `run`: results/bench/table.md

`run` is the number CHANGELOG.md quotes for an entry. Each model gets SETUP's arguments, which mirror
systemd/a3i-presets and a3i-llama.service (change them together), on lab/llama-paced, the build
install.sh makes, with a LOW queue and behind a3i-governor at BUDGET_US, idle detection off. Request,
rounds, blocks and FPS are parity.py's (DOSSIER.md section 4.15), so a row here stands beside its rows.

`tune` is for finding a setting, not for quoting one: the control block is written directly
(budget, 0, HEAVY_GRAPHS; what the governor writes), BENCH_ROUNDS rounds (2) on the blocks of BENCH_BLOCKS
(clean). Variants that start the same server share it and take turns. A third block, `load`, is the
clean desktop with BENCH_LOAD_CORES (2) processes spinning beside the server: cores taken from it, as a
build or an agent's tools take them, the same in every round. Keys of a variant:

    setup=gpu|hybrid     start from that setup instead of the model's own
    budget=<us>          the pace budget; 0 is pacing off
    ngl= b= ub= t= tb=   llama-server's arguments
    device=<name>        its --device; none keeps the GPU out
    args=<a>+<b>...      further arguments as they are, joined by +
    min_batch=<n>        GGML_OP_OFFLOAD_MIN_BATCH
    n=<tokens>           tokens to generate, instead of parity's
    chars=<n>            characters of prompt, instead of parity's (about 4 a token)
    c=<n>                the context, instead of 8192
    tokens=<n>           a prompt of exactly n tokens from the start of macos/corpus-long.txt, in place of
                         the parity prompt, sent as token ids and streamed
    lib=<dir>            a directory under lab/ with bin/llama-server, instead of llama-paced
    UPPER_CASE=<v>       an environment variable for the server

Every request carries what the machine drew in each phase (run.Power: macsmc_hwmon), the server's
resident memory and the memory the system had left; a `tune` also reads the power beside the loaded,
idle server first.

`clock` (DOSSIER.md section 11.3, A0) is metal.py's `clock` under Asahi, where the GPU's clock cannot
be read: a fresh calibration of vkprobe, its jobs back to back and in the jobs and gaps of `run.py gaps`,
alone and with es2gears beside them, then the shipped setup on the parity request (gemma and Qwen4
unless models are named), as a `tune` of its own.
`depth` (the same section) is metal.py's ladder as a `tune`: the parity request at a context of 8,192
and of 65,536, then prompts of metal.LADDER tokens with 64 generated at 65,536, on a clean desktop
and beside the scrolling Chrome unless BENCH_BLOCKS says otherwise. GPU timeouts and kills for want
of memory are counted from the kernel log. 64 tokens are over before es2gears has a window, so a
rung's generation has no FPS.

No pass bar. Stop a3i-llama first. The desktop may be in use, as it is on most days: every row says
how many cores were at work beside the server (`other_cpu_cores`) and what the machine drew before
the request, so a row taken beside its owner's work can be told from one taken on a quiet desktop.
"""
import contextlib
import json
import os
import statistics
import subprocess
import sys
import time

import gate0
import gate1
import gate2
import metal
import parity
import run

RES = run.LAB / "results/bench"
SYSTEM_W = "Total System Power"  # macsmc_hwmon's labels; run.Power has the others beside them
HEATPIPE_W = "Heatpipe Power"
BUDGET_US = 8000
GPU = {}
HYBRID = {"ngl": "0", "b": "4096", "ub": "4096", "t": "6", "tb": "4", "min_batch": "512"}
SETUP = {"small": GPU, "mid": HYBRID, "qwen4": HYBRID}
ARGS = ("ngl", "b", "ub", "t", "tb")
LOW = {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}
BLOCKS = [*parity.BLOCKS, ("load", None)]


def kernel_log():
    log = subprocess.run(["journalctl", "-k", "-b", "--no-pager", "-o", "cat"], capture_output=True, text=True).stdout
    return log.lower().splitlines()


def gpu_timeouts():
    """Lines of this boot's kernel log that report a GPU timeout or fault."""
    return sum(1 for line in kernel_log() if "asahi" in line and ("timeout" in line or "fault" in line))


def oom_kills():
    """Processes this boot's kernel has killed for want of memory."""
    return sum(1 for line in kernel_log() if "out of memory: killed process" in line)


def mem_available_gb():
    """MemAvailable. The Vulkan backend's buffers are in no process's resident memory; they show here."""
    with open("/proc/meminfo") as f:
        return next(round(int(line.split()[1]) / 1048576, 2) for line in f if line.startswith("MemAvailable"))


def busy_seconds():
    """CPU time the whole machine has spent at work, from /proc/stat: user, nice, system, irq, softirq."""
    with open("/proc/stat") as f:
        t = f.readline().split()
    return sum(int(t[i]) for i in (1, 2, 3, 6, 7)) / os.sysconf("SC_CLK_TCK")


def variant(model_key, spec):
    name, _, rest = spec.partition(":")
    given = dict(item.split("=", 1) for item in rest.split(",") if item)
    base = {"gpu": GPU, "hybrid": HYBRID}[given.pop("setup")] if "setup" in given else SETUP[model_key]
    v = {"budget": str(BUDGET_US), **base, **given}
    return name, v


def server_key(v):
    return tuple(sorted((k, val) for k, val in v.items() if k not in ("budget", "n", "chars", "tokens")))


def server(model_key, kind, v):
    env = {**LOW, **{k: val for k, val in v.items() if k.isupper()}}
    if "min_batch" in v:
        env["GGML_OP_OFFLOAD_MIN_BATCH"] = v["min_batch"]
    args = [x for k in ARGS if k in v for x in (f"-{k}", v[k])]
    if "c" in v:
        args += ["-c", v["c"]]
    if "device" in v:
        args += ["--device", v["device"]]
    args += [a for a in v.get("args", "").split("+") if a]
    lib = run.LAB / v.get("lib", "llama-paced")
    gate1.PACED_DIR, gate1.PACED_SERVER = lib, lib / "bin/llama-server"
    return gate1.server(model_key, kind, env, paced=True, extra_args=args)


def request(model_key, pid, port, v):
    """parity.request with the variant's prompt and length, and the memory beside it."""
    stream = "tokens" in v
    prompt = (metal.long_tokens(model_key, int(v["tokens"])) if stream
              else run.prompt_text(int(v.get("chars", gate1.PROMPT_CHARS[model_key]))))
    body = {"prompt": prompt, "n_predict": int(v.get("n", gate1.DECODE_TOKENS[model_key])), "ignore_eos": True,
            "cache_prompt": False}
    busy, own, t0 = busy_seconds(), run.cpu_seconds(pid), time.monotonic()
    r = parity.request(model_key, pid, port, body, stream)
    # what was at work beside the server: es2gears, KWin and this script, and anything that should not be
    r.update(other_cpu_cores=round((busy_seconds() - busy - (run.cpu_seconds(pid) - own)) / (time.monotonic() - t0), 2),
             server_rss_gb=run.rss_gb(pid), mem_available_gb=mem_available_gb())
    return r


def summary(rounds):
    out = {}
    for phase in ("prefill", "decode"):
        speeds = [r[phase]["tok_s"] for r in rounds]
        windows = [fps for r in rounds for fps in r[phase]["gears_fps_windows"]]
        late = [r[phase]["chrome"]["late_pct"] for r in rounds if "chrome" in r[phase]]
        watts = [r[phase]["power"][SYSTEM_W] for r in rounds if r[phase].get("power")]
        out[phase] = {"tok_s": round(statistics.median(speeds), 1), "min": min(speeds), "max": max(speeds),
                      "worst_fps": round(min(windows)) if windows else None,
                      "late_pct": round(statistics.median(late), 1) if late else None,
                      "system_w": round(statistics.median(watts), 1) if watts else None}
    return out


def line(name, block, rounds):
    s = summary(rounds)
    p, d = s["prefill"], s["decode"]
    late = f"  late {p['late_pct']}/{d['late_pct']}%" if p["late_pct"] is not None else ""
    watts = f"  {p['system_w']}/{d['system_w']} W" if p["system_w"] is not None else ""
    watts += f"  others {max(r['other_cpu_cores'] for r in rounds)} cores"
    deep = ""
    if rounds[-1]["timings"]["prompt_n"] >= metal.LADDER[0]:  # a rung of the ladder
        deep = (f"  {rounds[-1]['timings']['prompt_n']} tokens, first token "
                f"{statistics.median(r['timings']['prompt_ms'] for r in rounds) / 1e3:.1f} s, "
                f"rss {rounds[-1]['server_rss_gb']} GB, {rounds[-1]['mem_available_gb']} GB left")
    return (f"{name:28s} {block:6s} prompt {p['tok_s']:6.1f} ({p['min']:.1f}-{p['max']:.1f}) t/s {p['worst_fps']} FPS"
            f" | gen {d['tok_s']:5.1f} ({d['min']:.1f}-{d['max']:.1f}) t/s {d['worst_fps']} FPS{late}{watts}{deep}")


def blocks(default):
    wanted = os.environ.get("BENCH_BLOCKS", default).split(",")
    return [(block, mode) for block, mode in BLOCKS if block in wanted]


@contextlib.contextmanager
def cores_taken(block):
    """In the `load` block, BENCH_LOAD_CORES processes that never sleep, at the priority of any other program.
    Each ends when this script is gone, however it went."""
    n = int(os.environ.get("BENCH_LOAD_CORES", "2")) if block == "load" else 0
    spin = "import os\np = os.getppid()\nwhile os.getppid() == p:\n    for _ in range(1000000): pass"
    spinners = [subprocess.Popen([sys.executable, "-c", spin]) for _ in range(n)]
    try:
        yield
    finally:
        for p in spinners:
            p.kill()
            p.wait()


def idle_power(seconds=12):
    """What the machine draws with nothing asked of it, and how many cores were at work all the same."""
    busy, t0 = busy_seconds(), time.monotonic()
    time.sleep(seconds)
    return {**run.POWER.within(t0, time.monotonic()), "system_cpu_cores": round((busy_seconds() - busy) / seconds, 2)}


def tune(model_key, specs, stem="tune", default_blocks="clean"):
    variants = dict(variant(model_key, spec) for spec in specs)
    rounds = int(os.environ.get("BENCH_ROUNDS", "2"))
    path = RES / f"{stem}-{model_key}.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    for name in variants:
        out[name] = {"spec": variants[name], "blocks": {}, "idle_power": {}}
    groups = {}
    for name, v in variants.items():
        groups.setdefault(server_key(v), []).append(name)
    for names in groups.values():
        timeouts, kills, free = gpu_timeouts(), oom_kills(), mem_available_gb()
        try:
            with server(model_key, f"{stem}-{names[0]}", variants[names[0]]) as srv:
                gate1.pace_set(BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
                parity.warm_up(model_key)
                for block, mode in blocks(default_blocks):
                    with gate1.desktop(mode), cores_taken(block):
                        idle = idle_power()
                        for name in names:
                            out[name]["idle_power"][block] = idle
                        print(f"  {block}, beside the loaded server: {idle.get(SYSTEM_W)} W, "
                              f"{idle['system_cpu_cores']} cores at work", flush=True)
                        for _ in range(rounds):
                            for name in names:
                                v = variants[name]
                                gate1.pace_set(int(v["budget"]), 0, gate1.PACE_HEAVY_GRAPHS)
                                r = request(model_key, srv.pid, run.PORT, v)
                                out[name]["blocks"].setdefault(block, []).append(r)
                                run.save(path.stem, out)
                    for name in names:
                        print(line(name, block, out[name]["blocks"][block]), flush=True)
        except Exception as e:  # a variant that does not load is a result too
            for name in names:
                out[name]["error"] = str(e)
                print(f"{name:28s} error: {e}", flush=True)
        timeouts, kills = gpu_timeouts() - timeouts, oom_kills() - kills
        for name in names:
            out[name].update(gpu_timeouts=timeouts, oom_kills=kills, mem_available_before_gb=free)
        if timeouts or kills:
            print(f"  in the kernel log: {timeouts} GPU timeout line(s), {kills} kill(s) for want of memory", flush=True)
        run.save(path.stem, out)


def job(args, seconds):
    """One vkprobe load, with its span and what the machine drew past the first second."""
    busy, t0 = busy_seconds(), time.monotonic()
    r = run.vk_load(args, seconds)
    r.update(span=(t0, time.monotonic()), power=run.POWER.within(t0 + 1, time.monotonic()),
             system_cpu_cores=round((busy_seconds() - busy) / (time.monotonic() - t0), 2))
    return r


def clock_block(out):
    """Calibration, back-to-back jobs and the duty rows: metal.clock_block with vkprobe for macos/burn."""
    out["calibration"], iters_for = run.calibrate()
    cases = [(f"d{ms}ms", ms, 0) for ms in (0.5, 2, 8)]
    cases += [(f"d{ms}ms+gap{gap}us", ms, gap) for ms in metal.JOBS_MS for gap in metal.GAPS_US]
    out["cases"] = {}
    for label, ms, gap in cases:
        r = out["cases"][label] = job([iters_for(ms), run.GROUPS, 1, 1, "medium", gap], 10)
        r["nominal_ms"] = ms
        print(f"  {label:18s} job p50 {r['p50_ms']:6.3f} ms p99 {r['p99_ms']:6.3f} at {r['rate_hz']:7.1f}/s "
              f"| {r['power'].get(SYSTEM_W)} W, heatpipe {r['power'].get(HEATPIPE_W)} W, {r['system_cpu_cores']} cores at work",
              flush=True)
        time.sleep(2)
    time.sleep(1.5)  # the last FPS window
    for r in out["cases"].values():
        span = r.pop("span")
        if run.GEARS:
            r["gears_fps_windows"] = run.GEARS.within(*span)


def clock():
    out = {"machine": parity.machine()}
    for beside, desktop in (("alone", contextlib.nullcontext), ("gears", lambda: gate1.desktop(None))):
        print(f"== vkprobe load, {beside}", flush=True)
        b = out[beside] = {}
        run.GEARS = None
        with desktop():
            b["idle"] = idle_power()
            print(f"  idle: {b['idle'].get(SYSTEM_W)} W, heatpipe {b['idle'].get(HEATPIPE_W)} W, "
                  f"{b['idle']['system_cpu_cores']} cores at work", flush=True)
            clock_block(b)
        run.save("clock", out)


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
                            r = request(model_key, srv.pid, port, {})
                        m["blocks"].setdefault(block, []).append(r)
                        run.save(label, out)
                print(line(f"{label} {model_key}", block, m["blocks"][block]), flush=True)
        m["gpu_timeouts"] = gpu_timeouts() - before
        run.save(label, out)


def table():
    files = sorted((p for p in RES.glob("*.json") if not p.name.startswith(("tune-", "clock", "depth-"))),
                   key=lambda p: p.stat().st_mtime)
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
    mode = args[0] if args else ""
    if mode not in ("run", "tune", "clock", "depth") or (mode in ("run", "tune") and len(args) < 2):
        sys.exit(__doc__)
    parity.prompt_text(max(gate1.PROMPT_CHARS.values()))
    gate0.serve()
    run.POWER = run.Power()
    if mode == "run":
        models = args[2:] or list(SETUP)
        for model_key in models:
            parity.check_files(model_key)
        bench(args[1], models)
    elif mode == "tune":
        tune(args[1], args[2:] or ["shipped"])
    elif mode == "clock":
        clock()
        for model_key in args[1:] or ["small", "qwen4"]:
            tune(model_key, ["shipped"], "clock")
    else:
        specs = ["c8k", "c64k:c=65536", *(f"{n // 1000}k:c=65536,tokens={n},n=64" for n in metal.LADDER)]
        for model_key in args[1:] or list(SETUP):
            parity.check_files(model_key)
            tune(model_key, specs, "depth", "clean,scroll")


if __name__ == "__main__":
    main()
