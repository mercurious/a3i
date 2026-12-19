#!/usr/bin/env python3
"""python3 b8_mtp.py LABEL WIDTH_CHECK [--dflash MTP_LABEL]   after b7-server --mtp

Use the embedded Qwen3.8 next-token head only if a verified width-four
pass takes less time than four serial tokens. Three draft positions,
no other model. Single-slot CPU generation, original 512 floor. Off/MTP,
MTP/off on the same greedy edit, code, prose and tool call. Require 5%
less time on completed work; check outputs and actual delivered tokens
per target pass including replays. A first look, not a release run.
--dflash: same target, against the two previous controls. Use Inco's
matched Q4_K_M, up to seven proposals, only after the width-eight check.
"""
import json
import re
import signal
import sys
import time

import b7_profile
import b7_queue
import b7_router as svc
import bench
import gate1
import parity
import progress
import run
import spec

ROOT = svc.PREVIEW.parent / 'mtp'
MODEL = 'qwen38'
ORDER = ('off', 'mtp', 'mtp', 'off')
DRAFT = run.LAB.parent / 'deps/dflash2/Qwen3.8-27B-DFlash2-Q4_K_M.gguf'
DRAFT_SHA = 'd169ad335929adc0d77e10e2523f968f3e75f547637ad739b0a137ccde111b5f'


def tasks():
    yield 'smoke', dict(prompt='Continue counting to 30.\n1, 2, 3, 4,', n_predict=16, ignore_eos=True)
    for name, body in spec.cases(MODEL):
        if name in ('edit', 'code', 'prose', 'tool'):
            yield name, dict(body, temperature=0)


def verify_build(data, checked, width):
    prior = json.loads((run.RES.parent / checked / 'widths.json').read_text())
    if prior['build'] != svc.manifest(svc.PREVIEW) or prior['tokens'][:96] != json.loads(
            (run.RES.parent / 'qwen38-host/cpu.json').read_text())['request']['prompt']:
        raise RuntimeError('not the panel verification control')
    target, = [r for r in prior['runs'] if r['name'] == 'time-host']
    if target.get('error') or target['break_even_tokens'][str(width)] >= width:
        raise RuntimeError(f'no headroom at width {width}')
    base, timed = ([x for x in build if x.endswith('.patch')] for build in (prior['build'], data['build']))
    if timed[:-2] != base or not timed[-2].endswith('spec/timing.patch') or not timed[-1].endswith('spec/b8-passes.patch'):
        raise RuntimeError('timing build differs from the tested target')
    data.update(checked=checked, break_even=target['break_even_tokens'][str(width)], max_width=width)


