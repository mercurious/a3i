#!/usr/bin/env python3
"""A6: what a returning agent or a second client waits for, on the shipped hybrid split.

    cd lab && python3 session.py qwen4     # BENCH_ROUNDS=2; stop a3i-llama first

Results and server logs: results/spec/*session-*. No pass verdict. DOSSIER §11.4: look for 5%
on the same work, at 118–120 worst-window FPS and 0.2–1.1% late Chrome frames on prefill;
only bench.py run can qualify a change to ship. Short turns often have no 5 s gears window.

The replay's edit doubles as the RAM control. Replay that exact chat request on two new
processes, one with the slot restored, one without. The only tool reads lab/cpuprobe.c;
proposed edits are never executed. For batching use fixed-length uncached completions.
Queue is client send to the start of prompt work (includes HTTP and tokenization), not TTFT.
"""
import concurrent.futures
import contextlib
import hashlib
import http.client
import json
import os
import pathlib
import re
import sys
import tempfile
import threading
import time

import bench
import gate0
import gate1
import gate2
import parity
import run

CTX = 8192
TOOL = {"type": "function", "function": {
    "name": "read_source", "description": "Read a source file in the lab directory.",
    "parameters": {"type": "object", "properties": {"file": {"type": "string", "enum": ["cpuprobe.c"]}},
                   "required": ["file"], "additionalProperties": False}}}
QUESTION = "Call read_source once for cpuprobe.c. Then in one sentence say how many MiB each memcpy copies and why it is timed."
EDIT = "Double the transfer to 32 MiB. Return only a unified diff updating the constant and its documentation."
BRANCH = "Halve the transfer to 8 MiB. Return only a unified diff updating the constant and its documentation."
STREAM = {"stream": True, "return_progress": True, "timings_per_token": True, "temperature": 0, "seed": 42}
PROMPTS = ["Write a long C tutorial on sorting arrays with examples.\n\n",
           "Write a long Python tutorial on searching trees with examples.\n\n"]


def stream(body, started=None, *, port=run.PORT, timeout=180):
    """b13019 sends progress at SLOT_STATE_STARTED, then a role-only delta on the first
    sampled token, possibly well before the chat parser can emit a tool name. Time both."""
    chat = "messages" in body
    path = "/v1/chat/completions" if chat else "/completion"
    data = json.dumps(body).encode()
    r = {}
    message = {"role": "assistant", "content": ""}
    with contextlib.closing(http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)) as conn:
        t0 = time.monotonic()
        conn.request("POST", path, data, {"Content-Type": "application/json"})
        resp = conn.getresponse()
        r["headers_s"] = time.monotonic() - t0
        if resp.status != 200:
            raise RuntimeError(f"{path} {resp.status}: {resp.read()[:500]!r}")
        for line in resp:
            if not line.startswith(b"data: ") or line.strip() == b"data: [DONE]":
                continue
            dt = time.monotonic() - t0
            event = json.loads(line[6:])
            if "error" in event:
                raise RuntimeError(event["error"])
            if "prompt_progress" in event:
                if "queue_s" not in r:
                    p = r["admission"] = event["prompt_progress"]
                    if p["processed"] != p["cache"]:
                        raise RuntimeError(f"missing initial progress: {p}")
                    r["queue_s"] = dt - p["time_ms"] / 1000
                continue
            if "timings" in event:
                r["timings"] = event["timings"]
                if "first_token_s" not in r and r["timings"]["predicted_n"]:
                    r["first_token_s"] = dt
                    if started:
                        started()
            if not chat:
                if event.get("stop"):
                    r.update(slot=event["id_slot"], stop=event["stop_type"])
                continue
            for choice in event["choices"]:
                if choice["finish_reason"]:
                    r["stop"] = choice["finish_reason"]
                    r["finish_s"] = dt
                delta = choice["delta"]
                for key, stamp in (("content", "first_text_s"), ("reasoning_content", "first_reasoning_s")):
                    if delta.get(key):
                        if delta[key].strip():
                            r.setdefault("first_delta_s", dt)
                            r.setdefault(stamp, dt)
                        message[key] = message.get(key, "") + delta[key]
                for part in delta.get("tool_calls", []):
                    if part["index"] != 0:
                        raise ValueError("expected just one tool call")
                    call = message.setdefault("tool_calls", [{"type": "function", "function": {}}])[0]
                    if "id" in part:
                        call["id"] = part["id"]
                    # A role, call ID or empty function header isn't usable output.
                    for key, text in (part.get("function") or {}).items():
                        if not text:
                            continue
                        if key in ("name", "arguments") and text.strip():
                            r.setdefault("first_delta_s", dt)
                            r.setdefault("first_tool_s", dt)
                        if key == "arguments":
                            r["last_argument_s"] = dt
                        call["function"][key] = call["function"].get(key, "") + text
        end = time.monotonic()
    if not all(k in r for k in ("queue_s", "first_token_s", "stop")):
        raise RuntimeError(f"incomplete {path} stream: {r}")
    if chat:
        r["message"] = message
    r.update(span=(t0, end), wall_s=end - t0)
    return r


