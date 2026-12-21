"""C3's live and offline decision path. No device, clock, process or service queries.

A receipt identifies the exact reviewed plan. A stopped or incomplete sequence
can explain a failure but can never select a delta. Each governor cell needs its
own direct controls, correct output, frame, presentation and power readings.
"""
import math
import re

import calibration_plan as planning
import calibration_records as records
import gate2_policy


class Stop(RuntimeError):
    def __init__(self, code, detail=""):
        self.code = code
        self.detail = detail
        super().__init__(f"{code}: {detail}" if detail else code)


def verify_plan(machine, plan):
    """Do not treat a plan file, its digests or a result as authority to run."""
    if not isinstance(plan, dict) or plan.get("schema") != records.PLAN:
        raise Stop("stale_plan", "expected a versioned plan")
    workload = plan.get("workload")
    model = workload.get("model") if isinstance(workload, dict) else None
    change = plan.get("change")
    if model not in tuple(planning.FILES) or change not in tuple(planning.CHANGES):
        raise Stop("stale_plan", "unsupported workload or change")
    expected = planning.plan(machine, model, change)
    if records.digest(plan) != records.digest(expected):
        raise Stop("stale_plan", "machine, policy or reviewed contents changed; plan again")
    if machine["origin"] != "local" or plan["blockers"] or not plan["run_order"]:
        raise Stop("blocked", "need unblocked local discovery; archives cannot authorize work")
    return records.digest(plan)


def number(value, name, *, positive=False):
    if type(value) not in (int, float) or not 0 <= value < math.inf or (positive and not value):
        raise Stop("lost_observation", name)
    return value


def check_route(plan, step, proof):
    """A direct backend timing cannot stand in for a governor cell."""
    route = step["route"]
    proxy = route in ("governor", "warmup")
    config = planning.configurations(plan)[step["arm"] or "baseline"]
    budget = 0 if route == "off" else config["budget_us"]
    if (proof["route"] != route or proof["port"] != (18735 if proxy else 18733)
            or proof["pattern"] != [budget, 0, 2 if proxy else 0]
            or proof["governor_requests"] != int(proxy)
            or (number(proof["submits"], "paced submissions") > 0) != bool(budget)):
        raise Stop("incorrect_work", "route or pacing differs from plan")


def check_sample(workload, step, row):
    """Reject bad work immediately, before any more scheduled requests."""
    t = row["timings"]
    n = step.get("generate", workload["generate"])
    if (t["cache_n"], t["prompt_n"], t["predicted_n"], row["token_count"]) != (0, workload["prompt_tokens"], n, n):
        raise Stop("incorrect_work", "cached, truncated or unequal token counts")
    wall = number(row["wall_ms"], "wall_ms", positive=True)
    start, end = row["start_ns"], row["end_ns"]
    if wall != (end - start) / 1e6:
        raise Stop("incorrect_work", "wall clock disagrees with request interval")
    # Subtraction of independently sampled CPU counters can give a small negative residual.
    if not math.isfinite(row["other_cpu_cores"]):
        raise Stop("lost_observation", "other_cpu_cores")
    if step["route"] == "warmup":
        return
    for probe in ("cpu_probe", "gpu_probe"):
        number(row[probe]["n"], probe, positive=True)
    for phase, prefix in (("prefill", "prompt"), ("decode", "predicted")):
        p = row[phase]
        rate = number(t[prefix + "_per_second"], prefix, positive=True)
        number(t[prefix + "_ms"], prefix + "_ms", positive=True)
        if abs(number(p["tok_s"], phase, positive=True) - rate) > 0.01:
            raise Stop("incorrect_work", "phase speed disagrees with worker timings")
        if not p["gears_fps_windows"]:
            raise Stop("lost_observation", phase + " frame window")
        for fps in p["gears_fps_windows"]:
            number(fps, "es2gears FPS")
        number(p["power"]["Total System Power"], "system power", positive=True)
        number(p["power"]["samples"], "power samples", positive=True)
        gpu_reading(p)
        present = p["presentation"]
        split = start + round(t["prompt_ms"] * 1e6)
        bounds = (start, split) if phase == "prefill" else (split, end)
        if (present["start_ns"], present["end_ns"]) != bounds or not start < split < end:
            raise Stop("lost_observation", "presentation interval does not match the phase")
        if present["source"] != "wp_presentation" or not present["raw"]:
            raise Stop("lost_observation", phase + " actual presentation evidence")
        for k in ("intervals", "fps", "refresh_ns", "max_gap_ms"):
            number(present[k], "presentation " + k, positive=True)
        if abs(present["refresh_ns"] * workload["active_refresh_hz"] / 1e9 - 1) > .02:
            raise Stop("identity_changed", "presentation refresh differs from the selected mode")
        if number(present["late_pct"], "presentation late share") > 100:
            raise Stop("lost_observation", "invalid late share")
        if step["desktop"] == "scroll":
            chrome = p["chrome"]
            number(chrome["fps"], "browser FPS", positive=True)
            frames = number(chrome["frames"], "browser frames", positive=True)
            if not 0 <= chrome["late25"] <= chrome["late"] <= frames:
                raise Stop("lost_observation", "browser late counts")


