"""C4 exit checks in disposable state. No systemd, listening ports, GPU, model or live approval.

Exercise the real journal, drop-in writes, startup selection and health gates.
Supply service observations from data and terminate a child between durable writes.
"""
import configparser
import copy
import hashlib
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest

import calibration_install as install
import calibration_plan as planning
import calibration_profile as profiles
import calibration_records as records
from calibration_review import Stop
from calibration_transaction import GOVERNOR, ROUTER, UNITS, Store, change
from test_calibration_profile import recording
from test_calibration_run import scenario

NOW = 1800000000
PRESETS = Path(__file__).resolve().parents[1] / "systemd/a3i-presets"
DEFAULT = "version = 1\n\n[*]\nngl = -1\nc = 65536\n"


class Observations:
    """Replay service state at the transaction boundary, without running a service."""
    def __init__(self, store, runs):
        self.store, self.runs = store, runs
        self.now = NOW
        self.states = dict.fromkeys(UNITS, "active")
        self.restarts = []
        self.cursor = 0
        self.missing_rule = False
        self.ini = DEFAULT

    def snapshot(self):
        return self.states.copy(), self.cursor

    def verify(self, profile, *, applied):
        _, plan, _ = profiles.qualify(profile, self.runs, self.now)
        self.base = plan["baseline"]
        status = dict(self.base, pace=dict(budget_us=8000, gap_us=0, flags=2))
        if not self.missing_rule and self.ini.startswith("; a3i-calibration "):
            _, _, token, budget, model = self.ini.splitlines()[0].split()
            status["calibration"] = dict(profile_sha256=token, budget_us=int(budget.split("=")[1]), model=model)
        install.check_status(status, self.base, profile if applied else None)

    def restart(self, states, affected):
        self.restarts.extend(u for u in affected if states[u] == "active")
        record = self.store.current()
        if record["phase"] == "applying":
            self.store.enabled(record)
            self.ini = install.preset(DEFAULT, record["profile"], self.base)
        else:
            self.ini = DEFAULT

    def restored(self, states, affected):
        if self.states != states or any("A3I_CALIBRATION=" in (self.store.read(u) or "") for u in affected):
            raise RuntimeError("previous service configuration not restored")


class PowerCut(Store):
    def replace(self, before, after):
        super().replace(before, {ROUTER: after[ROUTER]})
        os.kill(os.getpid(), signal.SIGKILL)  # no finally, no voluntary lock release


