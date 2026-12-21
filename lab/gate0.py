#!/usr/bin/env python3
"""Gate 0: do idle gaps between short GPU jobs keep the desktop smooth while Chrome is busy?

    gate0.py            full run: clean / video / clean / scroll / clean / webgl / clean
    gate0.py smoke      idle-only pass over the three Chrome workloads (plumbing check)
    gate0.py dose       clean / WebGL at 1/3 frame budget / WebGL at 2/3: does the damage
                        scale with how much GPU time the foreground needs?

Each block runs the same calibrated `vkprobe load` patterns. Chrome blocks start a separate
Chrome (own throwaway profile) on gate0/page.html, which reports its own frame pacing.
Pass (DOSSIER.md section 8): 2 ms jobs with a 0.5-2 ms gap hold >=105 FPS at >=50% GPU duty
with Chrome busy as well as on a clean desktop.

Results land in results/gate0.json (results/gate0-dose.json for `dose`).
"""
import contextlib
import functools
import http.server
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

import run

G0 = run.LAB / "gate0"
PORT = 18734
CHROME = shutil.which("google-chrome") or "chromium-browser"
SECONDS = 12.0
FPS_BAR, DUTY_BAR = 105.0, 0.5
POLICIES = sorted(pathlib.Path("/sys/devices/system/cpu/cpufreq").glob("policy*"))

reports = []   # (monotonic time, parsed query) from the page
samples = []   # (monotonic time, [MHz per cpufreq policy], Chrome CPU seconds)
profile_dir = None
parking = threading.Event()
parked = threading.Event()


class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        if url.path == "/parked" and parking.is_set():
            self.send_response(204)
            self.end_headers()
            parked.set()
            return
        if url.path != "/report":
            return super().do_GET()
        reports.append((time.monotonic(), dict(urllib.parse.parse_qsl(url.query))))
        self.send_response(204)
        if parking.is_set():
            self.send_header("X-A3i-Park", "1")
        self.end_headers()

    def log_message(self, *args):
        pass


def chrome_cpu_seconds():
    """CPU time of every process started from the throwaway profile."""
    if not profile_dir:
        return 0.0
    ticks = 0
    for stat in pathlib.Path("/proc").glob("[0-9]*/stat"):
        try:
            if profile_dir.encode() not in (stat.parent / "cmdline").read_bytes():
                continue
            f = stat.read_text().rsplit(")", 1)[1].split()
            ticks += int(f[11]) + int(f[12])
        except OSError:
            pass
    return ticks / os.sysconf("SC_CLK_TCK")


def sampler():
    while True:
        mhz = [int((p / "scaling_cur_freq").read_text()) / 1000 for p in POLICIES]
        samples.append((time.monotonic(), mhz, chrome_cpu_seconds()))
        time.sleep(1.0)


def window_stats(t0, t1):
    """What Chrome and the CPU governor did during one measured phase."""
    out = {}
    s = [x for x in samples if t0 <= x[0] <= t1]
    if len(s) >= 2:
        out["cpufreq_mhz"] = [round(sum(x[1][i] for x in s) / len(s)) for i in range(len(POLICIES))]
        out["chrome_cpu_cores"] = round((s[-1][2] - s[0][2]) / (s[-1][0] - s[0][0]), 2)
    r = [q for t, q in reports if t0 + 1.0 <= t <= t1]
    if r:
        ms = sum(float(q["ms"]) for q in r)
        frames = sum(int(q["frames"]) for q in r)
        out["chrome"] = {
            "fps": round(frames / ms * 1e3, 1),
            "late_pct": round(100 * sum(int(q["late"]) for q in r) / max(frames, 1), 1),
            "late25_pct": round(100 * sum(int(q["late25"]) for q in r) / max(frames, 1), 1),
            "max_frame_gap_ms": max(float(q["maxdt"]) for q in r),
            "video_fps": round(sum(int(q["vframes"]) for q in r) / ms * 1e3, 1),
            "video_dropped": sum(int(q.get("vdropped", 0)) for q in r),
            "renderer": r[-1]["renderer"],
        }
    return out


