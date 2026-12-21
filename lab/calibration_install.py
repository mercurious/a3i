"""C4's installation boundary. No completions, model loads or writes to the live INI.

The router's preset generator calls this on its temporary output. No receipt
or worker override survives a missing, expired or mismatched qualification.
"""
import os
from pathlib import Path
import subprocess
import sys
import time

import calibration_bundle as bundle
import calibration_discover as discovery
import calibration_profile as profiles
import calibration_records as records
import calibration_runtime as runtime
from calibration_transaction import GOVERNOR, ROUTER, UNITS, Store, change
from calibration_review import Stop

RUNS = bundle.ROOT / "lab/results/calibration"


def check_files(directory, files, verified):
    """Only the pinned text entry. A projector, draft, extra shard or alias collision changes it."""
    first = Path(files[0]["name"])
    entry = directory / first.parts[0]
    if first.parent == Path("."):
        collision = entry.with_suffix("")
    else:
        collision = directory / (entry.name + ".gguf")
        names = {p.name for p in entry.iterdir() if p.suffix.lower() == ".gguf"}
        if names != {Path(f["name"]).name for f in files}:
            raise ValueError("model directory no longer contains exactly the qualified files")
    if collision.exists():
        raise ValueError("ambiguous model entry")
    for pin in files:
        path = directory / pin["name"]
        stamp = runtime._stamp(path)
        if not path.is_file() or stamp[2] != pin["bytes"]:
            raise ValueError(f"{path}: wrong model size")
        # Reuse a full hash only within this invocation, e.g. across the approval prompt.
        if verified.get(path) != (stamp, pin["sha256"]):
            if bundle.sha256(path) != pin["sha256"] or runtime._stamp(path) != stamp:
                raise ValueError(f"{path}: model changed or failed verification")
            verified[path] = stamp, pin["sha256"]
    if any(runtime._stamp(path) != stamp for path, (stamp, _) in verified.items()):
        raise ValueError("model changed during verification")


def check_machine(machine, current):
    if (records.digest(current["compatibility"]) != records.digest(machine["compatibility"]) or
            current["inputs"] != machine["inputs"]):
        raise Stop("stale_profile", "hardware, software, display or workload inputs changed")


def local_evidence(profile, verified):
    machine, plan, result = profiles.qualify(profile, RUNS, int(time.time()))
    current = discovery.discover(machine["inputs"]["cpu_probe"]["loops_2ms"])
    check_machine(machine, current)
    corpus = plan["workload"]["corpus"]
    if bundle.sha256(bundle.ROOT / corpus["id"]) != corpus["sha256"]:
        raise Stop("stale_profile", "public corpus changed")
    check_files(Path.home() / "models", plan["workload"]["files"], verified)
    return plan, result


def revalidate(store):
    record = store.current()
    store.enabled(record)
    profile = record["profile"]
    plan, _ = local_evidence(profile, {})
    return profile, plan


def preset(text, profile, base):
    """Change one field in the generated section; leave other models and guards byte-for-byte alone."""
    name = profile["router_id"]
    (key, value), = profile["delta"].items()
    lines = text.splitlines(keepends=True)
    header = f"[{name}]\n"
    placement = base["placement"]
    hybrid = placement["ngl"] == 0
    if lines.count(header) != int(hybrid) or f"c = {base['context']}\n" not in lines:
        raise ValueError("generated context or placement differs from the qualified baseline")
    if hybrid:
        start = lines.index(header) + 1
        end = start
        while end < len(lines) and lines[end].strip() and not lines[end].startswith("["):
            end += 1
        if sorted(lines[start:end]) != sorted(f"{k} = {v}\n" for k, v in placement.items()):
            raise ValueError("generated hybrid settings differ from the qualified baseline")
    if key == "budget_us":
        return f"; a3i-calibration {records.digest(profile)} budget_us={value} {name}\n" + text
    if key in ("ub", "t"):
        lines[lines.index(f"{key} = {placement[key]}\n", start, end)] = f"{key} = {value}\n"
    elif key in ("context", "ngl"):
        setting = f"{'c' if key == 'context' else 'ngl'} = {value}\n"
        if hybrid:
            lines.insert(end, setting)
        else:
            lines.extend(["\n", header, setting])
    else:
        raise ValueError("unknown calibrated setting")
    return "".join(lines)


def startup(directory, text):
    if directory != Path.home() / "models":
        raise ValueError("calibration applies only to the installed model directory")
    profile, plan = revalidate(Store.local())
    run = Path(os.environ["XDG_RUNTIME_DIR"])
    expected = runtime._router_env(bundle.ROOT, plan["baseline"], run / "a3i-pace", run / "a3i-events")
    expected["A3I_CALIBRATION"] = records.digest(profile)
    if {k: v for k, v in os.environ.items() if k.startswith(runtime.OVERRIDES)} != expected:
        raise ValueError("router environment differs from the qualified installation")
    return preset(text, profile, plan["baseline"])


def _systemctl(*args):
    return subprocess.check_output(["/usr/bin/systemctl", "--user", *args], stdin=subprocess.DEVNULL,
                                   timeout=150, text=True).strip()


def _states():
    return {u: _systemctl("show", "--property=ActiveState", "--value", u) for u in UNITS}


