"""C3 admission and private Gate 2 routes; C4 also checks the installed configuration.

The installation is evidence, never a target for a load, unload or completion.
Require its effective policy and the private worker to agree with the plan.
Any lost process, listener, control pattern or request observation ends the run.
"""
import contextlib
import hashlib
import http.client
import json
import os
from pathlib import Path
import select
import signal
import socket
import stat
import struct
import subprocess
import time

import activity
import calibration_bundle as bundle
import lab_config

HOST = "127.0.0.1"
ROUTER, PAGE, GOVERNOR = 18733, 18734, 18735
MODELS = "/v1/models?autoload=false"
REQUESTS = "/a3i/requests?since=18446744073709551615"
OVERRIDES = ("BENCH_", "GGML_", "LLAMA_", "HK_", "VK_", "LD_", "A3I_", "MESA_", "OMP_", "GOMP_", "KMP_")
PLACEMENT = {"ngl": "--n-gpu-layers", "b": "--batch-size", "ub": "--ubatch-size",
             "t": "--threads", "tb": "--threads-batch"}
ZERO = (0, 0, 0)
OPT_INS = ("A3I_DENSE_SHORT", "A3I_MTP", "A3I_QWEN4_SHORT", "A3I_SLOT_BRANCH")


def check_environment():
    # OMP_BASH_SESSION is the agent shell's marker, not an OpenMP knob; the skill is run from that shell.
    keys = sorted(k for k in os.environ if k.startswith(OVERRIDES) and k != "OMP_BASH_SESSION")
    if keys:
        raise RuntimeError("unset inherited overrides: " + ", ".join(keys))


def _free(port):
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind((HOST, port))
        sock.listen()


def ports_free():
    for port in (ROUTER, PAGE, GOVERNOR):
        _free(port)


def _listening(port, pid):
    """A successful bind probe is not a reservation. Check the actual listener."""
    address = f"0100007F:{port:04X}"
    with open("/proc/net/tcp") as f:
        sockets = [fields[9] for line in f if (fields := line.split())[1] == address and fields[3] == "0A"]
    if not sockets:
        return False
    if len(sockets) == 1:
        for fd in Path(f"/proc/{pid}/fd").iterdir():
            try:
                if os.readlink(fd) == f"socket:[{sockets[0]}]":
                    return True
            except FileNotFoundError:  # unrelated descriptor closed during enumeration
                continue
    raise RuntimeError(f"listener on {port} does not belong exclusively to pid {pid}")


def _owner(port, pid):
    if not _listening(port, pid):
        raise RuntimeError(f"lost listener on {port}")


# One CLI, one route and at most one admitted completion on that route.
_endpoint = None


def check_connection(port, sock):
    """Called after connect and before admission by the gate2.complete hook."""
    global _endpoint
    if not _endpoint or _endpoint[0] != port or sock.getpeername() != (HOST, port):
        raise RuntimeError("unexpected or repeated calibration connection")
    _owner(*_endpoint)
    _endpoint = None


class _Socket(socket.socket):
    # http.client's timeout alone is per read. Bound the entire observation,
    # even if a peer trickles a reply while a guard poll is in progress.
    def limit(self):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("calibration observation expired")
        self.settimeout(left)

    def recv_into(self, *args):
        self.limit()
        return super().recv_into(*args)


def _http(port, path, *, pid=None, deadline=None, load=None, guard=None):
    with _Socket() as sock, contextlib.closing(http.client.HTTPConnection(HOST, port)) as conn:
        sock.deadline = deadline if deadline is not None else time.monotonic() + 2
        sock.limit()
        sock.connect((HOST, port))
        conn.sock = sock
        if pid is not None:
            _owner(port, pid)
        if load is not None:
            if port != ROUTER or pid is None or path != "/models/load?autoload=false":
                raise RuntimeError("load requires the private router")
            guard.check()
            conn.request("POST", path, json.dumps({"model": load}), {"Content-Type": "application/json"})
        else:
            conn.request("GET", path)
        with conn.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"{port}{path}: HTTP {response.status}")
            raw = response.read((4 << 20) + 1)
            if len(raw) > 4 << 20:
                raise RuntimeError(f"{port}{path}: oversized observation")
            return json.loads(raw)


