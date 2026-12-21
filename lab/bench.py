#!/usr/bin/env python3
"""Bench: the parity request against the setup the services run, and against variants of it.

    bench.py run <label> [small|mid|qwen4 ...]     the shipped setup: results/bench/<label>.json
    bench.py installed <label> [small|mid|qwen4 ...]   the installed services alone, into the same file
    bench.py tune <model> <name>[:key=value,...] ...   variants side by side: results/bench/tune-<model>.json
                                                   (also qwen38 and flint: DOSSIER.md sections 11.6 and 14)
    bench.py clock [small|mid|qwen4 ...]           the GPU's clock by power: results/bench/clock.json, clock-<model>.json
    bench.py depth [small|mid|qwen4 ...]           the context ladder: results/bench/depth-<model>.json
    bench.py table                                 every label of `run`: results/bench/table.md

`run` is the number CHANGELOG.md quotes for an entry. Each model gets SETUP's arguments and the context
CTX, which mirror systemd/a3i-presets and a3i-llama.service (change them together), on lab/llama-paced,
the build install.sh makes, with a LOW queue and behind a3i-governor at BUDGET_US, idle detection off.
Request, rounds, blocks and FPS are parity.py's (DOSSIER.md section 4.15), so a row here stands beside
its rows. The labels to 2026-12-14 were taken at a context of 8,192.

A third block, `installed`, then sends the same request through the installed services themselves, on a
clean desktop: a3i-governor on port 8088 and the router behind it, which the lab's server only mirrors
(the router's arguments for the model, its projector, the governor's idle detection). `run` starts the
two units for it and leaves them as it found them. The governor is not told that somebody is at the
desktop, so each round says what it was pacing for (`governor`: the desktop and the budget in the
control block before and after the request): 16 ms on a desktop nobody touched for ten seconds.
`installed` is that block by itself, BENCH_ROUNDS rounds (parity's three), for a reading of what is
installed without the lab's servers: no need to stop the units for it.

BENCH_ICD=<ICD file> gives every server this script starts another Vulkan driver (VK_DRIVER_FILES for
the server alone, never the session): a Honeykrisp in a prefix of its own against the installed one,
the same binary and boot. The installed block is left out then: the units run the installed driver.

BENCH_ROUTER=agent runs the cold requests through the isolated candidate router and governor,
then through the running installed units, without saving a benchmark over a user slot. See b7_cold.py.
BENCH_ROUTER=local-private runs the three-model clean and scrolling regression on the B3
short host candidate only. No installed block: not a release qualification.

Every result says what it ran on: `machine` (parity.machine: the driver by vulkaninfo and by rpm, the
age of the boot with its suspends and GPU halts, the hash of the paced Vulkan backend), `server_libs`
(the backend and the Honeykrisp library the server had loaded, by path and hash), and in each request
`boot`, the boot's state when it ended.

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
    c=<n>                the context, instead of CTX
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
and of CTX, then prompts of metal.LADDER tokens with 64 generated at CTX, on a clean desktop
and beside the scrolling Chrome unless BENCH_BLOCKS says otherwise. GPU timeouts and kills for want
of memory are counted from the kernel log. 64 tokens are over before es2gears has a window, so a
rung's generation has no FPS.

No pass bar. Keep the governor up and the dashboard open; use console.py for the lab's servers.
Release any loaded router model before `tune`. A GPU halt or OOM kill during a `tune` ends that
server's arm before the next request, keeping the rows already taken. The desktop may be in use, as
it is on most days: every row says how many cores were at work beside the server (`other_cpu_cores`)
and what the machine drew before the request, so a row taken beside its owner's work can be told from
one taken on a quiet desktop.
"""
import contextlib
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.error

import gate0
import gate1
import gate2
import metal
import parity
import progress
import run

