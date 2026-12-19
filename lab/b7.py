#!/usr/bin/env python3
"""B7 correctness only: python3 b7.py LABEL [--server] → results/b7/LABEL/

After honeykrisp.py and b7-server. Leave the installed governor up, router empty,
and dashboard open. Small f16 first, then Gemma's quantized gate and two attention
shapes. Require CPU agreement, exact mapped libraries and dispatched shader paths.
--server also checks a short greedy answer and B6 telemetry on the PR and Fedora.
No perf mode. Stop at the first failure, GPU halt, fault or OOM.
"""
from collections import Counter
import gzip
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time

import bench
import gate1
import gate2
import honeykrisp
import mesa
import parity
import perop
import progress
import run

ROOT = honeykrisp.ROOT
BIN = ROOT / "server/bin"
SMALL = ["-o", "MUL_MAT", "-p", "type_a=f16,type_b=f32,m=100,n=128,k=32,"]
EXPORTED = ["-o", "MUL_MAT,FLASH_ATTN_EXT", "-p", "name=(ffn_gate-0|node_1208|node_32),",
            "--test-file", str(perop.OPS / "small.ops")]


def variants(build):
    # The overlay already sets the eight-warp tile. A2's GGML_VK_WT_* are for
    # tiles-env.patch, which is deliberately absent from this server.
    arms = mesa.variants(pathlib.Path(build["prefix"]))
    backend = BIN / "libggml-vulkan.so"
    backend_sha = run.sha256(backend)
    for name in ("base", "scalar", "coop8", "system"):
        prefix, settings = arms[name]
        v = dict(lib=str(BIN.parent), MESA_SHADER_CACHE_DIR=str(ROOT / "cache"), GGML_VK_B7_TRACE="1")
        if name == "system":  # No override: prove the default loader finds Fedora.
            lib = json.loads((prefix / mesa.ICD).read_text())["ICD"]["library_path"]
            if lib != "/usr/lib64/libvulkan_asahi.so":
                raise RuntimeError(f"unexpected Fedora ICD: {lib}")
            expected = {lib: run.sha256(lib)}
        else:
            driver = build["drivers"][prefix.name]
            if honeykrisp.driver(prefix) != driver:
                raise RuntimeError(f"{prefix}: not the recorded build")
            v["VK_DRIVER_FILES"] = driver["icd"]
            expected = {driver["library"]: driver["sha256"]}
        if "GGML_VK_DISABLE_COOPMAT" in settings:
            v["GGML_VK_DISABLE_COOPMAT"] = settings["GGML_VK_DISABLE_COOPMAT"]
        expected[str(backend)] = backend_sha
        yield name, v, expected


def dispatch(text, matrix, exported):
    traces = re.findall(r"b7: dispatch (\S+) ([^\n]+)", text)
    products = [s for name, s in traces if name.startswith("matmul_")]
    attention = [s for name, s in traces if name.startswith("flash_attn_")]
    path, tile = ("coopmat", "8x8x8") if matrix else ("scalar", "4x4x1")
    block = 32 if exported else 16
    want = f"path={path} threads=256 block=64x64x{block} warp=16x32 tile={tile} subgroup=32 "
    if not products or not all(s.startswith(want) for s in products):
        raise RuntimeError(f"expected {want}, saw {products}")
    if exported and (len(attention) < 2 or not all(s.startswith("path=scalar ") for s in attention)):
        raise RuntimeError(f"missing or non-scalar attention: {attention}")
    return traces


def check_ops(row, stem, env, expected, matrix, exported):
    dump = matrix and not exported
    if dump:
        env = dict(env, AGX_MESA_DEBUG="shaders,shaderdb", MESA_SHADER_CACHE_DISABLE="true")
    args = EXPORTED if exported else SMALL
    cmd = [BIN / "test-backend-ops", "test", "-b", "Vulkan0", *args]
    log = run.RES / (stem + (".log.gz" if dump else ".log"))
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env) as p:
        timer = threading.Timer(60, p.kill)
        timer.start()
        try:
            with (gzip.open if dump else open)(log, "wb") as f:
                for line in p.stdout:
                    f.write(line)
                    if b"queue global priority LOW" in line:
                        row["mapped"] = run.mapped(p.pid)
            row["exit"] = p.wait()
        finally:
            timer.cancel()
    if row["exit"] or row.get("mapped") != expected:
        raise RuntimeError(f"exit {row['exit']} or wrong driver/backend: {row.get('mapped')}")
    with (gzip.open if dump else open)(log, "rt") as f:
        text = perop.ANSI.sub("", f.read())
    n = 3 if exported else 1
    if f"  {n}/{n} tests passed" not in text or "Backend Vulkan0: OK" not in text:
        raise RuntimeError(f"expected {n} CPU matches, see {log}")
    row.update(passed=n, dispatch=dispatch(text, matrix, exported))
    if dump:
        row["native"] = Counter(re.findall(r"^\s*[0-9a-f]+: [0-9a-f]+\s+(simd_matrix_fmadd\d+)", text, re.M))
        if not row["native"]:
            raise RuntimeError("no native matrix multiply-add in the disassembly")


