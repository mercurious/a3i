#!/usr/bin/env python3
"""a3i lab driver: measures what a background inference load does to the desktop.

    run.py synthetic              GPU scheduler physics (vkprobe load vs desktop stand-ins)
    run.py vsync                  phase-locked load: sweep window position inside the refresh
    run.py gaps                   free-running load: sweep job length x idle gap between jobs
    run.py clients                same load, 0/2/6 extra vsynced render clients on screen
    run.py infer <small|mid> [config ...]
    run.py ollama <model>         status quo (CPU-only Ollama)
    run.py round                  the workgroups the GPU runs at a time, by local size and shared memory

Every phase runs three stand-ins for the desktop alongside the load:
  es2gears_wayland - a real vsynced Wayland client; FPS through KWin (the headline metric)
  vkprobe  - 120 Hz tiny *compute* job on a default-priority queue
  cpuprobe - 120 Hz UI-thread stand-in (wake latency, 2 ms CPU quantum, 16 MiB memcpy)

`round` runs no stand-in: `vkprobe round` with round.comp built at each of ROUND_CASES, one dispatch
a submission. A plateau is a run of dispatch sizes that took the same time within 8%.

Results land in results/<name>.json.
"""
import contextlib
import functools
import hashlib
import json
import os
import pathlib
import re
import select
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

import activity
import progress

LAB = pathlib.Path(__file__).resolve().parent
RES = LAB / "results"
HZ = 120
QUANTUM_LOOPS = 1010000  # `cpuprobe calib 2` on an idle Firestorm core
LLAMA_DIR = pathlib.Path.home() / ".unsloth/llama.cpp"
LLAMA_SERVER = LLAMA_DIR / "build/bin/llama-server"
PORT = 18733
MODELS = {
    "small": pathlib.Path.home() / "models/gemma-4-E4B_q4_0-it.gguf",
    "mid": pathlib.Path.home() / "models/Inkling-2-Mini-GGUF/Inkling-2-Mini-UD-Q4_K_XL.gguf",
}
PROBE_ENV = dict(os.environ, VKPROBE_SPV=str(LAB / "burn.spv"))

# name -> (gpu, nodes_per_submit, ubatch, wrapper argv, extra env)
SERIAL = {"GGML_VK_SERIALIZE_SUBMISSIONS": "1"}  # wait for each submit before sending the next
CONFIGS = {
    "cpu8": (False, None, None, [], {}),
    "cpu8-schedidle": (False, None, None, ["chrt", "-i", "0"], {}),
    "vk-default": (True, None, None, [], {}),
    "vk-n10": (True, 10, None, [], {}),
    "vk-n1": (True, 1, None, [], {}),
    "vk-ub256": (True, None, 256, [], {}),
    "vk-n4-ub256": (True, 4, 256, [], {}),
    "vk-n1-ub128": (True, 1, 128, [], {}),
    "vk-n1-ub32": (True, 1, 32, [], {}),
    "vk-serial": (True, None, None, [], SERIAL),
    "vk-n10-serial": (True, 10, None, [], SERIAL),
    "vk-n1-serial": (True, 1, None, [], SERIAL),
    "vk-n1-ub128-serial": (True, 1, 128, [], SERIAL),
    "vk-n1-ub32-serial": (True, 1, 32, [], SERIAL),
}
# Prefill prompt size in characters (~4 chars/token). CPU prefill of the mid model is slow.
PROMPT_CHARS = {("small", True): 12000, ("small", False): 12000, ("mid", True): 12000, ("mid", False): 4000}
DECODE_TOKENS = {"small": 320, "mid": 128}


def psi():
    out = {}
    for res in ("cpu", "memory", "io"):
        for line in pathlib.Path(f"/proc/pressure/{res}").read_text().splitlines():
            kind = line.split()[0]
            out[f"{res}_{kind}"] = int(line.rsplit("total=", 1)[1])
    return out


@functools.cache
def gears_guard():
    # Never put a lab hook in the session environment or another GPU client.
    directory = tempfile.TemporaryDirectory(prefix="a3i-gears-")
    path = pathlib.Path(directory.name) / "gears-stop.so"
    subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", path,
                    LAB / "gears-stop.c", "-lEGL", "-ldl"], check=True)
    return directory, str(path)