GPU = ("off", "mean_mhz_on", "gpu_w", "die_c")


def gpu_reading(phase):
    """The GPU's own clock and power over the phase where the kernel publishes them, else None.

    A reading beside the cells (DOSSIER.md §4.121), never a bar or a selection input."""
    g = phase["power"].get("gpu")
    if g is None:
        return None
    out = {k: g[k] if k == "mean_mhz_on" and g[k] is None else number(g[k], "gpu " + k) for k in GPU}
    if not 0 <= out["off"] <= 1:
        raise Stop("lost_observation", "gpu off share")
    return out


def compare(plan, rows):
    """Never pool away a failed governor cell. Controls establish speeds only."""
    workload, screen = plan["workload"], plan["screen"]
    blocks = {}
    for step, row in zip(plan["run_order"], rows, strict=True):
        if step["route"] == "warmup":
            continue
        key = step["desktop"], step["round"]
        pair = blocks.setdefault(key, {"baseline": {}, "candidate": {}})
        for arm in (step["arm"],) if step["arm"] else pair:
            pair[arm][step["route"]] = row
    cells, failed = {}, set()
    for (desktop, round_id), pair in blocks.items():
        for arm, block in pair.items():
            for phase, bar in workload["gate2_bars"].items():
                cell = gate2_policy.compare(block, "governor", phase, bar)
                if cell["decision"] == "unknown":
                    raise Stop("lost_observation", f"{desktop}/{round_id}/{arm}/{phase}")
                measured = block["governor"][phase]
                cell["presentation_fps"] = measured["presentation"]["fps"]
                if (gpu := gpu_reading(measured)) is not None:
                    cell["gpu"] = gpu
                reasons = [] if cell["decision"] == "pass" else cell["reasons"]
                if cell["presentation_fps"] < bar[2]:
                    reasons.append("presentation_below_bar")
                if desktop == "scroll":
                    browser = measured["chrome"]
                    late = "late" if workload["browser_late_ms"] == 12.5 else "late25"
                    cell["browser_late_pct"] = 100 * browser[late] / browser["frames"]
                if workload["active_refresh_hz"] == 120:
                    if cell["min_fps"] < screen["min_gears_fps_120"]:
                        reasons.append("desktop_below_bar")
                    if (desktop == "scroll" and phase == "prefill" and
                            cell["browser_late_pct"] > screen["max_late_prefill_pct_120"]):
                        reasons.append("late_browser_frames")
                if reasons:
                    cell.update(decision="fail", reasons=reasons)
                    failed.add(arm)
                cells[f"{desktop}/{round_id}/{arm}/{phase}"] = cell
    if failed:
        return cells, {}, None, "no_qualifying_candidate" if "baseline" in failed else "candidate_failed"

    pairs = {}
    noise = screen["noise_fraction"]
    gains, regression = True, False
    for (desktop, round_id), pair in blocks.items():
        base, other = (pair[arm]["governor"] for arm in ("baseline", "candidate"))
        ratios = {"wall_ms": other["wall_ms"] / base["wall_ms"]}
        gains &= ratios["wall_ms"] < 1 - noise
        for phase in ("prefill", "decode"):
            speed = other[phase]["tok_s"] / base[phase]["tok_s"]
            watts = other[phase]["power"]["Total System Power"] / base[phase]["power"]["Total System Power"]
            ratios[phase] = dict(speed=speed, system_w=watts)
            gpu = [gpu_reading(row[phase]) for row in (base, other)]
            if None not in gpu and gpu[0]["gpu_w"] > 0:
                ratios[phase]["gpu_w"] = gpu[1]["gpu_w"] / gpu[0]["gpu_w"]  # reported, not selected on
            regression |= speed < 1 - noise or watts > 1 + noise
        pairs[f"{desktop}/{round_id}"] = ratios
    if not gains or regression:
        return cells, pairs, None, "regression" if regression else "no_consistent_gain_beyond_noise"
    return cells, pairs, plan["candidates"][0]["delta"], None


FAULTS = {"gpu_halts": "new_gpu_halt", "halt_reports": "new_gpu_halt", "gpu_faults": "new_gpu_fault",
          "timeouts": "timeout", "oom_kills": "oom"}


