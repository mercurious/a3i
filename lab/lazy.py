#!/usr/bin/env python3
"""L1 (DOSSIER.md section 17.3): does `--lazy-mode on` give back Gemma's per-layer lookup table?

    lazy.py        results/air/lazy.json, lazy-governor.log, gate1-small-lazy-{shipped,on}.log,
                   gate1-qwen-lazy-ledger.log

On the MacBook Air, with air.py's settings for it. One llama-server at a time on the lab's port, at the
service's 16,384 tokens with the LOW queue, behind the lab governor at the shipped budget: Gemma as
shipped to 12-21 (llama.cpp's `auto`), then with `--lazy-mode on`, each a one-token read of gate 2's
prompt and then the same prompt with 64 greedy tokens; then Qwen3.5-4B for one token, for its loader's
lines alone. Three loads, five completions. At each step: the loader's buffer lines, what the server
holds (resident and swapped, by
kind) and the system's available memory, shared memory and swap. On each loaded model harness.py counts
the first requests it captured (no completion).

It does not start while the installed router holds a model: the two do not fit in 8 GB, and the owner's
is never unloaded. No browser: watch it from another terminal with `progress.py dash`.

Disproved if the server holds less than 1,536 MiB less with the table read lazily, if the 64 ids differ,
or if the prompt or the generation is more than 7% slower. The second arm runs on a warmer machine:
the server's CPU seconds and page faults are in each row to say what a slower one cost.
"""
import hashlib
import os
import pathlib
import re
import sys
import time

import air  # sets run, gate1 and gate2 for this machine
import gate1
import gate2
import harness
import progress
import run

CTX = 16384
GENERATE = 64
SAVE = "lazy"
ARMS = [("shipped", ["--lazy-mode", "auto"]), ("on", ["--lazy-mode", "on"])]  # air.py sets `on` since 12-21
ENV = {"GGML_VK_QUEUE_PRIORITY_LOW": "1", "GGML_OP_OFFLOAD_MIN_BATCH": "512"}  # a3i-llama.service
ARGS = ["-c", str(CTX), "-lv", "4"]  # the loader's lines are not in the log below 4
BARS = {"returned_mib": 1536, "speed": 0.93}
INSTALLED = "http://127.0.0.1:8088"
LEDGER_PROMPT = "The capital of France is"


def system():
    """MiB from /proc/meminfo, and the pages swapped in and out since boot."""
    mem = dict(line.split(":") for line in pathlib.Path("/proc/meminfo").read_text().splitlines())
    vm = dict(line.split() for line in pathlib.Path("/proc/vmstat").read_text().splitlines())
    out = {key: int(mem[key].split()[0]) // 1024
           for key in ("MemAvailable", "MemFree", "Cached", "Shmem", "Unevictable", "AnonPages", "SwapFree")}
    return {**out, "pswpin": int(vm["pswpin"]), "pswpout": int(vm["pswpout"])}


