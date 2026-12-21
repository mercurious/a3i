#!/usr/bin/env python3
"""Progress of the lab run in flight: a bar, in the run's own terminal and in any other.

    python3 progress.py          the bar, redrawn every second; with no run in flight it waits for the next,
                                 and after a run for the one after: leave it open, Ctrl-C ends it
    python3 progress.py once     one line and out
    python3 progress.py text     no bar: each request's prompt and answer as text, a line of progress before each;
                                 the prompt cut to its first and last 300 characters; waits like the bar
    python3 progress.py text full   the same with the whole prompt
    python3 progress.py dash     a panel for a terminal beside the run, where a browser costs too much memory
                                 for console.py: the bar, each request's tokens and t/s, the frame rate, the
                                 GPU's clock, power and die, memory and swap, the last notes; waits like the bar
    python3 progress.py note <text> a line for the console's notes (an agent's or yours), kept until the next run
    python3 console.py           all of it in a browser: see console.py
    python3 progress.py work SESSION status   retained §15 trials and CLI controls (see witness.py)

Nothing to switch on. gate1.server tells this module which log its llama-server writes, and a script that
knows how many requests it will send says so (`plan`, then `step` after each: bench.py and metal.py do).
The state is in results/.progress.json; the request in flight is read from the server's log, which has a
line for every batch of a prompt (tokens read, share of the prompt, tokens a second) and none while it
generates. A run started in a terminal draws the bar on its last line itself; a run started elsewhere (by
an agent, under tee, in the background) is watched with `progress.py` from any terminal. With no state,
the newest server log under results/ that was written in the last minute is read instead: the request in
flight alone, no count.

The estimate of the time left is the time since the plan over the requests done: loads, warm-ups and
idle readings are in it, so it is rough until a few requests are in.

The texts are those of requests sent through run.http_json and gate2.complete (gate 1 and 2, parity.py,
bench.py, metal.py, idle.py and every warm-up), kept for the request in flight alone in
results/.progress-prompt.txt and .progress-response.txt. A streamed answer is written as it arrives; an
answer that is not streamed arrives whole when the request ends, and no request is streamed for the
watching. A prompt sent as token ids has no text on the client's side and is said to be that.

For the console, a run also keeps results/.progress-events.jsonl, one reading a line with its wall time
(`event`): each request asked and its timings, each frame window of es2gears or macos/frames, each
reading of macos/gpufreq and, once a second, of run.Power. Notes are in results/.progress-notes.md.
"""
import atexit
import json
import os
import pathlib
import re
import shutil
import sys
import threading
import time

WIDTH = 30
ROWS = 8  # requests and notes `dash` keeps on the screen
state = {}
shown = False  # the bar is on the terminal's last line


def directory(path):
    """Select a private console before the first event, never during a run."""
    global RES, STATE, PROMPT, RESPONSE, EVENTS, NOTES
    if state:
        raise RuntimeError("progress already started")
    RES = path
    STATE = RES / ".progress.json"
    PROMPT = RES / ".progress-prompt.txt"
    RESPONSE = RES / ".progress-response.txt"
    EVENTS = RES / ".progress-events.jsonl"
    NOTES = RES / ".progress-notes.md"


directory(pathlib.Path(__file__).resolve().parent / "results")


def write():
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    os.replace(tmp, STATE)


def begin():
    if state:
        return
    state.update(pid=os.getpid(), script=" ".join([pathlib.Path(sys.argv[0]).name, *sys.argv[1:]]), started=time.time(),
                 done=0, total=0, log=None)
    EVENTS.write_text("")
    NOTES.write_text("")
    atexit.register(end)
    if sys.stderr.isatty():
        sys.stdout = Clearing(sys.stdout)
        threading.Thread(target=draw, daemon=True).start()


def plan(requests):
    """So many more requests are coming. A script may plan more than once: the counts add up."""
    begin()
    state.setdefault("planned", time.time())
    state["total"] += requests
    write()


def step():
    """One planned request is over."""
    begin()
    state["done"] += 1
    write()


def server(log):
    """A llama-server has been started and writes this log."""
    begin()
    state["log"] = str(log)
    write()


def asked(body):
    """A completion request is about to be sent."""
    begin()
    prompt = body.get("prompt", body.get("messages", ""))
    if isinstance(prompt, list) and prompt and isinstance(prompt[0], int):
        prompt = f"({len(prompt):,} token ids: no text on the client's side)"
    elif isinstance(prompt, list):
        prompt = "\n".join(f"[{m.get('role')}] {m.get('content')}" if isinstance(m, dict) else str(m) for m in prompt)
    PROMPT.write_text(str(prompt))
    RESPONSE.write_text("")
    state["request"] = state.get("request", 0) + 1
    write()
    event("asked", request=state["request"], n_predict=body.get("n_predict"))


def event(kind, **values):
    """A reading for the console, with its wall time."""
    begin()
    with open(EVENTS, "a") as f:
        f.write(json.dumps({"t": round(time.time(), 3), "kind": kind, **values}) + "\n")


def note(text):
    """A line beside the dashboard's insights, kept until the next run."""
    with open(NOTES, "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {text}\n")


