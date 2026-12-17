#!/usr/bin/env python3
"""A3: replay real expert IDs on the exported MUL_MAT_ID products (Asahi, b13019).

    routes.py capture qwen4 mid    one uncached parity prompt each; never time this server
    routes.py stats                all layers at 512 and at the large batch actually seen
    routes.py run <label> <variant> ...   CPU checks, then two rounds with the order reversed
    routes.py dense <label> <variant> ... same for the dense q4_0 and q8_0 products at 512
    routes.py rms | attention | depth     gemma, subgroup reduction or attention at 4k / 32k

Stop a3i-llama first. Build under deps/a3/ as in README.md. Keep weights and activations
synthetic, as in perop.py. Per projection and format, use the layer nearest the median
number of 64-row tiles and keep that routing fixed across all settings. Multiply by the
exported node count. The sums estimate the expert products alone, not the server. Any
wrong answer, missing result or GPU fault stops the run. Check a gain on the corresponding
request width in bench.tune; the server must gain at least 5% and keep frames (DOSSIER §11.4).
"""
import collections
import functools
import json
import pathlib
import statistics
import sys
import tempfile
import time

import bench
import gate1
import mesa
import parity
import perop
import run

RES = run.LAB / 'results/routes'
PREFIX = run.LAB.parent / 'deps/a3'
LAYERS = {'mid': 48, 'qwen4': 39}  # Qwen4's last layer sees the output token only


def capture(model):
    parity.check_files(model)
    path = RES / f'{model}.routes'
    if path.exists():
        sys.exit(f'already captured: {path}')
    v = dict(bench.HYBRID, lib='../deps/a3/capture', A3I_CAPTURE_ROUTES=str(path))
    faults, kills = bench.gpu_timeouts(), bench.oom_kills()
    with bench.server(model, 'capture', v) as srv:
        gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
        busy, own, start = bench.busy_seconds(), run.cpu_seconds(srv.pid), time.monotonic()
        response = run.http_json(gate1.URL + '/completion', {'prompt': parity.prompt_text(gate1.PROMPT_CHARS[model]),
                                                            'n_predict': 1, 'cache_prompt': False, 'temperature': 0})
        wall = time.monotonic() - start
        other = (bench.busy_seconds() - busy - run.cpu_seconds(srv.pid) + own) / wall
    r = dict(prompt_n=response['timings']['prompt_n'], spec=v, wall_s=round(wall, 2), other_cpu_cores=round(other, 2),
             gpu_timeouts=bench.gpu_timeouts() - faults, oom_kills=bench.oom_kills() - kills,
             machine=parity.machine())
    run.save(f'capture-{model}', r)
    print(time.strftime('%T'), model, r, flush=True)
    if r['gpu_timeouts'] or r['oom_kills']:
        sys.exit(f'{model}: kernel fault during capture')


def routes(model):
    """Only the large graph: skip server warm-up and the four-token tail."""
    layers = {}
    with (RES / f'{model}.routes').open('rb') as f:
        while header := f.readline():
            op, weight, kind, experts, used, tokens = header.decode().split()
            experts, used, tokens = map(int, (experts, used, tokens))
            ids = f.read(tokens * used)
            if len(ids) != tokens * used or max(ids) >= experts or used != 8:
                sys.exit(f'{model}: bad routing for {weight}')
            if tokens < perop.UBATCH:
                continue
            layer = int(op.removeprefix('ffn_moe_down-'))
            if layer in layers or any(len(set(ids[i:i+used])) != used for i in range(0, len(ids), used)):
                sys.exit(f'{model}: duplicate layer or expert in {op}')
            layers[layer] = dict(ids=ids, tokens=tokens, experts=experts, used=used, kind=kind)
    if set(layers) != set(range(LAYERS[model])) or len({r['tokens'] for r in layers.values()}) != 1:
        sys.exit(f'{model}: expected one large batch per prompt layer')
    return layers


