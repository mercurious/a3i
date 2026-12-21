"""C4 local recommendations. No discovery, service access or implicit clock.

The small, reviewable profile is not an authority to configure a machine. On
use, regenerate it from the named C3 recording and its actual observations.
"""
import math
import re

import calibration_log as journal
import calibration_plan as planning
import calibration_records as records
import lab_config

PROFILE = "a3i.profile.v1"
MAX_AGE = 30 * 24 * 60 * 60
DIGESTS = {name + "_sha256" for name in ("machine", "compatibility", "software", "policy", "workload",
                                         "files", "plan", "result")}
KEYS = DIGESTS | {"schema", "run", "model", "router_id", "before", "delta", "completed_at", "machine",
                  "compatibility", "software", "policy_version", "workload", "files", "change", "reference", "result"}
# An extension of C3's search space is NOT an extension of the application API.
SETTINGS = {"budget": ("budget_us", 8000, 3000), "context": ("context", 65536, 32768),
            "placement": ("ngl", -1, 0), "batch": ("ub", 4096, 3072), "threads": ("t", 6, 5)}
WORKLOAD = ("id", "prompt_tokens", "generate", "context", "desktops", "active_refresh_hz")


def _keys(obj, keys, name):
    if not isinstance(obj, dict) or obj.keys() != keys:
        raise ValueError(f"invalid {name} fields")


def _hex(value, pattern="[0-9a-f]{64}"):
    return isinstance(value, str) and re.fullmatch(pattern, value)


def _label(label):
    if not isinstance(label, str) or not journal.LABEL.fullmatch(label):
        raise ValueError("invalid calibration run label")


def _router(model):
    # bench.router_name without importing the live parity harness.
    return lab_config.PARITY_FILES[model][0][0].split("/")[0].removesuffix(".gguf")


def validate(profile):
    """Check the closed v1 vocabulary even when no recording is available."""
    p = profile
    _keys(p, KEYS, "profile")
    if p["schema"] != PROFILE:
        raise ValueError(f"expected {PROFILE}")
    _label(p["run"])
    if type(p["completed_at"]) is not int or p["completed_at"] < 0:
        raise ValueError("invalid completion time")
    if not all(_hex(p[name]) for name in DIGESTS):
        raise ValueError("invalid profile digest")
    model, change, reference = p["model"], p["change"], p["reference"]
    if model not in ("small", "mid", "qwen4") or p["router_id"] != _router(model):
        raise ValueError("unsupported model or router identity")
    if change not in tuple(SETTINGS) or reference not in tuple(planning.REFERENCES):
        raise ValueError("unsupported contrast")
    field, before, after = SETTINGS[change]
    for name, value in (("delta", after), ("before", before)):
        _keys(p[name], {field}, name)
        if type(p[name][field]) is not int or p[name][field] != value:
            raise ValueError(f"invalid {name} for {change}")

    ref = planning.REFERENCES[reference]
    m = p["machine"]
    _keys(m, {"arch", "soc", "kernel", "visible_gib", "performance_cores"}, "machine")
    gib, cores = m["visible_gib"], m["performance_cores"]
    if (model not in ref["models"] or not ref["driver"]["icd_sha256"] or p["policy_version"] != planning.POLICY["version"]
            or (m["arch"], m["soc"], m["kernel"]) != ("aarch64", ref["soc"], ref["kernel"])
            or p["compatibility"] != ref["driver"] or type(gib) not in (int, float)
            or not planning.POLICY["min_gib"][model] <= gib < math.inf
            or (cores is not None and (type(cores) is not int or cores <= 0))):
        raise ValueError("unsupported machine, driver or policy")
    sw = p["software"]
    _keys(sw, {"a3i_revision", "backend_revision", "runtime_sha256", "backend_sha256"}, "software")
    if (not _hex(sw["a3i_revision"], "[0-9a-f]{7,64}") or
            (sw["backend_revision"] is not None and not _hex(sw["backend_revision"], "[0-9a-f]{7,64}")) or
            not _hex(sw["runtime_sha256"]) or not _hex(sw["backend_sha256"])):
        raise ValueError("invalid software binding")
    pins = [dict(name=n, bytes=b, sha256=h) for n, b, h in lab_config.PARITY_FILES[model]]
    if (p["files"] != pins or any(type(f["bytes"]) is not int for f in p["files"])
            or records.digest(pins) != p["files_sha256"]):
        raise ValueError("profile must name the exact pinned model files")

    base = planning.baseline(dict(visible_gib=gib, cpu=dict(performance_cores=cores)), sum(f["bytes"] for f in pins))
    if not planning.applicable(change, model, base, reference):
        raise ValueError("contrast does not apply to this model and workload")
    w = p["workload"]
    _keys(w, set(WORKLOAD) | {"corpus_sha256"}, "workload")
    if (type(w["context"]) is not int or w["context"] != base["context"] or
            w["id"] != "parity-cold-v1" or w["corpus_sha256"] != planning.POLICY["corpus"]["sha256"] or
            w["desktops"] != planning.POLICY["desktops"] or w["active_refresh_hz"] != ref["hz"] or
            type(w["prompt_tokens"]) is not int or w["prompt_tokens"] != planning.POLICY["prompt_tokens"][model] or
            type(w["generate"]) is not int or w["generate"] != lab_config.DECODE_TOKENS["small" if model == "small" else "mid"]):
        raise ValueError("unsupported workload")
    result = p["result"]
    _keys(result, {"outcome", "worst_wall_ratio"}, "result")
    ratio = result["worst_wall_ratio"]
    if (result["outcome"] != "complete" or type(ratio) not in (int, float)
            or not 0 < ratio < 1 - planning.SCREEN["noise_fraction"]):
        raise ValueError("expected a qualifying C3 result")
    return profile


