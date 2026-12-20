#!/usr/bin/env python3
"""Shared measurements for perop.py qwen38, placement and b7_products.py.

One CPU check per nonempty shape before perf. One 512-in/2-out request per
placement, without checkpoints so the server cannot split off the last four
tokens. Not a server timing. Stop on a fault, halt, OOM or wrong backend.
"""
import collections
import os
import pathlib
import re
import resource
import subprocess
import sys
import threading
import time

import bench
import console
import gate1
import metal
import parity
import progress
import run

BIN = run.LAB.parent / "deps/b7/server/bin"
PACE = dict(bench.LOW, GGML_VK_PACE_HEAVY_GRAPHS="1", GGML_VK_PACE_BUDGET_US=str(bench.BUDGET_US))


def watched():
    """Check the lab console and governor without taking over another run."""
    state = run.http_json(f"http://127.0.0.1:{console.PORT}/state", timeout=5)
    if progress.state:
        if state["status"] != "running" or state["started"] != progress.state["started"]:
            raise RuntimeError("lab console is not following this run")
        models = run.http_json(bench.INSTALLED + "/v1/models", timeout=5)["data"]
        if any(m["status"]["value"] != "unloaded" for m in models):
            raise RuntimeError("router no longer unloaded")
    else:
        overrides = [k for k in os.environ if k.startswith(("GGML_", "LLAMA_ARG_", "HK_"))
                     or k in ("A3I_B7_QUEUE", "A3I_PLACEMENT")]
        if overrides:
            raise RuntimeError(f"unset overrides: {overrides}")
        if state["status"] not in ("waiting", "ended", "stopped"):
            raise RuntimeError("lab console is not idle")
    # Ask for active requests without copying the last 500 completions.
    if run.http_json(f"{bench.INSTALLED}/a3i/requests?since={2**64 - 1}", timeout=5)["active"]:
        raise RuntimeError("governor has active requests")


def overlay(data, expected, root, patch, *files):
    """Keep the checked driver, replace only the backend with the separately built overlay."""
    control = data["control_build"] = data["build"]
    build = data["build"] = (root / "build.txt").read_text().splitlines()
    patches = [line for line in control if line.endswith(".patch")]
    if build[0] != control[0] or build[1:1 + len(patches)] != patches:
        raise RuntimeError("overlay differs from the B7 control revision or patch stack")
    hashes = {}
    for line in build[1:]:
        digest, name = line.split("  ")
        path = run.LAB.parent / name
        if path in hashes or run.sha256(path) != digest:
            raise RuntimeError(f"duplicate or mismatched build input: {name}")
        hashes[path] = digest
    backend = root / "bin/libggml-vulkan.so"
    for path in (run.LAB / "perop" / patch, backend, *(root / f for f in files)):
        if path not in hashes:
            raise RuntimeError(f"missing from overlay build: {path}")
    del expected[str(BIN / backend.name)]
    expected[str(backend)] = hashes[backend]


def preflight(requests):
    """Shared private-lab interlocks; no dependency on a particular build or model."""
    if parity.PREEMPTION not in pathlib.Path("/proc/cmdline").read_text():
        sys.exit("B7: needs compute preemption")
    if bench.ICD or any(k in os.environ for k in ("VK_DRIVER_FILES", "VK_ADD_DRIVER_FILES", "VK_ICD_FILENAMES",
                                                 "GGML_VK_PACE_CTL", "GGML_VK_B7_TRACE", "A3I_EVENTS",
                                                 "GGML_VK_DISABLE_COOPMAT", "HK_CDM_BARRIER_MASK", "HK_PERFTEST")):
        sys.exit("B7: unset driver, trace, event and pace overrides before starting")
    if any(m["status"]["value"] != "unloaded" for m in run.http_json(bench.INSTALLED + "/v1/models")["data"]):
        sys.exit("B7: unload the router's model through the governor first")
    progress.plan(requests)
    run.POWER = run.Power()
    ac = pathlib.Path("/sys/class/power_supply/macsmc-ac/online").read_text().strip()
    return dict(boot=run.boot_state(), gpu_timeouts=bench.gpu_timeouts(), power="AC" if ac == "1" else "battery",
                runs=[])


def conditions(requests):
    data = preflight(requests)
    data["build"] = (BIN.parent / "build.txt").read_text().splitlines()
    return data


def check(data):
    boot = run.boot_state()
    bench.check_arm(data["boot"], boot)
    if bench.gpu_timeouts() > data["gpu_timeouts"]:
        raise RuntimeError("GPU fault or timeout")
    return boot


def mapped(pid, expected=None):
    libs = run.mapped(pid)
    wanted = expected if expected is not None else (str(BIN / "libggml-vulkan.so"), "/usr/lib64/libvulkan_asahi.so")
    if set(libs) != set(wanted) or not all(libs.values()) or (expected is not None and libs != expected):
        raise RuntimeError(f"unexpected backend or driver: {libs}")
    return libs


