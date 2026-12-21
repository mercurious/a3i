"""Private C3 replay → public observations → the same C3 decision (DOSSIER.md §14.6).

Keep the timing and order of safety checks, direct controls and measurements.
Only the private reader handles WLV_TRACE, installation cursors or output
hashes. No original answer identifier is needed to compare two rows. No private record can be opened by public replay.
"""
import math

import calibration_plan as planning
import calibration_records as records
from calibration_review import FAULTS, GPU, Review, Stop

DECISION = ("outcome", "reason", "attempts", "completed", "elapsed_s", "constraints", "cells",
            "candidate_over_baseline", "selected_delta", "teardown")
STOPS = set(planning.POLICY["stop_on"]) | {"interrupted", "invalid_sequence", "stale_plan", "runtime_error",
                                         "unclassified_stop"}
TIMINGS = ("cache_n", "prompt_n", "predicted_n", "prompt_ms", "predicted_ms", "prompt_per_second", "predicted_per_second")


def decision(result):
    # A stop's code, like its detail, can originate outside the controller.
    out = {k: result[k] for k in DECISION}
    if result["outcome"] != "complete" and result["reason"] not in STOPS:
        out["reason"] = "unclassified_stop"
    return out


def _number(n):
    if type(n) not in (int, float) or not math.isfinite(n):
        raise ValueError("expected a numeric measurement")
    return n


def _numbers(obj, names):
    return {k: _number(obj[k]) for k in names}


def _watch(event, unchanged):
    if event["power"] not in ("AC", "battery") or type(event["idle"]) is not bool or type(unchanged) is not bool:
        raise ValueError("invalid supervision conditions")
    return dict(_numbers(event, ("available_mib",)), power=event["power"], idle=event["idle"],
                unchanged=unchanged, boot=_numbers(event["boot"], (*FAULTS, "suspends", "boot_s")))


def _phase(data, origin, scroll, series):
    trace = data["presentation"]
    if type(series) is not int or series < 1:
        raise ValueError("invalid presentation series")
    presentation = _numbers(trace, ("intervals", "fps", "late_pct", "refresh_ns", "max_gap_ms"))
    presentation.update(source="wp_presentation", series=series,
                        start_ns=_number(trace["start_ns"]) - origin, end_ns=_number(trace["end_ns"]) - origin)
    out = dict(tok_s=_number(data["tok_s"]), gears_fps_windows=[_number(n) for n in data["gears_fps_windows"]],
               power=_numbers(data["power"], ("Total System Power", "samples")), presentation=presentation)
    if (gpu := data["power"].get("gpu")) is not None:  # only where the kernel published it
        out["power"]["gpu"] = {k: None if k == "mean_mhz_on" and gpu[k] is None else _number(gpu[k]) for k in GPU}
    if scroll:
        out["chrome"] = _numbers(data["chrome"], ("fps", "frames", "late", "late25"))
    return out


def _reading(row, step, capture):
    proof = row["route_proof"]
    route = dict(_numbers(proof, ("port", "governor_requests", "submits")), route=step["route"],
                 pattern=[_number(n) for n in proof["pattern"]])
    start = _number(row["start_ns"])
    warm = step["route"] == "warmup"
    if capture is None:
        group = row["answer_group"]
        if type(group) is not int or group < 1:
            raise ValueError("invalid output equality group")
    else:
        answers = capture.answers[warm]
        group = answers.setdefault(row["tokens_sha256"], len(answers) + 1)
    out = dict(_numbers(row, ("wall_ms", "token_count", "other_cpu_cores")), timings=_numbers(row["timings"], TIMINGS),
               route_proof=route, start_ns=0, end_ns=_number(row["end_ns"]) - start, answer_group=group)
    if not warm:
        for probe in ("cpu_probe", "gpu_probe"):
            out[probe] = _numbers(row[probe], ("n",))
        for name in ("prefill", "decode"):
            trace = row[name]["presentation"]
            series = (trace["series"] if capture is None else
                      capture.series.setdefault(trace["raw"], len(capture.series) + 1))
            out[name] = _phase(row[name], start, step["desktop"] == "scroll", series)
    return out


