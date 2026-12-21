"""b7_queue.py LABEL --cdm --cycle; python3 b7_cycle.py LABEL offline.

Require a matching full socket send for each terminal event and the same
presentations and phase counts as b7_stats. Discards and outstanding updates
aren't presentations. No speed bar or assumption about KWin's deadline.
"""
from collections import Counter, defaultdict
import gzip
from itertools import pairwise
import json
import re
import statistics
import subprocess
import sys

import run
from waitstats import LONG, feedback

PROBE = run.LAB.parent / 'deps/b7/cycle/frames'


def build():
    patch = run.LAB / 'perop/b7-cycle.patch'
    src = PROBE.with_suffix('.c')
    PROBE.parent.mkdir(exist_ok=True)
    subprocess.run(['patch', '--batch', '--fuzz=0', '-o', src, run.LAB / 'wlvsync.c', '-i', patch], check=True)
    cmd = ['gcc', '-O2', '-DWLV_TRACE', '-I.', '-Iproto', '-Wl,--export-dynamic', '-o', str(PROBE), str(src),
           'proto/xdg-shell-protocol.c', 'proto/presentation-time-protocol.c', '-lwayland-client', '-lpthread', '-ldl']
    subprocess.run(cmd, cwd=run.LAB, check=True)
    return dict(build=cmd, patch=run.sha256(patch), source=run.sha256(src), probe=run.sha256(PROBE))


def join(lines, frames):
    updates, shown = {}, []
    for line in lines:
        tag, key, *values = line.split()
        i = int(key)
        numbers = list(map(int, values))
        if tag == 'Q':
            parent, callback, raw_ms, queued = numbers
            if (i != len(updates) + 1 or parent != i - 1 or callback > queued or
                    (not parent and (callback or raw_ms)) or (parent and not 0 < updates[parent]['sent'] <= callback)):
                raise ValueError(f'invalid frame callback: {line}')
            # The callback that *starts* this update acknowledges the previous
            # commit. Keep its receipt even if this next update is discarded.
            if parent:
                updates[parent]['callback_received'] = callback
            updates[i] = dict(id=i, callback=callback, queued=queued, sent=0, outcome='pending')
            continue
        u = updates[i]
        if tag == 'S':
            start, end = numbers
            if u['sent'] or not u['queued'] <= start <= end:
                raise ValueError(f'invalid socket drain: {line}')
            u.update(send=start, sent=end)
            continue
        if tag not in ('P', 'D') or u['outcome'] != 'pending' or not 0 < u['sent'] <= numbers[-1]:
            raise ValueError(f'invalid presentation feedback: {line}')
        u.update(outcome=tag, received=numbers[-1])
        if tag == 'D':
            receipt, = numbers
            continue
        at, receipt = numbers
        stamp, period, _, _ = frames[len(shown)]
        if at != stamp or not u['send'] <= at <= receipt or (shown and i <= shown[-1]['id']):
            raise ValueError(f'presentation differs from frames or not ordered: {line}')
        u.update(at=at, period=period)
        shown.append(u)
    if not shown or len(shown) != len(frames):
        raise ValueError('cycle and presentation counts differ')
    return shown, dict(queued=len(updates), sent=sum(bool(u['sent']) for u in updates.values()),
                       outcomes=Counter(u['outcome'] for u in updates.values()))


def distribution(ns):
    v = sorted(ns)
    return dict(zip(('min', 'median', 'p95', 'max'),
                    (round(t / 1e6, 4) for t in (v[0], statistics.median(v), v[int(.95 * len(v))], v[-1]))))


def phase(shown, bounds):
    groups = defaultdict(list)
    for a, b in pairwise(shown):
        if not bounds['start_us'] * 1000 <= a['at'] < b['at'] <= bounds['end_us'] * 1000:
            continue
        ratio = (b['at'] - a['at']) / a['period']
        groups['long' if ratio > LONG else 'late' if ratio > 1.5 else 'on_time'].append((a, b))
    counts = bounds['presentations']
    if (sum(map(len, groups.values())), len(groups['late']) + len(groups['long']), len(groups['long'])) != (
            counts['intervals'], counts['late'], counts['long']):
        raise ValueError('different denominator from the phase in stats.json')
    result = {}
    for group, pairs in groups.items():
        if not pairs:
            continue
        stages, due = defaultdict(list), Counter()
        for a, b in pairs:
            # The callback for update N triggers N+1. It may arrive before N's presentation.
            when = a['at'] + a['period']
            if b['id'] != a['id'] + 1:
                due['intervening_updates'] += 1
                continue
            key = ('before_callback' if when < b['callback'] else 'drawing' if when < b['queued'] else
                   'buffered' if when < b['send'] else 'sending' if when < b['sent'] else 'sent')
            due[key] += 1
            for name, start, end in (('prior_to_callback', a['at'], b['callback']),
                                     ('callback_to_commit', b['callback'], b['queued']),
                                     ('commit_to_sent', b['queued'], b['sent']),
                                     ('sent_to_display', b['sent'], b['at']),
                                     ('display_to_feedback', b['at'], b['received']),
                                     ('sent_before_due', b['sent'], when)):
                stages[name].append(end - start)
        result[group] = dict(pairs=len(pairs), at_predicted_refresh=due,
                             ms={name: distribution(values) for name, values in stages.items()})
    return result


def report(directory):
    stats = json.loads((directory / 'stats.json').read_text())
    with gzip.open(directory / 'cycles.gz', 'rt') as lines:
        shown, out = join(lines, feedback(directory / 'frames.gz'))
    for name in ('idle', 'prompt', 'decode'):
        out[name] = phase(shown, stats[name])
    (directory / 'cycle.json').write_text(json.dumps(out, indent=1) + '\n')
    print(out['outcomes'], 'at predicted refresh:', {p: {g: v['at_predicted_refresh'] for g, v in out[p].items()}
                                                       for p in ('idle', 'prompt', 'decode')})


if __name__ == '__main__':
    if len(sys.argv) != 2 or not re.fullmatch(r'\w[\w-]*', sys.argv[1]):
        sys.exit(__doc__)
    report(run.LAB / 'results/b7' / sys.argv[1])