def cpu_start(pid):
    return bench.busy_seconds(), run.cpu_seconds(pid), time.monotonic()


def cpu_end(pid, before):
    busy, own, t0 = before
    elapsed = time.monotonic() - t0
    server = run.cpu_seconds(pid) - own
    return {"server_cpu_cores": round(server / elapsed, 2),
            "other_cpu_cores": round((bench.busy_seconds() - busy - server) / elapsed, 2)}


def frames(r):
    """After server teardown has given gears time to report its last window."""
    t0, end = r["span"]
    r.update(gears_fps_windows=run.GEARS.within(t0, end), **gate0.window_stats(t0, end))


def common_tokens(a, b):
    """Length of the exact shared input, before the server's checkpoint decision."""
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return min(len(a), len(b))


def render(body):
    text = run.http_json(f"{gate1.URL}/apply-template", body)["prompt"]
    return run.http_json(f"{gate1.URL}/tokenize", {"content": text, "add_special": True, "parse_special": True})["tokens"]


def chat_body(messages, tool=False):
    return {**STREAM, "messages": messages, "reasoning_effort": "none", "cache_prompt": True, "id_slot": 0,
            "tools": [TOOL], "parallel_tool_calls": False, "tool_choice": "required" if tool else "auto",
            "max_tokens": 512}


def turn(server, r, body, tokens, previous=None):
    pid, log = server
    offset = log.stat().st_size
    cpu, pace = cpu_start(pid), gate1.pace_read()
    split = []
    r.update(stream(body, lambda: split.append(gate1.pace_read())))
    r.update(cpu_end(pid, cpu), server_rss_gb=run.rss_gb(pid), mem_available_gb=bench.mem_available_gb())
    first = r["span"][0] + r["first_token_s"]
    r["prefill"] = {"span": (r["span"][0] + r["queue_s"], first),
                    "pace": {k: split[0][k] - pace[k] for k in ("submits", "light_graphs")}}
    r["decode"] = {"span": (first, r["span"][1]), "pace": gate2.pace_counts(split[0])}
    if r["stop"] == "length":
        raise ValueError("turn reached the token limit before finishing")
    t = r["timings"]
    if len(tokens) != t["cache_n"] + t["prompt_n"] or len(tokens) != r["admission"]["total"]:
        raise ValueError("rendered token count differs from the chat request")
    r.update(prompt_tokens=len(tokens), prompt_sha256=hashlib.sha256(json.dumps(tokens).encode()).hexdigest(),
             common_n=0, rendered_common_n=0)
    if previous is not None:
        r["rendered_common_n"] = common_tokens(previous, tokens)
        # At -lv 4 server-slot-sched.cpp prints the exact LCP against the *slot*, including
        # generated tokens, before checkpoint rollback. Re-tokenizing a tool call is not equivalent.
        with log.open("rb") as f:
            f.seek(offset)
            match = re.search(rb"checking sim = [\d.]+ \((\d+)/(\d+)\)", f.read())
        if not match or int(match[2]) != len(tokens):
            raise ValueError(f"no matching slot prefix in {log.name}")
        r["common_n"] = int(match[1])
    if t["cache_n"] > r["common_n"]:
        raise ValueError("server reused more than the common prefix")
    print(f"  {r['name']:10} common {r['common_n']} reused {t['cache_n']} eval {t['prompt_n']} "
          f"gen {t['predicted_n']} first {r['first_token_s']:.3f}s end {r['wall_s']:.3f}s", flush=True)
    return r["message"]