def make_clip():
    clip = G0 / "clip.webm"
    if not clip.exists():
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
             "testsrc2=size=1920x1080:rate=60,noise=alls=12:allf=t", "-t", "20", "-c:v", "libvpx-vp9",
             "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1", "-b:v", "8M", str(clip)],
            check=True)


def launch_chrome(browser, profile, url, *, env=None):
    return subprocess.Popen(
        [browser, f"--user-data-dir={profile}", "--no-first-run",
         "--no-default-browser-check",
         "--password-store=basic", "--autoplay-policy=no-user-gesture-required",
         # es2gears takes focus; keep Chrome rendering as it would with the user in it
         "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
         "--disable-background-timer-throttling", "--window-size=1800,1100",
         f"--app={url}"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def start_chrome(mode):
    global profile_dir
    parking.clear()
    parked.clear()
    profile_dir = tempfile.mkdtemp(prefix="a3i-gate0-chrome-")
    n = len(reports)
    proc = launch_chrome(CHROME, profile_dir, f"http://127.0.0.1:{PORT}/page.html?mode={mode}")
    deadline = time.monotonic() + 30
    while len(reports) < n + 4:
        if time.monotonic() > deadline or proc.poll() is not None:
            stop_chrome(proc)
            raise RuntimeError(f"Chrome ({mode}) did not start reporting")
        time.sleep(0.5)
    return proc


def stop_chrome(proc):
    global profile_dir
    start = time.monotonic()
    parking.set()
    settled = proc.poll() is None and parked.wait(5)
    stop = time.monotonic()
    # The browser closes its own renderer and GPU processes. Signalling
    # the process group can tear them down in the middle of a frame.
    proc.terminate()
    status = proc.wait(timeout=15)
    print(f"chrome: park {start:.6f} settled {settled} stop {stop:.6f} exit {time.monotonic():.6f} status {status}",
          flush=True)
    shutil.rmtree(profile_dir, ignore_errors=True)
    profile_dir = None
    if not settled:
        raise RuntimeError("Chrome workload did not acknowledge shutdown")


@contextlib.contextmanager
def foreground(mode):
    """Start gears on top. Drain and reap each client separately after sampling."""
    with contextlib.ExitStack() as clients:
        if mode:
            clients.callback(stop_chrome, start_chrome(mode))
        run.GEARS = run.Gears()
        clients.callback(run.stop_frames, run.GEARS.proc)
        time.sleep(3)
        yield
    time.sleep(2)


def block(name, mode, cases, out, save_as="gate0", fit=False):
    with foreground(mode):
        b = {"mode": mode, "loadavg": os.getloadavg()[0],
             # serial submit-and-wait of a trivial job: the regime marker from DOSSIER.md 4.6
             "round_trip_ms": run.vk_load([1, 64, 1, 1, "medium"], 3)["p50_ms"], "cases": {}}
        if fit:
            # the linear-fit intercept DOSSIER.md 4.6 used as its regime marker
            b["fit_intercept_ms"] = round(run.calibrate()[0]["fixed_ms"], 3)
        out["blocks"][name] = b
        print(f"\n== {name}: round trip {b['round_trip_ms']} ms, loadavg {b['loadavg']:.2f}", flush=True)
        for label, argv in cases:
            r, _ = run.measure(argv, SECONDS, extra=window_stats)
            b["cases"][label] = r
            c = r.get("chrome")
            chrome_txt = "" if not c else (f" | chrome {c['fps']:5.1f} fps late {c['late_pct']:4.1f}% "
                                           f">25ms {c['late25_pct']:4.1f}% max {c['max_frame_gap_ms']:5.1f} ms"
                                           + (f" video {c['video_fps']:4.1f} fps" if mode == "video" else "")
                                           + f" cpu {r.get('chrome_cpu_cores')}")
            print(f"{label:14s} duty {r['compute_duty']:5.3f} gears {r['gears_fps_windows']!s:26s} "
                  f"probe p99 {r['gpu_probe']['p99_ms']:5.2f}{chrome_txt} | MHz {r.get('cpufreq_mhz')}", flush=True)
            run.save(save_as, out)


def verdict(out):
    """Applies the gate: every 2 ms gapped pattern is judged on its worst es2gears window."""
    print("\n== gate 0", flush=True)
    rows, ok_all = [], True
    for name, b in out["blocks"].items():
        best = None
        for label, r in b["cases"].items():
            if not label.startswith("2ms+"):
                continue
            w = r["gears_fps_windows"]
            passed = bool(w) and min(w) >= FPS_BAR and r["compute_duty"] >= DUTY_BAR
            if passed and (best is None or r["compute_duty"] > best[1]):
                best = (label, r["compute_duty"], min(w))
        rows.append((name, best))
        ok_all &= best is not None
        print(f"{name:10s} {'PASS' if best else 'FAIL'} "
              + (f"best {best[0]} duty {best[1]} min FPS {best[2]:.0f}" if best else
                 f"no 2 ms gapped pattern held {FPS_BAR:.0f} FPS at {DUTY_BAR:.0%} duty"), flush=True)
    out["verdict"] = {"pass": ok_all, "fps_bar": FPS_BAR, "duty_bar": DUTY_BAR,
                      "blocks": {n: (None if b is None else {"pattern": b[0], "duty": b[1], "min_fps": b[2]})
                                 for n, b in rows}}
    print(f"GATE 0: {'PASS' if ok_all else 'FAIL'}", flush=True)


def serve():
    """Serves gate0/ to Chrome and starts collecting its reports and the cpufreq samples."""
    make_clip()
    handler = functools.partial(Handler, directory=str(G0))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=sampler, daemon=True).start()


def main():
    smoke = sys.argv[1:] == ["smoke"]
    serve()

    if smoke:
        out = {"blocks": {}}
        for mode in ("video", "scroll", "webgl"):
            block(mode, mode, [("idle", None)], out)
        return

    # Calibrate once, on the clean desktop, so every block runs identical jobs.
    run.GEARS = run.Gears()
    try:
        cal, iters_for = run.calibrate()
    finally:
        run.stop_frames(run.GEARS.proc)
    j1, j2, g = iters_for(1), iters_for(2), run.GROUPS
    out = {"calibration": cal, "seconds_per_case": SECONDS, "blocks": {}}

    if sys.argv[1:] == ["dose"]:
        cases = [("idle", None),
                 ("2ms+2ms", ["load", j2, g, 1, 1, "medium", 2000]),
                 ("1ms+1ms", ["load", j1, g, 1, 1, "medium", 1000]),
                 ("1ms+3ms", ["load", j1, g, 1, 1, "medium", 3000]),
                 ("1ms+7ms", ["load", j1, g, 1, 1, "medium", 7000])]
        for name, mode in (("clean", None), ("webgl-third", "webgl&iter=40"), ("webgl-two-thirds", "webgl&iter=80")):
            block(name, mode, cases, out, save_as="gate0-dose", fit=True)
        return

    cases = [("idle", None),
             ("2ms continuous", ["load", j2, g, 1, 1, "medium", 0]),
             ("2ms+0.5ms", ["load", j2, g, 1, 1, "medium", 500]),
             ("2ms+1ms", ["load", j2, g, 1, 1, "medium", 1000]),
             ("2ms+2ms", ["load", j2, g, 1, 1, "medium", 2000]),
             ("1ms+1ms", ["load", j1, g, 1, 1, "medium", 1000]),
             ("1ms+0.15ms", ["load", j1, g, 1, 1, "medium", 150])]
    for name, mode in (("clean-1", None), ("video", "video"), ("clean-2", None), ("scroll", "scroll"),
                       # iter=40 costs the page about a third of the 8.3 ms frame on this GPU
                       ("clean-3", None), ("webgl", "webgl&iter=40"), ("clean-4", None)):
        block(name, mode, cases, out)
    verdict(out)
    run.save("gate0", out)


if __name__ == "__main__":
    main()
