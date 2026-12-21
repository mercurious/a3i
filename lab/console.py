#!/usr/bin/env python3
"""The lab's console: the run in flight in a browser page, with its numbers, what they show and its texts.

    python3 console.py [port]      serves http://127.0.0.1:18737/ (or the port given); leave it open,
                                   it waits for a run, shows it, and keeps the last one on screen until the next
    python3 console.py [port] --work SESSION   add the retained Pi timeline and controls; /?bench keeps the ordinary view

What progress.py keeps is all it reads, so nothing is switched on in the run (progress.py says what is kept).
The page is the governor's dashboard, ../governor/src/dashboard.html, which the governor serves at
/a3i/dashboard from its own data (../DOSSIER.md section 12.7): here it reads /state, and draws the cards
that have data. It is cards in a grid that folds to one column, a rail, at any width:
  run          the script, requests done of those planned, time, and what the server is doing (its log); the
               theme, system, light or dark, kept in the browser
  prompt       t/s now while a prompt is read (the log), else the last request's; a bar on the best at the
               same prompt size; a curve and a min, mean, max for each prompt size, as speeds compare only there
  generation   the same for the last request's generation (warm-ups of one token are left out)
  frames       the last frame window, a bar on 120 Hz with the 105 bar marked, a curve of every window
  GPU          the last second's clock (a bar on 1,296 MHz) and power, a curve of the clock (macos/gpufreq);
               under Asahi the same from the driver's gpu_stats file (run.GpuStats), and on a kernel
               without it the machine's power (run.Power) in its place
  insights     rules over the rows and readings, each saying what it compares (the page's `insights`), then
               the notes written with `progress.py note`, by an agent or by hand
  requests     newest first: prompt and generation t/s as bars on the best at the same prompt size (its colour),
               and within each phase the worst frame window, the GPU's mean clock and power
  texts        newest first: each request's prompt (folded) and its answer as it comes; an answer that is not
               streamed arrives whole when its request ends
Curves are monotone cubic splines, drawn by the page itself: no library is fetched.

The page is redrawn once a second, text and its curves, with no animation: a browser drawing beside the server is
a load on the GPU all the same (a terminal's animations alone cost 20-27% of prompt speed, DOSSIER.md section
4.50), so a run watched in the console is a run with the console open, and is said to be.
"""
import argparse
import contextlib
import http.server
import json
import os
import sqlite3
import pathlib
import statistics
import time
import urllib.parse

import progress
import witness

PORT = 18737  # 18733 llama-server, 18734 gate0's page, 18735 the governor, 18736 Splash
PAGE = pathlib.Path(__file__).resolve().parent.parent / "governor/src/dashboard.html"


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
    if "display" in s:
        out["display"] = s["display"]
    has_events = "pid" in s  # a run with a plan keeps them; a bare server log has none
    evs = events() if has_events else []
    rs = rows(evs)
    out.update(script=s.get("script"), started=s.get("started"), ended=s.get("ended"), rows=rs,
               done=s.get("done", 0), total=s.get("total", 0),
               notes=progress.NOTES.read_text() if has_events and progress.NOTES.exists() else "",
               fps=[[e["t"], e["fps"], e.get("max_gap_ms"), e.get("thermal")] for e in evs if e["kind"] == "fps"][-300:],
               gpu=seconds(evs, "gpu"),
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


def owner_socket(client, port):
    """Linux: require our UID at the client end, not just a loopback peer."""
    for family, ip in (("tcp", "0100007F"), ("tcp6", "0000000000000000FFFF00000100007F")):
        pair = [f"{ip}:{client:04X}", f"{ip}:{port:04X}"]
        with open("/proc/net/" + family) as sockets:
            for row in sockets:
                fields = row.split()
                if fields[1:3] == pair and fields[3] == "01":
                    return int(fields[7]) == os.getuid()
    return False


class Handler(http.server.BaseHTTPRequestHandler):
    def allowed(self):
        if not self.server.work:
            return True
        port = self.server.server_port
        host = f"127.0.0.1:{port}"
        if (self.headers.get("Host") == host
                and self.headers.get("Origin", "http://" + host) == "http://" + host
                and self.headers.get("Sec-Fetch-Site") not in ("cross-site", "same-site")
                and owner_socket(self.client_address[1], port)):
            return True
        self.send_error(403)
        return False

    def reply(self, body, kind="application/json", code=200):
        if kind == "application/json":
            body = json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            self.wfile.write(body)

    def do_GET(self):
        if not self.allowed():
            return
        url = urllib.parse.urlsplit(self.path)
        qs = urllib.parse.parse_qs(url.query)
        session = self.server.work
        try:
            if url.path == "/state":
                self.reply(state(qs))
                return
            if url.path == "/":
                page = PAGE.read_bytes()
                if session and url.query != "bench":
                    extra = pathlib.Path(__file__).with_name("work.html").read_bytes()
                    page = page.replace(b"<!-- lab:work -->", extra)
                self.reply(page, "text/html; charset=utf-8")
                return
            if session and url.path == "/work":
                self.reply(witness.feed(session, qs))
                if self.headers.get("X-A3i-Witness") == "dashboard":
                    self.server.seen = time.monotonic()
                return
            if session and url.path == "/watch":
                self.reply(dict(session=session, seen_s=round(time.monotonic() - self.server.seen, 1)
                                if self.server.seen else None))
                return
            if session and url.path.startswith("/capture/"):
                png = witness.image(session, url.path.removeprefix("/capture/"))
                if png:
                    self.reply(png, "image/png")
                    return
        except (ValueError, OverflowError) as e:
            self.reply({"error": str(e)}, code=400)
            return
        self.send_error(404)

    def do_POST(self):
        if not self.allowed():
            return
        if (self.path != "/control" or not self.server.work or self.headers.get("X-A3i-Witness") != "dashboard"
                or self.headers.get("Content-Type") != "application/json"
                or self.headers.get("Origin") != f"http://127.0.0.1:{self.server.server_port}"):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 65536:
                raise ValueError("bad control size")
            data = json.loads(self.rfile.read(size))
            if (not isinstance(data, dict) or data.get("session") != self.server.work
                    or data.get("action") not in ("pause", "resume", "stop", "end", "review")
                    or not isinstance(data.get("run"), str)):
                raise ValueError("invalid session or control")
            self.reply(witness.control(**data))
        except (TypeError, ValueError, sqlite3.Error) as e:
            self.reply({"error": str(e)}, code=409)

    def log_message(self, *args):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("port", nargs="?", type=int, default=PORT)
    parser.add_argument("--work")
    args = parser.parse_args()
    port = args.port
    if args.work:
        with contextlib.closing(witness.connect(args.work)) as db:
            witness.status(db)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.work = args.work
    server.seen = None
    print(f"console.py: http://127.0.0.1:{port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