def slot(action, path):
    t0 = time.monotonic()
    r = run.http_json(f"{gate1.URL}/slots/0?action={action}", {"filename": path.name})
    r["wall_s"] = time.monotonic() - t0
    return r


def identity(path):
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def build_id(model):
    # Never carry a whole-slot file across runs, updates to either shard, or a replaced runtime.
    files = [parity.MODELS_DIR / name for name, _, _ in parity.FILES[model]]
    return {p: identity(p) for p in [*files, gate1.PACED_SERVER, *gate1.PACED_DIR.glob("bin/*.so*")]}


def replay(server, r, path):
    run.http_json(f"{gate1.URL}/slots/0?action=erase", {})
    turns = r["turns"] = {}
    messages = [{"role": "system", "content": "You are a concise C programming assistant."},
                {"role": "user", "content": QUESTION}]
    body = chat_body(messages, tool=True)
    initial = render(body)
    first = turns["call"] = {"name": "call"}
    reply = turn(server, first, body, initial)
    call, = reply["tool_calls"]
    fn = call["function"]
    t0 = time.monotonic()
    if fn["name"] != "read_source" or json.loads(fn["arguments"]) != {"file": "cpuprobe.c"}:
        raise ValueError(f"unexpected tool call: {fn}")
    source = (run.LAB / "cpuprobe.c").read_text()
    r.update(tool_s=time.monotonic() - t0, source_sha256=hashlib.sha256(source.encode()).hexdigest())
    messages.extend([reply, {"role": "tool", "tool_call_id": call["id"], "content": source}])
    body = chat_body(messages)
    prefix = render(body)
    answer = turns["answer"] = {"name": "answer"}
    messages.append(turn(server, answer, body, prefix, initial))
    if answer["message"].get("tool_calls") or not answer["message"]["content"]:
        raise ValueError("expected an answer after the read")
    edit = chat_body([*messages, {"role": "user", "content": EDIT}])
    branch = chat_body([*messages, {"role": "user", "content": BRANCH}])
    tokens = render(edit)
    save = r["save"] = slot("save", path)
    path.chmod(0o600)
    save["bytes"] = path.stat().st_size
    if save["bytes"] != save["n_written"] or not save["n_saved"]:
        raise ValueError("incomplete slot save")
    with path.open("rb") as f:
        t0 = time.monotonic()
        os.fsync(f.fileno())
        save["fsync_s"] = time.monotonic() - t0
    warm = turns["warm"] = {"name": "warm"}
    turn(server, warm, edit, tokens, prefix)
    fork = turns["branch"] = {"name": "branch"}
    turn(server, fork, branch, render(branch), tokens)
    # The user doesn't pay for our template checks, save, fsync or instrumentation between turns.
    requests = sum(t["wall_s"] for t in turns.values())
    r.update(span=(first["span"][0], fork["span"][1]), server_requests_s=requests,
             session_s=requests + r["tool_s"], instrumented_s=fork["span"][1] - first["span"][0])
    return edit, tokens, prefix, identity(path)


def read_bytes(pid):
    with open(f"/proc/{pid}/io") as f:
        return next(int(line.split()[1]) for line in f if line.startswith("read_bytes:"))


