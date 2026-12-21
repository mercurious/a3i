"""Live C3 entry, imported only by calibrate.py run [--model M] [--change C] [--label L].

Discovers the machine, plans, and starts at once in a fresh output directory.
Never restart a failed arm. The installed services are passive witnesses only.
"""
import contextlib
import fcntl
import json
import hashlib
from itertools import groupby
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time

import calibration_console
import calibration_discover as discovery
from calibration_guard import Guard, Kernel, available_mib
import calibration_log as journal
import calibration_plan as planning
import calibration_records as records
from calibration_review import Review, Stop
import progress


@contextlib.contextmanager
def destination(label):
    if not journal.LABEL.fullmatch(label):
        raise ValueError("need a fresh calibration label (letters, digits, - or _)")
    root = Path(__file__).resolve().parent / "results/calibration"
    root.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = root / label
        path.mkdir(mode=0o700)  # Exclusive even if the last run crashed before saving a result.
        yield path
    finally:
        os.close(fd)


def identity(machine, plan):
    """The approved calibration is an input, never a request to recalibrate."""
    current = discovery.discover(machine["inputs"]["cpu_probe"]["loops_2ms"])
    if (records.digest(current["compatibility"]) != plan["compatibility_sha256"] or
            current["inputs"] != machine["inputs"]):
        raise Stop("identity_changed", "hardware, software, display or probe input changed; discover and plan again")
    if available_mib() < plan["memory"]["required_available_mib"]:
        raise Stop("reserve_breached", "insufficient MemAvailable before load")


def observe(kernel):
    import calibration_runtime as runtime
    try:
        cursor = runtime.idle()
    except (RuntimeError, OSError) as exc:
        raise Stop("installation_busy", str(exc)) from exc
    return dict(boot=kernel.read(), cursor=records.digest(cursor), idle=True,
                available_mib=available_mib(), power=discovery.power_source())


def groups(plan):
    """Same server for pacing changes; a separate cold worker for a changed preset."""
    import bench
    configs = planning.configurations(plan)

    def key(step):
        cfg = configs[step["arm"] or "baseline"]
        return bench.server_key(dict(cfg["placement"], c=cfg["context"], budget=cfg["budget_us"]))

    for _, steps in groupby(plan["run_order"], key):
        yield configs, steps


def execute(machine, plan, private, output, guard):
    import bench
    import calibration_measure as measure
    import calibration_runtime as runtime
    import parity
    import run

    work = plan["workload"]
    # Parity installs the Max's corpus, refresh and output at import time.
    run.RES = output
    run.HZ = work["probe_hz"]
    run.QUANTUM_LOOPS = work["cpu_probe"]["loops_2ms"]
    runtime.check_environment()
    runtime.ports_free()
    runtime.installed(plan)
    identity(machine, plan)
    corpus = parity.CORPUS.read_bytes()
    corpus_hash = hashlib.sha256(corpus).hexdigest()
    if corpus_hash != work["corpus"]["sha256"]:
        raise Stop("identity_changed", "public corpus differs from plan")
    body = {k: work[k] for k in ("temperature", "seed", "return_tokens", "stream", "ignore_eos", "cache_prompt")}
    body.update(model=bench.router_name(work["model"]), prompt=corpus.decode()[:work["prompt_chars"]])
    progress.note("Verifying public weights and staging private binaries. No installed requests.")
    bundle = runtime.prepare(machine, plan, private, output, guard)
    guard.log.emit("ready", model_hashes=bundle.model_hashes, corpus_sha256=corpus_hash,
                   compatibility_sha256=plan["compatibility_sha256"], runtime_sha256=plan["runtime_sha256"])
    serial = 0
    with measure.instruments(plan, private, output, guard):
        for group, (configs, steps) in enumerate(groups(plan)):
            identity(machine, plan)
            runtime.installed(plan)
            free = guard.barrier()["available_mib"]
            if free < plan["memory"]["required_available_mib"]:
                raise Stop("reserve_breached", "headroom changed before load")
            config = configs["baseline" if group == 0 else "candidate"]
            progress.note(f"Loading {work['model']} privately. Keep both frame windows and this dashboard visible.")
            with bundle.server(config, group, guard) as worker:
                guard.log.emit("worker", headroom_mib=free, libraries=worker["libraries"],
                               worker={k: v for k, v in worker.items() if k not in ("routes", "libraries")})
                for name, block in groupby(steps, lambda s: s["desktop"]):
                    serial += 1
                    guard.barrier()
                    with measure.desktop(name, work, private, output, serial, guard) as view:
                        for step in block:
                            guard.barrier()
                            arm = step["arm"] or "baseline"
                            route = step["route"]
                            progress.note(f"{name} · {step['arm'] or 'shared'} · {route} · round {step['round']}")
                            body["n_predict"] = step.get("generate", work["generate"])
                            guard.step = step
                            with bundle.route(configs[arm], route, guard) as port:
                                row = measure.sample(view, worker["pid"], port, body, guard)
                            row["route_proof"] = worker["routes"][-1]
                            guard.log.emit("reading", row=row)
                            progress.step()
                            guard.barrier()
    guard.log.emit("drained")


