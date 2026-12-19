#!/usr/bin/env python3
"""B7: python3 b7_stats.py LABEL    results/b7/LABEL/{smoke,stats}.json

One uncached request, one slot, no speculation. Queue calls, waits and
intervening host time are disjoint. Fence observation is not GPU time.
Require control agreement, presentations in all three phases and two
whole five-second es2gears windows generating. No speed or FPS bar.
"""
from bisect import bisect_right
from collections import Counter, defaultdict
import gzip
from itertools import pairwise
import json
import re
import sys

import b7_cdm
import run
from waitstats import LONG, cadence, feedback, intervals, timing


COMPUTE = ('stock', 'fine', 'paced')
PATHS = (*COMPUTE, 'transfer', 'empty', 'event')
FIELDS = ('nbuf', 'dispatches', 'workgroups', 'vector', 'matrix', 'attention', 'cooperative')
WAITS = dict(almost='sleep', final='spin', pace='block', buffer='block')


class Activity:
    def __init__(self):
        self.widths = []
        self.graphs = defaultdict(list)
        self.calls = defaultdict(Counter)
        self.reasons = defaultdict(Counter)
        self.spans = []
        self.to_wait = defaultdict(list)
        self.to_observation = defaultdict(list)

    def summary(self):
        host = defaultdict(list)
        for a, b, label in self.spans:
            host[label].append(b - a)
        return dict(widths=self.widths, graphs={k: timing(v) for k, v in self.graphs.items()},
                    submits=self.calls, reasons=self.reasons, host={k: timing(v) for k, v in host.items()},
                    waits={k: dict(mode=WAITS[k], return_to_wait=timing(v),
                                   return_to_observation=timing(self.to_observation[k]))
                           for k, v in self.to_wait.items()})


