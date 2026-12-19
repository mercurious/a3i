"""B7 native compute timestamps: b7_queue.py LABEL --cdm, b7_stats.py LABEL offline.

Require every decode command to lie in a recorded submit call, a single
ordered stock queue, valid calibration and agreement with existing waits.
Report firmware wall spans, not GPU occupancy or a speed verdict.
"""
from bisect import bisect_right
from collections import Counter, defaultdict, namedtuple
import gzip
import contextlib
from itertools import chain
import json
import os
import subprocess

import run
from waitstats import LONG, intervals, timing

SOURCE = run.LAB / 'b7_cdm.c'
LIB = run.LAB.parent / 'deps/b7/cdm.so'
GUARD = 1_000_000  # ns either side of each projected command edge
Command = namedtuple('Command', 'index queue before device after returned start end')


def instrument(data, spec, expected):
    for key in ('LD_PRELOAD', 'A3I_B7_CDM', 'ASAHI_MESA_DEBUG', 'MESA_VK_ENABLE_SUBMIT_THREAD'):
        if key in os.environ:
            raise RuntimeError(f'unset {key} before native timing')
    prior = run.LAB / 'results/b7'
    trace = json.loads((prior / 'qwen38-queue/smoke.json').read_text())
    driver = json.loads((prior / 'qwen38-speed/speed.json').read_text())['driver']
    if (data['build'] != trace['build'] or expected.get(driver['library']) != driver['sha256']
            or spec['VK_DRIVER_FILES'] != driver['icd']):
        raise RuntimeError('need the §4.62 trace build and §4.66 PR driver')
    # Keep libdrm in global scope for RTLD_NEXT even when the ICD is opened locally.
    cmd = ['gcc', '-std=gnu17', '-O2', '-Wall', '-Wextra', '-Werror', '-fPIC', '-shared', str(SOURCE),
           '-o', str(LIB), '-Wl,--no-as-needed', '-l:libdrm.so.2', '-ldl']
    subprocess.run(cmd, check=True)
    data['cdm'] = dict(build=cmd, source=run.sha256(SOURCE), library=run.sha256(LIB), driver=driver)
    spec.update(LD_PRELOAD=str(LIB), A3I_B7_CDM=str(run.RES / 'cdm'))


@contextlib.contextmanager
def recording():
    # The child allocates its timestamp object at the first load-time submit.
    # R means the native path was actually reached. Only the request gets stamped.
    with (run.RES / 'cdm').open('r+b', buffering=0) as f:
        if f.read() != b'R 1000000000\n':
            raise RuntimeError('native timestamp probe not ready')
        os.pwrite(f.fileno(), b'A', 0)
        try:
            yield
        finally:
            os.pwrite(f.fileno(), b'D', 0)


def commands(path):
    with gzip.open(path, 'rt') as f:
        if f.readline() != 'D 1000000000\n':
            raise ValueError('not a completed nanosecond trace')
        count = previous = 0
        for line in f:
            if line.startswith('E '):
                if count and line == f'E {count}\n' and not f.read(1):
                    return
                break
            fields = line.split()
            if len(fields) != len(Command._fields):
                raise ValueError(f'failed or truncated native record: {line}')
            c = Command(*map(int, fields))
            if (c.index != count or not previous <= c.before <= c.after <= c.returned
                    or not 0 < c.device <= c.start <= c.end):
                raise ValueError(f'invalid native capture at command {count}')
            previous = c.returned
            count += 1
            yield c
    raise ValueError('failed or incomplete native capture')


def match(records, steps):
    """Q spans are truncated µs. Match by containment, never by call index.
    A sync-only queue operation may issue no ioctl; a Q can issue several.
    """
    it = iter(records)
    c = next(it, None)
    while c and c.returned // 1000 < steps[0]['start']:
        c = next(it, None)  # prompt, including its light tail
    for step in steps:
        batch = []
        for a, b, sid, kind in step['calls']:
            n = 0
            while c and c.returned // 1000 <= b:
                if c.before // 1000 < a or kind == 'empty' or c.returned // 1000 == c.before // 1000 == b:
                    raise ValueError(f'no unique enclosing queue call for command {c.index}')
                batch.append((sid, kind, c))
                n += 1
                c = next(it, None)
            if kind == 'stock' and not n:
                raise ValueError(f'missing native command for stock submit {sid}')
        yield batch
    if c is not None:
        raise ValueError(f'unmatched native command {c.index} after decode')