def supervise(machine, plan, output, log, kernel):
    import gate1
    with tempfile.TemporaryDirectory(prefix="a3i-c3-", dir=os.environ["XDG_RUNTIME_DIR"]) as temp:
        private = Path(temp)
        gate1.CTL = private / "pace"
        with gate1.CTL.open("x+b") as pace:
            pace.truncate(struct.calcsize(gate1.CTL_FORMAT))
            guard = Guard(log, pace.fileno(), lambda: observe(kernel))
            with guard.supervise():
                execute(machine, plan, private, output, guard)


def teardown(kernel, log):
    """A stop skips Guard's post-teardown watch, and its servers go down after the last
    reading: watch once more, as on completion. Killing work in flight can halt the GPU."""
    try:
        time.sleep(log.review.plan["screen"]["teardown_watch_s"])
        log.emit("teardown", boot=kernel.read())
    except (Stop, OSError, ValueError, subprocess.SubprocessError, KeyboardInterrupt) as exc:
        print(f"teardown reading lost ({type(exc).__name__}: {exc}); safety after the stop is unknown",
              file=sys.stderr, flush=True)


def quantum_loops():
    """This machine's `cpuprobe calib 2`, from a private build of the probe (a few ms)."""
    lab = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="a3i-calib-") as temp:
        probe = Path(temp) / "cpuprobe"
        subprocess.run(["gcc", "-O2", "-o", probe, lab / "cpuprobe.c"], check=True)
        return int(subprocess.run([probe, "calib", "2"], check=True, capture_output=True, text=True).stdout)


def run_comparison(model, change, label=None):
    machine = records.machine(json.loads(json.dumps(discovery.discover(quantum_loops()))))
    plan = json.loads(json.dumps(planning.plan(machine, model, change)))  # as saved and replayed
    if plan["blockers"]:
        raise RuntimeError("plan blocked: " + "; ".join(f"{k}: {v}" for k, v in plan["blockers"].items()))
    label = label or f"{model}-{change}-{time.strftime('%Y%m%d-%H%M%S')}"
    review = Review(machine, plan)
    if progress.watched() is not None:
        raise Stop("installation_busy", "lab work already in flight")
    os.umask(0o077)
    with destination(label) as output, contextlib.redirect_stdout(sys.stderr):
        journal.save(output, "machine.json", machine)
        journal.save(output, "plan.json", plan)
        (candidate,), limits = plan["candidates"], plan["limits"]
        delta = ", ".join(f"{k} {plan['baseline'][k]} -> {v}" for k, v in candidate["delta"].items())
        print(f"Plan: {output / 'plan.json'} (SHA-256 {review.sha})\n"
              f"Compare: {delta} on {', '.join(f['name'] for f in plan['workload']['files'])}\n"
              f"Limits: {limits['max_requests']} requests, {limits['max_model_loads']} model load(s), "
              f"{limits['max_elapsed_s'] // 60} min\n"
              "Includes direct unpaced work which can stall the desktop. "
              "No automatic retries, application or installation changes.", file=sys.stderr, flush=True)
        with calibration_console.dashboard(plan, output):
            with (output / "observations.jsonl").open("x") as stream:
                log = journal.Journal(stream, review)
                log.emit("start", plan_sha256=review.sha)
                kernel = Kernel(log.start)
                try:
                    supervise(machine, plan, output, log, kernel)
                    log.emit("complete", completed_at=int(time.time()))
                except (Exception, KeyboardInterrupt, SystemExit) as exc:
                    # Terminal boundary: journal the first cause, never continue to another arm.
                    error = review.failure or exc
                    if not isinstance(error, Stop):
                        code = "cancellation" if isinstance(error, KeyboardInterrupt) else "runtime_error"
                        if isinstance(error, (TimeoutError, subprocess.TimeoutExpired)):
                            code = "timeout"
                        error = Stop(code, f"{type(error).__name__}: {error}")
                    with contextlib.suppress(Stop):
                        log.emit("stop", reason=error.code, detail=error.detail)
                    teardown(kernel, log)
            result = journal.replay(output)
            journal.save(output, "result.json", result)
            after = result["teardown"] and result["teardown"]["new_faults"]
            after = f"; since the start: {', '.join(after)}" if after else ""
            progress.note(f"{result['outcome']} · {result['reason'] or 'local candidate only'}{after}")
            print(f"\n{result['outcome']}: {result['reason'] or 'local candidate only'}"
                  f"{' (' + result['detail'] + ')' if result.get('detail') else ''}{after}\n"
                  f"Replay: python3 -B lab/calibrate.py replay {output}", file=sys.stderr, flush=True)
            return result
