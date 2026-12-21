"""C3 instruments for an admitted calibrate.py run (DOSSIER.md §14.4).

One cold completion per sample, never retried. Gate 2's phase windows and
Chrome reports are distinct from presentations of the small Wayland surface.
A missing instrument, incomplete interval coverage or changed refresh stops
work; the caller applies the approved bars to each complete observation.
"""
import contextlib
import functools
import http.server
import json
import math
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import threading
import time

import calibration_records as records
from calibration_review import Stop
from calibration_feedback import Feedback
from calibration_sources import SOURCES
import progress
import run


@contextlib.contextmanager
def _owned(proc):
    """Every child has its own session. Normal GPU teardown drains first."""
    try:
        yield proc
    finally:
        try:
            if proc.poll() is None:
                # A failed launch, cancellation, or a failed normal drain.
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(proc.pid, signal.SIGTERM)
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=3)
                    raise RuntimeError(f"{proc.args[0]} did not stop cleanly")
        finally:
            for pipe in (proc.stdin, proc.stdout, proc.stderr):
                if pipe:
                    pipe.close()


def _live(proc):
    if proc.poll() is not None:
        raise RuntimeError(f"lost {proc.args[0]} (exit {proc.returncode})")


def _wait(guard, ready, seconds, description):
    deadline = time.monotonic() + seconds
    while True:
        guard.check()
        if ready():
            return
        if time.monotonic() >= deadline:
            raise RuntimeError(f"timed out waiting for {description}")
        time.sleep(0.05)


def _build(plan, private, output, guard):
    # Hash the actual private copies, not the checkout after compiling it.
    root = private / "instruments"
    root.mkdir()
    for name in SOURCES:
        target = root / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes((run.LAB / name).read_bytes())
    sources = {name: run.sha256(root / name) for name in SOURCES}
    if sources != plan["instrument_sha256"]:
        raise RuntimeError("instrument source differs from the approved plan")
    wayland = ["wlvsync.c", "proto/xdg-shell-protocol.c", "proto/presentation-time-protocol.c",
               "-lwayland-client", "-lpthread"]
    commands = {
        "cpuprobe": ["gcc", "-O2", "-o", "cpuprobe", "cpuprobe.c"],
        "burn.spv": ["glslc", "burn.comp", "-o", "burn.spv"],
        "vkprobe": ["gcc", "-O2", "-Iproto", "-o", "vkprobe", "vkprobe.c", *wayland, "-lvulkan", "-lm"],
        "frames": ["gcc", "-O2", "-DWLV_TRACE", "-Iproto", "-o", "frames", *wayland],
        "gears-stop.so": ["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o",
                          "gears-stop.so", "gears-stop.c", "-lEGL", "-ldl"],
    }
    with (output / "instruments.log").open("xb") as log:
        for name, argv in commands.items():
            guard.check()
            with _owned(subprocess.Popen(argv, cwd=root, env=dict(os.environ, TMPDIR=str(root)),
                                         stdout=log, stderr=log, start_new_session=True)) as proc:
                _wait(guard, lambda: proc.poll() is not None, 30, name)
                if proc.returncode:
                    raise RuntimeError(f"failed to build {name}; see instruments.log")
    info = dict(sources=sources, commands=commands, binaries={name: run.sha256(root / name) for name in commands})
    (output / "instruments.json").write_text(json.dumps(info, indent=1))
    return root


