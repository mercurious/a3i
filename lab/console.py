#!/usr/bin/env python3
"""The lab's console: the run in flight in a browser page, with its numbers, what they show and its texts.

    python3 console.py [port]      serves http://127.0.0.1:18737/ (or the port given); leave it open,
                                   it waits for a run, shows it, and keeps the last one on screen until the next

What progress.py keeps is all it reads, so nothing is switched on in the run (progress.py says what is kept).
The page is cards in a grid that folds to one column, a rail, at any width:
  run          the script, requests done of those planned, time, and what the server is doing (its log); the
               theme, system, light or dark, kept in the browser
  prompt       t/s now while a prompt is read (the log), else the last request's; a bar on the best at the
               same prompt size; a curve and a min, mean, max for each prompt size, as speeds compare only there
  generation   the same for the last request's generation (warm-ups of one token are left out)
  frames       the last frame window, a bar on 120 Hz with the 105 bar marked, a curve of every window
  GPU          the last second's clock (a bar on 1,296 MHz) and power, a curve of the clock (macos/gpufreq);
               under Asahi the machine's power (run.Power) in its place
  insights     rules over the rows and readings, each saying what it compares (`insights`), then the notes
               written with `progress.py note`, by an agent or by hand
  requests     newest first: prompt and generation t/s as bars on the best at the same prompt size (its colour),
               and within each phase the worst frame window, the GPU's mean clock and power
  texts        newest first: each request's prompt (folded) and its answer as it comes; an answer that is not
               streamed arrives whole when its request ends
Curves are monotone cubic splines, drawn by the page itself: no library is fetched.

The page is redrawn once a second, text and its curves, with no animation: a browser drawing beside the server is
a load on the GPU all the same (a terminal's animations alone cost 20-27% of prompt speed, DOSSIER.md section
4.50), so a run watched in the console is a run with the console open, and is said to be.
"""
import http.server
import json
import pathlib
import statistics
import sys
import time
import urllib.parse

import progress

PORT = 18737  # 18733 llama-server, 18734 gate0's page, 18735 the governor, 18736 Splash
PAGE = pathlib.Path(__file__).resolve().parent / "console.html"
FPS_BAR = 105.0  # gate 1's bar for the frame rate under prefill (DOSSIER.md section 8)


def events():
    try:
        lines = progress.EVENTS.read_text().splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:  # a line being written
            pass
    return out


def windows(evs, a, b):
    """The readings of a kind that lie for at least 80% inside [a, b], as run.Gears counts its windows."""
    return [e for e in evs if e["seconds"] > 0 and (min(e["t"], b) - max(e["t"] - e["seconds"], a)) / e["seconds"] >= 0.8]


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.fmean(xs), 1) if xs else None


def rows(evs):
    fps = [e for e in evs if e["kind"] == "fps"]
    gpu = [e for e in evs if e["kind"] == "gpu"]
    power = [{**e, "seconds": 1.0} for e in evs if e["kind"] == "power"]
    out = []
    for e in evs:
        if e["kind"] != "timed" or e.get("prompt_ms") is None:
            continue
        split = e["t"] - (e["predicted_ms"] or 0) / 1e3
        r = {"request": e["request"], "prompt_n": e["prompt_n"], "prompt_tps": round(e["prompt_per_second"] or 0, 1),
             # a warm-up generates one token and the server gives it 0 t/s: no generation speed to show
             "predicted_n": e["predicted_n"],
             "predicted_tps": round(e["predicted_per_second"], 2) if (e["predicted_n"] or 0) > 1 else None,
             "prompt_s": round(e["prompt_ms"] / 1e3, 1)}
        for phase, (a, b) in (("prefill", (split - e["prompt_ms"] / 1e3, split)), ("decode", (split, e["t"]))):
            w = windows(fps, a, b)
            g = windows(gpu, a, b)
            p = windows(power, a, b)
            r[phase] = {"fps_min": min((x["fps"] for x in w), default=None),
                        "gap_ms": max((x.get("max_gap_ms", 0) for x in w), default=None) if w and "max_gap_ms" in w[0] else None,
                        "thermal": max((x.get("thermal", 0) for x in w), default=None) if w and "thermal" in w[0] else None,
                        "mhz": mean(x["mhz"] for x in g), "gpu_w": mean(x["gpu_w"] for x in g),
                        "system_w": mean(x.get("Total System Power") for x in p)}
        out.append(r)
    return out


def spread(xs):
    return (max(xs) - min(xs)) / statistics.fmean(xs) if len(xs) > 1 and statistics.fmean(xs) else 0.0


