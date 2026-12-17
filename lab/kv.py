#!/usr/bin/env python3
"""A5: f16 vs q8_0 for both K and V, on the shipped Asahi libraries.

    kv.py ppl [small|qwen4|mid ...]        two 2,048-token chunks of the frozen long corpus
    kv.py attention [small|qwen4|mid ...]  CPU check, then two passes in opposite order, 8k and 32k cells
    kv.py server [small|qwen4|mid ...]     two uncached 8,000-token prompts per cache at -c 65536

Build deps/a5 and run the native q8_0 FLASH_ATTN_EXT checks first (README.md). Stop a3i-llama.
Perplexity is a paired screen, not an equivalence test. Only consider a cache that keeps 95% of
f16 speed on attention and on both server phases, with frames (DOSSIER §11.3–§11.4). The isolated
ops use synthetic masks, not server inputs; hybrid generation is on the CPU. Stop on a bad answer,
GPU fault or OOM. Results and logs in results/kv/.
"""
import json
import os
import pathlib
import re
import subprocess
import sys
import time

import bench
import gate1
import mesa
import metal
import parity
import perop
import routes
import run

RES = run.LAB / 'results/kv'
PREFIX = run.LAB.parent / 'deps/a5'
TYPES = ('f16', 'q8_0')
GENERATE = {'small': 256, 'qwen4': 192, 'mid': 96}  # long enough for decode FPS too
PACE = dict(bench.LOW, GGML_VK_PACE_BUDGET_US=str(bench.BUDGET_US), GGML_VK_PACE_HEAVY_GRAPHS='1')


def check(name, r):
    if 'error' in r or r['gpu_timeouts'] or r['oom_kills']:
        sys.exit(f"{name}: {r.get('error', 'kernel fault or OOM')}")


def ppl(model):
    files = parity.check_files(model)
    setup = bench.SETUP[model]
    # Scoring a whole microbatch, unlike generating one token, needs storage for every
    # output row times the K split. Gemma at 512 exceeds maxStorageBufferRange.
    args = ['-ngl', setup.get('ngl', '-1'), '-ub', '256' if model == 'small' else '512']
    for key in ('t', 'tb'):
        if key in setup:
            args.extend([f'-{key}', setup[key]])
    env = dict(os.environ, **PACE, LD_LIBRARY_PATH=str(PREFIX / 'bin'), GGML_OP_OFFLOAD_MIN_BATCH=bench.HYBRID['min_batch'])
    out = {}
    for fmt in TYPES:
        name = f'ppl-{model}-{fmt}'
        cmd = [str(PREFIX / 'bin/llama-perplexity'), '-m', str(run.MODELS[model]), '-f', str(metal.LONG),
               '--chunks', '2', '-c', '2048', '-b', '2048', '-fa', 'on', '--fit', 'off', '-ctk', fmt, '-ctv', fmt,
               '-lv', '4', *args, *gate1.SERVER_ARGS.get(model, [])]
        faults, kills = bench.gpu_timeouts(), bench.oom_kills()
        busy, own, start = bench.busy_seconds(), mesa.cpu_time(), time.monotonic()
        p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        end = time.monotonic()
        other = (bench.busy_seconds() - busy - (mesa.cpu_time() - own)) / (end - start)
        (RES / f'{name}.log').write_text(p.stdout)
        r = out[fmt] = dict(argv=cmd, files=files, exit=p.returncode, wall_s=round(end - start, 2),
                            other_cpu_cores=round(other, 2), power=run.POWER.within(start, end),
                            gpu_timeouts=bench.gpu_timeouts() - faults, oom_kills=bench.oom_kills() - kills,
                            machine=parity.machine())
        score = re.search(r'Final estimate: PPL = ([\d.]+) \+/- ([\d.]+)', p.stdout)
        if p.returncode or not score or f'K ({fmt})' not in p.stdout or f'V ({fmt})' not in p.stdout:
            r['error'] = f'expected {fmt} cache and PPL, see {name}.log'
        else:
            r.update(ppl=float(score[1]), se=float(score[2]))
        run.save(f'ppl-{model}', out)
        check(name, r)
        print(time.strftime('%T'), name, r['ppl'], '+/-', r['se'], flush=True)


