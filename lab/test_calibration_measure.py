"""python3 lab/test_calibration_measure.py: replay only, no probes or services.

Reject missing presentation coverage and partial work, including stale
feedback and a stall exactly where prompt and generation meet.
"""
import gzip
import io
from pathlib import Path
import unittest

from calibration_feedback import Feedback
from calibration_measure import _completion


class Presentations(unittest.TestCase):
    def test_wayland_archive(self):
        archive = Path(__file__).parent / "results/b7/qwen38-queue/frames.gz"
        with gzip.open(archive) as raw:
            frames = Feedback(raw, 120)
            frames.collect()
            first = frames.phase(21035314522000, 21035372856000)
            self.assertEqual(first["intervals"], 7)
            self.assertAlmostEqual(first["fps"], 7e9 / 58334000)
            self.assertEqual(first["max_gap_ms"], 8.337)
            self.assertEqual(first["raw"], "frames.gz")
            # The prompt's 100 ms stall, not es2gears' five-second rate.
            prompt = frames.phase(21048867632000, 21063076771000)
            self.assertEqual(prompt["max_gap_ms"], 100.019)
            self.assertLess(prompt["fps"], 80)

    def test_boundary_stall_and_strict_late_cutoff(self):
        period = 8_333_334
        cutoff = 3 * period // 2
        start = 32 * period
        split = start + cutoff + period
        end = split + 2 * period
        ticks = [i * period for i in range(1, 33)] + [start + cutoff, split + period, end]
        raw = io.BytesIO(b"".join(f"{t} {period} 0 7\n".encode() for t in ticks))
        raw.name = "block.txt"
        frames = Feedback(raw, 120)
        frames.collect()
        for phase in (frames.phase(start, split), frames.phase(split, end)):
            self.assertEqual(phase["late_pct"], 50)
            self.assertEqual(phase["max_gap_ms"], 2 * period / 1e6)
        for a, b in ((0, start), (split, end + 1), (split, split + period)):
            with self.assertRaisesRegex(RuntimeError, "cover"):
                frames.phase(a, b)

    def test_cannot_substitute_a_clock_or_fill_a_gap(self):
        prefix = b"1000000000 16666667 0 7\n"
        for row in (b"1016666667 16666667 0 1\n", b"1016666667 0 0 7\n", b"1016666667 8333333 0 7\n",
                    b"1016666667 16666666 0 7\n", prefix, b"2000000001 16666667 0 7\n", b"bad\n"):
            with self.subTest(row=row), self.assertRaises(RuntimeError):
                Feedback(io.BytesIO(prefix + row), 60).collect(lambda: int(row.split()[0]))
        for clock in (999_999_999, 2_000_000_001):
            with self.assertRaisesRegex(RuntimeError, "clock"):
                Feedback(io.BytesIO(prefix), 60).collect(lambda: clock)
        with self.assertRaisesRegex(RuntimeError, "truncated"):
            Feedback(io.BytesIO(prefix.rstrip()), 60).collect()


class EqualWork(unittest.TestCase):
    def test_missing_ids_and_uncounted_work(self):
        times = dict(prompt_n=10, predicted_n=2, cache_n=0, prompt_ms=20, predicted_ms=100,
                     prompt_per_second=500, predicted_per_second=20)
        reply = dict(tokens=[20, 31], stop_type="limit", truncated=False, timings=times, content="same text")
        one = _completion(reply, 10, 2)
        two = _completion(dict(reply, tokens=[31, 20]), 10, 2)
        self.assertNotEqual(one["tokens_sha256"], two["tokens_sha256"])
        self.assertFalse({"tokens", "content"} & one.keys())
        for change in (dict(tokens=None), dict(tokens=[20]), dict(tokens=[20, True]), dict(truncated=True),
                       dict(timings=dict(times, cache_n=1)), dict(timings=dict(times, predicted_n=1)),
                       dict(timings=dict(times, predicted_per_second=0)), dict(timings=dict(times, prompt_ms=None))):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                _completion(dict(reply, **change), 10, 2)


if __name__ == "__main__":
    unittest.main()
