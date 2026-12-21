"""C3 offline replay checks. No owner authorization, services, devices or model files.

Synthetic events exercise admission, safety and the paired decision, not the
machines' performance. Complete disk replays use actual-format WLV_TRACE rows.
"""
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest

import calibration_guard as safety
import calibration_log as log
import calibration_plan as planning
import calibration_records as records
from calibration_review import Review, Stop, verify_plan

PERIOD = 8333333


def scenario(change="budget", model="small"):
    # A local-shaped *test input*, never a saved discovery or permission.
    m = json.loads((Path(__file__).parent / "calibration/m1-max.json").read_bytes())
    m.update(origin="local", sources=["artificial replay data only"])
    c = m["compatibility"]
    c["driver"] = planning.REFERENCES["m1-max-2632"]["driver"].copy()
    c["software"].update(runtime_sha256="1" * 64, instruments={"burn.comp": "2" * 64})
    c["gpu"]["limits"]["maxStorageBufferRange"] = (1 << 31) - 1
    m["conditions"]["power"] = "AC"
    machine = records.machine(m)
    return machine, json.loads(json.dumps(planning.plan(machine, model, change)))


def health(at):
    boot = dict(boot_s=1000 + at, suspends=0, gpu_halts=4, halt_reports=4, gpu_faults=2, timeouts=2, oom_kills=0)
    return dict(at_s=at, kind="watch", boot=boot, cursor="unchanged", idle=True,
                available_mib=40000, power="AC")


def reading(plan, step, start, ticks):
    w = plan["workload"]
    route = step["route"]
    proxy = route in ("governor", "warmup")
    budget = planning.configurations(plan)[step["arm"] or "baseline"]["budget_us"] if route != "off" else 0
    proof = dict(route=route, governor_requests=int(proxy), port=18735 if proxy else 18733,
                 pattern=[budget, 0, 2 if proxy else 0], submits=123 if budget else 0)
    n = step.get("generate", w["generate"])
    duration = ticks * PERIOD / 1e6
    t = dict(cache_n=0, prompt_n=w["prompt_tokens"], predicted_n=n, prompt_ms=duration / 2, predicted_ms=duration / 2,
             prompt_per_second=w["prompt_tokens"] * 2000 / duration, predicted_per_second=n * 2000 / duration)
    r = dict(route_proof=proof, timings=t, token_count=n, tokens_sha256=records.digest([17] * n),
             wall_ms=duration, start_ns=start, end_ns=start + ticks * PERIOD, other_cpu_cores=.25)
    if n == 1:
        return r
    r.update(cpu_probe=dict(n=1200), gpu_probe=dict(n=1200))
    for index, (phase, rate) in enumerate((("prefill", t["prompt_per_second"]), ("decode", t["predicted_per_second"]))):
        a = start + index * ticks // 2 * PERIOD
        p = dict(source="wp_presentation", raw="frames-1.txt", start_ns=a, end_ns=a + ticks // 2 * PERIOD,
                 intervals=ticks // 2, refresh_ns=PERIOD, fps=(ticks // 2) * 1e9 / (ticks // 2 * PERIOD),
                 late_pct=0.0, max_gap_ms=PERIOD / 1e6)
        r[phase] = dict(tok_s=round(rate, 2), gears_fps_windows=[119.5, 120.0], presentation=p,
                        power={"Total System Power": 60, "samples": 20})
        if step["desktop"] == "scroll":
            r[phase]["chrome"] = dict(fps=119, frames=1000, late=4, late25=0)
    return r


