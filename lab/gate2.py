#!/usr/bin/env python3
"""Gate 2, phase switching: does the governor give each phase of a request its own pacing?

    gate2.py [small|mid ...]

For a kernel with compute preemption on (DOSSIER.md section 4.9). One patched llama-server on a LOW
priority queue serves requests that carry a long prompt and a generation, as a client sends them. On a
clean desktop and beside a Chrome that auto-scrolls, each request runs four ways:

    off               straight to the server, pacing off: the generation speed to keep
    paced             straight to the server, 3 ms budget and no gap in both phases: the prompt's frame rate to keep
    governor          through a3i-governor (../governor), answer not streamed
    governor stream   the same, streamed

The phases of one request are split at the server's own prompt time. FPS is the worst es2gears window
of a phase.

Pass, for both governor rows of every block: the prompt holds >= 105 FPS at >= 90% of the paced row's
speed, and generation holds >= 110 FPS at >= 90% of the off row's speed.

Results land in results/gate2.json.
"""
import contextlib
import http.client
import json
import signal
import struct
import subprocess
import sys
import threading
import time

import gate0
import gate1
import run

GOVERNOR = run.LAB.parent / "governor/target/release/a3i-governor"
GOVERNOR_PORT = 18735  # 18733 is llama-server, 18734 serves gate0/ to Chrome
PATTERN = (3000, 0, 0)
BARS = {"prefill": ("paced", 0.90, 105.0), "decode": ("off", 0.90, 110.0)}  # row to match, share of its speed, FPS


class BudgetTrace:
    """When the budget in the control block changed, sampled every 2 ms."""

    def __init__(self):
        self.changes = []  # (time, budget_us)
        self.done = threading.Event()
        threading.Thread(target=self._sample, daemon=True).start()

    def _sample(self):
        last = None
        while not self.done.wait(0.002):
            budget = struct.unpack("<I", gate1.CTL.read_bytes()[:4])[0]
            if budget != last:
                self.changes.append((time.monotonic(), budget))
                last = budget

    def stop(self, t0):
        self.done.set()
        return [(round(t - t0, 3), budget) for t, budget in self.changes]


@contextlib.contextmanager
def governor():
    log = open(run.RES / "gate2-governor.log", "a")
    proc = subprocess.Popen([str(GOVERNOR), "--ctl", str(gate1.CTL), "--listen", f"127.0.0.1:{GOVERNOR_PORT}",
                             "--upstream", gate1.URL, "--budget-us", str(PATTERN[0]), "--gap-us", str(PATTERN[1]), "-v"],
                            stderr=log)
    try:
        time.sleep(0.5)
        if proc.poll() is not None:
            raise RuntimeError(f"a3i-governor exited {proc.returncode}; see {log.name}")
        yield
    finally:
        proc.send_signal(signal.SIGTERM)  # it puts the control block back as it found it
        proc.wait(timeout=10)
        log.close()


