#!/usr/bin/env python3
"""Metal: llama.cpp under macOS on the M1 Max, taken apart to see what its speed is made of.

    metal.py clock                             results/metal/clock.json
    metal.py ablate [small|mid|qwen4 ...]      results/metal/ablate.json
    metal.py depth [small|qwen4 ...]           results/metal/depth.json
    metal.py mvk [small|mid|qwen4 ...]         results/metal/mvk.json
    metal.py run <file> <model> <name>[:key=value,...] ...   results/metal/<file>.json
                                               (<model> also of parity.EXTRA: qwen38, Qwen3.8 27B)

What bench.py tune is under Asahi: the parity request (DOSSIER.md section 4.15) against a server under
macOS, one entry per name, each with its environment and arguments. Clean desktop, METAL_ROUNDS rounds
(2), macos/frames beside it for the frame rate and macos/gpufreq for the GPU's performance states and
power. Variants that start the same server share it and take turns. Keys of a variant:

    bin=metal|mvk|kk     ../build-metal (the default), or ../build-mvk: the Vulkan backend on MoltenVK,
                         or on KosmicKrisp (ICD below)
    c=<n>                the context, instead of 8192
    tokens=<n>           a prompt of exactly n tokens from the start of macos/corpus-long.txt, in place of
                         the parity prompt, sent as token ids and streamed
    n=<tokens>           tokens to generate, instead of parity's
    args=<a>+<b>...      further llama-server arguments as they are, joined by +
    UPPER_CASE=<v>       an environment variable for the server

`clock` (section 4.20) asks at which clock the GPU runs a compute load. macos/burn, the Metal twin
of burn.comp, is calibrated as run.calibrate does it for vkprobe. Then it runs back to back, and in the
jobs and gaps of `run.py gaps`, once alone and once with macos/frames beside it, as es2gears was beside
vkprobe. Then the Metal server answers the parity request, gemma and Qwen4.
METAL_POWERMETRICS=<file> names the output of a `sudo powermetrics --samplers gpu_power -i 500 -o <file>`
that is running beside it: every reading of gpufreq then gets powermetrics' own for the same span
beside it, and `clock` writes clock-powermetrics.json.
`ablate` (section 4.22) is Metal as it is and with one mechanism off at a time.
`depth` (section 4.23) is a context of 65,536 with prompts of LADDER tokens and 64 generated, on an f16 and
on a q8_0 cache: speed, time to the first token and the server's memory (`footprint`). The time to
the first token is the server's own prompt time: a stream's first byte is no measure of it, because
the server pings a stream that has been silent for 30 s (`sse_ping_interval`).
`mvk` (section 4.21) is the one server row on MoltenVK, beside Metal's; `run mvk <model> kk:bin=kk`
adds KosmicKrisp's to the same file.

No pass bar. Quit Tern, Ollama and other apps first (section 4.15, To repeat the macOS side).
"""
import datetime
import json
import os
import re
import statistics
import subprocess
import sys
import threading
import time

import gate1
import gate2
import parity
import progress
import run

RES = run.LAB / "results/metal"
# Homebrew's second driver changes the loader's first device. Both metal.py
# and perop.py name the driver instead of relying on enumeration order.
ICD = {"mvk": "/opt/homebrew/etc/vulkan/icd.d/MoltenVK_icd.json",
       "kk": "/opt/homebrew/share/vulkan/icd.d/kosmickrisp_mesa_icd.aarch64.json"}
BIN = {"metal": "build-metal", "mvk": "build-mvk", "kk": "build-mvk"}
ROUNDS = int(os.environ.get("METAL_ROUNDS", "2"))
LONG = run.LAB / "macos/corpus-long.txt"
BURN = run.LAB / "macos/burn"
GPUFREQ = run.LAB / "macos/gpufreq"
LADDER = [8000, 16000, 32000, 60000]  # prompt tokens; 64 more are generated inside 65,536
Q8_LADDER = [8000, 32000]
ABLATE = ["metal", "no-fusion:GGML_METAL_FUSION_DISABLE=1", "no-concurrency:GGML_METAL_CONCURRENCY_DISABLE=1",
          "no-graph-optimize:GGML_METAL_GRAPH_OPTIMIZE_DISABLE=1", "tensor:GGML_METAL_TENSOR_ENABLE=1",
          "no-bf16:GGML_METAL_BF16_DISABLE=1", "no-shared-buffers:GGML_METAL_SHARED_BUFFERS_DISABLE=1",
          "no-residency:GGML_METAL_NO_RESIDENCY=1"]
