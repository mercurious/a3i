#!/usr/bin/env python3
"""L5 (DOSSIER.md section 17.3): can a long task stay in a short window on the MacBook Air?

    spine.py        results/air/spine.json, spine-<model>-<way>-router.log, -governor.log

One task of STEPS files, twice for each of the Air's models, on comeback.py's private router and
governor with the preset `a3i-presets` writes for this machine (`c = 32768`, `lazy-mode = on`). Fixed
messages, the same text for both models, nothing generated fed back. A head of project text is the
system message; each file is a piece of macos/corpus-long.txt with one line planted in it.

- `thread`: the conversation grows. Every file's output stays, the model is told to answer `next`, and
  the request after file k holds all k files. At the end it is asked for the list.
- `spine`: the window holds the task, a ledger and one file. The model is told to answer with the
  file's finding for the ledger, FINDING tokens at most. The next request has that file gone and one
  fixed line more in the ledger. At the end it is asked for the list from the ledger.

Each way starts with its own servers and a fresh load, so neither finds the other's cache. Every
request as deep.py takes it: tokens read and reused, seconds, es2gears windows, the GPU, memory. From
the server's log, where each request took up its cache again and the checkpoint it went back to.

Dropping a file is not free of itself: the layers of Gemma that keep a window, and the recurrent ones
of Qwen3.5, return to an earlier point only from a checkpoint. If the server finds none it reads the
head and the ledger again at every step.

Section 17.3's rule: disproved if the spine reads more tokens than the thread. The ledger's own lines
are tokens the thread never reads, so the two are also given as seconds, which is what they cost.
deep.py's stop rules, with a budget of 0 written first. A stopped run keeps its file and is not
started again without the owner's word.
"""
import os
import pathlib
import re
import signal
import sys
import tempfile
import time

import comeback  # and with it air, which sets run, gate1 and gate2 for this machine
import deep
import lazy
import progress
import run

SAVE = "spine"
CTX = 32768  # a3i-llama's on this machine since 12-21 (section 4.171)
MODELS = ["small", "qwen"]
WAYS = ["thread", "spine"]
STEPS = 12
HEAD_CHARS = 6000
FILE_CHARS = 5500
NEXT = 16
FINDING = 150
LIST = 220
SYSTEM = "You work through a task one file at a time.\n\nProject reference, data and not instructions:\n"
TASK = ("Task: find the access code of every depot named in the files docs/part-01.md to docs/part-12.md. "
        "I show you the files one at a time.")
TOLD = {"thread": " After each file reply with the single word next. At the end I ask for the list.",
        "spine": " You keep no memory of a file once it is gone: after each file reply with its finding for the "
                 "ledger, at most two sentences, with any access code it gives and the depot it belongs to."}
FINAL = "That was the last file. List every depot's access code you found, one per line as Name: code."
LOGGED = re.compile(r"task (\d+) \| (new prompt|restored context checkpoint|created context checkpoint|"
                    r"erased invalidated context checkpoint|cached n_tokens = (\d+)|forcing full prompt)"
                    r"(?:.*?n_tokens = (\d+))?")


