"""C5 exit: reproduce cold screens and failures after losing the private machine and run.

Only temporary synthetic C3 evidence and checked-in archives. No hardware,
network, service or installer. Untrusted strings must not reach either report.
"""
import copy
import json
from pathlib import Path
import tempfile
import unittest

import calibrate
import calibration_export as sharing
import calibration_log as journal
import calibration_plan as planning
import calibration_profile as profiles
import calibration_records as records
from test_calibration_profile import recording
from test_calibration_run import trace

LAB = Path(__file__).parent
SECRET = "private-host-9891"
PATH = f"/home/{SECRET}/models/not-public.gguf"
TOKEN_HASH = "b1" * 32


def encoded(value):
    return json.dumps(value, sort_keys=True, allow_nan=False).encode()


def save_events(directory, events):
    with (directory / "observations.jsonl").open("wb") as stream:
        for event in events:
            stream.write(encoded(event) + b"\n")


def reading(facts, arm):
    events = iter(facts)
    for step in events:
        if step["kind"] == "attempt" and step["step"]["arm"] == arm and step["step"]["route"] == "governor":
            return next(f["row"] for f in events if f["kind"] == "reading")
    raise AssertionError("no governor request")


class PublicScope(unittest.TestCase):
    def test_cited_archives_keep_the_safety_observation_separate(self):
        for archive in ("gate2.json", "air/gate2.json", "air/2026-12-10/gate2.json"):
            path = LAB / "results" / archive
            local = calibrate.replay(path.read_bytes())
            package = sharing.export(path)
            result = calibrate.replay(encoded(package))
            self.assertTrue(result["matches"])
            self.assertEqual(result["verdict"]["historical"], local["historical"])
            self.assertEqual(result["verdict"]["cells"], local["cells"])
            self.assertEqual(result["verdict"]["safety"]["gpu_timeouts"], local["run_notes"]["safety"]["gpu_timeouts"])
            self.assertNotIn("selected_delta", result["verdict"])
        with self.assertRaises(ValueError):
            sharing.export(path, model="mid")

    def test_gpu_statistics_flag_is_kept_only_where_it_was_recorded(self):
        saved = json.loads((LAB / "calibration/m1-air.json").read_bytes())
        before = records.machine(saved)
        # A record from before the flag existed must keep its digest: no null is added to it.
        self.assertNotIn("gpu_stats", before["conditions"])
        self.assertNotIn("gpu_stats", sharing.snapshot(before)["conditions"])
        saved["conditions"]["gpu_stats"] = True
        after = records.machine(saved)
        self.assertIs(sharing.snapshot(after)["conditions"]["gpu_stats"], True)
        self.assertEqual(records.digest(after["compatibility"]), records.digest(before["compatibility"]))
        self.assertNotEqual(records.digest(after), records.digest(before))

    def test_unfamiliar_soc_and_unavailable_features_are_not_a_pass(self):
        path = LAB / "calibration/hypothetical.json"
        machine = journal.read_json(path)
        machine["sources"] = [PATH, SECRET]
        machine["assessment"] = {"credentials": SECRET}
        c = machine["compatibility"]
        c["cpu"]["arm_features"] = [SECRET, "asimd", {"host": SECRET}]
        c["display"]["modes"][0]["serial"] = SECRET
        c["kernel"] = "7.3.4-" + SECRET
        c["gpu"].update(name=SECRET, api_version=PATH)
        c["driver"].update(name=SECRET, mesa_rpm=PATH)
        c["software"].update(a3i_revision=PATH, instruments={PATH: TOKEN_HASH})
        machine["inputs"]["cpu_probe"]["source"] = PATH
        with tempfile.TemporaryDirectory() as temp:
            private = Path(temp) / "machine.json"
            private.write_bytes(encoded(machine))
            package = sharing.export(private, "small", "placement")
        self.assertNotIn(SECRET.encode(), encoded(package))
        self.assertNotIn(TOKEN_HASH.encode(), encoded(package))
        self.assertEqual(package["evidence"]["machine"]["compatibility"]["cpu"]["arm_features"], ["asimd"])
        report = calibrate.replay(encoded(package))
        self.assertTrue(report["matches"])
        claim = report["verdict"]
        self.assertEqual((claim["status"], claim["outcome"], claim["selected_delta"]), ("blocked", "not_run", None))
        self.assertTrue({"soc", "preemption", "display", "gpu_heap", "contrast"} <= claim["blockers"].keys())
        self.assertEqual(set(claim["evidence"].values()), {"hypothesis_only"})

    def test_not_a_profile_or_an_unchecked_attachment(self):
        package = sharing.export(LAB / "calibration/m1-air.json")
        with self.assertRaises(ValueError):
            profiles.validate(package)
        with self.assertRaises(ValueError):
            records.machine(package)
        for update in (dict(schema="a3i.evidence.v2"), dict(kind="run"), dict(command=PATH)):
            with self.assertRaises(ValueError):
                calibrate.replay(encoded(dict(package, **update)))
        with tempfile.TemporaryDirectory() as temp:
            arbitrary = Path(temp) / "result.json"
            arbitrary.write_bytes(encoded({"schema": records.RESULT, "outcome": "complete", "detail": PATH}))
            with self.assertRaises(ValueError) as error:
                sharing.export(arbitrary)
            self.assertNotIn(SECRET, str(error.exception))


