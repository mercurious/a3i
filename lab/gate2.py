#!/usr/bin/env python3
"""Gate 2, phase switching: does each phase of a request get its own pacing?

    gate2.py [small|mid ...]          the governor
    gate2.py split [small|mid ...]    the governor against the server alone, set the same way

For a kernel with compute preemption on (DOSSIER.md section 4.9). One patched llama-server on a LOW
priority queue serves requests that carry a long prompt and a generation, as a client sends them. On a
clean desktop and beside a Chrome that auto-scrolls, each request runs four ways:

    off               straight to the server, pacing off: the generation speed to keep
    paced             straight to the server, 3 ms budget and no gap in both phases: the prompt's frame rate to keep
    governor          through a3i-governor (../governor), answer not streamed: it sets the same budget with
                      VK_PACE_HEAVY_GRAPHS, so the backend paces the graphs that have a heavy node and
                      leaves the others on the stock path
    governor stream   the same, streamed

`split` adds two:

    backend           straight to the server, with what the governor writes in the control block
    backend stream    the same, streamed

The phases of one request are split at the server's own prompt time. FPS is the worst es2gears window
of a phase.

Pass, for the governor and backend rows of every block: the prompt holds >= 105 FPS at >= 90% of the
paced row's speed, and generation holds >= 110 FPS at >= 90% of the off row's speed.

`split` then runs short prompts one after another for 20 s, each way but streamed. Their graphs have no
heavy node, so only the paced row paces them. No pass bar.

DOSSIER.md sections 4.10 and 4.11 were measured with an earlier governor, which switched pacing off
when the server's /slots showed a decoded token; "backend" was then the only row with the flag.
Section 4.12 is this governor's run.

`speed [small|mid ...]` measures speed alone, with no instrument running and nothing to pass: a quarter
of the prompt and half the generation, five times each way but streamed, the ways taking turns so that
drift falls on all of them alike.

Results land in results/gate2.json (gate2-split.json, gate2-speed.json).
"""
import contextlib
import http.client
import json
import os
from pathlib import Path
import signal
import statistics
import subprocess
import sys
import time

import gate0
import gate1
import gate2_policy
import progress
import run

GOVERNOR = Path(os.environ.get("BENCH_GOVERNOR", run.LAB.parent / "governor/target/release/a3i-governor")).resolve()
GOVERNOR_PORT = 18735  # 18733 is llama-server, 18734 serves gate0/ to Chrome
PATTERN = (3000, 0, 0)
# name, what is written to the control block first (None: the request goes through the governor), streamed
ROWS = [("off", (0, 0, 0), False), ("paced", PATTERN, False), ("governor", None, False), ("governor stream", None, True)]
BACKEND = (*PATTERN[:2], gate1.PACE_HEAVY_GRAPHS)
SPLIT_ROWS = [*ROWS[:3], ("backend", BACKEND, False), ROWS[3], ("backend stream", BACKEND, True)]
UNSTREAMED = [(name, pattern) for name, pattern, stream in SPLIT_ROWS if not stream]
# The longest prompts tried whose graphs have no heavy node at this budget; 64 tokens have one on both models.
SHORT_TOKENS = {"small": 48, "mid": 32}
SHORT_SECONDS = 20.0
SPEED_ROUNDS = 5
BARS = gate2_policy.bars(120)  # row to match, share of its speed, FPS


@contextlib.contextmanager
def governor(save_as, idle_s=0, idle_budget_us=0):
    """`idle_s` 0 switches idle detection off: nobody touches the desktop during a gate, and the governor
    would take that for idle."""
    log = open(run.RES / f"{save_as}-governor.log", "a")
    proc = subprocess.Popen([str(GOVERNOR), "--ctl", str(gate1.CTL), "--listen", f"127.0.0.1:{GOVERNOR_PORT}",
                             "--upstream", gate1.URL, "--budget-us", str(PATTERN[0]), "--gap-us", str(PATTERN[1]),
                             "--idle-s", str(idle_s), "--idle-budget-us", str(idle_budget_us)],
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


@contextlib.contextmanager
def route(pattern, save_as):
    """The port to send requests to: the server's, with `pattern` in the control block, or for None the
    governor's, which writes the block itself."""
    if pattern is None:
        with governor(save_as):
            yield GOVERNOR_PORT
    else:
        gate1.pace_set(*pattern)
        yield run.PORT


def complete(port, body, stream, *, request_id=None, autoload=True, exchange=None, return_reply=False):
    """One /completion. Optionally scope the HTTP exchange and keep the unstreamed reply."""
    progress.asked(body)
    headers = {"Content-Type": "application/json"}
    if request_id is not None:
        headers["X-A3I-Request"] = str(request_id)
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1800)
    path = "/completion" if autoload else "/completion?autoload=false"
    payload = json.dumps({**body, "stream": stream})
    with contextlib.closing(conn), exchange(conn) if exchange else contextlib.nullcontext():
        conn.request("POST", path, payload, headers)
        with conn.getresponse() as resp:
            data = resp.read1(1)
            first = time.monotonic()
            if stream and resp.status == 200:  # the answer to progress.py as it comes
                pieces = progress.Stream()
                pieces.feed(data)
                while chunk := resp.read1(65536):
                    data += chunk
                    pieces.feed(chunk)
            else:
                data += resp.read()
    if resp.status != 200:
        detail = "" if exchange else f": {data[:200]!r}"
        raise RuntimeError(f"/completion answered {resp.status}{detail}")
    text = data.decode()
    if stream:
        return json.loads(text.strip().rsplit("data: ", 1)[-1])["timings"], first
    reply = json.loads(text)
    progress.answered(reply)
    return (reply if return_reply else reply["timings"]), first