RES = run.LAB / "results/bench"
SYSTEM_W = "Total System Power"  # macsmc_hwmon's labels; run.Power has the others beside them
HEATPIPE_W = "Heatpipe Power"
BUDGET_US = 8000
CTX = 65536  # A3I_CTX in a3i-llama.service; install.sh lowers it on a Mac with less than 28 GB of RAM
ICD = os.environ.get("BENCH_ICD")
UNITS = ["a3i-llama", "a3i-governor"]
INSTALLED = "http://127.0.0.1:8088"  # a3i-governor.service
GPU = {}
HYBRID = {"ngl": "0", "b": "4096", "ub": "4096", "t": "6", "tb": "4", "min_batch": "512"}
SETUP = {"small": GPU, "mid": HYBRID, "qwen4": HYBRID}
# parity.EXTRA's models, for `tune` alone: not in SETUP, so `run`, `installed` and `depth` leave them out.
# Both exceed the 12 GiB hybrid floor in a3i-presets.
TUNE_ONLY = {"qwen38": HYBRID, "flint": HYBRID}
ARGS = ("ngl", "b", "ub", "t", "tb")
LOW = {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}
BLOCKS = [*parity.BLOCKS, ("load", None)]


def gpu_timeouts():
    """Lines of this boot's kernel log that report a GPU timeout or fault: two or three to an incident.
    run.boot_state has the incidents, as the driver counts its halts."""
    return sum(1 for line in run.kernel_log() if "asahi" in line and ("timeout" in line or "fault" in line))


def oom_kills():
    """Processes this boot's kernel has killed for want of memory."""
    return sum(1 for line in run.kernel_log() if "out of memory: killed process" in line)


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
    own = SETUP[model_key] if model_key in SETUP else TUNE_ONLY[model_key]
    base = {"gpu": GPU, "hybrid": HYBRID}[given.pop("setup")] if "setup" in given else own
    v = {"budget": str(BUDGET_US), "c": str(CTX), **base, **given}
    return name, v


def server_key(v):
    return tuple(sorted((k, val) for k, val in v.items() if k not in ("budget", "n", "chars", "tokens")))


def icd(v):
    """The ICD file a variant's server gets: its own VK_DRIVER_FILES, else BENCH_ICD, else the loader's."""
    return v.get("VK_DRIVER_FILES", ICD)


def server(model_key, kind, v):
    env = {**LOW, **{k: val for k, val in v.items() if k.isupper()}}
    if icd(v):
        env["VK_DRIVER_FILES"] = icd(v)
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


def request(model_key, pid, port, v, *, autoload=True):
    """parity.request with the variant's prompt and length, and the memory beside it."""
    stream = "tokens" in v
    prompt = (metal.long_tokens(model_key, int(v["tokens"])) if stream
              else run.prompt_text(int(v.get("chars", gate1.PROMPT_CHARS[model_key]))))
    body = {"prompt": prompt, "n_predict": int(v.get("n", gate1.DECODE_TOKENS[model_key])), "ignore_eos": True,
            "cache_prompt": False}
    if "model" in v:  # the router's name for the model: a request to the installed services
        body["model"] = v["model"]
    busy, own, t0 = busy_seconds(), run.cpu_seconds(pid), time.monotonic()
    r = parity.request(model_key, pid, port, body, stream, autoload=autoload)
    # what was at work beside the server: es2gears, KWin and this script, and anything that should not be
    r.update(other_cpu_cores=round((busy_seconds() - busy - (run.cpu_seconds(pid) - own)) / (time.monotonic() - t0), 2),
             server_rss_gb=run.rss_gb(pid), mem_available_gb=mem_available_gb(), boot=run.boot_state())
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


def check_arm(before, now):
    """§11.6: don't send another request to a server after a GPU halt or an OOM kill."""
    if now["gpu_halts"] > before["gpu_halts"] or now["oom_kills"] > before["oom_kills"]:
        raise RuntimeError(f"arm stopped: GPU halts {before['gpu_halts']} → {now['gpu_halts']}, "
                           f"OOM kills {before['oom_kills']} → {now['oom_kills']}")


