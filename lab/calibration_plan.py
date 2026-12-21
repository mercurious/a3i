"""Pure planning for calibrate.py plan (DOSSIER.md §14.3). No machine imports.

One public parity request shape and one closed, evidence-scoped contrast.
Gate 2 supplies screening bars, not release qualification. Unknown prerequisites block work.
"""
import calibration_records as records
import gate2_policy
import lab_config

MIB = 1 << 20
FILES = {**lab_config.PARITY_FILES, **lab_config.EXTRA, "qwen": [(lab_config.AIR_QWEN, None, None)]}

# Named checks on the platform of the observations, not on a submitted
# profile's claims of support. The Max's private ICD was NOT the session RPM.
REFERENCES = {
    "m1-max": dict(soc="apple,t6001", kernel="7.3.4-dpalt6.asahi.fc45.aarch64+16k", hz=120,
                   driver=dict(name="Honeykrisp", mesa="Mesa 26.2.8", version="26.2.8",
                               icd_sha256="f7211d9bf4f8129c6ea59d62d5fdbe60976ca8293d2afffc9433f3de588dfd64",
                               mesa_rpm="mesa-vulkan-drivers-26.3.2-2.fc45.aarch64"),
                   models=["small", "mid", "qwen4"], sources=["DOSSIER.md §4.12, §4.18, §4.49"],
                   finding="8 ms read faster than 3 ms before the tile change. Two timeouts followed the §4.12 gate."),
    # Independent same-driver observations. Not a promotion of the 26.2.8 comparison.
    "m1-max-2632": dict(soc="apple,t6001", kernel="7.3.4-dpalt6.asahi.fc45.aarch64+16k", hz=120,
                        driver=dict(name="Honeykrisp", mesa="Mesa 26.3.2", version="26.3.2",
                                    icd_sha256="9db58d81fd7d44b280b6be4b16f1fbb47c248c4e676937d84b7ef007f158a837",
                                    mesa_rpm="mesa-vulkan-drivers-26.3.2-2.fc45.aarch64"),
                        models=["small", "mid", "qwen4"], sources=["DOSSIER.md §4.51", "lab/results/bench/2026-12-17-c.json"],
                        finding="2.5–5.1% late scrolling frames at 65536 with 8 ms. No candidate qualified by this reading."),
    "m1-air": dict(soc="apple,t8103", kernel="7.1.13-dpalt6", hz=60,
                   driver=dict(name="Honeykrisp", mesa="Mesa 26.2.8", version="26.2.8",
                               icd_sha256=None, mesa_rpm=None),
                   models=["small", "qwen"], sources=["DOSSIER.md §4.14, §4.19"],
                   finding="Both gates missed generation speed, not frames. The paired 3/8 ms check was Qwen only.")
}

# DOSSIER.md §4.46, lab/results/kv/fit-one.log, one slot, f16. Vulkan and
# host MiB separately. These are planning estimates, not peak RAM, heap
# limits, or evidence of a successful load on another driver or machine.
BUFFERS = {
    "small": {16384: (3132, 2788), 32768: (3404, 2804), 65536: (3948, 2836)},
    "mid": {16384: (9396, 18695), 32768: (9500, 19591), 65536: (10326, 21383)},
    "qwen4": {16384: (1380, 34707), 32768: (1381, 35139), 65536: (1861, 36004)},
}

# Mirror install.sh's visible-RAM tiers and a3i-presets' default threshold.
# The download floor alone is not a runtime fit check (§4.46).
# Other axes are separate questions, never a product of knob values. Only
# the stated models at the recorded placement can ask them. No flag strings.
CHANGES = {
    "budget": ("budget_us", 3000, "Does a shorter active budget protect scrolling at equal work?"),
    "context": ("context", 32768, "Does a smaller reservation help the same cold request? §4.46, §4.51. Loses long context."),
    "threads": ("t", 5, "With competing desktop work, does leaving another core free help generation? §4.27, §4.51."),
    "batch": ("ub", 3072, "Can Inkling split its 3393-token read to relieve the 10 GiB compute reservation? §4.46, §4.51."),
    "placement": ("ngl", 0, "Do host weights protect Gemma's scrolling frames at 65536? §4.16, §4.51. Generation may slow."),
}
SCREEN = dict(max_health_gap_s=6, teardown_watch_s=3,
              primary="wall_ms", noise_fraction=0.07, presentation="wp_presentation",
              required_feedback=["HW_CLOCK", "HW_COMPLETION"], max_feedback_gap_s=1,
              private_ports=dict(router=18733, foreground=18734, governor=18735, dashboard=18738),
              # In addition to the two phase bars, §11.4 applies on the 120 Hz panel.
              min_gears_fps_120=118, max_late_prefill_pct_120=1.1,
              selection="Both arms must pass every required cell. Require a wall gain beyond noise in every pair "
                        "without a speed or system power regression beyond noise. Otherwise keep defaults.")
