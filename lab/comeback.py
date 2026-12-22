#!/usr/bin/env python3
"""L3 (DOSSIER.md section 17.3): what coming back from nothing costs on the MacBook Air.

    comeback.py        results/air/comeback.json, comeback-router.log, comeback-governor.log

A private router over ~/models with the preset a3i-presets writes for this machine, and a private
governor in front of it with an 8 GiB slot cache in a disposable directory on the SSD (ports 18733 and
18735; nothing of the installed units or of their saved slots). Gemma, a conversation over about 5,400
tokens of llama.cpp's documentation, greedy, replies of up to 16 tokens, streamed. Three turns build it,
the model's own replies in it; the third is then asked again four times, with the model

    warm      still loaded
    cached    unloaded through the governor, which saves its slot first; the model file in the page cache
    dropped   unloaded, and the pages of the model file and of the saved slot dropped (posix_fadvise,
              no root); twice

Each row: seconds from asking to the first piece of the answer and to its end, the load and the restore
in them; tokens read and reused; whether the reply is the warm one; what the governor observed; how much
of the model file was in the page cache before, and what the unload gave back. Four loads, seven
completions.

Return's bar (section 17.2): the first token within 10 s of asking. No other verdict. A GPU halt, an OOM
kill or a suspend ends the run. Refuses to start while the installed router holds a model. Watch it with
`progress.py dash`; the panel widget shows the private server at work (activity.py).
"""
import contextlib
import ctypes
import http.client
import json
import mmap
import os
import pathlib
import select
import subprocess
import sys
import tempfile
import time
import urllib.error

import activity
import air  # sets run, gate1 and gate2 for this machine
import gate1
import gate2
import lazy
import progress
import run

SAVE = "comeback"
MODEL = "gemma-4-E4B_q4_0-it"
GOV = f"http://127.0.0.1:{gate2.GOVERNOR_PORT}"
PRESETS = run.LAB.parent / "systemd/a3i-presets"
TEXT_CHARS = 20000
BAR_S = 10.0
QUESTIONS = ["In one sentence, what is this documentation for?",
             "Name one build option it mentions.",
             "Name one command-line program it mentions."]
STATES = ["warm", "cached", "dropped", "dropped"]
libc = ctypes.CDLL(None, use_errno=True)
libc.mmap.restype = ctypes.c_void_p
libc.mmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_long]
libc.munmap.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
libc.mincore.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_ubyte)]


@contextlib.contextmanager
def service(argv, env, log, url):
    """A server of the lab's, up when `url` answers and gone when the block ends."""
    with open(log, "w") as out:
        proc = subprocess.Popen(argv, stdout=out, stderr=subprocess.STDOUT, env=env)
        # with memory out the kernel takes the lab's server, and the model's under it, before the desktop's
        pathlib.Path(f"/proc/{proc.pid}/oom_score_adj").write_text("1000")
        try:
            deadline = time.monotonic() + 60
            while True:
                try:
                    run.http_json(url, timeout=2)
                    break
                except (urllib.error.URLError, OSError, ValueError):
                    pass
                if proc.poll() is not None:
                    raise RuntimeError(f"{argv[0]} exited {proc.returncode}; see {log}")
                if time.monotonic() > deadline:
                    raise RuntimeError(f"{argv[0]} did not answer {url}")
                time.sleep(0.25)
            yield proc
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()


