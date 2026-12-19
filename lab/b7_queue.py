#!/usr/bin/env python3
"""One authorised Fedora queue/presentation smoke: python3 b7_queue.py LABEL

Open the governor dashboard and lab console, unload the idle router and
restore it afterwards. Keep both small Wayland windows visible. No retries.
No speed bar. Require the counts and presentation coverage in b7_stats.py.
"""
import gzip
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

import b7_profile
import b7_stats
import b7_turn
import bench
import console
import gate1
import gate2
import metal
import parity
import progress
import run

MODEL = b7_turn.MODEL
TRACE = run.LAB.parent / "deps/b7/trace"
KIND = "queue-system"


def arm(data):
    spec, expected = b7_turn.arms()["system"]
    del spec["GGML_VK_B7_TRACE"]
    # Start disabled even if the server fails before gate1.server yields.
    spec.update(lib=str(TRACE), args="--no-warmup+-lv+4", tokens="512", n="96",
                GGML_VK_PACE_BUDGET_US="0", A3I_B7_QUEUE=str(run.RES / "queue"))
    control = data["control_build"] = data["build"]
    build = data["build"] = (TRACE / "build.txt").read_text().splitlines()
    patches = [line for line in control if line.endswith(".patch")]
    if build[0] != control[0] or build[1:1 + len(patches)] != patches:
        raise RuntimeError("trace build differs from the B7 control revision or patch stack")
    hashes = {}
    for line in build[1:]:
        digest, name = line.split("  ")
        path = run.LAB.parent / name
        if path in hashes or run.sha256(path) != digest:
            raise RuntimeError(f"duplicate or mismatched trace input: {name}")
        hashes[path] = digest
    backend = TRACE / "bin/libggml-vulkan.so"
    for path in (run.LAB / "perop/b7-queue.patch", TRACE / "bin/llama-server", TRACE / "frames", backend):
        if path not in hashes:
            raise RuntimeError(f"missing from trace build: {path}")
    del expected[str(b7_profile.BIN / backend.name)]  # keep the product-checked Fedora hash
    expected[str(backend)] = hashes[backend]
    return spec, expected


def watched():
    state = run.http_json(f"http://127.0.0.1:{console.PORT}/state", timeout=5)
    if progress.state:
        if state["status"] != "running" or state["started"] != progress.state["started"]:
            raise RuntimeError("lab console is not following this run")
        models = run.http_json(bench.INSTALLED + "/v1/models", timeout=5)["data"]
        if any(m["status"]["value"] != "unloaded" for m in models):
            raise RuntimeError("router no longer unloaded")
    elif state["status"] not in ("waiting", "ended", "stopped"):
        raise RuntimeError("lab console is not idle")
    # Ask for active requests without copying the last 500 completions.
    if run.http_json(f"{bench.INSTALLED}/a3i/requests?since={2**64 - 1}", timeout=5)["active"]:
        raise RuntimeError("governor has active requests")


def now_us():
    return time.monotonic_ns() // 1000


def sample(data, row, srv, probe, frames):
    metal.long_tokens(MODEL, int(row["spec"]["tokens"]))  # /tokenize only, outside the sample
    # Wait for actual feedback (stdout is block-buffered), not just window creation.
    deadline = time.monotonic() + 10
    while not frames.stat().st_size:
        if probe.poll() is not None or time.monotonic() >= deadline:
            raise RuntimeError("no presentation feedback")
        time.sleep(0.1)
    size = frames.stat().st_size
    progress.note("Idle with model loaded. Keep the probe and es2gears visible.")
    row["idle_start_us"] = now_us()
    row["idle_power"] = bench.idle_power()
    row["idle_end_us"] = now_us()
    watched()
    b7_profile.check(data)
    if probe.poll() is not None or frames.stat().st_size == size or run.GEARS.proc.poll() is not None or not row["gears"]:
        raise RuntimeError("lost presentation feedback or es2gears")
    progress.note("Fedora: 512 uncached tokens in, 96 out. LOW, 8 ms on heavy graphs, zero gap.")
    before = gate1.pace_read()
    try:
        gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
        row["start_us"] = now_us()
        try:
            row["request"] = bench.request(MODEL, srv.pid, run.PORT, row["spec"])
        finally:
            row.update(end_us=now_us(), **gate2.pace_counts(before))
    finally:
        gate1.pace_set(0, 0, 0)
    progress.step()
    t = row["request"]["timings"]
    if (t["cache_n"], t["prompt_n"], t["predicted_n"]) != (0, 512, 96):
        raise RuntimeError(f"cached or incomplete request: {t}")
    if probe.poll() is not None or run.GEARS.proc.poll() is not None:
        raise RuntimeError("frame probe or es2gears exited during request")