def complete(port, body, stream):
    """One /completion. Returns the timings and when the first byte of the answer's body arrived."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1800)
    conn.request("POST", "/completion", json.dumps({**body, "stream": stream}), {"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = resp.read1(1)
    first = time.monotonic()
    data += resp.read()
    conn.close()
    if resp.status != 200:
        raise RuntimeError(f"/completion answered {resp.status}: {data[:200]!r}")
    text = data.decode()
    return json.loads(text.strip().rsplit("data: ", 1)[-1] if stream else text)["timings"], first


def request(model_key, srv, port, pattern, stream):
    """`pattern` is written to the control block first; None leaves the block to the governor."""
    body = {"prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key]), "n_predict": gate1.DECODE_TOKENS[model_key],
            "ignore_eos": True, "cache_prompt": False}
    if pattern is not None:
        gate1.pace_set(*pattern)
    trace = BudgetTrace()
    probes = run.Probes()
    c0, t0 = run.cpu_seconds(srv.pid), time.monotonic()
    timings, first = complete(port, body, stream)
    t1 = time.monotonic()
    out = probes.stop()
    del out["span"]
    split = t0 + timings["prompt_ms"] / 1e3
    out["server_cpu_cores"] = round((run.cpu_seconds(srv.pid) - c0) / (t1 - t0), 2)
    out["first_body_byte_s"] = round(first - t0, 3)
    out["budget_changes"] = trace.stop(t0)
    off = [t for t, budget in out["budget_changes"] if budget == 0 and t > 0.05]
    if pattern is None:
        out["pacing_off_after_prompt_ms"] = round((off[0] - timings["prompt_ms"] / 1e3) * 1e3, 1) if off else None
    out["timings"] = timings
    time.sleep(1.5)  # the last es2gears window
    for phase, speed, span in (("prefill", "prompt_per_second", (t0, split)), ("decode", "predicted_per_second", (split, t1))):
        out[phase] = {"tok_s": round(timings[speed], 2), "seconds": round(span[1] - span[0], 2),
                      "gears_fps_windows": run.GEARS.within(*span), **gate0.window_stats(*span)}
    return out


def show(name, r, block):
    for phase in ("prefill", "decode"):
        p, c = r[phase], r[phase].get("chrome")
        match, _, _ = BARS[phase]
        share = f"{p['tok_s'] / block[match][phase]['tok_s']:4.0%} of {match}" if match in block and name != match else ""
        print(f"{name:16s} {phase:8s} {p['tok_s']:7.1f} t/s {share:13s} | gears {p['gears_fps_windows']!s:40s}"
              + (f" | chrome {c['fps']} fps late {c['late_pct']}%" if c else "")
              + (f" | pacing off {r['pacing_off_after_prompt_ms']} ms after the prompt"
                 if phase == "decode" and "pacing_off_after_prompt_ms" in r else ""), flush=True)


def run_model(model_key, out):
    m = out["models"].setdefault(model_key, {})
    with gate1.server(model_key, "gate2", {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}, paced=True) as srv:
        # The first paced request after a load learns the costs of each node (section 4.8).
        gate1.pace_set(*PATTERN)
        run.http_json(f"{gate1.URL}/completion", {"prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key]),
                                                  "n_predict": 1, "cache_prompt": False})
        for block, mode in (("clean", None), ("scroll", "scroll")):
            b = m.setdefault(block, {})
            with gate1.desktop(mode):
                print(f"\n== {model_key} / {block}", flush=True)
                for name, pattern in (("off", (0, 0, 0)), ("paced", PATTERN)):
                    b[name] = request(model_key, srv, run.PORT, pattern, False)
                    show(name, b[name], b)
                    run.save("gate2", out)
                with governor():
                    for name, stream in (("governor", False), ("governor stream", True)):
                        b[name] = request(model_key, srv, GOVERNOR_PORT, None, stream)
                        show(name, b[name], b)
                        run.save("gate2", out)


def verdict(out):
    print("\n== gate 2, phase switching", flush=True)
    ok_all, table = True, {}
    for model_key, m in out["models"].items():
        for block, b in m.items():
            for name in ("governor", "governor stream"):
                for phase, (match, share_bar, fps_bar) in BARS.items():
                    p = b[name][phase]
                    share = p["tok_s"] / b[match][phase]["tok_s"]
                    fps = min(p["gears_fps_windows"], default=0.0)
                    ok = share >= share_bar and fps >= fps_bar
                    ok_all &= ok
                    table[f"{model_key}/{block}/{name}/{phase}"] = {"pass": ok, "share": round(share, 3), "of": match,
                                                                    "min_fps": fps}
                    print(f"{model_key:6s} {block:7s} {name:16s} {phase:8s} {'PASS' if ok else 'FAIL'} "
                          f"{share:.0%} of {match}, min FPS {fps:.0f}", flush=True)
    out["verdict"] = {"pass": ok_all, "bars": BARS, "cases": table}
    print(f"GATE 2 PHASE SWITCHING: {'PASS' if ok_all else 'FAIL'}", flush=True)


def main():
    args = sys.argv[1:]
    gate0.serve()
    out = {"pattern": PATTERN, "prompt_chars": gate1.PROMPT_CHARS, "decode_tokens": gate1.DECODE_TOKENS, "models": {}}
    earlier = run.RES / "gate2.json"
    if args and earlier.exists():
        out["models"] = json.loads(earlier.read_text())["models"]
    if not args:
        (run.RES / "gate2-governor.log").unlink(missing_ok=True)
    for model_key in args or ["small", "mid"]:
        out["models"].pop(model_key, None)
        run_model(model_key, out)
    verdict(out)
    run.save("gate2", out)


if __name__ == "__main__":
    main()
