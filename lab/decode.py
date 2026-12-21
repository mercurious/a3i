#!/usr/bin/env python3
"""L2 (DOSSIER.md section 17.3): which route delivers a token soonest on the MacBook Air?

    decode.py                results/air/decode.json, decode-governor.log, gate1-<model>-decode-<route>.log
    decode.py small|qwen     that model's routes alone: decode-<model>.json and logs named the same way,
                             so that a run that stopped keeps its files

air.py's settings, one llama-server at a time at the service's 16,384 tokens with the LOW queue behind
the lab governor, as lazy.py. Five loads, twelve greedy completions, in this order:

    Gemma   gpu    as shipped                                    code twice, edit
            mtp    --spec-type draft-mtp with its assistant file code twice, edit
            mod    --spec-type ngram-mod                         edit twice
    Qwen    mtp    --spec-type draft-mtp, the head in the file   code twice
            gpu    as shipped                                    code twice

The run of 12-21 had a sixth, Gemma with a3i-presets' hybrid arguments (-ngl 0 -b 4096 -ub 4096 -t 4
-tb 2): the kernel killed that load at 5.8 GiB unevictable (DOSSIER.md section 4.169). It is not a route
here until a batch that loads on 8 GB has been found.

code and edit are spec.py's (importing it would bring bench.py's settings): 256 tokens of Python whatever
the model would stop at, and a file to return whole with one number changed, to 192 tokens or its end.
The loaded model's template renders each with thinking off; the request carries that text and the answer
comes back as ids. Each row has the time from the end of the prompt to the last token over the tokens
delivered, proposals made and taken, es2gears, the GPU's clock, power and die, the performance cores'
frequency, the server's cores, memory and swap.

No verdict. A route is worth a bench where it delivers the same work in 5% less time with es2gears at
55 FPS or more. An arm must repeat its own answer; where a draft's ids part from its control's, the
first difference is in `compare`, and no time ratio is given. A load or request that fails is recorded
in its cell and the next load is tried. A request of more than five minutes loses its server, budget 0
first (DOSSIER.md section 4.29). A GPU halt, an OOM kill or a suspend ends the run. Refuses to start
while the installed router holds a model. Watch it with `progress.py dash`.
"""
import hashlib
import os
import pathlib
import sys
import threading
import time

import air  # sets run, gate1 and gate2 for this machine
import gate1
import gate2
import lazy
import progress
import run

SAVE = "decode"
LIMIT_S = 300
BARS = {"time": 0.95, "fps": 55.0}
ASSISTANT = run.MODELS["small"].parent / "mtp-gemma-4-E4B-it-Q4_0.gguf"
EDIT = '''Change only the default timeout to 10. Return the whole file without fences or commentary.

import json
import urllib.request


def fetch(url, timeout=5):
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError(f"unexpected HTTP status: {response.status}")
        return json.load(response)


def records(urls):
    for url in urls:
        document = fetch(url)
        for record in document.get("items", []):
            if record.get("enabled", False):
                yield record["id"], record["name"]
'''
CODE = "Write Python code to merge overlapping half-open intervals. Include examples and tests."
CASES = {"code": (CODE, {"n_predict": 256, "ignore_eos": True}), "edit": (EDIT, {"n_predict": 192})}


MTP = ["--spec-type", "draft-mtp", "--spec-draft-n-max", "3"]
ROUTES = [("small", "gpu", [], [("code", 2), ("edit", 1)]),
          ("small", "mtp", [*MTP, "-md", str(ASSISTANT)], [("code", 2), ("edit", 1)]),
          ("small", "mod", ["--spec-type", "ngram-mod"], [("edit", 2)]),
          ("qwen", "mtp", MTP, [("code", 2)]),
          ("qwen", "gpu", [], [("code", 2)])]


class Fault(Exception):
    """What ends the run, not a cell."""


def check(start):
    """End the run on a GPU halt, an OOM kill or a suspend since `start`."""
    try:
        lazy.faults(start)
    except RuntimeError as e:
        raise Fault(str(e)) from e


