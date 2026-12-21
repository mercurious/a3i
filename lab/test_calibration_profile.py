"""Disposable C3 observations for C4. No discovery, installation or services."""
import json
from pathlib import Path
import tempfile
import unittest

import calibration_log as journal
import calibration_profile as profiles
import calibration_records as records
from calibration_review import Stop
from test_calibration_run import PERIOD, decision, scenario, trace

COMPLETED = 1800000000


def _events(directory, events):
    with (directory / "observations.jsonl").open("w") as stream:
        for event in events:
            stream.write(json.dumps(event) + "\n")


def recording(directory, change="budget", model="small", completed_at=COMPLETED):
    """Write a whole synthetic C3 recording, including the presentation clock."""
    machine, plan = scenario(change, model)
    events = list(trace(machine, plan))
    if completed_at is not None:
        events[-1]["completed_at"] = completed_at
    result = decision(machine, plan, events)
    journal.save(directory, "machine.json", machine)
    journal.save(directory, "plan.json", plan)
    journal.save(directory, "result.json", result)
    _events(directory, events)
    end = max(e["row"]["end_ns"] for e in events if e["kind"] == "reading")
    with (directory / "frames-1.txt").open("w") as stream:
        for i in range(1, end // PERIOD + 2):
            stream.write(f"{i * PERIOD} {PERIOD} {i} 7\n")
    return machine, plan, result


class Recommendation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runs = Path(temp.name)
        self.run = self.runs / "trial-1"
        self.run.mkdir()

    def test_all_contrasts_and_sharded_model(self):
        for change, model, key, old, new in (("budget", "small", "budget_us", 8000, 3000),
                                             ("context", "small", "context", 65536, 32768),
                                             ("placement", "small", "ngl", -1, 0),
                                             ("threads", "mid", "t", 6, 5),
                                             ("batch", "mid", "ub", 4096, 3072),
                                             ("budget", "qwen4", "budget_us", 8000, 3000)):
            with self.subTest(change=change, model=model):
                machine, plan, result = recording(self.run, change, model)
                p = profiles.generate(self.run)
                self.assertEqual((p["before"], p["delta"]), ({key: old}, {key: new}))
                self.assertEqual(p["machine_sha256"], records.digest(machine))
                self.assertEqual(p["workload_sha256"], records.digest(plan["workload"]))
                self.assertEqual(p["result_sha256"], records.digest(result))
        self.assertEqual(p["router_id"], "Qwen4-35B-A3B-GGUF")
        self.assertEqual(p["files"], plan["workload"]["files"])
        journal.save(self.runs, "profile.json", p)
        profile = profiles.load(self.runs / "profile.json")
        self.assertEqual(profiles.qualify(profile, self.runs, COMPLETED), (machine, plan, result))

    def test_closed_typed_settings_and_scope(self):
        recording(self.run, "placement")
        p = profiles.generate(self.run)
        for patch in (dict(schema="a3i.profile.v2"), dict(command="true"), dict(run="../trial-1"),
                      dict(run="/tmp/elsewhere"), dict(model="qwen38"), dict(router_id="other"),
                      dict(delta={"ngl": False}), dict(delta={"ngl": 0.0}), dict(delta={"ngl": "0"}),
                      dict(delta={"ngl": 0, "t": 5}), dict(delta={"shader": 1}), dict(delta={"ngl": 2}),
                      dict(before={"ngl": -1.0}), dict(completed_at=True), dict(plan_sha256="not a digest"),
                      dict(change="batch", before={"ub": 4096}, delta={"ub": 3072}),
                      dict(files=[dict(p["files"][0], name="elsewhere.gguf")]),
                      dict(workload=dict(p["workload"], prompt_tokens=1)),
                      dict(software=dict(p["software"], extra="command"))):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                profiles.validate(dict(p, **patch))

    def test_strict_json(self):
        path = self.runs / "profile.json"
        for text in ('{"delta":{"ngl":-1,"ngl":0}}', '{"t":NaN}', '[1e999]', 'null {}'):
            path.write_text(text)
            with self.subTest(text=text), self.assertRaises(ValueError):
                profiles.load(path)

    def test_age_is_from_the_final_event_not_the_files(self):
        recording(self.run)
        p = profiles.generate(self.run)
        self.assertEqual(p["completed_at"], COMPLETED)
        limit = COMPLETED + 30 * 86400
        self.assertEqual(profiles.qualify(p, self.runs, limit)[2]["completed_at"], COMPLETED)
        for now in (COMPLETED - 1, limit + 1):
            with self.subTest(now=now), self.assertRaisesRegex(ValueError, "stale|future"):
                profiles.qualify(p, self.runs, now)
        with self.assertRaisesRegex(ValueError, "differs"):
            profiles.qualify(dict(p, completed_at=limit), self.runs, limit)
        with self.assertRaisesRegex(ValueError, "differs"):
            profiles.qualify(dict(p, policy_sha256="a" * 64), self.runs, COMPLETED)

    def test_undated_replay_is_not_an_application(self):
        recording(self.run, completed_at=None)
        self.assertEqual(journal.replay(self.run)["selected_delta"], {"budget_us": 3000})
        with self.assertRaisesRegex(ValueError, "undated"):
            profiles.generate(self.run)

    def test_saved_result_cannot_override_replay_even_with_equal_python_values(self):
        _, _, result = recording(self.run)
        result["selected_delta"]["budget_us"] = 3000.0
        journal.save(self.run, "result.json", result)
        with self.assertRaisesRegex(ValueError, "result.json"):
            profiles.generate(self.run)
        (self.run / "result.json").unlink()
        with self.assertRaises(OSError):
            profiles.generate(self.run)

    def test_replay_requires_a_winner_and_final_safety_watch(self):
        machine, plan, _ = recording(self.run)
        p = profiles.generate(self.run)
        events = list(trace(machine, plan))
        events[-1]["completed_at"] = COMPLETED
        for tail in (events[:-1], [*events[:-1], dict(events[-1], completed_at=True)]):
            _events(self.run, tail)
            with self.assertRaisesRegex(ValueError, "no qualifying"):
                profiles.qualify(p, self.runs, COMPLETED)
        events[-2]["boot"]["timeouts"] += 1
        _events(self.run, events)
        with self.assertRaisesRegex(ValueError, "timeout"):
            profiles.qualify(p, self.runs, COMPLETED)
        events[-2]["boot"]["timeouts"] -= 1
        rows = (e["row"] for e in events if e["kind"] == "reading")
        governor = next(row for row in rows if row["route_proof"]["route"] == "governor")
        governor["decode"]["gears_fps_windows"].append(110)
        _events(self.run, events)
        journal.save(self.run, "result.json", decision(machine, plan, events))
        with self.assertRaisesRegex(ValueError, "no_qualifying_candidate"):
            profiles.generate(self.run)

    def test_changed_snapshot_or_missing_raw_feedback(self):
        machine, _, _ = recording(self.run)
        p = profiles.generate(self.run)
        raw = self.run / "frames-1.txt"
        raw.rename(self.runs / raw.name)
        raw.symlink_to(self.runs / raw.name)
        with self.assertRaisesRegex(ValueError, "lost_observation"):
            profiles.qualify(p, self.runs, COMPLETED)
        raw.unlink()
        with self.assertRaisesRegex(ValueError, "lost_observation"):
            profiles.qualify(p, self.runs, COMPLETED)
        machine["compatibility"]["software"]["runtime_sha256"] = "f" * 64
        journal.save(self.run, "machine.json", machine)
        with self.assertRaisesRegex(Stop, "stale_plan"):
            profiles.qualify(p, self.runs, COMPLETED)


if __name__ == "__main__":
    unittest.main()
