#!/usr/bin/env python3
"""L4 (DOSSIER.md section 17.3): how deep the MacBook Air reads, and whether the model keeps it.

    deep.py        results/air/deep.json, deep-router.log, deep-governor.log

comeback.py's private router and governor, the preset as `a3i-presets` writes it at A3I_CTX=65536 with
`lazy-mode = on`. Gemma, streamed chat, greedy. One document: macos/corpus-long.txt with FACTS planted at
paragraph breaks, read in rungs of LADDER tokens. Each rung is the one before it and more, so no token is
read cold twice: a rung reads on from the last one, and its time from cold is the sum of the rungs so far
(derived). At each rung:

- the rung's request: GENERATE tokens of summary, for the rate of generation at that depth;
- every fact the rung holds, each in a request of its own with nothing generated fed back: the reply
  against the exact string (section 17.2, Long read). The server goes back to its last checkpoint for
  each, about 500 tokens: what that many tokens cost at that depth;
- at RETURNS the model is unloaded through the governor, which saves the slot, and the last question is
  asked again: the slot's size, the save, the load and the restore (L3 at depth).

Every row: tokens read and reused, seconds, es2gears windows, the GPU's clock, power and die, the least
MemAvailable and the most Unevictable while it ran, swap, the server's memory, the other cores at work.

Stops, with a budget of 0 written first (section 4.29), on MemAvailable plus free swap under RESERVE_MIB
(calibration_guard's reading), a new OOM kill, GPU halt or suspend, a request over REQUEST_S or the run
over RUN_S. The lab's servers are the kernel's first choice if memory runs out (comeback.service), and
the desktop is kept from sleeping or blanking for the run (`kde-inhibit`): es2gears reads nothing on a
dark screen. A stopped run keeps its file and is not started again without the owner's word.

No pass bar: time, memory and recall by depth.
"""
import contextlib
import hashlib
import http.client
import json
import os
import pathlib
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time

import comeback  # and with it air, which sets run, gate1 and gate2 for this machine
import gate1
import gate2
import lazy
import progress
import run

SAVE = "deep"
CTX = 65536
LADDER = [8000, 16000, 32000, 60000]  # metal.LADDER: prompt tokens, GENERATE more inside CTX
RETURNS = (32000, 60000)
GENERATE = 64
ANSWER = 12
RESERVE_MIB = 1024
REQUEST_S = 35 * 60
RUN_S = 55 * 60
CORPUS = run.LAB / "macos/corpus-long.txt"
GOV = comeback.GOV
SYSTEM = "You answer questions about the document the user gives you."
SUMMARY = "Summarize the document above in five sentences."
# (tokens of document before it, name, code): ten in the first 30,000 (section 17.2), five beyond them
FACTS = [(3000, "Kestrel", "7412"), (6000, "Juniper", "3058"), (9000, "Marlin", "9164"), (12000, "Osprey", "2837"),
         (15000, "Tamarind", "6591"), (18000, "Heron", "4276"), (21000, "Larch", "8043"), (24000, "Bittern", "1975"),
         (27000, "Sorrel", "5320"), (30000, "Wren", "6708"), (35000, "Alder", "3489"), (40000, "Curlew", "9251"),
         (45000, "Pipit", "1746"), (50000, "Rowan", "8612"), (55000, "Dunlin", "2094")]
KEPT = ("cache_n", "prompt_n", "prompt_ms", "prompt_per_second", "predicted_n", "predicted_ms", "predicted_per_second")


def question(name):
    return f"What is the access code for the {name} depot? Reply with the number only."


def messages(text, ask):
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": f"{text}\n\n{ask}"}]


def count(text, model=comeback.MODEL):
    return len(run.http_json(GOV + "/tokenize", {"model": model, "content": text}, timeout=120)["tokens"])