class Cores:
    """The performance cores' frequency and the ceiling the kernel leaves them, four times a second."""

    def __init__(self):
        policies = pathlib.Path("/sys/devices/system/cpu/cpufreq").glob("policy*")
        self.policy = max(policies, key=lambda p: int((p / "cpuinfo_max_freq").read_text()))
        self.samples = []  # (time, MHz now, MHz allowed)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        while True:
            try:
                now, top = (int((self.policy / name).read_text()) / 1000 for name in ("scaling_cur_freq", "scaling_max_freq"))
                self.samples.append((time.monotonic(), now, top))
            except (OSError, ValueError):
                pass
            time.sleep(0.25)

    def within(self, t0, t1):
        inside = [(now, top) for t, now, top in list(self.samples) if t0 <= t <= t1]
        if not inside:
            return {}
        return {"mean_mhz": round(sum(now for now, _ in inside) / len(inside)), "least_allowed_mhz": round(min(top for _, top in inside))}


def ask(srv, port, case, prompt, cores):
    """One greedy completion through the governor: the server's timings and what the answer cost."""
    body = {"prompt": prompt, **CASES[case][1], "temperature": 0, "seed": 42, "return_tokens": True, "cache_prompt": False}
    before, paced = lazy.held(srv.pid), gate1.pace_read()
    cpu, busy, t0 = run.cpu_seconds(srv.pid), lazy.busy_seconds(), time.monotonic()

    def stop():
        gate1.pace_set(0, 0, 0)
        srv.terminate()

    limit = threading.Timer(LIMIT_S, stop)
    limit.start()
    try:
        reply, _ = gate2.complete(port, body, False, return_reply=True)
    finally:
        limit.cancel()
    t1 = time.monotonic()
    own, after = run.cpu_seconds(srv.pid) - cpu, lazy.held(srv.pid)
    others = (lazy.busy_seconds() - busy - own) / (t1 - t0)
    time.sleep(1.5)  # the last es2gears window
    timings, ids = reply["timings"], reply["tokens"]
    split = t0 + timings["prompt_ms"] / 1e3
    seconds = t1 - split
    kept = ("prompt_n", "prompt_ms", "predicted_n", "predicted_ms", "predicted_per_second", "draft_n", "draft_n_accepted")
    return {"case": case, "timings": {key: timings[key] for key in kept if key in timings},
            "delivered": len(ids), "generation_s": round(seconds, 3), "tok_s": round(len(ids) / seconds, 2),
            "tokens_sha256": hashlib.sha256(" ".join(map(str, ids)).encode()).hexdigest(), "tokens": ids,
            "text": reply["content"], "wall_s": round(t1 - t0, 2), "server_cpu_cores": round(own / (t1 - t0), 2),
            "other_cpu_cores": round(others, 2), "pace": gate2.pace_counts(paced),
            "majflt": after["majflt"] - before["majflt"], "fps": run.GEARS.within(split, t1),
            "power": run.POWER.within(split, t1), "p_cores": cores.within(split, t1),
            "system": lazy.system(), "server": after}


def load(model_key, route, args, cases, out, start, cores):
    cell = out["models"].setdefault(model_key, {})[route] = {"args": args, "before": lazy.system(), "rows": []}
    label = out["label"]
    kind = f"{label}-{route}"
    try:
        with gate1.server(model_key, kind, lazy.ENV, paced=True, extra_args=[*lazy.ARGS, *args]) as srv:
            cell.update(loader=lazy.loader(run.RES / f"gate1-{model_key}-{kind}.log"), libraries=run.mapped(srv.pid),
                        loaded={"system": lazy.system(), "server": lazy.held(srv.pid)})
            prompts = {case: run.http_json(gate1.URL + "/apply-template", {
                "messages": [{"role": "user", "content": CASES[case][0]}], "reasoning_effort": "none"})["prompt"]
                for case, _ in cases}
            with gate2.route(None, label) as port:
                for case, times in cases:
                    for _ in range(times):
                        try:
                            row = ask(srv, port, case, prompts[case], cores)
                            t = row["timings"]
                            line = (f"{row['delivered']} tokens in {row['generation_s']:.1f} s, {row['tok_s']:.2f} t/s, "
                                    f"{t.get('draft_n_accepted', 0)}/{t.get('draft_n', 0)} proposals taken, "
                                    f"FPS {min(row['fps'], default=0):.1f}")
                        except Exception as e:  # the cell's, unless the kernel log says more below
                            row = {"case": case, "error": f"{type(e).__name__}: {e}"}
                            line = row["error"]
                        finally:
                            progress.step()
                        cell["rows"].append(row)
                        progress.note(f"{model_key} {route} {case}: {line}")
                        print(model_key, route, case, line, flush=True)
                        run.save(label, out)
                        check(start)
    except Fault:
        raise
    except Exception as e:
        cell["error"] = f"{type(e).__name__}: {e}"
        print(model_key, route, cell["error"], flush=True)
        for _ in range(sum(times for _, times in cases) - len(cell["rows"])):
            progress.step()
    cell["after"] = lazy.system()
    run.save(label, out)
    check(start)  # a load the kernel killed is a cell's error and the run's end (12-21, DOSSIER.md 4.169)