def capture(data, name, record, fn):
    def busy():
        children = resource.getrusage(resource.RUSAGE_CHILDREN)
        return bench.busy_seconds() - children.ru_stime - children.ru_utime

    progress.note(f"{data.get('model_name', 'Qwen3.8')}: {name}")
    start, other = time.monotonic(), busy()
    row = dict(name=name, started=time.strftime("%FT%T%z"))
    data["runs"].append(row)
    try:
        fn(row)
        row["boot"] = check(data)
    except Exception as e:
        row.update(error=str(e), boot=run.boot_state())
        raise
    finally:
        end = time.monotonic()
        row.update(wall_s=round(end - start, 2), power=run.POWER.within(start, end),
                   other_cpu_cores=round((busy() - other) / (end - start), 2),
                   gpu_timeouts=bench.gpu_timeouts() - data["gpu_timeouts"])
        run.save(record, data)


def backend_ops(data, row, mode, path, names, output, settings, expected=None, bin_dir=BIN, op=None):
    """Run the ordered list once. Sample the actual libraries while the harness is alive."""
    cmd = [bin_dir / "test-backend-ops", mode, "-b", "Vulkan0", "--test-file", path]
    if op:
        cmd.extend(["-o", op])
        row["command"] = list(map(str, cmd))
    # Keep pacing warnings and diagnostic dispatches out of the result lines.
    with output.open("w") as out, output.with_suffix(".stderr").open("w") as err, \
            subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=err, text=True,
                             env=dict(os.environ, **settings)) as proc:
        timer = threading.Timer(600, proc.kill)
        timer.start()
        try:
            n = 0
            for line in proc.stdout:
                out.write(line)
                if not line.startswith("  ") or "(name=" not in line:
                    continue
                if not n:
                    row["mapped"] = mapped(proc.pid, expected)
                    row["cpu"] = run.mapped(proc.pid, ("libggml-cpu-",))
                if n >= len(names) or f"(name={names[n]}," not in line:
                    raise RuntimeError(f"unexpected result at {n}: {line}")
                n += 1
                if n % 10 == 0 or n == len(names):
                    check(data)
                    msg = f"{row['name']}: {n}/{len(names)} shapes"
                    progress.note(msg)
                    print(time.strftime("%T"), msg, flush=True)
            row.update(exit=proc.wait(), shapes=n)
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
    if row["exit"] or n != len(names):
        raise RuntimeError(f"exit {row['exit']}, {n}/{len(names)} shapes; see {output}")


def operations(path, names, log, ansi):
    data = conditions(0)
    settings = dict(PACE, A3I_TEST_MAX_REPEATS="32", TEST_ARG_PARALLEL_WORKERS="1", LD_LIBRARY_PATH=str(BIN))
    data.update(env=settings, ops=len(names))
    for mode in ("test", "perf"):
        output = log if mode == "perf" else log.with_suffix(".test.log")

        def measure(row):
            backend_ops(data, row, mode, path, names, output, settings)
            if mode == "test":
                lines = ansi.sub("", output.read_text()).splitlines()
                row["passed"] = sum(line.endswith("): OK") for line in lines)
                row["unsupported"] = [line for line in lines if "): not supported" in line]
                if row["passed"] + len(row["unsupported"]) != len(names):
                    raise RuntimeError(f"missing CPU verdict; see {output}")

        capture(data, mode, log.stem + "-conditions", measure)


def assignments(path, split_by_type):
    graphs = []
    for line in path.read_text().splitlines():
        if line.startswith("graph "):
            graph = dict(splits=int(line.split()[1]), devices={}, products={})
            graphs.append(graph)
            continue
        device, op, weight, m, n, k = line.split()
        name = f"{op} {weight}" if op in split_by_type else op
        graph["devices"].setdefault(device, collections.Counter())[name] += 1
        if op == "MUL_MAT":
            graph["products"].setdefault(device, collections.Counter())[f"{weight} {m}x{n}x{k}"] += 1
    return graphs


def placement(model, width, split_by_type):
    data = conditions(2)
    data["model"] = model
    for setup in ("gpu", "hybrid"):
        path = run.RES / f"{setup}.nodes"
        _, v = bench.variant(model, f"{setup}:setup={setup},c=8192")
        v.update(lib=str(BIN.parent), A3I_PLACEMENT=str(path), args="--no-warmup+--ctx-checkpoints+0")

        def request(row):
            row["spec"] = v
            with bench.server(model, f"placement-{setup}", v) as srv:
                try:
                    check(data)
                    row["mapped"] = mapped(srv.pid)
                    gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
                    prompt = metal.long_tokens(model, width)
                    path.write_text("")  # exclude all load-time probes
                    reply = run.http_json(gate1.URL + "/completion", dict(prompt=prompt, temperature=0,
                        n_predict=2, ignore_eos=True, cache_prompt=False, return_tokens=True), timeout=120)
                    row.update(tokens=reply["tokens"], timings=reply["timings"])
                    progress.step()
                finally:
                    if gate1.CTL.exists():
                        gate1.pace_set(0, 0, 0)
            prompt, generation = assignments(path, split_by_type)
            row.update(prompt=prompt, generation=generation)
            if row["timings"]["prompt_n"] != width or row["timings"]["predicted_n"] != 2:
                raise RuntimeError("unexpected placement request length")
            for graph, expected in ((prompt, {width, 1}), (generation, {1})):
                widths = {int(key.split()[1].split("x")[1]) for ops in graph["products"].values() for key in ops}
                if widths != expected:
                    raise RuntimeError(f"unexpected product widths: {widths}")
            print(setup, [g["devices"] for g in (prompt, generation)], flush=True)

        capture(data, setup, "placement", request)
