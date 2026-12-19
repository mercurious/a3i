#!/usr/bin/env python3
"""python3 b7_agent.py LABEL shipped|dense|arm|combined clean|scroll [ROUNDS]

Qwen3.8, two consecutive file results after a first tool call. Fixed history,
not the last generated reply. Primary: client wall for both resumed requests,
through the same completed answer. Require both correct calls and sizes,
>=5% saved, 118 FPS worst and <=1.1% late Chrome frames reading. One fresh
worker per sequence. Private router and governor; see b7_router.py.
"""
import hashlib
import json
import re
import sys
import time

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
ARMS = {'shipped': (svc.SHIPPED, False), 'dense': (svc.DENSE, True),
        'arm': (svc.ARM, False), 'combined': (svc.ARM, True)}
FILES = ['cpuprobe.c', 'wlvsync.c']
TOOL = {'type': 'function', 'function': {
    'name': 'read_source', 'description': 'Return the opening lines of one source file in the lab.',
    'parameters': {'type': 'object', 'properties': {'file': {'type': 'string', 'enum': [*FILES, 'vkprobe.c']}},
                   'required': ['file'], 'additionalProperties': False}}}


def conversation():
    turns = []
    history = [dict(role='system', content='Use read_source once per file. Do not guess the contents of a file.'),
               dict(role='user', content='Read cpuprobe.c first, then wlvsync.c. What is the memcpy size and what '
                    'are the width and height of the Wayland window? After both calls, answer in exactly this format: '
                    'N MiB; WxH. Replace N, W and H with the three integers. No explanation.')]
    for i in range(3):
        turns.append(dict(session.STREAM, model=bench.router_name(MODEL), messages=list(history), tools=[TOOL],
                          parallel_tool_calls=False, reasoning_effort='none', cache_prompt=True, max_tokens=96))
        if i < len(FILES):
            name = FILES[i]
            code = (run.LAB / name).read_text()
            stop = ['#define MEM_BYTES (16u << 20)', 'enum { W = 96, H = 96 };'][i]
            text = code[:code.index(stop) + len(stop)]
            call = dict(id=f'call_{i}', type='function', function=dict(name='read_source',
                        arguments=json.dumps({'file': name}, separators=(',', ':'))))
            history.extend([dict(role='assistant', content='', tool_calls=[call]),
                            dict(role='tool', tool_call_id=call['id'], content=text)])
    return turns


def correct(i, reply):
    message = reply['message']
    calls = message.get('tool_calls', [])
    if i < len(FILES):
        if len(calls) != 1 or reply['stop'] != 'tool_calls':
            return False
        fn = calls[0]['function']
        return fn.get('name') == 'read_source' and json.loads(fn['arguments']) == {'file': FILES[i]}
    return (reply['stop'] == 'stop' and not calls and
            bool(re.fullmatch(r'16\s*MiB;\s*96\s*[x×]\s*96\.?', message['content'].strip())))


def render(body):
    text = run.http_json(svc.GOV + '/apply-template', body, timeout=30)['prompt']
    return run.http_json(svc.GOV + '/tokenize', dict(model=body['model'], content=text, add_special=True,
                                                    parse_special=True), timeout=30)['tokens']


def pace(before, after):
    return {k: after[k] - before[k] for k in ('light_graphs', 'submits', 'busy_us', 'idle_us')}


