#!/usr/bin/env python3
"""B1 step 1 (DOSSIER.md section 12.1): the governor's slot cache at the installed 65,536-token slot.

    slots.py [small|mid|qwen4 ...]     results/slots/depth.json, depth-units.log

SLOTS_DEPTHS=2000 SLOTS_LABEL=smoke for a short try of the arms.

Through the installed units themselves (governor on 8088 with its slot cache on, the router behind it),
on a clean desktop with es2gears. For each model and each shared prefix of DEPTHS tokens of
macos/corpus-long.txt, as token ids on /completion, greedy, OUT tokens an answer:

    first      turn 1, the prefix and a question, read cold (the model loaded just before)
    switch     a 1-token request to another model: the governor saves turn 1's slot first
    restored   turn 2 (turn 1, its answer, a second question) after that switch: the slot comes back
    warm       turn 2 with turn 1's slot already in the loaded model, the model never left
    restart    turn 2 after both units stop (the governor saves on the way out) and start again, the
               saved file dropped from the page cache
    cold       turn 2 after a switch with the cache emptied: what a return costs without it
    branch     half the prefix and another question, after a switch: the edit that branches before
               the saved point

Every arm but `first` starts from the same saved state: turn 1's file, kept aside after `switch` and put
back in place before the arm. Each request has its time to the first token and to the end, the
server's prompt and cache counts, the es2gears windows inside the time to the first token (with the
load and the restore in it) and inside the whole request, and the windows that only touch it, for a
restore shorter than a window. The governor's log gives each save and restore its bytes and seconds;
the kernel log the GPU halts of each arm. Answers to turn 2 are compared with the cold one.
`busy_cores` is the whole machine's CPU at work during a request, the model's server included (the
router's model server changes pid with every load), so it is not bench.py's `other_cpu_cores`.

One round. No pass bar: section 12.1's question is whether a return finishes sooner including what
persistence costs, with no frame or halt regression. It empties the slot cache when it starts and ends.
"""
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import time

import bench
import run

GOV = "127.0.0.1", 8088
DEPTHS = [int(x) for x in os.environ.get("SLOTS_DEPTHS", "16000,60000").split(",")]
LABEL = os.environ.get("SLOTS_LABEL", "depth")
OUT = 64
Q1 = "\n\nQuestion: in two sentences, what is this text about?\nAnswer:"
Q2 = "\n\nQuestion: name three people or places the text mentions.\nAnswer:"
Q3 = "\n\nQuestion: what is the first sentence of this text about?\nAnswer:"
OTHER = {"small": "mid", "mid": "small", "qwen4": "small"}
SLOTS = os.path.expanduser("~/.cache/a3i/slots")
KEEP = os.path.expanduser("~/.cache/a3i-b1")  # turn 1's file, aside; on disk, not in tmpfs
RES = run.LAB / "results/slots"


def call(method, path, body=None, timeout=1800):
    conn = http.client.HTTPConnection(*GOV, timeout=timeout)
    conn.request(method, path, json.dumps(body) if body is not None else None, {"Content-Type": "application/json"})
    resp = conn.getresponse()
    data = resp.read()
    conn.close()
    if resp.status != 200:
        raise RuntimeError(f"{method} {path}: {resp.status}: {data[:300]!r}")
    return json.loads(data)


def windows(t0, t1):
    """es2gears windows inside a span (80%, as everywhere else) and those that overlap it at all."""
    touching = [fps for end, secs, fps in list(run.GEARS.windows) if min(end, t1) > max(end - secs, t0)]
    return run.GEARS.within(t0, t1), touching


