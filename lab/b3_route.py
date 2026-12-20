#!/usr/bin/env python3
"""python3 b3_route.py LABEL [PRIOR_LABEL]   after b7-server --route

§12.3: can the routed-only 128x32 tile save >=5% through a correct Qwen4
tool call against the shipped hybrid? CPU-check each new width with the
recorded expert IDs. Require equal greedy IDs at the 512 boundary first.
Freeze real chat inputs, prime exact prefixes, time just the resumed call,
not the fixture setup. Two orders. 118 FPS worst; no desktop pass without
scrolling. Count assignments at 511 and 512 separately: a submit does
not identify the operation. A prior label continues a checked series
without repeating its successful pairs. Not a change to the dense tile.
"""
import collections
import json
import re
import signal
import sys
import tempfile
import time
from pathlib import Path

import b7_agent
import b7_profile
import b7_queue
import b7_router as svc
import bench
import gate1
import gate2
import perop
import progress
import routes
import run
import session
import spec

MODEL = 'qwen4'
ROOT = svc.AGENT.parent / 'route'
WIDTHS = (512, 1024, 1536, 2048)


def products(data, row, widths=WIDTHS, *, harness=None, backend=None, dense=None):
    layers = routes.routes(MODEL)
    row.update(capture=run.sha256(routes.RES / f'{MODEL}.routes'), selected={})
    exe = harness or ROOT / 'bin'
    lib = backend or exe
    path, log = run.RES / 'test.ops', run.RES / 'test.log'
    with tempfile.TemporaryDirectory(dir=exe.parent) as tmp:
        directory = Path(tmp)
        ops = {}
        for n in widths:
            cases, row['selected'][n] = routes.products(MODEL, layers, n, directory)
            for line, name, _, _ in cases:
                key = f'{name}-{n}'
                (directory / name).rename(directory / key)
                ops[key] = line
        if len(ops) != len(widths)*4:
            raise RuntimeError('missing routed projection')
        if dense:
            ops.update(dense)
        path.write_text(''.join(f'{s} {k}\n' for k, s in ops.items()))
        env = dict(b7_profile.PACE, LD_LIBRARY_PATH=str(lib), A3I_ROUTE_DIR=tmp, TEST_ARG_PARALLEL_WORKERS='1')
        expected = {str(lib / 'libggml-vulkan.so'): run.sha256(lib / 'libggml-vulkan.so'),
                    '/usr/lib64/libvulkan_asahi.so': run.sha256(Path('/usr/lib64/libvulkan_asahi.so'))}
        row['env'] = env
        progress.note(f'Qwen4 · CPU agreement on {len(ops)} products including measured expert occupancy')
        b7_profile.backend_ops(data, row, 'test', path, list(ops), log, env, expected, exe)
    row['passed'] = sum(s.endswith('): OK') for s in perop.ANSI.sub('', log.read_text()).splitlines())
    if row['passed'] != len(ops) or 'queue global priority LOW' not in log.with_suffix('.stderr').read_text():
        raise RuntimeError('product comparison or priority failed')


def checked(data, label, plan):
    prior = json.loads((run.RES.parent / label / 'route.json').read_text())
    row = prior['runs'][0]
    if (row['name'] != 'products' or row.get('error') or row.get('passed') != 4*len(WIDTHS) or
            set(row['selected']) != set(map(str, WIDTHS)) or row['gpu_timeouts'] or
            prior['build'] != data['build'] or prior['files'] != data['files'] or
            row['capture'] != run.sha256(routes.RES / f'{MODEL}.routes') or
            any(run.sha256(Path(p)) != digest for p, digest in {**row['mapped'], **row['cpu']}.items())):
        raise RuntimeError('need passing routed products on this build and driver')
    data['runs'].append(row)
    if prior['inputs'] != data['inputs'] or prior['governor'] != data['governor'] or prior['presets'] != data['presets']:
        return
    for old in prior['runs'][1:]:
        if old.get('error') or not plan or old['name'] != plan[0][0]:
            break
        child, = old['workers']
        if (not old['low_logged'] or old['gpu_timeouts'] or
                any(run.sha256(Path(p)) != digest for p, digest in child['mapped'].items())):
            raise RuntimeError('changed worker or incomplete prior run')
        data.update(reference=prior['reference'], rendered=prior['rendered'])
        data['runs'].append(old)
        plan.pop(0)


def task(width):
    text = (f'Issue {width:04d}. The following is reference text only.\n' + run.prompt_text(10100) +
            '\nEnd of reference. Call read_file now with path src/main.rs. Do not answer in text.')
    return dict(session.STREAM, **spec.chat(text), model=bench.router_name(MODEL),
                tools=[spec.TOOL], cache_prompt=True, max_tokens=192)


