#!/usr/bin/env python3
"""python3 b7_range.py LABEL   after b7-server --agent

Check the six 17,408 x 5,120 projection formats against CPU right across
Honeykrisp's storage-buffer limit, at the failed 4,092 and at full 4,096.
Then trace a minute-scale hybrid prompt before attempting any long read.
No timing bar: require every CPU result, the right libraries, LOW, completed
uncached prompt and no new halt, timeout, fault or OOM.
"""
import re
import signal
import sys
import time
from pathlib import Path

import b7_profile
import b7_queue
import b7_router as svc
import b7_widths
import bench
import gate1
import metal
import perop
import progress
import run

MODEL = 'qwen38'
BIN = svc.AGENT / 'bin'


def check(data, row):
    widths = [64, 3084, 3085, 4092, 4096]
    ops = {name: line for name, line in b7_widths.products(widths).items()
           if line.split()[2] == '17408' and line.split()[25] == '5120'}
    if len(ops) != 6*len(widths):
        raise RuntimeError('expected all six affected projection types')
    path = run.RES / 'range.ops'
    path.write_text(''.join(f'{line} {name}\n' for name, line in ops.items()))
    env = dict(bench.LOW, LD_LIBRARY_PATH=str(BIN), GGML_VK_PACE_ALL='1', GGML_VK_PACE_BUDGET_US='50',
               TEST_ARG_PARALLEL_WORKERS='1')
    row.update(env=env, widths=widths)
    fedora = '/usr/lib64/libvulkan_asahi.so'
    vk = BIN / 'libggml-vulkan.so'
    expected = {fedora: run.sha256(Path(fedora)), str(vk): run.sha256(vk)}
    progress.note('Storage limit: paced CPU comparisons at 64, 3084, 3085, 4092 and 4096, all six formats')
    log = run.RES / 'test.log'
    b7_profile.backend_ops(data, row, 'test', path, list(ops), log, env, expected, BIN, op='MUL_MAT')
    row['passed'] = sum(line.endswith('): OK') for line in perop.ANSI.sub('', log.read_text()).splitlines())
    if row['passed'] != len(ops) or 'queue global priority LOW' not in log.with_suffix('.stderr').read_text():
        raise RuntimeError('missing CPU matches or wrong priority')


def trace(data, row):
    b7_profile.watched()
    b7_queue.lab_free()
    params = dict(bench.HYBRID, c=str(bench.CTX), lib=str(svc.AGENT), GGML_VK_PACE_TRACE_US='16000',
                  args='--no-warmup+-lv+4')
    row['spec'] = params
    with bench.server(MODEL, row['name'], params) as srv:
        try:
            gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            row['mapped'] = run.mapped(srv.pid, svc.LIBS)
            check = data['runs'][0]
            if any(row['mapped'].get(k) != v for k, v in {**check['mapped'], **check['cpu']}.items()):
                raise RuntimeError('not the tested libraries')
            with gate1.desktop(None):
                row['gears'] = run.GEARS.windows
                row['idle_power'] = bench.idle_power(6)
                tokens = metal.long_tokens(MODEL, 2048)
                body = dict(prompt=tokens, temperature=0, ignore_eos=True, n_predict=8, cache_prompt=False, return_tokens=True)
                row['request'] = body
                progress.note('Storage limit: 2048-token uncached trace at 8 ms, inspect waits before longer history')
                progress.asked(body)
                before = gate1.pace_read()
                signal.alarm(210)
                start = time.monotonic()
                result = run.http_json(gate1.URL + '/completion', body, timeout=180)
                end = time.monotonic()
                signal.alarm(0)
                progress.answered(result)
                progress.step()
                t = result['timings']
                row.update(timings=t, tokens=result['tokens'], span=[start, end], mem_available_gb=bench.mem_available_gb(),
                           submits=gate1.pace_read()['submits']-before['submits'])
                print(time.strftime('%T'), round(end-start, 2), 's', row['submits'], 'submits', flush=True)
                if (t['prompt_n'], t['cache_n'], t['predicted_n']) != (2048, 0, 8) or not row['submits']:
                    raise RuntimeError('incomplete trace')
                time.sleep(1.5)
        finally:
            signal.alarm(0)
            if gate1.CTL.exists():
                gate1.pace_set(0, 0, 0)


if __name__ == '__main__':
    if len(sys.argv) != 2 or not re.fullmatch(r'\w[\w-]*', sys.argv[1]):
        sys.exit(__doc__)
    data = svc.begin(sys.argv[1], [MODEL], 1, svc.AGENT)
    b7_profile.capture(data, 'limits', 'range', lambda row: check(data, row))
    b7_profile.capture(data, 'trace', 'range', lambda row: trace(data, row))