def queue(path, row, steps=None):
    t = row['request']['timings']
    prompt, decode, other = Activity(), Activity(), Activity()
    phase = other
    samples = gid = 0
    last_graph = last_call = None
    fences = {}
    unfenced = False
    previous = last_op = row['start_us']
    with gzip.open(path, 'rt') as f:
        for line in f:
            tag, clock, *args = line.split()
            a = int(clock)
            if not row['start_us'] <= a <= row['end_us']:
                continue
            b = int(args[0]) if tag in ('Q', 'W') else a
            if not previous <= a <= b <= row['end_us']:
                raise ValueError(f'overlapping or incomplete trace at {line}')
            previous = b
            if tag == 'B':
                width, = map(int, args)
                if gid or width <= 0 or (samples and (width != 1 or len(decode.widths) != samples - 1)):
                    raise ValueError(f'unexpected microbatch at {line}')
                phase = decode if samples else prompt
                if not phase.widths:
                    phase.start = last_op = a
                phase.widths.append(width)
                if samples:
                    if steps is not None:
                        steps.append(dict(start=a, calls=[], waits=[]))
                    vectors = decode.calls['stock']['vector']
                    finals = len(decode.to_wait.get('final', ()))
            elif tag == 'T':
                n, = map(int, args)
                if (gid or fences or unfenced or phase is other or n != samples + 1
                        or len(decode.widths) != samples):
                    raise ValueError(f'unsynchronized or unexpected sample at {line}')
                if samples and (decode.calls['stock']['vector'] == vectors
                                or len(decode.to_wait.get('final', ())) == finals):
                    raise ValueError(f'missing stock vector dispatches or final wait at sample {n}')
                if steps is not None and samples:
                    steps[-1]['end'] = a
                samples = n
                phase.end = a
                if n in (1, t['predicted_n']):
                    phase = other
            elif tag == 'G':
                ident, stock = map(int, args)
                if (gid or ident <= 0 or stock not in (0, 1)
                        or (last_graph is not None and ident != last_graph + 1)):
                    raise ValueError(f'missing or invalid graph at {line}')
                last_graph = gid = ident
                opened = a
            elif tag == 'E':
                ident, = map(int, args)
                if not gid or ident != gid:
                    raise ValueError(f'unmatched graph return at {line}')
                phase.graphs['light' if stock else 'heavy'].append(a - opened)
                gid = 0
            elif tag in ('Q', 'W'):
                # Include gaps after unfenced compute until a covering queue fence,
                # then until its wait returns. Don't double count overlapping fences
                # (notably almost and final) or infer completion from graph return.
                if (unfenced or fences) and last_op < a:
                    phase.spans.append((last_op, a, 'between'))
                last_op = b
                sid = int(args[1])
                if tag == 'Q':
                    _, _, graph, kind, reason, fence, *values = args
                    counts = dict(zip(FIELDS, map(int, values), strict=True))
                    if sid <= 0 or (last_call is not None and sid != last_call + 1):
                        raise ValueError(f'missing or out-of-order submit at {line}')
                    last_call = sid
                    if (int(graph) != gid or kind not in PATHS
                            or (kind in COMPUTE and (not gid or (kind == 'stock') != stock))
                            or (kind == 'empty') != (counts['nbuf'] == 0)
                            or (kind == 'paced') != (fence == 'pace')
                            or (fence == 'final' and kind != 'empty')
                            or min(counts.values()) < 0
                            or counts['cooperative'] != (counts['matrix'] if row['variant'] == 'coop8' else 0)
                            or counts['vector'] + counts['matrix'] + counts['attention'] > counts['dispatches']
                            or (counts['dispatches'] and (not counts['workgroups'] or kind == 'empty'))):
                        raise ValueError(f'invalid submit or unexpected shader path at {line}')
                    if steps is not None and phase is decode:
                        steps[-1]['calls'].append((a, b, sid, kind))
                    phase.calls[kind].update(counts, n=1)
                    phase.reasons[kind][reason] += 1
                    if kind in COMPUTE:
                        unfenced = True
                    if fence != 'none':
                        if fence not in WAITS:
                            raise ValueError(f'unknown fence at {line}')
                        fences[sid] = (fence, b)
                        if fence != 'buffer':
                            unfenced = False
                    label = 'queue.' + kind
                else:
                    _, _, kind = args
                    if sid not in fences or fences[sid][0] != kind:
                        raise ValueError(f'unmatched fence wait at {line}')
                    _, submitted = fences.pop(sid)
                    if steps is not None and phase is decode:
                        steps[-1]['waits'].append((sid, kind, b))
                    phase.to_wait[kind].append(a - submitted)
                    phase.to_observation[kind].append(b - submitted)
                    label = 'wait.' + kind
                phase.spans.append((a, b, label))
            else:
                raise ValueError(f'unknown trace record at {line}')

    if gid or fences or unfenced or phase is not other:
        raise ValueError('incomplete queue trace')
    if (t['cache_n'] or not prompt.widths or sum(prompt.widths) != t['prompt_n']
            or samples < 2 or samples != t['predicted_n'] or len(decode.widths) != samples - 1):
        raise ValueError('microbatches or samples disagree with uncached request')
    phases = prompt, decode, other
    pace = sum(len(p.to_wait.get('pace', ())) for p in phases)
    light = sum(len(p.graphs.get('light', ())) for p in phases)
    if (pace, light) != (row['submits'], row['light_graphs']):
        raise ValueError(f'trace differs from control: {pace} pace waits, {light} light graphs')
    if (not prompt.graphs.get('heavy') or not prompt.to_wait.get('pace')
            or any(not sum(v[k] for path, v in prompt.calls.items() if path in COMPUTE)
                   for k in ('matrix', 'attention'))):
        raise ValueError('missing prompt graph, synchronization, matrix or attention dispatches')
    if not decode.graphs.get('light'):
        raise ValueError('missing decode light graph')
    return prompt, decode, dict(samples=samples, pace_waits=pace, light_graphs=light, other=other.summary())


def rates(c):
    n = c['due']
    return dict(due=n, late=c['late'], long=c['long'], late_pct=100 * c['late'] / n if n else None,
                long_pct=100 * c['long'] / n if n else None)