def measure(data, row, spec, expected):
    row.update(variant="system", spec=spec, mem_available_before_gb=bench.mem_available_gb())
    watched()
    # gate1.server unlinks the lab control on entry. Don't take over a busy lab.
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", run.PORT))
    with bench.server(MODEL, KIND, spec) as srv:
        row["mapped"] = b7_profile.mapped(srv.pid, expected)
        log = run.RES / f"gate1-{MODEL}-{KIND}.log"
        if "queue global priority LOW" not in log.read_text():
            raise RuntimeError(f"LOW queue not confirmed in {log}")
        b7_profile.check(data)
        frames = run.RES / "frames"
        with gate1.desktop(None), frames.open("xb") as out, (run.RES / "frames.log").open("xb") as err, \
                subprocess.Popen([TRACE / "frames"], stdin=subprocess.PIPE, stdout=out, stderr=err) as probe:
            row["gears"] = run.GEARS.windows
            try:
                signal.alarm(180)
                sample(data, row, srv, probe, frames)
            finally:
                signal.alarm(0)
                try:
                    probe.communicate(timeout=5)  # EOF flushes the final presentations
                finally:
                    if probe.poll() is None:
                        probe.kill()
            if probe.returncode:
                raise RuntimeError(f"frame probe exited {probe.returncode}")


def interrupt(signum, frame):
    raise RuntimeError(f"B7 stopped by {signal.Signals(signum).name}")


def main(label):
    parity.register(MODEL)
    run.RES = run.LAB / "results/b7" / label
    run.RES.mkdir(parents=True)
    data = dict(model=MODEL)
    for sig in (signal.SIGALRM, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, interrupt)
    try:
        signal.alarm(180)
        overrides = [k for k in os.environ if k.startswith(("GGML_", "LLAMA_ARG_", "HK_"))
                     or k in ("A3I_B7_QUEUE", "A3I_PLACEMENT")]
        if overrides:
            raise RuntimeError(f"unset overrides: {overrides}")
        watched()
        data.update(b7_profile.conditions(1))
        spec, expected = arm(data)
        progress.note("Checking Qwen3.8 files before the queue trace")
        data.update(files=parity.check_files(MODEL), machine=parity.machine(), corpus_sha256=run.sha256(metal.LONG),
                    products_sha256=run.sha256(b7_turn.PRODUCTS))
        b7_profile.check(data)
        signal.alarm(0)  # gate1.server has its own load and shutdown deadlines
        try:
            b7_profile.capture(data, KIND, "smoke", lambda row: measure(data, row, spec, expected))
        finally:
            for path in (run.RES / "queue", run.RES / "frames"):
                if path.exists():
                    with path.open("rb") as src, gzip.open(path.with_suffix(".gz"), "xb") as dst:
                        shutil.copyfileobj(src, dst)
                    path.unlink()
        b7_stats.report(data["runs"][0])
    except (Exception, SystemExit) as e:
        signal.alarm(0)
        data["error"] = f"{type(e).__name__}: {e}"
        run.save("smoke", data)
        raise


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"[\w-]+", sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1])