@contextlib.contextmanager
def services(work, ctx=lazy.CTX, save=SAVE, sections="", slot_cache_gb=8):
    """The router and the governor as the units start them, on the lab's ports with nothing shared.
    `sections`: preset text appended to what a3i-presets writes, a lab arm's change."""
    slots = work / "slots"
    slots.mkdir(mode=0o700)
    preset = work / "models.ini"
    models = run.MODELS["small"].parent
    unit = {"A3I_CTX": str(ctx), "A3I_LAZY": "1", "A3I_HYBRID_MIN_GB": "12"}  # this machine's a3i-llama, at `ctx`
    subprocess.run([PRESETS, models, preset], env={**os.environ, **unit}, check=True)
    if sections:
        with preset.open("a") as f:
            f.write("\n" + sections)
    gate1.CTL.unlink(missing_ok=True)
    env = {**os.environ, **lazy.ENV, "GGML_VK_PACE_CTL": str(gate1.CTL), "GGML_VK_PACE_BUDGET_US": str(air.BUDGET_US),
           "GGML_VK_PACE_HEAVY_GRAPHS": "1", "LD_LIBRARY_PATH": str(gate1.PACED_DIR / "bin"),
           "A3I_EVENTS": str(work / "events"), "A3I_SLOT_BRANCH": "1"}
    router = [str(gate1.PACED_SERVER), "--models-dir", str(models), "--models-preset", str(preset), "--models-max", "1",
              "--parallel", "1", "--flash-attn", "on", "--fit", "off", "--slot-save-path", str(slots),
              "--host", "127.0.0.1", "--port", str(run.PORT), "-lv", "4"]
    governor = [str(gate2.GOVERNOR), "--listen", f"127.0.0.1:{gate2.GOVERNOR_PORT}", "--upstream", gate1.URL,
                "--ctl", str(gate1.CTL), "--slot-dir", str(slots), "--slot-cache-gb", str(slot_cache_gb),
                "--budget-us", str(air.BUDGET_US), "--idle-s", "0"]
    log = run.RES / f"{save}-router.log"
    progress.server(log)
    with service(router, env, log, gate1.URL + "/health") as proc, activity.follow(str(log)), \
            service(governor, {**os.environ, "A3I_EVENTS": env["A3I_EVENTS"]}, run.RES / f"{save}-governor.log",
                    GOV + "/a3i/status"):
        yield proc, slots, preset.read_text()