def timed(timings):
    """The server's timings of the request that has just ended."""
    event("timed", request=state.get("request"), **{k: timings.get(k) for k in (
        "prompt_n", "prompt_ms", "prompt_per_second", "predicted_n", "predicted_ms", "predicted_per_second")})


def said(text):
    """A piece of the answer, or all of it."""
    if text:
        with open(RESPONSE, "a") as f:
            f.write(text)


def answered(reply):
    """The reply to a request that was not streamed, as /completion or the chat API gives it."""
    choices = reply.get("choices") or [{}]
    said(reply.get("content") or (choices[0].get("message") or {}).get("content") or choices[0].get("text") or "")
    if "timings" in reply:
        timed(reply["timings"])


class Stream:
    """The pieces of a streamed /completion, taken from its server-sent events as they arrive."""

    def __init__(self):
        self.rest = b""

    def feed(self, data):
        *lines, self.rest = (self.rest + data).split(b"\n")
        for line in lines:
            if line.startswith(b"data: {"):
                try:
                    piece = json.loads(line[6:])
                except ValueError:
                    continue
                said(piece.get("content"))
                if "timings" in piece and piece.get("stop"):
                    timed(piece["timings"])


def end():
    state["ended"] = time.time()
    write()
    clear()


def clear():
    global shown
    if shown:
        sys.stderr.write("\r\033[K")
        sys.stderr.flush()
        shown = False


class Clearing:
    """Standard output that takes the bar off the last line before it writes there."""

    def __init__(self, out):
        self.out = out

    def write(self, text):
        clear()
        return self.out.write(text)

    def __getattr__(self, name):
        return getattr(self.out, name)


def draw():
    global shown
    while "ended" not in state:
        time.sleep(1)
        sys.stderr.write("\r" + render(state)[:shutil.get_terminal_size().columns - 1] + "\033[K")
        sys.stderr.flush()
        shown = True


def reading(log):
    """What the server is doing, from the end of its log: {"phase": no log|loading|between|reading|generating},
    and while it reads or after, the tokens read, of how many, at what rate, for how long."""
    try:
        with open(log, "rb") as f:
            f.seek(max(0, os.path.getsize(log) - 65536))
            lines = [s for s in f.read().decode(errors="replace").splitlines() if "print_timing" in s]
    except OSError:
        return {"phase": "no log"}
    if not lines:
        return {"phase": "loading"}
    m = re.search(r"prompt processing, n_tokens = *(\d+), progress = *([\d.]+), t = *([\d.]+) s / *([\d.]+) tokens", lines[-1])
    if not m:
        return {"phase": "between"}
    read, share, seconds, rate = int(m[1]), float(m[2]), float(m[3]), float(m[4])
    return {"phase": "generating" if share >= 1 else "reading", "read": read, "of": round(read / share) if share else 0,
            "share": min(share, 1.0), "seconds": seconds, "rate": rate}


def in_flight(log):
    """(share of the request's prompt read, what the server is doing), from the end of its log."""
    r = reading(log)
    if r["phase"] == "reading":
        return r["share"], f"reading {r['read']:,} of {r['of']:,} tokens, {r['rate']:.0f} t/s, {r['seconds']:.0f} s"
    if r["phase"] == "generating":
        return 1.0, f"generating, after {r['read']:,} tokens at {r['rate']:.0f} t/s"
    return 0.0, {"no log": "no server log", "loading": "loading the model", "between": "between requests"}[r["phase"]]


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def render(s):
    share, doing = in_flight(s["log"]) if s.get("log") else (0.0, "no server yet")
    name = pathlib.Path(s["log"]).stem if s.get("log") else ""
    if s.get("total"):
        done, total = s["done"], s["total"]
        part = min(1.0, (done + 0.9 * share * (done < total)) / total)
        left = f"  about {clock((time.time() - s['planned']) / done * (total - done))} left" if 0 < done < total else ""
        count = f"{part:4.0%}  {done}/{total} requests{left}"
    else:
        part, count = share, "this request"
    bar = "#" * int(part * WIDTH)
    return f"[{bar:{WIDTH}s}] {count}  {clock(time.time() - s['started'])}  {name}: {doing}"


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return True


def watched():
    """The state a run left, or with none in flight the newest server log that is still being written."""
    dead = None
    finished = 0
    try:
        s = json.loads(STATE.read_text())
        if "ended" not in s and alive(s["pid"]):
            return s
        dead = s.get("log")
        # A plan can start several servers in a minute. Its previous logs
        # aren't a second, unplanned run when the last one closes.
        finished = s["ended"] if "ended" in s else STATE.stat().st_mtime
    except (OSError, ValueError):
        pass
    logs = ((p.stat().st_mtime, p) for p in RES.rglob("gate1-*.log") if str(p) != dead)
    mtime, log = max(logs, default=(0, None))
    if mtime <= finished or time.time() - mtime >= 60:
        return None
    return {"log": str(log), "started": getattr(log.stat(), "st_birthtime", mtime), "script": "a run without a plan"}