def load(path):
    """Strict JSON for the profile and activation journal. Callers check their own schema."""
    return journal.read_json(path)


def _review(directory):
    _label(directory.name)
    if directory.is_symlink():
        raise ValueError("expected a C3 run directory, not a link")
    machine, plan, result = journal.replay_evidence(directory)
    if result["outcome"] != "complete" or result["selected_delta"] is None:
        raise ValueError(f"no qualifying C3 result: {result['reason']!r}")
    if "completed_at" not in result:
        raise ValueError("undated C3 recording cannot qualify")
    result_sha = records.digest(result)
    if records.digest(journal.read_json(directory / "result.json")) != result_sha:
        raise ValueError("saved result.json differs from replay")

    c, w = machine["compatibility"], plan["workload"]
    model, base = w["model"], plan["baseline"]
    delta = result["selected_delta"]
    field, = delta
    previous = base[field] if field in ("budget_us", "context") else base["placement"][field]
    profile = dict(schema=PROFILE, run=directory.name, model=model, router_id=_router(model),
                   change=plan["change"], reference=plan["candidates"][0]["evidence"],
                   before={field: previous}, delta=delta, completed_at=result["completed_at"],
                   machine=dict(arch=c["arch"], soc=c["soc"], kernel=c["kernel"], visible_gib=c["visible_gib"],
                                performance_cores=c["cpu"]["performance_cores"]), machine_sha256=plan["machine_sha256"],
                   compatibility=c["driver"], compatibility_sha256=plan["compatibility_sha256"],
                   software={k: v for k, v in c["software"].items() if k != "instruments"},
                   software_sha256=records.digest(c["software"]), policy_version=plan["policy_version"],
                   policy_sha256=plan["policy_sha256"], plan_sha256=result["plan_sha256"],
                   workload=dict({k: w[k] for k in WORKLOAD}, corpus_sha256=w["corpus"]["sha256"]),
                   workload_sha256=records.digest(w), files=w["files"], files_sha256=records.digest(w["files"]),
                   result=dict(outcome=result["outcome"], worst_wall_ratio=max(
                       r["wall_ms"] for r in result["candidate_over_baseline"].values())), result_sha256=result_sha)
    return validate(profile), machine, plan, result


def generate(directory):
    return _review(directory)[0]


def qualify(profile, runs, now):
    validate(profile)
    if type(now) is not int or not 0 <= now - profile["completed_at"] <= MAX_AGE:
        raise ValueError("stale or future C3 result")
    expected, machine, plan, result = _review(runs / profile["run"])
    if records.digest(profile) != records.digest(expected):
        raise ValueError("profile differs from the qualifying C3 evidence")
    return machine, plan, result