def _idle(requests, models):
    instance, last = requests.get("instance"), requests.get("last")
    if type(instance) is not int or instance <= 0 or type(last) is not int or last < 0:
        raise RuntimeError("installed governor history unavailable")
    if requests.get("active") != [] or not isinstance(models.get("data"), list) or any(
            m["status"]["value"] != "unloaded" for m in models["data"]):
        raise RuntimeError("installed request active or installed models not all unloaded")
    return instance, last


def idle():
    # Do NOT forward the model query through :8088. The governor rewrites
    # the installed control file on every forwarded request, even a GET.
    deadline = time.monotonic() + 1.5
    return _idle(_http(8088, REQUESTS, deadline=deadline), _http(8080, MODELS, deadline=deadline))


def _model(plan):
    import bench
    w = plan["workload"]
    key = w["model"]
    if key not in lab_config.PARITY_FILES:
        raise RuntimeError("unsupported calibration model")
    pins = lab_config.PARITY_FILES[key]
    if w["files"] != [dict(name=n, bytes=b, sha256=h) for n, b, h in pins]:
        raise RuntimeError("workload differs from the public parity pins")
    return bench.router_name(key), pins


def _router_args(root, base, models, preset, slots, port):
    # The installed preset sets context per worker. C3's single-model private router uses -c.
    context = ["-c", str(base["context"])] if port == ROUTER else []
    return [str(root / bundle.SERVER), "--models-dir", str(models), "--models-preset", str(preset),
            "--models-max", "1", *context, "--parallel", "1", "--flash-attn", "on",
            "--fit", "off", "--slot-save-path", str(slots), "--host", HOST, "--port", str(port)]


def _router_env(root, base, ctl, events):
    import bench
    env = dict(bench.LOW, LD_LIBRARY_PATH=str(root / bundle.BIN), A3I_EVENTS=str(events),
               GGML_VK_PACE_CTL=str(ctl), GGML_VK_PACE_BUDGET_US=str(base["budget_us"]),
               GGML_VK_PACE_HEAVY_GRAPHS="1", GGML_OP_OFFLOAD_MIN_BATCH=str(base["offload_min_batch"]),
               A3I_CTX=str(base["context"]), A3I_LAZY=str(int(bool(base.get("lazy")))),
               A3I_HYBRID_MIN_GB="12", A3I_DENSE_SHORT="1",
               A3I_MTP="1", A3I_QWEN4_SHORT="0", A3I_SLOT_BRANCH="1")
    if base.get("lazy"):    # install.sh sets both under 12 GiB (DOSSIER.md 4.195)
        env["LLAMA_ARG_CACHE_RAM"] = "3072"
    if base["requested_hk_sysmem_mib"] is not None:
        env["HK_SYSMEM"] = str(base["requested_hk_sysmem_mib"] * (1 << 20))
    return env


def _worker_args(args, root, config, name, model, slots, *, private=False):
    # status.args is the router's *merged* preset, even while unloaded. Do
    # not trust a generated INI that might have changed after service start.
    if not args or args[0] != str(root / bundle.SERVER) or len(args) % 2 != 1:
        raise RuntimeError("unrecognized effective worker command")
    flags = dict(zip(args[1::2], args[2::2]))
    port = flags.pop("--port", "")
    expected = {"--model": str(model), "--alias": name, "--slot-save-path": str(slots), "--host": HOST,
                "--parallel": "1", "--fit": "off", "--flash-attn": "on", "--log-colors": "off",
                "--ctx-size": str(config["context"]), **{PLACEMENT[k]: str(v) for k, v in config["placement"].items()}}
    if config.get("lazy"):  # a plan from before 12-21 has no such key: the tables were loaded whole
        expected["--lazy-mode"] = "on"
    if private:
        expected["--log-verbosity"] = "4"  # ggml's LOW queue marker is LOG_LEVEL_TRACE.
    if not port.isdecimal() or len(args) != 3 + 2 * len(expected) or flags != expected:
        raise RuntimeError("effective model path, placement or worker settings differ from plan")
    return int(port)


def _proc(pid, name):
    return Path(f"/proc/{pid}/{name}")


def _check_process(pid, args, env):
    if _proc(pid, "exe").readlink() != Path(args[0]) or not _proc(pid, "exe").samefile(args[0]):
        raise RuntimeError(f"unexpected executable for pid {pid}")
    actual = os.fsdecode(_proc(pid, "cmdline").read_bytes()).rstrip("\0").split("\0")
    entries = os.fsdecode(_proc(pid, "environ").read_bytes()).split("\0")
    overrides = sorted(e for e in entries if e.startswith(OVERRIDES))
    if actual != args or overrides != sorted(f"{k}={v}" for k, v in env.items()):
        raise RuntimeError(f"unexpected service arguments or environment for pid {pid}")