def complete(name, tokens, n=OUT):
    """One streamed /completion through the governor; the load and restore it causes are in its times."""
    body = {"model": name, "prompt": tokens, "n_predict": n, "temperature": 0, "seed": 42, "cache_prompt": True,
            "stream": True, "return_tokens": True}
    conn = http.client.HTTPConnection(*GOV, timeout=3600)
    busy, timeouts = bench.busy_seconds(), bench.gpu_timeouts()
    state = bench.governor_state()
    t0 = time.monotonic()
    conn.request("POST", "/completion", json.dumps(body), {"Content-Type": "application/json"})
    resp = conn.getresponse()
    if resp.status != 200:
        raise RuntimeError(f"/completion {name}: {resp.status}: {resp.read()[:300]!r}")
    out, first, timings = [], None, None
    for line in resp:
        if not line.startswith(b"data: "):
            continue
        event = json.loads(line[6:])
        if "error" in event:
            raise RuntimeError(event["error"])
        if event.get("tokens"):
            out += event["tokens"]
            first = first or time.monotonic()
        if event.get("stop"):
            timings = event["timings"]
    t1 = time.monotonic()
    conn.close()
    time.sleep(1.5)  # the last es2gears window
    first = first or t1
    head, head_touching = windows(t0, first)
    whole, whole_touching = windows(t0, t1)
    return {"first_token_s": round(first - t0, 2), "end_s": round(t1 - t0, 2),
            "prompt_n": timings["prompt_n"], "cache_n": timings.get("cache_n"), "prompt_ms": round(timings["prompt_ms"]),
            "predicted_n": timings["predicted_n"], "tokens": out,
            "fps_to_first": head, "fps_to_first_touching": head_touching, "fps": whole, "fps_touching": whole_touching,
            "worst_fps": min(whole_touching) if whole_touching else None,
            "busy_cores": round((bench.busy_seconds() - busy) / (t1 - t0), 2),
            "gpu_timeouts": bench.gpu_timeouts() - timeouts,
            "governor": [state, bench.governor_state()], "span": [t0, t1]}


def slot_file(name):
    """The model's file in the cache: its name starts with the model's name as the governor writes it."""
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", name[:96])
    found = [f for f in os.listdir(SLOTS) if f.startswith(safe + "-") and f.endswith(".slot")]
    if len(found) != 1:
        raise RuntimeError(f"{len(found)} slot files for {name} in {SLOTS}")
    return os.path.join(SLOTS, found[0])


def put_back(name, path):
    """Turn 1's saved state in place of whatever the model's last save left, out of the page cache."""
    shutil.copyfile(os.path.join(KEEP, os.path.basename(path)), path)
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    finally:
        os.close(fd)


def unload(name):
    """The governor saves the slot before it forwards the unload."""
    call("POST", "/models/unload", {"model": name})
    deadline = time.monotonic() + 120
    while any(m["id"] == name and m["status"]["value"] != "unloaded" for m in call("GET", "/models")["data"]):
        if time.monotonic() > deadline:
            raise RuntimeError(f"{name} still loaded 120 s after its unload")
        time.sleep(0.5)


def stop_units():
    """Both units down: the governor saves on its way out, before the router's ExecStop finds it gone."""
    bench.systemctl("stop", "a3i-governor", "a3i-llama")


def start_units():
    started = bench.systemctl("start", "a3i-llama", "a3i-governor")
    if started.returncode:
        raise RuntimeError(f"systemctl --user start: {started.stderr.strip()}")
    deadline = time.monotonic() + 120
    while True:
        try:
            if call("GET", "/health", timeout=2).get("status") == "ok":
                return
        except (OSError, RuntimeError, ValueError):
            pass
        if time.monotonic() > deadline:
            raise RuntimeError("the units do not answer on 8088 after the restart")
        time.sleep(0.5)


def journal_lines(since):
    log = subprocess.run(["journalctl", "--user", "-u", "a3i-governor", "--no-pager", "-o", "cat", "--since",
                          time.strftime("%F %T", time.localtime(since))], capture_output=True, text=True).stdout
    return [line for line in log.splitlines() if "slot cache:" in line]


def show(model_key, depth, arm, r):
    print(f"{model_key:5s} {depth:6d} {arm:8s} first {r['first_token_s']:7.2f} s  end {r['end_s']:7.2f} s  "
          f"read {r['prompt_n']:6d} reused {r['cache_n']}  worst {r['worst_fps']} FPS {r['fps_touching']}  "
          f"halts {r['gpu_timeouts']}  busy {r['busy_cores']} cores", flush=True)