def start_gears():
    _, path = gears_guard()
    proc = subprocess.Popen(["es2gears_wayland"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            env=dict(os.environ, LD_PRELOAD=path), start_new_session=True, text=True)
    # EGLUT prints its version and shader diagnostics before the first swap.
    # Use the fd until ready: a buffered readline may consume the marker too.
    deadline = time.monotonic() + 10
    startup = bytearray()
    while select.select([proc.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
        chunk = os.read(proc.stdout.fileno(), 4096)
        if not chunk:
            break
        startup.extend(chunk)
        if b"a3i: gears stop armed\n" in startup:
            return proc
    proc.terminate()
    proc.wait(timeout=10)
    raise RuntimeError(f"es2gears did not arm the EGL drain: {startup[:200]!r}")


def stop_frames(proc):
    start = time.monotonic()
    proc.terminate()
    status = proc.wait(timeout=10)
    print(f"frames: stop {start:.6f} exit {time.monotonic():.6f} status {status}", flush=True)
    if status and not (sys.platform == "darwin" and status == -signal.SIGTERM):
        raise RuntimeError(f"frame counter exit {status}")


class Gears:
    """One es2gears_wayland for the whole run. It reports FPS roughly every 5 s; windows
    are attributed to a phase when at least 80% of the window lies inside it."""

    def __init__(self):
        self.proc = start_gears()
        self.windows = []  # (end time, seconds, fps)
        threading.Thread(target=self._read, daemon=True).start()
        time.sleep(2)

    def _read(self):
        for line in self.proc.stdout:
            m = re.search(r"frames in ([\d.]+) seconds = ([\d.]+) FPS", line)
            if m:
                self.windows.append((time.monotonic(), float(m[1]), float(m[2])))
                progress.event("fps", seconds=float(m[1]), fps=float(m[2]))

    def within(self, t0, t1):
        out = []
        for end, secs, fps in list(self.windows):
            overlap = min(end, t1) - max(end - secs, t0)
            if secs > 0 and overlap / secs >= 0.8:
                out.append(fps)
        return out


GEARS = None


class GpuStats:
    """The asahi driver's gpu_stats file: what the GPU's firmware reports of its power controller, as
    `key value` lines (a kernel with it: 7.3.4-dpalt7, ~/asahi-max-kbuild series 0009; DOSSIER.md
    section 4.121). Running totals of the time powered off and in each performance state, so two
    readings give the shares between them as macos/gpufreq gives them, and the firmware's filtered power.
    The firmware says nothing while the GPU is off: its power then counts as 0."""

    MHZ = None  # {state: MHz}, the devicetree's table

    @classmethod
    def open(cls):
        """A reader, or None on a kernel without the file."""
        path = next(iter(sorted(pathlib.Path("/sys/class/drm").glob("card*/device/gpu_stats"))), None)
        if path is None:
            return None
        if cls.MHZ is None:
            opps = sorted(pathlib.Path("/sys/firmware/devicetree/base/opp-table-gpu").glob("opp*/opp-hz"))
            cls.MHZ = {state: int.from_bytes(p.read_bytes(), "big") / 1e6 for state, p in enumerate(opps) if state}
        self = cls()
        self.path = path
        return self

    def read(self):
        return {key: int(value) for key, value in (line.split() for line in self.path.read_text().splitlines())}

    @classmethod
    def between(cls, readings):
        """Over readings in order of time: the share of the time the GPU was off, the share at each clock,
        the mean clock while it was on, its power and its hottest sensor, in metal.GpuFreq.within's shape."""
        first, last = readings[0], readings[-1]
        ns = {state: last.get(f"time_in_state_{state}_ns", 0) - first.get(f"time_in_state_{state}_ns", 0)
              for state in (0, *cls.MHZ)}
        total = sum(ns.values())
        if total <= 0:  # no report between them: off throughout
            return {"off": 1.0, "mhz_share": {f"{mhz:g}": 0.0 for mhz in cls.MHZ.values()}, "mean_mhz_on": None,
                    "gpu_w": 0.0, "seconds": 0.0}
        on = total - ns[0]
        watts = [b["power_mw"] / 1e3 if b["messages"] != a["messages"] else 0.0 for a, b in zip(readings, readings[1:])]
        return {"off": round(ns[0] / total, 4),
                "mhz_share": {f"{mhz:g}": round(ns[state] / total, 4) for state, mhz in cls.MHZ.items()},
                "mean_mhz_on": round(sum(mhz * ns[state] for state, mhz in cls.MHZ.items()) / on, 1) if on > 0 else None,
                "gpu_w": round(sum(watts) / len(watts), 2),
                "die_c": max(r["temp_mc"] for r in readings) / 1e3, "seconds": round(total / 1e9, 2)}


class Power:
    """macsmc_hwmon's power readings for the whole run, sampled every 250 ms; the SMC renews them about
    once a second. What the machine draws tells the GPU's clock where it cannot be read: under macOS
    the GPU alone takes 17-37 W at 1,296 MHz and 1-5 W at 388.8-650 MHz (DOSSIER.md section 4.20).
    Beside them the fans (rpm), the SMC's temperatures (degrees C) and the panel's
    backlight (% of its maximum): the heat the machine is in and a draw that is not the SoC's, neither
    of which the rows to 12-17 recorded (DOSSIER.md section 4.49). On a kernel with gpu_stats the GPU's
    own clock and power go with them (GpuStats): "gpu" in what within() gives, and the console's GPU card."""

    def __init__(self, period=0.25):
        name = next((p for p in pathlib.Path("/sys/class/hwmon").glob("hwmon*/name")
                     if p.read_text().strip() == "macsmc_hwmon"), None)
        if name is None:
            raise RuntimeError("no macsmc_hwmon under /sys/class/hwmon")
        self.inputs = {}  # label -> (input file, divisor)
        for kind, label, scale in (("power", "{}", 1e6), ("fan", "{} rpm", 1), ("temp", "{} C", 1e3)):
            for p in sorted(name.parent.glob(f"{kind}*_label")):
                self.inputs[label.format(p.read_text().strip())] = (p.with_name(p.name.replace("_label", "_input")), scale)
        for bl in sorted(pathlib.Path("/sys/class/backlight").glob("*/brightness")):
            self.inputs[f"Backlight {bl.parent.name} %"] = (bl, int((bl.parent / "max_brightness").read_text()) / 100)
        self.samples = []  # (time, {label: value})
        self.gpu = GpuStats.open()
        self.gpu_samples = []  # (time, a reading of gpu_stats)
        threading.Thread(target=self._read, args=(period,), daemon=True).start()

    def _read(self, period):
        shown = 0.0
        told = 0  # the reading of gpu_stats the last "gpu" event ended on
        while True:
            try:
                if self.gpu:
                    self.gpu_samples.append((time.monotonic(), self.gpu.read()))
                watts = {label: int(p.read_text()) / scale for label, (p, scale) in self.inputs.items()}
                self.samples.append((time.monotonic(), watts))
                if time.monotonic() - shown >= 1:  # the SMC renews them about once a second
                    shown = time.monotonic()
                    progress.event("power", **watts)
                    told = self.tell_gpu(told)
            except (OSError, ValueError):  # a read the SMC did not answer
                pass
            time.sleep(period)

    def tell_gpu(self, told):
        """The console's `gpu` event over the readings since index `told`; the index it ended on."""
        if len(self.gpu_samples) - told <= 1:
            return told
        g = GpuStats.between([g for _, g in self.gpu_samples[told:]])
        progress.event("gpu", seconds=g["seconds"], gpu_w=g["gpu_w"], off=g["off"], mhz=g["mean_mhz_on"])
        return len(self.gpu_samples) - 1

    def within(self, t0, t1):
        """Mean watts of each reading over the samples taken inside the span."""
        inside = [watts for t, watts in list(self.samples) if t0 <= t <= t1]
        if not inside:
            return {}
        gpu = [g for t, g in list(self.gpu_samples) if t0 <= t <= t1]
        return {**{label: round(sum(w[label] for w in inside) / len(inside), 2) for label in self.inputs},
                **({"gpu": GpuStats.between(gpu)} if len(gpu) > 1 else {}), "samples": len(inside)}


POWER = None


class Probes:
    """Desktop stand-ins; start before a load phase, stop() returns their stats."""

    def __init__(self):
        self.t0 = time.monotonic()
        self.psi0 = psi()
        self.vk = subprocess.Popen(
            [LAB / "vkprobe", "probe", str(HZ)], stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=PROBE_ENV, text=True)
        self.cpu = subprocess.Popen(
            [LAB / "cpuprobe", "run", str(HZ), str(QUANTUM_LOOPS)],
            stdout=subprocess.PIPE, text=True)

    def stop(self):
        t1 = time.monotonic()
        elapsed = t1 - self.t0
        psi1 = psi()
        for p in (self.vk, self.cpu):
            p.send_signal(signal.SIGINT)
        return {
            "elapsed_s": round(elapsed, 2),
            "span": [self.t0, t1],
            "gpu_probe": json.loads(self.vk.communicate()[0]),
            "cpu_probe": json.loads(self.cpu.communicate()[0]),
            # share of wall time in which at least one task was stalled on the resource
            "psi": {k: round((psi1[k] - self.psi0[k]) / (elapsed * 1e6), 4) for k in psi1},
        }


def settle(result):
    """Call >=1.5 s after the phase ended so the last es2gears window has been reported."""
    time.sleep(1.5)
    result["gears_fps_windows"] = GEARS.within(*result.pop("span"))
    return result


def save(name, data):
    RES.mkdir(exist_ok=True)
    (RES / f"{name}.json").write_text(json.dumps(data, indent=1))


# ---------------------------------------------------------------- conditions

def kernel_log():
    """This boot's kernel log, in lower case."""
    log = subprocess.run(["journalctl", "-k", "-b", "--no-pager", "-o", "cat"], capture_output=True, text=True).stdout
    return log.lower().splitlines()


def boot_state():
    """How old this boot is and what it has been through: seconds since it began (/proc/uptime's clock),
    those of them spent suspended, the suspends, and the GPU halts the driver has counted. `uptime` and
    `who -b` are not the instrument: they count from the clock the machine booted with, which was 42 days
    behind on 2026-12-16 until the network set it (DOSSIER.md section 4.48)."""
    log = kernel_log()
    halts = [int(m[1]) for m in (re.search(r"halt count: (\d+)", line) for line in log if "asahi" in line) if m]
    boot = time.clock_gettime(time.CLOCK_BOOTTIME)
    return {"boot_s": round(boot), "suspended_s": round(boot - time.monotonic()),
            "suspends": sum("pm: suspend entry" in line for line in log), "gpu_halts": max(halts, default=0),
            "oom_kills": sum("out of memory: killed process" in line for line in log)}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            h.update(chunk)
    return h.hexdigest()


def mapped(pid, names=("libggml-vulkan", "libvulkan_asahi")):
    """{path: sha256} of the libraries a running process has loaded whose file names begin with `names`:
    the Vulkan backend and the Honeykrisp driver a server really runs, whatever its version string or the
    package database say. None for a file replaced on disk since it was loaded."""
    out = {}
    for line in pathlib.Path(f"/proc/{pid}/maps").read_text().splitlines():
        path = line.split(None, 5)[5:]  # anonymous memory has none
        if path and path[0] not in out and pathlib.PurePath(path[0]).name.startswith(names):
            out[path[0]] = sha256(path[0]) if os.path.isfile(path[0]) else None
    return out


def driver(icd=None):
    """What `vulkaninfo --summary` says of the first Vulkan device, or of the one behind the ICD file
    given: {"driverName": "Honeykrisp", "driverInfo": "Mesa 26.3.2", ...}. Empty if it could not say."""
    env = dict(os.environ, VK_DRIVER_FILES=str(icd)) if icd else None
    try:
        text = subprocess.run(["vulkaninfo", "--summary"], capture_output=True, text=True, env=env, timeout=60).stdout
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return driver_fields(text)


def driver_fields(text):
    """First device, for both the summary and discovery's full Vulkan properties."""
    out = {}
    for line in text.splitlines():
        key, eq, value = line.partition("=")
        if eq and key.strip() in ("deviceName", "driverName", "driverInfo", "driverVersion"):
            if key.strip() in out:  # the next device
                break
            out[key.strip()] = value.strip()
    return out


# ---------------------------------------------------------------- synthetic

def vk_load(args, seconds):
    p = subprocess.Popen([LAB / "vkprobe", "load", *map(str, args)], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, env=PROBE_ENV, text=True)
    time.sleep(seconds)
    p.send_signal(signal.SIGINT)
    return json.loads(p.communicate()[0])


GROUPS = 4096


def calibrate():
    """Per-dispatch cost is linear in iters; fit through two uncontended points."""
    lo, hi = 1000, 8000
    m_lo = vk_load([lo, GROUPS, 1, 1, "medium"], 3)["p50_ms"]
    m_hi = vk_load([hi, GROUPS, 1, 1, "medium"], 3)["p50_ms"]
    per_iter = (m_hi - m_lo) / (hi - lo)
    fixed = m_lo - per_iter * lo
    print(f"calibration: {per_iter * 1e3:.3f} us/iter, fixed {fixed:.3f} ms", flush=True)
    return {"us_per_iter": per_iter * 1e3, "fixed_ms": fixed, "groups": GROUPS}, \
        lambda ms: max(1, round((ms - fixed) / per_iter))


def measure(load_argv, seconds=16.0, extra=None):
    """Runs the desktop stand-ins for `seconds` against one vkprobe load (or none).
    `extra(t0, t1)` may return more keys for the result, given the measured span."""
    load = None
    if load_argv:
        load = subprocess.Popen([LAB / "vkprobe", *map(str, load_argv)], stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=PROBE_ENV, text=True)
        time.sleep(2.0)
    probes = Probes()
    time.sleep(seconds)
    r = probes.stop()
    span = tuple(r["span"])
    if load:
        load.send_signal(signal.SIGINT)
        stdout, stderr = load.communicate()
        r["load"] = json.loads(stdout)
        m = re.search(r"own window presented at ([\d.]+) fps", stderr)
        if m:
            r["load"]["own_window_fps"] = float(m[1])
    settle(r)
    if extra:
        r.update(extra(*span))
    g, l = r["gpu_probe"], r.get("load", {})
    r["compute_duty"] = round(l.get("rate_hz", 0) * l.get("p50_ms", 0) / 1e3, 3)
    return r, (f"gears {r['gears_fps_windows']!s:28s} compute-probe p50 {g['p50_ms']:6.2f} p99 {g['p99_ms']:6.2f} "
               f"rate {g['rate_hz']:6.1f}Hz | load {l.get('p50_ms', '-')}ms @ {l.get('rate_hz', '-')}/s "
               f"duty {r['compute_duty']}")


# (local size, floats of shared memory a workgroup, rows of the dispatch)
ROUND_CASES = [(16, 0, 1), (32, 0, 1), (64, 0, 1), (128, 0, 1), (256, 0, 1),
               (128, 512, 1), (128, 2048, 1), (128, 3072, 1), (128, 4096, 1), (128, 6144, 1), (128, 12288, 1),
               (128, 6144, 3), (128, 6144, 8), (128, 6144, 24)]


def rounds(iters=50000, max_groups=272):
    out = {"iters": iters, "cases": {}}
    with tempfile.TemporaryDirectory() as tmp:
        for local, shared, rows in ROUND_CASES:
            spv = f"{tmp}/round.spv"
            defines = [f"-DLOCAL={local}"] + ([f"-DSHARED={shared}"] if shared else [])
            subprocess.run(["glslc", *defines, LAB / "round.comp", "-o", spv], check=True)
            r = json.loads(subprocess.run([LAB / "vkprobe", "round", str(iters), str(max_groups // rows), str(rows)],
                                          check=True, capture_output=True, text=True,
                                          env=dict(os.environ, VKPROBE_SPV=spv)).stdout)
            plateaus = []  # [first size, last size, ms of the first]
            for size, ms in r["ms"].items():
                if plateaus and abs(ms - plateaus[-1][2]) <= 0.08 * plateaus[-1][2]:
                    plateaus[-1][1] = int(size)
                else:
                    plateaus.append([int(size), int(size), ms])
            name = f"local{local}-shared{shared * 4 // 1024}k" + (f"-rows{rows}" if rows > 1 else "")
            out["cases"][name] = {"local_size": local, "shared_bytes": shared * 4, "rows": rows, "ms": r["ms"],
                                  "plateaus": plateaus}
            print(f"{name:22s} " + "  ".join(f"{a}-{b}: {ms:.2f}" for a, b, ms in plateaus[:10]), flush=True)
            save("round", out)


def vsync_sweep():
    cal, iters_for = calibrate()
    job = iters_for(0.5)
    period_us = 8333
    cases = [("idle", None), ("free-running", ["load", job, GROUPS, 1, 1, "medium", 0])]
    for window_us in (2000, 4000, 6000):
        cases += [(f"w{window_us // 1000}ms@{off // 1000}ms", ["vsync", job, GROUPS, off, window_us])
                  for off in range(0, period_us, 1000)]
        # Same duty without phase lock, as the control for this window size.
        cases += [(f"w{window_us // 1000}ms-unlocked",
                   ["load", job, GROUPS, 1, 1, "medium", round(390 * (period_us - window_us) / window_us)])]
    cases += [("idle-end", None)]
    out = {"calibration": cal, "job_ms_nominal": 0.5, "cases": {}}
    for label, argv in cases:
        out["cases"][label], line = measure(argv, 13.0)
        print(f"{label:18s} {line}", flush=True)
        save("vsync", out)


def gap_sweep():
    cal, iters_for = calibrate()
    cases = [("idle", None)]
    for ms in (0.5, 1, 2):
        cases += [(f"d{ms}ms+gap{gap}us", ["load", iters_for(ms), GROUPS, 1, 1, "medium", gap])
                  for gap in (150, 500, 1000, 2000, 4000)]
        cases += [(f"idle-after-d{ms}ms", None)]
    out = {"calibration": cal, "cases": {}}
    for label, argv in cases:
        out["cases"][label], line = measure(argv, 13.0)
        print(f"{label:20s} {line}", flush=True)
        save("gaps", out)


def client_sweep():
    """Does the damage depend on how many other clients are rendering each frame?"""
    cal, iters_for = calibrate()
    loads = {"idle": None,
             "d1ms+gap1000us": ["load", iters_for(1), GROUPS, 1, 1, "medium", 1000],
             "d2ms+gap500us": ["load", iters_for(2), GROUPS, 1, 1, "medium", 500]}
    out = {"calibration": cal, "cases": {}}
    for extra in (0, 2, 6, 0):
        with contextlib.ExitStack() as clients:
            for _ in range(extra):
                clients.callback(stop_frames, start_gears())
            time.sleep(2)
            for name, argv in loads.items():
                label = f"{name} +{extra} clients" + (" (repeat)" if f"{name} +{extra} clients" in out["cases"] else "")
                out["cases"][label], line = measure(argv, 13.0)
                print(f"{label:34s} {line}", flush=True)
                save("clients", out)
        time.sleep(1)


def synthetic():
    cal, iters_for = calibrate()
    groups = GROUPS

    # (label, target ms per dispatch, dispatches/submit, inflight, priority, sleep_us)
    cases = [("idle", None, 0, 0, None, 0)]
    cases += [(f"d{ms}ms", ms, 1, 1, "medium", 0) for ms in (0.5, 1, 2, 4, 8, 16)]
    cases += [(f"d{ms}ms-low", ms, 1, 1, "low", 0) for ms in (1, 2)]
    cases += [("d1ms-inflight4", 1, 1, 4, "medium", 0), ("d1ms-inflight4-low", 1, 1, 4, "low", 0)]
    cases += [("16x2ms-one-submit", 2, 16, 1, "medium", 0)]
    cases += [("d1ms-duty50", 1, 1, 1, "medium", 1000), ("d2ms-duty50", 2, 1, 1, "medium", 2000),
              ("d4ms-duty50", 4, 1, 1, "medium", 4000), ("d1ms-duty25", 1, 1, 1, "medium", 3000),
              ("d2ms-duty25", 2, 1, 1, "medium", 6000), ("d1ms-duty12", 1, 1, 1, "medium", 7000)]

    out = {"calibration": cal, "cases": {}}
    for label, ms, dispatches, inflight, prio, sleep_us in cases:
        argv = None if ms is None else ["load", iters_for(ms), groups, dispatches, inflight, prio, sleep_us]
        out["cases"][label], line = measure(argv)
        print(f"{label:22s} {line}", flush=True)
        save("synthetic", out)


# ---------------------------------------------------------------- inference

def http_json(url, payload=None, timeout=1800):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    asking = payload is not None and url.endswith(("/completion", "/chat/completions"))
    if asking:
        progress.asked(payload)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        reply = json.loads(r.read())
    if asking:
        progress.answered(reply)
    return reply


def prompt_text(chars):
    text = "".join(p.read_text(errors="ignore") for p in sorted(LLAMA_DIR.glob("*.md")))
    text += "".join(p.read_text(errors="ignore") for p in sorted((LLAMA_DIR / "docs").rglob("*.md")))
    assert len(text) >= chars, f"prompt corpus too small: {len(text)}"
    return text[:chars]


def cpu_seconds(pid):
    f = pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    return (int(f[11]) + int(f[12])) / os.sysconf("SC_CLK_TCK")


def rss_gb(pid):
    for line in pathlib.Path(f"/proc/{pid}/status").read_text().splitlines():
        if line.startswith("VmRSS"):
            return round(int(line.split()[1]) / 1048576, 2)


def infer(model_key, names):
    model = MODELS[model_key]
    out_name = f"infer-{model_key}"
    path = RES / f"{out_name}.json"
    out = json.loads(path.read_text()) if path.exists() else {}
    for name in names:
        gpu, nodes, ubatch, wrap, extra_env = CONFIGS[name]
        chars = PROMPT_CHARS[(model_key, gpu)]
        argv = [*wrap, str(LLAMA_SERVER), "-m", str(model), "-c", "8192", "--parallel", "1",
                "--host", "127.0.0.1", "--port", str(PORT), "--flash-attn", "on", "--fit", "off"]
        argv += ["-ngl", "-1"] if gpu else ["--device", "none", "-ngl", "0", "-t", "8"]
        if ubatch:
            argv += ["-ub", str(ubatch)]
        env = dict(os.environ, **extra_env)
        if nodes:
            env["GGML_VK_MAX_NODES_PER_SUBMIT"] = str(nodes)
        log = open(RES / f"{out_name}-{name}.log", "w")
        r = {"argv": argv[len(wrap):], "wrap": wrap, "nodes_per_submit": nodes, "ubatch": ubatch,
             "env": extra_env, "prompt_chars": chars}

        probes = Probes()
        # A wrapper (chrt) exec()s llama-server, so srv.pid is the server either way.
        srv = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, env=env)
        try:
            with activity.follow(log.name):
                deadline = time.monotonic() + 600
                while True:
                    try:
                        if http_json(f"http://127.0.0.1:{PORT}/health", timeout=2).get("status") == "ok":
                            break
                    except (urllib.error.URLError, OSError, ValueError):
                        pass
                    if srv.poll() is not None:
                        raise RuntimeError(f"llama-server exited {srv.returncode}; see {log.name}")
                    if time.monotonic() > deadline:
                        raise RuntimeError("llama-server load timeout")
                    time.sleep(0.25)
                r["load"] = settle(probes.stop())

                phases = {
                    "prefill": {"prompt": prompt_text(chars), "n_predict": 1},
                    "decode": {"prompt": "Write a long story about a lighthouse keeper.\n\n",
                               "n_predict": DECODE_TOKENS[model_key], "ignore_eos": True},
                }
                for phase, body in phases.items():
                    probes = Probes()
                    c0, t0 = cpu_seconds(srv.pid), time.monotonic()
                    resp = http_json(f"http://127.0.0.1:{PORT}/completion", {**body, "cache_prompt": False})
                    wall = time.monotonic() - t0
                    r[phase] = probes.stop()
                    r[phase]["timings"] = resp["timings"]
                    r[phase]["server_cpu_cores"] = round((cpu_seconds(srv.pid) - c0) / wall, 2)
                    r[phase]["server_rss_gb"] = rss_gb(srv.pid)
                    settle(r[phase])
        except Exception as e:  # keep the matrix going; the failure is the result
            r["error"] = repr(e)
            if probes.vk.poll() is None:
                probes.stop()
        finally:
            srv.terminate()
            try:
                srv.wait(timeout=30)
            except subprocess.TimeoutExpired:
                srv.kill()
            log.close()
        out[name] = r
        save(out_name, out)
        summarize(name, r)
        time.sleep(3)


def summarize(name, r):
    if "error" in r:
        print(f"{name:18s} ERROR {r['error']}", flush=True)
        return
    for phase in ("load", "prefill", "decode"):
        p = r[phase]
        g, c = p["gpu_probe"], p["cpu_probe"]
        t = p.get("timings", {})
        speed = {"prefill": t.get("prompt_per_second"), "decode": t.get("predicted_per_second")}.get(phase)
        print(f"{name:18s} {phase:8s} {p['elapsed_s']:6.1f}s tok/s {speed if speed is None else round(speed, 1)!s:>6} "
              f"| gears {p['gears_fps_windows']!s:26s} "
              f"| compute-probe p50 {g['p50_ms']:6.2f} p99 {g['p99_ms']:7.2f} rate {g['rate_hz']:6.1f} "
              f"| wake p99 {c['wake']['p99_ms']:5.2f} q p50 {c['quantum']['p50_ms']:5.2f} p99 {c['quantum']['p99_ms']:5.2f} "
              f"mem p50 {c['memcpy']['p50_ms']:5.2f} p99 {c['memcpy']['p99_ms']:5.2f} "
              f"| cores {p.get('server_cpu_cores', '-')} rss {p.get('server_rss_gb', '-')}", flush=True)


# ---------------------------------------------------------------- ollama

def ollama(model):
    url = "http://127.0.0.1:11434/api/generate"
    opts = {"num_ctx": 8192}
    out = {}
    phases = {
        "load": {"prompt": "", "options": opts},
        "prefill": {"prompt": prompt_text(12000 if "12b" in model else 4000), "raw": True,
                    "options": {**opts, "num_predict": 1}},
        "decode": {"prompt": "Write a long story about a lighthouse keeper.\n\n", "raw": True,
                   "options": {**opts, "num_predict": 192}},
    }
    for phase, body in phases.items():
        probes = Probes()
        resp = http_json(url, {"model": model, "stream": False, **body})
        out[phase] = probes.stop()
        out[phase]["ollama"] = {k: v for k, v in resp.items() if k.endswith(("_count", "_duration"))}
        settle(out[phase])
        o = out[phase]["ollama"]
        rate = lambda n, d: round(o[n] / (o[d] / 1e9), 1) if o.get(n) and o.get(d) else None
        out[phase]["tok_s"] = {"prefill": rate("prompt_eval_count", "prompt_eval_duration"),
                               "decode": rate("eval_count", "eval_duration")}
        g, c = out[phase]["gpu_probe"], out[phase]["cpu_probe"]
        print(f"ollama {phase:8s} {out[phase]['elapsed_s']:6.1f}s tok/s {out[phase]['tok_s']} "
              f"n_prompt {o.get('prompt_eval_count')} | gears {out[phase]['gears_fps_windows']} "
              f"| compute-probe p99 {g['p99_ms']:.2f} rate {g['rate_hz']:.1f} "
              f"| wake p99 {c['wake']['p99_ms']:.2f} q p50 {c['quantum']['p50_ms']:.2f} p99 {c['quantum']['p99_ms']:.2f} "
              f"mem p50 {c['memcpy']['p50_ms']:.2f} p99 {c['memcpy']['p99_ms']:.2f} "
              f"| psi {out[phase]['psi']}", flush=True)
        save(f"ollama-{model.replace(':', '_')}", out)
    http_json(url, {"model": model, "prompt": "", "keep_alive": 0})


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("synthetic", "vsync", "gaps", "clients", "infer", "ollama", "round"):
        sys.exit(__doc__)
    if cmd == "round":
        rounds()
        sys.exit()
    GEARS = Gears()
    try:
        if cmd == "clients":
            client_sweep()
        elif cmd == "gaps":
            gap_sweep()
        elif cmd == "vsync":
            vsync_sweep()
        elif cmd == "synthetic":
            synthetic()
        elif cmd == "infer":
            infer(sys.argv[2], sys.argv[3:] or list(CONFIGS))
        else:
            ollama(sys.argv[2])
    finally:
        stop_frames(GEARS.proc)