def group(data, row, variant):
    b7_queue.lab_free()
    b7_profile.watched()
    args = '--no-warmup+-lv+4'
    if variant == 'mtp':
        args += '+--spec-type+draft-mtp+--spec-draft-n-max+3'
    elif variant == 'dflash':
        args += f'+--spec-type+draft-dflash2+--spec-draft-n-max+7+-ngld+0+-md+{DRAFT}'
    params = dict(bench.HYBRID, c='8192', args=args, lib=str(ROOT))
    row.update(spec=params, variant=variant, cases={})
    path = run.RES / f"gate1-{MODEL}-{row['name']}.log"
    with bench.server(MODEL, row['name'], params) as srv:
        try:
            gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            row.update(mapped=run.mapped(srv.pid, svc.LIBS), mem_loaded_gb=bench.mem_available_gb())
            cpu = ROOT / 'bin/libggml-cpu-armv8.2_2.so'
            if row['mapped'].get(str(cpu)) != run.sha256(cpu) or '/usr/lib64/libvulkan_asahi.so' not in row['mapped']:
                raise RuntimeError('expected ARMv8.2 CPU and Fedora driver')
            if 'queue global priority LOW' not in path.read_text():
                raise RuntimeError('missing LOW queue')
            with path.open() as log, gate1.desktop(None):
                row['gears'] = run.GEARS.windows
                row['idle_power'] = bench.idle_power(6)
                for name, body in tasks():
                    b7_profile.watched()
                    b7_profile.check(data)
                    if body != data['inputs'].setdefault(name, body):
                        raise RuntimeError(f'{name}: template or request changed')
                    progress.note(f"Qwen3.8 · {row['name']} · {name} · greedy; counting target passes and replays")
                    signal.alarm(180)
                    r, start, end = spec.request(srv.pid, log, body, 42)
                    signal.alarm(0)
                    r.update(span=[start, end], boot=run.boot_state())
                    row['cases'][name] = r
                    t = r['timings']
                    if name == 'edit':
                        want = spec.EDIT.split('\n\n', 1)[1].strip().replace('timeout=5', 'timeout=10')
                        r['exact_edit'] = r['text'].strip() == want
                    progress.step()
                    print(time.strftime('%T'), row['name'], name, f"{t['predicted_per_second']:.2f} t/s",
                          t.get('draft_n_accepted', 0), '/', t.get('draft_n', 0), 'accepted,', r['passes'], 'passes,',
                          r['replays'], 'replays,', r['wall_s'], 's', flush=True)
                    run.save('mtp', data)
                    b7_profile.check(data)
                    widths = range(1, data['max_width'] + 1)
                    if (r['wider'] or sum(r[f'w{i}'] for i in widths) != r['passes'] or
                            sum(i*r[f'w{i}'] for i in widths) != r['rows'] or r['vulkan']['submits'] or
                            (variant == 'off' and (r['passes'] != t['predicted_n'] - 1 or r['w1'] != r['passes']))):
                        raise RuntimeError(f'{name}: pass count or placement differs from plan')
                    if variant != 'off' and name == 'smoke' and not t.get('draft_n'):
                        raise RuntimeError(f'{variant} proposed nothing on the smoke request')
                time.sleep(1.5)
                for r in row['cases'].values():
                    t = r['timings']
                    start, end = r['span']
                    r.update(parity.phases(start, start + t['prompt_ms'] / 1000, end,
                                           t['prompt_per_second'], t['predicted_per_second']))
        finally:
            signal.alarm(0)
            if gate1.CTL.exists():
                gate1.pace_set(0, 0, 0)


def main(label, checked, control):
    order = ('dflash', 'dflash') if control else ORDER
    data = svc.begin(label, [MODEL], 5*len(order), ROOT)
    verify_build(data, checked, 8 if control else 4)
    data.update(order=order, inputs={})
    if control:
        previous = json.loads((run.RES.parent / control / 'mtp.json').read_text())
        if (previous['build'] != data['build'] or previous['checked'] != checked
                or [r['variant'] for r in previous['runs'] if 'error' not in r] != list(ORDER)):
            raise RuntimeError('need a complete matched MTP control')
        if run.sha256(DRAFT) != DRAFT_SHA:
            raise RuntimeError('DFlash2 draft differs from the pinned GGUF')
        data.update(control=control, draft_sha256=DRAFT_SHA, inputs=previous['inputs'])
    for i, variant in enumerate(order, 1):
        b7_profile.capture(data, f'{i}-{variant}', 'mtp', lambda row: group(data, row, variant))
    for name in data['inputs']:
        ref = (previous if control else data)['runs'][0]['cases'][name]
        for row in data['runs']:
            cur = row['cases'][name]
            if 'tokens' in ref:
                cur['first_difference'] = spec.first_difference(ref['tokens'], cur['tokens'])
    run.save('mtp', data)


if __name__ == '__main__':
    if (len(sys.argv) not in (3, 5) or (len(sys.argv) == 5 and sys.argv[3] != '--dflash')
            or not all(re.fullmatch(r'\w[\w-]*', x) for x in sys.argv[1:3]+sys.argv[4:])):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], sys.argv[4] if len(sys.argv) == 5 else None)