GAPS_US = (150, 500, 1000, 2000, 4000)  # run.gap_sweep's
JOBS_MS = (0.5, 1, 2)
FREQ = None
POWERMETRICS = os.environ.get("METAL_POWERMETRICS")
WALL = time.time() - time.monotonic()
PENDING = []  # (a reading of gpufreq, its span): powermetrics' reading is added once the run is over


class GpuFreq:
    """macos/gpufreq for the whole run: every 250 ms, the share of the time in each performance state
    and the GPU's power."""

    def __init__(self):
        self.proc = subprocess.Popen([str(GPUFREQ), "250"], stdout=subprocess.PIPE, text=True)
        self.table = json.loads(self.proc.stdout.readline())  # {"mhz": [...], "mv": [...]}
        self.samples = []  # (end time, seconds, {state: share}, watts)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        mhz = self.table["mhz"]
        for line in self.proc.stdout:
            s = json.loads(line)
            self.samples.append((time.monotonic(), s["s"], s["states"], s["gpu_w"]))
            on = 1 - s["states"]["OFF"]
            progress.event("gpu", seconds=s["s"], gpu_w=s["gpu_w"], off=round(s["states"]["OFF"], 3),
                           mhz=round(sum(f * s["states"][f"P{i + 1}"] for i, f in enumerate(mhz)) / on) if on > 0 else None)

    def within(self, t0, t1):
        """Over the samples that lie inside the span: the share of the time the GPU was off, the share
        at each clock, the mean clock while it was on, and its power."""
        inside = [(secs, states, w) for end, secs, states, w in list(self.samples) if end - secs >= t0 and end <= t1]
        if not inside:
            return {}
        total = sum(secs for secs, _, _ in inside)
        share = {name: sum(secs * states[name] for secs, states, _ in inside) / total for name in inside[0][1]}
        mhz = self.table["mhz"]
        at = [share[f"P{i + 1}"] for i in range(len(mhz))]
        on = sum(at)
        out = {"off": round(share["OFF"], 4), "mhz_share": {f"{f:g}": round(a, 4) for f, a in zip(mhz, at)},
               "mean_mhz_on": round(sum(f * a for f, a in zip(mhz, at)) / on, 1) if on > 0 else None,
               "gpu_w": round(sum(secs * w for secs, _, w in inside) / total, 2), "seconds": round(total, 2)}
        if POWERMETRICS:
            PENDING.append((out, t0, t1))
        return out


def powermetrics():
    """Adds powermetrics' reading to each of gpufreq's. A sample's header gives the second it ended in,
    so a sample counts when it lies in the span whichever part of that second it ended in."""
    time.sleep(3)  # its last samples reach the file
    samples = []   # (the second it ended in, seconds, share idle, [share per clock], watts)
    for block in open(POWERMETRICS).read().split("*** Sampled system activity (")[1:]:
        head = re.match(r"(.+?)\) \(([\d.]+)ms elapsed\)", block)
        active = re.search(r"GPU HW active residency:\s*[\d.]+% \((.*?)\)", block)
        idle = re.search(r"GPU idle residency:\s*([\d.]+)%", block)
        power = re.search(r"GPU Power: (\d+) mW", block)
        if head and active and idle and power:
            end = datetime.datetime.strptime(head[1], "%a %b %d %H:%M:%S %Y %z").timestamp()
            at = [float(p) / 100 for p in re.findall(r"MHz:\s*([\d.]+)%", active[1])]
            samples.append((end, float(head[2]) / 1e3, float(idle[1]) / 100, at, int(power[1]) / 1e3))
    mhz = FREQ.table["mhz"]
    for out, t0, t1 in PENDING:
        inside = [s for s in samples if s[0] - s[1] >= t0 + WALL and s[0] + 1 <= t1 + WALL]
        if not inside:
            continue
        total = sum(s[1] for s in inside)
        at = [sum(s[1] * s[3][i] for s in inside) / total for i in range(len(mhz))]
        on = sum(at)
        out["powermetrics"] = {"off": round(sum(s[1] * s[2] for s in inside) / total, 4),
                               "mhz_share": {f"{f:g}": round(a, 4) for f, a in zip(mhz, at)},
                               "mean_mhz_on": round(sum(f * a for f, a in zip(mhz, at)) / on, 1) if on > 0 else None,
                               "gpu_w": round(sum(s[1] * s[4] for s in inside) / total, 2), "seconds": round(total, 2)}


