"""python3 lab/test_calibration_history.py: offline Gate 2 evidence (§14.6)."""
import json
from pathlib import Path
import unittest

from calibration_history import evaluate, project

RESULTS = Path(__file__).with_name("results")
MAX = RESULTS / "gate2.json"
PRIVATE = "unreviewed-private-text"
PROMPT = "small/clean/governor/prefill"


class Archives(unittest.TestCase):
    def test_public_workloads_and_misses(self):
        routes = ("governor", "governor stream")
        scroll = {f"{m}/scroll/{r}/decode" for m in ("small", "qwen") for r in routes}
        gemma = {f"small/{d}/{r}/decode" for d in ("clean", "scroll") for r in routes}
        for path, source, misses in ((MAX, "§4.12", set()),
                                     (RESULTS / "air/2026-12-10/gate2.json", "§4.14", scroll),
                                     (RESULTS / "air/gate2.json", "§4.19", gemma)):
            with self.subTest(source=source):
                raw = path.read_bytes()
                archive = json.loads(raw)
                evidence = json.loads(json.dumps(project(raw), sort_keys=True, allow_nan=False))
                self.assertIn(source, evidence["citations"][0])
                self.assertEqual(evidence["pattern"], archive["pattern"])
                self.assertEqual(evidence["bars"], archive["verdict"]["bars"])
                for model, request in evidence["workload"]["requests"].items():
                    timings = archive["models"][model]["clean"]["governor"]["timings"]
                    self.assertEqual(request["prompt_chars"], archive["prompt_chars"][model])
                    self.assertEqual(request["prompt_tokens"], timings["prompt_n"])
                    self.assertEqual(request["decode_tokens"], timings["predicted_n"])
                verdict = evaluate(evidence)
                self.assertEqual(verdict, json.loads(json.dumps(verdict, allow_nan=False)))
                self.assertEqual(verdict["historical"], dict(decision="fail" if misses else "pass", total=16,
                                                              passed=16 - len(misses), failed=len(misses), unknown=0))
                self.assertEqual({k: c["reasons"] for k, c in verdict["cells"].items() if c["decision"] != "pass"},
                                 {k: ["speed_below_bar"] for k in misses})
                safety = verdict["safety"]
                if path == MAX:
                    self.assertEqual(safety["status"], "flagged")
                    self.assertEqual(safety["gpu_timeouts"], 2)
                    self.assertIsNone(safety["oom"])
                else:
                    self.assertEqual(safety["status"], "no_events_observed")
                    self.assertEqual(safety["gpu_timeouts"], 0)
                    self.assertIs(safety["oom"], False)

    def test_only_exact_source_bytes(self):
        raw = MAX.read_bytes()
        for data in (raw + b"\n", json.dumps({"models": {PRIVATE: {}}}).encode(), PRIVATE.encode(), PRIVATE):
            with self.assertRaises(ValueError) as error:
                project(data)
            self.assertNotIn(PRIVATE, str(error.exception))


class SubmittedEvidence(unittest.TestCase):
    def setUp(self):
        self.evidence = project(MAX.read_bytes())
        self.block = self.evidence["models"]["small"]["clean"]
        self.sample = self.block["governor"]["prefill"]

    def reject(self):
        with self.assertRaises(ValueError) as error:
            evaluate(self.evidence)
        self.assertNotIn(PRIVATE, str(error.exception))

    def test_recompute_reference_and_worst_window_before_rounding(self):
        self.block["paced"]["prefill"]["tok_s"] = 10
        self.sample.update(tok_s=9, gears_fps_windows=[120, 105])
        self.assertEqual(evaluate(self.evidence)["cells"][PROMPT]["decision"], "pass")
        self.sample.update(tok_s=8.999, gears_fps_windows=[120, 0])
        verdict = evaluate(self.evidence)
        self.assertEqual(verdict["historical"]["decision"], "fail")
        self.assertEqual(verdict["cells"][PROMPT]["reasons"], ["speed_below_bar", "fps_below_bar"])
        self.assertEqual(verdict["safety"]["gpu_timeouts"], 2)

    def test_missing_and_extra_fields(self):
        e = self.evidence
        for obj, key in ((e, "safety"), (e["models"], "mid"), (e["models"]["small"], "scroll"),
                         (self.block, "governor stream"), (self.block, "off"),
                         (self.block["governor"], "decode"), (self.sample, "gears_fps_windows")):
            with self.subTest(key=key):
                value = obj.pop(key)
                self.reject()
                obj[key] = value
                obj[PRIVATE] = value
                self.reject()
                del obj[PRIVATE]

    def test_unknown_source_policy_or_private_metadata(self):
        e = self.evidence
        for obj, key, value in ((e, "input_sha256", "0" * 64), (e, "input_sha256", []),
                                (e, "policy_version", PRIVATE), (e, "pattern", [3000, False, 0]),
                                (e["bars"], "prefill", ["paced", 0.8, 105.0]),
                                (e["bars"], "decode", ["paced", 0.9, 110.0]),
                                (e["safety"], "gpu_timeouts", 0), (e, "citations", [PRIVATE]),
                                (e["conditions"], "detail", PRIVATE),
                                (e["workload"]["requests"]["small"], "model", PRIVATE)):
            with self.subTest(key=key):
                original = obj[key]
                obj[key] = value
                self.reject()
                obj[key] = original

    def test_invalid_measurements_and_undefined_share(self):
        for windows in (None, [], [True], [120, -1], [PRIVATE], [float("nan")], [float("inf")]):
            self.sample["gears_fps_windows"] = windows
            self.reject()
        self.sample["gears_fps_windows"] = [120]
        for speed in (False, -1, None, PRIVATE, 10 ** 400, float("nan"), float("inf")):
            self.sample["tok_s"] = speed
            self.reject()
        self.sample["tok_s"] = 100
        for base in (0, 1e-310):
            self.block["paced"]["prefill"]["tok_s"] = base
            self.reject()


if __name__ == "__main__":
    unittest.main()