def _libraries(pid, root, ctl, weights=()):
    """Require the actual mapped inodes, not fresh files at the old paths.

    By inode alone: on btrfs, maps carries the filesystem's device and stat
    the subvolume's, so the two never agree. A replaced file has a new inode.
    """
    result = {}
    control = False
    for line in _proc(pid, "maps").read_text().splitlines():
        fields = line.split(maxsplit=5)
        if len(fields) != 6:
            continue
        _, mode, _, _, inode, path = fields
        name = os.path.basename(path)
        if name.endswith(".gguf"):
            if int(inode) not in weights:
                raise RuntimeError("unverified model mapping")
            continue
        if path == str(ctl):
            control = mode == "rw-s"
        elif "x" not in mode or not name.startswith(("llama-server", "libllama", "libggml", "libmtmd",
                                                      "libvulkan_asahi", "libomp", "libgomp")):
            continue
        elif not name.startswith(("libvulkan_asahi", "libomp", "libgomp")) and Path(path).parent != root / bundle.BIN:
            raise RuntimeError(f"server library outside the expected runtime: {name}")
        info = os.stat(path)
        if info.st_ino != int(inode):
            raise RuntimeError(f"stale server mapping: {name}")
        if path != str(ctl):
            if name in result:
                raise RuntimeError(f"ambiguous mapping: {name}")
            result[name] = bundle.sha256(Path(path))
    required = ("llama-server", "libggml-cpu", "libggml-base", "libggml-vulkan.so", "libllama.so", "libvulkan_asahi.so")
    if not control or not all(any(name.startswith(prefix) for name in result) for prefix in required):
        raise RuntimeError("missing pacing control, backend, driver or server mapping")
    return result


def _main_pid(unit):
    pid = int(subprocess.check_output(["/usr/bin/systemctl", "--user", "show", "-p", "MainPID", "--value", unit],
                                      stdin=subprocess.DEVNULL, timeout=2))
    if pid <= 0:
        raise RuntimeError(f"{unit} not running")
    return pid


def _children(pid):
    # The router spawns from a request thread, not necessarily its leader.
    out = set()
    for task in _proc(pid, "task").iterdir():
        try:
            out.update(map(int, (task / "children").read_text().split()))
        except FileNotFoundError:
            continue  # a short-lived HTTP thread ended during enumeration
    return out


def installed(plan, *, calibration=None):
    """Require the shipped policy, or C4's exact candidate on the selected unloaded worker."""
    import calibration_plan
    import parity
    base = plan["baseline"]
    worker = calibration_plan.configurations(plan)["candidate"] if calibration else base
    name, pins = _model(plan)
    root = bundle.ROOT
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    slots = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "a3i/slots"
    ctl, events = runtime / "a3i-pace", runtime / "a3i-events"
    router, governor = _main_pid("a3i-llama"), _main_pid("a3i-governor")
    args = _router_args(root, base, parity.MODELS_DIR, runtime / "a3i-models.ini", slots, 8080)
    env = _router_env(root, base, ctl, events)
    # Per-model opt-ins (README "Configure") are the owner's: take the installed 0 or 1.
    installed_env = dict(e.split("=", 1) for e in
                         os.fsdecode(_proc(router, "environ").read_bytes()).split("\0") if "=" in e)
    for key in OPT_INS:
        if installed_env.get(key) in ("0", "1"):
            env[key] = installed_env[key]
    if calibration:
        env["A3I_CALIBRATION"] = calibration
    _check_process(router, args, env)
    # The unit relies on the governor's built-in active/idle defaults. No
    # extra flags, including idle or upstream overrides, are admissible.
    if (base["budget_us"], base["gap_us"], base["idle_s"], base["idle_budget_us"], base["queue"],
            base["heavy_graphs"]) != (lab_config.ACTIVE_BUDGET_US, 0, 10, 16000, "LOW", True):
        raise RuntimeError("plan differs from shipped governor settings")
    gb = os.fsdecode(_proc(governor, "cmdline").read_bytes()).rstrip("\0").split("\0")[-1]
    if not gb.isdecimal():
        raise RuntimeError("unexpected installed slot policy")
    governor_env = dict(A3I_EVENTS=str(events), A3I_SLOT_CACHE_GB=gb)
    if worker["budget_us"] != base["budget_us"]:
        governor_env["A3I_CALIBRATION"] = calibration
    _check_process(governor, [str(root / bundle.GOVERNOR), "--ctl", str(ctl), "--slot-dir", str(slots),
                              "--slot-cache-gb", gb], governor_env)
    rows = _http(8080, MODELS, pid=router)
    _idle(_http(8088, REQUESTS, pid=governor), rows)
    matches = [m["status"]["args"] for m in rows["data"] if m["id"] == name]
    if len(matches) != 1 or _children(router):
        raise RuntimeError("installed model unavailable or installed worker still present")
    _worker_args(matches[0], root, worker, name, parity.MODELS_DIR / pins[0][0], slots)
    return router, governor, _libraries(router, root, ctl)