def resume(server, r, path, work, original):
    edit, tokens, prefix, saved_id = work
    if render(edit) != tokens:
        raise ValueError("return prompt changed; refusing slot reuse")
    restored = r["name"] == "restored"
    if restored:
        if identity(path) != saved_id:
            raise ValueError("slot file changed")
        # Hint only, on our own synced file. Measure actual storage reads, not just file size.
        with path.open("rb") as f:
            os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        before = read_bytes(server[0])
        saved = original["save"]
        load = r["restore"] = slot("restore", path)
        load["storage_read_bytes"] = read_bytes(server[0]) - before
        path.unlink()
        if load["n_restored"] != saved["n_saved"] or load["n_read"] != saved["bytes"]:
            raise ValueError("incomplete slot restore")
    turn(server, r, edit, tokens, prefix if restored else None)
    warm = original["turns"]["warm"]
    r["same_reply_as_warm"] = r["message"] == warm["message"]
    if restored and r["common_n"] != warm["common_n"]:
        raise ValueError("restored prefix differs from warm slot")
    cost = r["restore"]["wall_s"] if restored else 0
    r.update(return_first_s=cost + r["first_token_s"], return_end_s=cost + r["wall_s"])


@contextlib.contextmanager
def memory(pid, r):
    """Process high water also includes startup. Sample RSS and system headroom in the pair
    itself: a Vulkan allocation need not appear in process RSS."""
    done = threading.Event()
    def sample():
        while True:
            rss, free = run.rss_gb(pid), bench.mem_available_gb()
            r["peak_rss_gb"] = max(r.get("peak_rss_gb", rss), rss)
            r["min_available_gb"] = min(r.get("min_available_gb", free), free)
            if done.wait(0.1):
                return
    thread = threading.Thread(target=sample)
    thread.start()
    try:
        yield
    finally:
        done.set()
        thread.join()
    with open(f"/proc/{pid}/status") as f:
        r["server_hwm_gb"] = next(round(int(x.split()[1]) / 1048576, 2) for x in f if x.startswith("VmHWM:"))


def pair(pid, r, slots, during):
    counts = (104, 24) if during else (72, 72)
    go = threading.Barrier(2, timeout=60)
    def client(i):
        body = {**STREAM, "prompt": PROMPTS[i], "n_predict": counts[i], "id_slot": i % slots,
                "ignore_eos": True, "cache_prompt": False}
        if not during or i == 1:
            go.wait()
        return stream(body, go.wait if during and not i else None)
    with memory(pid, r), concurrent.futures.ThreadPoolExecutor(2) as pool:
        cpu, pace = cpu_start(pid), gate1.pace_read()
        futures = [pool.submit(client, i) for i in range(2)]
        try:
            a, b = r["clients"] = [f.result() for f in futures]
        finally:
            go.abort()
        r.update(cpu_end(pid, cpu), pace=gate2.pace_counts(pace))
    t0, end = min(a["span"][0], b["span"][0]), max(a["span"][1], b["span"][1])
    for i, c in enumerate((a, b)):
        c["arrival_s"] = c["span"][0] - t0
        if c["slot"] != i % slots or c["timings"]["cache_n"] or c["timings"]["predicted_n"] != counts[i]:
            raise ValueError("pair did not complete the requested uncached work")
    if during and not a["span"][0] + a["first_token_s"] <= b["span"][0] < a["span"][1]:
        raise ValueError("second request missed long generation")
    r.update(span=(t0, end), wall_s=end - t0, combined_tok_s=sum(counts) / (end - t0))
    print(f"  {slots} slot(s) {r['name']} {r['combined_tok_s']:.2f} t/s combined, "
          f"queue {a['queue_s']:.3f}/{b['queue_s']:.3f}s first {a['first_token_s']:.3f}/{b['first_token_s']:.3f}s", flush=True)


@contextlib.contextmanager
def cell(out, name, r):
    try:
        yield
    except Exception as e:
        r["error"] = f"{type(e).__name__}: {e}"
        print(f"{name}: {r['error']}", flush=True)
    finally:
        run.save(out["label"], out)


