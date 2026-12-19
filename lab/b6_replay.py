#!/usr/bin/env python3
"""python3 b6_replay.py LABEL warm|cold|fresh|race [--keep-tools] [--scroll] [--frames]

Gate 4: Qwen3.8 fixed tools, a side title, an old tool result replaced,
handoff, compacted reply and two more turns. Pair warm with cold (same
messages, reuse disabled). fresh changes only the handoff to a new prompt;
race submits the title during the first call instead of after it. Include
both waits. --keep-tools retains the two calls and the relevant line of
each tool reply at compaction instead of just the handoff. --frames adds
a second Wayland surface for B9, not a speed arm.
Check tools, answers and accounting. Report wall through resumed content,
not just to sample 1. Diagnostic; shipping still requires 5% less wall,
118 FPS worst and at most 1.1% late Chrome frames on reads.
"""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import gzip
import hashlib
import json
import re
import signal
import subprocess
import sys
import time

import b7_agent as agent
import b7_cycle
import b7_profile
import b7_queue
import b7_router as svc
import b7_stats
import bench
import gate0
import gate1
import gate2
import progress
import run
import session
import waitstats

MODEL = agent.MODEL
SIZE = '32 MiB; 96x96'


def receipts(history):
    """A compact record of tool use. Preserve actual names, IDs and source lines."""
    kept = [dict(role='user', content='Read cpuprobe.c and wlvsync.c for the transfer and window sizes.')]
    for message in history[2:]:
        if message['role'] == 'tool':
            message = dict(message, content=message['content'].rsplit('\n', 1)[-1])
        kept.append(message)
    return kept


def fixtures(mode, keep_tools=False):
    first, second, answer = agent.conversation()
    title = dict(session.STREAM, model=first['model'], reasoning_effort='none', max_tokens=12,
                 messages=[dict(role='user', content='Return only this title: Memory and frames. Omit the period.\n\n'
                                'Reference notes:\n' + run.prompt_text(2230))])
    revised = list(answer['messages'])
    revised[3] = dict(revised[3], content='#define MEM_BYTES (32u << 20)')
    changed = dict(answer, messages=revised)
    ask = 'Give the next engineer a one-line handoff. Repeat just the two measurements in exactly the same format.'
    history = revised + [dict(role='assistant', content=SIZE)]
    if mode == 'fresh':
        summary = dict(title, max_tokens=48, messages=[dict(role='user', content=(
            'The following is a completed chat, as JSON.\n' + json.dumps(history) + '\n\n' + ask))])
    else:
        summary = dict(answer, messages=history + [dict(role='user', content=ask)])
    compact = [first['messages'][0], dict(role='user', content='Both files were read. Handoff: ' + SIZE +
               '. No tools needed. Repeat the handoff measurements verbatim, without the period.')]
    if keep_tools:
        compact[1:1] = receipts(revised)
    resume = dict(answer, messages=list(compact))
    compact.extend([dict(role='assistant', content=SIZE),
                    dict(role='user', content='Reply only with the memcpy size and its unit.')])
    size = dict(answer, messages=list(compact))
    compact.extend([dict(role='assistant', content='32 MiB'),
                    dict(role='user', content='Reply only with the window width and height in the form WxH.')])
    window = dict(answer, messages=compact)
    rows = dict(first=first, title=title, second=second, answer=answer, changed=changed,
                handoff=summary, resume=resume, size=size, window=window)
    return {k: dict(v, cache_prompt=mode != 'cold') for k, v in rows.items()}


def correct(name, item):
    if name in ('first', 'second', 'answer'):
        return agent.correct(('first', 'second', 'answer').index(name), item)
    text = item['message']['content'].strip().removesuffix('.')
    expected = {'title': 'Memory and frames', 'size': '32 MiB', 'window': '96x96'}.get(name, SIZE)
    return item['stop'] == 'stop' and not item['message'].get('tool_calls') and text == expected


def cursor():
    return run.http_json(svc.GOV + '/a3i/requests?since=18446744073709551615', timeout=5)['last']


def events(last):
    return sorted(run.http_json(f'{svc.GOV}/a3i/requests?since={last}', timeout=5)['requests'], key=lambda r: r['id'])