def cache(spec, fmt, full, depth):
    """Keep the exported permuted K and V views. One q8_0 block is 32 values and a half scale."""
    t = spec.split()
    k = 7 + int(t[6]) + 1 + 9  # op, params, source count, Q
    cells = int(t[k+2])
    if cells in full:
        t = perop.at_depth(spec, cells, depth).split()
    if fmt == 'q8_0':
        for i in (k, k+9):
            assert t[i] == '1' and t[i+5] == '2' and int(t[i+1]) % 32 == 0
            t[i], t[i+5] = '8', '34'  # GGML_TYPE_Q8_0, nb[0]
            for j in range(i+6, i+9):
                assert int(t[j]) % 64 == 0
                t[j] = str(int(t[j]) // 64 * 34)
    return ' '.join(t)


def attention(model):
    perop.BIN = PREFIX / 'ops'
    env = dict(PACE, LD_LIBRARY_PATH=str(perop.BIN), A3I_TEST_MAX_REPEATS='1')
    full = perop.contexts(model)
    # Keep all prompt shapes, including Gemma's single-row layers. Do not time GPU
    # generation on models served with CPU generation.
    rows = [(spec, f'{name}#{i}', pp, tg if model == 'small' else 0)
            for i, (r, (spec, name, pp, tg)) in enumerate(routes.graph(model))
            if r.get('op') == 'FLASH_ATTN_EXT' and (pp or model == 'small')]
    cases = {}
    for fmt in TYPES:
        cases[fmt] = {}
        for depth in (8192, 32768):
            for spec, name, pp, tg in rows:
                s = cache(spec, fmt, full, depth)
                if s not in cases[fmt]:
                    cases[fmt][s] = f'{name}-{depth}'
    out = dict(env=env, runs=[], counts={})
    for depth in (8192, 32768):
        out['counts'][depth] = [(cases['f16'][cache(s, 'f16', full, depth)], pp, tg) for s, _, pp, tg in rows]
    for phase, order in [('test', TYPES), ('perf1', TYPES), ('perf2', reversed(TYPES))]:
        for fmt in order:
            name = f'ops-{model}-{phase}-{fmt}'
            ops = [(s, key, 1, None) for s, key in cases[fmt].items()]
            r = mesa.cell('test' if phase == 'test' else 'perf', ops, env, 'none', RES / f'{name}.log')
            if 'us' in r:
                # The raw op sum is not a layer-weighted batch time.
                del r['ms']
                r['ms'] = {depth: {label: round(sum(r['us'][row[0]] * row[i] for row in counts) / 1000, 3)
                                  for i, label in enumerate(('prompt', 'generation'), 1) if any(row[i] for row in counts)}
                           for depth, counts in out['counts'].items()}
            out['runs'].append(dict(phase=phase, cache=fmt, **r))
            run.save(f'ops-{model}', out)
            check(name, r)
            print(time.strftime('%T'), name, r.get('ms', 'ok'), flush=True)


def server(model):
    bench.RES = RES
    for fmt in TYPES:
        spec = f'{fmt}:c=65536,tokens={metal.Q8_LADDER[0]},n={GENERATE[model]},args=-ctk+{fmt}+-ctv+{fmt}+-lv+4+--temp+0'
        bench.tune(model, [spec], 'kv')
        r = json.loads((RES / f'kv-{model}.json').read_text())[fmt]
        check(f'{model}-{fmt}', r)
        for rounds in r['blocks'].values():
            for row in rounds:
                t = row['timings']
                if t['prompt_n'] != metal.Q8_LADDER[0] or t['predicted_n'] != GENERATE[model]:
                    sys.exit(f'{model}-{fmt}: incomplete request')


if __name__ == '__main__':
    modes = {'ppl': ppl, 'attention': attention, 'server': server}
    args = sys.argv[1:]
    if not args or args[0] not in modes or not set(args[1:]) <= GENERATE.keys():
        sys.exit(__doc__)
    if parity.PREEMPTION not in pathlib.Path('/proc/cmdline').read_text():
        sys.exit('kv.py: needs compute preemption')
    run.RES = RES
    RES.mkdir(exist_ok=True)
    run.POWER = run.Power()
    for model in args[1:] or GENERATE:
        modes[args[0]](model)