@contextlib.contextmanager
def launch(out, name, directory=None, slots=1):
    model = out["model"]
    kind = f"{out['label']}-{name}"
    log = run.RES / f"gate1-{model}-{kind}.log"
    args = ["--parallel", str(slots), "--no-kv-unified", "--cont-batching", "--slots", "--jinja",
            "--spec-type", "none", "--cache-ram", "0", "--no-cache-idle-slots", "-lv", "4"]
    if directory:
        args += ["--slot-save-path", directory]
    v = {**bench.SETUP[model], "c": str(CTX * slots), "args": "+".join(args)}
    meta = out["servers"][name] = {"log": log.name, "mem_available_before_gb": bench.mem_available_gb()}
    print(f"== {name} {log.name}", flush=True)
    start = time.monotonic()
    with bench.server(model, kind, v) as srv:
        meta.update(load_s=time.monotonic() - start, argv=srv.args)
        gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
        info = meta["slots"] = run.http_json(f"{gate1.URL}/slots")
        if len(info) != slots or any(s["n_ctx"] != CTX or s["speculative"] for s in info):
            raise ValueError(f"unexpected slot configuration: {info}")
        yield srv.pid, log


def sessions(out, directory):
    model = out["model"]
    runtime = build_id(model)
    jobs = []
    with cell(out, "replay", out["replay"]), launch(out, "replay", directory) as server:
        for i in range(1, out["rounds"] + 1):
            row = out["replay"][i] = {}
            path = pathlib.Path(directory) / f"slot-{i}.bin"
            with cell(out, f"replay {i}", row):
                jobs.append((i, path, replay(server, row, path)))
    for i, path, work in jobs:
        row = out["replay"][i]
        for mode in (("cold", "restored") if i % 2 else ("restored", "cold")):
            r = row[mode] = {"name": mode}
            name = f"{mode}-{i}"
            with cell(out, name, r), launch(out, name, directory) as server:
                if build_id(model) != runtime:
                    raise ValueError("model or runtime changed since save")
                resume(server, r, path, work, row)
                r["load_s"] = out["servers"][name]["load_s"]
        if "error" not in row["cold"]:
            cold = row["cold"]["timings"]["prompt_n"]
            for r in (row["turns"]["warm"], row["restored"]):
                if "error" not in r:
                    r["prompt_saved_n"] = cold - r["timings"]["prompt_n"]


def collect(r):
    if "span" in r:
        frames(r)
    for key in ("prefill", "decode", "cold", "restored"):
        if key in r:
            collect(r[key])
    for turn_row in r.get("turns", {}).values():
        collect(turn_row)
    for client in r.get("clients", []):
        collect(client)


def main():
    if sys.argv[1:] != ["qwen4"]:
        sys.exit(__doc__)
    model = sys.argv[1]
    run.RES = run.LAB / "results/spec"
    run.RES.mkdir(parents=True, exist_ok=True)
    label = f"session-{model}-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    out = {"label": label, "model": model, "machine": parity.machine(), "rounds": int(os.environ.get("BENCH_ROUNDS", 2)),
           "desktop": "scroll", "budget_us": bench.BUDGET_US, "setup": bench.SETUP[model], "ctx_per_slot": CTX,
           "requests": {"question": QUESTION, "edit": EDIT, "branch": BRANCH, "pair": PROMPTS, **STREAM},
           "servers": {}, "replay": {}, "batch": {}}
    print(run.RES / f"{label}.json", flush=True)
    gate0.serve()
    timeouts, kills = bench.gpu_timeouts(), bench.oom_kills()
    with gate1.desktop("scroll"):
        with tempfile.TemporaryDirectory(dir=run.RES, prefix=".session-") as directory:
            sessions(out, directory)
        for row in out["replay"].values():
            if isinstance(row, dict):
                collect(row)
        for slots in (1, 2):
            block = out["batch"][slots] = {"pairs": []}
            name = f"batch-{slots}"
            with cell(out, name, block), launch(out, name, slots=slots) as server:
                for i in range(1, out["rounds"] + 1):
                    for mode in (("together", "during") if i % 2 else ("during", "together")):
                        r = {"name": mode, "round": i}
                        block["pairs"].append(r)
                        with cell(out, f"{name} {mode} {i}", r):
                            pair(server[0], r, slots, mode == "during")
            for r in block["pairs"]:
                collect(r)
    out.update(gpu_timeouts=bench.gpu_timeouts() - timeouts, oom_kills=bench.oom_kills() - kills)
    run.save(label, out)


if __name__ == "__main__":
    main()
