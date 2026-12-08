#!/usr/bin/env python3
"""Idle: what an idle desktop gains for the prompt, and how fast the first input gets the desktop back.

    idle.py budget [small|mid ...]    the prompt's speed under each setting an idle desktop could have
    idle.py yield [small|mid ...]     the change-over at an input, through a3i-governor

For a kernel with compute preemption on (DOSSIER.md section 4.9). One patched llama-server on a LOW
priority queue, the prompt of gate 1, one token generated.

`budget` measures speed alone, with no instrument running: pacing off, the 3 ms budget of a desktop in
use, and budgets of 8, 16 and 32 ms, each with VK_PACE_HEAVY_GRAPHS. Three rounds, the settings taking
turns. It also counts the paced submissions and takes the three longest stretches without a finished
one. Such a stretch is how long the backend can take to see a new budget; a graph without a heavy node
at the budget is not paced at all and is one stretch.

`yield` runs a3i-governor --idle-s 2, once with pacing off for an idle desktop and once with
--idle-budget-us 16000, on a clean desktop and beside a Chrome that auto-scrolls. Each prompt starts
with nobody at the desktop. Some seconds in, right after es2gears has reported a window, a virtual
mouse (/dev/uinput) moves one pixel and back, and again every second for 10 s. Then the desktop is left
alone until the prompt ends. Four prompts per setting and block. Per input:

    block ms          from the input to the budget in the control block
    first ms          from the input to the first paced submission that finished after that. With pacing
                      off that is when the backend took up pacing. With an idle budget it is the
                      submission that was running.
    run ms            from the input to the end of the unbroken run of submissions of 6 ms or more that
                      follows: the parts of a dispatch that was cut for the idle budget
    gears             es2gears: the 5 s window before the input and the two after it
    chrome            the page's own reports, one a second, from 3 s before the input to 10 s after

It needs write access to /dev/uinput, and the desktop to itself: any other input ends the idle spell.

Results land in results/idle-budget.json and results/idle-yield.json.
"""
import fcntl
import json
import mmap
import os
import statistics
import struct
import sys
import threading
import time

import gate0
import gate1
import gate2
import run

LOW = {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}
PACED_US = gate2.PATTERN[0]
BUDGETS_US = [8000, 16000, 32000]
ROUNDS = 3
IDLE_S = 2
IDLE_BUDGETS_US = [0, 16000]  # --idle-budget-us; 0 is pacing off
INPUTS = 4
FIRST_INPUT_S = 6             # into the first prompt, so that the es2gears window before the input lies in
                              # the prompt; 1 s later with each next prompt
ACTIVE_S = 10
LONG_US = 2 * PACED_US        # a submission this long was not cut for the budget of a desktop in use


def setting(budget_us):
    return f"{budget_us // 1000} ms" if budget_us else "off"


