"""C4: one local profile, one durable undo record, no unit text supplied by a profile.

The only setting in a drop-in is the digest of the approved profile. Remove
that line, never reinstall a backup over a later edit. A pending transaction
is an instruction to roll back, not authority to finish an interrupted apply.
"""
import contextlib
import difflib
import fcntl
import json
import os
from pathlib import Path
import secrets
import select
import stat
import sys
import tempfile
import time

import calibration_profile as profiles
import calibration_records as records
from calibration_review import Stop

ROUTER = "a3i-llama.service"
GOVERNOR = "a3i-governor.service"
UNITS = (ROUTER, GOVERNOR)
ACTIVATION = "a3i.activation.v1"
HEADER = "[Service]\n"


def units(profile):
    return UNITS if "budget_us" in profile["delta"] else (ROUTER,)


def assignment(profile):
    return f"Environment=A3I_CALIBRATION={records.digest(profile)}\n"


def insert(text, line):
    text = text or ""
    if "A3I_CALIBRATION=" in text:
        raise ValueError("conflicting calibration assignment; preserve the existing override")
    return HEADER + line + text


def remove(text, prior, line):
    if text is None or "A3I_CALIBRATION=" not in text:
        return text  # not written yet, or already removed
    if text.count("A3I_CALIBRATION=") != 1 or line not in text.splitlines(keepends=True):
        raise ValueError("calibration assignment edited; refusing to overwrite it")
    if text == insert(prior, line):
        return prior
    # Someone added to the same file. Keep the section if their directives need it.
    changed = text.replace(line, "", 1)
    if text.startswith(HEADER + line):
        rest = changed[len(HEADER):]
        first = next((s for s in map(str.strip, rest.splitlines()) if s and not s.startswith(("#", ";"))), "")
        if not first or first.startswith("["):
            return rest
    return changed