def trace(m, p, candidate=2160):
    c, w = m["compatibility"], p["workload"]
    yield dict(kind="start", at_s=0, plan_sha256=records.digest(p))
    yield health(0)
    yield dict(kind="ready", at_s=0, model_hashes={f["name"]: f["sha256"] for f in w["files"]},
               compatibility_sha256=records.digest(c), runtime_sha256=p["runtime_sha256"], corpus_sha256=w["corpus"]["sha256"])
    elapsed, clock = 0, PERIOD * 60
    for i, step in enumerate(p["run_order"]):
        if not i or (p["limits"]["max_model_loads"] == 2 and step["route"] == "warmup"):
            libs = {"libvulkan_asahi.so": c["driver"]["icd_sha256"], "libggml-vulkan.so": c["software"]["backend_sha256"]}
            yield dict(kind="worker", at_s=elapsed, libraries=libs, headroom_mib=40000)
        yield dict(kind="attempt", at_s=elapsed, step=step)
        ticks = candidate if step["route"] == "governor" and step["arm"] == "candidate" else 2400
        row = reading(p, step, clock, ticks)
        clock = row["end_ns"]
        for _ in range(5):
            elapsed += 4
            yield health(elapsed)
        yield dict(kind="reading", at_s=elapsed, row=row)
    yield dict(kind="drained", at_s=elapsed)
    yield health(elapsed + 4)
    yield dict(kind="complete", at_s=elapsed + 4)


def decision(m, p, events):
    review = Review(m, p)
    for event in events:  # after a stop, only a teardown reading is taken
        try:
            review.feed(event)
        except Stop:
            pass
    return review.result()


