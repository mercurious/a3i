#!/usr/bin/env python3
"""Join waits.py's paced submissions to wp_presentation, both CLOCK_MONOTONIC.

    python3 waitstats.py <name>    results/waits/<name>-stats.json

No pass bar. The frame belongs to the probe surface, not to es2gears. Attribute
one opportunity per presentation interval, not a guessed integer number of
missed refreshes. No claim about preemption or individual GPU execution times.
"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, namedtuple
import gzip
from itertools import groupby, pairwise
import json
import statistics
import sys

import run
from waits import RES


Submit = namedtuple('Submit', 'start us kind single')
# The unloaded trace already has a mode at 2.5 periods. Count the gaps
# beyond it separately, halfway from 2.5 to 3 periods.
LONG = 2.75


def timing(values):
    v = sorted(values)
    return dict(n=len(v), seconds=round(sum(v) / 1e6, 4), median_us=statistics.median(v),
                p95_us=v[int(0.95 * len(v))], max_us=v[-1], ge8=sum(x >= 8000 for x in v),
                ge16=sum(x >= 16000 for x in v))


def queue(path, r):
    """Record the work issued since the last fence, not how much was left.
    F dispatches followed by S were sent unwaited; the rest are in P itself.
    Don't carry a graph's tail across its uninstrumented synchronization.
    """
    groups = Counter()
    leads, calls, spans = [], [], []
    rows = []
    with gzip.open(path, 'rt') as f:
        active = False
        for line in f:
            tag, *args = line.split()
            if tag == 'G':
                start = int(args[0])
                active = r['start_us'] <= start < r['end_us']
                if start >= r['end_us']:
                    break
                head = cells = width = 0
                fine, sent, times = [], [], []
                first = len(rows)
            elif not active:
                continue
            elif tag == 'A':
                head, n, kv = map(int, args)
                width = max(width, n)
                cells = max(cells, kv)
            elif tag == 'F':
                # Ignore the layer-dependent tensor name, retain op, shape,
                # FLOPs, pipeline and grid. Several dispatches can be one op.
                fine.append(tuple(args[-7:]))
            elif tag == 'S':
                times.append(int(args[0]))
                sent.append(tuple(fine))
                fine = []
            elif tag == 'P':
                t, call, us = map(int, args[:3])
                items = args[3:]
                single = False
                if not items:
                    group = (*sent, tuple(fine))
                    window = any(d[-2].startswith('flash_attn') and d[1] == '256' for b in group for d in b)
                    kind = 'window-wait' if window else 'other-wait'
                    if us >= 16000:
                        groups[group] += 1
                        calls.append(call)
                        if times:
                            leads.append(t - times[0])
                elif fine or sent:
                    kind = 'mixed'
                elif len(items) == 1 and items[0].startswith('flash_attn_') and head == 512:
                    kind = 'wide'
                    _, part, _, size = items[0].split(':')
                    single = part == size and size != '0'
                else:
                    kind = 'other'
                rows.append(Submit(t, us, kind, single))
                fine, sent, times = [], [], []
            elif tag == 'E' and len(rows) > first:
                spans.append((start, int(args[0]), cells, width))
    if not rows or len(rows) != r['submits'] or any(a.start + a.us > b.start for a, b in pairwise(rows)):
        raise ValueError('missing or overlapping submissions, or count differs from pace control')
    long = dict(n=sum(groups.values()), groups=[dict(n=n, submitted=g[:-1], inline=g[-1])
                                                for g, n in groups.most_common()])
    if calls:
        long['submit_call'] = timing(calls)
    if leads:
        long['first_submit_to_wait'] = timing(leads)
    return rows, spans, long


def feedback(path):
    with gzip.open(path, 'rt') as f:
        frames = [tuple(map(int, line.split())) for line in f]
    if any(b[0] <= a[0] or not a[1] for a, b in pairwise(frames)):
        raise ValueError('expected increasing presentations with a reported period')
    return frames


def intervals(frames, start, end):
    if frames[0][0] > 1000 * start or frames[-1][0] < 1000 * end:
        raise ValueError('feedback does not cover the measurement')
    return [((a[0] + a[1]) / 1000, (b[0] - a[0]) / 1000, (b[0] - a[0]) / a[1])
            for a, b in pairwise(frames) if 1000 * start <= a[0] and b[0] <= 1000 * end]


def cadence(gaps):
    return dict(intervals=len(gaps), fps=round(1e6 / statistics.mean(dt for _, dt, _ in gaps), 2),
                max_ms=round(max(dt for _, dt, _ in gaps) / 1000, 3),
                late=sum(ratio > 1.5 for _, _, ratio in gaps), long=sum(ratio > LONG for _, _, ratio in gaps),
                ms=Counter(round(dt / 1000, 1) for _, dt, _ in gaps))


def associate(rows, gaps):
    """Which host interval contained the next expected refresh? Move the
    sample earlier as a sensitivity check; the compositor starts before scanout.
    """
    starts = [p.start for p in rows]
    result = {}
    for lead in (0, 4000, 8333, 50000):
        counts = defaultdict(Counter)
        for due, _, ratio in gaps:
            t = due - lead
            if t < starts[0]:
                continue
            p = rows[bisect_right(starts, t) - 1]
            label = 'outside'
            if t < p.start + p.us:
                band = '16+' if p.us >= 16000 else '8-16' if p.us >= 8000 else '<8'
                label = f'{p.kind} {band}'
            c = counts[label]
            c['due'] += 1
            c['late'] += ratio > 1.5
            c['long'] += ratio > LONG
        result[lead] = counts
    return result


def trains(rows, frames, start, end):
    """Consecutive wide-head submits. Require both actual presentations to
    fall inside submits of the train, not just the predicted refresh. Count
    every intersecting submit in full against the budget.
    """
    lengths, parts, breaks = [], [], []
    counts = Counter()
    for wide, group in groupby(rows, lambda p: p.kind == 'wide'):
        if not wide:
            continue
        seq = list(group)
        lengths.append(seq[-1].start + seq[-1].us - seq[0].start)
        parts.append(len(seq))
        breaks.extend(b.start - a.start - a.us for a, b in pairwise(seq))
    if not parts:
        return {}
    starts = [p.start for p in rows]
    for a, b in pairwise(frames):
        left, right = a[0] / 1000, b[0] / 1000
        if left < start or right > end or b[0] - a[0] <= LONG * a[1]:
            continue
        i, j = bisect_right(starts, left) - 1, bisect_right(starts, right) - 1
        if i < 0 or left >= rows[i].start + rows[i].us or right >= rows[j].start + rows[j].us:
            continue
        seq = rows[i:j+1]
        if all(p.kind == 'wide' for p in seq):
            counts['wide'] += 1
            counts['wide_under_8'] += all(p.us < 8000 for p in seq)
            counts['single_rounds'] += all(p.single for p in seq)
        elif all(p.kind.endswith('-wait') for p in seq):
            counts['wait'] += 1
    return dict(n=len(parts), median_parts=statistics.median(parts), median_ms=statistics.median(lengths) / 1000,
                median_break_us=statistics.median(breaks) if breaks else None, contained_long=counts)


def analyze(rows, frames, start, end):
    times = defaultdict(list)
    for p in rows:
        times[p.kind].append(p.us)
        if p.single:
            times['wide-single'].append(p.us)
        if p.kind.endswith('-wait') and p.us >= 16000:
            times['wait-16+'].append(p.us)
    gaps = intervals(frames, start, end)
    return dict(start_us=start, end_us=end, submissions={k: timing(v) for k, v in times.items()},
                presentations=cadence(gaps), by_lead_us=associate(rows, gaps),
                trains=trains(rows, frames, start, end))


def main(name):
    run.RES = RES
    data = json.loads((RES / f'{name}.json').read_text())
    frames = feedback(RES / f'{name}.frames.gz')
    out = dict(idle=cadence(intervals(frames, data['idle_start_us'] + 1000000, data['idle_end_us'])),
               refresh_ns=sorted({f[1] for f in frames}), flags=sorted({f[3] for f in frames}),
               sequence_nonzero=sum(f[2] != 0 for f in frames), rounds=[])
    for r in data['rounds']:
        rows, spans, long = queue(RES / f'{name}.queue.gz', r)
        start, end = spans[0][0], spans[-1][1]
        result = analyze(rows, frames, start, end)
        # The display can present while the server is waiting on its fence.
        long['presentations_inside'] = Counter(
            bisect_left(frames, ((p.start + p.us) * 1000,)) - bisect_left(frames, (p.start * 1000,))
            for p in rows if p.kind.endswith('-wait') and p.us >= 16000)
        result.update(long_waits=long, graphs=len(spans), tokens=sum(s[3] for s in spans))
        for lo, hi in ((0, 8192), (8192, 16384), (16384, 24576), (24576, 32768)):
            block = [s for s in spans if lo < s[2] <= hi]
            if block:
                a, b = block[0][0], block[-1][1]
                result[f'to_{hi}'] = analyze([p for p in rows if a <= p.start < b], frames, a, b)
        out['rounds'].append(result)
        print(result['graphs'], 'graphs,', result['tokens'], 'tokens,', len(rows), 'submits,',
              long['n'], 'waits >= 16 ms,', result['presentations']['fps'], 'presentations/s')
    run.save(f'{name}-stats', out)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
