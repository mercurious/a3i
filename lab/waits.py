#!/usr/bin/env python3
"""Gemma's outstanding work and presentation times (DOSSIER.md §4.41).

    python3 waits.py record <name> [tokens]    archive two passes in results/waits/

Stop a3i-llama first. Use the waits-server build and frame probe in README.md.
No pass bar. Keep both small windows visible. No Chrome workload.
"""
import gzip
import json
import os
import shutil
import subprocess
import sys
import time

import bench
import gate1
import metal
import parity
import run

RES = run.LAB / 'results/waits'
LIB = '../deps/a3/waits-server'


def record(name, tokens):
    run.RES = RES
    RES.mkdir(exist_ok=True)
    queue, frames = (RES / f'{name}.{suffix}' for suffix in ('queue', 'frames'))
    if any(RES.glob(f'{name}.*')):
        sys.exit(f'waits.py: {name} already recorded')
    v = dict(lib=LIB, c='65536', n='32', tokens=str(tokens), budget=str(bench.BUDGET_US),
             A3I_QUEUE_TRACE=str(queue), GGML_VK_PACE_TRACE_US='16000')
    run.POWER = run.Power()
    out = dict(spec=v, rounds=[], mem_available_before_gb=bench.mem_available_gb())
    timeouts, kills = bench.gpu_timeouts(), bench.oom_kills()
    try:
        with bench.server('small', name, v) as srv:
            gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            parity.warm_up('small')
            metal.long_tokens('small', tokens)
            with gate1.desktop(None), frames.open('xb') as log, subprocess.Popen(
                    [run.LAB / LIB / 'frames'], stdin=subprocess.PIPE, stdout=log) as probe:
                out['idle_start_us'] = time.monotonic_ns() // 1000
                out['idle_power'] = bench.idle_power()
                out['idle_end_us'] = time.monotonic_ns() // 1000
                for i in range(int(os.environ.get('BENCH_ROUNDS', '2'))):
                    if probe.poll() is not None or not frames.stat().st_size:
                        raise RuntimeError('no presentation feedback')
                    if not queue.stat().st_size:
                        raise RuntimeError('no queue trace')
                    print(time.ctime(), name, i + 1, 'start', flush=True)
                    before = gate1.pace_read()
                    start = time.monotonic_ns() // 1000
                    r = bench.request('small', srv.pid, run.PORT, v)
                    r.update(start_us=start, end_us=time.monotonic_ns() // 1000,
                             submits=gate1.pace_read()['submits'] - before['submits'])
                    out['rounds'].append(r)
                    run.save(name, out)
                    print(time.ctime(), bench.line(name, 'clean', [r]), flush=True)
                probe.communicate()
                if probe.returncode:
                    raise RuntimeError(f'frame probe exited {probe.returncode}')
    except Exception as e:
        out['error'] = str(e)
    out.update(gpu_timeouts=bench.gpu_timeouts() - timeouts, oom_kills=bench.oom_kills() - kills)
    run.save(name, out)
    for path in (queue, frames):
        if path.exists():
            with path.open('rb') as src, gzip.open(str(path) + '.gz', 'xb') as dst:
                shutil.copyfileobj(src, dst)
            path.unlink()
    if 'error' in out:
        sys.exit(out['error'])


if __name__ == '__main__':
    if len(sys.argv) in (3, 4) and sys.argv[1] == 'record':
        record(sys.argv[2], int(sys.argv[3]) if len(sys.argv) == 4 else 32000)
    else:
        sys.exit(__doc__)
