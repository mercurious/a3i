"""C3 live and offline WLV_TRACE reader. Require actual hardware presentation
measurements, a stable approved refresh and coverage of each Gate 2 phase.
"""
from array import array
from bisect import bisect_left, bisect_right
import os
from pathlib import Path


class Feedback:
    def __init__(self, raw, hz):
        self.raw = raw
        self.hz = hz
        self.ticks = array("Q")
        self.refresh = None

    def collect(self, now=None):
        """Read a binary trace. Only a still-running producer can have a partial last row."""
        while line := self.raw.readline(128):
            if not line.endswith(b"\n"):
                if now is None or len(line) == 128:
                    raise RuntimeError("truncated wp_presentation feedback")
                self.raw.seek(-len(line), os.SEEK_CUR)
                break
            try:
                t, refresh, sequence, flags = map(int, line.split())
            except ValueError as exc:
                raise RuntimeError("malformed wp_presentation feedback") from exc
            # presentation-time.xml: HW_CLOCK and HW_COMPLETION exclude
            # software timestamps and timer-based guesses at scanout.
            if not 0 <= sequence < 1 << 64 or not 0 <= flags < 1 << 32 or flags & 6 != 6:
                raise RuntimeError("missing hardware wp_presentation timestamp or completion")
            if (not 0 < t < 1 << 64 or not 0 < refresh < 1 << 32 or round(1e9 / refresh) != self.hz or
                    self.refresh not in (None, refresh)):
                raise RuntimeError("invalid or changed wp_presentation refresh")
            if self.ticks and not 0 < t - self.ticks[-1] <= 1_000_000_000:
                raise RuntimeError("non-monotonic or interrupted wp_presentation feedback")
            self.refresh = refresh
            self.ticks.append(t)
        if now is not None and self.ticks and not 0 <= now() - self.ticks[-1] <= 1_000_000_000:
            raise RuntimeError("stale or wrong-clock wp_presentation feedback")
        # wlvsync.c checks CLOCK_MONOTONIC on startup after 30 timestamps.
        if now is None and len(self.ticks) <= 30:
            raise RuntimeError("incomplete wp_presentation startup")
        return len(self.ticks) > 30

    def phase(self, start, end):
        """A gap intersecting the phase boundary counts on both sides:
        neither phase may hide a stall at the transition.
        """
        ticks = self.ticks
        if (not ticks or not ticks[0] <= start < end <= ticks[-1] or
                bisect_right(ticks, end) - bisect_left(ticks, start) < 2):
            raise RuntimeError("wp_presentation does not cover the phase")
        first, last = bisect_right(ticks, start) - 1, bisect_left(ticks, end)
        n = last - first
        longest = late = 0
        for i in range(first, last):
            gap = ticks[i + 1] - ticks[i]
            longest = max(longest, gap)
            late += 2 * gap > 3 * self.refresh
        return dict(source="wp_presentation", raw=Path(self.raw.name).name, start_ns=start, end_ns=end,
                    intervals=n, refresh_ns=self.refresh, fps=n * 1e9 / (ticks[last] - ticks[first]),
                    late_pct=100 * late / n, max_gap_ms=longest / 1e6)
