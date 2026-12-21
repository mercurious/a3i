#!/usr/bin/env python3
"""python3 b3_batches.py LABEL SYSOP_CONTROL FLOOR [--b3]

Before timing a lower Qwen4 floor, check the newly eligible wide products
of the actual conversation against CPU. Use the shipped libraries and
§4.37's expert assignments, not the archived narrow tile. Separately log
scheduler assignments on each return with just one sampled token, with
and without earlier offload. A split input is not a measured copy time.
Require the same rendered ids, prefix lengths and both kinds of products.
No speed or frame verdict: debug logging changes the workload.
"""
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

import b3_route as route
import b3_sysop as sysop
import b7_agent as agent
import b7_profile
import b7_queue
import b7_router as svc
import bench
import gate1
import perop
import progress
import run


def dense(widths):
    inputs = {}
    nodes = 0
    for i, line in enumerate(perop.ops_text(sysop.MODEL).splitlines()):
        spec, name, count, _ = perop.parse(line)
        t = spec.split()
        if t[0] != '28' or t[3] != '512' or not count:
            continue
        # Preserve the planes of batched indexer products, not just 2D weights.
        if (t[-9] != '0' or t[-7] != '512' or t[-5] != '1' or t[-4] != '4' or
                int(t[-8])*4 != int(t[-3]) or int(t[-3])*512 != int(t[-2]) or
                int(t[-2])*int(t[-6]) != int(t[-1])):
            raise ValueError(f'unexpected activation strides: {name}')
        nodes += count
        for n in widths:
            t[3] = t[-7] = str(n)
            t[-2] = str(n * int(t[-3]))
            t[-1] = str(int(t[-2]) * int(t[-6]))
            inputs[f'{name}#{i}-{n}'] = ' '.join(t)
    if nodes != 506 or len(inputs) != 15 * len(widths):
        raise ValueError('missing wide dense products')
    return inputs


def products(data, row):
    # Test programs discover backends beside the executable first. Keep the
    # harness out of the installed tree, and check actual mappings by hash.
    if data.get('b3'):
        route.products(data, row, data['widths'], harness=svc.B3 / 'bin', dense=dense(data['widths']))
        print('Private CPU matches', row['passed'], 'widths', data['widths'], flush=True)
        return
    lib = svc.SHIPPED / 'bin'
    with tempfile.TemporaryDirectory(dir=svc.CONTINUITY) as tmp:
        exe = Path(tmp)
        shutil.copy2(svc.CONTINUITY / 'bin/test-backend-ops', exe)
        for path in lib.glob('libggml-*.so'):
            (exe / path.name).symlink_to(path)
        route.products(data, row, data['widths'], harness=exe, backend=lib, dense=dense(data['widths']))
    print('CPU matches', row['passed'], 'widths', data['widths'], flush=True)