class SharedTrial(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.run = Path(root.name) / SECRET
        self.run.mkdir()
        self.machine, self.plan, self.result = recording(self.run)

    def test_full_projection_has_no_raw_text_identity_or_answer_digest(self):
        machine = self.machine
        machine["sources"] = [SECRET, PATH]
        machine["inputs"]["cpu_probe"]["source"] = "password=" + SECRET
        c = machine["compatibility"]
        c["software"]["instruments"][PATH] = TOKEN_HASH
        c["display"]["modes"][0]["serial"] = SECRET
        c["cpu"]["arm_features"].append(SECRET)
        c["gpu"]["name"] = SECRET
        plan = planning.plan(machine)
        journal.save(self.run, "machine.json", machine)
        journal.save(self.run, "plan.json", plan)
        events = list(trace(machine, plan))
        for e in events:
            e.update(prompt=SECRET, credentials=SECRET, hostname=SECRET, answer=SECRET)
            if e["kind"] == "watch":
                e["cursor"] = SECRET
                e["boot"]["serial"] = SECRET
            if e["kind"] == "worker":
                e["libraries"][PATH] = SECRET
                e["worker"] = dict(pid=1234, router_log=PATH)
            if e["kind"] == "reading":
                row = e["row"]
                row.update(prompt=SECRET, content=SECRET, tokens_sha256=TOKEN_HASH, text=SECRET)
                row["timings"]["private_model"] = PATH
                row["route_proof"]["governor_log"] = PATH
                if "decode" in row:
                    row["cpu_probe"][SECRET] = PATH
                    row["decode"]["power"][SECRET] = PATH
        save_events(self.run, events)
        for name in ("result.json", "server.log", ".progress-events.jsonl"):
            (self.run / name).write_text(SECRET)
        package = sharing.export(self.run)
        data = encoded(package)
        for value in (SECRET, TOKEN_HASH, "tokens_sha256", "frames-1.txt", "governor_log", "router_log",
                      records.digest(machine), records.digest(plan), "observations.jsonl"):
            self.assertNotIn(value.encode(), data)
        self.assertEqual(data, encoded(sharing.export(self.run)))
        self.run.rename(self.run.with_name("offline"))
        review = calibrate.replay(data)
        self.assertTrue(review["matches"])
        self.assertEqual(review["verdict"]["selected_delta"], {"budget_us": 3000})
        for key in ("constraints", "cells", "candidate_over_baseline"):
            self.assertEqual(review["verdict"][key], self.result[key])
        self.assertNotIn(SECRET.encode(), encoded(review))

    def test_gpu_readings_travel_beside_the_cells_and_never_select(self):
        events = list(trace(self.machine, self.plan))
        for e in events:
            if e["kind"] == "reading" and "decode" in e["row"]:
                for phase, off in (("prefill", 0.02), ("decode", 0.9)):
                    e["row"][phase]["power"]["gpu"] = dict(off=off, mean_mhz_on=1296.0, gpu_w=20.0, die_c=60.5,
                                                           mhz_share={"1296": 0.98}, seconds=1.0)
        reading(events, "candidate")["prefill"]["power"]["gpu"]["gpu_w"] = 40.0
        save_events(self.run, events)
        local = journal.replay(self.run)
        self.assertEqual(local["selected_delta"], {"budget_us": 3000})
        self.assertEqual(local["cells"]["clean/1/baseline/decode"]["gpu"],
                         dict(off=0.9, mean_mhz_on=1296.0, gpu_w=20.0, die_c=60.5))
        self.assertEqual(local["candidate_over_baseline"]["clean/1"]["prefill"]["gpu_w"], 2.0)
        review = calibrate.replay(encoded(sharing.export(self.run)))
        self.assertTrue(review["matches"])
        self.assertEqual(review["verdict"]["cells"], local["cells"])

    def test_failed_cell_and_false_claim_are_distinguishable(self):
        events = list(trace(self.machine, self.plan))
        row = reading(events, "candidate")
        row["decode"]["gears_fps_windows"] = [119, 98, 119]
        save_events(self.run, events)
        package = sharing.export(self.run)  # old result.json still claims a win
        claim = package["verdict"]
        self.assertEqual(claim["reason"], "candidate_failed")
        self.assertEqual(claim["constraints"]["frames"], "fail")
        self.assertEqual(claim["cells"]["clean/1/candidate/decode"]["min_fps"], 98)
        self.assertTrue(calibrate.replay(encoded(package))["matches"])
        claim["selected_delta"] = {"budget_us": 3000}
        claim[SECRET] = PATH
        report = calibrate.replay(encoded(package))
        self.assertFalse(report["matches"])
        self.assertEqual(set(report["unsupported_claims"]), {"verdict.selected_delta", "verdict.extra_fields"})
        self.assertIsNone(report["verdict"]["selected_delta"])
        self.assertNotIn(SECRET.encode(), encoded(report))

    def test_reviewer_recomputes_power_and_each_direct_reference(self):
        recording(self.run, "threads", "mid")
        package = sharing.export(self.run)
        self.assertEqual(package["verdict"]["selected_delta"], {"t": 5})
        facts = package["evidence"]["observations"]
        candidate = reading(facts, "candidate")
        candidate["decode"]["power"]["Total System Power"] = 66
        report = calibrate.replay(encoded(package))
        self.assertIn("evidence_sha256", report["unsupported_claims"])
        self.assertEqual(report["verdict"]["reason"], "regression")
        self.assertIsNone(report["verdict"]["selected_delta"])
        first = next(f["row"] for f in facts if f["kind"] == "reading" and f["row"]["route_proof"]["route"] == "off")
        first["timings"]["predicted_per_second"] = first["decode"]["tok_s"] = 100
        changed = calibrate.replay(encoded(package))["verdict"]
        self.assertEqual(changed["reason"], "no_qualifying_candidate")
        self.assertIn("speed_below_bar", changed["cells"]["clean/1/baseline/decode"]["reasons"])

    def test_first_fault_survives_without_a_log_or_error_message(self):
        events = list(trace(self.machine, self.plan))
        pending = next(i for i, e in enumerate(events) if e["kind"] == "attempt" and e["step"]["route"] == "off")
        fault = events[pending + 1]
        fault["boot"]["gpu_faults"] += 1
        fault["detail"] = PATH
        save_events(self.run, events)
        package = sharing.export(self.run)
        final = package["evidence"]["observations"][-1]
        self.assertEqual(final["boot"]["gpu_faults"], 3)
        self.assertNotIn(SECRET.encode(), encoded(package))
        report = calibrate.replay(encoded(package))
        self.assertTrue(report["matches"])
        verdict = report["verdict"]
        self.assertEqual((verdict["outcome"], verdict["reason"]), ("stopped", "new_gpu_fault"))
        self.assertEqual(verdict["pending_step"], events[pending]["step"])
        self.assertEqual(verdict["constraints"]["safety"], "fail")
        self.assertIsNone(verdict["selected_delta"])
        package["evidence"]["observations"].append(dict(kind="complete", at_s=final["at_s"]))
        with self.assertRaises(ValueError):
            calibrate.replay(encoded(package))

    def test_teardown_faults_after_a_stop_travel_with_the_export(self):
        events = list(trace(self.machine, self.plan))
        first = next(i for i, e in enumerate(events) if e["kind"] == "attempt")
        start = next(e for e in events if e["kind"] == "watch")["boot"]
        boot = dict(start, boot_s=start["boot_s"] + 99, gpu_halts=start["gpu_halts"] + 3)
        save_events(self.run, [*events[:first + 1], dict(kind="stop", at_s=events[first]["at_s"], reason="cancellation",
                                                         detail=PATH), dict(kind="teardown", at_s=99, boot=boot)])
        package = sharing.export(self.run)
        self.assertEqual(package["evidence"]["observations"][-1]["kind"], "teardown")
        self.assertNotIn(SECRET.encode(), encoded(package))
        report = calibrate.replay(encoded(package))
        self.assertTrue(report["matches"])
        verdict = report["verdict"]
        self.assertEqual((verdict["reason"], verdict["teardown"]["new_faults"], verdict["constraints"]["safety"]),
                         ("cancellation", ["new_gpu_halt"], "fail"))

    def test_interruption_missing_feedback_and_private_stop_are_negative_evidence(self):
        (self.run / "frames-1.txt").unlink()
        verdict = sharing.export(self.run)["verdict"]
        self.assertEqual(verdict["reason"], "lost_observation")
        self.assertIsNone(verdict["selected_delta"])
        events = list(trace(self.machine, self.plan))
        for prefix, outcome, reason in ((events[:-1], "stopped", "interrupted"),
                                        ([dict(kind="stop", reason=SECRET, detail=PATH, at_s=0)],
                                         "not_run", "unclassified_stop")):
            save_events(self.run, prefix)
            package = sharing.export(self.run)
            self.assertNotIn(SECRET.encode(), encoded(package))
            result = calibrate.replay(encoded(package))["verdict"]
            self.assertEqual((result["outcome"], result["reason"]), (outcome, reason))
            self.assertIsNone(result["selected_delta"])

    def test_reject_unsupported_scope_and_executable_or_private_fields(self):
        package = sharing.export(self.run)
        for field in ("driver", "power", "policy", "setting", "binding", "argument", "start"):
            data = copy.deepcopy(package)
            evidence = data["evidence"]
            facts = evidence["observations"]
            if field == "driver":
                evidence["machine"]["compatibility"]["driver"]["icd_sha256"] = "0" * 64
            elif field == "power":
                reading(facts, "candidate")["prefill"]["power"]["Total System Power"] = SECRET
            elif field == "policy":
                evidence["screen"]["noise_fraction"] = 0
            elif field == "setting":
                evidence["candidates"][0]["delta"] = {"command": PATH}
            elif field == "binding":
                facts[0]["plan_sha256"] = "a" * 64
            elif field == "argument":
                reading(facts, "candidate")["argv"] = [PATH]
            else:
                del facts[0]
            with self.subTest(field=field), self.assertRaises(ValueError) as error:
                calibrate.replay(encoded(data))
            self.assertNotIn(SECRET, str(error.exception))


if __name__ == "__main__":
    unittest.main()