def texts(full):
    """Each request's prompt and answer as they come, for as long as a run is in flight."""
    request, offset = None, 0
    while (s := watched()) is not None and "pid" in s:
        if s.get("request") != request and "request" in s:
            request, offset = s["request"], 0
            prompt = PROMPT.read_text(errors="replace")
            if not full and len(prompt) > 700:
                prompt = f"{prompt[:300]}\n  … {len(prompt) - 600:,} characters …\n{prompt[-300:]}"
            print(f"\n\n{render(s)}\n── request {request}, prompt of {len(PROMPT.read_bytes()):,} bytes\n{prompt}\n── answer", flush=True)
        try:
            with open(RESPONSE, errors="replace") as f:
                f.seek(offset)
                new = f.read()
                offset = f.tell()
        except OSError:
            new = ""
        sys.stdout.write(new)
        sys.stdout.flush()
        time.sleep(0.5)


def bar():
    while (s := watched()) is not None:
        sys.stdout.write("\r" + render(s)[:shutil.get_terminal_size().columns - 1] + "\033[K")
        sys.stdout.flush()
        time.sleep(1)


class Panel:
    """What `dash` shows under the bar, taken from the run's events as they are written."""

    def __init__(self):
        self.offset = 0
        self.requests = []  # the `timed` event of each request that has ended
        self.fps = []
        self.gpu = None

    def read(self):
        try:
            with open(EVENTS, "rb") as f:
                f.seek(self.offset)
                *whole, _ = f.read().split(b"\n")
        except OSError:
            return
        self.offset += sum(len(line) + 1 for line in whole)
        for line in whole:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("kind") == "timed":
                self.requests.append(e)
            elif e.get("kind") == "fps":
                self.fps.append(e["fps"])
            elif e.get("kind") == "gpu":
                self.gpu = e

    def lines(self, s):
        self.read()
        out = [s["script"], render(s), ""]
        if self.requests:
            out.append("request  tokens in     t/s     out     t/s")
            for e in self.requests[-ROWS:]:
                wrote = f"{e['predicted_per_second']:7.1f}" if (e["predicted_n"] or 0) > 1 else "      –"
                out.append(f"{e['request'] or 0:7d} {e['prompt_n'] or 0:10,} {e['prompt_per_second'] or 0:7.1f} "
                           f"{e['predicted_n'] or 0:7,} {wrote}")
            out.append("")
        if self.fps:
            out.append(f"frames   {self.fps[-1]:.1f} FPS, worst {min(self.fps):.1f} of {len(self.fps)} windows")
        if self.gpu:
            clock = f"{self.gpu['mhz']:.0f} MHz, on {1 - self.gpu['off']:.0%}" if self.gpu.get("mhz") else "off"
            die = die_c()
            out.append(f"GPU      {clock}, {self.gpu['gpu_w']:.1f} W" + (f", die {die:.0f} °C" if die else ""))
        out += memory()
        try:
            notes = NOTES.read_text().splitlines()[-ROWS:]
        except OSError:
            notes = []
        return out + ["", *notes] if notes else out


def die_c():
    """The GPU's die from the asahi driver's gpu_stats, on a kernel that has the file (run.GpuStats)."""
    try:
        for path in pathlib.Path("/sys/class/drm").glob("card*/device/gpu_stats"):
            for line in path.read_text().splitlines():
                if line.startswith("temp_mc "):
                    return int(line.split()[1]) / 1e3
    except (OSError, ValueError):
        pass
    return None


def memory():
    """A line of /proc/meminfo, in MiB; none where there is no such file."""
    try:
        with open("/proc/meminfo") as f:
            mib = {key: int(rest.split()[0]) // 1024 for key, _, rest in (line.partition(":") for line in f)}
    except OSError:
        return []
    return [f"memory   {mib['MemAvailable']:,} MiB available of {mib['MemTotal']:,}, "
            f"swap {mib['SwapTotal'] - mib['SwapFree']:,} of {mib['SwapTotal']:,} in use"]


def dash():
    panel = Panel()
    while (s := watched()) is not None:
        columns = shutil.get_terminal_size().columns - 1
        sys.stdout.write("\033[H\033[J" + "\n".join(line[:columns] for line in panel.lines(s)) + "\n")
        sys.stdout.flush()
        time.sleep(1)


def main():
    args = sys.argv[1:]
    if args[:1] == ["work"]:
        import witness
        return witness.cli(args[1:])
    if args == ["once"]:
        s = watched()
        if s is None:
            sys.exit("progress.py: no lab run in flight")
        print(f"{s['script']}\n{render(s)}")
        return
    if args[:1] == ["note"] and len(args) > 1:
        note(" ".join(args[1:]))
        return
    if args and args not in (["text"], ["text", "full"], ["dash"]):
        sys.exit(__doc__)
    try:
        while True:
            sys.stdout.write("\rwaiting for a lab run …\033[K")
            sys.stdout.flush()
            while (s := watched()) is None or (args and "pid" not in s):
                time.sleep(1)
            print(f"\r{s['script']}\033[K")
            if args == ["dash"]:
                dash()
            elif args:
                texts(args == ["text", "full"])
            else:
                bar()
            print("\nthe run has ended")
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