def observe(data, row, floor, turns):
    path = run.RES / (row['name'] + '-router.log')
    row.update(floor=floor, cases={})
    try:
        with svc.router(data, row, svc.SHIPPED, False, floor=floor, sched_debug=True) as proc:
            pid = svc.load(data, row, proc.pid, sysop.MODEL, floor)
            test = data['runs'][0]
            if any(row['workers'][0]['mapped'].get(k) != v for k, v in {**test['mapped'], **test['cpu']}.items()):
                raise RuntimeError('different libraries in product check and router')
            for body, turn in zip(data['inputs'][1:], turns[1:], strict=True):
                b7_profile.watched()
                tokens = agent.render(body)
                key = turn['name']
                if hashlib.sha256(json.dumps(tokens).encode()).hexdigest() != turn['prompt_sha256']:
                    raise RuntimeError('different rendered input from sysop control')
                cached = turn['timings']['cache_n']
                progress.note(f'Qwen4 · floor {floor} · {key} · seed {cached} exact ids for placement only')
                seed = dict(model=body['model'], prompt=tokens[:cached], cache_prompt=False, temperature=0, n_predict=1)
                t = run.http_json(svc.GOV + '/completion', seed, timeout=180)['timings']
                progress.step()
                b7_profile.check(data)
                if (t['cache_n'], t['prompt_n'], t['predicted_n']) != (0, cached, 1):
                    raise RuntimeError('incorrect prefix seed')
                before = gate1.pace_read()
                with path.open('rb') as log:
                    log.seek(0, 2)
                    result = run.http_json(svc.GOV + '/completion', dict(seed, prompt=tokens, cache_prompt=True,
                                                                        return_tokens=True), timeout=180)
                    progress.step()
                    case = row['cases'][key] = route.assignments(log)
                b7_profile.check(data)
                t = result['timings']
                n = t['prompt_n'] - 4
                case.update(timings=t, first_ids=result['tokens'], digest=turn['prompt_sha256'],
                            submits=gate1.pace_read()['submits'] - before['submits'])
                counts = {k: v for k, v in case['nodes'].items() if 'MUL_MAT' in k}
                print(row['name'], key, n, counts, 'split inputs', case['inputs'], flush=True)
                if (t['cache_n'] != cached or cached + t['prompt_n'] != len(tokens) or t['predicted_n'] != 1 or
                        not case['splits'] or not counts.get('MUL_MAT_ID CPU') or
                        any(bool(counts.get(op + ' Vulka')) != (n >= floor) for op in ('MUL_MAT', 'MUL_MAT_ID'))):
                    raise RuntimeError('unexpected placement or prefix')
            svc.unload(data, sysop.MODEL, pid)
    finally:
        b7_queue.archive(path)


def main(label, control, floor, private):
    prior = json.loads((run.LAB / 'results/b7' / control / 'sysop.json').read_text())
    base = prior['runs'][0]
    turns = base['turns']
    if (base.get('error') or base['floor'] != 512 or prior['inputs'] != sysop.conversation() or
            len(turns) != len(sysop.STAGES) or not all(t['correct'] for t in turns)):
        raise RuntimeError('need a correct shipped control on these fixed inputs')
    widths = set()
    for t in turns:
        event = t['observed']
        start = event['reused']
        for end in [*event['checkpoints'], event['input']]:
            if end > start:
                if floor <= end - start < 512:
                    widths.add(end - start)
                start = end
        # The placement replay uses an exact prefix and a four-token tail.
        if t is not turns[0] and event['read'] - 4 >= floor:
            widths.add(event['read'] - 4)
    if not widths:
        raise RuntimeError('no newly eligible products')
    data = svc.begin(label, [sysop.MODEL] if not private else [], 0 if private else 4 * (len(turns) - 1),
                     svc.B3 if private else svc.CONTINUITY)
    if private:
        # No model loads here. Recheck the products on the rebuilt backend,
        # not the already observed split logs or placement timings.
        data.update(b3=True, model_name='Qwen4', control=control, widths=sorted(widths))
        b7_profile.capture(data, 'products', 'batches', lambda row: products(data, row))
        return
    if any(prior[k] != data[k] for k in ('files', 'governor', 'presets')):
        raise RuntimeError('model, governor or presets differ from the control')
    data.update(inputs=prior['inputs'], model_name='Qwen4', control=control, widths=sorted(widths))
    b7_profile.capture(data, 'products', 'batches', lambda row: products(data, row))
    for profile in (512, floor):
        b7_profile.capture(data, f'placement-{profile}', 'batches', lambda row: observe(data, row, profile, turns))


if __name__ == '__main__':
    if (len(sys.argv) < 4 or sys.argv[4:] not in ([], ['--b3']) or not all(re.fullmatch(r'\w[\w-]*', s) for s in sys.argv[1:3])
            or not sys.argv[3].isdigit() or not 64 <= int(sys.argv[3]) < 512):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]), bool(sys.argv[4:]))