def turn(data, row, pid, i, body, tokens):
    b7_profile.watched()
    b7_profile.check(data)
    name = ['first call', 'second call', 'answer'][i]
    progress.note(f"{row['name']} · {name}, {len(tokens)} input tokens including history")
    progress.asked(body)
    last = run.http_json(svc.GOV + '/a3i/requests', timeout=5)['last']
    before, sampled = gate1.pace_read(), []
    cpu = session.cpu_start(pid)
    r = dict(name=name, input_n=len(tokens), prompt_sha256=hashlib.sha256(json.dumps(tokens).encode()).hexdigest())
    row['turns'].append(r)
    r.update(session.stream(body, lambda: sampled.append(gate1.pace_read()), port=gate2.GOVERNOR_PORT))
    r.update(cpu=session.cpu_end(pid, cpu), prefill=pace(before, sampled[0]), decode=pace(sampled[0], gate1.pace_read()),
             server_rss_gb=run.rss_gb(pid), mem_available_gb=bench.mem_available_gb(), boot=run.boot_state())
    r['before_processing_s'] = r.pop('queue_s')  # admission includes transport; use the governor for server queue time
    progress.said(json.dumps(r['message'].get('tool_calls')) if 'tool_calls' in r['message'] else r['message']['content'])
    t = r['timings']
    progress.timed(t)
    progress.step()
    event, = run.http_json(f'{svc.GOV}/a3i/requests?since={last}', timeout=5)['requests']
    r.update(observed=event, correct=correct(i, r))
    print(time.strftime('%T'), row['name'], name, 'input', len(tokens), 'matched', event.get('matched'),
          'reused', t['cache_n'], 'read', t['prompt_n'], 'out', t['predicted_n'],
          'submits', r['prefill']['submits'], 'first', round(r.get('first_delta_s', -1), 3),
          'end', round(r['wall_s'], 3), 'correct', r['correct'], flush=True)
    run.save('agent', data)
    if (not r['correct'] or 'first_delta_s' not in r or event.get('first_ms') is None
            or event.get('input') != len(tokens) or t['prompt_n'] + t['cache_n'] != len(tokens)
            or event.get('reused') != t['cache_n'] or event.get('read') != t['prompt_n']
            or bool(t['cache_n']) != bool(i) or r['decode']['submits']):
        raise RuntimeError(f'{name}: wrong tool, answer, cache accounting or placement')
    b7_profile.check(data)


def frames(r, scroll):
    start, end = r['span']
    split = start + r['first_token_s']
    # Use the server's prefill length back from sample 1. A delayed stream
    # parser must not extend the measured prefill to the first tool delta.
    begin = split - r['timings']['prompt_ms'] / 1000
    for phase, a, b in [('prefill', begin, split), ('decode', split, end)]:
        r[phase].update(span=[a, b], gears_fps_windows=run.GEARS.within(a, b), power=run.POWER.within(a, b),
                        **gate0.window_stats(a, b))
        if scroll and phase == 'prefill' and b - a >= 2.5 and 'chrome' not in r[phase]:
            raise RuntimeError('no Chrome reports during prefill')


def replay(data, row, root, enabled, block):
    row.update(turns=[], block=block)
    with svc.router(data, row, root, enabled) as proc:
        pid = svc.load(data, row, proc.pid, MODEL, 64 if enabled else 512)
        rendered = [render(body) for body in data['inputs']]
        scroll = block == 'scroll'
        with gate1.desktop('scroll' if scroll else None):
            row['gears'] = run.GEARS.windows
            row['idle_power'] = bench.idle_power(10)
            for i, (body, tokens) in enumerate(zip(data['inputs'], rendered, strict=True)):
                turn(data, row, pid, i, body, tokens)
            time.sleep(1.5)  # include the last completed Chrome report and es2gears window
            for r in row['turns']:
                frames(r, scroll)
            _, a, b = row['turns']
            start, end = a['span'][0], b['span'][1]
            windows = run.GEARS.within(start, end)
            if not windows:
                raise RuntimeError('no frame windows through the two returns')
            row.update(resumed_s=a['wall_s'] + b['wall_s'], elapsed_s=end - start, worst_fps=min(windows),
                       whole_fps=[v for at, secs, v in row['gears'] if secs >= 5 and start + secs <= at <= end],
                       reports=[(at, q) for at, q in gate0.reports if row['turns'][0]['span'][0] <= at <= end])
            print(row['name'], f"resumed {row['resumed_s']:.3f} s, {row['worst_fps']:.1f} FPS worst", flush=True)
        svc.unload(data, MODEL, pid)


def main(label, variant, block, rounds):
    root, enabled = ARMS[variant]
    data = svc.begin(label, [MODEL], 3 * rounds, root)
    data.update(variant=variant, inputs=conversation())
    if block == 'scroll':
        gate0.serve()
    for i in range(rounds):
        b7_profile.capture(data, f'{variant}-{block}-{i+1}', 'agent', lambda row: replay(data, row, root, enabled, block))


if __name__ == '__main__':
    if (len(sys.argv) not in (4, 5) or not re.fullmatch(r'\w[\w-]*', sys.argv[1])
            or sys.argv[2] not in ARMS or sys.argv[3] not in ('clean', 'scroll')
            or (len(sys.argv) == 5 and sys.argv[4] not in ('1', '2', '3'))):
        sys.exit(__doc__)
    main(*sys.argv[1:4], int(sys.argv[4]) if len(sys.argv) == 5 else 1)
