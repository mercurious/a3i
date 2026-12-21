"""Read-only local inputs for calibrate.py discover (DOSSIER.md §14.3).

No calibration, inference, services or changes to the session environment.
A query that cannot answer leaves nulls. Do not import this on replay or plan.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

import calibration_records as records
import lab_config

DT = Path("/sys/firmware/devicetree/base")
GIB = 1 << 30


def read(path):
    try:
        return Path(path).read_text(errors="replace").strip()
    except OSError:
        return None


def query(*argv, env=None):
    try:
        return subprocess.run(argv, capture_output=True, text=True, errors="replace", env=env,
                              stdin=subprocess.DEVNULL, timeout=5, check=True)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None


def output(*argv):
    result = query(*argv)
    if result:
        return result.stdout.strip() or None
    return None


def preemption(cmdline):
    """Report the unit's condition, bit 48 of asahi.debug_flags. Conflicting settings aren't proof."""
    if not cmdline:
        return None
    flags = {arg for arg in cmdline.split() if arg.startswith("asahi.debug_flags=")}
    return lab_config.preempts(cmdline) if len(flags) <= 1 else None


def physical_gib():
    """Memory banks as described by firmware, not MemTotal rounded to a product size."""
    try:
        address = int.from_bytes((DT / "#address-cells").read_bytes(), "big") * 4
        size = int.from_bytes((DT / "#size-cells").read_bytes(), "big") * 4
        stride = address + size
        if not address or not size:
            return None
        total = 0
        for path in DT.glob("memory@*/reg"):
            banks = path.read_bytes()
            if len(banks) % stride:
                return None
            total += sum(int.from_bytes(banks[i + address:i + stride], "big") for i in range(0, len(banks), stride))
        return total / GIB if total else None
    except OSError:
        return None


def cpu_facts(cpuinfo, capacities):
    # Do not classify a partial set of capacity readings.
    features = [set(line.split(":", 1)[1].split()) for line in (cpuinfo or "").splitlines()
                if line.startswith("Features") and ":" in line]
    measured = capacities and all(x and x.isdecimal() and int(x) > 0 for x in capacities)
    return dict(cores=len(capacities) or None, capacities=list(map(int, capacities)) if measured else None,
                arm_features=sorted(set.intersection(*features)) if features else None)


def display(text):
    """The selected mode, not the highest advertised rate or a stale saved mode."""
    try:
        outputs = json.loads(text).get("outputs", []) if text else []
    except json.JSONDecodeError:
        outputs = []
    modes, active = [], []
    for output in outputs:
        if not output.get("connected"):
            continue
        current = None
        for mode in output.get("modes", []):
            size = mode.get("size", {})
            hz = mode.get("refreshRate")
            modes.append(dict(width=size.get("width"), height=size.get("height"), refresh_hz=hz))
            if mode.get("id") is not None and mode["id"] == output.get("currentModeId"):
                current = hz
        if output.get("enabled"):
            active.append(current)
    return dict(modes=modes or None, active_refresh_hz=active[0] if len(active) == 1 else None)


def vulkan(text):
    """Restrict *all* properties to the same first device as run.driver()."""
    import run
    devices = re.split(r"(?m)^\s*GPU\d+:\s*$", text, maxsplit=2)
    first = devices[1] if len(devices) > 1 else ""
    info = run.driver_fields(first)
    props = dict(re.findall(r"(?m)^\s*(\w+)\s*=\s*(\S+)", first))
    limits = {}
    for key in records.COMPATIBILITY["gpu"]["limits"]:
        value = props.get(key, "")
        limits[key] = int(value, 0) if re.fullmatch(r"0x[0-9a-fA-F]+|[0-9]+", value) else None
    extensions = set(re.findall(r"(?m)^\s*(VK_\w+)\s*:", first))
    features = {}
    for key in records.COMPATIBILITY["gpu"]["features"]:
        if key.startswith("VK_"):
            features[key] = key in extensions if "Device Extensions:" in first else None
        else:
            features[key] = {"true": True, "false": False}.get(props.get(key))
    # Do not sum heaps, use the largest allocation size as a heap, or
    # substitute a fraction of host RAM. Multiple local heaps are ambiguous.
    heaps = []
    for block in re.split(r"memoryHeaps\[\d+\]:", first.partition("memoryTypes:")[0])[1:]:
        size = re.search(r"\bsize\s*=\s*(\d+)", block)
        if size and "DEVICE_LOCAL" in block:
            heaps.append(int(size[1]))
    gpu = dict(name=info.get("deviceName"), api_version=props.get("apiVersion"), limits=limits,
               features=features, device_local_heap_gib=heaps[0] / GIB if len(heaps) == 1 else None)
    # --text can append VK_MAKE_VERSION in decimal where --summary
    # (the archived run.driver identity) prints only major.minor.patch.
    version = info.get("driverVersion")
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+) \((\d+)\)", version or "")
    if match:
        major, minor, patch, packed = map(int, match.groups())
        if packed == (major << 22 | minor << 12 | patch):
            version = version.split()[0]
    driver = dict(name=info.get("driverName"), mesa=info.get("driverInfo"), version=version)
    return gpu, driver


def file_hash(path):
    import run
    try:
        return run.sha256(path) if path.is_file() else None
    except OSError:
        return None


def graphics():
    # Use stdout, not vulkaninfo --json (writes a file). No display surfaces.
    # The loader's library can differ from the installed RPM (§4.49).
    env = dict(os.environ, LD_DEBUG="libs", MESA_SHADER_CACHE_DISABLE="true")
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_RUNTIME_DIR", "LD_DEBUG_OUTPUT"):
        env.pop(key, None)
    result = query("vulkaninfo", "--text", env=env)
    gpu, driver = vulkan(result.stdout if result else "")
    if result and driver["name"] == "Honeykrisp":
        libs = set(re.findall(r"calling init: (/[^\n]+/libvulkan_asahi\.so[.\d]*)\s*$", result.stderr, re.M))
        if len(libs) == 1:
            driver["icd_sha256"] = file_hash(Path(libs.pop()))
    driver["mesa_rpm"] = output("rpm", "-q", "mesa-vulkan-drivers")
    return gpu, driver


def power_source():
    supplies = [read(p / "online") for p in Path("/sys/class/power_supply").glob("*") if read(p / "type") == "Mains"]
    return "AC" if "1" in supplies else "battery" if supplies and set(supplies) == {"0"} else None


def gpu_stats():
    """Whether this kernel's asahi driver publishes the firmware's statistics. Nothing is read from them."""
    try:
        return any(Path("/sys/class/drm").glob("card*/device/gpu_stats"))
    except OSError:
        return None


def discover(loops):
    import calibration_bundle
    import calibration_sources

    root = Path(__file__).resolve().parent.parent
    uname = os.uname()
    compatibles = (read(DT / "compatible") or "").split("\0")
    soc = next((s for s in compatibles if re.fullmatch(r"apple,t\d+", s)), None)
    capacities = [read(p / "cpu_capacity") for p in Path("/sys/devices/system/cpu").glob("cpu[0-9]*")]
    mem = {k: int(v) / (1 << 20) for k, v in re.findall(r"(MemTotal|MemAvailable):\s+(\d+) kB",
                                                        read("/proc/meminfo") or "")}
    cmdline = read("/proc/cmdline")
    gpu, driver = graphics()
    screen = output("kscreen-doctor", "-j") if os.getenv("WAYLAND_DISPLAY") else None
    instruments = {str(f): file_hash(root / "lab" / f) for f in calibration_sources.SOURCES}
    software = dict(a3i_revision=output("git", "-C", root, "rev-parse", "HEAD"),
                    backend_revision=output("git", "-C", root / "build-src", "rev-parse", "HEAD")
                    if (root / "build-src/.git").exists() else None,
                    backend_sha256=file_hash(root / "lab/llama-paced/bin/libggml-vulkan.so"),
                    runtime_sha256=calibration_bundle.runtime_sha256(),
                    instruments=instruments if all(instruments.values()) else None)
    compatibility = dict(arch=uname.machine, soc=soc, kernel=uname.release,
                         preemption_arg_present=preemption(cmdline),
                         cpu=cpu_facts(read("/proc/cpuinfo"), capacities), physical_gib=physical_gib(),
                         visible_gib=mem.get("MemTotal"), display=display(screen), gpu=gpu, driver=driver,
                         software=software)
    power = power_source()
    load = read("/proc/loadavg")
    browser = next((s for s in ("google-chrome", "chromium-browser", "chromium") if shutil.which(s)), None)
    probe = dict(soc=soc, loops_2ms=loops, source="user supplied: cpuprobe calib 2") if loops else None
    return records.machine(dict(schema=records.MACHINE, origin="local", compatibility=compatibility,
                                sources=["Linux device tree, sysfs and procfs", "vulkaninfo", "kscreen-doctor",
                                         "RPM, checkout and on-disk backend (not a loaded worker)"],
                                conditions=dict(available_gib=mem.get("MemAvailable"), power=power,
                                                load_1m=float(load.split()[0]) if load else None,
                                                gpu_stats=gpu_stats()),
                                inputs=dict(cpu_probe=probe, browser=browser)))