def document():
    """The corpus with FACTS planted, where each fact ends and where each rung is cut, in characters and in
    tokens as the model counts them."""
    text = CORPUS.read_text()
    while (tokens := count(text)) < LADDER[-1] * 1.02:  # repeated if it is shorter
        text += "\n\n" + CORPUS.read_text()
    per_token = len(text) / tokens
    doc, at, facts = "", 0, []
    for depth, name, code in FACTS:
        cut = text.index("\n\n", int(depth * per_token))
        doc += text[at:cut] + f"\n\nMemo: the access code for the {name} depot is {code}."
        facts.append({"name": name, "code": code, "planned": depth, "end_char": len(doc)})
        at = cut
    doc += text[at:]
    for f in facts:
        f["tokens"] = count(doc[:f["end_char"]])
    cuts = {}
    for n in LADDER:
        chars = int(n * per_token)
        chars = doc.rindex("\n", 0, int(chars * n / count(doc[:chars])))
        cuts[n] = {"chars": chars, "tokens": count(doc[:chars])}
    return doc, facts, cuts


class Watch(threading.Thread):
    """Every two seconds what the machine has left, and the stop rules. When one is met it writes a budget
    of 0 and ends the request in flight."""

    def __init__(self, boot):
        super().__init__(daemon=True)
        self.boot, self.stop, self.conn, self.deadline = boot, None, None, None
        self.over = time.monotonic() + RUN_S
        self.lock, self.done, self.seen = threading.Lock(), threading.Event(), {}

    def run(self):
        checked = time.monotonic()
        while not self.done.wait(2):
            s, now, reason = lazy.system(), time.monotonic(), None
            with self.lock:
                seen = self.seen
                for key, pick in (("MemAvailable", min), ("SwapFree", min), ("Unevictable", max)):
                    seen[key] = pick(seen.get(key, s[key]), s[key])
            left = s["MemAvailable"] + s["SwapFree"]
            if left < RESERVE_MIB:
                reason = f"{left} MiB of MemAvailable and free swap left, under {RESERVE_MIB}"
            elif self.deadline and now > self.deadline:
                reason = f"a request over {REQUEST_S} s"
            elif now > self.over:
                reason = f"the run over {RUN_S} s"
            elif now - checked >= 30:
                checked = now
                try:
                    lazy.faults(self.boot)
                except RuntimeError as e:
                    reason = str(e).removeprefix("stopped: ")
            if reason:
                self.stop = reason
                with contextlib.suppress(OSError):
                    gate1.pace_set(0, 0, 0)
                conn = self.conn
                with contextlib.suppress(OSError, AttributeError):
                    conn.sock.shutdown(socket.SHUT_RDWR)
                return

    def take(self):
        """The least and the most since the last time it was asked."""
        with self.lock:
            seen, self.seen = self.seen, {}
        return seen


def ask(router, watch, body_messages, n, model=comeback.MODEL):
    """One streamed chat completion through the governor, and what the server and the machine spent on it."""
    body = {"model": model, "messages": body_messages, "temperature": 0, "seed": 42, "max_tokens": n,
            "reasoning_effort": "none", "stream": True, "timings_per_token": True}
    last = run.http_json(GOV + "/a3i/requests", timeout=5)["last"]
    pid = comeback.worker(router)  # none after an unload: the request loads it, and all its CPU time is the request's
    cpu, busy, swap = run.cpu_seconds(pid) if pid else 0.0, lazy.busy_seconds(), lazy.system()
    progress.asked(body)
    conn = http.client.HTTPConnection("127.0.0.1", gate2.GOVERNOR_PORT, timeout=REQUEST_S)
    t0, first, content, thought, timings = time.monotonic(), None, "", 0, {}
    watch.take()
    watch.conn, watch.deadline = conn, t0 + REQUEST_S
    try:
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
                    said = (piece.get("choices") or [{}])[0].get("delta", {})
                    thought += len(said.get("reasoning_content") or "")
                    delta = said.get("content")
                    if delta:
                        first = first or time.monotonic()
                        content += delta
                        progress.said(delta)
    except (OSError, http.client.HTTPException, ValueError):
        if not watch.stop:
            raise
    finally:
        watch.conn = watch.deadline = None
    if watch.stop:
        raise RuntimeError(f"stopped: {watch.stop}")
    t1 = time.monotonic()
    progress.timed(timings)
    progress.step()
    pid = comeback.worker(router)
    if not pid or not timings:
        raise RuntimeError(f"stopped: the answer ended with {'no timings' if pid else 'the model gone'}: {content[-200:]!r}")
    own, after = run.cpu_seconds(pid) - cpu, lazy.system()
    split = first or t1
    time.sleep(1.5)  # the last es2gears window
    return {"first_s": round(split - t0, 2), "end_s": round(t1 - t0, 2), "content": content, "reasoning_chars": thought,
            "timings": {key: timings.get(key) for key in KEPT},
            "fps": {"reading": run.GEARS.within(t0, split), "generating": run.GEARS.within(split, t1)},
            "power": {"reading": run.POWER.within(t0, split), "generating": run.POWER.within(split, t1)},
            "extremes": watch.take(), "system": after, "server": lazy.held(pid),
            "swapped": {key: after[key] - swap[key] for key in ("pswpin", "pswpout")},
            "server_cpu_cores": round(own / (t1 - t0), 2),
            "other_cpu_cores": round((lazy.busy_seconds() - busy - own) / (t1 - t0), 2),
            "observed": run.http_json(f"{GOV}/a3i/requests?since={last}", timeout=5)["requests"]}