def server(row, name, v, expected):
    # Only bench.server sees the ICD. The lab governor shares the events socket
    # and gate1's separate pace file, never the installed governor's channels.
    # common_log_default_callback maps GGML_LOG_INFO to trace (4), not info (3).
    with bench.server("small", name, dict(v, args="--no-warmup+-lv+4")) as srv:
        try:
            row["mapped"] = run.mapped(srv.pid)
            if row["mapped"] != expected:
                raise RuntimeError(f"wrong server libraries: {row['mapped']}")
            with gate2.governor(name):
                url = f"http://127.0.0.1:{gate2.GOVERNOR_PORT}"
                body = dict(prompt=parity.prompt_text(512), temperature=0, n_predict=4, return_tokens=True)
                row["tokens"] = run.http_json(url + "/completion", body, timeout=60)["tokens"]
                progress.step()
                row["b6"], = run.http_json(url + "/a3i/requests")["requests"]
                if not row["tokens"] or not {"capacity", "matched", "reused", "checkpoints"} <= row["b6"].keys():
                    raise RuntimeError("missing answer or B6 server observations")
        finally:
            if gate1.CTL.exists():
                gate1.pace_set(0, 0, 0)
    log = (run.RES / f"gate1-small-{name}.log").read_text()
    row["shaders"] = sorted(set(re.findall(r"b7: dispatch (\S+) path=(\w+)", log)))
    products = {path for s, path in row["shaders"] if s.startswith("matmul_")}
    attention = {path for s, path in row["shaders"] if s.startswith("flash_attn_")}
    if products != {"coopmat" if name == "coop8" else "scalar"} or attention != {"scalar"}:
        raise RuntimeError(f"unexpected server paths: products {products}, attention {attention}")


def main(label, with_server):
    if parity.PREEMPTION not in pathlib.Path("/proc/cmdline").read_text():
        sys.exit("b7.py: needs compute preemption")
    for key in ("VK_DRIVER_FILES", "VK_ICD_FILENAMES", "VK_ADD_DRIVER_FILES", "BENCH_ICD",
                "GGML_VK_DISABLE_COOPMAT", "GGML_VK_PACE_CTL", "A3I_EVENTS"):
        if key in os.environ:
            sys.exit(f"b7.py: unset {key} first")
    if any(m["status"]["value"] != "unloaded" for m in run.http_json(bench.INSTALLED + "/v1/models")["data"]):
        sys.exit("b7.py: unload the router's model through the governor first")
    build = json.loads((ROOT / "drivers.json").read_text())
    arms = list(variants(build))
    run.RES = run.LAB / "results/b7" / label
    run.RES.mkdir(parents=True)
    data = dict(build=build, server=(ROOT / "server/build.txt").read_text().splitlines(),
                machine=parity.machine(), runs=[])
    ac = pathlib.Path("/sys/class/power_supply/macsmc-ac/online").read_text().strip()
    data["machine"]["power"] = "AC" if ac == "1" else "battery"
    progress.plan(2 if with_server else 0)
    power = run.Power()
    faults = bench.gpu_timeouts()

    def cell(name, v, phase, fn, *args):
        stem = f"{name}-{phase}"
        progress.note(f"B7 {stem}: correctness only")
        row = dict(variant=name, env=v, phase=phase)
        data["runs"].append(row)
        busy, own, start = bench.busy_seconds(), mesa.cpu_time(), time.monotonic()
        try:
            fn(row, *args)
        except Exception as e:
            row["error"] = str(e)
        end = time.monotonic()
        other = (bench.busy_seconds() - busy - (mesa.cpu_time() - own)) / (end - start)
        row.update(other_cpu_cores=round(other, 2), power=power.within(start, end),
                   boot=run.boot_state(), gpu_timeouts=bench.gpu_timeouts() - faults)
        (run.RES / "smoke.json").write_text(json.dumps(data, indent=1) + "\n")
        bench.check_arm(data["machine"]["boot"], row["boot"])
        if row["gpu_timeouts"] or "error" in row:
            sys.exit(f"{stem}: {row.get('error', 'GPU fault')}")
        print(stem, "OK", flush=True)
        return row

    for name, v, expected in arms:
        env = dict(os.environ, **bench.LOW, LD_LIBRARY_PATH=str(BIN), GGML_VK_PACE_BUDGET_US=str(bench.BUDGET_US),
                   GGML_VK_PACE_HEAVY_GRAPHS="1", **{k: val for k, val in v.items() if k.isupper()})
        for phase in ("small", "exported"):
            cell(name, v, phase, check_ops, f"{name}-{phase}", env, expected, name == "coop8", phase == "exported")
    if with_server:
        gate2.PATTERN = (bench.BUDGET_US, 0, 0)
        with tempfile.TemporaryDirectory() as tmp:
            os.environ["A3I_EVENTS"] = f"{tmp}/events"
            answers = [cell(name, v, "server", server, name, v, expected)["tokens"]
                       for name, v, expected in arms if name in ("coop8", "system")]
            if answers[0] != answers[1]:
                sys.exit(f"greedy answers differ: {answers}")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or not re.fullmatch(r"[\w-]+", sys.argv[1]) or sys.argv[2:] not in ([], ["--server"]):
        sys.exit(__doc__)
    main(sys.argv[1], len(sys.argv) == 3)
