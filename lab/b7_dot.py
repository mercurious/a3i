#!/usr/bin/env python3
"""python3 b7_dot.py LABEL  → results/b7/LABEL/{dot.json,dot.log}

ARMv8.2 with dotprod and FP16, the loaded CPU variant in §4.70. Compare
q5_K and IQ4_XS reductions against that shared library. Bitwise agreement
before timing; follow a >=10% time cut on Qwen3.8's inner dimensions.
One performance core, cached weights; CPU time per 256 weights, not wall.
"""
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys

import b7_profile
import gate1
import progress
import run


def main(label):
    run.RES = run.LAB / 'results/b7' / label
    run.RES.mkdir(parents=True)
    b7_profile.watched()
    data = b7_profile.conditions(0)
    del data['build']
    src = run.LAB.parent / 'build-src/ggml'
    path = src / 'src/ggml-cpu/arch/arm/quants.c'
    patch = run.LAB / 'perop/b7-dot.patch'
    test = run.LAB / 'b7_dot.c'
    out = run.LAB.parent / 'deps/b7/dot'
    out.mkdir(exist_ok=True)
    variant = 'libggml-cpu-armv8.2_2.so'
    lib = gate1.PACED_DIR / 'bin'
    perf = max(os.sched_getaffinity(0), key=lambda n: int(Path(f'/sys/devices/system/cpu/cpu{n}/cpu_capacity').read_text()))
    cmd = ['clang', '-O3', '-DNDEBUG', '-std=gnu11', '-fPIC', '-march=armv8.2-a+dotprod+fp16',
           '-DGGML_USE_DOTPROD', '-DGGML_USE_FP16_VECTOR_ARITHMETIC', '-ffunction-sections', '-fdata-sections',
           '-Dggml_vec_dot_q5_K_q8_K=probe_q5', '-Dggml_vec_dot_iq4_xs_q8_K=probe_iq4',
           *(f'-I{src / inc}' for inc in ('include', 'src', 'src/ggml-cpu', 'src/ggml-cpu/arch/arm')),
           str(out / 'quants.c'), str(test), '-Wl,--gc-sections', f'-L{lib}', '-l:' + variant, '-lggml-base', '-lm',
           '-o', str(out / 'compare')]
    data.update(cpu=perf, build=cmd, inputs={str(f): run.sha256(f) for f in (path, patch, test, lib / variant)})
    progress.note('ARM: compare the direct CPU products bit for bit, then time on a single performance core.')
    subprocess.run(['patch', '--batch', '--fuzz=0', path, '-o', out / 'quants.c', '-i', patch], check=True)
    subprocess.run(cmd, check=True)

    def measure(row):
        b7_profile.watched()
        log = run.RES / 'dot.log'
        with log.open('x') as f:
            subprocess.run(['taskset', '-c', str(perf), out / 'compare'], stdout=f, stderr=subprocess.STDOUT,
                           env=dict(os.environ, LD_LIBRARY_PATH=str(lib)), timeout=30, check=True)
        row['exact'] = 0
        row['ns'] = {}
        for line in log.read_text().splitlines():
            name, k, count, *times = line.split()
            row['exact'] += int(count.split('=')[1])
            if not times:
                continue
            a, b = (statistics.median(float(x.split('=')[1]) for x in times if x.startswith(key))
                    for key in ('stock=', 'neon='))
            row['ns'][f'{name} {k}'] = dict(stock=a, neon=b, ratio=b / a)
            print(name, k, a, '→', b, 'ns/block', f'{(b/a-1)*100:+.1f}%')
        print(row['exact'], 'bitwise matches')

    b7_profile.capture(data, 'dot', 'dot', measure)


if __name__ == '__main__':
    if len(sys.argv) != 2 or not re.fullmatch(r'\w[\w-]*', sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1])