POLICY = dict(version="gate2-screen-v2", references=REFERENCES, preemption=lab_config.PREEMPTION,
              bars={hz: gate2_policy.bars(hz) for hz in (60, 120)},
              corpus=dict(id="lab/" + lab_config.CORPUS,
                          sha256="59f334be10474c9b9fc21bfd2ff294b1acacf990d162b8c862c7f9d6d6bcd5bd"),
              files=FILES, prompt_chars=lab_config.PROMPT_CHARS, decode_tokens=lab_config.DECODE_TOKENS,
              # results/parity/asahi.json and results/bench/tune-qwen38.json, not the Air source corpus.
              prompt_tokens=dict(small=6792, mid=3393, qwen4=3046, qwen38=3046),
              min_gib=dict(small=7, mid=28, qwen4=56, qwen38=56), contexts=[(28, 65536), (12, 32768), (0, 16384)],
              hybrid_gib=12, buffers_mib=BUFFERS, reserve_mib=1024, max_elapsed_s=3600,
              late_ms={60: 25, 120: 12.5}, screen_idle_s=0,
              baseline=dict(budget_us=lab_config.ACTIVE_BUDGET_US, gap_us=0, idle_s=10, idle_budget_us=16000,
                            queue="LOW", heavy_graphs=True, offload_min_batch=512),
              changes=CHANGES, screen=SCREEN, rounds=2, desktops=["clean", "scroll"],
              stop_on=["new_gpu_fault", "new_gpu_halt", "timeout", "oom", "lost_observation",
                       "identity_changed", "installation_busy", "reserve_breached",
                       "request_limit", "elapsed_limit", "incorrect_work", "cancellation"])


def evidence(machine):
    c = machine["compatibility"]
    out = {}
    for name, ref in REFERENCES.items():
        same = c["soc"] == ref["soc"]
        changed = [k for k, v in ref["driver"].items() if v != c["driver"][k]]
        matches = [k for k, v in ref["driver"].items() if v is not None and v == c["driver"][k]]
        if not same or machine["origin"] == "hypothetical":
            scope = "hypothesis_only"
        elif changed:
            scope = "driver_invalidated"
        # The kernel release changes with every rebuild; what it decides here
        # (the preemption argument, the driver) is checked on its own. Report it.
        elif (c["preemption_arg_present"] is not True or
              c["display"]["active_refresh_hz"] != ref["hz"] or c["arch"] != "aarch64"):
            scope = "partial"
        else:
            scope = "historical"  # never a claim of build or workload equivalence
        out[name] = dict(scope=scope, same_soc=same, matching_driver_fields=matches,
                         different_driver_fields=changed, same_kernel=c["kernel"] == ref["kernel"],
                         sources=ref["sources"], finding=ref["finding"])
    return out


def describe(machine):
    return dict(machine, assessment=dict(compatibility_sha256=records.digest(machine["compatibility"]),
                                         preemption_argument=POLICY["preemption"], evidence=evidence(machine),
                                         unknowns=sorted(records.unknowns(machine))))