def load(router, watch, model=comeback.MODEL, save=SAVE):
    """The model asked for by name before any prompt: what the load took and what it left the machine."""
    t0 = time.monotonic()
    run.http_json(GOV + "/models/load", {"model": model}, timeout=30)
    while True:
        status = next(m["status"] for m in run.http_json(GOV + "/v1/models", timeout=5)["data"] if m["id"] == model)
        if status["value"] == "loaded":
            break
        if watch.stop:
            raise RuntimeError(f"stopped: {watch.stop}")
        if status.get("failed") or time.monotonic() - t0 > 300:
            raise RuntimeError(f"stopped: the load ended as {status['value']}, exit {status.get('exit_code')}")
        time.sleep(0.5)
    seconds = time.monotonic() - t0
    time.sleep(2)
    pid = comeback.worker(router)
    return {"seconds": round(seconds, 2), "system": lazy.system(), "server": lazy.held(pid), "extremes": watch.take(),
            "libraries": run.mapped(pid), "loader": lazy.loader(run.RES / f"{save}-router.log")}


@contextlib.contextmanager
def awake():
    """The desktop neither sleeps nor blanks while the block runs."""
    if not shutil.which("kde-inhibit"):
        yield False
        return
    proc = subprocess.Popen(["kde-inhibit", "--power", "--screenSaver", "sleep", str(RUN_S + 300)], start_new_session=True)
    try:
        yield True
    finally:
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGTERM)


def describe(row):
    t, least, frames = row["timings"], row["extremes"], row["fps"]["reading"]
    return (f"read {t['prompt_n']:,} at {t['prompt_per_second']:.1f} t/s, reused {t['cache_n']:,}, first token "
            f"{row['first_s']} s, {t['predicted_n']} out at {t['predicted_per_second']:.1f} t/s, "
            + (f"FPS {min(frames):.1f} least of {len(frames)}" if frames else "no whole FPS window")
            + f", least available {least.get('MemAvailable')} MiB, most unevictable {least.get('Unevictable')}")


def table(out):
    """A line a rung: what it read and the sum from cold, the questions, the return."""
    cold = 0.0
    for n, rung in out["rungs"].items():
        if "read" not in rung:
            continue
        t = rung["read"]["timings"]
        cold += t["prompt_ms"] / 1e3
        asked = rung["recall"]
        again = [r["timings"]["prompt_per_second"] for r in asked if r["timings"]["prompt_n"] > 100]
        back = rung.get("return")
        print(f"{int(n):6,}: {t['cache_n'] + t['prompt_n']:,} tokens, {cold:.0f} s from cold (derived), this rung "
              f"{t['prompt_per_second']:.1f} t/s in, {t['predicted_per_second']:.1f} out; "
              f"exact {sum(r['exact'] for r in asked)}/{len(asked)}"
              + (f", a question re-reads at {statistics.median(again):.1f} t/s" if again else "")
              + (f"; back in {back['first_s']} s from a slot of {sum(back['unload']['slot_mib'].values()):,} MiB"
                 if back else ""), flush=True)