def footprint_mb(pid):
    """The process's memory as `footprint` counts it, which is what macOS charges it with: its own
    pages and the GPU allocations made for it."""
    text = subprocess.run(["footprint", "-p", str(pid)], capture_output=True, text=True).stdout
    m = re.search(r"Footprint: ([\d.]+) (KB|MB|GB)", text)
    return round(float(m[1]) * {"KB": 1 / 1024, "MB": 1, "GB": 1024}[m[2]]) if m else None


def variant(spec):
    name, _, rest = spec.partition(":")
    return name, dict(item.split("=", 1) for item in rest.split(",") if item)


def server_key(v):
    return tuple(sorted((k, val) for k, val in v.items() if k not in ("tokens", "n")))


def environment(v):
    """The variant's variables, and for a Vulkan build the driver the loader is to take."""
    return {**({"VK_DRIVER_FILES": ICD[v["bin"]]} if v.get("bin") in ICD else {}),
            **{k: val for k, val in v.items() if k.isupper()}}


def server(model_key, name, v):
    run.LLAMA_SERVER = run.LAB.parent / BIN[v.get("bin", "metal")] / "bin/llama-server"
    args = ["-c", v["c"]] if "c" in v else []
    args += [a for a in v.get("args", "").split("+") if a]
    return gate1.server(model_key, name, environment(v), paced=False, extra_args=args)


TOKENS = {}


def long_tokens(model_key, n):
    """The first n tokens of the long corpus as this model reads it, the corpus repeated if it is shorter."""
    text, reps = LONG.read_text(), 1
    while len(TOKENS.get(model_key, [])) < n:
        TOKENS[model_key] = run.http_json(f"{gate1.URL}/tokenize", {"content": text * reps, "add_special": True})["tokens"]
        reps += 1
    return TOKENS[model_key][:n]


def request(model_key, pid, v):
    """parity.request, with the variant's prompt and length, and with the memory and the GPU's states."""
    stream = "tokens" in v
    prompt = long_tokens(model_key, int(v["tokens"])) if stream else run.prompt_text(gate1.PROMPT_CHARS[model_key])
    body = {"prompt": prompt, "n_predict": int(v.get("n", gate1.DECODE_TOKENS[model_key])), "ignore_eos": True,
            "cache_prompt": False}
    c0, t0 = run.cpu_seconds(pid), time.monotonic()
    timings, first = gate2.complete(run.PORT, body, stream)
    t1 = time.monotonic()
    out = {"server_cpu_cores": round((run.cpu_seconds(pid) - c0) / (t1 - t0), 2), "first_body_byte_s": round(first - t0, 3),
           "footprint_mb": footprint_mb(pid), "timings": timings}
    time.sleep(1.5)  # the last FPS window
    split = t0 + timings["prompt_ms"] / 1e3
    out.update(parity.phases(t0, split, t1, timings["prompt_per_second"], timings["predicted_per_second"]))
    for phase, span in (("prefill", (t0, split)), ("decode", (split, t1))):
        out[phase]["gpu"] = FREQ.within(*span)
    return out


def line(name, m):
    rounds = m["rounds"]
    cells = []
    for phase, label in (("prefill", "prompt"), ("decode", "gen")):
        speeds = [r[phase]["tok_s"] for r in rounds]
        windows = [fps for r in rounds for fps in r[phase]["gears_fps_windows"]]
        mhz = [r[phase]["gpu"]["mean_mhz_on"] for r in rounds if r[phase]["gpu"].get("mean_mhz_on")]
        cells.append(f"{label} {statistics.median(speeds):7.1f} ({min(speeds):.1f}-{max(speeds):.1f}) t/s "
                     f"{round(min(windows)) if windows else 'n/r'} FPS"
                     + (f" {statistics.median(mhz):.0f} MHz" if mhz else ""))
    r = rounds[-1]
    return (f"{name:22s} {r['timings']['prompt_n']:6d} tokens | " + " | ".join(cells)
            + f" | first token {statistics.median(x['timings']['prompt_ms'] for x in rounds) / 1e3:.1f} s"
            + f" | {r['footprint_mb']} MB")