def memory(pid):
    with open('/proc/meminfo') as f:
        mem = {s[0][:-1]: int(s[1]) for s in map(str.split, f) if s[0] in ('SwapFree:', 'SwapTotal:')}
    return dict(mem_available_gb=bench.mem_available_gb(), server_rss_gb=run.rss_gb(pid),
                swap_mib=round((mem['SwapTotal'] - mem['SwapFree']) / 1024, 1), boot=run.boot_state())


def record(r, name, event, tokens, previous, valid):
    r['before_processing_s'] = r.pop('queue_s')
    t = r['timings']
    r.update(name=name, observed=event, correct=valid, input_n=len(tokens),
             prompt_sha256=hashlib.sha256(json.dumps(tokens).encode()).hexdigest(),
             previous_input_common=session.common_tokens(previous, tokens))
    progress.said(json.dumps(r['message']['tool_calls']) if r['message'].get('tool_calls') else r['message']['content'])
    progress.timed(t)
    progress.step()
    print(time.strftime('%T'), name, event.get('source'), event.get('reason'), 'common', event.get('matched'),
          'reused', t['cache_n'], 'read', t['prompt_n'], 'out', t['predicted_n'], 'queue ms', event.get('queue_ms'),
          'visible', round(r.get('first_delta_s', -1), 3), 'end', round(r['wall_s'], 3), 'correct', valid, flush=True)
    if ('first_delta_s' not in r or event.get('first_ms') is None or event.get('input') != len(tokens) or
            t['prompt_n'] + t['cache_n'] != len(tokens) or event.get('reused') != t['cache_n'] or
            event.get('read') != t['prompt_n'] or t['cache_n'] > event.get('matched', 0)):
        raise RuntimeError(f'{name}: incomplete timeline or cache accounting')


@contextlib.contextmanager
def observe(row, trace, scroll):
    with gate1.desktop('scroll' if scroll else None), contextlib.ExitStack() as stack:
        probe = None
        if trace:
            out = stack.enter_context((run.RES / 'frames').open('xb'))
            err = stack.enter_context((run.RES / 'frames.log').open('xb'))
            probe = stack.enter_context(subprocess.Popen([b7_cycle.PROBE, run.RES / 'cycles'], stdin=subprocess.PIPE,
                                                         stdout=out, stderr=err))
            deadline = time.monotonic() + 10
            while not (run.RES / 'frames').stat().st_size:
                if probe.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError('no presentation feedback before idle')
                time.sleep(.1)
        row['gears'] = run.GEARS.windows
        try:
            row['idle'] = [time.monotonic()]
            row['idle_power'] = bench.idle_power(10)
            row['idle'].append(time.monotonic())
            row['idle_frames'] = gate0.window_stats(*row['idle'])
            if probe and (probe.poll() is not None or not (run.RES / 'frames').stat().st_size):
                raise RuntimeError('no presentation feedback during idle')
            yield
            time.sleep(1.5)
            if run.GEARS.proc.poll() is not None or (probe and probe.poll() is not None):
                raise RuntimeError('lost a frame surface')
        finally:
            if probe:
                try:
                    probe.communicate(timeout=5)
                finally:
                    if probe.poll() is None:
                        probe.kill()
                if probe.returncode:
                    raise RuntimeError(f'frame probe exited {probe.returncode}')


def present(row):
    frames = waitstats.feedback(run.RES / 'frames.gz')
    with gzip.open(run.RES / 'cycles.gz', 'rt') as src:
        shown, totals = b7_cycle.join(src, frames)
    row['surface'] = totals
    for name, item in [('idle', dict(span=row['idle']))] + [(k, r['prefill']) for k, r in row['turns'].items()]:
        a, b = (round(t*1e6) for t in item['span'])
        _, phase = b7_stats.phase_frames(frames, row['gears'], name, a, b)
        phase['cycle'] = b7_cycle.phase(shown, phase)
        row.setdefault('presentations', {})[name] = phase


