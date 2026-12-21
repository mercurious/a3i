"""python3 lab/test_calibrate.py: Gate 2 replay against §4.12, §4.14 and §4.19.

Check the original cells and both inclusive bars without a live gate.
All changes to the observations and stored verdict are in memory.
"""
import json
from pathlib import Path
import unittest

from calibrate import replay

RESULTS = Path(__file__).with_name("results")
PROMPT = "small/clean/governor/prefill"


class Archives(unittest.TestCase):
    def test_recorded_gates(self):
        routes = ("governor", "governor stream")
        scroll = {f"{m}/scroll/{r}/decode" for m in ("small", "qwen") for r in routes}
        gemma = {f"small/{d}/{r}/decode" for d in ("clean", "scroll") for r in routes}
        for name, hz, timeouts, misses in (("gate2.json", 120, 2, set()),
                                           ("air/2026-12-10/gate2.json", 60, 0, scroll),
                                           ("air/gate2.json", 60, 0, gemma)):
            with self.subTest(name=name):
                report = replay((RESULTS / name).read_bytes())
                notes = report["run_notes"]
                self.assertEqual(notes["refresh_hz"], hz)
                self.assertEqual(notes["safety"]["gpu_timeouts"], timeouts)
                self.assertEqual(report["historical"]["passed"], 16 - len(misses))
                self.assertEqual(report["historical"]["decision"], "fail" if misses else "pass")
                self.assertEqual({k: c["reasons"] for k, c in report["cells"].items() if c["decision"] != "pass"},
                                 {k: ["speed_below_bar"] for k in misses})
                self.assertEqual(report["cross_check"], dict(overall_match=True, matched_cells=16,
                                                             mismatches={}, unchecked=[], stored_only=[]))


class ChangedEvidence(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((RESULTS / "gate2.json").read_bytes())
        self.block = self.data["models"]["small"]["clean"]
        self.prompt = self.block["governor"]["prefill"]

    def report(self):
        return replay(json.dumps(self.data).encode())

    def test_missing_reference(self):
        del self.block["paced"]
        report = self.report()
        self.assertEqual(report["historical"]["decision"], "unknown")
        self.assertEqual(report["historical"]["unknown"], 2)
        cell = report["cells"][PROMPT]
        self.assertIsNone(cell["share"])
        self.assertEqual(cell["reasons"], ["missing_reference_speed"])
        self.assertIsNotNone(cell["min_fps"])

    def test_absent_window_is_not_zero_fps(self):
        del self.prompt["gears_fps_windows"]
        for windows in (None, [], [120, None]):
            if windows is not None:
                self.prompt["gears_fps_windows"] = windows
            cell = self.report()["cells"][PROMPT]
            self.assertEqual(cell["decision"], "unknown")
            self.assertIsNone(cell["min_fps"])
            self.assertEqual(cell["reasons"], ["missing_frame_window"])
        self.prompt["gears_fps_windows"] = [120, 0]
        cell = self.report()["cells"][PROMPT]
        self.assertEqual(cell["decision"], "fail")
        self.assertEqual(cell["reasons"], ["fps_below_bar"])

    def test_stored_flags_do_not_decide_or_carry_notes_to_new_bytes(self):
        self.data["verdict"]["pass"] = False
        self.data["verdict"]["cases"][PROMPT]["pass"] = False
        report = self.report()
        self.assertEqual(report["historical"]["passed"], 16)
        self.assertFalse(report["cross_check"]["overall_match"])
        self.assertEqual(report["cross_check"]["mismatches"], {PROMPT: ["pass"]})
        self.assertIsNone(report["run_notes"])

    def test_bars_are_inclusive_before_rounding(self):
        self.block["paced"]["prefill"]["tok_s"] = 10
        self.prompt.update(tok_s=9, gears_fps_windows=[120, 105])
        self.assertEqual(self.report()["cells"][PROMPT]["decision"], "pass")
        self.prompt["tok_s"] = 8.999  # Still 0.900 to three decimal places.
        cell = self.report()["cells"][PROMPT]
        self.assertEqual(cell["decision"], "fail")
        self.assertEqual(cell["reasons"], ["speed_below_bar"])

    def test_missing_bar_and_route_do_not_reduce_the_matrix(self):
        del self.data["verdict"]["bars"]["decode"]
        del self.block["governor"]
        report = self.report()
        self.assertEqual(report["historical"]["unknown"], 9)
        self.assertEqual(report["cells"][PROMPT]["decision"], "unknown")
        self.assertIsNone(report["cross_check"]["overall_match"])


if __name__ == "__main__":
    unittest.main()