def insights(rs, evs):
    """What the readings show so far. Each rule names what it compares; none fires on fewer readings than it needs."""
    out = []
    fps = [e for e in evs if e["kind"] == "fps"]
    if fps:
        worst = min(fps, key=lambda e: e["fps"])
        where = next((f"in request {r['request']}'s {ph}" for r in rs for ph in ("prefill", "decode")
                      if r[ph]["fps_min"] == worst["fps"]), "between requests or in one not yet timed")
        bar = f"under the {FPS_BAR:.0f} bar" if worst["fps"] < FPS_BAR else f"above the {FPS_BAR:.0f} bar"
        out.append(f"Worst frame window so far: {worst['fps']:.1f} FPS, {where}; {bar} (of {len(fps)} windows).")
        gaps = [e["max_gap_ms"] for e in fps if "max_gap_ms" in e]
        if gaps and max(gaps) > 50:
            out.append(f"Longest gap between presented frames: {max(gaps):.0f} ms (one frame at 120 Hz is 8.3 ms).")
        thermal = [e["thermal"] for e in fps if "thermal" in e]
        if thermal and max(thermal) > 0:
            first = next(e for e in fps if e.get("thermal", 0) == max(thermal))
            out.append(f"Thermal state rose to {max(thermal)} (0 nominal, 3 critical) "
                       f"{time.strftime('%H:%M:%S', time.localtime(first['t']))}.")
    by_n = {}
    for r in rs:
        by_n.setdefault(r["prompt_n"], []).append(r)
    for n, same in by_n.items():
        if len(same) < 2:
            continue
        for key, label in (("prompt_tps", "prompt"), ("predicted_tps", "generation")):
            timed = [r for r in same if r[key]]
            xs = [r[key] for r in timed]
            if len(xs) < 2:
                continue
            out.append(f"{label.capitalize()} speed over {len(xs)} requests of {n:,} tokens: {min(xs):,.1f}-{max(xs):,.1f} t/s "
                       f"({spread(xs):.0%} spread)" + ("." if spread(xs) < 0.05 else ", over 5%: look at what differs."))
            drift = xs[-1] / xs[0] - 1
            if len(xs) >= 3 and abs(drift) >= 0.05:
                out.append(f"{label.capitalize()} in request {timed[-1]['request']} is {drift:+.0%} on request "
                           f"{timed[0]['request']} at the same prompt: a drift, not noise, if it holds.")
    for phase, label in (("prefill", "prompt"), ("decode", "generation")):
        mhz = [r[phase]["mhz"] for r in rs if r[phase]["mhz"]]
        w = [r[phase]["gpu_w"] for r in rs if r[phase]["gpu_w"]]
        sw = [r[phase]["system_w"] for r in rs if r[phase]["system_w"]]
        if mhz:
            out.append(f"GPU during {label}: {statistics.fmean(mhz):,.0f} MHz mean while on, {statistics.fmean(w):.1f} W "
                       f"(1,296 MHz is its top clock, DOSSIER.md section 4.20).")
        elif sw:
            out.append(f"Machine during {label}: {statistics.fmean(sw):.1f} W total system power (run.Power).")
    if rs and not fps:
        out.append("No frame windows: this run has no frame counter beside it (no desktop block).")
    return out


def seconds(evs, kind):
    """gpufreq's readings (every 250 ms) as one a second, [t, mean MHz while on, W], the last ten minutes."""
    out = {}
    for e in evs:
        if e["kind"] == kind:
            out.setdefault(int(e["t"]), []).append(e)
    return [[sec + 0.5, mean(e["mhz"] for e in group), mean(e["gpu_w"] for e in group)]
            for sec, group in sorted(out.items())][-600:]


def current():
    s = progress.watched()
    if s is not None:
        return s, "running"
    try:
        return json.loads(progress.STATE.read_text()), "ended"
    except (OSError, ValueError):
        return None, "waiting"


def state(query):
    s, status = current()
    out = {"status": status, "now": time.time()}
    if s is None:
        return out
    has_events = "pid" in s  # a run with a plan keeps them; a bare server log has none
    evs = events() if has_events else []
    rs = rows(evs)
    out.update(script=s.get("script"), started=s.get("started"), ended=s.get("ended"), rows=rs,
               done=s.get("done", 0), total=s.get("total", 0),
               insights=insights(rs, evs), notes=progress.NOTES.read_text() if has_events and progress.NOTES.exists() else "",
               fps=[[e["t"], e["fps"]] for e in evs if e["kind"] == "fps"][-300:], gpu=seconds(evs, "gpu"),
               power=[[e["t"], e.get("Total System Power")] for e in evs if e["kind"] == "power"][-600:])
    if status == "running":
        out["line"] = progress.render(s)
        out["live"] = progress.reading(s["log"]) if s.get("log") else {"phase": "no log"}
    elif s.get("ended"):
        out["line"] = (f"ended {time.strftime('%H:%M:%S', time.localtime(s['ended']))}, {s.get('done', 0)}/{s.get('total', 0)} "
                       f"requests in {progress.clock(s['ended'] - s['started'])}")
    else:
        out["status"] = "stopped"
        out["line"] = f"stopped without ending (killed), {s.get('done', 0)}/{s.get('total', 0)} requests"
    request = s.get("request")
    out["request"] = request
    if has_events and request is not None:
        if str(request) != query.get("request", [""])[0] or s.get("started") != float(query.get("started", ["0"])[0] or 0):
            prompt = progress.PROMPT.read_text(errors="replace") if progress.PROMPT.exists() else ""
            out["prompt"] = prompt[:200_000]
            out["prompt_chars"] = len(prompt)
            offset = 0
        else:
            offset = int(query.get("said", ["0"])[0] or 0)
        try:
            with open(progress.RESPONSE, "rb") as f:
                f.seek(offset)
                data = f.read()
        except OSError:
            data = b""
        out["said"] = data.decode(errors="replace")
        out["said_offset"] = offset + len(data)
    return out


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/state":
            body, kind = json.dumps(state(urllib.parse.parse_qs(url.query))).encode(), "application/json"
        elif url.path == "/":
            body, kind = PAGE.read_bytes(), "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else PORT
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"console.py: http://127.0.0.1:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
