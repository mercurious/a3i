#!/usr/bin/env python3
"""B7: python3 b7_speed.py LABEL    results/b7/LABEL/speed.json

Only with approval, both dashboards, an empty router and both probes visible.
Four fresh all-GPU Qwen3.8 servers, same qualified PR build, no tracing.
Pursue only at >=5% faster server generation in both orders. Report desktop
separately: 118 FPS worst whole window; this is not the Chrome gate.
"""
from concurrent.futures import ThreadPoolExecutor
import contextlib
from itertools import pairwise
import json
import re
import signal
import socket
import sys
import tempfile
import time

import b7_profile
import b7_qualify
import b7_queue
import b7_stats
import bench
import gate1
import gate2
import metal
import parity
import progress
import run

MODEL = b7_qualify.MODEL
RESULTS = run.LAB / "results/b7"
QUALIFY = RESULTS / "qwen38-qualify/qualify.json"
ORDERS = (("default", "packed"), ("packed", "default"))
GUARD_US = 20000


def arms(data):
    variants, expected = b7_qualify.arms(data)
    q = json.loads(QUALIFY.read_text())
    if (not q["agreement"] or q["first_difference"] is not None or q["model"] != MODEL
            or any(q[key] != data[key] for key in ("build", "driver", "files", "prior_sha256"))
            or any("error" in r or r["mapped"] != expected for r in q["runs"])):
        raise ValueError("not the qualified §4.65 build, driver, model or agreement")
    default, packed, a, b = q["runs"]
    if (a["tokens"] != b["tokens"] or len(a["tokens"]) != 27 or a["text"] != b["text"]
            or a["request"] != b["request"]):
        raise ValueError("missing §4.65 greedy agreement")
    for name, cpu, greedy in (("default", default, a), ("packed", packed, b)):
        v = variants[name]
        v.update(args="--no-warmup+-lv+4", GGML_VK_PACE_BUDGET_US="0")
        enabled = name == "packed"
        if (cpu["name"] != f"layouts-{name}" or cpu["exit"] or cpu["shapes"] != 17
                or greedy["name"] != f"greedy-{name}" or greedy["spec"] != v or greedy["stop_type"] != "eos"
                or greedy["decode_q5"] != 5174 or ([b7_qualify.MODULE + "_packed", "scalar"] in greedy["shaders"]) != enabled
                or ("GGML_VK_B7_Q5_PACKED" in v) != enabled):
            raise ValueError(f"{name}: not the qualified q5_K path")
        del v["GGML_VK_B7_TRACE"]
        v.update(tokens="512", n="96")
    trace = json.loads((RESULTS / "qwen38-queue/smoke.json").read_text())
    data.update(qualify_sha256=run.sha256(QUALIFY), corpus_sha256=run.sha256(metal.LONG),
                probe_sha256=run.sha256(b7_queue.TRACE / "frames"))
    if (data["corpus_sha256"] != trace["corpus_sha256"] or bench.BUDGET_US != 8000
            or f"{data['probe_sha256']}  deps/b7/trace/frames" not in trace["build"]):
        raise ValueError("workload, budget or probe differs from §4.62")
    return variants, expected


@contextlib.contextmanager
def receive(sock, row):
    """Drain independently of HTTP. The server sends finished before queuing its final response."""
    packets = []

    def drain():
        while packet := sock.recv(8192):
            packets.append((b7_queue.now_us(), packet))

    with ThreadPoolExecutor(max_workers=1) as pool:
        reader = pool.submit(drain)
        try:
            yield
        finally:
            sock.sendto(b"", sock.getsockname())  # FIFO sentinel behind any unread events
            reader.result()
            row["events"] = [dict(received_us=at, **json.loads(packet)) for at, packet in packets]