def depth_block(model_key, depth, prefix, m, save):
    name, other = bench.router_name(model_key), bench.router_name(OTHER[model_key])
    tok = lambda text: call("POST", "/tokenize", {"model": name, "content": text, "add_special": False})["tokens"]
    q1, q2, q3 = tok(Q1), tok(Q2), tok(Q3)
    d = m.setdefault(str(depth), {})

    def arm(key, fn):
        since = time.time()
        try:
            d[key] = fn()
            d[key]["governor_log"] = journal_lines(since)
            show(model_key, depth, key, d[key])
        except Exception as e:  # a failed arm is a result too
            d[key] = {"error": str(e), "governor_log": journal_lines(since)}
            print(f"{model_key} {depth} {key} error: {e}", flush=True)
        save()

    turn1 = prefix[:depth] + q1
    arm("first", lambda: complete(name, turn1))
    if "tokens" not in d["first"]:
        return
    state = turn1 + d["first"]["tokens"]
    turn2 = state + q2

    def switch():
        r = complete(other, [1], 1)  # any token: the other model's answer is not the point
        path = slot_file(name)
        os.makedirs(KEEP, mode=0o700, exist_ok=True)
        shutil.copyfile(path, os.path.join(KEEP, os.path.basename(path)))
        r.update(slot_bytes=os.path.getsize(path), slot_path=path)
        return r
    arm("switch", switch)
    if "slot_path" not in d["switch"]:
        return
    path = d["switch"]["slot_path"]
    arm("restored", lambda: complete(name, turn2))

    def warm():
        unload(name)
        put_back(name, path)
        complete(name, state, 1)  # restores turn 1's slot; the model is then loaded with it
        return complete(name, turn2)
    arm("warm", warm)

    def restart():
        stop_units()
        put_back(name, path)
        start_units()
        return complete(name, turn2)
    arm("restart", restart)

    def cold():
        unload(name)
        call("DELETE", "/a3i/slots")
        return complete(name, turn2)
    arm("cold", cold)

    def branch():
        unload(name)
        put_back(name, path)
        return complete(name, prefix[:depth // 2] + q3)
    arm("branch", branch)

    # Against the cold answer, read with no cache at all. The warm arm's slot ends one token further on
    # (its restore was followed by a 1-token answer), so its last prompt batch differs by a token.
    for key in ("restored", "restart", "warm"):
        if "tokens" in d.get(key, {}) and "tokens" in d.get("cold", {}):
            d[key]["same_as_cold"] = d[key]["tokens"] == d["cold"]["tokens"]
    unload(name)
    call("DELETE", "/a3i/slots")
    shutil.rmtree(KEEP, ignore_errors=True)
    save()


def corpus(model_key, n):
    """The first n tokens of the long corpus as this model reads it; loading the model to ask."""
    name, text, reps = bench.router_name(model_key), run.LAB.joinpath("macos/corpus-long.txt").read_text(), 1
    while True:
        tokens = call("POST", "/tokenize", {"model": name, "content": text * reps, "add_special": True})["tokens"]
        if len(tokens) >= n:
            return tokens[:n]
        reps += 1


def main():
    models = sys.argv[1:] or ["small", "mid", "qwen4"]
    if any(m not in OTHER for m in models):
        sys.exit(__doc__)
    RES.mkdir(parents=True, exist_ok=True)
    status = call("GET", "/a3i/status")["slot_cache"]
    if not status or not status["limit_gb"]:
        sys.exit("slots.py: the governor's slot cache is off (systemd/a3i-slot-cache GB)")
    path = RES / f"{LABEL}.json"
    out = json.loads(path.read_text()) if path.exists() else {"models": {}}
    out.update(machine=bench.parity.machine(), slot_cache=status, depths=DEPTHS, out_tokens=OUT,
               boot_start=run.boot_state(), started=time.strftime("%F %T"))
    save = lambda: path.write_text(json.dumps(out, indent=1))
    since = time.time()
    run.POWER = run.Power()
    for u in bench.UNITS:
        if bench.systemctl("is-active", "--quiet", u).returncode:
            sys.exit(f"slots.py: {u} is not running")
    bench.unload_models()
    call("DELETE", "/a3i/slots")
    with bench.gate1.desktop(None):
        for model_key in models:
            m = out["models"][model_key] = {"name": bench.router_name(model_key)}
            prefix = corpus(model_key, max(DEPTHS))
            for depth in DEPTHS:
                depth_block(model_key, depth, prefix, m, save)
    out["boot_end"] = run.boot_state()
    save()
    bench.units_log(RES / f"{LABEL}-units.log", since)


if __name__ == "__main__":
    main()
