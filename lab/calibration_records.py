"""Versioned, path-independent records for calibrate.py discover and plan (§14.3).

No machine queries. The identity of a snapshot includes its conditions; the
compatibility key does not. Neither a supplied digest nor a prior assessment
is evidence. A plan alone can record only why no run took place.
"""
import hashlib
import json
import math
import re

MACHINE = "a3i.machine.v1"
PLAN = "a3i.plan.v1"
RESULT = "a3i.result.v1"

# Omitted observations are null, including boolean features. Keep units in
# the keys except for Vulkan's own named limits (bytes or invocation counts).
COMPATIBILITY = {
    "arch": str, "soc": str, "kernel": str, "preemption_arg_present": bool,
    "cpu": {"cores": int, "performance_cores": int, "capacities": list, "arm_features": list},
    "physical_gib": float, "visible_gib": float,
    "display": {"modes": list, "active_refresh_hz": float},
    "gpu": {
        "name": str, "api_version": str, "device_local_heap_gib": float,
        "limits": {"maxStorageBufferRange": int, "maxMemoryAllocationSize": int,
                   "maxComputeSharedMemorySize": int, "maxComputeWorkGroupInvocations": int},
        "features": {"shaderFloat16": bool, "shaderInt8": bool, "VK_KHR_global_priority": bool,
                     "VK_KHR_cooperative_matrix": bool, "VK_EXT_memory_budget": bool},
    },
    "driver": {"name": str, "mesa": str, "version": str, "icd_sha256": str, "mesa_rpm": str},
    "software": {"a3i_revision": str, "backend_revision": str, "backend_sha256": str,
                 "runtime_sha256": str, "instruments": dict},
}
# gpu_stats: the asahi driver publishes the GPU firmware's statistics (DOSSIER.md §4.121). A
# reading that may exist on this visit's kernel, not a requirement, so not part of the identity.
# Added after v1 records existed: machine() leaves an unrecorded one out, so that their digests,
# and those of the plans and evidence made from them, stay what they were.
CONDITIONS = {"available_gib": float, "power": str, "load_1m": float, "other_cpu_cores": float,
              "gpu_stats": bool}
INPUTS = {"browser": str, "cpu_probe": {"soc": str, "loops_2ms": int, "source": str}}


def digest(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def fields(spec, obj, path):
    if obj is None:
        obj = {}
    if not isinstance(obj, dict):
        raise ValueError(f"{path}: expected an object")
    extra = obj.keys() - spec.keys()
    if extra:
        raise ValueError(f"{path}: unknown field {min(extra)}")
    out = {}
    for name, kind in spec.items():
        key, value = f"{path}.{name}", obj.get(name)
        if isinstance(kind, dict):
            value = fields(kind, value, key)
        elif value is not None:
            if kind is float:
                if type(value) not in (float, int) or not 0 <= value < math.inf:
                    raise ValueError(f"{key}: expected a non-negative finite number")
            elif type(value) is not kind or (kind is int and value < 0):
                raise ValueError(f"{key}: invalid {kind.__name__}")
            elif name.endswith("_sha256") and not re.fullmatch("[0-9a-f]{64}", value):
                raise ValueError(f"{key}: invalid SHA-256")
        out[name] = value
    return out


def machine(data):
    """Use only the recorded inputs, never the report derived from them."""
    if not isinstance(data, dict) or data.get("schema") != MACHINE:
        raise ValueError(f"expected {MACHINE}")
    if data.get("origin") not in ("local", "archive", "hypothetical"):
        raise ValueError("expected local, archive or hypothetical origin")
    compatibility = fields(COMPATIBILITY, data.get("compatibility"), "compatibility")
    instruments = compatibility["software"]["instruments"]
    if instruments is not None and any(not isinstance(h, str) or not re.fullmatch("[0-9a-f]{64}", h)
                                       for h in instruments.values()):
        raise ValueError("invalid instrument SHA-256")
    cpu = compatibility["cpu"]
    capacities = cpu["capacities"]
    if capacities is not None:
        if not capacities or any(type(v) is not int or v <= 0 for v in capacities):
            raise ValueError("expected positive CPU capacities")
        # As in a3i-presets. A thread-count fallback isn't evidence of core types.
        cpu["capacities"] = sorted(capacities)
        cpu["cores"] = len(capacities)
        cpu["performance_cores"] = capacities.count(cpu["capacities"][-1])
    conditions = fields(CONDITIONS, data.get("conditions"), "conditions")
    if conditions["gpu_stats"] is None:
        del conditions["gpu_stats"]
    return dict(schema=MACHINE, origin=data["origin"], sources=data.get("sources"),
                compatibility=compatibility, conditions=conditions,
                inputs=fields(INPUTS, data.get("inputs"), "inputs"))


def unknowns(obj, prefix=""):
    for key, value in obj.items():
        if value is None:
            yield prefix + key
        elif isinstance(value, dict):
            yield from unknowns(value, prefix + key + ".")


def not_run(plan):
    """A separate negative result. Never substitute pins or discovery for loaded files."""
    return dict(schema=RESULT, plan_sha256=digest(plan), outcome="not_run",
                loaded_libraries=None, model_hashes=None, conditions=None, observations=[],
                constraints=dict(prerequisites=plan["prerequisites"], correctness="unknown", safety="unknown",
                                 frames="unknown", memory="unknown", speed="unknown"),
                selected_delta=None, reason="blocked" if plan["blockers"] else "offline_plan_only")
