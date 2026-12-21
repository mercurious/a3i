"""C3: a single terminal latch for load, requests, idle periods and teardown.

Monitor the kernel cursor even during a blocking HTTP call. On any stop,
zero the *private* control before interrupting owned resources (§4.29).
An observation gap is a failure, not an uneventful interval.
"""
import contextlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import threading
import time

from calibration_review import FAULTS, Stop


class Kernel:
    """Read this boot once, then require the last observed entry as the anchor.
    A journal permission failure or lost cursor must not look like zero faults."""
    def __init__(self, since):
        self.since = since
        self.cursor = None
        self.counts = dict(gpu_halts=0, halt_reports=0, gpu_faults=0, timeouts=0, oom_kills=0, suspends=0)

    def consume(self, entries):
        if not entries or (self.cursor and entries[0]["__CURSOR"] != self.cursor):
            raise Stop("lost_observation", "kernel log unavailable or cursor lost")
        baseline = None
        for i, entry in enumerate(entries):
            if self.cursor and i == 0:
                continue
            if not self.cursor and baseline is None and int(entry["__MONOTONIC_TIMESTAMP"]) >= self.since * 1e6:
                baseline = self.counts.copy()
            line = entry["MESSAGE"]
            if isinstance(line, list):
                line = bytes(line).decode(errors="replace")
            line = line.lower()
            if "asahi" in line or "gpu" in line:
                halt = re.search(r"halt count:\s*(\d+)", line)
                if halt:
                    self.counts["gpu_halts"] = max(int(halt[1]), self.counts["gpu_halts"])
                elif "gpu halt" in line or "halted: 1" in line:
                    self.counts["halt_reports"] += 1
                self.counts["gpu_faults"] += bool(re.search(r"\bfaults?\b", line))
                self.counts["timeouts"] += "timeout" in line or "timed out" in line
            self.counts["oom_kills"] += any(s in line for s in ("out of memory", "oom-kill", "oom_reaper"))
            self.counts["suspends"] += "pm: suspend entry" in line
        if baseline is not None:
            # Do not absorb a fault occurring during the first journal read into the baseline.
            for field, reason in FAULTS.items():
                if self.counts[field] > baseline[field]:
                    raise Stop(reason, "during initial kernel observation")
        self.cursor = entries[-1]["__CURSOR"]
        if not self.cursor:
            raise Stop("lost_observation", "empty kernel cursor")
        boot = time.clock_gettime(time.CLOCK_BOOTTIME)
        return dict(self.counts, boot_s=round(boot, 3), suspended_s=round(boot - time.monotonic(), 3))

    def read(self):
        cmd = ["journalctl", "-k", "-b", "--no-pager", "-o", "json", "--output-fields=MESSAGE"]
        if self.cursor:
            cmd.extend(["--cursor", self.cursor])
        # A model loading into swap on an 8 GB Mac stalls journalctl past 2 s; the 6 s health gap still bounds it.
        output = subprocess.run(cmd, check=True, capture_output=True, timeout=5)
        if output.stderr:
            raise Stop("lost_observation", "kernel journal warning")
        return self.consume([json.loads(line) for line in output.stdout.splitlines()])


def available_mib():
    """MemAvailable plus free swap: an 8 GB Mac loading a 5 GB model pages the desktop out, and the OOM
    killer (watched on its own) waits for both. MemAvailable alone trips the reserve during every load."""
    seen = {}
    with Path("/proc/meminfo").open() as mem:
        for line in mem:
            key, _, rest = line.partition(":")
            if key in ("MemAvailable", "SwapFree"):
                seen[key] = int(rest.split()[0]) // 1024
    if "MemAvailable" not in seen:
        raise Stop("lost_observation", "MemAvailable")
    return seen["MemAvailable"] + seen.get("SwapFree", 0)


class Guard:
    """An independent clock/cancellation check also covers blocked observers.
    Only the main thread admits completions, immediately before transmission."""
    def __init__(self, log, ctl_fd, observe):
        self.log, self.ctl_fd, self.observe = log, ctl_fd, observe
        self.deadline = log.start + log.review.plan["limits"]["max_elapsed_s"]
        self.gap = log.review.plan["screen"]["max_health_gap_s"]
        self.last = log.start
        self.cancelled = self.failure = self.step = None
        self.done = threading.Event()
        self.lock = threading.RLock()
        self.poll_lock = threading.Lock()
        self.monitors, self.interrupts = [], []

    def abort(self, reason):
        with self.lock:
            if self.failure:
                return self.failure
            self.failure = reason
            try:
                if os.pwrite(self.ctl_fd, bytes(12), 0) != 12:
                    raise OSError("short control write")
            except OSError as exc:
                reason.detail += f"; private pacing reset failed: {exc}"
            for interrupt in reversed(self.interrupts):
                try:
                    interrupt()
                except OSError as exc:
                    reason.detail += f"; interruption failed: {exc}"
            return reason

    def check(self):
        if self.failure:
            raise self.failure
        now = time.monotonic()
        if self.cancelled:
            raise self.abort(Stop("cancellation", self.cancelled))
        if now >= self.deadline:
            raise self.abort(Stop("elapsed_limit"))
        if now - self.last > self.gap:
            raise self.abort(Stop("lost_observation", "supervision stalled"))

    def remaining(self):
        self.check()
        return max(.001, self.deadline - time.monotonic())

    @contextlib.contextmanager
    def _registered(self, group, callback):
        with self.lock:
            self.check()
            group.append(callback)
        try:
            yield
        finally:
            with self.lock:
                group.remove(callback)

    def watch(self, callback):
        return self._registered(self.monitors, callback)

    def interrupt(self, callback):
        return self._registered(self.interrupts, callback)

    def barrier(self):
        """Also used synchronously before loads and every completion attempt."""
        with self.poll_lock:
            self.check()
            try:
                sample = self.observe()
                with self.lock:
                    self.check()
                    for monitor in self.monitors:
                        monitor()
                self.log.emit("watch", **sample)
                self.last = time.monotonic()
                return sample
            except Stop as error:
                raise self.abort(error)
            except (OSError, RuntimeError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
                raise self.abort(Stop("lost_observation", str(error))) from error

    def admit(self):
        self.barrier()
        with self.lock:
            self.check()
            if self.step is None:
                raise self.abort(Stop("request_limit", "no scheduled request"))
            self.log.emit("attempt", step=self.step)
            self.step = None

    def _poll(self):
        try:
            while not self.done.wait(.65):
                self.barrier()
        except Stop:
            return  # barrier latched it

    def _clock(self):
        try:
            while not self.done.wait(.1):
                self.check()
        except Stop:
            return

    def _cancel(self, signum, frame):
        # No reentrant process/file operations inside a Python signal handler.
        self.cancelled = signal.Signals(signum).name

    @contextlib.contextmanager
    def supervise(self):
        saved = {s: signal.signal(s, self._cancel) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
        threads = []
        try:
            self.barrier()
            for target in (self._poll, self._clock):
                thread = threading.Thread(target=target, daemon=True)
                thread.start()
                threads.append(thread)
            yield
            # §4.12: include faults just after the last request, as clients exit.
            if not self.failure:
                time.sleep(self.log.review.plan["screen"]["teardown_watch_s"])
                self.barrier()
        finally:
            self.done.set()
            for thread in threads:
                thread.join(timeout=self.gap)
                if thread.is_alive():
                    self.abort(Stop("lost_observation", "observer did not stop"))
            for s, original in saved.items():
                signal.signal(s, original)
            self.check()
