#!/usr/bin/env python3
"""python3 b6_return.py LABEL [CASE ...] [--agent] [--branch] [--short] [--mtp] [--scroll]

Do the same file task up to the second tool call. Interpose a short title
(live), eject before the second call (eject), or do both (title). Measure
through the first useful delta and end of the return, including any save,
load and restore. Fixed inputs, normal router and RAM cache, private 8 GiB
disk cache. Compare actual reuse, correct arguments and frames, not the
existence of the file. On the agent build compare title with and without
--branch. Require >=5% less wall to the correct tool call including eject,
118 FPS and <=1.1% late frames reading. Additional checks: latest resumes
the short task, damaged and truncated do so with an invalid appendix,
changed replaces the first request. Only private disposable slot files.
"""
import argparse
import hashlib
import json
import re
import tempfile
import time
from pathlib import Path

import b7_agent as agent
import b7_profile
import b7_router as svc
import bench
import gate0
import gate1
import gate2
import progress
import run
import session

MODEL = 'qwen38'


def complete(data, row, name, body, tokens):
    b7_profile.watched()
    b7_profile.check(data)
    progress.note(f"{row['name']} · {name}, {len(tokens)} input tokens")
    last = run.http_json(svc.GOV + '/a3i/requests', timeout=5)['last']
    progress.asked(body)
    r = row['turns'][name] = dict(prompt_sha256=hashlib.sha256(json.dumps(tokens).encode()).hexdigest())
    r.update(session.stream(body, port=gate2.GOVERNOR_PORT))
    r['before_processing_s'] = r.pop('queue_s')
    t = r['timings']
    progress.said(json.dumps(r['message'].get('tool_calls')) if 'tool_calls' in r['message'] else r['message']['content'])
    progress.timed(t)
    progress.step()
    state = run.http_json(f'{svc.GOV}/a3i/requests?since={last}', timeout=5)
    event, = state['requests']
    if name in ('title', 'latest'):
        correct = r['message']['content'].strip() == 'Memory and frames'
    elif name == 'changed':
        correct = r['message']['content'].strip() == 'New request'
    else:
        correct = agent.correct(int(name == 'return'), r)
    r.update(observed=event, correct=correct, mem_available_gb=bench.mem_available_gb(), boot=run.boot_state())
    print(time.strftime('%T'), row['name'], name, event.get('source'), 'matched', event.get('matched'),
          'reused', t['cache_n'], 'read', t['prompt_n'], 'RAM', event.get('ram_tokens'),
          'first', round(r.get('first_delta_s', -1), 2), 'end', round(r['wall_s'], 2), 'correct', correct, flush=True)
    run.save('return', data)
    if (not correct or 'first_delta_s' not in r or event.get('input') != len(tokens)
            or t['prompt_n'] + t['cache_n'] != len(tokens) or event.get('reused') != t['cache_n']
            or (name == 'initial' and t['cache_n'])):
        raise RuntimeError(f'{name}: wrong answer, input or cache accounting')
    b7_profile.check(data)
    return r


