"""Durable C3 observations. Replay the journal, never the stored verdict.

The JSONL is append-only. A missing tail, a lost observation or a missing
presentation trace cannot yield a recommendation. No live imports here.
"""
import json
import math
import os
import re
import stat
import threading
import time

from calibration_feedback import Feedback
import calibration_records as records
from calibration_review import Review, Stop

LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,47}")


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def _number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("non-finite JSON number")
    return value


def decode(data):
    try:
        return json.loads(data, object_pairs_hook=_object, parse_float=_number, parse_constant=_number)
    except RecursionError as error:
        raise ValueError("excessive JSON nesting") from error


def _regular(name, flags):
    # Neither follow a redirected evidence file nor block on a FIFO.
    fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise ValueError("expected a regular file")
    return fd


def read_bytes(path):
    with open(path, "rb", opener=_regular) as stream:
        return stream.read()


def read_json(path):
    return decode(read_bytes(path))


class Journal:
    def __init__(self, stream, review):
        self.start = time.monotonic()
        self.stream = stream
        self.review = review
        self.lock = threading.Lock()

    def emit(self, kind, **data):
        with self.lock:
            event = dict(kind=kind, at_s=time.monotonic() - self.start, **data)
            self.stream.write(json.dumps(event, separators=(",", ":"), allow_nan=False) + "\n")
            self.stream.flush()
            if kind != "watch":  # Includes every attempt before it goes on the wire.
                os.fsync(self.stream.fileno())
            self.review.feed(event)


def save(directory, name, data):
    path = directory / name
    tmp = path.with_suffix(".part")
    with tmp.open("x") as out:
        json.dump(data, out, indent=1, allow_nan=False)
        out.flush()
        os.fsync(out.fileno())
    os.replace(tmp, path)


def verify_feedback(directory, review):
    """Rejoin each request to the original monotonic presentation clock."""
    hz = review.plan["workload"]["active_refresh_hz"]
    frames = None
    previous = None
    for step, row in zip(review.plan["run_order"], review.rows, strict=True):
        if step["route"] == "warmup":
            continue
        for phase in ("prefill", "decode"):
            p = row[phase]["presentation"]
            name = p["raw"]
            if name != previous:
                if not re.fullmatch(r"frames-[0-9]+\.txt", name):
                    raise Stop("lost_observation", "invalid presentation reference")
                with open(directory / name, "rb", opener=_regular) as raw:
                    frames = Feedback(raw, hz)
                    frames.collect()
                previous = name
            if frames.phase(p["start_ns"], p["end_ns"]) != p:
                raise Stop("lost_observation", "presentation summary disagrees with feedback")


def _teardown(stream, review, observe):
    """After the first stop, only its teardown reading is read (Review._teardown)."""
    for line in stream:
        if not line.endswith(b"\n"):
            return
        try:
            event = decode(line)
        except ValueError:
            return
        if isinstance(event, dict) and event.get("kind") == "teardown":
            review.feed(event)
            if observe is not None:
                observe(review, event)
            return


def replay_evidence(directory, *, observe=None):
    """Return the very inputs checked by Review. C5 projects this same pass, including a terminal event."""
    saved = read_json(directory / "machine.json")
    machine = records.machine(saved)
    plan = read_json(directory / "plan.json")
    review = Review(machine, plan)
    if records.digest(saved) != plan["machine_sha256"]:
        raise ValueError("expected the exact C3 machine snapshot")
    try:
        with open(directory / "observations.jsonl", "rb", opener=_regular) as stream:
            try:
                for line in stream:
                    if not line.endswith(b"\n"):
                        raise Stop("interrupted", "partial journal entry")
                    event = decode(line)
                    try:
                        review.feed(event)
                    finally:
                        if observe is not None:
                            observe(review, event)
            except Stop:
                if review.failure:
                    _teardown(stream, review, observe)
                raise
        if review.complete:
            verify_feedback(directory, review)
    except Stop as error:
        review.failure = error
    except (ValueError, OSError, RuntimeError, TypeError) as error:
        review.failure = Stop("lost_observation", str(error))
    try:
        return machine, plan, review.result()
    except OverflowError as error:
        raise ValueError("C3 observations exceed numeric range") from error


def replay(directory):
    return replay_evidence(directory)[2]