class Transaction(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = tempfile.TemporaryDirectory()
        cls.addClassCleanup(root.cleanup)
        cls.runs = Path(root.name)
        run = cls.runs / "trial"
        run.mkdir()
        recording(run, completed_at=NOW)
        cls.profile = profiles.generate(run)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.store = Store(self.home / "private", self.home / "units")
        self.host = Observations(self.store, self.runs)
        self.reviews = []

    def apply(self, **kw):
        return change(self.store, self.host, self.profile, confirm=self.reviews.append, **kw)

    def rollback(self, **kw):
        return change(self.store, self.host, confirm=self.reviews.append, **kw)

    def test_preview_twice_each_way_and_later_edits(self):
        router, governor = map(self.store.path, UNITS)
        router.parent.mkdir(parents=True)
        original = b"[Service]\nNice=10\n"
        router.write_bytes(original)
        router.chmod(0o640)
        preview = self.apply(check=True)
        self.assertEqual(preview["restart"], list(UNITS))
        self.assertIn("+Environment=A3I_CALIBRATION=" + records.digest(self.profile), preview["diff"])
        self.assertFalse(self.store.state.exists() or self.reviews or self.host.restarts)
        self.assertFalse(governor.exists())
        self.assertEqual(router.read_bytes(), original)
        self.assertEqual(self.apply()["outcome"], "applied")
        self.assertEqual(self.apply()["outcome"], "already_applied")
        self.assertEqual(self.host.restarts, list(UNITS))
        self.assertEqual(len(self.reviews), 1)
        self.assertEqual(self.store.journal.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.store.current()["before"], {ROUTER: original.decode(), GOVERNOR: None})
        router.write_bytes(router.read_bytes().replace(b"Nice=10", b"Nice=12"))
        with governor.open("a") as f:
            f.write("Environment=KEEP=1\n")
        neighbor = router.with_name("override.conf")
        neighbor.write_text("[Service]\nNice=3\n")
        self.assertEqual(self.rollback(check=True)["outcome"], "preview")
        self.assertIn("A3I_CALIBRATION", router.read_text())
        self.assertEqual(self.rollback()["outcome"], "rolled_back")
        self.assertEqual(self.rollback()["outcome"], "already_rolled_back")
        self.assertEqual(router.read_bytes(), b"[Service]\nNice=12\n")
        self.assertEqual(router.stat().st_mode & 0o777, 0o640)
        self.assertEqual(governor.read_text(), "[Service]\nEnvironment=KEEP=1\n")
        self.assertEqual(neighbor.read_text(), "[Service]\nNice=3\n")
        self.assertFalse(self.store.journal.exists())
        self.assertEqual(self.host.restarts, list(UNITS) * 2)
        self.assertEqual(len(self.reviews), 2)

    def test_killed_between_writes_only_rollback_can_recover(self):
        pid = os.fork()
        if not pid:
            try:
                store = PowerCut(self.store.state, self.store.unit_dir)
                change(store, self.host, self.profile, confirm=self.reviews.append)
            finally:
                os._exit(1)
        _, status = os.waitpid(pid, 0)
        self.assertEqual(os.waitstatus_to_exitcode(status), -signal.SIGKILL)
        self.assertIsNotNone(self.store.read(ROUTER))
        self.assertIsNone(self.store.read(GOVERNOR))
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.store.enabled(self.store.current())
        with self.assertRaisesRegex(ValueError, "rollback"):
            self.apply()
        self.rollback()
        self.assertEqual(self.store.files(self.profile), dict.fromkeys(UNITS))
        self.assertIsNone(self.store.current())

    def test_failed_health_restores_bytes_absence_and_running_state(self):
        prior = self.store.path(ROUTER)
        prior.parent.mkdir(parents=True)
        prior.write_bytes(b"# retained, no final newline")
        self.host.missing_rule = True
        with self.assertRaisesRegex(RuntimeError, "model budget"):
            self.apply()
        self.assertEqual(prior.read_bytes(), b"# retained, no final newline")
        self.assertFalse(self.store.path(GOVERNOR).exists())
        self.assertIsNone(self.store.current())
        self.assertEqual(self.host.restarts, list(UNITS) * 2)
        self.assertEqual(self.host.ini, DEFAULT)

    def test_stale_result_and_work_during_approval_write_nothing(self):
        self.host.now += 31 * 86400
        with self.assertRaises((ValueError, Stop)):
            self.apply()
        self.assertFalse(self.reviews or self.store.state.exists())
        self.host.now = NOW

        def new_request(review):
            self.host.cursor += 1

        with self.assertRaisesRegex(Stop, "stale_approval"):
            change(self.store, self.host, self.profile, confirm=new_request)
        self.assertEqual(self.store.files(self.profile), dict.fromkeys(UNITS))
        self.assertIsNone(self.store.current())
        self.assertFalse(self.host.restarts)

    def test_rollback_works_after_expiry_without_starting_stopped_units(self):
        self.apply()
        self.host.states = dict.fromkeys(UNITS, "inactive")
        self.host.now += 31 * 86400
        self.assertEqual(self.rollback()["restart"], [])
        self.assertEqual(self.host.restarts, list(UNITS))
        self.assertEqual(self.store.files(self.profile), dict.fromkeys(UNITS))

    def test_invalid_input_never_selects_undo_or_another_unit_directory(self):
        self.apply()
        with self.assertRaises(ValueError):
            change(self.store, self.host, None, confirm=self.reviews.append)
        moved = Store(self.store.state, self.home / "other")
        with self.assertRaisesRegex(ValueError, "recovery"):
            change(moved, self.host, confirm=self.reviews.append)
        self.assertEqual(self.store.current()["phase"], "active")
        self.assertEqual(len(self.reviews), 1)

    def test_rejected_challenge_never_creates_state(self):
        def decline(review):
            raise Stop("approval_declined")

        with self.assertRaisesRegex(Stop, "approval_declined"):
            change(self.store, self.host, self.profile, confirm=decline)
        self.assertFalse(self.store.state.exists() or self.store.unit_dir.exists() or self.host.restarts)

    def test_conflicting_assignment_and_symlink_are_not_overwritten(self):
        router = self.store.path(ROUTER)
        router.parent.mkdir(parents=True)
        original = self.home / "mine"
        original.write_text("keep")
        router.symlink_to(original)
        with self.assertRaisesRegex(ValueError, "regular file"):
            self.apply()
        self.assertEqual(original.read_text(), "keep")
        router.unlink()
        self.apply()
        governor = self.store.path(GOVERNOR)
        governor.write_text("[Service]\nEnvironment=A3I_CALIBRATION=mine\n")
        with self.assertRaisesRegex(ValueError, "edited"):
            self.rollback()
        self.assertIn("mine", governor.read_text())
        self.assertIn("A3I_CALIBRATION", router.read_text())
        self.assertEqual(self.store.current()["phase"], "active")


class Scope(unittest.TestCase):
    def test_changed_runtime_and_driver_block_even_a_matching_model(self):
        machine, _ = scenario()
        current = copy.deepcopy(machine)
        current["conditions"].update(power="battery", load_1m=1)
        install.check_machine(machine, current)
        for section, field in (("driver", "icd_sha256"), ("software", "runtime_sha256"), ("software", "a3i_revision")):
            changed = copy.deepcopy(current)
            changed["compatibility"][section][field] = "f" * 64
            with self.assertRaisesRegex(Stop, "stale_profile"):
                install.check_machine(machine, changed)

    def test_wrong_content_second_shard_and_extra_gguf_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "model").mkdir()
            pins = []
            for i in (1, 2):
                name = f"model/shard-{i}.gguf"
                data = bytes([i])
                (directory / name).write_bytes(data)
                pins.append(dict(name=name, bytes=1, sha256=hashlib.sha256(data).hexdigest()))
            verified = {}
            install.check_files(directory, pins, verified)
            (directory / name).write_bytes(b"x")
            with self.assertRaisesRegex(ValueError, "verification"):
                install.check_files(directory, pins, verified)
            (directory / name).write_bytes(data)
            (directory / "model/mmproj.GGUF").touch()
            with self.assertRaisesRegex(ValueError, "exactly"):
                install.check_files(directory, pins, verified)

    def test_each_worker_delta_only_changes_the_named_model(self):
        draft = "\n[Qwen3.8-27B-GGUF]\nngl = 0\nspec-type = draft-mtp\nspec-draft-n-max = 3\n"
        for axis, key in (("placement", "small"), ("context", "small"), ("context", "qwen4"),
                          ("threads", "mid"), ("batch", "mid")):
            with self.subTest(axis=axis, model=key):
                _, plan = scenario(axis, key)
                base = plan["baseline"]
                name = plan["workload"]["files"][0]["name"].split("/")[0].removesuffix(".gguf")
                profile = dict(router_id=name, delta=plan["candidates"][0]["delta"])
                text = DEFAULT + draft
                if key != "small":
                    text += f"\n[{name}]\nngl = 0\nb = 4096\nub = 4096\nt = 6\ntb = 4\n"
                updated = install.preset(text, profile, base)
                self.assertIn(draft, updated)
                ini = configparser.ConfigParser(default_section="*")
                ini.read_string(updated[updated.index("[*]"):])
                other = planning.configurations(plan)["candidate"]
                self.assertEqual({k: int(v) for k, v in ini[name].items()}, dict(other["placement"], c=other["context"]))
                self.assertEqual(ini.defaults(), {"c": "65536", "ngl": "-1"})
                if key != "small":
                    with self.assertRaisesRegex(ValueError, "hybrid"):
                        install.preset(text + "spec-type = draft-mtp\n", profile, base)

    def test_preset_startup_drops_stale_receipt_and_keeps_installer_context(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            models = home / "models"
            models.mkdir()
            out = home / "router.ini"
            out.write_text("; obsolete budget receipt\n")
            env = dict(HOME=tmp, PATH=os.environ["PATH"], A3I_CTX="16384", A3I_CALIBRATION="a" * 64)
            result = subprocess.run([PRESETS, models, out], env=env, capture_output=True, check=True)
            self.assertIn(b"keeping normal settings", result.stderr)
            self.assertNotIn("receipt", out.read_text())
            self.assertIn("[*]\nngl = -1\nc = 16384\n", out.read_text())


if __name__ == "__main__":
    unittest.main()