def pace_counts(before):
    after = gate1.pace_read()
    return {key: after[key] - before[key] for key in ("light_graphs", "submits")}


def request(model_key, srv, port, stream):
    body = {"prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key]), "n_predict": gate1.DECODE_TOKENS[model_key],
            "ignore_eos": True, "cache_prompt": False}
    before = gate1.pace_read()
    probes = run.Probes()
    c0, t0 = run.cpu_seconds(srv.pid), time.monotonic()
    timings, first = complete(port, body, stream)
    t1 = time.monotonic()
    out = probes.stop()
    del out["span"]
    out["pace"] = pace_counts(before)
    split = t0 + timings["prompt_ms"] / 1e3
    out["server_cpu_cores"] = round((run.cpu_seconds(srv.pid) - c0) / (t1 - t0), 2)
    out["first_body_byte_s"] = round(first - t0, 3)
    out["timings"] = timings
    time.sleep(1.5)  # the last es2gears window
    for phase, speed, span in (("prefill", "prompt_per_second", (t0, split)), ("decode", "predicted_per_second", (split, t1))):
        out[phase] = {"tok_s": round(timings[speed], 2), "seconds": round(span[1] - span[0], 2),
                      "gears_fps_windows": run.GEARS.within(*span), **gate0.window_stats(*span)}
    return out


def short_tokens(model_key):
    return run.http_json(f"{gate1.URL}/tokenize", {"content": run.prompt_text(4000)})["tokens"][:SHORT_TOKENS[model_key]]


def short_prompts(model_key, port):
    """Prompts of SHORT_TOKENS, one after another for SHORT_SECONDS; one token is generated."""
    body = {"prompt": short_tokens(model_key), "n_predict": 1, "cache_prompt": False}
    before = gate1.pace_read()
    probes = run.Probes()
    t0, requests, tokens, ms = time.monotonic(), 0, 0, 0.0
    while time.monotonic() - t0 < SHORT_SECONDS:
        timings, _ = complete(port, body, False)
        requests += 1
        tokens += timings["prompt_n"]
        ms += timings["prompt_ms"]
    t1 = time.monotonic()
    out = probes.stop()
    del out["span"]
    out.update(requests=requests, tok_s=round(tokens / ms * 1e3, 2), prompt_ms=round(ms / requests, 1),
               pace=pace_counts(before))
    time.sleep(1.5)  # the last es2gears window
    out.update(gears_fps_windows=run.GEARS.within(t0, t1), **gate0.window_stats(t0, t1))
    return out


def show(name, r, block):
    for phase in ("prefill", "decode"):
        p, c = r[phase], r[phase].get("chrome")
        match, _, _ = BARS[phase]
        share = f"{p['tok_s'] / block[match][phase]['tok_s']:4.0%} of {match}" if match in block and name != match else ""
        print(f"{name:16s} {phase:8s} {p['tok_s']:7.1f} t/s {share:13s} | gears {p['gears_fps_windows']!s:40s}"
              + (f" | chrome {c['fps']} fps late {c['late_pct']}%" if c else "")
              + (f" | {r['pace']['light_graphs']} graphs left unpaced" if phase == "decode" and r["pace"]["light_graphs"] else ""),
              flush=True)


def show_short(name, r):
    c = r.get("chrome")
    print(f"{name:16s} short    {r['tok_s']:7.1f} t/s, {r['prompt_ms']:.0f} ms a prompt | gears {r['gears_fps_windows']!s:28s}"
          + (f" | chrome {c['fps']} fps late {c['late_pct']}%" if c else "")
          + f" | {r['requests']} requests, {r['pace']['light_graphs']} graphs left unpaced", flush=True)