def replay(data, row, pid, tokens):
    turns = row['turns'] = {}
    bodies = data['inputs']
    previous = []
    race = data['mode'] == 'race'
    with ThreadPoolExecutor(max_workers=1) as client:
        for name, body in bodies.items():
            if race and name == 'title':
                continue
            b7_profile.watched()
            b7_profile.check(data)
            overlap = name == 'first' and race
            last = cursor()
            progress.note(f"Gate 4 · {name}, {len(tokens[name])} tokens" + (' · title once generation starts' if overlap else ''))
            progress.asked(body)
            before = gate1.pace_read()
            split, title = [], []

            def first_sample():
                split.append(gate1.pace_read())
                if overlap:
                    title.append(client.submit(session.stream, bodies['title'], port=gate2.GOVERNOR_PORT))

            signal.alarm(240)
            r = turns[name] = session.stream(body, first_sample, port=gate2.GOVERNOR_PORT)
            if overlap:
                side = turns['title'] = title[0].result()
                if not r['span'][0] + r['first_token_s'] <= side['span'][0] < r['span'][1]:
                    raise RuntimeError('title did not overlap the first turn')
            signal.alarm(0)
            if overlap:
                row['paired_work'] = agent.pace(before, gate1.pace_read())
            else:
                r.update(prefill=agent.pace(before, split[0]), decode=agent.pace(split[0], gate1.pace_read()))
            names = [name, 'title'] if overlap else [name]
            for key, event in zip(names, events(last), strict=True):
                item = turns[key]
                if key != name:
                    progress.asked(bodies[key])
                item.update(memory(pid))
                record(item, key, event, tokens[key], previous, correct(key, item))
                if not item['correct'] or ((data['mode'] == 'cold' or key == 'first') and item['timings']['cache_n']):
                    raise RuntimeError(f'{key}: answer or cache control failed')
                previous = tokens[key]
            b7_profile.check(data)
            run.save('replay', data)
    row.update(task_s=turns['window']['span'][1] - turns['first']['span'][0],
               through_resume_s=turns['resume']['span'][0] + turns['resume']['first_delta_s'] - turns['handoff']['span'][0])


def measure(data, row):
    with svc.router(data, row, svc.AGENT, True) as proc:
        pid = svc.load(data, row, proc.pid, MODEL, 64)
        tokens = {key: agent.render(body) for key, body in data['inputs'].items()}
        data['rendered'] = tokens
        try:
            with observe(row, data.get('cycle'), data['scroll']):
                replay(data, row, pid, tokens)
        finally:
            signal.alarm(0)
            if data.get('cycle'):
                for path in ('frames', 'cycles'):
                    b7_queue.archive(run.RES / path)
        for item in row['turns'].values():
            item.setdefault('prefill', {})
            item.setdefault('decode', {})
            agent.frames(item, data['scroll'])
        if data.get('cycle'):
            present(row)
        row['worst_fps'] = min(run.GEARS.within(row['turns']['first']['span'][0], row['turns']['window']['span'][1]))
        row['reports'] = gate0.reports
        svc.unload(data, MODEL, pid)
    print('task, through resume, worst FPS', row['task_s'], row['through_resume_s'], row['worst_fps'], flush=True)


def cycle_probe():
    prior = json.loads((run.LAB / 'results/b7/qwen38-cycle/smoke.json').read_text())['cycle']
    if b7_cycle.PROBE.is_file() and prior['probe'] == run.sha256(b7_cycle.PROBE):
        return prior
    return b7_cycle.build()


def main(label, mode, options):
    data = svc.begin(label, [MODEL], 0, svc.AGENT)
    data.update(mode=mode, keep_tools='--keep-tools' in options, scroll='--scroll' in options)
    data['inputs'] = fixtures(mode, data['keep_tools'])
    progress.plan(len(data['inputs']))
    if data['scroll']:
        gate0.serve()
    if '--frames' in options:
        data['cycle'] = cycle_probe()
    b7_profile.capture(data, mode, 'replay', lambda row: measure(data, row))


if __name__ == '__main__':
    if (len(sys.argv) < 3 or not re.fullmatch(r'\w[\w-]*', sys.argv[1]) or
            sys.argv[2] not in ('cold', 'warm', 'fresh', 'race') or
            not set(sys.argv[3:]) <= {'--scroll', '--frames', '--keep-tools'}):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