def boundaries(row):
    """B6 receipt times, not GPU times. Never fill a lost boundary from HTTP timings."""
    t = row["timings"]
    if (t["cache_n"], t["prompt_n"], t["predicted_n"]) != (0, 512, 96):
        raise ValueError(f"cached or incomplete request: {t}")
    # 508 heavy, four light, sample 1 from prompt logits, then 95 light steps.
    if row["submits"] <= 0 or row["light_graphs"] != 96:
        raise ValueError("expected paced prompt, light tail and 95 light decode graphs")
    events = row["events"]
    if (any(e["request"] != row["request_id"] or not row["start_us"] <= e["received_us"] <= row["end_us"] for e in events)
            or any(a["received_us"] > b["received_us"] for a, b in pairwise(events))):
        raise ValueError("unexpected request ID or event clock")
    phases = [e["phase"] for e in events]
    if (len(events) < 7 or phases[:5] != ["queued", "queued", "reading", "reading", "reading"]
            or any(p != "generating" for p in phases[5:-1]) or phases[-1] != "finished"):
        raise ValueError(f"missing or misordered B6 phases: {phases}")
    # server-queue reports enqueue with input size, then server-context
    # reports admission with slot capacity and the time spent in the queue.
    queued, admitted, reading, wide, tail, first = events[:6]
    if (queued.get("input") != 512 or admitted.get("capacity") != 8192
            or admitted.get("queue_ms") != reading["queue_ms"]):
        raise ValueError("missing or misordered B6 enqueue and slot admission")
    last = events[-1]
    for e, count, generated in ((reading, 0, 0), (wide, 508, 0), (tail, 512, 0), (first, 512, 1), (last, 512, 96)):
        # If sample 1 was lost, the next generating packet carries only the count.
        if e["generated"] != generated or (e["capacity"], e["input"], e["reused"], e["read"]) != (8192, 512, 0, count):
            raise ValueError(f"unexpected B6 counts: {e}")
    if (any(e["checkpoints"] != [508] or e["read_ms"] != t["prompt_ms"] for e in (first, last))
            or any(not a["generated"] < b["generated"] <= 96 for a, b in pairwise(events[5:-1]))):
        raise ValueError("unexpected checkpoint, prompt time or sample order")
    # The server starts its clock after we start HTTP. Its two durations end
    # at samples 1 and 96, before their datagrams. Thus these residuals bound
    # receipt lag from above, including HTTP setup, queueing and scheduling.
    prompt_us, decode_us = (round(t[k] * 1000) for k in ("prompt_ms", "predicted_ms"))
    start, split, end = (e["received_us"] for e in (reading, first, last))
    bounds = [at - row["start_us"] - elapsed for at, elapsed in
              ((start, 0), (split, prompt_us), (end, prompt_us + decode_us))]
    if min(bounds) < 0 or max(bounds) > GUARD_US or not start < split < end:
        raise ValueError(f"B6 edges disagree with server timings: {bounds} us")
    return dict(reading_us=start, first_us=split, finished_us=end, lag_bounds_us=bounds, guard_us=GUARD_US)


def analyze(row, path):
    clock = row["clock"] = boundaries(row)
    frames, info = b7_stats.read_frames(path, row)
    if frames[-1][0] < 1000 * clock["finished_us"]:
        raise ValueError("feedback ended before finished")
    split = clock["first_us"]
    for name, start, end in (("idle", row["idle_start_us"], row["idle_end_us"]),
                             ("prompt", clock["reading_us"] + GUARD_US, split - GUARD_US),
                             ("decode", split + GUARD_US, clock["finished_us"] - GUARD_US)):
        _, phase = b7_stats.phase_frames(frames, row["gears"], name, start, end)
        if not phase["gears_fps_windows"]:
            raise ValueError(f"no whole es2gears window in {name}")
        phase["worst_fps"] = min(phase["gears_fps_windows"])
        info[name] = phase
    return info


def sample(data, row, pid, sock):
    spec = row["spec"]
    if "body" not in data:
        data["body"] = dict(prompt=metal.long_tokens(MODEL, int(spec["tokens"])), n_predict=int(spec["n"]),
                            ignore_eos=True, cache_prompt=False, stream=True)
    progress.note(f"{row['name']}: 512 uncached in, 96 out. No dispatch trace. Whole windows in speed.json.")
    before = gate1.pace_read()
    with receive(sock, row):
        busy, own = bench.busy_seconds(), run.cpu_seconds(pid)
        try:
            gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            row["start_us"] = b7_queue.now_us()
            row["timings"], _ = gate2.complete(run.PORT, data["body"], data["body"]["stream"], request_id=row["request_id"])
        finally:
            row["end_us"] = b7_queue.now_us()
            gate1.pace_set(0, 0, 0)
            row.update(gate2.pace_counts(before))
        wall = (row["end_us"] - row["start_us"]) / 1e6
        cpu = run.cpu_seconds(pid) - own
        row.update(server_cpu_cores=round(cpu / wall, 2), request_other_cpu_cores=round((bench.busy_seconds() - busy - cpu) / wall, 2),
                   server_rss_gb=run.rss_gb(pid), mem_available_gb=bench.mem_available_gb())
    progress.step()
    b7_profile.check(data)
    time.sleep(1.5)  # collect the last presentation and any whole FPS window still in the pipe