def held(pid):
    """MiB the process has resident, by kind, and swapped out; its page faults so far."""
    status = dict(line.split(":", 1) for line in pathlib.Path(f"/proc/{pid}/status").read_text().splitlines())
    stat = pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
    out = {key: int(status[key].split()[0]) // 1024 for key in ("VmRSS", "RssAnon", "RssFile", "RssShmem", "VmSwap")}
    return {**out, "minflt": int(stat[7]), "majflt": int(stat[9])}


def busy_seconds():
    """bench.busy_seconds; importing bench would swap in parity.py's prompt corpus."""
    with open("/proc/stat") as f:
        t = f.readline().split()
    return sum(int(t[i]) for i in (1, 2, 3, 6, 7)) / os.sysconf("SC_CLK_TCK")


def loader(log):
    """The loader's own account in a server's log: every buffer it sized and what it says of lazy reading."""
    lines = [re.sub(r"^.*? [IWED] ", "", line).strip()
             for line in pathlib.Path(log).read_text(errors="replace").splitlines()
             if re.search(r"buffer size =|llama_kv_cache: size|lazy read|prefetch|load_mode", line)]
    sizes = [float(m[1]) for m in (re.search(r"buffer size =\s*([\d.]+) MiB", line) for line in lines) if m]
    return {"lines": lines, "reserved_mib": round(sum(sizes), 2)}


def ask(srv, port, prompt, n):
    """One greedy completion through the governor, and what the server and the machine spent on it."""
    body = {"prompt": prompt, "n_predict": n, "temperature": 0, "seed": 42, "return_tokens": True,
            "ignore_eos": True, "cache_prompt": False}
    before, paced = held(srv.pid), gate1.pace_read()
    cpu, busy, t0 = run.cpu_seconds(srv.pid), busy_seconds(), time.monotonic()
    reply, _ = gate2.complete(port, body, False, return_reply=True)
    t1 = time.monotonic()
    own, after = run.cpu_seconds(srv.pid) - cpu, held(srv.pid)
    others = (busy_seconds() - busy - own) / (t1 - t0)
    progress.step()
    time.sleep(1.5)  # the last es2gears window
    timings = reply["timings"]
    split = t0 + timings["prompt_ms"] / 1e3
    return {"timings": {key: timings[key] for key in ("prompt_n", "prompt_ms", "prompt_per_second", "predicted_n",
                                                      "predicted_ms", "predicted_per_second")},
            "token_count": len(reply["tokens"]),
            "tokens_sha256": hashlib.sha256(" ".join(map(str, reply["tokens"])).encode()).hexdigest(),
            "wall_s": round(t1 - t0, 2), "server_cpu_s": round(own, 2), "other_cpu_cores": round(others, 2),
            "pace": gate2.pace_counts(paced),
            "minflt": after["minflt"] - before["minflt"], "majflt": after["majflt"] - before["majflt"],
            "fps": {"reading": run.GEARS.within(t0, split), "generating": run.GEARS.within(split, t1)},
            "power": {"reading": run.POWER.within(t0, split), "generating": run.POWER.within(split, t1)},
            "system": system(), "server": after}


def faults(start):
    now = run.boot_state()
    new = {key: now[key] - start[key] for key in ("gpu_halts", "oom_kills", "suspends") if now[key] != start[key]}
    if new:
        raise RuntimeError(f"stopped: since the start {new}")


def load(model_key, name, args, steps, out, start):
    """One server, loaded, counted by harness.py and asked each of `steps` in turn."""
    r = out["models"].setdefault(model_key, {})[name] = {"before": system()}
    kind = f"{SAVE}-{name}"
    with gate1.server(model_key, kind, ENV, paced=True, extra_args=[*ARGS, *args]) as srv:
        r.update(loader=loader(run.RES / f"gate1-{model_key}-{kind}.log"), libraries=run.mapped(srv.pid),
                 loaded={"system": system(), "server": held(srv.pid)})
        progress.note(f"{model_key} {name}: loaded, {r['loader']['reserved_mib']:,.0f} MiB of buffers, the server "
                      f"holds {r['loaded']['server']['VmRSS']:,} MiB, {r['loaded']['system']['MemAvailable']:,} available")
        if name != ARMS[1][0]:  # the same model twice counts the same
            harness.count(gate1.URL)
        with gate2.route(None, SAVE) as port:
            for step, prompt, n in steps:
                r[step] = row = ask(srv, port, prompt, n)
                progress.note(f"{model_key} {name} {step}: {row['timings']['prompt_n']:,} in at "
                              f"{row['timings']['prompt_per_second']:.1f} t/s, {row['token_count']} out; the server "
                              f"holds {row['server']['VmRSS']:,} MiB and {row['server']['VmSwap']:,} in swap")
                run.save(SAVE, out)
                faults(start)
    r["after"] = system()
    run.save(SAVE, out)


def verdict(arms):
    shipped, lazy = (arms[name]["answer"] for name, _ in ARMS)
    kept = [row["server"]["VmRSS"] + row["server"]["VmSwap"] for row in (shipped, lazy)]
    cases = {"returned_mib": kept[0] - kept[1],
             "same_ids": shipped["tokens_sha256"] == lazy["tokens_sha256"],
             **{f"{phase}_speed": round(lazy["timings"][key] / shipped["timings"][key], 3)
                for phase, key in (("prompt", "prompt_per_second"), ("generation", "predicted_per_second"))}}
    ok = (cases["returned_mib"] >= BARS["returned_mib"] and cases["same_ids"]
          and min(cases["prompt_speed"], cases["generation_speed"]) >= BARS["speed"])
    return {"pass": ok, "bars": BARS, "cases": cases}


def main():
    if sys.argv[1:]:
        sys.exit(__doc__)
    try:
        loaded = [m["id"] for m in run.http_json(f"{INSTALLED}/v1/models", timeout=5)["data"]
                  if m.get("status", {}).get("value") != "unloaded"]
    except OSError:
        loaded = []  # no installed governor, so no installed model either
    if loaded:
        sys.exit(f"lazy.py: the installed router holds {loaded}; not started")
    progress.plan(2 * len(ARMS) + 1)
    run.POWER = run.Power()
    run.GEARS = run.Gears()
    prompt = run.prompt_text(gate1.PROMPT_CHARS["small"])
    start = run.boot_state()
    out = {"taken": time.strftime("%Y-%m-%d %H:%M"), "kernel": os.uname().release, "driver": run.driver(), "boot": start,
           "ac": pathlib.Path("/sys/class/power_supply/macsmc-ac/online").read_text().strip() == "1",
           "ctx": CTX, "budget_us": air.BUDGET_US, "hk_sysmem": int(os.environ["HK_SYSMEM"]), "env": ENV, "args": ARGS,
           "prompt_chars": len(prompt), "generate": GENERATE, "models": {}}
    try:
        for name, args in ARMS:
            load("small", name, args, [("read", prompt, 1), ("answer", prompt, GENERATE)], out, start)
        load("qwen", "ledger", [], [("read", LEDGER_PROMPT, 1)], out, start)
    finally:
        run.stop_frames(run.GEARS.proc)
    out["boot_after"] = run.boot_state()
    out["verdict"] = verdict(out["models"]["small"])
    run.save(SAVE, out)
    print(f"\nlazy: {'pass' if out['verdict']['pass'] else 'disproved'} {out['verdict']['cases']}", flush=True)


if __name__ == "__main__":
    main()