def associate(spans, gaps):
    # One expected refresh per pair. Keep leads before the first call and
    # after the last observation in the denominator, even across phase edges.
    starts = [a for a, _, _ in spans]
    out = {}
    for lead in (0, 4000, 8333, 50000):
        counts = defaultdict(Counter)
        for due, _, ratio in gaps:
            t = due - lead
            i = bisect_right(starts, t) - 1
            label = spans[i][2] if i >= 0 and t < spans[i][1] else 'outside'
            c = counts[label]
            c['due'] += 1
            c['late'] += ratio > 1.5
            c['long'] += ratio > LONG
        outside = counts.pop('outside', Counter())
        inside = Counter()
        for c in counts.values():
            inside.update(c)
        out[lead] = dict(inside=rates(inside), outside=rates(outside),
                         inside_by_kind={k: rates(c) for k, c in counts.items()})
    return out


def read_frames(path, row):
    frames = feedback(path)
    if not frames or any(period <= 0 for _, period, _, _ in frames):
        raise ValueError('missing feedback or invalid period')
    if row['idle_end_us'] > row['start_us'] or any(a[0] >= b[0] for a, b in pairwise(row['gears'])):
        raise ValueError('idle overlaps request or es2gears windows out of order')
    return frames, dict(refresh_ns=sorted({f[1] for f in frames}), flags=sorted({f[3] for f in frames}),
                        sequence_nonzero=sum(f[2] != 0 for f in frames))


def phase_frames(frames, gears, name, start, end):
    gaps = intervals(frames, start, end)
    if not gaps:
        raise ValueError(f'no complete presentation intervals in {name}')
    fps = [fps for at, secs, fps in gears if secs >= 5 and start / 1e6 + secs <= at <= end / 1e6]
    if name == 'decode' and len(fps) < 2:
        raise ValueError('need two whole five-second es2gears windows in decode')
    return gaps, dict(start_us=start, end_us=end, gears_fps_windows=fps, presentations=cadence(gaps))


def analyze(directory, row):
    steps = [] if row['variant'] == 'coop8' else None
    prompt, decode, out = queue(directory / 'queue.gz', row, steps)
    frames, info = read_frames(directory / 'frames.gz', row)
    out.update(info)
    idle = Activity()
    idle.start, idle.end = row['idle_start_us'], row['idle_end_us']
    for name, p in (('idle', idle), ('prompt', prompt), ('decode', decode)):
        gaps, phase = phase_frames(frames, row['gears'], name, p.start, p.end)
        out[name] = dict(p.summary(), **phase, by_lead_us=associate(p.spans, gaps))
    if steps is not None:
        out['cdm'] = b7_cdm.analyze(directory / 'cdm.gz', steps, frames)
    return out


def report(row):
    out = analyze(run.RES, row)
    run.save('stats', out)
    print(out['pace_waits'], 'paced waits,', out['light_graphs'], 'light graphs; both match control')
    if 'cdm' in out:
        cdm = out['cdm']
        print('Decode command wall:', cdm['command_wall'], 'between:', cdm['between'])
        print('Probe intervals by predicted refresh:', dict(cdm['presentations']))
    for name in ('idle', 'prompt', 'decode'):
        phase = out[name]
        stock = phase['submits'].get('stock', {})
        print(f"{name}: {stock.get('n', 0)} stock submits, {stock.get('dispatches', 0)} dispatches, "
              f"{phase['gears_fps_windows']} whole-window FPS")
        for label in ('inside', 'outside'):
            r = phase['by_lead_us'][0][label]
            print(f"  {label}: {r['late']} late, {r['long']} long / {r['due']} intervals")


if __name__ == '__main__':
    if len(sys.argv) != 2 or not re.fullmatch(r'[\w-]+', sys.argv[1]):
        sys.exit(__doc__)
    run.RES = run.LAB / 'results/b7' / sys.argv[1]
    row, = json.loads((run.RES / 'smoke.json').read_text())['runs']
    report(row)
