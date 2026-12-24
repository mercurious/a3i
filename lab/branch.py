#!/usr/bin/env python3
"""What coming back to the earlier of two conversations costs after an unload (DOSSIER.md section 4.196).

    branch.py shipped        results/air/branch-shipped.json, -router.log, -governor.log
    BRANCH_BIN=<dir> branch.py built     the same with the server and libraries in <dir>

comeback.py's private router and governor, with A3I_SLOT_BRANCH=1 as the Air's unit has it. Gemma,
greedy, replies of up to 16 tokens, no thinking. A long conversation of two turns over about 5,400
tokens of llama.cpp's documentation, then a short one about something else, which leaves the long one
in the server's RAM cache. The governor unloads the model and saves the slot: the short conversation,
and the long one as its secondary branch. Then the long conversation's second turn is asked again,
which is the saved text less its last reply: the server has to step back in the branch.

The row of the return: seconds to the first piece of the answer and to its end, tokens read and reused,
whether the reply is the one given before the unload, what the governor observed, and what the router's
log says of the branch saved and restored. Two loads, four completions.

No verdict. A GPU halt, an OOM kill or a suspend ends the run. Refuses to start while the installed
router holds a model. Watch it with `progress.py dash`.
"""
import os
import pathlib
import re
import sys
import tempfile
import time

import comeback
import gate1
import lazy
import progress
import run

LONG = ["In one sentence, what is this documentation for?", "Name one build option it mentions."]
SHORT = [{"role": "system", "content": "You answer in one word."},
         {"role": "user", "content": "What colour is a clear sky at noon?"}]


def branch_lines(log):
    """What the server said of the secondary branch and of the checkpoints it stepped back to."""
    said = re.findall(r"(?:saved|restored) secondary branch: [^\n]*|restored context checkpoint[^\n]*", log.read_text(errors="replace"))
    return [" ".join(line.split()) for line in said]


def main():
    arm = sys.argv[1] if len(sys.argv) == 2 else None
    if arm not in ("shipped", "built") or (arm == "built") != bool(os.environ.get("BRANCH_BIN")):
        sys.exit(__doc__)
    if arm == "built":
        gate1.PACED_DIR = pathlib.Path(os.environ["BRANCH_BIN"]).resolve().parent
        gate1.PACED_SERVER = gate1.PACED_DIR / "bin/llama-server"
    if comeback.installed_holds():
        sys.exit(f"branch.py: the installed router holds {comeback.installed_holds()}; not started")
    save = f"branch-{arm}"
    progress.plan(len(LONG) + 2)
    run.POWER = run.Power()
    run.GEARS = run.Gears()
    start = run.boot_state()
    out = {"taken": time.strftime("%Y-%m-%d %H:%M"), "kernel": os.uname().release, "driver": run.driver(), "boot": start,
           "ac": pathlib.Path("/sys/class/power_supply/macsmc-ac/online").read_text().strip() == "1",
           "model": comeback.MODEL, "arm": arm, "server": str(gate1.PACED_SERVER), "build": []}
    messages = [{"role": "system", "content": "You are a terse assistant."}]
    cache = pathlib.Path(os.environ.get("XDG_CACHE_HOME") or pathlib.Path.home() / ".cache")
    try:
        with tempfile.TemporaryDirectory(prefix="a3i-branch-", dir=cache) as work, \
                comeback.services(pathlib.Path(work), save=save) as (router, slots, preset):
            out.update(preset=preset, before=lazy.system())
            for i, question in enumerate(LONG):
                messages.append({"role": "user", "content": (run.prompt_text(comeback.TEXT_CHARS) + "\n\n" if not i else "") + question})
                row = comeback.ask(messages)
                out["build"].append(row)
                print(f"long, turn {i + 1}: end {row['end_s']} s, read {row['timings']['prompt_n']}, "
                      f"reused {row['timings']['cache_n']}: {row['content']!r}", flush=True)
                run.save(save, out)
                lazy.faults(start)
                if i < len(LONG) - 1:
                    messages.append({"role": "assistant", "content": row["content"]})
            reply = out["build"][-1]["content"]
            out["short"] = comeback.ask(SHORT)
            print(f"short: end {out['short']['end_s']} s, read {out['short']['timings']['prompt_n']}: "
                  f"{out['short']['content']!r}", flush=True)
            out["libraries"] = run.mapped(comeback.worker(router))
            out["unload"] = comeback.unload(router, slots)
            lazy.faults(start)
            row = comeback.ask(messages)
            row["same_reply"] = row["content"] == reply
            out["return"] = row
            out["branch"] = branch_lines(run.RES / f"{save}-router.log")
            progress.note(f"{arm}: back in the earlier conversation after {row['first_s']} s, read "
                          f"{row['timings']['prompt_n']}, reused {row['timings']['cache_n']}, the same reply: {row['same_reply']}")
            print(f"return: first {row['first_s']} s, end {row['end_s']} s, read {row['timings']['prompt_n']}, reused "
                  f"{row['timings']['cache_n']}, same reply {row['same_reply']}, slot {out['unload']['slot_mib']}", flush=True)
            for line in out["branch"]:
                print(f"  {line}", flush=True)
            run.save(save, out)
            lazy.faults(start)
    finally:
        out["boot_after"] = run.boot_state()
        run.save(save, out)
        run.stop_frames(run.GEARS.proc)


if __name__ == "__main__":
    main()