def cached_mib(path):
    """MiB of a file that are in the page cache, by mincore over a mapping of it."""
    size = os.path.getsize(path)
    if not size:
        return 0
    vec = (ctypes.c_ubyte * ((size + mmap.PAGESIZE - 1) // mmap.PAGESIZE))()
    fd = os.open(path, os.O_RDONLY)
    try:
        addr = libc.mmap(None, size, mmap.PROT_READ, mmap.MAP_SHARED, fd, 0)
        if addr in (None, ctypes.c_void_p(-1).value):
            raise OSError(ctypes.get_errno(), "mmap")
        try:
            if libc.mincore(addr, size, vec):
                raise OSError(ctypes.get_errno(), "mincore")
        finally:
            libc.munmap(addr, size)
    finally:
        os.close(fd)
    return sum(b & 1 for b in vec) * mmap.PAGESIZE >> 20


def drop(path):
    """Ask the kernel to let go of a file's clean pages."""
    fd = os.open(path, os.O_RDONLY)
    try:
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
    finally:
        os.close(fd)


def installed_holds():
    """The models the installed router has in memory. A lab does not start beside one."""
    try:
        return [m["id"] for m in run.http_json(f"{lazy.INSTALLED}/v1/models", timeout=5)["data"]
                if m.get("status", {}).get("value") != "unloaded"]
    except OSError:
        return []


def worker(router):
    """The pid of the model's server under the router, or None with no model loaded."""
    pids = subprocess.run(["pgrep", "-P", str(router.pid), "-x", "llama-server"], capture_output=True, text=True).stdout.split()
    return int(pids[0]) if pids else None


def ask(messages):
    """One streamed chat completion through the governor: when the answer began and ended, and what was read."""
    body = {"model": MODEL, "messages": messages, "temperature": 0, "seed": 42, "max_tokens": 16,
            "reasoning_effort": "none", "stream": True, "timings_per_token": True}
    last = run.http_json(GOV + "/a3i/requests", timeout=5)["last"]
    progress.asked(body)
    conn = http.client.HTTPConnection("127.0.0.1", gate2.GOVERNOR_PORT, timeout=600)
    t0, first, content, timings = time.monotonic(), None, "", {}
    with contextlib.closing(conn):
        conn.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
        with conn.getresponse() as resp:
            if resp.status != 200:
                raise RuntimeError(f"the governor answered {resp.status}: {resp.read()[:300]!r}")
            for line in resp:
                if not line.startswith(b"data: {"):
                    continue
                piece = json.loads(line[6:])
                timings = piece.get("timings") or timings
                delta = (piece.get("choices") or [{}])[0].get("delta", {}).get("content")
                if delta:
                    first = first or time.monotonic()
                    content += delta
                    progress.said(delta)
    t1 = time.monotonic()
    progress.timed(timings)
    progress.step()
    observed = run.http_json(f"{GOV}/a3i/requests?since={last}", timeout=5)["requests"]
    kept = ("cache_n", "prompt_n", "prompt_ms", "predicted_n", "predicted_ms")
    return {"first_s": round(first - t0, 2) if first else None, "end_s": round(t1 - t0, 2), "content": content,
            "timings": {key: timings.get(key) for key in kept}, "observed": observed, "system": lazy.system()}


def unload(router, slots):
    """Through the governor, which saves the slot first. What it took and what it gave back."""
    pid, before, t0 = worker(router), lazy.system(), time.monotonic()
    fd = os.pidfd_open(pid)
    try:
        run.http_json(GOV + "/models/unload", {"model": MODEL}, timeout=120)
        if not select.select([fd], [], [], 60)[0]:
            raise RuntimeError("the model's server is still there a minute after the unload")
    finally:
        os.close(fd)
    seconds = time.monotonic() - t0
    time.sleep(3)  # what it reserved through Vulkan goes with the process, not at once
    return {"unload_s": round(seconds, 2), "slot_mib": {p.name: p.stat().st_size >> 20 for p in slots.glob("*.slot")},
            "before": before, "after": lazy.system()}


def main():
    if sys.argv[1:]:
        sys.exit(__doc__)
    if installed_holds():
        sys.exit(f"comeback.py: the installed router holds {installed_holds()}; not started")
    progress.plan(len(QUESTIONS) + len(STATES))
    run.POWER = run.Power()
    run.GEARS = run.Gears()
    start = run.boot_state()
    out = {"taken": time.strftime("%Y-%m-%d %H:%M"), "kernel": os.uname().release, "driver": run.driver(), "boot": start,
           "ac": pathlib.Path("/sys/class/power_supply/macsmc-ac/online").read_text().strip() == "1",
           "model": MODEL, "bar_s": BAR_S, "build": [], "returns": []}
    messages = [{"role": "system", "content": "You are a terse assistant."}]
    cache = pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache")
    try:
        with tempfile.TemporaryDirectory(prefix="a3i-comeback-", dir=cache) as work, services(pathlib.Path(work)) as (router, slots, preset):
            out.update(preset=preset, before=lazy.system())
            for i, question in enumerate(QUESTIONS):
                messages.append({"role": "user", "content": (run.prompt_text(TEXT_CHARS) + "\n\n" if not i else "") + question})
                row = ask(messages)
                out["build"].append(row)
                print(f"turn {i + 1}: first {row['first_s']} s, end {row['end_s']} s, read {row['timings']['prompt_n']}, "
                      f"reused {row['timings']['cache_n']}: {row['content']!r}", flush=True)
                run.save(SAVE, out)
                lazy.faults(start)
                if i < len(QUESTIONS) - 1:
                    messages.append({"role": "assistant", "content": row["content"]})
            out["libraries"] = run.mapped(worker(router))
            reply = out["build"][-1]["content"]
            for state in STATES:
                row = {"state": state}
                if state != "warm":
                    row["unload"] = unload(router, slots)
                    lazy.faults(start)
                    files = [run.MODELS["small"], *slots.glob("*.slot")]
                    if state == "dropped":
                        for path in files:
                            drop(path)
                    row["in_page_cache_mib"] = {p.name: cached_mib(p) for p in files}
                row.update(ask(messages))
                row["same_reply"] = row["content"] == reply
                row["within_bar"] = row["first_s"] is not None and row["first_s"] <= BAR_S
                out["returns"].append(row)
                gave = row.get("unload", {})
                progress.note(f"{state}: first token after {row['first_s']} s, read {row['timings']['prompt_n']}, "
                              f"reused {row['timings']['cache_n']}, the same reply: {row['same_reply']}")
                print(f"{state}: first {row['first_s']} s, end {row['end_s']} s, read {row['timings']['prompt_n']}, reused "
                      f"{row['timings']['cache_n']}, same reply {row['same_reply']}, in page cache "
                      f"{row.get('in_page_cache_mib')}, unload {gave.get('unload_s')} s, slot {gave.get('slot_mib')}", flush=True)
                run.save(SAVE, out)
                lazy.faults(start)
            out["loader"] = lazy.loader(run.RES / f"{SAVE}-router.log")
    finally:
        out["boot_after"] = run.boot_state()
        run.save(SAVE, out)
        run.stop_frames(run.GEARS.proc)


if __name__ == "__main__":
    main()