def _status(port, path, pid):
    # Type=simple starts the governor just before it opens the listening socket.
    end = time.monotonic() + 5
    while True:
        try:
            return runtime._http(port, path, pid=pid)
        except ConnectionRefusedError:
            if time.monotonic() >= end:
                raise
            time.sleep(.05)


def check_status(status, base, profile):
    for field in ("budget_us", "idle_budget_us", "idle_s", "gap_us"):
        if status.get(field) != base[field]:
            raise RuntimeError(f"governor {field} differs from the qualified baseline")
    rule = None
    if profile and "budget_us" in profile["delta"]:
        rule = dict(model=profile["router_id"], profile_sha256=records.digest(profile), **profile["delta"])
    if status.get("calibration") != rule:
        raise RuntimeError("governor did not take the expected model budget")
    pace = status.get("pace", {})
    if (pace.get("budget_us") not in (base["budget_us"], base["idle_budget_us"]) or
            pace.get("gap_us") != 0 or pace.get("flags") != 2):
        raise RuntimeError("unexpected idle installation pacing pattern")


class Services:
    """Operate only on the two installed units. Never enable, disable or load a worker."""
    def __init__(self):
        self.verified = {}

    def snapshot(self):
        states = _states()
        if not all(s in ("active", "inactive", "failed") for s in states.values()):
            raise RuntimeError("service transition in progress")
        states = {u: "active" if s == "active" else "inactive" for u, s in states.items()}
        pids = {u: runtime._main_pid(u) for u in UNITS if states[u] == "active"}
        history = runtime._http(8088, runtime.REQUESTS, pid=pids[GOVERNOR]) if GOVERNOR in pids else None
        models = runtime._http(8080, runtime.MODELS, pid=pids[ROUTER]) if ROUTER in pids else None
        if history is not None and history.get("active") != []:
            raise Stop("installation_busy", "governor request in flight")
        if models is not None and (not isinstance(models.get("data"), list) or
                any(m["status"]["value"] != "unloaded" for m in models["data"]) or runtime._children(pids[ROUTER])):
            raise Stop("installation_busy", "a model is still loaded")
        cursor = runtime._idle(history, models) if len(pids) == 2 else None
        return states, (pids, cursor)

    def verify(self, profile, *, applied):
        runtime.check_environment()
        plan, result = local_evidence(profile, self.verified)
        token = records.digest(profile) if applied else None
        governor = runtime._main_pid(GOVERNOR)
        status = _status(8088, "/a3i/status", governor)
        router, actual, libs = runtime.installed(plan, calibration=token)
        if actual != governor:
            raise RuntimeError("governor restarted during verification")
        if libs != result["loaded_libraries"][0]:
            raise Stop("stale_profile", "installed libraries differ from the comparison")
        if _status(8080, "/health", router).get("status") != "ok":
            raise RuntimeError("router health check failed")
        check_status(status, plan["baseline"], profile if applied else None)

    def restart(self, states, affected):
        _systemctl("daemon-reload")
        running = [u for u in affected if states[u] == "active"]
        if running:
            # A model may have loaded since review, even during a failed activation.
            # Leave recovery pending rather than eject it.
            if _states()[ROUTER] == "active" and runtime._children(runtime._main_pid(ROUTER)):
                raise Stop("installation_busy", "model loaded during activation; use rollback once idle")
            # A router stopped independently after apply must stay stopped on undo.
            options = ["--job-mode=ignore-requirements"] if running == [GOVERNOR] else []
            _systemctl(*options, "restart", *running)

    def restored(self, states, affected):
        actual = _states()
        for unit in affected:
            if (actual[unit] == "active") != (states[unit] == "active"):
                raise RuntimeError(f"{unit}: failed to restore service state; retry rollback")
            if states[unit] != "active":
                continue
            pid = runtime._main_pid(unit)
            if any(e.startswith(b"A3I_CALIBRATION=") for e in runtime._proc(pid, "environ").read_bytes().split(b"\0")):
                raise RuntimeError(f"{unit}: calibration override still effective")
            if unit == ROUTER:
                if _status(8080, "/health", pid).get("status") != "ok":
                    raise RuntimeError("router not healthy after rollback")
            elif _status(8088, "/a3i/status", pid).get("calibration") is not None:
                raise RuntimeError("model budget still active after rollback")


def command(args):
    if args.command == "profile":
        return profiles.generate(args.run)
    store = Store.local()
    if args.command == "revalidate":
        profile, _ = revalidate(store)
        return dict(outcome="valid", profile_sha256=records.digest(profile))
    if args.command == "apply":
        return change(store, Services(), profiles.load(args.profile), check=args.check)
    return change(store, Services(), check=args.check)


def uninstall(unit_dir):
    """The uninstaller has already stopped the units. Keep other people's drop-in edits."""
    store = Store(Store.local().state, unit_dir)
    with store.lock():
        record = store.current()
        if record:
            files = store.files(record["profile"])
            store.replace(files, store.undo(record, files))
            store.save(None)


if __name__ == "__main__":
    try:
        if len(sys.argv) == 3 and sys.argv[1] == "preset":
            sys.stdout.write(startup(Path(sys.argv[2]), sys.stdin.read()))
        elif len(sys.argv) == 3 and sys.argv[1] == "uninstall":
            uninstall(Path(sys.argv[2]))
        else:
            sys.exit("use calibrate.py for local profiles")
    except (OSError, ValueError, RuntimeError, KeyError, subprocess.SubprocessError) as error:
        sys.exit(f"a3i calibration: {error}")