def tune(model_key, specs, stem="tune", default_blocks="clean"):
    variants = dict(variant(model_key, spec) for spec in specs)
    rounds = int(os.environ.get("BENCH_ROUNDS", "2"))
    progress.plan(len(blocks(default_blocks)) * rounds * len(variants))
    path = RES / f"{stem}-{model_key}.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    for name in variants:
        out[name] = {"spec": variants[name], "blocks": {}, "idle_power": {}}
    groups = {}
    for name, v in variants.items():
        groups.setdefault(server_key(v), []).append(name)
    for names in groups.values():
        before, timeouts, free = run.boot_state(), gpu_timeouts(), mem_available_gb()
        try:
            progress.note(f"{model_key} · {', '.join(names)}: loading and warming up")
            with server(model_key, f"{stem}-{names[0]}", variants[names[0]]) as srv:
                check_arm(before, run.boot_state())
                gate1.pace_set(BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
                parity.warm_up(model_key)
                ran_on = {"machine": parity.machine(), "driver": run.driver(icd(variants[names[0]])),
                          "server_libs": run.mapped(srv.pid)}
                for name in names:
                    out[name].update(ran_on)
                check_arm(before, ran_on["machine"]["boot"])
                for block, mode in blocks(default_blocks):
                    with gate1.desktop(mode), cores_taken(block):
                        idle = idle_power()
                        for name in names:
                            out[name]["idle_power"][block] = idle
                        print(f"  {block}, beside the loaded server: {idle.get(SYSTEM_W)} W, "
                              f"{idle['system_cpu_cores']} cores at work", flush=True)
                        for i in range(rounds):
                            for name in names:
                                v = variants[name]
                                progress.note(f"{name} · {block} · round {i + 1}/{rounds}")
                                gate1.pace_set(int(v["budget"]), 0, gate1.PACE_HEAVY_GRAPHS)
                                r = request(model_key, srv.pid, run.PORT, v)
                                out[name]["blocks"].setdefault(block, []).append(r)
                                run.save(path.stem, out)
                                progress.step()
                                print(f"  {name} {block} {i + 1}/{rounds}: {r['mem_available_gb']} GB left, "
                                      f"{r['boot']['gpu_halts']} GPU halts this boot", flush=True)
                                check_arm(before, r["boot"])
                    for name in names:
                        print(line(name, block, out[name]["blocks"][block]), flush=True)
        except Exception as e:  # a variant that does not load is a result too
            progress.note(f"{', '.join(names)}: {e}")
            for name in names:
                out[name]["error"] = str(e)
                print(f"{name:28s} error: {e}", flush=True)
        timeouts, kills = gpu_timeouts() - timeouts, oom_kills() - before["oom_kills"]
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


def open_label(label):
    path = RES / f"{label}.json"
    out = json.loads(path.read_text()) if path.exists() else {"models": {}}
    out.update(label=label, machine=parity.machine(), budget_us=BUDGET_US, rounds=parity.ROUNDS, icd=ICD,
               driver=run.driver(ICD),
               llama_server=parity.version([str(gate1.PACED_SERVER), "--version"],
                                           dict(os.environ, LD_LIBRARY_PATH=str(gate1.PACED_DIR / "bin"))))
    return out


def bench(label, models):
    out = open_label(label)
    gate2.PATTERN = (BUDGET_US, 0, 0)
    progress.plan(len(models) * len(parity.BLOCKS) * parity.ROUNDS)
    for model_key in models:
        setup = {**SETUP[model_key], "c": str(CTX)}
        out["models"][model_key] = m = {"setup": setup, "blocks": {}}
        before = gpu_timeouts()
        with server(model_key, f"bench-{label}", setup) as srv:
            gate1.pace_set(BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            parity.warm_up(model_key)
            m["server_libs"] = run.mapped(srv.pid)
            for block, mode in parity.BLOCKS:
                with gate1.desktop(mode):
                    for _ in range(parity.ROUNDS):
                        with gate2.route(None, f"bench-{label}") as port:
                            r = request(model_key, srv.pid, port, {})
                        m["blocks"].setdefault(block, []).append(r)
                        run.save(label, out)
                        progress.step()
                print(line(f"{label} {model_key}", block, m["blocks"][block]), flush=True)
        m["gpu_timeouts"] = gpu_timeouts() - before
        if not ICD:
            installed_block(label, model_key, m, parity.ROUNDS, lambda: run.save(label, out))
        run.save(label, out)


def bench_installed(label, models):
    out = open_label(label)
    rounds = int(os.environ.get("BENCH_ROUNDS", parity.ROUNDS))
    for model_key in models:
        m = out["models"].setdefault(model_key, {"blocks": {}})
        m["blocks"].pop("installed", None)
        installed_block(label, model_key, m, rounds, lambda: run.save(label, out))
        run.save(label, out)


def systemctl(*args):
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


@contextlib.contextmanager
def installed():
    """The installed services, started for the block and left as they were found. Yields the router's pid."""
    stop = [unit for unit in UNITS if systemctl("is-active", "--quiet", unit).returncode]
    try:
        started = systemctl("start", *UNITS)
        if started.returncode:
            raise RuntimeError(f"systemctl --user start: {started.stderr.strip()}")
        deadline = time.monotonic() + 60
        while True:  # the governor answers before the router does
            try:
                if run.http_json(f"{INSTALLED}/health", timeout=2).get("status") == "ok":
                    break
            except (urllib.error.URLError, OSError, ValueError):
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("the installed services do not answer on port 8088 (is the kernel argument set?)")
            time.sleep(0.5)
        yield int(systemctl("show", "-p", "MainPID", "--value", "a3i-llama").stdout)
    finally:
        if "a3i-llama" not in stop:
            unload_models()
        if stop:
            systemctl("stop", *stop)
            time.sleep(3)


def unload_models():
    """A router that was running before the block would keep the block's model: 30 GB of a hybrid model that
    the next model's lab server then does not have (DOSSIER.md section 4.51)."""
    try:
        for x in run.http_json(f"{INSTALLED}/v1/models", timeout=5)["data"]:
            if x["status"]["value"] == "loaded":
                run.http_json(f"{INSTALLED}/models/unload", {"model": x["id"]}, timeout=60)
    except (urllib.error.URLError, OSError, ValueError, KeyError):
        return
    time.sleep(3)


def units_log(path, since):
    """What the two units logged from `since` (a time.time()), the router's model server with them."""
    with open(path, "w") as log:
        subprocess.run(["journalctl", "--user", *(x for unit in UNITS for x in ("-u", unit)), "--no-pager",
                        "--no-hostname", "-o", "short-iso", "--since",
                        time.strftime("%F %T", time.localtime(since))], stdout=log)


def router_name(model_key):
    """The model as a3i-presets and the router name it: its file without .gguf, or its directory."""
    return parity.FILES[model_key][0][0].split("/")[0].removesuffix(".gguf")


def governor_state():
    status = run.http_json(f"{INSTALLED}/a3i/status", timeout=5)
    return {"desktop": status["desktop"], "pace_budget_us": status["pace"]["budget_us"]}


def installed_block(label, model_key, m, rounds, save):
    """The parity request through the installed units, clean desktop: m["blocks"]["installed"], and in
    m["installed"] what the router started for the model. A unit that does not start is a result too."""
    v = {"model": router_name(model_key)}
    info = m["installed"] = {**v, "rounds": rounds}
    timeouts, since = gpu_timeouts(), time.time()
    try:
        with installed() as router:
            unit = systemctl("show", "-p", "Environment", "--value", "a3i-llama").stdout.split()
            info["environment"] = [e for e in unit if e.startswith(("A3I_", "GGML_", "HK_"))]
            # loads the model: the router's part of the warm-up
            run.http_json(f"{INSTALLED}/completion", {"model": v["model"], "n_predict": 1, "cache_prompt": False,
                                                      "prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key])})
            listed = {x["id"]: x for x in run.http_json(f"{INSTALLED}/v1/models")["data"]}
            servers = subprocess.run(["pgrep", "-P", str(router), "-x", "llama-server"],
                                     capture_output=True, text=True).stdout.split()
            if len(servers) != 1:
                raise RuntimeError(f"{len(servers)} model servers under the router, expected one")
            pid = int(servers[0])
            info.update(args=listed[v["model"]]["status"].get("args"), server_libs=run.mapped(pid))
            with gate1.desktop(None):
                for _ in range(rounds):
                    state = governor_state()
                    r = request(model_key, pid, int(INSTALLED.rsplit(":", 1)[1]), v)
                    r["governor"] = [state, governor_state()]
                    m["blocks"].setdefault("installed", []).append(r)
                    save()
            print(line(f"{label} {model_key}", "installed", m["blocks"]["installed"])
                  + "  governor " + ", ".join(sorted({f"{s['desktop']} {s['pace_budget_us']} us"
                                                       for r in m["blocks"]["installed"] for s in r["governor"]})),
                  flush=True)
    except Exception as e:
        info["error"] = str(e)
        print(f"{label} {model_key} installed error: {e}", flush=True)
    info["gpu_timeouts"] = gpu_timeouts() - timeouts  # the router's server ends inside this count
    units_log(RES / f"gate1-{model_key}-bench-{label}-installed.log", since)


def table():
    files = sorted((p for p in RES.glob("*.json") if not p.name.startswith(("tune-", "clock", "depth-"))),
                   key=lambda p: p.stat().st_mtime)
    lines = ["| Label | Model | Blocks | Prompt t/s | Generation t/s | Prompt worst FPS | Generation worst FPS "
             "| Chrome late %, prompt / generation |", "|---|---|---|---|---|---|---|---|"]
    for p in files:
        data = json.loads(p.read_text())
        for model_key, m in data["models"].items():
            s = {block: summary(rounds) for block, rounds in m["blocks"].items()}
            cells = [" / ".join(str(s[block][phase][key]) for block in s)
                     for phase, key in (("prefill", "tok_s"), ("decode", "tok_s"), ("prefill", "worst_fps"), ("decode", "worst_fps"))]
            late = s.get("scroll", {})
            row = f"| {data['label']} | {model_key} | {' / '.join(s)} | {' | '.join(cells)} | "
            lines.append(row + (f"{late['prefill']['late_pct']} / {late['decode']['late_pct']} |" if late else "– |"))
    lines += ["", "Cells are of the row's blocks in their order: clean, scroll (beside a scrolling Chrome), installed "
              "(through the installed units, clean). Median of the rounds, and the lowest 5 s FPS window of them."]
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
    if mode not in ("run", "installed", "tune", "clock", "depth") or (mode in ("run", "installed", "tune") and len(args) < 2):
        sys.exit(__doc__)
    parity.prompt_text(max(gate1.PROMPT_CHARS.values()))
    gate0.serve()
    if mode == "run" and os.environ.get("BENCH_ROUTER"):
        import b7_cold
        b7_cold.measure(args[1], args[2:] or list(SETUP), os.environ["BENCH_ROUTER"])
        return
    run.POWER = run.Power()
    if mode == "run":
        models = args[2:] or list(SETUP)
        for model_key in models:
            parity.check_files(model_key)
        bench(args[1], models)
    elif mode == "installed":
        bench_installed(args[1], args[2:] or list(SETUP))
    elif mode == "tune":
        parity.register(args[1])
        tune(args[1], args[2:] or ["shipped"])
    elif mode == "clock":
        clock()
        for model_key in args[1:] or ["small", "qwen4"]:
            tune(model_key, ["shipped"], "clock")
    else:
        specs = ["c8k:c=8192", f"c64k:c={CTX}", *(f"{n // 1000}k:c={CTX},tokens={n},n=64" for n in metal.LADDER)]
        for model_key in args[1:] or list(SETUP):
            parity.check_files(model_key)
            tune(model_key, specs, "depth", "clean,scroll")


if __name__ == "__main__":
    main()