def measure(data, row, case):
    options = data['options']
    root = svc.AGENT if options['agent'] else svc.PREVIEW
    target = 'latest' if case in ('latest', 'damaged', 'truncated') else 'changed' if case == 'changed' else 'return'
    row.update(case=case, turns={}, target=target)
    with tempfile.TemporaryDirectory(dir=root) as directory, \
            svc.router(data, row, root, options['short'], slot_dir=Path(directory),
                       branch=options['branch'], mtp=options['mtp']) as proc:
        pid = svc.load(data, row, proc.pid, MODEL, 64 if options['short'] else 512)
        bodies = data['inputs']
        tokens = {k: agent.render(bodies[k]) for k in ('initial', 'title', target)}
        with gate1.desktop('scroll' if options['scroll'] else None):
            row['gears'] = run.GEARS.windows
            idle = time.monotonic()
            row['idle_power'] = bench.idle_power(10)
            row['idle_frames'] = gate0.window_stats(idle, time.monotonic())
            complete(data, row, 'initial', bodies['initial'], tokens['initial'])
            if case != 'eject':
                complete(data, row, 'title', bodies['title'], tokens['title'])
            start = time.monotonic()
            if case != 'live':
                progress.note('Eject through private governor. Include saving and reloading in return latency.')
                svc.unload(data, MODEL, pid, save=True)
                row['eject_s'] = time.monotonic() - start
                row['saved'] = run.http_json(svc.GOV + '/a3i/status', timeout=5)['slot_cache']
                if case in ('damaged', 'truncated'):
                    path, = (Path(directory) / 'slots').glob('*.slot')
                    # The final eight bytes are the secondary checksum, never
                    # part of the primary when the second record was saved.
                    if 'saved secondary branch:' not in (run.RES / (row['name'] + '-router.log')).read_text():
                        raise RuntimeError('cannot test damage: no secondary record')
                    with path.open('r+b') as f:
                        f.seek(-8, 2)
                        if case == 'truncated':
                            f.truncate()
                        else:
                            byte = f.read(1)[0]
                            f.seek(-8, 2)
                            f.write(bytes([byte ^ 1]))
            r = complete(data, row, target, bodies[target], tokens[target])
            first = r['span'][0] + r['first_delta_s']
            row.update(through_first_s=first-start, through_end_s=r['span'][1]-start,
                       events=run.http_json(svc.GOV + '/a3i/requests', timeout=5)['events'])
            time.sleep(1.5)
            row.update(to_first_fps=run.GEARS.within(start, first),
                       return_fps=run.GEARS.within(start, r['span'][1]))
            if target == 'return':
                r['prefill'], r['decode'] = {}, {}
                agent.frames(r, options['scroll'])
            if not row['return_fps']:
                raise RuntimeError('no return frame windows')
            print(row['name'], 'including persistence:', round(row['through_first_s'], 3),
                  round(row['through_end_s'], 3), 's', flush=True)
            if options['agent']:
                event = r['observed']
                source = 'ram' if case == 'live' else 'disk'
                reuse = (24 if target == 'latest' else 0 if target == 'changed' or
                         (case == 'title' and not options['branch']) else 407)
                if event.get('reused') != reuse or event.get('source') != source:
                    raise RuntimeError(f'{case}: expected {reuse} reused from {source}')
                if options['branch'] and case != 'live':
                    log = (run.RES / (row['name'] + '-router.log')).read_text()
                    if ('saved secondary branch:' in log) != (case != 'eject') or (
                            'restored secondary branch:' in log) != (case not in ('eject', 'damaged', 'truncated')):
                        raise RuntimeError('unexpected secondary save/restore')
        if case != 'live':
            pid = svc.worker_pid(proc.pid)
            row['return_libs'] = run.mapped(pid, svc.LIBS)
            if row['return_libs'] != row['workers'][0]['mapped']:
                raise RuntimeError('different libraries on return')
        svc.unload(data, MODEL, pid)


def main(args):
    cases = args.cases or ['live', 'eject', 'title']
    data = svc.begin(args.label, [MODEL], sum(2 if k == 'eject' else 3 for k in cases),
                     svc.AGENT if args.agent else svc.PREVIEW)
    data['options'] = vars(args)
    initial, resumed, _ = agent.conversation()
    title = dict(session.STREAM, model=bench.router_name(MODEL), cache_prompt=True, max_tokens=12, reasoning_effort='none',
                 messages=[dict(role='user', content='Return only this conversation title: Memory and frames')])
    latest = dict(title, messages=[*title['messages'], dict(role='assistant', content='Memory and frames'),
                                   dict(role='user', content='Repeat that exact title. No explanation.')])
    changed = dict(title, messages=[dict(role='user', content='Reply exactly: New request')])
    data.update(inputs={'initial': initial, 'title': title, 'return': resumed, 'latest': latest, 'changed': changed})
    if args.scroll:
        gate0.serve()
    for i, case in enumerate(cases):
        b7_profile.capture(data, f'{case}-{i+1}', 'return', lambda row: measure(data, row, case))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label')
    parser.add_argument('cases', nargs='*')
    for flag in ('agent', 'branch', 'short', 'mtp', 'scroll'):
        parser.add_argument('--' + flag, action='store_true')
    args = parser.parse_args()
    if not re.fullmatch(r'\w[\w-]*', args.label) or not set(args.cases).issubset(
            {'live', 'eject', 'title', 'latest', 'damaged', 'truncated', 'changed'}):
        parser.error('need a fresh label and valid cases')
    if (args.branch and not args.agent) or (not args.branch and {'damaged', 'truncated'} & set(args.cases)):
        parser.error('damage checks require --agent --branch')
    main(args)