def prime(data, n, url=svc.GOV):
    # The seed is a real prefix of the tool request, including all system
    # and template boundaries. Sampling one token evaluates the prefix only.
    tokens = data['rendered'][str(n)]
    cached = len(tokens) - n - 4
    if cached < 512:
        raise RuntimeError('the common history is too short')
    progress.note(f'Qwen4 · preparing {cached} cached positions, not timing the seed')
    body = dict(model=bench.router_name(MODEL), prompt=tokens[:cached], cache_prompt=False, temperature=0, n_predict=1)
    progress.asked(body)
    result = run.http_json(url + '/completion', body, timeout=240)
    progress.answered(result)
    progress.step()
    t = result['timings']
    b7_profile.check(data)
    if (t['cache_n'], t['prompt_n'], t['predicted_n']) != (0, cached, 1):
        raise RuntimeError('unexpected seed')
    return t


def one(data, row, pid, n, greedy):
    b7_profile.watched()
    b7_profile.check(data)
    signal.alarm(360)
    key = str(n)
    seed = prime(data, n)
    tokens = data['rendered'][key]
    body = (dict(model=bench.router_name(MODEL), prompt=tokens, temperature=0, n_predict=40, return_tokens=True, cache_prompt=True)
            if greedy else data['inputs'][key])
    progress.note(f"Qwen4 · {row['name']} · {n} plus four · {'raw greedy' if greedy else 'tool call'}")
    progress.asked(body)
    before, split = gate1.pace_read(), []
    cpu = session.cpu_start(pid)
    if greedy:
        reply = run.http_json(svc.GOV + '/completion', body, timeout=120)
        r = dict(tokens=reply['tokens'], timings=reply['timings'], text=reply['content'])
        r['correct'] = r['tokens'] == data.setdefault('reference', r['tokens']) and bool(r['tokens'])
        progress.answered(reply)
    else:
        r = session.stream(body, lambda: split.append(gate1.pace_read()), port=gate2.GOVERNOR_PORT)
        r.update(prefill=b7_agent.pace(before, split[0]), decode=b7_agent.pace(split[0], gate1.pace_read()))
        calls = r['message'].get('tool_calls', [])
        fn = calls[0]['function'] if len(calls) == 1 else {}
        r['correct'] = (r['stop'] == 'tool_calls' and fn.get('name') == 'read_file' and
                        json.loads(fn['arguments']) == {'path': 'src/main.rs'})
        progress.said(json.dumps(r['message']))
        progress.timed(r['timings'])
    signal.alarm(0)
    progress.step()
    t = r['timings']
    r.update(seed=seed, cpu=session.cpu_end(pid, cpu), boot=run.boot_state(), mem_available_gb=bench.mem_available_gb(),
             submits=gate1.pace_read()['submits'] - before['submits'])
    row['cases'][key] = r
    print(time.strftime('%T'), row['name'], n, 'reused', t['cache_n'], 'read', t['prompt_n'], 'out', t['predicted_n'],
          'submits', r['submits'], 'wall', round(r.get('wall_s', 0), 3), 'correct', r['correct'], flush=True)
    run.save('route', data)
    b7_profile.check(data)
    if (not r['correct'] or t['prompt_n'] != n + 4 or t['cache_n'] != seed['prompt_n'] or
            not r['submits'] or (not greedy and r['decode']['submits'])):
        raise RuntimeError(f'{key}: wrong answer, effective width or placement')


def assignments(lines):
    """Executed node assignments and split inputs. Neither is a transfer timer."""
    node = re.compile(rb'node #\s*\d+ \(\s*(\S+?)\):.*?\[\s*(\w+) [^\]]*\] use=\d+,c=1:')
    split = re.compile(rb'## SPLIT #\d+: (\w+) # (\d+) inputs')
    counts, boundaries, inputs = collections.Counter(), collections.Counter(), collections.Counter()
    for line in lines:
        if m := node.search(line):
            counts[m[1].decode() + ' ' + m[2].decode()] += 1
        elif m := split.search(line):
            boundaries[m[1].decode()] += 1
            inputs[m[1].decode()] += int(m[2])
    return dict(nodes=counts, splits=boundaries, inputs=inputs)