class _Power(run.Power):
    """Use the lab's sensor discovery and phase averages, but never skip a failed read of system power.

    On a kernel with gpu_stats (DOSSIER.md §4.121) each sample also reads the GPU's own clock and power,
    which within() gives as "gpu". They are readings, not a required observation: a failed read is skipped.
    """
    def __init__(self):
        self.stop = threading.Event()
        self.done = threading.Event()
        self.error = None
        super().__init__()

    def _read(self, period):
        shown = told = 0
        try:
            while not self.stop.is_set():
                if self.gpu:
                    with contextlib.suppress(OSError, ValueError):
                        self.gpu_samples.append((time.monotonic(), self.gpu.read()))
                watts = {label: int(p.read_text()) / scale for label, (p, scale) in self.inputs.items()}
                now = time.monotonic()
                if watts.get("Total System Power", 0) <= 0 or (self.samples and now - self.samples[-1][0] > 1):
                    raise ValueError("missing or stale system power")
                self.samples.append((now, watts))
                if now - shown >= 1:
                    progress.event("power", **watts)
                    told = self.tell_gpu(told)  # the dashboard's GPU card and per-request MHz and W
                    shown = now
                self.stop.wait(period)
        except (OSError, ValueError) as exc:
            self.error = exc
        finally:
            self.done.set()

    def check(self):
        if self.done.is_set() or (self.samples and time.monotonic() - self.samples[-1][0] > 1):
            raise RuntimeError(f"lost power observations: {self.error or 'sampler stopped responding'}")
        return bool(self.samples)


def _graphics_env(root, **extra):
    return dict(os.environ, XDG_CACHE_HOME=str(root / "cache"), MESA_SHADER_CACHE_DIR=str(root / "mesa"), **extra)


def _url(gate0, profile):
    # The page reports with a same-origin referrer. Only take samples from
    # this profile, never a stale tab from a previous block on the same port.
    return f"http://127.0.0.1:{gate0.PORT}/page.html?mode=scroll&id={Path(profile).name}"


@contextlib.contextmanager
def instruments(plan, private, output, guard):
    import gate0

    root = _build(plan, private, output, guard)

    class Scroll(gate0.Handler):
        timeout = 3

        def do_GET(self):
            if profile := gate0.profile_dir:
                url = _url(gate0, profile)
                if self.path == url[url.index("/page.html"):] or (
                        self.headers.get("Referer") == url and self.path.partition("?")[0] in ("/report", "/parked")):
                    return super().do_GET()
            self.send_error(404)

        def do_HEAD(self):
            self.send_error(404)

    handler = functools.partial(Scroll, directory=str(root / "gate0"))  # no video, make_clip or global sampler
    with http.server.ThreadingHTTPServer(("127.0.0.1", gate0.PORT), handler) as server:
        page = threading.Thread(target=server.serve_forever, args=(0.1,), daemon=True)
        page.start()
        try:
            run.POWER = power = _Power()
            try:
                def check():
                    if not page.is_alive():
                        raise RuntimeError("lost Gate 0 scroll server")
                    return power.check()

                _wait(guard, check, 3, "power readings")
                with guard.watch(check):
                    yield
                    check()
            finally:
                power.stop.set()
                run.POWER = None
                if not power.done.wait(2):
                    raise RuntimeError("power sampler did not stop")
                if power.error:
                    raise RuntimeError(f"lost power observations: {power.error}")
        finally:
            server.shutdown()
            page.join(timeout=2)


@contextlib.contextmanager
def _scroll(browser, private, guard):
    import gate0

    if browser not in ("google-chrome", "chromium-browser", "chromium"):
        raise RuntimeError("unknown scroll browser")
    gate0.parking.clear()
    gate0.parked.clear()
    profile = tempfile.TemporaryDirectory(dir=private)
    gate0.profile_dir = profile.name
    checked = 0
    try:
        url = _url(gate0, gate0.profile_dir)
        with _owned(gate0.launch_chrome(browser, gate0.profile_dir, url, env=_graphics_env(private))) as proc:
            def check():
                nonlocal checked
                _live(proc)
                reports = gate0.reports
                while checked < len(reports):
                    t, q = reports[checked]
                    n, late, late25 = (int(q[k]) for k in ("frames", "late", "late25"))
                    if (q["mode"] != "scroll" or not n or not 0 <= late25 <= late <= n or
                            not 0 < float(q["ms"]) <= 2000 or not 0 <= float(q["maxdt"]) < math.inf or
                            (checked and not 0 < t - reports[checked - 1][0] < 1.8)):
                        raise RuntimeError("invalid or interrupted scroll reports")
                    checked += 1
                if reports and time.monotonic() - reports[-1][0] > 1.8:
                    raise RuntimeError("lost scroll reports")
                return checked >= 4

            try:
                _wait(guard, check, 30, "scroll reports")
                with guard.watch(check):
                    yield
                check()
            finally:
                gate0.stop_chrome(proc)
    finally:
        gate0.profile_dir = None
        profile.cleanup()  # also on a failed exec or timed-out browser shutdown