def _stamp(path):
    s = path.stat()
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def _weights(pins, guard):
    import parity
    # parity.check_files exits the interpreter and cannot stop mid-shard.
    # Use the same pins, retaining inode evidence for the private links.
    hashes, stamps = {}, {}
    buf = memoryview(bytearray(4 << 20))
    for name, size, expected in pins:
        path = parity.MODELS_DIR / name
        stamp = _stamp(path)
        if stamp[2] != size or not path.is_file():
            raise RuntimeError(f"wrong parity file size: {name}")
        digest = hashlib.sha256()
        with path.open("rb", buffering=0) as f:
            while n := f.readinto(buf):
                guard.check()
                digest.update(buf[:n])
        if digest.hexdigest() != expected or _stamp(path) != stamp:
            raise RuntimeError(f"parity file changed or failed verification: {name}")
        hashes[name], stamps[name] = expected, stamp
    return hashes, stamps


def prepare(machine, plan, private, output, guard):
    check_environment()
    guard.check()
    import gate1
    for directory in (private, output):
        s = directory.lstat()
        if not directory.is_absolute() or not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
            raise RuntimeError("calibration needs private owned directories")
    s = gate1.CTL.lstat()
    if (gate1.CTL != private / "pace" or not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or s.st_nlink != 1
            or s.st_mode & 0o077 or s.st_size != struct.calcsize(gate1.CTL_FORMAT) or gate1.CTL.read_bytes() != bytes(s.st_size)):
        raise RuntimeError("expected the fresh private pacing control")
    name, pins = _model(plan)
    c = machine["compatibility"]
    root = private / "runtime"
    files = bundle.stage(root, c["software"]["runtime_sha256"], guard)
    backend = (root / bundle.BIN / "libggml-vulkan.so").resolve(strict=True)
    if files[str(backend.relative_to(root))] != c["software"]["backend_sha256"]:
        raise RuntimeError("backend differs from discovery")
    hashes, stamps = _weights(pins, guard)
    return _Bundle(plan, name, root, output, files, hashes, stamps, c["driver"]["icd_sha256"])


def _alive(fd):
    if select.select([fd], [], [], 0)[0]:
        raise RuntimeError("required calibration or installed process exited unexpectedly")


@contextlib.contextmanager
def _watch(pid, guard):
    fd = os.pidfd_open(pid)
    try:
        with guard.watch(lambda: _alive(fd)):
            _alive(fd)
            yield
            _alive(fd)
    finally:
        os.close(fd)


@contextlib.contextmanager
def _service(args, env, log, port, guard):
    import gate1
    _free(port)
    guard.check()
    with log.open("x") as out:
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                start_new_session=True, env=env, cwd=env["HOME"])
    # Do not poll/reap the session leader until its whole group is stopped:
    # even unexpected early exit must not leave a worker or recycle the PGID.
    def stop():
        try:
            gate1.pace_set(*ZERO)
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGTERM)

    try:
        with guard.interrupt(stop), _watch(proc.pid, guard):
            until = time.monotonic() + 30
            while not _listening(port, proc.pid):
                guard.check()
                if time.monotonic() >= until:
                    raise RuntimeError(f"private service did not bind {port}")
                time.sleep(.05)
            _check_process(proc.pid, args, {k: v for k, v in env.items() if k.startswith(OVERRIDES)})
            yield proc.pid
    finally:
        try:
            stop()
            fd = os.pidfd_open(proc.pid)
            try:
                if not select.select([fd], [], [], 5)[0]:
                    raise RuntimeError(f"private service on {port} did not stop cleanly")
            finally:
                os.close(fd)
        finally:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)
            gate1.pace_set(*ZERO)


