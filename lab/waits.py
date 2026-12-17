#!/usr/bin/env python3
"""Gemma's outstanding work and presentation times (DOSSIER.md §4.41).

    python3 waits.py record <name> [tokens]    archive two passes in results/waits/
    python3 waits.py gap <name>    §4.42: 0 then 250 µs; reverse only if the pair passes

Stop a3i-llama first. Use the waits-server build and frame probe in README.md.
Keep both small windows visible. No Chrome workload. No pass bar for record.
gap uses gap-server: >=105 worst prompt FPS and >=95% of control prompt t/s
in each pair. 20 minutes including warm-up and teardown, no retries.
"""
import gzip
import json
import os
import shutil
import signal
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


def verdict(pair):
    a, b = sorted(pair, key=lambda r: r['gap_us'])
    share = b['timings']['prompt_per_second'] / a['timings']['prompt_per_second']
    fps = min(b['prefill']['gears_fps_windows'], default=0)
    passed = bool(a['prefill']['gears_fps_windows']) and fps >= 105 and share >= 0.95
    return {'pass': passed, 'prompt_share': share, 'worst_fps': fps or None}


def deadline(signum, frame):
    if gate1.CTL.exists():
        gate1.pace_set(0, 0, gate1.PACE_HEAVY_GRAPHS)
    raise TimeoutError('GPU budget exhausted')


def record(name, tokens, trial=False):
    run.RES = RES
    RES.mkdir(exist_ok=True)
    queue, frames = (RES / f'{name}.{suffix}' for suffix in ('queue', 'frames'))
    if any(RES.glob(f'{name}.*')):
        sys.exit(f'waits.py: {name} already recorded')
    lib = '../deps/a3/gap-server' if trial else LIB
    v = dict(lib=lib, c='65536', n='32', tokens=str(tokens), budget=str(bench.BUDGET_US),
             A3I_QUEUE_TRACE=str(queue), GGML_VK_PACE_TRACE_US='16000')
    run.POWER = run.Power()
    out = dict(spec=v, rounds=[], mem_available_before_gb=bench.mem_available_gb(), machine=parity.machine())
    timeouts, kills = bench.gpu_timeouts(), bench.oom_kills()
    if trial:
        gaps = (0, 250, 250, 0)
        out.update(budget_s=1200, pairs=[])
        signal.signal(signal.SIGALRM, deadline)
        signal.alarm(1160)  # reserve gate1.server's 30 s shutdown timeout and cleanup
    else:
        gaps = [0] * int(os.environ.get('BENCH_ROUNDS', '2'))
    t0 = time.monotonic()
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
                for i, gap in enumerate(gaps):
                    if probe.poll() is not None or not frames.stat().st_size:
                        raise RuntimeError('no presentation feedback')
                    if not queue.stat().st_size:
                        raise RuntimeError('no queue trace')
                    gate1.pace_set(bench.BUDGET_US, gap, gate1.PACE_HEAVY_GRAPHS)
                    print(time.ctime(), name, i + 1, gap, 'us start', flush=True)
                    before = gate1.pace_read()
                    start = time.monotonic_ns() // 1000
                    r = bench.request('small', srv.pid, run.PORT, v)
                    after = gate1.pace_read()
                    r.update(start_us=start, end_us=time.monotonic_ns() // 1000, gap_us=gap,
                             submits=after['submits'] - before['submits'],
                             idle_us=after['idle_us'] - before['idle_us'])
                    out['rounds'].append(r)
                    run.save(name, out)
                    print(time.ctime(), bench.line(name, 'clean', [r]), flush=True)
                    if trial and i % 2:
                        pair = verdict(out['rounds'][-2:])
                        out['pairs'].append(pair)
                        print('pair', pair, flush=True)
                        if not pair['pass']:
                            break
                probe.communicate()
                if probe.returncode:
                    raise RuntimeError(f'frame probe exited {probe.returncode}')
    except Exception as e:
        out['error'] = str(e)
    finally:
        if trial:
            signal.alarm(0)
            out['elapsed_s'] = round(time.monotonic() - t0, 2)
            out['pass'] = ('error' not in out and len(out['pairs']) == 2
                           and all(pair['pass'] for pair in out['pairs']))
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
    elif len(sys.argv) == 3 and sys.argv[1] == 'gap':
        record(sys.argv[2], 32000, trial=True)
    else:
        sys.exit(__doc__)