def run_model(model_key, rows, out, save_as):
    m = out["models"].setdefault(model_key, {})
    with gate1.server(model_key, save_as, {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}, paced=True) as srv:
        # The first paced request after a load learns the costs of each node (section 4.8), and the
        # first batch of a new size takes longer than the ones after it.
        gate1.pace_set(*PATTERN)
        for prompt in (run.prompt_text(gate1.PROMPT_CHARS[model_key]), short_tokens(model_key)):
            run.http_json(f"{gate1.URL}/completion", {"prompt": prompt, "n_predict": 1, "cache_prompt": False})
        for block, mode in (("clean", None), ("scroll", "scroll")):
            b = m.setdefault(block, {})
            with gate1.desktop(mode):
                print(f"\n== {model_key} / {block}", flush=True)
                for name, pattern, stream in rows:
                    with route(pattern, save_as) as port:
                        b[name] = request(model_key, srv, port, stream)
                    show(name, b[name], b)
                    run.save(save_as, out)
                if rows is not SPLIT_ROWS:
                    continue
                short = out["short_prompts"].setdefault(model_key, {}).setdefault(block, {})
                for name, pattern in UNSTREAMED:
                    with route(pattern, save_as) as port:
                        short[name] = short_prompts(model_key, port)
                    show_short(name, short[name])
                    run.save(save_as, out)


def verdict(out):
    print("\n== gate 2, phase switching", flush=True)
    table = {}
    for key, cell in gate2_policy.cells(out["models"], BARS):
        case = table[key] = gate2_policy.gate_case(cell)
        if case["min_fps"] is None:  # Only the live gate's legacy output uses zero for an empty window.
            case["min_fps"] = 0.0
        share = f"{cell['share']:.0%}" if cell["share"] is not None else "unknown"
        print(f"{cell['model']:6s} {cell['desktop']:7s} {cell['route']:16s} {cell['phase']:8s} "
              f"{'PASS' if case['pass'] else 'FAIL'} {share} of {case['of']}, min FPS {case['min_fps']:.0f}", flush=True)
    ok_all = bool(table) and all(case["pass"] for case in table.values())
    out["verdict"] = {"pass": ok_all, "bars": BARS, "cases": table}
    print(f"GATE 2 PHASE SWITCHING: {'PASS' if ok_all else 'FAIL'}", flush=True)


def speed(model_key, out, save_as):
    body = {"prompt": run.prompt_text(out["prompt_chars"][model_key]), "n_predict": out["decode_tokens"][model_key],
            "ignore_eos": True, "cache_prompt": False}
    m = out["models"][model_key] = {name: {"prefill": [], "decode": []} for name, _ in UNSTREAMED}
    with gate1.server(model_key, save_as, {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}, paced=True):
        gate1.pace_set(*PATTERN)
        complete(run.PORT, body, False)  # learns the costs of each node
        for _ in range(SPEED_ROUNDS):
            for name, pattern in UNSTREAMED:
                with route(pattern, save_as) as port:
                    timings, _ = complete(port, body, False)
                m[name]["prefill"].append(round(timings["prompt_per_second"], 2))
                m[name]["decode"].append(round(timings["predicted_per_second"], 2))
                run.save(save_as, out)
    print(f"\n== {model_key}", flush=True)
    for name, r in m.items():
        print(f"{name:16s} " + " | ".join(f"{phase} {statistics.median(v):6.1f} t/s ({min(v):.1f}-{max(v):.1f})"
                                          for phase, v in r.items()), flush=True)


def main():
    args = sys.argv[1:]
    mode = args[0] if args[:1] in (["split"], ["speed"]) else None
    models = args[mode is not None:]
    save_as = f"gate2-{mode}" if mode else "gate2"
    out = {"pattern": PATTERN, "prompt_chars": gate1.PROMPT_CHARS, "decode_tokens": gate1.DECODE_TOKENS, "models": {}}
    if mode == "split":
        out.update(short_tokens=SHORT_TOKENS, short_prompts={})
    if mode == "speed":
        out.update(rounds=SPEED_ROUNDS, prompt_chars={k: v // 4 for k, v in gate1.PROMPT_CHARS.items()},
                   decode_tokens={k: v // 2 for k, v in gate1.DECODE_TOKENS.items()})
    else:
        gate0.serve()
    earlier = run.RES / f"{save_as}.json"
    if models and earlier.exists():
        kept = json.loads(earlier.read_text())
        out.update({key: kept[key] for key in ("models", "short_prompts") if key in kept})
    if not models:
        (run.RES / f"{save_as}-governor.log").unlink(missing_ok=True)
    for model_key in models or ["small", "mid"]:
        out["models"].pop(model_key, None)
        if mode == "speed":
            speed(model_key, out, save_as)
        else:
            run_model(model_key, SPLIT_ROWS if mode == "split" else ROWS, out, save_as)
    if mode != "speed":
        verdict(out)
    run.save(save_as, out)


if __name__ == "__main__":
    main()