def backend_log(v):
    """What the backend says of the device under the variant's environment. The server does not log it,
    so this is the same build's test-backend-ops starting up."""
    kind = v.get("bin", "metal")
    argv = [str(run.LAB.parent / BIN[kind] / "bin/test-backend-ops"), "perf", "-b", "MTL0" if kind == "metal" else "Vulkan0",
            "-o", "ADD"]
    text = parity.output(argv, dict(os.environ, **environment(v)))
    return [s for s in text.splitlines() if s.startswith(("ggml_metal_device_init:", "ggml_metal_has", "ggml_vulkan: 0 ="))]


def run_variants(out, save_as, model_key, specs):
    variants = dict(variant(spec) for spec in specs)
    progress.plan(ROUNDS * len(variants))
    m = out["models"].setdefault(model_key, {})
    groups = {}
    for name, v in variants.items():
        m[name] = {"spec": v, "rounds": []}
        groups.setdefault(server_key(v), []).append(name)
    for names in groups.values():
        log_name = f"{save_as}-{names[0]}"
        try:
            with server(model_key, log_name, variants[names[0]]) as srv:
                parity.warm_up(model_key)
                loaded = footprint_mb(srv.pid)
                with gate1.desktop(None):
                    for _ in range(ROUNDS):
                        for name in names:
                            m[name]["rounds"].append(request(model_key, srv.pid, variants[name]))
                            run.save(save_as, out)
                            progress.step()
            for name in names:
                m[name].update(footprint_loaded_mb=loaded, backend_log=backend_log(variants[name]))
                print(f"{model_key:6s} " + line(name, m[name]), flush=True)
        except Exception as e:  # a variant that does not load is a result too
            for name in names:
                m[name]["error"] = str(e)
                print(f"{model_key:6s} {name:22s} error: {e}", flush=True)
        run.save(save_as, out)


# ---------------------------------------------------------------- clock

def burn(iters, groups, seconds, sleep_us=0):
    t0 = time.monotonic()
    r = json.loads(subprocess.run([str(BURN), str(iters), str(groups), str(seconds), str(sleep_us)],
                                  capture_output=True, text=True, check=True).stdout)
    r["gpu"] = FREQ.within(t0 + 1, time.monotonic())  # past the shader's compile and the controller's first second
    time.sleep(1)
    return r


def clock_block(out):
    """Calibration, back-to-back jobs and the duty rows, as `run.py gaps` has them for vkprobe."""
    lo, hi = 1000, 8000
    cal = {iters: burn(iters, run.GROUPS, 4) for iters in (lo, hi)}
    fit = {}
    for key in ("p50_ms", "gpu_p50_ms"):  # the wall time of a job, and the time the GPU reports for it
        per_iter = (cal[hi][key] - cal[lo][key]) / (hi - lo)
        fit[key] = {"us_per_iter": round(per_iter * 1e3, 4), "fixed_ms": round(cal[lo][key] - per_iter * lo, 4)}
    wall = fit["p50_ms"]
    out["calibration"] = {"groups": run.GROUPS, **wall, "gpu": fit["gpu_p50_ms"], "runs": cal}
    print(f"  calibration: {wall['us_per_iter']:.3f} us/iter, fixed {wall['fixed_ms']:.3f} ms; by the GPU's own times "
          f"{fit['gpu_p50_ms']['us_per_iter']:.3f} us/iter, fixed {fit['gpu_p50_ms']['fixed_ms']:.3f} ms", flush=True)

    def iters_for(ms):
        return max(1, round((ms - wall["fixed_ms"]) / (wall["us_per_iter"] / 1e3)))

    out["empty"] = burn(0, 0, 3)
    print(f"  a submission with nothing in it: p50 {out['empty']['p50_ms']:.3f} ms, p99 {out['empty']['p99_ms']:.3f} ms",
          flush=True)
    cases = [(f"d{ms}ms", ms, 0, 10) for ms in (0.5, 2, 8)]
    cases += [(f"d{ms}ms+gap{gap}us", ms, gap, 6) for ms in JOBS_MS for gap in GAPS_US]
    out["cases"] = {}
    for label, ms, gap, seconds in cases:
        r = out["cases"][label] = burn(iters_for(ms), run.GROUPS, seconds, gap)
        r["nominal_ms"] = ms
        g = r["gpu"]
        print(f"  {label:18s} job p50 {r['p50_ms']:6.3f} ms (GPU {r['gpu_p50_ms']:6.3f}) p99 {r['p99_ms']:6.3f} "
              f"| {g.get('mean_mhz_on')} MHz while on, off {g.get('off', 0):.0%}, {g.get('gpu_w')} W "
              f"| {' '.join(f'{f}:{a:.0%}' for f, a in g.get('mhz_share', {}).items() if a >= 0.005)}", flush=True)


