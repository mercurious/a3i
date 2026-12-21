"""python3 lab/test_calibration_runtime.py: C3 admission edges, no machine setup.

Use recorded worker arguments and in-memory status documents only. Reject
late overrides, incomplete idle observations and mismatched model settings.
"""
import json
from pathlib import Path
import unittest

import calibration_runtime as runtime


class Admission(unittest.TestCase):
    def test_idle_requires_both_observations(self):
        history = dict(instance=29, last=7, active=[])
        unloaded = dict(status=dict(value="unloaded"))
        self.assertEqual(runtime._idle(history, dict(data=[unloaded])), (29, 7))
        for invalid in (dict(history, active=[dict(request=8)]), dict(history, last=False),
                        dict(history, instance=None), dict(instance=29, last=7)):
            with self.assertRaises(RuntimeError):
                runtime._idle(invalid, dict(data=[unloaded]))
        for other in ("loading", "loaded", "sleeping", "unknown"):
            with self.assertRaises(RuntimeError):
                runtime._idle(history, dict(data=[unloaded, dict(status=dict(value=other))]))

    def test_effective_placement_and_duplicate_overrides(self):
        # The archived lab's explicit log verbosity isn't in the installed unit.
        path = Path(__file__).parent / "results/b7/route-router/route.json"
        data = json.loads(path.read_text())
        worker = next(r for r in data["runs"] if r["name"] == "greedy-stock")["workers"][0]
        args = worker["args"]
        i = args.index("--log-verbosity")
        args = args[:i] + args[i+2:]
        root = Path(args[0]).parents[3]
        name = worker["model"]
        model, slots = args[args.index("--model") + 1], args[args.index("--slot-save-path") + 1]
        config = dict(context=65536, placement=dict(ngl=0, b=4096, ub=4096, t=6, tb=4))
        self.assertEqual(runtime._worker_args(args, root, config, name, model, slots), int(args[args.index("--port") + 1]))
        self.assertEqual(runtime._worker_args(worker["args"], root, config, name, model, slots, private=True),
                         int(args[args.index("--port") + 1]))
        with self.assertRaises(RuntimeError):
            runtime._worker_args(args, root, config, name, model, slots, private=True)
        for extra in (["--model", model], ["--threads", "5"], ["--spec-type", "draft-mtp"]):
            with self.assertRaises(RuntimeError):
                runtime._worker_args(args + extra, root, config, name, model, slots)
        for changed in (dict(config, context=32768), dict(config, placement=dict(config["placement"], ub=3072))):
            with self.assertRaises(RuntimeError):
                runtime._worker_args(args, root, changed, name, model, slots)
        # Under 12 GiB the installed worker reads lookup tables lazily; neither side may differ alone.
        lazy = dict(config, lazy=True)
        self.assertEqual(runtime._worker_args(args + ["--lazy-mode", "on"], root, lazy, name, model, slots),
                         int(args[args.index("--port") + 1]))
        for one_sided in ((args, lazy), (args + ["--lazy-mode", "on"], config), (args + ["--lazy-mode", "off"], lazy)):
            with self.assertRaises(RuntimeError):
                runtime._worker_args(one_sided[0], root, one_sided[1], name, model, slots)


if __name__ == "__main__":
    unittest.main()
