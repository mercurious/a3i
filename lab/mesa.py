#!/usr/bin/env python3
"""Honeykrisp A2: CPU check, then two rounds of the prompt products, reversing order.

    mesa.py <label> system base scalar coop [coop8]   results/mesa/<label>.json and test/perf logs
    mesa.py <label> --token system base coop always   four small ops in gemma's generation graph
    mesa.py <label> --token coop always always-full full   flush policy x barrier word on the PR

Asahi only. Build the two private drivers and run the small MUL_MAT test first (README.md).
Stop a3i-llama. Only test-backend-ops gets the driver. Same ops and time x node count as tiles.py;
the shipped tile applies only without cooperative matrices. `scalar` disables the extension in
llama.cpp, not the other changes in the PR. `coop8` keeps the native matrix dimensions but uses
the shipped eight warps instead of four. Reject missing, unsupported or incorrect results and
stop on a GPU fault. Limit graphs to 32 products, still at least one second per shape.
A 1.3x gain over system on the products warrants a server run, not shipping.

`--token` takes the most frequent shape of each op below. `always` is the same build as `coop`
with a cache flush after every launch. `full` restores the base's bits 0-19 instead of the
PR's reduced G13X word. Times are per repeated op, not a generated token.
"""
import json
import pathlib
import resource
import sys
import time

import bench
import parity
import perop
import run
import tiles

RES = run.LAB / "results/mesa"
PREFIX = run.LAB.parent / "deps/a2"
ICD = "share/vulkan/icd.d/asahi_icd.aarch64.json"


def variants():
    shipped = json.loads(tiles.PATH.read_text())["m256c"]["env"]
    full = {"HK_CDM_BARRIER_MASK": str(0xfffff)}
    always = {"HK_PERFTEST": "alwayscdmbarrier"}
    return {
        "system": (pathlib.Path("/usr"), shipped),
        "base": (PREFIX / "base", shipped),
        "scalar": (PREFIX / "pr6", dict(shipped, GGML_VK_DISABLE_COOPMAT="1")),
        "coop": (PREFIX / "pr6", {}),
        "always": (PREFIX / "pr6", always),
        "full": (PREFIX / "pr6", full),
        "always-full": (PREFIX / "pr6", {**always, **full}),
        "coop8": (PREFIX / "pr6", {k: v.rsplit(",", 4)[0] for k, v in shipped.items()}),
    }


def token_ops():
    graph = json.loads((perop.RES / "asahi.json").read_text())["models"]["small"]["rows"]
    lines = perop.ops_text("small").splitlines()
    rows = []
    for op in ("ADD", "MUL", "RMS_NORM", "GEGLU"):
        i = max((i for i, r in enumerate(graph) if r.get("op") == op and r["generation_nodes"]),
                key=lambda i: graph[i]["generation_nodes"])
        spec, name, _, nodes = perop.parse(lines[i])
        rows.append((spec, f"{name}#{i}", nodes, graph[i]["us"]))
    return {"small": rows}


def cpu_time():
    children = resource.getrusage(resource.RUSAGE_CHILDREN)
    return children.ru_utime + children.ru_stime


def cell(mode, rows, env, cores, log):
    faults, kills = bench.gpu_timeouts(), bench.oom_kills()
    busy, own, start = bench.busy_seconds(), cpu_time(), time.monotonic()
    p, lines = tiles.backend_ops(mode, rows, env)
    end = time.monotonic()
    other = (bench.busy_seconds() - busy - (cpu_time() - own)) / (end - start)
    r = dict(wall_s=round(end - start, 2), other_cpu_cores=round(other, 2),
             power=run.POWER.within(start, end), gpu_timeouts=bench.gpu_timeouts() - faults,
             oom_kills=bench.oom_kills() - kills, boot=run.boot_state(),
             driver=run.driver(env.get("VK_DRIVER_FILES")))
    if p is None:
        return dict(r, error=f"no answer in {tiles.TIMEOUT} s")
    log.write_text(p.stdout + p.stderr)
    if p.returncode or r["gpu_timeouts"] or r["oom_kills"]:
        return dict(r, error=f"exit {p.returncode}, GPU faults {r['gpu_timeouts']}, OOM kills {r['oom_kills']}")
    if not any("Honeykrisp" in line and line.endswith(f"matrix cores: {cores}") for line in lines):
        return dict(r, error=f"expected Honeykrisp with matrix cores: {cores}")
    if mode == "test":
        ok = sum(m[2] == "OK" for m in map(tiles.OK.match, lines) if m)
        return dict(r, passed=ok) if ok == len(rows) else dict(r, error=f"{ok}/{len(rows)} ok")
    results = [m for m in map(perop.RESULT.match, lines) if m]
    if len(results) != len(rows) or not all(m[4] and m[2].startswith(f"name={name},")
                                           for (_, name, _, _), m in zip(rows, results)):
        return dict(r, error="missing, unsupported or reordered op")
    us = {name: float(m[4]) for (_, name, _, _), m in zip(rows, results)}
    r.update(us=us, ms=round(sum(us[name] * nodes for _, name, nodes, _ in rows) / 1000, 2))
    return r


def main(label, names):
    arms = variants()
    token = names[0] == "--token"
    if token:
        names = names[1:]
    if not names or any(name not in arms for name in names) or len(set(names)) != len(names):
        sys.exit(__doc__)
    if perop.SIDE != "asahi" or parity.PREEMPTION not in pathlib.Path("/proc/cmdline").read_text():
        sys.exit("mesa.py: needs Asahi with compute preemption")
    models = token_ops() if token else tiles.ops()
    if not all(models.values()):
        sys.exit("mesa.py: empty op list")
    RES.mkdir(exist_ok=True)
    path = RES / f"{label}.json"
    env = {name: dict(arms[name][1], VK_DRIVER_FILES=str(arms[name][0] / ICD),
                      MESA_SHADER_CACHE_DIR=str(PREFIX / "cache")) for name in names}
    if not token:
        for settings in env.values():
            settings["A3I_TEST_MAX_REPEATS"] = "32"
    data = dict(phase="generation" if token else "prompt", env=env,
                nodes={k: {row[1]: row[2] for row in rows} for k, rows in models.items()}, runs=[])
    run.POWER = run.Power()
    for phase, order in [("test", names), ("perf1", names), ("perf2", reversed(names))]:
        for name in order:
            for model, rows in models.items():
                stem = f"{label}-{phase}-{name}-{model}"
                cores = "none" if name in ("system", "base", "scalar") else "KHR_coopmat"
                r = cell("test" if phase == "test" else "perf", rows, env[name], cores, RES / f"{stem}.log")
                data["runs"].append(dict(phase=phase, variant=name, model=model, **r))
                path.write_text(json.dumps(data, indent=1))
                if "error" in r:
                    sys.exit(f"{stem}: {r['error']}")
                result = f"{r['passed']} ok" if phase == "test" else f"{r['ms']} ms"
                print(time.strftime("%T"), stem, result, flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
