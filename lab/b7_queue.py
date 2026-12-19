#!/usr/bin/env python3
"""One authorised queue/presentation trace: python3 b7_queue.py LABEL [--cdm [--cycle]]

Default: Fedora. --cdm: private PR and native command timestamps.

Open the governor dashboard and lab console, unload the idle router and
restore it afterwards. Keep both small Wayland windows visible. No retries.
No speed bar. Require the counts and presentation coverage in b7_stats.py.
"""
import contextlib
import gzip
import re
import shutil
import signal
import socket
import subprocess
import sys
import time

import b7_cdm
import b7_cycle
import b7_profile
import b7_stats
import b7_turn
import bench
import gate1
import gate2
import metal
import parity
import progress
import run

MODEL = b7_turn.MODEL
TRACE = run.LAB.parent / "deps/b7/trace"


def arm(data, variant):
    spec, expected = b7_turn.arms()[variant]
    del spec["GGML_VK_B7_TRACE"]
    # Start disabled even if the server fails before gate1.server yields.
    spec.update(lib=str(TRACE), args="--no-warmup+-lv+4", tokens="512", n="96",
                GGML_VK_PACE_BUDGET_US="0", A3I_B7_QUEUE=str(run.RES / "queue"))
    b7_profile.overlay(data, expected, TRACE, "b7-queue.patch", "bin/llama-server", "frames")
    if variant == "coop8":
        b7_cdm.instrument(data, spec, expected)
    return spec, expected


def now_us():
    return time.monotonic_ns() // 1000


def idle(data, row, probe, frames):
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
    b7_profile.watched()
    b7_profile.check(data)
    if probe.poll() is not None or frames.stat().st_size == size or run.GEARS.proc.poll() is not None or not row["gears"]:
        raise RuntimeError("lost presentation feedback or es2gears")


def sample(row, srv):
    progress.note(f"{row['name']}: 512 uncached tokens in, 96 out. LOW, 8 ms on heavy graphs, zero gap.")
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


def lab_free():
    # gate1.server unlinks the lab control on entry. Don't take over a busy lab.
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", run.PORT))


@contextlib.contextmanager
def observe(data, row, frames):
    """One loaded idle period and one request, with both Wayland probes visible."""
    cmd = [b7_cycle.PROBE, run.RES / "cycles"] if "cycle" in data else [TRACE / "frames"]
    with gate1.desktop(None), frames.open("xb") as out, frames.with_suffix(".log").open("xb") as err, \
            subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=out, stderr=err) as probe:
        row["gears"] = run.GEARS.windows
        try:
            signal.alarm(180)
            idle(data, row, probe, frames)
            yield
            if probe.poll() is not None or run.GEARS.proc.poll() is not None:
                raise RuntimeError("frame probe or es2gears exited during request")
        finally:
            signal.alarm(0)
            try:
                probe.communicate(timeout=5)  # EOF flushes the final presentations
            finally:
                if probe.poll() is None:
                    probe.kill()
        if probe.returncode:
            raise RuntimeError(f"frame probe exited {probe.returncode}")


def archive(path):
    if path.exists():
        with path.open("rb") as src, gzip.open(path.with_suffix(".gz"), "xb") as dst:
            shutil.copyfileobj(src, dst)
        path.unlink()


def measure(data, row, variant, spec, expected):
    row.update(variant=variant, spec=spec, mem_available_before_gb=bench.mem_available_gb())
    b7_profile.watched()
    lab_free()
    with bench.server(MODEL, row["name"], spec) as srv:
        row["mapped"] = b7_profile.mapped(srv.pid, expected)
        log = run.RES / f"gate1-{MODEL}-{row['name']}.log"
        text = log.read_text()
        if "queue global priority LOW" not in text or "offloaded 66/66 layers to GPU" not in text:
            raise RuntimeError(f"LOW queue or full offload not confirmed in {log}")
        if variant == "coop8" and run.mapped(srv.pid, ("cdm.so",)) != {str(b7_cdm.LIB): data["cdm"]["library"]}:
            raise RuntimeError("native clock library not mapped")
        b7_profile.check(data)
        with observe(data, row, run.RES / "frames"):
            with b7_cdm.recording() if variant == "coop8" else contextlib.nullcontext():
                sample(row, srv)


def interrupt(signum, frame):
    raise RuntimeError(f"B7 stopped by {signal.Signals(signum).name}")
def main(label, variant, cycle):
    parity.register(MODEL)
    run.RES = run.LAB / "results/b7" / label
    run.RES.mkdir(parents=True)
    data = dict(model=MODEL)
    for sig in (signal.SIGALRM, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, interrupt)
    try:
        signal.alarm(180)
        b7_profile.watched()
        data.update(b7_profile.conditions(1))
        spec, expected = arm(data, variant)
        if cycle:
            data["cycle"] = b7_cycle.build()
        progress.note("Checking Qwen3.8 files before the queue trace")
        data.update(files=parity.check_files(MODEL), machine=parity.machine(), corpus_sha256=run.sha256(metal.LONG),
                    products_sha256=run.sha256(b7_turn.PRODUCTS))
        b7_profile.check(data)
        signal.alarm(0)  # gate1.server has its own load and shutdown deadlines
        try:
            b7_profile.capture(data, f"queue-{variant}", "smoke", lambda row: measure(data, row, variant, spec, expected))
        finally:
            for stem in ("queue", "frames", "cdm", "cycles"):
                archive(run.RES / stem)
        b7_stats.report(data["runs"][0])
        if cycle:
            b7_cycle.report(run.RES)
    except (Exception, SystemExit) as e:
        signal.alarm(0)
        data["error"] = f"{type(e).__name__}: {e}"
        run.save("smoke", data)
        raise


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[2:] not in ([], ["--cdm"], ["--cdm", "--cycle"]) or not re.fullmatch(r"\w[\w-]*", sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1], "coop8" if sys.argv[2:] else "system", "--cycle" in sys.argv)