class _Gears(run.Gears):
    def __init__(self, proc):
        self.proc = proc
        self.windows = []
        self.reader = threading.Thread(target=self._armed, daemon=True)
        self.reader.start()

    def _armed(self):
        for line in self.proc.stdout:
            if "a3i: gears stop armed" in line:
                self._read()
                return

    def check(self):
        _live(self.proc)
        if not self.reader.is_alive() or (self.windows and time.monotonic() - self.windows[-1][0] > 7):
            raise RuntimeError("lost es2gears frame windows")
        return bool(self.windows)


@contextlib.contextmanager
def _frames(root, path, hz, guard):
    # Force line buffering: a block-buffered trace can mask loss for seconds.
    with path.open("xb") as out, path.open("rb") as raw, _owned(subprocess.Popen(
            ["stdbuf", "-oL", root / "frames"], stdout=out, stdin=subprocess.PIPE, start_new_session=True)) as proc:
        feedback = Feedback(raw, hz)

        def check():
            _live(proc)
            return feedback.collect(time.monotonic_ns)

        try:
            _wait(guard, check, 5, "wp_presentation feedback")
            with guard.watch(check):
                yield feedback
            check()
        finally:
            proc.stdin.close()
            if proc.wait(timeout=3):
                raise RuntimeError("wp_presentation probe failed")
        feedback.collect()


@contextlib.contextmanager
def desktop(name, workload, private, output, serial, guard):
    import gate0

    guard.check()
    if name not in ("clean", "scroll"):
        raise RuntimeError("unknown desktop")
    root = private / "instruments"
    gate0.reports.clear()
    with contextlib.ExitStack() as stack:
        if name == "scroll":
            stack.enter_context(_scroll(workload["browser"], private, guard))
        guard.check()
        env = _graphics_env(root, LD_PRELOAD=str(root / "gears-stop.so"))
        proc = stack.enter_context(_owned(subprocess.Popen(["es2gears_wayland"], stdout=subprocess.PIPE,
                                                          text=True, env=env, start_new_session=True)))
        gears = run.GEARS = _Gears(proc)
        stack.callback(setattr, run, "GEARS", None)
        stack.callback(gears.reader.join, 2)
        stack.callback(run.stop_frames, proc)
        _wait(guard, gears.check, 10, "armed es2gears frame counter")
        stack.enter_context(guard.watch(gears.check))
        trace = output / f"frames-{serial:d}.txt"
        feedback = stack.enter_context(_frames(root, trace, workload["active_refresh_hz"], guard))
        yield name, workload, root, feedback
        gears.check()


@contextlib.contextmanager
def _probes(workload, root, guard, result):
    """run.Probes' two fixed jobs, with independent ownership even on partial launch."""
    hz = str(workload["probe_hz"])
    loops = str(workload["cpu_probe"]["loops_2ms"])
    with contextlib.ExitStack() as stack:
        probes = {}
        for key, argv in (("gpu_probe", [root / "vkprobe", "probe", hz]),
                          ("cpu_probe", [root / "cpuprobe", "run", hz, loops])):
            guard.check()
            probes[key] = stack.enter_context(_owned(subprocess.Popen(
                argv, stdout=subprocess.PIPE, env=_graphics_env(root, VKPROBE_SPV=str(root / "burn.spv")),
                start_new_session=True)))

        def check():
            for proc in probes.values():
                _live(proc)

        with guard.watch(check):
            yield
            check()
        for proc in probes.values():
            proc.send_signal(signal.SIGINT)
        for key, proc in probes.items():
            data, _ = proc.communicate(timeout=3)
            if proc.returncode or not data:
                raise RuntimeError(f"lost {key}")
            probe = json.loads(data)
            if type(probe.get("n")) is not int or probe["n"] <= 0:
                raise RuntimeError(f"missing {key} samples")
            result[key] = probe


