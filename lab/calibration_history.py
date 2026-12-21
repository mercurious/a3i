"""Gate 2 evidence (§14.2, §14.6). Only export the three cited runs.

The source digest identifies the workload and conditions; it does not
authenticate a submitted set of measurements. Replay needs no raw archive.
"""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import sys

import gate2_policy

POLICY_VERSION = "gate2-v1"
NOTES = Path(__file__).with_name("gate2-notes.json")

# Pin the historical setting, not the budget of today's Air adapter.
BUDGET_US = {
    "67738d354c5f0061a573734314a09033600358e6a5f594a68f7045692266b254": 3000,
    "016b1241f26f8379e8d91714d83cdd16e4b61bba25ade5d8b3a107f0437c182a": 3000,
    "4f207d7e508427351581dabe26db36df326e02dd069d5d08f0ffb3e76018d73e": 8000,
}
DESKTOPS = ("clean", "scroll")
ROUTES = ("off", "paced", "governor", "governor stream")


def score(models, bars):
    """Shared with C1, where incomplete and additional rows are possible."""
    cells = dict(gate2_policy.cells(models, bars))
    counts = Counter(cell["decision"] for cell in cells.values())
    if counts["fail"]:
        decision = "fail"
    elif counts["unknown"] or not cells:
        decision = "unknown"
    else:
        decision = "pass"
    historical = dict(decision=decision, total=len(cells), passed=counts["pass"],
                      failed=counts["fail"], unknown=counts["unknown"])
    return historical, cells


def _metadata(digest):
    if type(digest) is not str or digest not in BUDGET_US:
        raise ValueError("expected a known Gate 2 archive")
    notes = json.loads(NOTES.read_bytes())[digest]
    names = notes["models"]
    # §4.15 identifies the frozen Max corpus. The Air used llama.cpp source
    # instead (lab/air.py, §4.14); equal character counts are not equal work.
    air = "qwen" in names
    other = "qwen" if air else "mid"
    requests = {
        "small": dict(model=names["small"], prompt_chars=24000, prompt_tokens=6425 if air else 6792, decode_tokens=512),
        other: dict(model=names[other], prompt_chars=12000, prompt_tokens=3012 if air else 3393, decode_tokens=192),
    }
    workload = dict(id="gate2-phase-switch-v1", requests=requests, context=8192,
                    corpus="llama.cpp-b13019-source" if air else "lab/macos/corpus.txt")
    versions = dict(kernel="7.1.13-dpalt6" if air else "7.3.4-asahi", mesa="26.2.8", driver="Honeykrisp",
                    plasma="6.8.4", a3i_revision=None, backend_sha256=None)
    hz = notes["refresh_hz"]
    conditions = dict(machine=notes["machine"], refresh_hz=hz, scroll_browser=notes["scroll_browser"],
                      detail=notes["conditions"])
    bars = {phase: list(bar) for phase, bar in gate2_policy.bars(hz).items()}
    observations = notes["safety"]
    safety = {k: observations[k] for k in ("gpu_timeouts", "oom", "detail") if k in observations}
    return dict(input_sha256=digest, policy_version=POLICY_VERSION, pattern=[BUDGET_US[digest], 0, 0],
                workload=workload, versions=versions, conditions=conditions, bars=bars, safety=safety,
                citations=[notes["source"], "lab/air.py" if air else "DOSSIER.md §4.15"])


def project(raw):
    """Check bytes before parsing. Retain neither responses nor stored decisions."""
    if type(raw) is not bytes:
        raise ValueError("expected Gate 2 archive bytes")
    evidence = _metadata(hashlib.sha256(raw).hexdigest())
    source = json.loads(raw)["models"]
    models = {}
    for model in evidence["workload"]["requests"]:
        models[model] = {}
        for desktop in DESKTOPS:
            block = source[model][desktop]
            models[model][desktop] = {
                route: {phase: dict(tok_s=block[route][phase]["tok_s"],
                                    gears_fps_windows=block[route][phase]["gears_fps_windows"])
                        for phase in evidence["bars"]}
                for route in ROUTES
            }
    evidence["models"] = models
    return evidence


def _same(value, expected):
    """JSON equality without accepting false for zero, including inside lists."""
    if type(value) is not type(expected):
        return False
    if isinstance(expected, dict):
        return value.keys() == expected.keys() and all(_same(value[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(value) == len(expected) and all(_same(a, b) for a, b in zip(value, expected))
    return value == expected


def _fields(obj, names):
    if type(obj) is not dict or len(obj) != len(names) or any(k not in obj for k in names):
        raise ValueError("missing or unexpected Gate 2 fields")
    return obj.values()


def _reading(value):
    return gate2_policy.reading(value) is not None and value <= sys.float_info.max


def _check_sample(sample):
    _fields(sample, ("tok_s", "gears_fps_windows"))
    windows = sample["gears_fps_windows"]
    if (not _reading(sample["tok_s"]) or type(windows) is not list or not windows
            or not all(_reading(fps) for fps in windows)):
        raise ValueError("invalid Gate 2 speed or frame windows")


def evaluate(evidence):
    if type(evidence) is not dict:
        raise ValueError("expected Gate 2 evidence")
    fixed = _metadata(evidence.get("input_sha256"))
    _fields(evidence, (*fixed, "models"))
    if not all(_same(evidence[k], value) for k, value in fixed.items()):
        raise ValueError("Gate 2 metadata or policy does not match the cited archive")

    models = evidence["models"]
    for scenes in _fields(models, fixed["workload"]["requests"]):
        for block in _fields(scenes, DESKTOPS):
            for row in _fields(block, ROUTES):
                for sample in _fields(row, fixed["bars"]):
                    _check_sample(sample)
    historical, cells = score(models, fixed["bars"])
    if historical["unknown"] or any(not math.isfinite(cell["share"]) for cell in cells.values()):
        raise ValueError("invalid Gate 2 reference speed or ratio")

    safety = fixed["safety"]
    safety["status"] = "flagged" if safety["gpu_timeouts"] or safety["oom"] else "no_events_observed"
    return dict(historical=historical, cells=cells, safety=safety, limitations=[
        "One request per cell. The historical speed and frame bars do not establish safety or optimal settings.",
        "The citation identifies the original run, not independent verification of submitted measurements.",
    ])