def main():
    if sys.argv[1:]:
        sys.exit(__doc__)
    if comeback.installed_holds():
        sys.exit(f"deep.py: the installed router holds {comeback.installed_holds()}; not started")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("deep.py: terminated"))
    progress.plan(len(LADDER) + len(RETURNS))
    run.POWER = run.Power()
    run.GEARS = run.Gears()
    start = run.boot_state()
    out = {"taken": time.strftime("%Y-%m-%d %H:%M"), "kernel": os.uname().release, "driver": run.driver(), "boot": start,
           "ac": pathlib.Path("/sys/class/power_supply/macsmc-ac/online").read_text().strip() == "1",
           "model": comeback.MODEL, "ctx": CTX, "reserve_mib": RESERVE_MIB, "rungs": {}}
    watch = Watch(start)
    cache = pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache")
    try:
        with awake() as out["kept_awake"], tempfile.TemporaryDirectory(prefix="a3i-deep-", dir=cache) as work, \
                comeback.services(pathlib.Path(work), CTX, SAVE) as (router, slots, preset):
            out.update(preset=preset, before=lazy.system())
            watch.start()
            out["load"] = loaded = load(router, watch)
            print(f"loaded in {loaded['seconds']} s: {loaded['loader']['reserved_mib']:,.0f} MiB of buffers, unevictable "
                  f"{loaded['system']['Unevictable']:,} MiB, available {loaded['system']['MemAvailable']:,}", flush=True)
            progress.note(f"loaded at {CTX:,}: unevictable {loaded['system']['Unevictable']:,} MiB, "
                          f"available {loaded['system']['MemAvailable']:,}")
            run.save(SAVE, out)
            doc, facts, cuts = document()
            out.update(facts=facts, document={"chars": len(doc), "sha256": hashlib.sha256(doc.encode()).hexdigest(),
                                              "cuts": cuts})
            progress.plan(sum(f["end_char"] <= cuts[n]["chars"] for n in LADDER for f in facts))
            for n in LADDER:
                text = doc[:cuts[n]["chars"]]
                rung = out["rungs"][str(n)] = {"recall": []}
                rung["read"] = row = ask(router, watch, messages(text, SUMMARY), GENERATE)
                print(f"{n:,}: {describe(row)}", flush=True)
                progress.note(f"{n:,}: {describe(row)}")
                run.save(SAVE, out)
                lazy.faults(start)
                for f in (f for f in facts if f["end_char"] <= cuts[n]["chars"]):
                    row = ask(router, watch, messages(text, question(f["name"])), ANSWER)
                    row.update(fact=f["name"], exact=row["content"].strip() == f["code"], found=f["code"] in row["content"])
                    rung["recall"].append(row)
                    print(f"{n:,} {f['name']} at {f['tokens']:,}: {row['content']!r} {'exact' if row['exact'] else 'NOT'}; "
                          f"{describe(row)}", flush=True)
                    run.save(SAVE, out)
                    lazy.faults(start)
                kept = sum(r["exact"] for r in rung["recall"])
                progress.note(f"{n:,}: {kept} of {len(rung['recall'])} facts recalled exactly")
                if n in RETURNS:
                    gave = comeback.unload(router, slots)
                    lazy.faults(start)
                    files = [run.MODELS["small"], *slots.glob("*.slot")]
                    back = {"unload": gave, "in_page_cache_mib": {p.name: comeback.cached_mib(p) for p in files}}
                    back.update(ask(router, watch, messages(text, question(rung["recall"][-1]["fact"])), ANSWER))
                    back["same_reply"] = back["content"] == rung["recall"][-1]["content"]
                    rung["return"] = back
                    print(f"{n:,} return: unload {gave['unload_s']} s, slot {gave['slot_mib']}, unevictable "
                          f"{gave['before']['Unevictable']:,} -> {gave['after']['Unevictable']:,} MiB, same reply "
                          f"{back['same_reply']}; {describe(back)}", flush=True)
                    progress.note(f"{n:,} return: first token after {back['first_s']} s, the same reply: {back['same_reply']}")
                    run.save(SAVE, out)
                    lazy.faults(start)
            out["loader"] = lazy.loader(run.RES / f"{SAVE}-router.log")
    except RuntimeError as e:
        out["error"] = str(e)
        print(f"deep.py: {e}", flush=True)
    finally:
        watch.done.set()
        out["boot_after"] = run.boot_state()
        run.save(SAVE, out)
        run.stop_frames(run.GEARS.proc)
    table(out)
    sys.exit(1 if "error" in out else 0)


if __name__ == "__main__":
    main()