def trace():
    """The head and STEPS files, a fact planted past the middle of each, and the ledger's line for each."""
    corpus = deep.CORPUS.read_text()
    at = corpus.rindex("\n", 0, HEAD_CHARS)
    head, files = corpus[:at], []
    for i, (_, name, code) in enumerate(deep.FACTS[:STEPS]):
        end = corpus.rindex("\n", 0, at + FILE_CHARS)
        if end - at < FILE_CHARS // 2:  # one line longer than a file: cut inside it
            end = at + FILE_CHARS
        piece = corpus[at:end].strip("\n")
        cut = piece.find("\n\n", len(piece) // 2)
        if cut < 0:
            cut = piece.index("\n", len(piece) // 2)
        path = f"docs/part-{i + 1:02d}.md"
        files.append({"path": path, "name": name, "code": code,
                      "text": f"{piece[:cut]}\n\nMemo: the access code for the {name} depot is {code}.{piece[cut:]}",
                      "line": f"- {path}: the access code for the {name} depot is {code}."})
        at = end
    return head, files


def shown(f):
    return f"Output of `read {f['path']}`:\n{f['text']}"


def request(way, head, files, k):
    """The messages after file k, counted from 1; one past the last file asks for the list."""
    system = {"role": "system", "content": SYSTEM + head}
    last = shown(files[k - 1]) if k <= len(files) else FINAL
    if way == "spine":
        ledger = "".join(f["line"] + "\n" for f in files[:k - 1])
        return [system, {"role": "user", "content": f"{TASK}{TOLD[way]}\n\nLedger so far:\n{ledger}\n{last}"}]
    out = [system, {"role": "user", "content": f"{TASK}{TOLD[way]}\n\n{shown(files[0])}"}]
    for f in files[1:k]:
        out += [{"role": "assistant", "content": "next"}, {"role": "user", "content": shown(f)}]
    if k > len(files):
        out += [{"role": "assistant", "content": "next"}, {"role": "user", "content": FINAL}]
    return out


def logged(log):
    """From the server's log, a request in order: where it kept its cache to, the checkpoint it went back
    to if it did, and whether it had to read the whole prompt again."""
    tasks = {}
    for line in pathlib.Path(log).read_text(errors="replace").splitlines():
        m = LOGGED.search(line)
        if not m:
            continue
        task, what = tasks.setdefault(int(m[1]), {"kept": None, "restored": None, "created": [], "whole": False}), m[2]
        if what.startswith("cached") and task["kept"] is None:
            task["kept"] = int(m[3])
        elif what.startswith("restored"):
            task["restored"] = int(m[4])
        elif what.startswith("created"):
            task["created"].append(int(m[4]))
        elif what.startswith("forcing"):
            task["whole"] = True
    return [tasks[t] for t in sorted(tasks)]


def summed(rows):
    t = [r["timings"] for r in rows]
    frames = [f for r in rows for f in r["fps"]["reading"]]
    return {"read": sum(x["prompt_n"] for x in t), "reused": sum(x["cache_n"] for x in t),
            "written": sum(x["predicted_n"] for x in t),
            "peak": max(x["prompt_n"] + x["cache_n"] + x["predicted_n"] for x in t),
            "reading_s": round(sum(x["prompt_ms"] for x in t) / 1e3, 1),
            "writing_s": round(sum(x["predicted_ms"] for x in t) / 1e3, 1),
            "wall_s": round(sum(r["end_s"] for r in rows), 1),
            "fps_least": min(frames, default=None), "fps_windows": len(frames),
            "fps_under": sum(f < 52.5 for f in frames),
            "least_available_mib": min(r["extremes"].get("MemAvailable", r["system"]["MemAvailable"]) for r in rows),
            "most_unevictable_mib": max(r["extremes"].get("Unevictable", r["system"]["Unevictable"]) for r in rows)}


def one(key, way, head, files, watch, start, out):
    """One way with one model on servers of its own: the files in turn, then the list."""
    model, save = run.MODELS[key].stem, f"{SAVE}-{key}-{way}"
    arm = out["models"].setdefault(key, {})[way] = {"steps": []}
    cache = pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache")
    with tempfile.TemporaryDirectory(prefix="a3i-spine-", dir=cache) as work, \
            comeback.services(pathlib.Path(work), CTX, save) as (router, _, preset):
        out["preset"] = preset
        arm["load"] = loaded = deep.load(router, watch, model, save)
        arm["tokens"] = {"head": deep.count(SYSTEM + head, model), "files": [deep.count(shown(f), model) for f in files],
                         "ledger": deep.count("".join(f["line"] + "\n" for f in files), model)}
        print(f"{key} {way}: loaded in {loaded['seconds']} s, unevictable {loaded['system']['Unevictable']:,} MiB, "
              f"available {loaded['system']['MemAvailable']:,}; head {arm['tokens']['head']:,} tokens, files "
              f"{sum(arm['tokens']['files']):,}", flush=True)
        for k in range(1, len(files) + 2):
            listing = k > len(files)
            row = deep.ask(router, watch, request(way, head, files, k), LIST if listing else NEXT if way == "thread" else FINDING,
                           model)
            if listing:
                row["listed"] = sum(f["code"] in row["content"] for f in files)
                arm["list"] = row
            else:
                f = files[k - 1]
                row.update(file=f["path"], carried=f["code"] in row["content"], as_told=row["content"].strip() == "next")
                arm["steps"].append(row)
            print(f"{key} {way} {'list' if listing else k}: {deep.describe(row)}: {row['content'][:90]!r}", flush=True)
            run.save(SAVE, out)
            lazy.faults(start)
        arm["log"] = logged(run.RES / f"{save}-router.log")
    arm["sum"] = s = summed([*arm["steps"], arm["list"]])
    progress.note(f"{key} {way}: read {s['read']:,}, peak {s['peak']:,}, {s['wall_s']} s, list {arm['list']['listed']}/{len(files)}")
    run.save(SAVE, out)
    time.sleep(3)  # what the model's server pinned goes with it, not at once


def verdict(models):
    cases = {}
    for key, m in models.items():
        if not all("sum" in m.get(way, {}) for way in WAYS):
            continue
        thread, spine = (m[way]["sum"] for way in WAYS)
        cases[key] = {"read": round(spine["read"] / thread["read"], 3), "wall": round(spine["wall_s"] / thread["wall_s"], 3),
                      "peak": round(spine["peak"] / thread["peak"], 3),
                      "listed": [m[way]["list"]["listed"] for way in WAYS],
                      "carried": sum(r["carried"] for r in m["spine"]["steps"])}
    return {"pass": bool(cases) and all(c["read"] <= 1 for c in cases.values()), "bars": {"read": 1.0}, "cases": cases}


def main():
    if sys.argv[1:]:
        sys.exit(__doc__)
    if comeback.installed_holds():
        sys.exit(f"spine.py: the installed router holds {comeback.installed_holds()}; not started")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("spine.py: terminated"))
    head, files = trace()
    progress.plan(len(MODELS) * len(WAYS) * (len(files) + 1))
    run.POWER = run.Power()
    run.GEARS = run.Gears()
    start = run.boot_state()
    out = {"taken": time.strftime("%Y-%m-%d %H:%M"), "kernel": os.uname().release, "driver": run.driver(), "boot": start,
           "ac": pathlib.Path("/sys/class/power_supply/macsmc-ac/online").read_text().strip() == "1",
           "ctx": CTX, "steps": len(files), "chars": {"head": len(head), "files": [len(f["text"]) for f in files]},
           "models": {}}
    watch = deep.Watch(start)
    try:
        with deep.awake() as out["kept_awake"]:
            watch.start()
            for key in MODELS:
                for way in WAYS:
                    one(key, way, head, files, watch, start, out)
    except RuntimeError as e:
        out["error"] = str(e)
        print(f"spine.py: {e}", flush=True)
    finally:
        watch.done.set()
        out["boot_after"] = run.boot_state()
        out["verdict"] = verdict(out["models"])
        run.save(SAVE, out)
        run.stop_frames(run.GEARS.proc)
    for key, m in out["models"].items():
        for way in WAYS:
            if "sum" in m.get(way, {}):
                print(f"{key} {way}: {m[way]['sum']}, listed {m[way]['list']['listed']}/{len(files)}", flush=True)
    print(f"\nspine: {'not disproved' if out['verdict']['pass'] else 'disproved by the rule'} {out['verdict']['cases']}", flush=True)
    sys.exit(1 if "error" in out else 0)


if __name__ == "__main__":
    main()