def _fact(review, event, capture=None):
    """A positive projection on export, a closed schema on replay. No pass-through dictionaries."""
    kind = event["kind"]
    out = dict(kind=kind, at_s=_number(event["at_s"]))
    if kind == "watch":
        unchanged = (event["unchanged"] if capture is None else
                     bool(event["cursor"]) and event["cursor"] == review.first["cursor"])
        out.update(_watch(event, unchanged))
    elif kind == "worker":
        # C3 has already required both hashes among actual mappings and the
        # entire mapping set to agree across workers. Never emit library paths.
        c = review.machine["compatibility"]
        out.update(headroom_mib=_number(event["headroom_mib"]),
                   libraries=dict(icd=c["driver"]["icd_sha256"], backend=c["software"]["backend_sha256"]))
    elif kind == "attempt":
        index = review.attempts - int(capture is not None)
        out["step"] = review.plan["run_order"][index]
    elif kind == "reading":
        step = review.plan["run_order"][review.attempts - 1]
        out["row"] = _reading(event["row"], step, capture)
    elif kind == "stop":
        if event["reason"] not in STOPS:
            raise ValueError("unknown stop code")
        out["reason"] = event["reason"]
    elif kind == "teardown":
        out["boot"] = _numbers(event["boot"], (*FAULTS, "suspends", "boot_s"))
    elif kind not in ("start", "ready", "drained", "complete"):
        raise ValueError("unknown trial observation")
    return out


def _bind(fact, plan):
    # Only locally accepted start/preflight events can reach here on
    # export. Bind them to the PUBLIC projection, not a private machine hash.
    if fact["kind"] == "start":
        fact["plan_sha256"] = records.digest(plan)
    elif fact["kind"] == "ready":
        w = plan["workload"]
        fact.update(compatibility_sha256=plan["compatibility_sha256"], runtime_sha256=plan["runtime_sha256"],
                    model_hashes={f["name"]: f["sha256"] for f in w["files"]}, corpus_sha256=w["corpus"]["sha256"])


class Capture:
    """Observe exactly one local replay. Never export a completion before the raw feedback check."""
    def __init__(self):
        self.facts = []
        self.answers = {False: {}, True: {}}
        self.series = {}
        self.terminal = self.invalid = False
        self.teardown = None

    def __call__(self, review, event):
        if isinstance(event, dict) and event.get("kind") == "teardown":
            if review.teardown is not None:  # follows the stop fact, whichever way that is written
                self.teardown = _fact(review, event)
            return
        if review.failure:
            # Retain the counter reading which stopped the trial, not just a
            # reported failure. Malformed readings and free-text errors instead
            # become a fixed stop code at the end of the validated prefix.
            if (not isinstance(event, dict) or event.get("kind") != "watch" or
                    review.failure.code not in (*FAULTS.values(), "reserve_breached", "installation_busy")):
                return
            self.terminal = True
        if event["kind"] == "complete":
            return
        try:
            self.facts.append(_fact(review, event, self))
        except (KeyError, TypeError, ValueError, OverflowError):
            if not self.terminal:
                self.invalid = True
            self.terminal = False

    def finish(self, result, plan):
        if self.invalid:
            raise ValueError("observation cannot be projected")
        for fact in self.facts:
            _bind(fact, plan)
        if result["outcome"] == "complete":
            self.facts.append(dict(kind="complete", at_s=result["elapsed_s"]))
        elif not self.terminal:
            self.facts.append(dict(kind="stop", at_s=result["elapsed_s"], reason=decision(result)["reason"]))
        if self.teardown:
            self.facts.append(self.teardown)
        return self.facts


class _PublicReview(Review):
    """Only this offline reader compares anonymous group numbers instead of private output hashes."""
    def _answer(self, row):
        return row["answer_group"]


def evaluate(machine, plan, facts):
    if type(facts) is not list or not facts:
        raise ValueError("missing trial observations")
    review = _PublicReview(machine, plan)
    for i, fact in enumerate(facts):
        event = _fact(review, fact)
        _bind(event, plan)
        if records.digest(event) != records.digest(fact):
            raise ValueError("trial observation does not match the public schema or plan")
        if event["kind"] == "watch":
            event["cursor"] = event.pop("unchanged")
        if event["kind"] == "reading" and "prefill" in event["row"]:
            for phase in ("prefill", "decode"):
                p = event["row"][phase]["presentation"]
                p["raw"] = p.pop("series")  # positive ordinal, never opened as a filename
        try:
            review.feed(event)
        except Stop:
            if [f.get("kind") for f in facts[i + 1:]] not in ([], ["teardown"]):
                raise ValueError("observations after a terminal failure") from None
    result = review.result()
    limitations = ["A local cold-prompt screen only. Not a general speed claim, release qualification or profile.",
                   "Review checks supplied measurements, not their provenance, the original binaries, approval or output text."]
    if result["outcome"] == "complete":
        limitations.append("The exporter checked raw Wayland feedback. Public replay uses the measured phase summaries, not a compositor trace.")
    else:
        limitations.append("Incomplete run. A reported stop is not an independent diagnosis; raw presentation coverage is not established.")
    return dict(decision(result), minimum_available_mib=review.minimum_mib, pending_step=review.pending,
                limitations=limitations)