def _pattern(expected):
    import gate1
    if struct.unpack_from("<III", gate1.CTL.read_bytes()) != expected:
        raise RuntimeError("private control pattern differs from requested route")


class _Bundle:
    def __init__(self, plan, name, root, output, files, hashes, stamps, icd):
        self.plan, self.name, self.root, self.output = plan, name, root, output
        self.files, self.model_hashes, self.stamps, self.icd = files, hashes, stamps, icd
        self.turn = 0

    def _models(self):
        rows = _http(ROUTER, MODELS, pid=self.router)["data"]
        if len(rows) != 1 or rows[0]["id"] != self.name:
            raise RuntimeError("private router must offer exactly the verified model")
        return rows[0]["status"]

    def _check_files(self):
        import parity
        for name, stamp in self.stamps.items():
            if _stamp(self.models / name) != stamp or _stamp(parity.MODELS_DIR / name) != stamp:
                raise RuntimeError(f"model changed since verification: {name}")

    @contextlib.contextmanager
    def server(self, config, serial, guard):
        import gate1
        import parity
        import progress
        if type(serial) is not int:
            raise RuntimeError("invalid server serial")
        directory = self.root / f"server-{serial}"
        self.models, self.slots = directory / "models", directory / "slots"
        directory.mkdir(mode=0o700)
        self.models.mkdir()
        self.slots.mkdir()
        self.env = {"HOME": str(directory), "XDG_CACHE_HOME": str(directory / "cache"),
                    "XDG_RUNTIME_DIR": str(directory), "TMPDIR": str(directory), "A3I_EVENTS": str(directory / "events")}
        preset = directory / "models.ini"
        placement = config["placement"]
        if not placement.keys() <= PLACEMENT.keys() or any(type(v) is not int for v in placement.values()):
            raise RuntimeError("unsupported placement")
        preset.write_text("version = 1\n\n[*]\n" + "".join(f"{k} = {v}\n" for k, v in placement.items()))
        args = _router_args(self.root, config, self.models, preset, self.slots, ROUTER) + ["--no-models-autoload", "-lv", "4"]
        cfg = _router_env(self.root, config, gate1.CTL, self.env["A3I_EVENTS"])
        log = self.output / f"router-{serial}.log"
        progress.server(log)
        with contextlib.ExitStack() as stack:
            # Pin each verified inode through the worker lifetime, even if a
            # download or rename replaces its installed pathname during load.
            for name in self.stamps:
                f = stack.enter_context((parity.MODELS_DIR / name).open("rb"))
                dest = self.models / name
                dest.parent.mkdir(exist_ok=True)
                dest.symlink_to(f"/proc/{os.getpid()}/fd/{f.fileno()}")
            self._check_files()
            installed_router, installed_governor, installed_libs = installed(self.plan)
            stack.enter_context(_watch(installed_router, guard))
            stack.enter_context(_watch(installed_governor, guard))
            bundle.verify(self.root, self.files)
            self.router = stack.enter_context(_service(args, {**self.env, **cfg}, log, ROUTER, guard))
            stack.enter_context(activity.follow(log))
            self.server_config = config
            pending = self._models()
            first = self.models / next(iter(self.stamps))
            _worker_args(pending["args"], self.root, config, self.name, first, self.slots, private=True)
            if pending["value"] != "unloaded" or _children(self.router):
                raise RuntimeError("private router started a worker without admission")
            libraries = _libraries(self.router, self.root, gate1.CTL)
            if libraries != installed_libs or [v for k, v in libraries.items() if k.startswith("libvulkan_asahi")] != [self.icd]:
                raise RuntimeError("router libraries or ICD differ from installed discovery")
            stack.enter_context(guard.watch(self._check_files))
            if _children(installed_router):
                raise RuntimeError("installed router no longer idle")
            if guard.barrier()["available_mib"] < self.plan["memory"]["required_available_mib"]:
                raise RuntimeError("insufficient memory immediately before model load")
            start = time.monotonic()
            if _http(ROUTER, "/models/load?autoload=false", pid=self.router, load=self.name, guard=guard).get("success") is not True:
                raise RuntimeError("explicit private load failed")
            while (state := self._models())["value"] != "loaded":
                guard.check()
                if state["value"] != "loading" or time.monotonic() - start > 180:
                    raise RuntimeError("private worker failed to load")
                time.sleep(.2)
            elapsed = time.monotonic() - start
            pid, = _children(self.router)
            stack.enter_context(_watch(pid, guard))
            if os.getpgid(pid) != self.router:
                raise RuntimeError("worker not owned by private router group")
            port = _worker_args(state["args"], self.root, config, self.name, first, self.slots, private=True)
            _owner(port, pid)
            # The router hands on its environment, which ggml-cpu's init has
            # given KMP_BLOCKTIME=200 when unset (OpenMP builds).
            _check_process(pid, state["args"], dict(cfg, LLAMA_SERVER_ROUTER_PORT=str(ROUTER),
                                                    KMP_BLOCKTIME=cfg.get("KMP_BLOCKTIME", "200")))
            worker = _libraries(pid, self.root, gate1.CTL, {stamp[1] for stamp in self.stamps.values()})
            if worker != libraries:
                raise RuntimeError("worker and router libraries differ")
            with log.open(errors="replace") as f:
                if not any(f"[{port:5d}]" in line and "ggml_vulkan: queue global priority LOW" in line for line in f):
                    raise RuntimeError("missing LOW queue evidence from worker")
            _pattern((config["budget_us"], config["gap_us"], gate1.PACE_HEAVY_GRAPHS))
            guard.check()
            self.routes = []
            yield dict(pid=pid, libraries=worker, load_s=elapsed, router_log=log.name, queue="LOW", routes=self.routes)

    @contextlib.contextmanager
    def route(self, config, route, guard):
        import gate1
        import gate2
        global _endpoint
        if route not in ("warmup", "off", "paced", "governor") or any(
                config[k] != v for k, v in self.server_config.items() if k != "budget_us"):
            raise RuntimeError("route does not match this worker")
        self.turn += 1
        proxy = route in ("warmup", "governor")
        flags = gate1.PACE_HEAVY_GRAPHS if proxy else 0
        pattern = ZERO if route == "off" else (config["budget_us"], config["gap_us"], flags)
        # Every governor saves zero. Neither ordinary exit nor a late SIGTERM
        # restore can put pacing back on after a safety stop.
        gate1.pace_set(*ZERO)
        try:
            with contextlib.ExitStack() as stack:
                guard.check()
                if proxy:
                    args = [str(self.root / bundle.GOVERNOR), "--ctl", str(gate1.CTL), "--listen", f"{HOST}:{GOVERNOR}",
                            "--upstream", f"http://{HOST}:{ROUTER}", "--budget-us", str(pattern[0]), "--gap-us", str(pattern[1]),
                            "--idle-s", "0", "--idle-budget-us", str(config["idle_budget_us"]), "--slot-dir", str(self.slots),
                            "--slot-cache-gb", "0", "--no-texts"]
                    log = self.output / f"governor-{self.turn}.log"
                    pid = stack.enter_context(_service(args, self.env, log, GOVERNOR, guard))
                    port = GOVERNOR
                    status = _http(port, "/a3i/status", pid=pid)
                    if (status["budget_us"], status["gap_us"], status["idle_s"], status["slot_cache"]["limit_gb"]) != (*pattern[:2], 0, 0):
                        raise RuntimeError("unexpected private governor policy")
                else:
                    pid, port = self.router, ROUTER
                    gate1.pace_set(*pattern)
                _pattern(pattern)
                stack.enter_context(guard.watch(lambda: _pattern(pattern)))
                before = gate1.pace_read()
                _endpoint = port, pid
                guard.check()
                yield port
                guard.check()
                _pattern(pattern)
                counts = gate2.pace_counts(before)
                if (_endpoint or counts["light_graphs"] < 0
                        or (counts["submits"] <= 0 if pattern[0] else counts["submits"] != 0)):
                    raise RuntimeError("missing completion or unexpected paced submission count")
                proof = dict(route=route, port=port, pattern=list(pattern), governor_requests=0, **counts)
                if proxy:
                    history = _http(port, "/a3i/requests", pid=pid)
                    rows = history["requests"]
                    if (history["active"] != [] or history["last"] != 1 or len(rows) != 1 or rows[0]["request"] != 1
                            or rows[0]["path"] != "/completion" or rows[0]["model"] != self.name or not rows[0]["timings"]):
                        raise RuntimeError("private governor did not observe exactly the requested completion")
                    proof.update(governor_requests=len(rows), governor_instance=history["instance"], governor_log=log.name)
            self.routes.append(proof)
        finally:
            _endpoint = None
            gate1.pace_set(*ZERO)