class Comparison(unittest.TestCase):
    def setUp(self):
        self.m, self.p = scenario()
        self.events = list(trace(self.m, self.p))

    def result(self, events=None):
        return decision(self.m, self.p, self.events if events is None else events)

    def test_one_variable_and_own_references(self):
        for change, model in (("budget", "small"), ("context", "small"), ("threads", "mid"),
                              ("batch", "mid"), ("placement", "small")):
            with self.subTest(change=change):
                m, p = scenario(change, model)
                result = decision(m, p, trace(m, p))
                self.assertEqual(result["outcome"], "complete")
                self.assertEqual(len(result["cells"]), 16)
                self.assertEqual(result["selected_delta"], p["candidates"][0]["delta"])
                self.assertEqual(len(result["selected_delta"]), 1)
                self.assertEqual(result["attempts"], 22 if change == "budget" else 26)
        for change in ("threads", "batch"):
            self.assertFalse(scenario(change, "small")[1]["run_order"])

    def test_plan_cannot_override_a_cost_or_start_another_plan(self):
        bad = copy.deepcopy(self.p)
        bad["limits"]["max_elapsed_s"] += 1
        with self.assertRaisesRegex(Stop, "stale_plan"):
            verify_plan(self.m, bad)
        bad = copy.deepcopy(self.p)
        bad["candidates"][0]["delta"] = {"shader": "new"}
        with self.assertRaisesRegex(Stop, "stale_plan"):
            verify_plan(self.m, bad)
        result = self.result([dict(self.events[0], plan_sha256="0" * 64), *self.events[1:]])
        self.assertEqual(result["reason"], "stale_plan")
        self.assertEqual(result["attempts"], 0)

    def test_interruption_and_terminal_failures_never_resume(self):
        # One attempted completion is still in flight. Later passing data cannot rescue it.
        first = next(i for i, e in enumerate(self.events) if e["kind"] == "attempt")
        prefix = self.events[:first + 1]
        self.assertEqual(self.result(prefix)["reason"], "interrupted")
        for field, code in (("gpu_faults", "new_gpu_fault"), ("gpu_halts", "new_gpu_halt"),
                            ("timeouts", "timeout"), ("oom_kills", "oom")):
            watch = health(1)
            watch["boot"][field] += 1
            r = self.result([*prefix, watch, *self.events[first+1:]])
            self.assertEqual((r["attempts"], r["reason"], r["constraints"]["safety"]), (1, code, "fail"))
            self.assertIsNone(r["selected_delta"])
        for event, code in ((dict(kind="stop", at_s=1, reason="cancellation"), "cancellation"),
                            (dict(health(1), idle=False), "installation_busy"),
                            (dict(health(1), cursor="another request"), "installation_busy"),
                            (dict(health(1), available_mib=1023), "reserve_breached"),
                            (health(7), "lost_observation"), (health(3600), "elapsed_limit")):
            self.assertEqual(self.result([*prefix, event])["reason"], code)
        self.events[-2]["boot"]["timeouts"] += 1
        self.assertEqual(self.result()["reason"], "timeout")  # teardown after ALL requests

    def test_a_stop_keeps_the_faults_of_its_own_teardown(self):
        # 12-21: a cancelled run's worker, killed mid-prompt, halted the GPU after the last watch.
        first = next(i for i, e in enumerate(self.events) if e["kind"] == "attempt")
        stop = dict(kind="stop", at_s=2, reason="cancellation", detail="SIGTERM")
        after = dict(kind="teardown", at_s=5, boot=dict(health(5)["boot"]))
        clean = self.result([*self.events[:first + 1], stop, after])
        self.assertEqual((clean["reason"], clean["teardown"]["new_faults"], clean["constraints"]["safety"]),
                         ("cancellation", [], "unknown"))
        after["boot"].update(gpu_halts=7, timeouts=8)
        r = self.result([*self.events[:first + 1], stop, after])
        self.assertEqual((r["reason"], r["teardown"]["new_faults"], r["constraints"]["safety"]),
                         ("cancellation", ["new_gpu_halt", "timeout"], "fail"))
        self.assertIsNone(self.result(self.events[:first + 1])["teardown"])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log.save(root, "machine.json", self.m)
            log.save(root, "plan.json", self.p)
            (root / "observations.jsonl").write_text(
                "".join(json.dumps(e) + "\n" for e in (*self.events[:first + 1], stop, after)))
            self.assertEqual(log.replay(root)["teardown"], r["teardown"])

    def test_required_data_and_governor_route(self):
        row = next(e["row"] for e in self.events if e["kind"] == "reading" and e["row"]["route_proof"]["route"] == "governor")
        for key in ("power", "presentation", "gears_fps_windows"):
            removed = row["decode"].pop(key)
            self.assertEqual(self.result()["reason"], "lost_observation")
            row["decode"][key] = removed
        row["route_proof"]["governor_requests"] = 0
        self.assertEqual(self.result()["reason"], "incorrect_work")
        row["route_proof"]["governor_requests"] = 1
        row["tokens_sha256"] = "1" * 64
        self.assertEqual(self.result()["reason"], "incorrect_work")

    def test_answers_compared_within_an_arm_not_across(self):
        rows = list(zip(self.p["run_order"], (e["row"] for e in self.events if e["kind"] == "reading")))
        for step, row in rows:  # split inner dimensions sum differently from the control
            if step["arm"] != "baseline":
                row["tokens_sha256"] = records.digest([step["arm"] or "off"] * row["token_count"])
        self.assertEqual(self.result()["reason"], self.result(list(trace(self.m, self.p)))["reason"])
        next(r for s, r in rows if s["arm"] is None and s["round"] == 2)["tokens_sha256"] = "2" * 64
        self.assertEqual(self.result()["reason"], "incorrect_work")

    def test_no_average_can_hide_a_failed_cell(self):
        rows = [e["row"] for e in self.events if e["kind"] == "reading"]
        for step, row in zip(self.p["run_order"], rows):
            if step["route"] != "governor" or step["desktop"] != "scroll":
                continue
            if step["arm"] == "baseline":
                browser = row["prefill"]["chrome"]
                browser.update(late=12, frames=1050)  # 1.14%, would round to 1.1%.
                self.assertEqual(self.result()["reason"], "no_qualifying_candidate")
                browser.update(late=4, frames=1000)
            else:
                row["decode"]["gears_fps_windows"].append(117.9)
                self.assertEqual(self.result()["reason"], "candidate_failed")
                row["decode"]["gears_fps_windows"].pop()
                row["decode"]["power"]["Total System Power"] = 70
                self.assertEqual(self.result()["reason"], "regression")
                row["decode"]["power"]["Total System Power"] = 60
        tie = self.result(trace(self.m, self.p, candidate=2300))
        self.assertIsNone(tie["selected_delta"])
        self.assertEqual(tie["reason"], "no_consistent_gain_beyond_noise")

    def test_request_cap_and_missing_teardown(self):
        extra = dict(kind="attempt", at_s=self.events[-3]["at_s"], step=self.p["run_order"][0])
        self.assertEqual(self.result([*self.events[:-3], extra])["reason"], "request_limit")
        self.assertEqual(self.result([*self.events[:-2], self.events[-1]])["reason"], "lost_observation")

    def test_disk_replay_requires_real_raw_coverage_not_a_saved_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log.save(root, "machine.json", self.m)
            log.save(root, "plan.json", self.p)
            log.save(root, "result.json", {"selected_delta": {"budget_us": 0}})
            path = root / "observations.jsonl"
            path.write_text("".join(json.dumps(e) + "\n" for e in self.events))
            self.assertEqual(log.replay(root)["reason"], "lost_observation")
            end = max(e["row"]["end_ns"] for e in self.events if e["kind"] == "reading")
            raw = root / "frames-1.txt"
            with raw.open("w") as f:
                for i in range(1, end // PERIOD + 2):
                    f.write(f"{i * PERIOD} {PERIOD} {i} 7\n")
            self.assertEqual(log.replay(root)["selected_delta"], {"budget_us": 3000})
            with raw.open("a") as f:
                f.write("partial")
            self.assertEqual(log.replay(root)["reason"], "lost_observation")
            path.write_bytes(path.read_bytes().rsplit(b"\n", 2)[0] + b"\n")
            self.assertEqual(log.replay(root)["reason"], "interrupted")


class Supervisor(unittest.TestCase):
    def test_kernel_cursor_loss_and_fault_during_initial_read(self):
        k = safety.Kernel(10)
        old = dict(__CURSOR="a", __MONOTONIC_TIMESTAMP="5000000", MESSAGE="asahi gpu: halt count: 7")
        fault = dict(__CURSOR="b", __MONOTONIC_TIMESTAMP="11000000", MESSAGE="asahi GPU timeout")
        self.assertEqual(k.consume([old])["gpu_halts"], 7)
        self.assertEqual(k.consume([old, fault])["timeouts"], 1)
        with self.assertRaisesRegex(Stop, "cursor"):
            k.consume([old])
        with self.assertRaisesRegex(Stop, "timeout"):
            safety.Kernel(10).consume([old, fault])

    def test_terminal_latch_zeros_before_interrupt_and_preserves_counters(self):
        m, p = scenario()
        with tempfile.TemporaryFile() as ctl, tempfile.TemporaryFile("w+") as stream:
            ctl.write(b"x" * 176)
            ctl.flush()
            writer = log.Journal(stream, Review(m, p))
            writer.emit("start", plan_sha256=records.digest(p))
            samples = [health(0), health(0)]
            samples[1]["boot"]["gpu_faults"] += 1
            for sample in samples:
                del sample["kind"], sample["at_s"]
            readings = iter(samples)
            guard = safety.Guard(writer, ctl.fileno(), readings.__next__)
            seen = []
            with guard.interrupt(lambda: seen.append(os.pread(ctl.fileno(), 176, 0))):
                guard.barrier()
                with self.assertRaisesRegex(Stop, "new_gpu_fault"):
                    guard.barrier()
                with self.assertRaisesRegex(Stop, "new_gpu_fault"):
                    guard.admit()
            self.assertEqual(seen, [bytes(12) + b"x" * 164])
            self.assertEqual(writer.review.attempts, 0)


if __name__ == "__main__":
    unittest.main()
