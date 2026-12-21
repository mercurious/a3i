"""C5. Local, deterministic projections for review, never authority to run or apply.

Export only recorded capabilities, fixed public workload definitions and the
measurements the policies consume. Reconstruct the same scope at review time.
No discovery, network, process, profile or installation imports.
"""
import re

import calibration_history as history
import calibration_log as journal
import calibration_plan as planning
import calibration_records as records
from calibration_sources import SOURCES
import calibration_trial as trial

EVIDENCE = "a3i.evidence.v1"
REVIEW = "a3i.evidence-review.v1"
KINDS = ("gate2", "plan", "comparison")
ARM = {"fp", "asimd", "asimddp", "asimdhp", "asimdrdm", "fphp", "i8mm", "bf16", "sve", "sve2", "sme",
       "NEON", "ARM_FMA", "FP16_VA", "DOTPROD"}


def _public(value, pattern):
    # Keep the distinction between an unknown observation and an observed
    # non-matching build. Never pass an arbitrary version suffix or device name.
    if not value:
        return None
    return value if re.fullmatch(pattern, value, re.ASCII) else "withheld"


def _subset(obj, keys):
    return {key: obj[key] for key in keys}


def snapshot(machine):
    """Input is records.machine(): typed scalar counters and flags, but also private free text."""
    c = machine["compatibility"]
    cpu, gpu, driver, sw = (c[k] for k in ("cpu", "gpu", "driver", "software"))
    features = cpu["arm_features"]
    cpu = dict(_subset(cpu, ("cores", "performance_cores", "capacities")),
               arm_features=sorted({v for v in features if type(v) is str and v in ARM}) if features is not None else None)
    gpu = dict(name=_public(gpu["name"], r"Apple M\d(?: Pro| Max| Ultra)?(?: \(G\d{2}[A-Z] [A-Z]\d\))?"),
               api_version=_public(gpu["api_version"], r"\d+\.\d+(?:\.\d+)?"),
               device_local_heap_gib=gpu["device_local_heap_gib"],
               limits=_subset(gpu["limits"], ("maxStorageBufferRange", "maxMemoryAllocationSize",
                                             "maxComputeSharedMemorySize", "maxComputeWorkGroupInvocations")),
               features=_subset(gpu["features"], ("shaderFloat16", "shaderInt8", "VK_KHR_global_priority",
                                                   "VK_KHR_cooperative_matrix", "VK_EXT_memory_budget")))
    driver = dict(name=_public(driver["name"], "Honeykrisp"),
                  mesa=_public(driver["mesa"], r"Mesa \d+\.\d+\.\d+"),
                  version=_public(driver["version"], r"\d+\.\d+\.\d+"),
                  mesa_rpm=_public(driver["mesa_rpm"], r"mesa-vulkan-drivers-\d+\.\d+\.\d+-\d+\.fc\d+\.aarch64"),
                  icd_sha256=driver["icd_sha256"])
    instruments = sw["instruments"] or {}
    revision = r"[0-9a-f]{7,12}|[0-9a-f]{40}|[0-9a-f]{64}"
    software = dict(a3i_revision=_public(sw["a3i_revision"], revision),
                    backend_revision=_public(sw["backend_revision"], revision),
                    backend_sha256=sw["backend_sha256"], runtime_sha256=sw["runtime_sha256"],
                    instruments={key: instruments[key] for key in SOURCES if key in instruments} or None)
    soc = r"apple,t\d{4}"
    compatibility = dict(arch=_public(c["arch"], "aarch64"), soc=_public(c["soc"], soc),
                         kernel=_public(c["kernel"], r"\d+\.\d+\.\d+(?:-dpalt\d+)?(?:\.asahi\.fc\d+\.aarch64\+16k)?"),
                         preemption_arg_present=c["preemption_arg_present"], cpu=cpu, gpu=gpu, driver=driver,
                         physical_gib=c["physical_gib"], visible_gib=c["visible_gib"], software=software,
                         display=dict(active_refresh_hz=c["display"]["active_refresh_hz"]))
    cond = machine["conditions"]
    # gpu_stats only where it was recorded: evidence exported before it existed replays unchanged.
    conditions = dict(_subset(cond, ("available_gib", "load_1m", "other_cpu_cores") + ("gpu_stats",) * ("gpu_stats" in cond)),
                      power=_public(cond["power"], "AC|battery"))
    probe = machine["inputs"]["cpu_probe"]
    inputs = dict(browser=_public(machine["inputs"]["browser"], "google-chrome|chromium-browser|chromium"),
                  cpu_probe=dict(soc=_public(probe["soc"], soc), loops_2ms=probe["loops_2ms"],
                                 source="cpuprobe calib 2" if probe["source"] else None))
    return dict(origin=machine["origin"], compatibility=compatibility, conditions=conditions, inputs=inputs)