def check_log(path):
    text = " ".join(path.read_text().split())
    for marker in (f"loading model '{run.MODELS[MODEL]}'", "offloaded 66/66 layers to GPU", "queue global priority LOW",
                   "n_slots = 1, n_ctx_slot = 8192", "flash_attn = enabled", "context checkpoints enabled"):
        if marker not in text:
            raise ValueError(f"missing {marker} in {path}")
    if "b7:" in text:
        raise ValueError(f"unexpected dispatch or sample tracing in {path}")


def server_files(build):
    # /proc maps the versioned targets, not the symlinks in the build record.
    hashes = {name: digest for digest, name in (line.split("  ") for line in build[1:])}
    files = ("llama-server", "libllama-server-impl.so", "libllama.so", "libggml-base.so")
    return {str((b7_qualify.ROOT / "bin" / name).resolve()): hashes[f"deps/b7/qualify/bin/{name}"] for name in files}


def measure(data, row, variant, spec, expected):
    name = row["name"]
    frames = run.RES / f"frames-{name}"
    log = run.RES / f"gate1-{MODEL}-{name}.log"
    row.update(variant=variant, request_id=len(data["runs"]), mem_available_before_gb=bench.mem_available_gb())
    b7_queue.lab_free()
    with tempfile.TemporaryDirectory(dir=gate1.CTL.parent) as tmp, socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind(f"{tmp}/events")
        row["spec"] = dict(spec, A3I_EVENTS=sock.getsockname())
        with bench.server(MODEL, name, row["spec"]) as srv:
            row["mapped"] = b7_profile.mapped(srv.pid, expected)
            row["server_files"] = run.mapped(srv.pid, ("llama-server", "libllama-server-impl.", "libllama.", "libggml-base."))
            if row["server_files"] != server_files(data["build"]):
                raise ValueError("server or mapped libraries differ from §4.65")
            check_log(log)
            b7_profile.check(data)
            try:
                with b7_queue.observe(data, row, frames):
                    sample(data, row, srv.pid, sock)
            finally:
                b7_queue.archive(frames)
    check_log(log)
    row["frames"] = analyze(row, frames.with_suffix(".gz"))
    t = row["timings"]
    print(f"{name}: prompt {t['prompt_per_second']:.2f}, generation {t['predicted_per_second']:.3f} t/s", flush=True)
    for phase in ("idle", "prompt", "decode"):
        f = row["frames"][phase]
        if phase != "idle":
            f["power"] = run.POWER.within(f["start_us"] / 1e6, f["end_us"] / 1e6)
        p = f["presentations"]
        print(f"  {phase}: worst {f['worst_fps']} FPS; {p['late']} late, {p['long']} long / {p['intervals']}", flush=True)


def main(label):
    parity.register(MODEL)
    run.RES = RESULTS / label
    run.RES.mkdir(parents=True)
    data = dict(model=MODEL, orders=ORDERS, generation_speedup=[], clock="B6 CLOCK_MONOTONIC receipt us")
    for sig in (signal.SIGALRM, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, b7_queue.interrupt)
    try:
        signal.alarm(180)
        b7_profile.watched()
        data.update(b7_profile.conditions(4))
        progress.note("Checking Qwen3.8 and the qualified q5_K build before the two orders.")
        data.update(files=parity.check_files(MODEL), machine=parity.machine())
        variants, expected = arms(data)
        signal.alarm(0)
        for i, order in enumerate(ORDERS, 1):
            for name in order:
                b7_profile.watched()
                b7_profile.check(data)
                b7_profile.capture(data, f"{i}-{name}", "speed", lambda row: measure(data, row, name, variants[name], expected))
            speeds = {r["variant"]: r["timings"]["predicted_per_second"] for r in data["runs"][-2:]}
            ratio = speeds["packed"] / speeds["default"]
            data["generation_speedup"].append(ratio)
            msg = f"Order {i}: packed/default generation {ratio:.3f}x"
            print(msg, flush=True)
            progress.note(msg)
        data["speed_gate"] = min(data["generation_speedup"]) >= 1.05
    except (Exception, SystemExit) as e:
        data["error"] = f"{type(e).__name__}: {e}"
        raise
    finally:
        signal.alarm(0)
        run.save("speed", data)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"\w[\w-]*", sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1])