def first_difference(a, b):
    return next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), None if len(a) == len(b) else min(len(a), len(b)))


def compare(models):
    """Each arm against itself, then each route against the same model's gpu rows, case by case."""
    out = []
    for model_key, routes in models.items():
        answers = {route: {case: [r for r in cell["rows"] if r["case"] == case and "error" not in r]
                           for case in CASES} for route, cell in routes.items()}
        for route, cases in answers.items():
            for case, rows in cases.items():
                if not rows:
                    continue
                last = rows[-1]
                line = {"model": model_key, "route": route, "case": case, "tok_s": [r["tok_s"] for r in rows],
                        "ms_a_token": round(last["generation_s"] * 1e3 / last["delivered"], 1),
                        "repeats_itself": len({r["tokens_sha256"] for r in rows}) == 1,
                        "worst_fps": min((f for r in rows for f in r["fps"]), default=None)}
                control = answers.get("gpu", {}).get(case) or []
                if route != "gpu" and control:
                    parted = first_difference(control[-1]["tokens"], last["tokens"])
                    line["parts_from_gpu_at"] = parted
                    if parted is None:
                        line["time_of_gpu"] = round(last["generation_s"] / control[-1]["generation_s"], 3)
                        line["worth_a_bench"] = (line["time_of_gpu"] <= BARS["time"]
                                                 and (line["worst_fps"] or 0) >= BARS["fps"])
                taken = last["timings"].get("draft_n_accepted")
                if taken is not None and last["delivered"] > taken:
                    line["ms_a_pass"] = round(last["generation_s"] * 1e3 / (last["delivered"] - taken), 1)
                out.append(line)
    return out


def main():
    only = sys.argv[1:]
    if len(only) > 1 or only and only[0] not in {model_key for model_key, *_ in ROUTES}:
        sys.exit(__doc__)
    routes = [r for r in ROUTES if not only or r[0] == only[0]]
    try:
        held = [m["id"] for m in run.http_json(f"{lazy.INSTALLED}/v1/models", timeout=5)["data"]
                if m.get("status", {}).get("value") != "unloaded"]
    except OSError:
        held = []
    if held:
        sys.exit(f"decode.py: the installed router holds {held}; not started")
    progress.plan(sum(times for _, _, _, cases in routes for _, times in cases))
    run.POWER = run.Power()
    run.GEARS = run.Gears()
    cores = Cores()
    start = run.boot_state()
    out = {"label": "-".join([SAVE, *only]), "taken": time.strftime("%Y-%m-%d %H:%M"),
           "kernel": os.uname().release, "driver": run.driver(),
           "boot": start, "ac": pathlib.Path("/sys/class/power_supply/macsmc-ac/online").read_text().strip() == "1",
           "ctx": lazy.CTX, "budget_us": air.BUDGET_US, "env": lazy.ENV, "args": lazy.ARGS,
           "server_args": gate1.SERVER_ARGS, "bars": BARS, "models": {}}
    try:
        for model_key, route, args, cases in routes:
            load(model_key, route, args, cases, out, start, cores)
    finally:
        out["boot_after"] = run.boot_state()
        out["compare"] = compare(out["models"])
        run.save(out["label"], out)
        run.stop_frames(run.GEARS.proc)
    for line in out["compare"]:
        print(line, flush=True)


if __name__ == "__main__":
    main()