def _mode(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
        raise ValueError(f"{path}: expected a regular file owned by this user")
    return stat.S_IMODE(info.st_mode)


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write(path, text):
    mode = _mode(path)
    if text is None:
        if mode is None:
            return
        path.unlink()
    else:
        if not path.parent.exists():
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            _sync(path.parent.parent)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            try:
                tmp.write(text.encode())
                tmp.flush()
                if mode is not None:
                    os.fchmod(tmp.fileno(), mode)
                os.fsync(tmp.fileno())
                os.replace(tmp.name, path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
    _sync(path.parent)


class Store:
    def __init__(self, state, unit_dir):
        self.state = state
        self.journal = state / "activation.json"
        self.unit_dir = unit_dir

    @classmethod
    def local(cls):
        home = Path.home()
        state = Path(os.environ.get("XDG_STATE_HOME") or home / ".local/state") / "a3i/calibration"
        units = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "systemd/user"
        root = Path(__file__).resolve().parents[1]
        if any(not path.is_absolute() or path.resolve().is_relative_to(root) for path in (state, units)):
            raise ValueError("need absolute XDG state and config paths outside the checkout")
        return cls(state, units)

    def path(self, unit):
        path = self.unit_dir / (unit + ".d") / "a3i-calibration.conf"
        if path.parent.is_symlink():
            raise ValueError(f"{path.parent}: refusing a linked drop-in directory")
        return path

    def read(self, unit):
        path = self.path(unit)
        return None if _mode(path) is None else path.read_bytes().decode()

    def files(self, profile):
        return {unit: self.read(unit) for unit in units(profile)}

    def current(self):
        if not self.state.exists():
            return None
        info = self.state.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError(f"{self.state}: need a private directory owned by this user")
        if _mode(self.journal) is None:
            return None
        data = profiles.load(self.journal)
        if (not isinstance(data, dict) or data.get("schema") != ACTIVATION or
                data.get("unit_dir") != str(self.unit_dir) or
                data.get("phase") not in ("applying", "active", "restoring") or
                not isinstance(data.get("profile"), dict) or not isinstance(data["profile"].get("delta"), dict) or
                not isinstance(data.get("before"), dict) or set(data["before"]) != set(units(data["profile"])) or
                not all(t is None or isinstance(t, str) for t in data["before"].values()) or
                not isinstance(data.get("services"), dict) or set(data["services"]) != set(UNITS) or
                not all(s in ("active", "inactive") for s in data["services"].values())):
            raise ValueError("invalid calibration recovery record")
        return data

    @contextlib.contextmanager
    def lock(self):
        if not self.state.exists():
            self.state.mkdir(parents=True, mode=0o700, exist_ok=True)
            _sync(self.state.parent)
        fd = os.open(self.state, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(fd)

    def enabled(self, record):
        if record is None or record["phase"] == "restoring":
            raise ValueError("no active calibration")
        if record["phase"] == "applying":
            # During the first restart only the controller holding the transaction
            # lock may be activating the complete set of drop-ins.
            try:
                with self.lock():
                    raise ValueError("interrupted activation; use rollback")
            except BlockingIOError:
                pass
        line = assignment(record["profile"])
        for text in self.files(record["profile"]).values():
            if not text or line not in text.splitlines(keepends=True) or text.count("A3I_CALIBRATION=") != 1:
                raise ValueError("missing or conflicting calibration override; use rollback")

    def save(self, record):
        _write(self.journal, None if record is None else json.dumps(record, indent=1, allow_nan=False) + "\n")

    def replace(self, before, after):
        for unit, text in after.items():
            if self.read(unit) != before[unit]:
                raise ValueError(f"{unit}: drop-in changed during calibration")
            if text != before[unit]:
                _write(self.path(unit), text)

    def undo(self, record, files):
        line = assignment(record["profile"])
        return {unit: remove(text, record["before"][unit], line) for unit, text in files.items()}


def approve(review):
    print(json.dumps(review, indent=2, sort_keys=True), file=sys.stderr, flush=True)
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Stop("approval_required", "use the owner's terminal; --check only previews")
    token = f"{review['action'].upper()} {records.digest(review)} {secrets.token_hex(4)}"
    print("To approve this change and the listed restarts, type exactly:\n" + token, file=sys.stderr, flush=True)
    deadline = time.monotonic() + 300
    if not select.select([sys.stdin], [], [], 300)[0]:
        raise Stop("stale_approval")
    if sys.stdin.readline().strip() != token:
        raise Stop("approval_declined")
    if time.monotonic() > deadline:
        raise Stop("stale_approval")


def _restore(store, host, record):
    store.save(dict(record, phase="restoring"))
    files = store.files(record["profile"])
    store.replace(files, store.undo(record, files))
    host.restart(record["services"], units(record["profile"]))
    host.restored(record["services"], units(record["profile"]))
    store.save(None)


def change(store, host, profile=..., *, check=False, confirm=approve):
    """Apply one qualified profile, or roll back without needing the old evidence or software."""
    previous = store.current()
    applying = profile is not ...  # an explicit JSON null must not turn apply into rollback
    if applying:
        profiles.validate(profile)
        if previous:
            if previous["phase"] != "active" or records.digest(previous["profile"]) != records.digest(profile):
                raise ValueError("calibration already installed or interrupted; use rollback first")
            store.enabled(previous)
            host.verify(profile, applied=True)
            return dict(outcome="already_applied", restart=[])
        host.verify(profile, applied=False)
    elif not previous:
        return dict(outcome="already_rolled_back", restart=[])
    else:
        profile = previous["profile"]

    files = store.files(profile)
    observed, cursor = host.snapshot()
    if applying:
        if any(s != "active" for s in observed.values()):
            raise ValueError("apply needs both units running and idle")
        target = {unit: insert(text, assignment(profile)) for unit, text in files.items()}
        record = dict(schema=ACTIVATION, phase="applying", profile=profile, unit_dir=str(store.unit_dir),
                      before=files, services=observed)
    else:
        target = store.undo(previous, files)
        # Do not resurrect a unit the user stopped after a successful application.
        record = dict(previous, services=observed) if previous["phase"] == "active" else previous
    diff = []
    for unit, text in target.items():
        name = str(store.path(unit))
        diff.extend(difflib.unified_diff((files[unit] or "").splitlines(), (text or "").splitlines(),
                                         name if files[unit] is not None else "/dev/null",
                                         name if text is not None else "/dev/null", n=0, lineterm=""))
    restart = [u for u in target if record["services"][u] == "active"]
    review = dict(action="apply" if applying else "rollback", profile=profile, diff=diff, services=observed,
                  restart=restart, recovery=str(store.journal), prior_phase=previous["phase"] if previous else None)
    if applying:
        review["scope"] = ("Matching completions only; idle pacing stays unchanged." if "budget_us" in profile["delta"]
                           else "All requests to this model, not just the measured prompt.")
        if "context" in profile["delta"]:
            review["scope"] += " Reduces available context to 32,768 tokens."
    if check:
        return dict(review, outcome="preview")
    confirm(review)
    with store.lock():
        if records.digest(store.current()) != records.digest(previous) or store.files(profile) != files:
            raise Stop("stale_approval", "profile or unit files changed")
        if applying:
            host.verify(profile, applied=False)
        if host.snapshot() != (observed, cursor):
            raise Stop("stale_approval", "installation changed or received work")
        if not applying:
            _restore(store, host, record)
            return dict(outcome="rolled_back", restart=restart)
        store.save(record)
        committed = False
        try:
            store.replace(files, target)
            store.enabled(record)
            host.restart(observed, units(profile))
            host.verify(profile, applied=True)
            store.enabled(record)
            store.save(dict(record, phase="active"))
            committed = True
        finally:
            if not committed:
                _restore(store, host, record)
        return dict(outcome="applied", profile_sha256=records.digest(profile), restart=restart)
