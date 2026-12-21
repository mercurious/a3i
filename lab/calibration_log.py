"""Durable C3 observations. Replay the journal, never the stored verdict.

The JSONL is append-only. A missing tail, a lost observation or a missing
presentation trace cannot yield a recommendation. No live imports here.
"""
import json
import os
import re
import threading
import time

from calibration_feedback import Feedback
import calibration_records as records
from calibration_review import Review, Stop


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
                if not re.fullmatch(r"frames-\d+\.txt", name) or (directory / name).is_symlink():
                    raise Stop("lost_observation", "invalid presentation reference")
                with (directory / name).open("rb") as raw:
                    frames = Feedback(raw, hz)
                    frames.collect()
                previous = name
            if frames.phase(p["start_ns"], p["end_ns"]) != p:
                raise Stop("lost_observation", "presentation summary disagrees with feedback")


def replay(directory):
    machine = records.machine(json.loads((directory / "machine.json").read_bytes()))
    plan = json.loads((directory / "plan.json").read_bytes())
    review = Review(machine, plan)
    try:
        with (directory / "observations.jsonl").open("rb") as stream:
            for line in stream:
                if not line.endswith(b"\n"):
                    raise Stop("interrupted", "partial journal entry")
                review.feed(json.loads(line))
        if review.complete:
            verify_feedback(directory, review)
    except Stop as error:
        review.failure = error
    except (ValueError, OSError, RuntimeError, TypeError) as error:
        review.failure = Stop("lost_observation", str(error))
    return review.result()