def prompt(model_key):
    return {"prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key]), "n_predict": 1, "cache_prompt": False}


def learn(body, budgets_us):
    """One prompt per budget: each cuts its own way, and the first requests learn what the parts cost."""
    for budget_us in budgets_us:
        gate1.pace_set(budget_us, 0, gate1.PACE_HEAVY_GRAPHS)
        run.http_json(f"{gate1.URL}/completion", body)


class Watch:
    """Follows the control block: each change of the budget and each finished paced submission."""

    def __init__(self):
        self.file = open(gate1.CTL, "r+b")
        self.block = mmap.mmap(self.file.fileno(), 0)
        self.budgets = []  # (time, budget_us)
        self.done = []     # (time, submissions finished since the last look, their wall time in us)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._poll, daemon=True)
        self.thread.start()

    def read(self):
        """budget_us, submits, busy_us"""
        v = struct.unpack_from("<IIIIQQ", self.block, 0)
        return v[0], v[4], v[5]

    def _poll(self):
        budget, submits, busy = self.read()
        while not self.stop.is_set():
            now, (b, s, _) = time.monotonic(), self.read()
            if b != budget:
                self.budgets.append((now, b))
                budget = b
            if s != submits:
                _, s, u = self.read()  # the backend adds to submits first and to busy_us right after
                self.done.append((now, s - submits, u - busy))
                submits, busy = s, u
            time.sleep(0.0001)

    def close(self):
        self.stop.set()
        self.thread.join()
        self.block.close()
        self.file.close()


class Mouse:
    """A virtual mouse, so that the compositor sees input."""
    UI_SET_EVBIT, UI_SET_KEYBIT, UI_SET_RELBIT = 0x40045564, 0x40045565, 0x40045566
    UI_DEV_SETUP, UI_DEV_CREATE, UI_DEV_DESTROY = 0x405C5503, 0x5501, 0x5502
    EV_SYN, EV_KEY, EV_REL, REL_X, REL_Y, BTN_LEFT = 0, 1, 2, 0, 1, 0x110

    def __init__(self):
        self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        for kind in (self.EV_KEY, self.EV_REL):
            fcntl.ioctl(self.fd, self.UI_SET_EVBIT, kind)
        fcntl.ioctl(self.fd, self.UI_SET_KEYBIT, self.BTN_LEFT)
        for axis in (self.REL_X, self.REL_Y):
            fcntl.ioctl(self.fd, self.UI_SET_RELBIT, axis)
        # struct uinput_setup: bus (USB), vendor, product, version, name, ff_effects_max
        fcntl.ioctl(self.fd, self.UI_DEV_SETUP, struct.pack("HHHH80sI", 3, 0x1234, 0x5678, 1, b"a3i idle.py", 0))
        fcntl.ioctl(self.fd, self.UI_DEV_CREATE)
        time.sleep(1.5)  # libinput has to pick it up

    def move(self):
        """One pixel right and back. Returns when it was sent."""
        t = time.monotonic()
        for dx in (1, -1):
            for kind, code, value in ((self.EV_REL, self.REL_X, dx), (self.EV_SYN, 0, 0)):
                os.write(self.fd, struct.pack("llHHi", 0, 0, kind, code, value))
        return t

    def close(self):
        fcntl.ioctl(self.fd, self.UI_DEV_DESTROY)
        os.close(self.fd)


# ---------------------------------------------------------------- budget

def budget(model_key, out):
    body = prompt(model_key)
    m = out["models"][model_key] = {}
    with gate1.server(model_key, "idle", LOW, paced=True):
        learn(body, [PACED_US, *BUDGETS_US])
        for _ in range(ROUNDS):
            for budget_us in (0, PACED_US, *BUDGETS_US):
                r = m.setdefault(setting(budget_us), {"tok_s": [], "submits": [], "mean_ms": [], "max_ms": [],
                                                      "longest_stretches_ms": [], "light_graphs": []})
                gate1.pace_set(budget_us, 0, gate1.PACE_HEAVY_GRAPHS if budget_us else 0)
                with open(gate1.CTL, "r+b") as f:  # zero max_us
                    f.seek(gate1.CTL_MAX_US)
                    f.write(bytes(8))
                before = gate1.pace_read()
                watch = Watch()
                t0 = time.monotonic()
                timings = run.http_json(f"{gate1.URL}/completion", body)["timings"]
                wall = time.monotonic() - t0
                watch.close()
                p = gate1.pace_delta(before, wall)
                times = [t for t, _, _ in watch.done]
                r["tok_s"].append(round(timings["prompt_per_second"], 2))
                r["submits"].append(p["submits"])
                r["mean_ms"].append(p["mean_ms"])
                r["max_ms"].append(p["max_ms"])
                stretches = sorted((b - a for a, b in zip(times, times[1:])), reverse=True)[:3]
                r["longest_stretches_ms"].append([round(s * 1e3, 1) for s in stretches])
                r["light_graphs"].append(gate1.pace_read()["light_graphs"] - before["light_graphs"])
                r["hist_ms"] = p["hist_ms"]  # of the last round
                run.save("idle-budget", out)
    print(f"\n== {model_key}", flush=True)
    off = statistics.median(m["off"]["tok_s"])
    for name, r in m.items():
        v = r["tok_s"]
        print(f"{name:6s} {statistics.median(v):6.1f} t/s ({min(v):.1f}-{max(v):.1f}) {statistics.median(v) / off:4.0%} of off"
              + (f" | {statistics.median(r['submits']):.0f} paced submissions, mean {statistics.median(r['mean_ms'])} ms, "
                 f"longest {max(r['max_ms'])} ms, longest stretches without one {max(r['longest_stretches_ms'])} ms"
                 if r["submits"][0] else "")
              + (f" | {max(r['light_graphs'])} graphs left unpaced" if max(r["light_graphs"]) else ""), flush=True)


# ---------------------------------------------------------------- yield

def one_input(body, mouse, idle_budget_us, delay):
    """One prompt through the governor, with input from `delay` seconds in for ACTIVE_S."""
    watch = Watch()
    try:
        deadline = time.monotonic() + 30
        while watch.read()[0] != idle_budget_us:
            if time.monotonic() > deadline:
                raise RuntimeError("the desktop did not go idle: is somebody at it?")
            time.sleep(0.05)
        result = {}
        request = threading.Thread(target=lambda: result.update(gate2.complete(gate2.GOVERNOR_PORT, body, False)[0]))
        t0 = time.monotonic()
        request.start()
        time.sleep(delay)
        seen = len(run.GEARS.windows)
        while len(run.GEARS.windows) == seen:
            time.sleep(0.001)
        t_in = mouse.move()
        for second in range(1, ACTIVE_S + 1):
            time.sleep(max(0.0, t_in + second - time.monotonic()))
            mouse.move()
        request.join()
        deadline = time.monotonic() + 10
        while len(run.GEARS.windows) < seen + 3 and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        watch.close()

    written = next(t for t, b in watch.budgets if t >= t_in and b == PACED_US)
    after = [(t, us / n) for t, n, us in watch.done if t >= written]
    run_end = None
    for t, us in after:
        if us < LONG_US:
            break
        run_end = t
    steady = [us for t, us in after if t_in + ACTIVE_S - 2 <= t < t_in + ACTIVE_S]
    gears = [fps for _, _, fps in run.GEARS.windows[seen:seen + 3]]
    out = {
        "input_at_s": round(t_in - t0, 2),
        # another input than the script's would show here: a budget written before the mouse moved
        "budgets_before_input": [[round(t - t0, 2), b] for t, b in watch.budgets if t0 <= t < t_in],
        "block_ms": round((written - t_in) * 1e3, 2),
        "first_ms": round((after[0][0] - t_in) * 1e3, 1),
        "first_took_ms": round(after[0][1] / 1e3, 1),
        "run_ms": round((run_end - t_in) * 1e3, 1) if run_end else None,
        "paced_mean_ms": round(statistics.mean(steady) / 1e3, 2) if steady else None,  # the last 2 s with input
        "gears_fps": {"before": gears[0], "0-5 s": gears[1], "5-10 s": gears[2]},
        "tok_s": round(result["prompt_per_second"], 2),
        "prompt_s": round(result["prompt_ms"] / 1e3, 1),
    }
    chrome = [[round(t - t_in, 1), round(int(q["frames"]) / float(q["ms"]) * 1e3, 1),
               round(100 * int(q["late"]) / max(int(q["frames"]), 1), 1)]
              for t, q in list(gate0.reports) if -3.5 < t - t_in < 10.5]
    if chrome:
        out["chrome_s_fps_late_pct"] = chrome
    return out


def show(name, block, r):
    g = r["gears_fps"]
    late = " ".join(f"{pct:.0f}" for s, _, pct in r.get("chrome_s_fps_late_pct", []))
    print(f"{name:6s} {block:6s} input at {r['input_at_s']:5.1f} s | block {r['block_ms']:.2f} ms | first {r['first_ms']:7.1f} ms"
          f" (took {r['first_took_ms']:.1f}) | run {r['run_ms']} ms | gears {g['before']:.0f} > {g['0-5 s']:.0f}, {g['5-10 s']:.0f}"
          f" | {r['tok_s']:.1f} t/s" + (f" | chrome late % by second: {late}" if late else "")
          + (" | OTHER INPUT" if r["budgets_before_input"] else ""), flush=True)


def yield_model(model_key, mouse, out):
    body = prompt(model_key)
    m = out["models"][model_key] = {}
    with gate1.server(model_key, "idle", LOW, paced=True):
        learn(body, [PACED_US, *filter(None, IDLE_BUDGETS_US)])
        for block, mode in (("clean", None), ("scroll", "scroll")):
            with gate1.desktop(mode):
                print(f"\n== {model_key} / {block}", flush=True)
                for idle_budget_us in IDLE_BUDGETS_US:
                    name = setting(idle_budget_us)
                    rows = m.setdefault(name, {}).setdefault(block, [])
                    with gate2.governor("idle-yield", IDLE_S, idle_budget_us):
                        for i in range(INPUTS):
                            rows.append(one_input(body, mouse, idle_budget_us, FIRST_INPUT_S + i))
                            show(name, block, rows[-1])
                            run.save("idle-yield", out)


def summary(out):
    print("\n== idle, the change-over", flush=True)
    for model_key, m in out["models"].items():
        for name, blocks in m.items():
            rows = [r for b in blocks.values() for r in b]
            first = [r["first_ms"] for r in rows]
            runs = [r["run_ms"] if r["run_ms"] is not None else r["first_ms"] for r in rows]
            print(f"{model_key:6s} {name:6s} first paced submission {statistics.median(first):7.1f} ms ({min(first):.1f}-{max(first):.1f})"
                  f" | long run over {statistics.median(runs):7.1f} ms ({min(runs):.1f}-{max(runs):.1f})"
                  f" | gears before {min(r['gears_fps']['before'] for r in rows):.0f}-{max(r['gears_fps']['before'] for r in rows):.0f},"
                  f" 0-5 s {min(r['gears_fps']['0-5 s'] for r in rows):.0f}-{max(r['gears_fps']['0-5 s'] for r in rows):.0f},"
                  f" 5-10 s {min(r['gears_fps']['5-10 s'] for r in rows):.0f}-{max(r['gears_fps']['5-10 s'] for r in rows):.0f}",
                  flush=True)


def main():
    mode, models = (sys.argv[1:2] or [""])[0], sys.argv[2:]
    if mode not in ("budget", "yield"):
        sys.exit(__doc__)
    save_as = f"idle-{mode}"
    out = {"prompt_chars": gate1.PROMPT_CHARS, "paced_us": PACED_US, "models": {}}
    out.update({"budgets_us": BUDGETS_US, "rounds": ROUNDS} if mode == "budget" else
               {"idle_s": IDLE_S, "idle_budgets_us": IDLE_BUDGETS_US, "inputs": INPUTS, "active_s": ACTIVE_S,
                "long_us": LONG_US})
    earlier = run.RES / f"{save_as}.json"
    if models and earlier.exists():
        out["models"] = json.loads(earlier.read_text())["models"]
    if mode == "budget":
        for model_key in models or ["small", "mid"]:
            budget(model_key, out)
        return
    gate0.serve()
    if not models:
        (run.RES / "idle-yield-governor.log").unlink(missing_ok=True)
    mouse = Mouse()
    try:
        for model_key in models or ["small", "mid"]:
            yield_model(model_key, mouse, out)
    finally:
        mouse.close()
    summary(out)
    run.save(save_as, out)


if __name__ == "__main__":
    main()