def calibrate(batch, previous):
    # GET_TIME reads the 24 MHz physical counter scaled to ns. For one step
    # use the tightest monotonic bracket. A single offset preserves all raw
    # device differences; do not smooth out or clip a negative gap.
    best = min((c for _, _, c in batch), key=lambda c: c.after - c.before)
    width = best.after - best.before
    if width > 50_000:
        raise ValueError('no calibration bracket within 50 us')
    offset = (best.before + best.after) // 2 - best.device
    for c in chain((previous,), (c for _, _, c in batch)):
        if c is None:
            continue
        # Assumption, not an OS guarantee: <= 2,000 ppm relative slew, with
        # 2 physical ticks for quantization. Reject inconsistent brackets.
        margin = width // 2 + abs(c.device - best.device) // 500 + 84
        projected = c.device + offset
        if not c.before - margin <= projected <= c.after + margin:
            raise ValueError('inconsistent physical and monotonic clocks')
    return best, offset


def associate(spans, gaps):
    """One predicted refresh per complete feedback pair, as in §4.62.
    Label only a full guard band in one command or one intra-step gap.
    """
    starts = [a for a, _, _ in spans]
    counts = defaultdict(Counter)
    for due_us, _, ratio in gaps:
        due = round(due_us * 1000)
        i = bisect_right(starts, due) - 1
        if i >= 0 and starts[i] + GUARD <= due < spans[i][1] - GUARD:
            label = 'command'
        elif ((i >= 0 and due < spans[i][1] + GUARD)
              or (i + 1 < len(spans) and starts[i+1] - GUARD <= due)):
            label = 'edge'
        elif 0 <= i < len(spans) - 1 and spans[i][2] == spans[i+1][2]:
            label = 'between'
        else:
            label = 'outside'
        counts[label].update(intervals=1, late=int(ratio > 1.5), long=int(ratio > LONG))
    return counts


def analyze(path, steps, frames):
    spans, widths, between, submitted, labels = [], [], [], [], []
    queue = previous = None
    for i, (step, batch) in enumerate(zip(steps, match(commands(path), steps), strict=True)):
        best, offset = calibrate(batch, previous)
        if previous and best.device <= previous.device:
            raise ValueError('device calibration did not advance')
        previous = best
        widths.append(best.after - best.before)
        # Final fence covers all stock work. The almost fence covers only
        # the prefix through its own submit. Never use graph return as a bound.
        waits = step['waits']
        if [kind for _, kind, _ in waits] != ['almost', 'final']:
            raise ValueError('expected one almost and one final wait per step')
        (prefix, _, almost), (_, _, final) = waits
        stock = []
        for sid, kind, c in batch:
            start, end = c.start + offset, c.end + offset
            if (max(abs(c.start - best.device), abs(c.end - best.device)) > 450_000_000
                    or start + GUARD < c.after or end - GUARD > (step['end'] + 1) * 1000):
                raise ValueError(f'command {c.index} outside calibrated step')
            if kind != 'stock':
                continue  # transfer may use a different queue
            if queue is None:
                queue = c.queue
            observed = almost if sid <= prefix else final
            if (c.queue != queue or end - GUARD > (observed + 1) * 1000
                    or start == end or (spans and start < spans[-1][1])):
                raise ValueError(f'unordered or uncovered stock command {c.index}')
            if stock:
                gap = start - spans[-1][1]
                between.append(gap)
                if c.returned + GUARD <= spans[-1][1]:
                    submitted.append(gap)
            spans.append((start, end, i))
            stock.append((sid, c.index))
        labels.append(dict(sample=i+2, calibration=best.index, offset_ns=offset, submit_command=stock))
    gaps = intervals(frames, steps[0]['start'], steps[-1]['end'])
    return dict(queue=queue, guard_ns=GUARD, max_bracket_ns=max(widths), steps=labels,
                command_wall=timing([(b-a)/1000 for a,b,_ in spans]),
                between=timing([g/1000 for g in between]) if between else None,
                next_ioctl_returned_early=timing([g/1000 for g in submitted]) if submitted else None,
                presentations=associate(spans, gaps))