def _completion(reply, prompt, generate):
    tokens = reply.get("tokens")
    if (not isinstance(tokens, list) or len(tokens) != generate or
            any(type(token) is not int or token < 0 for token in tokens) or
            reply.get("truncated") is not False or reply.get("stop_type") != "limit"):
        raise Stop("incorrect_work", "missing or truncated completion token IDs")
    t = reply.get("timings")
    if not isinstance(t, dict):
        raise RuntimeError("missing completion timings")
    counts = dict(cache_n=0, prompt_n=prompt, predicted_n=generate)
    for key, value in counts.items():
        if type(t.get(key)) is not int or t[key] != value:
            raise Stop("incorrect_work", f"unexpected completion {key}")
    rates = ("prompt_ms", "predicted_ms", "prompt_per_second", "predicted_per_second")
    for key in rates:
        v = t.get(key)
        warmup_decode = generate == 1 and key.startswith("predicted_")
        if type(v) not in (int, float) or not 0 <= v < math.inf or (not v and not warmup_decode):
            raise RuntimeError(f"missing or invalid completion {key}")
    timings = {key: t[key] for key in (*counts, *rates)}
    return dict(timings=timings, token_count=len(tokens), tokens_sha256=records.digest(tokens))


def sample(view, pid, port, body, guard):
    import bench
    import calibration_runtime
    import gate2
    import parity

    name, workload, root, feedback = view
    generate = body["n_predict"]
    result = {}

    @contextlib.contextmanager
    def exchange(conn):
        conn.timeout = min(2, guard.remaining())
        conn.connect()
        sock = conn.sock
        calibration_runtime.check_connection(port, sock)

        def abort():
            with contextlib.suppress(OSError):  # response may already have closed it
                sock.shutdown(socket.SHUT_RDWR)

        with guard.interrupt(abort):
            guard.admit()
            sock.settimeout(min(1800, guard.remaining()))
            busy, cpu = bench.busy_seconds(), run.cpu_seconds(pid)
            guard.check()
            start = time.monotonic_ns()
            yield
            end = time.monotonic_ns()
            other = bench.busy_seconds() - busy - (run.cpu_seconds(pid) - cpu)
            result.update(start_ns=start, end_ns=end, wall_ms=(end - start) / 1e6,
                          other_cpu_cores=round(other * 1e9 / (end - start), 2))
            guard.check()

    with _probes(workload, root, guard, result) if generate != 1 else contextlib.nullcontext():
        reply, _ = gate2.complete(port, body, False, autoload=False, exchange=exchange, return_reply=True)
    result.update(_completion(reply, workload["prompt_tokens"], generate))
    if generate == 1:
        return result

    # Gate 2 attribution: split at the server's prompt duration. Presentation
    # times themselves always come from the compositor, not the HTTP clock.
    t = result["timings"]
    start, end = result["start_ns"], result["end_ns"]
    split = start + round(t["prompt_ms"] * 1e6)
    if not start < split < end:
        raise RuntimeError("completion phases fall outside the request")
    _wait(guard, lambda: time.monotonic_ns() >= end + 1_500_000_000, 2, "last es2gears window")
    guard.barrier()  # also drain and check feedback past the end of decode
    result.update(parity.phases(start / 1e9, split / 1e9, end / 1e9,
                                t["prompt_per_second"], t["predicted_per_second"]))
    for phase, a, b in (("prefill", start, split), ("decode", split, end)):
        row = result[phase]
        if not row["gears_fps_windows"] or not row.get("power", {}).get("samples"):
            raise RuntimeError(f"missing {phase} frame window or power")
        if name == "scroll":
            import gate0
            if not row.get("chrome"):
                raise Stop("lost_observation", f"missing {phase} scroll reports")
            # Preserve the counts: 1.14% must not qualify as 1.1% after display rounding.
            reports = [r for at, r in gate0.reports if a / 1e9 + 1 <= at <= b / 1e9]
            for key in ("frames", "late", "late25"):
                row["chrome"][key] = sum(int(r[key]) for r in reports)
        row["presentation"] = feedback.phase(a, b)
    return result