def occupancy(layer, n):
    counts = collections.Counter(layer['ids'][:n * layer['used']])
    return dict(active=len(counts), hottest=max(counts.values()),
                tiles={b: sum((c+b-1)//b for c in counts.values()) for b in (16, 32, 64)})


def stats(model, layers):
    data = {}
    for n in (perop.UBATCH, layers[0]['tokens']):
        rows = {i: occupancy(layer, n) for i, layer in layers.items()}
        load = n * layers[0]['used'] * len(rows)
        fill = {b: round(load / (b * sum(r['tiles'][b] for r in rows.values())), 5) for b in (16, 32, 64)}
        data[n] = dict(layers=rows, fill=fill)
        print(model, n, fill)
    return data


def resize(spec, n):
    """Only output, activations and expert IDs grow. Preserve the strided view of the top eight."""
    t = spec.split()
    a = 8 + int(t[6])
    b, ids = a + 9, a + 18
    assert t[4] == t[b+3] == t[ids+2] == str(perop.UBATCH)
    t[4] = t[b+3] = t[ids+2] = str(n)
    t[b+8] = str(int(t[b+7]) * n)
    t[ids+7] = t[ids+8] = str(int(t[ids+6]) * n)
    return ' '.join(t)


@functools.cache
def graph(model):
    base = json.loads((perop.RES / 'asahi.json').read_text())['models'][model]['rows']
    return list(zip(base, map(perop.parse, perop.ops_text(model).splitlines()), strict=True))


def products(model, layers, n, directory):
    rows, selected = [], {}
    for i, (r, (spec, name, nodes, _)) in enumerate(graph(model)):
        if r.get('op') != 'MUL_MAT_ID' or not nodes:
            continue
        fields = spec.split()
        if int(fields[4]) != perop.UBATCH:
            continue
        # b13019 exports the first layer of each contiguous format. Inkling
        # returns to nvfp4 after four q8_0 layers; Qwen4 has gate and up separate.
        first = int(name.rsplit('-', 1)[1])
        if model == 'mid':
            group = [j for j, layer in layers.items() if layer['kind'] == layers[first]['kind']]
        else:
            copies = 2 if name.startswith('ffn_moe_gate-') else 1
            group = range(first, first + nodes // copies)
        tiles = {j: occupancy(layers[j], n)['tiles'][64] for j in group}
        median = statistics.median(tiles.values())
        j = min(tiles, key=lambda k: abs(tiles[k] - median))
        key = f'{name}#{i}'
        layer = layers[j]
        assert layer['experts'] == int(fields[11 + int(fields[6])])
        (directory / key).write_bytes(layer['ids'][:n * layer['used']])
        selected[key] = dict(layer=j, nodes=nodes, **occupancy(layer, n))
        rows.append((resize(spec, n), key, nodes, r['us']))
    assert sum(r[2] for r in rows) == len(layers) * (2 if model == 'mid' else 3)
    return rows, selected


def exported(model, op, generation=False, depth=False):
    rows = []
    for i, (r, (spec, name, pp, tg)) in enumerate(graph(model)):
        nodes = tg if generation else pp
        if not nodes or r.get('op') != op:
            continue
        if op == 'MUL_MAT':
            if spec.split()[3] != str(perop.UBATCH) or perop.group(r) not in ('MUL_MAT q4_0', 'MUL_MAT q8_0'):
                continue
        elif op == 'FLASH_ATTN_EXT':
            t = spec.split()
            if int(t[4]) != perop.UBATCH:
                continue
            if depth:
                cells = int(t[7 + int(t[6]) + 1 + 9 + 2])
                if cells != perop.contexts(model)[0]:
                    continue  # only the full-context layers grow
                spec = perop.at_depth(spec, cells, 32768)
        rows.append((spec, f'{name}#{i}', nodes, r['us']))
    return rows


def compare(label, cases, variants, repeats, selected=None, directory=None, shaderdb=False):
    if parity.PREEMPTION not in pathlib.Path('/proc/cmdline').read_text():
        sys.exit('routes.py: needs compute preemption')
    if not all(cases.values()):
        sys.exit('routes.py: empty op list')
    run.POWER = run.Power()
    data = dict(variants={}, runs=[])
    if selected is None:
        data['nodes'] = {k: {r[1]: r[2] for r in rows} for k, rows in cases.items()}
    else:
        data['selected'] = selected
    for name, (binary, env) in variants.items():
        data['variants'][name] = dict(bin=str(PREFIX / binary / 'bin'), env=env)
    for phase, order in [('test', variants), ('perf1', variants), ('perf2', reversed(variants))]:
        for name in order:
            binary, settings = variants[name]
            perop.BIN = PREFIX / binary / 'bin'
            env = dict(settings, A3I_TEST_MAX_REPEATS=str(repeats), LD_LIBRARY_PATH=str(perop.BIN))
            if phase == 'test' and shaderdb:
                env.update(AGX_MESA_DEBUG='shaderdb', MESA_SHADER_CACHE_DISABLE='true')
            for key, rows in cases.items():
                stem = f'{label}-{phase}-{name}-{key}'
                if directory:
                    env['A3I_ROUTE_DIR'] = str(directory / key)
                r = mesa.cell('test' if phase == 'test' else 'perf', rows, env, 'none', RES / f'{stem}.log')
                data['runs'].append(dict(phase=phase, case=key, variant=name, **r))
                run.save(label, data)
                if 'error' in r:
                    sys.exit(f"{stem}: {r['error']}")
                print(time.strftime('%T'), stem, r.get('ms', 'ok'), flush=True)


def measure(label, names, dense):
    shipped = json.loads((perop.RES / 'tiles.json').read_text())['m256c']['env']
    variants = {name: (name, shipped) for name in names}
    if 'narrow' in variants:
        # Hold block area and warp layout fixed, trading half the rows for twice the output width.
        variants['narrow'] = ('control', {k: v.replace('256,64,64,', '256,128,32,') for k, v in shipped.items()})
    if dense:
        cases = {m: exported(m, 'MUL_MAT') for m in ('small', 'qwen4', 'mid')}
        selected = {m: {r[1]: dict(nodes=r[2]) for r in rows} for m, rows in cases.items()}
        compare(label, cases, variants, 4, selected)
        return
    with tempfile.TemporaryDirectory() as tmp:
        cases, selected = {}, {}
        for model in ('qwen4', 'mid'):
            layers = routes(model)
            for n in (perop.UBATCH, layers[0]['tokens']):
                key = f'{model}-{n}'
                directory = pathlib.Path(tmp) / key
                directory.mkdir()
                cases[key], selected[key] = products(model, layers, n, directory)
        compare(label, cases, variants, 4, selected, pathlib.Path(tmp))


def gemma(mode):
    if mode == 'rms':
        cases = {'token': exported('small', 'RMS_NORM', generation=True), 'batch': exported('small', 'RMS_NORM')}
        compare(mode, cases, {'control': ('control', {}), 'subgroup': ('rms', {})}, 512, shaderdb=True)
    else:
        depth = mode == 'depth'
        cases = {'32k' if depth else 'prompt': exported('small', 'FLASH_ATTN_EXT', depth=depth)}
        variants = {'control': ('control', {}), 'eight': ('control', {'GGML_VK_FA_BLOCK_ROWS': '8'}),
                    'four': ('control', {'GGML_VK_FA_BLOCK_ROWS': '4'})}
        compare(mode, cases, variants, 1, shaderdb=True)


if __name__ == '__main__':
    run.RES = RES
    RES.mkdir(exist_ok=True)
    args = sys.argv[1:]
    if args == ['stats']:
        run.save('occupancy', {model: stats(model, routes(model)) for model in LAYERS})
    elif len(args) > 1 and args[0] == 'capture':
        for model in args[1:]:
            capture(model)
    elif len(args) >= 3 and args[0] in ('run', 'dense'):
        measure(args[1], args[2:], args[0] == 'dense')
    elif len(args) == 1 and args[0] in ('rms', 'attention', 'depth'):
        gemma(args[0])
    else:
        sys.exit(__doc__)