def placement(data, row):
    # Scheduler logging changes timing. Observe the two cached graphs in
    # a separate process, not by inferring placement from total submits.
    params = dict(bench.HYBRID, c=str(bench.CTX), lib=str(ROOT), GGML_SCHED_DEBUG='2', args='--no-warmup+-lv+5')
    row.update(spec=params, cases={})
    log = run.RES / ('gate1-' + MODEL + '-' + row['name'] + '.log')
    b7_profile.watched()
    b7_queue.lab_free()
    with bench.server(MODEL, row['name'], params) as srv:
        try:
            row['mapped'] = run.mapped(srv.pid, svc.LIBS)
            test = data['runs'][0]
            if any(row['mapped'].get(p) != h for p, h in {**test['mapped'], **test['cpu']}.items()):
                raise RuntimeError('placement did not load the tested backend')
            gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            for n in (511, 512):
                b7_profile.watched()
                signal.alarm(240)
                seed = prime(data, n, gate1.URL)
                body = dict(prompt=data['rendered'][str(n)], cache_prompt=True, temperature=0, n_predict=1)
                progress.asked(body)
                before = gate1.pace_read()
                with log.open('rb') as f:
                    f.seek(0, 2)
                    result = run.http_json(gate1.URL + '/completion', body, timeout=180)
                    signal.alarm(0)
                    progress.answered(result)
                    progress.step()
                    ops = assignments(f)['nodes']
                t = result['timings']
                row['cases'][n] = dict(seed=seed, timings=t, nodes=ops, submits=gate1.pace_read()['submits']-before['submits'])
                print(n, 'assignments', {k: v for k, v in ops.items() if 'MUL_MAT' in k}, flush=True)
                b7_profile.check(data)
                if (t['prompt_n'] != n + 4 or t['cache_n'] != seed['prompt_n'] or
                        not any(k.startswith('MUL_MAT_ID ') for k in ops) or
                        bool(ops.get('MUL_MAT_ID Vulka')) != (n >= 512)):
                    raise RuntimeError('unexpected routed assignment at ' + str(n))
        finally:
            signal.alarm(0)
            if gate1.CTL.exists():
                gate1.pace_set(0, 0, 0)
    b7_queue.archive(log)


def worker(data, row, narrow, order, greedy):
    root = ROOT if narrow else svc.SHIPPED
    row.update(narrow=narrow, greedy=greedy, cases={})
    with svc.router(data, row, root, False) as proc:
        pid = svc.load(data, row, proc.pid, MODEL, 512)
        try:
            # The shipped direct server can omit Vulkan's startup line.
            # Require its actual queue request, floor, driver and library.
            child, = row['workers']
            test = data['runs'][0]
            driver = '/usr/lib64/libvulkan_asahi.so'
            if (child['env']['GGML_VK_QUEUE_PRIORITY_LOW'] != '1' or
                    child['mapped'][driver] != test['mapped'][driver] or
                    (narrow and not all(child['mapped'].get(k) == v for k, v in test['cpu'].items()))):
                raise RuntimeError('unexpected driver, worker or priority')
            log = run.RES / (row['name'] + '-router.log')
            row['low_logged'] = 'queue global priority LOW' in log.read_text()
            ids = {k: b7_agent.render(v) for k, v in data['inputs'].items()}
            if data.setdefault('rendered', ids) != ids:
                raise RuntimeError('tool template changed')
            if greedy:
                one(data, row, pid, 512, True)
            else:
                with gate1.desktop(None):
                    row['gears'] = run.GEARS.windows
                    row['idle_power'] = bench.idle_power(8)
                    for n in order:
                        one(data, row, pid, n, False)
                    time.sleep(1.5)
                    for r in row['cases'].values():
                        b7_agent.frames(r, False)
                        r['windows'] = run.GEARS.within(*r['span'])
            svc.unload(data, MODEL, pid)
        finally:
            signal.alarm(0)


def main(label, control=None):
    data = svc.begin(label, [MODEL], 0, ROOT)
    data.update(inputs={str(n): task(n) for n in (511, *WIDTHS)}, model_name='Qwen4')
    plan = [('greedy-stock', False, ()), ('greedy-narrow', True, ()),
            ('stock-1', False, WIDTHS), ('narrow-1', True, WIDTHS),
            ('narrow-2', True, WIDTHS[::-1]), ('stock-2', False, WIDTHS[::-1])]
    if control:
        data['control'] = control
        checked(data, control, plan)
    else:
        b7_profile.capture(data, 'products', 'route', lambda row: products(data, row))
    progress.plan(4 + 2 * sum(len(order) or 1 for _, _, order in plan))
    for name, narrow, order in plan:
        b7_profile.capture(data, name, 'route', lambda row: worker(data, row, narrow, order, not order))
    b7_profile.capture(data, 'placement', 'route', lambda row: placement(data, row))


if __name__ == '__main__':
    if len(sys.argv) not in (2, 3) or not all(re.fullmatch(r'\w[\w-]*', arg) for arg in sys.argv[1:]):
        sys.exit(__doc__)
    main(*sys.argv[1:])
