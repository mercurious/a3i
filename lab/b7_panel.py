#!/usr/bin/env python3
"""python3 b7_panel.py LABEL [--arm6|--preview|--agent]   after the matching b7-server build

Compare graph outputs bit for bit before timing. Shipped vs the ARM
build with its four-column panel off and on. Same direct GGUF weights,
no GPU. Three rounds; follow >=5% lower wall time in actual turns only.
"""
import os
import re
import statistics
import subprocess
import sys
import tempfile

import b7_profile
import b7_router as svc
import progress
import run


CPU = 'libggml-cpu-armv8.2_2.so'


def main(label, root):
    data = svc.begin(label, [], 0, root)
    data['variant'] = root.name
    exe = root / 'panel'
    ggml = run.LAB.parent / 'build-src/ggml'
    cmd = ['clang', '-std=gnu11', '-O3', '-Wall', '-Wextra', '-Werror', f'-I{ggml}/include', f'-I{ggml}/src',
           str(run.LAB / 'b7_panel.c'), '-o', str(exe), '-L' + str(root / 'bin'), '-l:' + CPU, '-lggml-base', '-ldl']
    subprocess.run(cmd, check=True)
    data.update(compile=cmd, source=run.sha256(run.LAB / 'b7_panel.c'), exe=run.sha256(exe))
    order = ['shipped', 'dot', 'panel']

    def compare(row, name, action, ref=None):
        b7_profile.watched()
        lib = (svc.SHIPPED if name == 'shipped' else root) / 'bin'
        env = dict(LD_LIBRARY_PATH=str(lib), GGML_CPU_TILED_MM='0' if name == 'dot' else '1')
        row.update(env=env, variant=name, action=action, cpu=run.sha256(lib / CPU), base=run.sha256(lib / 'libggml-base.so'))
        log = run.RES / (row['name'] + '.log')
        args = [exe, action] + ([ref] if ref else [])
        with log.open('x') as f:
            rc = subprocess.run(args, env={**os.environ, **env}, stdout=f, stderr=subprocess.STDOUT, timeout=60).returncode
        first, *lines = log.read_text().splitlines()
        if rc or first != f'CPU {lib / CPU}':
            raise RuntimeError(f'{name} exited {rc} or loaded wrong CPU: {first}; see {log}')
        if ref:
            status, count = lines[0].split()
            if status != ('recorded' if action == 'record' else 'matched'):
                raise RuntimeError(f'no reference comparison: {log}')
            row.update(values=int(count), reference=run.sha256(ref))
            print(name, status, count, 'values', flush=True)
        else:
            row['us'] = {' '.join(fields[:4]): float(fields[-1]) for fields in map(str.split, lines)}
            if len(row['us']) != 20:
                raise RuntimeError(f'incomplete CPU timings: {log}')

    progress.note('ARM: checking every output against the installed CPU, including row and batch tails.')
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        ref = os.path.join(tmp, 'values')
        for name in order:
            action = 'record' if name == 'shipped' else 'check'
            b7_profile.capture(data, f'{action}-{name}', 'panel', lambda row: compare(row, name, action, ref))
    progress.note('Bitwise checks passed. Timing the same CPU graphs, including activation conversion.')
    for i, names in enumerate([order, order[::-1], order[1:] + order[:1]]):
        for name in names:
            b7_profile.capture(data, f'perf-{i+1}-{name}', 'panel', lambda row: compare(row, name, 'perf'))
    data['medians_us'] = {}
    for shape in data['runs'][-1]['us']:
        per = {name: statistics.median(r['us'][shape] for r in data['runs'] if r['variant'] == name and 'us' in r)
               for name in order}
        data['medians_us'][shape] = per
        print(shape, per, f"{per['panel']/per['shipped']:.1%} of stock time")
    run.save('panel', data)


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[2:] not in ([], ['--arm6'], ['--preview'], ['--agent']) or not re.fullmatch(r'\w[\w-]*', sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1], svc.BUILDS[sys.argv[2][2:]] if sys.argv[2:] else svc.ARM)