class Review:
    """One forward-only transcript. Live admission and offline replay use the same transitions."""
    def __init__(self, machine, plan):
        self.sha = verify_plan(machine, plan)
        self.machine, self.plan = machine, plan
        self.first = self.last = self.ready = self.pending = self.failure = self.drained = None
        self.started = self.complete = False
        self.completed_at = None
        self.time = self.attempts = 0
        self.workers, self.rows, self.answers = [], [], {}
        self.minimum_mib = self.teardown = None

    def feed(self, event):
        if self.failure:
            if isinstance(event, dict) and event.get("kind") == "teardown" and self.teardown is None:
                self._teardown(event)
                return
            raise self.failure
        try:
            self._apply(event)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError, OverflowError) as error:
            self.failure = Stop("lost_observation", str(error))
            raise self.failure from error
        except Stop as error:
            self.failure = error
            raise

    def _answer(self, row):
        """Local evidence needs the token digest. C5 can disclose only equality within a group."""
        if not re.fullmatch("[0-9a-f]{64}", row["tokens_sha256"]):
            raise Stop("lost_observation", "greedy token digest")
        return row["tokens_sha256"]

    def _watch(self, e):
        now = e["boot"]
        for key in (*FAULTS, "suspends", "boot_s"):
            number(now[key], key)
        if self.first is None:
            self.first = e
        first = self.first["boot"]
        for key, reason in FAULTS.items():
            if now[key] > first[key]:
                raise Stop(reason, key)
            if now[key] < first[key]:
                raise Stop("lost_observation", "kernel counters reset")
        if now["suspends"] != first["suspends"] or now["boot_s"] < first["boot_s"]:
            raise Stop("identity_changed", "boot or suspend changed")
        if not e["cursor"] or e["cursor"] != self.first["cursor"] or e["idle"] is not True:
            raise Stop("installation_busy")
        if e["power"] not in ("AC", "battery"):
            raise Stop("lost_observation", "power source")
        free = number(e["available_mib"], "available memory")
        self.minimum_mib = free if self.minimum_mib is None else min(self.minimum_mib, free)
        if free < self.plan["limits"]["reserve_mib"]:
            raise Stop("reserve_breached")
        self.last = e

    def _teardown(self, event):
        """After a stop, once the run's own servers and probes are down: killing work
        in flight can halt the GPU (§4.12), and that is still this run's fault."""
        try:
            boot = {k: number(event["boot"][k], k) for k in (*FAULTS, "suspends", "boot_s")}
            at = number(event["at_s"], "event time")
        except (KeyError, TypeError, Stop):
            return  # unreadable: the teardown stays unknown, never clean
        first = self.first["boot"] if self.first else None
        self.teardown = dict(at_s=at, boot=boot, new_faults=None if first is None else
                             sorted({reason for key, reason in FAULTS.items() if boot[key] > first[key]}))

    def _apply(self, event):
        kind = event["kind"]
        at = number(event["at_s"], "event time")
        if self.complete or at < self.time:
            raise Stop("invalid_sequence")
        self.time = at
        limits = self.plan["limits"]
        if kind == "stop":
            raise Stop(event["reason"], event.get("detail", ""))
        if not self.started:
            if kind != "start" or event["plan_sha256"] != self.sha:
                raise Stop("stale_plan", "journal does not start with this plan")
            self.started = True
            return
        if at >= limits["max_elapsed_s"]:
            raise Stop("elapsed_limit")
        if at - (self.last["at_s"] if self.last else 0) > self.plan["screen"]["max_health_gap_s"]:
            raise Stop("lost_observation", "gap in supervision")
        if kind == "watch":
            self._watch(event)
            return
        if self.last is None:
            raise Stop("lost_observation", "initial health")
        if self.drained is not None:
            if kind != "complete" or self.last["at_s"] - self.drained < self.plan["screen"]["teardown_watch_s"]:
                raise Stop("lost_observation", "missing post-teardown safety check")
            # Older C3 journals have only relative times. Replay them without
            # inventing a wall clock from the file or the time of replay.
            if "completed_at" in event:
                if type(event["completed_at"]) is not int or event["completed_at"] < 0:
                    raise Stop("lost_observation", "invalid completion time")
                self.completed_at = event["completed_at"]
            self.complete = True
            return
        if kind == "ready" and self.ready is None:
            pins = {f["name"]: f["sha256"] for f in self.plan["workload"]["files"]}
            if (event["model_hashes"] != pins or event["compatibility_sha256"] != self.plan["compatibility_sha256"]
                    or event["runtime_sha256"] != self.plan["runtime_sha256"]
                    or event["corpus_sha256"] != self.plan["workload"]["corpus"]["sha256"]):
                raise Stop("identity_changed", "preflight")
            self.ready = event
            return
        if not self.ready:
            raise Stop("lost_observation", "preflight")
        if kind == "worker" and not self.pending:
            if len(self.workers) >= limits["max_model_loads"]:
                raise Stop("request_limit", "worker count")
            libs = event["libraries"]
            c = self.machine["compatibility"]
            if (not libs or not all(libs.values()) or c["driver"]["icd_sha256"] not in libs.values() or
                    c["software"]["backend_sha256"] not in libs.values() or (self.workers and libs != self.workers[0])):
                raise Stop("identity_changed", "loaded libraries")
            if event["headroom_mib"] < self.plan["memory"]["required_available_mib"]:
                raise Stop("reserve_breached", "insufficient headroom at load")
            self.workers.append(libs)
            return
        if not self.workers:
            raise Stop("lost_observation", "loaded worker")
        if kind == "attempt" and not self.pending:
            if self.attempts >= limits["max_requests"]:
                raise Stop("request_limit")
            step = self.plan["run_order"][self.attempts]
            group = 2 if limits["max_model_loads"] == 2 and step["arm"] == "candidate" else 1
            if event["step"] != step or len(self.workers) != group:
                raise Stop("invalid_sequence", "request or worker differs from plan")
            self.pending = step
            self.admitted = at
            self.attempts += 1
            return
        if kind == "reading" and self.pending:
            row = event["row"]
            check_route(self.plan, self.pending, row["route_proof"])
            check_sample(self.plan["workload"], self.pending, row)
            if row["wall_ms"] > (at - self.admitted) * 1000 + .001:
                raise Stop("invalid_sequence", "request exceeds its observed interval")
            # Same arithmetic, same tokens: only repeats of one arm are compared. A
            # paced heavy node splits its inner dimension (vk_pace_max_ksplit), and the
            # budget decides which nodes are heavy, so the unpaced control and each
            # arm sum in a different order and may part ways late in a greedy answer.
            warm = self.pending["route"] == "warmup"
            answer = self._answer(row)
            if self.answers.setdefault((warm, self.pending["arm"]), answer) != answer:
                raise Stop("incorrect_work", "greedy output differs")
            self.rows.append(row)
            self.pending = None
            return
        if kind == "drained" and not self.pending and len(self.rows) == limits["max_requests"]:
            self.drained = at
            return
        raise Stop("invalid_sequence", kind)

    def result(self):
        failure = self.failure or (None if self.complete else Stop("interrupted"))
        gates = dict(prerequisites=self.plan["prerequisites"], correctness="unknown", safety="unknown",
                     frames="unknown", memory="unknown", speed="unknown", power="unknown")
        cells, pairs, delta = {}, {}, None
        if failure:
            reason = failure.code
            if reason == "incorrect_work":
                gates["correctness"] = "fail"
            elif reason in FAULTS.values():
                gates["safety"] = "fail"
            elif reason == "reserve_breached":
                gates["memory"] = "fail"
            if self.teardown and self.teardown["new_faults"]:
                gates["safety"] = "fail"
        else:
            gates.update(correctness="pass", safety="pass", memory="pass")
            cells, pairs, delta, reason = compare(self.plan, self.rows)
            gates["frames"] = "fail" if any(any(r in ("fps_below_bar", "presentation_below_bar", "desktop_below_bar",
                "late_browser_frames") for r in c["reasons"]) for c in cells.values()) else "pass"
            gates["speed"] = "fail" if any("speed_below_bar" in c["reasons"] for c in cells.values()) else "pass"
            if pairs:
                gates["power"] = "fail" if any(r[p]["system_w"] > 1 + self.plan["screen"]["noise_fraction"]
                                                for r in pairs.values() for p in ("prefill", "decode")) else "pass"
        outcome = "not_run" if not self.started else "stopped" if failure else "complete"
        return dict(schema=records.RESULT, plan_sha256=self.sha, outcome=outcome,
                    attempts=self.attempts, completed=len(self.rows), elapsed_s=self.time,
                    loaded_libraries=self.workers or None, model_hashes=self.ready["model_hashes"] if self.ready else None,
                    conditions=dict(first=self.first, last=self.last, minimum_available_mib=self.minimum_mib,
                                    display=self.machine["compatibility"]["display"]), observations=["observations.jsonl"],
                    constraints=gates, cells=cells, candidate_over_baseline=pairs, selected_delta=delta,
                    reason=reason, detail=failure.detail if failure else None, teardown=self.teardown,
                    **({"completed_at": self.completed_at} if self.completed_at is not None else {}))