def clock(out, save_as):
    out["operating_points"] = FREQ.table
    t0 = time.monotonic()
    time.sleep(12)
    out["idle"] = FREQ.within(t0, time.monotonic())
    print(f"idle desktop: {out['idle']}", flush=True)
    for beside in ("alone", "frames"):
        print(f"== burn, {beside}", flush=True)
        b = out[beside] = {}
        if beside == "frames":
            with gate1.desktop(None):
                t0 = time.monotonic()
                time.sleep(12)
                b["idle"] = FREQ.within(t0, time.monotonic())
                b["idle"]["frames_fps_windows"] = run.GEARS.within(t0, time.monotonic())
                print(f"  frames alone: {b['idle']}", flush=True)
                clock_block(b)
        else:
            clock_block(b)
        run.save(save_as, out)
    print("== the Metal server", flush=True)
    for model_key in ("small", "qwen4"):
        parity.check_files(model_key)
        run_variants(out, save_as, model_key, ["metal"])
        for r in out["models"][model_key]["metal"]["rounds"]:
            for phase in ("prefill", "decode"):
                g = r[phase]["gpu"]
                print(f"    {phase:8s} {g.get('mean_mhz_on')} MHz while on, off {g.get('off', 0):.0%}, {g.get('gpu_w')} W "
                      f"| {' '.join(f'{f}:{a:.0%}' for f, a in g.get('mhz_share', {}).items() if a >= 0.005)}", flush=True)


# ---------------------------------------------------------------- main

def machine():
    out = parity.machine()
    out.update(load_average=round(os.getloadavg()[0], 2),
               llama_server_mvk=parity.version([str(run.LAB.parent / "build-mvk/bin/llama-server"), "--version"]),
               moltenvk=next((s.split("=", 1)[1].strip() for s in parity.output(["vulkaninfo", "--summary"]).splitlines()
                              if "driverInfo" in s), None))
    return out


def main():
    global FREQ
    args = sys.argv[1:]
    modes = {"clock": [], "ablate": list(parity.FILES), "depth": ["small", "qwen4"], "mvk": ["small"]}
    if not args or args[0] not in (*modes, "run") or (args[0] == "run" and len(args) < 4):
        sys.exit(__doc__)
    if parity.SIDE != "macos":
        sys.exit("metal.py: runs under macOS")
    for tool in (BURN, GPUFREQ, run.LAB / "macos/frames"):
        if not tool.exists():
            sys.exit(f"metal.py: {tool}: missing; its build line is at the top of {tool.name}.swift")
    mode = args[0]
    save_as = args[1] if mode == "run" else "clock-powermetrics" if mode == "clock" and POWERMETRICS else mode
    models = [args[2]] if mode == "run" else args[1:] or modes[mode]
    if mode == "run":
        parity.register(args[2])
    unknown = [m for m in models if m not in parity.FILES]
    if unknown:
        sys.exit(f"metal.py: unknown model {', '.join(unknown)}; one of {', '.join(parity.FILES)}")
    run.RES = RES
    RES.mkdir(parents=True, exist_ok=True)
    path = RES / f"{save_as}.json"
    out = json.loads(path.read_text()) if path.exists() and mode != "clock" else {"models": {}}
    out.update(machine=machine(), rounds=ROUNDS)
    FREQ = GpuFreq()
    try:
        if mode == "clock":
            clock(out, save_as)
        for model_key in models:
            parity.check_files(model_key)
            if mode == "depth":
                specs = [f"f16-{n // 1000}k:c=65536,tokens={n},n=64" for n in LADDER]
                specs += [f"q8-{n // 1000}k:c=65536,args=-ctk+q8_0+-ctv+q8_0,tokens={n},n=64" for n in Q8_LADDER]
            else:
                specs = {"ablate": ABLATE, "mvk": ["metal", "mvk:bin=mvk"]}.get(mode) or args[3:]
            run_variants(out, save_as, model_key, specs)
        if POWERMETRICS:
            powermetrics()
        run.save(save_as, out)
    finally:
        FREQ.proc.terminate()


if __name__ == "__main__":
    main()