def _scope(public, model, change):
    if model not in tuple(planning.FILES) or change not in tuple(planning.CHANGES):
        raise ValueError("unknown public workload or contrast")
    machine = records.machine(dict(public, schema=records.MACHINE))
    if records.digest(public) != records.digest(snapshot(machine)):
        raise ValueError("unexpected machine fields")
    plan = planning.plan(machine, model, change)
    sources = ["DOSSIER.md §14.3–14.6", "lab/calibration_plan.py", "lab/calibration_review.py"]
    for name, ref in plan["evidence"].items():
        if ref["same_soc"]:
            sources.extend(planning.REFERENCES[name]["sources"])
    # Only catalogue fields from the newly planned public inputs. Never
    # serialize an incoming plan, even if its recorded digest was correct.
    w, s = plan["workload"], plan["screen"]
    workload = _subset(w, ("id", "model", "files", "context", "prompt_chars", "prompt_tokens", "generate",
                           "cache_prompt", "ignore_eos", "stream", "temperature", "seed", "return_tokens",
                           "active_refresh_hz", "browser", "browser_late_ms", "screen_idle_s"))
    bars = w["gate2_bars"]
    workload.update(corpus=dict(w["corpus"]), desktops=list(w["desktops"]),
                    gate2_bars={k: list(v) for k, v in bars.items()} if bars else None)
    screen = _subset(s, ("primary", "noise_fraction", "presentation", "max_feedback_gap_s", "min_gears_fps_120",
                         "max_late_prefill_pct_120", "approval_s", "heartbeat_s", "max_health_gap_s", "teardown_watch_s"))
    screen["required_feedback"] = list(s["required_feedback"])
    scope = dict(machine=public, policy_version=plan["policy_version"], policy_sha256=plan["policy_sha256"],
                 public_plan_sha256=records.digest(plan), workload=workload, change=change,
                 baseline=plan["baseline"], candidates=plan["candidates"], limits=plan["limits"],
                 screen=screen, citations=sources)
    return scope, machine, plan


def _evaluate(kind, evidence):
    if kind == "gate2":
        return history.evaluate(evidence)
    scope, machine, plan = _scope(evidence["machine"], evidence["workload"]["model"], evidence["change"])
    keys = scope.keys() | ({"observations"} if kind == "comparison" else set())
    if evidence.keys() != keys or records.digest(scope) != records.digest(_subset(evidence, scope)):
        raise ValueError("unsupported evidence scope, workload, settings or policy")
    if kind == "comparison":
        return trial.evaluate(machine, plan, evidence["observations"])
    return dict(outcome="not_run", status=plan["status"], selected_delta=None, blockers=plan["blockers"],
                prerequisites=plan["prerequisites"], evidence={k: v["scope"] for k, v in plan["evidence"].items()},
                limitations=["A plan is not a measurement or permission. No setting qualified.",
                             "Only public capabilities are shown. Withheld strings are not hardware identities."])


def _project(path, model, change):
    if path.is_symlink():
        raise ValueError("expected a recording or file, not a link")
    if path.is_dir():
        if model is not None or change is not None:
            raise ValueError("a C3 run already specifies its workload and contrast")
        capture = trial.Capture()
        machine, plan, result = journal.replay_evidence(path, observe=capture)
        scope, _, public_plan = _scope(snapshot(machine), plan["workload"]["model"], plan["change"])
        scope["observations"] = capture.finish(result, public_plan)
        return "comparison", scope, result
    raw = journal.read_bytes(path)
    data = journal.decode(raw)
    if isinstance(data, dict) and data.get("schema") == records.MACHINE:
        machine = records.machine(data)
        model, change = model or "small", change or "budget"
        scope, _, public_plan = _scope(snapshot(machine), model, change)
        local = planning.plan(machine, model, change)
        if local["prerequisites"] != public_plan["prerequisites"] or local["candidates"] != public_plan["candidates"]:
            raise ValueError("removing private data changed the plan")
        return "plan", scope, None
    if model is not None or change is not None:
        raise ValueError("model and change apply only to machine records")
    return "gate2", history.project(raw), None


def _digest(kind, evidence):
    return records.digest(dict(schema=EVIDENCE, kind=kind, evidence=evidence))


def export(path, model=None, change=None):
    """Return the complete proposed payload. The CLI only prints it; nothing writes or sends it."""
    try:
        kind, evidence, source = _project(path, model, change)
        verdict = _evaluate(kind, evidence)
        if source and trial.decision(source) != _subset(verdict, trial.DECISION):
            raise ValueError("projection changed the C3 decision")
        return dict(schema=EVIDENCE, kind=kind, evidence=evidence, evidence_sha256=_digest(kind, evidence), verdict=verdict)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError, OverflowError) as exc:
        # Parser, driver and filesystem errors can contain exactly the material excluded from an export.
        raise ValueError("cannot export: need a valid machine, a cited Gate 2 archive or reproducible C3 recording") from exc


def review(package):
    """The submitted claim never participates in scoring, even with a matching digest."""
    if (type(package) is not dict or package.keys() != {"schema", "kind", "evidence", "evidence_sha256", "verdict"}
            or package["schema"] != EVIDENCE or package["kind"] not in KINDS or type(package["evidence"]) is not dict):
        raise ValueError("expected a closed a3i.evidence.v1 record")
    kind, evidence = package["kind"], package["evidence"]
    try:
        verdict = _evaluate(kind, evidence)
        digest = _digest(kind, evidence)
        unsupported = []
        if digest != package["evidence_sha256"]:
            unsupported.append("evidence_sha256")
        claimed = package["verdict"]
        if type(claimed) is not dict:
            unsupported.append("verdict")
        else:
            # Report only policy-owned names. Even the keys of extra claims may be private.
            unsupported.extend("verdict." + key for key in sorted(verdict)
                               if key not in claimed or records.digest(claimed[key]) != records.digest(verdict[key]))
            if claimed.keys() - verdict.keys():
                unsupported.append("verdict.extra_fields")
    except (RuntimeError, ValueError, KeyError, TypeError, IndexError, OverflowError) as exc:
        raise ValueError("invalid public evidence: check policy, scope and observations") from exc
    return dict(schema=REVIEW, kind=kind, evidence_sha256=digest, matches=not unsupported,
                unsupported_claims=unsupported, verdict=verdict)