def baseline(c, size):
    visible = c["visible_gib"]
    context = next((ctx for floor, ctx in POLICY["contexts"] if visible is not None and visible >= floor), None)
    heap = None
    if visible is not None and visible < 28:
        heap = lab_config.heap_request(int(visible * 1024 * MIB)) // MIB
    hybrid = size >= POLICY["hybrid_gib"] * 1024 * MIB if size is not None else None
    placement = None
    if hybrid:
        p = c["cpu"]["performance_cores"]
        placement = dict(ngl=0, b=4096, ub=4096, t=(p - 2 if p >= 6 else p) if p else None,
                         tb=max(1, p // 2) if p else None)
    elif hybrid is False:
        placement = dict(ngl=-1)
    # install.sh's A3I_LAZY=1 under 12 GiB: [*] lazy-mode = on (DOSSIER.md 4.168).
    lazy = visible is not None and visible < 12
    return dict(POLICY["baseline"], context=context, placement=placement, requested_hk_sysmem_mib=heap, lazy=lazy,
                source="install.sh, systemd/a3i-llama.service, systemd/a3i-presets, governor/README.md",
                scope="shipped defaults; effective installation not verified")


def order(shared):
    """Share the off reference only when the worker settings are identical."""
    requests = []
    groups = [("baseline", "candidate")] if shared else [("baseline",), ("candidate",)]
    for arms in groups:
        for arm in arms:
            requests.append(dict(desktop="clean", arm=arm, route="warmup", round=0, generate=1))
        row = [(None if shared else arms[0], "off")]
        row.extend((arm, route) for arm in arms for route in ("paced", "governor"))
        for desktop in POLICY["desktops"]:
            for i in range(POLICY["rounds"]):
                for arm, route in reversed(row) if i % 2 else row:
                    requests.append(dict(desktop=desktop, round=i + 1, arm=arm, route=route))
    return requests


def configurations(proposal):
    """Exactly one reviewed key, applied to the private comparison only."""
    base = proposal["baseline"]
    candidate, = proposal["candidates"]
    (key, value), = candidate["delta"].items()
    if key in ("context", "budget_us"):
        other = {**base, key: value}
    else:
        other = dict(base, placement={**base["placement"], key: value})
    return {"baseline": base, "candidate": other}


def applicable(change, model, base, ref):
    if change == "budget":
        return True
    if ref != "m1-max-2632" or base["context"] != 65536:
        return False
    if change == "context":
        return True
    if change == "placement":
        return model == "small" and base["placement"] == {"ngl": -1}
    if change == "threads":
        return base["placement"].get("t") == 6
    return change == "batch" and model == "mid"


def plan(machine, model="small", change="budget"):
    c, conditions, inputs = machine["compatibility"], machine["conditions"], machine["inputs"]
    gpu, hz = c["gpu"], c["display"]["active_refresh_hz"]
    probe = inputs["cpu_probe"]
    bars = POLICY["bars"].get(hz)
    files = [dict(name=n, bytes=b, sha256=h) for n, b, h in FILES[model]]
    pinned = all(f["bytes"] and f["sha256"] for f in files)
    size = sum(f["bytes"] for f in files) if pinned else None
    base = baseline(c, size)
    context = base["context"]
    length = "small" if model == "small" else "mid"
    prompt, decode = POLICY["prompt_tokens"].get(model), POLICY["decode_tokens"][length]
    workload = dict(id="parity-cold-v1", corpus=POLICY["corpus"], prompt_chars=POLICY["prompt_chars"][length],
                    prompt_tokens=prompt, generate=decode, cache_prompt=False, ignore_eos=True, stream=False, context=context,
                    temperature=0, seed=42, return_tokens=True,
                    model=model, files=files, browser=inputs["browser"], cpu_probe=probe,
                    active_refresh_hz=hz, probe_hz=hz if bars else None, browser_late_ms=POLICY["late_ms"].get(hz),
                    gate2_bars=bars, desktops=POLICY["desktops"], screen_idle_s=POLICY["screen_idle_s"],
                    qualification="Screen only. Not a substitute for DOSSIER.md §11.4, §12.5 or §13.4.")
    refs = evidence(machine)
    field, value, question = CHANGES[change]
    # Same SoC is enough: a new driver is what a calibration run measures, not a reason to refuse it.
    # One contrast a plan, cited to the closest reference: one on this driver first.
    candidates = [dict(id="candidate", delta={field: value}, evidence=key, question=question)
                  for key, ref in sorted(refs.items(), key=lambda kv: kv[1]["scope"] != "historical")
                  if pinned and ref["same_soc"] and machine["origin"] != "hypothetical" and model in REFERENCES[key]["models"]
                  and applicable(change, model, base, key)][:1]
    checks, blockers = {}, {}

    def require(key, condition, reason):
        checks[key] = "unknown" if condition is None else "met" if condition else "failed"
        if not condition:
            blockers[key] = reason

    require("machine", machine["origin"] != "hypothetical", "Hypothetical inputs cannot establish support.")
    require("arch", c["arch"] == "aarch64" if c["arch"] else None, "Need aarch64 Asahi Linux.")
    require("soc", c["soc"] in {ref["soc"] for ref in REFERENCES.values()} if c["soc"] else None,
            "No matching SoC evidence. Other chips supply hypotheses only.")
    require("kernel", True if c["kernel"] else None, "Record the running kernel release.")
    require("preemption", c["preemption_arg_present"], "Verify the boot argument " + POLICY["preemption"] + ".")
    require("driver", c["driver"]["name"] == "Honeykrisp" if c["driver"]["name"] else None,
            "Identify Honeykrisp through the Vulkan loader, not the package version.")
    require("icd", True if c["driver"]["icd_sha256"] else None, "Identify the actual ICD library build.")
    require("software", True if c["software"]["a3i_revision"] and c["software"]["backend_sha256"] else None,
            "Record the checkout revision and Vulkan backend hash.")
    software = c["software"]
    if machine["origin"] == "local":
        require("runtime", True if software["runtime_sha256"] and software["instruments"] else None,
                "Discover the installed binary set and fixed lab instruments before planning a run.")
        require("power", True if conditions["power"] else None, "Need an observable power source.")
    require("gpu", True if gpu["name"] else None, "Identify the Vulkan device.")
    require("priority", gpu["features"]["VK_KHR_global_priority"], "The paced LOW queue needs VK_KHR_global_priority.")
    require("storage_range", True if gpu["limits"]["maxStorageBufferRange"] else None,
            "Obtain the device storage buffer limit. Leave dispatch selection to the backend.")
    require("display", bars is not None if hz is not None else None,
            "Identify one active refresh and a stated policy. Only 60 and 120 Hz have Gate 2 bars.")
    require("probe", probe["soc"] == c["soc"] and bool(probe["source"]) if probe["loops_2ms"] and c["soc"] else None,
            "Supply this machine's cpuprobe calib 2 reading; do not borrow another machine's.")
    require("browser", inputs["browser"] in ("google-chrome", "chromium-browser", "chromium") if inputs["browser"] else None,
            "Identify a browser for the scrolling block.")
    require("identity", True if pinned and prompt else None, "Need pinned files and parity token count for this model.")
    require("context", prompt + decode <= context if prompt and context else None,
            "The prompt and generation must fit one slot at the installer context.")
    if base["placement"] and base["placement"]["ngl"] == 0:
        require("performance_cores", True if c["cpu"]["performance_cores"] else None,
                "Determine the performance cores before resolving hybrid thread counts.")

    floor = POLICY["min_gib"].get(model)
    visible, available = c["visible_gib"], conditions["available_gib"]
    require("model_floor", visible >= floor if visible is not None and floor else None,
            "Model not offered by install.sh for this much visible RAM, or unknown floor.")
    device, host = BUFFERS.get(model, {}).get(context, (None, None))
    needed = device + host + POLICY["reserve_mib"] if device is not None else None
    # The projection must fit the machine; at load only the reserve must be free now (page cache and swap
    # cover the rest; an 8 GB Mac with a desktop never has the whole projection free). The run still stops
    # on a reserve breach.
    now = POLICY["reserve_mib"] if needed else None
    heap = gpu["device_local_heap_gib"]
    memory = dict(visible_gib=visible, available_gib=available, installer_min_gib=floor,
                  projected_host_mib=host, projected_vulkan_mib=device, required_available_mib=now,
                  observed_heap_gib=heap, source="DOSSIER.md §4.46: f16 one-slot projection, not peak use or proof of fit")
    require("ram", visible * 1024 >= needed if visible is not None and needed else None,
            "Need space for projected buffers and the reserve even before competing load.")
    require("headroom", available * 1024 >= now if available is not None and now else None,
            "Recheck MemAvailable against the projection plus reserve.")
    require("gpu_heap", heap * 1024 >= device if heap is not None and device else None,
            "Check the reported device heap against projected Vulkan buffers. HK_SYSMEM is a request, not a reading.")
    require("contrast", bool(candidates), "No current platform and model match for this contrast. Review the evidence scopes.")
    # A conditional order makes the cost of resolving an unknown explicit.
    # A known failure, e.g. inadequate RAM, rules out even that proposal.
    requests = order(change == "budget") if candidates and "failed" not in checks.values() else []
    return dict(schema=records.PLAN, origin=machine["origin"], machine_sha256=records.digest(machine),
                change=change, screen=SCREEN, runtime_sha256=software["runtime_sha256"],
                instrument_sha256=software["instruments"],
                compatibility_sha256=records.digest(c), policy_version=POLICY["version"], policy_sha256=records.digest(POLICY),
                status="blocked" if blockers else "review_only", execution_authorized=False,
                workload=workload, baseline=base, candidates=candidates, evidence=refs,
                prerequisites=checks, blockers=blockers, memory=memory, run_order=requests,
                limits=dict(max_requests=len(requests), max_model_loads=(1 if change == "budget" else 2) if requests else 0,
                            max_elapsed_s=POLICY["max_elapsed_s"], reserve_mib=POLICY["reserve_mib"]),
                stop_on=POLICY["stop_on"], unresolved=[
                    "Do the effective installed settings, corpus, model hashes and loaded libraries match?",
                    "Does the measured working set leave the reserve, including peak allocations?",
                    "Which presentation deadlines did updates reach? Gate 2 windows alone cannot answer.",
                ], before_run=["Resolve blockers. The private console is served while the run lasts.",
                               "Recheck identity, preemption, memory, display, idle installation and isolated ports.",
                               "Verify weights, stage private binaries, build fixed frame and CPU/GPU probes.",
                               "Warm up each arm. Measure through the private governor and direct controls."])
